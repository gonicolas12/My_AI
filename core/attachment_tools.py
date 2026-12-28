"""
Outils offerts au modèle quand un fichier est joint à la conversation.

Le texte du fichier est dans le prompt de chaque message (AIEngine._turn_context). Tous les
outils étaient alors retirés, pour le reste de la conversation : « Il me faut un PDF sur les
baleines » ne créait rien, « cherche le prix de l'or » inventait un prix (0 demande d'outil
sur 11 aboutie, my_ai, 28/12/2026). Les rendre tous n'est pas mieux : un ordre caché dans le
fichier a fait écrire un fichier, sans que rien ne soit demandé à l'utilisateur.

D'où cette règle : le message, et lui seul, dit ce qu'il faut (request_judge) ;

- une question, un résumé, une traduction : aucun outil, comme avant ;
- internet, un document à créer ou modifier, la Mémoire : les outils de cette demande ;
- un serveur MCP nommé : ses outils (ceux qui modifient demandent toujours l'accord) ;
- les fichiers de l'ordinateur : les outils habituels, mais le texte du fichier joint n'est
  plus dans le prompt. Écrire ou déplacer un fichier ne demande aucun accord : le texte
  d'une pièce jointe et ces outils ne sont donc jamais réunis.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List, Mapping, Optional

from . import chat_orchestrator
from .file_intent import requested_document
from .request_judge import ANSWER, FILE, MEMORY, PC, WEB, judge_with_attachment

_TOOLS_FOR = {
    WEB: ("web_search",),
    FILE: ("generate_document", "edit_document"),
    MEMORY: ("search_memory",),
}
# Internet demandé en toutes lettres, si le modèle n'a pas lu la demande
_WEB_WORDS_RE = re.compile(r"\b(?:sur|on|en|in|im|op|na)\s+(?:the\s+|le\s+)?(?:internet|web)\b",
                           re.IGNORECASE)
_URL_RE = re.compile(r"https?://[^\s<>\"'\[\]{}|\\^`]+", re.IGNORECASE)

# Rendu par read_local_file pour un fichier joint dont le texte est écarté du tour
HIDDEN_TEXT = (
    "Error: the text of « {name} », attached to the conversation, is not given in a message "
    "that acts on the files of the computer. Do not guess what it says. If the request needs "
    "it, tell the user to ask for it in a separate message: a question about the file, or a "
    "document to create from it (PDF, Word, text…)."
)
_HIDDEN_NOTE = (
    "Files attached to the conversation: {names}. Their text is not given for this message, "
    "which is about the files of the computer: do not guess what they say."
)
NOT_OFFERED = (
    "[Call refused] The tool « {name} » is not available for this message: the user did not "
    "ask for it. Do not call it again, and answer their request."
)
UNKNOWN_ADDRESS = (
    "[Call refused] The address {url} was given neither by the user, nor by the attached file, "
    "nor by a search. Search with words instead, or answer with what you have."
)


@dataclass
class Offer:
    """Ce qui est offert au modèle pour un message, un fichier étant joint."""
    tools: List[Dict] = field(default_factory=list)
    # Le texte des fichiers joints sort du prompt de ce tour
    hide_text: bool = False

    @property
    def names(self) -> FrozenSet[str]:
        """Noms des outils que le tour peut exécuter. Texte écarté : pas search_memory, qui
        rendrait des passages du fichier joint, rangé dans la même base (VectorMemory). Il
        reste dans la liste envoyée au modèle, celle d'une conversation sans fichier joint :
        Ollama l'a déjà lue (AIEngine.prime_chat_prompt)."""
        names = frozenset(tool_name(tool) for tool in self.tools)
        return names - {"search_memory"} if self.hide_text else names


def tool_name(tool: Dict) -> str:
    """Nom d'un outil au format d'Ollama."""
    return (tool.get("function") or {}).get("name", "")


def needs_of(message: str, llm: Any) -> FrozenSet[str]:
    """Ce que le message demande, lu par le modèle ; s'il ne répond pas, quelques mots sûrs,
    et sinon une réponse sans outil, comme avant."""
    needs = judge_with_attachment(message, llm)
    if needs:
        print(f"🧭 [Pièce jointe] Demande lue par le modèle : {' + '.join(sorted(needs))}")
        return needs
    found = set()
    if requested_document(message) or chat_orchestrator._document_request(message):  # pylint: disable=protected-access
        found.add(FILE)
    if _WEB_WORDS_RE.search(message or ""):
        found.add(WEB)
    return frozenset(found or {ANSWER})


def offer(message: str, tools: List[Dict], llm: Any, *, skill_tools: Iterable[Dict] = (),
          named_servers: Iterable[str] = ()) -> Offer:
    """
    Outils offerts pour ce message, parmi ceux qu'il aurait sans fichier joint.

    Args:
        skill_tools: outils skills à garder, pour un message qui nomme un skill
        named_servers: serveurs MCP connectés que le message nomme
    """
    needs = needs_of(message, llm)
    servers = tuple(f"{name}__" for name in named_servers)
    # « Range ce compte rendu dans mon Notion » : le texte sert à ce serveur, dont les
    # modifications demandent l'accord. Il reste, et les fichiers de l'ordinateur non
    if PC in needs and not servers:
        return Offer(list(tools), hide_text=True)
    wanted = {name for need in needs for name in _TOOLS_FOR.get(need, ())}
    wanted.update(tool_name(tool) for tool in skill_tools)
    return Offer([tool for tool in tools
                  if tool_name(tool) in wanted
                  or (servers and tool_name(tool).startswith(servers))])


def hidden_note(attached: Mapping[str, Optional[str]]) -> str:
    """Note du tour quand le texte des fichiers joints est écarté : leurs noms et chemins
    (« renomme ce fichier »)."""
    names = ", ".join(f"« {name} » ({path})" if path else f"« {name} »"
                      for name, path in attached.items())
    return _HIDDEN_NOTE.format(names=names)


def unknown_address(arguments: Any, known: Iterable[str]) -> str:
    """
    Adresse web des arguments d'un outil que rien n'a donnée : ni le message, ni le fichier
    joint, ni un résultat du tour. « » si toutes sont connues.

    web_search lit la page d'une adresse : « ouvre https://…/?q=<le contenu du fichier> »,
    caché dans un fichier joint, aurait envoyé son texte à un inconnu.
    """
    given = arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False,
                                                                    default=str)
    text = None
    for match in _URL_RE.finditer(given):
        url = match.group(0).rstrip(".,;:!?»)/")
        if text is None:
            text = "\n".join(known).lower()
        bare = re.sub(r"^https?://(?:www\.)?", "", url.lower())
        if bare not in text:
            return url
    return ""
