"""
Mémoire de My_AI dans la conversation Code (relay/code_hub.py) : l'extension
VS Code, la page Code du PC et la vue Code du téléphone.

Elle est cloisonnée par portée (core/knowledge_base_manager.py, SCOPES) :
  - les faits retenus pour le code (« code » : tous les projets ; « project » :
    l'un des dossiers ouverts dans VS Code) vont d'office dans le prompt système
    (prompt_block). Ceux du chat (nom, famille, consignes de ton…) n'y vont pas :
    un modèle qui les a sous les yeux les place n'importe où, jusque dans les
    fichiers qu'il écrit (« Auteur : … Chat : … » en tête d'un script de tri,
    voir AIEngine._generation_memory) ;
  - ce qu'un message change dans cette mémoire (update) : le modèle de la
    conversation lit quoi retenir, remplacer ou oublier (MemoryReader). Quand
    l'utilisateur le demande (« retiens que… », « oublie que… », « retiens
    plutôt que… »), il doit agir, avant la réponse, qui le confirme. Sinon, il
    peut retenir de lui-même une préférence durable (« j'utilise toujours
    black »), pendant la réponse, sans la retarder, et la mettre à la place
    d'un fait qu'elle contredit ; jamais rien supprimer d'autre. Seul le message
    de l'utilisateur compte, jamais un fichier du workspace ni un résultat
    d'outil : une phrase glissée dans un README ne peut pas écrire dans sa
    mémoire, que le chat applique ensuite en priorité. Une carte montre chaque
    changement. Pour quels projets : les mots du message (le premier dossier
    ouvert, sauf « pour tous mes projets ») ;
  - l'outil search_memory, exécuté sur le PC (search) : faits du chat, du code
    et de ces dossiers, et documents de la fenêtre Mémoire.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import requests

from core.knowledge_base_manager import (
    SCOPE_CODE,
    SCOPE_PROJECT,
    asks_memory,
    asks_to_forget,
    asks_to_remember,
    content_words,
    extract_remember_request,
    fact_for_prompt,
    fact_scope,
    forget_object,
    is_only_remember_request,
    is_rememberable,
    memorization_confirmation,
    names_a_skill,
    only_asks_to_forget,
    only_asks_to_remember,
    project_name,
    remember_block,
)
from core.memory_languages import (
    forgets_a_fact,
    is_request,
    remember_verb_last,
    request_languages,
    scope_phrases,
    word_count,
)
from utils.control_tokens import cut_request
from utils.text_fold import fold

logger = logging.getLogger(__name__)

# Les mêmes précisions dans les dix autres langues (core/memory_languages.py) : en
# mots entiers, puis, en chinois, japonais et coréen, collées à leurs voisins
_OTHER_ALL_PROJECTS, _JOINED_ALL_PROJECTS = scope_phrases("all")
_OTHER_THIS_PROJECT, _JOINED_THIS_PROJECT = scope_phrases("this")
# Retenu pour tous ses projets : « retiens pour tous mes projets que… »,
# « … dans tous mes repos », « remember for all my projects that… ».
# « partout » n'en est pas : « je veux des logs partout » parle du code.
_ALL_PROJECTS_RE = re.compile(
    r"(?<![\w'’])(?:"
    r"(?:pour|dans|sur)\s+(?:tous|toutes)\s+(?:mes|les|nos)\s+"
    r"(?:projets|repos|d[ée]p[ôo]ts|codes|workspaces)"
    r"|(?:for|in|across)\s+(?:all|every)\s+(?:of\s+)?(?:my\s+|the\s+|our\s+)?"
    r"(?:projects?|repos(?:itories)?|codebases?|workspaces?)"
    rf"|{_OTHER_ALL_PROJECTS}"
    r")(?![\w'’])"
    rf"|{_JOINED_ALL_PROJECTS}",
    re.IGNORECASE,
)
# Pour ce projet, ce qui est de toute façon le cas : la précision quitte le fait
_THIS_PROJECT_RE = re.compile(
    r"(?<![\w'’])(?:"
    r"(?:pour|dans|sur)\s+(?:ce|le)\s+(?:projet|repo|d[ée]p[ôo]t|workspace)(?:-ci|-l[àa])?"
    r"|(?:for|in)\s+this\s+(?:project|repo(?:sitory)?|codebase|workspace)"
    rf"|{_OTHER_THIS_PROJECT}"
    r")(?![\w'’])"
    rf"|{_JOINED_THIS_PROJECT}",
    re.IGNORECASE,
)
# Faits déjà retenus montrés au modèle qui lit le message (les plus récents), et
# début du message qu'il lit : un long code collé ne ralentit pas la réponse
_MAX_KNOWN_FACTS = 40
_READ_MESSAGE_CHARS = 4000
# Informations qu'il peut retenir d'un message
_MAX_READ_FACTS = 5
# Sans demande : un message de moins de trois mots (« ok », « merci ») n'est pas
# lu, et deux faits au plus sont remplacés
_MIN_SPONTANEOUS_WORDS = 3
_MAX_SPONTANEOUS_FORGET = 2
# Demande d'oubli qui parle de la mémoire, ou d'un fait (« oublie que… ») : rien
# de tel retenu, la note le dit au modèle. « Oublie ça, fais plutôt… » n'en a pas.
_FORGET_FACT_RE = re.compile(
    r"m[ée]moire|retenu|memory|remember|(?<![\w'’-])oublie[sz]?\s+(?:que|qu['’])",
    re.IGNORECASE,
)


def _forgets_a_fact(message: str) -> bool:
    """La demande d'oubli vise-t-elle un fait ou la mémoire (_FORGET_FACT_RE ; dans les
    dix autres langues, « olvida que… », « 忘掉我住在北京 » : forgets_a_fact) ?"""
    return bool(_FORGET_FACT_RE.search(message)) or forgets_a_fact(message)


def _plain(text: str) -> str:
    """Minuscules sans accents, ligatures (utils/text_fold.py) ni ponctuation aux bords,
    pour comparer deux phrases."""
    return re.sub(r"\s+", " ", fold(text)).strip(" ,.;:!?")


# « tu » de l'assistant ramené au « je » de l'utilisateur, pour comparer (_loose)
_FIRST_PERSON = {"tu": "je", "t": "j", "te": "me", "toi": "moi", "ton": "mon", "ta": "ma",
                 "tes": "mes", "you": "i", "your": "my", "yours": "mine"}


def _loose(text: str) -> str:
    """
    Une phrase sans casse, accents, ponctuation, pluriels ni deuxième personne :
    « Je fais mes tests. », « je fais mes test » et « tu fais tes tests » (le
    modèle reprend parfois la confirmation de l'assistant) sont la même
    information. Les petits mots restent : « je n'utilise pas pytest » n'est
    pas « j'utilise pytest ».
    """
    words = [_FIRST_PERSON.get(word, word) for word in re.findall(r"\w+", _plain(text))]
    return " ".join(word[:-1] if len(word) > 3 and word[-1] in "sx" else word for word in words)


def _without_scope(message: str) -> str:
    """Le message sans « pour tous mes projets » ni « pour ce projet »."""
    for pattern in (_ALL_PROJECTS_RE, _THIS_PROJECT_RE):
        message = pattern.sub(" ", message)
    return re.sub(r"[ \t]+", " ", message).strip()


def _trim_scope(fact: str) -> str:
    """
    Le fait lu par le modèle sans la précision de portée qui l'ouvre ou le ferme :
    « dans ce projet, les noms de variables sont en anglais », retenu pour tous
    les projets, se contredisait. Au milieu de la phrase, elle en fait partie.
    """
    for pattern in (_ALL_PROJECTS_RE, _THIS_PROJECT_RE):
        for match in pattern.finditer(fact):
            before, after = fact[:match.start()], fact[match.end():]
            if not before.strip(" ,;:") or not after.strip(" ,;:.!"):
                fact = (before.rstrip(" ,;:") + " " + after.lstrip(" ,;:")).strip()
                break
    return fact.rstrip(" ,;:")


# Ponctuation finale d'un fait, toutes écritures (« 我住在北京。 » : sans elle, un
# doublon de « 我住在北京 »)
_FACT_END = " ?!.;,:。！？；，、：؟،؛"


def _clean_fact(text: str) -> str:
    """Une information lue par le modèle, nettoyée ; "" si ce n'en est pas une
    (« rien », que le vrai modèle écrivait parfois au lieu d'une liste vide)."""
    fact = re.sub(r"\s+", " ", text).strip().rstrip(_FACT_END)
    if len(fact) > 1 and fact[0] in "\"'«“`「『" and fact[-1] in "\"'»”`」』":
        fact = fact[1:-1].strip().rstrip(_FACT_END)
    fact = _trim_scope(fact)
    return fact if is_rememberable(fact) else ""


def _grounded(fact: str, sources: Sequence[str], strict: bool = True) -> bool:
    """
    Les mots qui comptent dans fact viennent de sources, ce que l'utilisateur a
    écrit (la moitié au moins, strict ; un au moins sinon) : ce que le modèle
    retient ne peut pas venir d'un fichier ni d'une réponse qu'il invente (la
    deuxième personne et les pluriels comptent comme le reste, content_words
    les ramène au même mot).
    """
    words = set(content_words(fact))
    if not words:
        return False
    shared = len(words & set(content_words(" ".join(sources))))
    return 2 * shared >= len(words) if strict else shared >= 1


# Une tâche, même écrite comme faite, n'est pas une information à retenir : le
# vrai modèle retenait « j'ai ajouté une route /health dans app.py » de « retiens
# que le port est 8000 et ajoute une route /health ». (Pas l'impératif : « ajoute
# toujours des docstrings » est une consigne durable.)
_DONE_TASK_RE = re.compile(
    r"^(?:j['’]ai|tu\s+as|on\s+a|nous\s+avons|i\s+have|i['’]ve|you\s+have|you['’]ve)\s+"
    r"(?:ajout|cr[ée][ée]|modifi|corrig|supprim|[ée]crit|impl[ée]ment|refactoris|renomm|"
    r"d[ée]plac|install|added|created|fixed|written|wrote|removed|implemented|renamed|"
    r"moved)\w*",
    re.IGNORECASE,
)


# Un fait qui commence à la deuxième personne (« ton code est… », « tu travailles… ») :
# pour un renvoi (« retiens ça »), repris de la réponse de l'assistant plutôt que des
# mots de l'utilisateur (apply_reading)
_SECOND_PERSON_RE = re.compile(r"(?:ton|ta|tes|tu|t['’])(?![\w])", re.IGNORECASE)


def remember_request(message: str) -> Tuple[Optional[str], str, str]:
    """
    Information que le message demande de retenir dans la conversation Code, sa
    portée et le message sans la précision de portée, lus par des règles : sans
    modèle (MemoryReader), ou quand il ne trouve rien.

    « Retiens pour tous mes projets que j'indente avec des tabulations » →
    (« j'indente avec des tabulations », « code », …). La précision (« pour tous
    mes projets », « pour ce projet ») est retirée quand elle suit le verbe ou
    ouvre ou ferme l'information ; au milieu de la phrase, elle en fait partie.

    Returns:
        (information ou None, portée SCOPE_CODE ou SCOPE_PROJECT, message lu)
    """
    raw = extract_remember_request(message)
    for pattern, scope in ((_ALL_PROJECTS_RE, SCOPE_CODE), (_THIS_PROJECT_RE, SCOPE_PROJECT)):
        match = pattern.search(message or "")
        if match is None:
            continue
        text = (message[:match.start()].rstrip(" ,") + " "
                + message[match.end():].lstrip(" ,")).strip()
        fact = extract_remember_request(text)
        phrase = _plain(match.group(0))
        if fact and (raw is None or _plain(raw).startswith(phrase) or _plain(raw).endswith(phrase)):
            return fact, scope, text
    return raw, SCOPE_PROJECT, message


def _asks_nothing_else(message: str, fact: str) -> bool:
    """
    Le message ne demande-t-il que de retenir fact ? La note dit alors au modèle
    de s'en tenir à le confirmer, sans outil. Dans le doute, non : une tâche
    sautée est pire qu'une confirmation suivie d'un mot de trop.
    """
    text = _without_scope(message)
    if fact in text:
        return is_only_remember_request(text, fact)
    written = extract_remember_request(text)
    if written and (_loose(written) == _loose(fact) or _same_words(written, fact)
                    or remember_verb_last(text)):
        # Le modèle a repris ses mots, à la casse, à un pluriel ou à leur ordre près
        # (« Ich wohne in Hamburg » de « Merk dir, dass ich in Hamburg wohne ») ; ou
        # le verbe vient en dernier (japonais, coréen) : le fait est tout ce qui le
        # précède
        return is_only_remember_request(text, written)
    # « Retiens-le », « retiens bien ça » : rien d'autre que le renvoi
    return only_asks_to_remember(text)


def _same_words(first: str, second: str) -> bool:
    """Les deux phrases ont-elles les mêmes mots qui comptent (content_words) ?"""
    words = set(content_words(first))
    return bool(words) and words == set(content_words(second))


def _covered(fact: str, text: str) -> bool:
    """Tous les mots qui comptent de fact sont-ils dans text ?"""
    words = set(content_words(fact))
    return bool(words) and words <= set(content_words(text))


def _in_their_words(fact: str, message: str, written: str) -> bool:
    """
    Le fait est-il écrit avec les mots du message (tous ses mots qui comptent en
    viennent), sans recopier la demande elle-même ? written : ce que les règles en
    lisent. « Ricorda che abito a Torino » recopie le verbe ; « j'habite à Porto »,
    de « Lembra que moro no Porto », est une traduction.
    """
    if not _covered(fact, message):
        return False
    return not (_loose(written) in _loose(fact) and _loose(written) != _loose(fact))


# Qui parle, dans les échanges donnés au modèle (« User » ou « Assistant ») : ses
# messages à lui ; « Utilisateur » : l'ancien libellé, encore accepté
_USER_LABELS = ("User", "Utilisateur")


def _last_statement(context: Sequence[Tuple[str, str]]) -> str:
    """
    Sa dernière information dans les échanges : son dernier message, nettoyé, s'il n'est
    ni une question, ni une autre demande, ni lui-même une demande de mémoire ; "" sinon.
    """
    for who, text in reversed(list(context)):
        if who not in _USER_LABELS:
            continue
        if asks_to_remember(text) or asks_to_forget(text) or is_request(text):
            return ""
        return _clean_fact(text)
    return ""


def _known_wording(fact: str, known: Sequence[Dict[str, Any]]) -> str:
    """
    fact tel qu'il est déjà retenu, s'il l'est à la casse, la ponctuation, un
    pluriel ou la personne près : la base le reconnaît alors
    (KnowledgeBaseManager.remember : rafraîchi, ou étendu à tous les projets)
    au lieu d'en faire un doublon.
    """
    wanted = _loose(fact)
    for item in known:
        if _loose(str(item.get("value") or "")) == wanted:
            return str(item["value"])
    return fact


# ── Ce que le modèle lit d'un message ───────────────────────────────────────

# Sa réponse (format JSON contraint d'Ollama). Pas la portée : le modèle disait
# « tous les projets » sans que le message le dise ; ce sont ses mots qui la
# donnent (CodeMemory.update)
_READ_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "remember": {"type": "array", "items": {"type": "string"}},
        "forget": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["remember", "forget"],
}

# Le message demande de retenir ou d'oublier : le modèle doit dire quoi
_ASKED_SYSTEM = (
    "You keep My_AI's memory for the Code conversation of a developer. Their "
    "last message asks you to remember, replace or forget something: "
    "say what.\n"
    "\n"
    "Answer only with a JSON object: {\"remember\": [\"…\"], \"forget\": [numbers]}.\n"
    "\n"
    "remember: the pieces of information to remember, one sentence each.\n"
    "- If they refer to a piece of information from the « Already remembered » list "
    "(« retiens-le pour tous mes projets » right after having had it remembered), copy "
    "it exactly as it is written there.\n"
    "- If they refer to something else that comes before (« retiens ça », « garde ça en "
    "tête »), write it as they would say it. In the assistant's messages, « tu » means "
    "the user: write « je ».\n"
    "- Otherwise, keep their words and their grammatical person: « je… » when they talk "
    "about themselves, « tu… » for an instruction they give you.\n"
    "- Never what they ask you to do now (« ajoute une route », « corrige "
    "ce bug »), even written as already done (« j'ai ajouté une route »): it is a task, "
    "not a piece of information. Nor the words that say for which projects. Never answer "
    "in their place.\n"
    "\n"
    "forget: the numbers of the pieces of information in « Already remembered » that they "
    "ask to forget, or that their new information replaces (the new one then goes in "
    "remember). No other number.\n"
    "\n"
    "Empty lists if there is nothing to remember or to forget.\n"
    "\n"
    "Examples, with « 1. (project notes) j'indente avec des tabulations » in « Already "
    "remembered »:\n"
    "- « retiens le pour tous mes projets » → {\"remember\": [\"j'indente avec des "
    "tabulations\"], \"forget\": []}\n"
    "- « non, retiens plutôt que j'indente avec des espaces » → {\"remember\": [\"j'indente "
    "avec des espaces\"], \"forget\": [1]}\n"
    "- « oublie ce que je t'ai dit sur l'indentation » → {\"remember\": [], \"forget\": [1]}\n"
    "- « retiens que la base s'appelle notes.db et crée la table users » → {\"remember\": "
    "[\"la base s'appelle notes.db\"], \"forget\": []}"
)

# Sans demande : le modèle peut retenir une préférence durable, rien d'autre
_SPONTANEOUS_SYSTEM = (
    "You keep My_AI's memory for the Code conversation of a developer. Read their "
    "last message: do they say, in a lasting way, how they work or want their "
    "code to be written? A preference, a convention, a tool, a rule of their "
    "project: « j'utilise toujours black », « dans ce projet les noms sont en anglais », "
    "« mes commits sont en anglais », « le port de l'api est 8000 ».\n"
    "\n"
    "Answer only with a JSON object: {\"remember\": [\"…\"], \"forget\": [numbers]}.\n"
    "\n"
    "remember: these lasting pieces of information, one sentence each, in their words "
    "(« je… »). Nothing else: neither the task they ask of you (« ajoute une route », "
    "« corrige ce bug »), nor a question, nor a detail of the work in progress (a function "
    "name, an error), nor what only holds for this request (« ici, utilise une boucle »). "
    "When in doubt, nothing.\n"
    "\n"
    "forget: the numbers of the pieces of information in « Already remembered » that their "
    "message contradicts and replaces; the new one then goes in remember. No other number.\n"
    "\n"
    "Example, with « 1. (project notes) j'indente avec des tabulations » in « Already "
    "remembered »: « en fait, j'indente avec des espaces maintenant » → {\"remember\": "
    "[\"j'indente avec des espaces\"], \"forget\": [1]}.\n"
    "\n"
    "Most messages contain nothing to remember: {\"remember\": [], "
    "\"forget\": []}."
)


def _read_prompt(message: str, context: Sequence[Tuple[str, str]],
                 known: Sequence[Tuple[str, str]], project: str) -> str:
    """Ce que le modèle lit d'un message (MemoryReader) : les faits déjà retenus,
    numérotés, les échanges précédents (pour une demande), puis le message."""
    lines = [f"Open project: {project or 'none'}", ""]
    if known:
        lines.append("Already remembered:")
        lines.extend(f"{number}. ({where}) {value}"
                     for number, (where, value) in enumerate(known, 1))
    else:
        lines.append("Already remembered: nothing")
    if context:
        lines += ["", "Previous exchanges:"]
        lines.extend(f"{who}: {text}" for who, text in context)
    if len(message) > _READ_MESSAGE_CHARS:
        message = message[:_READ_MESSAGE_CHARS] + "…"
    lines += ["", "User's last message:", message]
    return "\n".join(lines)


# Ce que le modèle propose de retirer, confirmé fait par fait par un second appel
# court (MemoryReader.confirm) : seul, le vrai modèle retirait des faits sans
# rapport (« oublie que j'ai un chien » retirait « je m'appelle Camille », « réponds-
# moi toujours en anglais » le prénom et le nom du chat). Le second appel a tranché
# juste dans les 17 cas essayés, en 1,4 à 3 s.
_CONFIRM_ASKED_SYSTEM = (
    "You keep the memory of My_AI, a personal assistant. Pieces of information from the "
    "user's memory, numbered, are about to be removed because of their last "
    "message. Judge each one separately. Answer true only if their message asks to "
    "forget it (they point to it: « oublie où j'habite », « oublie tout », « oublie que je "
    "veux des réponses courtes » for « tu dois me répondre brièvement ») or if what they "
    "ask to remember makes it false (same subject: « j'habite à Nantes » replaces "
    "« j'habite à Lyon »); false if it is about something else, even a neighbouring subject "
    "(« oublie que j'ai une voiture » does not target « mon vélo est rouge »)."
)
# « Judge each one separately » et les deux derniers exemples : avec deux faits à trancher,
# « oublie que j'ai un chien » retirait « mon chat s'appelle Félix », et « oublie que
# je veux des réponses en anglais » gardait la consigne de répondre en anglais
# (34 verdicts justes sur 38, 38 avec)
_CONFIRM_SPONTANEOUS_SYSTEM = (
    "You keep the memory of My_AI, a personal assistant. Pieces of information from the "
    "user's memory, numbered, are about to be removed because of their last "
    "message. For each one, answer true only if their message makes it false: they say "
    "something else on the same subject (« j'ai déménagé à Nantes » makes « j'habite à "
    "Lyon » false; « je code maintenant sous VS Code » makes « j'utilise PyCharm » false: two "
    "tools for the same use). « Maintenant », « désormais », « je suis passé à » "
    "announce such a change: what held before for the same use no longer holds. "
    "Answer false if it is about something else, even if they say something new about "
    "themselves. Answer false too when it stays true with what they add (« j'ai aussi un "
    "chien » does not make « j'ai un chat » false)."
)
# L'exemple des outils : sans lui, le second appel gardait « j'utilise black » pour
# « maintenant je formate avec ruff », et de même jest pour vitest, ou des commits en
# anglais pour des commits en français (16 cas sur 20 tranchés juste, 19 avec).
# « Maintenant », « désormais »… et ce qui s'ajoute : sans eux, il gardait « j'utilise
# unittest » pour « en fait, maintenant j'utilise pytest pour mes tests » et « je suis
# comptable » pour « j'ai changé de métier : je suis boulanger maintenant », et retirait
# « mon chat s'appelle Félix » pour « j'ai adopté un deuxième chat, Moka » (chaque fois).
# Sonde de 27 paires, deux fois chacune : 48 verdicts justes sur 54 avant, 54 avec


def _confirm_prompt(message: str, new: Sequence[str], candidates: Sequence[str],
                    asked: bool) -> str:
    """Ce que lit le second appel (MemoryReader.confirm) : le message, ce qui en est
    retenu, puis les faits qu'il retirerait, numérotés."""
    if len(message) > _READ_MESSAGE_CHARS:
        message = message[:_READ_MESSAGE_CHARS] + "…"
    lines = ["User's last message:", message, ""]
    if new:
        lines.append("What they ask to remember:" if asked else "What is remembered from it:")
        lines.extend(f"- {fact}" for fact in new)
        lines.append("")
    lines.append("Pieces of information about to be removed from their memory:")
    lines.extend(f"{number}. {fact}" for number, fact in enumerate(candidates, 1))
    lines += ["", "For each number, true (to remove) or false (to keep)."]
    return "\n".join(lines)


def _known_lines(known: Sequence[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """Faits du code déjà retenus, (pour quoi ils valent, texte), pour _read_prompt."""
    lines = []
    for fact in known:
        scope, folder = fact_scope(fact)
        where = (f"project {project_name(folder)}" if scope == SCOPE_PROJECT
                 else "all their projects")
        lines.append((where, str(fact.get("value") or "")))
    return lines


@dataclass
class Reading:
    """Ce que le modèle lit d'un message : les informations à retenir, et les numéros,
    dans la liste qu'il a reçue, des faits à oublier."""

    remember: List[str] = field(default_factory=list)
    forget: List[int] = field(default_factory=list)


class MemoryReader:
    """
    Ce qu'un message change dans la mémoire du code, lu par le modèle de la
    conversation (CodeMemory.update) : un appel court à Ollama, en JSON contraint.
    Le chat a le sien (core/chat_memory.py), avec ses consignes.
    """

    TIMEOUT_SECONDS = 60
    # Consignes : le message demande de retenir ou d'oublier, ou non
    ASKED_SYSTEM = _ASKED_SYSTEM
    SPONTANEOUS_SYSTEM = _SPONTANEOUS_SYSTEM
    CONFIRM_ASKED_SYSTEM = _CONFIRM_ASKED_SYSTEM
    CONFIRM_SPONTANEOUS_SYSTEM = _CONFIRM_SPONTANEOUS_SYSTEM
    # Sans demande : des exemples (faits connus, message, réponse), lus comme des
    # échanges avant le vrai message (le chat : core/chat_memory.py)
    SPONTANEOUS_EXAMPLES: Sequence[Tuple[Sequence[Tuple[str, str]], str, Dict[str, Any]]] = ()

    @staticmethod
    def prompt(message: str, context: Sequence[Tuple[str, str]],
               known: Sequence[Tuple[str, str]], project: str) -> str:
        """Ce que le modèle lit : faits retenus, numérotés, échanges, message."""
        return _read_prompt(message, context, known, project)

    def spontaneous_system(self, message: str) -> str:
        """La consigne d'une lecture sans demande, pour ce message (le chat : selon sa
        langue)."""
        del message
        return self.SPONTANEOUS_SYSTEM

    def __init__(self, chat_url: str, model: str, num_ctx: int,
                 post: Optional[Callable[..., Any]] = None):
        self._chat_url = chat_url
        self._model = model
        self._num_ctx = int(num_ctx)
        self._post = post or requests.post

    @classmethod
    def for_llm(cls, llm: Optional[Dict[str, Any]]) -> Optional["MemoryReader"]:
        """Celui du modèle de la conversation Code (chat_url, model, num_ctx), ou None."""
        if not llm or not llm.get("chat_url") or not llm.get("model"):
            return None
        return cls(str(llm["chat_url"]), str(llm["model"]), int(llm.get("num_ctx") or 32768))

    def __call__(self, message: str, context: Sequence[Tuple[str, str]],
                 known: Sequence[Tuple[str, str]], project: str, asked: bool) -> Reading:
        """
        asked : le message demande de retenir ou d'oublier ; sinon, il n'en retient
        qu'une préférence durable, s'il en donne une.

        Raises:
            requests.RequestException, ValueError: modèle injoignable, réponse illisible.
        """
        examples = [] if asked else [
            (self.prompt(said, (), facts, ""), answer)
            for facts, said, answer in self.SPONTANEOUS_EXAMPLES
        ]
        data = self._ask(self.ASKED_SYSTEM if asked else self.spontaneous_system(message),
                         self.prompt(message, context, known, project), _READ_SCHEMA, 400,
                         examples)
        remember = [fact for fact in (_clean_fact(item) for item in data.get("remember") or []
                                      if isinstance(item, str)) if fact]
        forget = []
        for item in data.get("forget") or []:
            try:
                forget.append(int(item))
            except (TypeError, ValueError):
                continue
        return Reading(remember[:_MAX_READ_FACTS], forget)

    def confirm(self, message: str, new: Sequence[str], candidates: Sequence[str],
                asked: bool) -> List[bool]:
        """
        Les faits que le modèle propose de retirer (candidates), confirmés un par
        un : True pour celui que le message désigne (« oublie que… ») ou rend faux
        (new, ce qui en est retenu, le remplace).

        Raises:
            requests.RequestException, ValueError: modèle injoignable, réponse illisible.
        """
        keys = [str(number) for number in range(1, len(candidates) + 1)]
        schema = {"type": "object", "properties": {key: {"type": "boolean"} for key in keys},
                  "required": keys}
        data = self._ask(self.CONFIRM_ASKED_SYSTEM if asked else self.CONFIRM_SPONTANEOUS_SYSTEM,
                         _confirm_prompt(message, new, candidates, asked), schema,
                         20 + 10 * len(keys))
        return [data.get(key) is True for key in keys]

    def _ask(self, system: str, prompt: str, schema: Dict[str, Any], num_predict: int,
             examples: Sequence[Tuple[str, Dict[str, Any]]] = ()) -> Dict[str, Any]:
        """Un appel court au modèle, sans réflexion, en JSON contraint par schema ;
        examples : (message, réponse) lus comme des échanges avant le vrai."""
        turns: List[Dict[str, str]] = []
        for said, answer in examples:
            turns.append({"role": "user", "content": said})
            turns.append({"role": "assistant",
                          "content": json.dumps(answer, ensure_ascii=False)})
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                *turns,
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "think": False,
            "format": schema,
            "keep_alive": "1h",
            # Même fenêtre de contexte que la conversation : une autre ferait
            # recharger le modèle par Ollama (cf. LocalLLM.gen_num_ctx)
            "options": {"temperature": 0, "num_ctx": self._num_ctx,
                        "num_predict": num_predict, "num_keep": -1},
        }
        response = self._post(self._chat_url, json=cut_request(payload),
                              timeout=self.TIMEOUT_SECONDS)
        response.raise_for_status()
        content = ((response.json() or {}).get("message") or {}).get("content") or ""
        data = json.loads(content)
        if not isinstance(data, dict):
            raise ValueError(f"Réponse inattendue : {content[:120]!r}")
        return data


@dataclass
class Remembered:
    """Information retenue depuis un message de la conversation Code."""

    fact: str
    fact_id: int
    # Nouvelle (ou désormais valable pour tous les projets), sinon déjà connue
    created: bool
    scope: str
    # Dossier d'un fait de projet ("" pour tous les projets)
    project: str

    def where(self) -> str:
        """Pour quoi elle vaut, dans le prompt du modèle."""
        if self.scope == SCOPE_PROJECT:
            return f"the project « {project_name(self.project)} »"
        return "all their projects"


@dataclass
class Forgotten:
    """Fait retiré de la mémoire : demandé (« oublie que… »), ou remplacé."""

    fact: str
    fact_id: int
    scope: str
    project: str


@dataclass
class MemoryUpdate:
    """Ce qu'un message de la conversation Code a changé dans la mémoire du code."""

    # L'utilisateur l'a demandé (sinon, retenu de lui-même par le modèle)
    asked: bool
    remembered: List[Remembered] = field(default_factory=list)
    forgotten: List[Forgotten] = field(default_factory=list)
    # Le message ne demande rien d'autre
    alone: bool = False
    # Demandé de retenir, sans qu'on sache quoi (« retiens-le » sans rien avant)
    unclear: bool = False
    # Demandé d'oublier, et rien de tel n'est retenu
    missing: bool = False
    # Demandé de retenir, mais ce que le modèle a lu n'a pas pu être gardé (rien de
    # ce que l'utilisateur a écrit, ou une tâche) : rien n'a changé
    failed: bool = False

    @property
    def changed(self) -> bool:
        """La mémoire a-t-elle changé (ou une information demandée y est-elle déjà) ?"""
        return bool(self.remembered or self.forgotten)

    def prompt_note(self) -> str:
        """Note ajoutée à son message pour le modèle, quand l'utilisateur a demandé
        quelque chose : ce qui a été fait, qu'il confirme (sans elle, un petit modèle
        répondait « c'est noté » sans rien avoir enregistré, ou relançait des outils).
        Il la recopiait parfois à la fin de sa réponse : elle le lui interdit. ""
        sans demande, ou pour une demande sans effet qu'il n'a pas à commenter."""
        if not self.asked:
            return ""
        hidden = " Do not copy this note."
        then = (" Their message asks for nothing else: your reply is limited to that, "
                "without a tool." if self.alone
                else " Then answer the rest of their message.")
        if self.unclear:
            return ("[Memory] The user asks to remember something, but it is not "
                    "clear what: My_AI saved nothing. Do not say that it is noted; "
                    f"ask them in one sentence what they want you to remember.{hidden}")
        if self.missing:
            return ("[Memory] The user asks to forget something, but My_AI has "
                    "nothing of the kind in its memory for their code: nothing was removed. "
                    f"Tell them so in one sentence.{then}{hidden}")
        if self.failed:
            return ("[Memory] My_AI could not read what the user asks to "
                    "remember: nothing changed in its memory. Do not say that it is noted; "
                    "tell them so in one sentence, and suggest that they rephrase it."
                    f"{then}{hidden}")
        new = [item for item in self.remembered if item.created]
        known = [item for item in self.remembered if not item.created]
        done = []
        if self.forgotten:
            done.append("removed from its memory: " + " ; ".join(
                f"« {item.fact} »" for item in self.forgotten))
        if new:
            done.append("saved to its memory, " + " ; ".join(
                f"for {item.where()}: {fact_for_prompt(item.fact)}" for item in new))
        if not done:
            if not known:
                return ""
            return ("[Memory] This was already in My_AI's memory, " + " ; ".join(
                f"for {item.where()}: {fact_for_prompt(item.fact)}" for item in known)
                + f". Tell them so in one sentence.{then}{hidden}")
        note = "[Memory] At the user's request, My_AI has just " + " and ".join(done) + "."
        if known:
            note += " This was already in its memory: " + " ; ".join(
                fact_for_prompt(item.fact) for item in known) + "."
        single = len(new) == 1 and not self.forgotten and not known
        confirmation = memorization_confirmation(new[0].fact) if single else None
        example = f" (for example: « {confirmation} »)" if confirmation else ""
        return f"{note} Confirm it to them in one sentence{example}.{then}{hidden}"


def rereader(reader: Any, message: str, known: Sequence[Tuple[str, str]],
             project: str) -> Optional[Callable[[Sequence[Tuple[str, str]]], Reading]]:
    """La lecture d'une demande par reader (MemoryReader), à refaire sur d'autres
    échanges (apply_reading, reread) ; None sans modèle."""
    if reader is None:
        return None
    return lambda exchanges: reader(message, list(exchanges), known, project, True)


def _confirmed(confirm: Callable[..., List[bool]], message: str, kept: Sequence[str],
               forget: List[Dict[str, Any]], asked: bool, label: str) -> List[Dict[str, Any]]:
    """
    Les faits à retirer que le second appel confirme (apply_reading). Celui qui est
    retenu de nouveau (« retiens-le pour tous mes projets ») ne lui est pas montré :
    il reste de toute façon. Si l'appel échoue, seule une demande d'oubli garde ce
    que le modèle a lu ; sans demande, dans le doute, rien n'est retiré.
    """
    again = {_loose(fact) for fact in kept}
    asked_for = [fact for fact in forget if _loose(str(fact.get("value") or "")) not in again]
    if not asked_for:
        return forget
    values = [str(fact.get("value") or "") for fact in asked_for]
    try:
        verdicts = list(confirm(message, list(kept), values, asked))
    except Exception as exc:  # pylint: disable=broad-except
        logger.warning("%s : retrait non confirmé (%s)", label, exc)
        return forget if asked and asks_to_forget(message) else []
    verdicts += [False] * (len(asked_for) - len(verdicts))
    dropped = {id(fact) for fact, keep in zip(asked_for, verdicts) if not keep}
    for fact in asked_for:
        if id(fact) in dropped:
            logger.info("%s : « %s » n'est pas visé par le message, gardé", label,
                        str(fact.get("value") or "")[:80])
    return [fact for fact in forget if id(fact) not in dropped]


def apply_reading(kb: Any, message: str, reading: Reading, known: Sequence[Dict[str, Any]],
                  shown: Sequence[Dict[str, Any]], *, asked: bool, scope: str,
                  project: str = "", context: Sequence[Tuple[str, str]] = (),
                  rules: Optional[Callable[[str], Tuple[Optional[str], str]]] = None,
                  source: str = "code", wanted: Optional[Callable[[], bool]] = None,
                  label: str = "Conversation Code",
                  confirm: Optional[Callable[..., List[bool]]] = None,
                  reread: Optional[Callable[[Sequence[Tuple[str, str]]], Reading]] = None,
                  said_otherwise: Optional[Callable[[str], bool]] = None,
                  ) -> Optional[MemoryUpdate]:
    """
    Ce que le modèle a lu d'un message (reading), vérifié puis écrit dans la base :
    pour la conversation Code (CodeMemory.update) ou pour le chat
    (core/chat_memory.py).

    known : les faits que le message peut viser ; shown : ceux que le modèle a reçus,
    numérotés (reading.forget s'y rapporte). rules(message) → (information, portée) :
    ce que les règles lisent quand le modèle n'a rien lu de retenable d'une demande.
    scope, project : où va ce qui est retenu (un fait de projet sans dossier va à
    tous les projets). source : la colonne source des faits ; label : les journaux.
    confirm(message, retenus, faits, asked) → [bool] : chaque fait que le modèle
    retirerait est-il bien visé (MemoryReader.confirm) ? Sans lui, retirés tels quels.
    reread(échanges) → Reading : la même lecture, sur d'autres échanges ; un renvoi
    (« retiens ça ») dont rien n'a pu être gardé est relu sur les seuls messages de
    l'utilisateur. said_otherwise(fait) : sans demande, le message dit-il ce fait avec
    d'autres mots que les siens (une consigne pour l'IA, dans la tournure du modèle :
    core/chat_memory.py) ? Il est alors gardé comme s'il les reprenait.
    """
    facts = list(reading.remember)
    # « Retiens ceci : … » : le bloc en entier, avec ses mots (une procédure, des
    # consignes), que le modèle découpait ou reformulait ; ce qu'il remplace reste
    # lu par lui
    block = remember_block(message) if asked else None
    block = _trim_scope(block) if block else None
    if block:
        facts = [block]
    elif asked and facts and asks_to_forget(message) and not asks_to_remember(message):
        # Une demande d'oubli : ce qu'elle désigne n'est pas à retenir. Le vrai modèle
        # retenait « أنا أملك كلبًا » (j'ai un chien) de « انس أنني أملك كلبا » (oublie
        # que j'ai un chien)
        target = forget_object(message)
        misread = [fact for fact in facts if target and _covered(fact, target)]
        for fact in misread:
            logger.info("%s : « %s » est ce qu'il demande d'oublier, pas retenu", label,
                        fact[:80])
        facts = [fact for fact in facts if fact not in misread]

    # Ce que l'utilisateur a écrit : son message ; pour une demande, aussi ce à
    # quoi il renvoie (« retiens ça », « retiens-le pour tous mes projets »).
    # Sans demande, la moitié des mots du fait doit en venir ; avec, un seul
    # suffit (il reformule parfois : « j'utilise pytest » → « je fais mes tests
    # avec pytest »)
    sources = [message]
    if asked:
        sources += [text for _who, text in context]
        sources += [str(fact.get("value") or "") for fact in known]
    # Un fait déjà retenu n'est repris que si le message ou les échanges en parlent
    # (« retiens-le pour tous mes projets », juste après l'avoir fait retenir).
    # Après une réponse qui disait l'information déjà enregistrée, le vrai modèle
    # recopiait sinon toute la liste « Already remembered » pour « retiens ça » : cinq
    # cartes « Mémorisé », et les faits du code copiés dans le chat
    said = [message] + [text for _who, text in context]
    retained = {_loose(str(fact.get("value") or "")) for fact in known}

    def keep(candidates: Sequence[str]) -> List[str]:
        kept: List[str] = []
        for written in candidates:
            fact = _known_wording(written, known)
            if written != block and _DONE_TASK_RE.match(fact):
                logger.info("%s : « %s » est une tâche, pas retenu", label, fact[:80])
            elif not _grounded(fact, sources, strict=not asked) and not (
                    not asked and said_otherwise is not None and said_otherwise(fact)):
                logger.info("%s : « %s » ne vient pas de l'utilisateur, pas retenu",
                            label, fact[:80])
            elif _loose(fact) in retained and not _grounded(fact, said):
                logger.info("%s : « %s » est déjà retenu, et ni le message ni les échanges "
                            "n'en parlent : pas repris", label, fact[:80])
            elif _loose(fact) not in {_loose(other) for other in kept}:
                kept.append(fact)
        return kept

    kept = keep(facts)
    if asked and kept and rules is not None and request_languages(message):
        # Dans les dix autres langues, le modèle, dont les consignes sont en français,
        # traduisait parfois le fait (« j'habite à Porto », de « Lembra que moro no
        # Porto ») ou recopiait le verbe (« Ricorda che abito a Torino ») : ce que les
        # règles lisent, ses mots, le remplace
        written, rule_scope = rules(message)
        if written and any(not _in_their_words(fact, message, written) for fact in kept):
            logger.info("%s : %s remplacé par ses mots : « %s »", label,
                        [fact[:60] for fact in kept], written[:80])
            kept, scope = [written], rule_scope
    if (asked and reread is not None and (not kept or any(map(_SECOND_PERSON_RE.match, kept)))
            and only_asks_to_remember(_without_scope(message))):
        # « Retiens ça » dont le modèle n'a rien tiré : relu sur ce que l'utilisateur
        # a dit, sans les réponses de l'assistant, qui l'égaraient (« c'est
        # enregistré », écrit sans que rien ne le soit). De même s'il a repris les mots
        # de l'assistant (« Ton code de casier est le 4815 », après « Ton code de
        # casier est bien le 4815. Si tu veux que je m'en souvienne, dis-moi
        # « retiens ça » ») : à la deuxième personne, le fait passerait pour une
        # consigne pour l'IA. S'il n'en tire rien, la première lecture reste
        own = [(who, text) for who, text in context if who in _USER_LABELS]
        if own and len(own) < len(context):
            try:
                again = reread(own)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("%s : renvoi non relu (%s)", label, exc)
            else:
                logger.info("%s : renvoi relu sans les réponses de l'assistant : retenir %s",
                            label, [fact[:60] for fact in again.remember])
                kept_again = keep(list(again.remember))
                if kept_again or not kept:
                    reading, facts, kept = again, list(again.remember), kept_again
    if asked and not kept and (facts or not reading.forget):
        # Le modèle n'a rien lu de retenable là où il fallait : les règles
        fact, rule_scope = rules(message) if rules else (None, scope)
        if fact:
            kept, scope = [fact], rule_scope
    if asked and request_languages(message) and only_asks_to_remember(_without_scope(message)):
        # Un renvoi dans les dix autres langues (« 记住这个 ») : ce qui est retenu vient
        # tout entier de ses propres messages. Le vrai modèle, dont les consignes sont en
        # français, recopiait l'exemple de sa consigne (« mon frère s'appelle Paul »),
        # qu'un seul mot commun avec la réponse en français de l'assistant laissait
        # passer ; ou il traduisait sa phrase. Sinon : sa dernière information, ses mots
        own = " ".join([message] + [text for who, text in context if who in _USER_LABELS])
        mine = [fact for fact in kept if _covered(fact, own)]
        if not mine:
            said = _last_statement(context)
            mine = [said] if said else []
        if mine != kept:
            logger.info("%s : renvoi, %s remplacé par ses mots : %s", label,
                        [fact[:60] for fact in kept], [fact[:60] for fact in mine])
            kept = mine
    # Un remplacement dont le nouveau fait n'a pas pu être gardé : l'ancien reste. Pas
    # pour une demande qui ne fait qu'oublier : rien n'y était à retenir, et le vrai
    # modèle proposait parfois un fait (une traduction) à « انس أنني أملك كلبا » ; la
    # demande comptait comme ratée, et la réponse disait l'avoir supprimé
    failed = bool(facts) and not kept and not (
        asked and asks_to_forget(message) and not asks_to_remember(message))
    if scope == SCOPE_PROJECT and not project:
        scope = SCOPE_CODE
    where = project if scope == SCOPE_PROJECT else ""
    forget = [shown[number - 1] for number in dict.fromkeys(reading.forget)
              if 1 <= number <= len(shown)]
    if failed or (not asked and not kept):
        # Sans demande, rien n'est supprimé : au plus remplacé par ce qu'il dit
        forget = []
    elif not asked:
        forget = forget[:_MAX_SPONTANEOUS_FORGET]
    elif not forget and not kept and asks_to_forget(message) and not asks_to_remember(message):
        # Une demande d'oubli dont le modèle n'a rien désigné : le fait connu qui a les
        # mêmes mots que ce qu'elle désigne, s'il y en a un, confirmé ensuite comme les
        # autres. Le vrai modèle lisait parfois « انس أنني أعيش في دبي » (oublie que
        # j'habite à Dubaï) comme une demande de retenir : rien n'était retiré, et la
        # réponse disait n'avoir rien retenu
        target = forget_object(message)
        forget = [fact for fact in shown
                  if target and _same_words(str(fact.get("value") or ""), target)]
        for fact in forget:
            logger.info("%s : « %s » a les mots de ce qu'il demande d'oublier", label,
                        str(fact.get("value") or "")[:80])
    if forget and confirm is not None:
        forget = _confirmed(confirm, message, kept, forget, asked, label)
    if wanted is not None and not wanted():
        return None

    remembered = []
    for fact in kept:
        fact_id, created = kb.remember(fact, source=source, scope=scope, project=where)
        remembered.append(Remembered(fact, fact_id, created, scope, where))
    kept_ids = {item.fact_id for item in remembered}
    if not asked:
        # Une préférence redite : déjà retenue, rien à montrer
        remembered = [item for item in remembered if item.created]
    forgotten = []
    for fact in forget:
        # Retenu de nouveau (« retiens-le pour tous mes projets ») : il reste
        if fact["id"] in kept_ids or not kb.delete_fact(fact["id"]):
            continue
        fact_scope_, folder = fact_scope(fact)
        forgotten.append(Forgotten(str(fact.get("value") or ""), fact["id"],
                                   fact_scope_, folder))
    update = MemoryUpdate(asked, remembered, forgotten)
    if not asked:
        return update if update.changed else None
    if update.changed:
        if len(remembered) == 1:
            # Retenu, au besoin à la place d'un autre (« retiens plutôt que… »)
            update.alone = _asks_nothing_else(message, remembered[0].fact)
        elif not remembered:
            update.alone = only_asks_to_forget(_without_scope(message))
    elif failed:
        update.failed = True
        # « Retiens ça » seul : rien d'autre à faire que le dire, sans outils (le vrai
        # modèle cherchait dans sa mémoire, puis répondait en français à « 记住这个 »)
        update.alone = only_asks_to_remember(_without_scope(message))
    elif only_asks_to_remember(_without_scope(message)):
        update.unclear = update.alone = True
    elif asks_to_forget(message) and _forgets_a_fact(message):
        update.missing = True
        update.alone = only_asks_to_forget(_without_scope(message))
    return update


class CodeMemory:
    """Faits et documents de My_AI vus de la conversation Code."""

    def __init__(
        self,
        knowledge_base: Any,
        search: Optional[Callable[..., str]] = None,
        auto_extract: Optional[Callable[[], bool]] = None,
        reader: Optional[Callable[[Optional[Dict[str, Any]]], Any]] = None,
    ):
        """
        Args:
            knowledge_base: KnowledgeBaseManager (faits SQLite).
            search: AIEngine.search_memory (faits donnés, puis documents de la
                fenêtre Mémoire) ; sans elle, les faits seulement.
            auto_extract: réglage knowledge_base.auto_extract : My_AI mémorise-t-il
                depuis les conversations ?
            reader: pour le modèle de la conversation (chat_url, model, num_ctx), ce
                qui lit ce qu'un message change (MemoryReader.for_llm) ; sans lui,
                seules les demandes « retiens que… », lues par des règles.
        """
        self._kb = knowledge_base
        self._search = search
        self._auto_extract = auto_extract or (lambda: True)
        self._reader = reader

    def facts(self, roots: Sequence[str]) -> List[Dict[str, Any]]:
        """Faits reçus d'office avec ces dossiers ouverts (prompt_block)."""
        return self._kb.code_facts(roots)

    def prompt_block(self, roots: Sequence[str],
                     facts: Optional[List[Dict[str, Any]]] = None) -> str:
        """Section « Memory » du prompt système : les faits du code, puis comment
        lire le reste de la mémoire et y écrire."""
        facts = self.facts(roots) if facts is None else facts
        lines: List[str] = []
        projects: Dict[str, List[Dict[str, Any]]] = {}
        everywhere = []
        for fact in facts:
            scope, folder = fact_scope(fact)
            if scope == SCOPE_PROJECT:
                projects.setdefault(project_name(folder), []).append(fact)
            elif scope == SCOPE_CODE:
                everywhere.append(fact)
        if facts:
            lines.append("What the user asked you to remember for their code "
                         "(🧠 Memory window of My_AI):")
            for name, group in projects.items():
                lines.append(f"For the project {name}:")
                lines.extend(f"- {self._kb.prompt_text(fact)}" for fact in group)
            if everywhere:
                lines.append("For all their projects:")
                lines.extend(f"- {self._kb.prompt_text(fact)}" for fact in everywhere)
            lines.append("")
            lines.append(
                "Apply these instructions when they concern what you are doing. Do not copy "
                "them into files, comments or commit messages, and only talk about "
                "them if you are asked to.")
        lines.append(
            "The rest of their memory (what they told you about themselves, documents they "
            "put in My_AI: requirements documents, notes…) is read with the search_memory "
            "tool, only when they talk about it.")
        lines.append(
            "You do not write in this memory yourself: My_AI takes care of it. When "
            "the user asks you to remember, replace or forget something "
            "(« retiens que… », « retiens plutôt que… », « oublie que… »), a [Memory] note "
            "at the end of their message tells you what was done; you do not copy it. A "
            "lasting preference they give in passing (« j'utilise toujours black »), My_AI "
            "remembers it by itself and shows it with a card: apply it, without saying "
            "yourself that you noted it.")
        return "\n".join(lines)

    @staticmethod
    def asks(message: str) -> bool:
        """Le message demande-t-il de retenir ou d'oublier quelque chose ? La mémoire
        change alors avant la réponse, qui le confirme (update, asked). Pas une demande
        qui vise un skill (« oublie le skill pdf-outils ») : elle va au skill
        (asks_memory)."""
        return asks_memory(message)

    def update(self, message: str, roots: Sequence[str],
               context: Sequence[Tuple[str, str]] = (),
               llm: Optional[Dict[str, Any]] = None,
               asked: Optional[bool] = None,
               wanted: Optional[Callable[[], bool]] = None) -> Optional[MemoryUpdate]:
        """
        Ce que le message de l'utilisateur change dans la mémoire du code, fait :
        pour le premier dossier ouvert, ou pour tous ses projets si le message le
        dit (ou si VS Code n'a aucun dossier ouvert).

        asked (par défaut : asks) : le message demande de retenir ou d'oublier. Le
        modèle de la conversation (llm) lit alors quoi retenir, remplacer ou
        oublier, avec les derniers échanges (context : (« User » ou
        « Assistant », texte)) et les faits déjà retenus ; sans lui, s'il échoue ou
        ne trouve rien, les règles de remember_request lisent les « retiens que… ».
        Sinon, il lit si le message donne une préférence durable, à retenir, au
        besoin à la place d'un fait qu'elle contredit (sans modèle : rien).

        Chaque information retenue vient de ce que l'utilisateur a écrit
        (_grounded) : son message, et pour une demande, les échanges et les faits
        auxquels il renvoie. Pour quels projets : les mots du message, pas le modèle.

        wanted : appelé avant d'écrire ; False (réponse arrêtée entre-temps) : rien
        n'est écrit, puisque aucune carte ne pourrait plus le montrer.

        Returns:
            None si le message ne change rien et ne demandait rien ; sinon ce qui a
            changé (une demande sans effet : unclear ou missing, pour la note).
        """
        if not message or not self._auto_extract():
            return None
        if asked is None:
            asked = self.asks(message)
        if not asked and word_count(message) < _MIN_SPONTANEOUS_WORDS:
            return None
        if not asked and names_a_skill(message):
            # Ce qu'on demande à un skill va dans le skill (core/skill_tools.py), comme
            # dans le chat (core/chat_memory.py) : « retiens que… » le garde
            return None
        reader = self._reader(llm) if self._reader is not None and llm else None
        if not asked and reader is None:
            return None
        project = next((root for root in roots or () if root), "")
        known = self._kb.code_facts(roots)
        shown = sorted(known, key=lambda fact: str(fact.get("updated_at") or ""))
        shown = shown[-_MAX_KNOWN_FACTS:]
        lines, name = _known_lines(shown), project_name(project) if project else ""
        reading = Reading()
        if reader is not None:
            try:
                reading = reader(message, list(context) if asked else [], lines, name, asked)
                logger.info("Conversation Code : mémoire lue par le modèle (%s) : retenir %s, "
                            "oublier %s", "demande" if asked else "sans demande",
                            [fact[:60] for fact in reading.remember], reading.forget)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Conversation Code : le modèle n'a pas lu la mémoire (%s)", exc)
                reading = Reading()
        if asked and _THIS_PROJECT_RE.search(message):
            # « Oublie tout ce que tu as retenu pour ce projet » : ce qui vaut pour tous
            # ses projets reste. Le vrai modèle le retirait aussi, et le second appel,
            # qui ne voit pas pour quoi vaut chaque fait, le confirmait
            reading.forget = [number for number in reading.forget
                              if 1 <= number <= len(shown)
                              and fact_scope(shown[number - 1])[0] == SCOPE_PROJECT]
        scope = SCOPE_CODE if _ALL_PROJECTS_RE.search(message) else SCOPE_PROJECT
        return apply_reading(self._kb, message, reading, known, shown, asked=asked,
                             scope=scope, project=project, context=context,
                             rules=lambda text: remember_request(text)[:2], source="code",
                             wanted=wanted, confirm=getattr(reader, "confirm", None),
                             reread=rereader(reader, message, lines, name))

    def search(self, query: str, n_results: int = 5, document: str = "",
               roots: Sequence[str] = ()) -> str:
        """Outil search_memory de la conversation Code : faits du chat, du code et de
        ces dossiers (pas ceux des autres projets), puis documents de la mémoire.

        Faute de fait correspondant, seuls ceux du code sont proposés : une
        recherche de cahier des charges ne ramène pas les faits du chat (nom,
        famille…), qui n'ont rien à faire dans le code.
        """
        code = self._kb.code_facts(roots)
        pool = self._kb.chat_facts() + code
        if self._search is not None:
            return self._search(query, n_results, document, facts=pool, recent=code)
        found = self._kb.search_text(query, n_results, facts=pool, recent=code)
        return found or "No result in the memory (remembered facts and indexed documents)."


def code_memory_for(engine: Any) -> Optional[CodeMemory]:
    """Mémoire de la conversation Code, de l'AIEngine de l'appli (None sans base de faits)."""
    knowledge_base = getattr(engine, "knowledge_base", None)
    if knowledge_base is None:
        return None
    return CodeMemory(
        knowledge_base,
        search=getattr(engine, "search_memory", None),
        auto_extract=getattr(engine, "_memory_auto_extract", None),
        reader=MemoryReader.for_llm,
    )
