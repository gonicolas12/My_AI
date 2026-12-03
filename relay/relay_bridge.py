"""
Relay Bridge - Pont de communication entre le serveur Relay et l'appli desktop.

Fournit un système d'événements thread-safe pour synchroniser les messages
entre l'interface mobile (via WebSocket) et le service de chat de l'appli
(core/chat_service.py), fenêtre ouverte ou non.
"""

import asyncio
import os
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.i18n import tr
from utils.logger import setup_logger

logger = setup_logger("RelayBridge")

# Durée de conservation d'une réponse IA en attente côté bridge, avant GC.
# 10 minutes laissent largement le temps à un mobile mis en veille de revenir
# récupérer sa réponse sans perdre le contenu.
_PENDING_RESPONSE_TTL = 600.0
# Nombre max de réponses conservées en cache (protection mémoire).
_PENDING_RESPONSE_MAX = 50

# Cadence max de broadcast des chunks de streaming vers le mobile.
# 50ms = 20 chunks/sec max, bon compromis fluidité / charge WS+tunnel.
_CHUNK_THROTTLE_SEC = 0.05
# Nombre max de streams actifs conservés (protection mémoire).
_ACTIVE_STREAM_MAX = 20
# Liens et fichiers d'une réponse gardés pour un mobile reconnecté (comme les
# réponses en attente), et fichiers produits d'une réponse pas encore finie
_RESPONSE_EXTRAS_MAX = 50
_TURN_FILES_MAX = 20
# Fichiers produits d'une même réponse, au plus (documents, images)
_FILES_PER_RESPONSE = 20


@dataclass
class RelayMessage:
    """Un message transitant par le Relay."""

    text: str
    is_user: bool
    timestamp: datetime = field(default_factory=datetime.now)
    source: str = "relay"  # "relay" (mobile) ou "local" (desktop)
    message_id: str = ""
    # Pièces jointes envoyées depuis le mobile :
    # - image_path : chemin local vers l'image (traitée via le modèle vision)
    # - file_paths : chemins locaux vers les fichiers (pdf, docx, xlsx, code, ...)
    image_path: Optional[str] = None
    file_paths: List[str] = field(default_factory=list)
    # Réponse de l'IA : fichiers qu'elle cite ou nomme, rendus cliquables
    # (chat_service.answer_paths / named_file_links : {"text", "path", "dir",
    # "name"}), et ceux qu'elle a produits ({"path", "name", "kind": "document"
    # | "image"}). Le téléphone en demande l'aperçu (file_preview)
    links: List[Dict[str, Any]] = field(default_factory=list)
    files: List[Dict[str, Any]] = field(default_factory=list)
    # Ce que la réponse a retenu ou oublié dans la mémoire (« 🧠 Mémorisé : … »),
    # montré sous sa bulle
    memory_notes: List[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.message_id:
            self.message_id = f"{self.source}_{int(self.timestamp.timestamp() * 1000)}"

    def to_dict(self) -> Dict[str, Any]:
        """Convertit le message en dict pour sérialisation JSON."""
        return {
            "text": self.text,
            "is_user": self.is_user,
            "timestamp": self.timestamp.isoformat(),
            "source": self.source,
            "message_id": self.message_id,
            "image_path": self.image_path,
            "file_paths": list(self.file_paths),
            "links": list(self.links),
            "files": list(self.files),
            "memory_notes": list(self.memory_notes),
        }


def _clean_notes(notes: Any) -> List[str]:
    """Ce qu'une réponse a retenu ou oublié, tel que le téléphone l'affiche : au plus 10."""
    if not isinstance(notes, list):
        return []
    return [note.strip()[:300] for note in notes if isinstance(note, str) and note.strip()][:10]


def _clean_links(links: Any) -> List[Dict[str, Any]]:
    """Liens d'une réponse tels que le téléphone les lit : texte et chemin, au plus 60."""
    cleaned: List[Dict[str, Any]] = []
    for link in links if isinstance(links, list) else []:
        if not isinstance(link, dict):
            continue
        shown, path = link.get("text"), link.get("path")
        if isinstance(shown, str) and shown and isinstance(path, str) and path:
            cleaned.append({"text": shown, "path": path, "dir": bool(link.get("dir")),
                            "name": bool(link.get("name"))})
    return cleaned[:60]


def _normalized(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


class RelayBridge:
    """
    Pont bidirectionnel entre le serveur Relay (mobile) et le GUI (desktop).

    Le bridge maintient une file de messages et des callbacks pour notifier
    les deux côtés (GUI et WebSocket) quand de nouveaux messages arrivent.
    """

    _instance: Optional["RelayBridge"] = None
    _lock = threading.Lock()

    def __new__(cls):
        """Singleton thread-safe."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if getattr(self, '_initialized', False):
            return
        self._initialized = True

        # Files de messages pour chaque direction
        self._gui_queue: deque[RelayMessage] = deque(maxlen=500)
        self._ws_queue: deque[RelayMessage] = deque(maxlen=500)

        # Historique complet de la session relay
        self._history: List[RelayMessage] = []

        # Callbacks enregistrés
        self._gui_callbacks: List[Callable[[RelayMessage], None]] = []
        self._ws_callbacks: List[Callable[[RelayMessage], None]] = []

        # État
        self._active = False
        self._connected_clients = 0

        # Mécanisme de réponse : le GUI traite le message en streaming
        # et soumet la réponse finale via submit_ai_response().
        # Le WebSocket attend via wait_for_ai_response().
        self._response_event = threading.Event()
        self._latest_response = ""
        self._latest_message_id: str = ""

        # Réponses IA prêtes mais pas encore consommées par un WS vivant.
        # Clé : message_id de la question utilisateur.
        # Valeur : (texte_réponse, timestamp). Permet à un mobile déconnecté
        # de récupérer sa réponse après reconnexion.
        self._pending_responses: Dict[str, Tuple[str, float]] = {}
        self._pending_lock = threading.Lock()

        # Streams en cours : message_id -> (texte_partiel_cumulatif, timestamp).
        # Permet au mobile qui reconnecte en plein milieu de récupérer l'état
        # courant de la génération.
        self._active_streams: Dict[str, Tuple[str, float]] = {}
        self._active_stream_lock = threading.Lock()
        self._last_chunk_ts: float = 0.0

        # Callbacks déclenchés dès qu'une réponse est soumise (broadcast WS).
        self._response_callbacks: List[Callable[[str, str], None]] = []
        # Callbacks déclenchés pour chaque chunk de streaming (broadcast WS).
        self._chunk_callbacks: List[Callable[[str, str], None]] = []
        # Callbacks déclenchés quand une image générée doit être poussée au
        # mobile (broadcast WS, chiffré). Signature : (message_id, image_path).
        self._image_callbacks: List[Callable[[str, str], None]] = []
        # Callbacks déclenchés quand un document généré doit être poussé au
        # mobile (broadcast WS, chiffré). Signature : (message_id, file_path).
        self._document_callbacks: List[Callable[[str, str], None]] = []
        # Accord avant un outil MCP (ChatService._confirm_tool) : demande poussée au
        # téléphone, réponse du téléphone rendue au chat
        self._confirm_callbacks: List[Callable[[str, Dict[str, Any], Optional[str]], None]] = []
        self._confirm_answer_callbacks: List[Callable[[str, bool, bool], Any]] = []

        # Demande d'interruption émise par le mobile (bouton STOP du chat).
        # Le GUI desktop la consomme dans sa boucle de polling et appelle
        # interrupt_ai(). Thread-safe via un simple flag booléen.
        self._interrupt_requested = False

        # Fichiers produits pendant une réponse (documents, images), rattachés à
        # elle quand elle est soumise : message_id de la question → fichiers
        self._turn_files: Dict[str, List[Dict[str, Any]]] = {}
        # Liens et fichiers des réponses récentes, pour les envois qui suivent
        # (diffusion, mobile reconnecté) : message_id → {"links", "files"}
        self._response_extras: Dict[str, Dict[str, Any]] = {}
        self._extras_lock = threading.Lock()

        logger.info("RelayBridge initialisé (singleton)")

    # ------------------------------------------------------------------
    # Propriétés
    # ------------------------------------------------------------------

    @property
    def active(self) -> bool:
        """Indique si le Relay est actif (au moins un client connecté)."""
        return self._active

    @active.setter
    def active(self, value: bool):
        self._active = value

    @property
    def connected_clients(self) -> int:
        """Nombre de clients mobiles actuellement connectés."""
        return self._connected_clients

    @connected_clients.setter
    def connected_clients(self, value: int):
        self._connected_clients = max(0, value)

    @property
    def history(self) -> List[Dict[str, Any]]:
        """Retourne l'historique complet de la session relay sous forme de liste de dicts."""
        return [msg.to_dict() for msg in self._history]

    # ------------------------------------------------------------------
    # Enregistrement de callbacks
    # ------------------------------------------------------------------

    def on_gui_message(self, callback: Callable[[RelayMessage], None]):
        """Enregistre un callback appelé quand un message doit s'afficher dans le GUI."""
        self._gui_callbacks.append(callback)

    def on_ws_message(self, callback: Callable[[RelayMessage], None]):
        """Enregistre un callback appelé quand un message doit être envoyé au WebSocket."""
        self._ws_callbacks.append(callback)

    def remove_gui_callback(self, callback: Callable):
        """Supprime un callback GUI enregistré."""
        self._gui_callbacks = [cb for cb in self._gui_callbacks if cb != callback]

    def remove_ws_callback(self, callback: Callable):
        """Supprime un callback WebSocket enregistré."""
        self._ws_callbacks = [cb for cb in self._ws_callbacks if cb != callback]

    # ------------------------------------------------------------------
    # Envoi de messages
    # ------------------------------------------------------------------

    def send_to_gui(self, message: RelayMessage):
        """Envoie un message au GUI desktop (depuis le mobile)."""
        self._history.append(message)
        self._gui_queue.append(message)
        for cb in self._gui_callbacks:
            try:
                cb(message)
            except Exception as e:
                logger.error("Erreur callback GUI: %s", e)

    def send_to_ws(self, message: RelayMessage):
        """Envoie un message au WebSocket mobile (depuis le desktop)."""
        self._history.append(message)
        self._ws_queue.append(message)
        for cb in self._ws_callbacks:
            try:
                cb(message)
            except Exception as e:
                logger.error("Erreur callback WS: %s", e)

    # ------------------------------------------------------------------
    # Lecture des files (polling par le GUI)
    # ------------------------------------------------------------------

    def poll_gui_messages(self) -> List[RelayMessage]:
        """Récupère et vide les messages en attente pour le GUI."""
        messages = list(self._gui_queue)
        self._gui_queue.clear()
        return messages

    def poll_ws_messages(self) -> List[RelayMessage]:
        """Récupère et vide les messages en attente pour le WebSocket."""
        messages = list(self._ws_queue)
        self._ws_queue.clear()
        return messages

    # ------------------------------------------------------------------
    # Gestion de session
    # ------------------------------------------------------------------

    def clear_history(self):
        """Efface l'historique de la session relay."""
        self._history.clear()
        self._gui_queue.clear()
        self._ws_queue.clear()
        with self._extras_lock:
            self._turn_files.clear()
            self._response_extras.clear()

    def reset(self):
        """Réinitialise complètement le bridge."""
        self.clear_history()
        self._gui_callbacks.clear()
        self._ws_callbacks.clear()
        self._response_callbacks.clear()
        self._confirm_callbacks.clear()
        self._confirm_answer_callbacks.clear()
        self._active = False
        self._connected_clients = 0
        self._response_event.clear()
        self._latest_response = ""
        self._latest_message_id = ""
        self._interrupt_requested = False
        with self._pending_lock:
            self._pending_responses.clear()
        logger.info("RelayBridge réinitialisé")

    # ------------------------------------------------------------------
    # Réponse IA (GUI → mobile via WebSocket)
    # ------------------------------------------------------------------

    def arm_response(self, message_id: str) -> None:
        """Prépare le bridge pour attendre une réponse à un message donné.

        À appeler AVANT `send_to_gui` pour associer l'attente à l'id du
        message utilisateur. Ainsi, si le WS d'origine meurt pendant la
        génération, un WS reconnecté peut récupérer la réponse via
        `consume_pending_response(message_id)`.
        """
        self._response_event.clear()
        self._latest_response = ""
        self._latest_message_id = message_id

    async def wait_for_ai_response(self, timeout: float = 500) -> Tuple[str, str]:
        """
        Attend que le GUI produise la réponse IA (après streaming).
        Appelé depuis le handler WebSocket (async). Utilise run_in_executor
        pour ne pas bloquer la boucle asyncio.

        Retourne (texte_réponse, message_id) — message_id peut être vide
        si arm_response n'a pas été appelé.
        """
        loop = asyncio.get_event_loop()
        got = await loop.run_in_executor(
            None, self._response_event.wait, timeout
        )
        if not got:
            return (tr("relay.timeout"), self._latest_message_id)
        return (self._latest_response, self._latest_message_id)

    def submit_ai_chunk(self, partial_text: str, message_id: Optional[str] = None) -> None:
        """Soumet un chunk intermédiaire (texte cumulatif) au bridge.

        Appelé depuis le thread GUI à chaque token reçu pendant le streaming.
        Le texte passé doit être le cumul complet depuis le début de la
        réponse (pas un delta). Les appels sont throttlés pour limiter la
        charge WS/tunnel. L'état courant est aussi mémorisé dans
        `_active_streams` pour qu'un mobile reconnecté en plein milieu
        puisse récupérer l'état de la génération.
        """
        effective_id = message_id or self._latest_message_id
        if not effective_id:
            return

        now = time.time()
        with self._active_stream_lock:
            self._active_streams[effective_id] = (partial_text, now)
            self._gc_active_streams()

        # Throttle : limite le débit global de broadcast. Le dernier chunk
        # pourra être omis, mais `submit_ai_response` enverra de toute façon
        # le texte final complet.
        if now - self._last_chunk_ts < _CHUNK_THROTTLE_SEC:
            return
        self._last_chunk_ts = now

        for cb in list(self._chunk_callbacks):
            try:
                cb(effective_id, partial_text)
            except Exception as e:
                logger.error("Erreur callback chunk broadcast: %s", e)

    def submit_ai_image(self, image_path: str, message_id: Optional[str] = None) -> None:
        """🎨 Soumet une image générée à pousser au mobile (chiffrée).

        Appelé depuis le thread GUI via le callback on_image du moteur quand
        une image texte→image a été générée. Le broadcast réel (lecture du
        PNG + chiffrement AES-256-GCM dans l'enveloppe WS) est délégué aux
        callbacks enregistrés par le serveur Relay via on_image().
        """
        effective_id = message_id or self._latest_message_id
        self._add_turn_file(effective_id, image_path, "image")
        for cb in list(self._image_callbacks):
            try:
                cb(effective_id, image_path)
            except Exception as e:
                logger.error("Erreur callback image broadcast: %s", e)
        logger.info("Image IA soumise au bridge (id=%s) : %s", effective_id or "—", image_path)

    def on_image(self, callback: Callable[[str, str], None]) -> None:
        """Enregistre un callback (message_id, image_path) appelé quand une
        image générée doit être poussée aux WS connectés (chiffrée)."""
        self._image_callbacks.append(callback)

    def remove_image_callback(self, callback: Callable[[str, str], None]) -> None:
        """Supprime un callback image enregistré."""
        self._image_callbacks = [
            cb for cb in self._image_callbacks if cb != callback
        ]

    def submit_ai_document(self, file_path: str, message_id: Optional[str] = None) -> None:
        """📄 Soumet un document généré à pousser au mobile (chiffré).

        Appelé depuis le thread GUI via le callback on_document du moteur quand
        generate_document / edit_document ont produit un fichier. Le broadcast
        réel (rendu de l'aperçu HTML + chiffrement AES-256-GCM dans l'enveloppe
        WS) est délégué aux callbacks enregistrés par le serveur Relay.
        """
        effective_id = message_id or self._latest_message_id
        self._add_turn_file(effective_id, file_path, "document")
        for cb in list(self._document_callbacks):
            try:
                cb(effective_id, file_path)
            except Exception as e:
                logger.error("Erreur callback document broadcast: %s", e)
        logger.info(
            "Document IA soumis au bridge (id=%s) : %s", effective_id or "—", file_path
        )

    def on_document(self, callback: Callable[[str, str], None]) -> None:
        """Enregistre un callback (message_id, file_path) appelé quand un
        document généré doit être poussé aux WS connectés (chiffré)."""
        self._document_callbacks.append(callback)

    def remove_document_callback(self, callback: Callable[[str, str], None]) -> None:
        """Supprime un callback document enregistré."""
        self._document_callbacks = [
            cb for cb in self._document_callbacks if cb != callback
        ]

    # ------------------------------------------------------------------
    # Accord du téléphone avant un outil MCP qui peut modifier quelque chose
    # ------------------------------------------------------------------

    def submit_confirm(self, view: Dict[str, Any], message_id: Optional[str] = None) -> None:
        """Demande d'accord à montrer au téléphone (carte dans le chat)."""
        for cb in list(self._confirm_callbacks):
            try:
                cb("request", dict(view), message_id)
            except Exception as e:  # pylint: disable=broad-except
                logger.error("Erreur callback confirmation: %s", e)

    def submit_confirm_closed(self, confirm_id: str, accepted: bool) -> None:
        """Demande répondue (ici ou dans la fenêtre) : le téléphone retire sa carte."""
        for cb in list(self._confirm_callbacks):
            try:
                cb("closed", {"confirm_id": confirm_id, "accepted": bool(accepted)}, None)
            except Exception as e:  # pylint: disable=broad-except
                logger.error("Erreur callback confirmation: %s", e)

    def on_confirm(self, callback: Callable[[str, Dict[str, Any], Optional[str]], None]) -> None:
        """Callback (« request » ou « closed », charge, message_id) : envoi au téléphone."""
        self._confirm_callbacks.append(callback)

    def remove_confirm_callback(self, callback) -> None:
        """Supprime un callback de confirmation."""
        self._confirm_callbacks = [cb for cb in self._confirm_callbacks if cb != callback]

    def answer_confirm(self, confirm_id: str, accepted: bool, remember: bool = False) -> bool:
        """Réponse du téléphone ; vrai si une demande en attente l'a reçue."""
        done = False
        for cb in list(self._confirm_answer_callbacks):
            try:
                done = bool(cb(confirm_id, accepted, remember)) or done
            except Exception as e:  # pylint: disable=broad-except
                logger.error("Erreur réponse de confirmation: %s", e)
        return done

    def on_confirm_answer(self, callback: Callable[[str, bool, bool], Any]) -> None:
        """Callback (confirm_id, accepted, remember) : ChatService.confirm."""
        self._confirm_answer_callbacks.append(callback)

    def remove_confirm_answer_callback(self, callback) -> None:
        """Supprime un callback de réponse de confirmation."""
        self._confirm_answer_callbacks = [
            cb for cb in self._confirm_answer_callbacks if cb != callback
        ]

    def submit_ai_response(self, text: str, message_id: Optional[str] = None,
                           links: Optional[List[Dict[str, Any]]] = None,
                           memory_notes: Optional[List[str]] = None) -> None:
        """
        Soumet la réponse IA au bridge. Appelé par le service de chat
        (core/chat_service.py) quand le streaming est terminé.

        La réponse est également mise en cache par message_id pour permettre
        à un mobile reconnecté de la récupérer si son WebSocket d'origine
        est mort pendant la génération.

        links : fichiers cités ou nommés par la réponse (cliquables sur le
        téléphone) ; les documents et images produits pendant la réponse
        (submit_ai_document, submit_ai_image) lui sont rattachés. memory_notes :
        ce qu'elle a retenu ou oublié (« 🧠 Mémorisé : … »), sous sa bulle.
        """
        self._latest_response = text
        # Si le caller n'a pas fourni d'id, on utilise celui enregistré via
        # arm_response(). Backward-compat pour les anciens appels.
        effective_id = message_id or self._latest_message_id

        # Liens et fichiers de la réponse : prêts avant que le WS d'origine ne
        # l'envoie (wait_for_ai_response) et avant sa diffusion
        with self._extras_lock:
            files = self._turn_files.pop(effective_id, []) if effective_id else []
            extras = {"links": _clean_links(links), "files": files,
                      "memory_notes": _clean_notes(memory_notes)}
            if effective_id:
                self._response_extras[effective_id] = extras
                while len(self._response_extras) > _RESPONSE_EXTRAS_MAX:
                    self._response_extras.pop(next(iter(self._response_extras)))

        # Enregistrer dans l'historique
        ai_msg = RelayMessage(text=text, is_user=False, source="relay",
                              links=extras["links"], files=list(files),
                              memory_notes=list(extras["memory_notes"]))
        self._history.append(ai_msg)

        # Cacher la réponse pour récupération ultérieure (mobile déconnecté)
        if effective_id:
            self._store_pending_response(effective_id, text)

        # Le stream est terminé : on retire l'entrée du cache des streams actifs
        if effective_id:
            with self._active_stream_lock:
                self._active_streams.pop(effective_id, None)
        # Forcer le prochain chunk (autre message) à partir libre du throttle
        self._last_chunk_ts = 0.0

        # Signaler au WebSocket d'origine que la réponse est prête
        self._response_event.set()

        # Broadcaster à tous les WS connectés (y compris ceux qui ont rejoint
        # pendant la génération après reconnexion).
        for cb in list(self._response_callbacks):
            try:
                cb(effective_id, text)
            except Exception as e:
                logger.error("Erreur callback response broadcast: %s", e)

        logger.info(
            "Réponse IA soumise au bridge (%d chars, id=%s)",
            len(text),
            effective_id or "—",
        )

    def _add_turn_file(self, message_id: Optional[str], path: str, kind: str) -> None:
        """Document ou image produit pendant la réponse à message_id."""
        if not message_id or not path:
            return
        with self._extras_lock:
            files = self._turn_files.setdefault(message_id, [])
            if len(files) < _FILES_PER_RESPONSE and all(f["path"] != path for f in files):
                files.append({"path": path, "name": os.path.basename(path), "kind": kind})
            while len(self._turn_files) > _TURN_FILES_MAX:
                self._turn_files.pop(next(iter(self._turn_files)))

    def response_extras(self, message_id: Optional[str]) -> Dict[str, Any]:
        """Liens, fichiers produits et notes de mémoire de la réponse à message_id
        ({"links", "files", "memory_notes"})."""
        with self._extras_lock:
            extras = self._response_extras.get(message_id or "")
            if extras is None:
                return {"links": [], "files": [], "memory_notes": []}
            return {"links": list(extras["links"]), "files": list(extras["files"]),
                    "memory_notes": list(extras.get("memory_notes") or [])}

    def known_paths(self) -> set:
        """Fichiers que la conversation du téléphone montre : ses pièces jointes, les
        fichiers que les réponses citent ou nomment, ceux qu'elles ont produits.
        Chemins normalisés : le Relay n'en montre pas d'autres (file_preview)."""
        paths: List[str] = []
        for message in list(self._history):
            if message.image_path:
                paths.append(message.image_path)
            paths.extend(message.file_paths)
            paths.extend(link["path"] for link in message.links if not link.get("dir"))
            paths.extend(item["path"] for item in message.files)
        with self._extras_lock:
            for files in self._turn_files.values():
                paths.extend(item["path"] for item in files)
        return {_normalized(path) for path in paths if path}

    # ------------------------------------------------------------------
    # Interruption de génération (bouton STOP du chat mobile)
    # ------------------------------------------------------------------

    def request_interrupt(self) -> None:
        """Signale que le mobile a demandé l'arrêt de la génération en cours.

        Appelé depuis le handler WebSocket. Le GUI desktop consomme ce
        signal dans sa boucle de polling (consume_interrupt_request) et
        appelle interrupt_ai().
        """
        self._interrupt_requested = True

    def consume_interrupt_request(self) -> bool:
        """Retourne True une seule fois si une interruption a été demandée."""
        if self._interrupt_requested:
            self._interrupt_requested = False
            return True
        return False

    # ------------------------------------------------------------------
    # Cache de réponses en attente (récupération après reconnexion)
    # ------------------------------------------------------------------

    def _gc_pending_responses(self) -> None:
        """Supprime les réponses expirées et borne la taille du cache."""
        now = time.time()
        expired = [
            mid for mid, (_, ts) in self._pending_responses.items()
            if now - ts > _PENDING_RESPONSE_TTL
        ]
        for mid in expired:
            self._pending_responses.pop(mid, None)
        # Si encore trop de réponses en cache, supprimer les plus anciennes
        while len(self._pending_responses) > _PENDING_RESPONSE_MAX:
            oldest = min(
                self._pending_responses.items(),
                key=lambda kv: kv[1][1],
            )[0]
            self._pending_responses.pop(oldest, None)

    def _store_pending_response(self, message_id: str, text: str) -> None:
        with self._pending_lock:
            self._pending_responses[message_id] = (text, time.time())
            self._gc_pending_responses()

    def consume_pending_response(self, message_id: str) -> Optional[str]:
        """Récupère et retire la réponse mise en cache pour un message_id.

        Appelé par le serveur Relay quand un mobile reconnecté demande
        « as-tu une réponse pour ma question X ? ».
        """
        if not message_id:
            return None
        with self._pending_lock:
            self._gc_pending_responses()
            entry = self._pending_responses.pop(message_id, None)
        return entry[0] if entry else None

    def peek_pending_response(self, message_id: str) -> Optional[str]:
        """Comme consume_pending_response mais sans retirer du cache."""
        if not message_id:
            return None
        with self._pending_lock:
            self._gc_pending_responses()
            entry = self._pending_responses.get(message_id)
        return entry[0] if entry else None

    def on_response(self, callback: Callable[[str, str], None]) -> None:
        """Enregistre un callback (message_id, text) appelé à chaque
        nouvelle réponse IA soumise. Utilisé par le serveur pour broadcaster
        vers tous les WS connectés."""
        self._response_callbacks.append(callback)

    def remove_response_callback(self, callback: Callable[[str, str], None]) -> None:
        """Supprime un callback de réponse enregistré."""
        self._response_callbacks = [
            cb for cb in self._response_callbacks if cb != callback
        ]

    # ------------------------------------------------------------------
    # Streams actifs (génération en cours)
    # ------------------------------------------------------------------

    def on_chunk(self, callback: Callable[[str, str], None]) -> None:
        """Enregistre un callback (message_id, partial_text) appelé à chaque
        chunk de streaming soumis via submit_ai_chunk. Utilisé par le
        serveur pour broadcaster l'état courant de la génération aux WS."""
        self._chunk_callbacks.append(callback)

    def remove_chunk_callback(self, callback: Callable[[str, str], None]) -> None:
        """Supprime un callback de chunk enregistré."""
        self._chunk_callbacks = [
            cb for cb in self._chunk_callbacks if cb != callback
        ]

    def _gc_active_streams(self) -> None:
        """Borne le nombre de streams actifs en mémoire (protection)."""
        # En pratique submit_ai_response nettoie l'entrée quand la
        # génération se termine proprement, donc ce GC ne se déclenche que
        # sur des cas pathologiques (crash côté GUI sans soumettre la fin).
        while len(self._active_streams) > _ACTIVE_STREAM_MAX:
            oldest = min(
                self._active_streams.items(),
                key=lambda kv: kv[1][1],
            )[0]
            self._active_streams.pop(oldest, None)

    def get_active_stream(self, message_id: str) -> Optional[str]:
        """Retourne le texte partiel courant d'une génération en cours,
        ou None s'il n'y a pas de stream actif pour ce message_id.

        Utilisé quand un mobile reconnecté demande « où en est-on
        actuellement ? » pour reprendre l'affichage en plein milieu.
        """
        if not message_id:
            return None
        with self._active_stream_lock:
            entry = self._active_streams.get(message_id)
        return entry[0] if entry else None
