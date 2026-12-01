"""
Tests du contexte du tour, envoyé entre l'historique et la question
(models/local_llm.py).

Avec un modèle hybride comme qwen3.5, Ollama ne reprend la lecture d'un prompt
que depuis un point de sauvegarde, posé 4 tokens et un lot avant la fin de
chaque prompt lu ; il efface ceux qui suivent l'endroit où le prompt suivant
diffère. Les faits mémorisés, les documents et la consigne de langue, qui
changent d'un tour à l'autre, sortent donc du prompt système : ils précèdent
la question dans un message « system » jamais gardé dans l'historique, et le
prompt est d'abord lu jusqu'à la fin de l'historique (amorce). Tant que ce
contexte ne change pas, il reste où il a été envoyé, et le prompt ne fait que
s'allonger ; quand il change, Ollama repart de la fin de l'historique du tour
qui l'avait reçu, sans relire le prompt système ni ce qui précède.

Mesuré le 01/12/2026 (my_ai, historique de 2 600 tokens) : 60 tokens relus par
le vrai appel, 80 par un tour au contexte inchangé, contre tout l'historique
avec les faits dans le prompt système. Le contexte précède la question, qui
reste la dernière chose lue : placé après elle, le modèle répondait en texte
au lieu d'appeler l'outil (51 premiers tours sur 110 avec l'outil attendu,
contre 80).
"""

import copy
import json

import pytest

import models.local_llm as local_llm
from models.local_llm import LocalLLM

_SYSTEM = {"role": "system", "content": "SYSTÈME"}
_HISTORY = [
    {"role": "user", "content": "Bonjour"},
    {"role": "assistant", "content": "Bonjour Sophie !"},
]
_CONTEXT = "MÉMOIRE PERSISTANTE : …\n\nRéponds toujours en français."
_TURN_CONTEXT = {"role": "system", "content": _CONTEXT}
_ANSWER = {"role": "assistant", "content": "Ton chat s'appelle Félix."}


class _Reply:
    """Réponse d'Ollama, lue en flux (réponse) ou d'un bloc (amorce)."""

    def __init__(self, text=_ANSWER["content"], status_code=200):
        self.status_code = status_code
        self.lines = [
            json.dumps({"message": {"content": text}}).encode(),
            json.dumps({"message": {"content": ""}, "done": True}).encode(),
        ]

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def iter_lines(self):
        yield from self.lines


@pytest.fixture(name="sent")
def _sent(monkeypatch):
    """Requêtes reçues par le faux Ollama, copiées à l'envoi."""
    requests = []

    def fake_post(_url, **kwargs):
        requests.append(copy.deepcopy(kwargs["json"]))
        return _Reply()

    monkeypatch.setattr(local_llm, "_resilient_post", fake_post)
    monkeypatch.setattr(LocalLLM, "_prime_think", {})
    return requests


def _llm(history=_HISTORY):
    llm = LocalLLM.__new__(LocalLLM)  # sans __init__ : aucun appel à Ollama
    llm.is_ollama_available = True
    llm.model = "my_ai"
    llm.chat_url = "http://127.0.0.1:9/api/chat"
    llm.timeout = 1
    llm.gen_temperature = 0.0
    llm.gen_num_ctx = 32768
    llm.max_history_length = 200
    llm.conversation_history = copy.deepcopy(list(history))
    return llm


def _primes(sent):
    return [request for request in sent if request["options"]["num_predict"] == 1]


def test_the_turn_context_comes_before_the_question_and_stays_out_of_the_history(sent):
    llm = _llm()
    question = {"role": "user", "content": "Comment s'appelle mon chat ?"}

    answer = llm.generate_stream(question["content"], system_prompt="SYSTÈME", context=_CONTEXT)

    assert answer == _ANSWER["content"]
    _prime, request = sent
    # La question reste la dernière chose lue : avec le contexte après elle, le
    # modèle répondait en texte au lieu d'appeler l'outil
    assert request["messages"] == [_SYSTEM, *_HISTORY, _TURN_CONTEXT, question]
    assert llm.conversation_history == [*_HISTORY, question, _ANSWER]


def test_the_prompt_is_first_read_up_to_the_end_of_the_history(sent):
    llm = _llm()

    llm.generate_stream("Comment s'appelle mon chat ?", system_prompt="SYSTÈME", context=_CONTEXT)

    prime, request = sent
    assert prime["messages"] == [_SYSTEM, *_HISTORY] == request["messages"][:-2]
    # Un seul token, sans « think » après une réponse : Ollama prolonge ce message, le
    # prompt s'arrête à son dernier mot, et le vrai appel repart de là
    assert prime["options"]["num_predict"] == 1
    assert prime["think"] is False and prime["stream"] is False
    # Même fenêtre que la réponse : une autre ferait recharger le modèle
    assert prime["options"]["num_ctx"] == request["options"]["num_ctx"] == 32768


def test_a_new_conversation_is_primed_with_thinking(sent):
    """Prompt système seul : avec « think », le prompt se termine assez tôt pour que le
    point de sauvegarde « 4 tokens avant la fin » précède le contexte."""
    llm = _llm(history=[])

    llm.generate_stream("Bonjour", system_prompt="SYSTÈME", context=_CONTEXT)

    prime, request = sent
    assert prime["messages"] == [_SYSTEM] and prime["think"] is True
    assert request["messages"] == [_SYSTEM, _TURN_CONTEXT, {"role": "user", "content": "Bonjour"}]


def test_without_turn_context_nothing_is_added(sent):
    llm = _llm()

    llm.generate_stream("Comment s'appelle mon chat ?", system_prompt="SYSTÈME")
    llm.generate_stream("Et mon chien ?", system_prompt="SYSTÈME", context="  ")

    assert [request["options"]["num_predict"] for request in sent] == [8192, 8192]
    assert all(message["role"] != "system" for message in sent[0]["messages"][1:])
    assert all(message["role"] != "system" for message in sent[1]["messages"][1:])


def test_an_unchanged_turn_context_stays_where_it_was_sent(sent):
    """Même contexte au tour suivant (ou au nouvel essai du même tour, après une réponse
    écartée) : il reste devant la question qui l'a reçu. Le prompt ne fait que
    s'allonger, sans amorce : Ollama ne lit que la réponse et la nouvelle question."""
    llm = _llm()

    llm.generate_stream("Comment s'appelle mon chat ?", system_prompt="SYSTÈME", context=_CONTEXT)
    llm.generate_stream("Et mon chien ?", system_prompt="SYSTÈME", context=_CONTEXT)

    _prime, first, second = sent
    assert second["options"]["num_predict"] == 8192
    assert second["messages"] == [
        *first["messages"], _ANSWER, {"role": "user", "content": "Et mon chien ?"}]
    assert all(message["role"] != "system" for message in llm.conversation_history)


def test_a_changed_turn_context_is_sent_again_before_the_question(sent):
    """Langue, fait retenu ou oublié, document : l'ancien contexte quitte le prompt, le
    nouveau précède la question, après une amorce qui s'arrête à l'historique."""
    llm = _llm()
    changed = _CONTEXT.replace("français", "anglais")

    llm.generate_stream("Comment s'appelle mon chat ?", system_prompt="SYSTÈME", context=_CONTEXT)
    llm.generate_stream("And my dog?", system_prompt="SYSTÈME", context=changed)

    _first_prime, _first, prime, second = sent
    conversation = [_SYSTEM, *_HISTORY,
                    {"role": "user", "content": "Comment s'appelle mon chat ?"}, _ANSWER]
    assert prime["options"]["num_predict"] == 1 and prime["messages"] == conversation
    assert second["messages"] == [*conversation, {"role": "system", "content": changed},
                                  {"role": "user", "content": "And my dog?"}]


def test_an_unchanged_turn_context_is_sent_again_after_a_few_turns(sent):
    """Il ne s'éloigne pas de la question, et le point de sauvegarde de son amorce reste
    récent pour le jour où il changera."""
    llm = _llm()

    for number in range(LocalLLM.CONTEXT_KEPT_TURNS + 2):
        llm.generate_stream(f"Question {number}", system_prompt="SYSTÈME", context=_CONTEXT)

    assert len(_primes(sent)) == 2
    assert len(_primes(sent)[1]["messages"]) == 1 + len(_HISTORY) + 2 * (
        LocalLLM.CONTEXT_KEPT_TURNS + 1)
    last = sent[-1]["messages"]
    assert [message["content"] for message in last if message["role"] == "system"] == [
        "SYSTÈME", _CONTEXT]
    assert last[-2:] == [_TURN_CONTEXT, {
        "role": "user", "content": f"Question {LocalLLM.CONTEXT_KEPT_TURNS + 1}"}]


def test_the_turn_context_is_sent_again_once_the_history_is_rewritten(sent):
    """Historique résumé, tour modifié ou conversation effacée : la question qui portait
    le contexte n'est plus à sa place."""
    llm = _llm()

    llm.generate_stream("Comment s'appelle mon chat ?", system_prompt="SYSTÈME", context=_CONTEXT)
    llm.conversation_history[:] = [{"role": "user", "content": "Autre conversation"},
                                   {"role": "assistant", "content": "Oui ?"}]
    llm.generate_stream("Et mon chien ?", system_prompt="SYSTÈME", context=_CONTEXT)
    llm.clear_history()
    llm.generate_stream("Comment s'appelle mon chat ?", system_prompt="SYSTÈME", context=_CONTEXT)

    assert [request["options"]["num_predict"] for request in sent] == [1, 8192] * 3
    for request in sent[1::2]:
        assert request["messages"][-2] == _TURN_CONTEXT
        assert sum(message["role"] == "system" for message in request["messages"]) == 2


def test_priming_sends_the_tools_of_the_real_call(sent):
    llm = _llm()
    tools = [{"type": "function", "function": {"name": "web_search"}}]
    messages = [_SYSTEM, *_HISTORY]

    assert llm.prime_prompt(messages, tools) is True

    (prime,) = sent
    assert prime["tools"] == tools and prime["messages"] == messages
    assert llm.conversation_history == _HISTORY  # l'amorce ne laisse aucune trace


def test_priming_a_model_without_thinking(monkeypatch):
    """Ollama refuse « think » (HTTP 400) pour un modèle sans réflexion : l'amorce est
    refaite sans, puis envoyée ainsi d'emblée pour ce modèle."""
    sent = []

    def fake_post(_url, **kwargs):
        sent.append(kwargs["json"]["think"])
        return _Reply(status_code=400 if kwargs["json"]["think"] else 200)

    monkeypatch.setattr(local_llm, "_resilient_post", fake_post)
    monkeypatch.setattr(LocalLLM, "_prime_think", {})
    llm = _llm()

    assert llm.prime_prompt([_SYSTEM]) is True
    assert llm.prime_prompt([_SYSTEM]) is True

    assert sent == [True, False, False]


def test_priming_failure_does_not_stop_the_answer(monkeypatch):
    """Ollama en panne pendant l'amorce : la réponse est tout de même demandée."""
    calls = []

    def fake_post(_url, **kwargs):
        calls.append(kwargs["json"]["options"]["num_predict"])
        if kwargs["json"]["options"]["num_predict"] == 1:
            raise ConnectionError("Ollama ne répond pas")
        return _Reply()

    monkeypatch.setattr(local_llm, "_resilient_post", fake_post)
    monkeypatch.setattr(LocalLLM, "_prime_think", {})
    llm = _llm()

    assert llm.prime_prompt([_SYSTEM]) is False
    assert llm.generate_stream("Bonjour", context=_CONTEXT) == _ANSWER["content"]
    assert calls == [1, 1, 8192]
