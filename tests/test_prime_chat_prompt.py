"""
Tests de la lecture d'avance du prompt système du chat
(AIEngine.prime_chat_prompt, LocalLLM.prime_prompt avec ``advance``).

Le prompt système du chat ne change plus d'un tour à l'autre : Ollama peut le
lire avant le premier message, au démarrage et à chaque nouvelle conversation.
Avec qwen3.5, il reprend ensuite depuis le point de sauvegarde laissé 4 tokens
avant la fin de cette lecture, et le premier message ne lit que son contexte et
sa question (54 tokens au lieu de 4 856 ; 01/12/2026).

Un message qui arrive pendant la lecture l'abandonne : elle ferme sa connexion,
Ollama annule la lecture au lot de tokens suivant et garde ce qu'il a lu. Toute
autre demande faite au modèle l'abandonne aussi : agent, image, conversation
Code (tests/test_code_hub.py).
"""

import copy
import inspect
import json
import logging
import select
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

import models.local_llm as local_llm
from core.ai_engine import AIEngine
from core.modelfile import drop_tools_section
from models.local_llm import LocalLLM

_TOOLS = [{"type": "function", "function": {"name": "web_search"}},
          {"type": "function", "function": {"name": "search_memory"}}]
_SYSTEM = {"role": "system", "content": "SYSTÈME"}
_TOKEN = 7


# ── Le prompt lu d'avance est celui du premier appel d'un tour ──────────────


class _FakeLLM:
    """LocalLLM simulé : note, dans l'ordre, ce que le moteur lui demande."""

    is_ollama_available = True

    def __init__(self, read=True):
        self.read = read
        self.events = []
        self.conversation_history = []

    def advance_token(self):
        self.events.append("token")
        return _TOKEN

    def stop_advance_reads(self):
        self.events.append("stop")

    def wait_for_warmup(self):
        self.events.append("warmup")

    def prime_prompt(self, messages, tools=None, advance=None):
        self.events.append(("prime", copy.deepcopy(messages), copy.deepcopy(tools), advance))
        return self.read

    def generate_stream(self, prompt, system_prompt=None, **_kwargs):
        self.events.append(("stream", system_prompt))
        return "Bonjour !"

    def primes(self):
        return [event[1:] for event in self.events if event[0] == "prime"]


def _engine(llm, tools=_TOOLS, conversational=False):
    """AIEngine sans __init__ : ni Ollama ni modèles, la boucle d'outils note ce
    qu'elle reçoit."""
    engine = AIEngine.__new__(AIEngine)
    engine.logger = logging.getLogger(__name__)
    engine.local_ai = SimpleNamespace(local_llm=llm)
    engine.mcp_manager = SimpleNamespace(get_ollama_tools=lambda: copy.deepcopy(tools))
    engine.loop_calls = []

    def run(**kwargs):
        engine.loop_calls.append(kwargs)
        return "Il fera beau."

    engine._chat_orchestrator = SimpleNamespace(run=run)
    engine._language_instruction = lambda _query: ""
    engine._reminded_language = lambda _query: None
    engine.is_image_generation_request = lambda _query: False
    engine._turn_alone = lambda: False
    engine._answer_blocks = lambda _query: ("", "", "")
    engine._answer_context = lambda _query, _blocks=None: ""
    engine._prepare_context = lambda _query, _context: {}
    engine._turn_context = lambda *_args, **_kwargs: "CONTEXTE DU TOUR"
    engine._is_conversational = lambda _query: conversational
    engine._try_codebase_direct_answer = lambda *_args: None
    return engine


def test_the_chat_prompt_is_the_same_from_one_call_to_the_next():
    engine = _engine(_FakeLLM())

    prompt = engine._chat_system_prompt()

    assert prompt == engine._chat_system_prompt()
    assert "Be direct and precise." in prompt and "'generate_document'" in prompt


def test_the_prompt_is_read_with_the_tools_then_without():
    llm = _FakeLLM()
    engine = _engine(llm)
    prompt = engine._chat_system_prompt()

    assert engine.prime_chat_prompt() == 2

    # Le jeton d'abord : un tour commencé pendant le préchauffage annule la
    # lecture. Puis le préchauffage : pas de lecture pendant le chargement
    assert llm.events[:2] == ["token", "warmup"]
    assert llm.primes() == [
        ([{"role": "system", "content": prompt}], _TOOLS, _TOKEN),
        ([{"role": "system", "content": drop_tools_section(prompt)}], None, _TOKEN),
    ]


def test_the_tool_loop_starts_with_the_prompt_read_in_advance():
    """Mêmes outils et même message « system » que la lecture d'avance : Ollama
    reprend au point de sauvegarde qu'elle a laissé."""
    llm = _FakeLLM()
    engine = _engine(llm)
    engine.prime_chat_prompt()
    (system,), tools, _advance = llm.primes()[0]

    assert engine._process_query_stream("Quel temps fera-t-il à Lyon demain ?") == "Il fera beau."

    (call,) = engine.loop_calls
    assert call["system_prompt"] == system["content"] and call["tools"] == tools


def test_a_turn_without_tools_starts_with_the_prompt_read_in_advance():
    llm = _FakeLLM()
    engine = _engine(llm, conversational=True)
    engine.prime_chat_prompt()
    (system,), tools, _advance = llm.primes()[1]

    assert engine._process_query_stream("Bonjour, comment vas-tu ?") == "Bonjour !"

    assert tools is None and engine.loop_calls == []
    assert llm.events[-1] == ("stream", system["content"])


def test_without_tools_only_the_plain_prompt_is_read():
    llm = _FakeLLM()
    engine = _engine(llm, tools=[])

    assert engine.prime_chat_prompt() == 1

    ((messages, tools, _advance),) = llm.primes()
    assert tools is None
    assert messages[0]["content"] == drop_tools_section(engine._chat_system_prompt())


@pytest.mark.parametrize("llm", [None, SimpleNamespace(is_ollama_available=False)])
def test_nothing_is_read_without_ollama(llm):
    """Ni jeton, ni attente du préchauffage, ni requête : le faux modèle n'en a pas."""
    engine = _engine(llm)

    assert engine.prime_chat_prompt() == 0


def test_reading_stops_after_a_read_abandoned_or_refused():
    """Un tour a commencé, ou Ollama ne répond pas : le second prompt n'est pas envoyé."""
    llm = _FakeLLM(read=False)
    engine = _engine(llm)

    assert engine.prime_chat_prompt() == 0
    assert len(llm.primes()) == 1


def test_a_chat_message_stops_the_advance_reads_first():
    """Avant tout appel au modèle du tour, mémoire comprise."""
    llm = _FakeLLM()
    engine = _engine(llm)
    engine._remember_from_message = lambda _said: llm.events.append("memory")
    engine._memory_indicators = lambda *_args: None
    engine._turn_memory = None
    engine._fixed_memory_answer = lambda _query, _on_token: "C'est noté."

    assert engine.process_query_stream("Retiens que j'habite à Lyon.") == "C'est noté."
    assert llm.events == ["stop", "memory"]


@pytest.mark.parametrize("local_ai", [None, SimpleNamespace(local_llm=None)])
def test_a_chat_message_without_a_local_model(local_ai):
    engine = _engine(None)
    engine.local_ai = local_ai
    engine._remember_from_message = lambda _said: None
    engine._memory_indicators = lambda *_args: None
    engine._turn_memory = None
    engine._fixed_memory_answer = lambda _query, _on_token: "C'est noté."

    assert engine.process_query_stream("Retiens que j'habite à Lyon.") == "C'est noté."


# ── Lecture d'avance : une connexion que le tour qui commence ferme ─────────


class _Handler(BaseHTTPRequestHandler):
    """/api/chat d'un faux Ollama : la réponse attend `release`. Comme Ollama, il
    abandonne (`gone`) quand le client ferme la connexion avant la réponse."""

    def do_POST(self):  # pylint: disable=invalid-name
        server = self.server
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        server.received.append((self.path, body))
        server.reading.set()
        for _ in range(100):
            if server.release.is_set():
                break
            if select.select([self.connection], [], [], 0.05)[0]:
                server.gone.set()  # rien d'autre à lire que la fin de la connexion
                self.close_connection = True
                return
        status = server.statuses.pop(0) if server.statuses else 200
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", "14")
        self.end_headers()
        self.wfile.write(b'{"done": true}')

    def log_message(self, *_args):  # pylint: disable=arguments-differ
        pass


@pytest.fixture(name="ollama")
def _ollama(monkeypatch):
    """Faux Ollama sur un port local. `received` : requêtes reçues ; `reading` : la
    première est arrivée ; `release` : les réponses peuvent partir ; `statuses` :
    codes HTTP des réponses suivantes (200 ensuite)."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    server.received, server.statuses = [], []
    server.reading, server.release, server.gone = (threading.Event() for _ in range(3))
    # shutdown() attend la fin d'un intervalle de serve_forever (0,5 s par défaut)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01},
                              daemon=True)
    thread.start()
    monkeypatch.setattr(LocalLLM, "_prime_think", {})
    monkeypatch.setattr(LocalLLM, "_advance_token", 0)
    yield server
    server.release.set()
    server.shutdown()
    server.server_close()
    thread.join(5)


def _llm(port=9):
    llm = LocalLLM.__new__(LocalLLM)  # sans __init__ : aucun appel à Ollama
    llm.is_ollama_available = True
    llm.model = "my_ai"
    llm.chat_url = f"http://127.0.0.1:{port}/api/chat"
    llm.timeout = 5
    llm.gen_temperature = 0.0
    llm.gen_num_ctx = 32768
    return llm


def _in_thread(function, *args, **kwargs):
    result = []
    thread = threading.Thread(target=lambda: result.append(function(*args, **kwargs)),
                              daemon=True)
    thread.start()
    return thread, result


def test_an_advance_read_sends_the_request_of_a_turn_prime(ollama, monkeypatch):
    """Même corps que l'amorce d'un tour : c'est son prompt qu'Ollama doit avoir lu."""
    ollama.release.set()
    llm = _llm(ollama.server_port)
    turn_prime = []
    monkeypatch.setattr(
        local_llm, "_resilient_post",
        lambda _url, **kwargs: turn_prime.append(kwargs["json"]) or SimpleNamespace(status_code=200))

    assert llm.prime_prompt([_SYSTEM], _TOOLS, advance=LocalLLM.advance_token()) is True
    assert llm.prime_prompt([_SYSTEM], _TOOLS) is True

    ((path, advance_read),) = ollama.received
    assert path == "/api/chat" and advance_read == turn_prime[0]
    assert advance_read["tools"] == _TOOLS and advance_read["options"]["num_predict"] == 1


def test_a_turn_that_starts_abandons_the_read_in_progress(ollama, capsys):
    llm = _llm(ollama.server_port)
    read, result = _in_thread(llm.prime_prompt, [_SYSTEM], _TOOLS,
                              advance=LocalLLM.advance_token())
    assert ollama.reading.wait(5)

    LocalLLM.stop_advance_reads()
    read.join(5)

    assert not read.is_alive() and result == [False]
    # Ollama n'avait pas répondu : il voit la connexion se fermer, et annule
    assert ollama.gone.wait(5) and not ollama.release.is_set()
    assert "Amorce du prompt" not in capsys.readouterr().out  # un abandon, pas une panne


def test_no_advance_read_starts_once_a_turn_has_started(ollama):
    """Jeton pris avant le tour (pendant le préchauffage, entre deux lectures)."""
    advance = LocalLLM.advance_token()
    LocalLLM.stop_advance_reads()

    assert _llm(ollama.server_port).prime_prompt([_SYSTEM], _TOOLS, advance=advance) is False
    assert ollama.received == []


def test_advance_reads_start_again_after_the_turn(ollama):
    """Nouvelle conversation : nouveau jeton, la lecture repart."""
    ollama.release.set()
    LocalLLM.stop_advance_reads()

    advance = LocalLLM.advance_token()

    assert _llm(ollama.server_port).prime_prompt([_SYSTEM], advance=advance) is True
    assert len(ollama.received) == 1


def test_the_prime_of_a_turn_is_not_an_advance_read(monkeypatch):
    """Sans jeton, l'amorce appartient à un tour : rien ne l'abandonne."""
    sent = []
    monkeypatch.setattr(
        local_llm, "_resilient_post",
        lambda _url, **kwargs: sent.append(kwargs["json"]) or SimpleNamespace(status_code=200))
    monkeypatch.setattr(LocalLLM, "_prime_think", {})
    LocalLLM.stop_advance_reads()

    assert _llm().prime_prompt([_SYSTEM], _TOOLS) is True
    assert len(sent) == 1


def test_an_advance_read_for_a_model_without_thinking(ollama):
    """Ollama refuse « think » (HTTP 400) : la lecture est refaite sans."""
    ollama.release.set()
    ollama.statuses[:] = [400]

    assert _llm(ollama.server_port).prime_prompt(
        [_SYSTEM], advance=LocalLLM.advance_token()) is True

    assert [body["think"] for _path, body in ollama.received] == [True, False]


def test_an_advance_read_refused_by_ollama(ollama, capsys):
    ollama.release.set()
    ollama.statuses[:] = [500]

    assert _llm(ollama.server_port).prime_prompt(
        [_SYSTEM], advance=LocalLLM.advance_token()) is False

    assert "HTTP 500" in capsys.readouterr().out


def test_an_advance_read_does_not_wait_for_ever(ollama, capsys):
    llm = _llm(ollama.server_port)
    llm.timeout = 0.3

    assert llm.prime_prompt([_SYSTEM], advance=LocalLLM.advance_token()) is False

    assert "pas de réponse d'Ollama" in capsys.readouterr().out
    assert ollama.gone.wait(5)  # connexion fermée : Ollama annule


def test_an_advance_read_when_ollama_has_stopped(monkeypatch, capsys):
    """Connexion refusée : une panne, dite comme pour l'amorce d'un tour."""
    monkeypatch.setattr(LocalLLM, "_prime_think", {})
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]

    assert _llm(port).prime_prompt([_SYSTEM], advance=LocalLLM.advance_token()) is False

    assert "Amorce du prompt" in capsys.readouterr().out


# ── Toute autre demande faite au modèle arrête les lectures d'avance ────────


def _answering(monkeypatch, text="Voici le code."):
    """Ollama simulé pour les requêtes ordinaires de LocalLLM (pas les lectures d'avance)."""
    reply = SimpleNamespace(status_code=200, json=lambda: {"message": {"content": text}})
    monkeypatch.setattr(local_llm, "_resilient_post", lambda _url, **_kwargs: reply)


def test_the_request_of_an_agent_abandons_the_read_in_progress(ollama, monkeypatch):
    """Un agent a sa propre instance de LocalLLM : sa requête n'attend pas derrière la
    lecture d'avance du chat (une seule requête à la fois) et ne partage pas le
    modèle avec elle."""
    _answering(monkeypatch)
    read, result = _in_thread(_llm(ollama.server_port).prime_prompt, [_SYSTEM], _TOOLS,
                              advance=LocalLLM.advance_token())
    assert ollama.reading.wait(5)

    answer = _llm().generate("Écris une fonction.", save_history=False, use_history=False)
    read.join(5)

    assert answer == "Voici le code."
    assert not read.is_alive() and result == [False]
    assert ollama.gone.wait(5)  # connexion fermée : Ollama annule la lecture


def test_no_advance_read_starts_after_a_request_of_the_model(ollama, monkeypatch):
    _answering(monkeypatch)
    advance = LocalLLM.advance_token()

    _llm().generate("Bonjour", save_history=False, use_history=False)

    assert _llm(ollama.server_port).prime_prompt([_SYSTEM], advance=advance) is False
    assert ollama.received == []


def test_every_request_of_local_llm_stops_the_advance_reads():
    """Chat, outils, image, résumé : toutes passent par _post, seul à envoyer."""
    source = inspect.getsource(LocalLLM)

    assert source.count("_resilient_post(") == 1
    assert "self.stop_advance_reads()\n        return _resilient_post(" in source
    # 7 depuis le retrait de generate_thinking_stream et generate_with_tools_stream
    # (aucun appelant), qui en comptaient trois
    assert source.count("self._post(") >= 7


def test_the_warmup_does_not_stop_the_advance_reads(monkeypatch):
    """Il les précède (wait_for_warmup) : il ne doit pas annuler celle qui l'attend."""
    monkeypatch.setattr(local_llm.requests, "post",
                        lambda _url, **_kwargs: SimpleNamespace(status_code=200))
    monkeypatch.setattr(LocalLLM, "_advance_token", 0)
    llm = _llm()
    llm.ollama_url = "http://127.0.0.1:9/api/generate"

    llm._warmup_model()

    assert LocalLLM.advance_token() == 0


# ── Le préchauffage d'abord ─────────────────────────────────────────────────


def test_the_warmup_is_awaited(monkeypatch):
    done = threading.Event()
    warmup = threading.Thread(target=done.wait, args=(5,), daemon=True)
    monkeypatch.setattr(LocalLLM, "_warmup_threads", {"my_ai": warmup})
    warmup.start()
    llm = _llm()

    llm.wait_for_warmup(timeout=0.2)
    assert warmup.is_alive()  # délai dépassé : l'appelant n'est pas retenu

    done.set()
    llm.wait_for_warmup()
    assert not warmup.is_alive()


def test_no_warmup_to_wait_for(monkeypatch):
    monkeypatch.setattr(LocalLLM, "_warmup_threads", {})

    _llm().wait_for_warmup()  # modèle déjà préchauffé par une autre instance, ou sans Ollama
