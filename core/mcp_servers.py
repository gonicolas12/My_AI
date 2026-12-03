"""
Serveurs MCP du chat : config.yaml, puis data/mcp_servers.json

La section mcp.servers de config.yaml porte les exemples livrés avec My_AI,
désactivés. Ce que l'utilisateur change depuis le menu MCP de la fenêtre
(activer, ajouter, modifier, supprimer) va dans data/mcp_servers.json, ignoré
par git : une clé API tapée dans le menu ne finit pas dans le dépôt, et
config.yaml reste tel qu'il est livré. Pour un nom présent des deux côtés, les
champs du fichier l'emportent (« enabled » seul pour un exemple activé).

Format : {"servers": {"nom": {"command": "npx", "args": […], "env": {…},
"cwd": …, "timeout": 60, "enabled": true}}}
"""

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

# Relatif au dossier de travail, comme les autres fichiers de data/ (racine du projet)
USER_FILE = Path("data") / "mcp_servers.json"

_LOCK = threading.Lock()


def config_servers(config: Any) -> Dict[str, Dict[str, Any]]:
    """Serveurs de la section mcp.servers de config.yaml."""
    section = (config.get_section("mcp") if config is not None else None) or {}
    servers = section.get("servers") or {}
    return {str(name): dict(value) for name, value in servers.items() if isinstance(value, dict)}


def load_user_servers() -> Dict[str, Dict[str, Any]]:
    """Serveurs de data/mcp_servers.json (absent ou illisible : aucun)."""
    try:
        data = json.loads(USER_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("%s illisible, ignoré : %s", USER_FILE, exc)
        return {}
    servers = data.get("servers") if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        return {}
    return {str(name): dict(value) for name, value in servers.items() if isinstance(value, dict)}


def _save(servers: Dict[str, Dict[str, Any]]) -> None:
    USER_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = USER_FILE.with_name(USER_FILE.name + ".tmp")
    temporary.write_text(json.dumps({"servers": servers}, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    os.replace(temporary, USER_FILE)


def effective_servers(config: Any) -> Dict[str, Dict[str, Any]]:
    """Serveurs du chat, config.yaml d'abord ; « source » : config ou user."""
    base = config_servers(config)
    user = load_user_servers()
    merged: Dict[str, Dict[str, Any]] = {}
    for name, definition in base.items():
        merged[name] = {**definition, **user.get(name, {}), "source": "config"}
    for name, definition in user.items():
        if name not in base:
            merged[name] = {**definition, "source": "user"}
    return merged


def user_server(name: str) -> Dict[str, Any]:
    """Champs d'un serveur dans data/mcp_servers.json (vide s'il n'y est pas)."""
    return load_user_servers().get(name, {})


def update_user_server(name: str, fields: Optional[Dict[str, Any]], replace: bool = False) -> None:
    """Écrit les champs d'un serveur dans data/mcp_servers.json.

    fields None : entrée supprimée (un exemple de config.yaml redevient celui
    du fichier) ; replace : définition complète, sinon fusion (« enabled »).
    """
    with _LOCK:
        servers = load_user_servers()
        if fields is None:
            servers.pop(name, None)
        elif replace:
            servers[name] = dict(fields)
        else:
            servers[name] = {**servers.get(name, {}), **fields}
        _save(servers)
