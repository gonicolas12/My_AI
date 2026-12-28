"""
MCP Client - Gestionnaire d'outils Model Context Protocol
Permet à Ollama d'appeler des outils locaux et des serveurs MCP externes.

Architecture :
- LocalTool   : fonctions Python in-process (les capacités de My_AI)
- MCPServer   : serveurs externes, lancés en stdio (filesystem, git…) ou
                distants en HTTP (Streamable HTTP, ou SSE pour les anciens),
                avec des en-têtes (jeton) ou une connexion OAuth (mcp_oauth.py)

Ollama reçoit la liste unifiée des outils et décide lui-même lequel appeler.
Les outils d'un serveur s'appellent « serveur__outil ». Ses prompts
deviennent des commandes « /serveur:prompt » du chat (expand_prompt), ses
ressources des pièces jointes (read_resource).

Chaque serveur a un état (disabled, connecting, connected, error), affiché par
le menu MCP de la fenêtre ; on_change prévient à chaque changement. Un serveur
qui s'arrête en cours de route est repéré (ping toutes les PING_INTERVAL s, ou
dès qu'un appel échoue) : ses outils ne sont plus proposés au modèle, et il est
relancé une fois s'il avait tenu au moins STABLE_AFTER s.

Confirmation (confirmation_for) : un outil qui n'est pas déclaré en lecture
seule par son serveur attend l'accord de l'utilisateur, sauf s'il a été
« toujours autorisé » (allowed_tools) ou si le serveur est réglé autrement
(confirm : auto, always, never).
"""

import asyncio
import base64
import concurrent.futures
import contextlib
import contextvars
import inspect
import json
import mimetypes
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

# MCP SDK (pip install mcp) — optionnel, dégradation gracieuse si absent
try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.sse import sse_client
    from mcp.client.stdio import stdio_client
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared._httpx_utils import create_mcp_http_client
    from contextlib import AsyncExitStack

    MCP_SDK_AVAILABLE = True
except ImportError:
    MCP_SDK_AVAILABLE = False

try:  # dépendances du SDK (et de FastAPI)
    import anyio
    import httpx
except ImportError:  # pragma: no cover
    anyio = None  # type: ignore[assignment]
    httpx = None  # type: ignore[assignment]

from utils.control_tokens import has_marker, quote_lines, quote_marked_text

from . import mcp_identity, mcp_oauth, mcp_routing


# Délai d'un appel d'outil, sauf « timeout » dans la configuration du serveur (s)
DEFAULT_CALL_TIMEOUT = 60.0
# Lancement, initialisation et liste des outils (le premier npx télécharge le serveur)
CONNECT_TIMEOUT = 120.0
# Serveur connecté sans appel en cours : ping à cet intervalle, réponse attendue sous PING_TIMEOUT
PING_INTERVAL = 15.0
PING_TIMEOUT = 15.0
# Texte d'un résultat rendu au modèle (environ 6 000 tokens ; contexte de 32 768)
MAX_RESULT_CHARS = 24_000
# Serveur arrêté après au moins STABLE_AFTER s de connexion : relancé une fois, RESTART_DELAY s après
STABLE_AFTER = 30.0
RESTART_DELAY = 2.0
# Images, sons et fichiers renvoyés par les outils ; sortie d'erreur de chaque serveur
OUTPUT_DIR = Path("outputs") / "mcp"
LOG_DIR = Path("logs") / "mcp"

# Variables passées à chaque serveur en plus de celles du SDK (PATH, APPDATA,
# USERPROFILE…) : sans elles, un serveur qui va sur internet ignore le proxy
INHERITED_ENV = (
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "no_proxy",
    "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
)

# Nom d'un serveur : préfixe de ses outils (« nom__outil »), donc sans « __ »
SERVER_NAME_RE = re.compile(r"^(?!.*__)(?!.*_$)[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")

# ${VAR} ou ${env:VAR} (format de VS Code) : lu dans l'environnement de My_AI
_VAR_RE = re.compile(r"\$\{(?:env:)?([A-Za-z_][A-Za-z0-9_]*)\}")

# Fonction « l'utilisateur a-t-il cliqué Stop ? » du tour en cours (interruptible)
_INTERRUPTED: contextvars.ContextVar[Optional[Callable[[], bool]]] = contextvars.ContextVar(
    "mcp_interrupted", default=None)

INTERRUPTED_RESULT = "[Interrupted by the user]"


@contextlib.contextmanager
def interruptible(is_interrupted: Optional[Callable[[], bool]]) -> Iterator[None]:
    """Appels d'outils MCP de ce bloc : abandonnés dès que is_interrupted() est vrai.

    Sans lui, un serveur lent ou bloqué gardait la réponse jusqu'au bout de son
    délai, Stop n'étant regardé qu'avant chaque appel.
    """
    token = _INTERRUPTED.set(is_interrupted)
    try:
        yield
    finally:
        _INTERRUPTED.reset(token)


# ---------------------------------------------------------------------------
# Structures de données
# ---------------------------------------------------------------------------

@dataclass
class ToolSchema:
    """Schéma d'un outil au format JSON Schema (celui des outils d'Ollama)."""
    name: str
    description: str
    parameters: Dict[str, Any]  # JSON Schema object
    # Outils d'un serveur MCP : titre lisible, indications du serveur
    title: Optional[str] = None
    read_only: Optional[bool] = None
    destructive: Optional[bool] = None
    # Tokens estimés de sa définition dans le prompt (mcp_routing.estimate_tokens)
    weight: int = 0

    def to_ollama_format(self) -> Dict:
        """Convertit ce schéma au format attendu par l'API Ollama."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


@dataclass
class LocalTool:
    """Outil in-process : appel direct à une fonction Python."""
    schema: ToolSchema
    callable: Callable[..., str]  # sync ou async


TRANSPORTS = ("stdio", "http", "sse")
CONFIRM_POLICIES = ("auto", "always", "never")


@dataclass
class MCPServerConfig:  # pylint: disable=too-many-instance-attributes
    """Configuration d'un serveur MCP externe."""
    name: str
    command: str = ""
    args: List[str] = field(default_factory=list)
    env: Optional[Dict[str, str]] = None
    enabled: bool = True
    cwd: Optional[str] = None
    timeout: float = DEFAULT_CALL_TIMEOUT
    # « config » : config.yaml ; « user » : ajouté depuis le menu MCP (data/mcp_servers.json)
    source: str = "config"
    # Serveur distant : adresse, transport (http : Streamable HTTP ; sse : l'ancien), en-têtes
    url: Optional[str] = None
    transport: str = "stdio"
    headers: Optional[Dict[str, str]] = None
    # « oauth » : connexion au compte de l'utilisateur dans le navigateur (mcp_oauth.py)
    auth: Optional[str] = None
    # Confirmation avant un appel : auto (outils non déclarés en lecture seule),
    # always (tous), never (aucun) ; allowed_tools : « toujours autorisés »
    confirm: str = "auto"
    allowed_tools: List[str] = field(default_factory=list)
    # Outils retirés dans le menu MCP (« Proposé à l'IA » décoché) : jamais offerts
    disabled_tools: List[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, name: str, data: Dict[str, Any], source: str = "config") -> "MCPServerConfig":
        """Depuis config.yaml ou data/mcp_servers.json (valeurs mal typées corrigées).

        Lit aussi les champs de VS Code et des autres clients MCP : « type » (stdio, http,
        sse, streamable-http) pour le transport, « url » et « headers ».
        """
        args = data.get("args") or []
        if isinstance(args, str):
            args = [args]
        env = data.get("env")
        headers = data.get("headers")
        try:
            timeout = float(data.get("timeout") or DEFAULT_CALL_TIMEOUT)
        except (TypeError, ValueError):
            timeout = DEFAULT_CALL_TIMEOUT
        url = str(data.get("url") or "").strip() or None
        kind = str(data.get("transport") or data.get("type") or "").strip().lower()
        kind = "http" if kind in ("streamable-http", "streamable_http", "streamablehttp") else kind
        transport = kind if kind in TRANSPORTS else ("http" if url else "stdio")
        confirm = str(data.get("confirm") or "auto").strip().lower()
        allowed = data.get("allowed_tools") or []
        disabled = data.get("disabled_tools") or []
        return cls(
            name=name,
            command=str(data.get("command") or ""),
            args=[str(arg) for arg in args],
            env={str(key): str(value) for key, value in env.items()} if isinstance(env, dict) else None,
            enabled=bool(data.get("enabled", True)),
            cwd=str(data["cwd"]) if data.get("cwd") else None,
            timeout=min(max(timeout, 1.0), 3600.0),
            source=source,
            url=url,
            transport=transport,
            headers=({str(key): str(value) for key, value in headers.items()}
                     if isinstance(headers, dict) else None),
            auth="oauth" if str(data.get("auth") or "").strip().lower() == "oauth" else None,
            confirm=confirm if confirm in CONFIRM_POLICIES else "auto",
            allowed_tools=[str(tool) for tool in allowed if tool] if isinstance(allowed, list) else [],
            disabled_tools=([str(tool) for tool in disabled if tool]
                            if isinstance(disabled, list) else []),
        )

    @property
    def remote(self) -> bool:
        """Serveur distant (HTTP ou SSE), sans processus lancé par My_AI."""
        return self.transport in ("http", "sse")


class _ConfigError(Exception):
    """Serveur impossible à lancer tel qu'il est configuré (kind : clé du message)."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


def _input_schema(tool: Any) -> Dict[str, Any]:
    """JSON Schema des paramètres d'un outil MCP, quelle que soit la version du SDK.

    Le SDK 1.x expose ``inputSchema`` ; le 2.x n'a plus que ``input_schema``
    (l'alias camelCase ne sert qu'à la sérialisation). Lire ``inputSchema``
    levait donc AttributeError sous la 2.x, et chaque serveur MCP activé
    échouait à la connexion.
    """
    schema = getattr(tool, "input_schema", None)
    if schema is None:
        schema = getattr(tool, "inputSchema", None)
    return schema or {"type": "object", "properties": {}}


def _tool_title(tool: Any) -> Optional[str]:
    """Titre lisible d'un outil, s'il en donne un (champ title, ou ses annotations)."""
    title = getattr(tool, "title", None) or getattr(getattr(tool, "annotations", None), "title", None)
    return str(title) if title else None


def _hint(tool: Any, key: str) -> Optional[bool]:
    """Indication du serveur sur un outil (readOnlyHint, destructiveHint…)."""
    value = getattr(getattr(tool, "annotations", None), key, None)
    return value if isinstance(value, bool) else None


def expand_vars(value: str, missing: set) -> str:
    """${VAR} → sa valeur dans l'environnement ; une variable absente va dans missing."""
    def replace(match: "re.Match[str]") -> str:
        name = match.group(1)
        if name in os.environ:
            return os.environ[name]
        missing.add(name)
        return ""

    return _VAR_RE.sub(replace, value)


def _leaf(exc: BaseException) -> BaseException:
    """Première exception réelle sous les ExceptionGroup des groupes de tâches anyio."""
    while getattr(exc, "exceptions", None):
        exc = exc.exceptions[0]  # type: ignore[attr-defined]
    return exc


def _closed_transport(exc: BaseException) -> bool:
    """Le serveur ne répond plus : flux fermé, processus arrêté."""
    if anyio is not None and isinstance(
            exc, (anyio.ClosedResourceError, anyio.BrokenResourceError, anyio.EndOfStream)):
        return True
    return isinstance(exc, (BrokenPipeError, ConnectionError, EOFError)) or (
        "connection closed" in str(exc).lower())


def _http_status(exc: BaseException) -> Optional[int]:
    """Code HTTP d'une réponse refusée par un serveur distant."""
    leaf = _leaf(exc)
    if httpx is not None and isinstance(leaf, httpx.HTTPStatusError):
        return leaf.response.status_code
    return None


def _offers_oauth(exc: BaseException) -> bool:
    """Accès refusé par un serveur qui annonce sa connexion par compte (spécification
    MCP : réponse 401 avec « WWW-Authenticate: Bearer resource_metadata=… »)."""
    leaf = _leaf(exc)
    if httpx is None or not isinstance(leaf, httpx.HTTPStatusError):
        return False
    header = leaf.response.headers.get("www-authenticate", "")
    return leaf.response.status_code == 401 and "resource_metadata" in header.lower()


def _reason(exc: BaseException) -> str:
    """Message lisible d'une erreur de serveur MCP (jamais vide)."""
    leaf = _leaf(exc)
    status = _http_status(leaf)
    if status is not None:
        return f"HTTP {status}"
    if httpx is not None and isinstance(leaf, (httpx.ConnectError, httpx.ConnectTimeout)):
        return "serveur injoignable"
    if _closed_transport(leaf):
        return "connexion au serveur fermée"
    return str(leaf).strip() or type(leaf).__name__


def describe_error(exc: BaseException) -> str:
    """Message lisible d'une erreur de serveur MCP, pour l'interface."""
    return _reason(exc)


class MCPPromptError(Exception):
    """Commande « /serveur:prompt » impossible à dérouler : arguments requis absents
    (missing), ou erreur du serveur (le message)."""

    def __init__(self, message: str = "", missing: Optional[List[str]] = None):
        super().__init__(message)
        self.missing = list(missing or [])


# nom=valeur dans le texte d'une commande « /serveur:prompt » (valeur entre guillemets possible)
_PROMPT_ARG_RE = re.compile(r"""(?<!\S)([A-Za-z_][\w-]*)=("([^"]*)"|'([^']*)'|(\S+))""")
# Variables d'un modèle d'URI (RFC 6570, niveaux 1 à 3)
_TEMPLATE_VAR_RE = re.compile(r"\{([+#./;?&]?)([A-Za-z0-9_.,%]+)\}")


def prompt_arguments(spec: List[Dict[str, Any]], text: str) -> Tuple[Dict[str, str], str]:
    """Arguments d'un prompt MCP lus dans le texte qui suit sa commande.

    « nom=valeur » remplit l'argument de ce nom ; le reste du texte va au
    premier argument requis encore vide (sinon au premier vide). Renvoie aussi
    ce qui n'a trouvé aucun argument (ajouté après le prompt).
    """
    known = {item["name"] for item in spec}
    values: Dict[str, str] = {}

    def take(match: "re.Match[str]") -> str:
        name = match.group(1)
        if name not in known:
            return match.group(0)
        values[name] = next(group for group in match.group(3, 4, 5) if group is not None)
        return ""

    rest = re.sub(r"\s{2,}", " ", _PROMPT_ARG_RE.sub(take, text or "")).strip()
    if rest:
        target = next((item["name"] for item in spec
                       if item.get("required") and item["name"] not in values), None)
        target = target or next((item["name"] for item in spec if item["name"] not in values), None)
        if target:
            values[target], rest = rest, ""
    return values, rest


def _prompt_text(result: Any) -> str:
    """Texte d'un prompt MCP déroulé (ses messages, ressources incluses)."""
    parts: List[str] = []
    for message in getattr(result, "messages", None) or []:
        content = getattr(message, "content", None)
        for block in content if isinstance(content, list) else [content]:
            if getattr(block, "type", None) == "resource":
                text = getattr(getattr(block, "resource", None), "text", None)
            else:
                text = getattr(block, "text", None)
            if text and str(text).strip():
                parts.append(str(text).strip())
    return "\n\n".join(parts)


def template_variables(template: str) -> List[str]:
    """Noms des variables d'un modèle d'URI de ressource (« file:///{path} » → path)."""
    names: List[str] = []
    for match in _TEMPLATE_VAR_RE.finditer(template or ""):
        for name in match.group(2).split(","):
            if name and name not in names:
                names.append(name)
    return names


def expand_template(template: str, values: Dict[str, str]) -> str:
    """URI d'une ressource : les variables du modèle remplacées (RFC 6570, niveaux 1 à 3)."""
    from urllib.parse import quote  # pylint: disable=import-outside-toplevel

    def replace(match: "re.Match[str]") -> str:
        operator, names = match.group(1), match.group(2).split(",")
        given = [(name, str(values.get(name, ""))) for name in names]
        if operator in ("+", "#"):
            joined = ",".join(quote(value, safe=":/?#[]@!$&'()*+,;=%") for _name, value in given)
            return ("#" if operator == "#" else "") + joined
        if operator in ("/", "."):
            return "".join(operator + quote(value, safe="") for _name, value in given)
        if operator in ("?", "&", ";"):
            separator = "&" if operator in ("?", "&") else ";"
            pairs = separator.join(f"{name}={quote(value, safe='')}" for name, value in given)
            return operator + pairs
        return ",".join(quote(value, safe="") for _name, value in given)

    return _TEMPLATE_VAR_RE.sub(replace, template or "")


def _tail(path: Path, lines: int = 6, limit: int = 800) -> str:
    """Dernières lignes non vides d'un journal (sortie d'erreur d'un serveur)."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    kept = [line.rstrip() for line in text.splitlines() if line.strip()][-lines:]
    return "\n".join(kept)[-limit:]


def _save_binary(server: str, tool: str, data: str, mime: Optional[str]) -> str:
    """Image, son ou fichier d'un résultat d'outil, enregistré dans OUTPUT_DIR."""
    raw = base64.b64decode(data or "")
    extension = mimetypes.guess_extension((mime or "").split(";")[0].strip()) or ".bin"
    if extension == ".jpe":
        extension = ".jpg"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = OUTPUT_DIR / f"{server}_{tool}_{stamp}_{uuid.uuid4().hex[:6]}{extension}"
    path.write_bytes(raw)
    return str(path.resolve())


def _result_text(server: str, tool: str, result: Any) -> str:
    """Résultat d'un appel d'outil MCP, tel qu'il est rendu au modèle.

    Le texte est gardé ; une image, un son ou un fichier sont enregistrés et
    remplacés par leur chemin (rendu tel quel en base64, une image de 400 x 300
    faisait 480 700 caractères, plus que tout le contexte du modèle) ; le tout
    est coupé à MAX_RESULT_CHARS. Une erreur signalée par le serveur (isError)
    commence par « [Error from MCP server … » : la fenêtre et la boucle d'outils la
    comptent comme un échec.
    """
    parts: List[str] = []
    # Parties écrites par le serveur (les autres sont de My_AI)
    written = set()
    for block in getattr(result, "content", None) or []:
        kind = getattr(block, "type", None)
        try:
            if kind in ("image", "audio"):
                path = _save_binary(server, tool, getattr(block, "data", ""),
                                    getattr(block, "mimeType", None))
                label = "Image saved" if kind == "image" else "Audio saved"
                parts.append(f"[{label}: {path}]")
            elif kind == "resource":
                resource = getattr(block, "resource", None)
                text = getattr(resource, "text", None)
                if text is not None:
                    written.add(len(parts))
                    parts.append(str(text))
                else:
                    path = _save_binary(server, tool, getattr(resource, "blob", ""),
                                        getattr(resource, "mimeType", None))
                    parts.append(f"[File saved: {path}]")
            elif kind == "resource_link":
                name = getattr(block, "name", "") or getattr(block, "uri", "")
                written.add(len(parts))
                parts.append(f"[Resource: {name} — {getattr(block, 'uri', '')}]")
            elif hasattr(block, "text"):
                written.add(len(parts))
                parts.append(str(block.text))
            else:
                written.add(len(parts))
                parts.append(str(block)[:500])
        except (OSError, ValueError) as exc:
            parts.append(f"[Unreadable « {kind} » content: {exc}]")
    structured = getattr(result, "structuredContent", None)
    if not parts and structured is not None:
        written.add(len(parts))
        parts.append(json.dumps(structured, ensure_ascii=False))
    # Une balise de contrôle du modèle dans l'une d'elles : toutes sont citées, avant la
    # limite de taille (utils/control_tokens.py)
    if has_marker("\n".join(parts)):
        parts = [quote_lines(part) if index in written else part
                 for index, part in enumerate(parts)]
    text = "\n".join(parts)
    if len(text) > MAX_RESULT_CHARS:
        text = (f"{text[:MAX_RESULT_CHARS]}\n[… result truncated: {len(text)} characters, "
                f"{MAX_RESULT_CHARS} kept]")
    if getattr(result, "isError", False) is True:
        return f"[Error from MCP server '{server}'] {text.strip() or 'error without a message'}"
    return text


def _run_loop_forever(loop: asyncio.AbstractEventLoop) -> None:
    """Fil de la boucle des serveurs MCP : tourne jusqu'à disconnect_all_sync()."""
    asyncio.set_event_loop(loop)
    try:
        loop.run_forever()
    finally:
        loop.close()


# ---------------------------------------------------------------------------
# Connexion à un serveur MCP externe
# ---------------------------------------------------------------------------

class _MCPServerConnection:  # pylint: disable=too-many-instance-attributes
    """Gère la connexion à un serveur MCP (stdio, HTTP ou SSE).

    Toute la vie de la connexion tient dans une seule tâche asyncio (_run) :
    anyio, sous le SDK, exige de refermer le transport et ClientSession dans la
    tâche qui les a ouverts, et la session ne sert que dans sa boucle. Les
    appels d'outils passent donc par la boucle où la connexion a été ouverte
    (cf. MCPManager._call_external).
    """

    def __init__(self, config: MCPServerConfig, on_state: Optional[Callable[[], None]] = None):
        self.config = config
        self.session: Optional[Any] = None  # ClientSession quand connecté
        self.tools: List[ToolSchema] = []
        # Prompts (commandes « /serveur:prompt ») et ressources (pièces jointes)
        self.prompts: List[Dict[str, Any]] = []
        self.resources: List[Dict[str, Any]] = []
        self.templates: List[Dict[str, Any]] = []
        # Nom et titre que se donne le serveur (initialize) : désignent aussi le
        # serveur dans un message (mcp_routing.aliases_of)
        self.server_title: Optional[str] = None
        self.state = "connecting"
        self.error_kind: Optional[str] = None
        self.error: Optional[str] = None
        self.error_log: str = ""
        self.connected_at: Optional[float] = None
        # Connexion OAuth : demandée depuis le menu MCP (navigateur ouvert), et
        # page de connexion en attente de l'utilisateur
        self.interactive = False
        self.auth_url: Optional[str] = None
        # Accès refusé par un serveur qui propose la connexion par compte (OAuth)
        self.oauth_offered = False
        self._on_state = on_state or (lambda: None)
        self._task: Optional["asyncio.Task[None]"] = None
        self._wake: Optional[asyncio.Event] = None
        self._stopping = False
        self._busy = 0
        self._log_file: Optional[Any] = None

    @property
    def log_path(self) -> Path:
        """Sortie d'erreur du serveur (ses messages, la cause d'un échec)."""
        return LOG_DIR / f"{self.config.name}.log"

    def _set_state(self, state: str, kind: Optional[str] = None, error: Optional[str] = None,
                   error_log: str = "") -> None:
        self.state, self.error_kind, self.error, self.error_log = state, kind, error, error_log
        self._on_state()

    async def connect(self, interactive: bool = False) -> bool:
        """Lance (ou joint) le serveur MCP et découvre ses outils, prompts et ressources.

        La connexion reste ouverte jusqu'à disconnect(), dans la boucle courante.
        interactive : une connexion OAuth peut ouvrir la page de connexion dans
        le navigateur (demandée depuis le menu MCP) ; sinon elle s'arrête sur
        « auth_required ».
        """
        if not MCP_SDK_AVAILABLE:
            print(f"⚠️ [MCP] SDK non installé. Ignoré : {self.config.name}")
            self._set_state("error", "sdk_missing", 'pip install "mcp>=1.30.0,<2"')
            return False

        loop = asyncio.get_running_loop()
        ready: "asyncio.Future[bool]" = loop.create_future()
        self._wake = asyncio.Event()
        self._stopping = False
        self.interactive = interactive
        self.auth_url = None
        self.oauth_offered = False
        self._set_state("connecting")
        self._task = loop.create_task(self._run(ready))
        # Garde-fou : une sortie imprévue de _run ne doit pas bloquer connect()
        self._task.add_done_callback(lambda _task: ready.done() or ready.set_result(False))
        return await ready

    def _params(self) -> Any:
        """Paramètres de lancement : variables ${VAR} remplacées, proxy transmis."""
        missing: set = set()
        command = expand_vars(self.config.command, missing).strip()
        args = [expand_vars(arg, missing) for arg in self.config.args]
        env = {key: expand_vars(value, missing) for key, value in (self.config.env or {}).items()}
        cwd = expand_vars(self.config.cwd, missing) if self.config.cwd else None
        if missing:
            raise _ConfigError("missing_env", ", ".join(sorted(missing)))
        if not command:
            raise _ConfigError("command_not_found", "")
        inherited = {key: os.environ[key] for key in INHERITED_ENV if os.environ.get(key)}
        params: Dict[str, Any] = {"command": command, "args": args,
                                  "env": {**inherited, **env} or None}
        if cwd:
            params["cwd"] = cwd
        return StdioServerParameters(**params)

    def _on_auth_url(self, url: Optional[str]) -> None:
        """Page de connexion OAuth ouverte (ou refermée) : le menu MCP la montre."""
        self.auth_url = url
        self._on_state()

    async def _open_transport(self, stack: Any) -> Any:
        """Transport du serveur : processus stdio, ou HTTP / SSE avec ses en-têtes et OAuth."""
        config = self.config
        if not config.remote:
            params = self._params()
            log = self._open_log()
            client = stdio_client(params, errlog=log) if log is not None else stdio_client(params)
            return await stack.enter_async_context(client)
        missing: set = set()
        url = expand_vars(config.url or "", missing).strip()
        headers = {key: expand_vars(value, missing) for key, value in (config.headers or {}).items()}
        if missing:
            raise _ConfigError("missing_env", ", ".join(sorted(missing)))
        if not url:
            raise _ConfigError("connection_failed", "url")
        auth = None
        if config.auth == "oauth":
            auth = mcp_oauth.make_provider(config.name, url, interactive=lambda: self.interactive,
                                           on_auth_url=self._on_auth_url)
        if config.transport == "sse":
            return await stack.enter_async_context(
                sse_client(url, headers=headers or None, auth=auth, timeout=30))
        http_client = await stack.enter_async_context(
            create_mcp_http_client(headers=headers or None, auth=auth))
        return await stack.enter_async_context(
            streamable_http_client(url, http_client=http_client))

    def _open_log(self) -> Optional[Any]:
        """Journal de la sortie d'erreur du serveur, vidé à chaque lancement."""
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            # pylint: disable-next=consider-using-with
            self._log_file = open(self.log_path, "w", encoding="utf-8", errors="replace")
        except OSError:
            self._log_file = None
        return self._log_file

    def _close_log(self) -> None:
        log, self._log_file = self._log_file, None
        if log is not None:
            with contextlib.suppress(OSError):
                log.close()

    def _fail(self, exc: BaseException, ready: "asyncio.Future[bool]") -> None:
        """État d'erreur et sa cause, d'après l'exception qui a fermé la connexion."""
        name = self.config.name
        leaf = _leaf(exc)
        self._close_log()
        journal = _tail(self.log_path) if not self.config.remote else ""
        status = _http_status(leaf)
        if isinstance(leaf, mcp_oauth.AuthRequired):
            print(f"🔐 [MCP] Serveur '{name}' : connexion au compte requise")
            self._set_state("error", "auth_required", None)
        elif status in (401, 403):
            print(f"🔐 [MCP] Serveur '{name}' : accès refusé (HTTP {status})")
            self.oauth_offered = self.config.auth != "oauth" and _offers_oauth(leaf)
            self._set_state("error", "auth_required", f"HTTP {status}")
        elif isinstance(leaf, mcp_oauth.AuthFailed):
            print(f"⚠️ [MCP] Serveur '{name}' : connexion au compte échouée ({leaf})")
            self._set_state("error", "auth_failed", str(leaf) or None)
        elif isinstance(leaf, FileNotFoundError):
            print(f"⚠️ [MCP] Commande introuvable pour '{name}': {self.config.command}. "
                  "Serveur ignoré.")
            self._set_state("error", "command_not_found", self.config.command, journal)
        elif ready.done():
            print(f"⚠️ [MCP] Serveur '{name}' arrêté : {_reason(exc)}")
            self._set_state("error", "stopped", _reason(exc), journal)
            self._restart_later()
        elif httpx is not None and isinstance(leaf, (httpx.ConnectError, httpx.ConnectTimeout)):
            print(f"⚠️ [MCP] Serveur '{name}' injoignable : {self.config.url}")
            self._set_state("error", "unreachable", self.config.url)
        elif status is not None:
            print(f"⚠️ [MCP] Serveur '{name}' : HTTP {status}")
            self._set_state("error", "connection_failed", f"HTTP {status}")
        elif isinstance(leaf, TimeoutError):
            print(f"⚠️ [MCP] Connexion échouée '{name}': pas de réponse en "
                  f"{CONNECT_TIMEOUT:.0f} s")
            self._set_state("error", "connect_timeout", f"{CONNECT_TIMEOUT:.0f}", journal)
        else:
            print(f"⚠️ [MCP] Connexion échouée '{name}': {_reason(exc)}")
            self._set_state("error", "connection_failed", _reason(exc), journal)

    async def _run(self, ready: "asyncio.Future[bool]") -> None:
        """Ouvre la connexion, signale qu'elle est prête, puis la garde jusqu'à l'arrêt."""
        name = self.config.name
        try:
            async with AsyncExitStack() as stack:
                transport = await self._open_transport(stack)
                # clientInfo : le serveur sait que c'est My_AI (nom, version, site, logo)
                self.session = await stack.enter_async_context(
                    ClientSession(transport[0], transport[1], message_handler=self._on_message,
                                  client_info=mcp_identity.client_info())
                )
                # Connexion au compte (OAuth) : le temps de se connecter dans le navigateur
                limit = CONNECT_TIMEOUT + (mcp_oauth.LOGIN_TIMEOUT if self.interactive else 0)
                with anyio.fail_after(limit):
                    initialized = await self.session.initialize()
                    capabilities = getattr(initialized, "capabilities", None)
                    info = getattr(initialized, "serverInfo", None)
                    self.server_title = (getattr(info, "title", None)
                                         or getattr(info, "name", None) or None)
                    await self._discover(capabilities)
                self.auth_url = None
                print(f"✅ [MCP] Serveur '{name}' connecté — {len(self.tools)} outils"
                      + (f", {len(self.prompts)} prompts" if self.prompts else "")
                      + (f", {len(self.resources) + len(self.templates)} ressources"
                         if self.resources or self.templates else ""))
                self.connected_at = time.monotonic()
                self._set_state("connected")
                ready.set_result(True)
                await self._watch()

        except _ConfigError as exc:
            print(f"⚠️ [MCP] Serveur '{name}' non lancé : {exc.kind} {exc.detail}".rstrip())
            self._set_state("error", exc.kind, exc.detail)
        except Exception as exc:  # pylint: disable=broad-except
            # En sortant du « async with », le serveur est arrêté : rien ne traîne
            self._fail(exc, ready)
        finally:
            self.session = None
            self.auth_url = None
            self._close_log()
            if self._stopping and self.state in ("connected", "connecting"):
                self._set_state("disabled" if not self.config.enabled else "connecting")
            if not ready.done():
                ready.set_result(False)

    async def _discover(self, capabilities: Any) -> None:
        """Outils, prompts et ressources annoncés par le serveur.

        Sans capacités connues (serveur ancien), seuls les outils sont lus ; un
        prompt ou une ressource illisible ne ferme pas la connexion.
        """
        if capabilities is None or getattr(capabilities, "tools", None) is not None:
            listed = await self._list_all("list_tools", "tools")
            self.tools = [
                ToolSchema(
                    name=f"{self.config.name}__{t.name}",  # namespace
                    description=t.description or "",
                    parameters=_input_schema(t),
                    title=_tool_title(t),
                    read_only=_hint(t, "readOnlyHint"),
                    destructive=_hint(t, "destructiveHint"),
                )
                for t in listed
            ]
            for tool in self.tools:
                tool.weight = mcp_routing.estimate_tokens(tool.to_ollama_format())
        if getattr(capabilities, "prompts", None) is not None:
            await self._refresh("prompts")
        if getattr(capabilities, "resources", None) is not None:
            await self._refresh("resources")

    async def _refresh(self, kind: str) -> None:
        """Relit les prompts ou les ressources du serveur (au départ, puis s'il le signale)."""
        try:
            if kind == "prompts":
                self.prompts = [
                    {
                        "name": p.name,
                        "title": getattr(p, "title", None) or None,
                        "description": p.description or "",
                        "arguments": [
                            {"name": a.name, "description": a.description or "",
                             "required": bool(a.required)}
                            for a in (p.arguments or [])
                        ],
                    }
                    for p in await self._list_all("list_prompts", "prompts")
                ]
            elif kind == "resources":
                self.resources = [
                    {"uri": str(r.uri), "name": r.name, "title": getattr(r, "title", None) or None,
                     "description": r.description or "", "mime_type": r.mimeType}
                    for r in await self._list_all("list_resources", "resources")
                ]
                try:
                    listed = await self._list_all("list_resource_templates", "resourceTemplates")
                except Exception:  # pylint: disable=broad-except
                    listed = []  # modèles facultatifs
                self.templates = [
                    {"uri_template": t.uriTemplate, "name": t.name,
                     "title": getattr(t, "title", None) or None,
                     "description": t.description or "", "mime_type": t.mimeType,
                     "variables": template_variables(t.uriTemplate)}
                    for t in listed
                ]
            elif kind == "tools":
                await self._discover(None)
        except Exception as exc:  # pylint: disable=broad-except
            print(f"⚠️ [MCP] Serveur '{self.config.name}' : {kind} illisibles ({_reason(exc)})")

    async def _list_all(self, method: str, attribute: str) -> List[Any]:
        """Toute une liste du serveur (outils, prompts, ressources), page après page."""
        lister = getattr(self.session, method)
        response = await lister()
        items = list(getattr(response, attribute))
        cursor = getattr(response, "nextCursor", None)
        while cursor:
            try:
                from mcp import types as mcp_types  # pylint: disable=import-outside-toplevel
                response = await lister(params=mcp_types.PaginatedRequestParams(cursor=cursor))
            except (ImportError, AttributeError, TypeError):
                response = await lister(cursor)
            items.extend(getattr(response, attribute))
            cursor = getattr(response, "nextCursor", None)
        return items

    async def _on_message(self, message: Any) -> None:
        """Notification du serveur : ses outils, prompts ou ressources ont changé."""
        method = getattr(getattr(message, "root", message), "method", "")
        kind = {"notifications/tools/list_changed": "tools",
                "notifications/prompts/list_changed": "prompts",
                "notifications/resources/list_changed": "resources"}.get(method)
        if kind is None or self.session is None:
            return

        async def refresh() -> None:
            await self._refresh(kind)
            self._on_state()

        # Pas dans la boucle de réception de la session : elle attend sa réponse
        asyncio.get_running_loop().create_task(refresh())

    async def _watch(self) -> None:
        """Connexion gardée jusqu'à disconnect() ; un serveur qui ne répond plus lève."""
        while True:
            with anyio.move_on_after(PING_INTERVAL):
                await self._wake.wait()
            if self._stopping:
                return
            self._wake.clear()
            if self._busy:
                continue  # un appel en cours a son propre délai
            with anyio.fail_after(PING_TIMEOUT):
                await self.session.send_ping()

    def _restart_later(self) -> None:
        """Arrêt imprévu d'un serveur qui avait tenu : une relance, RESTART_DELAY s après."""
        lasted = time.monotonic() - (self.connected_at or time.monotonic())
        if self._stopping or not self.config.enabled or lasted < STABLE_AFTER:
            return
        self.connected_at = None  # une seule relance par connexion réussie

        async def restart() -> None:
            await asyncio.sleep(RESTART_DELAY)
            if not self._stopping and self.config.enabled and self.state == "error":
                print(f"🔁 [MCP] Relance du serveur '{self.config.name}'")
                await self.connect()

        asyncio.get_running_loop().create_task(restart())

    async def _request(self, call: Callable[[], Any]) -> Any:
        """Requête au serveur (outil, prompt, ressource) : délai du serveur, ping si elle échoue."""
        if not self.session:
            raise RuntimeError(f"Serveur MCP '{self.config.name}' non connecté")
        self._busy += 1
        try:
            return await call()
        except Exception as exc:
            if "timed out" in str(exc).lower():
                raise TimeoutError(f"pas de réponse en {self.config.timeout:.0f} s") from exc
            # Serveur peut-être arrêté : le ping le vérifie tout de suite
            if self._wake is not None:
                self._wake.set()
            raise
        finally:
            self._busy -= 1

    async def call_tool(self, original_tool_name: str, arguments: Dict) -> str:
        """Appelle un outil sur ce serveur MCP avec les arguments donnés."""
        timeout = timedelta(seconds=self.config.timeout)
        result = await self._request(lambda: self.session.call_tool(
            original_tool_name, arguments, read_timeout_seconds=timeout))
        return _result_text(self.config.name, original_tool_name, result)

    async def get_prompt(self, name: str, arguments: Dict[str, str]) -> str:
        """Texte d'un prompt du serveur, ses arguments remplis."""
        result = await self._request(lambda: self.session.get_prompt(name, arguments or None))
        return _prompt_text(result)

    async def read_resource(self, uri: str) -> List[Tuple[str, Optional[str], Any]]:
        """Contenus d'une ressource : (uri, type MIME, texte ou octets) pour chacun."""
        from pydantic import AnyUrl  # pylint: disable=import-outside-toplevel

        result = await self._request(lambda: self.session.read_resource(AnyUrl(uri)))
        contents = []
        for item in getattr(result, "contents", None) or []:
            text = getattr(item, "text", None)
            data: Any = text if text is not None else base64.b64decode(
                getattr(item, "blob", "") or "")
            contents.append((str(getattr(item, "uri", uri)), getattr(item, "mimeType", None), data))
        return contents

    async def disconnect(self):
        """Ferme la connexion et arrête le serveur MCP (dans la boucle de connect())."""
        task, self._task = self._task, None
        self._stopping = True
        if self._wake is not None:
            self._wake.set()
        if task is None:
            return
        if self.state == "connecting":
            task.cancel()  # lancement ou initialisation en cours : sans attendre leur délai
        await asyncio.gather(task, return_exceptions=True)


# ---------------------------------------------------------------------------
# MCPManager — gestionnaire central
# ---------------------------------------------------------------------------

class MCPManager:
    """
    Gestionnaire central d'outils pour le projet.

    Deux couches :
    1. Outils locaux (in-process) — toujours disponibles, 0 dépendance
    2. Serveurs MCP externes (stdio) — optionnels, enrichissement progressif

    Usage dans AIEngine :
        manager = MCPManager()
        manager.register_local_tool(...)   # enregistrer les capacités existantes
        manager.connect_external_servers_sync()  # optionnel
        tools = manager.get_ollama_tools()  # passer à Ollama
        result = manager.execute_tool_sync(name, args)

    Menu MCP de la fenêtre : servers_status(), set_server_enabled(),
    restart_server(), add_server(), remove_server() ; on_change() est appelé
    (depuis le fil des serveurs) à chaque changement d'état.
    """

    def __init__(self):
        self._local_tools: Dict[str, LocalTool] = {}
        self._server_configs: Dict[str, MCPServerConfig] = {}
        self._server_connections: Dict[str, _MCPServerConnection] = {}
        self._external_tools: Dict[str, tuple] = {}  # name → (server_name, original_name)
        self._connected = False
        self._closed = False
        # Boucle asyncio des serveurs ouverts par les wrappers synchrones : elle
        # tourne dans son propre fil et garde leurs sessions entre deux appels
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_lock = threading.Lock()
        self._lock = threading.RLock()
        self.on_change: Optional[Callable[[], None]] = None
        # Tokens accordés aux définitions des outils externes à chaque message
        # (AIEngine le règle d'après le num_ctx du modèle), et similarité
        # message ↔ outil (modèle d'embeddings, chargé à la première demande)
        self.tool_budget = mcp_routing.budget_for(None)
        self._scorer: Optional[Any] = None

    # ------------------------------------------------------------------
    # Enregistrement des outils locaux
    # ------------------------------------------------------------------

    def register_local_tool(
        self,
        name: str,
        description: str,
        parameters: Dict[str, Any],
        callable_fn: Callable,
    ):
        """
        Enregistre une fonction Python locale comme outil Ollama.

        Args:
            name: Nom de l'outil (snake_case, ex: "web_search")
            description: Description claire pour que le LLM sache quand l'utiliser
            parameters: JSON Schema des paramètres
            callable_fn: Fonction sync ou async à appeler
        """
        schema = ToolSchema(name=name, description=description, parameters=parameters)
        self._local_tools[name] = LocalTool(schema=schema, callable=callable_fn)
        print(f"🔧 [MCP] Outil local enregistré : {name}")

    # ------------------------------------------------------------------
    # Enregistrement des serveurs MCP externes
    # ------------------------------------------------------------------

    def register_mcp_server(self, config: MCPServerConfig):
        """Enregistre un serveur MCP externe, activé ou non (ne le connecte pas encore)."""
        if not SERVER_NAME_RE.match(config.name):
            print(f"⚠️ [MCP] Nom de serveur refusé : '{config.name}' (lettres, chiffres, - et _, "
                  "32 caractères, sans « __ »)")
            return
        with self._lock:
            self._server_configs[config.name] = config
        if config.enabled:
            print(f"📦 [MCP] Serveur enregistré : {config.name} ({config.command})")

    def register_mcp_server_from_dict(self, name: str, server_dict: Dict, source: str = "config"):
        """Enregistre depuis un dictionnaire de config (config.yaml, data/mcp_servers.json)."""
        self.register_mcp_server(MCPServerConfig.from_dict(name, server_dict, source))

    # ------------------------------------------------------------------
    # Connexion aux serveurs MCP externes
    # ------------------------------------------------------------------

    def _enabled_names(self) -> List[str]:
        with self._lock:
            return [name for name, config in self._server_configs.items() if config.enabled]

    async def connect_external_servers(self):
        """
        Tente de se connecter à tous les serveurs MCP activés.
        Les erreurs sont gérées gracieusement : un serveur indisponible
        n'empêche pas le reste de fonctionner.
        """
        names = self._enabled_names()
        if not names:
            return

        if not MCP_SDK_AVAILABLE:
            print(
                "⚠️ [MCP] SDK non disponible. Installez : pip install mcp\n"
                "   Les serveurs MCP externes seront ignorés.\n"
                "   Les outils locaux restent disponibles."
            )
            self._changed()
            return

        results = await asyncio.gather(*(self._connect(name) for name in names),
                                       return_exceptions=True)
        for name, result in zip(names, results):
            if isinstance(result, Exception):
                print(f"⚠️ [MCP] Erreur connexion '{name}': {_reason(result)}")

        total = len(self._local_tools) + len(self._external_tools)
        print(f"\n🎯 [MCP] Total outils disponibles : {total}")
        print(
            f"   • {len(self._local_tools)} outils locaux\n"
            f"   • {len(self._external_tools)} outils MCP externes"
        )
        self._connected = True

    async def _connect(self, name: str, interactive: bool = False) -> bool:
        """Connecte ce serveur (après avoir arrêté sa connexion précédente).

        interactive : depuis le menu MCP ; une connexion OAuth peut alors ouvrir
        la page de connexion dans le navigateur.
        """
        with self._lock:
            config = self._server_configs.get(name)
            previous = self._server_connections.get(name)
        if previous is not None:
            await previous.disconnect()
        if config is None or not config.enabled or self._closed:
            self._changed()
            return False
        conn = _MCPServerConnection(config, self._changed)
        with self._lock:
            self._server_connections[name] = conn
        return await conn.connect(interactive=interactive)

    async def _disconnect(self, name: str) -> None:
        with self._lock:
            conn = self._server_connections.get(name)
        if conn is not None:
            await conn.disconnect()
        self._changed()

    def connect_external_servers_sync(self, timeout: float = 60.0):
        """Wrapper synchrone pour connect_external_servers().

        Les sessions s'ouvrent dans la boucle des serveurs MCP, qui leur survit.
        Avec asyncio.run, la boucle se fermait dès la connexion faite : les
        serveurs étaient arrêtés aussitôt et chaque appel d'outil échouait.
        Sans serveur activé, aucune boucle n'est lancée : son fil resterait
        en vie jusqu'à la fin du processus, sans rien à servir.
        """
        if not self._enabled_names():
            return
        try:
            self._run_in_loop(self.connect_external_servers(), timeout)
        except concurrent.futures.TimeoutError:
            # La connexion continue dans la boucle (premier npx qui télécharge…)
            print(f"⚠️ [MCP] Serveurs MCP toujours en connexion après {timeout:.0f} s")

    def _servers_loop(self) -> asyncio.AbstractEventLoop:
        """Boucle asyncio des serveurs MCP, lancée dans son fil au premier besoin."""
        with self._loop_lock:
            if self._loop is None:
                loop = asyncio.new_event_loop()
                threading.Thread(
                    target=_run_loop_forever, args=(loop,), name="mcp-servers", daemon=True
                ).start()
                self._loop = loop
            return self._loop

    def _run_in_loop(self, coro, timeout: float):
        """Exécute une coroutine dans la boucle des serveurs MCP et attend son résultat."""
        return asyncio.run_coroutine_threadsafe(coro, self._servers_loop()).result(timeout)

    def _submit(self, coro) -> "concurrent.futures.Future":
        """Lance une coroutine dans la boucle des serveurs MCP, sans attendre."""
        return asyncio.run_coroutine_threadsafe(coro, self._servers_loop())

    def _changed(self) -> None:
        """Un serveur a changé d'état : outils proposés recalculés, puis on_change()."""
        with self._lock:
            self._external_tools = {
                tool.name: (name, tool.name.split("__", 1)[1])
                for name, conn in self._server_connections.items()
                if conn.state == "connected"
                for tool in conn.tools
            }
        callback = self.on_change
        if callback is not None:
            try:
                callback()
            except Exception as exc:  # pylint: disable=broad-except
                print(f"⚠️ [MCP] Notification d'état : {exc}")

    # ------------------------------------------------------------------
    # Menu MCP : état et réglages des serveurs, à chaud
    # ------------------------------------------------------------------

    def server_names(self) -> List[str]:
        """Serveurs enregistrés, dans l'ordre de la configuration."""
        with self._lock:
            return list(self._server_configs)

    def server_config(self, name: str) -> Optional[MCPServerConfig]:
        """Configuration d'un serveur enregistré."""
        with self._lock:
            return self._server_configs.get(name)

    def server_status(self, name: str) -> Optional[Dict[str, Any]]:
        """État d'un serveur pour le menu MCP (variables d'environnement : noms seulement)."""
        with self._lock:
            config = self._server_configs.get(name)
            conn = self._server_connections.get(name)
        if config is None:
            return None
        kind = error = None
        log = ""
        if not config.enabled:
            state = "disabled"
        elif not MCP_SDK_AVAILABLE:
            state, kind, error = "error", "sdk_missing", 'pip install "mcp>=1.30.0,<2"'
        elif conn is None:
            state = "connecting"  # lancement pas encore commencé
        else:
            state = conn.state
            if state == "error":
                kind, error, log = conn.error_kind, conn.error, conn.error_log
        connected = conn is not None and state == "connected"
        tools = conn.tools if connected else []
        return {
            "name": name,
            "enabled": config.enabled,
            "state": state,
            "error_kind": kind,
            "error": error,
            "error_log": log,
            "source": config.source,
            "transport": config.transport,
            "command": config.command,
            "args": list(config.args),
            "env": sorted(config.env or {}),
            "cwd": config.cwd,
            "url": config.url,
            # En-têtes (jeton…) : noms seulement, comme les variables
            "headers": sorted(config.headers or {}),
            "auth": config.auth,
            # Compte OAuth connecté (jetons gardés dans data/mcp_oauth.json)
            "signed_in": bool(config.auth == "oauth" and config.url
                              and mcp_oauth.has_tokens(name, config.url)),
            # Page de connexion OAuth ouverte, en attente de l'utilisateur
            "auth_url": conn.auth_url if conn is not None and state == "connecting" else None,
            # Accès refusé, mais le serveur propose la connexion par compte :
            # le menu offre « Se connecter » sans passer par le formulaire
            "oauth_offered": bool(conn is not None and kind == "auth_required"
                                  and conn.oauth_offered),
            "timeout": config.timeout,
            "confirm": config.confirm,
            "allowed_tools": list(config.allowed_tools),
            "disabled_tools": list(config.disabled_tools),
            # Poids des outils proposés à l'IA (tokens estimés) et ce qu'en fait
            # chaque message : « always », offerts en entier ; « on_demand », ceux
            # qui servent le message (mcp_routing) ; budget : la place de tous
            # les outils externes dans le prompt
            **self._weight_status(config, tools),
            "tools": [
                {
                    "name": tool.name.split("__", 1)[1],
                    "title": tool.title,
                    "description": tool.description,
                    "read_only": tool.read_only,
                    "destructive": tool.destructive,
                    # Appel soumis à l'accord de l'utilisateur (confirmation_for)
                    "confirm": self._needs_confirmation(config, tool),
                    "allowed": tool.name.split("__", 1)[1] in config.allowed_tools,
                    # Proposé à l'IA (menu MCP), son poids, trop gros pour le modèle
                    "offered": tool.name.split("__", 1)[1] not in config.disabled_tools,
                    "weight": tool.weight,
                    "too_big": tool.weight > self.tool_budget,
                }
                for tool in tools
            ],
            "prompts": [{**prompt, "command": f"{name}:{prompt['name']}"}
                        for prompt in (conn.prompts if connected else [])],
            "resources": list(conn.resources if connected else []),
            "templates": list(conn.templates if connected else []),
        }

    def _weight_status(self, config: MCPServerConfig, tools: List[ToolSchema]) -> Dict[str, Any]:
        """Poids des outils proposés à l'IA, et s'ils sont offerts à chaque message."""
        offered = [tool.weight for tool in tools
                   if tool.name.split("__", 1)[1] not in config.disabled_tools
                   and tool.weight <= self.tool_budget]
        weight = sum(offered)
        return {
            "weight": weight,
            "mode": "always" if weight <= mcp_routing.LIGHT_SERVER_TOKENS else "on_demand",
            "budget": self.tool_budget,
        }

    def servers_status(self) -> List[Dict[str, Any]]:
        """État de tous les serveurs enregistrés."""
        return [status for name in self.server_names()
                if (status := self.server_status(name)) is not None]

    def set_server_enabled(self, name: str, enabled: bool) -> None:
        """Active (connexion lancée en arrière-plan) ou désactive (serveur arrêté)."""
        with self._lock:
            config = self._server_configs.get(name)
            if config is None:
                raise KeyError(name)
            config.enabled = enabled
        if enabled:
            self.restart_server(name)  # « connecting » tout de suite
        else:
            self._stop(name)

    def restart_server(self, name: str, interactive: bool = False) -> None:
        """Relance un serveur activé (après une erreur, ou une configuration changée).

        interactive : demandé depuis le menu MCP (connexion OAuth possible).
        """
        with self._lock:
            if name not in self._server_configs:
                raise KeyError(name)
            conn = self._server_connections.pop(name, None)
        self._changed()
        if conn is not None:
            self._stop_connection(conn)
        self._submit(self._connect(name, interactive=interactive))

    def login_server(self, name: str) -> None:
        """Connexion au compte (OAuth) : la page de connexion s'ouvre dans le navigateur.

        Un serveur distant sans OAuth y passe (il l'a proposé en refusant l'accès) :
        à l'appelant d'enregistrer ce choix (data/mcp_servers.json).
        """
        with self._lock:
            config = self._server_configs.get(name)
            if config is not None and config.remote:
                config.auth = "oauth"
        self.restart_server(name, interactive=True)

    def logout_server(self, name: str) -> None:
        """Déconnexion du compte (OAuth) : jetons oubliés, serveur relancé sans eux."""
        mcp_oauth.forget(name)
        self.restart_server(name)

    def add_server(self, config: MCPServerConfig) -> None:
        """Ajoute ou remplace un serveur, connecté aussitôt s'il est activé."""
        if not SERVER_NAME_RE.match(config.name):
            raise ValueError(config.name)
        with self._lock:
            previous = self._server_connections.pop(config.name, None)
            self._server_configs[config.name] = config
        if previous is not None:
            self._stop_connection(previous)
        self._changed()
        if config.enabled:
            self._submit(self._connect(config.name))

    def remove_server(self, name: str) -> None:
        """Arrête et oublie un serveur."""
        with self._lock:
            self._server_configs.pop(name, None)
            conn = self._server_connections.pop(name, None)
        if conn is not None:
            self._stop_connection(conn)
        self._changed()

    def _stop(self, name: str) -> None:
        with self._lock:
            conn = self._server_connections.get(name)
        if conn is not None:
            self._stop_connection(conn)
        self._changed()

    def _stop_connection(self, conn: _MCPServerConnection, timeout: float = 10.0) -> None:
        """Arrête le processus d'un serveur (jusqu'à timeout s)."""
        if self._loop is None:
            return
        try:
            self._run_in_loop(conn.disconnect(), timeout)
        except Exception as exc:  # pylint: disable=broad-except
            print(f"⚠️ [MCP] Arrêt du serveur '{conn.config.name}' : {_reason(exc)}")

    # ------------------------------------------------------------------
    # Interface vers Ollama
    # ------------------------------------------------------------------

    def get_ollama_tools(self) -> List[Dict]:
        """
        Retourne tous les outils disponibles au format attendu par l'API
        Ollama (/api/chat avec le champ "tools"). Les outils d'un serveur
        non connecté (arrêté, en erreur, désactivé) n'y sont pas.
        """
        tools = [local_tool.schema.to_ollama_format() for local_tool in self._local_tools.values()]
        with self._lock:
            connections = list(self._server_connections.values())
        for conn in connections:
            if conn.state == "connected":
                tools.extend(tool_schema.to_ollama_format() for tool_schema in conn.tools)
        return tools

    def has_tools(self) -> bool:
        """Indique si au moins un outil (local ou externe) est disponible."""
        return bool(self._local_tools or self._external_tools)

    # ------------------------------------------------------------------
    # Outils offerts au modèle, message par message (mcp_routing)
    # ------------------------------------------------------------------

    def set_scorer(self, scorer: Any) -> None:
        """Similarité message ↔ outil utilisée par la sélection (tests, réglages)."""
        self._scorer = scorer

    def _routing_scorer(self) -> Any:
        if self._scorer is None:
            self._scorer = mcp_routing.EmbeddingScorer()
        return self._scorer

    def _routed_servers(self) -> List[mcp_routing.RoutedServer]:
        """Serveurs connectés et leurs outils proposés à l'IA, dans l'ordre du menu."""
        with self._lock:
            pairs = [(self._server_configs.get(name), conn)
                     for name, conn in self._server_connections.items()]
        servers = []
        for config, conn in pairs:
            if config is None or conn.state != "connected":
                continue
            disabled = set(config.disabled_tools)
            tools = [
                mcp_routing.RoutedTool(
                    name=tool.name,
                    text=mcp_routing.tool_text(tool.name.split("__", 1)[1], tool.title,
                                               tool.description),
                    weight=tool.weight or mcp_routing.estimate_tokens(tool.to_ollama_format()),
                    definition=tool.to_ollama_format(),
                    read_only=tool.read_only,
                )
                for tool in conn.tools if tool.name.split("__", 1)[1] not in disabled
            ]
            if tools:
                servers.append(mcp_routing.RoutedServer(
                    name=config.name,
                    aliases=mcp_routing.aliases_of(config.name, conn.server_title),
                    tools=tools,
                ))
        return servers

    def tools_for_turn(self, message: str, sticky: Any = (), recent_tools: Any = (),
                       ) -> Tuple[List[Dict], mcp_routing.Routing]:
        """Outils offerts au modèle pour ce message : les outils intégrés, les serveurs
        légers en entier, et d'un serveur lourd ce qui sert ce message (mcp_routing).

        sticky : serveurs dont la conversation vient de se servir ; recent_tools :
        outils (serveur__outil) qu'elle vient d'appeler.
        """
        local = [tool.schema.to_ollama_format() for tool in self._local_tools.values()]
        routing = mcp_routing.route(message, self._routed_servers(), self.tool_budget,
                                    sticky=sticky, scorer=self._routing_scorer(),
                                    recent_tools=recent_tools)
        return local + routing.tools, routing

    def base_tools(self) -> List[Dict]:
        """Le début de prompt commun à tous les messages : les outils intégrés et ceux
        des serveurs légers (lecture d'avance du prompt, AIEngine.prime_chat_prompt)."""
        local = [tool.schema.to_ollama_format() for tool in self._local_tools.values()]
        routing = mcp_routing.route("", self._routed_servers(), self.tool_budget,
                                    light_only=True)
        return local + routing.tools

    def named_servers(self, message: str) -> List[str]:
        """Serveurs connectés que le message nomme (« dans mon Notion… »)."""
        return [server.name for server in self._routed_servers()
                if mcp_routing.mentions(message, server.aliases)]

    def named_unavailable(self, message: str) -> List[str]:
        """Serveurs que le message nomme, présents dans le menu MCP mais pas connectés
        (désactivés, en erreur, connexion requise) : le modèle doit le dire."""
        with self._lock:
            configs = list(self._server_configs.values())
            connections = dict(self._server_connections)
        found = []
        for config in configs:
            conn = connections.get(config.name)
            if conn is not None and conn.state == "connected":
                continue
            aliases = mcp_routing.aliases_of(config.name, getattr(conn, "server_title", None))
            if mcp_routing.mentions(message, aliases):
                found.append(config.name)
        return found

    def set_tool_offered(self, server: str, tool: str, offered: bool = True) -> List[str]:
        """« Proposé à l'IA » pour cet outil (ou non) ; renvoie les outils retirés du serveur."""
        with self._lock:
            config = self._server_configs.get(server)
            if config is None:
                raise KeyError(server)
            names = [name for name in config.disabled_tools if name != tool]
            if not offered:
                names.append(tool)
            config.disabled_tools = sorted(names)
            result = list(config.disabled_tools)
        self._changed()
        return result

    # ------------------------------------------------------------------
    # Confirmation avant un appel
    # ------------------------------------------------------------------

    @staticmethod
    def _needs_confirmation(config: MCPServerConfig, tool: ToolSchema) -> bool:
        original = tool.name.split("__", 1)[1]
        if config.confirm == "never" or original in config.allowed_tools:
            return False
        # auto : un outil déclaré en lecture seule par son serveur passe sans accord
        return not (config.confirm == "auto" and tool.read_only is True)

    def confirmation_for(self, tool_name: str) -> Optional[Dict[str, Any]]:
        """Ce que montre la demande d'accord avant d'appeler cet outil externe, ou None.

        Un outil qui n'est pas déclaré en lecture seule par son serveur peut
        modifier quelque chose (fichier, dépôt, compte en ligne…) : l'utilisateur
        l'accepte une fois, toujours, ou le refuse. Les outils intégrés de My_AI
        ne passent pas par ici (delete_local_file a sa propre confirmation).
        """
        external = self._external_tools.get(tool_name)
        if external is None:
            return None
        server, original = external
        with self._lock:
            config = self._server_configs.get(server)
            conn = self._server_connections.get(server)
        schema = next((tool for tool in (conn.tools if conn else []) if tool.name == tool_name),
                      None)
        if config is None or schema is None or not self._needs_confirmation(config, schema):
            return None
        return {
            "server": server,
            "tool": original,
            "title": schema.title,
            "description": schema.description,
            "destructive": schema.destructive is True,
            "read_only": schema.read_only,
        }

    def allow_tool(self, server: str, tool: str, allowed: bool = True) -> List[str]:
        """« Toujours autoriser » cet outil (ou le retirer) ; renvoie la liste du serveur."""
        with self._lock:
            config = self._server_configs.get(server)
            if config is None:
                raise KeyError(server)
            names = [name for name in config.allowed_tools if name != tool]
            if allowed:
                names.append(tool)
            config.allowed_tools = sorted(names)
            result = list(config.allowed_tools)
        self._changed()
        return result

    # ------------------------------------------------------------------
    # Prompts (commandes « /serveur:prompt ») et ressources
    # ------------------------------------------------------------------

    def _live(self, server: str) -> Optional[_MCPServerConnection]:
        """Connexion d'un serveur connecté, ou None."""
        with self._lock:
            conn = self._server_connections.get(server)
        return conn if conn is not None and conn.state == "connected" else None

    def prompt_commands(self, prefix: str = "") -> List[Dict[str, Any]]:
        """Prompts des serveurs connectés, en commandes « /serveur:prompt » (autocomplétion)."""
        wanted = prefix.lstrip("/").casefold()
        commands = []
        for server in self.server_names():
            conn = self._live(server)
            for prompt in conn.prompts if conn else []:
                command = f"{server}:{prompt['name']}"
                if command.casefold().startswith(wanted) or prompt["name"].casefold().startswith(wanted):
                    commands.append({"command": command, "title": prompt["title"] or prompt["name"],
                                     "description": prompt["description"], "server": server,
                                     "arguments": prompt["arguments"]})
        return commands

    def expand_prompt(self, text: str) -> Optional[str]:
        """Déroule « /serveur:prompt texte » avec le prompt du serveur ; None si ce n'en est pas un.

        Le texte qui suit la commande remplit ses arguments (prompt_arguments) ;
        lève MCPPromptError si un argument requis manque ou si le serveur refuse.
        """
        match = re.match(r"^/([A-Za-z0-9][A-Za-z0-9_-]*):(\S+)\s*(.*)$", (text or "").strip(),
                         re.DOTALL)
        if not match:
            return None
        server, name, rest = match.groups()
        conn = self._live(server)
        prompt = next((item for item in (conn.prompts if conn else []) if item["name"] == name),
                      None)
        if conn is None or prompt is None:
            return None
        values, leftover = prompt_arguments(prompt["arguments"], rest)
        missing = [item["name"] for item in prompt["arguments"]
                   if item["required"] and not values.get(item["name"])]
        if missing:
            raise MCPPromptError(missing=missing)
        future = asyncio.run_coroutine_threadsafe(conn.get_prompt(name, values), self._servers_loop())
        try:
            expanded = future.result(conn.config.timeout + 10)
        except Exception as exc:  # pylint: disable=broad-except
            future.cancel()
            raise MCPPromptError(_reason(exc)) from exc
        return f"{expanded}\n\n{leftover}".strip() if leftover else expanded

    def resources_listing(self) -> Dict[str, List[Dict[str, Any]]]:
        """Ressources et modèles de ressources des serveurs connectés (pièces jointes)."""
        resources: List[Dict[str, Any]] = []
        templates: List[Dict[str, Any]] = []
        for server in self.server_names():
            conn = self._live(server)
            if conn is None:
                continue
            resources.extend({**item, "server": server} for item in conn.resources)
            templates.extend({**item, "server": server} for item in conn.templates)
        return {"resources": resources, "templates": templates}

    def read_resource(self, server: str, uri: str) -> List[Tuple[str, Optional[str], Any]]:
        """Contenus d'une ressource d'un serveur connecté : (uri, type MIME, texte ou octets)."""
        conn = self._live(server)
        if conn is None:
            raise KeyError(server)
        future = asyncio.run_coroutine_threadsafe(conn.read_resource(uri), self._servers_loop())
        try:
            return future.result(conn.config.timeout + 10)
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise

    def tool_display(self, tool_name: str) -> Optional[Tuple[str, str]]:
        """(serveur, nom lisible) d'un outil MCP externe, None pour un outil local."""
        server, _, tool = tool_name.partition("__")
        if not tool or tool_name in self._local_tools:
            return None
        with self._lock:
            conn = self._server_connections.get(server)
        title = next((schema.title for schema in (conn.tools if conn else [])
                      if schema.name == tool_name and schema.title), None)
        return server, title or tool

    # ------------------------------------------------------------------
    # Exécution d'un outil
    # ------------------------------------------------------------------

    def knows_tool(self, tool_name: str) -> bool:
        """Un outil local ou d'un serveur MCP connecté porte ce nom."""
        return tool_name in self._local_tools or tool_name in self._external_tools

    def _unavailable(self, tool_name: str) -> str:
        """Outil d'un serveur connu mais non connecté, ou outil inconnu."""
        server = tool_name.partition("__")[0]
        status = self.server_status(server) if "__" in tool_name else None
        if status is not None:
            return f"[Error from MCP server '{server}'] server not connected ({status['state']})"
        return f"[Unknown tool: {tool_name}]"

    async def execute_tool_async(self, tool_name: str, arguments: Dict) -> str:
        """Exécute un outil (local ou externe) de manière asynchrone."""
        # 1. Outil local
        if tool_name in self._local_tools:
            fn = self._local_tools[tool_name].callable
            try:
                if inspect.iscoroutinefunction(fn):
                    return await fn(**arguments)
                # Exécuter la fonction sync dans un thread pour ne pas bloquer
                loop = asyncio.get_running_loop()
                return await loop.run_in_executor(None, lambda: fn(**arguments))
            except Exception as exc:
                return f"[Error in tool '{tool_name}'] {exc}"

        # 2. Outil MCP externe
        external = self._external_tools.get(tool_name)
        if external is not None:
            server_name, original_name = external
            conn = self._server_connections.get(server_name)
            if conn:
                try:
                    return await self._call_external(conn, original_name, arguments)
                except Exception as exc:  # pylint: disable=broad-except
                    return f"[Error from MCP server '{server_name}'] {quote_marked_text(_reason(exc))}"

        return self._unavailable(tool_name)

    async def _call_external(
        self, conn: _MCPServerConnection, tool_name: str, arguments: Dict
    ) -> str:
        """Appel d'outil dans la boucle qui tient la session du serveur."""
        loop = self._loop
        if loop is None or loop is asyncio.get_running_loop():
            return await conn.call_tool(tool_name, arguments)
        future = asyncio.run_coroutine_threadsafe(conn.call_tool(tool_name, arguments), loop)
        return await asyncio.wrap_future(future)

    def _call_external_sync(self, server: str, tool_name: str, arguments: Dict) -> str:
        """Appel d'outil depuis un fil sans boucle (celui du chat) : Stop et délai suivis."""
        with self._lock:
            conn = self._server_connections.get(server)
        loop = self._loop
        if conn is None or conn.state != "connected" or loop is None:
            return self._unavailable(f"{server}__{tool_name}")
        future = asyncio.run_coroutine_threadsafe(conn.call_tool(tool_name, arguments), loop)
        is_interrupted = _INTERRUPTED.get()
        # Filet : le SDK lève lui-même au bout du délai du serveur
        deadline = time.monotonic() + conn.config.timeout + 10
        while True:
            try:
                return future.result(timeout=0.25)
            except concurrent.futures.CancelledError:
                return INTERRUPTED_RESULT
            except concurrent.futures.TimeoutError:
                if future.done():  # l'appel lui-même a levé TimeoutError
                    return f"[Error from MCP server '{server}'] {quote_marked_text(_reason(future.exception()))}"
                stopped = False
                if is_interrupted is not None:
                    try:
                        stopped = bool(is_interrupted())
                    except Exception:  # pylint: disable=broad-except
                        stopped = False
                if stopped:
                    future.cancel()
                    return INTERRUPTED_RESULT
                if time.monotonic() > deadline:
                    future.cancel()
                    return (f"[Error from MCP server '{server}'] no answer within "
                            f"{conn.config.timeout:.0f} s")
            except Exception as exc:  # pylint: disable=broad-except
                return f"[Error from MCP server '{server}'] {quote_marked_text(_reason(exc))}"

    def execute_tool_sync(self, tool_name: str, arguments: Dict) -> str:
        """Wrapper synchrone pour execute_tool_async().

        Un outil externe appelé dans un bloc interruptible() est abandonné dès
        que l'utilisateur clique Stop.
        """
        external = self._external_tools.get(tool_name)
        if external is not None:
            return self._call_external_sync(external[0], external[1], arguments)
        if tool_name not in self._local_tools:
            return self._unavailable(tool_name)
        try:
            asyncio.get_running_loop()
            # Déjà dans une boucle — sous-thread
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(
                    asyncio.run, self.execute_tool_async(tool_name, arguments)
                ).result(timeout=60)
        except RuntimeError:
            return asyncio.run(self.execute_tool_async(tool_name, arguments))

    # ------------------------------------------------------------------
    # Utilitaires
    # ------------------------------------------------------------------

    def get_tools_summary(self) -> str:
        """Résumé lisible de tous les outils disponibles."""
        lines = [f"🔧 Outils disponibles ({len(self.get_ollama_tools())} total) :"]
        if self._local_tools:
            lines.append("\n  📍 Outils locaux :")
            for name, tool in self._local_tools.items():
                desc = tool.schema.description[:70]
                lines.append(f"    • {name} — {desc}")
        with self._lock:
            connections = list(self._server_connections.items())
        for server_name, conn in connections:
            if conn.state == "connected" and conn.tools:
                lines.append(f"\n  📦 Serveur MCP '{server_name}' :")
                for tool in conn.tools:
                    original = tool.name.split("__", 1)[1]
                    lines.append(f"    • {original} — {tool.description[:70]}")
        return "\n".join(lines)

    async def disconnect_all(self):
        """Déconnecte tous les serveurs MCP (dans la boucle où ils ont été connectés)."""
        with self._lock:
            connections = list(self._server_connections.values())
        await asyncio.gather(
            *[conn.disconnect() for conn in connections],
            return_exceptions=True,
        )

    def disconnect_all_sync(self, timeout: float = 10.0) -> None:
        """Arrête les serveurs connectés par connect_external_servers_sync() et leur boucle."""
        self._closed = True
        with self._loop_lock:
            loop, self._loop = self._loop, None
        if loop is None:
            return
        try:
            asyncio.run_coroutine_threadsafe(self.disconnect_all(), loop).result(timeout)
        except Exception:  # pylint: disable=broad-except
            pass  # fermeture de l'appli : le processus du serveur meurt avec elle
        loop.call_soon_threadsafe(loop.stop)

    def __repr__(self):
        return (
            f"MCPManager("
            f"local={len(self._local_tools)}, "
            f"external={len(self._external_tools)}, "
            f"servers={list(self._server_connections.keys())})"
        )
