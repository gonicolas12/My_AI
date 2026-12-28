"""
Ce que l'utilisateur attend de son message, lu par le modèle en un mot : un fichier à
créer, une action sur des fichiers, ou une réponse dans le chat.

La boucle d'outils (core/chat_orchestrator.py) le demande quand ses règles, des mots
français et anglais, ne trouvent pas de document à créer : « Il me faut un PDF sur les
baleines », « Mi serve una relazione in Word », ou une action à confirmer. Un seul appel
par demande, court (380 tokens lus, un mot écrit : 0,3 s sur une RTX 3060), sans la page
ni le fichier lus : un ordre caché dans un texte n'y arrive pas.

Mesuré avec les règles sur my_ai (22/12/2026), dans les 12 langues : 964 phrases justes
sur 967. Les « comment déplacer… ? » restaient pris pour des ordres, d'où _HOW_RE.

Quand un fichier est joint à la conversation, une autre lecture (judge_with_attachment) dit
ce qu'il faut pour répondre : rien, internet, un document à écrire, les fichiers de
l'ordinateur ou la Mémoire. core/attachment_tools.py n'offre que les outils qui vont avec.
"""

from __future__ import annotations

import re
from typing import Any, Dict, FrozenSet, List, Sequence, Tuple

import requests

FILE = "FILE"
MOVE = "MOVE"
TEXT = "TEXT"
# Réponse du modèle seulement : un écrit à lire dans le chat, sauf format nommé (_FORMAT_RE)
_LETTER = "LETTER"

_SYSTEM = (
    "You read the message a user sent to an assistant, and say what the user wants to get. "
    "Reply with one word.\n"
    "FILE: a new document that the assistant writes and saves as a file "
    "(PDF, Word, Excel, spreadsheet, slides, report).\n"
    "MOVE: something the assistant does to files that already exist "
    "(delete, move, copy, rename, open, run).\n"
    "LETTER: a letter, an email, an invitation, a speech or a poem to write, "
    "with no file format named.\n"
    "TEXT: a reply to read in the chat (a question, how to do something, finding a file or "
    "where it is, a search, a comparison, a summary, an explanation, advice), even about a "
    "document.\n"
    "When the message asks for a search first, judge what must be done after it."
)
# Lus comme des échanges avant le vrai : sans eux, « metti tutto in un foglio di calcolo »
# passait pour une action, « trouve-moi contrat.docx » aussi, et « cherche…, puis supprime
# notes.txt » pour un fichier à créer. Un exemple de plus peut tout dérégler (une lettre
# en coréen en faisait passer d'autres pour des fichiers) : rejouer toutes les phrases
_EXAMPLES = (
    ("Look up the price of gold and save it in a PDF", FILE),
    ("Cherche le fichier photo.png et supprime-le", MOVE),
    ("Find the file budget.xlsx", TEXT),
    ("Schreib alles in eine Tabelle (xlsx)", FILE),
    ("Such den Goldpreis im Internet, dann lösch liste.txt", MOVE),
    ("¿Cómo se renombra una carpeta?", TEXT),
    ("뉴스를 확인하고 나서 메뉴.pdf를 열어 줘", MOVE),
    ("Écris une lettre de réclamation à ma banque", _LETTER),
    ("Write a report about bikes", FILE),
    ("Zoek de goudprijs en vergelijk die met gisteren", TEXT),
)
# « Comment… ? », « pourquoi… ? » dans les 12 langues : une question, jamais un ordre
_HOW_RE = re.compile(
    r"^\W{0,20}(?:comment|pourquoi|how|why|c[óo]mo|por\s?qu[eéê]|wie|warum|come|perché|hoe|waarom"
    r"|как|почему|كيف|لماذا)\b(?!\.\w)"
    r"|怎么|怎样|如何|为什么|どうすれば|どうやって|なぜ|方法|어떻게|방법|왜",
    re.IGNORECASE,
)
# « Une lettre en PDF » est un fichier : le modèle l'oubliait parfois (italien, russe)
_FORMAT_RE = re.compile(
    r"(?<![a-z])(?:pdf|docx?|word|odt|xlsx?|excel|pptx?|powerpoint)(?![a-z])"
    r"|ворд|ワード|エクセル|워드|엑셀|وورد|إكسل",
    re.IGNORECASE,
)
# Rappel de langue ajouté par AIEngine en fin de message (« (Always respond in English.) »)
_REMINDER_RE = re.compile(r"\n\n\([^\n]*\)\Z")

# ── Conversation avec un fichier joint : de quoi la réponse a-t-elle besoin ? ──
ANSWER = "ANSWER"
WEB = "WEB"
PC = "PC"
MEMORY = "MEMORY"

_ATTACHMENT_SYSTEM = (
    "A user talks with an assistant. A file is attached to the conversation, and the assistant "
    "has already read all of it. You read the user's last message and say what the assistant "
    "needs to use. Reply with one word, or with WEB FILE when both are needed.\n"
    "ANSWER: nothing, it replies in the chat, from the attached file, from the conversation or "
    "from general knowledge (a question, a price or a date written in the file, a summary, a "
    "table, a translation, an email, a text or some code to write).\n"
    "WEB: the internet (the user asks to search for something that is not in the file, or "
    "asks for the weather, the news, or today's price of gold, oil or a currency). What "
    "something costs, with no date and no search asked, is ANSWER: the file may say it.\n"
    "FILE: it creates a document in a format the user names (PDF, Word, Excel, slides…), or "
    "changes the attached file.\n"
    "PC: the files and folders of the computer (list, find, open, read, delete, move or rename "
    "a file, create a folder).\n"
    "MEMORY: the assistant's own memory, when the user asks to search it."
)
_ATTACHMENT_EXAMPLES = (
    ("Look up the price of silver and save it in a PDF", "WEB FILE"),
    ("Quel est le montant total du contrat ?", ANSWER),
    ("Cherche le fichier photo.png et supprime-le", PC),
    ("Finde den Namen des Kunden im Dokument", ANSWER),
    ("Cherche les horaires du musée puis fais-en une chanson", WEB),
    ("¿Qué tiempo hace hoy en Madrid?", WEB),
    ("Écris une lettre à ma banque", ANSWER),
    ("첨부 파일에서 날짜를 바꿔 줘", FILE),
    ("Cerca nella tua memoria il nome del dentista", MEMORY),
    ("Mach eine Tabelle mit den Namen", ANSWER),
    ("Open the file budget.xlsx on my desktop", PC),
    ("Combien coûte l'abonnement ?", ANSWER),
    ("Écris un rapport Word sur les vélos", FILE),
)
# D'un long message (texte collé), le début et la fin, où se trouve la demande
_START_CHARS = 1500
_END_CHARS = 800
# Connexion, puis réponse : au-delà, la boucle s'en tient à ses règles
_TIMEOUT = (3, 30)


def _excerpt(message: str) -> str:
    """Le message sans le rappel de langue, réduit à son début et à sa fin s'il est long."""
    text = _REMINDER_RE.sub("", message or "").strip()
    if len(text) <= _START_CHARS + _END_CHARS:
        return text
    return f"{text[:_START_CHARS]} […] {text[-_END_CHARS:]}"


def _messages(said: str, system: str = _SYSTEM,
              examples: Sequence[Tuple[str, str]] = _EXAMPLES) -> List[Dict[str, str]]:
    turns = [{"role": "system", "content": system}]
    for example, verdict in examples:
        turns.append({"role": "user", "content": f"« {example} »"})
        turns.append({"role": "assistant", "content": verdict})
    return [*turns, {"role": "user", "content": f"« {said} »"}]


def _ask(llm: Any, messages: List[Dict[str, str]], num_predict: int) -> str:
    """Les quelques mots écrits par le modèle, « » s'il n'a pas répondu."""
    data = {
        "model": llm.model,
        "messages": messages,
        "stream": False,
        "think": False,
        "keep_alive": "1h",
        # Même fenêtre de contexte que la réponse : une autre ferait recharger le
        # modèle par Ollama (cf. LocalLLM.gen_num_ctx)
        "options": {"temperature": 0, "num_ctx": llm.gen_num_ctx, "num_predict": num_predict},
    }
    try:
        response = requests.post(llm.chat_url, json=data, timeout=_TIMEOUT)
        response.raise_for_status()
        return ((response.json() or {}).get("message") or {}).get("content") or ""
    except (requests.RequestException, ValueError, AttributeError) as exc:
        print(f"⚠️  [Demande] Lecture par le modèle impossible : {exc}")
        return ""


def judge_request(message: str, llm: Any) -> str:
    """FILE, MOVE ou TEXT, ou une chaîne vide si le modèle n'a pas répondu."""
    said = _excerpt(message)
    if not re.search(r"\w", said):
        return ""
    word = re.match(r"\W*(FILE|MOVE|LETTER|TEXT)", _ask(llm, _messages(said), 3), re.IGNORECASE)
    verdict = word.group(1).upper() if word else ""
    if verdict == _LETTER:
        return FILE if _FORMAT_RE.search(said) else TEXT
    return TEXT if verdict == MOVE and _HOW_RE.search(said) else verdict


def judge_with_attachment(message: str, llm: Any) -> FrozenSet[str]:
    """
    Ce qu'il faut pour répondre à ce message quand un fichier est joint : ANSWER, WEB,
    FILE, PC ou MEMORY (WEB et FILE parfois ensemble). Vide si le modèle n'a pas répondu.

    Le message seul est lu, jamais le fichier : un ordre caché dans son texte ne peut pas
    faire offrir un outil.
    """
    said = _excerpt(message)
    if not re.search(r"\w", said):
        return frozenset()
    answer = _ask(llm, _messages(said, _ATTACHMENT_SYSTEM, _ATTACHMENT_EXAMPLES), 5)
    words = re.match(r"\W*((?:(?:ANSWER|WEB|FILE|PC|MEMORY)\b\W*)+)", answer, re.IGNORECASE)
    if not words:
        return frozenset()
    needs = frozenset(re.findall(r"\w+", words.group(1).upper()))
    # « Comment convertir ce fichier en PDF ? » : une question, pas un ordre
    if _HOW_RE.search(said):
        needs -= {FILE, PC}
    return needs - {ANSWER} or frozenset({ANSWER})
