"""
Tests du client MCP (core/mcp_client.py) face aux deux versions du SDK.

Depuis la 2.0.0 (juillet 2026), « pip install mcp » installe le SDK 2.x, dont
les outils n'ont plus que ``input_schema`` : lire ``t.inputSchema`` levait
AttributeError, que connect() avalait (« Connexion échouée ») pour chaque
serveur MCP activé.

Dans l'appli, la connexion passait par asyncio.run : la boucle se fermait dès
la connexion faite, le serveur était arrêté et chaque appel d'outil échouait.
La session simulée ici se comporte comme la vraie (anyio) : elle ne sert que
dans sa boucle et se referme dans la tâche qui l'a ouverte. Le transport stdio
et la session sont simulés, sauf dans test_real_server_end_to_end, qui lance
un vrai petit serveur MCP en Python.

Audit du 02/12/2026 : pas de délai ni de Stop sur un appel en cours, erreur du
serveur (isError) comptée comme une réussite, image envoyée en base64 au
modèle (480 700 caractères pour 400 x 300), outils d'un serveur arrêté
toujours proposés, ${VAR} jamais remplacé.
"""

import asyncio
import base64
import contextlib
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from packaging.requirements import Requirement

from core import chat_orchestrator, chat_service, mcp_client, mcp_servers
from core.i18n import tr

SCHEMA = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}
EMPTY = {"type": "object", "properties": {}}
READ_FILE = SimpleNamespace(name="read_file", description="Lit un fichier", input_schema=SCHEMA)
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


class _FakeTransport:
    """stdio_client simulé : « lance » le serveur et l'arrête en sortant."""

    def __init__(self, events):
        self.events = events
        self.task = None

    async def __aenter__(self):
        self.task = asyncio.current_task()
        self.events.append("serveur lancé")
        return ("lecture", "écriture")

    async def __aexit__(self, *exc):
        assert asyncio.current_task() is self.task, "transport refermé dans une autre tâche"
        self.events.append("serveur arrêté")
        return False


class _FakeSession:
    """ClientSession simulée, liée comme la vraie à sa boucle et à sa tâche."""

    def __init__(self, tools, events):
        self._tools = tools
        self.events = events
        self.loop = None
        self.task = None
        self.dead = False

    async def __aenter__(self):
        self.loop = asyncio.get_running_loop()
        self.task = asyncio.current_task()
        self.events.append("session ouverte")
        return self

    async def __aexit__(self, *exc):
        assert asyncio.current_task() is self.task, "session refermée dans une autre tâche"
        self.events.append("session fermée")
        return False

    async def initialize(self):
        return None

    async def list_tools(self, *_args, **_kwargs):
        return SimpleNamespace(tools=self._tools)

    async def send_ping(self):
        if self.dead:
            raise ConnectionError("serveur arrêté")

    async def call_tool(self, name, arguments, **_kwargs):
        if asyncio.get_running_loop() is not self.loop:
            raise RuntimeError("session utilisée hors de sa boucle")
        return SimpleNamespace(content=[SimpleNamespace(text=f"{name} {arguments['path']}")])


class _Journal(list):
    """Journal des lancements et fermetures, avec les paramètres de chaque lancement."""

    params: list


def _fake_sdk(monkeypatch, tools, session_class=_FakeSession, sessions=None):
    """Remplace le SDK MCP par le transport et la session simulés ; renvoie le journal."""
    events = _Journal()
    params = []

    def session(_read, _write, **_kwargs):
        created = session_class(tools, events)
        if sessions is not None:
            sessions.append(created)
        return created

    # raising=False : ces noms n'existent pas dans le module si le SDK est absent
    monkeypatch.setattr(mcp_client, "MCP_SDK_AVAILABLE", True)
    monkeypatch.setattr(mcp_client, "AsyncExitStack", contextlib.AsyncExitStack, raising=False)
    monkeypatch.setattr(mcp_client, "StdioServerParameters",
                        lambda **kw: params.append(kw) or SimpleNamespace(**kw), raising=False)
    monkeypatch.setattr(mcp_client, "stdio_client",
                        lambda _params, **_kw: _FakeTransport(events), raising=False)
    monkeypatch.setattr(mcp_client, "ClientSession", session, raising=False)
    events.params = params
    return events


def _connect(monkeypatch, tools):
    """Connecte puis déconnecte un serveur « filesystem » simulé qui expose ces outils."""
    _fake_sdk(monkeypatch, tools)
    conn = mcp_client._MCPServerConnection(  # pylint: disable=protected-access
        mcp_client.MCPServerConfig(name="filesystem", command="npx")
    )

    async def scenario():
        connected = await conn.connect()
        await conn.disconnect()
        return connected

    assert asyncio.run(scenario()) is True
    return conn


def _wait(condition, timeout=10.0):
    """Attend qu'une condition devienne vraie (états changés dans le fil des serveurs)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


def _manager(monkeypatch, session_class=_FakeSession, tools=(READ_FILE,), sessions=None,
             **server):
    """Gestionnaire avec un serveur « filesystem » simulé, connecté ; renvoie aussi le journal."""
    events = _fake_sdk(monkeypatch, list(tools), session_class=session_class, sessions=sessions)
    manager = mcp_client.MCPManager()
    manager.register_mcp_server_from_dict(
        "filesystem", {"command": "npx", "args": ["serveur"], "enabled": True, **server})
    manager.connect_external_servers_sync()
    return manager, events


def _state(manager, name="filesystem"):
    return manager.server_status(name)["state"]


# ── Versions du SDK ─────────────────────────────────────────────────────────

def test_sdk_2x_tool_with_input_schema_only(monkeypatch):
    conn = _connect(monkeypatch, [READ_FILE])
    assert [(t.name, t.description, t.parameters) for t in conn.tools] == [
        ("filesystem__read_file", "Lit un fichier", SCHEMA)
    ]


def test_sdk_1x_tool_with_camel_case_input_schema(monkeypatch):
    tool = SimpleNamespace(name="read_file", description="Lit un fichier", inputSchema=SCHEMA)
    conn = _connect(monkeypatch, [tool])
    assert conn.tools[0].parameters == SCHEMA


def test_tool_without_schema_or_description(monkeypatch):
    conn = _connect(monkeypatch, [SimpleNamespace(name="ping", description=None, input_schema=None)])
    assert (conn.tools[0].description, conn.tools[0].parameters) == ("", EMPTY)


def test_installed_sdk_tool_parsed_from_server_json():
    # Le serveur envoie toujours « inputSchema » (JSON-RPC) ; le SDK installé,
    # 1.x ou 2.x, en fait l'objet que lit connect()
    types = pytest.importorskip("mcp.types")
    tool = types.Tool.model_validate({"name": "read_file", "inputSchema": SCHEMA})
    assert mcp_client._input_schema(tool) == SCHEMA  # pylint: disable=protected-access


def test_requirements_keep_sdk_1x_with_security_fixes():
    text = (Path(__file__).resolve().parent.parent / "requirements.txt").read_text(encoding="utf-8")
    lines = [line.split("#")[0].strip() for line in text.splitlines()]
    (mcp_line,) = [line for line in lines if line and Requirement(line).name == "mcp"]
    specifier = Requirement(mcp_line).specifier
    # 1.30.0 corrige GHSA-rwrf-2pqf-9j8j ; la 2.x attend la migration du client
    assert specifier.contains("1.30.0")
    assert not specifier.contains("1.29.1")
    assert not specifier.contains("2.0.0")


# ── Vie de la connexion ─────────────────────────────────────────────────────

def test_app_path_keeps_the_server_alive_between_calls(monkeypatch):
    events = _fake_sdk(monkeypatch, [READ_FILE])
    manager = mcp_client.MCPManager()
    manager.register_mcp_server_from_dict(
        "filesystem", {"command": "npx", "args": ["serveur"], "enabled": True}
    )
    # Comme core/ai_engine.py : connexion depuis un fil, appels depuis un autre
    thread = threading.Thread(target=manager.connect_external_servers_sync)
    thread.start()
    thread.join(10)
    assert manager.execute_tool_sync("filesystem__read_file", {"path": "a.txt"}) == "read_file a.txt"
    assert manager.execute_tool_sync("filesystem__read_file", {"path": "b.txt"}) == "read_file b.txt"
    assert events == ["serveur lancé", "session ouverte"]

    manager.disconnect_all_sync()
    assert events == ["serveur lancé", "session ouverte", "session fermée", "serveur arrêté"]


def test_without_server_no_loop_is_started():
    """Aucun serveur activé : ni boucle asyncio ni fil « mcp-servers » à arrêter."""
    manager = mcp_client.MCPManager()
    manager.register_mcp_server_from_dict("filesystem", {"command": "npx", "enabled": False})
    before = set(threading.enumerate())

    manager.connect_external_servers_sync()

    assert manager._loop is None  # pylint: disable=protected-access
    assert not [t for t in set(threading.enumerate()) - before if t.name == "mcp-servers"]
    assert _state(manager) == "disabled"
    manager.disconnect_all_sync()  # sans effet


def test_failed_connection_stops_the_server(monkeypatch, capsys):
    class _IncompatibleSession(_FakeSession):
        async def initialize(self):
            raise RuntimeError("protocole incompatible")

    events = _fake_sdk(monkeypatch, [READ_FILE], session_class=_IncompatibleSession)
    conn = mcp_client._MCPServerConnection(  # pylint: disable=protected-access
        mcp_client.MCPServerConfig(name="filesystem", command="npx")
    )
    assert asyncio.run(conn.connect()) is False
    # Le processus du serveur ne reste pas en vie derrière un échec
    assert events == ["serveur lancé", "session ouverte", "session fermée", "serveur arrêté"]
    assert "Connexion échouée 'filesystem': protocole incompatible" in capsys.readouterr().out
    assert (conn.state, conn.error_kind, conn.error) == (
        "error", "connection_failed", "protocole incompatible")


def test_tools_are_listed_page_after_page(monkeypatch):
    second = SimpleNamespace(name="write_file", description="Écrit", input_schema=SCHEMA)

    class _PagedSession(_FakeSession):
        async def list_tools(self, *args, **kwargs):
            if args or kwargs.get("params") is not None:
                return SimpleNamespace(tools=[second], nextCursor=None)
            return SimpleNamespace(tools=[READ_FILE], nextCursor="page-2")

    _fake_sdk(monkeypatch, [], session_class=_PagedSession)
    conn = mcp_client._MCPServerConnection(  # pylint: disable=protected-access
        mcp_client.MCPServerConfig(name="filesystem", command="npx"))

    async def scenario():
        assert await conn.connect()
        await conn.disconnect()

    asyncio.run(scenario())
    assert [tool.name for tool in conn.tools] == ["filesystem__read_file", "filesystem__write_file"]


# ── Résultats rendus au modèle ──────────────────────────────────────────────

def _result_session(result):
    class _Session(_FakeSession):
        async def call_tool(self, name, arguments, **_kwargs):
            return result
    return _Session


def test_server_error_counts_as_a_failure(monkeypatch):
    result = SimpleNamespace(isError=True, content=[
        SimpleNamespace(type="text", text="Error executing tool read_file: Access denied")])
    manager, _events = _manager(monkeypatch, session_class=_result_session(result))
    text = manager.execute_tool_sync("filesystem__read_file", {"path": "a"})
    manager.disconnect_all_sync()

    assert text == ("[Error from MCP server 'filesystem'] "
                    "Error executing tool read_file: Access denied")
    # La ligne d'outil de la fenêtre et la boucle d'outils y voient un échec
    # pylint: disable=protected-access
    assert chat_service._tool_summary("filesystem__read_file", text)["ok"] is False
    assert chat_orchestrator._tool_failed("filesystem__read_file", text)


def test_image_is_saved_and_only_its_path_reaches_the_model(monkeypatch):
    result = SimpleNamespace(content=[
        SimpleNamespace(type="text", text="Couverture :"),
        SimpleNamespace(type="image", data=base64.b64encode(PNG).decode(), mimeType="image/png"),
    ])
    manager, _events = _manager(monkeypatch, session_class=_result_session(result))
    text = manager.execute_tool_sync("filesystem__read_file", {"path": "a"})
    manager.disconnect_all_sync()

    first, second = text.split("\n")
    assert first == "Couverture :"
    assert second.startswith("[Image saved: ") and second.endswith(".png]")
    saved = Path(second[len("[Image saved: "):-1])
    assert saved.read_bytes() == PNG
    assert saved.parent == mcp_client.OUTPUT_DIR.resolve()


def test_long_result_is_cut_for_the_model(monkeypatch):
    long_text = "x" * (mcp_client.MAX_RESULT_CHARS * 3)
    result = SimpleNamespace(content=[SimpleNamespace(type="text", text=long_text)])
    manager, _events = _manager(monkeypatch, session_class=_result_session(result))
    text = manager.execute_tool_sync("filesystem__read_file", {"path": "a"})
    manager.disconnect_all_sync()

    assert len(text) < mcp_client.MAX_RESULT_CHARS + 200
    assert text.endswith(f"[… result truncated: {len(long_text)} characters, "
                         f"{mcp_client.MAX_RESULT_CHARS} kept]")


def test_structured_content_without_text(monkeypatch):
    result = SimpleNamespace(content=[], structuredContent={"stock": 3, "rayon": "C"})
    manager, _events = _manager(monkeypatch, session_class=_result_session(result))
    text = manager.execute_tool_sync("filesystem__read_file", {"path": "a"})
    manager.disconnect_all_sync()
    assert text == '{"stock": 3, "rayon": "C"}'


# ── Délai et Stop ───────────────────────────────────────────────────────────

class _SlowSession(_FakeSession):
    """Appel qui ne finit pas : dépasse son délai comme le SDK, ou attend son annulation."""

    cancelled = None

    async def call_tool(self, name, arguments, read_timeout_seconds=None, **_kwargs):
        try:
            await asyncio.sleep(read_timeout_seconds.total_seconds())
        except asyncio.CancelledError:
            type(self).cancelled.set()
            raise
        raise RuntimeError("Timed out while waiting for response to ClientRequest. "
                           f"Waited {read_timeout_seconds.total_seconds()} seconds.")


def test_call_gives_up_after_the_server_timeout(monkeypatch):
    _SlowSession.cancelled = threading.Event()
    manager, _events = _manager(monkeypatch, session_class=_SlowSession, timeout=1)
    began = time.monotonic()
    text = manager.execute_tool_sync("filesystem__read_file", {"path": "a"})
    elapsed = time.monotonic() - began
    manager.disconnect_all_sync()

    assert text == "[Error from MCP server 'filesystem'] pas de réponse en 1 s"
    assert 0.9 < elapsed < 5


def test_stop_abandons_a_call_in_flight(monkeypatch):
    _SlowSession.cancelled = threading.Event()
    manager, _events = _manager(monkeypatch, session_class=_SlowSession, timeout=60)
    began = time.monotonic()
    with mcp_client.interruptible(lambda: time.monotonic() - began > 0.3):
        text = manager.execute_tool_sync("filesystem__read_file", {"path": "a"})
    elapsed = time.monotonic() - began

    assert text == mcp_client.INTERRUPTED_RESULT
    assert elapsed < 3
    # L'appel est annulé dans la boucle des serveurs, pas laissé à tourner
    assert _SlowSession.cancelled.wait(5)
    # Le serveur reste utilisable
    assert _state(manager) == "connected"
    manager.disconnect_all_sync()


# ── Serveur arrêté en cours de route ────────────────────────────────────────

def test_stopped_server_tools_are_withdrawn_then_it_restarts(monkeypatch):
    monkeypatch.setattr(mcp_client, "PING_INTERVAL", 0.05)
    monkeypatch.setattr(mcp_client, "STABLE_AFTER", 0.0)
    monkeypatch.setattr(mcp_client, "RESTART_DELAY", 0.1)
    sessions = []
    manager, events = _manager(monkeypatch, sessions=sessions)
    seen = []
    manager.on_change = lambda: seen.append((_state(manager), len(manager.get_ollama_tools())))
    assert [t["function"]["name"] for t in manager.get_ollama_tools()] == ["filesystem__read_file"]

    sessions[0].dead = True  # le processus du serveur meurt
    assert _wait(lambda: ("error", 0) in seen)
    assert _wait(lambda: len(sessions) == 2 and _state(manager) == "connected")
    manager.disconnect_all_sync()

    # Pendant la panne, aucun outil proposé au modèle ; relancé, il revient
    assert all(count == 0 for state, count in seen if state != "connected")
    assert ("connected", 1) in seen[seen.index(("error", 0)):]
    assert events.count("serveur lancé") == 2


def test_server_that_never_held_is_not_restarted(monkeypatch):
    monkeypatch.setattr(mcp_client, "PING_INTERVAL", 0.05)
    monkeypatch.setattr(mcp_client, "RESTART_DELAY", 0.05)
    sessions = []
    manager, _events = _manager(monkeypatch, sessions=sessions)  # STABLE_AFTER : 30 s
    sessions[0].dead = True
    assert _wait(lambda: _state(manager) == "error")
    time.sleep(0.3)
    status = manager.server_status("filesystem")
    tools = manager.get_ollama_tools()
    text = manager.execute_tool_sync("filesystem__read_file", {"path": "a"})
    manager.disconnect_all_sync()

    assert (status["error_kind"], status["error"]) == ("stopped", "connexion au serveur fermée")
    assert tools == [] and status["tools"] == []
    assert text == "[Error from MCP server 'filesystem'] server not connected (error)"
    assert len(sessions) == 1


# ── Lancement : variables, proxy, commande ──────────────────────────────────

def test_variables_are_read_from_the_environment_with_the_proxy(monkeypatch):
    monkeypatch.setenv("MY_AI_TEST_KEY", "secret")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    manager, events = _manager(
        monkeypatch, env={"API_KEY": "${MY_AI_TEST_KEY}", "OTHER": "${env:MY_AI_TEST_KEY}-2"},
        args=["--token", "${MY_AI_TEST_KEY}"])
    manager.disconnect_all_sync()

    (params,) = events.params
    assert params["args"] == ["--token", "secret"]
    assert params["env"]["API_KEY"] == "secret" and params["env"]["OTHER"] == "secret-2"
    assert params["env"]["HTTPS_PROXY"] == "http://proxy.example:8080"


def test_missing_variable_is_reported_before_launching(monkeypatch):
    monkeypatch.delenv("MY_AI_TEST_ABSENT", raising=False)
    manager, events = _manager(monkeypatch, env={"BRAVE_API_KEY": "${MY_AI_TEST_ABSENT}"})
    status = manager.server_status("filesystem")
    manager.disconnect_all_sync()

    assert (status["state"], status["error_kind"], status["error"]) == (
        "error", "missing_env", "MY_AI_TEST_ABSENT")
    assert events == []  # rien de lancé


def test_unknown_command_with_the_real_sdk():
    pytest.importorskip("mcp.client.stdio")
    manager = mcp_client.MCPManager()
    manager.register_mcp_server_from_dict(
        "absent", {"command": "commande-introuvable-my-ai", "enabled": True})
    manager.connect_external_servers_sync(timeout=30)
    status = manager.server_status("absent")
    manager.disconnect_all_sync()
    assert status["state"] == "error"
    assert status["error_kind"] in ("command_not_found", "connection_failed")


def test_server_names_cannot_break_tool_names():
    manager = mcp_client.MCPManager()
    for name in ("a__b", "fin_", "", "x" * 33, "espace interdit"):
        manager.register_mcp_server_from_dict(name, {"command": "npx"})
    manager.register_mcp_server_from_dict("brave-search_2", {"command": "npx"})
    assert manager.server_names() == ["brave-search_2"]
    with pytest.raises(ValueError):
        manager.add_server(mcp_client.MCPServerConfig(name="a__b", command="npx"))


# ── Menu MCP : à chaud ──────────────────────────────────────────────────────

def test_servers_turn_on_and_off_without_restarting_the_app(monkeypatch):
    events = _fake_sdk(monkeypatch, [READ_FILE])
    manager = mcp_client.MCPManager()
    manager.register_mcp_server_from_dict(
        "filesystem", {"command": "npx", "args": ["--root", "C:/x"], "enabled": False,
                       "env": {"API_KEY": "secret"}})
    changes = []
    manager.on_change = lambda: changes.append(_state(manager))
    status = manager.server_status("filesystem")
    assert (status["state"], status["tools"], status["env"]) == ("disabled", [], ["API_KEY"])
    assert "secret" not in str(status)  # valeurs des variables jamais renvoyées

    manager.set_server_enabled("filesystem", True)
    assert _wait(lambda: _state(manager) == "connected")
    assert manager.server_status("filesystem")["tools"][0]["name"] == "read_file"
    assert manager.execute_tool_sync("filesystem__read_file", {"path": "a"}) == "read_file a"

    manager.set_server_enabled("filesystem", False)
    assert _state(manager) == "disabled"
    assert manager.get_ollama_tools() == []
    assert events[-2:] == ["session fermée", "serveur arrêté"]
    assert changes[0] == "connecting" and "connected" in changes and changes[-1] == "disabled"
    manager.disconnect_all_sync()


def test_added_server_connects_and_removed_server_stops(monkeypatch):
    events = _fake_sdk(monkeypatch, [READ_FILE])
    manager = mcp_client.MCPManager()
    manager.add_server(mcp_client.MCPServerConfig(name="perso", command="python", source="user"))
    assert _wait(lambda: _state(manager, "perso") == "connected")
    assert manager.server_status("perso")["source"] == "user"
    manager.restart_server("perso")
    assert _wait(lambda: _state(manager, "perso") == "connected")
    assert events.count("serveur lancé") == 2

    manager.remove_server("perso")
    assert manager.server_status("perso") is None
    assert manager.get_ollama_tools() == []
    assert events[-1] == "serveur arrêté"
    manager.disconnect_all_sync()


def test_tool_label_names_the_server_and_its_tool(monkeypatch):
    titled = SimpleNamespace(name="emplacement_livre", title="Emplacement d'un livre",
                             description="", input_schema=EMPTY)
    manager, _events = _manager(monkeypatch, tools=[titled])
    label = chat_service.tool_label("filesystem__emplacement_livre", {}, manager)
    manager.disconnect_all_sync()
    assert label == tr("tool.mcp", server="filesystem", tool="Emplacement d'un livre")
    # Sans gestionnaire (ou serveur arrêté) : le nom de l'outil
    assert chat_service.tool_label("bibliotheque__livres_pretes", {}) == tr(
        "tool.mcp", server="bibliotheque", tool="livres_pretes")
    assert chat_service.tool_label("web_search", {"query": "x"}) == tr("tool.web_search", query="x")


# ── Serveurs de config.yaml et du menu (core/mcp_servers.py) ───────────────

class _Config:  # pylint: disable=too-few-public-methods
    def __init__(self, servers):
        self.servers = servers

    def get_section(self, name):
        return {"servers": self.servers} if name == "mcp" else {}


def test_menu_choices_win_over_config_yaml():
    config = _Config({"filesystem": {"enabled": False, "command": "npx", "args": ["./"]},
                      "git": {"enabled": False, "command": "uvx", "args": ["mcp-server-git"]}})
    mcp_servers.update_user_server("filesystem", {"enabled": True})
    mcp_servers.update_user_server("perso", {"command": "python", "args": ["s.py"],
                                             "env": {"KEY": "v"}, "enabled": True}, replace=True)

    servers = mcp_servers.effective_servers(config)
    assert list(servers) == ["filesystem", "git", "perso"]
    assert servers["filesystem"] == {"enabled": True, "command": "npx", "args": ["./"],
                                     "source": "config"}
    assert servers["git"]["enabled"] is False and servers["git"]["source"] == "config"
    assert servers["perso"]["source"] == "user" and servers["perso"]["env"] == {"KEY": "v"}

    mcp_servers.update_user_server("filesystem", None)
    assert mcp_servers.effective_servers(config)["filesystem"]["enabled"] is False


def test_unreadable_menu_file_is_ignored():
    mcp_servers.USER_FILE.parent.mkdir(parents=True, exist_ok=True)
    mcp_servers.USER_FILE.write_text("{pas du json", encoding="utf-8")
    assert mcp_servers.load_user_servers() == {}
    assert list(mcp_servers.effective_servers(_Config({"git": {"command": "uvx"}}))) == ["git"]


# ── Vrai serveur (SDK installé) ─────────────────────────────────────────────

_SERVER = textwrap.dedent('''
    import os, sys, time
    from mcp.server.fastmcp import FastMCP, Image

    mcp = FastMCP("essai")

    @mcp.tool()
    def lire(cle: str) -> str:
        """Lit une valeur."""
        return f"valeur de {cle} : {os.environ.get('ESSAI_CLE', '?')}"

    @mcp.tool()
    def echouer(raison: str) -> str:
        """Échoue toujours."""
        raise ValueError(raison)

    @mcp.tool()
    def image() -> Image:
        """Une image."""
        return Image(data=bytes.fromhex(sys.argv[1]), format="png")

    @mcp.tool()
    async def attendre(secondes: float) -> str:
        """Attend."""
        import asyncio
        await asyncio.sleep(secondes)
        return "fini"

    mcp.run()
''')


def _server_pids(marker):
    """Processus Python dont la ligne de commande contient ce repère (Windows)."""
    if sys.platform != "win32":
        return []
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe'"
         " -and $_.CommandLine -like '*" + marker + "*'"
         f" -and $_.ProcessId -ne {os.getpid()} }} | ForEach-Object {{ $_.ProcessId }}"],
        capture_output=True, text=True, check=False).stdout
    return [pid for pid in out.split() if pid.isdigit()]


def test_real_server_end_to_end(monkeypatch, tmp_path):
    pytest.importorskip("mcp.server.fastmcp")
    monkeypatch.setattr(mcp_client, "PING_INTERVAL", 0.3)
    monkeypatch.setenv("MY_AI_TEST_VALUE", "42")
    script = tmp_path / "serveur_essai_my_ai.py"
    script.write_text(_SERVER, encoding="utf-8")
    manager = mcp_client.MCPManager()
    manager.register_mcp_server_from_dict("essai", {
        "command": sys.executable, "args": ["-I", str(script), PNG.hex()], "enabled": True,
        "env": {"ESSAI_CLE": "${MY_AI_TEST_VALUE}"}, "timeout": 2})
    manager.connect_external_servers_sync(timeout=60)
    try:
        assert _state(manager, "essai") == "connected", manager.server_status("essai")
        assert manager.execute_tool_sync("essai__lire", {"cle": "a"}) == "valeur de a : 42"
        failed = manager.execute_tool_sync("essai__echouer", {"raison": "base fermée"})
        assert failed.startswith("[Error from MCP server 'essai'] ") and "base fermée" in failed
        picture = manager.execute_tool_sync("essai__image", {})
        assert picture.startswith("[Image saved: ")
        assert Path(picture[len("[Image saved: "):-1]).read_bytes() == PNG
        slow = manager.execute_tool_sync("essai__attendre", {"secondes": 30})
        assert slow == "[Error from MCP server 'essai'] pas de réponse en 2 s"
        assert manager.execute_tool_sync("essai__lire", {"cle": "b"}) == "valeur de b : 42"

        if sys.platform == "win32":  # le processus du serveur meurt
            pids = _server_pids("serveur_essai_my_ai")
            assert pids
            for pid in pids:
                subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True, check=False)
            assert _wait(lambda: _state(manager, "essai") == "error", timeout=15)
            assert manager.server_status("essai")["error_kind"] == "stopped"
            assert manager.get_ollama_tools() == []
    finally:
        manager.disconnect_all_sync()
    # Aucun processus de serveur ne reste après la fermeture
    assert _wait(lambda: not _server_pids("serveur_essai_my_ai"), timeout=10)
