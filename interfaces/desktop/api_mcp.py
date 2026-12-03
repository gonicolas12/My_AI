"""
Routes du menu MCP : serveurs MCP externes du chat (core/mcp_client.py)

  GET    /api/mcp                                   serveurs : état, outils, prompts, ressources
  PUT    /api/mcp/servers/{name}/enabled            active (connexion à chaud) ou désactive
  POST   /api/mcp/servers/{name}/restart            relance un serveur
  POST   /api/mcp/servers/{name}/login              connexion au compte (OAuth, navigateur)
  POST   /api/mcp/servers/{name}/logout             déconnexion du compte (jetons oubliés)
  PUT    /api/mcp/servers/{name}/tools/{tool}/allowed   outil « toujours autorisé » ou non
  PUT    /api/mcp/servers/{name}/tools/{tool}/offered   outil « proposé à l'IA » ou non
  POST   /api/mcp/servers                           ajoute un serveur
  PUT    /api/mcp/servers/{name}                    modifie un serveur (relancé s'il est activé)
  DELETE /api/mcp/servers/{name}                    supprime un serveur ajouté depuis le menu
  GET    /api/mcp/resources                         ressources des serveurs connectés
  POST   /api/mcp/resources/attach                  joint une ressource au prochain message

Les choix vont dans data/mcp_servers.json (core/mcp_servers.py), ignoré par
git. Les valeurs des variables d'environnement et des en-têtes (jetons) ne
sont jamais renvoyées : à la modification, une valeur envoyée à null garde
celle enregistrée. Les changements d'état qui suivent (connexion, erreur,
arrêt) arrivent par l'événement mcp.status (DesktopApp._watch_mcp).
"""

import mimetypes
import re
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from core import mcp_client, mcp_servers
from core.i18n import tr
from interfaces.desktop import files as local_files
from interfaces.desktop.routing import call, chat_service, engine_of

if TYPE_CHECKING:  # pragma: no cover
    from interfaces.desktop.lifecycle import DesktopApp

_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]+$")
# Ressource jointe : au plus la taille d'un envoi de la fenêtre
_MAX_RESOURCE = 50 * 1024 * 1024


class EnabledBody(BaseModel):
    """PUT /api/mcp/servers/{name}/enabled."""

    enabled: bool


class AllowedBody(BaseModel):
    """PUT /api/mcp/servers/{name}/tools/{tool}/allowed."""

    allowed: bool


class OfferedBody(BaseModel):
    """PUT /api/mcp/servers/{name}/tools/{tool}/offered."""

    offered: bool


class ServerBody(BaseModel):
    """POST /api/mcp/servers, PUT /api/mcp/servers/{name}."""

    name: str = Field(default="", max_length=64)
    # stdio : command (et args, env, cwd) ; http, sse : url (et headers, auth)
    transport: Literal["stdio", "http", "sse"] = "stdio"
    command: str = Field(default="", max_length=2000)
    args: List[str] = Field(default_factory=list, max_length=200)
    # Valeur null : celle déjà enregistrée (jamais renvoyée au client)
    env: Dict[str, Optional[str]] = Field(default_factory=dict, max_length=100)
    cwd: Optional[str] = Field(default=None, max_length=2000)
    url: Optional[str] = Field(default=None, max_length=2000)
    headers: Dict[str, Optional[str]] = Field(default_factory=dict, max_length=100)
    auth: Optional[Literal["oauth"]] = None
    confirm: Literal["auto", "always", "never"] = "auto"
    timeout: float = Field(default=mcp_client.DEFAULT_CALL_TIMEOUT, ge=1, le=3600)
    enabled: bool = True


class ResourceBody(BaseModel):
    """POST /api/mcp/resources/attach : une ressource, ou un modèle et ses variables."""

    server: str = Field(max_length=64)
    uri: str = Field(min_length=1, max_length=4000)
    name: Optional[str] = Field(default=None, max_length=300)
    values: Optional[Dict[str, str]] = None


def _manager(app: "DesktopApp") -> mcp_client.MCPManager:
    """Gestionnaire des outils du moteur, ou 503 tant que le moteur démarre."""
    manager = getattr(engine_of(app), "mcp_manager", None)
    if manager is None:
        raise HTTPException(status_code=503, detail=tr("launch.engineStarting"))
    return manager


def _listing(manager: mcp_client.MCPManager) -> Dict[str, Any]:
    return {"servers": manager.servers_status(), "sdk": mcp_client.MCP_SDK_AVAILABLE}


def _known(manager: mcp_client.MCPManager, name: str) -> mcp_client.MCPServerConfig:
    config = manager.server_config(name)
    if config is None:
        raise HTTPException(status_code=404, detail=tr("mcp.notFound"))
    return config


def _values(given: Dict[str, Optional[str]], previous: Dict[str, str],
            pattern: "re.Pattern[str]") -> Dict[str, str]:
    """Variables ou en-têtes : noms vérifiés, valeur null → celle enregistrée."""
    values: Dict[str, str] = {}
    for key, value in given.items():
        key = key.strip()
        if not pattern.match(key):
            raise HTTPException(status_code=422, detail=tr("mcp.invalidEnv", name=key))
        values[key] = previous.get(key, "") if value is None else value
    return values


def _definition(body: ServerBody,
                previous: Optional[mcp_client.MCPServerConfig]) -> Dict[str, Any]:
    """Champs enregistrés d'un serveur ; les « toujours autorisés » et les outils
    retirés (non proposés à l'IA) sont gardés."""
    definition: Dict[str, Any] = {
        "transport": body.transport,
        "timeout": body.timeout,
        "enabled": body.enabled,
        "confirm": body.confirm,
        "allowed_tools": list(previous.allowed_tools) if previous else [],
        "disabled_tools": list(previous.disabled_tools) if previous else [],
    }
    if body.transport == "stdio":
        if not body.command.strip():
            raise HTTPException(status_code=422, detail=tr("mcp.commandRequired"))
        definition.update(command=body.command.strip(), args=list(body.args),
                          env=_values(body.env, (previous.env if previous else None) or {},
                                      _ENV_NAME_RE))
        if body.cwd and body.cwd.strip():
            definition["cwd"] = body.cwd.strip()
    else:
        url = (body.url or "").strip()
        if not re.match(r"^https?://", url, re.IGNORECASE) and not url.startswith("${"):
            raise HTTPException(status_code=422, detail=tr("mcp.urlRequired"))
        definition.update(url=url, headers=_values(
            body.headers, (previous.headers if previous else None) or {}, _HEADER_NAME_RE))
        if body.auth:
            definition["auth"] = body.auth
    return definition


def _resource_file(folder: Path, name: Optional[str], uri: str, mime: Optional[str]) -> Path:
    """Fichier où une ressource est copiée pour être jointe (nom lisible, bonne extension)."""
    base = (name or "").strip() or uri.rstrip("/").rsplit("/", 1)[-1].split("?", 1)[0]
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", base or "").strip(" .") or "ressource"
    if not Path(base).suffix:
        kind = (mime or "").split(";")[0].strip()
        if kind == "text/markdown":
            extension = ".md"
        else:
            extension = mimetypes.guess_extension(kind) or (
                ".txt" if not kind or kind.startswith("text/") else ".bin")
        base += extension
    return folder / base[:180]


def register(api: FastAPI, app: "DesktopApp") -> None:  # pylint: disable=too-many-statements
    """Ajoute les routes du menu MCP à l'application."""
    # Routes enregistrées par leurs décorateurs
    # pylint: disable=unused-variable

    @api.get("/api/mcp")
    async def mcp_servers_status():
        return _listing(_manager(app))

    @api.put("/api/mcp/servers/{name}/enabled")
    async def set_mcp_server_enabled(name: str, body: EnabledBody):
        manager = _manager(app)
        _known(manager, name)

        def apply() -> None:
            mcp_servers.update_user_server(name, {"enabled": body.enabled})
            manager.set_server_enabled(name, body.enabled)

        await run_in_threadpool(apply)
        return _listing(manager)

    @api.post("/api/mcp/servers/{name}/restart")
    async def restart_mcp_server(name: str):
        manager = _manager(app)
        _known(manager, name)
        # Depuis le menu : une connexion OAuth peut ouvrir sa page de connexion
        await run_in_threadpool(manager.restart_server, name, True)
        return _listing(manager)

    @api.post("/api/mcp/servers/{name}/login")
    async def login_mcp_server(name: str):
        manager = _manager(app)
        config = _known(manager, name)
        if not config.remote:
            raise HTTPException(status_code=422, detail=tr("mcp.urlRequired"))

        def apply() -> None:
            if config.auth != "oauth":
                # Le serveur a proposé sa connexion par compte en refusant l'accès :
                # elle devient celle du serveur (comme cochée dans le formulaire)
                mcp_servers.update_user_server(name, {"auth": "oauth"})
            manager.login_server(name)

        await run_in_threadpool(apply)
        return _listing(manager)

    @api.post("/api/mcp/servers/{name}/logout")
    async def logout_mcp_server(name: str):
        manager = _manager(app)
        _known(manager, name)
        await run_in_threadpool(manager.logout_server, name)
        return _listing(manager)

    @api.put("/api/mcp/servers/{name}/tools/{tool}/allowed")
    async def allow_mcp_tool(name: str, tool: str, body: AllowedBody):
        manager = _manager(app)
        _known(manager, name)

        def apply() -> None:
            names = manager.allow_tool(name, tool, body.allowed)
            mcp_servers.update_user_server(name, {"allowed_tools": names})

        await run_in_threadpool(apply)
        return _listing(manager)

    @api.put("/api/mcp/servers/{name}/tools/{tool}/offered")
    async def offer_mcp_tool(name: str, tool: str, body: OfferedBody):
        """Outil proposé à l'IA (ou retiré : jamais offert au modèle, mcp_routing)."""
        manager = _manager(app)
        _known(manager, name)

        def apply() -> None:
            names = manager.set_tool_offered(name, tool, body.offered)
            mcp_servers.update_user_server(name, {"disabled_tools": names})

        await run_in_threadpool(apply)
        return _listing(manager)

    @api.post("/api/mcp/servers")
    async def add_mcp_server(body: ServerBody):
        manager = _manager(app)
        name = body.name.strip()
        if not mcp_client.SERVER_NAME_RE.match(name):
            raise HTTPException(status_code=422, detail=tr("mcp.invalidName"))
        if manager.server_config(name) is not None:
            raise HTTPException(status_code=409, detail=tr("mcp.exists"))
        definition = _definition(body, None)

        def apply() -> None:
            mcp_servers.update_user_server(name, definition, replace=True)
            config = mcp_client.MCPServerConfig.from_dict(name, definition, "user")
            manager.add_server(config)
            if config.enabled and config.auth == "oauth":
                # Ajouté depuis le menu : la page de connexion peut s'ouvrir
                manager.login_server(name)

        await run_in_threadpool(apply)
        return _listing(manager)

    @api.put("/api/mcp/servers/{name}")
    async def edit_mcp_server(name: str, body: ServerBody):
        manager = _manager(app)
        current = _known(manager, name)
        definition = _definition(body, current)

        def apply() -> None:
            # Un exemple de config.yaml modifié garde sa source : ses champs du
            # fichier l'emportent désormais sur ceux de config.yaml
            mcp_servers.update_user_server(name, definition, replace=True)
            config = mcp_client.MCPServerConfig.from_dict(name, definition, current.source)
            manager.add_server(config)

        await run_in_threadpool(apply)
        return _listing(manager)

    @api.delete("/api/mcp/servers/{name}")
    async def delete_mcp_server(name: str):
        manager = _manager(app)
        if _known(manager, name).source != "user":
            raise HTTPException(status_code=409, detail=tr("mcp.builtin"))

        def apply() -> None:
            mcp_servers.update_user_server(name, None)
            manager.remove_server(name)

        await run_in_threadpool(apply)
        return _listing(manager)

    @api.get("/api/mcp/resources")
    async def mcp_resources():
        return _manager(app).resources_listing()

    @api.post("/api/mcp/resources/attach")
    async def attach_mcp_resource(body: ResourceBody):
        """Lit la ressource sur son serveur, la copie dans un fichier et la joint
        au prochain message, comme un fichier choisi dans le menu « + »."""
        manager = _manager(app)
        _known(manager, body.server)
        service = chat_service(app)
        uri = mcp_client.expand_template(body.uri, body.values) if body.values else body.uri
        try:
            contents = await run_in_threadpool(manager.read_resource, body.server, uri)
        except KeyError as exc:
            raise HTTPException(status_code=409, detail=tr("mcp.notConnected")) from exc
        except Exception as exc:  # pylint: disable=broad-except
            reason = mcp_client.describe_error(exc)
            raise HTTPException(status_code=502,
                                detail=tr("mcp.resourceFailed", error=reason)) from exc
        if not contents:
            raise HTTPException(status_code=502, detail=tr("mcp.resourceFailed", error="∅"))
        folder = local_files.UPLOAD_DIR / uuid.uuid4().hex[:12]
        folder.mkdir(parents=True, exist_ok=True)
        attachments = []
        for index, (content_uri, mime, data) in enumerate(contents):
            target = _resource_file(folder, body.name if len(contents) == 1 else None,
                                    content_uri, mime)
            if index and target.exists():
                target = target.with_name(f"{target.stem}_{index}{target.suffix}")
            raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
            if len(raw) > _MAX_RESOURCE:
                raise HTTPException(status_code=413, detail="Fichier trop volumineux")
            target.write_bytes(raw)
            attachments.append(await call(service.add_attachment, str(target)))
        return {"attachments": attachments}
