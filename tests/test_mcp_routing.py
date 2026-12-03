"""
Outils MCP offerts au modèle, message par message (core/mcp_routing.py,
MCPManager.tools_for_turn, AIEngine._offered_tools).

Avant : tous les outils de tous les serveurs à chaque message. Avec Notion (77
outils, ≈ 64 000 tokens de définitions), Ollama refusait chaque requête du chat
(prompt plus long que le contexte), et le repli sans outils inventait des pages
(03/12/2026). Désormais un serveur léger est offert en entier, un gros serveur
seulement quand le message le nomme ou que la conversation s'en sert (ou par
quelques outils en lecture seule très proches de la demande), dans un budget.
"""

import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core import ai_engine, mcp_client, mcp_routing, mcp_servers
from core.ai_engine import AIEngine
from interfaces.desktop.events import EventBus
from interfaces.desktop.server import DesktopServer
from test_desktop_server import AUTH, BASE, PORT, FakeApp  # pylint: disable=import-error
from test_mcp_client import EMPTY, _fake_sdk  # pylint: disable=import-error
from test_prime_chat_prompt import _engine, _FakeLLM  # pylint: disable=import-error


class _Scorer:  # pylint: disable=too-few-public-methods
    """Similarité simulée : (mot du message, mot de l'outil) → score ; 0,3 sinon.
    Garde les messages reçus (le nom du serveur en est retiré)."""

    implicit, margin = 0.75, 0.08

    def __init__(self, table=None):
        self.table = table or {}
        self.queries = []

    def __call__(self, query, texts):
        self.queries.append(query)
        plain = mcp_routing.normalize(query)
        scores = []
        for text in texts:
            value = 0.3
            for (asked, word), score in self.table.items():
                if asked in plain and word in text.lower():
                    value = max(value, score)
            scores.append(value)
        return scores


def _tool(name, weight, read_only=None):
    return mcp_routing.RoutedTool(
        name=name, text=name.split("__", 1)[1].replace("-", " "), weight=weight,
        definition={"type": "function", "function": {"name": name}}, read_only=read_only)


def _server(name, tools):
    return mcp_routing.RoutedServer(name=name, aliases=mcp_routing.aliases_of(name), tools=tools)


def _notion():
    return _server("notion", [
        _tool("notion__notion-search", 2300, True),
        _tool("notion__notion-fetch", 960, True),
        _tool("notion__notion-create-pages", 3300),
        _tool("notion__notion-list-recent-pages", 250, True),
        _tool("notion__notion-calendar-list-events", 280, True),
        _tool("notion__notion-create-comment", 3000),
        _tool("notion__notion-query-data-sources", 8500, True),  # plus gros que le budget
    ])


def _library():
    return _server("bibliotheque", [_tool("bibliotheque__emplacement_livre", 150, True),
                                    _tool("bibliotheque__preter_livre", 160)])


def _names(routing):
    return [tool["function"]["name"] for tool in routing.tools]


# ── Règles (mcp_routing.route) ──────────────────────────────────────────────

def test_a_light_server_is_offered_in_full_and_a_heavy_one_only_when_needed():
    routing = mcp_routing.route("Quelle est la capitale de l'Australie ?",
                                [_library(), _notion()], 8192, scorer=_Scorer())
    assert routing.offered == {"bibliotheque": ["emplacement_livre", "preter_livre"]}
    assert _names(routing) == ["bibliotheque__emplacement_livre", "bibliotheque__preter_livre"]
    assert routing.skipped == ["notion"] and routing.heavy == []


def test_a_named_heavy_server_comes_with_its_entry_tools_and_the_closest():
    scorer = _Scorer({("page", "create pages"): 0.8, ("page", "list recent"): 0.74})
    routing = mcp_routing.route("Dans mon Notion, crée une page pour mes idées de vidéos",
                                [_library(), _notion()], 8192, scorer=scorer)
    # Outils d'entrée (search, fetch), puis ceux à moins de margin du meilleur ;
    # l'ordre est celui du serveur (prompt stable), le trop gros n'y est jamais
    assert routing.offered["notion"] == ["notion-search", "notion-fetch", "notion-create-pages",
                                         "notion-list-recent-pages"]
    assert routing.named == ["notion"] and routing.heavy == ["notion"]
    # Le nom du serveur est retiré du message : il rapprochait tous ses outils
    assert scorer.queries == ["Dans mon, crée une page pour mes idées de vidéos"]


def test_without_being_named_only_close_read_only_tools_come():
    """« Crée un document Word qui résume la réunion » ressemblait à
    create-meeting-note (0,77) : sans être nommé, un serveur n'offre que des
    outils en lecture seule très proches de la demande."""
    scorer = _Scorer({("pages recentes", "list recent"): 0.8, ("pages", "create pages"): 0.79})
    routing = mcp_routing.route("Quelles sont mes pages récentes ?", [_notion()], 8192,
                                scorer=scorer)
    assert routing.offered == {"notion": ["notion-list-recent-pages"]}
    assert routing.heavy == ["notion"] and routing.named == []

    unrelated = mcp_routing.route("Crée un document Word qui résume la réunion", [_notion()], 8192,
                                  scorer=_Scorer({("reunion", "create pages"): 0.9}))
    assert unrelated.offered == {} and unrelated.skipped == ["notion"]


def test_a_server_in_use_stays_offered_with_the_tools_it_just_used():
    routing = mcp_routing.route("Et celle de demain ?", [_notion()], 8192, scorer=_Scorer(),
                                sticky=["notion"],
                                recent_tools=["notion__notion-calendar-list-events"])
    assert "notion-calendar-list-events" in routing.offered["notion"]
    assert {"notion-search", "notion-fetch"} <= set(routing.offered["notion"])


def test_the_budget_is_never_exceeded():
    routing = mcp_routing.route("Dans Notion, cherche Scénario", [_library(), _notion()], 3000,
                                scorer=_Scorer())
    weights = {tool.name: tool.weight for server in (_library(), _notion()) for tool in server.tools}
    assert sum(weights[name] for name in _names(routing)) <= 3000
    # La place qui reste après search va à un outil plus petit, pas à fetch
    assert routing.offered["notion"] == ["notion-search", "notion-list-recent-pages"]
    assert routing.trimmed == ["notion"]
    assert "notion__notion-query-data-sources" not in _names(
        mcp_routing.route("Dans Notion, interroge mes bases", [_notion()], 8192, scorer=_Scorer()))


def test_reading_the_prompt_in_advance_takes_the_light_servers_only():
    routing = mcp_routing.route("", [_library(), _notion()], 8192, light_only=True)
    assert list(routing.offered) == ["bibliotheque"] and routing.skipped == ["notion"]


def test_weights_names_and_aliases():
    definition = {"type": "function", "function": {"name": "x", "description": "é" * 330}}
    assert mcp_routing.estimate_tokens(definition) >= len(mcp_routing.go_json(definition)) / 4
    assert mcp_routing.budget_for(32768) == mcp_routing.budget_for(None) == 8192
    assert mcp_routing.aliases_of("brave_search", "Brave Search MCP") == ("brave search",)
    assert mcp_routing.mentions("Cherche avec Brave Search", ("brave search",))
    assert mcp_routing.mentions("Dans mon Notion, quelles pages ?", ("notion",))
    assert not mcp_routing.mentions("Les notions de base", ("notion",))
    assert mcp_routing.without_words("Dans mon Notion, quelles pages", ("notion",)) == (
        "Dans mon, quelles pages")
    assert mcp_routing.without_words("Cherche avec Brave Search les nouveautés",
                                     ("brave search",)) == "Cherche avec les nouveautés"
    assert mcp_routing.short_name("notion__notion-search", "notion") == "search"
    assert mcp_routing.lexical_scores("pages récentes", ["list recent pages", "calendar"])[1] == 0.0


# ── Gestionnaire MCP (MCPManager.tools_for_turn) ────────────────────────────

def _heavy_tools():
    """Serveur « filesystem » simulé, lourd : dix outils à longue description."""
    long = "Décrit en détail ce que fait l'outil, ses paramètres et ses limites. " * 60
    names = ["search", "fetch", "write_note", "list_recent", "calendar_events", "comments",
             "users", "teams", "move", "delete"]
    return [SimpleNamespace(name=name, description=f"{name} : {long}", input_schema=EMPTY,
                            annotations=SimpleNamespace(readOnlyHint=name not in ("write_note",
                                                                                  "move", "delete"),
                                                        destructiveHint=None, title=None))
            for name in names]


@pytest.fixture(name="heavy")
def heavy_fixture(monkeypatch):
    _fake_sdk(monkeypatch, _heavy_tools())
    manager = mcp_client.MCPManager()
    manager.register_local_tool(name="web_search", description="Recherche internet",
                                parameters=EMPTY, callable_fn=lambda **_kw: "")
    manager.register_mcp_server_from_dict(
        "filesystem", {"command": "npx", "args": ["serveur"], "enabled": True})
    manager.register_mcp_server_from_dict(
        "agenda", {"command": "npx", "args": ["agenda"], "enabled": False})
    manager.connect_external_servers_sync()
    manager.set_scorer(_Scorer({("recents", "list recent"): 0.8}))
    yield manager
    manager.disconnect_all_sync()


def test_the_manager_offers_a_heavy_server_only_to_the_messages_it_serves(heavy):
    status = heavy.server_status("filesystem")
    assert status["mode"] == "on_demand" and status["weight"] > mcp_routing.LIGHT_SERVER_TOKENS
    assert all(tool["offered"] and not tool["too_big"] for tool in status["tools"])

    tools, routing = heavy.tools_for_turn("Quelle est la capitale de l'Australie ?")
    assert [t["function"]["name"] for t in tools] == ["web_search"]
    assert routing.skipped == ["filesystem"]

    tools, routing = heavy.tools_for_turn("Dans filesystem, cherche le rapport")
    names = [t["function"]["name"] for t in tools]
    assert names[0] == "web_search" and {"filesystem__search", "filesystem__fetch"} <= set(names)
    assert len(names) <= 1 + mcp_routing.MAX_HEAVY_TOOLS

    # Sans être nommé : un outil en lecture seule très proche de la demande
    _tools, routing = heavy.tools_for_turn("Quels sont mes fichiers récents ?")
    assert routing.offered == {"filesystem": ["list_recent"]}

    # Lecture d'avance : outils intégrés seulement (le serveur est lourd)
    assert [t["function"]["name"] for t in heavy.base_tools()] == ["web_search"]


def test_a_tool_taken_away_in_the_menu_is_never_offered(heavy):
    assert heavy.set_tool_offered("filesystem", "fetch", False) == ["fetch"]
    _tools, routing = heavy.tools_for_turn("Dans filesystem, cherche le rapport")
    assert "fetch" not in routing.offered["filesystem"]
    tool = next(t for t in heavy.server_status("filesystem")["tools"] if t["name"] == "fetch")
    assert tool["offered"] is False
    assert heavy.set_tool_offered("filesystem", "fetch", True) == []


def test_a_named_server_that_is_off_is_reported(heavy):
    assert heavy.named_unavailable("Qu'est-ce que j'ai dans mon agenda ?") == ["agenda"]
    assert heavy.named_unavailable("Dans filesystem, cherche") == []


# ── Moteur (AIEngine._offered_tools) ────────────────────────────────────────

class _RoutingManager:
    """Gestionnaire simulé : note les serveurs et outils « en cours » reçus."""

    def __init__(self, heavy=()):
        self.calls = []
        self.heavy = list(heavy)

    def tools_for_turn(self, message, sticky=(), recent_tools=()):
        self.calls.append((message, sorted(sticky), sorted(recent_tools)))
        routing = mcp_routing.Routing(heavy=list(self.heavy))
        if self.heavy:
            routing.offered = {"notion": ["notion-search"]}
        return [{"type": "function", "function": {"name": "web_search"}}], routing

    def base_tools(self):
        return [{"type": "function", "function": {"name": "web_search"}}]

    def named_unavailable(self, message):
        return ["agenda"] if "agenda" in message else []

    def get_ollama_tools(self):
        raise AssertionError("tous les outils ne sont plus offerts d'un coup")


def test_the_engine_keeps_offering_a_server_the_conversation_uses():
    engine = AIEngine.__new__(AIEngine)
    engine.logger = logging.getLogger(__name__)
    engine.mcp_manager = _RoutingManager()

    engine._offered_tools("Dans Notion, cherche Scénario")  # pylint: disable=protected-access
    engine._note_mcp_use("notion__notion-search")  # pylint: disable=protected-access
    engine._note_mcp_use("web_search")  # pylint: disable=protected-access
    for _turn in range(4):
        engine._offered_tools("Et ensuite ?")  # pylint: disable=protected-access
    assert engine.mcp_manager.calls[1][1:] == (["notion"], ["notion__notion-search"])
    assert engine.mcp_manager.calls[3][1:] == (["notion"], ["notion__notion-search"])
    assert engine.mcp_manager.calls[4][1:] == ([], [])  # 3 messages plus tard : plus en cours

    _tools, note = engine._offered_tools("Qu'est-ce que j'ai dans mon agenda ?")  # pylint: disable=protected-access
    assert "« agenda »" in note and "pas connecté" in note


def test_a_new_conversation_forgets_the_servers_in_use():
    engine = AIEngine.__new__(AIEngine)
    engine.logger = logging.getLogger(__name__)
    engine.mcp_manager = _RoutingManager()
    engine.conversation_manager = SimpleNamespace(clear=lambda: None)
    engine.conversation_memory = SimpleNamespace(clear=lambda: None)
    engine._offered_tools("Dans Notion, cherche")  # pylint: disable=protected-access
    engine._note_mcp_use("notion__notion-search")  # pylint: disable=protected-access

    engine.clear_conversation()
    engine._offered_tools("Et ensuite ?")  # pylint: disable=protected-access
    assert engine.mcp_manager.calls[-1][1:] == ([], [])


def test_the_prompt_read_in_advance_has_no_heavy_server_tools():
    llm = _FakeLLM()
    engine = _engine(llm)
    engine.mcp_manager = _RoutingManager()
    assert engine.prime_chat_prompt() == 2
    assert llm.primes()[0][1] == [{"type": "function", "function": {"name": "web_search"}}]


class _Orchestrator:
    """Boucle d'outils simulée : le premier appel est refusé par Ollama (contexte)."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []
        self.last_error = None

    def run(self, **kwargs):
        self.calls.append(kwargs)
        answer = self.answers.pop(0)
        self.last_error = "context" if answer is None else None
        return answer


def _context(*args, **kwargs):
    note = kwargs.get("note", args[2] if len(args) > 2 else "")
    return f"CONTEXTE {note}".strip()


def test_a_prompt_too_long_is_tried_again_without_the_heavy_server():
    engine = _engine(_FakeLLM())
    engine.mcp_manager = _RoutingManager(heavy=["notion"])
    engine._chat_orchestrator = _Orchestrator([None, "Voici tes pages."])  # pylint: disable=protected-access
    engine._turn_context = _context  # pylint: disable=protected-access

    answer = engine.process_query_stream("Dans Notion, quelles pages parlent de Scénario ?",
                                         on_token=lambda _token: None)

    assert answer == "Voici tes pages."
    first, second = engine._chat_orchestrator.calls  # pylint: disable=protected-access
    assert [t["function"]["name"] for t in second["tools"]] == ["web_search"]
    assert "« notion »" in second["turn_context"] and "trop volumineux" in second["turn_context"]
    assert first["turn_context"] == "CONTEXTE"


def test_without_any_answer_the_fallback_says_nothing_was_consulted():
    """Le repli sans outils ne prétend plus avoir consulté Notion (il inventait
    trois pages le 03/12/2026)."""
    note = ai_engine._NO_TOOLS_NOTE  # pylint: disable=protected-access
    assert "service connecté (Notion…)" in note and "sans inventer" in note


# ── Menu MCP : « Proposé à l'IA » ───────────────────────────────────────────

def test_the_menu_takes_a_tool_away_from_the_model(heavy):
    app = FakeApp(None, EventBus(), engine=SimpleNamespace(mcp_manager=heavy))
    server = DesktopServer(app)
    server.port = PORT
    client = TestClient(server.fastapi, base_url=BASE)
    mcp_servers.update_user_server("filesystem", {"command": "npx", "args": ["serveur"]},
                                   replace=True)

    answer = client.put("/api/mcp/servers/filesystem/tools/users/offered", headers=AUTH,
                        json={"offered": False})
    assert answer.status_code == 200, answer.text
    status = next(s for s in answer.json()["servers"] if s["name"] == "filesystem")
    assert status["disabled_tools"] == ["users"]
    assert mcp_servers.user_server("filesystem")["disabled_tools"] == ["users"]

    # Modifier le serveur garde les outils retirés
    edited = client.put("/api/mcp/servers/filesystem", headers=AUTH, json={
        "command": "npx", "args": ["serveur"], "enabled": True})
    assert edited.status_code == 200, edited.text
    assert mcp_servers.user_server("filesystem")["disabled_tools"] == ["users"]
