"""
Relay Server - Serveur FastAPI avec WebSocket pour l'accès mobile.

Expose une interface web mobile-friendly et un endpoint WebSocket
pour la communication en temps réel avec My_AI depuis un téléphone.
Gère l'authentification (jeton du QR code, puis code d'accès affiché
sous le QR code) et plusieurs tunnels en parallèle
(cloudflared + localhost.run, serveo en option) avec failover client-side via
une page de routage statique hébergée sur GitHub Pages.
"""

import asyncio
import base64
import hmac
import http.client
import inspect
import json
import os
import platform
import re
import secrets
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import requests

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core import i18n
from core.code_memory import code_memory_for
from core.config import get_config
from core.i18n import tr
from core.skill_tools import commands as skill_commands
from core.skills import library as skill_library
from utils.logger import setup_logger

from .relay_bridge import RelayBridge, RelayMessage
from .agent_relay import AgentRelayService
from .code_hub import CodeError, CodeHub, VSCodeLink, get_code_hub, mobile_view, vscode_view
from .code_links import LINKED_STATUSES, link_transcript

# Page de routage statique (GitHub Pages) qui ping les tunnels côté client
# et redirige vers le premier vivant. Évite que le téléphone soit bloqué
# si l'un des providers est filtré par l'opérateur mobile.
_ROUTER_PAGE_URL = "https://gonicolas12.github.io/My_AI/router.html"

# Vérification des tunnels depuis ce PC (_watch_tunnels) : un tunnel annoncé
# n'entre dans le QR code qu'une fois joignable. Une adresse annoncée peut ne
# mener nulle part (« 502 » d'un tunnel qui ne joint pas le Relay, voir
# _tunnel_target), ou pas tout de suite (cloudflared : son nom n'existe que
# quelques secondes après l'annonce, voir _DNS_AUTHORITIES).
_TUNNEL_PROBE_TIMEOUT = 5.0  # délai de la page de routage pour chaque tunnel
_TUNNEL_RETRY = 3.0  # nouvel essai : tunnel pas encore joignable, ou en échec
_TUNNEL_RECHECK = 30.0  # contrôle d'un tunnel joignable, ou muet depuis 1 min
_TUNNEL_FAST_WINDOW = 60.0  # durée des essais rapprochés après l'annonce
# Un tunnel qui n'a jamais répondu reste « à vérifier » pendant ce délai, puis
# passe muet. Si aucun tunnel n'a répondu à ce PC dans ce délai, le QR code les
# reprend tous : le PC peut être sur un réseau qui filtre ces domaines, pas le
# téléphone (4G), et la page de routage les teste de toute façon.
_TUNNEL_VERIFY_GRACE = 30.0
# cloudflared annonce son adresse avant que son nom existe : le nom entre dans
# le DNS de trycloudflare.com 1 à 12 s plus tard (mesuré le 2026-10-16), et ce
# domaine n'a pas de joker. Demandé trop tôt, le nom revient « inexistant »
# (NXDOMAIN), réponse que la box et Windows gardent 60 s (minimum du SOA de
# trycloudflare.com) : le tunnel restait injoignable 60 à 90 s, depuis ce PC
# comme depuis un téléphone sur le même Wi-Fi. Attendre que les serveurs
# faisant autorité connaissent le nom ne suffit pas (le DNS du PC répondait
# encore « inexistant » 2,4 s après eux) : le Relay ne demande jamais ce nom
# au DNS du PC. Il prend l'adresse du tunnel aux serveurs faisant autorité,
# interrogés en direct (ils ne gardent rien en cache), et y envoie le test
# (_probe_tunnel_at). lhr.life et serveousercontent.com (serveo) répondent pour
# tout nom (joker DNS) : testés par le DNS du PC. Si Cloudflare change ces
# serveurs, ils refusent la question, et le DNS du PC prend le relais passé
# _TUNNEL_DNS_FALLBACK.
_DNS_AUTHORITIES: Dict[str, Tuple[str, ...]] = {
    "trycloudflare.com": ("kevin.ns.cloudflare.com", "marjory.ns.cloudflare.com"),
}
_DNS_QUERY_TIMEOUT = 2.0  # par serveur faisant autorité
# Serveurs faisant autorité muets (réseau qui filtre le DNS direct) : le tunnel
# est testé par le DNS du PC ce délai après son annonce, son nom presque
# toujours publié
_TUNNEL_DNS_FALLBACK = 15.0

# Code d'accès, affiché sous le QR code : l'interface mobile et l'extension
# VS Code le demandent avant tout accès (session ouverte par POST /api/unlock).
# Le lien du QR code (jeton et clé E2EE) peut fuiter sans que l'écran soit vu :
# historique du navigateur synchronisé, presse-papiers, appli de lecture de QR
# code, chaîne de connexion recopiée. Il ne suffit plus. Passé
# _ACCESS_CODE_MAX_FAILURES codes erronés, plus aucun code n'est accepté, même
# le bon, jusqu'au redémarrage du Relay (nouveau lien, nouveau code) ; les
# sessions déjà ouvertes restent valables. Le code voyage chiffré par la clé du
# lien : sans le lien complet, impossible d'en essayer un, donc de verrouiller
# le Relay.
_ACCESS_CODE_DIGITS = 6
_ACCESS_CODE_MAX_FAILURES = 5

# Extensions acceptées pour l'upload mobile (doivent correspondre
# aux processeurs supportés côté GUI dans file_handling.py)
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tiff", ".tif"}
_DOC_EXTS = {
    ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".pptx", ".potx",
    ".py", ".js", ".html", ".css", ".json", ".xml", ".md", ".txt",
}
_MAX_UPLOAD_SIZE = 25 * 1024 * 1024  # 25 Mo
# Corps de POST /api/upload, refusé par FastAPI avant d'être lu en entier
# (max_body_size) : le chiffré (_MAX_UPLOAD_SIZE + 1 024 octets au plus, vérifié
# dans la fonction) dans son enveloppe multipart, de 173 à 225 octets selon le
# client (extension VS Code ; Chromium et Safari ; Firefox) ; marge de 4 Kio
_UPLOAD_BODY_MAX = _MAX_UPLOAD_SIZE + 1024 + 4096
# Un seul fichier, aucun autre champ (form_limits)
_UPLOAD_FORM_LIMITS = {"max_files": 1, "max_fields": 0}
# Corps des autres requêtes : POST /api/unlock, un code chiffré de quelques
# centaines d'octets (les WebSockets n'y sont pas soumis)
_BODY_MAX = 64 * 1024
# Envois gardés pour leur aperçu (pièce jointe touchée avant ou après l'envoi)
_UPLOADS_SHOWN_MAX = 500
# Fichiers cités par les résultats d'agents et les réponses Code envoyés au
# téléphone, gardés au plus
_LINKED_PATHS_MAX = 500
# Identifiants d'une demande d'aperçu (file_preview) : bornés
_PREVIEW_ID = re.compile(r"^[\w.-]{1,64}$")

# ---------------------------------------------------------------------------
# Imports optionnels
# ---------------------------------------------------------------------------

try:
    import uvicorn
    from fastapi import (FastAPI, File, HTTPException, Query, UploadFile,
                         WebSocket, WebSocketDisconnect)
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import HTMLResponse
    from fastapi.staticfiles import StaticFiles

    _FASTAPI_AVAILABLE = True
except ImportError:
    _FASTAPI_AVAILABLE = False

try:
    import qrcode
    import qrcode.image.svg

    _QR_AVAILABLE = True
except ImportError:
    _QR_AVAILABLE = False

logger = setup_logger("RelayServer")


def _fastapi_options(function: Callable[..., Any], **options: Any) -> Dict[str, Any]:
    """Options que cette version de FastAPI accepte (max_body_size : 0.164 ; form_limits : 0.165).

    requirements.txt demande la 0.165, installée au lancement ; si pip n'a pas
    pu le faire (hors ligne), le Relay démarre quand même, sans ces limites :
    la fonction d'envoi borne toujours ce qu'elle lit.
    """
    known = inspect.signature(function).parameters
    missing = sorted(set(options) - set(known))
    if missing:
        logger.warning("FastAPI trop ancien pour %s : requirements.txt demande la 0.165 ou plus",
                       ", ".join(missing))
    return {name: value for name, value in options.items() if name in known}


class _UploadTooLarge:
    """Envoi refusé par FastAPI avant d'être lu : le message de la fonction d'envoi.

    Quand l'en-tête Content-Length dépasse max_body_size, Starlette répond
    lui-même « Content Too Large » en texte brut, sans passer par les
    gestionnaires d'erreurs de l'appli : le téléphone et l'extension VS Code,
    qui affichent le champ « detail » d'une réponse JSON, n'auraient montré que
    « HTTP 413 ». Enveloppe l'appli entière : la limite de l'appli (_BODY_MAX)
    s'applique en dehors de tout middleware ajouté à FastAPI.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Dict[str, Any], receive: Callable[..., Any],
                       send: Callable[..., Any]) -> None:
        if scope["type"] != "http" or scope.get("path") != "/api/upload":
            await self.app(scope, receive, send)
            return
        replaced = False

        async def send_message(message: Dict[str, Any]) -> None:
            nonlocal replaced
            if replaced:
                return  # corps d'origine écarté
            if message["type"] == "http.response.start" and message["status"] == 413:
                replaced = True
                body = json.dumps(
                    {"detail": tr("relay.fileTooBig", mb=_MAX_UPLOAD_SIZE // (1024 * 1024))},
                    ensure_ascii=False,
                ).encode("utf-8")
                headers = [(name, value) for name, value in message.get("headers", [])
                           if name.lower() not in (b"content-type", b"content-length")]
                headers += [(b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode("ascii"))]
                await send({"type": "http.response.start", "status": 413, "headers": headers})
                await send({"type": "http.response.body", "body": body})
                return
            await send(message)

        await self.app(scope, receive, send_message)


# ---------------------------------------------------------------------------
# Chemin vers les fichiers statiques
# ---------------------------------------------------------------------------

_STATIC_DIR = Path(__file__).parent / "static"
# Textes de la page mobile, un catalogue par langue (relay/static/i18n.js)
_LOCALES_DIR = _STATIC_DIR / "locales"


class _AddressedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS vers une adresse IP choisie, au nom d'un hôte.

    Le nom sert au TLS (SNI, vérification du certificat) et à l'en-tête
    Host : seule sa résolution est sautée (RelayServer._probe_tunnel_at).
    """

    def __init__(self, host: str, address: Tuple[str, int], timeout: float,
                 context: ssl.SSLContext) -> None:
        super().__init__(host, address[1], timeout=timeout, context=context)
        self._address = address
        self._tls_context = context

    def connect(self) -> None:
        sock = socket.create_connection(self._address, self.timeout)
        try:
            self.sock = self._tls_context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


class _AccessCode:
    """Code d'accès d'un démarrage du Relay (voir _ACCESS_CODE_DIGITS).

    Tire le code, ouvre une session pour qui le donne et compte les codes
    erronés.
    """

    def __init__(self) -> None:
        self.code = f"{secrets.randbelow(10 ** _ACCESS_CODE_DIGITS):0{_ACCESS_CODE_DIGITS}d}"
        self.failures = 0
        self._sessions: set = set()
        self._lock = threading.Lock()

    @property
    def locked(self) -> bool:
        """Trop de codes erronés : plus aucun n'est accepté."""
        return self.failures >= _ACCESS_CODE_MAX_FAILURES

    def unlock(self, code: Any) -> Dict[str, Any]:
        """Vérifie un code et ouvre une session si c'est le bon.

        Seuls les chiffres comptent (le panneau affiche « 123 456 »). Un code
        qui n'a pas 6 chiffres n'est pas compté comme erroné : une faute de
        frappe visible ne rapproche pas du verrouillage. Réponses :
        {"ok": True, "session": …} ou
        {"ok": False, "error": "format" | "wrong" | "locked", "remaining": n}.
        """
        digits = re.sub(r"[^0-9]", "", str(code or ""))
        with self._lock:
            remaining = _ACCESS_CODE_MAX_FAILURES - self.failures
            if remaining <= 0:
                return {"ok": False, "error": "locked", "remaining": 0}
            if len(digits) != _ACCESS_CODE_DIGITS:
                return {"ok": False, "error": "format", "remaining": remaining}
            if hmac.compare_digest(digits, self.code):
                session = secrets.token_urlsafe(24)
                self._sessions.add(session)
                return {"ok": True, "session": session}
            self.failures += 1
            remaining -= 1
        if remaining:
            logger.warning("Code d'accès du Relay erroné (%d essai(s) restant(s))", remaining)
            return {"ok": False, "error": "wrong", "remaining": remaining}
        logger.warning("Relay verrouillé : trop de codes d'accès erronés, "
                       "redémarrez-le pour un nouveau lien et un nouveau code")
        return {"ok": False, "error": "locked", "remaining": 0}

    def verify(self, session: Optional[str]) -> bool:
        """Session ouverte par ce code."""
        with self._lock:
            return bool(session) and session in self._sessions


class RelayServer:
    """
    Serveur Relay pour l'accès mobile à My_AI.

    Fonctionnalités :
    - Interface web mobile-friendly (PWA)
    - WebSocket temps réel pour le chat
    - Authentification par token, puis code d'accès (affiché sous le QR code)
    - Tunnel cloudflared pour l'accès externe
    """

    def __init__(
        self,
        ai_engine: Optional[Any] = None,
        config: Optional[Dict[str, Any]] = None,
        agent_service: Optional[Any] = None,
        code_hub: Optional[CodeHub] = None,
    ) -> None:
        # Configuration
        if config is None:
            cfg = get_config()
            config = cfg.get_section("relay") or {}

        self._ai_engine = ai_engine
        self._host: str = config.get("host", "0.0.0.0")
        self._port: int = int(config.get("port", 8765))
        raw_response_timeout = config.get("response_timeout", 500)
        try:
            self._response_timeout: float = float(raw_response_timeout)
        except (TypeError, ValueError):
            self._response_timeout = 500.0
        if self._response_timeout <= 0:
            self._response_timeout = 500.0

        # Jeton d'authentification du lien du QR code : 12 octets aléatoires,
        # nouveaux à chaque démarrage. Personne ne le tape.
        self._auth_token: str = secrets.token_urlsafe(12)

        # Clé E2EE applicative (AES-256-GCM). Régénérée à chaque démarrage,
        # **indépendamment** du token d'auth : ce dernier sert à authentifier
        # la connexion (le serveur de tunnel le voit passer), tandis que la
        # clé E2E sert à chiffrer le contenu et doit rester éphémère pour
        # préserver une forme de forward secrecy côté QR. La clé n'est jamais
        # transmise au serveur de tunnel : elle voyage uniquement dans le
        # fragment d'URL du QR (jamais émis sur le réseau) et reste en
        # mémoire côté navigateur mobile.
        self._e2e_key: bytes = secrets.token_bytes(32)
        self._aesgcm = AESGCM(self._e2e_key)

        # Code d'accès, sessions qu'il a ouvertes et codes erronés saisis
        self._access = _AccessCode()

        # Bridge pour la synchronisation GUI
        self._bridge = RelayBridge()

        # Service d'agents (page « Agents » mobile). Instancié paresseusement
        # au premier message agent reçu pour ne pas créer un orchestrateur +
        # charger les agents personnalisés si la fonctionnalité n'est pas
        # utilisée. Voir relay/agent_relay.py. L'appli desktop passe le sien :
        # une seule exécution d'agents à la fois, desktop, mobile et scheduler.
        self._agent_service: Optional[Any] = agent_service

        # Conversation Code (relay/code_hub.py) : celle de l'extension VS Code,
        # que la vue Code du téléphone et la page Code du PC partagent. Le chat
        # du téléphone (bridge) et elle ne se voient pas.
        self._code_hub: CodeHub = code_hub or get_code_hub()

        # État du serveur
        self._server_thread: Optional[threading.Thread] = None
        self._uvicorn_server: Optional[Any] = None
        self._running: bool = False
        self._start_time: Optional[float] = None

        # Tunnels actifs : un sous-processus + une URL publique par provider.
        # Plusieurs providers tournent en parallèle pour qu'au moins un soit
        # joignable même si l'opérateur mobile en filtre certains (ex.
        # *.trycloudflare.com bloqué par certains MVNO 5G).
        self._tunnel_processes: Dict[str, subprocess.Popen] = {}
        self._tunnel_urls: Dict[str, str] = {}
        self._tunnel_urls_lock = threading.Lock()
        # Vérification des tunnels (_watch_tunnels), sous le même verrou :
        # état de chaque tunnel annoncé, heure de la première annonce, et si
        # l'un d'eux a déjà répondu depuis le démarrage des tunnels
        self._tunnel_health: Dict[str, Dict[str, Any]] = {}
        self._tunnel_first_seen: Optional[float] = None
        self._tunnel_ever_ok = False
        self._tunnel_watch_stop: Optional[threading.Event] = None
        self._tunnel_probe: Callable[[str], bool] = self._probe_tunnel_url
        # Domaines sans joker (_probe_announced_tunnel) : adresses données par
        # les serveurs faisant autorité, et test envoyé à l'une d'elles
        self._tunnel_dns: Callable[[str], Optional[List[str]]] = self._dns_addresses
        self._tunnel_probe_at: Callable[[str, str], bool] = self._probe_tunnel_at
        # Liste des providers à activer. Personnalisable via config.yaml :
        #   relay.tunnel_providers: ["cloudflared", "localhost.run"]
        # serveo reste disponible mais n'est pas lancé par défaut : le nom de
        # ses tunnels contient l'adresse IP publique du réseau du PC, visible de
        # quiconque voit ce nom (QR code, DNS, réseau du téléphone)
        raw_providers = config.get(
            "tunnel_providers",
            ["cloudflared", "localhost.run"],
        )
        if isinstance(raw_providers, str):
            raw_providers = [raw_providers]
        self._tunnel_provider_names: List[str] = [
            p.strip().lower() for p in raw_providers if p and p.strip()
        ] or ["cloudflared"]

        # WebSocket clients connectés, dont ceux de l'extension VS Code : les
        # réponses du chat du téléphone ne leur sont jamais diffusées
        self._ws_clients: List[WebSocket] = []
        self._vscode_ws: set = set()

        # Boucle asyncio du serveur (initialisée à l'accept de la première
        # connexion WS) pour broadcaster depuis un thread GUI.
        self._loop: Optional[asyncio.AbstractEventLoop] = None

        # Uploads mobiles en attente : file_id -> {"path", "is_image", "filename"}
        self._uploads: Dict[str, Dict[str, Any]] = {}
        # Les mêmes, gardés après l'envoi : l'aperçu d'une pièce jointe, envoyée
        # ou non (file_preview), les plus anciens oubliés au-delà de _UPLOADS_SHOWN_MAX
        self._uploads_shown: Dict[str, Dict[str, Any]] = {}
        self._uploads_lock = threading.Lock()
        # Fichiers que les résultats d'agents (liens des sections) et les réponses
        # de la conversation Code envoyés au téléphone citent ou nomment : leur
        # aperçu (chemins normalisés → None, les plus anciens oubliés)
        self._linked_paths: Dict[str, None] = {}
        self._upload_dir = Path(tempfile.gettempdir()) / "my_ai_relay_uploads"
        self._upload_dir.mkdir(exist_ok=True)

        if not _FASTAPI_AVAILABLE:
            logger.warning(
                "FastAPI/uvicorn non installé. Le serveur Relay ne sera pas disponible."
            )
            return

        self._app = self._create_app()

    # ------------------------------------------------------------------
    # Propriétés
    # ------------------------------------------------------------------

    @property
    def ai_engine(self) -> Optional[Any]:
        """Retourne le moteur IA actuellement utilisé par le Relay."""
        return self._ai_engine

    @ai_engine.setter
    def ai_engine(self, engine: Any):
        self._ai_engine = engine

    @property
    def bridge(self) -> RelayBridge:
        """Retourne le RelayBridge pour synchroniser les messages entre les deux côtés."""
        return self._bridge

    @property
    def agent_service(self) -> Any:
        """Service d'agents serveur (lazy). Voir relay/agent_relay.py."""
        if self._agent_service is None:
            self._agent_service = AgentRelayService()
        return self._agent_service

    @property
    def code_hub(self) -> CodeHub:
        """Conversation Code partagée par VS Code, le téléphone et le PC."""
        return self._code_hub

    @property
    def tunnel_url(self) -> Optional[str]:
        """Retourne la première URL de tunnel publique disponible (compat).

        Pour la liste complète des tunnels actifs (un par provider), utiliser
        `tunnel_urls`. Cette propriété est conservée pour la rétrocompat
        avec l'ancienne popup GUI et le code externe.
        """
        with self._tunnel_urls_lock:
            for name in self._tunnel_provider_names:
                url = self._tunnel_urls.get(name)
                if url:
                    return url
            # Fallback : n'importe quelle URL connue (ordre indéterminé)
            for url in self._tunnel_urls.values():
                if url:
                    return url
        return None

    @property
    def tunnel_urls(self) -> Dict[str, str]:
        """Retourne un snapshot des URLs publiques actives par provider."""
        with self._tunnel_urls_lock:
            return dict(self._tunnel_urls)

    @property
    def tunnel_states(self) -> Dict[str, str]:
        """État de chaque tunnel annoncé, vu de ce PC.

        « checking » : pas encore vérifié ; « ok » : joignable (dans le QR
        code) ; « dead » : ne répond pas, ou son processus s'est arrêté.
        """
        with self._tunnel_urls_lock:
            return {
                provider: self._tunnel_health.get(provider, {}).get("state", "checking")
                for provider, url in self._tunnel_urls.items()
                if url
            }

    @property
    def auth_token(self) -> str:
        """Retourne le token d'authentification actuel pour accéder au Relay."""
        return self._auth_token

    @property
    def access_code(self) -> str:
        """Code d'accès à saisir sur le téléphone ou dans VS Code (sous le QR code)."""
        return self._access.code

    @property
    def access_failures(self) -> int:
        """Codes d'accès erronés saisis depuis le démarrage du Relay."""
        return self._access.failures

    @property
    def access_locked(self) -> bool:
        """Trop de codes erronés : plus aucun n'est accepté jusqu'au redémarrage."""
        return self._access.locked

    # ------------------------------------------------------------------
    # Chiffrement applicatif bout-en-bout (E2EE)
    #
    # Toutes les données utilisateur (prompts, réponses IA, contenu des
    # fichiers, historique) traversent un serveur de tunnel public
    # (Cloudflare, serveo, localhost.run) qui termine le TLS et voit
    # donc le HTTP en clair. Pour que la promesse « le contenu n'est
    # lisible que par le PC et le mobile » soit vraie, on ajoute une
    # couche AES-256-GCM au-dessus du WebSocket et des uploads. La clé
    # est partagée via le QR code (canal optique, hors-réseau).
    #
    # Wire format :
    #   - bytes : nonce(12) || ciphertext_avec_tag(N+16)
    #   - JSON  : {"e": "<base64url(bytes)>"}  (pour endpoints HTTP/WS texte)
    # ------------------------------------------------------------------

    @staticmethod
    def _b64u_encode(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")

    @staticmethod
    def _b64u_decode(s: str) -> bytes:
        pad = s + ("=" * ((4 - len(s) % 4) % 4))
        return base64.urlsafe_b64decode(pad.encode("ascii"))

    def encrypt_bytes(self, plaintext: bytes) -> bytes:
        """Chiffre des octets et retourne nonce(12) || ct(+tag)."""
        nonce = secrets.token_bytes(12)
        ct = self._aesgcm.encrypt(nonce, plaintext, None)
        return nonce + ct

    def decrypt_bytes(self, blob: bytes) -> bytes:
        """Déchiffre nonce(12) || ct(+tag). Lève InvalidTag si altéré."""
        if len(blob) < 12 + 16:
            raise ValueError("payload chiffré trop court")
        nonce, ct = blob[:12], blob[12:]
        return self._aesgcm.decrypt(nonce, ct, None)

    def encrypt_json(self, obj: Any) -> Dict[str, str]:
        """Chiffre un objet sérialisable et l'enveloppe en {'e': '<b64u>'}."""
        plain = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return {"e": self._b64u_encode(self.encrypt_bytes(plain))}

    def decrypt_json(self, wrapper: Dict[str, Any]) -> Any:
        """Inverse de `encrypt_json`. Lève si le format est invalide."""
        if not isinstance(wrapper, dict) or "e" not in wrapper:
            raise ValueError("enveloppe E2EE absente (clé 'e' manquante)")
        blob = self._b64u_decode(str(wrapper["e"]))
        plain = self.decrypt_bytes(blob)
        return json.loads(plain.decode("utf-8"))

    @property
    def relay_url(self) -> Optional[str]:
        """URL complète pour accéder au Relay (page de routage + tunnels + token).

        Renvoie l'URL de la page de routage GitHub Pages, qui pinge tous
        les tunnels publiés et redirige vers le premier joignable. Cette
        URL est ce qui est encodé dans le QR code : un seul scan, failover
        automatique côté client.

        N'y entrent que les tunnels joignables depuis ce PC (_router_urls) :
        None tant qu'aucun n'a répondu. La langue de My_AI l'accompagne : la
        page de routage la parle, comme la page mobile vers laquelle elle
        redirige.
        """
        urls = self._router_urls()
        if not urls:
            return None
        # La clé E2EE est intégrée au QR. Elle voyage par le fragment
        # (`#d=...`) qui n'est JAMAIS transmis à GitHub Pages ni au
        # serveur de tunnel : seul le navigateur du téléphone le lit.
        # Voir relay/static/app.js pour la consommation côté client.
        payload = json.dumps({
            "urls": urls,
            "token": self._auth_token,
            "key": self._b64u_encode(self._e2e_key),
            "lang": i18n.current_language(),
        })
        encoded = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")
        return f"{_ROUTER_PAGE_URL}#d={encoded}"

    def _router_urls(self) -> List[str]:
        """Tunnels de la page de routage : ceux qui ont répondu à ce PC.

        Si aucun n'a jamais répondu, passé _TUNNEL_VERIFY_GRACE après la
        première annonce, tous les tunnels annoncés : le PC ne peut peut-être
        pas les joindre (réseau filtré) alors que le téléphone le peut.
        Si l'un a déjà répondu, les muets n'y reviennent pas.
        """
        with self._tunnel_urls_lock:
            urls = {provider: url for provider, url in self._tunnel_urls.items() if url}
            reachable = [
                url for provider, url in urls.items()
                if self._tunnel_health.get(provider, {}).get("state") == "ok"
            ]
            if reachable:
                return reachable
            first = self._tunnel_first_seen
            if (urls and not self._tunnel_ever_ok and first is not None
                    and time.monotonic() - first >= _TUNNEL_VERIFY_GRACE):
                return list(urls.values())
            return []

    @property
    def local_url(self) -> str:
        """Adresse du Relay sur ce PC, jeton et clé E2EE compris.

        Même forme que l'adresse vers laquelle la page de routage redirige le
        téléphone (`?token=…#k=…`) : sert à ouvrir l'interface mobile dans un
        navigateur du PC, ou à un client de test, sans tunnel.
        """
        return (
            f"http://127.0.0.1:{self._port}/?token={self._auth_token}"
            f"#k={self._b64u_encode(self._e2e_key)}"
        )

    @property
    def _tunnel_target(self) -> str:
        """Adresse locale vers laquelle les tunnels renvoient le trafic.

        127.0.0.1, pas « localhost » : le Relay n'écoute qu'en IPv4, et
        « localhost » donne d'abord ::1. L'OpenSSH de Windows croit alors sa
        connexion établie, la perd aussitôt et n'essaie pas 127.0.0.1 : serveo
        et localhost.run répondaient « 502 » à tout (vu le 2026-10-19).
        """
        return f"127.0.0.1:{self._port}"

    @property
    def port(self) -> int:
        """Port sur lequel le serveur écoute."""
        return self._port

    @property
    def response_timeout(self) -> float:
        """Délai max d'attente de la réponse IA côté WebSocket (secondes)."""
        return self._response_timeout

    @property
    def upload_dir(self) -> Path:
        """Dossier local temporaire des fichiers uploadés depuis le mobile."""
        return self._upload_dir

    @property
    def start_time(self) -> Optional[float]:
        """Timestamp de démarrage du serveur, ou None si non démarré."""
        return self._start_time

    @property
    def ws_clients(self) -> List["WebSocket"]:
        """Liste des clients WebSocket actuellement connectés."""
        return self._ws_clients

    def _chat_clients(self) -> List["WebSocket"]:
        """Clients du chat du téléphone : tous, sauf les extensions VS Code."""
        return [ws for ws in self._ws_clients if ws not in self._vscode_ws]

    # ------------------------------------------------------------------
    # Authentification
    # ------------------------------------------------------------------

    def verify_token(self, token: str) -> bool:
        """Vérifie si le token fourni est valide."""
        return token == self._auth_token

    def unlock(self, code: Any) -> Dict[str, Any]:
        """Code d'accès saisi : session si c'est le bon (voir _AccessCode.unlock)."""
        return self._access.unlock(code)

    def verify_session(self, session: Optional[str]) -> bool:
        """Session ouverte par le code d'accès depuis le démarrage du Relay."""
        return self._access.verify(session)

    def get_static_assets_version(self) -> str:
        """Version de cache-busting des assets statiques du Relay.

        Basée sur le dernier mtime de la page, de ses scripts (dont markdown.js,
        turn.js et preview.js, partagés avec l'extension VS Code), de ses
        feuilles de style et de ses catalogues.
        """
        asset_paths = [
            _STATIC_DIR / "index.html",
            _STATIC_DIR / "i18n.js",
            _STATIC_DIR / "markdown.js",
            _STATIC_DIR / "turn.js",
            _STATIC_DIR / "preview.js",
            _STATIC_DIR / "app.js",
            _STATIC_DIR / "agents.js",
            _STATIC_DIR / "code.js",
            _STATIC_DIR / "thread.css",
            _STATIC_DIR / "style.css",
            *sorted(_LOCALES_DIR.glob("*.json")),
        ]
        mtimes: List[int] = []
        for path in asset_paths:
            if not path.exists():
                continue
            try:
                mtimes.append(int(path.stat().st_mtime))
            except OSError:
                continue
        if not mtimes:
            return str(int(time.time()))
        return str(max(mtimes))

    def register_upload(
        self,
        file_id: str,
        path: Path,
        is_image: bool,
        filename: str,
    ) -> None:
        """Enregistre un upload mobile en attente de consommation par le WS."""
        with self._uploads_lock:
            self._uploads[file_id] = {
                "path": str(path),
                "is_image": is_image,
                "filename": filename,
                "ts": time.time(),
            }
            self._uploads_shown[file_id] = self._uploads[file_id]
            while len(self._uploads_shown) > _UPLOADS_SHOWN_MAX:
                self._uploads_shown.pop(next(iter(self._uploads_shown)))

    def consume_upload_ids(self, file_ids: List[str]) -> tuple[Optional[str], List[str]]:
        """Consomme les file_ids et retourne (image_path, file_paths)."""
        image_path: Optional[str] = None
        file_paths: List[str] = []
        with self._uploads_lock:
            for fid in file_ids:
                info = self._uploads.pop(fid, None)
                if not info:
                    continue
                if info.get("is_image") and image_path is None:
                    image_path = info["path"]
                else:
                    file_paths.append(info["path"])
        return image_path, file_paths

    def consume_uploads(self, file_ids: Any) -> List[Tuple[str, str]]:
        """Consomme les file_ids d'un message Code : (chemin, nom du fichier envoyé)."""
        files: List[Tuple[str, str]] = []
        if not isinstance(file_ids, list):
            return files
        with self._uploads_lock:
            for fid in file_ids:
                info = self._uploads.pop(str(fid), None)
                if info:
                    files.append((info["path"], info.get("filename") or Path(info["path"]).name))
        return files

    # ------------------------------------------------------------------
    # Aperçu d'un fichier (modale du téléphone et de l'extension VS Code)
    # ------------------------------------------------------------------

    def preview_allowed(self, path: str) -> bool:
        """Fichier que le Relay montre : envoyé par le téléphone ou VS Code, ou
        que leurs conversations montrent (pièce jointe, fichier cité ou nommé
        par une réponse, document ou image produit). Jamais un autre fichier du PC."""
        if not path or not os.path.isfile(path):
            return False
        normalized = os.path.normcase(os.path.abspath(path))
        try:
            real = os.path.realpath(path)
            uploads = os.path.realpath(str(self._upload_dir))
            if os.path.commonpath([os.path.normcase(real), os.path.normcase(uploads)]) == \
                    os.path.normcase(uploads):
                return True
        except (OSError, ValueError):
            pass
        if normalized in self._bridge.known_paths():
            return True
        with self._uploads_lock:
            if normalized in self._linked_paths:
                return True
        known = getattr(self._code_hub, "known_paths", None)
        return bool(callable(known) and normalized in known())

    def note_agent_links(self, event: Any) -> None:
        """Événement de la page Agents envoyé au téléphone : les fichiers que la
        fin d'une section cite ou nomme (liens) deviennent montrables."""
        if not isinstance(event, dict) or event.get("type") != "agent_section_end":
            return
        self._note_linked_paths(event.get("links"))

    def _note_linked_paths(self, links: Any) -> None:
        """Fichiers des liens envoyés au téléphone : montrables (jamais un dossier).

        Un lien renvoyé (conversation Code relue) redevient le plus récent : les
        plus anciens oubliés au-delà de _LINKED_PATHS_MAX sont ceux qu'aucune
        vue ne montre plus."""
        if not isinstance(links, list) or not links:
            return
        with self._uploads_lock:
            for link in links:
                path = link.get("path") if isinstance(link, dict) else None
                if isinstance(path, str) and path and not link.get("dir"):
                    key = os.path.normcase(os.path.abspath(path))
                    self._linked_paths.pop(key, None)
                    self._linked_paths[key] = None
            while len(self._linked_paths) > _LINKED_PATHS_MAX:
                self._linked_paths.pop(next(iter(self._linked_paths)))

    def code_mobile_view(self, event: Dict[str, Any]) -> Dict[str, Any]:
        """Événement de la conversation Code pour la vue Code du téléphone.

        Comme sur la page Code de la fenêtre, chaque réponse terminée porte les
        fichiers qu'elle cite ou nomme (« links », relay/code_links.py) : à sa fin
        (code_done) et à chaque lecture de la conversation (code_snapshot). Le
        Relay en montre alors l'aperçu. Appelé sous le verrou du hub.
        """
        view = mobile_view(event)
        kind = event.get("type")
        if kind == "snapshot":
            self._note_linked_paths(link_transcript(
                view.get("messages") or [], self._code_hub.workspace_roots(), "links"))
        elif kind == "done" and event.get("status") in LINKED_STATUSES:
            links = self._code_hub.reply_links(str(event.get("message_id") or ""))
            if links:
                view["links"] = links
                self._note_linked_paths(links)
        return view

    def preview_file(self, request: Dict[str, Any]) -> Dict[str, Any]:
        """Réponse à une demande d'aperçu (message WS « file_preview »).

        request : {"file_id"} (envoi du téléphone ou de VS Code) ou {"path"}
        (fichier de la conversation), et "download" pour le fichier lui-même.
        Renvoie {"ok": True, kind, name, size…} (relay/file_preview.py) ou
        {"ok": False, "error"}, message traduit.
        """
        from relay import file_preview  # pylint: disable=import-outside-toplevel

        file_id, raw_path = request.get("file_id"), request.get("path")
        path, name = None, None
        if isinstance(file_id, str) and file_id:
            with self._uploads_lock:
                info = self._uploads_shown.get(file_id)
            if info:
                path, name = info["path"], info.get("filename")
        elif isinstance(raw_path, str) and 0 < len(raw_path) <= 4096:
            if self.preview_allowed(raw_path):
                path = raw_path
                name = file_preview.display_name(raw_path, str(self._upload_dir))
        if not path:
            return {"ok": False, "error": tr("files.notFound")}
        try:
            if request.get("download"):
                return {"ok": True, **file_preview.build_download(path, name)}
            return {"ok": True, **file_preview.build_preview(path, name)}
        except file_preview.PreviewError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Aperçu Relay impossible (%s) : %s", path, exc)
            return {"ok": False, "error": tr("files.previewFailed", error=exc)}

    # ------------------------------------------------------------------
    # Construction de l'application FastAPI
    # ------------------------------------------------------------------

    def _create_app(self) -> Any:
        """Appli ASGI du Relay : FastAPI, enveloppée par _UploadTooLarge."""
        app = FastAPI(
            title="My_AI Relay",
            description="Accès mobile à My_AI",
            version="1.0.0",
            docs_url=None,  # Pas de docs Swagger en production
            redoc_url=None,
            # Corps borné avant d'être lu : le tunnel public mène ici sans jeton
            # (POST /api/upload a sa propre limite)
            **_fastapi_options(FastAPI.__init__, max_body_size=_BODY_MAX),
        )

        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

        self._register_routes(app)

        # Servir les fichiers statiques (CSS, JS)
        if _STATIC_DIR.exists():
            app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

        return _UploadTooLarge(app)

    def _register_routes(self, app: "FastAPI") -> None:
        server = self  # Capture pour les closures

        def _authorize(token: Optional[str], session: Optional[str]) -> None:
            """Jeton du lien (QR code), puis session ouverte par le code d'accès."""
            if not token or not server.verify_token(token):
                raise HTTPException(status_code=401, detail=tr("relay.unauthorized"))
            if not server.verify_session(session):
                raise HTTPException(status_code=403, detail=tr("relay.codeRequired"))

        # =================================================================
        # GET / — Interface mobile (lien du QR code)
        # =================================================================

        @app.get("/", response_class=HTMLResponse)
        async def serve_app(token: Optional[str] = Query(default=None)):
            """Sert l'interface mobile (vérifie le token via query param)."""
            index_file = _STATIC_DIR / "index.html"
            if not index_file.exists():
                return HTMLResponse(
                    f"<h1>My_AI Relay</h1><p>{tr('relay.pageMissing')}</p>",
                    status_code=500,
                )

            if token and server.verify_token(token):
                html = index_file.read_text(encoding="utf-8")
                # Injecter le token dans le HTML pour le WebSocket
                html = html.replace("%%RELAY_TOKEN%%", token)
                html = html.replace("%%ASSET_VERSION%%", server.get_static_assets_version())
                # Langue de My_AI sur le PC, et les textes de la page dans cette langue
                language = i18n.current_language()
                html = html.replace("%%LANG%%", language)
                html = html.replace("%%DIR%%", "rtl" if i18n.is_rtl(language) else "ltr")
                html = html.replace("%%I18N%%", page_catalog_json(language))
                return HTMLResponse(html)
            # Adresse du tunnel sans jeton, ou lien d'un démarrage précédent :
            # rien à saisir ici, l'accès passe par le lien du QR code
            return HTMLResponse(_get_link_required_page(), status_code=401)

        # =================================================================
        # POST /api/unlock — Code d'accès (affiché sous le QR code)
        # =================================================================

        @app.post("/api/unlock")
        async def unlock(data: dict, token: str = Query(...)):
            """Échange le code d'accès contre une session (WebSocket et API).

            Le code arrive chiffré (enveloppe E2EE) : l'opérateur du tunnel, qui
            voit passer le jeton, ne le lit pas, et sans la clé du lien on ne
            peut pas en essayer un. Réponse chiffrée : voir RelayServer.unlock.
            """
            if not server.verify_token(token):
                raise HTTPException(status_code=401, detail=tr("relay.unauthorized"))
            try:
                request = server.decrypt_json(data)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=tr("relay.badPayload")) from exc
            code = request.get("code") if isinstance(request, dict) else None
            return server.encrypt_json(server.unlock(code))

        # =================================================================
        # GET /api/health — Santé du serveur
        # =================================================================

        @app.get("/api/health")
        async def health():
            uptime = round(time.time() - server.start_time, 2) if server.start_time else 0
            return {
                "status": "ok",
                "relay": "My_AI Relay",
                "version": "1.0.0",
                "uptime_seconds": uptime,
                "engine_ready": server.ai_engine is not None,
                "connected_clients": len(server.ws_clients),
                # L'extension VS Code ne demande le code qu'aux Relay qui l'exigent
                # (ceux d'avant le code d'accès n'ont pas /api/unlock)
                "access_code_required": True,
            }

        # =================================================================
        # GET /api/history — Historique de la conversation
        # =================================================================

        @app.get("/api/history")
        async def get_history(token: str = Query(...), session: str = Query(default="")):
            _authorize(token, session)
            # Réponse chiffrée E2EE : le clair {"history": [...]} est
            # encapsulé dans {"e": "<b64u>"} pour ne pas être lisible
            # par le serveur de tunnel public.
            return server.encrypt_json({"history": server.bridge.history})

        # =================================================================
        # GET /api/prompts — Bibliothèque de prompts / slash commands
        # (pour l'autocomplétion "/" et l'insertion de templates côté
        # mobile web ET extension VS Code, tous deux clients E2EE).
        # =================================================================

        @app.get("/api/prompts")
        async def get_prompts(token: str = Query(...), session: str = Query(default="")):
            _authorize(token, session)
            lib = getattr(server.ai_engine, "prompt_library", None)
            prompts = []
            if lib is not None:
                try:
                    prompts = [
                        {
                            "id": t.get("id"),
                            "command": t.get("command"),
                            "title": t.get("title"),
                            "description": t.get("description", ""),
                            "content": t.get("content", ""),
                            # D'où vient la commande, que le menu « / » montre
                            "kind": "prompt",
                        }
                        for t in lib.list()
                        if t.get("command")
                    ]
                except Exception as exc:  # pragma: no cover - dégradation gracieuse
                    logger.warning("Lecture prompts échouée: %s", exc)
            # Skills activés (« /nom-du-skill demande ») : le PC les déroule à l'envoi
            # (core/skill_tools.expand_command) ; un prompt de la bibliothèque du même
            # nom garde « /nom », le skill est proposé sous « /skill:nom » (name : son
            # nom, par lequel le téléphone et VS Code le trouvent aussi)
            taken = [item["command"] for item in prompts]
            try:
                prompts += [
                    {"id": f"skill:{item['name']}", "command": item["command"],
                     "name": item["name"], "title": item["title"],
                     "description": item["description"], "content": "", "skill": True,
                     "kind": "skill"}
                    for item in skill_commands(skill_library(), "", taken)
                ]
            except Exception as exc:  # pragma: no cover - dégradation gracieuse
                logger.warning("Skills non lus : %s", exc)
            # Prompts des serveurs MCP connectés (« /serveur:prompt ») : le PC les
            # déroule à l'envoi, le téléphone n'en insère que la commande
            prompt_commands = getattr(getattr(server.ai_engine, "mcp_manager", None),
                                      "prompt_commands", None)
            if callable(prompt_commands):
                try:
                    prompts += [
                        {"id": f"mcp:{item['command']}", "command": item["command"],
                         "title": item["title"], "description": item["description"],
                         "content": "", "server": item["server"], "kind": "mcp"}
                        for item in prompt_commands()
                    ]
                except Exception as exc:  # pragma: no cover - dégradation gracieuse
                    logger.warning("Prompts MCP non lus : %s", exc)
            # Chiffré E2EE comme l'historique (contenu utilisateur potentiel).
            return server.encrypt_json({"prompts": prompts})

        # =================================================================
        # GET /api/pending — Récupérer une réponse IA en attente (après
        # reconnexion d'un mobile dont le WebSocket est mort pendant la
        # génération). Le client fournit le dernier message_id connu.
        # =================================================================

        @app.get("/api/pending")
        async def get_pending(
            token: str = Query(...),
            message_id: str = Query(...),
            session: str = Query(default=""),
        ):
            _authorize(token, session)
            # Toutes les branches de cet endpoint contiennent du contenu
            # utilisateur (réponse IA partielle ou finale) : on chiffre
            # systématiquement la réponse, même celle "vide", pour éviter
            # qu'un opérateur de tunnel apprenne par taille/structure
            # qu'une génération est en cours pour un message donné.
            pending = server.bridge.consume_pending_response(message_id)
            if pending is not None:
                return server.encrypt_json({
                    "pending": True,
                    "final": True,
                    "message_id": message_id,
                    "message": pending,
                    "timestamp": datetime.now().isoformat(),
                    **server.bridge.response_extras(message_id),
                })
            partial = server.bridge.get_active_stream(message_id)
            if partial is not None:
                return server.encrypt_json({
                    "pending": True,
                    "final": False,
                    "message_id": message_id,
                    "message": partial,
                    "timestamp": datetime.now().isoformat(),
                })
            return server.encrypt_json({"pending": False, "message_id": message_id})

        # =================================================================
        # POST /api/upload — Upload de fichier/image depuis le mobile
        # =================================================================

        # FastAPI lit le formulaire avant d'appeler la fonction (donc avant
        # _authorize) : corps et formulaire bornés avant leur lecture
        @app.post("/api/upload", **_fastapi_options(
            app.post, max_body_size=_UPLOAD_BODY_MAX, form_limits=_UPLOAD_FORM_LIMITS))
        async def upload_file(
            token: str = Query(...),
            file: UploadFile = File(...),
            session: str = Query(default=""),
        ):
            """Reçoit un fichier chiffré (E2EE) depuis le mobile.

            Wire format du body (après lecture des bytes) :
              nonce(12) || aes_gcm_ciphertext(N+16)

            Le clair (après déchiffrement) est :
              "MYAI"(4) || filename_len(2 BE) || filename_utf8(L) || content

            Le `filename` envoyé en multipart est ignoré côté serveur (le
            client peut y mettre n'importe quoi pour ne pas révéler le
            vrai nom au tunnel public). La taille `_MAX_UPLOAD_SIZE`
            s'applique au **clair** : on borne la taille du ciphertext
            lue à `_MAX_UPLOAD_SIZE + 1024` (marge nonce+tag+header) avant
            de déchiffrer, et on revérifie après déchiffrement. Avant tout
            cela, FastAPI refuse un corps de plus de `_UPLOAD_BODY_MAX`
            octets (413, même message) et plus d'un fichier ou un autre
            champ (400), sans les lire.
            """
            _authorize(token, session)

            # 1. Lire le ciphertext en bornant la taille
            cipher_max = _MAX_UPLOAD_SIZE + 1024
            buf = bytearray()
            try:
                while True:
                    chunk = await file.read(65536)
                    if not chunk:
                        break
                    buf.extend(chunk)
                    if len(buf) > cipher_max:
                        raise HTTPException(
                            status_code=413,
                            detail=tr("relay.fileTooBig", mb=_MAX_UPLOAD_SIZE // (1024 * 1024)),
                        )
            except HTTPException:
                raise
            except Exception as e:
                logger.error("Erreur lecture upload Relay : %s", e)
                raise HTTPException(status_code=500, detail=tr("relay.receiveError")) from e

            # 2. Déchiffrer
            try:
                plain = server.decrypt_bytes(bytes(buf))
            except Exception as e:
                logger.warning("Upload rejeté (E2EE invalide) : %s", e)
                raise HTTPException(status_code=400, detail=tr("relay.badPayload")) from e

            # 3. Parser le clair : "MYAI" || u16_be(filename_len) || filename || content
            if len(plain) < 4 + 2 or plain[:4] != b"MYAI":
                raise HTTPException(status_code=400, detail=tr("relay.badUpload"))
            fname_len = int.from_bytes(plain[4:6], "big")
            header_len = 4 + 2 + fname_len
            if fname_len == 0 or fname_len > 256 or len(plain) < header_len:
                raise HTTPException(status_code=400, detail=tr("relay.badUploadHeader"))
            try:
                original_name = plain[6:6 + fname_len].decode("utf-8")
            except UnicodeDecodeError as exc:
                raise HTTPException(status_code=400, detail=tr("relay.badFileName")) from exc
            content = plain[header_len:]
            size = len(content)
            if size > _MAX_UPLOAD_SIZE:
                raise HTTPException(
                    status_code=413,
                    detail=tr("relay.fileTooBig", mb=_MAX_UPLOAD_SIZE // (1024 * 1024)),
                )

            # 4. Validation du nom et de l'extension (mêmes règles qu'avant)
            safe_name = re.sub(r"[^\w\.\-]", "_", original_name)[:120] or "upload"
            ext = Path(safe_name).suffix.lower()
            if ext in _IMAGE_EXTS:
                is_image = True
            elif ext in _DOC_EXTS:
                is_image = False
            else:
                raise HTTPException(
                    status_code=415,
                    detail=tr("relay.unsupportedFormat", ext=ext or tr("relay.unknownExt")),
                )

            # 5. Écrire le clair sur disque, un dossier par envoi : le fichier
            # garde son nom (bulle de la fenêtre, réponse qui le nomme, aperçu),
            # comme les envois de la fenêtre
            file_id = uuid.uuid4().hex[:16]
            dest = server.upload_dir / file_id / safe_name
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("wb") as f:
                    f.write(content)
            except Exception as e:
                logger.error("Erreur écriture upload Relay : %s", e)
                try:
                    dest.unlink(missing_ok=True)
                except Exception:
                    pass
                raise HTTPException(status_code=500, detail=tr("relay.writeError")) from e

            server.register_upload(
                file_id=file_id,
                path=dest,
                is_image=is_image,
                filename=safe_name,
            )

            logger.info(
                "Upload Relay reçu (E2EE) : %s (%d octets, image=%s, id=%s)",
                safe_name, size, is_image, file_id,
            )
            # La réponse contient `filename` (le vrai nom, déchiffré) :
            # on chiffre la réponse pour qu'elle ne fuite pas non plus.
            return server.encrypt_json({
                "file_id": file_id,
                "filename": safe_name,
                "is_image": is_image,
                "size": size,
            })

        # =================================================================
        # WebSocket /ws — Chat temps réel
        # =================================================================

        @app.websocket("/ws")
        async def websocket_endpoint(websocket: WebSocket):
            # Extraire le token manuellement depuis les query params
            # (Query(...) de FastAPI peut rejeter silencieusement le WS
            # handshake avant accept(), surtout à travers un tunnel)
            token = websocket.query_params.get("token", "")
            logger.info("Tentative de connexion WebSocket (token=%s...)", token[:6] if token else "vide")

            if not token or not server.verify_token(token):
                logger.warning("WebSocket rejeté : token invalide")
                await websocket.close(code=4001, reason=tr("relay.unauthorized"))
                return

            if not server.verify_session(websocket.query_params.get("session", "")):
                # Accepté puis fermé : refusé avant accept(), le client ne verrait
                # qu'un échec HTTP 403 ; le code 4003 lui fait demander le code
                logger.warning("WebSocket rejeté : code d'accès non saisi")
                await websocket.accept()
                await websocket.close(code=4003, reason=tr("relay.codeRequired"))
                return

            await websocket.accept()
            server.ws_clients.append(websocket)
            server.bridge.connected_clients = len(server.ws_clients)
            logger.info(
                "Client Relay connecté (%d actifs)", len(server.ws_clients)
            )

            async def _send_encrypted(payload: Dict[str, Any]) -> None:
                """Sérialise + chiffre + envoie un message WS."""
                wrapper = server.encrypt_json(payload)
                await websocket.send_text(json.dumps(wrapper, separators=(",", ":")))

            # ----------------------------------------------------------------
            # Client « mobile » ou « vscode ».
            #
            # Par défaut un client est "mobile" : pas de tool calling, le flux
            # de chat reste celui d'avant (bridge → GUI desktop → MCP locaux
            # complets). Si l'extension VS Code envoie un `client_hello` avec
            # `client_kind: "vscode"`, ses messages vont à la conversation
            # Code (relay/code_hub.py) : boucle agentique qui DÉLÈGUE
            # l'exécution des outils à l'extension, et que le téléphone (vue
            # Code) et le PC (page Code) partagent. Les réponses du chat du
            # téléphone ne sont jamais diffusées à l'extension.
            # ----------------------------------------------------------------
            client_kind: str = "mobile"
            # Extension VS Code inscrite à la conversation Code (client_hello)
            code_link: Optional[VSCodeLink] = None
            # Abonnement à la conversation Code : l'extension dès son
            # client_hello, le téléphone quand il ouvre la vue Code
            code_unsubscribe: Optional[Callable[[], None]] = None
            # Tâches détachées de ce WS (réponse du chat mobile, indexation
            # @codebase, agents) : la boucle receive_text() reste libre de
            # lire un Stop ou un tool_result pendant qu'elles tournent.
            agentic_tasks: List[asyncio.Task] = []

            # ----------------------------------------------------------------
            # File d'envoi ordonnée de ce WS.
            #
            # Les événements produits ailleurs que dans cette boucle (page
            # « Agents » : workflows et débats dans des threads ; conversation
            # Code : texte en streaming, tool_use, approbations) transitent
            # par une file unique drainée par une seule coroutine : deux
            # `send_text` concurrents ne s'entrelacent pas, et un tool_use ne
            # double pas le texte qui le précède. Les threads y poussent via
            # call_soon_threadsafe.
            # ----------------------------------------------------------------
            outbox: "asyncio.Queue[Dict[str, Any]]" = asyncio.Queue()
            agent_loop = asyncio.get_event_loop()
            # exec_ids des workflows/débats lancés sur ce WS (pour interruption
            # à la déconnexion).
            active_agent_execs: set = set()

            def outbox_put(event: Optional[Dict[str, Any]]) -> None:
                """Dépose un message dans la file du WS, depuis n'importe quel fil."""
                if event is None:
                    return
                try:
                    agent_loop.call_soon_threadsafe(outbox.put_nowait, event)
                except Exception:
                    pass  # boucle du Relay fermée

            async def _drain_outbox() -> None:
                while True:
                    event = await outbox.get()
                    try:
                        await _send_encrypted(event)
                    except Exception:
                        # WS mort : on cesse de drainer, le finally nettoiera.
                        break
            outbox_task = asyncio.create_task(_drain_outbox())

            def code_deliver(event: Dict[str, Any]) -> None:
                """Événement de la conversation Code, dans le protocole de ce client."""
                if code_link is not None:
                    outbox_put(vscode_view(event, code_link.id))
                else:
                    outbox_put(server.code_mobile_view(event))

            def code_subscribe() -> None:
                """Inscrit ce WS à la conversation Code ; l'état complet arrive d'abord."""
                nonlocal code_unsubscribe
                if code_unsubscribe is None:
                    code_unsubscribe = server.code_hub.subscribe(code_deliver, snapshot=True)
                else:
                    server.code_hub.push_snapshot(code_deliver)

            try:
                while True:
                    data = await websocket.receive_text()
                    # Tous les messages WS doivent arriver chiffrés
                    # (enveloppe {"e": "..."}). Pas de fallback clair :
                    # downgrade attack-proof.
                    try:
                        wrapper = json.loads(data)
                        msg_data = server.decrypt_json(wrapper)
                    except Exception as dec_err:
                        logger.warning(
                            "Message WS rejeté (E2EE invalide): %s", dec_err
                        )
                        await websocket.close(code=4002, reason="E2EE requis")
                        break
                    if not isinstance(msg_data, dict):
                        logger.warning("Message WS ignoré : payload non-objet")
                        continue

                    msg_type = msg_data.get("type")

                    # ────────────────────────────────────────────────────
                    # client_hello : identification du client (VS Code)
                    # ────────────────────────────────────────────────────
                    # Reçu une fois à la connexion par l'extension VS Code
                    # pour activer le mode agentique. Le mobile n'envoie
                    # jamais ce message : son `client_kind` reste "mobile"
                    # et le flux historique (bridge → GUI) reste utilisé.
                    # L'extension est alors inscrite à la conversation Code
                    # (son état complet suit l'accusé de réception) et
                    # retirée de la diffusion du chat du téléphone.
                    if msg_type == "client_hello":
                        kind = msg_data.get("client_kind", "mobile")
                        if isinstance(kind, str) and kind in ("vscode", "mobile"):
                            client_kind = kind
                        wi = msg_data.get("workspace_info", "")
                        # cap pour éviter prompt-injection démesurée
                        workspace_info = wi[:4000] if isinstance(wi, str) else ""
                        await _send_encrypted({
                            "type": "hello_ack",
                            "server": "myai-relay",
                            "client_kind": client_kind,
                            "agentic_enabled": client_kind == "vscode",
                            # Conversation Code partagée (sinon : Relay d'avant)
                            "code": True,
                            # Langue de My_AI : l'extension parle la même
                            "language": i18n.current_language(),
                        })
                        if client_kind == "vscode":
                            server._vscode_ws.add(websocket)
                            if code_link is None:
                                code_link = server.code_hub.connect_vscode(
                                    agent_loop, outbox_put, workspace_info)
                                code_subscribe()
                            else:
                                server.code_hub.update_vscode(code_link, workspace_info)
                        logger.info(
                            "Client identifié : kind=%s, workspace_info=%d chars",
                            client_kind, len(workspace_info),
                        )
                        continue

                    # ────────────────────────────────────────────────────
                    # tool_result : réponse de l'extension à un tool_use
                    # ────────────────────────────────────────────────────
                    if msg_type == "tool_result":
                        call_id = msg_data.get("call_id", "")
                        if not isinstance(call_id, str) or not call_id or code_link is None:
                            continue
                        content = msg_data.get("content", "")
                        if not isinstance(content, str):
                            try:
                                content = json.dumps(content, ensure_ascii=False)
                            except Exception:
                                content = str(content)
                        if not server.code_hub.tool_result(
                                code_link, call_id, content,
                                bool(msg_data.get("is_error", False))):
                            logger.debug(
                                "tool_result reçu pour call_id inconnu ou expiré: %s",
                                call_id,
                            )
                        continue

                    # ────────────────────────────────────────────────────
                    # tool_status : approbation demandée, outil lancé ou
                    # refusé dans l'extension (montré sur le PC et le téléphone)
                    # ────────────────────────────────────────────────────
                    if msg_type == "tool_status":
                        if code_link is not None:
                            options = msg_data.get("options")
                            server.code_hub.tool_status(
                                code_link, str(msg_data.get("call_id", "")),
                                str(msg_data.get("status", "")),
                                options if isinstance(options, list) else None,
                            )
                        continue

                    # ────────────────────────────────────────────────────
                    # file_preview : aperçu d'un fichier montré par la
                    # conversation (téléphone, VS Code), ou le fichier
                    # lui-même (download). Lu hors de la boucle : un PDF
                    # rendu en images prend quelques secondes
                    # ────────────────────────────────────────────────────
                    if msg_type == "file_preview":
                        request_id = msg_data.get("request_id")
                        if not isinstance(request_id, str) or not _PREVIEW_ID.match(request_id):
                            continue

                        async def _preview(request=msg_data, rid=request_id):
                            result = await agent_loop.run_in_executor(
                                None, server.preview_file, request)
                            outbox_put({"type": "file_preview", "request_id": rid, **result})

                        preview_task = asyncio.create_task(_preview())
                        agentic_tasks.append(preview_task)
                        preview_task.add_done_callback(
                            lambda t: agentic_tasks.remove(t) if t in agentic_tasks else None
                        )
                        continue

                    # ────────────────────────────────────────────────────
                    # Conversation Code : vue Code du téléphone, Effacer de
                    # l'extension (les messages de l'extension arrivent en
                    # « chat », plus bas)
                    # ────────────────────────────────────────────────────
                    if msg_type == "code_subscribe":
                        code_subscribe()
                        continue
                    if msg_type == "code_chat":
                        try:
                            server.code_hub.send(
                                str(msg_data.get("message", "")), "mobile",
                                files=server.consume_uploads(msg_data.get("file_ids")),
                            )
                        except CodeError as exc:
                            outbox_put({"type": "code_error", "message": str(exc)})
                        continue
                    if msg_type == "code_stop":
                        server.code_hub.stop()
                        continue
                    if msg_type == "code_clear":
                        server.code_hub.clear()
                        continue
                    if msg_type == "code_approve":
                        server.code_hub.approve(str(msg_data.get("call_id", "")),
                                                str(msg_data.get("decision", "")))
                        continue

                    # ────────────────────────────────────────────────────
                    # Page « Agents » (mobile) — gestion + exécution
                    # ────────────────────────────────────────────────────
                    # Ces messages s'exécutent côté serveur (orchestrateur
                    # d'agents local, modèle Ollama) et streament leurs
                    # résultats via la file outbox. Indépendant du flux de
                    # chat (qui délègue au GUI desktop via le bridge).
                    if msg_type in (
                        "agents_list", "agent_create", "agent_edit",
                        "agent_delete", "agent_execute", "agent_debate",
                        "agent_stop",
                    ):
                        def agent_emit(event, put=outbox.put_nowait):
                            server.note_agent_links(event)
                            put(event)

                        def agent_emit_threadsafe(event):
                            server.note_agent_links(event)
                            outbox_put(event)

                        await server.handle_agent_message(
                            msg_type=msg_type,
                            msg_data=msg_data,
                            emit_async=agent_emit,
                            emit_threadsafe=agent_emit_threadsafe,
                            loop=agent_loop,
                            tasks=agentic_tasks,
                            active_execs=active_agent_execs,
                        )
                        continue

                    # ────────────────────────────────────────────────────
                    # Dossier projet attaché (@codebase) — VS Code
                    # ────────────────────────────────────────────────────
                    # Attache/réindexe/détache un DOSSIER ENTIER au workspace,
                    # indexé localement (FolderIndexer). Tâche détachée : l'index
                    # peut être long, la boucle WS doit rester réactive.
                    if msg_type in (
                        "codebase_attach", "codebase_reindex",
                        "codebase_detach", "codebase_status",
                    ):
                        task = asyncio.create_task(
                            server.handle_codebase_message(
                                msg_type, msg_data, _send_encrypted,
                            )
                        )
                        agentic_tasks.append(task)
                        task.add_done_callback(
                            lambda t: agentic_tasks.remove(t)
                            if t in agentic_tasks else None
                        )
                        continue

                    # ────────────────────────────────────────────────────
                    # stop_generation : arrêt de la génération du chat mobile
                    # ────────────────────────────────────────────────────
                    # Le bouton STOP du chat mobile. La réponse est produite
                    # par le GUI desktop via le bridge ; on lui transmet la
                    # demande d'interruption, qu'il consomme dans sa boucle de
                    # polling (interrupt_ai → réponse partielle « interrompue »).
                    # Accord du téléphone avant un outil MCP (carte du chat) :
                    # rendu au chat du PC, qui attend la première réponse
                    if msg_type == "confirm_response" and client_kind != "vscode":
                        server.bridge.answer_confirm(
                            str(msg_data.get("confirm_id") or ""),
                            bool(msg_data.get("accepted")),
                            bool(msg_data.get("remember")),
                        )
                        continue

                    if msg_type == "stop_generation":
                        if client_kind == "vscode":
                            # Conversation Code : la boucle agentique en cours
                            # s'arrête (génération du LLM ET appels d'outils), d'où
                            # que vienne son message ; sa réponse « interrompue »
                            # arrive par la conversation.
                            if not server.code_hub.stop():
                                # Rien en cours : la réponse a pu être perdue (WS
                                # reconnecté pendant la génération). Le client
                                # l'attend encore et resterait bloqué en mode STOP.
                                outbox_put({
                                    "type": "response",
                                    "message": tr("relay.interrupted"),
                                    "message_id": msg_data.get("message_id", "") or "",
                                    "timestamp": datetime.now().isoformat(),
                                })
                        else:
                            # Chat mobile : la réponse vient du GUI desktop via le
                            # bridge ; on lui transmet la demande d'interruption.
                            server.bridge.request_interrupt()
                        continue

                    # ────────────────────────────────────────────────────
                    # chat — conversation Code (VS Code uniquement)
                    # ────────────────────────────────────────────────────
                    # La boucle agentique tourne en tâche détachée (code_hub) :
                    # elle awaite des `tool_result` qui n'arrivent que par
                    # cette boucle receive_text(), qui doit rester libre.
                    if msg_type == "chat" and client_kind == "vscode":
                        files = server.consume_uploads(msg_data.get("file_ids"))
                        try:
                            server.code_hub.send(
                                str(msg_data.get("message", "")), "vscode",
                                client=code_link.id if code_link else None, files=files,
                            )
                        except CodeError as exc:
                            outbox_put({
                                "type": "response",
                                "message": str(exc),
                                "message_id": "",
                                "timestamp": datetime.now().isoformat(),
                                "status": "error",
                            })
                        continue

                    if msg_type == "chat":
                        user_text = msg_data.get("message", "").strip()
                        raw_ids = msg_data.get("file_ids", []) or []
                        if not isinstance(raw_ids, list):
                            raw_ids = []

                        # Résoudre les file_ids en chemins et séparer image/docs
                        image_path, file_paths = server.consume_upload_ids(raw_ids)

                        if user_text or image_path or file_paths:
                            # Créer le message utilisateur (avec pièces jointes éventuelles)
                            user_msg = RelayMessage(
                                text=user_text,
                                is_user=True,
                                source="relay",
                                image_path=image_path,
                                file_paths=file_paths,
                            )

                            # Armer le bridge AVANT d'envoyer au GUI : la réponse
                            # sera associée à ce message_id et mise en cache si
                            # le WS d'origine meurt pendant la génération.
                            server.bridge.arm_response(user_msg.message_id)

                            # Notifier le GUI qu'un message arrive du mobile.
                            # Le GUI va traiter le message en streaming (comme un
                            # message local) et soumettre la réponse via le bridge.
                            server.bridge.send_to_gui(user_msg)

                            # Envoyer un accusé de réception
                            await _send_encrypted({
                                "type": "ack",
                                "message_id": user_msg.message_id,
                            })

                            # IMPORTANT : on DÉTACHE l'attente de la réponse dans
                            # une tâche. Si on awaitait wait_for_ai_response()
                            # directement ici, la boucle receive_text() serait
                            # bloquée pendant toute la génération et ne pourrait
                            # PAS lire un éventuel `stop_generation` envoyé par le
                            # mobile → le bouton STOP ne ferait rien. En détachant,
                            # la boucle reste libre de traiter l'interruption.
                            async def _deliver_mobile_response(mid=user_msg.message_id):
                                response_text, _ = await server.bridge.wait_for_ai_response(
                                    timeout=server.response_timeout
                                )
                                try:
                                    await _send_encrypted({
                                        "type": "response",
                                        "message": response_text,
                                        "message_id": mid,
                                        "timestamp": datetime.now().isoformat(),
                                        **server.bridge.response_extras(mid),
                                    })
                                except Exception as send_err:
                                    # WS d'origine mort : la réponse reste en cache
                                    # côté bridge, le mobile la récupérera via
                                    # /api/pending ou au prochain handshake "resume".
                                    logger.info(
                                        "WS d'origine indisponible (%s), réponse en cache id=%s",
                                        send_err, mid,
                                    )
                            chat_task = asyncio.create_task(_deliver_mobile_response())
                            agentic_tasks.append(chat_task)
                            chat_task.add_done_callback(
                                lambda t: agentic_tasks.remove(t) if t in agentic_tasks else None
                            )

                    elif msg_data.get("type") == "resume":
                        # Mobile reconnecté : il demande si une réponse est
                        # disponible pour son dernier message_id envoyé.
                        # Deux cas possibles :
                        #   - la réponse est déjà complète → type "response"
                        #   - la génération est encore en cours → type "chunk"
                        #     (état courant du stream) ; les chunks suivants
                        #     arriveront ensuite via le broadcast.
                        last_id = msg_data.get("last_message_id", "") or ""
                        pending = server.bridge.consume_pending_response(last_id)
                        if pending is not None:
                            await _send_encrypted({
                                "type": "response",
                                "message": pending,
                                "message_id": last_id,
                                "timestamp": datetime.now().isoformat(),
                                "resumed": True,
                                **server.bridge.response_extras(last_id),
                            })
                        else:
                            partial = server.bridge.get_active_stream(last_id)
                            if partial is not None:
                                await _send_encrypted({
                                    "type": "chunk",
                                    "message_id": last_id,
                                    "text": partial,
                                    "timestamp": datetime.now().isoformat(),
                                    "resumed": True,
                                })
                            else:
                                await _send_encrypted({
                                    "type": "resume_empty",
                                    "message_id": last_id,
                                })

                    elif msg_data.get("type") == "ping":
                        await _send_encrypted({"type": "pong"})

            except WebSocketDisconnect:
                logger.info("Client Relay déconnecté")
            except Exception as e:
                # Quand iOS/Safari ferme brutalement le WS (ex. onglet mis
                # en arrière-plan puis tué), les appels suivants sur le
                # websocket lèvent une RuntimeError « not connected »/« not
                # accepted » au lieu d'un WebSocketDisconnect propre.
                # Rétrograder en INFO pour éviter de polluer les logs.
                msg = str(e)
                if (
                    "not connected" in msg
                    or "close message has been sent" in msg
                    or "accept" in msg.lower()
                ):
                    logger.info("Client Relay déconnecté (brutal): %s", msg)
                else:
                    logger.error("Erreur WebSocket Relay: %s", e)
            finally:
                # Annuler les tâches agentiques encore en cours sur ce
                # WS (sinon elles continueraient à essayer d'écrire sur
                # un socket fermé et logueraient des erreurs bruyantes).
                for task in agentic_tasks:
                    if not task.done():
                        task.cancel()
                # Conversation Code : plus d'événements vers ce WS ; une
                # réponse dont l'extension exécutait les outils s'arrête.
                if code_unsubscribe is not None:
                    code_unsubscribe()
                if code_link is not None:
                    server.code_hub.disconnect_vscode(code_link)
                server._vscode_ws.discard(websocket)
                # Interrompre les exécutions d'agents en cours sur ce WS et
                # arrêter le drainer de sa file d'envoi.
                server.interrupt_agent_execs(active_agent_execs)
                if not outbox_task.done():
                    outbox_task.cancel()
                if websocket in server.ws_clients:
                    server.ws_clients.remove(websocket)
                server.bridge.connected_clients = len(server.ws_clients)

    # ------------------------------------------------------------------
    # Page « Agents » (mobile) — dispatch des messages WebSocket
    # ------------------------------------------------------------------

    def interrupt_agent_execs(self, exec_ids: set) -> None:
        """Interrompt les exécutions d'agents listées (no-op si service absent).

        Appelé à la fermeture d'un WebSocket pour stopper proprement les
        workflows/débats lancés sur cette connexion. N'instancie pas le
        service s'il n'a jamais été utilisé.
        """
        if self._agent_service is None:
            return
        for exec_id in list(exec_ids):
            self._agent_service.interrupt(exec_id)

    def _resolve_vscode_workspace(self, folder: str) -> Optional[str]:
        """Renvoie (en le créant au besoin) le workspace associé à un dossier VS Code.

        Mapping stable dossier -> workspace via la description du workspace (= chemin
        du dossier). Définit ce workspace comme courant afin que l'outil
        search_codebase et l'injection de contexte ciblent ce projet.
        """
        engine = self.ai_engine
        sm = getattr(engine, "session_manager", None) if engine else None
        if sm is None:
            return None
        from pathlib import Path as _Path
        folder_key = str(_Path(folder))
        try:
            for ws in sm.list_workspaces():
                if ws.get("description", "") == folder_key:
                    sm.set_current_workspace(ws["id"])
                    return ws["id"]
            ws_id = sm.create_workspace(_Path(folder).name or "Projet VS Code",
                                        description=folder_key)
            sm.set_current_workspace(ws_id)
            return ws_id
        except Exception as exc:
            logger.warning("Résolution workspace VS Code échouée: %s", exc)
            return None

    async def handle_codebase_message(
        self,
        msg_type: str,
        msg_data: Dict[str, Any],
        send_encrypted: Callable[[Dict[str, Any]], "asyncio.Future[None]"],
    ) -> None:
        """Gère l'attache/réindexation/détachement d'un dossier projet depuis VS Code.

        Le dossier (local, même machine que le Relay) est indexé par le
        FolderIndexer dans le pool de threads pour ne pas figer la boucle WS.
        Résultats renvoyés via des messages "codebase_result".
        """
        engine = self.ai_engine
        indexer = engine.get_folder_indexer() if (
            engine and hasattr(engine, "get_folder_indexer")) else None
        if indexer is None:
            await send_encrypted({"type": "codebase_result", "action": msg_type,
                                  "ok": False, "error": "Indexeur indisponible"})
            return

        folder = str(msg_data.get("folder", "")).strip()
        # Scope par RACINE du workspace VS Code : tous les fichiers/dossiers
        # attachés depuis un même projet VS Code partagent UN seul workspace hôte
        # (contexte codebase cohérent). Repli sur le chemin attaché si absent.
        ws_root = str(msg_data.get("workspace_root", "")).strip() or folder
        loop = asyncio.get_running_loop()

        if msg_type == "codebase_status":
            ws_id = self._resolve_vscode_workspace(ws_root) if ws_root else (
                getattr(engine, "session_manager", None)
                and engine.session_manager.get_current_workspace())
            status = await loop.run_in_executor(
                None, indexer.get_status, ws_id) if ws_id else {"folders": []}
            await send_encrypted({"type": "codebase_result", "action": "status",
                                  "ok": True, "workspace_id": ws_id, **status})
            return

        if not folder:
            await send_encrypted({"type": "codebase_result", "action": msg_type,
                                  "ok": False, "error": "Aucun chemin fourni"})
            return

        ws_id = self._resolve_vscode_workspace(ws_root)
        if not ws_id:
            await send_encrypted({"type": "codebase_result", "action": msg_type,
                                  "ok": False, "error": "Workspace indisponible"})
            return

        if msg_type == "codebase_detach":
            ok = await loop.run_in_executor(None, indexer.remove_folder, ws_id, folder)
            await send_encrypted({"type": "codebase_result", "action": "detach",
                                  "ok": bool(ok), "folder": folder})
            return

        # codebase_attach / codebase_reindex : indexation (fichier OU dossier,
        # potentiellement longue)
        force = (msg_type == "codebase_reindex")
        await send_encrypted({"type": "codebase_progress", "action": msg_type,
                              "folder": folder, "stage": "start"})

        def _do_index():
            return indexer.index_path(ws_id, folder, force=force)

        try:
            res = await loop.run_in_executor(None, _do_index)
        except Exception as exc:
            await send_encrypted({"type": "codebase_result", "action": msg_type,
                                  "ok": False, "folder": folder, "error": str(exc)})
            return
        ok = res.get("status") == "success"
        await send_encrypted({"type": "codebase_result", "action": msg_type,
                              "ok": ok, "workspace_id": ws_id, **res})

    async def handle_agent_message(
        self,
        msg_type: str,
        msg_data: Dict[str, Any],
        emit_async: Callable[[Dict[str, Any]], None],
        emit_threadsafe: Callable[[Dict[str, Any]], None],
        loop: "asyncio.AbstractEventLoop",
        tasks: List["asyncio.Task"],
        active_execs: set,
    ) -> None:
        """Traite un message de la page Agents.

        Les opérations rapides (lister, supprimer, stopper) répondent
        immédiatement. Les opérations bloquantes (création/édition d'agent
        via LLM, exécution de workflow/débat) sont lancées en tâche détachée
        s'exécutant dans le pool de threads, pour ne pas figer la boucle de
        réception WS (qui doit rester libre de recevoir un éventuel `agent_stop`).
        """
        service = self.agent_service

        def _track(task: "asyncio.Task") -> None:
            tasks.append(task)
            task.add_done_callback(
                lambda t: tasks.remove(t) if t in tasks else None
            )

        if msg_type == "agents_list":
            data = await loop.run_in_executor(None, service.list_agents)
            emit_async({"type": "agents_list_result", **data})
            return

        if msg_type == "agent_stop":
            exec_id = msg_data.get("exec_id", "")
            if isinstance(exec_id, str) and exec_id:
                service.interrupt(exec_id)
            return

        if msg_type == "agent_create":
            name = str(msg_data.get("name", ""))
            role = str(msg_data.get("role", ""))

            async def _create() -> None:
                res = await loop.run_in_executor(
                    None, service.create_agent, name, role
                )
                emit_async({"type": "agent_create_result", **res})
            _track(asyncio.create_task(_create()))
            return

        if msg_type == "agent_edit":
            key = str(msg_data.get("key", ""))
            name = str(msg_data.get("name", ""))
            role = str(msg_data.get("role", ""))

            async def _edit() -> None:
                res = await loop.run_in_executor(
                    None, service.edit_agent, key, name, role
                )
                emit_async({"type": "agent_edit_result", **res})
            _track(asyncio.create_task(_edit()))
            return

        if msg_type == "agent_delete":
            key = str(msg_data.get("key", ""))

            async def _delete() -> None:
                res = await loop.run_in_executor(None, service.delete_agent, key)
                emit_async({"type": "agent_delete_result", **res})
            _track(asyncio.create_task(_delete()))
            return

        if msg_type == "agent_execute":
            exec_id = str(msg_data.get("exec_id") or f"exec_{uuid.uuid4().hex}")
            task_text = str(msg_data.get("task", "")).strip()
            nodes = msg_data.get("nodes", []) or []
            connections = msg_data.get("connections", []) or []
            if not isinstance(nodes, list):
                nodes = []
            if not isinstance(connections, list):
                connections = []
            if not task_text:
                emit_async({"type": "agent_exec_error", "exec_id": exec_id,
                            "message": tr("relay.emptyTask")})
                return
            # Résoudre les pièces jointes (file_ids → chemins locaux). Même
            # mécanisme d'upload chiffré que le chat ; la lecture des fichiers
            # se fait dans le thread d'exécution (run_workflow).
            raw_ids = msg_data.get("file_ids", []) or []
            if not isinstance(raw_ids, list):
                raw_ids = []
            image_path, file_paths = (
                self.consume_upload_ids(raw_ids) if raw_ids else (None, [])
            )
            active_execs.add(exec_id)

            async def _run() -> None:
                try:
                    await loop.run_in_executor(
                        None, service.run_workflow,
                        exec_id, task_text, nodes, connections, emit_threadsafe,
                        image_path, file_paths,
                    )
                finally:
                    active_execs.discard(exec_id)
            _track(asyncio.create_task(_run()))
            return

        if msg_type == "agent_debate":
            exec_id = str(msg_data.get("exec_id") or f"deb_{uuid.uuid4().hex}")
            agent_a = str(msg_data.get("agent_a", ""))
            agent_b = str(msg_data.get("agent_b", ""))
            topic = str(msg_data.get("topic", ""))
            try:
                rounds = int(msg_data.get("rounds", 3))
            except (TypeError, ValueError):
                rounds = 3
            if not agent_a or not agent_b or agent_a == agent_b:
                emit_async({"type": "agent_exec_error", "exec_id": exec_id,
                            "message": tr("relay.differentAgents")})
                return
            active_execs.add(exec_id)

            async def _run_debate() -> None:
                try:
                    await loop.run_in_executor(
                        None, service.run_debate,
                        exec_id, agent_a, agent_b, topic, rounds, emit_threadsafe,
                    )
                finally:
                    active_execs.discard(exec_id)
            _track(asyncio.create_task(_run_debate()))
            return

    # ------------------------------------------------------------------
    # Cycle de vie du serveur
    # ------------------------------------------------------------------

    def broadcast_language(self, language: str) -> None:
        """Langue de My_AI changée sur le PC : les pages mobiles se rechargent dans la nouvelle."""
        if not self._loop or not self._ws_clients:
            return
        payload = json.dumps(self.encrypt_json({"type": "language", "language": language}),
                             separators=(",", ":"))

        async def _push():
            for ws in list(self._ws_clients):
                try:
                    await ws.send_text(payload)
                except Exception:  # pylint: disable=broad-except
                    pass  # WS mort : retiré par son propre gestionnaire

        try:
            asyncio.run_coroutine_threadsafe(_push(), self._loop)
        except Exception as e:  # pylint: disable=broad-except
            logger.debug("Langue non envoyée aux WS : %s", e)

    def _broadcast_chunk(self, message_id: str, text: str) -> None:
        """Callback déclenché par le bridge à chaque chunk de streaming.

        Broadcaste l'état courant de la génération aux WebSockets du chat
        (téléphones, jamais l'extension VS Code), pour que le mobile voie la
        réponse se construire en direct comme sur le GUI desktop. Le texte
        est cumulatif.
        """
        if not self._loop or not self._ws_clients:
            return
        payload = json.dumps(self.encrypt_json({
            "type": "chunk",
            "message_id": message_id,
            "text": text,
            "timestamp": datetime.now().isoformat(),
        }), separators=(",", ":"))

        async def _push():
            dead: List[WebSocket] = []
            for ws in self._chat_clients():
                try:
                    await ws.send_text(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                if ws in self._ws_clients:
                    self._ws_clients.remove(ws)
            if dead:
                self._bridge.connected_clients = len(self._ws_clients)

        try:
            asyncio.run_coroutine_threadsafe(_push(), self._loop)
        except Exception as e:
            logger.debug("Broadcast chunk WS impossible : %s", e)

    def _broadcast_confirm(self, kind: str, payload: Dict[str, Any],
                           message_id: Optional[str]) -> None:
        """Demande d'accord avant un outil MCP (ou sa fin) poussée aux téléphones du chat.

        « request » : carte avec Autoriser, Toujours autoriser, Refuser ;
        « closed » : répondue (ici ou dans la fenêtre), la carte se referme.
        """
        if not self._loop or not self._ws_clients:
            return
        message = {**payload, "type": "confirm_request" if kind == "request" else "confirm_closed",
                   "message_id": message_id or "", "timestamp": datetime.now().isoformat()}
        data = json.dumps(self.encrypt_json(message), separators=(",", ":"))

        async def _push():
            for ws in self._chat_clients():
                try:
                    await ws.send_text(data)
                except Exception:  # pylint: disable=broad-except
                    pass  # WS mort : retiré par son propre gestionnaire

        try:
            asyncio.run_coroutine_threadsafe(_push(), self._loop)
        except Exception as e:  # pylint: disable=broad-except
            logger.debug("Confirmation non envoyée aux WS : %s", e)

    def _broadcast_response(self, message_id: str, text: str) -> None:
        """Callback déclenché par le bridge à chaque réponse IA soumise.

        Broadcaste la réponse aux WebSockets du chat actuellement connectés
        (pas à l'extension VS Code, qui a sa conversation Code), ce qui
        permet à un mobile reconnecté pendant la génération de recevoir la
        réponse même si son WS d'origine est mort.
        """
        if not self._loop or not self._ws_clients:
            return
        payload = json.dumps(self.encrypt_json({
            "type": "response",
            "message": text,
            "message_id": message_id,
            "timestamp": datetime.now().isoformat(),
            "broadcast": True,
            **self._bridge.response_extras(message_id),
        }), separators=(",", ":"))

        async def _push():
            dead: List[WebSocket] = []
            for ws in self._chat_clients():
                try:
                    await ws.send_text(payload)
                except Exception:
                    # WS mort (iOS a fermé brutalement) : marquer pour
                    # retrait immédiat afin que le compteur de clients
                    # connectés redevienne cohérent sans attendre que le
                    # handler receive_text() échoue à son tour.
                    dead.append(ws)
            for ws in dead:
                if ws in self._ws_clients:
                    self._ws_clients.remove(ws)
            if dead:
                self._bridge.connected_clients = len(self._ws_clients)

        try:
            asyncio.run_coroutine_threadsafe(_push(), self._loop)
        except Exception as e:
            logger.debug("Broadcast WS impossible : %s", e)

    def _broadcast_image(self, message_id: str, image_path: str) -> None:
        """🎨 Callback bridge : pousse une image générée à tous les WS (chiffrée).

        L'image (PNG) est lue, encodée en base64 et placée dans un événement
        WS `ai_image`. Tout l'événement passe par encrypt_json() → AES-256-GCM,
        donc l'image transite chiffrée de bout en bout, exactement comme les
        pièces jointes uploadées depuis le mobile.
        """
        if not self._loop or not self._ws_clients:
            return
        try:
            with open(image_path, "rb") as f:
                raw = f.read()
        except Exception as e:
            logger.error("Lecture image à broadcaster impossible : %s", e)
            return

        b64 = base64.b64encode(raw).decode("ascii")
        filename = os.path.basename(image_path)
        ext = os.path.splitext(filename)[1].lower().lstrip(".") or "png"
        mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"

        payload = json.dumps(self.encrypt_json({
            "type": "ai_image",
            "message_id": message_id,
            "filename": filename,
            "mime": mime,
            "data": b64,
            "timestamp": datetime.now().isoformat(),
        }), separators=(",", ":"))

        async def _push():
            dead: List[WebSocket] = []
            for ws in self._chat_clients():
                try:
                    await ws.send_text(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                if ws in self._ws_clients:
                    self._ws_clients.remove(ws)
            if dead:
                self._bridge.connected_clients = len(self._ws_clients)

        try:
            asyncio.run_coroutine_threadsafe(_push(), self._loop)
            logger.info("Image IA broadcastée aux WS (E2EE) : %s (%d octets)", filename, len(raw))
        except Exception as e:
            logger.debug("Broadcast image WS impossible : %s", e)

    def _broadcast_document(self, message_id: str, file_path: str) -> None:
        """📄 Callback bridge : pousse un document généré à tous les WS (chiffré).

        L'événement transporte deux choses : l'aperçu HTML rendu côté hôte par
        ``interfaces/document_preview`` (l'iframe mobile est en ``srcdoc``, elle
        ne peut pas ouvrir un docx) et le fichier réel en base64 pour le
        téléchargement. Tout passe par encrypt_json() → AES-256-GCM, donc le
        document ne transite jamais en clair par le tunnel public.
        """
        if not self._loop or not self._ws_clients:
            return

        from interfaces.document_preview import build_document_preview, document_summary

        try:
            with open(file_path, "rb") as f:
                raw = f.read()
            preview_html = build_document_preview(file_path)
            summary = document_summary(file_path)
        except Exception as e:
            logger.error("Préparation du document à broadcaster impossible : %s", e)
            return

        payload = json.dumps(self.encrypt_json({
            "type": "ai_document",
            "message_id": message_id,
            "path": file_path,
            "filename": summary["name"],
            "title": summary["title"],
            "label": summary["label"],
            "format": summary["format"],
            "html": preview_html,
            "data": base64.b64encode(raw).decode("ascii"),
            "timestamp": datetime.now().isoformat(),
        }), separators=(",", ":"))

        async def _push():
            dead: List[WebSocket] = []
            for ws in self._chat_clients():
                try:
                    await ws.send_text(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                if ws in self._ws_clients:
                    self._ws_clients.remove(ws)
            if dead:
                self._bridge.connected_clients = len(self._ws_clients)

        try:
            asyncio.run_coroutine_threadsafe(_push(), self._loop)
            logger.info(
                "Document IA broadcasté aux WS (E2EE) : %s (%d octets)",
                summary["name"], len(raw),
            )
        except Exception as e:
            logger.debug("Broadcast document WS impossible : %s", e)

    # ------------------------------------------------------------------
    # Scheduler proactif (tâches planifiées)
    # ------------------------------------------------------------------

    def _init_scheduler(self) -> None:
        """Démarre le scheduler en partageant l'exécuteur d'agents du Relay.

        Le scheduler tourne même en Relay standalone (sans GUI). Partager
        ``agent_service`` garantit qu'une exécution planifiée et une exécution
        mobile ne se chevauchent pas (même gate ``_busy``). Voir core/scheduler.py.
        """
        try:
            sched_cfg = get_config().get_section("scheduler") or {}
        except Exception:
            sched_cfg = {}
        if not sched_cfg.get("enabled", True):
            return
        try:
            from core.scheduler import get_scheduler
            scheduler = get_scheduler()
            scheduler.set_executor(self.agent_service)
            if sched_cfg.get("notify_mobile", True):
                scheduler.add_listener(self._broadcast_scheduled_result)
            scheduler.start()
            logger.info("Scheduler proactif démarré (exécuteur partagé avec le Relay).")
        except Exception as exc:
            logger.warning("Scheduler non démarré : %s", exc)

    def _broadcast_scheduled_result(self, result: Dict[str, Any]) -> None:
        """Diffuse la fin d'une tâche planifiée aux WebSockets connectés.

        Appelé depuis un thread worker du scheduler ; planifie l'envoi chiffré
        sur la boucle asyncio (modèle de `_broadcast_chunk`). Le chemin du
        fichier de résultat (local au PC) n'est pas transmis au mobile.
        """
        if not self._loop or not self._ws_clients:
            return
        payload = json.dumps(self.encrypt_json({
            "type": "scheduled_task_result",
            "task_id": result.get("task_id"),
            "name": result.get("name"),
            "status": result.get("status"),
            "status_text": result.get("status_text"),
            "summary": result.get("summary"),
            "finished_at": result.get("finished_at"),
        }), separators=(",", ":"))

        async def _push():
            dead: List[WebSocket] = []
            for ws in self._chat_clients():
                try:
                    await ws.send_text(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                if ws in self._ws_clients:
                    self._ws_clients.remove(ws)

        try:
            asyncio.run_coroutine_threadsafe(_push(), self._loop)
        except Exception as e:
            logger.debug("Broadcast scheduled_task_result impossible : %s", e)

    def start(self, start_tunnel: bool = True) -> None:
        """Démarre le serveur Relay et optionnellement le tunnel."""
        if not _FASTAPI_AVAILABLE:
            raise RuntimeError("FastAPI/uvicorn non installé.")

        if self._running:
            logger.warning("Relay déjà en cours d'exécution.")
            return

        self._bridge.active = True
        # Enregistrer les callbacks de broadcast (une seule fois par start).
        self._bridge.remove_response_callback(self._broadcast_response)
        self._bridge.on_response(self._broadcast_response)
        self._bridge.remove_chunk_callback(self._broadcast_chunk)
        self._bridge.on_chunk(self._broadcast_chunk)
        self._bridge.remove_image_callback(self._broadcast_image)
        self._bridge.on_image(self._broadcast_image)
        self._bridge.remove_document_callback(self._broadcast_document)
        self._bridge.on_document(self._broadcast_document)
        self._bridge.remove_confirm_callback(self._broadcast_confirm)
        self._bridge.on_confirm(self._broadcast_confirm)
        # Conversation Code : le modèle du moteur de ce Relay
        self._code_hub.set_llm_resolver(lambda: _resolve_ollama_for_agentic(self))

        # Démarrer le serveur uvicorn
        config = uvicorn.Config(
            app=self._app,
            host=self._host,
            port=self._port,
            log_level="warning",
            access_log=False,
        )
        self._uvicorn_server = uvicorn.Server(config)

        self._server_thread = threading.Thread(
            target=self._run_server,
            name="relay-server",
            daemon=True,
        )
        self._server_thread.start()
        self._running = True
        self._start_time = time.time()

        # Scheduler proactif : exécute les tâches planifiées (partage l'exécuteur
        # d'agents du Relay et diffuse leur fin aux mobiles connectés).
        self._init_scheduler()

        logger.info("Relay démarré sur http://%s:%s", self._host, self._port)

        # Démarrer le tunnel cloudflared
        if start_tunnel:
            self._start_tunnel()

    def stop(self) -> None:
        """Arrête le serveur Relay et le tunnel."""
        if not self._running:
            return

        logger.info("Arrêt du Relay...")
        self._bridge.active = False
        # Conversation Code : plus d'extension ni de modèle (réponse en cours arrêtée)
        self._code_hub.relay_stopped()

        # Arrêter le tunnel
        self._stop_tunnel()

        # Arrêter uvicorn
        if self._uvicorn_server:
            self._uvicorn_server.should_exit = True

        if self._server_thread and self._server_thread.is_alive():
            self._server_thread.join(timeout=5.0)

        # Fermer les WebSocket clients
        self._ws_clients.clear()

        self._running = False
        self._start_time = None
        logger.info("Relay arrêté.")

    def is_running(self) -> bool:
        """Indique si le serveur Relay est actuellement en cours d'exécution."""
        if not self._running:
            return False
        if self._server_thread and not self._server_thread.is_alive():
            self._running = False
            return False
        return True

    def _run_server(self) -> None:
        try:
            # Créer explicitement la boucle pour pouvoir la capturer avant
            # que uvicorn ne la bloque. Équivalent à asyncio.run() mais
            # nous laisse accéder à la référence (utilisée pour broadcaster
            # des messages WS depuis le thread GUI).
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop
            try:
                loop.run_until_complete(self._uvicorn_server.serve())
            finally:
                self._loop = None
                loop.close()
        except Exception as e:
            logger.error("Erreur fatale Relay: %s", e)
            self._running = False

    # ------------------------------------------------------------------
    # Tunnels publics (multi-provider, en parallèle)
    # ------------------------------------------------------------------

    def _start_tunnel(self) -> None:
        """Démarre tous les providers de tunnel configurés en parallèle.

        Chaque provider tourne dans son propre sous-processus et publie
        son URL via _set_tunnel_url(). Les providers indisponibles sont
        ignorés silencieusement (log warning) — au moins un autre devrait
        fonctionner.
        """
        starters = {
            "cloudflared": self._start_cloudflared,
            "serveo": self._start_serveo,
            "localhost.run": self._start_localhost_run,
        }
        for name in self._tunnel_provider_names:
            starter = starters.get(name)
            if not starter:
                logger.warning("Provider de tunnel inconnu : %s", name)
                continue
            try:
                starter()
            except Exception as e:
                logger.error("Démarrage tunnel %s impossible : %s", name, e)
        self._start_tunnel_watch()

    def _set_tunnel_url(self, provider: str, url: str) -> None:
        """Enregistre l'URL publique d'un provider, vérifiée aussitôt (_watch_tunnels)."""
        now = time.monotonic()
        with self._tunnel_urls_lock:
            self._tunnel_urls[provider] = url
            self._tunnel_health[provider] = {
                "state": "checking", "since": now, "next": now, "fails": 0, "probing": False,
            }
            if self._tunnel_first_seen is None:
                self._tunnel_first_seen = now
        logger.info("Tunnel %s annoncé : %s (vérification…)", provider, url)

    # ------------------------------------------------------------------
    # Vérification des tunnels depuis ce PC
    #
    # La page de routage teste chaque tunnel du QR code (GET /api/health,
    # 5 s au plus) et part vers le premier qui répond. Le PC fait le même
    # test : un tunnel n'entre dans le QR code qu'une fois joignable, pour
    # qu'un QR code affiché mène toujours quelque part. Le nom d'un tunnel
    # cloudflared ne passe jamais par le DNS du PC (_probe_announced_tunnel) :
    # demandé trop tôt, il resterait « inexistant » une minute dans les caches
    # DNS de la box et de Windows.
    # ------------------------------------------------------------------

    def _start_tunnel_watch(self) -> None:
        """Lance la vérification des tunnels (arrêtée par _stop_tunnel)."""
        stop = threading.Event()
        self._tunnel_watch_stop = stop
        threading.Thread(
            target=self._watch_tunnels,
            args=(stop,),
            name="tunnel-watch",
            daemon=True,
        ).start()

    def _watch_tunnels(self, stop: threading.Event) -> None:
        """Une passe par seconde : chaque tunnel dû est vérifié dans son fil.

        Un fil par vérification : un tunnel muet (5 s d'attente) ne retarde
        pas les autres.
        """
        while not stop.wait(1.0):
            for provider, url in self._due_tunnel_checks(time.monotonic()):
                threading.Thread(
                    target=self._check_tunnel,
                    args=(provider, url),
                    name=f"tunnel-check-{provider}",
                    daemon=True,
                ).start()

    def _due_tunnel_checks(self, now: float) -> List[Tuple[str, str]]:
        """Tunnels à vérifier maintenant (fournisseur, adresse), marqués en cours.

        Un tunnel dont le processus s'est arrêté passe « dead » sans test :
        son adresse ne mène plus nulle part.
        """
        due = []
        ended = []
        with self._tunnel_urls_lock:
            for provider, url in self._tunnel_urls.items():
                health = self._tunnel_health.get(provider)
                if not url or health is None or health["probing"] or now < health["next"]:
                    continue
                proc = self._tunnel_processes.get(provider)
                if proc is not None and proc.poll() is not None:
                    if health["state"] != "dead":
                        ended.append(provider)
                    health.update(state="dead", next=float("inf"))
                    continue
                health["probing"] = True
                due.append((provider, url))
        for provider in ended:
            logger.warning("Tunnel %s arrêté : écarté du QR code", provider)
        return due

    def _check_tunnel(self, provider: str, url: str) -> None:
        """Vérifie un tunnel (fil dédié) et note le résultat.

        Tant que son nom n'existe pas (_probe_announced_tunnel), pas de test :
        la vérification échoue, nouvel essai 3 s plus tard.
        """
        try:
            ok = self._probe_announced_tunnel(provider, url)
        except Exception:  # pylint: disable=broad-except
            ok = False
        self._record_tunnel_check(provider, url, ok, time.monotonic())

    def _probe_announced_tunnel(self, provider: str, url: str) -> bool:
        """Le test d'un tunnel, sans jamais demander trop tôt son nom au DNS du PC.

        Domaine à joker (absent de _DNS_AUTHORITIES) : test par le DNS du PC.
        Sinon, l'adresse vient des serveurs faisant autorité et le test y va
        directement ; tant que le nom n'existe pas, pas de test. S'ils ne
        répondent pas, test par le DNS du PC passé _TUNNEL_DNS_FALLBACK après
        l'annonce.
        """
        host = urlsplit(url).hostname or ""
        if host.partition(".")[2] not in _DNS_AUTHORITIES:
            return self._tunnel_probe(url)
        addresses = self._tunnel_dns(host)
        if addresses:
            return self._tunnel_probe_at(url, addresses[0])
        if addresses is None:
            with self._tunnel_urls_lock:
                health = self._tunnel_health.get(provider)
                since = health["since"] if health is not None else None
            if since is not None and time.monotonic() - since >= _TUNNEL_DNS_FALLBACK:
                return self._tunnel_probe(url)
        return False

    def _record_tunnel_check(self, provider: str, url: str, ok: bool, now: float) -> None:
        """Résultat d'une vérification : état du tunnel et prochaine vérification.

        Un tunnel neuf reste « à vérifier » jusqu'à sa première réponse, ou
        _TUNNEL_VERIFY_GRACE sans réponse (muet). Un tunnel joignable ne sort
        du QR code qu'après deux échecs de suite (une coupure passagère ne
        change pas le code affiché).
        """
        with self._tunnel_urls_lock:
            health = self._tunnel_health.get(provider)
            if health is None or self._tunnel_urls.get(provider) != url:
                return  # tunnels arrêtés, ou adresse remplacée, pendant le test
            health["probing"] = False
            previous = health["state"]
            if ok:
                health.update(state="ok", fails=0, next=now + _TUNNEL_RECHECK)
                self._tunnel_ever_ok = True
            else:
                health["fails"] += 1
                age = now - health["since"]
                if previous == "ok":
                    if health["fails"] >= 2:
                        health["state"] = "dead"
                elif age >= _TUNNEL_VERIFY_GRACE:
                    health["state"] = "dead"
                retry = previous == "ok" or age < _TUNNEL_FAST_WINDOW
                health["next"] = now + (_TUNNEL_RETRY if retry else _TUNNEL_RECHECK)
            state = health["state"]
        if state == previous:
            return
        if state == "ok":
            logger.info("Tunnel %s joignable : %s", provider, url)
        elif state == "dead":
            logger.warning("Tunnel %s injoignable depuis ce PC : écarté du QR code (%s)",
                           provider, url)

    @staticmethod
    def _probe_tunnel_url(url: str) -> bool:
        """Même test que la page de routage : GET /api/health, réponse « ok »."""
        try:
            response = requests.get(
                f"{url}/api/health",
                timeout=_TUNNEL_PROBE_TIMEOUT,
                headers={"Cache-Control": "no-store"},
            )
            if response.status_code != 200:
                return False
            data = response.json()
        except (requests.RequestException, ValueError):
            return False
        return isinstance(data, dict) and data.get("status") == "ok"

    @staticmethod
    def _probe_tunnel_at(url: str, address: str) -> bool:
        """Le test de la page de routage, envoyé à `address` sans passer par le DNS du PC."""
        parts = urlsplit(url)
        connection = _AddressedHTTPSConnection(
            parts.hostname or "",
            (address, parts.port or 443),
            _TUNNEL_PROBE_TIMEOUT,
            # Autorités de certification de requests, comme _probe_tunnel_url
            ssl.create_default_context(cafile=requests.certs.where()),
        )
        try:
            connection.request(
                "GET",
                f"{parts.path}/api/health",
                headers={"Cache-Control": "no-store", "User-Agent": "My_AI-Relay"},
            )
            response = connection.getresponse()
            if response.status != 200:
                return False
            data = json.loads(response.read())
        except (OSError, http.client.HTTPException, ValueError):
            return False
        finally:
            connection.close()
        return isinstance(data, dict) and data.get("status") == "ok"

    @staticmethod
    def _dns_addresses(host: str) -> Optional[List[str]]:
        """Adresses IPv4 du nom, selon les serveurs faisant autorité de sa zone.

        [] : le nom n'existe pas (encore) ; None : on ne sait pas (serveurs
        introuvables, muets, ou réponse sans adresse). Rien n'est gardé en
        cache, ni sur ce PC ni dans la box.
        """
        servers = []
        for name in _DNS_AUTHORITIES.get(host.partition(".")[2], ()):
            try:
                servers.append(
                    socket.getaddrinfo(name, 53, socket.AF_INET, socket.SOCK_DGRAM)[0][4]
                )
            except (OSError, IndexError):
                continue
        return RelayServer._ask_dns_authority(host, servers)

    @staticmethod
    def _ask_dns_authority(
        host: str,
        servers: List[Tuple[str, int]],
        timeout: float = _DNS_QUERY_TIMEOUT,
    ) -> Optional[List[str]]:
        """Question DNS directe, sans récursion (enregistrement A), serveur après serveur.

        Le premier serveur qui répond nettement tranche : les adresses du nom,
        ou [] s'il n'existe pas (NXDOMAIN dit par un serveur faisant autorité).
        Muet, refus, ou réponse sans adresse : serveur suivant, puis None.
        """
        try:
            labels = host.encode("ascii").split(b".")
        except UnicodeEncodeError:
            return None
        question = b"".join(bytes([len(label)]) + label for label in labels) + b"\0"
        question += struct.pack(">2H", 1, 1)  # type A, classe IN
        for server in servers:
            query_id = secrets.randbits(16)
            # En-tête : identifiant, aucun drapeau (pas de récursion), une question
            query = struct.pack(">6H", query_id, 0, 1, 0, 0, 0) + question
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.settimeout(timeout)
                    sock.connect(server)
                    sock.send(query)
                    reply = sock.recv(512)
                reply_id, flags = struct.unpack_from(">2H", reply)
                if reply_id != query_id or not flags & 0x8000:
                    continue
                rcode = flags & 0x000F
                if rcode == 3 and flags & 0x0400:  # NXDOMAIN, réponse faisant autorité
                    return []
                addresses = RelayServer._dns_reply_addresses(reply) if rcode == 0 else []
            except (OSError, struct.error, IndexError):
                continue  # muet, ou réponse illisible
            if addresses:
                return addresses
        return None

    @staticmethod
    def _dns_reply_addresses(reply: bytes) -> List[str]:
        """Adresses IPv4 (enregistrements A) de la section réponse d'un message DNS."""
        questions, answers = struct.unpack_from(">2H", reply, 4)
        offset = 12
        for _ in range(questions):
            offset = RelayServer._dns_skip_name(reply, offset) + 4  # type et classe
        addresses = []
        for _ in range(answers):
            offset = RelayServer._dns_skip_name(reply, offset)
            rtype, _, _, length = struct.unpack_from(">2HIH", reply, offset)
            offset += 10
            if rtype == 1 and length == 4:
                addresses.append(socket.inet_ntoa(reply[offset:offset + 4]))
            offset += length
        return addresses

    @staticmethod
    def _dns_skip_name(packet: bytes, offset: int) -> int:
        """Position qui suit un nom DNS : étiquettes jusqu'à la vide, ou renvoi compressé."""
        while True:
            length = packet[offset]
            if length >= 0xC0:
                return offset + 2
            offset += 1 + length
            if length == 0:
                return offset

    def _spawn_tunnel(
        self,
        provider: str,
        cmd: List[str],
        url_pattern: str,
        line_must_contain: Optional[str] = None,
        env: Optional[Dict[str, str]] = None,
    ) -> None:
        """Lance un sous-processus de tunnel et parse son URL en arrière-plan.

        Le sous-processus est arrêté automatiquement par _stop_tunnel().
        L'URL est extraite via la regex `url_pattern`. Si `line_must_contain`
        est fourni, seules les lignes contenant cette sous-chaîne (case-
        insensitive) sont scannées — utile pour ignorer les bannières SSH
        (serveo affiche `console.serveo.net` dans son MOTD avant d'annoncer
        la vraie URL avec `Forwarding HTTP traffic from ...`).

        La première URL valide trouvée verrouille le provider : les
        occurrences suivantes (autres bannières, reconnects) sont ignorées.
        """
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,  # ne pas hériter du stdin de la console
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env=env,
                creationflags=(
                    subprocess.CREATE_NO_WINDOW
                    if sys.platform == "win32"
                    else 0
                ),
            )
        except Exception as e:
            logger.error("Spawn tunnel %s échoué : %s", provider, e)
            return

        self._tunnel_processes[provider] = proc

        def _reader():
            compiled = re.compile(url_pattern)
            keyword = line_must_contain.lower() if line_must_contain else None
            try:
                if proc.stdout is None:
                    return
                for line in proc.stdout:
                    # Ignorer si on a déjà capté l'URL pour ce provider
                    with self._tunnel_urls_lock:
                        if self._tunnel_urls.get(provider):
                            continue
                    if keyword and keyword not in line.lower():
                        continue
                    match = compiled.search(line)
                    if match:
                        self._set_tunnel_url(provider, match.group(0))
            except Exception as e:
                logger.debug("Lecture sortie tunnel %s : %s", provider, e)

        threading.Thread(
            target=_reader,
            name=f"tunnel-reader-{provider}",
            daemon=True,
        ).start()

    def _start_cloudflared(self) -> None:
        """Démarre un tunnel cloudflared (trycloudflare.com)."""
        cf_path = shutil.which("cloudflared")
        if not cf_path:
            # Nom dépendant de la plateforme : hors Windows le binaire n'a pas
            # d'extension, et le chercher en « .exe » relançait un
            # téléchargement à chaque démarrage.
            local_name, _url, _is_archive = self._cloudflared_asset()
            tools_path = Path(__file__).parent.parent / "tools" / local_name
            if tools_path.exists():
                cf_path = str(tools_path)
        if not cf_path:
            cf_path = self._download_cloudflared()
        if not cf_path:
            logger.warning(
                "cloudflared introuvable. Tunnel cloudflared désactivé."
            )
            return

        # --protocol auto : QUIC, puis HTTP/2 (TCP) si l'UDP sortant est bloqué.
        # Sans protocole demandé, cloudflared imposait QUIC aux tunnels rapides
        # jusqu'à sa version 2026.11.0, sans repli : sur un tel réseau, le
        # tunnel ne s'établissait jamais. La 2026.11.1 lève cette contrainte ;
        # la demander ici vaut aussi pour un binaire plus ancien (PATH ou
        # tools/, jamais remplacé d'office).
        self._spawn_tunnel(
            provider="cloudflared",
            cmd=[cf_path, "tunnel", "--protocol", "auto",
                 "--url", f"http://{self._tunnel_target}"],
            url_pattern=r"https://[a-z0-9-]+\.trycloudflare\.com",
        )
        logger.info("Tunnel cloudflared en cours de démarrage...")

    @staticmethod
    def _ssh_known_hosts(provider: str) -> str:
        """known_hosts jetable d'un tunnel ssh (aucune clé gardée d'un démarrage à l'autre).

        Sous Windows, OpenSSH prend « nul » (os.devnull) pour un vrai fichier
        et l'écrit dans le dossier courant : un fichier « nul » à la racine du
        dépôt, que l'Explorateur ne sait pas supprimer. Il est remplacé par un
        fichier du dossier temporaire, vidé à chaque démarrage. Ailleurs,
        /dev/null.
        """
        if sys.platform != "win32":
            return os.devnull
        path = Path(tempfile.gettempdir()) / f"my_ai_relay_{provider}_known_hosts"
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return str(path)

    def _start_serveo(self) -> None:
        """Démarre un tunnel serveo.net via SSH (port forwarding distant).

        Nécessite uniquement le client SSH (intégré sur Win10+/macOS/Linux).
        Le tunnel reste anonyme — pas de compte requis.
        """
        ssh = shutil.which("ssh")
        if not ssh:
            logger.warning("ssh introuvable. Tunnel serveo désactivé.")
            return

        # -o options pour : pas de prompt host key, garder la connexion vive,
        # pas de tty (on ne lit que la bannière). Serveo annonce l'URL HTTPS
        # juste après l'auth.
        cmd = [
            ssh,
            "-o", "StrictHostKeyChecking=no",
            "-o", f"UserKnownHostsFile={self._ssh_known_hosts('serveo')}",
            "-o", "ServerAliveInterval=30",
            "-o", "ExitOnForwardFailure=yes",
            "-T",  # pas de tty
            "-R", f"80:{self._tunnel_target}",
            "serveo.net",
        ]
        self._spawn_tunnel(
            provider="serveo",
            cmd=cmd,
            # serveo donne maintenant des noms en *.serveousercontent.com, IP
            # publique du PC comprise (vu le 2026-10-19) ; l'ancien domaine
            # reste accepté
            url_pattern=r"https://[a-z0-9-]+\.(?:serveousercontent\.com|serveo\.net)",
            # Évite de capturer "console.serveo.net" présent dans la
            # bannière MOTD : on attend la ligne "Forwarding HTTP traffic
            # from https://...serveousercontent.com" qui annonce la vraie URL.
            line_must_contain="forwarding",
        )
        logger.info("Tunnel serveo en cours de démarrage...")

    def _start_localhost_run(self) -> None:
        """Démarre un tunnel localhost.run via SSH (anonyme, *.lhr.life)."""
        ssh = shutil.which("ssh")
        if not ssh:
            logger.warning("ssh introuvable. Tunnel localhost.run désactivé.")
            return

        cmd = [
            ssh,
            "-o", "StrictHostKeyChecking=no",
            "-o", f"UserKnownHostsFile={self._ssh_known_hosts('localhost.run')}",
            "-o", "ServerAliveInterval=30",
            "-o", "ExitOnForwardFailure=yes",
            "-T",
            "-R", f"80:{self._tunnel_target}",
            "nokey@localhost.run",
        ]
        self._spawn_tunnel(
            provider="localhost.run",
            cmd=cmd,
            # localhost.run attribue *.lhr.life pour les tunnels anonymes.
            # On exclut volontairement "*.localhost.run" pour éviter de
            # capter "admin.localhost.run" présent dans la bannière MOTD.
            url_pattern=r"https://[a-z0-9-]+\.lhr\.life",
            # La vraie ligne contient "tunneled with tls termination".
            line_must_contain="tunneled",
        )
        logger.info("Tunnel localhost.run en cours de démarrage...")

    def _stop_tunnel(self) -> None:
        """Arrête tous les tunnels actifs (terminate de tous, puis wait borné).

        On signale d'abord TOUS les sous-processus (terminate), puis on attend
        brièvement chacun : l'arrêt total reste borné (~quelques secondes) même
        avec plusieurs providers, pour ne pas ralentir la fermeture du GUI.
        """
        if self._tunnel_watch_stop is not None:
            self._tunnel_watch_stop.set()
            self._tunnel_watch_stop = None
        procs = list(self._tunnel_processes.values())
        for proc in procs:
            try:
                proc.terminate()
            except Exception:
                pass
        for proc in procs:
            try:
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self._tunnel_processes.clear()
        with self._tunnel_urls_lock:
            self._tunnel_urls.clear()
            self._tunnel_health.clear()
            self._tunnel_first_seen = None
            self._tunnel_ever_ok = False

    # ------------------------------------------------------------------
    # Téléchargement automatique de cloudflared
    # ------------------------------------------------------------------

    @staticmethod
    def _cloudflared_asset() -> tuple:
        """Retourne (nom_local, url, est_archive_tgz) pour la plateforme courante.

        Cloudflare publie le binaire macOS uniquement sous forme d'archive .tgz ;
        les autres plateformes servent l'exécutable brut.
        """
        machine = platform.machine().lower()
        arch = "arm64" if machine in ("arm64", "aarch64") else "amd64"
        base = (
            "https://github.com/cloudflare/cloudflared/releases/latest/download/"
        )

        if sys.platform == "win32":
            return "cloudflared.exe", f"{base}cloudflared-windows-{arch}.exe", False
        if sys.platform == "darwin":
            return "cloudflared", f"{base}cloudflared-darwin-{arch}.tgz", True
        return "cloudflared", f"{base}cloudflared-linux-{arch}", False

    @staticmethod
    def _extract_cloudflared_tgz(archive: Path, dest: Path) -> bool:
        """Extrait le binaire « cloudflared » d'une archive .tgz vers ``dest``.

        Extraction ciblée par ``extractfile`` plutôt que ``extractall`` : le
        chemin de destination est imposé ici, donc aucun membre de l'archive ne
        peut écrire ailleurs (tar-slip).
        """
        try:
            with tarfile.open(archive, "r:gz") as tar:
                member = next(
                    (
                        m for m in tar.getmembers()
                        if m.isfile() and Path(m.name).name == "cloudflared"
                    ),
                    None,
                )
                if member is None:
                    logger.error("Archive cloudflared sans binaire « cloudflared »")
                    return False
                src = tar.extractfile(member)
                if src is None:
                    return False
                with src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
            return True
        except (OSError, tarfile.TarError) as e:
            logger.error("Extraction de l'archive cloudflared échouée: %s", e)
            return False

    def _download_cloudflared(self) -> Optional[str]:
        """
        Télécharge cloudflared automatiquement dans tools/.

        Returns:
            Chemin vers l'exécutable ou None en cas d'échec.
        """
        tools_dir = Path(__file__).parent.parent / "tools"
        tools_dir.mkdir(exist_ok=True)

        filename, url, is_archive = self._cloudflared_asset()
        dest = tools_dir / filename
        archive: Optional[Path] = None

        try:
            logger.info("Téléchargement de cloudflared depuis GitHub...")
            print("📥 Téléchargement de cloudflared (première utilisation)...")

            resp = requests.get(url, stream=True, timeout=60)
            resp.raise_for_status()

            # Une archive est écrite à part : seul le binaire extrait doit
            # porter le nom final, sinon on rend exécutable un .tgz.
            target = tools_dir / "cloudflared.tgz" if is_archive else dest
            if is_archive:
                archive = target

            with open(target, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)

            if is_archive and not self._extract_cloudflared_tgz(target, dest):
                print("⚠️ Impossible d'extraire l'archive cloudflared")
                return None

            # Rendre exécutable sur Unix
            if sys.platform != "win32":
                os.chmod(dest, 0o755)

            logger.info("cloudflared téléchargé avec succès dans %s", dest)
            print(f"✅ cloudflared installé dans {dest}")
            return str(dest)

        except Exception as e:
            logger.error("Échec du téléchargement de cloudflared: %s", e)
            print(f"⚠️ Impossible de télécharger cloudflared: {e}")
            # Nettoyer le fichier partiel
            if dest.exists():
                dest.unlink()
            return None

        finally:
            if archive is not None and archive.exists():
                try:
                    archive.unlink()
                except OSError:
                    pass

    # ------------------------------------------------------------------
    # QR Code
    # ------------------------------------------------------------------

    def generate_qr_code(self) -> Optional[str]:
        """
        Génère un QR code SVG de l'URL Relay (avec token).

        Returns:
            Chaîne SVG du QR code ou None si non disponible.
        """
        url = self.relay_url
        if not url or not _QR_AVAILABLE:
            return None

        try:
            qr = qrcode.QRCode(version=1, box_size=10, border=2)
            qr.add_data(url)
            qr.make(fit=True)
            img = qr.make_image(
                image_factory=qrcode.image.svg.SvgPathImage,
                fill_color="#ff6b47",
                back_color="#0f0f0f",
            )
            return img.to_string(encoding="unicode")
        except Exception as e:
            logger.error("Erreur génération QR: %s", e)
            return None


# ===========================================================================
# Mode agentique (VS Code) — helpers
# ===========================================================================
#
# La conversation Code (relay/code_hub.py) appelle le modèle du moteur de ce
# Relay : la boucle "LLM ↔ outils" tourne à 100% côté Relay et délègue
# l'exécution des outils à l'extension VS Code. Absent du chemin mobile/GUI.
# ---------------------------------------------------------------------------


def _resolve_ollama_for_agentic(server: "RelayServer") -> Optional[Dict[str, Any]]:
    """Extrait l'URL Ollama, le modèle et la fenêtre de contexte de l'AIEngine du server.

    Retourne ``{"chat_url": str, "model": str, "num_ctx": int, "describe_image":
    callable | None, "memory": CodeMemory | None, "prompts": PromptLibrary | None,
    "expand_prompt": callable | None}`` (images jointes décrites par le modèle
    vision ; mémoire de My_AI, core/code_memory.py ; « /commande » de la
    bibliothèque de prompts et des serveurs MCP, déroulées comme dans le chat) ou
    ``None`` si rien d'utilisable n'est dispo (ex: moteur pas encore initialisé).
    """
    engine = server.ai_engine
    if engine is None:
        return None
    try:
        local_ai = getattr(engine, "local_ai", None)
        if local_ai is None:
            return None
        local_llm = getattr(local_ai, "local_llm", None)
        if local_llm is None:
            return None
        chat_url = getattr(local_llm, "chat_url", None)
        if not chat_url:
            ollama_url = getattr(local_llm, "ollama_url", "")
            if ollama_url:
                chat_url = str(ollama_url).replace("/api/generate", "/api/chat")
        model = getattr(local_llm, "model", None)
        if not chat_url or not model:
            return None
        # Même fenêtre de contexte que le reste de l'appli : une autre ferait
        # recharger le modèle par Ollama à chaque passage d'un mode à l'autre
        num_ctx = int(getattr(local_llm, "gen_num_ctx", 32768))
        return {"chat_url": str(chat_url), "model": str(model), "num_ctx": num_ctx,
                "describe_image": getattr(local_llm, "describe_image", None),
                "memory": code_memory_for(engine),
                "prompts": getattr(engine, "prompt_library", None),
                "expand_prompt": getattr(getattr(engine, "mcp_manager", None),
                                         "expand_prompt", None)}
    except Exception as exc:
        logger.warning("Impossible de résoudre la config Ollama agentique : %s", exc)
        return None


# ===========================================================================
# Fonctions utilitaires
# ===========================================================================


def page_catalog(language: str) -> Dict[str, Any]:
    """Textes de la page mobile dans une langue, complétés par l'anglais puis le français."""
    merged: Dict[str, Any] = {}
    for code in (i18n.SOURCE_LANGUAGE, i18n.FALLBACK_LANGUAGE, language):
        try:
            data = json.loads((_LOCALES_DIR / f"{code}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            merged.update(data)
    return merged


def page_catalog_json(language: str) -> str:
    """Catalogue de la page, à poser dans un <script type="application/json">."""
    # « </ » fermerait la balise script : échappé, le JSON reste le même
    return json.dumps(page_catalog(language), ensure_ascii=False).replace("</", "<\\/")


def _get_link_required_page() -> str:
    """Page servie sans jeton valide : l'accès passe par le lien du QR code."""
    language = i18n.current_language()
    direction = "rtl" if i18n.is_rtl(language) else "ltr"
    return _LINK_REQUIRED_PAGE.replace("%%LANG%%", language).replace(
        "%%DIR%%", direction).replace("%%TEXT%%", tr("relay.linkRequired"))


_LINK_REQUIRED_PAGE = """<!DOCTYPE html>
<html lang="%%LANG%%" dir="%%DIR%%">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<meta name="robots" content="noindex,nofollow">
<title>My_AI Relay</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    background: #0f0f0f; color: #fff;
    display: flex; align-items: center; justify-content: center;
    min-height: 100dvh;
  }
  .card {
    background: #1a1a1a; border-radius: 20px;
    padding: 40px 32px; width: 90%; max-width: 380px;
    text-align: center; border: 1px solid #2d2d2d;
  }
  .logo { display: block; width: 48px; height: 48px; margin: 0 auto 8px; }
  h1 { font-size: 22px; font-weight: 600; margin-bottom: 8px; }
  p { color: #9ca3af; font-size: 14px; line-height: 1.5; }
</style>
</head>
<body>
<div class="card">
  <!-- Logo de My_AI (frontend/public/favicon.svg) -->
  <svg class="logo" viewBox="0 0 24 24" fill="#ff6b47" aria-hidden="true">
    <circle cx="7" cy="1.5" r="1"/>
    <rect x="6.6" y="2.4" width="0.8" height="2.8" rx="0.4"/>
    <circle cx="17" cy="1.5" r="1"/>
    <rect x="16.6" y="2.4" width="0.8" height="2.8" rx="0.4"/>
    <path fill-rule="evenodd" clip-rule="evenodd" d="M 5 4.5 H 19 A 4 4 0 0 1 23 8.5 V 18 A 4 4 0 0 1 19 22 H 5 A 4 4 0 0 1 1 18 V 8.5 A 4 4 0 0 1 5 4.5 Z M 6.25 9.25 H 8.75 A 1.25 1.25 0 0 1 10 10.5 V 12 A 1.25 1.25 0 0 1 8.75 13.25 H 6.25 A 1.25 1.25 0 0 1 5 12 V 10.5 A 1.25 1.25 0 0 1 6.25 9.25 Z M 15.25 9.25 H 17.75 A 1.25 1.25 0 0 1 19 10.5 V 12 A 1.25 1.25 0 0 1 17.75 13.25 H 15.25 A 1.25 1.25 0 0 1 14 12 V 10.5 A 1.25 1.25 0 0 1 15.25 9.25 Z M 9 15.75 H 15 A 1 1 0 0 1 15 17.75 H 9 A 1 1 0 0 1 9 15.75 Z"/>
  </svg>
  <h1>My_AI Relay</h1>
  <p>%%TEXT%%</p>
</div>
</body>
</html>"""
