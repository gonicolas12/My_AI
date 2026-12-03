"""
Connexion OAuth des serveurs MCP distants (compte de l'utilisateur)

Un serveur distant réglé « auth: oauth » (Notion, Linear, GitHub…) répond 401
tant que l'utilisateur ne s'est pas connecté. Le SDK MCP (OAuthClientProvider)
découvre alors son serveur d'autorisation, inscrit My_AI comme client (RFC 7591,
ou reprend l'inscription gardée) et demande une page de connexion : My_AI
l'ouvre dans le navigateur, puis reçoit la réponse sur une adresse de ce PC,
toujours la même (http://127.0.0.1:CALLBACK_PORT/callback) pour que
l'inscription reste valable d'un lancement à l'autre. Les jetons et leur
renouvellement sont gardés dans data/mcp_oauth.json, ignoré par git.

La page de connexion ne s'ouvre que si l'utilisateur l'a demandée depuis le menu
MCP (connexion « interactive ») : au lancement de l'appli, un serveur dont les
jetons ne valent plus s'arrête sur « connexion requise », sans ouvrir de
navigateur.
"""

import asyncio
import base64
import concurrent.futures
import functools
import html
import json
import logging
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from . import mcp_identity
from .i18n import current_language, tr

logger = logging.getLogger(__name__)

# Relatif au dossier de travail, comme les autres fichiers de data/ (racine du projet)
TOKENS_FILE = Path("data") / "mcp_oauth.json"
CALLBACK_HOST = "127.0.0.1"
CALLBACK_PORT = 33418
CALLBACK_PATH = "/callback"
# Temps laissé pour se connecter dans le navigateur (s)
LOGIN_TIMEOUT = 300.0

# Ouvre la page de connexion (remplacé par les tests)
open_browser: Callable[[str], Any] = webbrowser.open

_FILE_LOCK = threading.Lock()


class AuthRequired(Exception):
    """Le serveur demande une connexion au compte, à lancer depuis le menu MCP."""


class AuthFailed(Exception):
    """Connexion au compte refusée, abandonnée ou impossible."""


def redirect_uri() -> str:
    """Adresse où le navigateur revient après la connexion."""
    return f"http://{CALLBACK_HOST}:{CALLBACK_PORT}{CALLBACK_PATH}"


def _load() -> Dict[str, Any]:
    try:
        data = json.loads(TOKENS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("%s illisible, ignoré : %s", TOKENS_FILE, exc)
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: Dict[str, Any]) -> None:
    TOKENS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = TOKENS_FILE.with_name(TOKENS_FILE.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, TOKENS_FILE)


def _entry(server: str, url: str) -> Dict[str, Any]:
    """Jetons et inscription d'un serveur, s'ils valent pour cette adresse."""
    entry = _load().get(server)
    return entry if isinstance(entry, dict) and entry.get("url") == url else {}


def has_tokens(server: str, url: str) -> bool:
    """Compte connecté : des jetons sont gardés pour ce serveur et cette adresse."""
    return bool(_entry(server, url).get("tokens"))


def forget(server: str) -> None:
    """Oublie les jetons et l'inscription d'un serveur (déconnexion)."""
    with _FILE_LOCK:
        data = _load()
        if data.pop(server, None) is not None:
            _save(data)


class FileTokenStorage:
    """TokenStorage du SDK : jetons et inscription du client, par serveur."""

    def __init__(self, server: str, url: str):
        self.server = server
        self.url = url

    def _update(self, **fields: Any) -> None:
        with _FILE_LOCK:
            data = _load()
            entry = data.get(self.server)
            if not isinstance(entry, dict) or entry.get("url") != self.url:
                entry = {}
            entry.update(url=self.url, **fields)
            data[self.server] = entry
            _save(data)

    async def get_tokens(self) -> Any:
        """Jetons gardés, ou None."""
        from mcp.shared.auth import OAuthToken  # pylint: disable=import-outside-toplevel

        tokens = _entry(self.server, self.url).get("tokens")
        return OAuthToken.model_validate(tokens) if tokens else None

    async def set_tokens(self, tokens: Any) -> None:
        """Garde les jetons (après la connexion, ou un renouvellement)."""
        self._update(tokens=tokens.model_dump(mode="json", exclude_none=True))

    async def get_client_info(self) -> Any:
        """Inscription du client, si elle vaut pour l'adresse de retour actuelle."""
        from mcp.shared.auth import OAuthClientInformationFull  # pylint: disable=import-outside-toplevel

        entry = _entry(self.server, self.url)
        info = entry.get("client_info")
        if not info or entry.get("redirect_uri") != redirect_uri():
            return None
        return OAuthClientInformationFull.model_validate(info)

    async def set_client_info(self, client_info: Any) -> None:
        """Garde l'inscription du client (RFC 7591)."""
        self._update(client_info=client_info.model_dump(mode="json", exclude_none=True),
                     redirect_uri=redirect_uri())


# Page de retour, aux couleurs de My_AI (frontend/src/styles/tokens.css) : le
# petit serveur de retour s'arrête aussitôt la connexion faite, d'où le logo et la
# police Inter dans la page elle-même (data:), sans rien d'autre à charger
_ROOT = Path(__file__).resolve().parent.parent
_LOGO = _ROOT / "frontend" / "public" / "favicon.svg"
_FONT = "frontend/dist/assets/inter-latin-wght-normal-*.woff2"
# Sous-ensemble « latin » de la police (celui de @fontsource-variable/inter)
_LATIN = ("U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, "
          "U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, "
          "U+2212, U+2215, U+FEFF, U+FFFD")
_CHECK = ('<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" '
          'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
          '<path d="M5 12.5l4.5 4.5L19 7.5"/></svg>')
_CROSS = ('<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" '
          'stroke-width="2.6" stroke-linecap="round" aria-hidden="true">'
          '<path d="M7 7l10 10M17 7L7 17"/></svg>')
_STYLE = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
padding:24px;background:#0f0f0f;color:#fff;
font-family:'Inter Variable','Segoe UI',system-ui,sans-serif;-webkit-font-smoothing:antialiased}
main{width:100%;max-width:440px;padding:36px 32px 26px;background:#1a1a1a;
border:1px solid #374151;border-radius:14px;text-align:center;
box-shadow:0 24px 60px rgba(0,0,0,.45)}
.logo svg{width:56px;height:56px;display:block;margin:0 auto}
.status{display:flex;align-items:center;justify-content:center;width:44px;height:44px;
margin:22px auto 14px;border-radius:50%}
.ok{background:rgba(16,185,129,.16);color:#10b981}
.no{background:rgba(239,68,68,.16);color:#ef4444}
h1{margin:0 0 10px;font-size:20px;font-weight:600;letter-spacing:-.01em}
p{margin:0;font-size:15px;line-height:1.55;color:#9ca3af}
.server{color:#fff;font-weight:500}
pre{margin:16px 0 0;padding:10px 12px;background:#0f0f0f;border:1px solid #374151;
border-radius:8px;font:13px/1.5 'JetBrains Mono',Consolas,monospace;color:#f87171;
text-align:start;white-space:pre-wrap;overflow-wrap:anywhere}
footer{margin-top:26px;font-size:12px;color:#6b7280}
footer b{color:#ff6b47;font-weight:600}
"""


@functools.lru_cache(maxsize=1)
def _assets() -> Tuple[str, str, str]:
    """(logo SVG, favicon en data:, règle @font-face) ; vides si un fichier manque."""
    try:
        logo = _LOGO.read_text(encoding="utf-8").strip()
    except OSError:
        logo = ""
    favicon = ("data:image/svg+xml;base64," + base64.b64encode(logo.encode("utf-8")).decode("ascii")
               if logo else "")
    font = next(iter(sorted(_ROOT.glob(_FONT))), None)
    face = ""
    if font is not None:
        try:
            data = base64.b64encode(font.read_bytes()).decode("ascii")
            face = ("@font-face{font-family:'Inter Variable';font-style:normal;font-display:swap;"
                    f"font-weight:100 900;src:url(data:font/woff2;base64,{data}) "
                    f"format('woff2-variations');unicode-range:{_LATIN}}}")
        except OSError:
            face = ""
    return logo, favicon, face


def _page(ok: bool, error: Optional[str], server: str = "") -> str:
    """Page affichée dans le navigateur après la connexion : le logo de My_AI, le
    résultat, le serveur, la cause d'un échec ; textes dans la langue de My_AI."""
    logo, favicon, face = _assets()
    language = current_language()
    title = tr("mcp.oauth.doneTitle" if ok else "mcp.oauth.failedTitle")
    # Nom du serveur mis en valeur dans la phrase (échappé comme le reste)
    text = html.escape(tr("mcp.oauth.doneText" if ok else "mcp.oauth.failedText",
                          server="\x00")).replace(
        "\x00", f'<span class="server">{html.escape(server or "MCP")}</span>')
    detail = "" if ok or not error else f"<pre>{html.escape(error)}</pre>"
    icon = f'<link rel="icon" type="image/svg+xml" href="{favicon}">' if favicon else ""
    return (
        f'<!doctype html><html lang="{html.escape(language)}" '
        f'dir="{"rtl" if language == "ar" else "ltr"}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>My_AI · {html.escape(title)}</title>{icon}"
        f"<style>{face}{_STYLE}</style></head><body><main>"
        f'<div class="logo" aria-hidden="true">{logo}</div>'
        f'<div class="status {"ok" if ok else "no"}">{_CHECK if ok else _CROSS}</div>'
        f"<h1>{html.escape(title)}</h1><p>{text}</p>{detail}"
        f'<footer><b>My_AI</b> · {html.escape(tr("mcp.oauth.footer"))}</footer>'
        "</main></body></html>"
    )


class _Callback:
    """Adresse de retour de la page de connexion : un petit serveur HTTP, le temps
    d'une connexion. Le port unique sert aussi de verrou : une connexion à la fois."""

    def __init__(self, server: str = "") -> None:
        self.server = server  # nom du serveur MCP, sur la page de retour
        self.future: "concurrent.futures.Future[Tuple[str, Optional[str]]]" = (
            concurrent.futures.Future())
        self._server: Optional[ThreadingHTTPServer] = None
        self._timer: Optional[threading.Timer] = None

    def start(self) -> None:
        """Écoute 127.0.0.1:CALLBACK_PORT (OSError si le port est pris)."""
        future = self.future
        server_name = self.server

        class Handler(BaseHTTPRequestHandler):
            """Réponse du serveur d'autorisation : ?code=…&state=… (ou ?error=…)."""

            def do_GET(self):  # pylint: disable=invalid-name
                parsed = urlparse(self.path)
                if parsed.path != CALLBACK_PATH:
                    self.send_response(404)
                    self.end_headers()
                    return
                params = parse_qs(parsed.query)
                code = (params.get("code") or [None])[0]
                state = (params.get("state") or [None])[0]
                error = (params.get("error_description") or params.get("error") or [None])[0]
                ok = bool(code) and not error
                body = _page(ok, error, server_name).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                if not future.done():
                    if ok:
                        future.set_result((code, state))
                    else:
                        future.set_exception(AuthFailed(error or "?"))

            def log_message(self, *_args):  # silencieux
                return

        self._server = ThreadingHTTPServer((CALLBACK_HOST, CALLBACK_PORT), Handler)
        threading.Thread(target=self._server.serve_forever, name="mcp-oauth-callback",
                         daemon=True).start()
        # Filet : jamais plus longtemps que la connexion elle-même
        self._timer = threading.Timer(LOGIN_TIMEOUT + 30, self.stop)
        self._timer.daemon = True
        self._timer.start()

    def stop(self) -> None:
        """Libère le port."""
        server, self._server = self._server, None
        if self._timer is not None:
            self._timer.cancel()
        if server is not None:
            server.shutdown()
            server.server_close()


def make_provider(server: str, url: str, *, interactive: Callable[[], bool],
                  on_auth_url: Callable[[Optional[str]], None]) -> Any:
    """Authentification OAuth (httpx.Auth du SDK) d'un serveur MCP distant.

    interactive() : la page de connexion peut-elle s'ouvrir (demande depuis le
    menu MCP) ? Sinon AuthRequired arrête la connexion. on_auth_url(url) montre
    la page en attente dans le menu (None une fois la connexion finie).
    """
    import anyio  # pylint: disable=import-outside-toplevel
    from mcp.client.auth import OAuthClientProvider  # pylint: disable=import-outside-toplevel
    from mcp.shared.auth import OAuthClientMetadata  # pylint: disable=import-outside-toplevel
    from pydantic import AnyUrl  # pylint: disable=import-outside-toplevel

    pending: Dict[str, Optional[_Callback]] = {"callback": None}

    async def redirect_handler(auth_url: str) -> None:
        if not interactive():
            raise AuthRequired()
        callback = _Callback(server)
        try:
            callback.start()
        except OSError as exc:
            raise AuthFailed(tr("mcp.oauth.portBusy", port=CALLBACK_PORT)) from exc
        pending["callback"] = callback
        on_auth_url(auth_url)
        try:
            open_browser(auth_url)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Navigateur non ouvert (%s) : le lien est dans le menu MCP", exc)

    async def callback_handler() -> Tuple[str, Optional[str]]:
        callback = pending["callback"]
        if callback is None:
            raise AuthFailed("?")
        try:
            with anyio.fail_after(LOGIN_TIMEOUT):
                return await asyncio.wrap_future(callback.future)
        except TimeoutError as exc:
            raise AuthFailed(tr("mcp.oauth.timeout")) from exc
        finally:
            callback.stop()
            pending["callback"] = None
            on_auth_url(None)

    # Nom, site et logo de My_AI : la page d'accord du service peut les montrer. Une
    # inscription déjà gardée (data/mcp_oauth.json) les prend à la prochaine connexion.
    metadata = OAuthClientMetadata(
        **mcp_identity.oauth_metadata(),
        redirect_uris=[AnyUrl(redirect_uri())],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        token_endpoint_auth_method="none",
    )
    return OAuthClientProvider(
        server_url=url,
        client_metadata=metadata,
        storage=FileTokenStorage(server, url),
        redirect_handler=redirect_handler,
        callback_handler=callback_handler,
        timeout=LOGIN_TIMEOUT,
    )
