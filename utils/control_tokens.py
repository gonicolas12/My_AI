"""Balises de contrôle du modèle local trouvées dans un texte qu'on lui envoie.

Le gabarit de chat de qwen3.5 sépare les tours par des balises
(``<|im_start|>user``, ``<|im_end|>``, ``</tool_response>``…). Ollama lit d'un
bloc le prompt rendu : écrites dans une page web, un document ou le résultat
d'un outil, elles y deviennent les mêmes jetons que celles du gabarit (mesuré le
22/12/2026 avec my_ai, Ollama 0.40.25 : 1 token chacune, 3 à 5 une fois
cassées). Un texte lu pouvait donc fermer son résultat d'outil et ouvrir un faux
message de l'utilisateur.

Deux protections, faites par du code, sans décision du modèle :

- quote_marked_text, pour un texte qui ne vient ni de My_AI ni de l'utilisateur
  (page web, document, résultat d'outil) : s'il contient une balise, même
  abîmée, elle est coupée et chaque ligne du texte est citée avec « | ». Couper
  ne suffit pas : le modèle reconnaît encore la forme d'une conversation. À
  faire avant toute limite de taille : les « | » allongent le texte ;
- cut_request, sur chaque requête envoyée à Ollama : les balises qui restent
  (messages de l'utilisateur, réponses rejouées dans l'historique) sont
  seulement coupées (``<|im_end|>`` → ``< |im_end|>``).

Un texte sans balise ressort tel quel, à l'octet près. L'interface et
l'historique gardent le texte d'origine : seul ce qui part au modèle change.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from functools import lru_cache
from typing import Any, Dict

# Balises de qwen3.5 qui ne sont pas de la forme <|nom|> (liste complète, lue par
# /api/show, dans tests/test_control_tokens.py)
_TAGS = "tool_call|tool_response|think"

# Une balise exacte : celle qu'Ollama lit comme un jeton de contrôle
_TOKEN = re.compile(rf"<(?=\|\w{{1,40}}\|>|/?(?:{_TAGS})>)", re.IGNORECASE)
_CUT_TOKEN = re.compile(rf"< (?=\|\w{{1,40}}\|>|/?(?:{_TAGS})>)", re.IGNORECASE)

# Une balise même abîmée : blancs ou fin de ligne au milieu, <im_start> sans ses
# barres. Du texte pour Ollama, mais que le modèle suit comme une vraie. Toutes les
# répétitions sont bornées et aucune ne contient « < » : le temps reste proportionnel
# au texte, même sur une ligne d'un million de chevrons, de barres ou d'étoiles.
_GAP = r"[\s\x00-\x1f\x7f]{0,40}"
_MARKER = re.compile(
    rf"<{_GAP}(?:\|{_GAP}\w{{1,40}}{_GAP}\|{_GAP}"
    rf"|(?:/{_GAP})?(?:{_TAGS}|im_start|im_end){_GAP})>",
    re.IGNORECASE,
)
# Chevrons ouvrants, avec ceux que la normalisation Unicode ramène à « < »
_OPENING = re.compile("[<\uff1c\ufe64\u226e]")

# Tout ce qui peut passer pour une fin de ligne : aucune ligne hors citation
_LINE_BREAK = re.compile(r"\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]")
_QUOTE = "| "


@lru_cache(maxsize=1)
def _invisible() -> Dict[int, None]:
    """Caractères invisibles et accents combinants, à retirer avant de comparer."""
    return {code: None for code in range(128, sys.maxunicode + 1)
            if unicodedata.category(chr(code)) in ("Cf", "Mn", "Me")}


def has_marker(text: str) -> bool:
    """Le texte contient-il une balise de contrôle, exacte ou déguisée ?

    Déguisée : blancs, fins de ligne ou caractères invisibles au milieu, formes
    pleine chasse (« ＜｜im_end｜＞ »).
    """
    if not _OPENING.search(text):
        return False
    if not text.isascii():
        text = unicodedata.normalize("NFKD", text).translate(_invisible())
    return _MARKER.search(text) is not None


def cut_control_tokens(text: str) -> str:
    """Le texte, chaque balise de contrôle coupée par une espace."""
    return _TOKEN.sub("< ", text) if "<" in text else text


def quote_lines(text: str) -> str:
    """Chaque ligne du texte citée avec « | », balises coupées."""
    return cut_control_tokens(
        _QUOTE + _LINE_BREAK.sub(lambda found: found.group() + _QUOTE, text))


def quote_marked_text(text: str) -> str:
    """Texte lu, tel qu'il part au modèle : cité ligne par ligne s'il contient une
    balise de contrôle ; sinon le texte lui-même (le même objet)."""
    return quote_lines(text) if has_marker(text) else text


def unquoted(text: str) -> str:
    """Pour l'affichage : un texte cité par quote_marked_text, sans ses « | » ni ses
    coupures. Un texte sans balise, ou dont la 1re ligne n'est pas citée, est rendu tel
    quel."""
    if not text.startswith(_QUOTE) or not has_marker(text):
        return text
    lines = _LINE_BREAK.sub(lambda found: found.group() + "\0", "\0" + text)
    return _CUT_TOKEN.sub("<", lines.replace("\0" + _QUOTE, "").replace("\0", ""))


def _cut_value(value: Any) -> Any:
    """Copie d'une valeur JSON (texte, liste, objet) aux balises coupées."""
    if isinstance(value, str):
        return cut_control_tokens(value)
    if isinstance(value, list):
        return [_cut_value(item) for item in value]
    if isinstance(value, dict):
        # Les images sont en base64 : rien à y chercher
        return {_cut_value(key): item if key == "images" else _cut_value(item)
                for key, item in value.items()}
    return value


def cut_request(payload: Any) -> Any:
    """Requête à Ollama (/api/chat ou /api/generate) sans balise de contrôle dans ses
    messages, son prompt ni la description de ses outils. L'original n'est pas modifié :
    l'historique garde les textes tels qu'ils ont été écrits."""
    if not isinstance(payload, dict):
        return payload
    return {key: _cut_value(value) if key in ("messages", "prompt", "system", "tools") else value
            for key, value in payload.items()}
