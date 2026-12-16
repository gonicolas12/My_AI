"""
Flux d'Ollama terminés sans fragment « done »

Pour /api/chat et /api/generate, un flux qui se termine sans « done: true » est
incomplet, même en HTTP 200 (documentation d'Ollama, page « Errors », 10/12/2026).
Cas connu en 0.40.22 : llama-server échoue en pleine génération, et le serveur
d'Ollama ne renvoie ni {"error": …} ni « done » (issue #19934). Les cinq boucles de
lecture l'écrivent dans la console, sauf quand My_AI a lui-même arrêté le flux (Stop,
on_token qui renvoie False, début de synthèse rejeté) ; le plan et l'appel avec
outils le traitent comme un {"error": …} quand rien n'en a été affiché. Rien ne
change quand « done » arrive. Aucun vrai Ollama n'est appelé ici.
"""

# Les flux testés sont des méthodes privées
# pylint: disable=protected-access

import json
import threading
from unittest import mock

import pytest

from core import agentic_executor, chat_orchestrator
from core.agentic_executor import AgenticExecutor
from core.chat_orchestrator import ChatOrchestrator
from models import local_llm
from models.local_llm import LocalLLM

INCOMPLETE = "flux d'Ollama incomplet, sans « done »"
THINKING = "Je cherche ce que la question demande."  # 38 caractères
TEXT = "Voici le début d'une réponse qui s'arrête"  # 41 caractères, sous le tampon de 120
LONG_TEXT = (
    "Une base de données vectorielle range des embeddings et les retrouve par "
    "similarité plutôt que par égalité exacte, ce qui sert à la recherche sémantique."
)


def _lines(content="", thinking="", done=False, tool_call=None):
    """Fragments d'un flux /api/chat : la réflexion, puis le texte par 10 caractères."""
    lines = [{"message": {"role": "assistant", "content": "", "thinking": thinking[i:i + 10]},
              "done": False} for i in range(0, len(thinking), 10)]
    lines += [{"message": {"role": "assistant", "content": content[i:i + 10]}, "done": False}
              for i in range(0, len(content), 10)]
    if tool_call:
        lines.append({"message": {"role": "assistant", "content": "",
                                  "tool_calls": [{"function": tool_call}]}, "done": False})
    if done:
        lines.append({"message": {"role": "assistant", "content": ""}, "done": True,
                      "done_reason": "stop", "eval_count": 12, "eval_duration": 1000})
    return lines


CUT_AFTER_TEXT = _lines(TEXT, THINKING)
CUT_BEFORE_TEXT = _lines("", THINKING)
WHOLE = _lines(TEXT, THINKING, done=True)


class _Stream:
    """Réponse streamée d'Ollama, en HTTP 200 : une ligne JSON par fragment."""

    status_code = 200

    def __init__(self, lines):
        self.lines = [json.dumps(line).encode() for line in lines]

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def iter_lines(self):
        yield from self.lines


class _Ollama:
    """Sert des flux écrits à l'avance et garde les requêtes reçues."""

    def __init__(self):
        self.streams = []
        self.requests = []

    def post(self, _url, **kwargs):
        self.requests.append(kwargs["json"])
        return _Stream(self.streams.pop(0))


@pytest.fixture(name="ollama")
def _served(monkeypatch):
    server = _Ollama()
    monkeypatch.setattr(chat_orchestrator, "_resilient_post", server.post)
    monkeypatch.setattr(local_llm, "_resilient_post", server.post)
    return server


def _llm():
    """LocalLLM sans __init__ (aucun appel à Ollama)."""
    llm = LocalLLM.__new__(LocalLLM)
    llm.is_ollama_available = True
    llm.model = "my_ai"
    llm.ollama_url = "http://127.0.0.1:9/api/generate"
    llm.chat_url = "http://127.0.0.1:9/api/chat"
    llm.timeout = 1
    llm.gen_temperature = 0.7
    llm.gen_num_ctx = 32768
    llm.conversation_history = []
    llm.max_history_length = 200
    llm._keep_recent_messages = 20
    llm._conversation_summary = ""
    return llm


def _reported(out):
    return [line for line in out.splitlines() if INCOMPLETE in line]


# ── LocalLLM.generate_stream (réponse affichée) ──────────────────────────────

@pytest.mark.parametrize("lines, received", [
    (CUT_AFTER_TEXT, f"{len(TEXT)} caractères reçus ({len(THINKING)} de réflexion en plus)"),
    (CUT_BEFORE_TEXT, f"0 caractères reçus ({len(THINKING)} de réflexion en plus)"),
], ids=["après du texte", "sans texte"])
def test_generate_stream_reports_a_stream_cut_without_done(ollama, capsys, lines, received):
    ollama.streams.append(lines)
    _llm().generate_stream("Bonjour", on_token=lambda _token: True,
                           on_thinking_token=lambda _token: True)

    assert _reported(capsys.readouterr().out) == [
        f"⚠️ [LocalLLM] generate_stream : {INCOMPLETE} : {received}"]


def test_generate_stream_whole_is_unchanged(ollama, capsys):
    ollama.streams.append(WHOLE)
    shown = []
    llm = _llm()
    answer = llm.generate_stream("Bonjour", on_token=shown.append)

    assert answer == TEXT and "".join(shown) == TEXT
    assert llm.conversation_history[-1] == {"role": "assistant", "content": TEXT}
    assert not _reported(capsys.readouterr().out)


@pytest.mark.parametrize("stop", ["on_token", "Stop"])
def test_generate_stream_stopped_by_my_ai_is_not_reported(ollama, capsys, stop):
    ollama.streams.append(CUT_AFTER_TEXT)
    if stop == "on_token":
        _llm().generate_stream("Bonjour", on_token=lambda _token: False)
    else:
        _llm().generate_stream("Bonjour", on_token=lambda _token: True,
                               is_interrupted_callback=lambda: True)

    assert not _reported(capsys.readouterr().out)


# ── Plan (appel interne) ─────────────────────────────────────────────────────

_PLAN = "1. Chercher la météo de Lyon sur internet\n2. Écrire la réponse avec les sources\n"


@pytest.mark.parametrize("lines", [
    _lines(_PLAN[:60]),  # coupé dans la deuxième étape
    _lines(""),
], ids=["après du texte", "sans texte"])
def test_a_plan_cut_without_done_gives_no_plan(ollama, capsys, lines):
    ollama.streams.append(lines)

    assert ChatOrchestrator()._generate_plan_stream("Cherche la météo", _llm()) == []
    assert len(_reported(capsys.readouterr().out)) == 1


def test_a_whole_plan_is_unchanged(ollama, capsys):
    ollama.streams.append(_lines(_PLAN, done=True))

    assert ChatOrchestrator()._generate_plan_stream("Cherche la météo", _llm()) == [
        "Chercher la météo de Lyon sur internet", "Écrire la réponse avec les sources"]
    assert not _reported(capsys.readouterr().out)


# ── Appel avec outils (smart_stream) ─────────────────────────────────────────

def _smart(ollama, lines, **options):
    ollama.streams.append(lines)
    shown = []
    result = ChatOrchestrator()._call_ollama_smart_stream(
        _llm(), [{"role": "user", "content": "Quel temps fera-t-il à Lyon ?"}], [],
        on_token=shown.append, **options)
    return result, shown


@pytest.mark.parametrize("lines, received", [
    (CUT_AFTER_TEXT, f"{len(TEXT)} caractères reçus ({len(THINKING)} de réflexion en plus)"),
    (CUT_BEFORE_TEXT, f"0 caractères reçus ({len(THINKING)} de réflexion en plus)"),
], ids=["après du texte", "sans texte"])
def test_a_tool_turn_cut_before_anything_is_shown_comes_back_empty(
        ollama, capsys, lines, received):
    """Comme après un {"error": …} : tour vide, rien d'affiché, run() le refait."""
    result, shown = _smart(ollama, lines)

    assert result["content"] == "" and result["tool_calls"] == []
    assert not result["streamed"] and not result["held"] and not shown
    assert _reported(capsys.readouterr().out) == [
        f"⚠️  [ChatOrchestrator] smart_stream : {INCOMPLETE} : {received}"]


def test_a_tool_call_received_whole_is_kept(ollama, capsys):
    call = {"name": "web_search", "arguments": {"query": "météo Lyon"}}
    result, shown = _smart(ollama, _lines("Je cherche.", tool_call=call))

    assert result["tool_calls"] == [{"function": call}] and result["content"] == ""
    assert not shown and len(_reported(capsys.readouterr().out)) == 1


def test_a_tool_turn_already_shown_is_left_as_it_is(ollama, capsys):
    """Déjà affiché : la ligne de console seulement (la forme de la réponse
    interrompue reste à choisir)."""
    result, shown = _smart(ollama, _lines(LONG_TEXT))

    assert result["content"] == LONG_TEXT and "".join(shown) == LONG_TEXT
    assert result["streamed"]
    assert len(_reported(capsys.readouterr().out)) == 1


def test_a_whole_tool_turn_is_unchanged(ollama, capsys):
    result, shown = _smart(ollama, WHOLE)

    assert result["content"] == TEXT and "".join(shown) == TEXT and result["streamed"]
    assert not _reported(capsys.readouterr().out)


def test_a_tool_turn_stopped_by_the_user_is_not_reported(ollama, capsys):
    result, _shown = _smart(ollama, CUT_AFTER_TEXT, is_interrupted_callback=lambda: True)

    assert result["content"] == ""
    assert not _reported(capsys.readouterr().out)


class _ChatLLM:
    """Ce que run() lit de LocalLLM, sans Ollama."""

    is_ollama_available = True
    model = "my_ai"
    chat_url = "http://127.0.0.1:9/api/chat"
    timeout = 1
    gen_temperature = 0.0
    gen_num_ctx = 2048

    def __init__(self):
        self.conversation_history = []

    def add_to_history(self, role, content):
        self.conversation_history.append({"role": role, "content": content})

    @staticmethod
    def parse_text_tool_call(_text, _names):
        return None

    @staticmethod
    def generate_stream(on_token=None, **_kwargs):
        if on_token:
            on_token("[relance sans outils]")
        return "[relance sans outils]"


def test_a_first_turn_cut_without_done_is_tried_once_more(ollama, capsys):
    """Le début coupé n'est jamais affiché : le même appel est refait une fois,
    et seule la réponse complète s'affiche."""
    answer = "Il fera beau à Lyon demain, avec 18 °C l'après-midi."
    ollama.streams.extend([_lines(TEXT), _lines(answer, done=True)])
    shown = []

    response = ChatOrchestrator().run(
        user_input="Quel temps fera-t-il à Lyon ?",
        tools=[{"type": "function", "function": {"name": "web_search"}}],
        tool_executor=lambda _name, _arguments: "",
        llm=_ChatLLM(), system_prompt="système", on_token=shown.append, plan=False,
    )

    assert response == answer and "".join(shown) == answer
    first, second = ollama.requests
    assert second["messages"] == first["messages"]
    assert len(_reported(capsys.readouterr().out)) == 1


# ── Synthèse (réponse affichée) ──────────────────────────────────────────────

def _synthesis(ollama, lines, on_token=lambda _token: True, **options):
    ollama.streams.append(lines)
    return ChatOrchestrator()._synthesis_pass(
        _llm(), [{"role": "user", "content": "Bonjour"}], "Bonjour", [],
        on_token, None, lambda _token: None, None, False, **options,
    )


@pytest.mark.parametrize("lines", [_lines(LONG_TEXT, THINKING), CUT_BEFORE_TEXT],
                         ids=["après du texte", "sans texte"])
def test_a_synthesis_cut_without_done_is_reported(ollama, capsys, lines):
    _synthesis(ollama, lines)

    assert len(_reported(capsys.readouterr().out)) == 1


def test_a_whole_synthesis_is_unchanged(ollama, capsys):
    assert _synthesis(ollama, _lines(LONG_TEXT, THINKING, done=True)) == (LONG_TEXT, None)
    assert not _reported(capsys.readouterr().out)


def test_a_synthesis_cut_by_my_ai_is_not_reported(ollama, capsys):
    _synthesis(ollama, _lines(LONG_TEXT), on_token=lambda _token: False)  # l'UI s'arrête
    _synthesis(ollama, _lines(LONG_TEXT), stop=["recherche"])  # séquence d'arrêt

    assert not _reported(capsys.readouterr().out)


# ── Conversation Code (AgenticExecutor) ──────────────────────────────────────

def _code_turn(lines, stop=None):
    executor = AgenticExecutor(ollama_chat_url="http://127.0.0.1:9/api/chat", model="my_ai")
    with mock.patch("core.agentic_executor.requests.post", return_value=_Stream(lines)), \
            mock.patch.object(agentic_executor.logger, "warning") as warning:
        text = executor._sync_call_llm_streaming(
            [{"role": "user", "content": "Lis main.py"}], 0, lambda *_args: None,
            stop or threading.Event())
    return text, warning


@pytest.mark.parametrize("lines, received", [(CUT_AFTER_TEXT, len(TEXT)),
                                             (CUT_BEFORE_TEXT, 0)],
                         ids=["après du texte", "sans texte"])
def test_the_code_conversation_logs_a_stream_cut_without_done(lines, received):
    _text, warning = _code_turn(lines)

    warning.assert_called_once_with(
        "Flux d'Ollama incomplet, sans « done » : %d caractères reçus", received)


def test_a_whole_code_turn_is_unchanged():
    text, warning = _code_turn(WHOLE)

    assert text == TEXT
    warning.assert_not_called()


def test_a_cancelled_code_turn_is_not_reported():
    stop = threading.Event()
    stop.set()
    text, warning = _code_turn(CUT_AFTER_TEXT, stop)

    assert text == ""
    warning.assert_not_called()
