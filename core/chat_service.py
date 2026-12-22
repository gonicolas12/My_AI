"""
Service de chat, sans interface : du message de l'utilisateur à la réponse

Extrait de l'interface Tk (interfaces/gui/base.py, file_handling.py,
message_editing.py, sidebar.py) pour servir la fenêtre web, le chat mobile du
Relay et les tests, fenêtre ouverte ou non.

Les appels au moteur sont ceux de l'interface Tk, avec les mêmes arguments et
dans le même ordre (quel_handle_message_with_id) : tant que le prompt ne fait
que s'allonger, Ollama n'en relit que la fin (docs/OPTIMIZATION.md, section 8).
Le service ne réécrit ni l'historique du modèle ni son message système, sauf là
où Tk le faisait déjà : édition d'un message, changement de variante,
chargement d'une session.

Les messages du desktop et du mobile passent par une file commune et sont
traités un à la fois : Ollama ne sert qu'une requête à la fois pour my_ai.

L'état de la conversation (conversation_history, turn_branches) garde le format
de l'interface Tk, pour que les sessions s'ouvrent dans les deux. Les réponses
y gagnent des clés optionnelles (réflexion, appels d'outils, documents, durée),
que Tk ignore.
"""

import asyncio
import base64
import hashlib
import io
import json
import os
import random
import re
import threading
import time
import traceback
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple
from uuid import uuid4

from core.file_intent import is_code_file_request
from core.i18n import tr
from core.mcp_client import MCPPromptError
from core.memory_documents import memory_links, unmentioned_near_folders
from core.skill_tools import expand_command as expand_skill_command
from core.skill_tools import tool_target as skill_target
from core.skills import library as skill_library
from utils.control_tokens import unquoted
from utils.logger import setup_logger
from utils.path_links import IS_WINDOWS, find_existing_paths

logger = setup_logger("ChatService")

# Signature du collecteur d'événements : (type, charge, conversation, message)
# → événement publié (dict portant son seq), cf. interfaces/desktop/events.py
EmitFn = Callable[..., Optional[Dict[str, Any]]]

# Messages : clés du catalogue (core/locales), traduites à l'envoi
BUSY_MESSAGE = "chat.busy"

# Génération de fichier de code (mots-clés : core/file_intent.py, comme AIEngine)
_FILENAME_RE = re.compile(r"fichier\s+([a-zA-Z0-9_\-]+\.\w+)", re.IGNORECASE)

# Messages variés de fin de génération de fichier (interface Tk)
FILE_GENERATION_MESSAGES = [f"chat.fileReady.{index}" for index in range(1, 9)]
# Réponse retenue dans l'historique du modèle, sans le nom du fichier
FILE_GENERATION_HISTORY = "chat.fileReadyHistory"

# Réponse interrompue, renvoyée au mobile
INTERRUPTED_SUFFIX = "chat.interruptedSuffix"
INTERRUPTED_EMPTY = "chat.interrupted"

# Ligne de pièce jointe ajoutée au texte d'un message (cf. _bubble_text)
ATTACH_LINE_RE = re.compile(r"^(?:📎|🖼️|🖼)\s+\S")
# Préfixe des pièces jointes envoyées par le mobile (cf. relay/relay_server.py)
_RELAY_UPLOAD_PREFIX_RE = re.compile(r"^[0-9a-f]{16}_")

_CODE_EXTENSIONS = {
    ".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".html", ".htm", ".css", ".scss", ".sass", ".less",
    ".json", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
    ".md", ".rst", ".txt", ".log",
    ".sh", ".bash", ".bat", ".cmd", ".ps1",
    ".c", ".h", ".cpp", ".hpp", ".cs", ".java", ".kt",
    ".go", ".rs", ".rb", ".php", ".lua", ".sql",
    ".vue", ".svelte", ".dart", ".swift",
}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tiff", ".tif"}

# Dossier glissé dans la saisie : ses fichiers deviennent des pièces jointes.
# Au-delà, « Dossiers du projet » indexe le dossier entier
FOLDER_ATTACHMENT_LIMIT = 20

# Nom d'une session : début de son premier message
_SESSION_NAME_MAX = 48
# Nom choisi pour une session ou un dossier de conversations (champ de la barre latérale)
SESSION_RENAME_MAX = 120

# Message de la Mémoire introuvable dans sa session (index de recherche vieilli)
MESSAGE_GONE = "chat.messageGone"

# Résultat d'outil en échec (début du texte renvoyé par l'outil)
_FAILED_TOOL_STARTS = ("❌", "⚠️", "Error", "[Error", "[Deletion cancelled", "[Interrupted",
                       "[Call refused",
                       # avant le passage des retours d'outils en anglais (serveurs MCP,
                       # anciennes conversations)
                       "Erreur", "[Erreur", "[Suppression annulée", "[Interrompu",
                       "[Appel refusé")
# Demande d'accord sans réponse : refusée au bout de ce délai (s)
_CONFIRM_TIMEOUT = 300.0
# Demandes d'accord des outils skills (ChatService._confirm_tool) : suppression d'un
# skill, lancement d'un de ses scripts ; les autres sont celles des outils MCP
_SKILL_CONFIRMS = ("delete_skill", "run_skill_script", "update_skill")
_URL_RE = re.compile(r"https?://[^\s)\]]+")

# Un texte sans aucune de ces marques ne cite aucun chemin (cf. utils/path_links)
_PATH_MARKS = (":\\", ":/") if IS_WINDOWS else ("~/", "/")

# Note d'une réponse (RLHF) : de 1 à 5 étoiles
_RATING_RANGE = range(1, 6)

# Clés d'une réponse au-delà du format Tk (D7) : gardées avec sa variante
# d'édition (« ai_extra »), pour la retrouver entière en revenant dessus
_ANSWER_EXTRA_KEYS = ("type", "timestamp", "thinking", "thinking_ms", "tool_calls", "documents",
                      "file_path", "image_path", "interrupted", "error", "duration_ms",
                      "tokens_per_s", "rating", "source", "skills", "cut")


class ChatError(Exception):
    """Action refusée ; le message s'affiche tel quel à l'utilisateur."""


def file_type_for(path: str) -> Optional[str]:
    """Type de pièce jointe d'après l'extension (types de l'interface Tk)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return "PDF"
    if ext in (".docx", ".doc"):
        return "DOCX"
    if ext in (".xlsx", ".xls", ".csv"):
        return "Excel"
    if ext in (".pptx", ".potx"):
        return "PowerPoint"
    if ext in _CODE_EXTENSIONS:
        return "Code"
    if ext in _IMAGE_EXTENSIONS:
        return "Image"
    return None


def folder_attachment_files(folder: str) -> Tuple[List[str], int]:
    """Fichiers lisibles d'un dossier glissé dans une zone de saisie, et le nombre d'images.

    Sous-dossiers compris, sauf les cachés et ceux que l'indexation ignore
    (.git, node_modules, __pycache__…). Les images sont comptées à part :
    l'appelant décide de leur sort. Sert au chat et à la zone de tâche des agents.

    Raises:
        ChatError: aucun fichier lisible, ou plus de FOLDER_ATTACHMENT_LIMIT
    """
    from core.folder_indexer import is_excluded_dir  # pylint: disable=import-outside-toplevel
    name = os.path.basename(os.path.normpath(folder)) or folder
    files: List[str] = []
    images = 0
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not is_excluded_dir(d))
        for file_name in sorted(names):
            file_type = file_type_for(file_name)
            if file_name.startswith(".") or file_type is None:
                continue
            if file_type == "Image":
                images += 1
                continue
            files.append(os.path.join(root, file_name))
        if len(files) > FOLDER_ATTACHMENT_LIMIT:
            raise ChatError(tr("chat.folderTooBig", name=name, limit=FOLDER_ATTACHMENT_LIMIT))
    if not files:
        raise ChatError(tr("chat.folderEmpty", name=name))
    return files, images


def _message_text(message: Any) -> str:
    """Texte d'un message enregistré, tel que la recherche globale l'indexe."""
    if not isinstance(message, dict):
        return ""
    return (message.get("text") or message.get("content") or "").strip()


def find_saved_message(history: List[Any], index: int, text: str) -> Optional[int]:
    """Position du message dont le texte est `text`, au plus près de `index`.

    L'index noté par la recherche globale peut avoir vieilli (messages
    supprimés depuis) : le texte fait foi, comme pour un humain qui relit.
    """
    if 0 <= index < len(history) and _message_text(history[index]) == text:
        return index
    matches = [position for position, message in enumerate(history)
               if _message_text(message) == text]
    return min(matches, key=lambda position: abs(position - index)) if matches else None


def change_saved_message(history: List[Any], position: int, new_text: Optional[str]) -> None:
    """Réécrit le message (son champ texte d'origine) ou le supprime (None)."""
    if new_text is None:
        del history[position]
        return
    message = history[position]
    if "content" in message and "text" not in message:
        message["content"] = new_text
    else:
        message["text"] = new_text


def display_name(path: str) -> str:
    """Nom de fichier affiché, sans le préfixe des envois du mobile."""
    return _RELAY_UPLOAD_PREFIX_RE.sub("", os.path.basename(path or ""))


def bubble_text(message: str, attachments: List[Tuple[str, str]]) -> str:
    """Texte d'un message suivi de ses pièces jointes (_build_attachment_lines)."""
    lines = []
    for path, file_type in attachments:
        emoji = "🖼️" if file_type == "Image" else "📎"
        lines.append(f"{emoji} {display_name(path)}")
    if not lines:
        return message
    return (message.rstrip() + "\n" + "\n".join(lines)).strip()


def split_attachments(text: str) -> Tuple[str, List[str]]:
    """Sépare le corps d'un message de ses lignes de pièces jointes finales."""
    lines = (text or "").split("\n")
    attach = []
    while lines and ATTACH_LINE_RE.match(lines[-1]):
        attach.insert(0, lines.pop())
    return "\n".join(lines).rstrip(), attach


def session_name_for(text: str) -> str:
    """Nom d'une nouvelle session : début de son premier message."""
    body, _lines = split_attachments(text or "")
    body = " ".join(body.split())
    if len(body) > _SESSION_NAME_MAX:
        cut = body[:_SESSION_NAME_MAX].rsplit(" ", 1)[0] or body[:_SESSION_NAME_MAX]
        body = cut.rstrip(" ,;:.!?") + "…"
    return body or tr("chat.defaultSessionName")


def tool_label(tool_name: str, args: Dict[str, Any], mcp_manager: Any = None) -> str:
    """Libellé d'un appel d'outil, repris de l'interface Tk (on_tool_call).

    Un outil de serveur MCP externe (« serveur__outil ») est montré par son
    serveur et son nom lisible (titre donné par le serveur, sinon son nom).
    """
    display = getattr(mcp_manager, "tool_display", None)
    shown = display(tool_name) if callable(display) else None
    if shown is None and "__" in tool_name:
        server, _, tool = tool_name.partition("__")
        shown = (server, tool) if server and tool else None
    if shown is not None:
        return tr("tool.mcp", server=shown[0], tool=shown[1])

    def base(key):
        return os.path.basename(args.get(key, "")) if key in args else ""

    params = {
        "web_search": {"query": args.get("query", "")},
        "search_memory": {},
        "remember_fact": {"fact": args.get("fact", "")},
        "forget_fact": {"fact": args.get("fact", "")},
        "read_local_file": {"path": args.get("path", "")},
        "list_directory": {"path": args.get("path", ".")},
        "generate_code": {"language": args.get("language", "")},
        "generate_document": {"format": args.get("format", "")},
        "edit_document": {"path": base("path")},
        "calculate": {"expression": args.get("expression", "")},
        "search_local_files": {"query": args.get("query", "")},
        "write_local_file": {"path": base("path")},
        "move_local_file": {"path": base("source")},
        "delete_local_file": {"path": base("path")},
        "create_directory": {"path": base("path")},
        "use_skill": {"name": skill_target("use_skill", args)},
        "create_skill": {"name": skill_target("create_skill", args)},
        "update_skill": {"name": skill_target("update_skill", args)},
        "delete_skill": {"name": skill_target("delete_skill", args)},
        "run_skill_script": {"name": skill_target("run_skill_script", args),
                             "script": str(args.get("script") or "")},
        "synthesis": {},
    }
    if tool_name not in params:
        return tr("tool.other", name=tool_name)
    # Libellé sans espace final (« Génération de code » sans langage)
    return tr(f"tool.{tool_name}", **params[tool_name]).rstrip()


def _short_value(value: Any, limit: int, depth: int = 0) -> Any:
    """Valeur d'argument allégée : chaîne coupée, liste ou objet gardés tels quels (20
    éléments et 3 niveaux au plus), que la fenêtre et le téléphone montrent en JSON."""
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + "…"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, dict) and depth < 3:
        items = list(value.items())
        short = {str(key): _short_value(item, limit, depth + 1) for key, item in items[:20]}
        if len(items) > 20:
            short["…"] = "…"
        return short
    if isinstance(value, (list, tuple)) and depth < 3:
        short = [_short_value(item, limit, depth + 1) for item in list(value)[:20]]
        return short + ["…"] if len(value) > 20 else short
    if isinstance(value, (dict, list, tuple)):
        text = json.dumps(value, ensure_ascii=False, default=str)
    else:
        text = str(value)
    return text if len(text) <= limit else text[:limit] + "…"


def _short_args(args: Dict[str, Any], limit: int = 400) -> Dict[str, Any]:
    """Arguments d'outil allégés pour l'affichage (contenu d'un fichier écrit…).

    Une liste ou un objet reste une liste ou un objet : str() en faisait une chaîne
    Python que la demande d'accord montrait telle quelle (« [{'properties': … »), pour
    les pages que crée l'outil de Notion par exemple."""
    return {str(key): _short_value(value, limit) for key, value in (args or {}).items()}


def _tool_description(text: Optional[str], limit: int = 300) -> Optional[str]:
    """Début de la description d'un outil, pour la demande d'accord : son premier
    paragraphe, sans titre ni gras Markdown. Celle d'un outil de Notion fait plusieurs
    milliers de caractères, consignes pour le modèle comprises (« ## Core rules »), qui
    n'aident pas à décider."""
    first = ""
    for block in re.split(r"\n\s*\n", (text or "").strip()):
        lines: List[str] = []
        for line in block.splitlines():
            if line.lstrip().startswith("#"):
                if lines:
                    break
                continue
            lines.append(line)
        first = " ".join(re.sub(r"\*\*|`", "", " ".join(lines)).split())
        if first:
            break
    if len(first) > limit:
        cut = first[:limit]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        first = cut[:end + 1] if end >= limit // 2 else cut.rstrip() + "…"
    return first or None


def _tool_summary(tool_name: str, result: Any) -> Dict[str, Any]:
    """Résumé d'un résultat d'outil : réussite, première ligne, sources."""
    text = result if isinstance(result, str) else str(result or "")
    stripped = text.strip()
    # La ligne de l'outil montre le texte d'origine, pas sa citation pour le modèle
    shown = unquoted(stripped)
    first = next((line.strip() for line in shown.splitlines() if line.strip()), "")
    if len(first) > 160:
        first = first[:157] + "…"
    sources = len(set(_URL_RE.findall(text))) if tool_name == "web_search" else 0
    return {
        "ok": bool(stripped) and not stripped.startswith(_FAILED_TOOL_STARTS),
        "summary": first,
        "sources": sources,
    }


def answer_paths(text: str) -> List[Dict[str, Any]]:
    """Chemins existants cités dans une réponse, rendus cliquables (_linkify_file_paths).

    Un fichier s'ouvre dans le volet d'aperçu de la fenêtre, un dossier dans
    l'Explorateur (« dir »). Le disque est sondé à chaque lecture : un fichier
    créé ou supprimé depuis la réponse change ce qui est cliquable, comme dans
    Tk au réaffichage.
    """
    if not text or not any(mark in text for mark in _PATH_MARKS):
        return []
    seen = set()
    paths = []
    for match in find_existing_paths(text):
        if match.text in seen:
            continue
        seen.add(match.text)
        paths.append({"text": match.text, "path": match.path, "dir": os.path.isdir(match.path)})
    return paths


# Nom de fichier cité seul : collé à une lettre ou un chiffre des écritures à espaces
# (latin, grec, cyrillique), il est le bout d'un autre mot (« MonRapport.docx ») ;
# même règle que pour les noms de la Mémoire (_WORD_CHARS de core/memory_documents.py)
_NAME_WORD = "0-9A-Za-z_À-ɏͰ-ϿЀ-ӿḀ-ỿ"
# Fichiers de la conversation nommés dans une réponse, rendus cliquables, au plus
_MAX_NAMED_FILES = 40


def _file_name_pattern(name: str) -> "re.Pattern[str]":
    """Un nom de fichier entier, casse ignorée : ni dans un chemin, ni dans un autre nom."""
    return re.compile(rf"(?<![{_NAME_WORD}./\\-]){re.escape(name)}"
                      rf"(?![{_NAME_WORD}-]|\.[{_NAME_WORD}])", re.IGNORECASE)


def named_file_links(text: str, files: Dict[str, str]) -> List[Dict[str, Any]]:
    """Fichiers de la conversation qu'une réponse nomme sans leur chemin (« rapport.docx »).

    Pièces jointes, documents et images produits : la fenêtre les rend
    cliquables comme un chemin cité (volet d'aperçu). « name » lui dit de ne
    les trouver qu'entiers, comme les noms de la Mémoire.

    Args:
        files: nom du fichier en minuscules → son chemin (le plus récent)

    Returns:
        [{"text": tel qu'écrit, "path", "dir": False, "name": True}], un par graphie
    """
    if not text or not files:
        return []
    lowered = text.lower()
    links: List[Dict[str, Any]] = []
    seen = set()
    for name, path in files.items():
        if name not in lowered:
            continue
        found = [match.group(0) for match in _file_name_pattern(name).finditer(text)]
        if not found or not os.path.isfile(path):
            continue
        for shown in found:
            if shown not in seen:
                seen.add(shown)
                links.append({"text": shown, "path": path, "dir": False, "name": True})
    return links[:_MAX_NAMED_FILES]


def message_files(messages: List[Dict[str, Any]]) -> Dict[str, str]:
    """Fichiers de messages par nom (minuscules) : pièces jointes, documents et
    fichiers produits, images ; le plus récent l'emporte.

    Seuls les noms avec une extension comptent : « notes » ou « Makefile »
    seraient trop souvent un simple mot de la réponse.
    """
    files: Dict[str, str] = {}
    for message in messages:
        paths = [item[0] for item in message.get("attachments") or []
                 if isinstance(item, (list, tuple)) and item and isinstance(item[0], str)]
        paths.extend(p for p in message.get("documents") or [] if isinstance(p, str))
        paths.extend(message[key] for key in ("file_path", "image_path")
                     if isinstance(message.get(key), str) and message[key])
        for path in paths:
            name = os.path.basename(path)
            stem, extension = os.path.splitext(name)
            if stem and len(extension) > 1:
                files[name.lower()] = path
    return files


def _iso(stamp: Any) -> Optional[str]:
    """Horodatage en ISO 8601, qu'il soit datetime ou chaîne (après JSON)."""
    if isinstance(stamp, datetime):
        return stamp.isoformat()
    if isinstance(stamp, str) and stamp:
        try:
            return datetime.fromisoformat(stamp).isoformat()
        except ValueError:
            return stamp
    return None


def encode_image(path: str) -> Tuple[str, int, int]:
    """Encode une image pour le modèle vision (_process_image_file de Tk).

    Returns:
        (base64 JPEG, largeur, hauteur)
    """
    from PIL import Image  # pylint: disable=import-outside-toplevel

    img = Image.open(path)
    # Normaliser pour la vision : alpha et palette, puis RGB
    if img.mode in ("RGBA", "LA"):
        alpha = img.getchannel("A")
        _alpha_min, alpha_max = alpha.getextrema()
        if alpha_max <= 5:
            # Presse-papier Windows : alpha quasi vide mais RGB utile
            img = img.convert("RGB")
        else:
            background = Image.new("RGB", img.size, (255, 255, 255))
            background.paste(img.convert("RGB"), mask=alpha)
            img = background
    elif img.mode != "RGB":
        img = img.convert("RGB")
    # 1024 px de côté au plus pour Ollama
    max_size = 1024
    if img.width > max_size or img.height > max_size:
        img.thumbnail((max_size, max_size), Image.LANCZOS)
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=92, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("utf-8"), img.width, img.height


@dataclass
class _Attachment:
    """Pièce jointe dans la zone de saisie, pas encore envoyée."""

    id: str
    path: str
    name: str
    type: str
    status: str = "ready"  # loading, ready, error
    cancel: Optional[threading.Event] = None
    image_b64: Optional[str] = None

    def view(self) -> Dict[str, Any]:
        """Vue publique (API, événements)."""
        return {"id": self.id, "path": self.path, "name": self.name,
                "type": self.type, "status": self.status}


@dataclass
class _Request:
    """Message en file d'attente, du desktop ou du mobile."""

    id: str
    source: str  # desktop, mobile
    text: str  # texte transmis au moteur (avant expansion des slash commands)
    bubble: str  # texte affiché et gardé dans l'historique
    attachments: List[Tuple[str, str]] = field(default_factory=list)
    image_path: Optional[str] = None
    image_b64: Optional[str] = None
    mid: Optional[str] = None  # repris d'un tour édité
    edit: bool = False  # nouvelle variante d'un tour (pas d'historique des commandes)
    history_query: Optional[str] = None  # entrée de l'historique des commandes
    relay_message_id: Optional[str] = None
    relay_files: List[str] = field(default_factory=list)


@dataclass
class _Turn:
    """Réponse en cours."""

    mid: str
    request: _Request
    kind: str  # chat, file, image
    reasoning: bool = False
    started: float = field(default_factory=time.time)
    # Même horloge que les relevés de fin de flux (time.time n'avance que
    # toutes les 15,6 ms sous Windows)
    started_clock: float = field(default_factory=time.perf_counter)
    text: str = ""
    tokens: int = 0
    first_token_at: Optional[float] = None
    thinking: str = ""
    thinking_started: Optional[float] = None
    thinking_ms: int = 0
    thinking_done_sent: bool = False
    tools: List[Dict[str, Any]] = field(default_factory=list)
    documents: List[str] = field(default_factory=list)
    # Skills créés ou modifiés par les outils du modèle : cartes sous la réponse
    skills: List[Dict[str, Any]] = field(default_factory=list)
    status: str = ""  # génération de fichier ou d'image : étape affichée
    filename: Optional[str] = None
    file_path: Optional[str] = None
    image_path: Optional[str] = None
    # Réponse affichée que le flux d'Ollama a coupée (_answer_cut)
    cut: bool = False


class ChatService:
    """Conversation du chat : file d'attente, pipeline du moteur, pièces jointes,
    variantes d'édition et sessions."""

    def __init__(
        self,
        engine,
        emit: EmitFn,
        *,
        config=None,
        file_processor=None,
        ui_connected: Optional[Callable[[], bool]] = None,
        on_session_change: Optional[Callable[[Optional[str]], None]] = None,
        rlhf=None,
        on_images_sent: Optional[Callable[[List[str]], None]] = None,
        on_document_stored: Optional[Callable[[str, str], None]] = None,
    ):
        """
        Args:
            engine: AIEngine (ou un moteur factice dans les tests)
            emit: collecteur d'événements (EventBus.publish)
            config: core.config.Config de l'appli (génération d'image)
            file_processor: utils.file_processor.FileProcessor (pièces jointes)
            ui_connected: vrai si une fenêtre peut répondre à une confirmation
            on_session_change: appelé avec la session courante (persistance)
            rlhf: gestionnaire des notes (core.rlhf_manager, par défaut le partagé)
            on_images_sent: appelé, après la réponse, avec les images envoyées
                dans le message (mémoire des documents de la fenêtre)
            on_document_stored: appelé (chemin, nom) quand un document joint est
                rangé dans la mémoire : la fenêtre garde la copie de son fichier,
                pour l'aperçu de l'onglet Documents
        """
        self._engine = engine
        self._emit_fn = emit
        self._config = config
        self._file_processor = file_processor
        self._ui_connected = ui_connected or (lambda: False)
        self._on_session_change = on_session_change
        self._rlhf_manager = rlhf
        self._on_images_sent = on_images_sent
        self._on_document_stored = on_document_stored

        # État et émission sous le même verrou : l'état renvoyé par snapshot()
        # contient exactement les événements de seq inférieur ou égal au sien
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        # Une seule opération lourde à la fois : réponse, chargement de session…
        self._op_lock = threading.Lock()
        self._last_seq = 0

        self._history: List[Dict[str, Any]] = []
        self._branches: Dict[str, Dict[str, Any]] = {}
        self._session_id: Optional[str] = None
        self._session_name: Optional[str] = None

        self._attachments: List[_Attachment] = []
        # Documents chargés en mémoire par une pièce jointe pas encore envoyée :
        # la retirer les oublie (cf. _forget_if_unused)
        self._introduced: set = set()

        self._queue: deque = deque()
        self._pending: Optional[_Request] = None  # sorti de la file, pas encore commencé
        self._active: Optional[_Request] = None
        self._answering = False  # réponse en cours (puis sauvegarde de la session)
        self._turn: Optional[_Turn] = None
        self._interrupted = False
        self._confirm: Optional[Dict[str, Any]] = None

        self._closed = False
        self._worker: Optional[threading.Thread] = None
        # Lecture d'avance du prompt système du chat (_prime_prompt)
        self._priming: Optional[threading.Thread] = None
        self._bridge = None
        self._bridge_watch: Optional[threading.Thread] = None
        # ComfyUI lancé pour la génération d'image (installation automatique)
        self._comfyui = None
        self._fallback_prompt_library = None
        # Dernier état enregistré : (session, empreinte du contenu)
        self._saved: Optional[Tuple[str, str]] = None

    # ── Cycle de vie ────────────────────────────────────────────────────────

    def start(self) -> None:
        """Démarre le fil qui traite la file d'attente."""
        if self._worker is not None:
            return
        self._worker = threading.Thread(target=self._worker_loop, name="chat-worker", daemon=True)
        self._worker.start()
        self._prime_prompt()

    def prime_prompt(self) -> None:
        """Relit d'avance le prompt système du chat, ses outils ayant changé
        (serveur MCP connecté ou arrêté depuis le menu MCP)."""
        if not self._closed:
            self._prime_prompt()

    def _prime_prompt(self) -> None:
        """Fait lire d'avance au modèle le prompt système du chat, en arrière-plan
        (AIEngine.prime_chat_prompt) : au démarrage et à chaque nouvelle conversation,
        pour que le premier message n'attende pas cette lecture."""
        prime = getattr(self._engine, "prime_chat_prompt", None)
        if not callable(prime) or (self._priming is not None and self._priming.is_alive()):
            return

        def run() -> None:
            try:
                prime()
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Lecture d'avance du prompt du chat : %s", exc)

        self._priming = threading.Thread(target=run, name="chat-prime", daemon=True)
        self._priming.start()

    def close(self) -> None:
        """Arrête la réponse en cours, le fil de la file d'attente, ComfyUI et les
        serveurs MCP externes."""
        with self._cond:
            self._closed = True
            self._interrupted = True
            self._resolve_confirm(False)
            self._cond.notify_all()
        self.detach_bridge()
        # Lancé sans fenêtre, il garderait son modèle en mémoire après l'appli
        if self._comfyui is not None:
            self._comfyui.stop()
        # Serveurs MCP de config.yaml (processus lancés par npx ou uvx)
        mcp_manager = getattr(self._engine, "mcp_manager", None)
        disconnect = getattr(mcp_manager, "disconnect_all_sync", None)
        if callable(disconnect):
            disconnect(timeout=5.0)

    # ── Émission ────────────────────────────────────────────────────────────

    def _emit(self, event_type: str, payload: Optional[Dict[str, Any]] = None,
              message_id: Optional[str] = None) -> None:
        """Publie un événement de la conversation courante (verrou d'état tenu)."""
        with self._lock:
            try:
                event = self._emit_fn(
                    event_type, payload or {},
                    conversation_id=self._session_id, message_id=message_id,
                )
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Émission de %s impossible : %s", event_type, exc)
                return
            if isinstance(event, dict) and isinstance(event.get("seq"), int):
                self._last_seq = event["seq"]

    def _notify(self, level: str, message: str) -> None:
        self._emit("notification", {"level": level, "message": message})

    # ── Accès au moteur ─────────────────────────────────────────────────────

    def _local_ai(self):
        return getattr(self._engine, "local_ai", None)

    def _llm(self):
        """LocalLLM du moteur (historique de conversation du modèle)."""
        local_ai = self._local_ai()
        return getattr(local_ai, "local_llm", None) if local_ai is not None else None

    def _sessions(self):
        return getattr(self._engine, "session_manager", None)

    def _prompt_library(self):
        """Bibliothèque de prompts du moteur, sinon une instance locale (Tk)."""
        lib = getattr(self._engine, "prompt_library", None)
        if lib is not None:
            return lib
        if self._fallback_prompt_library is None:
            try:
                from core.prompt_library import PromptLibrary  # pylint: disable=import-outside-toplevel
                self._fallback_prompt_library = PromptLibrary()
            except Exception:  # pylint: disable=broad-except
                self._fallback_prompt_library = None
        return self._fallback_prompt_library

    # ── État ────────────────────────────────────────────────────────────────

    def _busy(self) -> bool:
        return bool(self._answering or self._pending or self._queue)

    @contextmanager
    def _exclusive(self):
        """Opération sur la conversation (édition, session…), refusée pendant une réponse.

        Après une réponse, le fil de la file garde la main le temps d'enregistrer
        la session : l'opération l'attend, quelques millisecondes.
        """
        with self._lock:
            if self._busy():
                raise ChatError(tr(BUSY_MESSAGE))
        if not self._op_lock.acquire(timeout=5):
            raise ChatError(tr(BUSY_MESSAGE))
        try:
            with self._lock:
                if self._busy():
                    raise ChatError(tr(BUSY_MESSAGE))
                yield
        finally:
            self._op_lock.release()

    @property
    def busy(self) -> bool:
        """Vrai pendant une réponse ou s'il reste des messages en file."""
        with self._lock:
            return self._busy()

    @property
    def session_id(self) -> Optional[str]:
        """Session courante (None avant le premier message)."""
        with self._lock:
            return self._session_id

    def snapshot(self) -> Dict[str, Any]:
        """État complet de la conversation, pour la fenêtre (GET /api/conversation)."""
        index = self._memory_index()
        with self._lock:
            files = message_files(self._history)
            messages = [self._view_entry(entry, index, files) for entry in self._history]
            return {
                "conversation_id": self._session_id,
                "name": self._session_name,
                "seq": self._last_seq,
                "messages": messages,
                "branches": {
                    mid: {"count": len(branch.get("versions", [])),
                          "current": branch.get("current", 0)}
                    for mid, branch in self._branches.items()
                    if len(branch.get("versions", [])) > 1
                },
                "active": self._view_turn(),
                "queue": self._queue_view(),
                "attachments": [att.view() for att in self._attachments],
                "confirm": self._confirm_view(),
                "busy": self._busy(),
            }

    def _memory_index(self) -> List[Dict[str, Any]]:
        """Documents de la mémoire (onglet Documents), pour rendre cliquables ceux
        qu'une réponse cite ; [] sans mémoire."""
        try:
            store = self._engine.get_memory_store()
            return list(store.document_index()) if store is not None else []
        except Exception:  # pylint: disable=broad-except
            return []

    @staticmethod
    def _view_entry(entry: Dict[str, Any],
                    index: Optional[List[Dict[str, Any]]] = None,
                    files: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """Message de l'historique vu par la fenêtre.

        Args:
            index: documents de la mémoire (_memory_index), pour les rendre
                cliquables dans les réponses
            files: fichiers de la conversation par nom (message_files), rendus
                cliquables quand une réponse les nomme
        """
        attachments = []
        for item in entry.get("attachments") or []:
            if isinstance(item, (list, tuple)) and item and isinstance(item[0], str):
                file_type = item[1] if len(item) > 1 else (file_type_for(item[0]) or "Code")
                attachments.append({"path": item[0], "name": display_name(item[0]),
                                    "type": file_type})
        view = {
            "mid": entry.get("mid"),
            "role": "user" if entry.get("is_user") else "assistant",
            "text": entry.get("text", ""),
            "timestamp": _iso(entry.get("timestamp")),
            "type": entry.get("type", "text"),
            "attachments": attachments,
            "image_path": entry.get("image_path"),
        }
        for key in ("source", "thinking", "thinking_ms", "tool_calls", "documents",
                    "file_path", "interrupted", "error", "duration_ms", "tokens_per_s",
                    "rating", "memory_near", "skills"):
            if entry.get(key) not in (None, "", [], False):
                view[key] = entry[key]
        if not entry.get("is_user"):
            paths = answer_paths(view["text"]) + named_file_links(view["text"], files or {})
            if paths:
                view["paths"] = paths
            memory = memory_links(view["text"], index or [])
            if memory:
                view["memory"] = memory
        return view

    def _answer_links(self, text: str) -> List[Dict[str, Any]]:
        """Chemins cités dans une réponse, et fichiers de la conversation qu'elle
        nomme (verrou tenu)."""
        return answer_paths(text) + named_file_links(text, message_files(self._history))

    def _view_turn(self) -> Optional[Dict[str, Any]]:
        turn = self._turn
        if turn is None:
            return None
        return {
            "request_id": turn.request.id,
            "mid": turn.mid,
            "kind": turn.kind,
            "source": turn.request.source,
            "reasoning": turn.reasoning,
            "text": turn.text,
            "thinking": turn.thinking,
            "tools": [dict(tool) for tool in turn.tools],
            "documents": list(turn.documents),
            "skills": [dict(skill) for skill in turn.skills],
            "status": turn.status,
            "filename": turn.filename,
            "started_at": datetime.fromtimestamp(turn.started).isoformat(),
        }

    def _queue_view(self) -> List[Dict[str, Any]]:
        return [
            {"request_id": req.id, "source": req.source, "text": req.bubble}
            for req in self._queue
        ]

    def _confirm_view(self) -> Optional[Dict[str, Any]]:
        if not self._confirm:
            return None
        if self._confirm.get("view"):
            return dict(self._confirm["view"])  # outil MCP (_confirm_tool)
        path = self._confirm["path"]
        return {"confirm_id": self._confirm["id"], "kind": "delete_file", "path": path,
                "name": os.path.basename(path)}

    # ── Envoi et file d'attente ─────────────────────────────────────────────

    def send(
        self,
        text: str,
        attachment_ids: Optional[List[str]] = None,
        *,
        edit_mid: Optional[str] = None,
        regenerate: bool = False,
    ) -> str:
        """Envoie un message du desktop (ou une nouvelle version d'un tour).

        Args:
            text: message saisi
            attachment_ids: pièces jointes à envoyer (None : toutes celles en attente)
            edit_mid: tour modifié (mid du message de l'utilisateur)
            regenerate: nouvelle variante du même texte

        Returns:
            Identifiant de la requête

        Raises:
            ChatError: message vide, pièce jointe en lecture, tour introuvable…
        """
        if edit_mid:
            return self._edit(edit_mid, text, regenerate)
        message = (text or "").strip()
        if not message:
            raise ChatError(tr("chat.emptyMessage"))
        with self._cond:
            if self._closed:
                raise ChatError(tr("chat.stopped"))
            selected = self._select_attachments(attachment_ids)
            loading = [att for att in selected if att.status == "loading"]
            if loading:
                # Sinon la question part sans le contenu du fichier
                raise ChatError(tr("chat.attachmentLoading", count=len(loading)))
            # Une pièce jointe illisible reste citée dans le message, comme dans Tk
            files = [(att.path, att.type) for att in selected]
            images = [att for att in selected if att.type == "Image" and att.image_b64]
            image = images[-1] if images else None
            request = _Request(
                id=uuid4().hex,
                source="desktop",
                text=message,
                bubble=bubble_text(message, files),
                attachments=files,
                image_path=image.path if image else None,
                image_b64=image.image_b64 if image else None,
                history_query=message,
            )
            self._consume_attachments(selected)
            self._enqueue(request)
        return request.id

    def _enqueue(self, request: _Request) -> None:
        """Ajoute une requête à la file (verrou tenu)."""
        self._queue.append(request)
        self._emit("queue.updated", {"items": self._queue_view()})
        self._cond.notify_all()

    def cancel(self, request_id: str) -> bool:
        """Retire un message encore en file d'attente."""
        with self._cond:
            for request in list(self._queue):
                if request.id == request_id:
                    self._queue.remove(request)
                    self._emit("queue.updated", {"items": self._queue_view()})
                    self._relay_submit_response(request, tr(INTERRUPTED_EMPTY))
                    return True
        return False

    def stop(self) -> bool:
        """Arrête la réponse en cours (bouton Stop, Échap). Vrai s'il y en avait une."""
        with self._lock:
            if self._active is None:
                return False
            self._interrupted = True
            self._resolve_confirm(False)
            return True

    def _is_stale(self, request: _Request) -> bool:
        """Vrai si la réponse à `request` doit s'arrêter (Stop, autre requête)."""
        return self._interrupted or self._active is not request

    def _worker_loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._closed:
                    self._cond.wait()
                if self._closed:
                    return
                request = self._queue.popleft()
                self._pending = request
                self._emit("queue.updated", {"items": self._queue_view()})
            with self._op_lock:
                try:
                    self._process(request)
                except Exception:  # pylint: disable=broad-except
                    logger.error("Requête %s en échec :\n%s", request.id, traceback.format_exc())
                finally:
                    with self._lock:
                        self._active = None
                        self._pending = None
                        self._turn = None

    # ── Traitement d'une requête ────────────────────────────────────────────

    def _process(self, request: _Request) -> None:
        with self._lock:
            self._pending = None
            self._active = request
            self._answering = True
            self._interrupted = False
            self._add_user_entry(request)

        try:
            if not request.edit:
                history = getattr(self._engine, "command_history", None)
                if history is not None:
                    try:
                        history.add(query=request.history_query or "")
                    except Exception:  # pylint: disable=broad-except
                        pass

            if request.source == "mobile":
                self._prepare_relay_attachments(request)

            self._answer(request)
        finally:
            with self._lock:
                self._answering = False
        self._save_current()
        self._report_images(request)

    def _report_images(self, request: _Request) -> None:
        """Images envoyées avec le message (PC ou mobile) : signalées une fois la
        réponse finie, pour la mémoire des documents (on_images_sent)."""
        if self._on_images_sent is None:
            return
        images = [path for path, file_type in request.attachments
                  if file_type == "Image" and path and os.path.isfile(path)]
        if not images:
            return
        try:
            self._on_images_sent(images)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Images envoyées non signalées à la mémoire : %s", exc)

    def _add_user_entry(self, request: _Request) -> None:
        """Message de l'utilisateur dans l'historique (verrou tenu)."""
        if self._session_id is None:
            self._create_session(request.bubble)
        mid = request.mid or uuid4().hex
        request.mid = mid
        entry = {
            "text": request.bubble,
            "is_user": True,
            "timestamp": datetime.now(),
            "type": "text",
            "attachments": [list(item) for item in request.attachments],
            "image_path": request.image_path,
            "mid": mid,
        }
        if request.source == "mobile":
            entry["source"] = "mobile"
        self._history.append(entry)
        self._emit("message.user", {
            "mid": mid,
            "request_id": request.id,
            "text": request.bubble,
            "source": request.source,
            "timestamp": _iso(entry["timestamp"]),
            "attachments": self._view_entry(entry)["attachments"],
            "image_path": request.image_path,
        }, message_id=mid)

    def _answer(self, request: _Request) -> None:
        """Pipeline de quel_handle_message_with_id : mêmes appels, même ordre."""
        # Slash commands : « /commande arguments » → prompt détaillé ; le
        # message affiché garde la commande courte
        try:
            user_text = self._expand_slash_command(request.text)
        except MCPPromptError as exc:
            command = (request.text or "").split()[0]
            error = (tr("mcp.promptMissing", command=command, names=", ".join(exc.missing))
                     if exc.missing else tr("mcp.promptFailed", command=command, error=str(exc)))
            self._finish_turn(self._begin_turn(request, "chat"), error=error)
            return

        # Documents injectés : ceux joints à la conversation affichée
        self._sync_visible_documents()
        # Fichiers joints : un skill créé ou modifié par ce message les range chez lui
        self._sync_skill_attachments(request)

        # « génère un fichier calcul.py » : un fichier de code. « Crée un fichier
        # PDF… » est un document : la réponse normale l'écrit avec l'outil
        # generate_document, comme « rédige un document PDF » (le générateur de
        # code en faisait un script Python)
        if is_code_file_request(user_text):
            self._generate_file(request, user_text)
            return

        try:
            is_image_request = self._engine.is_image_generation_request(user_text)
        except Exception:  # pylint: disable=broad-except
            is_image_request = False
        if is_image_request:
            self._generate_image(request, user_text)
            return

        self._stream_answer(request, user_text)

    def _expand_slash_command(self, text: str) -> str:
        """Étend « /commande arguments » via la bibliothèque de prompts, puis les
        skills (« /nom-du-skill demande » → « Avec le skill nom : demande »),
        puis les prompts des serveurs MCP (« /serveur:prompt arguments »).

        Raises:
            MCPPromptError: prompt MCP impossible à dérouler (argument requis absent,
                erreur du serveur).
        """
        if not text or not text.lstrip().startswith("/"):
            return text
        lib = self._prompt_library()
        if lib is not None:
            try:
                expanded = lib.expand(text)
            except Exception:  # pylint: disable=broad-except
                expanded = None
            if expanded:
                return expanded
        try:
            expanded = expand_skill_command(text, skill_library())
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Commande de skill non déroulée : %s", exc)
            expanded = None
        if expanded:
            return expanded
        expand_prompt = getattr(getattr(self._engine, "mcp_manager", None), "expand_prompt", None)
        if callable(expand_prompt):
            expanded = expand_prompt(text)
            if expanded:
                return expanded
        return text

    def _sync_visible_documents(self) -> None:
        """Déclare au moteur les pièces jointes de la conversation affichée.

        Un fichier joint dans une variante d'édition abandonnée ne doit plus
        être injecté (cf. AIEngine.set_visible_documents).
        """
        engine = self._engine
        if not hasattr(engine, "set_visible_documents"):
            return
        names = set()
        paths = []
        with self._lock:
            messages = list(self._history)
        for msg in messages:
            for item in msg.get("attachments") or []:
                # (path, type) en mémoire, [path, type] après un aller-retour JSON
                if not isinstance(item, (list, tuple)) or not item:
                    continue
                path = item[0]
                if isinstance(path, str) and path:
                    names.add(os.path.basename(path))
                    paths.append(path)
        engine.set_visible_documents(names)
        # edit_document ouvre le vrai fichier : il lui faut le chemin
        if hasattr(engine, "set_attached_documents"):
            engine.set_attached_documents(paths)

    def _sync_skill_attachments(self, request: _Request) -> None:
        """Déclare au moteur les fichiers joints au message et à la conversation
        (chemin, nom affiché) : create_skill et update_skill les rangent dans le
        skill (core/skill_tools.Attachments)."""
        engine = self._engine
        if not hasattr(engine, "set_skill_attachments"):
            return
        message = [(path, display_name(path)) for path, _type in request.attachments
                   if isinstance(path, str) and path]
        conversation = []
        with self._lock:
            entries = list(self._history)
        for entry in entries:
            for item in entry.get("attachments") or []:
                if isinstance(item, (list, tuple)) and item and isinstance(item[0], str) \
                        and item[0]:
                    conversation.append((item[0], display_name(item[0])))
        engine.set_skill_attachments(message, conversation)

    # ── Réponse en streaming ────────────────────────────────────────────────

    def _begin_turn(self, request: _Request, kind: str, reasoning: bool = False,
                    filename: Optional[str] = None, status: str = "") -> _Turn:
        with self._lock:
            turn = _Turn(mid=uuid4().hex, request=request, kind=kind, reasoning=reasoning,
                         filename=filename, status=status)
            self._turn = turn
            self._emit("assistant.start", {
                "mid": turn.mid, "request_id": request.id, "kind": kind,
                "reasoning": reasoning, "filename": filename,
            }, message_id=turn.mid)
            return turn

    def _stream_answer(self, request: _Request, user_text: str) -> None:
        engine = self._engine
        turn: Optional[_Turn] = None
        error: Optional[str] = None
        try:
            image_b64 = request.image_b64
            # Même évaluation que Tk : Ollama joignable, requête complexe, puis
            # requête conversationnelle (bloc « Réflexion » ou non)
            is_complex = (
                engine.is_ollama_active()
                and engine.is_complex_query(user_text)
                and not image_b64
            )
            is_conversational = (
                hasattr(engine, "is_conversational")
                and engine.is_conversational(user_text)
            )
            show_reasoning = not is_conversational and is_complex
            turn = self._begin_turn(request, "chat", reasoning=bool(show_reasoning))

            response = engine.process_query_stream(
                user_text,
                on_token=lambda token: self._on_token(turn, token),
                on_tool_call=lambda name, args: self._on_tool_call(turn, name, args),
                on_thinking_token=(
                    (lambda token: self._on_thinking_token(turn, token))
                    if show_reasoning else None
                ),
                on_thinking_complete=(
                    (lambda: self._on_thinking_complete(turn)) if show_reasoning else None
                ),
                image_base64=image_b64,
                is_interrupted_callback=lambda: self._is_stale(request),
                on_delete_confirm=lambda path: self._confirm_delete(request, path),
                on_tool_confirm=lambda info, args: self._confirm_tool(request, info, args),
                on_document=lambda path: self._on_document(turn, path),
                on_tool_result=lambda name, args, result: self._on_tool_result(
                    turn, name, args, result),
                on_skill=lambda action, skill: self._on_skill(turn, action, skill),
                # Une commande « /… » déroulée : la mémoire ne lit pas le prompt de
                # la bibliothèque comme si c'étaient ses mots
                memory_text=None if user_text == request.text else "",
            )
            # Réponse non streamée (repli sans Ollama) : affichée d'un bloc
            if not self._is_stale(request) and not turn.text and response:
                self._on_token(turn, response)
            # Réponse affichée que le flux d'Ollama a coupée : rangée comme
            # interrompue (LocalLLM.record_cut_answer), montrée comme telle
            turn.cut = self._answer_cut(turn)
        except Exception as exc:  # pylint: disable=broad-except
            logger.error("Réponse en échec :\n%s", traceback.format_exc())
            error = tr("chat.aiError", error=exc)
            if turn is None:
                turn = self._begin_turn(request, "chat")
        self._finish_turn(turn, error=error)

    def _answer_cut(self, turn: _Turn) -> bool:
        """Vrai si la réponse affichée de ce tour a été coupée par Ollama
        (flux sans « done », {"error": …} ou exception après un début affiché)."""
        cut_at = getattr(self._llm(), "last_cut_at", None)
        return (bool(turn.text) and isinstance(cut_at, float)
                and cut_at >= turn.started_clock)

    def _on_token(self, turn: _Turn, token: str) -> bool:
        request = turn.request
        with self._lock:
            if self._is_stale(request):
                return False
            if turn.first_token_at is None:
                turn.first_token_at = time.time()
            turn.text += token
            turn.tokens += 1
            self._emit("assistant.token", {"text": token}, message_id=turn.mid)
            text = turn.text
        # Le bridge limite lui-même la cadence des envois au mobile
        if request.source == "mobile" and self._bridge_active():
            try:
                self._bridge.submit_ai_chunk(text, message_id=request.relay_message_id)
            except Exception:  # pylint: disable=broad-except
                pass
        return True

    def _on_tool_call(self, turn: _Turn, tool_name: str, args: Dict[str, Any]) -> None:
        label = tool_label(tool_name, args or {}, getattr(self._engine, "mcp_manager", None))
        logger.info("[MCP] %s", label)
        with self._lock:
            if self._is_stale(turn.request):
                return
            before = turn.text
            if tool_name == "synthesis":
                # La synthèse commence un nouveau paragraphe
                if turn.text:
                    turn.text = turn.text.rstrip("\n") + "\n\n"
            elif turn.text.endswith("\n"):
                # L'indicateur d'outil suit directement le texte
                turn.text = turn.text.rstrip("\n")
            if turn.text != before:
                self._emit("assistant.sync", {"text": turn.text}, message_id=turn.mid)
            # Position de l'appel dans le texte : la fenêtre l'affiche à sa place,
            # en direct comme à la réouverture de la session
            at = len(turn.text)
            turn.tools.append({"name": tool_name, "label": label, "at": at})
            self._emit("tool.call", {"name": tool_name, "label": label,
                                     "args": _short_args(args), "at": at},
                       message_id=turn.mid)

    def _on_tool_result(self, turn: _Turn, tool_name: str, _args: Dict[str, Any],
                        result: Any) -> None:
        summary = _tool_summary(tool_name, result)
        with self._lock:
            if self._is_stale(turn.request):
                return
            for tool in reversed(turn.tools):
                if tool["name"] == tool_name and "ok" not in tool:
                    tool.update(summary)
                    break
            self._emit("tool.result", {"name": tool_name, **summary}, message_id=turn.mid)

    def _on_thinking_token(self, turn: _Turn, token: str) -> bool:
        with self._lock:
            if self._is_stale(turn.request):
                return False
            if turn.thinking_started is None:
                turn.thinking_started = time.time()
            turn.thinking += token
            self._emit("assistant.thinking", {"text": token}, message_id=turn.mid)
            return True

    def _on_thinking_complete(self, turn: _Turn) -> None:
        with self._lock:
            # Appelé à la fin de chaque passe (« Analyse », « Synthèse ») et
            # encore à la fin du traitement : une seule fin par passe
            if turn.thinking_started is None and turn.thinking_done_sent:
                return
            if turn.thinking_started is not None:
                turn.thinking_ms += int((time.time() - turn.thinking_started) * 1000)
                turn.thinking_started = None
            turn.thinking_done_sent = True
            self._emit("assistant.thinking_done", {"duration_ms": turn.thinking_ms},
                       message_id=turn.mid)

    def _on_document(self, turn: _Turn, path: str) -> None:
        request = turn.request
        with self._lock:
            if self._active is not request or not path or path in turn.documents:
                return
            turn.documents.append(path)
            self._emit("document.created", {"path": path, "name": os.path.basename(path)},
                       message_id=turn.mid)
        # Mobile : aperçu et fichier envoyés chiffrés, comme une image générée
        if request.source == "mobile" and self._bridge_active():
            try:
                self._bridge.submit_ai_document(path, message_id=request.relay_message_id)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Envoi du document au mobile échoué : %s", exc)

    def _on_skill(self, turn: _Turn, action: str, skill: Dict[str, Any]) -> None:
        """Un outil du modèle a créé, modifié ou supprimé un skill : la carte du skill
        sous la réponse (fenêtre seulement : le téléphone et VS Code n'ont que le
        texte de la réponse). Un skill créé puis modifié dans la même réponse
        garde une carte, « créé » ; un skill supprimé perd la sienne."""
        skill_id = str(skill.get("id") or "")
        if not skill_id:
            return
        with self._lock:
            if self._is_stale(turn.request):
                return
            previous = next((item for item in turn.skills if item["id"] == skill_id), None)
            if action == "deleted":
                if previous is None:
                    return
                turn.skills.remove(previous)
            else:
                card = {"id": skill_id, "name": str(skill.get("name") or ""),
                        "description": str(skill.get("description") or ""),
                        "action": "created" if previous and previous["action"] == "created"
                        else action}
                if previous is None:
                    turn.skills.append(card)
                else:
                    turn.skills[turn.skills.index(previous)] = card
            self._emit("skill.saved", {"skills": [dict(item) for item in turn.skills]},
                       message_id=turn.mid)

    def _confirm_delete(self, request: _Request, path: str) -> bool:
        """Demande à la fenêtre de confirmer une suppression (fil du moteur bloqué)."""
        confirm_id = uuid4().hex
        done = threading.Event()
        with self._lock:
            self._confirm = {"id": confirm_id, "path": path, "event": done, "accepted": False}
            self._emit("confirm.request", self._confirm_view())
        # Sans fenêtre pour répondre, la suppression est refusée
        while not done.wait(0.2):
            if self._is_stale(request) or not self._ui_connected():
                with self._lock:
                    self._resolve_confirm(False)
                break
        with self._lock:
            accepted = bool(self._confirm and self._confirm["id"] == confirm_id
                            and self._confirm["accepted"])
            if self._confirm and self._confirm["id"] == confirm_id:
                self._confirm = None
            self._emit("confirm.closed", {"confirm_id": confirm_id, "accepted": accepted})
        return accepted

    def _confirm_tool(self, request: _Request, info: Dict[str, Any],
                      arguments: Dict[str, Any]) -> str:
        """Accord avant un outil de serveur MCP qui peut modifier quelque chose, avant
        la suppression d'un skill (info["kind"] « delete_skill » : title est le nom du
        skill, description la sienne), avant le lancement d'un script d'un skill
        (« run_skill_script » : title le skill, tool le script, arguments ses args,
        review ses fichiers comparés à ceux que l'utilisateur a validés,
        skill_tools.script_review_view), ou avant la modification d'un skill
        (« update_skill » : title le skill, preview ce qui change,
        skill_tools.change_preview). Aperçu et revue sont transmis tels quels.

        Demandé à la fenêtre et, pour un message du téléphone, au téléphone : la
        première réponse l'emporte. Renvoie « once », « always » (outil toujours
        autorisé) ou « deny » ; sans personne pour répondre, ou après
        _CONFIRM_TIMEOUT s, c'est un refus.
        """
        confirm_id = uuid4().hex
        done = threading.Event()
        mobile = request.source == "mobile" and self._bridge_active()
        kind = info.get("kind") if info.get("kind") in _SKILL_CONFIRMS else "mcp_tool"
        view = {
            "confirm_id": confirm_id,
            "kind": kind,
            "name": str(info.get("title") or "") if kind in _SKILL_CONFIRMS else None,
            "server": str(info.get("server") or ""),
            "tool": str(info.get("tool") or ""),
            "title": info.get("title") or None,
            "description": _tool_description(info.get("description")),
            "destructive": bool(info.get("destructive")),
            "arguments": _short_args(arguments),
            "source": "mobile" if mobile else None,
        }
        if kind == "update_skill" and isinstance(info.get("preview"), dict):
            view["preview"] = info["preview"]
        if kind == "run_skill_script" and isinstance(info.get("review"), dict):
            view["review"] = info["review"]
        with self._lock:
            self._confirm = {"id": confirm_id, "event": done, "accepted": False,
                             "remember": False, "view": view}
            self._emit("confirm.request", view)
        bridge = self._bridge
        if mobile:
            self._bridge_call(bridge, "submit_confirm", view, request.relay_message_id)
        deadline = time.monotonic() + _CONFIRM_TIMEOUT
        while not done.wait(0.2):
            phone = mobile and self._bridge_active()
            if (self._is_stale(request) or time.monotonic() > deadline
                    or not (self._ui_connected() or phone)):
                with self._lock:
                    self._resolve_confirm(False)
                break
        with self._lock:
            entry = self._confirm if self._confirm and self._confirm["id"] == confirm_id else None
            accepted = bool(entry and entry["accepted"])
            remember = bool(entry and entry.get("remember"))
            if entry is not None:
                self._confirm = None
            self._emit("confirm.closed", {"confirm_id": confirm_id, "accepted": accepted})
        if mobile:
            self._bridge_call(bridge, "submit_confirm_closed", confirm_id, accepted)
        if not accepted:
            return "deny"
        return "always" if remember else "once"

    @staticmethod
    def _bridge_call(bridge: Any, method: str, *args: Any) -> None:
        """Appel au bridge du Relay, s'il connaît cette méthode (sans jamais lever)."""
        call = getattr(bridge, method, None)
        if callable(call):
            try:
                call(*args)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Bridge du Relay (%s) : %s", method, exc)

    def confirm(self, confirm_id: str, accepted: bool, remember: bool = False) -> bool:
        """Réponse de la fenêtre (ou du téléphone) à une demande de confirmation.

        remember : outil MCP « toujours autorisé » (avec accepted).
        """
        with self._lock:
            if not self._confirm or self._confirm["id"] != confirm_id:
                return False
            self._confirm["accepted"] = bool(accepted)
            self._confirm["remember"] = bool(accepted and remember)
            self._confirm["event"].set()
            return True

    def _resolve_confirm(self, accepted: bool) -> None:
        """Répond d'office à la confirmation en attente (verrou tenu)."""
        if self._confirm:
            self._confirm["accepted"] = accepted
            self._confirm["event"].set()

    def _finish_turn(self, turn: _Turn, error: Optional[str] = None,
                     entry_type: str = "text") -> None:
        """Range la réponse dans l'historique et l'annonce (fin, arrêt ou échec)."""
        request = turn.request
        index = self._memory_index()
        with self._lock:
            # Stop, ou réponse affichée coupée par Ollama (_answer_cut)
            interrupted = (self._interrupted or turn.cut) and not error
            text = turn.text or (error or "")
            # Dossier de la Mémoire au nom proche de celui de la question (« mon dossier
            # onedrive »), que la réponse ne cite pas : la fenêtre le signale sous elle
            near = (unmentioned_near_folders(request.text, text, index)
                    if text and not error else [])
            now = time.time()
            duration_ms = int((now - turn.started) * 1000)
            tokens_per_s = self._ollama_tokens_per_s(turn) if text and not error else None
            if tokens_per_s is None and turn.first_token_at and turn.tokens > 1:
                span = now - turn.first_token_at
                if span > 0.2:
                    # Repli : un fragment streamé par Ollama correspond à un jeton
                    tokens_per_s = round(turn.tokens / span, 1)
            if turn.thinking_started is not None:
                turn.thinking_ms += int((now - turn.thinking_started) * 1000)
                turn.thinking_started = None
            if text:
                entry = {
                    "text": text,
                    "is_user": False,
                    "timestamp": datetime.now(),
                    "type": entry_type,
                    "attachments": [],
                    "image_path": turn.image_path,
                    "mid": turn.mid,
                    "duration_ms": duration_ms,
                }
                if turn.thinking:
                    entry["thinking"] = turn.thinking
                    entry["thinking_ms"] = turn.thinking_ms
                if turn.tools:
                    entry["tool_calls"] = [dict(tool) for tool in turn.tools
                                           if tool["name"] != "synthesis"]
                if turn.documents:
                    entry["documents"] = list(turn.documents)
                if turn.skills:
                    entry["skills"] = [dict(skill) for skill in turn.skills]
                if near:
                    entry["memory_near"] = near
                if turn.file_path:
                    entry["file_path"] = turn.file_path
                if tokens_per_s:
                    entry["tokens_per_s"] = tokens_per_s
                if interrupted:
                    entry["interrupted"] = True
                    if turn.cut:
                        # Coupée par Ollama, pas par le Stop : marquée comme telle
                        # si l'historique du modèle est réaligné
                        entry["cut"] = True
                if error:
                    entry["error"] = True
                self._history.append(entry)
            # Réponse rangée : édition et sessions redeviennent possibles
            self._answering = False
            if error:
                self._emit("assistant.error", {"mid": turn.mid, "message": error},
                           message_id=turn.mid)
            elif interrupted:
                self._emit("assistant.interrupted", {
                    "mid": turn.mid, "text": text, "paths": self._answer_links(text),
                    "memory": memory_links(text, index), "memory_near": near,
                }, message_id=turn.mid)
            else:
                self._emit("assistant.done", {
                    "mid": turn.mid, "text": text, "duration_ms": duration_ms,
                    "tokens_per_s": tokens_per_s, "paths": self._answer_links(text),
                    "memory": memory_links(text, index), "memory_near": near,
                }, message_id=turn.mid)
            self._turn = None

        if request.source == "mobile":
            # Ce que la réponse a retenu ou oublié : sous sa bulle, sur le téléphone
            notes = [tool["label"] for tool in turn.tools
                     if tool.get("name") in ("remember_fact", "forget_fact")]
            if interrupted and turn.kind == "chat":
                self._relay_submit_response(
                    request, (text + "\n\n" + tr(INTERRUPTED_SUFFIX)) if text else tr(INTERRUPTED_EMPTY),
                    notes,
                )
            else:
                self._relay_submit_response(request, text or tr(INTERRUPTED_EMPTY), notes)

    def _ollama_tokens_per_s(self, turn: _Turn) -> Optional[float]:
        """Vitesse d'écriture relevée par Ollama sur le dernier flux de la réponse (D15).

        L'orchestrateur (réponses avec outils) et LocalLLM (réponses sans
        outils, réponses à une image) gardent eval_count et eval_duration du
        dernier flux lu : le plus récent pendant la réponse compte. Un relevé
        antérieur (flux interrompu, autre chemin) est ignoré.
        """
        orchestrator = getattr(self._engine, "_chat_orchestrator", None)
        candidates = [getattr(orchestrator, "last_stream_stats", None),
                      getattr(self._llm(), "last_stream_stats", None)]
        recent = [stats for stats in candidates
                  if isinstance(stats, dict) and (stats.get("at") or 0) >= turn.started_clock]
        if not recent:
            return None
        stats = max(recent, key=lambda item: item.get("at") or 0)
        count, duration = stats.get("eval_count"), stats.get("eval_duration")
        if not isinstance(count, (int, float)) or not isinstance(duration, (int, float)):
            return None
        if count <= 0 or duration <= 0:
            return None
        return round(count / (duration / 1e9), 1)

    # ── Génération de fichier ───────────────────────────────────────────────

    def _generate_file(self, request: _Request, user_text: str) -> None:
        """Branche « génération de fichier » de quel_handle_message_with_id."""
        match = _FILENAME_RE.search(user_text)
        filename = match.group(1) if match else "fichier.py"
        turn = self._begin_turn(request, "file", filename=filename,
                                status=tr("chat.fileCreating", name=filename))

        def check_interrupted():
            return self._is_stale(request)

        if check_interrupted():
            turn.text = tr("chat.fileInterrupted")
            self._finish_turn(turn, entry_type="file_generation")
            return
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                result = loop.run_until_complete(
                    self._engine.process_query(
                        user_text, is_interrupted_callback=check_interrupted
                    )
                )
            finally:
                loop.close()
        except (OSError, ValueError) as exc:
            turn.text = tr("chat.error", error=exc)
            self._finish_turn(turn, entry_type="file_generation")
            return

        if result.get("interrupted"):
            turn.text = tr("chat.fileInterrupted")
        elif result.get("type") == "file_generation" and result.get("success"):
            shown = result.get("filename") or filename
            turn.text = tr(random.choice(FILE_GENERATION_MESSAGES)) + shown
            turn.file_path = result.get("file_path")
            with self._lock:
                self._emit("file.created", {"path": turn.file_path or "", "name": shown},
                           message_id=turn.mid)
            # Le modèle se souvient du fichier créé
            llm = self._llm()
            if llm is not None and hasattr(llm, "add_to_history"):
                try:
                    llm.add_to_history("user", user_text)
                    llm.add_to_history("assistant", tr(FILE_GENERATION_HISTORY))
                except (AttributeError, TypeError) as exc:
                    logger.warning("Ajout à l'historique du modèle échoué : %s", exc)
        else:
            turn.text = tr("chat.fileError")
        self._finish_turn(turn, entry_type="file_generation")

    # ── Génération d'image ──────────────────────────────────────────────────

    def _generate_image(self, request: _Request, user_text: str) -> None:
        """_handle_image_generation_ui sans interface : progression, arrêt, image."""
        turn = self._begin_turn(request, "image", status=tr("chat.imageGenerating"))
        interrupted_text = tr("chat.imageInterrupted")

        def is_interrupted():
            return self._is_stale(request)

        def on_progress(fraction, message):
            if not message:
                return
            with self._lock:
                turn.status = message
                self._emit("image.progress", {
                    "message": message,
                    "fraction": float(fraction) if isinstance(fraction, (int, float)) else None,
                }, message_id=turn.mid)

        try:
            gen = getattr(self._engine, "image_generator", None)
            setup_error = None
            # Aucun backend : installation (1ʳᵉ fois) ou démarrage de ComfyUI
            if gen is not None and not gen.is_available():
                setup_error = self._auto_setup_image_backend(gen, on_progress, is_interrupted)
                if is_interrupted():
                    turn.text = interrupted_text
                    self._finish_turn(turn, entry_type="image_generation")
                    return
            if gen is None or not gen.is_available():
                turn.text = (
                    gen.unavailable_message() if gen is not None
                    else tr("chat.imageUnavailable")
                )
                if setup_error:
                    turn.text += "\n\n" + tr("chat.comfyuiSetupFailed", error=setup_error)
                self._finish_turn(turn, entry_type="image_generation")
                return

            prompt = self._engine.extract_image_prompt(user_text)
            result = gen.generate(prompt, on_progress=on_progress, is_interrupted=is_interrupted)
            if result.interrupted or is_interrupted():
                turn.text = interrupted_text
            elif result.success and result.image_path:
                # Le modèle sait qu'une image a été générée (« de quoi on a parlé ? »)
                self._remember_image_generation(user_text, prompt, result.image_path)
                turn.text = result.message
                turn.image_path = result.image_path
                with self._lock:
                    self._emit("image.created", {
                        "path": result.image_path, "name": os.path.basename(result.image_path),
                    }, message_id=turn.mid)
                if request.source == "mobile" and self._bridge_active():
                    try:
                        self._bridge.submit_ai_image(result.image_path,
                                                     message_id=request.relay_message_id)
                    except Exception as exc:  # pylint: disable=broad-except
                        logger.warning("Envoi de l'image au mobile échoué : %s", exc)
            else:
                turn.text = result.message
        except Exception as exc:  # pylint: disable=broad-except
            logger.error("Génération d'image en échec :\n%s", traceback.format_exc())
            turn.text = tr("chat.imageError", error=exc)
        self._finish_turn(turn, entry_type="image_generation")

    def _auto_setup_image_backend(self, gen, on_progress, is_interrupted) -> Optional[str]:
        """Installe et lance ComfyUI portable au premier usage, si activé.

        Returns:
            la raison de l'échec, pour la réponse ; None sinon (ou si non tenté)
        """
        try:
            auto = bool(self._config.get("image_generation.auto_setup", True)) \
                if self._config is not None else True
        except Exception:  # pylint: disable=broad-except
            auto = True
        if not auto:
            return None
        try:
            from models.comfyui_manager import (  # pylint: disable=import-outside-toplevel
                ComfyUISetupError, get_comfyui_manager)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("comfyui_manager indisponible : %s", exc)
            return None
        manager = get_comfyui_manager()
        if not manager.is_supported():
            return None
        self._comfyui = manager
        # Installation la 1ʳᵉ fois, puis un démarrage par session (arrêté à la fermeture)
        on_progress(None, tr("chat.imagePreparing"))
        try:
            manager.ensure_running(on_progress=on_progress, is_interrupted=is_interrupted)
        except ComfyUISetupError as exc:
            if str(exc) == "__interrupted__" or is_interrupted():
                return None
            logger.warning("Auto-setup ComfyUI échoué : %s", exc)
            return str(exc)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Auto-setup ComfyUI exception : %s", exc)
            return str(exc)
        # Le générateur passe sur l'instance ComfyUI gérée pour cette session
        try:
            gen.config.backend = "comfyui"
            gen.resolve_backend(force=True)
        except Exception:  # pylint: disable=broad-except
            pass
        return None

    def _remember_image_generation(self, user_text: str, prompt: str, image_path: str) -> None:
        """Inscrit la génération d'image dans l'historique du modèle (Tk)."""
        llm = self._llm()
        if llm is None or not hasattr(llm, "add_to_history"):
            return
        try:
            filename = os.path.basename(image_path)
            llm.add_to_history("user", user_text)
            llm.add_to_history("assistant", tr("chat.imageHistory", prompt=prompt, name=filename))
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Ajout de l'image au contexte du modèle échoué : %s", exc)

    # ── Pièces jointes ──────────────────────────────────────────────────────

    def add_attachment(self, path: str, file_type: Optional[str] = None) -> Dict[str, Any]:
        """Joint un fichier au prochain message ; un document est lu en arrière-plan.

        Un dossier joint ses fichiers (add_folder).

        Raises:
            ChatError: chemin invalide, format non supporté, image illisible,
                dossier vide ou trop gros
        """
        path = os.path.abspath(path or "")
        if os.path.isdir(path):
            return self.add_folder(path)
        if not os.path.isfile(path):
            raise ChatError(tr("chat.invalidPath", path=path))
        file_type = file_type or file_type_for(path)
        if file_type is None:
            ext = os.path.splitext(path)[1].lower() or "?"
            raise ChatError(tr("chat.unsupportedFormat", ext=ext))
        name = os.path.basename(path)
        attachment = _Attachment(id=uuid4().hex, path=path, name=name, type=file_type)

        if file_type == "Image":
            try:
                attachment.image_b64, width, height = encode_image(path)
            except Exception as exc:
                raise ChatError(tr("chat.imageProcessingError", error=exc)) from exc
            with self._lock:
                # Une seule image par message : le modèle ne reçoit que la
                # dernière (comme Tk), la nouvelle remplace donc la précédente
                replaced = [att for att in self._attachments if att.type == "Image"]
                for old in replaced:
                    self._attachments.remove(old)
                    self._emit("attachment.removed", {"id": old.id})
                self._attachments.append(attachment)
                self._emit("attachment.added", attachment.view())
                note = tr("chat.imageReplaced", name=replaced[-1].name) if replaced else ""
                self._notify("success", tr("chat.imageReady", name=name, width=width,
                                           height=height, note=note))
            return attachment.view()

        attachment.status = "loading"
        attachment.cancel = threading.Event()
        with self._lock:
            if not self._document_in_memory(name):
                # Cette pièce jointe charge le document : la retirer l'oubliera
                self._introduced.add(name)
            self._attachments.append(attachment)
            self._emit("attachment.added", attachment.view())
        threading.Thread(
            target=self._read_attachment, args=(attachment,), name="attachment", daemon=True
        ).start()
        return attachment.view()

    def add_folder(self, folder: str) -> Dict[str, Any]:
        """Joint les fichiers d'un dossier glissé dans la saisie.

        Sous-dossiers compris, sauf les cachés et ceux que l'indexation ignore
        (.git, node_modules, __pycache__…). Les images restent à part : le
        modèle n'en reçoit qu'une par message. Au-delà de
        FOLDER_ATTACHMENT_LIMIT fichiers, le dossier est refusé : « Dossiers du
        projet » l'indexe en entier et n'en donne au modèle que les passages utiles.

        Raises:
            ChatError: aucun fichier lisible, ou trop de fichiers
        """
        name = os.path.basename(os.path.normpath(folder)) or folder
        files, images = folder_attachment_files(folder)
        attachments = [self.add_attachment(path) for path in files]
        skipped = tr("chat.folderImagesSkipped", count=images) if images else ""
        self._notify("info", tr("chat.folderAttached", count=len(attachments), name=name,
                                skipped=skipped))
        return {"folder": folder, "attachments": attachments, "images_skipped": images}

    def remove_attachment(self, attachment_id: str) -> bool:
        """Retire une pièce jointe avant l'envoi : arrête sa lecture, oublie son document."""
        with self._lock:
            attachment = next((att for att in self._attachments if att.id == attachment_id), None)
            if attachment is None:
                return False
            self._attachments.remove(attachment)
            self._emit("attachment.removed", {"id": attachment_id})
            if attachment.status == "loading" and attachment.cancel is not None:
                # La lecture s'arrête avant la page suivante ; ce qu'elle a déjà
                # rangé en mémoire est oublié à sa fin (_read_attachment)
                attachment.cancel.set()
                return True
        if attachment.type != "Image":
            self._forget_if_unused(attachment.path)
        return True

    def attachments(self) -> List[Dict[str, Any]]:
        """Pièces jointes en attente."""
        with self._lock:
            return [att.view() for att in self._attachments]

    def _select_attachments(self, attachment_ids: Optional[List[str]]) -> List[_Attachment]:
        if attachment_ids is None:
            return list(self._attachments)
        by_id = {att.id: att for att in self._attachments}
        return [by_id[att_id] for att_id in attachment_ids if att_id in by_id]

    def _consume_attachments(self, selected: List[_Attachment]) -> None:
        """Pièces jointes envoyées : elles appartiennent désormais au message."""
        for attachment in selected:
            if attachment in self._attachments:
                self._attachments.remove(attachment)
                self._introduced.discard(attachment.name)
                self._emit("attachment.removed", {"id": attachment.id})

    def _read_attachment(self, attachment: _Attachment) -> None:
        """Lecture d'un document joint (process_file_background de Tk)."""
        ok, error = self._load_document(attachment.path, attachment.name, attachment.cancel)
        cancelled = attachment.cancel is not None and attachment.cancel.is_set()
        with self._lock:
            if cancelled:
                attachment.status = "error"
            elif ok:
                attachment.status = "ready"
                if attachment in self._attachments:
                    self._emit("attachment.ready", {"id": attachment.id})
                self._notify("success", tr("chat.attachmentReady", name=attachment.name))
            else:
                attachment.status = "error"
                if attachment in self._attachments:
                    self._emit("attachment.failed", {"id": attachment.id, "message": error})
                self._notify("error", tr("chat.attachmentError", name=attachment.name))
        if cancelled:
            # Retirée pendant sa lecture : ce qui est déjà en mémoire est oublié
            self._forget_if_unused(attachment.path)

    def _load_document(self, path: str, filename: str,
                       cancel: Optional[threading.Event] = None) -> Tuple[bool, str]:
        """Extrait le contenu d'un document et le range dans la mémoire du moteur.

        Returns:
            (succès, message d'erreur)
        """
        from processors.ocr import interruptible  # pylint: disable=import-outside-toplevel

        try:
            if self._file_processor is None:
                raise ValueError("Lecture des fichiers indisponible")
            # L'OCR s'arrête avant la page suivante si la pièce jointe est retirée
            with interruptible(cancel):
                result = self._file_processor.process_file(path)
            if cancel is not None and cancel.is_set():
                return False, ""
            if result.get("error"):
                raise ValueError(result["error"])
            content = result.get("content", "")
            if not content or not content.strip():
                raise ValueError(tr("chat.fileEmpty", name=filename))

            custom_ai = self._local_ai()
            if custom_ai is not None:
                try:
                    if hasattr(custom_ai, "add_file_to_context"):
                        # Processeurs spécialisés (PDF, DOCX, code…)
                        with interruptible(cancel):
                            custom_ai.add_file_to_context(path)
                    elif hasattr(custom_ai, "add_document_to_context"):
                        custom_ai.add_document_to_context(content, filename)
                except Exception as exc:  # pylint: disable=broad-except
                    logger.warning("Ajout au contexte de %s échoué : %s", filename, exc)
            if cancel is not None and cancel.is_set():
                return False, ""
            # Mémoire classique, pour compatibilité
            memory = getattr(custom_ai, "conversation_memory", None)
            if memory is not None and hasattr(memory, "store_document_content"):
                memory.store_document_content(filename, content)
            self._document_stored(path, filename)
            return True, ""
        except Exception as exc:  # pylint: disable=broad-except
            if cancel is not None and cancel.is_set():
                return False, ""  # lecture interrompue : pas d'erreur à signaler
            logger.error("Erreur lors du traitement de %s : %s", filename, exc)
            return False, str(exc)

    def _document_stored(self, path: str, filename: str) -> None:
        """Document joint rangé en mémoire : la fenêtre garde la copie de son fichier."""
        if self._on_document_stored is None:
            return
        try:
            self._on_document_stored(path, filename)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Copie du document %s non gardée : %s", filename, exc)

    def _document_in_memory(self, name: str) -> bool:
        memory = getattr(self._local_ai(), "conversation_memory", None)
        return name in getattr(memory, "stored_documents", {})

    def _names_attached_to_messages(self) -> set:
        """Noms des fichiers joints aux messages, variantes d'édition comprises."""
        messages = list(self._history)
        for branch in list(self._branches.values()):
            for version in branch.get("versions", []):
                messages.append(version)
                messages.extend(version.get("tail") or [])
        names = set()
        for message in messages:
            for item in message.get("attachments") or []:
                if isinstance(item, (list, tuple)) and item and isinstance(item[0], str):
                    names.add(os.path.basename(item[0]))
        return names

    def _forget_if_unused(self, path: str) -> None:
        """Oublie le document d'une pièce jointe retirée, s'il ne sert plus.

        Il sert encore s'il était en mémoire avant elle, s'il est joint à une
        autre pièce en attente, ou à un message de la conversation ou de l'une
        de ses variantes.
        """
        name = os.path.basename(path)
        with self._lock:
            if name not in self._introduced:
                return
            if any(att.name == name for att in self._attachments):
                return
            if name in self._names_attached_to_messages():
                return
            self._introduced.discard(name)
        forget = getattr(self._local_ai(), "remove_document_from_context", None)
        if forget is None:
            return
        try:
            result = forget(name) or {}
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Document %s non oublié : %s", name, exc)
            return
        if result.get("stored") or result.get("chunks_removed"):
            logger.info("🗑️ Pièce jointe retirée, document oublié : %s", name)

    # ── Variantes d'édition (message_editing.py) ────────────────────────────

    def _turn_start_index(self, turn_key: Optional[str]) -> Optional[int]:
        if not turn_key:
            return None
        for index, message in enumerate(self._history):
            if message.get("is_user") and message.get("mid") == turn_key:
                return index
        return None

    def _turn_end_index(self, start: int) -> int:
        """Index du premier message après le tour qui commence à `start`."""
        history = self._history
        has_ai = start + 1 < len(history) and not history[start + 1].get("is_user")
        return start + 2 if has_ai else start + 1

    def _persist_version(self, branch: Dict[str, Any], start: int) -> None:
        """Recopie le tour affiché, suite comprise, dans sa variante courante."""
        history = self._history
        version = branch["versions"][branch["current"]]
        if start < len(history):
            entry = history[start]
            version["user"] = entry.get("text", "")
            version["attachments"] = list(entry.get("attachments") or [])
            version["image_path"] = entry.get("image_path")
            version["timestamp"] = entry.get("timestamp")
        end = self._turn_end_index(start)
        has_ai = end == start + 2
        version["ai"] = history[start + 1].get("text", "") if has_ai else None
        version["ai_mid"] = history[start + 1].get("mid") if has_ai else None
        if has_ai:
            answer = history[start + 1]
            version["ai_extra"] = {key: answer[key] for key in _ANSWER_EXTRA_KEYS
                                   if answer.get(key) not in (None, "", [], False)}
        else:
            version.pop("ai_extra", None)
        version["tail"] = [dict(message) for message in history[end:]]

    def _edit(self, turn_key: str, new_text: str, regenerate: bool) -> str:
        """Nouvelle variante d'un tour : archive l'actuelle, tronque, régénère."""
        with self._exclusive():
            start = self._turn_start_index(turn_key)
            if start is None:
                raise ChatError(tr("chat.messageNotFound"))
            if start + 1 >= len(self._history):
                raise ChatError(tr("chat.noAnswerToRegenerate"))
            old_entry = self._history[start]
            original, attach_lines = split_attachments(old_entry.get("text", ""))
            body = original if regenerate else (new_text or "").strip()
            if not body:
                raise ChatError(tr("chat.emptyMessage"))
            if not regenerate and body == original.strip():
                raise ChatError(tr("chat.unchanged"))
            attachments = [tuple(item) for item in old_entry.get("attachments") or []
                           if isinstance(item, (list, tuple)) and item]
            image_path = old_entry.get("image_path")

            # La bulle éditée garde les mêmes lignes de pièces jointes
            bubble = body
            if attach_lines:
                bubble = (body.rstrip() + "\n" + "\n".join(attach_lines)).strip()

            branch = self._branches.get(turn_key)
            if branch is None:
                branch = {"versions": [{}], "current": 0}
                self._branches[turn_key] = branch
            # Archiver le tour affiché (réponse et suite comprises)
            self._persist_version(branch, start)
            branch["versions"].append({
                "attachments": [list(item) for item in attachments],
                "image_path": image_path, "user": bubble, "ai": None, "tail": [],
            })
            branch["current"] = len(branch["versions"]) - 1

            # Tronquer à partir du tour édité, réaligner l'historique du modèle
            self._history = self._history[:start]
            self._rewind_engine_history()

            # L'image de vision, consommée au premier envoi, est ré-encodée
            image_b64 = None
            if image_path and os.path.isfile(image_path):
                try:
                    image_b64 = encode_image(image_path)[0]
                except Exception as exc:  # pylint: disable=broad-except
                    logger.warning("Ré-encodage de l'image échoué : %s", exc)

            self._emit("conversation.loaded", {
                "reason": "edited", "snapshot": self.snapshot(),
            })
            request = _Request(
                id=uuid4().hex, source="desktop", text=body, bubble=bubble,
                attachments=list(attachments), image_path=image_path,
                image_b64=image_b64, mid=turn_key, edit=True,
            )
            self._enqueue(request)
        return request.id

    def navigate(self, turn_key: str, target_version: int) -> None:
        """Affiche une autre variante d'un tour (‹ k/n ›).

        Raises:
            ChatError: réponse en cours, tour ou variante introuvable
        """
        with self._exclusive():
            branch = self._branches.get(turn_key)
            versions = branch["versions"] if branch else []
            if not 0 <= target_version < len(versions):
                raise ChatError("Variante introuvable.")
            start = self._turn_start_index(turn_key)
            if start is None:
                raise ChatError("Message introuvable.")
            # Garder la variante affichée, suite comprise, avant de basculer
            self._persist_version(branch, start)
            version = branch["versions"][target_version]
            branch["current"] = target_version
            history = self._history[:start]
            history.append({
                "text": version.get("user", ""), "is_user": True,
                "timestamp": version.get("timestamp") or datetime.now(), "type": "text",
                "attachments": list(version.get("attachments") or []),
                "image_path": version.get("image_path"),
                "mid": turn_key,
            })
            if version.get("ai") is not None:
                answer = {
                    "text": version["ai"], "is_user": False,
                    "timestamp": datetime.now(), "type": "text",
                    "mid": version.get("ai_mid") or uuid4().hex,
                }
                # Réflexion, outils, documents, durée, note… (variantes de Tk : sans)
                extra = version.get("ai_extra")
                if isinstance(extra, dict):
                    answer.update({key: value for key, value in extra.items()
                                   if key in _ANSWER_EXTRA_KEYS})
                history.append(answer)
            history.extend(dict(message) for message in version.get("tail") or [])
            self._history = history
            self._rewind_engine_history()
            self._emit("conversation.loaded", {
                "reason": "navigated", "snapshot": self.snapshot(),
            })
            self._save_current()

    def _rewind_engine_history(self) -> None:
        """Réaligne l'historique du modèle sur la conversation affichée (Tk)."""
        llm = self._llm()
        if llm is None:
            return
        try:
            if hasattr(llm, "clear_history"):
                llm.clear_history()
            if hasattr(llm, "add_to_history"):
                note = getattr(llm, "CUT_ANSWER_NOTE", None)
                for message in self._history:
                    text = message.get("text", "")
                    # Comme le rendu de Tk avant ce réalignement : sans les
                    # entrées vides ni les générations de fichier inachevées
                    if not text or message.get("type") == "file_generation_placeholder":
                        continue
                    role = "user" if message.get("is_user") else "assistant"
                    if message.get("cut") and isinstance(note, str):
                        # Coupée par Ollama : comme dans LocalLLM.record_cut_answer
                        text += note
                    llm.add_to_history(role, text)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Réalignement de l'historique du modèle échoué : %s", exc)

    # ── Remise à zéro et sessions ───────────────────────────────────────────

    def _reset_engine_memory(self) -> None:
        """Vide la mémoire du moteur comme clear_chat (Ctrl+L) dans Tk."""
        engine = self._engine
        if hasattr(engine, "clear_conversation"):
            engine.clear_conversation()
        custom_ai = self._local_ai()
        if custom_ai is not None:
            local_llm = getattr(custom_ai, "local_llm", None)
            if local_llm is not None and hasattr(local_llm, "clear_history"):
                local_llm.clear_history()
            memory = getattr(custom_ai, "conversation_memory", None)
            if memory is not None and hasattr(memory, "clear"):
                memory.clear()
            if getattr(custom_ai, "ultra_mode", False):
                storage = getattr(custom_ai, "documents_storage", None)
                if storage is not None and hasattr(storage, "clear"):
                    storage.clear()
                manager = getattr(custom_ai, "context_manager", None)
                if manager is not None:
                    if hasattr(manager, "clear_context"):
                        manager.clear_context()
                    elif hasattr(manager, "clear"):
                        manager.clear()
                    elif hasattr(manager, "documents"):
                        manager.documents.clear()
                if hasattr(custom_ai, "context_stats"):
                    custom_ai.context_stats = {
                        "documents_processed": 0,
                        "total_tokens": 0,
                        "chunks_created": 0,
                    }
            if hasattr(custom_ai, "session_context"):
                custom_ai.session_context = {
                    "documents_processed": [],
                    "code_files_processed": [],
                    "last_document_type": None,
                    "current_document": None,
                }
            vector_memory = getattr(custom_ai, "vector_memory", None)
            if vector_memory is not None and hasattr(vector_memory, "clear_all"):
                vector_memory.clear_all()

    def _clear_state(self) -> None:
        """Conversation vide, sans pièce jointe (verrou tenu)."""
        self._history = []
        self._branches = {}
        for attachment in self._attachments:
            if attachment.cancel is not None:
                attachment.cancel.set()
        self._attachments = []
        self._introduced = set()

    def new_conversation(self, reason: str = "new") -> None:
        """Nouvelle conversation (Ctrl+N, Ctrl+L) ; la session courante reste enregistrée.

        Raises:
            ChatError: réponse en cours
        """
        with self._exclusive():
            self._save_current()
            self._reset_engine_memory()
            self._clear_state()
            self._set_session(None, None)
            self._emit("conversation.loaded", {"reason": reason, "snapshot": self.snapshot()})
        self._prime_prompt()

    def clear(self) -> None:
        """Ctrl+L : mémoire du moteur vidée, nouvelle conversation."""
        self.new_conversation(reason="cleared")

    def _set_session(self, session_id: Optional[str], name: Optional[str]) -> None:
        """Change de session courante (verrou tenu)."""
        self._session_id = session_id
        self._session_name = name
        sessions = self._sessions()
        if sessions is not None:
            try:
                if session_id:
                    sessions.set_current_workspace(session_id)
                elif hasattr(sessions, "clear_current_workspace"):
                    sessions.clear_current_workspace()
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Session courante non changée : %s", exc)
        if self._on_session_change is not None:
            try:
                self._on_session_change(session_id)
            except Exception:  # pylint: disable=broad-except
                pass

    def _create_session(self, first_message: str) -> None:
        """Crée la session d'une nouvelle conversation, nommée d'après son début."""
        sessions = self._sessions()
        if sessions is None:
            return
        name = session_name_for(first_message)
        try:
            session_id = sessions.create_workspace(name)
        except ValueError:
            name = "Conversation"
            session_id = sessions.create_workspace(name)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Session non créée : %s", exc)
            return
        self._set_session(session_id, name)
        self._emit("sessions.changed")

    def _save_current(self) -> bool:
        """Enregistre la conversation dans sa session (sauvegarde automatique)."""
        with self._lock:
            session_id = self._session_id
            sessions = self._sessions()
            if not session_id or sessions is None:
                return False
            history = [dict(message) for message in self._history]
            branches = self._branches
            # Rien de changé depuis le dernier enregistrement : la session garde
            # sa date, et sa place dans la liste des conversations
            fingerprint = self._fingerprint(history, branches)
            if self._saved == (session_id, fingerprint):
                return True
            try:
                # Garder les clés déjà stockées (dossiers projet, réglages…) :
                # save_workspace réécrit l'état complet
                state = sessions.load_workspace(session_id) or {}
                state["conversation_history"] = history
                state["turn_branches"] = branches
                saved = sessions.save_workspace(session_id, state)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Session %s non enregistrée : %s", session_id, exc)
                return False
            if saved:
                self._saved = (session_id, fingerprint)
                self._emit("sessions.changed")
            return bool(saved)

    @staticmethod
    def _fingerprint(history: List[Dict[str, Any]], branches: Dict[str, Any]) -> str:
        """Empreinte du contenu d'une conversation (historique et variantes)."""
        data = json.dumps({"history": history, "branches": branches},
                          sort_keys=True, default=str, ensure_ascii=False)
        return hashlib.sha1(data.encode("utf-8")).hexdigest()

    def save_session(self) -> bool:
        """Ctrl+S : enregistre la session courante."""
        saved = self._save_current()
        if saved:
            self._notify("success", tr("chat.sessionSaved"))
        return saved

    def list_sessions(self) -> List[Dict[str, Any]]:
        """Sessions enregistrées, la plus récente d'abord."""
        sessions = self._sessions()
        if sessions is None:
            return []
        current = self.session_id
        items = []
        for workspace in sessions.list_workspaces():
            items.append({
                "id": workspace.get("id"),
                "name": workspace.get("name") or workspace.get("id"),
                "last_modified": workspace.get("last_modified"),
                "message_count": workspace.get("message_count", 0),
                "folder_id": workspace.get("folder_id"),
                "current": workspace.get("id") == current,
            })
        items.sort(key=lambda item: item.get("last_modified") or "", reverse=True)
        return items

    def load_session(self, session_id: str, reason: str = "loaded") -> None:
        """Ouvre une session : la conversation actuelle reste enregistrée.

        L'historique du modèle est reconstruit depuis la session (D3) : Tk ne le
        faisait que s'il y avait des variantes d'édition.

        Raises:
            ChatError: réponse en cours, session introuvable
        """
        sessions = self._sessions()
        if sessions is None:
            raise ChatError("Sessions indisponibles.")
        with self._exclusive():
            state = sessions.load_workspace(session_id)
            if state is None:
                raise ChatError("❌ Session introuvable")
            self._save_current()
            manager = getattr(self._engine, "conversation_manager", None)
            if manager is not None and hasattr(manager, "clear"):
                manager.clear()
            self._reset_engine_memory()
            self._clear_state()

            raw_history = state.get("conversation_history", state.get("history", [])) or []
            history = []
            for message in raw_history:
                if not isinstance(message, dict):
                    continue
                content = message.get("text", message.get("content", ""))
                if not content:
                    continue  # comme Tk au chargement : sans les entrées vides
                entry = dict(message)
                entry["text"] = content
                entry["is_user"] = message.get("is_user", message.get("role", "user") == "user")
                # Identifiant stable : les variantes d'édition y sont rattachées
                entry["mid"] = message.get("mid") or uuid4().hex
                entry.setdefault("timestamp", datetime.now())
                history.append(entry)
            self._history = history
            self._branches = state.get("turn_branches") or {}
            name = (state.get("metadata") or {}).get("name", session_id)
            self._set_session(session_id, name)
            # Tel que lu : le rouvrir sans y toucher ne le réenregistre pas
            self._saved = (session_id, self._fingerprint(
                [dict(message) for message in history], self._branches))
            self._rewind_engine_history()
            self._emit("conversation.loaded", {"reason": reason, "snapshot": self.snapshot()})

    def delete_session(self, session_id: str) -> bool:
        """Supprime une session ; la session courante laisse place à une conversation vide."""
        sessions = self._sessions()
        if sessions is None:
            return False
        if session_id == self.session_id:
            self.new_conversation()
        deleted = sessions.delete_workspace(session_id)
        if deleted:
            self._emit("sessions.changed")
        return bool(deleted)

    def rename_session(self, session_id: str, name: str) -> str:
        """Renomme une session (crayon de la barre latérale) ; renvoie le nom retenu.

        Le nom change sur le disque (metadata.json et state.json), dans la
        conversation ouverte si c'est elle, puis dans l'index de la recherche
        globale, d'où viennent aussi les provenances de la Mémoire. Permis
        pendant une réponse : la sauvegarde qui la termine relit le nom sur le
        disque, et le verrou du service l'empêche de passer entre la lecture et
        l'écriture du renommage.

        Raises:
            ChatError: nom vide, session introuvable
        """
        name = " ".join(str(name or "").split())[:SESSION_RENAME_MAX].rstrip()
        if not name:
            raise ChatError(tr("chat.renameEmpty"))
        sessions = self._sessions()
        if sessions is None or not session_id:
            raise ChatError(tr("chat.sessionNotFound"))
        with self._lock:
            if not sessions.rename_workspace(session_id, name):
                raise ChatError(tr("chat.sessionNotFound"))
            if session_id == self._session_id:
                self._session_name = name
                self._emit("conversation.renamed", {"name": name})
            self._emit("sessions.changed")
        self._rename_in_search(session_id, name)
        return name

    def _rename_in_search(self, session_id: str, name: str) -> None:
        """Nouveau nom dans l'index de la recherche globale (sans recalculer d'embedding).

        Hors du verrou : l'index peut prendre un moment. Un échec laisse
        l'ancien nom dans le manifeste, et la recherche suivante le corrige.
        """
        getter = getattr(self._engine, "get_conversation_search", None)
        try:
            search = getter() if callable(getter) else None
            rename = getattr(search, "rename_workspace", None)
            if callable(rename):
                rename(session_id, name)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Nom de la session %s non mis à jour dans la recherche : %s",
                           session_id, exc)

    # ── Dossiers de conversations ───────────────────────────────────────────

    def list_session_folders(self) -> List[Dict[str, Any]]:
        """Dossiers de conversations {"id", "name"}, dans l'ordre de leur création."""
        sessions = self._sessions()
        return sessions.list_folders() if sessions is not None else []

    def _is_session_folder(self, folder_id: str) -> bool:
        return any(folder["id"] == folder_id for folder in self.list_session_folders())

    @staticmethod
    def _folder_name(name: str) -> str:
        """Nom de dossier retenu : libre, espaces resserrés, 120 caractères au plus."""
        name = " ".join(str(name or "").split())[:SESSION_RENAME_MAX].rstrip()
        if not name:
            raise ChatError(tr("chat.sessionFolderEmptyName"))
        return name

    def create_session_folder(self, name: str) -> Dict[str, Any]:
        """Crée un dossier de conversations ; renvoie {"id", "name"}.

        Raises:
            ChatError: nom vide, dossier non enregistré
        """
        name = self._folder_name(name)
        sessions = self._sessions()
        folder = sessions.create_folder(name) if sessions is not None else None
        if folder is None:
            raise ChatError(tr("chat.sessionFolderNotSaved"))
        self._emit("sessions.changed")
        return folder

    def rename_session_folder(self, folder_id: str, name: str) -> str:
        """Renomme un dossier de conversations ; renvoie le nom retenu.

        Raises:
            ChatError: nom vide, dossier introuvable ou non enregistré
        """
        name = self._folder_name(name)
        if not self._is_session_folder(folder_id):
            raise ChatError(tr("chat.sessionFolderNotFound"))
        if not self._sessions().rename_folder(folder_id, name):
            raise ChatError(tr("chat.sessionFolderNotSaved"))
        self._emit("sessions.changed")
        return name

    def delete_session_folder(self, folder_id: str) -> bool:
        """Supprime un dossier ; ses conversations sont gardées, hors dossier.

        Raises:
            ChatError: liste des dossiers non enregistrée
        """
        if not self._is_session_folder(folder_id):
            return False
        if not self._sessions().delete_folder(folder_id):
            raise ChatError(tr("chat.sessionFolderNotSaved"))
        self._emit("sessions.changed")
        return True

    def move_session(self, session_id: str, folder_id: Optional[str]) -> None:
        """Range une session dans un dossier, ou l'en sort (folder_id None).

        Permis pendant une réponse, comme le renommage : la sauvegarde qui la
        termine relit metadata.json, dossier compris.

        Raises:
            ChatError: session ou dossier introuvable
        """
        sessions = self._sessions()
        if sessions is None or not session_id:
            raise ChatError(tr("chat.sessionNotFound"))
        if folder_id is not None and not self._is_session_folder(folder_id):
            raise ChatError(tr("chat.sessionFolderNotFound"))
        if not sessions.move_workspace(session_id, folder_id):
            raise ChatError(tr("chat.sessionNotFound"))
        self._emit("sessions.changed")

    # ── Fichiers, notes, export ─────────────────────────────────────────────

    def known_paths(self) -> set:
        """Fichiers cités par la conversation : pièces jointes (en attente, des
        messages, des variantes d'édition), images et documents produits.

        La fenêtre ne peut afficher que ceux-là (liens signés, cf.
        interfaces/desktop/files.py) ; chemins normalisés pour comparer.
        """
        with self._lock:
            messages = list(self._history)
            for branch in list(self._branches.values()):
                for version in branch.get("versions", []):
                    messages.append(version)
                    messages.extend(version.get("tail") or [])
            paths = [att.path for att in self._attachments]
            turn = self._turn
            if turn is not None:
                paths.extend(turn.documents)
                paths.extend(p for p in (turn.file_path, turn.image_path,
                                         turn.request.image_path) if p)
        for message in messages:
            for item in message.get("attachments") or []:
                if isinstance(item, (list, tuple)) and item and isinstance(item[0], str):
                    paths.append(item[0])
            paths.extend(p for p in message.get("documents") or [] if isinstance(p, str))
            for key in ("image_path", "file_path"):
                if isinstance(message.get(key), str) and message[key]:
                    paths.append(message[key])
        return {os.path.normcase(os.path.abspath(path)) for path in paths if path}

    def cites_path(self, path: str) -> bool:
        """Une réponse de la conversation cite-t-elle ce fichier par son chemin ?

        Un chemin cité est cliquable (answer_paths) : la fenêtre en montre
        l'aperçu, comme celui d'une pièce jointe. Seules les réponses qui
        contiennent son nom sont relues.
        """
        if not path:
            return False
        target = os.path.normcase(os.path.abspath(path))
        name = os.path.basename(target).lower()
        if not name:
            return False
        with self._lock:
            texts = [entry.get("text") or "" for entry in self._history
                     if not entry.get("is_user")]
        for text in texts:
            if name not in text.lower():
                continue
            if any(os.path.normcase(os.path.abspath(link["path"])) == target
                   for link in answer_paths(text) if not link["dir"]):
                return True
        return False

    def _rlhf(self):
        """Gestionnaire des notes : celui passé au service, sinon le partagé (Tk)."""
        if self._rlhf_manager is None:
            from core.rlhf_manager import get_rlhf_manager  # pylint: disable=import-outside-toplevel
            self._rlhf_manager = get_rlhf_manager()
        return self._rlhf_manager

    def rate(self, mid: str, score: int) -> int:
        """Note une réponse de 1 à 5 étoiles (_on_star_rating de Tk).

        La note est enregistrée pour le RLHF avec la question qui la précède,
        puis gardée dans la session (clé « rating », D7) : comme dans Tk, une
        réponse ne se note qu'une fois.

        Raises:
            ChatError: note hors de 1 à 5, réponse introuvable ou déjà notée
        """
        if not isinstance(score, int) or score not in _RATING_RANGE:
            raise ChatError(tr("chat.ratingRange"))
        with self._lock:
            index = next((i for i, entry in enumerate(self._history)
                          if entry.get("mid") == mid and not entry.get("is_user")), None)
            if index is None:
                raise ChatError(tr("chat.answerNotFound"))
            entry = self._history[index]
            if entry.get("rating"):
                raise ChatError(tr("chat.alreadyRated"))
            query = next((self._history[i].get("text", "") for i in range(index - 1, -1, -1)
                          if self._history[i].get("is_user")), "")
            response = entry.get("text", "")
        if score >= 4:
            feedback_type = "positive"
        elif score <= 2:
            feedback_type = "negative"
        else:
            feedback_type = "neutral"
        try:
            self._rlhf().record_interaction(
                user_query=query,
                ai_response=response,
                feedback_type=feedback_type,
                feedback_score=score,
                intent="conversation",
                confidence=1.0,
                model_version="ollama",
            )
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Note non enregistrée : %s", exc)
            raise ChatError(tr("chat.ratingFailed")) from exc
        with self._lock:
            entry["rating"] = score
            self._emit("message.rated", {"mid": mid, "rating": score}, message_id=mid)
            busy = self._answering
        # Pendant une réponse, la session sera enregistrée à sa fin
        if not busy:
            self._save_current()
        return score

    def ensure_session(self, name: str) -> Optional[str]:
        """Session courante, ou une session vide créée sous ce nom (dossiers projet).

        Comme _ensure_workspace_for_folder dans Tk : un dossier s'attache à la
        session courante, sinon à une nouvelle session nommée d'après lui.
        """
        sessions = self._sessions()
        if sessions is None:
            return None
        with self._lock:
            if self._session_id:
                return self._session_id
            try:
                session_id = sessions.create_workspace(name or "Projet")
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Session du dossier non créée : %s", exc)
                return None
            self._set_session(session_id, name or "Projet")
            self._emit("sessions.changed")
            return session_id

    def update_session(self, session_id: str, mutate: Callable[[Dict[str, Any]], None]) -> bool:
        """Modifie l'état enregistré d'une session (dossiers projet…).

        Sous le verrou du service : une sauvegarde de la conversation, qui
        relit et réécrit le même fichier, ne peut pas l'écraser.
        """
        sessions = self._sessions()
        if sessions is None or not session_id:
            return False
        with self._lock:
            try:
                state = sessions.load_workspace(session_id) or {}
                mutate(state)
                saved = bool(sessions.save_workspace(session_id, state))
            except ChatError:
                raise
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Session %s non mise à jour : %s", session_id, exc)
                return False
            if saved:
                self._emit("sessions.changed")
            return saved

    def change_saved_message(self, session_id: str, index: int, text: str,
                             new_text: Optional[str]) -> None:
        """Réécrit (new_text) ou supprime (None) un message enregistré, depuis la Mémoire.

        Le message est retrouvé par son texte, celui de l'index de recherche, au
        plus près de son index (find_saved_message). Pour la conversation
        ouverte, le fil affiché change aussi et la session est enregistrée :
        une sauvegarde suivante ne fait pas réapparaître le message, risque
        que le panneau Tk laissait. Le moteur garde son contexte jusqu'au
        prochain rechargement de la session, comme dans Tk.

        Raises:
            ChatError: réponse en cours, session ou message introuvable
        """
        text = (text or "").strip()
        with self._lock:
            current = bool(session_id) and session_id == self._session_id
        if current:
            with self._exclusive():
                position = find_saved_message(self._history, int(index), text)
                if position is None:
                    raise ChatError(tr(MESSAGE_GONE))
                change_saved_message(self._history, position, new_text)
                self._save_current()
                self._emit("conversation.loaded", {"reason": "edited",
                                                   "snapshot": self.snapshot()})
            return

        def mutate(state: Dict[str, Any]) -> None:
            key = "conversation_history" if "conversation_history" in state else (
                "history" if "history" in state else "conversation_history")
            history = state.get(key) or []
            position = find_saved_message(history, int(index), text)
            if position is None:
                raise ChatError(tr(MESSAGE_GONE))
            change_saved_message(history, position, new_text)
            state[key] = history

        if not self.update_session(session_id, mutate):
            raise ChatError("Conversation introuvable.")

    def export_messages(self) -> List[Dict[str, Any]]:
        """Conversation affichée au format de l'export (_export_conversation de Tk)."""
        with self._lock:
            messages = list(self._history)
        exported = []
        for message in messages:
            if message.get("type") == "file_generation_placeholder":
                continue
            content = (message.get("text") or message.get("content") or "").strip()
            if not content:
                continue
            exported.append({"role": "user" if message.get("is_user", True) else "assistant",
                             "content": content})
        return exported

    # ── Chat mobile (RelayBridge) ───────────────────────────────────────────

    def attach_bridge(self, bridge) -> None:
        """Traite les messages du mobile, fenêtre ouverte ou non.

        Le Relay dépose chaque message dans le bridge (send_to_gui) : il est mis
        en file comme un message du desktop. La réponse repart par le bridge,
        avec l'identifiant du message mobile (submit_ai_chunk / response).
        """
        if self._bridge is bridge:
            return
        self.detach_bridge()
        self._bridge = bridge
        bridge.on_gui_message(self._on_relay_message)
        # Accord donné depuis le téléphone (outil MCP, _confirm_tool)
        on_answer = getattr(bridge, "on_confirm_answer", None)
        if callable(on_answer):
            on_answer(self.confirm)
        self._bridge_watch = threading.Thread(
            target=self._watch_relay_interrupts, name="relay-interrupts", daemon=True
        )
        self._bridge_watch.start()

    def detach_bridge(self) -> None:
        """Ne traite plus les messages du mobile."""
        bridge, self._bridge = self._bridge, None
        if bridge is not None:
            try:
                bridge.remove_gui_callback(self._on_relay_message)
            except Exception:  # pylint: disable=broad-except
                pass
            self._bridge_call(bridge, "remove_confirm_answer_callback", self.confirm)

    def _bridge_active(self) -> bool:
        bridge = self._bridge
        return bridge is not None and bool(getattr(bridge, "active", False))

    def _on_relay_message(self, relay_msg) -> None:
        """Message du mobile (fil du Relay) : mis en file, rien de bloquant ici."""
        bridge = self._bridge
        if bridge is not None:
            try:
                bridge.poll_gui_messages()  # file de l'ancienne interface, jamais lue
            except Exception:  # pylint: disable=broad-except
                pass
        if not getattr(relay_msg, "is_user", False):
            return
        text = relay_msg.text or ""
        image_path = getattr(relay_msg, "image_path", None)
        file_paths = [fp for fp in (getattr(relay_msg, "file_paths", None) or []) if fp]
        attachments: List[Tuple[str, str]] = []
        if image_path:
            attachments.append((image_path, "Image"))
        for path in file_paths:
            attachments.append((path, file_type_for(path) or "Code"))
        # Un fichier sans texte : une demande par défaut pour l'IA
        ai_text = text
        if not ai_text.strip():
            if image_path:
                ai_text = tr("chat.describeImage")
            elif file_paths:
                ai_text = tr("chat.summarizeFile")
        request = _Request(
            id=uuid4().hex,
            source="mobile",
            text=ai_text,
            bubble=bubble_text(text, attachments),
            attachments=attachments,
            image_path=image_path,
            history_query=text,
            relay_message_id=getattr(relay_msg, "message_id", None),
            relay_files=file_paths,
        )
        with self._cond:
            if self._closed:
                return
            self._enqueue(request)

    def _prepare_relay_attachments(self, request: _Request) -> None:
        """Pièces jointes du mobile lues avant la réponse (_process_relay_attachments_then_ai)."""
        for path in request.relay_files:
            if not os.path.isfile(path):
                continue
            ok, error = self._load_document(path, os.path.basename(path))
            if not ok:
                logger.warning("Pièce jointe du mobile illisible (%s) : %s", path, error)
        if request.image_path and os.path.isfile(request.image_path):
            try:
                request.image_b64 = encode_image(request.image_path)[0]
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Image du mobile illisible (%s) : %s", request.image_path, exc)

    def _relay_submit_response(self, request: _Request, text: str,
                               memory_notes: Optional[List[str]] = None) -> None:
        """Réponse au téléphone ; memory_notes : ce qu'elle a retenu ou oublié
        (« 🧠 Mémorisé : … »), montré sous sa bulle comme dans la fenêtre."""
        if request.source != "mobile" or not self._bridge_active():
            return
        # Fichiers cités ou nommés par la réponse : cliquables sur le téléphone
        # aussi (aperçu demandé au Relay), comme dans la fenêtre
        with self._lock:
            links = self._answer_links(text)
        try:
            self._bridge.submit_ai_response(text, message_id=request.relay_message_id,
                                            links=links, memory_notes=memory_notes or [])
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Envoi de la réponse au mobile échoué : %s", exc)

    def _watch_relay_interrupts(self) -> None:
        """Bouton Stop du chat mobile : sondé comme le faisait la boucle Tk."""
        while not self._closed:
            bridge = self._bridge
            if bridge is None:
                return
            try:
                if bridge.consume_interrupt_request():
                    self._stop_from_mobile()
            except Exception:  # pylint: disable=broad-except
                pass
            time.sleep(0.15)

    def _stop_from_mobile(self) -> None:
        """Stop du mobile : sa réponse en cours, sinon ses messages en attente.

        Le Relay ne dit pas quel message arrêter : le message mobile en cours
        s'arrête ; à défaut, les messages mobiles en file sont retirés ; à
        défaut encore, la réponse en cours s'arrête (comme dans Tk).
        """
        with self._cond:
            active = self._active
            if active is not None and active.source == "mobile":
                self._interrupted = True
                self._resolve_confirm(False)
                return
            queued = [request for request in self._queue if request.source == "mobile"]
        if queued:
            for request in queued:
                self.cancel(request.id)
            return
        self.stop()
