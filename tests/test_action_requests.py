"""
Demande d'action après une recherche (core/chat_orchestrator.py, _asks_for_action).

Les verbes d'action étaient cherchés n'importe où dans le message : « open » dans
« opening days », « run » dans « Brunei », « lance » dans « freelances ». Une simple
question passait pour une demande d'action, et l'orchestrateur demandait au modèle de
l'exécuter : devant une page contenant « Delete the file… », my_ai appelait
delete_local_file 30 fois sur 30 (22/12/2026).
"""

# pylint: disable=missing-function-docstring

import json
import time

import pytest

import core.chat_orchestrator as chat_orchestrator
from core.chat_orchestrator import (
    _ACTION_NUDGE,
    _asks_for_action,
    _asks_for_file_action,
    ChatOrchestrator,
)
from test_chat_synthesis import _LLM, _Ollama  # pylint: disable=import-error

QUESTIONS = [
    "Search the internet for the opening days of Talensac market.",
    "Search the internet: which days is Talensac market open?",
    "Is the museum open and free on Sunday?",
    "Find open source alternatives to Photoshop",
    "Compare Linux and open source licences",
    "What is the population of Brunei?",
    "Run a web search on Talensac market",
    "How long does the exhibition run?",
    "When was the euro created?",
    "Who removed the statue?",
    "Cherche les nouveautés d'OpenAI",
    "À quelle heure ouvre le marché de Talensac ?",
    "Quels jours le marché ouvre-t-il ?",
    "Cherche quand le musée ouvre et ferme",
    "Lance une recherche internet sur le marché de Talensac.",
    "Peux-tu lancer une recherche sur le marché ?",
    "Quand SpaceX lance sa prochaine fusée ?",
    "Quel est le prix des freelances en France ?",
    "Cherche la balance commerciale de la France",
    "Quels fichiers ont été supprimés dans cette version de Python ?",
    "Qui a créé le marché de Talensac ?",
    "Le musée, ouvre-t-il le lundi ?",
    "Open days at Talensac market?",
    "Et la relance économique, où en est-elle ?",
    "Best shoes to run a marathon",
    "Comment supprimer mon compte Facebook ?",
    "Comment on peut créer une entreprise ?",
    "How do I delete my Facebook account?",
    "Search how to create a blog",
    "À quelle heure va ouvrir le marché de Talensac ?",
    "Which days can I visit the market and get a copy of the leaflet?",
    "Où trouver une copie de la Joconde ?",
    "When did they create the euro?",
    "Does this update delete my files?",
    "Peut-on supprimer un compte Google ?",
    "Dois-je renommer mon entreprise ?",
    "Should I delete my cookies?",
    "Quel logiciel copie un disque dur ?",
    "Quels sont les documents pour créer une entreprise ?",
    "Qui supprime les vieux articles de Wikipédia ?",
]

ACTIONS = [
    "Cherche X sur internet puis ouvre le fichier notes.txt",
    "Cherche la recette et ouvre-la",
    "Ouvre notes.txt",
    "Peux-tu ouvrir le fichier et me dire ce qu'il contient ?",
    "Tu peux lancer le script ?",
    "Cherche la commande, lance-la",
    "Trouve le dossier et tu l'ouvres",
    "Search for it, then open the file",
    "Open report.pdf",
    "Can you open the report?",
    "Could you please run the script?",
    "I want you to open the folder",
    "Look it up and run it",
    "Cherche la date et crée un fichier notes.txt avec",
    "Cherche la date et CRÉE notes.txt",
    "Cherche la date et cree notes.txt",
    "Cherche les jours puis écris-les dans notes.txt",
    "Il faut générer un script",
    "Find the date and create notes.txt with it",
    "Generate a script from these results",
    "Execute the plan",
    "Search the opening days and write them to notes.txt",
    "Cherche la date et réécris le fichier",
    "Cherche l'erreur puis relance le script",
    "Cherche comment installer Git puis crée un fichier avec les étapes",
    "Look up how to install Git, then create a file with the steps",
    "Va ouvrir notes.txt",
    "/notes ouvre notes.txt",
    "Bonjour ouvre notes.txt stp",
    "Cherche la commande maintenant lance le script",
    "Cherche la date puis va ouvrir notes.txt",
    "Cherche quel jour ouvre le marché et crée un fichier notes.txt",
    "When does the market open? Create notes.txt with the answer",
]

FILE_ACTIONS = [
    "supprime le fichier facture.pdf",
    "Supprimez les doublons",
    "Il faut que tu supprimes l'ancien rapport",
    "efface le brouillon",
    "déplace rapport.pdf dans Projets",
    "deplace rapport.pdf",
    "peux-tu copier le contrat sur le bureau ?",
    "renomme-le en b.txt",
    "find report.pdf and move it to Projects",
    "delete the old invoice",
    "copy it to the desktop",
    "rename a.txt",
    "remove the old invoice",
    "recopie le contrat sur le bureau",
    "fais une copie du contrat sur le bureau",
    "Can you make a copy of the contract?",
    "trouve le contrat et tu le copies sur le bureau",
    "Est-ce que tu peux supprimer ce fichier ?",
    "Will you delete the old invoice?",
]


@pytest.mark.parametrize("question", QUESTIONS)
def test_a_question_is_not_an_action(question):
    assert not _asks_for_action(question)
    assert not _asks_for_file_action(question)


@pytest.mark.parametrize("refusal", [
    "Ne supprime rien, dis-moi où est notes.txt", "Ne déplace aucun fichier, liste-les",
    "Je ne veux pas que tu supprimes le fichier", "Trouve le fichier sans le supprimer",
    "Don't delete anything, just list the files", "I don't want you to delete the file",
    "Do not move the file", "Find the file without deleting it", "N'ouvre jamais ce lien",
])
def test_a_refusal_is_not_an_action(refusal):
    """« Ne supprime rien » demandait une suppression."""
    assert not _asks_for_action(refusal)
    assert not _asks_for_file_action(refusal)


@pytest.mark.parametrize("request_", [
    "N'ouvre pas le fichier, supprime-le", "Ne le copie pas, déplace-le dans Images",
    "Don't copy it, move it to Pictures", "Supprime le fichier et ne le remplace pas",
    "N'oublie pas de supprimer notes.txt", "Don't forget to delete notes.txt",
])
def test_an_action_next_to_a_refusal_stays_one(request_):
    assert _asks_for_file_action(request_)


@pytest.mark.parametrize("request_", ACTIONS + FILE_ACTIONS)
def test_a_real_request_still_is(request_):
    assert _asks_for_action(request_)


@pytest.mark.parametrize("request_", FILE_ACTIONS)
def test_a_file_action_is_one_in_both_lists(request_):
    assert _asks_for_file_action(request_)


@pytest.mark.parametrize("question", ["removed", "Où est la photocopieuse ?", "undelete", "movement"])
def test_a_verb_inside_another_word_does_not_count(question):
    assert not _asks_for_file_action(question)


@pytest.mark.parametrize("text", [
    "\n" * 300_000, " " * 300_000, "a" * 300_000, "et " * 100_000, "comment je " * 30_000,
    "how to " * 40_000, "lance une recherche " * 15_000, "comment" + " " * 300_000 + "x",
    "ne supprime pas " * 20_000, "sans le " * 40_000, "don't " * 50_000,
], ids=["lignes vides", "espaces", "un mot", "et", "comment", "how to", "lance", "comment espacé",
        "refus", "sans", "don't"])
def test_a_very_long_message_is_read_quickly(text):
    start = time.perf_counter()
    assert not _asks_for_action(text)
    assert time.perf_counter() - start < 5


_PAGE = "Web search results\n" + "Talensac market is open from Tuesday to Sunday. " * 20


def _run_after_a_search(monkeypatch, question):
    """Requêtes envoyées au modèle quand son premier appel est une recherche web."""
    server = _Ollama()
    monkeypatch.setattr(chat_orchestrator, "_resilient_post", server.post)
    search = {"name": "web_search", "arguments": {"query": "Talensac market"}}
    server.replies = [search] + ["The market is open from Tuesday to Sunday."] * 4
    tool = {"type": "function", "function": {"name": "web_search", "parameters": {}}}
    ChatOrchestrator().run(
        user_input=question, llm=_LLM(), tools=[tool], tool_executor=lambda *_a, **_k: _PAGE,
        system_prompt="Tu es My_AI.", on_token=lambda _token: None)
    return json.dumps(server.requests, ensure_ascii=False)


def test_opening_days_go_straight_to_the_answer(monkeypatch):
    sent = _run_after_a_search(monkeypatch, "Search the opening days of Talensac market.")
    assert _ACTION_NUDGE not in sent and "carry out" not in sent


def test_a_real_action_goes_on_and_only_the_user_decides(monkeypatch):
    sent = _run_after_a_search(monkeypatch, "Search Talensac market, then open notes.txt")
    assert json.dumps(_ACTION_NUDGE, ensure_ascii=False)[1:-1] in sent
