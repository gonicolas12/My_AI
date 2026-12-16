"""
Fragment {"error": …} dans un flux d'Ollama (0.40.20 et suivantes)

Après une erreur de son parseur, Ollama n'envoie plus de morceau de réponse : le
flux se termine par {"error": "…"}, sans fragment « done » (commit 0af46ed4,
« server: ignore completion chunks after a parser error »). Les boucles de
lecture écrivent ce texte dans la console, pour que la cause d'un tour vide
paraisse ; rien ne change pour l'utilisateur : le tour reste vide, et
l'orchestrateur le refait une fois (test_chat_synthesis.py). Une réponse sans
outils (generate_stream) dont rien n'a été affiché est refaite une fois aussi,
comme une passe de la conversation Code (test_stream_incomplete.py). Aucun vrai
Ollama n'est appelé ici.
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

ERROR = "failed to parse tool call: unexpected end of JSON input"


class _ErrorStream:
    """Flux d'Ollama après une erreur du parseur : de la réflexion, puis
    l'erreur, sans fragment de fin."""

    status_code = 200

    def __init__(self):
        self.lines = [
            json.dumps({"message": {"role": "assistant", "content": "",
                                    "thinking": "Je cherche la météo"}, "done": False}).encode(),
            json.dumps({"error": ERROR}).encode(),
        ]

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def iter_lines(self):
        yield from self.lines


@pytest.fixture(name="sent")
def _error_streams(monkeypatch):
    """Chaque requête à Ollama reçoit ce flux ; les requêtes sont gardées."""
    sent = []

    def post(_url, **kwargs):
        sent.append(kwargs["json"])
        return _ErrorStream()

    monkeypatch.setattr(chat_orchestrator, "_resilient_post", post)
    monkeypatch.setattr(local_llm, "_resilient_post", post)
    return sent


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


def test_local_llm_prints_the_error_and_answers_nothing(sent, capsys):
    llm = _llm()
    answer = llm.generate_stream("Bonjour", on_token=lambda _token: True)

    assert answer == "" and llm.conversation_history == []
    assert f"generate_stream : erreur d'Ollama : {ERROR}" in capsys.readouterr().out
    # Rien n'a été affiché : la même demande, une fois de plus
    assert len(sent) == 2 and sent[0] == sent[1]


def test_the_orchestrator_turn_stays_empty_and_the_error_is_printed(sent, capsys):
    result = ChatOrchestrator()._call_ollama_smart_stream(
        _llm(), [{"role": "user", "content": "Quel temps fera-t-il à Lyon ?"}], [],
        on_token=lambda _token: True)

    # Tour vide, comme avant : run() le refait une fois avant tout outil
    assert result["content"] == "" and result["tool_calls"] == []
    assert f"smart_stream : erreur d'Ollama : {ERROR}" in capsys.readouterr().out
    assert len(sent) == 1


def test_the_plan_and_the_synthesis_print_the_error(sent, capsys):
    orchestrator = ChatOrchestrator()
    assert orchestrator._generate_plan_stream("Cherche la météo", _llm()) == []
    orchestrator._synthesis_pass(
        _llm(), [{"role": "user", "content": "Bonjour"}], "Bonjour", [],
        lambda _token: True, None, None, None, False,
    )
    out = capsys.readouterr().out
    assert f"plan : erreur d'Ollama : {ERROR}" in out
    assert f"synthèse : erreur d'Ollama : {ERROR}" in out
    assert sent


def test_the_code_conversation_logs_the_error():
    executor = AgenticExecutor(ollama_chat_url="http://127.0.0.1:9/api/chat", model="my_ai")
    with mock.patch("core.agentic_executor.requests.post",
                    side_effect=[_ErrorStream(), _ErrorStream()]) as post, \
            mock.patch.object(agentic_executor.logger, "warning") as warning:
        text = executor._sync_call_llm_streaming(
            [{"role": "user", "content": "Lis main.py"}], 0, lambda *_args: None,
            threading.Event())

    # La passe est refaite une fois (test_stream_incomplete.py), en vain ici
    assert text == "" and post.call_count == 2
    errors = [call for call in warning.call_args_list if call.args[0].startswith("Erreur")]
    assert errors == [mock.call("Erreur d'Ollama dans le flux : %s", ERROR)] * 2
