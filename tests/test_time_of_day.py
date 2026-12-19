"""
Tests de l'heure du PC donnée au modèle (core/time_of_day.py).

Sans elle, my_ai l'inventait : « Quelle heure est-il ? » recevait « 17:42 » puis
« 19h15 » à 12 h 58 (19/12/2026), ou « je n'ai pas accès à l'heure ». Elle change
chaque minute : dans le prompt système, ou dans le contexte de chaque tour, elle
ferait relire le prompt à Ollama. Seuls les messages qui en dépendent la reçoivent.
"""

import re
import types
from datetime import datetime

import pytest
from test_memory_chat import _context, _engine  # pylint: disable=import-error
from test_memory_chat import _kb, _ollama  # noqa: F401  pylint: disable=import-error,unused-import

from core.modelfile import with_modelfile
from core.time_of_day import about_time, time_note, turn_time_note

_NOTE = re.compile(r"CURRENT TIME: it is \d\d:\d\d on \w+, \w+ \d+, \d{4}, by the clock of the "
                   r"user's computer \(UTC[+-]\d\d:\d\d\)\.")


@pytest.mark.parametrize("message", [
    # Français
    "Quelle heure est-il ?", "t'as l’heure", "Il est quelle heure à New York",
    "Il me reste combien de temps avant 18h30 ?", "Mon train part à 15:12, je suis large ?",
    "Je mange quoi ce soir ?", "Il est trop tard pour un café ?", "Et maintenant ?", "et là ?",
    "Les magasins sont ouverts maintenant ?", "J'ai encore le temps d'aller à la poste ?",
    # Anglais
    "What time is it?", "what’s the time in Tokyo", "Is it too late to call my mum?",
    "How long until 6 pm", "Are shops open right now?", "What should I cook tonight?",
    "Is the shop open at night?",
    # Les dix autres langues
    "¿Qué hora es?", "¿Es tarde para llamar?", "Wie spät ist es?", "Wie viel Uhr ist es?",
    "Was soll ich heute Abend kochen?", "Che ora è?", "Che ore sono?", "Que horas são?",
    "É tarde para ligar?", "Hoe laat is het?", "Который час?", "Сколько времени?",
    "现在几点？", "今晚吃什么？", "今何時ですか？", "지금 몇 시예요?", "كم الساعة الآن؟",
])
def test_a_message_that_depends_on_the_time_is_recognised(message):
    assert about_time(message)
    assert _NOTE.match(turn_time_note(message))


@pytest.mark.parametrize("message", [
    "", None,
    # Saluer n'est pas demander l'heure
    "Bonjour", "Bonsoir !", "Bonne soirée", "Good morning!", "Good evening", "Good night",
    "Buenas noches",
    "Guten Abend!", "Buona sera", "Boa noite", "Goedemorgen", "Goedenavond", "Доброе утро",
    "早上好", "صباح الخير",
    # Ni la date, déjà dans le prompt système, ni un ordre, ni une suite
    "Quel jour sommes-nous ?", "What day is it today?", "今日は何曜日ですか？", "今天星期几？",
    "Maintenant, corrige la fonction.", "Ora correggi il codice", "On verra plus tard",
    "See you later", "más tarde", "mais tarde", "più tardi", "später", "amanhã",
    "Écris une fonction Python qui trie une liste", "Explique la complexité en temps du tri",
    "Crée un fichier info.txt dans Téléchargements", "show me the latest file",
    "Laat me het bestand zien", "时间复杂度是什么？", "часто",
])
def test_any_other_message_goes_without_the_time(message):
    assert not about_time(message)
    assert turn_time_note(message) == ""


def test_the_note_gives_the_time_of_the_computer():
    note = time_note(datetime(2026, 12, 19, 9, 5))

    assert note.startswith("CURRENT TIME: it is 09:05 on Saturday, December 19, 2026, by the clock")
    assert _NOTE.match(note)
    # À une question sur l'heure d'un rendez-vous ou d'un document, pas celle du PC
    assert "not that of an appointment, an event or a document" in note


def test_the_chat_gets_the_time_only_when_the_message_depends_on_it(kb, ollama):
    """Le prompt système ne change pas : Ollama le garde, et l'historique avec lui."""
    ollama.replies += ["Il est 12:54.", "Un tri rapide partage la liste."]
    engine = _engine(kb)

    engine.process_query_stream("Quelle heure est-il ?", on_token=lambda _t: None)
    engine.process_query_stream("Comment marche un tri rapide ?", on_token=lambda _t: None)

    asked, other = ollama.requests[0], ollama.requests[-1]
    assert _NOTE.search(_context(asked))
    # Dernière consigne : la langue de la réponse, comme pour tout autre message
    assert _context(asked).endswith("\n\nRéponds toujours en français.")
    assert "CURRENT TIME" not in _context(other)
    assert asked["messages"][0] == other["messages"][0]
    assert "CURRENT TIME" not in asked["messages"][0]["content"]


def test_a_memory_request_alone_goes_without_the_time(kb, ollama):
    """« Retiens que… » n'attend qu'une confirmation, même si le fait contient une heure."""
    engine = _engine(kb)

    engine.process_query_stream("Retiens que je me lève à 7 heures", on_token=lambda _t: None)

    sent = [message["content"] for request in ollama.requests for message in request["messages"]]
    sent += engine.local_ai.local_llm.streamed_systems
    assert sent and not any("CURRENT TIME" in text for text in sent)


def test_the_agents_know_the_time_too():
    # pylint: disable=import-outside-toplevel,protected-access
    from models.ai_agents import AIAgent

    agent = AIAgent.__new__(AIAgent)  # sans __init__ : aucun appel à Ollama
    agent.task_history = []

    assert _NOTE.search(agent._build_prompt("Propose un programme pour ce soir", None))
    assert "CURRENT TIME" not in agent._build_prompt("Écris un tri rapide", None)


def test_the_api_and_the_command_line_know_the_time_too():
    # pylint: disable=import-outside-toplevel,protected-access
    from models.custom_ai_model import CustomAIModel

    model = types.SimpleNamespace(_has_documents_in_memory=lambda: False)

    system = CustomAIModel._ollama_system_prompt(model, "Quelle heure est-il ?", None, "TEST")
    assert system.startswith(with_modelfile(tools=False)) and _NOTE.search(system)
    assert CustomAIModel._ollama_system_prompt(model, "Quel jour est-on ?", None, "TEST") is None
