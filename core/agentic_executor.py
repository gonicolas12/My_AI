"""
Boucle agentique pour le mode "VS Code" du Relay.

Ce module est utilisé EXCLUSIVEMENT par la conversation Code (relay/code_hub.py) :
celle de l'extension VS Code (``client_kind == "vscode"``), que la page Code de
la fenêtre desktop et la vue Code du téléphone montrent et alimentent aussi.
Ses outils s'exécutent toujours dans l'extension. Il n'a aucun impact sur le
flux mobile/GUI :

- Le mode mobile continue d'utiliser ``RelayBridge.send_to_gui`` puis le
  pipeline complet de ``AIEngine.process_text`` (avec tous ses MCP locaux
  qui voient l'intégralité du PC hôte).
- Le mode "vscode" passe par cet exécuteur, qui appelle directement Ollama
  avec un set d'outils dont l'EXÉCUTION est délégué à l'extension VS Code
  (lecture/écriture de fichiers, recherche, exécution de commandes, ...).
  Le LLM reste sur l'hôte, mais ne voit rien d'autre que le workspace VS
  Code de l'utilisateur — sauf approbation explicite côté extension — et
  la mémoire de My_AI (MEMORY_TOOLS, exécutés sur le PC par
  relay/code_hub.py, et les faits retenus pour le code, core/code_memory.py).

Le format d'invocation des outils est volontairement basé sur des balises
texte (``<tool_use>{"name": "...", "input": {...}}</tool_use>``) plutôt que
sur le tool-calling natif d'Ollama : ça marche avec n'importe quel modèle
(qwen3.5:2b/4b, llama, mistral, ...) sans dépendre du support de l'API
``tools`` côté serveur Ollama.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
import uuid
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

import requests

from core.modelfile import with_today
from utils.control_tokens import cut_request, quote_marked_text
from utils.logger import setup_logger

logger = setup_logger("AgenticExecutor")


# ===========================================================================
# Schéma des outils exposés à l'agent
# ===========================================================================
#
# Le set est fixe et identique pour toutes les sessions VS Code. L'EXÉCUTION
# vit côté extension : ici on ne fait que décrire les outils au LLM via le
# prompt système, puis transmettre les appels à l'extension via le Relay.
# ---------------------------------------------------------------------------

AGENT_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "read_file",
        "description": (
            "Reads a file of the VS Code workspace. The path must be relative "
            "to the workspace (e.g. 'src/index.ts'). The result shows at the top "
            "'(lines A-B of N)' when the file is larger than the "
            "window read, and a footer gives the offset to use "
            "to read the rest. When the user asks for the whole of "
            "a file, CALL read_file AGAIN in a loop with an increasing offset "
            "until you no longer see a 'File truncated' footer."
        ),
        "input_schema": {
            "path": "string (relative to the workspace)",
            "offset": "optional int (first line to read, default 1)",
            "limit": "optional int (max number of lines, default 2000)",
        },
    },
    {
        "name": "write_file",
        "description": (
            "Creates or replaces a file in the workspace. The user "
            "MUST approve the operation on the VS Code side before it runs."
        ),
        "input_schema": {
            "path": "string (relative to the workspace)",
            "content": "string (full content of the file)",
        },
    },
    {
        "name": "edit_file",
        # L'ordre des clés et l'exemple : écrit d'abord, new_string obligeait le modèle
        # à reconstituer old_string de mémoire, et il l'altérait (« cITIES_FILE ») ;
        # l'outil échouait. Ajouter une fonction : extrait juste 11 fois sur 14 sans
        # eux, 16 sur 16 avec (la consigne seule : 12 sur 16)
        "description": (
            "Replaces an exact string with another in an existing "
            "file. old_string MUST be unique in the file (or "
            "pass replace_all=true). The user MUST approve. "
            "Write its input in this order: path, then old_string copied "
            "exactly from the file, then new_string. Example: "
            '{"name": "edit_file", "input": {"path": "src/config.py", '
            '"old_string": "MAX_RETRIES = 3", "new_string": "MAX_RETRIES = 5"}}'
        ),
        "input_schema": {
            "path": "string (relative to the workspace)",
            "old_string": "string (to replace, exact match)",
            "new_string": "string (replacement)",
            "replace_all": "optional bool (default false)",
        },
    },
    {
        "name": "list_dir",
        "description": (
            "Lists the content of a folder of the workspace (files + sub-"
            "folders, not recursive)."
        ),
        "input_schema": {
            "path": "string (relative to the workspace, default '.')",
        },
    },
    {
        "name": "glob",
        "description": (
            "Finds files of the workspace by glob pattern "
            "(e.g. '**/*.ts', 'src/**/index.*')."
        ),
        "input_schema": {
            "pattern": "string (glob pattern)",
        },
    },
    {
        "name": "grep",
        "description": (
            "Searches for a regex in the content of the workspace files "
            "(ripgrep). Returns the files that match (output_mode="
            "'files') or the lines (output_mode='content')."
        ),
        "input_schema": {
            "pattern": "string (regex)",
            "path": "optional string (sub-folder, default workspace)",
            "glob": "optional string (glob filter: '*.py', '**/*.ts')",
            "output_mode": "'files' | 'content' (default 'files')",
            "case_insensitive": "optional bool (default false)",
        },
    },
    {
        "name": "run_command",
        "description": (
            "Runs a shell command in the workspace (VS Code terminal). "
            "The user MUST approve. Returns stdout/stderr/exit_code."
        ),
        "input_schema": {
            "command": "string (shell command)",
            "cwd": "optional string (sub-folder, default workspace root)",
            "timeout_seconds": "optional int (default 60)",
        },
    },
    {
        "name": "get_active_editor",
        "description": (
            "Returns the file currently open in VS Code, the content "
            "and the user's selection if applicable."
        ),
        "input_schema": {},
    },
    {
        "name": "open_file",
        "description": (
            "Opens a file of the workspace in the VS Code editor (useful "
            "to show the result to the user)."
        ),
        "input_schema": {
            "path": "string (relative to the workspace)",
            "line": "optional int (line to reveal)",
        },
    },
]

# Outils exécutés sur le PC, pas dans l'extension (relay/code_hub.py) : la
# mémoire de My_AI (core/code_memory.py), offerts quand elle est disponible
MEMORY_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_memory",
        "description": (
            "Searches My_AI's memory, on the PC (not in the workspace): what "
            "the user asked you to remember and the documents they put in "
            "My_AI (requirements documents, notes, specs…). Use it ONLY when they "
            "talk about their memory, a document they gave you or something "
            "they asked you to remember. To search the code, use grep."
        ),
        "input_schema": {
            "query": "string (what you are looking for)",
            "document": "optional string (name of a document in the memory, to "
                        "search only in it)",
            "n_results": "optional int (number of passages, default 5)",
        },
    },
]


# ===========================================================================
# Prompt système
# ===========================================================================


def _format_tools_for_prompt(tools: List[Dict[str, Any]]) -> str:
    lines: List[str] = []
    for tool in tools:
        lines.append(f"### {tool['name']}")
        lines.append(tool["description"])
        schema = tool.get("input_schema", {})
        if schema:
            lines.append("Input:")
            for key, kind in schema.items():
                lines.append(f"  - {key}: {kind}")
        else:
            # L'appel écrit en entier : sans lui, le modèle écrivait {"input": {}} sans
            # « name » pour un outil sans argument (2 fois sur 16, aucune avec lui)
            lines.append(
                f'Input: (none) — call it with {{"name": "{tool["name"]}", "input": {{}}}}')
        lines.append("")
    return "\n".join(lines).strip()


_SYSTEM_PROMPT_TEMPLATE = """\
You are My_AI, a development assistant integrated into VS Code through an extension.
You can read, modify, create files, run shell commands and \
search for content in the user's workspace. You DO NOT have access \
to the files outside the VS Code workspace, unless the user \
explicitly allows it.

# Workspace
{workspace_info}
{memory_section}{skills_section}
# Available tools

{tools_doc}

# How to use a tool

When you want to use a tool, write EXACTLY this format in your reply:

<tool_use>
{{"name": "<tool_name>", "input": {{<JSON arguments>}}}}
</tool_use>

You can invoke several tools in parallel in the same reply by \
putting several <tool_use>...</tool_use> blocks one after the other.

Once you have emitted one or more <tool_use> blocks, STOP \
immediately. The system will run the tools and send you back the \
results (in the form <tool_result call_id="...">...</tool_result>) in \
a following message. You can then continue your reasoning and \
emit other tool_use or give the final answer.

# Rules

1. Before modifying a file you have not read, READ IT first with \
read_file so as not to break anything.
2. To search for code, prefer grep (search in the content) to glob \
(search by file name).
3. When you write/modify code: no TODO, no placeholders, \
no stub functions. The code must be complete and working.
4. Do not add useless comments. Do not describe what the \
code does in comments if the variable/function names already \
say it.
5. To run a shell command, use run_command. The user \
will be notified and will have to confirm.
6. When you give your final answer (without tool_use), be concise. The user \
already sees everything you did through the tools — no need to summarize \
it all.
7. Reply in the user's language ({default_language} by default).
8. ANTI-LOOP: NEVER call a tool again with exactly the same \
arguments in the same conversation. If you see <tool_result> or \
<tool_error> for a given call, that result stays valid for the WHOLE \
conversation: use it directly rather than running the tool again.
9. If <tool_error> says that a file does not exist, DO NOT retry \
read_file or glob with the same name: use list_dir to discover the \
real name of the file or ask the user.
10. When all the necessary tools have been called, STOP emitting \
<tool_use> and give your final answer as normal text.
"""


# Langue des réponses à un message court ou ambigu : celle de My_AI (noms
# repris de AIEngine._LANGUAGE_NAMES, le prompt système est en anglais)
_LANGUAGE_NAMES = {
    "fr": "French", "en": "English", "es": "Spanish", "de": "German",
    "it": "Italian", "pt": "Portuguese", "nl": "Dutch", "ru": "Russian",
    "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "ar": "Arabic",
}


def build_system_prompt(
    workspace_info: str,
    tools: Optional[List[Dict[str, Any]]] = None,
    language: Optional[str] = None,
    memory: str = "",
    skills: str = "",
) -> str:
    """Construit le prompt système complet à partir des infos de workspace et du set d'outils,
    suivi de la date du jour (core/modelfile.py : il change donc une fois par jour).

    ``language`` : langue de My_AI, celle des réponses à un message court ou
    ambigu (français par défaut). ``memory`` : section « Memory »
    (CodeMemory.prompt_block), entre le workspace et les outils. ``skills`` :
    section « Skills » (core/skill_tools.prompt_block), après elle ; vides, le
    prompt est celui d'avant elles.
    """
    if tools is None:
        tools = AGENT_TOOLS
    memory = (memory or "").strip()
    skills = (skills or "").strip()
    return with_today(_SYSTEM_PROMPT_TEMPLATE.format(
        workspace_info=workspace_info or "(unknown workspace)",
        memory_section=f"\n# Memory\n\n{memory}\n" if memory else "",
        skills_section=f"\n# Skills\n\n{skills}\n" if skills else "",
        tools_doc=_format_tools_for_prompt(tools),
        default_language=_LANGUAGE_NAMES.get(language or "fr", "French"),
    ))


# ===========================================================================
# Parsing des appels d'outils
# ===========================================================================

_TOOL_USE_RE = re.compile(
    r"<tool_use>\s*(?P<body>.+?)\s*</tool_use>",
    re.DOTALL | re.IGNORECASE,
)

# Repère une balise ouvrante `<tool_use>` non fermée (apparait pendant le
# streaming, avant que le LLM ait fini d'écrire le bloc). Sert à masquer
# les balises inachevées dans l'UI.
_PARTIAL_TOOL_USE_OPEN_RE = re.compile(r"<tool_use\b", re.IGNORECASE)


def strip_tool_use_for_display(text: str) -> str:
    """Retire les blocs `<tool_use>...</tool_use>` ET tout bloc ouvert sans
    fermeture (typiquement en cours d'écriture pendant le streaming).

    Sans ça, l'utilisateur voit du JSON brut s'afficher au moment où le
    modèle écrit ses appels d'outils, puis ce contenu disparaît : très
    confus côté UX.
    """
    cleaned = _TOOL_USE_RE.sub("", text)
    # Couper tout `<tool_use` non fermé encore présent après le sub().
    open_match = _PARTIAL_TOOL_USE_OPEN_RE.search(cleaned)
    if open_match is not None:
        cleaned = cleaned[: open_match.start()]
    return cleaned.strip()


def _safe_on_chunk(
    callback: Callable[..., None],
    text: str,
    segment_index: int,
) -> None:
    """Appelle ``callback(text, segment_index)`` ou retombe sur ``callback(text)``.

    Permet aux anciens callers (qui ne connaissent pas la notion de segment)
    de continuer à fonctionner sans modification, tout en passant l'info
    aux nouveaux callers qui rendent les segments séparément.
    """
    try:
        callback(text, segment_index)
        return
    except TypeError:
        # callback à 1 argument (ancien protocole)
        pass
    except Exception as exc:
        logger.debug("on_chunk a levé: %s", exc)
        return
    try:
        callback(text)
    except Exception as exc:
        logger.debug("on_chunk(legacy) a levé: %s", exc)


def parse_tool_calls(assistant_text: str) -> List[Dict[str, Any]]:
    """Appels d'outils lisibles des blocs <tool_use>...</tool_use> du texte du
    modèle (voir parse_tool_blocks, qui rend aussi les blocs illisibles)."""
    return parse_tool_blocks(assistant_text)[0]


def parse_tool_blocks(
    assistant_text: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
    """Appels d'outils du texte du modèle, et les blocs qu'il n'a pas su écrire.

    Un JSON presque valide est réparé (_load_tool_json) : retours à la ligne
    réels dans une chaîne, échappement invalide (« C:\\Users »), accolades ou
    guillemet fermants oubliés en fin de bloc, plusieurs objets dans un bloc.
    my_ai oubliait l'accolade de « input » après le long contenu d'un
    write_file : le bloc était jeté, la passe n'avait plus d'appel et sa
    réponse s'arrêtait sur « Voici le code complet… », sans le code.

    Un dernier bloc sans </tool_use> est lu de même s'il se termine hors d'une
    chaîne : le modèle s'est arrêté juste avant ses dernières fermetures (vu
    avec my_ai après le long « new_string » d'un edit_file), son contenu est
    entier. Coupé au milieu d'une chaîne, son contenu est incomplet : il n'est
    jamais réparé.

    Un bloc qui reste illisible, ou coupé, est rendu à part, pour que la boucle
    le dise au modèle au lieu de conclure.

    Returns:
        (appels, blocs illisibles {"name": outil visé ou « ? », "reason":
        « json » ou « truncated », "detail": erreur JSON})
    """
    calls: List[Dict[str, Any]] = []
    broken: List[Dict[str, str]] = []
    for match in _TOOL_USE_RE.finditer(assistant_text):
        body = _strip_code_fence(match.group("body").strip())
        _read_block(body, calls, broken, closed=True)
    rest = _TOOL_USE_RE.sub("", assistant_text)
    cut = _PARTIAL_TOOL_USE_OPEN_RE.search(rest)
    if cut is not None:
        body = _strip_code_fence(_TOOL_USE_OPEN_TAG_RE.sub("", rest[cut.start():], count=1).strip())
        if _open_structure(body)[1]:
            logger.warning("Bloc <tool_use> coupé au milieu d'une chaîne : %r", body[:120])
            broken.append({"name": _tool_name_hint(body), "reason": "truncated", "detail": ""})
        else:
            _read_block(body, calls, broken, closed=False)
    return calls, broken


# Détail d'un bloc dont le JSON se lit mais qui ne nomme aucun outil
_NO_NAME = "no object with « name »"


def _read_block(body: str, calls: List[Dict[str, Any]], broken: List[Dict[str, str]],
                closed: bool) -> None:
    """Appels d'un bloc <tool_use> (réparé au besoin), ou le bloc rendu illisible."""
    values, error, repaired = _load_tool_json(body)
    found = [call for call in (_tool_call(value) for value in values) if call]
    calls.extend(found)
    if found and (repaired or not closed):
        how = ", ".join(part for part in (repaired, "" if closed else "sans </tool_use>") if part)
        logger.info("Bloc <tool_use> réparé (%s) : %s", how,
                    ", ".join(call["name"] for call in found))
    if error is not None or not found:
        detail = error or _NO_NAME
        logger.warning("Bloc <tool_use> illisible (%s) : %r", detail, body[:120])
        broken.append({"name": _tool_name_hint(body), "reason": "json" if closed else "truncated",
                       "detail": detail})


# JSON des blocs : retours à la ligne et tabulations réels tolérés dans une chaîne
# (le contenu d'un fichier écrit tel quel)
_TOOL_JSON = json.JSONDecoder(strict=False)
# Entre deux objets d'un même bloc : blancs, virgules, balises en trop
_BETWEEN_OBJECTS_RE = re.compile(r"(?:\s|,|</?tool_use>)+", re.IGNORECASE)
# Balise ouvrante d'un dernier bloc sans </tool_use> (« > » compris, s'il est écrit)
_TOOL_USE_OPEN_TAG_RE = re.compile(r"<tool_use\s*>?", re.IGNORECASE)
# Échappement d'une chaîne JSON : « \uXXXX » ou un caractère
_ESCAPE_RE = re.compile(r"\\(u[0-9a-fA-F]{4}|.)", re.DOTALL)
_TOOL_NAME_RE = re.compile(r'"name"\s*:\s*"([A-Za-z_][\w-]*)"')


# Arguments qui sont des chemins, et les caractères qu'un chemin ne contient jamais
_PATH_KEYS = ("path", "cwd")
_CONTROL_ESCAPES = {"\n": "\\n", "\t": "\\t", "\r": "\\r", "\b": "\\b", "\f": "\\f"}


def _literal_path(value: Any) -> Any:
    """Chemin Windows écrit avec des « \\ » simples (« tests\\test_utils.py ») :
    JSON y lit une tabulation ou un retour à la ligne, rendus à leur « \\ »."""
    if not isinstance(value, str):
        return value
    return "".join(_CONTROL_ESCAPES.get(char, char) for char in value)


def _tool_call(data: Any) -> Optional[Dict[str, Any]]:
    """Appel d'outil d'un objet JSON du modèle (None sans « name »)."""
    if not isinstance(data, dict):
        return None
    name = data.get("name")
    if not isinstance(name, str) or not name:
        return None
    input_data = data.get("input", {})
    if not isinstance(input_data, dict):
        input_data = {}
    for key in _PATH_KEYS:
        if key in input_data:
            input_data[key] = _literal_path(input_data[key])
    return {"call_id": uuid.uuid4().hex, "name": name, "input": input_data}


def _tool_name_hint(text: str) -> str:
    """Outil que visait un bloc illisible, s'il se lit encore (« ? » sinon)."""
    match = _TOOL_NAME_RE.search(text or "")
    return match.group(1) if match else "?"


def _decode_objects(text: str) -> Tuple[List[Any], Optional[str]]:
    """Objets JSON à la suite dans un bloc ; l'erreur s'il reste autre chose."""
    values: List[Any] = []
    position = 0
    while True:
        gap = _BETWEEN_OBJECTS_RE.match(text, position)
        if gap is not None:
            position = gap.end()
        if position >= len(text):
            return values, None
        try:
            value, position = _TOOL_JSON.raw_decode(text, position)
        except json.JSONDecodeError as exc:
            return values, str(exc)
        values.append(value)


def _fix_escapes(text: str) -> str:
    """Échappements invalides doublés : « C:\\Users » écrit tel quel dans une chaîne."""
    def repl(match: re.Match) -> str:
        sequence = match.group(1)
        if len(sequence) == 5 or sequence in "\"\\/bfnrt":
            return match.group(0)
        return "\\\\" + sequence
    return _ESCAPE_RE.sub(repl, text)


def _open_structure(text: str) -> Tuple[List[str], bool]:
    """Ce qui reste ouvert à la fin d'un JSON : les fermetures attendues
    (accolades, crochets, dans l'ordre d'ouverture), et si une chaîne l'est."""
    stack: List[str] = []
    in_string = escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "{[":
            stack.append("}" if char == "{" else "]")
        elif char in "}]" and stack and stack[-1] == char:
            stack.pop()
    return stack, in_string


def _close_open(text: str) -> str:
    """Fermetures oubliées en fin de bloc : guillemet d'une chaîne ouverte, puis
    accolades et crochets encore ouverts, dans l'ordre."""
    stack, in_string = _open_structure(text)
    return text + ('"' if in_string else "") + "".join(reversed(stack))


def _load_tool_json(body: str) -> Tuple[List[Any], Optional[str], str]:
    """Objets JSON d'un bloc <tool_use>, réparé au besoin.

    Returns:
        (objets, erreur s'il reste de l'illisible, réparation faite ou "")
    """
    repairs = (
        ("", body),
        ("échappements", _fix_escapes(body)),
        ("fermetures", _close_open(body)),
        ("échappements et fermetures", _close_open(_fix_escapes(body))),
    )
    best: Tuple[List[Any], Optional[str], str] = ([], None, "")
    for label, candidate in repairs:
        values, error = _decode_objects(candidate.strip())
        if error is None and values:
            return values, None, label
        if not best[0] and best[1] is None or len(values) > len(best[0]):
            best = (values, error, label if values else "")
    return best


def _broken_tool_note(broken: List[Dict[str, str]]) -> str:
    """Ce que le modèle apprend de ses blocs illisibles (parse_tool_blocks) :
    rien n'a été exécuté, et comment les réécrire."""
    notes = []
    for item in broken:
        if item["reason"] == "truncated":
            text = ("Your last <tool_use> block is cut off (no </tool_use>): nothing was "
                    "executed. If it was long, write the file in several steps: write_file "
                    "with the beginning, then edit_file to add the rest.")
        elif item["detail"] == _NO_NAME:
            # Un bloc lisible mais sans outil nommé : lui parler de guillemets et
            # d'accolades ne dit pas ce qui manque
            text = ("Your <tool_use> block does not name a tool: nothing was executed. "
                    "Rewrite it with the name of the tool: "
                    '{"name": "<tool_name>", "input": {<JSON arguments>}}.')
        else:
            text = (f"Your <tool_use> block is not valid JSON ({item['detail']}): nothing "
                    "was executed. Rewrite it in full, in strict JSON: quotes of the "
                    "content escaped (\\\"), line breaks written \\n, all the "
                    "braces closed.")
        notes.append(f'<tool_error name="{item["name"]}">\n{text}\n</tool_error>')
    return "\n\n".join(notes)


def _tool_signature(call: Dict[str, Any]) -> str:
    """Signature stable d'un appel d'outil, pour détecter les répétitions.

    Pour les outils qui ciblent un fichier/chemin, on regroupe par chemin : le
    *contenu* peut varier légèrement à chaque réécriture, mais réécrire 5 fois
    le même fichier reste une boucle. Sinon on prend l'entrée canonique complète.
    """
    name = call.get("name", "")
    inp = call.get("input", {}) or {}
    key = inp.get("path") or inp.get("pattern")
    if not key:
        try:
            key = json.dumps(inp, sort_keys=True, ensure_ascii=False)
        except (TypeError, ValueError):
            key = str(inp)
    return f"{name}:{key}"


def _strip_code_fence(text: str) -> str:
    """Retire un éventuel fence ```json ... ``` autour du JSON."""
    stripped = text.strip()
    if stripped.startswith("```"):
        # Couper la première ligne (```json ou ```)
        first_nl = stripped.find("\n")
        if first_nl >= 0:
            stripped = stripped[first_nl + 1 :]
        if stripped.endswith("```"):
            stripped = stripped[:-3]
    return stripped.strip()


# ===========================================================================
# Pont d'exécution distant (Relay → Extension VS Code)
# ===========================================================================


# Approbation en attente : intervalle auquel l'attente du résultat d'un outil
# vérifie si l'utilisateur a répondu
_APPROVAL_POLL_SECONDS = 1.0
# Taille au plus d'un résultat d'outil allongé par sa citation (_quoted_result)
QUOTED_RESULT_MAX = 24_000


class RemoteToolExecutor:
    """Envoie un appel d'outil à l'extension via le Relay et attend la réponse.

    L'instance est créée par le serveur Relay pour la durée d'UNE requête
    utilisateur. Elle utilise un dict partagé ``pending_calls`` pour
    associer chaque ``call_id`` à une ``asyncio.Future`` ; le handler WS
    ``tool_result`` résout la future quand l'extension répond.

    ``origin`` dit à l'extension d'où vient la demande (« vscode »,
    « desktop », « mobile ») : une approbation demandée pour un message du
    PC ou du téléphone y est répondue aussi, pas seulement dans VS Code.
    Tant que ``keep_waiting(call_id)`` est vrai (approbation en attente),
    le délai ne court pas, et il repart de zéro une fois la réponse donnée.
    """

    def __init__(
        self,
        send_fn: Callable[[Dict[str, Any]], Awaitable[None]],
        pending_calls: Dict[str, "asyncio.Future[Any]"],
        message_id: str,
        loop: asyncio.AbstractEventLoop,
        default_timeout: float = 120.0,
        origin: str = "vscode",
        keep_waiting: Optional[Callable[[str], bool]] = None,
    ) -> None:
        self._send = send_fn
        self._pending = pending_calls
        self._message_id = message_id
        self._loop = loop
        self._default_timeout = default_timeout
        self._origin = origin
        self._keep_waiting = keep_waiting

    async def call(
        self,
        call_id: str,
        name: str,
        input_data: Dict[str, Any],
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Envoie ``tool_use`` et attend ``tool_result`` correspondant.

        Retourne ``{"content": str, "is_error": bool, ...}``.
        Lève ``asyncio.TimeoutError`` si l'extension ne répond pas à temps,
        ou propage l'exception côté extension via ``is_error=True``.
        """
        fut: "asyncio.Future[Dict[str, Any]]" = self._loop.create_future()
        self._pending[call_id] = fut
        limit = timeout or self._default_timeout
        try:
            await self._send({
                "type": "tool_use",
                "call_id": call_id,
                "name": name,
                "input": input_data,
                "message_id": self._message_id,
                "origin": self._origin,
            })
            deadline = self._loop.time() + limit
            while True:
                if self._keep_waiting is not None and self._keep_waiting(call_id):
                    deadline = self._loop.time() + limit
                    wait = _APPROVAL_POLL_SECONDS
                else:
                    wait = deadline - self._loop.time()
                    if wait <= 0:
                        raise asyncio.TimeoutError()
                try:
                    return await asyncio.wait_for(asyncio.shield(fut), timeout=wait)
                except asyncio.TimeoutError:
                    continue
        finally:
            self._pending.pop(call_id, None)


# ===========================================================================
# Boucle agentique
# ===========================================================================


def _quoted_result(content: str) -> str:
    """Résultat d'outil tel qu'il part au modèle : cité ligne par ligne s'il contient une
    balise de contrôle (quote_marked_text), sans dépasser pour autant sa taille d'avant,
    ou QUOTED_RESULT_MAX : un fichier de lignes vides triplerait."""
    quoted = quote_marked_text(content)
    limit = max(len(content), QUOTED_RESULT_MAX)
    if len(quoted) <= limit:
        return quoted
    return f"{quoted[:limit]}\n[… result truncated: {len(quoted)} characters, {limit} kept]"


class AgenticExecutor:
    """Boucle "LLM ↔ outils" pour le mode VS Code.

    L'exécuteur appelle directement l'API Ollama ``/api/chat`` avec le
    système de messages complet, sans passer par ``LocalLLM`` ni
    ``AIEngine.process_text`` (qui ont des side-effects sur l'historique
    de conversation utilisé par le GUI).
    """

    MAX_ITERATIONS = 25
    # Durée max d'une réponse LLM individuelle (avant timeout HTTP)
    LLM_TIMEOUT_SECONDS = 600
    # Garde-fou anti-boucle : si le modèle répète la MÊME action (même outil
    # sur le même fichier/chemin), on le recadre à partir de LOOP_SOFT_LIMIT
    # répétitions, puis on coupe à LOOP_HARD_LIMIT (les modèles locaux faibles
    # réécrivent parfois le même fichier en boucle sans jamais conclure).
    LOOP_SOFT_LIMIT = 3
    LOOP_HARD_LIMIT = 5
    # Passes de suite dont les appels d'outils sont tous illisibles (JSON
    # invalide, bloc coupé) : le modèle est relancé, puis la boucle s'arrête
    BROKEN_RETRY_LIMIT = 2

    def __init__(
        self,
        ollama_chat_url: str,
        model: str,
        num_ctx: int = 32768,
        num_predict: int = 8192,
        temperature: float = 0.4,
    ) -> None:
        self._chat_url = ollama_chat_url
        self._model = model
        self._num_ctx = num_ctx
        self._num_predict = num_predict
        self._temperature = temperature

    async def run(
        self,
        user_message: str,
        history: List[Dict[str, str]],
        tool_executor: RemoteToolExecutor,
        on_chunk: Callable[..., None],
        on_tool_call_announced: Callable[[Dict[str, Any]], None],
        on_tool_result: Callable[[str, Dict[str, Any]], None],
        workspace_info: str,
        max_iterations: Optional[int] = None,
    ) -> str:
        """Exécute la boucle agentique et retourne la réponse finale au format texte.

        - ``history`` est mutée en place (append-only) : la session VS Code
          réutilise la même liste pour conserver le contexte d'un message
          au suivant. La 1re entrée system_prompt est insérée si absente.
        - ``on_chunk(text, segment_index)`` : appelé pendant le streaming
          du LLM. Le texte est CELUI DE L'ITÉRATION COURANTE uniquement
          (pas cumulatif). Chaque itération a son propre ``segment_index``
          (0, 1, 2, ...), ce qui permet au client de rendre une bulle
          séparée par itération avec les cartes d'outils intercalées dans
          le bon ordre. La signature accepte ``segment_index`` en kwarg
          pour rester compatible avec les anciens callers à 1 arg.
        - ``on_tool_call_announced(call)`` : appelé juste avant qu'un appel
          d'outil parte au client (pour afficher la carte "tool_use" dans
          l'UI).
        - ``on_tool_result(call_id, result)`` : appelé à la réception du
          résultat d'un outil.
        """
        max_iters = max_iterations or self.MAX_ITERATIONS

        if not history or history[0].get("role") != "system":
            history.insert(0, {
                "role": "system",
                "content": build_system_prompt(workspace_info),
            })
        history.append({"role": "user", "content": user_message})
        messages = history

        logger.info(
            "Boucle agentique : démarrage (model=%s, max_iter=%d, history=%d msgs)",
            self._model, max_iters, len(messages),
        )

        # Texte par segment : un segment = une passe LLM (entre deux
        # exécutions d'outils). Conservé pour reconstruire la réponse
        # finale envoyée via ``response`` à la fin.
        segments: List[str] = []

        # Compteur de signatures d'appels d'outils (garde-fou anti-boucle).
        signature_counts: Dict[str, int] = {}
        # Passes de suite sans appel lisible, seulement des blocs illisibles
        broken_passes = 0

        for iteration_index in range(max_iters):
            segment_index = iteration_index
            logger.info(
                "Boucle agentique : itération %d/%d (segment=%d)",
                iteration_index + 1, max_iters, segment_index,
            )
            assistant_text = await self._call_llm_streaming(
                messages,
                segment_index,
                on_chunk,
            )
            messages.append({"role": "assistant", "content": assistant_text})

            tool_calls, broken = parse_tool_blocks(assistant_text)
            visible_chunk = strip_tool_use_for_display(assistant_text)
            if visible_chunk:
                segments.append(visible_chunk)
                # Push final pour être sûr que le client a reçu la
                # version complète du segment avant les cartes d'outils.
                _safe_on_chunk(on_chunk, visible_chunk, segment_index)

            if not tool_calls and not broken:
                final_text = "\n\n".join(segments) if segments else assistant_text.strip()
                logger.info(
                    "Boucle agentique : fin (itération %d, %d segment(s), %d chars)",
                    iteration_index + 1, len(segments), len(final_text),
                )
                return final_text

            if not tool_calls:
                # Rien d'exécutable : le dire au modèle plutôt que de conclure sur
                # son annonce (« Voici le code complet… », sans le code)
                broken_passes += 1
                if broken_passes > self.BROKEN_RETRY_LIMIT:
                    logger.warning(
                        "Boucle agentique : %d passes de suite aux appels illisibles → arrêt",
                        broken_passes,
                    )
                    final_text = "\n\n".join(segments)
                    return (
                        final_text
                        + "\n\n[⚠️ Le modèle n'a pas réussi à écrire son appel d'outil "
                        "(JSON invalide) : rien n'a été exécuté. Relance ta demande, au "
                        "besoin en plus petites étapes.]"
                    ).strip()
                logger.info(
                    "Boucle agentique : itération %d → appel(s) illisible(s) [%s], modèle relancé",
                    iteration_index + 1, ", ".join(item["name"] for item in broken),
                )
                messages.append({"role": "user", "content": _broken_tool_note(broken)})
                continue
            broken_passes = 0

            tool_names = ", ".join(c["name"] for c in tool_calls)
            logger.info(
                "Boucle agentique : itération %d → %d tool call(s) [%s]",
                iteration_index + 1, len(tool_calls), tool_names,
            )

            # Garde-fou anti-boucle : compter les signatures de cette itération.
            iteration_sigs = [_tool_signature(c) for c in tool_calls]
            for sig in iteration_sigs:
                signature_counts[sig] = signature_counts.get(sig, 0) + 1
            worst_sig = max(iteration_sigs, key=lambda s: signature_counts[s])
            worst_count = signature_counts[worst_sig]

            # Coupe nette : on stoppe AVANT de redispatcher l'action répétée
            # (évite une N-ième réécriture du même fichier).
            if worst_count >= self.LOOP_HARD_LIMIT:
                logger.warning(
                    "Boucle agentique : action répétée %d fois (%s) → arrêt anti-boucle",
                    worst_count, worst_sig,
                )
                final_text = "\n\n".join(segments) if segments else assistant_text.strip()
                return (
                    final_text
                    + "\n\n[⚠️ Arrêt automatique : la même action a été répétée "
                    f"{worst_count} fois (boucle détectée). La tâche est probablement "
                    "déjà faite — relance avec une consigne plus précise si besoin.]"
                ).strip()

            # Exécuter les tool_calls (en parallèle pour aller vite).
            results = await self._dispatch_tool_calls(
                tool_calls,
                tool_executor,
                on_tool_call_announced,
                on_tool_result,
            )

            # Réinjecter les résultats au modèle dans un nouveau message
            # utilisateur (style "tool" non standard — on utilise role:user
            # pour rester compatible avec tous les modèles, même ceux qui
            # n'ont pas le rôle "tool").
            results_block = self._format_tool_results(tool_calls, results)
            if broken:
                # Ceux de ses appels qui n'ont pas pu être lus, à réécrire
                results_block += "\n\n" + _broken_tool_note(broken)
            # Recadrage progressif : on prévient le modèle qu'il se répète,
            # pour l'inciter à conclure sans nouvel appel d'outil.
            if worst_count >= self.LOOP_SOFT_LIMIT:
                results_block += (
                    "\n\n[System] You have just repeated the same action several times. "
                    "If the file is already created and the task done, reply NOW "
                    "without a tool call to conclude. Do not perform the same action again."
                )
            messages.append({"role": "user", "content": results_block})

        logger.warning(
            "Boucle agentique : limite d'itérations atteinte (%d), arrêt forcé",
            max_iters,
        )
        truncated = "\n\n".join(segments) if segments else ""
        return (
            truncated
            + "\n\n[⚠️ Boucle agentique interrompue — limite d'itérations atteinte.]"
        ).strip()

    # ------------------------------------------------------------------
    # Appel LLM en streaming (Ollama /api/chat)
    # ------------------------------------------------------------------

    async def _call_llm_streaming(
        self,
        messages: List[Dict[str, str]],
        segment_index: int,
        on_chunk: Callable[..., None],
    ) -> str:
        """Appelle Ollama /api/chat en streaming, retourne le texte complet.

        Le streaming tourne dans un thread, que l'annulation de la tâche
        (bouton STOP, WS fermé) n'arrête pas : on le prévient via ``stop``.
        Sinon il continuerait de pousser des chunks au client, et Ollama de
        générer jusqu'au bout en occupant l'un des slots du modèle
        (OLLAMA_NUM_PARALLEL, 4 par défaut dans My_AI) : avec un seul slot
        (qwen3.5 avant Ollama 0.40.15, ou OLLAMA_NUM_PARALLEL=1), la requête
        suivante attendrait la fin de la génération abandonnée.
        """
        loop = asyncio.get_event_loop()
        stop = threading.Event()
        try:
            return await loop.run_in_executor(
                None,
                self._sync_call_llm_streaming,
                messages,
                segment_index,
                on_chunk,
                stop,
            )
        except asyncio.CancelledError:
            stop.set()
            raise

    def _sync_call_llm_streaming(
        self,
        messages: List[Dict[str, str]],
        segment_index: int,
        on_chunk: Callable[..., None],
        stop: threading.Event,
    ) -> str:
        data = {
            "model": self._model,
            "messages": messages,
            "stream": True,
            "keep_alive": "1h",
            "options": {
                "temperature": self._temperature,
                "num_ctx": self._num_ctx,
                "num_predict": self._num_predict,
                "num_keep": -1,
            },
        }

        text, cut = self._read_llm_stream(data, segment_index, on_chunk, stop)
        if cut and not stop.is_set():
            # Coupée par Ollama : la même passe, une fois de plus, sur le même
            # segment. Chaque morceau porte le texte entier de la passe, que le
            # hub et ses clients (extension, page du téléphone) remettent à sa
            # place : le texte coupé est d'abord vidé (segment vide, non affiché)
            logger.warning(
                "Flux d'Ollama coupé : nouvel essai de la passe (segment %d)", segment_index)
            _safe_on_chunk(on_chunk, "", segment_index)
            text, _cut = self._read_llm_stream(data, segment_index, on_chunk, stop)
        return text

    def _read_llm_stream(
        self,
        data: Dict[str, Any],
        segment_index: int,
        on_chunk: Callable[..., None],
        stop: threading.Event,
    ) -> Tuple[str, bool]:
        """Lit un flux /api/chat de la boucle : (texte de la passe, coupé).

        Coupé : terminé par Ollama avant « done », sans que la tâche ait été
        annulée : fin du flux, {"error": …} ou erreur de connexion en cours de
        lecture. Pour /api/chat, un flux sans « done: true » est incomplet, même
        en HTTP 200 (documentation d'Ollama, page « Errors ») : llama-server tombé
        en pleine génération, par exemple. Une erreur avant le flux (Ollama
        injoignable, réponse HTTP en erreur) n'en est pas une.
        """
        full_response = ""
        last_chunk_pushed_at = 0.0
        # Flux commencé (HTTP 200) ; fin voulue (tâche annulée) ; « done »
        started = cancelled = done = False

        try:
            with requests.post(
                self._chat_url,
                json=cut_request(data),
                timeout=self.LLM_TIMEOUT_SECONDS,
                stream=True,
            ) as resp:
                if resp.status_code != 200:
                    err = f"[Erreur LLM HTTP {resp.status_code}]"
                    logger.error("Ollama HTTP %d: %s", resp.status_code, resp.text[:200])
                    return err, False
                started = True
                errored = False  # {"error": …}, déjà écrit
                for raw_line in resp.iter_lines():
                    # Tâche annulée : sortir du `with` ferme la connexion, et
                    # Ollama abandonne la génération.
                    if stop.is_set():
                        logger.info(
                            "Flux LLM coupé (tâche annulée) après %d chars",
                            len(full_response),
                        )
                        cancelled = True
                        break
                    if not raw_line:
                        continue
                    try:
                        chunk = json.loads(raw_line)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("error"):
                        # Depuis Ollama 0.40.20, une erreur du parseur termine le flux
                        # par {"error": …}, sans morceau de réponse ni « done »
                        logger.warning("Erreur d'Ollama dans le flux : %s", chunk["error"])
                        errored = True
                    done = done or bool(chunk.get("done"))
                    msg = chunk.get("message", {})
                    token = msg.get("content", "")
                    if not token:
                        continue
                    full_response += token

                    # Throttle des chunks vers l'UI : 50ms.
                    now = time.time()
                    if now - last_chunk_pushed_at >= 0.05:
                        last_chunk_pushed_at = now
                        # On retire à la volée les blocs <tool_use> (et tout
                        # bloc ouvert sans fermeture) pour éviter d'afficher
                        # du JSON brut pendant que le modèle écrit le bloc.
                        visible = strip_tool_use_for_display(full_response)
                        _safe_on_chunk(on_chunk, visible, segment_index)
                if not (done or cancelled or errored):
                    logger.warning(
                        "Flux d'Ollama incomplet, sans « done » : %d caractères reçus",
                        len(full_response),
                    )
        except requests.RequestException as exc:
            logger.error("Erreur appel Ollama : %s", exc)
            return f"[Erreur LLM : {exc}]", started and not (done or cancelled)
        return full_response, started and not (done or cancelled)

    # ------------------------------------------------------------------
    # Dispatch des tool calls vers l'extension
    # ------------------------------------------------------------------

    async def _dispatch_tool_calls(
        self,
        calls: List[Dict[str, Any]],
        executor: RemoteToolExecutor,
        on_announced: Callable[[Dict[str, Any]], None],
        on_result: Callable[[str, Dict[str, Any]], None],
    ) -> List[Dict[str, Any]]:
        async def _one(call: Dict[str, Any]) -> Dict[str, Any]:
            call_name = call.get("name", "?")
            try:
                input_repr = json.dumps(call.get("input", {}), ensure_ascii=False)
            except (TypeError, ValueError):
                input_repr = str(call.get("input", {}))
            logger.info(
                "→ Tool call: %s(%s) [call_id=%s]",
                call_name,
                input_repr if len(input_repr) < 200 else input_repr[:200] + "…",
                call.get("call_id", "?"),
            )
            try:
                on_announced(call)
            except Exception as exc:
                logger.debug("on_announced a levé: %s", exc)
            try:
                result = await executor.call(
                    call_id=call["call_id"],
                    name=call["name"],
                    input_data=call["input"],
                )
            except asyncio.TimeoutError:
                result = {
                    "content": "[Timeout: no answer from the VS Code extension "
                    "within the time limit.]",
                    "is_error": True,
                }
            except Exception as exc:
                logger.exception("Erreur lors de l'exécution distante de %s", call_name)
                result = {"content": f"[Error during execution: {exc}]", "is_error": True}
            content_len = len(result.get("content", "")) if isinstance(result, dict) else 0
            logger.info(
                "← Tool result: %s [call_id=%s, is_error=%s, %d chars]",
                call_name,
                call.get("call_id", "?"),
                result.get("is_error", False) if isinstance(result, dict) else "?",
                content_len,
            )
            try:
                on_result(call["call_id"], result)
            except Exception as exc:
                logger.debug("on_result a levé: %s", exc)
            return result

        return await asyncio.gather(*(_one(c) for c in calls))

    # ------------------------------------------------------------------
    # Formattage des résultats à réinjecter dans le contexte du LLM
    # ------------------------------------------------------------------

    @staticmethod
    def _format_tool_results(
        calls: List[Dict[str, Any]],
        results: List[Dict[str, Any]],
    ) -> str:
        chunks: List[str] = []
        for call, result in zip(calls, results):
            content = result.get("content", "")
            if not isinstance(content, str):
                try:
                    content = json.dumps(content, ensure_ascii=False)
                except Exception:
                    content = str(content)
            # Texte venu du projet ou d'une commande : cité s'il contient une balise de
            # contrôle du modèle (la carte de l'outil montre l'original). « quoted » :
            # déjà fait par l'outil, sur le PC
            if not result.get("quoted"):
                content = _quoted_result(content)
            tag = "tool_error" if result.get("is_error") else "tool_result"
            chunks.append(
                f'<{tag} call_id="{call["call_id"]}" name="{call["name"]}">\n'
                f"{content}\n"
                f"</{tag}>"
            )
        return "\n\n".join(chunks)


__all__ = [
    "AGENT_TOOLS",
    "MEMORY_TOOLS",
    "AgenticExecutor",
    "RemoteToolExecutor",
    "build_system_prompt",
    "parse_tool_blocks",
    "parse_tool_calls",
    "strip_tool_use_for_display",
]
