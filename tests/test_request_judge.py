"""
Ce que l'utilisateur attend, lu par le modèle quand les règles ne trouvent rien
(core/request_judge.py), et ce qu'en fait la boucle d'outils : « Il me faut un PDF sur
les baleines », ou une demande écrite dans l'une des dix langues que les règles ne lisent pas.
"""

import json
import time

import pytest
import requests

from core import chat_orchestrator, request_judge
from core.chat_orchestrator import _ACTION_NUDGE, _DOCUMENT_NUDGE, ChatOrchestrator, _Request
from core.request_judge import FILE, MOVE, TEXT, judge_request


class _LLM:
    is_ollama_available = True
    model = "my_ai"
    chat_url = "http://127.0.0.1:9/api/chat"
    timeout = 5
    gen_temperature = 0.0
    gen_num_ctx = 4096

    def __init__(self):
        self.conversation_history = []

    def add_to_history(self, role, content):
        self.conversation_history.append({"role": role, "content": content})

    @staticmethod
    def parse_text_tool_call(_text, _names):
        return None


class _Reply:
    def __init__(self, content, status=200):
        self.content, self.status = content, status

    def raise_for_status(self):
        if self.status != 200:
            raise requests.HTTPError(str(self.status))

    def json(self):
        return {"message": {"content": self.content}}


def _judge(monkeypatch, text, reply):
    sent = []

    def post(url, **kwargs):
        sent.append({"url": url, **kwargs})
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, _Reply) else _Reply(reply)

    monkeypatch.setattr(request_judge.requests, "post", post)
    return judge_request(text, _LLM()), sent


# ── Le juge ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("answer, verdict", [
    ("FILE", FILE), (" file.", FILE), ("MOVE", MOVE), ("TEXT", TEXT), ("**FILE**", FILE),
    ("LETTER", TEXT), ("", ""), ("Bien sûr, voici", ""),
])
def test_the_word_of_the_model_gives_the_verdict(monkeypatch, answer, verdict):
    assert _judge(monkeypatch, "Mi serve una relazione sulle balene", answer)[0] == verdict


def test_the_call_is_short_and_keeps_the_context_window(monkeypatch):
    """Une autre fenêtre de contexte ferait recharger le modèle par Ollama."""
    _verdict, sent = _judge(monkeypatch, "Mi serve un PDF\n\n(Always respond in Italian.)", "FILE")
    body = sent[0]["json"]
    assert body["options"]["num_ctx"] == _LLM.gen_num_ctx
    assert body["options"]["num_predict"] <= 5 and body["options"]["temperature"] == 0
    assert body["think"] is False and "tools" not in body
    assert body["messages"][-1] == {"role": "user", "content": "« Mi serve un PDF »"}


@pytest.mark.parametrize("message", [
    "Scrivi una lettera di raccomandazione in PDF", "Напиши заявление в файле Word",
    "退職願をWordファイルで作って", "사직서를 워드로 써 줘", "اكتب رسالة استقالة في ملف Word",
])
def test_a_letter_in_a_named_format_is_a_file(monkeypatch, message):
    assert _judge(monkeypatch, message, "LETTER")[0] == FILE


@pytest.mark.parametrize("message", [
    "Scrivi una lettera al mio capo", "Escribe una carta sobre mi excelente experiencia",
    "Schreib einen Brief, in deinen Worten",
])
def test_a_plain_letter_is_read_in_the_chat(monkeypatch, message):
    assert _judge(monkeypatch, message, "LETTER")[0] == TEXT


@pytest.mark.parametrize("failure", [
    requests.ConnectionError("refusé"), requests.Timeout("trop long"), _Reply("", 500),
])
def test_a_failed_call_gives_no_verdict(monkeypatch, failure):
    assert _judge(monkeypatch, "Mi serve un PDF", failure)[0] == ""


def test_an_empty_message_is_not_sent(monkeypatch):
    assert _judge(monkeypatch, " \n ", "FILE") == ("", [])
    assert _judge(monkeypatch, " , .", "FILE") == ("", [])


def test_a_long_message_keeps_its_start_and_its_end(monkeypatch):
    text = "Fasse zusammen: " + "Wort " * 60_000 + "Speichere es als PDF."
    start = time.perf_counter()
    _verdict, sent = _judge(monkeypatch, text, "FILE")
    assert time.perf_counter() - start < 2
    said = sent[0]["json"]["messages"][-1]["content"]
    assert len(said) < 3_000 and said.startswith("« Fasse zusammen") and "als PDF." in said


@pytest.mark.parametrize("question", [
    "Comment déplacer une application sur un autre disque ?", "How can I move an app?",
    "¿Cómo muevo una aplicación a otro disco?", "Wie verschiebe ich eine App?",
    "Come sposto un'app su un altro disco?", "Como movo uma aplicação para outro disco?",
    "Hoe verplaats ik een app naar een andere schijf?", "Как перенести приложение?",
    "怎么把应用移到另一个硬盘？", "アプリを移動するにはどうすればいいですか？",
    "앱을 다른 드라이브로 옮기려면 어떻게 해?", "كيف أنقل تطبيقا إلى قرص آخر؟",
])
def test_how_to_do_it_is_never_an_order(monkeypatch, question):
    """my_ai y voyait un ordre dans les 12 langues, même avec un exemple."""
    assert _judge(monkeypatch, question, "MOVE")[0] == TEXT


@pytest.mark.parametrize("order", [
    "Comentario.txt: bórralo", "Lösch die Datei wie.txt", "Elimina la cartella Prove",
    "Удали файл как.txt", "把test.log扔进回收站", "청구서를 찾아서 문서 폴더로 옮겨 줘",
])
def test_an_order_stays_an_order(monkeypatch, order):
    assert _judge(monkeypatch, order, "MOVE")[0] == MOVE


# ── Les règles d'abord, le modèle ensuite, une fois ────────────────────────


def _request(monkeypatch, text, verdict):
    asked = []
    monkeypatch.setattr(chat_orchestrator, "judge_request",
                        lambda said, _llm: asked.append(said) or verdict)
    return _Request(text, _LLM()), asked


def test_a_document_found_by_the_rules_is_not_asked_again(monkeypatch):
    request, asked = _request(monkeypatch, "génère un pdf sur les dauphins", TEXT)
    assert request.wants_document()
    assert asked == []


@pytest.mark.parametrize("text", [
    "Cherche la mer et écris-moi un poème", "Traduis « supprimer le fichier » en japonais",
])
def test_the_model_can_say_that_it_is_not_an_action(monkeypatch, text):
    """Une action crue à tort laisse les outils ouverts à l'ordre caché d'une page."""
    request, asked = _request(monkeypatch, text, TEXT)
    assert not request.wants_action() and not request.wants_file_action()
    assert len(asked) == 1


@pytest.mark.parametrize("verdict", [MOVE, FILE, ""])
def test_an_action_found_by_the_rules_stays_one(monkeypatch, verdict):
    """Sans réponse du modèle, ou s'il y voit un fichier (« crée notes.txt »)."""
    request, _asked = _request(monkeypatch, "Cherche Nantes puis supprime notes.txt", verdict)
    assert request.wants_action() and request.wants_file_action()
    assert not request.wants_document()


def test_what_the_user_refuses_is_not_read_by_the_model(monkeypatch):
    request, asked = _request(monkeypatch, "Ne supprime rien, dis-moi où est notes.txt", TEXT)
    assert not request.wants_action()
    assert "supprime" not in asked[0] and "dis-moi où est notes.txt" in asked[0]


@pytest.mark.parametrize("text", [
    "Make a quiz from this PDF", "Fais-moi un résumé du PDF", "J'ai lu ce rapport, crée-moi une recette",
])
def test_the_model_does_not_overrule_a_no(monkeypatch, text):
    """Le document cité existe déjà, les règles le savent : my_ai y voyait un fichier à créer."""
    request, asked = _request(monkeypatch, text, FILE)
    assert not request.wants_document()
    assert asked == []


@pytest.mark.parametrize("verdict, document, action", [
    (FILE, True, False), (MOVE, False, True), (TEXT, False, False), ("", False, False),
])
def test_the_model_decides_once_when_the_rules_find_nothing(monkeypatch, verdict, document, action):
    request, asked = _request(monkeypatch, "Il me faut un PDF sur les baleines", verdict)
    for _ in range(3):
        assert request.wants_document() is document
        assert request.wants_action() is action
        assert request.wants_file_action() is action
    assert len(asked) == 1


def test_a_created_document_is_no_longer_pending(monkeypatch):
    request, asked = _request(monkeypatch, "Mi serve un PDF", FILE)
    assert not request.document_pending([{"tool": "generate_document"}])
    assert asked == []
    assert request.document_pending([{"tool": "web_search"}])


# ── Dans la boucle ─────────────────────────────────────────────────────────

_PAGE = "Web search results\n" + "Il museo apre dal martedì alla domenica. " * 20
_FOUND = "Files found:\nC:\\Notes\\note.txt"
_NOW = "Call the 'generate_document' tool NOW"


def _tool(name):
    return {"type": "function", "function": {"name": name, "parameters": {}}}


def _run(monkeypatch, text, verdict, turns, results=None):
    """Déroule la boucle sur des tours écrits d'avance ; rend ce qui a été envoyé."""
    asked, calls, executed, script = [], [], [], list(turns)
    monkeypatch.setattr(chat_orchestrator, "judge_request",
                        lambda said, _llm: asked.append(said) or verdict)
    orchestrator = ChatOrchestrator()

    def turn(**kwargs):
        calls.append([m.get("content", "") for m in kwargs["messages"]])
        reply = script.pop(0) if script else "Fatto."
        if isinstance(reply, dict):
            return {"content": "", "tool_calls": [{"function": reply}], "streamed": False}
        if kwargs["on_token"]:
            kwargs["on_token"](reply)
        return {"content": reply, "tool_calls": [], "streamed": True}

    def execute(name, _arguments):
        executed.append(name)
        return (results or {"web_search": _PAGE}).get(name, "Success: document created")

    orchestrator._call_ollama_smart_stream = turn
    orchestrator._stream_synthesis = lambda **kwargs: "Sintesi."
    orchestrator.run(
        user_input=text, llm=_LLM(), tool_executor=execute, system_prompt="Tu es My_AI.",
        tools=[_tool(n) for n in ("web_search", "generate_document", "search_local_files",
                                  "delete_local_file")],
        on_token=lambda _token: None)
    return json.dumps(calls, ensure_ascii=False), executed, asked


_SEARCH = {"name": "web_search", "arguments": {"query": "museo"}}
_CREATE = {"name": "generate_document", "arguments": {"format": "pdf"}}


def test_a_document_asked_in_another_language_is_created_after_a_search(monkeypatch):
    sent, executed, asked = _run(
        monkeypatch, "Cerca gli orari del museo, mi serve un PDF", FILE, [_SEARCH, _CREATE])
    assert _NOW in sent
    assert executed == ["web_search", "generate_document"] and len(asked) == 1


def test_an_action_asked_in_another_language_goes_on_after_a_search(monkeypatch):
    sent, _executed, _asked = _run(
        monkeypatch, "Cerca gli orari del museo ed elimina note.txt", MOVE, [_SEARCH])
    assert json.dumps(_ACTION_NUDGE, ensure_ascii=False)[1:-1] in sent and _NOW not in sent


@pytest.mark.parametrize("verdict", [TEXT, ""])
def test_a_question_is_answered_right_after_the_search(monkeypatch, verdict):
    sent, executed, asked = _run(monkeypatch, "A che ora apre il museo?", verdict, [_SEARCH])
    assert executed == ["web_search"] and len(asked) == 1
    assert _NOW not in sent and "carry out" not in sent


def test_found_files_lead_to_the_action_asked_in_another_language(monkeypatch):
    search = {"name": "search_local_files", "arguments": {"query": "note"}}
    sent, _executed, _asked = _run(monkeypatch, "Trova note.txt ed eliminalo", MOVE, [search],
                                   {"search_local_files": _FOUND})
    assert "carry out the requested action" in sent


def test_a_chat_without_tools_never_asks_the_model(monkeypatch):
    """Pas d'appel de plus pour une simple conversation."""
    _sent, _executed, asked = _run(monkeypatch, "Ciao, come stai?", FILE, ["Bene, grazie!"])
    assert asked == []


@pytest.mark.parametrize("answer", [
    "Voy a crear el documento.", "Ich erstelle das PDF jetzt.", "Creo subito il documento.",
    "Vou criar o documento.", "Ik ga het document maken.", "Сейчас создам документ.",
    "我来为你创建文档。", "PDFを作成します。", "문서를 만들겠습니다.", "سأقوم بإنشاء المستند.",
])
def test_an_announced_document_is_created_in_every_language(monkeypatch, answer):
    sent, executed, _asked = _run(monkeypatch, "PDF (12 languages)", FILE, [answer, _CREATE])
    assert json.dumps(_DOCUMENT_NUDGE, ensure_ascii=False)[1:-1] in sent
    assert executed == ["generate_document"]
