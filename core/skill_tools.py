"""
Outils skills du modèle, dans le chat et dans la conversation Code

Cinq outils, exécutés sur le PC (core/skills.py, core/skill_scripts.py) :

- use_skill(name, file?, query?, part?) : lit les instructions d'un skill, ou un de
  ses fichiers (documents compris), en entier, par parties, ou seulement les lignes
  qui contiennent un texte ;
- create_skill(name, description, instructions, files?) : les fichiers joints au
  message vont dans le skill ;
- update_skill(name, new_name?, description?, …, files?, remove_files?) : les champs
  donnés, des fichiers joints ajoutés, d'autres retirés, après l'accord de
  l'utilisateur, qui voit d'abord ce qui change (change_preview : les lignes
  retirées et ajoutées) ; le skill tel qu'il était est gardé, le panneau le remet
  (SkillLibrary.keep_previous) ;
- delete_skill(name) : après l'accord de l'utilisateur (fenêtre, téléphone, carte
  de la conversation Code) ;
- run_skill_script(name, script, args?, files?) : lance un script du skill, après
  l'accord de l'utilisateur à chaque fois, dans le dossier de travail du skill
  (core/skill_scripts.py). L'accord montre les fichiers du skill comparés à ceux que
  l'utilisateur a validés (script_review_view : leur empreinte, le code des scripts
  nouveaux, les lignes changées des autres) ; seuls ceux qu'il a acceptés tournent.
  Offert seulement quand un skill activé a un script.

Les fichiers d'un skill (files_block) : listés au modèle avec les instructions,
ceux qu'elles citent joints en entier s'ils sont courts ; les autres se lisent
avec use_skill. Le vrai modèle les cherchait sinon sur le disque avec
read_local_file et list_directory, à des chemins inventés (0 réponse juste sur 3
quand le message ne nommait pas le skill).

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

Tout ce qui est dit au modèle est en anglais, comme ses autres consignes.
"""

from __future__ import annotations

import difflib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from core import skill_scripts
from core.skill_scripts import missing_interpreter, runnable_files
from core.skills import (DESCRIPTION_MAX, MODEL_TEXT_MAX, NAME_MAX, Skill, SkillError,
                         SkillLibrary, _loose_key, _safe_relative, file_kind, slugify)
from utils.logger import setup_logger
from utils.text_fold import fold

logger = setup_logger("skill_tools")

SKILL_TOOL_NAMES = ("use_skill", "create_skill", "update_skill", "delete_skill",
                    "run_skill_script")
# Lance un script d'un skill : offert seulement quand un skill activé en a un
SCRIPT_TOOL = "run_skill_script"
# Accord avant un script : (skill, script, arguments, revue de ses fichiers montrée
# avec, script_review_view) → l'utilisateur accepte ?
ScriptConfirm = Callable[[Skill, str, List[str], Dict[str, Any]], bool]
# Outils qui changent un skill : la réponse montre sa carte dans la fenêtre
SAVING_TOOLS = ("create_skill", "update_skill")

# Suppression refusée, ou personne pour répondre : formulation des refus des outils
# MCP (my_ai dit alors qu'il ne l'a pas fait parce que l'utilisateur l'a refusé) ;
# « [Call refused » marque l'appel comme échoué, dans la boucle et dans la fenêtre
REFUSED = ("[Call refused by the user] The user answered no to the approval request "
           "to delete the skill « {name} »: it is not deleted. Tell them that "
           "you did not do it because they refused it.")
# Après un refus, le vrai modèle a une fois voulu écrire sur le Bureau un fichier
# « résultat » qui expliquait le refus : il répond, sans autre outil
REFUSED_SCRIPT = ("[Call refused by the user] The user answered no to the approval request "
                  "to run the script « {script} » of the skill « {name} »: it was not "
                  "run. Answer them now, without calling any other tool: tell them that "
                  "you did not do it because they refused it, and do not invent any result.")
# Modification refusée : le skill reste tel quel ; sans autre outil, pour que le modèle ne
# redemande pas aussitôt une autre modification
REFUSED_UPDATE = ("[Call refused by the user] The user answered no to the approval request "
                  "to modify the skill « {name} »: it is not modified. Answer them now, "
                  "without calling any other tool: tell them that you did not modify it "
                  "because they refused it, and ask them what to change instead.")

# Skills listés au modèle, au plus (les autres se trouvent par leur nom)
MAX_LISTED = 30
# Description d'un skill dans la liste : coupée au-delà
LISTED_DESCRIPTION = 300
# Skills nommés dans un message dont les instructions sont données d'office, et leur taille
MAX_NAMED = 2
NAMED_TEXT_MAX = 12_000
# Fichiers d'un skill listés au modèle, au plus ; textes joints en entier (chacun, et
# en tout, par skill lu ou par message qui nomme des skills)
FILES_LISTED_MAX = 60
FILE_INLINE_MAX = 8_000
FILES_INLINE_MAX = 12_000
# Recherche dans un fichier (use_skill et query) : lignes autour d'une ligne trouvée
# (sauf dans un tableau CSV), et lignes trouvées montrées au plus
SEARCH_CONTEXT = 2
SEARCH_HITS_MAX = 80
# Tableaux : leur première ligne (en-tête) accompagne les lignes trouvées
_TABULAR = (".csv", ".tsv")
# Fichiers produits par un script dont le chat montre la carte, au plus
PRODUCED_CARDS_MAX = 8

# Mots qui désignent un skill, dans les douze langues de My_AI (texte replié :
# minuscules, sans accents)
_KEYWORDS = re.compile(
    r"\bskills?\b|\bcompetences?\b|\bhabilidad(?:es)?\b|\bhabilidades?\b|\bcompetencias?\b"
    r"|\bfahigkeit(?:en)?\b|\babilita\b|\bcompetenz[ae]\b|\bvaardighe(?:id|den)\b"
    r"|скилл|навык|技能|" + re.escape(fold("スキル")) + "|" + re.escape(fold("스킬"))
    + "|" + re.escape(fold("مهار")),
)

# ── Définitions des outils ───────────────────────────────────────────────────

_USE = ("Reads the instructions of one of the user's skills (know-how they "
        "saved in My_AI). Call it BEFORE answering when their request "
        "matches the description of a skill in the list of skills, then follow "
        "its instructions. « file »: a file of the skill, by its path relative to the "
        "skill (the one its instructions cite); with « query », only the "
        "lines that contain this text.")
_CREATE = ("Creates a skill when the user asks for it: reusable know-how. "
           "name: short, lowercase letters and hyphens (e.g. « redaction-mail-pro »); "
           "description: what the skill does AND when to use it, in one or two "
           "sentences; instructions: the complete guidelines in Markdown (steps, "
           "rules, examples), written for you. The files attached to the message go "
           "into the skill: cite them by their name in the instructions.")
_UPDATE = ("Modifies an existing skill when the user asks for it. To add a "
           "rule or a step, give only « append »: the text added at the end of "
           "its instructions. To change a passage, « old_text » (copied exactly from "
           "its instructions: read it with use_skill if it is not in the context) and "
           "« new_text ». « instructions » replaces the whole text: only to "
           "rewrite it entirely. « files »: files attached to the message to add to the "
           "skill; « remove_files »: files of the skill to remove.")
_DELETE = ("Deletes a skill when the user explicitly asks for it. "
           "The user confirms the deletion.")
_RUN = ("Runs a script of a skill (« python scripts/controler.py fiche.json » in its "
        "instructions: script « scripts/controler.py », args [« fiche.json »]), when its "
        "instructions ask for it. The user approves each run. The script runs "
        "in the skill's working folder, with the files attached to the message; « files »: "
        "text files to write there beforehand (name → content). Use what it returns, without "
        "inventing anything.")

_FILES_LIST = {"type": "array", "items": {"type": "string"}}

# « name » de use_skill reste un texte libre. Essayé, pas gardé (2026-12-10) : les noms des
# skills activés en enum ; demandes qui devaient lire un skill 15 sur 24 contre 14, voisines
# 16 sur 16 des deux côtés, et les outils (en tête du prompt qu'Ollama garde en cache)
# changeraient à chaque skill ajouté, renommé ou désactivé. Le vrai modèle ne choisissait
# jamais le mauvais skill (111 appels) : il oubliait d'en lire un.
CHAT_TOOLS: List[Dict[str, Any]] = [
    {"type": "function", "function": {
        "name": "use_skill", "description": _USE,
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Name of the skill"},
            "file": {"type": "string",
                     "description": "Optional: path of a file of the skill, relative "
                                    "to the skill"},
            "query": {"type": "string",
                      "description": "Optional: text to search for (a reference, a "
                                     "code), in « file », otherwise in the whole skill"},
            "part": {"type": "integer",
                     "description": "Optional: part of a long text to read (2, 3…)"},
        }, "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "create_skill", "description": _CREATE,
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Short name of the skill"},
            "description": {"type": "string",
                            "description": "What it does, then when to use it: "
                                           "« À utiliser quand l'utilisateur demande… »"},
            "instructions": {"type": "string",
                             "description": "Complete guidelines, in Markdown"},
            "files": {**_FILES_LIST,
                      "description": "Optional: names of the attached files to put in "
                                     "the skill (by default, all those of the message)"},
        }, "required": ["name", "description", "instructions"]}}},
    {"type": "function", "function": {
        "name": "update_skill", "description": _UPDATE,
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Current name of the skill"},
            "new_name": {"type": "string", "description": "Optional: new name"},
            "description": {"type": "string",
                            "description": "Optional: new description"},
            "append": {"type": "string",
                       "description": "Optional: text added at the end of the instructions "
                                      "(a rule, a step)"},
            "old_text": {"type": "string",
                         "description": "Optional: passage of the instructions to replace, "
                                        "copied exactly"},
            "new_text": {"type": "string", "description": "With old_text: what replaces it"},
            "instructions": {"type": "string",
                             "description": "Optional: new complete instructions, "
                                            "which replace the whole text"},
            "files": {**_FILES_LIST,
                      "description": "Optional: names of the attached files to add to the "
                                     "skill"},
            "remove_files": {**_FILES_LIST,
                             "description": "Optional: files of the skill to remove"},
        }, "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "delete_skill", "description": _DELETE,
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Name of the skill to delete"},
        }, "required": ["name"]}}},
    {"type": "function", "function": {
        "name": SCRIPT_TOOL, "description": _RUN,
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Name of the skill"},
            "script": {"type": "string",
                       "description": "Path of the script, relative to the skill (scripts/…)"},
            "args": {**_FILES_LIST, "description": "Optional: arguments of the script"},
            "files": {"type": "object", "additionalProperties": {"type": "string"},
                      "description": "Optional: text files to write before the "
                                     "run, name → content"},
        }, "required": ["name", "script"]}}},
]

# Conversation Code : même outils, au format de core/agentic_executor.py
CODE_TOOLS: List[Dict[str, Any]] = [
    {"name": "use_skill", "description": _USE,
     "input_schema": {"name": "string (name of the skill)",
                      "file": "optional string (file of the skill, path relative to the skill)",
                      "query": "optional string (text to search for in file, otherwise in "
                               "the whole skill)",
                      "part": "optional integer (part of a long text: 2, 3…)"}},
    {"name": "create_skill", "description": _CREATE,
     "input_schema": {"name": "string (short name)",
                      "description": "string (what it does, then « À utiliser quand "
                                     "l'utilisateur demande… »)",
                      "instructions": "string (complete guidelines in Markdown)",
                      "files": "optional list (attached files to put in the skill; "
                               "by default all those of the message)"}},
    {"name": "update_skill", "description": _UPDATE,
     "input_schema": {"name": "string (current name)",
                      "new_name": "optional string",
                      "description": "optional string",
                      "append": "optional string (added at the end of the instructions)",
                      "old_text": "optional string (passage to replace, copied exactly)",
                      "new_text": "optional string (what replaces old_text)",
                      "instructions": "optional string (complete text, replaces everything)",
                      "files": "optional list (attached files to add to the skill)",
                      "remove_files": "optional list (files of the skill to remove)"}},
    {"name": "delete_skill", "description": _DELETE,
     "input_schema": {"name": "string (name of the skill)"}},
    {"name": SCRIPT_TOOL, "description": _RUN,
     "input_schema": {"name": "string (name of the skill)",
                      "script": "string (path of the script, relative to the skill)",
                      "args": "optional list (arguments of the script)",
                      "files": "optional object (name → content of the text files to write "
                               "before the run)"}},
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


def wants_script_tool(library: Optional[SkillLibrary]) -> bool:
    """run_skill_script offert : un skill activé a un script que My_AI sait lancer.
    Sinon, les outils skills restent les quatre d'avant, à l'octet près (cache
    d'Ollama, choix des outils)."""
    if library is None:
        return False
    try:
        return any(runnable_files(skill) for skill in library.enabled())
    except Exception as exc:  # pylint: disable=broad-except
        logger.warning("Skills illisibles : %s", exc)
        return False


def without_script_tool(tools: Sequence[Dict[str, Any]], library: Optional[SkillLibrary]
                        ) -> List[Dict[str, Any]]:
    """Outils sans run_skill_script quand aucun skill activé n'a de script (schémas
    Ollama du chat comme format <tool_use> de la conversation Code)."""
    if wants_script_tool(library):
        return list(tools)
    return [tool for tool in tools
            if (tool.get("function") or {}).get("name", tool.get("name")) != SCRIPT_TOOL]


def tool_state(library: Optional[SkillLibrary]) -> Tuple[bool, bool]:
    """Ce qui décide des outils skills offerts sans message particulier : des skills
    existent, un skill activé a un script. Quand cela change, le prompt du chat se
    relit d'avance (interfaces/desktop/lifecycle.py)."""
    if library is None:
        return False, False
    try:
        return bool(library.list()), wants_script_tool(library)
    except Exception:  # pylint: disable=broad-except
        return False, False


def listing(skills: Sequence[Skill]) -> str:
    """« - `nom` : description », un skill activé par ligne.

    Sans ses fichiers : cités ici (« (fichiers : catalogue.csv) »), le vrai modèle les
    cherchait sur le disque au lieu de lire le skill (A/B, « Rédige la fiche produit de
    la référence REF-081 » : skill lu d'abord 0 fois sur 3, contre 2 sur 3 sans eux).
    """
    lines = []
    for skill in list(skills)[:MAX_LISTED]:
        description = skill.description
        if len(description) > LISTED_DESCRIPTION:
            description = description[:LISTED_DESCRIPTION - 1].rstrip() + "…"
        lines.append(f"- `{skill.name}`: {description}")
    if len(skills) > MAX_LISTED:
        lines.append(f"- … and {len(skills) - MAX_LISTED} more (use_skill by their name)")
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
    # 8 sur 9, contre 14 sur 18). Essayé, pas gardé (2026-12-10) : « call use_skill FIRST,
    # before any other tool and even if you could do the task without it… A question about
    # the same topic is not such a task » ; demandes qui devaient lire un skill, 30 sur 48
    # contre 27 avec celle-ci (16/24 puis 14/24 : du bruit), demandes voisines 24 sur 24
    # des deux côtés. Mesures : docs/SKILLS.md
    intro = ("Your skills: know-how that the user saved in My_AI. "
             "When a request matches the description of one of them, read its "
             "instructions with use_skill before answering, then follow them. "
             "create_skill, update_skill and delete_skill manage them when they ask for it.")
    if not enabled:
        return f"{intro}\nNo skill enabled for now."
    return f"{intro}\n{listing(enabled)}"


def topic_block() -> str:
    """Message qui parle de skills alors qu'aucun n'existe : ce que c'est, pour create_skill."""
    return ("Skills: My_AI keeps reusable know-how (name, description that says "
            "when to use it, instructions in Markdown), in the open SKILL.md format. "
            "The user has none for now; create_skill creates one "
            "when they ask for it.")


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
    return f"{text[:limit]}\n[… {len(text) - limit} more characters: use_skill for the rest]"


# ── Fichiers d'un skill ──────────────────────────────────────────────────────


def _size_text(size: int) -> str:
    """« 3 KB », « 2.3 MB »."""
    if size < 1024 * 1024:
        return f"{max(1, round(size / 1024))} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _cited_at(instructions: str, relative: str) -> int:
    """Où les instructions citent ce fichier (son chemin, ou son nom seul) ; -1 si
    elles ne le citent pas."""
    lowered = instructions.lower()
    for wanted in (relative.lower(), relative.rsplit("/", 1)[-1].lower()):
        # « a.md » n'est pas cité par « data.md », ni « regles.md » par « regles.mdx »
        match = re.search(rf"(?<![\w.-]){re.escape(wanted)}(?![\w-])", lowered)
        if match:
            return match.start()
    return -1


def files_block(skill: Skill, budget: int = FILES_INLINE_MAX) -> str:
    """
    Fichiers du skill pour le modèle : la liste, chacun avec sa taille et ce qu'il
    peut en faire, puis le texte de ceux qui tiennent dans le budget, en entier
    (ceux que les instructions citent d'abord, dans leur ordre). Les autres se
    lisent avec use_skill ; un gros fichier, par ses lignes utiles (query). Vide
    pour un skill sans fichier.
    """
    return _files_block(skill, budget)[0]


def _files_block(skill: Skill, budget: int) -> Tuple[str, int]:
    """files_block, et la place prise par les textes joints."""
    try:
        files = skill.files()
    except OSError:
        return "", 0
    if not files:
        return "", 0
    instructions = skill.instructions or ""
    listed = files[:FILES_LISTED_MAX]
    cited = {path: _cited_at(instructions, path) for path, _size in listed}
    order = sorted(range(len(listed)),
                   key=lambda index: (cited[listed[index][0]] < 0, cited[listed[index][0]], index))
    inline: Dict[str, str] = {}
    room = max(0, budget)
    for index in order:
        relative, size = listed[index]
        if room <= 0 or file_kind(relative) == "script" or size > FILE_INLINE_MAX * 4:
            continue
        text = skill.read_text(relative, min(FILE_INLINE_MAX, room))
        if text is not None:
            inline[relative] = text
            room -= len(text)
    lines = []
    for relative, size in listed:
        kind = file_kind(relative)
        if relative in inline:
            note = "its text follows"
        elif skill_scripts.is_runnable(relative):
            needs = missing_interpreter(relative)
            note = (f"script: running it needs {needs}, which is not on this PC" if needs else
                    "script: run_skill_script runs it when the instructions ask for it "
                    "(the user approves each run)")
        elif kind == "script":
            note = "to read with use_skill and file"
        elif kind == "image":
            note = "image, it cannot be read as text"
        elif kind == "document":
            note = "document: its text with use_skill and file"
        elif kind == "other" and not skill.is_text(relative):
            note = "binary file, it cannot be read as text"
        elif size > MODEL_TEXT_MAX:
            note = "long: search for what you need with use_skill, file and query"
        else:
            note = "to read with use_skill and file"
        lines.append(f"- {relative} ({_size_text(size)}): {note}")
    if len(files) > FILES_LISTED_MAX:
        lines.append(f"- … and {len(files) - FILES_LISTED_MAX} more files")
    # Le vrai modèle relisait avec read_local_file un fichier déjà joint, puis
    # parcourait le disque avec list_directory à la recherche des autres (dans la
    # conversation Code : open_file, list_dir, glob, dans le projet) ; et il
    # « remplissait » un modèle du skill avec edit_document ou write_local_file (à un
    # chemin inventé) au lieu d'écrire la fiche demandée dans sa réponse (2 fois sur 3)
    head = (f"Files of the skill « {skill.name} » (paths relative to the skill, which is not "
            "in the project): those whose text follows are already here, no need to read "
            f"them again; the others are read only with use_skill (name « {skill.name} », file), "
            "not with the file tools (read_local_file, list_directory, read_file…). "
            "They serve the skill: do not modify them, and write in your reply what you "
            "get from them (a filled-in template, a sheet…), unless the user asks for a "
            "file.")
    texts = [f"<file path=\"{relative}\">\n{text.strip()}\n</file>"
             for relative, text in inline.items()]
    return "\n".join([head, *lines, *texts]), sum(len(text) for text in inline.values())


def _parts(text: str, limit: int = MODEL_TEXT_MAX) -> List[str]:
    """Texte découpé en parties d'au plus limit caractères, coupées en fin de ligne."""
    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + limit)
        if end < len(text):
            cut = text.rfind("\n", start + limit // 2, end)
            if cut > start:
                end = cut + 1
        chunks.append(text[start:end])
        start = end
    return chunks or [""]


def _part_text(text: str, part: Any) -> str:
    """Une partie d'un long texte (la première par défaut), et comment lire la suite."""
    chunks = _parts(text or "")
    try:
        index = int(part) if part not in (None, "") else 1
    except (TypeError, ValueError):
        index = 1
    index = min(max(index, 1), len(chunks))
    shown = chunks[index - 1]
    if len(chunks) == 1:
        return shown
    more = (f": the rest with use_skill and « part »: {index + 1}"
            if index < len(chunks) else " (the last one)")
    return f"{shown.rstrip()}\n[Part {index} of {len(chunks)}{more}]"


def _hits(lines: Sequence[str], query: str) -> List[int]:
    """Lignes qui contiennent le texte cherché (accents et casse ignorés) ; à défaut,
    tous ses mots ; à défaut, le plus de ses mots."""
    wanted = fold(query).strip()
    if not wanted:
        return []
    folded = [fold(line) for line in lines]
    hits = [index for index, line in enumerate(folded) if wanted in line]
    if hits:
        return hits
    terms = [term for term in re.split(r"[\s,;:]+", wanted) if len(term) > 1]
    if not terms:
        return []
    scores = [sum(term in line for term in terms) for line in folded]
    best = max(scores, default=0)
    return [index for index, score in enumerate(scores) if best and score == best]


def search_text(text: str, query: str, tabular: bool = False) -> Tuple[str, int]:
    """
    Lignes d'un texte qui contiennent query : (extrait, nombre de lignes trouvées).

    Un tableau (CSV) garde son en-tête, sans les lignes voisines ; un autre texte,
    chaque ligne trouvée avec ses voisines (SEARCH_CONTEXT), les passages séparés
    par « … ». Au plus SEARCH_HITS_MAX lignes trouvées et MODEL_TEXT_MAX caractères.
    """
    lines = (text or "").splitlines()
    hits = _hits(lines[1:] if tabular else lines, query)
    if tabular:
        hits = [index + 1 for index in hits]
    if not hits:
        return "", 0
    shown_hits = hits[:SEARCH_HITS_MAX]
    keep: List[int] = []
    if tabular:
        keep = [0, *shown_hits]
    else:
        for index in shown_hits:
            keep.extend(range(max(0, index - SEARCH_CONTEXT),
                              min(len(lines), index + SEARCH_CONTEXT + 1)))
        keep = sorted(set(keep))
    out: List[str] = []
    size = 0
    previous = None
    for index in keep:
        if previous is not None and index != previous + 1 and not tabular:
            out.append("…")
        line = lines[index]
        size += len(line) + 1
        if size > MODEL_TEXT_MAX:
            out.append("[… too many lines: narrow your search]")
            break
        out.append(line)
        previous = index
    if len(hits) > len(shown_hits) and size <= MODEL_TEXT_MAX:
        out.append(f"[… and {len(hits) - len(shown_hits)} more lines found: "
                   "narrow your search]")
    return "\n".join(out), len(hits)


def named_block(skills: Sequence[Skill]) -> str:
    """Instructions des skills nommés dans le message, données avec lui, et leurs
    fichiers (files_block : les courts que les instructions citent, en entier)."""
    blocks = []
    room = NAMED_TEXT_MAX
    files_room = FILES_INLINE_MAX
    for skill in skills:
        state = ("" if skill.enabled
                 else " (disabled: it is not applied unless asked for)")
        body = _clip(skill.instructions, max(1000, room))
        room -= len(body)
        files, used = _files_block(skill, files_room)
        files_room -= used
        blocks.append(
            f"Skill « {skill.name} »{state}, named in the message — {skill.description}\n"
            f"If they ask to apply it, follow these instructions; if they ask to "
            f"modify it, update_skill: « append » to add, « old_text » (copied from this "
            f"text) and « new_text » to change a passage.\n"
            f"<skill name=\"{skill.name}\">\n{body}\n</skill>"
            + (f"\n{files}" if files else ""))
    return "\n\n".join(blocks)


# ── Commande « /nom » ────────────────────────────────────────────────────────

_COMMAND_RE = re.compile(r"^/(\S+)\s*(.*)$", re.DOTALL)
# « /skill:nom » : toujours le skill, même quand un prompt de la bibliothèque s'appelle
# « /nom » (celui-ci passe devant pour « /nom »)
COMMAND_PREFIX = "skill:"


def command_skill(text: str, library: Optional[SkillLibrary]) -> Optional[Tuple[Skill, str]]:
    """« /nom texte » ou « /skill:nom texte » : le skill activé de ce nom et le texte,
    ou None."""
    if library is None or not text:
        return None
    match = _COMMAND_RE.match(text.lstrip())
    if not match:
        return None
    name = match.group(1)
    if name.lower().startswith(COMMAND_PREFIX):
        name = name[len(COMMAND_PREFIX):]
    skill = library.get(name)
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


def commands(library: Optional[SkillLibrary], prefix: str = "",
             taken: Iterable[str] = ()) -> List[Dict[str, str]]:
    """
    Skills activés pour l'autocomplétion « / » (fenêtre, téléphone, VS Code).

    command : ce que le menu insère ; name : le nom du skill (le téléphone et VS
    Code filtrent par lui aussi). taken : commandes de la bibliothèque de prompts.
    Un skill du même nom qu'une d'elles reste dans le menu, sous « skill:nom » :
    « /nom » lance le prompt, « /skill:nom » le skill (command_skill). Un préfixe
    « skill: » liste les skills sous cette forme.
    """
    if library is None:
        return []
    typed = prefix.lstrip("/")
    explicit = typed.lower().startswith(COMMAND_PREFIX)
    wanted = _loose_key(typed[len(COMMAND_PREFIX):] if explicit else typed)
    clashes = {_loose_key(command) for command in taken if command}
    found = []
    try:
        skills = library.enabled()
    except Exception:  # pylint: disable=broad-except
        return []
    for skill in skills:
        if wanted and not _loose_key(skill.name).startswith(wanted):
            continue
        command = skill.name
        if explicit or _loose_key(skill.name) in clashes:
            command = f"{COMMAND_PREFIX}{skill.name}"
        # Pas de titre : la commande est déjà le nom du skill
        found.append({"command": command, "name": skill.name, "title": "",
                      "description": skill.description})
    return found


# ── Exécution ────────────────────────────────────────────────────────────────


@dataclass
class SkillCall:
    """Résultat d'un appel : texte pour le modèle, échec ou non, skill concerné."""

    text: str
    is_error: bool = False
    # created, updated, deleted, used, ran ; None quand rien n'a été fait
    action: Optional[str] = None
    skill: Optional[Dict[str, Any]] = None
    # Fichiers créés ou modifiés par un script (chemins complets) : le chat en montre
    # les cartes sous la réponse
    files: List[str] = field(default_factory=list)

    def with_note(self, note: str) -> "SkillCall":
        """Le même résultat, une note devant son texte."""
        return SkillCall(f"{note}{self.text}", self.is_error, self.action, self.skill,
                         list(self.files))


def _arg(arguments: Dict[str, Any], *names: str) -> str:
    for name in names:
        value = arguments.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if value not in (None, "") and not isinstance(value, (dict, list)):
            return str(value).strip()
    return ""


def _search_result(text: str, query: str, where: str, tabular: bool) -> str:
    found, count = search_text(text, query, tabular)
    if found:
        return (f"{where}, lines that contain « {query} » ({count} found):\n\n"
                f"{found}")
    head = "\n".join((text or "").splitlines()[:5])
    return (f"{where}: no line contains « {query} ». Its first lines, to "
            f"see how it is written:\n\n{head}")


def _skill_matches(library: SkillLibrary, skill: Skill, query: str) -> str:
    """
    Lignes des instructions et des fichiers texte du skill qui contiennent query,
    rangées par fichier (MODEL_TEXT_MAX caractères en tout). Les documents (PDF,
    Word…) ne sont pas parcourus : leur texte s'extrait, parfois par OCR ; ils se
    cherchent un par un, avec file.
    """
    blocks: List[str] = []
    skipped: List[str] = []
    room = MODEL_TEXT_MAX
    sources: List[Tuple[str, str, bool]] = [("instructions", skill.instructions, False)]
    for relative, _size in skill.files():
        if file_kind(relative) == "document":
            skipped.append(relative)
            continue
        if not skill.is_text(relative):
            continue
        try:
            text = library.read_file(skill.name, relative)
        except (SkillError, OSError):
            continue
        sources.append((relative, text, PurePosixPath(relative).suffix.lower() in _TABULAR))
    for label, text, tabular in sources:
        found, count = search_text(text, query, tabular)
        if not count:
            continue
        if room <= 0:
            blocks.append(f"[… also in {label}: search there with use_skill, file and query]")
            continue
        block = f"{label} ({count} found):\n{found[:room]}"
        room -= len(block)
        blocks.append(block)
    head = f"Lines of the skill « {skill.name} » that contain « {query} »"
    if not blocks:
        text = f"{head}: none, neither in its instructions nor in its text files."
    else:
        text = f"{head}:\n\n" + "\n\n".join(blocks)
    if skipped:
        text += (f"\nDocuments not searched (use_skill with file and query): "
                 f"{', '.join(skipped)}.")
    return text


def _use(library: SkillLibrary, arguments: Dict[str, Any]) -> SkillCall:
    skill = library.require(_arg(arguments, "name", "skill"))
    wanted = _arg(arguments, "file", "path")
    query = _arg(arguments, "query", "search")
    part = arguments.get("part")
    if wanted:
        try:
            text = library.read_file(skill.name, wanted)
        except SkillError as exc:
            if exc.key != "skills.error.fileNotFound":
                raise
            # Fichier inventé avant d'avoir lu le skill (« REF-081.md » pour une fiche
            # produit) : ses instructions et ses fichiers, plutôt qu'une erreur. Le vrai
            # modèle ne relisait pas le skill après l'erreur, et suivait sans ses règles
            missing = (f"The skill « {skill.name} » has no file « {wanted} ». Here are "
                       "its instructions and its files: follow them.\n\n")
            again = {"name": skill.name, **({"query": query} if query else {})}
            return _use(library, again).with_note(missing)
        found = skill.find_file(wanted) or wanted
        where = f"File « {found} » of the skill « {skill.name} »"
        if query:
            tabular = PurePosixPath(found).suffix.lower() in _TABULAR
            return SkillCall(_search_result(text, query, where, tabular), action="used",
                             skill=skill.summary())
        return SkillCall(f"{where}:\n\n{_part_text(text, part)}", action="used",
                         skill=skill.summary())
    if query:
        # Une recherche sans fichier, souvent avant d'avoir lu le skill (« REF-081 ») :
        # ses instructions et ses fichiers, puis les lignes trouvées partout. Le vrai
        # modèle, qui ne recevait que les lignes des instructions (aucune), cherchait
        # ensuite le catalogue sur le disque et ne le trouvait pas
        full = _use(library, {"name": skill.name})
        return SkillCall(f"{full.text}\n\n{_skill_matches(library, skill, query)}",
                         action="used", skill=skill.summary())
    if not skill.enabled:
        note = ("This skill is disabled (Skills panel): apply it only if "
                "the user asks for it.\n\n")
    else:
        note = ""
    shown = _part_text(skill.instructions, part)
    files = ""
    if part in (None, "", 1, "1"):
        files, _used = _files_block(skill, min(FILES_INLINE_MAX,
                                               max(0, MODEL_TEXT_MAX - len(shown))))
    return SkillCall(f"{note}Skill « {skill.name} » — {skill.description}\n\n{shown}"
                     + (f"\n\n{files}" if files else ""),
                     action="used", skill=skill.summary())


# ── Fichiers joints (création, modification) ─────────────────────────────────


@dataclass
class Attachments:
    """
    Fichiers joints, pour create_skill et update_skill : ceux du message en cours
    (rangés d'office dans le skill qu'il crée ou modifie, sauf si le modèle dit
    lesquels), puis ceux des messages d'avant (seulement quand il les nomme).
    Chaque fichier : (chemin sur le PC, nom affiché).
    """

    message: List[Tuple[str, str]] = field(default_factory=list)
    conversation: List[Tuple[str, str]] = field(default_factory=list)

    @staticmethod
    def of(paths: Sequence[str]) -> List[Tuple[str, str]]:
        """Chemins → (chemin, nom du fichier)."""
        return [(path, os.path.basename(path)) for path in paths if path]


def _names(value: Any) -> List[str]:
    """Liste de noms de fichiers, telle que le modèle la donne (liste, ou texte
    séparé par des virgules)."""
    if value is None:
        return []
    if isinstance(value, str):
        items: List[Any] = re.split(r"[,;\n]+", value)
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        items = [value]
    names = []
    for item in items:
        if isinstance(item, dict):
            item = item.get("name") or item.get("path") or item.get("file") or ""
        text = str(item or "").strip().strip("«»\"'`").strip()
        if text:
            names.append(text)
    return names


def _attached(arguments: Dict[str, Any], attachments: Optional[Attachments],
              key: str = "files") -> Tuple[Dict[str, str], List[str]]:
    """
    Fichiers joints à ranger dans le skill : {chemin dans le skill: chemin sur le
    PC}, et les noms donnés par le modèle qui ne sont pas des fichiers joints.

    Sans « files », ceux du message en cours ; avec, ceux qu'il nomme (par leur
    nom, ou un chemin relatif qui dit où les ranger : « references/catalogue.csv »).
    Jamais d'autres fichiers du PC : un skill exporté les emporterait avec lui.
    """
    if attachments is None:
        return {}, []
    value = arguments.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        return {shown: path for path, shown in attachments.message
                if path and shown and os.path.isfile(path)}, []
    known = [(path, shown) for path, shown in [*attachments.message, *attachments.conversation]
             if path and shown and os.path.isfile(path)]
    chosen: Dict[str, str] = {}
    missing: List[str] = []
    for name in _names(value):
        normalized = name.replace("\\", "/")
        wanted = fold(normalized.rsplit("/", 1)[-1])
        match = next(((path, shown) for path, shown in known
                      if wanted in (fold(shown), fold(os.path.basename(path)))), None)
        if match is None:
            missing.append(name)
            continue
        path, shown = match
        # « references/catalogue.csv » : rangé là ; un chemin du PC, sous son nom
        relative = None if Path(name).is_absolute() else _safe_relative(normalized)
        target = relative if relative and "/" in relative else shown
        chosen[target] = path
    return chosen, missing


def _missing_note(missing: Sequence[str], attachments: Optional[Attachments]) -> str:
    if not missing:
        return ""
    known = [name for _path, name in [*(attachments.message if attachments else []),
                                      *(attachments.conversation if attachments else [])]]
    listed = ", ".join(dict.fromkeys(known)) or "none"
    return (f" Not among the attached files, so not added: {', '.join(missing)} "
            f"(attached files: {listed}).")


def _create(library: SkillLibrary, arguments: Dict[str, Any], origin: str,
            attachments: Optional[Attachments] = None) -> SkillCall:
    name = _arg(arguments, "name", "skill")
    description = _arg(arguments, "description")
    instructions = _arg(arguments, "instructions", "content", "body")
    files, missing = _attached(arguments, attachments)
    skill = library.create(name, description, instructions, origin=origin)
    renamed = "" if skill.name == name else f" (normalized name: « {skill.name} »)"
    added = ""
    if files:
        try:
            skill = library.add_files(skill.name, files)
            added = f" Files put in the skill: {', '.join(sorted(files))}."
        except SkillError as exc:
            added = f" Attached files not added: {exc.for_model()}"
    return SkillCall(f"Skill « {skill.name} » created{renamed}.{added}"
                     f"{_missing_note(missing, attachments)}", action="created",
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
            return None, "Give « new_text »: what replaces « old_text »."
        count = text.count(old_text)
        if count != 1:
            where = ("is not in its instructions: copy the passage exactly "
                     "(use_skill to read them again)" if count == 0 else
                     f"appears {count} times in its instructions: give a longer "
                     "passage, which is there only once")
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
            return None, (f"This text is already in the instructions of the skill « {name} »: "
                          "nothing is added.")
        text = f"{text.rstrip()}\n{fresh}"
    return text, ""


# Aperçu d'une modification, montré avant l'accord : lignes de contexte autour de chaque
# changement des instructions, lignes montrées au plus (les autres sont comptées), et
# caractères d'une ligne
PREVIEW_CONTEXT = 2
PREVIEW_LINES_MAX = 80
PREVIEW_LINE_CHARS = 400


def _preview_line(op: str, text: str, limit: int = PREVIEW_LINE_CHARS) -> Dict[str, str]:
    if len(text) > limit:
        text = text[:limit] + "…"
    return {"op": op, "text": text}


def _diff_lines(before: str, after: str,
                line_chars: int = PREVIEW_LINE_CHARS) -> Tuple[List[Dict[str, str]], int, int]:
    """Instructions (ou script) avant et après, ligne à ligne : les lignes changées (op
    « del » ou « add ») avec PREVIEW_CONTEXT lignes inchangées (« same ») autour, et
    « gap » là où des lignes inchangées sont sautées ; puis le nombre de lignes retirées
    et ajoutées. Une ligne plus longue que line_chars est coupée (« … »)."""
    old, new = before.splitlines(), after.splitlines()
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    lines: List[Dict[str, str]] = []
    removed = added = 0
    groups = list(matcher.get_grouped_opcodes(PREVIEW_CONTEXT)) if old != new else []
    for group in groups:
        if group[0][1] > 0 or group[0][3] > 0:
            lines.append({"op": "gap", "text": ""})
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                lines.extend(_preview_line("same", line, line_chars) for line in old[i1:i2])
                continue
            if tag in ("replace", "delete"):
                lines.extend(_preview_line("del", line, line_chars) for line in old[i1:i2])
                removed += i2 - i1
            if tag in ("replace", "insert"):
                lines.extend(_preview_line("add", line, line_chars) for line in new[j1:j2])
                added += j2 - j1
    if groups and (groups[-1][-1][2] < len(old) or groups[-1][-1][4] < len(new)):
        lines.append({"op": "gap", "text": ""})
    return lines, removed, added


def change_preview(skill: Skill, name: str, description: str, instructions: str,
                   added: Iterable[str], removed: Iterable[str]) -> Dict[str, Any]:
    """Ce que change une modification d'un skill, pour l'accord de l'utilisateur : le
    nom et la description avant/après s'ils changent, les lignes changées des
    instructions (_diff_lines), les fichiers ajoutés, remplacés et retirés."""
    lines, minus, plus = _diff_lines(skill.instructions, instructions)
    existing = {path.lower() for path, _size in skill.files()}
    added = sorted(set(added))
    return {
        "skill": skill.name,
        "name": {"before": skill.name, "after": name} if name != skill.name else None,
        "description": ({"before": skill.description, "after": description}
                        if description != skill.description else None),
        "lines": lines[:PREVIEW_LINES_MAX],
        "hidden": max(0, len(lines) - PREVIEW_LINES_MAX),
        "removed": minus,
        "added": plus,
        "files_added": [path for path in added if path.lower() not in existing],
        "files_replaced": [path for path in added if path.lower() in existing],
        "files_removed": sorted(set(removed)),
    }


# Revue des fichiers d'un skill avant un de ses scripts (script_review_view) : texte
# montré d'un script, lignes montrées des changements d'un script modifié (une ligne
# coupée au-delà de REVIEW_LINE_CHARS caractères), texte de toute la revue, au plus ;
# au-delà, le fichier s'ouvre dans le panneau Skills
REVIEW_CODE_MAX = 40_000
REVIEW_LINES_MAX = 400
REVIEW_LINE_CHARS = 2_000
REVIEW_TEXT_MAX = 160_000


def script_review_view(checked: skill_scripts.ScriptReview, script: Optional[str] = None,
                       code: bool = True) -> Dict[str, Any]:
    """
    Ce que montrent l'accord avant un script (fenêtre, téléphone, carte de la
    conversation Code) et le panneau Skills : où en est la validation des fichiers du
    skill (status « new », « approved » ou « changed », date de la validation), chaque
    fichier avec son empreinte SHA-256 et ce qu'il est devenu depuis (state « same »,
    « added » ou « modified »), les fichiers retirés.

    code : le texte du script lancé et des scripts ajoutés (code ; more : lignes non
    montrées), les lignes changées des scripts modifiés (lines, comme change_preview,
    avec lines_removed et lines_added) ; tout le code des scripts quand rien n'est
    encore validé. Un texte trop long pour la revue est signalé (unread : le fichier
    s'ouvre dans le panneau). Le panneau s'en passe (code=False) : un clic sur un
    fichier l'ouvre.
    """
    budget = REVIEW_TEXT_MAX
    first = (script or "").lower()

    def order(path: str) -> Tuple[bool, bool, str]:
        return (path.lower() != first, not skill_scripts.is_runnable(path), path.lower())

    files: List[Dict[str, Any]] = []
    for path in sorted(checked.files, key=order):
        state = ("added" if path in checked.added else
                 "modified" if path in checked.modified else "same")
        item: Dict[str, Any] = {"path": path, "size": checked.sizes.get(path, 0),
                                "sha256": checked.files[path],
                                "script": skill_scripts.is_runnable(path), "state": state,
                                "binary": path in checked.binary}
        files.append(item)
        if not (code and item["script"] and not item["binary"]
                and (state != "same" or checked.status == "new" or path.lower() == first)):
            continue
        text = checked.texts.get(path)
        before = checked.before.get(path) if state == "modified" else None
        if text is not None and before is not None:
            lines, minus, plus = _diff_lines(before, text, REVIEW_LINE_CHARS)
            shown = lines[:REVIEW_LINES_MAX]
            size = sum(len(line["text"]) + 1 for line in shown)
            if size <= budget:
                budget -= size
                item.update(lines=shown, hidden=len(lines) - len(shown),
                            lines_removed=minus, lines_added=plus)
                continue
        elif text is not None:
            part = text[:REVIEW_CODE_MAX]
            if len(part) <= budget:
                budget -= len(part)
                item["code"] = part
                if len(part) < len(text):
                    item["more"] = text.count("\n", len(part)) + 1
                continue
        item["unread"] = True
    return {"skill": checked.skill.name, "script": script or None, "status": checked.status,
            "approved": checked.approved, "files": files, "removed": list(checked.removed)}


@dataclass
class UpdatePlan:
    """Modification d'un skill par update_skill, calculée sans rien écrire : ce qu'elle
    change (preview, montré à l'utilisateur avant son accord) et de quoi l'écrire."""

    skill: Skill
    name: str
    description: str
    instructions: str
    files: Dict[str, Any]
    removed: List[str]
    # Ce qui change, pour le résultat donné au modèle
    changes: List[str]
    note: str
    preview: Dict[str, Any]


def _same_skill(skill: Skill, other: Skill) -> bool:
    return (skill.name == other.name and skill.description == other.description
            and skill.instructions == other.instructions and skill.files() == other.files())


def plan_update(library: SkillLibrary, arguments: Dict[str, Any],
                attachments: Optional[Attachments] = None) -> Any:
    """update_skill sans rien écrire : un UpdatePlan, ou un SkillCall en échec (demande
    incomplète ou impossible, ou qui ne change rien)."""
    current = library.require(_arg(arguments, "name", "skill"))
    new_name = _arg(arguments, "new_name", "rename")
    description = _arg(arguments, "description") or None
    instructions = _arg(arguments, "instructions", "content", "body") or None
    files, missing = _attached(arguments, attachments)
    removed = _names(arguments.get("remove_files"))
    # Fichiers à retirer : ils existent tous, sinon rien n'est modifié
    for relative in removed:
        if current.find_file(relative) is None:
            listed = ", ".join(path for path, _size in current.files()) or "none"
            return SkillCall(f"The skill « {current.name} » has no file « {relative} » "
                             f"(its files: {listed}): nothing is modified.", is_error=True)
    targeted = bool(_arg(arguments, "append", "add") or _arg(arguments, "old_text", "replace",
                                                               "old"))
    if targeted and instructions is not None:
        return SkillCall("Give either « append » or « old_text »/« new_text » (a part), or "
                         "« instructions » (the whole text), not both.", is_error=True)
    changes = []
    if targeted:
        instructions, error = _edited(current.name, current.instructions, arguments)
        if error:
            return SkillCall(error, is_error=True)
        changes.append("instructions: " + ", ".join(
            label for label, keys in (("passage replaced", ("old_text", "replace", "old")),
                                      ("addition at the end", ("append", "add")))
            if _arg(arguments, *keys)))
    elif instructions is not None:
        lost = _lost_lines(current.instructions, instructions)
        total = len(_lines(current.instructions))
        if (not _yes(arguments.get("rewrite")) and len(lost) >= LOST_LINES_MIN
                and len(lost) > LOST_SHARE_MAX * total):
            return SkillCall(
                f"[Modification refused] These instructions lose {len(lost)} of the {total} "
                f"lines of the skill « {current.name} » (for example « {lost[0][:80]} »): nothing "
                "is modified. To add a rule or a step, call update_skill again with "
                "« append » (only the added text); to change a passage, with « old_text » "
                "(copied exactly) and « new_text ». If they asked to rewrite the whole "
                "skill, give « instructions » again in full with « rewrite » set to true.",
                is_error=True)
        changes.append("instructions")
    if not new_name and description is None and instructions is None and not files \
            and not removed:
        return SkillCall("Nothing to modify: give append, old_text and new_text, new_name, "
                         "description, instructions, files or remove_files."
                         f"{_missing_note(missing, attachments)}", is_error=True)
    # Ce qui sera écrit (nom normalisé, description sur une ligne…), vérifié avant
    # l'accord : un refus de la bibliothèque après lui ne serait qu'une demande de trop
    name, description, instructions = library.check_update(
        current.name, name=new_name or None, description=description,
        instructions=instructions)
    gone = [current.find_file(relative) or relative for relative in removed]
    if (name, description, instructions) == (current.name, current.description,
                                             current.instructions) and not files and not gone:
        return SkillCall(f"These changes leave the skill « {current.name} » as it is: nothing "
                         "is modified.", is_error=True)
    if instructions == current.instructions:
        changes = []  # même texte redonné : seuls le nom, la description ou les fichiers
    changed = [label for label, value in (("name", name != current.name),
                                          ("description", description != current.description))
               if value] + changes
    if files:
        changed.append("files added: " + ", ".join(sorted(files)))
    if gone:
        changed.append("files removed: " + ", ".join(gone))
    return UpdatePlan(current, name, description, instructions, files, gone, changed,
                      _missing_note(missing, attachments),
                      change_preview(current, name, description, instructions, files, gone))


def apply_update(library: SkillLibrary, plan: UpdatePlan, origin: str = "chat") -> SkillCall:
    """Écrit une modification que l'utilisateur a acceptée, après avoir gardé le skill tel
    qu'il était (SkillLibrary.keep_previous). Rien n'est écrit si le skill a changé
    pendant la demande d'accord (panneau, autre conversation)."""
    current = library.require(plan.skill.id)
    if not _same_skill(current, plan.skill):
        return SkillCall(f"The skill « {current.name} » changed while the user was asked to "
                         "approve: nothing is modified. Read it again with use_skill before "
                         "modifying it.", is_error=True)
    library.keep_previous(current.name, by=origin if origin in ("chat", "code") else "chat")
    skill = library.update(current.name, name=plan.name, description=plan.description,
                           instructions=plan.instructions)
    if plan.files:
        skill = library.add_files(skill.name, plan.files)
    if plan.removed:
        skill = library.remove_files(skill.name, plan.removed)
    return SkillCall(f"Skill « {skill.name} » modified ({', '.join(plan.changes)}).{plan.note}",
                     action="updated", skill=skill.summary())


def _update(library: SkillLibrary, arguments: Dict[str, Any],
            attachments: Optional[Attachments] = None,
            confirm: Optional[Callable[[Skill, Dict[str, Any]], bool]] = None,
            origin: str = "chat") -> SkillCall:
    """update_skill : la modification calculée (plan_update), montrée à l'utilisateur
    (confirm(skill, aperçu), vrai s'il accepte ; sans elle, aucune modification), puis
    écrite (apply_update)."""
    plan = plan_update(library, arguments, attachments)
    if isinstance(plan, SkillCall):
        return plan
    if confirm is None or not confirm(plan.skill, plan.preview):
        return SkillCall(REFUSED_UPDATE.format(name=plan.skill.name), is_error=True)
    return apply_update(library, plan, origin)


def _script_args(value: Any) -> List[str]:
    """Arguments d'un script, tels que le modèle les donne : liste, ou ligne de commande
    (« fiche.json --ecrire », guillemets compris)."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if item is not None and str(item) != ""]
    return [double or single or bare for double, single, bare
            in re.findall(r'"([^"]*)"|\'([^\']*)\'|(\S+)', str(value).strip())]


def _script_inputs(value: Any) -> Dict[str, str]:
    """Fichiers texte à écrire avant le lancement (« files ») : objet nom → contenu, ou
    liste d'objets {name, content}."""
    if isinstance(value, dict):
        return {str(name): "" if text is None else str(text) for name, text in value.items()}
    if isinstance(value, (list, tuple)):
        found = {}
        for item in value:
            if isinstance(item, dict) and (item.get("name") or item.get("path")):
                found[str(item.get("name") or item.get("path"))] = str(
                    item.get("content") or item.get("text") or "")
        return found
    return {}


def _run_script(library: SkillLibrary, arguments: Dict[str, Any],
                confirm: Optional[ScriptConfirm], attachments: Optional[Attachments],
                should_stop: Optional[Callable[[], bool]],
                checked: Optional[skill_scripts.ScriptReview] = None) -> SkillCall:
    """run_skill_script : le script est vérifié (il existe, il se lance ici), ses
    fichiers comparés à ceux que l'utilisateur a validés (skill_scripts.review), son
    accord demandé avec ce qu'ils sont devenus, puis il tourne dans le dossier de
    travail du skill : les fichiers qu'il a acceptés, pas d'autres."""
    skill, script, _command = skill_scripts.resolve(
        library, _arg(arguments, "name", "skill"), _arg(arguments, "script", "file", "path"))
    args = _script_args(arguments.get("args", arguments.get("arguments")))
    if checked is None:
        checked = skill_scripts.review(library, skill)
    elif checked.skill.id != skill.id:
        # Revue acceptée sur la carte Code, mais le nom désigne un autre skill depuis
        raise SkillError("skills.error.scriptsChanged", name=skill.name)
    if confirm is None or not confirm(skill, script, args, script_review_view(checked, script)):
        return SkillCall(REFUSED_SCRIPT.format(script=" ".join([script, *args]),
                                               name=skill.name), is_error=True)
    skill_scripts.approve(library, checked)
    joined = [*attachments.message, *attachments.conversation] if attachments else []
    done = skill_scripts.run(library, skill.name, script, args, attachments=joined,
                             inputs=_script_inputs(arguments.get("files")),
                             should_stop=should_stop, expected=checked.files)
    # « ⚠️ » : un lancement qui n'a pas abouti est un appel en échec (ligne de l'outil)
    text = done.for_model() if done.ok else f"⚠️ {done.for_model()}"
    return SkillCall(text, is_error=not done.ok, action="ran", skill=skill.summary(),
                     files=list(done.produced))


def _delete(library: SkillLibrary, arguments: Dict[str, Any],
            confirm: Optional[Callable[[Skill], bool]]) -> SkillCall:
    skill = library.require(_arg(arguments, "name", "skill"))
    if confirm is None or not confirm(skill):
        return SkillCall(REFUSED.format(name=skill.name), is_error=True)
    deleted = library.delete(skill.name)
    return SkillCall(f"Skill « {deleted.name} » deleted.", action="deleted",
                     skill=deleted.summary())


def _safely(name: str, action: Callable[[], Any]) -> Any:
    """action(), une erreur de la bibliothèque ou du disque devenant un SkillCall en
    échec lisible par le modèle."""
    try:
        return action()
    except SkillError as exc:
        return SkillCall(f"Error: {exc.for_model()}", is_error=True)
    except OSError as exc:
        logger.warning("Outil %s en échec : %s", name, exc)
        return SkillCall(f"Error: file of the skill not accessible ({exc}).", is_error=True)


def plan_skill_update(library: SkillLibrary, arguments: Any,
                      attachments: Optional[Attachments] = None) -> Any:
    """plan_update pour la conversation Code (accord demandé sur la carte de l'outil) :
    un UpdatePlan, ou un SkillCall en échec."""
    data = arguments if isinstance(arguments, dict) else {}
    return _safely("update_skill", lambda: plan_update(library, data, attachments))


def apply_skill_update(library: SkillLibrary, plan: UpdatePlan, origin: str) -> SkillCall:
    """apply_update, ses erreurs devenues un SkillCall en échec."""
    return _safely("update_skill", lambda: apply_update(library, plan, origin))


def call_skill_tool(library: Optional[SkillLibrary], name: str, arguments: Any,
                    origin: str = "chat",
                    confirm_delete: Optional[Callable[[Skill], bool]] = None,
                    attachments: Optional[Attachments] = None,
                    confirm_script: Optional[ScriptConfirm] = None,
                    should_stop: Optional[Callable[[], bool]] = None,
                    confirm_update: Optional[Callable[[Skill, Dict[str, Any]], bool]] = None,
                    script_review: Optional[skill_scripts.ScriptReview] = None,
                    ) -> SkillCall:
    """Exécute un outil skills ; une erreur devient un résultat lisible par le modèle.

    confirm_delete(skill) : demande l'accord de l'utilisateur, vrai s'il accepte
    (sans elle, aucune suppression). confirm_update(skill, aperçu) : de même avant
    chaque modification, l'aperçu disant ce qui change (change_preview ; sans elle,
    aucune modification). attachments : fichiers joints au message et à la
    conversation, que create_skill et update_skill rangent dans le skill, et qu'un
    script trouve dans son dossier de travail. confirm_script(skill, script, args,
    revue) : l'accord avant chaque lancement d'un script, la revue de ses fichiers
    montrée avec (script_review_view ; sans elle, aucun lancement) ; script_review :
    la revue déjà montrée et acceptée ailleurs (carte de la conversation Code), c'est
    elle qui est validée ; should_stop : vrai quand l'utilisateur arrête la réponse,
    le script s'arrête aussi.
    """
    if library is None:
        return SkillCall("Skills are not available.", is_error=True)
    data = arguments if isinstance(arguments, dict) else {}

    def run() -> SkillCall:
        if name == "use_skill":
            return _use(library, data)
        if name == "create_skill":
            return _create(library, data, origin, attachments)
        if name == "update_skill":
            return _update(library, data, attachments, confirm_update, origin)
        if name == "delete_skill":
            return _delete(library, data, confirm_delete)
        if name == SCRIPT_TOOL:
            return _run_script(library, data, confirm_script, attachments, should_stop,
                               script_review)
        return SkillCall(f"Unknown tool: {name}", is_error=True)

    return _safely(name, run)


def run_for_chat(library: Optional[SkillLibrary], tool_name: str, arguments: Dict[str, Any],
                 on_tool_call: Optional[Callable[[str, Dict[str, Any]], None]] = None,
                 on_tool_result: Optional[Callable[[str, Dict[str, Any], str], None]] = None,
                 on_tool_confirm: Optional[Callable[[Dict[str, Any], Dict[str, Any]], str]] = None,
                 on_skill: Optional[Callable[[str, Dict[str, Any]], None]] = None,
                 attachments: Optional[Attachments] = None,
                 on_document: Optional[Callable[[str], None]] = None,
                 should_stop: Optional[Callable[[], bool]] = None) -> str:
    """
    Outil skills de la boucle du chat (AIEngine.process_query_stream) : la ligne de
    l'outil, l'accord de l'utilisateur avant une modification, une suppression ou le
    lancement d'un script (fenêtre, et téléphone pour un message du téléphone :
    ChatService._confirm_tool, demandes « update_skill », avec l'aperçu de ce qui
    change, « delete_skill » et « run_skill_script »),
    puis on_skill(action, skill) pour un skill créé, modifié ou supprimé (la fenêtre
    en montre la carte sous la réponse), on_document(chemin) pour un fichier qu'un
    script a produit (sa carte). Renvoie le texte rendu au modèle.
    """
    if on_tool_call:
        on_tool_call(tool_name, arguments)

    def ask(info: Dict[str, Any], details: Dict[str, Any], what: str) -> bool:
        if on_tool_confirm is None:
            return False
        try:
            return on_tool_confirm(info, details) in ("once", "always")
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Accord pour %s impossible : %s", what, exc)
            return False

    def confirm(skill: Skill) -> bool:
        info = {"kind": "delete_skill", "server": "My_AI", "tool": "delete_skill",
                "title": skill.name, "description": skill.description, "destructive": True}
        return ask(info, {"name": skill.name}, "supprimer un skill")

    def confirm_script(skill: Skill, script: str, args: List[str],
                       review: Dict[str, Any]) -> bool:
        # Pas de « toujours » : chaque lancement attend son accord, la revue des fichiers
        # du skill (script_review_view) à part des arguments (que la fenêtre raccourcit)
        info = {"kind": SCRIPT_TOOL, "server": "My_AI", "tool": script, "title": skill.name,
                "description": skill.description, "destructive": True, "review": review}
        return ask(info, {"args": list(args)}, "lancer un script")

    def confirm_update(skill: Skill, preview: Dict[str, Any]) -> bool:
        # Pas de « toujours » : chaque modification attend son accord, son aperçu à part
        # des arguments (que la fenêtre raccourcit)
        info = {"kind": "update_skill", "server": "My_AI", "tool": "update_skill",
                "title": skill.name, "description": skill.description, "destructive": False,
                "preview": preview}
        return ask(info, {}, "modifier un skill")

    result = call_skill_tool(library, tool_name, arguments, origin="chat", confirm_delete=confirm,
                             attachments=attachments, confirm_script=confirm_script,
                             should_stop=should_stop, confirm_update=confirm_update)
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
    if on_document and result.files:
        for path in result.files[:PRODUCED_CARDS_MAX]:
            try:
                on_document(path)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Callback document échoué : %s", exc)
    return result.text


def tool_target(name: str, arguments: Any) -> str:
    """Ce qu'une ligne d'outil affiche à côté de son libellé : le nom du skill."""
    data = arguments if isinstance(arguments, dict) else {}
    target = _arg(data, "name", "skill")
    if name == "create_skill":
        target = slugify(target) or target
    return target[:NAME_MAX + 10]


__all__ = [
    "CHAT_TOOLS", "CODE_TOOLS", "DESCRIPTION_MAX", "REFUSED", "REFUSED_SCRIPT",
    "REFUSED_UPDATE", "SAVING_TOOLS", "SCRIPT_TOOL", "SKILL_TOOL_NAMES",
    "Attachments", "SkillCall", "UpdatePlan", "apply_skill_update", "apply_update",
    "call_skill_tool", "change_preview", "command_skill", "commands",
    "expand_command", "files_block", "listing", "mentions_skills", "named_block",
    "named_skills", "plan_skill_update", "plan_update", "prompt_block", "run_for_chat",
    "search_text", "tool_state", "tool_target", "topic_block", "wants_script_tool",
    "wants_skill_tools", "without_script_tool",
]
