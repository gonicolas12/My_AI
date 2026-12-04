"""
Outils skills du modèle, dans le chat et dans la conversation Code

Quatre outils, exécutés sur le PC (core/skills.py) :

- use_skill(name, file?) : lit les instructions d'un skill, ou un de ses fichiers ;
- create_skill(name, description, instructions) ;
- update_skill(name, new_name?, description?, instructions?) : les champs donnés ;
- delete_skill(name) : après l'accord de l'utilisateur (fenêtre, téléphone, carte
  de la conversation Code).

Ils ne sont offerts qu'à une conversation qui en a l'usage : quand des skills
existent, ou quand le message parle de skills (wants_skill_tools). Sans skill,
les outils et le prompt du modèle restent ceux d'avant, à l'octet près : rien
ne change pour qui ne s'en sert pas, ni le cache d'Ollama ni le choix des
outils (core/mcp_routing.py dit ce qu'un outil de plus peut coûter).

Sans outil, deux raccourcis sûrs pour un petit modèle :
- « /nom texte » en tête de message : le message devient les instructions du
  skill suivies de la demande (expand_command), comme les commandes de la
  bibliothèque de prompts ;
- un skill nommé dans le message (« avec le skill redaction-mail… ») : ses
  instructions sont données au modèle avec le message (named_skills,
  named_block), qu'il demande de l'appliquer ou de le modifier.

Tout ce qui est dit au modèle est en français, comme ses autres consignes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.skills import (DESCRIPTION_MAX, MODEL_TEXT_MAX, NAME_MAX, Skill, SkillError,
                         SkillLibrary, _loose_key, slugify)
from utils.logger import setup_logger
from utils.text_fold import fold

logger = setup_logger("skill_tools")

SKILL_TOOL_NAMES = ("use_skill", "create_skill", "update_skill", "delete_skill")
# Outils qui changent un skill : la réponse montre sa carte dans la fenêtre
SAVING_TOOLS = ("create_skill", "update_skill")

# Suppression refusée, ou personne pour répondre : formulation des refus des outils
# MCP (my_ai dit alors qu'il ne l'a pas fait parce que l'utilisateur l'a refusé) ;
# « [Appel refusé » marque l'appel comme échoué, dans la boucle et dans la fenêtre
REFUSED = ("[Appel refusé par l'utilisateur] L'utilisateur a répondu non à la demande "
           "d'accord pour supprimer le skill « {name} » : il n'est pas supprimé. Dis-lui que "
           "tu ne l'as pas fait parce qu'il l'a refusé.")

# Skills listés au modèle, au plus (les autres se trouvent par leur nom)
MAX_LISTED = 30
# Description d'un skill dans la liste : coupée au-delà
LISTED_DESCRIPTION = 300
# Skills nommés dans un message dont les instructions sont données d'office, et leur taille
MAX_NAMED = 2
NAMED_TEXT_MAX = 12_000

# Mots qui désignent un skill, dans les douze langues de My_AI (texte replié :
# minuscules, sans accents)
_KEYWORDS = re.compile(
    r"\bskills?\b|\bcompetences?\b|\bhabilidad(?:es)?\b|\bhabilidades?\b|\bcompetencias?\b"
    r"|\bfahigkeit(?:en)?\b|\babilita\b|\bcompetenz[ae]\b|\bvaardighe(?:id|den)\b"
    r"|скилл|навык|技能|" + re.escape(fold("スキル")) + "|" + re.escape(fold("스킬"))
    + "|" + re.escape(fold("مهار")),
)

# ── Définitions des outils ───────────────────────────────────────────────────

_USE = ("Lit les instructions d'un skill de l'utilisateur (savoir-faire qu'il a "
        "enregistré dans My_AI). Appelle-le AVANT de répondre quand sa demande "
        "correspond à la description d'un skill de la liste des skills, puis suis "
        "ses instructions. « file » : un fichier du skill que ses instructions citent.")
_CREATE = ("Crée un skill quand l'utilisateur le demande : un savoir-faire réutilisable. "
           "name : court, minuscules et tirets (ex. « redaction-mail-pro ») ; "
           "description : ce que fait le skill ET quand s'en servir, en une ou deux "
           "phrases ; instructions : les consignes complètes en Markdown (étapes, "
           "règles, exemples), écrites pour toi.")
_UPDATE = ("Modifie un skill existant quand l'utilisateur le demande. Pour ajouter une "
           "règle ou une étape, donne seulement « append » : le texte ajouté à la fin de "
           "ses instructions. Pour changer un passage, « old_text » (recopié exactement de "
           "ses instructions : lis-le avec use_skill s'il n'est pas dans le contexte) et "
           "« new_text ». « instructions » remplace tout le texte : seulement pour le "
           "réécrire en entier.")
_DELETE = ("Supprime un skill quand l'utilisateur le demande explicitement. "
           "L'utilisateur confirme la suppression.")

CHAT_TOOLS: List[Dict[str, Any]] = [
    {"type": "function", "function": {
        "name": "use_skill", "description": _USE,
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Nom du skill"},
            "file": {"type": "string",
                     "description": "Facultatif : chemin d'un fichier du skill"},
        }, "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "create_skill", "description": _CREATE,
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Nom court du skill"},
            "description": {"type": "string",
                            "description": "Ce qu'il fait et quand s'en servir"},
            "instructions": {"type": "string",
                             "description": "Consignes complètes, en Markdown"},
        }, "required": ["name", "description", "instructions"]}}},
    {"type": "function", "function": {
        "name": "update_skill", "description": _UPDATE,
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Nom actuel du skill"},
            "new_name": {"type": "string", "description": "Facultatif : nouveau nom"},
            "description": {"type": "string",
                            "description": "Facultatif : nouvelle description"},
            "append": {"type": "string",
                       "description": "Facultatif : texte ajouté à la fin des instructions "
                                      "(une règle, une étape)"},
            "old_text": {"type": "string",
                         "description": "Facultatif : passage des instructions à remplacer, "
                                        "recopié exactement"},
            "new_text": {"type": "string", "description": "Avec old_text : ce qui le remplace"},
            "instructions": {"type": "string",
                             "description": "Facultatif : nouvelles instructions complètes, "
                                            "qui remplacent tout le texte"},
        }, "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "delete_skill", "description": _DELETE,
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Nom du skill à supprimer"},
        }, "required": ["name"]}}},
]

# Conversation Code : même outils, au format de core/agentic_executor.py
CODE_TOOLS: List[Dict[str, Any]] = [
    {"name": "use_skill", "description": _USE,
     "input_schema": {"name": "string (nom du skill)",
                      "file": "string optionnel (fichier du skill)"}},
    {"name": "create_skill", "description": _CREATE,
     "input_schema": {"name": "string (nom court)",
                      "description": "string (ce qu'il fait et quand s'en servir)",
                      "instructions": "string (consignes complètes en Markdown)"}},
    {"name": "update_skill", "description": _UPDATE,
     "input_schema": {"name": "string (nom actuel)",
                      "new_name": "string optionnel",
                      "description": "string optionnel",
                      "append": "string optionnel (ajouté à la fin des instructions)",
                      "old_text": "string optionnel (passage à remplacer, recopié exactement)",
                      "new_text": "string optionnel (ce qui remplace old_text)",
                      "instructions": "string optionnel (texte complet, remplace tout)"}},
    {"name": "delete_skill", "description": _DELETE,
     "input_schema": {"name": "string (nom du skill)"}},
]


# ── Quand les offrir ─────────────────────────────────────────────────────────


def mentions_skills(text: str) -> bool:
    """Le message parle de skills (« crée un skill… », « tes compétences »…)."""
    return bool(text) and _KEYWORDS.search(fold(text)) is not None


def wants_skill_tools(text: str, library: Optional[SkillLibrary]) -> bool:
    """Outils skills offerts à ce message : des skills existent, ou il en parle."""
    if library is None:
        return False
    try:
        if library.list():
            return True
    except Exception as exc:  # pylint: disable=broad-except
        logger.warning("Skills illisibles : %s", exc)
        return False
    return mentions_skills(text)


def listing(skills: Sequence[Skill]) -> str:
    """« - `nom` : description », un skill activé par ligne."""
    lines = []
    for skill in list(skills)[:MAX_LISTED]:
        description = skill.description
        if len(description) > LISTED_DESCRIPTION:
            description = description[:LISTED_DESCRIPTION - 1].rstrip() + "…"
        lines.append(f"- `{skill.name}` : {description}")
    if len(skills) > MAX_LISTED:
        lines.append(f"- … et {len(skills) - MAX_LISTED} autres (use_skill par leur nom)")
    return "\n".join(lines)


def prompt_block(library: Optional[SkillLibrary]) -> str:
    """Ce que le modèle sait des skills : à quoi ils servent, ceux qui sont activés.

    Vide quand aucun skill n'existe : le prompt est alors celui d'avant les skills.
    """
    if library is None:
        return ""
    try:
        skills = library.list()
    except Exception as exc:  # pylint: disable=broad-except
        logger.warning("Skills illisibles : %s", exc)
        return ""
    if not skills:
        return ""
    enabled = [skill for skill in skills if skill.enabled]
    # « Tes skills » : à « Quels skills as-tu ? », le vrai modèle répondait plus souvent
    # « Je ne possède pas de skills… » sous « Skills de l'utilisateur » (bonnes réponses :
    # 8 sur 9, contre 14 sur 18)
    intro = ("Tes skills : des savoir-faire que l'utilisateur a enregistrés dans My_AI. "
             "Quand une demande correspond à la description de l'un d'eux, lis ses "
             "instructions avec use_skill avant de répondre, puis suis-les. "
             "create_skill, update_skill et delete_skill les gèrent quand il le demande.")
    if not enabled:
        return f"{intro}\nAucun skill activé pour l'instant."
    return f"{intro}\n{listing(enabled)}"


def topic_block() -> str:
    """Message qui parle de skills alors qu'aucun n'existe : ce que c'est, pour create_skill."""
    return ("Skills : My_AI garde des savoir-faire réutilisables (nom, description qui dit "
            "quand s'en servir, instructions en Markdown), au format SKILL.md de Claude et "
            "ChatGPT. L'utilisateur n'en a aucun pour l'instant ; create_skill en crée un "
            "quand il le demande.")


# ── Skills nommés dans un message ────────────────────────────────────────────


def _named_in(folded: str, skill: Skill, keyword: bool) -> bool:
    name = fold(skill.name)
    spaced = name.replace("-", " ")
    if not name.isascii():
        found = name in folded or spaced in folded
        return found and ("-" in name or keyword)

    def present(word: str) -> bool:
        return re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", folded) is not None

    if "-" in name and present(name):
        return True
    return keyword and (present(name) or ("-" in name and present(spaced)))


def named_skills(text: str, library: Optional[SkillLibrary],
                 enabled_only: bool = False) -> List[Skill]:
    """Skills que le message nomme : son nom à tirets tel quel (« redaction-mail »),
    ou son nom avec le mot « skill » (« le skill pdf », « skill redaction mail »)."""
    if library is None or not text:
        return []
    try:
        skills = library.list()
    except Exception:  # pylint: disable=broad-except
        return []
    folded = fold(text)
    keyword = mentions_skills(text)
    found = [skill for skill in skills
             if (skill.enabled or not enabled_only) and _named_in(folded, skill, keyword)]
    # Le plus long d'abord : « mail-pro » ne passe pas devant « redaction-mail-pro »
    found.sort(key=lambda skill: -len(skill.name))
    kept: List[Skill] = []
    for skill in found:
        if any(skill.name in other.name for other in kept):
            continue
        kept.append(skill)
    return kept[:MAX_NAMED]


def _clip(text: str, limit: int) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[… {len(text) - limit} caractères de plus : use_skill pour la suite]"


def named_block(skills: Sequence[Skill]) -> str:
    """Instructions des skills nommés dans le message, données avec lui."""
    blocks = []
    room = NAMED_TEXT_MAX
    for skill in skills:
        state = ("" if skill.enabled
                 else " (désactivé : il n'est pas appliqué sans qu'on le demande)")
        body = _clip(skill.instructions, max(1000, room))
        room -= len(body)
        blocks.append(
            f"Skill « {skill.name} »{state}, nommé dans le message — {skill.description}\n"
            f"S'il demande de l'appliquer, suis ces instructions ; s'il demande de le "
            f"modifier, update_skill : « append » pour ajouter, « old_text » (recopié de ce "
            f"texte) et « new_text » pour changer un passage.\n"
            f"<skill name=\"{skill.name}\">\n{body}\n</skill>")
    return "\n\n".join(blocks)


# ── Commande « /nom » ────────────────────────────────────────────────────────

_COMMAND_RE = re.compile(r"^/(\S+)\s*(.*)$", re.DOTALL)


def command_skill(text: str, library: Optional[SkillLibrary]) -> Optional[Tuple[Skill, str]]:
    """« /nom texte » : le skill activé de ce nom et le texte, ou None."""
    if library is None or not text:
        return None
    match = _COMMAND_RE.match(text.lstrip())
    if not match:
        return None
    skill = library.get(match.group(1))
    if skill is None or not skill.enabled:
        return None
    return skill, match.group(2).strip()


def expand_command(text: str, library: Optional[SkillLibrary]) -> Optional[str]:
    """
    Message « /nom texte » → « Avec le skill nom : texte » ; None sinon.

    Le skill y est nommé : ses instructions viennent avec le message comme pour tout
    skill nommé (named_block, dans le contexte du tour du chat, après le message dans
    la conversation Code). Collées dans le message (« Suis les instructions du skill…
    <skill>…</skill> Demande : … », ou la demande puis les instructions), le vrai
    modèle écrivait le mail demandé dans un fichier ou un document (8 fois sur 8, puis
    2 sur 3) ; nommé, il lit le skill puis répond (12 sur 12).
    """
    found = command_skill(text, library)
    if found is None:
        return None
    skill, request = found
    if not request:
        return f"Applique le skill {skill.name} à la conversation en cours."
    return f"Avec le skill {skill.name} : {request}"


def applies_skill(text: str, library: Optional[SkillLibrary]) -> bool:
    """
    Le message applique-t-il un skill qu'il nomme (une commande « /nom » déroulée en
    est un) ? Ses instructions disent alors quoi faire : le plan interne de la boucle
    d'outils (ChatOrchestrator, plan) n'a pas lieu d'être. Pour « /redaction-mail-pro
    Écris à Paul… », il écrivait « Créer le fichier email_paul.txt… » (24 fois sur 24),
    et le modèle le suivait.
    """
    return bool(text) and bool(named_skills(text, library))


# Verbes d'une demande qui change des skills (asks_skill_change), texte replié
_CHANGE_RE = re.compile(
    r"(?<![\w-])(?:cree[rz]?|ajout(?:e|er|ez)|modifi(?:e|er|ez)|mets?\s+a\s+jour|"
    r"mettre\s+a\s+jour|chang(?:e|er|ez)|remplac(?:e|er|ez)|retir(?:e|er|ez)|"
    r"enlev(?:e|er|ez)|supprim(?:e|er|ez)|effac(?:e|er|ez)|renomm(?:e|er|ez)|"
    r"corrig(?:e|er|ez)|retiens\s+dans|note\s+dans|create|add|update|modify|change|"
    r"replace|remove|delete|rename|edit)(?![\w-])")
# Une question sur la façon de faire (« Comment modifier un skill ? ») n'en est pas une
_HOW_RE = re.compile(r"^\W*(?:comment|pourquoi|how|why)(?![\w-])")


def asks_skill_change(text: str) -> bool:
    """
    Le message demande-t-il de créer, modifier ou supprimer un skill (« Dans le skill
    revue-code, ajoute une règle… ») ? La boucle d'outils relance alors le modèle une
    fois s'il conclut sans rien avoir enregistré (ChatOrchestrator, skill_change) :
    après use_skill, il répondait parfois « l'ajout a bien été enregistré » sans
    appeler update_skill.
    """
    if not mentions_skills(text):
        return False
    folded = fold(text)
    return _HOW_RE.search(folded) is None and _CHANGE_RE.search(folded) is not None


def commands(library: Optional[SkillLibrary], prefix: str = "") -> List[Dict[str, str]]:
    """Skills activés pour l'autocomplétion « / » (fenêtre, téléphone)."""
    if library is None:
        return []
    wanted = _loose_key(prefix.lstrip("/"))
    found = []
    try:
        skills = library.enabled()
    except Exception:  # pylint: disable=broad-except
        return []
    for skill in skills:
        if wanted and not _loose_key(skill.name).startswith(wanted):
            continue
        # Pas de titre : la commande est déjà le nom du skill
        found.append({"command": skill.name, "title": "",
                      "description": skill.description})
    return found


# ── Exécution ────────────────────────────────────────────────────────────────


@dataclass
class SkillCall:
    """Résultat d'un appel : texte pour le modèle, échec ou non, skill concerné."""

    text: str
    is_error: bool = False
    # created, updated, deleted, used ; None quand rien n'a été fait
    action: Optional[str] = None
    skill: Optional[Dict[str, Any]] = None


def _arg(arguments: Dict[str, Any], *names: str) -> str:
    for name in names:
        value = arguments.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if value not in (None, "") and not isinstance(value, (dict, list)):
            return str(value).strip()
    return ""


def _use(library: SkillLibrary, arguments: Dict[str, Any]) -> SkillCall:
    skill = library.require(_arg(arguments, "name", "skill"))
    wanted = _arg(arguments, "file", "path")
    if wanted:
        text = library.read_file(skill.name, wanted)
        return SkillCall(f"Fichier « {wanted} » du skill « {skill.name} » :\n\n"
                         f"{_clip(text, MODEL_TEXT_MAX)}", action="used",
                         skill=skill.summary())
    if not skill.enabled:
        note = ("Ce skill est désactivé (panneau Skills) : applique-le seulement si "
                "l'utilisateur le demande.\n\n")
    else:
        note = ""
    files = skill.files()
    listed = ""
    if files:
        lines = "\n".join(f"- {path} ({max(1, size // 1024)} Ko)" for path, size in files[:40])
        listed = (f"\n\nFichiers du skill (lis ceux que les instructions citent, avec "
                  f"use_skill et « file ») :\n{lines}")
    return SkillCall(f"{note}Skill « {skill.name} » — {skill.description}\n\n"
                     f"{_clip(skill.instructions, MODEL_TEXT_MAX)}{listed}",
                     action="used", skill=skill.summary())


def _create(library: SkillLibrary, arguments: Dict[str, Any], origin: str) -> SkillCall:
    name = _arg(arguments, "name", "skill")
    description = _arg(arguments, "description")
    instructions = _arg(arguments, "instructions", "content", "body")
    skill = library.create(name, description, instructions, origin=origin)
    renamed = "" if skill.name == name else f" (nom normalisé : « {skill.name} »)"
    return SkillCall(f"Skill « {skill.name} » créé{renamed}.", action="created",
                     skill=skill.summary())


# Texte complet (« instructions ») qui perd plus de cette part des lignes du skill, et
# au moins LOST_LINES_MIN lignes : refusé sans « rewrite ». À « ajoute une règle » dans
# un skill de 33 lignes, le vrai modèle n'en renvoyait que 13 à 18 (2 fois sur 2), et
# le reste du skill disparaissait, réponse « règle ajoutée » à l'appui
LOST_SHARE_MAX = 0.3
LOST_LINES_MIN = 3


def _lines(text: str) -> List[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def _lost_lines(before: str, after: str) -> List[str]:
    """Lignes de before (non vides, sans espaces de bord) qui ne sont plus dans after."""
    kept = set(_lines(after))
    return [line for line in _lines(before) if line not in kept]


def _yes(value: Any) -> bool:
    return value is True or str(value).strip().lower() in ("true", "1", "oui", "yes")


def _edited(name: str, text: str, arguments: Dict[str, Any]) -> Tuple[Optional[str], str]:
    """Instructions après « old_text »/« new_text » puis « append » : (texte, "") ; (None,
    erreur pour le modèle) si le passage n'y est pas une seule fois."""
    old_text = _arg(arguments, "old_text", "replace", "old")
    if old_text:
        new_text = arguments.get("new_text", arguments.get("with"))
        if new_text is None or isinstance(new_text, (dict, list)):
            return None, "Donne « new_text » : ce qui remplace « old_text »."
        count = text.count(old_text)
        if count != 1:
            where = ("ne se trouve pas dans ses instructions : recopie le passage exactement "
                     "(use_skill pour les relire)" if count == 0 else
                     f"apparaît {count} fois dans ses instructions : donne un passage plus "
                     "long, qui n'y est qu'une fois")
            return None, f"« old_text » {where} (skill « {name} »)."
        text = text.replace(old_text, str(new_text).strip(), 1)
    added = _arg(arguments, "append", "add")
    if added:
        # Sans les lignes déjà dans les instructions : le vrai modèle y redonnait
        # parfois tout le texte, puis la règle ajoutée, et le skill se retrouvait en
        # double
        present = set(_lines(text))
        fresh = "\n".join(line for line in added.splitlines()
                          if not line.strip() or line.strip() not in present).strip("\n")
        if not fresh.strip():
            return None, (f"Ce texte est déjà dans les instructions du skill « {name} » : "
                          "rien n'est ajouté.")
        text = f"{text.rstrip()}\n{fresh}"
    return text, ""


def _update(library: SkillLibrary, arguments: Dict[str, Any]) -> SkillCall:
    current = library.require(_arg(arguments, "name", "skill"))
    new_name = _arg(arguments, "new_name", "rename")
    description = _arg(arguments, "description") or None
    instructions = _arg(arguments, "instructions", "content", "body") or None
    targeted = bool(_arg(arguments, "append", "add") or _arg(arguments, "old_text", "replace",
                                                               "old"))
    if targeted and instructions is not None:
        return SkillCall("Donne soit « append » ou « old_text »/« new_text » (une partie), soit "
                         "« instructions » (tout le texte), pas les deux.", is_error=True)
    changes = []
    if targeted:
        instructions, error = _edited(current.name, current.instructions, arguments)
        if error:
            return SkillCall(error, is_error=True)
        changes.append("instructions : " + ", ".join(
            label for label, keys in (("passage remplacé", ("old_text", "replace", "old")),
                                      ("ajout à la fin", ("append", "add")))
            if _arg(arguments, *keys)))
    elif instructions is not None:
        lost = _lost_lines(current.instructions, instructions)
        total = len(_lines(current.instructions))
        if (not _yes(arguments.get("rewrite")) and len(lost) >= LOST_LINES_MIN
                and len(lost) > LOST_SHARE_MAX * total):
            return SkillCall(
                f"[Modification refusée] Ces instructions perdent {len(lost)} des {total} "
                f"lignes du skill « {current.name} » (par exemple « {lost[0][:80]} ») : rien "
                "n'est modifié. Pour ajouter une règle ou une étape, rappelle update_skill "
                "avec « append » (seulement le texte ajouté) ; pour changer un passage, avec "
                "« old_text » (recopié exactement) et « new_text ». S'il a demandé de réécrire "
                "tout le skill, redonne « instructions » en entier avec « rewrite » à true.",
                is_error=True)
        changes.append("instructions")
    if not new_name and description is None and instructions is None:
        return SkillCall("Rien à modifier : donne append, old_text et new_text, new_name, "
                         "description ou instructions.", is_error=True)
    skill = library.update(current.name, name=new_name or None, description=description,
                           instructions=instructions)
    changed = [label for label, value in (("nom", new_name), ("description", description))
               if value] + changes
    return SkillCall(f"Skill « {skill.name} » modifié ({', '.join(changed)}).",
                     action="updated", skill=skill.summary())


def _delete(library: SkillLibrary, arguments: Dict[str, Any],
            confirm: Optional[Callable[[Skill], bool]]) -> SkillCall:
    skill = library.require(_arg(arguments, "name", "skill"))
    if confirm is None or not confirm(skill):
        return SkillCall(REFUSED.format(name=skill.name), is_error=True)
    deleted = library.delete(skill.name)
    return SkillCall(f"Skill « {deleted.name} » supprimé.", action="deleted",
                     skill=deleted.summary())


def call_skill_tool(library: Optional[SkillLibrary], name: str, arguments: Any,
                    origin: str = "chat",
                    confirm_delete: Optional[Callable[[Skill], bool]] = None) -> SkillCall:
    """Exécute un outil skills ; une erreur devient un résultat lisible par le modèle.

    confirm_delete(skill) : demande l'accord de l'utilisateur, vrai s'il accepte
    (sans elle, aucune suppression).
    """
    if library is None:
        return SkillCall("Les skills ne sont pas disponibles.", is_error=True)
    data = arguments if isinstance(arguments, dict) else {}
    try:
        if name == "use_skill":
            return _use(library, data)
        if name == "create_skill":
            return _create(library, data, origin)
        if name == "update_skill":
            return _update(library, data)
        if name == "delete_skill":
            return _delete(library, data, confirm_delete)
    except SkillError as exc:
        return SkillCall(f"Erreur : {exc.for_model()}", is_error=True)
    except OSError as exc:
        logger.warning("Outil %s en échec : %s", name, exc)
        return SkillCall(f"Erreur : fichier du skill inaccessible ({exc}).", is_error=True)
    return SkillCall(f"Outil inconnu : {name}", is_error=True)


def run_for_chat(library: Optional[SkillLibrary], tool_name: str, arguments: Dict[str, Any],
                 on_tool_call: Optional[Callable[[str, Dict[str, Any]], None]] = None,
                 on_tool_result: Optional[Callable[[str, Dict[str, Any], str], None]] = None,
                 on_tool_confirm: Optional[Callable[[Dict[str, Any], Dict[str, Any]], str]] = None,
                 on_skill: Optional[Callable[[str, Dict[str, Any]], None]] = None) -> str:
    """
    Outil skills de la boucle du chat (AIEngine.process_query_stream) : la ligne de
    l'outil, l'accord de l'utilisateur avant une suppression (fenêtre, et téléphone
    pour un message du téléphone : ChatService._confirm_tool, demande
    « delete_skill »), puis on_skill(action, skill) pour un skill créé, modifié ou
    supprimé (la fenêtre en montre la carte sous la réponse). Renvoie le texte
    rendu au modèle.
    """
    if on_tool_call:
        on_tool_call(tool_name, arguments)

    def confirm(skill: Skill) -> bool:
        if on_tool_confirm is None:
            return False
        info = {"kind": "delete_skill", "server": "My_AI", "tool": "delete_skill",
                "title": skill.name, "description": skill.description, "destructive": True}
        try:
            return on_tool_confirm(info, {"name": skill.name}) in ("once", "always")
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Accord pour supprimer un skill impossible : %s", exc)
            return False

    result = call_skill_tool(library, tool_name, arguments, origin="chat", confirm_delete=confirm)
    if on_tool_result:
        try:
            on_tool_result(tool_name, arguments, result.text)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Callback résultat d'outil échoué : %s", exc)
    if on_skill and result.action in ("created", "updated", "deleted") and result.skill:
        try:
            on_skill(result.action, result.skill)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Callback skill échoué : %s", exc)
    return result.text


def tool_target(name: str, arguments: Any) -> str:
    """Ce qu'une ligne d'outil affiche à côté de son libellé : le nom du skill."""
    data = arguments if isinstance(arguments, dict) else {}
    target = _arg(data, "name", "skill")
    if name == "create_skill":
        target = slugify(target) or target
    return target[:NAME_MAX + 10]


__all__ = [
    "CHAT_TOOLS", "CODE_TOOLS", "DESCRIPTION_MAX", "REFUSED", "SAVING_TOOLS",
    "SKILL_TOOL_NAMES",
    "SkillCall", "call_skill_tool", "command_skill", "commands", "expand_command",
    "listing", "mentions_skills", "named_block", "named_skills", "prompt_block",
    "run_for_chat", "tool_target", "topic_block", "wants_skill_tools",
]
