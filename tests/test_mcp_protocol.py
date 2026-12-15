"""
Tests du reste du protocole MCP et de la confirmation des outils

- Confirmation : un outil qu'un serveur ne déclare pas en lecture seule attend
  l'accord de l'utilisateur (fenêtre, ou téléphone pour un message du
  téléphone) ; « toujours autoriser » est gardé dans data/mcp_servers.json ;
  sans personne pour répondre, c'est un refus (AIEngine._mcp_tool_refused,
  ChatService._confirm_tool).
- Prompts MCP en commandes « /serveur:prompt », ressources jointes au message.
- Serveurs distants : Streamable HTTP avec jeton dans les en-têtes, SSE, et
  OAuth de bout en bout avec un vrai petit serveur d'autorisation (SDK MCP),
  sans service extérieur ni navigateur.
"""

import json
import logging
import os
import socket
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from core import (chat_orchestrator, chat_service, mcp_client, mcp_identity, mcp_oauth,
                  mcp_servers)
from core.ai_engine import AIEngine
from core.i18n import tr
from interfaces.desktop import files as local_files
from interfaces.desktop.events import EventBus, validate_event
from interfaces.desktop.server import DesktopServer
from test_chat_service import (FakeBridge, ask, chat_fixture,  # noqa: F401  pylint: disable=import-error,unused-import
                               wait_for)
from test_desktop_server import AUTH, BASE, PORT, FakeApp  # pylint: disable=import-error
from test_mcp_client import (EMPTY, READ_FILE, _FakeSession, _fake_sdk,  # pylint: disable=import-error
                             _manager, _state, _wait)
from relay.relay_bridge import RelayMessage

INFO = {"server": "git", "tool": "commit", "title": "Commit", "description": "Crée un commit",
        "destructive": False, "read_only": False}


def _tool(name, read_only=None, destructive=None, title=None):
    return SimpleNamespace(name=name, description=f"Outil {name}", input_schema=EMPTY,
                           annotations=SimpleNamespace(readOnlyHint=read_only,
                                                       destructiveHint=destructive, title=title))


# ── Règle de confirmation (MCPManager.confirmation_for) ─────────────────────

def test_only_tools_declared_read_only_pass_without_agreement(monkeypatch):
    tools = [_tool("lire", read_only=True), _tool("ecrire", read_only=False, destructive=True,
                                                  title="Écrire"),
             SimpleNamespace(name="autre", description="", input_schema=EMPTY)]
    manager, _events = _manager(monkeypatch, tools=tools)
    try:
        assert manager.confirmation_for("filesystem__lire") is None
        assert manager.confirmation_for("filesystem__ecrire") == {
            "server": "filesystem", "tool": "ecrire", "title": "Écrire",
            "description": "Outil ecrire", "destructive": True, "read_only": False}
        # Sans indication du serveur : il peut modifier quelque chose
        assert manager.confirmation_for("filesystem__autre")["read_only"] is None
        assert manager.confirmation_for("web_search") is None  # outil intégré

        assert manager.allow_tool("filesystem", "autre") == ["autre"]
        assert manager.confirmation_for("filesystem__autre") is None
        listed = {t["name"]: t for t in manager.server_status("filesystem")["tools"]}
        assert (listed["lire"]["confirm"], listed["ecrire"]["confirm"],
                listed["autre"]["confirm"], listed["autre"]["allowed"]) == (False, True, False, True)

        manager.server_config("filesystem").confirm = "always"
        assert manager.confirmation_for("filesystem__lire") is not None
        assert manager.confirmation_for("filesystem__autre") is None  # toujours autorisé
        manager.server_config("filesystem").confirm = "never"
        assert manager.confirmation_for("filesystem__ecrire") is None
    finally:
        manager.disconnect_all_sync()


def test_policy_and_allowed_tools_come_from_the_configuration():
    config = mcp_client.MCPServerConfig.from_dict("git", {
        "command": "uvx", "confirm": "NEVER", "allowed_tools": ["git_status", ""]})
    assert (config.confirm, config.allowed_tools) == ("never", ["git_status"])
    assert mcp_client.MCPServerConfig.from_dict("x", {"confirm": "parfois"}).confirm == "auto"


# ── Moteur : l'accord avant l'appel ─────────────────────────────────────────

def test_engine_asks_then_keeps_always_allowed_tools():
    engine = AIEngine.__new__(AIEngine)
    engine.logger = logging.getLogger(__name__)
    allowed = []
    engine.mcp_manager = SimpleNamespace(
        confirmation_for=lambda name: dict(INFO) if name == "git__commit" else None,
        allow_tool=lambda server, tool: allowed.append((server, tool)) or [tool])
    # pylint: disable=protected-access
    assert engine._mcp_tool_refused("web_search", {}, None) is None
    refused = engine._mcp_tool_refused("git__commit", {"message": "x"}, None)
    assert refused.startswith("[Call refused by the user]") and "commit" in refused

    asked = []
    assert engine._mcp_tool_refused(
        "git__commit", {"message": "x"},
        lambda info, args: asked.append((info["tool"], args)) or "once") is None
    assert asked == [("commit", {"message": "x"})]
    assert engine._mcp_tool_refused("git__commit", {}, lambda *_: "always") is None
    assert allowed == [("git", "commit")]
    assert mcp_servers.user_server("git") == {"allowed_tools": ["commit"]}
    assert engine._mcp_tool_refused("git__commit", {}, lambda *_: "deny").startswith(
        "[Call refused")

    # Un refus est un échec pour la ligne d'outil et pour la boucle d'outils
    assert chat_service._tool_summary("git__commit", refused)["ok"] is False
    assert chat_orchestrator._tool_failed("git__commit", refused)


# ── Chat : la fenêtre et le téléphone répondent ─────────────────────────────

def test_window_answers_once_then_always(chat):
    chat.engine.script = [("mcp_confirm", INFO, {"message": "v1"}),
                          ("mcp_confirm", INFO, {"message": "v2"}), ("token", "Fait.")]
    chat.service.send("Committe mes changements")

    first = wait_for(chat.events, "confirm.request")[0]
    validate_event(first)
    view = first["payload"]
    assert (view["kind"], view["server"], view["tool"], view["arguments"], view["source"]) == (
        "mcp_tool", "git", "commit", {"message": "v1"}, None)
    assert chat.service.snapshot()["confirm"]["confirm_id"] == view["confirm_id"]
    assert chat.service.confirm(view["confirm_id"], True, remember=True) is True

    second = wait_for(chat.events, "confirm.request", 2)[1]["payload"]
    assert chat.service.confirm(second["confirm_id"], True) is True
    wait_for(chat.events, "assistant.done")
    assert chat.engine.mcp_answers == ["always", "once"]
    closed = wait_for(chat.events, "confirm.closed", 2)
    assert [event["payload"]["accepted"] for event in closed] == [True, True]


NOTION_DESCRIPTION = (
    "Creates one or more Notion pages with the specified properties and content.\n\n"
    "## Core rules\n\n**IMPORTANT**: Before writing page content, read the MCP resource "
    "`notion://docs/notion-flavored-markdown-spec`.")


def test_nested_arguments_stay_json_and_the_description_is_short(chat):
    # Les pages de l'outil de Notion : une liste d'objets, montrée en JSON par la fenêtre
    # et le téléphone, et non en chaîne Python ; la description s'arrête aux consignes
    info = dict(INFO, server="notion", tool="notion-create-pages", title="Create Notion pages",
                description=NOTION_DESCRIPTION)
    pages = [{"properties": {"title": "Lancement Contoso T4"}, "icon": "🚀",
              "content": "- [ ] Relire le rapport du T3"}]
    chat.engine.script = [("mcp_confirm", info, {"pages": pages}), ("token", "Fait.")]
    chat.service.send("Crée la page dans mon Notion")

    request = wait_for(chat.events, "confirm.request")[0]
    validate_event(request)
    view = request["payload"]
    assert view["arguments"] == {"pages": pages}
    assert view["description"] == ("Creates one or more Notion pages with the specified "
                                   "properties and content.")
    assert chat.service.confirm(view["confirm_id"], True) is True
    wait_for(chat.events, "assistant.done")


def test_short_arguments_and_tool_descriptions():
    # pylint: disable=protected-access
    short = chat_service._short_args({"texte": "x" * 500, "liste": list(range(25)),
                                      "profond": {"a": {"b": {"c": {"d": 1}}}}, "n": 3})
    assert short["texte"] == "x" * 400 + "…"
    assert short["liste"] == list(range(20)) + ["…"]
    assert short["profond"] == {"a": {"b": {"c": '{"d": 1}'}}}
    assert short["n"] == 3

    describe = chat_service._tool_description
    assert describe(None) is None and describe("  ") is None
    assert describe("## Outil\n\nNote le **prêt** d'un livre.\n# Règles\nNe pas…") == (
        "Note le prêt d'un livre.")
    sentences = "Une phrase assez longue pour compter. " * 12
    assert describe(sentences).endswith("compter.") and len(describe(sentences)) <= 300


def test_nobody_to_answer_means_refused(chat):
    chat.ui["connected"] = False
    chat.engine.script = [("mcp_confirm", INFO, {}), ("token", "Non fait.")]
    ask(chat, "Committe")
    assert chat.engine.mcp_answers == ["deny"]


def test_stop_refuses_a_pending_tool(chat):
    chat.engine.script = [("mcp_confirm", INFO, {})]
    chat.service.send("Committe")
    wait_for(chat.events, "confirm.request")
    chat.service.stop()
    wait_for(chat.events, "assistant.interrupted")
    assert chat.engine.mcp_answers == ["deny"]


class _PhoneBridge(FakeBridge):
    """Bridge qui porte aussi les demandes d'accord au téléphone et ses réponses."""

    def __init__(self):
        super().__init__()
        self.confirms = []
        self.answer_callbacks = []

    def submit_confirm(self, view, message_id=None):
        self.confirms.append(("request", view, message_id))

    def submit_confirm_closed(self, confirm_id, accepted):
        self.confirms.append(("closed", {"confirm_id": confirm_id, "accepted": accepted}, None))

    def on_confirm_answer(self, callback):
        self.answer_callbacks.append(callback)

    def remove_confirm_answer_callback(self, callback):
        self.answer_callbacks.remove(callback)

    def answer(self, confirm_id, accepted, remember=False):
        return any(callback(confirm_id, accepted, remember) for callback in self.answer_callbacks)


def test_phone_message_is_agreed_on_the_phone_without_the_window(chat):
    chat.ui["connected"] = False  # personne devant le PC
    bridge = _PhoneBridge()
    chat.service.attach_bridge(bridge)
    chat.engine.script = [("mcp_confirm", INFO, {"message": "depuis le téléphone"}),
                          ("token", "Commit fait.")]
    bridge.deliver(RelayMessage(text="Committe", is_user=True, message_id="relay_9"))

    assert _wait(lambda: bridge.confirms, timeout=5)
    kind, view, message_id = bridge.confirms[0]
    assert (kind, view["kind"], view["source"], message_id) == (
        "request", "mcp_tool", "mobile", "relay_9")
    assert bridge.answer(view["confirm_id"], True, True) is True

    wait_for(chat.events, "assistant.done")
    assert chat.engine.mcp_answers == ["always"]
    assert bridge.confirms[-1] == ("closed", {"confirm_id": view["confirm_id"], "accepted": True},
                                   None)
    chat.service.detach_bridge()
    assert bridge.answer_callbacks == []


def test_relay_bridge_carries_the_request_and_the_answer():
    from relay.relay_bridge import RelayBridge  # pylint: disable=import-outside-toplevel

    bridge = RelayBridge()
    bridge.reset()
    pushed, answers = [], []
    bridge.on_confirm(lambda kind, payload, mid: pushed.append((kind, payload, mid)))
    bridge.on_confirm_answer(lambda cid, accepted, remember: answers.append(
        (cid, accepted, remember)) or True)
    try:
        bridge.submit_confirm({"confirm_id": "c1", "kind": "mcp_tool"}, "relay_1")
        bridge.submit_confirm_closed("c1", False)
        assert pushed == [("request", {"confirm_id": "c1", "kind": "mcp_tool"}, "relay_1"),
                          ("closed", {"confirm_id": "c1", "accepted": False}, None)]
        assert bridge.answer_confirm("c1", True, True) is True
        assert answers == [("c1", True, True)]
    finally:
        bridge.reset()
    assert bridge.answer_confirm("c1", True) is False


# ── Prompts et ressources (SDK simulé) ──────────────────────────────────────

class _RichSession(_FakeSession):
    """Serveur simulé qui a aussi des prompts et des ressources."""

    async def initialize(self):
        return SimpleNamespace(capabilities=SimpleNamespace(
            tools=object(), prompts=object(), resources=object()))

    async def list_prompts(self, *_args, **_kwargs):
        arguments = [SimpleNamespace(name="texte", description="Le texte", required=True),
                     SimpleNamespace(name="ton", description="", required=False)]
        return SimpleNamespace(prompts=[
            SimpleNamespace(name="resume", title="Résumé", description="Résume un texte",
                            arguments=arguments),
            SimpleNamespace(name="bonjour", title=None, description="", arguments=None)])

    async def get_prompt(self, name, arguments=None):
        values = dict(arguments or {})
        if name == "bonjour":
            text = "Dis bonjour."
        else:
            text = f"Résume ({values.get('ton', 'neutre')}) : {values['texte']}"
        return SimpleNamespace(messages=[SimpleNamespace(
            role="user", content=SimpleNamespace(type="text", text=text))])

    async def list_resources(self, *_args, **_kwargs):
        return SimpleNamespace(resources=[SimpleNamespace(
            uri="note://courses", name="courses", title="Liste de courses", description="",
            mimeType="text/markdown")])

    async def list_resource_templates(self, *_args, **_kwargs):
        return SimpleNamespace(resourceTemplates=[SimpleNamespace(
            uriTemplate="note://{nom}", name="note", title=None, description="Une note",
            mimeType="text/plain")])

    async def read_resource(self, uri):
        return SimpleNamespace(contents=[SimpleNamespace(
            uri=str(uri), mimeType="text/markdown", text=f"# {uri}\n- pain")])


def test_prompts_become_slash_commands(monkeypatch):
    manager, _events = _manager(monkeypatch, session_class=_RichSession)
    try:
        assert [c["command"] for c in manager.prompt_commands()] == [
            "filesystem:resume", "filesystem:bonjour"]
        assert [c["command"] for c in manager.prompt_commands("/files")] == [
            "filesystem:resume", "filesystem:bonjour"]
        assert [c["command"] for c in manager.prompt_commands("bon")] == ["filesystem:bonjour"]
        assert manager.expand_prompt("/filesystem:resume Un long texte à lire") == (
            "Résume (neutre) : Un long texte à lire")
        assert manager.expand_prompt('/filesystem:resume ton="très joyeux" Le texte') == (
            "Résume (très joyeux) : Le texte")
        # Un prompt sans argument garde le texte qui suit, après lui
        assert manager.expand_prompt("/filesystem:bonjour en anglais") == (
            "Dis bonjour.\n\nen anglais")
        with pytest.raises(mcp_client.MCPPromptError) as missing:
            manager.expand_prompt("/filesystem:resume ton=sec")
        assert missing.value.missing == ["texte"]
        assert manager.expand_prompt("/code un jeu") is None  # pas un prompt MCP
        assert manager.expand_prompt("/absent:resume x") is None
        status = manager.server_status("filesystem")
        assert status["prompts"][0]["command"] == "filesystem:resume"
        assert status["prompts"][0]["arguments"][0] == {
            "name": "texte", "description": "Le texte", "required": True}
    finally:
        manager.disconnect_all_sync()


def test_prompt_arguments_and_uri_templates():
    spec = [{"name": "chemin", "required": True}, {"name": "ligne", "required": False}]
    assert mcp_client.prompt_arguments(spec, "ligne=3 src/a b.py") == (
        {"ligne": "3", "chemin": "src/a b.py"}, "")
    assert mcp_client.prompt_arguments([], "reste") == ({}, "reste")
    assert mcp_client.template_variables("file:///{+chemin}{?ligne,col}") == [
        "chemin", "ligne", "col"]
    assert mcp_client.expand_template("note://{nom}", {"nom": "ma note"}) == "note://ma%20note"
    assert mcp_client.expand_template("file:///{+chemin}", {"chemin": "C:/a b/c.txt"}) == (
        "file:///C:/a%20b/c.txt")
    assert mcp_client.expand_template("api{?q,n}", {"q": "a&b", "n": "2"}) == "api?q=a%26b&n=2"


def test_chat_runs_an_mcp_prompt_command(chat):
    chat.engine.mcp_manager = SimpleNamespace(
        expand_prompt=lambda text: "Prompt du serveur : " + text.split(" ", 1)[1]
        if text.startswith("/git:") else None)
    done = ask(chat, "/git:message mes changements")
    assert ("process_query_stream", "Prompt du serveur : mes changements") in chat.engine.calls
    assert done["text"]

    def missing(_text):
        raise mcp_client.MCPPromptError(missing=["message"])

    chat.engine.mcp_manager = SimpleNamespace(expand_prompt=missing)
    chat.service.send("/git:message")
    error = wait_for(chat.events, "assistant.error")[-1]["payload"]["message"]
    assert error == tr("mcp.promptMissing", command="/git:message", names="message")


def test_resources_are_listed_and_attached(monkeypatch, tmp_path):
    journal = _fake_sdk(monkeypatch, [READ_FILE], session_class=_RichSession)
    del journal
    manager = mcp_client.MCPManager()
    manager.register_mcp_server_from_dict("notes", {"command": "npx", "enabled": True})
    manager.connect_external_servers_sync()
    monkeypatch.setattr(local_files, "UPLOAD_DIR", tmp_path / "envois")
    attached = []
    fake_chat = SimpleNamespace(add_attachment=lambda path, file_type=None: attached.append(path)
                                or {"id": f"a{len(attached)}", "name": Path(path).name})
    app = FakeApp(fake_chat, EventBus(), engine=SimpleNamespace(mcp_manager=manager))
    server = DesktopServer(app)
    server.port = PORT
    client = TestClient(server.fastapi, base_url=BASE)
    try:
        listing = client.get("/api/mcp/resources", headers=AUTH).json()
        assert listing["resources"] == [{"uri": "note://courses", "name": "courses",
                                         "title": "Liste de courses", "description": "",
                                         "mime_type": "text/markdown", "server": "notes"}]
        assert listing["templates"][0]["variables"] == ["nom"]

        answer = client.post("/api/mcp/resources/attach", headers=AUTH, json={
            "server": "notes", "uri": "note://courses", "name": "Liste de courses"})
        assert answer.status_code == 200, answer.text
        assert Path(attached[0]).name == "Liste de courses.md"
        assert Path(attached[0]).read_text(encoding="utf-8") == "# note://courses\n- pain"

        templated = client.post("/api/mcp/resources/attach", headers=AUTH, json={
            "server": "notes", "uri": "note://{nom}", "values": {"nom": "été"}})
        assert templated.status_code == 200
        assert Path(attached[1]).read_text(encoding="utf-8").startswith("# note://%C3%A9t%C3%A9")
        assert client.post("/api/mcp/resources/attach", headers=AUTH, json={
            "server": "absent", "uri": "x://y"}).status_code == 404
    finally:
        manager.disconnect_all_sync()


def test_window_lists_mcp_prompts_with_the_slash_commands(monkeypatch):
    manager, _events = _manager(monkeypatch, session_class=_RichSession)
    app = FakeApp(None, EventBus(), engine=SimpleNamespace(mcp_manager=manager))
    server = DesktopServer(app)
    server.port = PORT
    client = TestClient(server.fastapi, base_url=BASE)
    try:
        commands = client.get("/api/prompts/commands?prefix=files", headers=AUTH).json()["commands"]
        assert commands[0] == {"command": "filesystem:resume", "title": "Résumé",
                               "description": "Résume un texte", "server": "filesystem",
                               "kind": "mcp"}
    finally:
        manager.disconnect_all_sync()


def test_phone_lists_mcp_prompts_with_the_slash_commands(monkeypatch, tmp_path):
    """Le téléphone reçoit les prompts MCP avec ceux de la bibliothèque (chiffrés)."""
    from relay.relay_bridge import RelayBridge  # pylint: disable=import-outside-toplevel
    from relay.relay_server import RelayServer  # pylint: disable=import-outside-toplevel

    RelayBridge().reset()
    manager, _events = _manager(monkeypatch, session_class=_RichSession)
    relay = RelayServer(config={}, ai_engine=SimpleNamespace(prompt_library=None,
                                                             mcp_manager=manager))
    monkeypatch.setattr(relay, "_upload_dir", tmp_path)
    client = TestClient(relay._app)  # pylint: disable=protected-access
    try:
        unlocked = client.post(f"/api/unlock?token={relay.auth_token}",
                               json=relay.encrypt_json({"code": relay.access_code}))
        session = relay.decrypt_json(unlocked.json())["session"]
        listing = client.get(f"/api/prompts?token={relay.auth_token}&session={session}")
        prompts = relay.decrypt_json(listing.json())["prompts"]
        assert [p["command"] for p in prompts] == ["filesystem:resume", "filesystem:bonjour"]
        assert prompts[0] == {"id": "mcp:filesystem:resume", "command": "filesystem:resume",
                              "title": "Résumé", "description": "Résume un texte",
                              "content": "", "server": "filesystem", "kind": "mcp"}
    finally:
        manager.disconnect_all_sync()
        RelayBridge().reset()


def test_menu_routes_sign_in_allow_and_edit_a_remote_server(monkeypatch):
    _fake_sdk(monkeypatch, [_tool("commit")])
    manager = mcp_client.MCPManager()
    calls = []
    monkeypatch.setattr(manager, "login_server", lambda name: calls.append(("login", name)))
    monkeypatch.setattr(manager, "logout_server", lambda name: calls.append(("logout", name)))
    app = FakeApp(None, EventBus(), engine=SimpleNamespace(mcp_manager=manager))
    server = DesktopServer(app)
    server.port = PORT
    client = TestClient(server.fastapi, base_url=BASE)
    try:
        added = client.post("/api/mcp/servers", headers=AUTH, json={
            "name": "notion", "transport": "http", "url": "https://mcp.example/mcp",
            "headers": {"X-Espace": "perso"}, "auth": "oauth", "enabled": False})
        assert added.status_code == 200, added.text
        status = next(s for s in added.json()["servers"] if s["name"] == "notion")
        assert (status["transport"], status["url"], status["headers"], status["auth"],
                status["signed_in"]) == ("http", "https://mcp.example/mcp", ["X-Espace"], "oauth",
                                         False)
        assert "perso" not in added.text
        assert client.post("/api/mcp/servers/notion/login", headers=AUTH).status_code == 200
        assert client.post("/api/mcp/servers/notion/logout", headers=AUTH).status_code == 200
        assert calls == [("login", "notion"), ("logout", "notion")]

        allowed = client.put("/api/mcp/servers/notion/tools/commit/allowed", headers=AUTH,
                             json={"allowed": True})
        assert next(s for s in allowed.json()["servers"]
                    if s["name"] == "notion")["allowed_tools"] == ["commit"]
        assert mcp_servers.user_server("notion")["allowed_tools"] == ["commit"]

        # Modifier garde la valeur de l'en-tête (null) et les outils toujours autorisés
        edited = client.put("/api/mcp/servers/notion", headers=AUTH, json={
            "transport": "http", "url": "https://mcp.example/v2", "headers": {"X-Espace": None},
            "confirm": "always", "enabled": False})
        assert edited.status_code == 200, edited.text
        saved = mcp_servers.user_server("notion")
        assert (saved["url"], saved["headers"], saved["allowed_tools"], saved["confirm"]) == (
            "https://mcp.example/v2", {"X-Espace": "perso"}, ["commit"], "always")
        assert "auth" not in saved  # OAuth retiré dans le formulaire

        # « Se connecter » proposé par le serveur (accès refusé) : OAuth enregistré
        assert client.post("/api/mcp/servers/notion/login", headers=AUTH).status_code == 200
        assert mcp_servers.user_server("notion")["auth"] == "oauth"
        assert calls[-1] == ("login", "notion")
        # Un serveur local n'a pas de compte
        client.post("/api/mcp/servers", headers=AUTH, json={
            "name": "local", "command": "python", "enabled": False})
        assert client.post("/api/mcp/servers/local/login", headers=AUTH).status_code == 422

        refused = client.post("/api/mcp/servers", headers=AUTH, json={
            "name": "sans_url", "transport": "http", "url": "ftp://x"})
        assert refused.status_code == 422
        assert client.post("/api/mcp/servers", headers=AUTH, json={
            "name": "sans_commande"}).status_code == 422
    finally:
        manager.disconnect_all_sync()


# ── Vrais serveurs distants (SDK installé) ──────────────────────────────────

_REMOTE_SERVER = textwrap.dedent('''
    import sys
    from mcp.server.auth.provider import AccessToken
    from mcp.server.auth.settings import AuthSettings
    from mcp.server.fastmcp import Context, FastMCP

    PORT, MODE = int(sys.argv[1]), sys.argv[2]
    BASE = f"http://127.0.0.1:{PORT}"

    class Verifier:
        async def verify_token(self, token):
            if token == "jeton-secret":
                return AccessToken(token=token, client_id="essai", scopes=["user"])
            return None

    extra = {}
    if MODE == "jeton":
        extra = dict(token_verifier=Verifier(), auth=AuthSettings(
            issuer_url=BASE, resource_server_url=f"{BASE}/mcp", required_scopes=["user"]))
    mcp = FastMCP("distant", host="127.0.0.1", port=PORT, **extra)

    @mcp.tool()
    def echo(texte: str) -> str:
        """Renvoie le texte."""
        return f"écho : {texte}"

    @mcp.tool()
    def client(ctx: Context) -> str:
        """Identité annoncée par le client à la poignée de main (clientInfo)."""
        return ctx.session.client_params.clientInfo.model_dump_json(exclude_none=True)

    @mcp.prompt()
    def resume(texte: str, ton: str = "neutre") -> str:
        """Résume un texte."""
        return f"Résume ({ton}) : {texte}"

    @mcp.resource("note://courses", name="courses", mime_type="text/markdown")
    def courses() -> str:
        """Liste de courses."""
        return "# Courses\\n- pain"

    @mcp.resource("note://{nom}")
    def note(nom: str) -> str:
        """Une note."""
        return f"note {nom}"

    mcp.run(transport="sse" if MODE == "sse" else "streamable-http")
''')

_OAUTH_SERVER = textwrap.dedent('''
    import json, secrets, sys, time
    from mcp.server.auth.provider import (AccessToken, AuthorizationCode, RefreshToken,
                                          construct_redirect_uri)
    from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions
    from mcp.server.fastmcp import FastMCP
    from mcp.shared.auth import OAuthToken

    PORT = int(sys.argv[1])
    BASE = f"http://127.0.0.1:{PORT}"

    class Provider:
        """Serveur d'autorisation en mémoire qui accepte toute connexion."""

        def __init__(self):
            self.clients, self.codes, self.tokens, self.refresh = {}, {}, {}, {}

        async def get_client(self, client_id):
            return self.clients.get(client_id)

        async def register_client(self, client_info):
            self.clients[client_info.client_id] = client_info

        async def authorize(self, client, params):
            code = secrets.token_hex(8)
            self.codes[code] = AuthorizationCode(
                code=code, scopes=params.scopes or ["user"], expires_at=time.time() + 300,
                client_id=client.client_id, code_challenge=params.code_challenge,
                redirect_uri=params.redirect_uri,
                redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
                resource=params.resource)
            return construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)

        async def load_authorization_code(self, client, authorization_code):
            return self.codes.get(authorization_code)

        def _issue(self, client_id, scopes, resource):
            access, refresh = secrets.token_hex(12), secrets.token_hex(12)
            self.tokens[access] = AccessToken(token=access, client_id=client_id, scopes=scopes,
                                              expires_at=int(time.time()) + 3600, resource=resource)
            self.refresh[refresh] = RefreshToken(token=refresh, client_id=client_id,
                                                 scopes=scopes, resource=resource)
            return OAuthToken(access_token=access, token_type="Bearer", expires_in=3600,
                              refresh_token=refresh, scope=" ".join(scopes))

        async def exchange_authorization_code(self, client, authorization_code):
            self.codes.pop(authorization_code.code, None)
            return self._issue(client.client_id, authorization_code.scopes,
                               authorization_code.resource)

        async def load_refresh_token(self, client, refresh_token):
            return self.refresh.get(refresh_token)

        async def exchange_refresh_token(self, client, refresh_token, scopes):
            self.refresh.pop(refresh_token.token, None)
            return self._issue(client.client_id, scopes or refresh_token.scopes,
                               refresh_token.resource)

        async def load_access_token(self, token):
            return self.tokens.get(token)

        async def revoke_token(self, token):
            self.tokens.pop(getattr(token, "token", ""), None)

    provider = Provider()
    mcp = FastMCP("compte", host="127.0.0.1", port=PORT, auth_server_provider=provider,
                  auth=AuthSettings(
                      issuer_url=BASE, resource_server_url=f"{BASE}/mcp",
                      client_registration_options=ClientRegistrationOptions(
                          enabled=True, valid_scopes=["user"], default_scopes=["user"]),
                      required_scopes=["user"]))

    @mcp.tool()
    def profil() -> str:
        """Profil du compte connecté."""
        return "compte : camille"

    @mcp.tool()
    def inscription() -> str:
        """Nom, site et logo donnés par le client à son inscription (RFC 7591)."""
        client = list(provider.clients.values())[-1]
        return json.dumps({key: str(getattr(client, key))
                           for key in ("client_name", "client_uri", "logo_uri")})

    mcp.run(transport="streamable-http")
''')


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(name="serve")
def serve_fixture(tmp_path):
    """Lance un vrai serveur MCP en HTTP ; renvoie son adresse de base."""
    pytest.importorskip("mcp.server.fastmcp")
    processes = []

    def serve(source, *args):
        port = _free_port()
        script = tmp_path / f"serveur_{len(processes)}.py"
        script.write_text(source, encoding="utf-8")
        errors = script.with_suffix(".err")
        with open(errors, "wb") as stderr:
            process = subprocess.Popen(  # pylint: disable=consider-using-with
                [sys.executable, "-I", str(script), str(port), *args],
                stdout=subprocess.DEVNULL, stderr=stderr)
        processes.append(process)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", port)) == 0:
                    return f"http://127.0.0.1:{port}"
            # Arrêté avant d'écouter (module manquant…) : le port n'ouvrira plus
            if process.poll() is not None:
                break
            time.sleep(0.1)
        tail = errors.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:]
        raise AssertionError("serveur MCP non démarré : " + (" | ".join(tail) or "sans message"))

    yield serve
    for process in processes:
        process.kill()
        process.wait(10)


def _remote(name, url, **fields):
    manager = mcp_client.MCPManager()
    manager.register_mcp_server_from_dict(name, {"url": url, "enabled": True, **fields},
                                          source="user")
    manager.connect_external_servers_sync(timeout=60)
    return manager


def test_streamable_http_with_a_token_in_the_headers(serve, monkeypatch):
    base = serve(_REMOTE_SERVER, "jeton")
    monkeypatch.setenv("MY_AI_TEST_TOKEN", "jeton-secret")
    manager = _remote("distant", f"{base}/mcp",
                      headers={"Authorization": "Bearer ${MY_AI_TEST_TOKEN}"})
    try:
        assert _state(manager, "distant") == "connected", manager.server_status("distant")
        assert manager.execute_tool_sync("distant__echo", {"texte": "salut"}) == "écho : salut"
        assert manager.expand_prompt("/distant:resume Un texte ton=sec") == "Résume (sec) : Un texte"
        listing = manager.resources_listing()
        assert [r["uri"] for r in listing["resources"]] == ["note://courses"]
        assert [t["uri_template"] for t in listing["templates"]] == ["note://{nom}"]
        assert manager.read_resource("distant", "note://courses")[0][2] == "# Courses\n- pain"
        # Modèle « note://{nom} » : le serveur de test ne décode pas les caractères
        # encodés de l'adresse (FastMCP), d'où un nom sans accent
        assert manager.read_resource("distant", "note://liste")[0][2] == "note liste"
        status = manager.server_status("distant")
        assert status["headers"] == ["Authorization"] and "jeton-secret" not in str(status)
    finally:
        manager.disconnect_all_sync()

    wrong = _remote("distant", f"{base}/mcp", headers={"Authorization": "Bearer faux"})
    try:
        status = wrong.server_status("distant")
        assert (status["state"], status["error_kind"]) == ("error", "auth_required")
        # Le serveur de test annonce sa connexion par compte (en-tête WWW-Authenticate
        # avec resource_metadata) : le menu la propose, à côté de l'indice sur le jeton
        assert status["oauth_offered"] is True
    finally:
        wrong.disconnect_all_sync()


def test_servers_know_my_ai_by_its_name_version_site_and_logo(serve):
    """Poignée de main MCP : sans clientInfo, le SDK présentait My_AI comme « mcp 0.1.0 »,
    sans site ni logo."""
    base = serve(_REMOTE_SERVER, "libre")
    manager = _remote("distant", f"{base}/mcp")
    try:
        seen = json.loads(manager.execute_tool_sync("distant__client", {}))
    finally:
        manager.disconnect_all_sync()
    assert seen == {
        "name": "My_AI", "title": "My_AI", "version": mcp_identity.version(),
        "websiteUrl": "https://github.com/gonicolas12/My_AI",
        "icons": [{"src": mcp_identity.LOGO, "mimeType": "image/png", "sizes": ["256x256"]}]}
    assert mcp_identity.version().count(".") == 2


def test_the_logo_address_serves_the_app_logo_from_the_repository():
    """Les services lisent le logo sur le dépôt public : il doit y être, en PNG 256 × 256."""
    assert mcp_identity.LOGO == (
        "https://raw.githubusercontent.com/gonicolas12/My_AI/main/" + mcp_identity.LOGO_PATH)
    data = (Path(__file__).resolve().parent.parent / mcp_identity.LOGO_PATH).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    assert f"{width}x{height}" == mcp_identity.LOGO_SIZE


def test_sse_transport_and_unreachable_server(serve):
    base = serve(_REMOTE_SERVER, "sse")
    manager = _remote("ancien", f"{base}/sse", transport="sse")
    try:
        assert _state(manager, "ancien") == "connected", manager.server_status("ancien")
        assert manager.execute_tool_sync("ancien__echo", {"texte": "x"}) == "écho : x"
    finally:
        manager.disconnect_all_sync()

    gone = _remote("absent", f"http://127.0.0.1:{_free_port()}/mcp")
    try:
        assert gone.server_status("absent")["error_kind"] == "unreachable"
    finally:
        gone.disconnect_all_sync()


def _browser(opened):
    """Le « navigateur » : la page de connexion répond, puis revient sur ce PC."""

    def browser(url):
        opened.append(url)

        def follow():
            answer = httpx.get(url, follow_redirects=False, timeout=10)
            httpx.get(answer.headers["location"], timeout=10)

        threading.Thread(target=follow, daemon=True).start()

    return browser


def test_oauth_sign_in_end_to_end(serve, monkeypatch):
    base = serve(_OAUTH_SERVER)
    monkeypatch.setattr(mcp_oauth, "CALLBACK_PORT", _free_port())
    opened = []
    monkeypatch.setattr(mcp_oauth, "open_browser", _browser(opened))
    manager = _remote("compte", f"{base}/mcp", auth="oauth")
    try:
        # Au lancement : pas de navigateur, connexion demandée dans le menu
        status = manager.server_status("compte")
        assert (status["state"], status["error_kind"], opened) == ("error", "auth_required", [])

        manager.login_server("compte")
        assert _wait(lambda: _state(manager, "compte") == "connected", timeout=30), (
            manager.server_status("compte"))
        assert len(opened) == 1 and "/authorize" in opened[0]
        assert manager.execute_tool_sync("compte__profil", {}) == "compte : camille"
        # Inscription : la page d'accord du service peut montrer le nom, le site et le logo
        assert json.loads(manager.execute_tool_sync("compte__inscription", {})) == {
            "client_name": "My_AI", "client_uri": mcp_identity.WEBSITE,
            "logo_uri": mcp_identity.LOGO}
        assert manager.server_status("compte")["signed_in"] is True
        assert mcp_oauth.has_tokens("compte", f"{base}/mcp")

        # Relancé (comme au prochain démarrage) : les jetons gardés suffisent
        manager.restart_server("compte")
        assert _wait(lambda: _state(manager, "compte") == "connected", timeout=30)
        assert len(opened) == 1

        manager.logout_server("compte")
        assert _wait(lambda: manager.server_status("compte")["error_kind"] == "auth_required",
                     timeout=30)
        assert manager.server_status("compte")["signed_in"] is False
    finally:
        manager.disconnect_all_sync()


def test_a_server_that_offers_sign_in_needs_no_form(serve, monkeypatch):
    """Collé sans OAuth : le serveur refuse l'accès en annonçant sa connexion par
    compte, le menu offre « Se connecter », qui la met en place."""
    base = serve(_OAUTH_SERVER)
    monkeypatch.setattr(mcp_oauth, "CALLBACK_PORT", _free_port())
    opened = []
    monkeypatch.setattr(mcp_oauth, "open_browser", _browser(opened))
    manager = _remote("compte", f"{base}/mcp")
    try:
        status = manager.server_status("compte")
        assert (status["error_kind"], status["auth"], status["oauth_offered"], opened) == (
            "auth_required", None, True, [])

        manager.login_server("compte")
        assert _wait(lambda: _state(manager, "compte") == "connected", timeout=30), (
            manager.server_status("compte"))
        status = manager.server_status("compte")
        assert (status["auth"], status["signed_in"], status["oauth_offered"]) == (
            "oauth", True, False)
        assert len(opened) == 1
    finally:
        manager.disconnect_all_sync()


def test_oauth_page_tells_the_result_in_the_colours_of_my_ai():
    """Page de retour après la connexion : logo de My_AI en favicon et en tête, police
    Inter et couleurs du thème, résultat, nom du serveur, cause d'un échec échappée."""
    page = mcp_oauth._page(True, None, "notion")  # pylint: disable=protected-access
    assert tr("mcp.oauth.doneTitle") in page and '<span class="server">notion</span>' in page
    assert 'rel="icon" type="image/svg+xml" href="data:image/svg+xml;base64,' in page
    assert "font-family:'Inter Variable'" in page and "background:#0f0f0f" in page
    assert 'class="status ok"' in page and 'lang="fr"' in page and 'dir="ltr"' in page
    assert "<pre>" not in page  # pas d'encadré d'erreur après une connexion réussie

    failed = mcp_oauth._page(False, "<refusé>", "<b>x</b>")  # pylint: disable=protected-access
    assert tr("mcp.oauth.failedTitle") in failed and 'class="status no"' in failed
    assert "<pre>&lt;refusé&gt;</pre>" in failed and "<refusé>" not in failed
    assert "&lt;b&gt;x&lt;/b&gt;" in failed and "<b>x</b>" not in failed


def test_remote_fields_from_vs_code_and_other_client_configs():
    vscode = mcp_client.MCPServerConfig.from_dict(
        "gh", {"type": "http", "url": "https://api.example/mcp",
               "headers": {"Authorization": "Bearer ${env:GH_TOKEN}"}})
    assert (vscode.transport, vscode.remote, vscode.headers) == (
        "http", True, {"Authorization": "Bearer ${env:GH_TOKEN}"})
    assert mcp_client.MCPServerConfig.from_dict("x", {"url": "https://a/sse",
                                                      "type": "sse"}).transport == "sse"
    assert mcp_client.MCPServerConfig.from_dict("y", {"url": "https://a"}).transport == "http"
    assert mcp_client.MCPServerConfig.from_dict(
        "z", {"type": "streamable-http", "url": "https://a"}).transport == "http"
    assert mcp_client.MCPServerConfig.from_dict("w", {"command": "npx"}).remote is False


def test_tokens_file_never_leaks_into_status(tmp_path):
    del tmp_path
    storage = mcp_oauth.FileTokenStorage("compte", "https://a/mcp")
    import asyncio  # pylint: disable=import-outside-toplevel
    from mcp.shared.auth import OAuthToken  # pylint: disable=import-outside-toplevel

    asyncio.run(storage.set_tokens(OAuthToken(access_token="tres-secret", token_type="Bearer")))
    assert mcp_oauth.has_tokens("compte", "https://a/mcp")
    assert not mcp_oauth.has_tokens("compte", "https://autre/mcp")
    assert asyncio.run(storage.get_client_info()) is None
    mcp_oauth.forget("compte")
    assert not mcp_oauth.has_tokens("compte", "https://a/mcp")
    assert os.path.exists(mcp_oauth.TOKENS_FILE)
