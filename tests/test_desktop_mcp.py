"""
Tests du menu MCP de la fenêtre (interfaces/desktop/api_mcp.py, DesktopApp._watch_mcp)

Vrai MCPManager avec le SDK simulé de test_mcp_client.py ; data/mcp_servers.json
dans le dossier du test (conftest.py). Les valeurs des variables d'environnement
ne sortent jamais du serveur ; un exemple de config.yaml se désactive mais ne se
supprime pas.
"""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core import mcp_client, mcp_servers
from interfaces.desktop.events import EventBus
from interfaces.desktop.lifecycle import DesktopApp
from interfaces.desktop.server import DesktopServer
from test_desktop_server import AUTH, BASE, PORT, FakeApp  # pylint: disable=import-error
from test_mcp_client import READ_FILE, _fake_sdk, _wait  # pylint: disable=import-error


@pytest.fixture(name="menu")
def menu_fixture(monkeypatch):
    journal = _fake_sdk(monkeypatch, [READ_FILE])
    manager = mcp_client.MCPManager()
    manager.register_mcp_server_from_dict(
        "filesystem", {"command": "npx", "args": ["-y", "serveur"], "enabled": False})
    bus = EventBus()
    events = []
    bus.subscribe(events.append)
    app = FakeApp(None, bus, engine=SimpleNamespace(mcp_manager=manager))
    server = DesktopServer(app)
    server.port = PORT
    client = TestClient(server.fastapi, base_url=BASE)
    yield SimpleNamespace(client=client, manager=manager, journal=journal, events=events)
    manager.disconnect_all_sync()


def _server(listing, name):
    return next(item for item in listing["servers"] if item["name"] == name)


def test_listing_shows_every_server_and_its_state(menu):
    listing = menu.client.get("/api/mcp", headers=AUTH).json()
    assert listing["sdk"] is True
    assert _server(listing, "filesystem") == {
        "name": "filesystem", "enabled": False, "state": "disabled", "error_kind": None,
        "error": None, "error_log": "", "source": "config", "transport": "stdio",
        "command": "npx", "args": ["-y", "serveur"], "env": [], "cwd": None, "url": None,
        "headers": [], "auth": None, "signed_in": False, "auth_url": None,
        "oauth_offered": False, "timeout": 60.0,
        "confirm": "auto", "allowed_tools": [], "disabled_tools": [], "weight": 0,
        "mode": "always", "budget": 8192, "tools": [], "prompts": [], "resources": [],
        "templates": []}


def test_example_is_turned_on_then_off_and_the_choice_is_kept(menu):
    on = menu.client.put("/api/mcp/servers/filesystem/enabled", headers=AUTH,
                         json={"enabled": True})
    assert on.status_code == 200 and _server(on.json(), "filesystem")["enabled"] is True
    assert _wait(lambda: menu.manager.server_status("filesystem")["state"] == "connected")
    assert mcp_servers.load_user_servers() == {"filesystem": {"enabled": True}}

    off = menu.client.put("/api/mcp/servers/filesystem/enabled", headers=AUTH,
                          json={"enabled": False})
    assert _server(off.json(), "filesystem")["state"] == "disabled"
    assert mcp_servers.load_user_servers() == {"filesystem": {"enabled": False}}
    assert menu.journal[-1] == "serveur arrêté"


def test_added_server_keeps_its_secret_on_the_server(menu):
    added = menu.client.post("/api/mcp/servers", headers=AUTH, json={
        "name": "perso", "command": "python", "args": ["serveur.py"],
        "env": {"API_KEY": "secret-123"}, "timeout": 30})
    assert added.status_code == 200
    assert "secret-123" not in added.text
    assert _server(added.json(), "perso")["env"] == ["API_KEY"]
    assert _wait(lambda: menu.manager.server_status("perso")["state"] == "connected")
    assert mcp_servers.user_server("perso") == {
        "transport": "stdio", "command": "python", "args": ["serveur.py"],
        "env": {"API_KEY": "secret-123"}, "timeout": 30.0, "enabled": True, "confirm": "auto",
        "allowed_tools": [], "disabled_tools": []}

    # Modifier sans retaper la clé : null garde sa valeur ; une variable retirée disparaît
    edited = menu.client.put("/api/mcp/servers/perso", headers=AUTH, json={
        "name": "perso", "command": "python", "args": ["serveur.py", "--verbeux"],
        "env": {"API_KEY": None, "AUTRE": "x"}})
    assert edited.status_code == 200 and "secret-123" not in edited.text
    saved = mcp_servers.user_server("perso")
    assert saved["env"] == {"API_KEY": "secret-123", "AUTRE": "x"}
    assert saved["args"] == ["serveur.py", "--verbeux"]
    assert menu.manager.server_config("perso").env == {"API_KEY": "secret-123", "AUTRE": "x"}
    # Le serveur a été relancé avec sa nouvelle configuration
    assert _wait(lambda: menu.journal.count("serveur lancé") == 2)
    assert menu.journal.params[-1]["args"] == ["serveur.py", "--verbeux"]

    deleted = menu.client.delete("/api/mcp/servers/perso", headers=AUTH)
    assert deleted.status_code == 200
    assert "perso" not in [item["name"] for item in deleted.json()["servers"]]
    assert "perso" not in mcp_servers.load_user_servers()


def test_refusals(menu):
    post = lambda body: menu.client.post("/api/mcp/servers", headers=AUTH,  # noqa: E731
                                         json={"command": "npx", **body})
    assert post({"name": "a__b"}).status_code == 422
    assert post({"name": "filesystem"}).status_code == 409
    assert post({"name": "ok", "env": {"1A": "x"}}).status_code == 422
    assert menu.client.delete("/api/mcp/servers/filesystem", headers=AUTH).status_code == 409
    assert menu.client.put("/api/mcp/servers/absent/enabled", headers=AUTH,
                           json={"enabled": True}).status_code == 404
    assert menu.client.post("/api/mcp/servers/absent/restart", headers=AUTH).status_code == 404
    assert menu.client.get("/api/mcp").status_code == 401
    assert mcp_servers.load_user_servers() == {}


def test_engine_still_starting():
    app = FakeApp(None, EventBus(), engine=SimpleNamespace())
    server = DesktopServer(app)
    server.port = PORT
    client = TestClient(server.fastapi, base_url=BASE)
    assert client.get("/api/mcp", headers=AUTH).status_code == 503


def test_status_events_and_prompt_reread_when_tools_change(menu):
    primed = []
    app = SimpleNamespace(engine=SimpleNamespace(mcp_manager=menu.manager), bus=EventBus(),
                          chat=SimpleNamespace(prime_prompt=lambda: primed.append(True)))
    published = []
    app.bus.subscribe(published.append)
    DesktopApp._watch_mcp(app)  # pylint: disable=protected-access
    assert published[-1]["type"] == "mcp.status"
    assert _server(published[-1]["payload"], "filesystem")["state"] == "disabled"
    assert primed == []

    menu.manager.set_server_enabled("filesystem", True)
    assert _wait(lambda: primed)  # outils proposés au modèle changés : prompt relu
    states = [_server(event["payload"], "filesystem")["state"] for event in published]
    assert "connecting" in states and states[-1] == "connected"
    json.dumps(published[-1]["payload"])  # l'événement part tel quel à la fenêtre
