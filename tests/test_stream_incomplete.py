"""
Flux d'Ollama coupés : terminés sans fragment « done »

Pour /api/chat et /api/generate, un flux qui se termine sans « done: true » est
incomplet, même en HTTP 200 (documentation d'Ollama, page « Errors », 10/12/2026).
Cas connu en 0.40.22 : llama-server échoue en pleine génération, et le serveur
d'Ollama ne renvoie ni {"error": …} ni « done » (issue #19934). Les cinq boucles de
lecture l'écrivent dans la console, sauf quand My_AI a lui-même arrêté le flux (Stop,
on_token qui renvoie False, début de synthèse rejeté) ; le plan et l'appel avec
outils le traitent comme un {"error": …} quand rien n'en a été affiché.

Pour la réponse affichée, un flux coupé par Ollama (sans « done », par un
{"error": …} ou une exception en cours de lecture) est :
  A. redemandé une fois s'il n'en a rien été affiché ;
  B. gardé tel qu'affiché sinon, mais rangé comme interrompu : suivi d'une note dans
     l'historique du modèle, et montré « Réponse interrompue » (test_chat_service.py).
Une passe de la conversation Code coupée par Ollama est refaite une fois, sur le même
segment, dont le texte coupé est d'abord vidé. Rien ne change quand « done » arrive.
Aucun vrai Ollama n'est appelé ici.
"""

# Les flux testés sont des méthodes privées
# pylint: disable=protected-access

import json
import threading
from types import SimpleNamespace
from unittest import mock

import pytest
import requests

from core import agentic_executor, chat_orchestrator
from core.agentic_executor import AgenticExecutor
from core.chat_orchestrator import ChatOrchestrator
from models import local_llm
from models.local_llm import LocalLLM

INCOMPLETE = "flux d'Ollama incomplet, sans « done »"
ERROR = "an error was encountered while running the model: connection forcibly closed"
THINKING = "Je cherche ce que la question demande."  # 38 caractères
TEXT = "Voici le début d'une réponse qui s'arrête"  # 41 caractères, sous le tampon de 120
LONG_TEXT = (
    "Une base de données vectorielle range des embeddings et les retrouve par "
    "similarité plutôt que par égalité exacte, ce qui sert à la recherche sémantique."
)
NOTE = LocalLLM.CUT_ANSWER_NOTE
SYNTHESIS_CUT = "flux d'Ollama coupé"


def _lines(content="", thinking="", done=False, tool_call=None, error=None):
    """Fragments d'un flux /api/chat : la réflexion, puis le texte par 10 caractères."""
    lines = [{"message": {"role": "assistant", "content": "", "thinking": thinking[i:i + 10]},
              "done": False} for i in range(0, len(thinking), 10)]
    lines += [{"message": {"role": "assistant", "content": content[i:i + 10]}, "done": False}
              for i in range(0, len(content), 10)]
    if tool_call:
        lines.append({"message": {"role": "assistant", "content": "",
                                  "tool_calls": [{"function": tool_call}]}, "done": False})
    if error:
        lines.append({"error": error})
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
    ollama.streams.extend([lines, WHOLE])
    _llm().generate_stream("Bonjour", on_token=lambda _token: True,
                           on_thinking_token=lambda _token: True)

    assert _reported(capsys.readouterr().out) == [
        f"⚠️ [LocalLLM] generate_stream : {INCOMPLETE} : {received}"]


@pytest.mark.parametrize("lines", [CUT_BEFORE_TEXT, _lines("", THINKING, error=ERROR)],
                         ids=["sans done", "{error}"])
def test_generate_stream_cut_before_any_text_is_asked_once_more(ollama, capsys, lines):
    """A : rien n'en a été affiché, la même demande est refaite une fois."""
    ollama.streams.extend([lines, WHOLE])
    shown = []
    llm = _llm()
    answer = llm.generate_stream("Bonjour", on_token=shown.append)

    assert answer == TEXT and "".join(shown) == TEXT
    first, second = ollama.requests
    assert second == first
    assert llm.conversation_history[-1] == {"role": "assistant", "content": TEXT}
    assert llm.last_cut_at is None
    assert "generate_stream : flux coupé avant tout texte → nouvel essai" in (
        capsys.readouterr().out)


def test_generate_stream_cut_twice_before_any_text_answers_nothing(ollama):
    ollama.streams.extend([CUT_BEFORE_TEXT, CUT_BEFORE_TEXT])
    llm = _llm()

    assert llm.generate_stream("Bonjour", on_token=lambda _token: True) == ""
    assert len(ollama.requests) == 2 and llm.conversation_history == []


@pytest.mark.parametrize("lines", [CUT_AFTER_TEXT, _lines(TEXT, THINKING, error=ERROR)],
                         ids=["sans done", "{error}"])
def test_generate_stream_cut_after_text_is_kept_as_interrupted(ollama, lines):
    """B : la réponse affichée reste, sans nouvel essai, mais l'historique du modèle
    la dit coupée."""
    ollama.streams.append(lines)
    shown = []
    llm = _llm()
    answer = llm.generate_stream("Bonjour", on_token=shown.append)

    assert answer == TEXT and "".join(shown) == TEXT
    assert len(ollama.requests) == 1
    assert llm.conversation_history[-2:] == [
        {"role": "user", "content": "Bonjour"},
        {"role": "assistant", "content": TEXT + NOTE},
    ]
    assert llm.last_cut_at is not None


def test_generate_stream_whole_is_unchanged(ollama, capsys):
    ollama.streams.append(WHOLE)
    shown = []
    llm = _llm()
    answer = llm.generate_stream("Bonjour", on_token=shown.append)

    assert answer == TEXT and "".join(shown) == TEXT
    assert llm.conversation_history[-1] == {"role": "assistant", "content": TEXT}
    assert llm.last_cut_at is None and len(ollama.requests) == 1
    assert not _reported(capsys.readouterr().out)


@pytest.mark.parametrize("stop", ["on_token", "Stop"])
def test_generate_stream_stopped_by_my_ai_is_not_reported(ollama, capsys, stop):
    ollama.streams.append(CUT_AFTER_TEXT)
    llm = _llm()
    if stop == "on_token":
        llm.generate_stream("Bonjour", on_token=lambda _token: False)
    else:
        llm.generate_stream("Bonjour", on_token=lambda _token: True,
                            is_interrupted_callback=lambda: True)

    assert not _reported(capsys.readouterr().out)
    assert len(ollama.requests) == 1 and llm.last_cut_at is None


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
    assert not result["streamed"] and not result["held"] and not result["cut"]
    assert not shown
    assert _reported(capsys.readouterr().out) == [
        f"⚠️  [ChatOrchestrator] smart_stream : {INCOMPLETE} : {received}"]


def test_a_tool_turn_ended_by_an_error_before_anything_is_shown_comes_back_empty(ollama):
    """Le début retenu dans le tampon n'est plus affiché comme une réponse entière."""
    result, shown = _smart(ollama, _lines(TEXT, error=ERROR))

    assert result["content"] == "" and not result["cut"] and not shown


def test_a_tool_call_received_whole_is_kept(ollama, capsys):
    call = {"name": "web_search", "arguments": {"query": "météo Lyon"}}
    result, shown = _smart(ollama, _lines("Je cherche.", tool_call=call))

    assert result["tool_calls"] == [{"function": call}] and result["content"] == ""
    assert not shown and len(_reported(capsys.readouterr().out)) == 1


@pytest.mark.parametrize("lines", [_lines(LONG_TEXT), _lines(LONG_TEXT, error=ERROR)],
                         ids=["sans done", "{error}"])
def test_a_tool_turn_already_shown_is_kept_and_marked_cut(ollama, lines):
    result, shown = _smart(ollama, lines)

    assert result["content"] == LONG_TEXT and "".join(shown) == LONG_TEXT
    assert result["streamed"] and result["cut"]


def test_a_whole_tool_turn_is_unchanged(ollama, capsys):
    result, shown = _smart(ollama, WHOLE)

    assert result["content"] == TEXT and "".join(shown) == TEXT and result["streamed"]
    assert not result["cut"]
    assert not _reported(capsys.readouterr().out)


def test_a_tool_turn_stopped_by_the_user_is_not_reported(ollama, capsys):
    result, _shown = _smart(ollama, CUT_AFTER_TEXT, is_interrupted_callback=lambda: True)

    assert result["content"] == "" and not result["cut"]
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
        self.cut_answers = []

    def add_to_history(self, role, content):
        self.conversation_history.append({"role": role, "content": content})

    def record_cut_answer(self, prompt, text):
        self.cut_answers.append((prompt, text))

    @staticmethod
    def parse_text_tool_call(_text, _names):
        return None

    @staticmethod
    def generate_stream(on_token=None, **_kwargs):
        if on_token:
            on_token("[relance sans outils]")
        return "[relance sans outils]"


def _run(llm, shown):
    return ChatOrchestrator().run(
        user_input="Quel temps fera-t-il à Lyon ?",
        tools=[{"type": "function", "function": {"name": "web_search"}}],
        tool_executor=lambda _name, _arguments: "",
        llm=llm, system_prompt="système", on_token=shown.append, plan=False,
    )


def test_a_first_turn_cut_without_done_is_tried_once_more(ollama, capsys):
    """Le début coupé n'est jamais affiché : le même appel est refait une fois,
    et seule la réponse complète s'affiche."""
    answer = "Il fera beau à Lyon demain, avec 18 °C l'après-midi."
    ollama.streams.extend([_lines(TEXT), _lines(answer, done=True)])
    shown = []
    llm = _ChatLLM()

    assert _run(llm, shown) == answer and "".join(shown) == answer
    first, second = ollama.requests
    assert second["messages"] == first["messages"]
    assert len(_reported(capsys.readouterr().out)) == 1
    assert not llm.cut_answers
    assert llm.conversation_history[-1] == {"role": "assistant", "content": answer}


def test_a_direct_answer_cut_after_it_is_shown_is_kept_as_interrupted(ollama):
    ollama.streams.append(_lines(LONG_TEXT))
    shown = []
    llm = _ChatLLM()

    assert _run(llm, shown) == LONG_TEXT and "".join(shown) == LONG_TEXT
    assert len(ollama.requests) == 1
    assert llm.cut_answers == [("Quel temps fera-t-il à Lyon ?", LONG_TEXT)]
    assert llm.conversation_history == []


# ── Synthèse (réponse affichée) ──────────────────────────────────────────────

def _synthesis(ollama, lines, on_token=lambda _token: True, screen_head=False, **options):
    ollama.streams.append(lines)
    orchestrator = ChatOrchestrator()
    result = orchestrator._synthesis_pass(
        _llm(), [{"role": "user", "content": "Bonjour"}], "Bonjour", [],
        on_token, None, lambda _token: None, None, screen_head, **options,
    )
    return orchestrator, result


@pytest.mark.parametrize("lines", [_lines(LONG_TEXT, THINKING), CUT_BEFORE_TEXT],
                         ids=["après du texte", "sans texte"])
def test_a_synthesis_cut_without_done_is_reported(ollama, capsys, lines):
    _synthesis(ollama, lines)

    assert len(_reported(capsys.readouterr().out)) == 1


@pytest.mark.parametrize("lines", [_lines(LONG_TEXT, THINKING),
                                   _lines(LONG_TEXT, THINKING, error=ERROR)],
                         ids=["sans done", "{error}"])
def test_a_synthesis_cut_after_text_is_kept_as_interrupted(ollama, lines):
    shown = []
    orchestrator, result = _synthesis(ollama, lines, on_token=shown.append)

    assert result == (LONG_TEXT, None) and "".join(shown) == LONG_TEXT
    assert orchestrator._synthesis_cut


@pytest.mark.parametrize("lines, screen_head", [
    (CUT_BEFORE_TEXT, False),
    (_lines(TEXT), True),  # début plus court que celui retenu avant affichage
    (_lines(TEXT, error=ERROR), True),
], ids=["sans texte", "début retenu", "début retenu, {error}"])
def test_a_synthesis_cut_before_anything_is_shown_is_rejected(ollama, lines, screen_head):
    """A : rejetée comme un début invalide, elle est refaite à part ; le début coupé
    n'est plus affiché comme une réponse entière."""
    shown = []
    orchestrator, result = _synthesis(ollama, lines, on_token=shown.append,
                                      screen_head=screen_head)

    assert result == ("", SYNTHESIS_CUT) and not shown
    assert not orchestrator._synthesis_cut


def test_a_whole_synthesis_is_unchanged(ollama, capsys):
    orchestrator, result = _synthesis(ollama, _lines(LONG_TEXT, THINKING, done=True))

    assert result == (LONG_TEXT, None) and not orchestrator._synthesis_cut
    assert not _reported(capsys.readouterr().out)


def test_a_synthesis_cut_by_my_ai_is_not_reported(ollama, capsys):
    _synthesis(ollama, _lines(LONG_TEXT), on_token=lambda _token: False)  # l'UI s'arrête
    _synthesis(ollama, _lines(LONG_TEXT), stop=["recherche"])  # séquence d'arrêt

    assert not _reported(capsys.readouterr().out)


_TOOL_MESSAGES = [
    {"role": "system", "content": "Système"},
    {"role": "user", "content": "Que sont les bases vectorielles ?"},
    {"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "read_file", "arguments": {"path": "notes.md"}}}]},
    {"role": "tool", "content": "Notes sur les bases de données vectorielles."},
]


def _stream_synthesis(llm, shown):
    return ChatOrchestrator()._stream_synthesis(
        messages=list(_TOOL_MESSAGES), user_input="Que sont les bases vectorielles ?",
        llm=llm, on_token=shown.append, is_interrupted_callback=None,
        tool_calls_log=[{"tool": "read_file", "arguments": {"path": "notes.md"}}],
        loop_start=2,
    )


def test_a_synthesis_cut_before_it_is_shown_is_made_again_apart(ollama):
    ollama.streams.extend([_lines(TEXT), _lines(LONG_TEXT, done=True)])
    shown = []
    llm = _llm()

    assert _stream_synthesis(llm, shown) == LONG_TEXT and "".join(shown) == LONG_TEXT
    assert len(ollama.requests) == 2
    assert llm.conversation_history[-1] == {"role": "assistant", "content": LONG_TEXT}
    assert llm.last_cut_at is None


def test_a_synthesis_cut_after_it_is_shown_is_kept_as_interrupted(ollama):
    long_answer = LONG_TEXT + " " + LONG_TEXT  # plus long que le début retenu (160)
    ollama.streams.append(_lines(long_answer))
    shown = []
    llm = _llm()

    assert _stream_synthesis(llm, shown) == long_answer and "".join(shown) == long_answer
    assert len(ollama.requests) == 1
    assert llm.conversation_history[-1] == {"role": "assistant",
                                            "content": long_answer + NOTE}
    assert llm.last_cut_at is not None


# ── Conversation Code (AgenticExecutor) ──────────────────────────────────────

INCOMPLETE_LOG = "Flux d'Ollama incomplet, sans « done » : %d caractères reçus"
RETRY_LOG = "Flux d'Ollama coupé : nouvel essai de la passe (segment %d)"


class _BrokenStream(_Stream):
    """Connexion coupée en pleine lecture, après les fragments donnés."""

    def iter_lines(self):
        yield from self.lines
        raise requests.exceptions.ChunkedEncodingError("Connection broken")


class _HttpError(_Stream):
    """Réponse d'Ollama en erreur, avant tout flux."""

    status_code = 500
    text = "erreur du serveur"


def _code_turn(*streams, stop=None):
    """Une passe de la conversation Code (segment 3) ; une réponse par requête."""
    executor = AgenticExecutor(ollama_chat_url="http://127.0.0.1:9/api/chat", model="my_ai")
    chunks = []
    with mock.patch("core.agentic_executor.requests.post", side_effect=list(streams)) as post, \
            mock.patch.object(agentic_executor.logger, "warning") as warning:
        text = executor._sync_call_llm_streaming(
            [{"role": "user", "content": "Lis main.py"}], 3,
            lambda chunk, segment: chunks.append((segment, chunk)),
            stop or threading.Event())
    return SimpleNamespace(text=text, posts=post.call_count, chunks=chunks,
                           warnings=[call.args for call in warning.call_args_list])


@pytest.mark.parametrize("lines, received", [(CUT_AFTER_TEXT, len(TEXT)),
                                             (CUT_BEFORE_TEXT, 0)],
                         ids=["après du texte", "sans texte"])
def test_a_code_pass_cut_without_done_is_made_once_more(lines, received):
    """La même passe, sur le même segment : son texte coupé est d'abord vidé (un
    segment vide n'est pas affiché), puis remplacé par celui du nouvel essai."""
    turn = _code_turn(_Stream(lines), _Stream(WHOLE))

    assert turn.text == TEXT and turn.posts == 2
    assert turn.warnings == [(INCOMPLETE_LOG, received), (RETRY_LOG, 3)]
    assert {segment for segment, _chunk in turn.chunks} == {3}
    cleared = turn.chunks.index((3, ""))
    retried = [chunk for _segment, chunk in turn.chunks[cleared + 1:]]
    assert retried and all(chunk and TEXT.startswith(chunk) for chunk in retried)


@pytest.mark.parametrize("first", [
    _Stream(_lines(TEXT, error=ERROR)),
    _BrokenStream(_lines(TEXT)),
], ids=["{error}", "connexion coupée"])
def test_a_code_pass_ended_by_ollama_is_made_once_more(first):
    turn = _code_turn(first, _Stream(WHOLE))

    assert turn.text == TEXT and turn.posts == 2
    assert (RETRY_LOG, 3) in turn.warnings and (3, "") in turn.chunks


def test_a_code_pass_cut_twice_keeps_the_second_text():
    turn = _code_turn(_Stream(CUT_AFTER_TEXT), _Stream(_lines(TEXT[:20])))

    assert turn.text == TEXT[:20] and turn.posts == 2
    assert turn.warnings.count((RETRY_LOG, 3)) == 1


@pytest.mark.parametrize("first, text", [
    (requests.exceptions.ConnectionError("Ollama injoignable"),
     "[Erreur LLM : Ollama injoignable]"),
    (_HttpError([]), "[Erreur LLM HTTP 500]"),
], ids=["injoignable", "HTTP 500"])
def test_a_code_pass_that_never_started_is_not_made_again(first, text):
    turn = _code_turn(first, _Stream(WHOLE))

    assert turn.text == text and turn.posts == 1 and (RETRY_LOG, 3) not in turn.warnings


def test_a_whole_code_turn_is_unchanged():
    turn = _code_turn(_Stream(WHOLE))

    assert turn.text == TEXT and turn.posts == 1
    assert not turn.warnings and (3, "") not in turn.chunks


def test_a_cancelled_code_turn_is_not_reported():
    stop = threading.Event()
    stop.set()
    turn = _code_turn(_Stream(CUT_AFTER_TEXT), stop=stop)

    assert turn.text == "" and turn.posts == 1 and not turn.warnings
