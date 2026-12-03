"""
Outils des serveurs MCP offerts au modèle, message par message (AIEngine._offered_tools).

my_ai lit au plus num_ctx tokens (32 768 par défaut) : prompt système, outils
intégrés, historique, contexte du tour, résultats d'outils et réponse s'y
partagent. Les outils de tous les serveurs MCP connectés y entraient à chaque
message ; ceux de Notion (77 outils, 251 000 caractères de définitions, aux
trois quarts leurs schémas de paramètres) n'y tiennent pas : Ollama refusait
toute la requête (HTTP 400 « the prompt is longer than the context length »),
et le repli sans outils inventait des pages (03/12/2026).

À chaque message :

- un serveur léger (ses définitions tiennent en LIGHT_SERVER_TOKENS) est offert
  en entier, comme avant : le modèle choisit lui-même s'il s'en sert (10 sur 10
  avec le serveur d'essai de 3 outils), et le début du prompt reste le même
  d'un message à l'autre (cache d'Ollama) ;
- un serveur lourd n'est offert en entier ou presque que si le message le nomme
  ou si la conversation vient de s'en servir : viennent alors ses outils
  d'entrée (« search », « fetch », convention de beaucoup de serveurs), ceux que
  la conversation a déjà appelés, puis les plus proches du message, nom du
  serveur retiré (il rapprochait tous ses outils), MAX_HEAVY_TOOLS au plus ;
- sans être nommé, un serveur lourd n'offre que ses outils en lecture seule qui
  répondent nettement à la demande (similarité ≥ le seuil « implicit »), trois
  au plus : la similarité seule ne sait pas dire si un message concerne un
  serveur (Notion, 03/12/2026 : 0,64 à 0,80 pour des messages qui le
  concernent sans le nommer, 0,53 à 0,77 pour des messages sans rapport, dont
  « Crée un document Word qui résume la réunion » à 0,77 sur
  create-meeting-note) ; en lecture seule, rien de sans rapport ne dépassait
  0,712, et la moitié des messages qui le concernaient passaient 0,75 ;
- le budget est une part du contexte (BUDGET_SHARE) pour l'ensemble des outils
  externes ; un outil plus gros que le budget n'est jamais offert ;
- un outil retiré dans le menu MCP (« Proposé à l'IA ») n'arrive pas jusqu'ici.

Similarité : le modèle d'embeddings de la mémoire (Granite multilingue : une
question en français retrouve une description anglaise), descriptions gardées
en cache ; sans lui, le recouvrement des mots.
"""

import json
import math
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

# Part du contexte du modèle pour les définitions des outils externes : le reste
# va au prompt système, aux outils intégrés, à l'historique, aux résultats
# d'outils (24 000 caractères au plus chacun) et à la réponse
BUDGET_SHARE = 0.25
DEFAULT_CONTEXT = 32768
# Serveur offert en entier à chaque message en deçà
LIGHT_SERVER_TOKENS = 3000
# Outils d'un serveur lourd offerts à un même message, au plus (sans être nommé : 3)
MAX_HEAVY_TOOLS = 6
MAX_IMPLICIT_TOOLS = 3
# Outils d'entrée d'un serveur (nom court, préfixe du serveur retiré)
ENTRY_TOOLS = ("search", "fetch")
# Caractères (JSON écrit comme Ollama) par token de my_ai, et coût fixe d'un
# outil dans le prompt. Mesurés le 03/12/2026 sur les 77 outils de Notion
# (prompt_eval_count d'une requête par outil) : 3,95 caractères par token en
# moyenne, 3,33 au moins ; avec 3,3 et 12, aucun outil n'est sous-estimé (total
# estimé 80 000 tokens pour 64 088 mesurés)
CHARS_PER_TOKEN = 3.3
TOOL_OVERHEAD = 12
# Mots qui ne désignent aucun serveur en particulier
_GENERIC_WORDS = {"mcp", "server", "serveur", "servers", "serveurs", "tools", "outils",
                  "the", "le", "la", "les", "de", "du", "des"}
_WORD_RE = re.compile(r"[a-z0-9]+")

Scorer = Callable[[str, Sequence[str]], List[float]]


def go_json(definition: Dict[str, Any]) -> str:
    """Le JSON d'une définition tel qu'Ollama l'écrit dans le prompt (Go échappe < > &)."""
    text = json.dumps(definition, ensure_ascii=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def estimate_tokens(definition: Dict[str, Any]) -> int:
    """Tokens qu'une définition d'outil coûte dans le prompt (estimation prudente)."""
    return TOOL_OVERHEAD + math.ceil(len(go_json(definition)) / CHARS_PER_TOKEN)


def budget_for(num_ctx: Optional[int]) -> int:
    """Tokens accordés aux outils externes pour un contexte de num_ctx tokens."""
    return int((num_ctx or DEFAULT_CONTEXT) * BUDGET_SHARE)


def normalize(text: str) -> str:
    """Minuscules sans accents, mots séparés par une espace."""
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return " ".join(_WORD_RE.findall(plain.lower()))


def aliases_of(*names: Optional[str]) -> Tuple[str, ...]:
    """Ce qui, dans un message, désigne un serveur : son nom (« brave_search » →
    « brave search »), le nom qu'il se donne, sans les mots génériques (« mcp »)."""
    found = []
    for name in names:
        words = [word for word in normalize(name or "").split() if word not in _GENERIC_WORDS]
        if words:
            found.append(" ".join(words))
    return tuple(dict.fromkeys(found))


def mentions(message: str, aliases: Iterable[str]) -> bool:
    """Le message nomme-t-il le serveur (mots entiers, accents et casse ignorés) ?"""
    padded = f" {normalize(message)} "
    return any(f" {alias} " in padded for alias in aliases if alias)


def without_words(message: str, aliases: Iterable[str]) -> str:
    """Le message sans les mots qui nomment le serveur, accents gardés (« Dans mon
    Notion, … » : « notion » rapprochait de la question chacun des 77 outils)."""
    words = list(re.finditer(r"\w+", message or ""))
    plain = [normalize(word.group(0)) for word in words]
    dropped = set()
    for alias in aliases:
        parts = alias.split()
        for start in range(len(plain) - len(parts) + 1):
            if parts and plain[start:start + len(parts)] == parts:
                dropped.update(range(start, start + len(parts)))
    if not dropped:
        return message
    pieces, last = [], 0
    for index, word in enumerate(words):
        if index in dropped:
            pieces.append(message[last:word.start()])
            last = word.end()
    pieces.append(message[last:])
    text = re.sub(r"\s+,", ",", re.sub(r"\s{2,}", " ", "".join(pieces))).strip()
    return text or message


def short_name(tool_name: str, server: str) -> str:
    """Nom d'un outil sans « serveur__ » ni le préfixe du serveur (notion-search → search)."""
    short = tool_name.split("__", 1)[-1]
    for prefix in (f"{server}-", f"{server}_"):
        if short.lower().startswith(prefix.lower()):
            return short[len(prefix):]
    return short


def tool_text(name: str, title: Optional[str], description: str) -> str:
    """Ce qui est comparé au message : nom, titre et début de la description."""
    words = name.replace("-", " ").replace("_", " ")
    head = (description or "").strip().split("\n\n", 1)[0][:500]
    return " · ".join(part for part in (words, title or "", head) if part)


def lexical_scores(query: str, texts: Sequence[str]) -> List[float]:
    """Recouvrement des mots (repli sans modèle d'embeddings), entre 0 et 1."""
    asked = {word for word in normalize(query).split() if len(word) > 2}
    scores = []
    for text in texts:
        words = {word for word in normalize(text).split() if len(word) > 2}
        shared = len(asked & words)
        scores.append(shared / math.sqrt(len(asked) * len(words)) if asked and words else 0.0)
    return scores


class LexicalScorer:  # pylint: disable=too-few-public-methods
    """Similarité par les mots, quand le modèle d'embeddings manque."""

    implicit = 0.5
    margin = 0.15

    def __call__(self, query: str, texts: Sequence[str]) -> List[float]:
        return lexical_scores(query, texts)


class EmbeddingScorer:
    """Similarité cosinus avec le modèle d'embeddings de la mémoire, chargé une fois
    par processus (core/embedding_engine.py) ; les descriptions sont gardées en cache.
    Sans modèle, le recouvrement des mots."""

    # Mesurés avec Granite le 03/12/2026 (31 messages, outils de Notion) : un outil
    # en lecture seule à implicit au moins vient sans que le serveur soit nommé ;
    # pour un serveur nommé, ses outils à moins de margin du meilleur
    implicit = 0.75
    margin = 0.08

    def __init__(self, engine: Any = None):
        self._engine = engine
        self._loaded = engine is not None
        self._vectors: Dict[str, Any] = {}
        self._lock = threading.Lock()
        self._fallback = LexicalScorer()

    def _model(self) -> Any:
        if not self._loaded:
            self._loaded = True
            try:
                # pylint: disable=import-outside-toplevel
                from core import embedding_engine

                self._engine = embedding_engine.engine_for(embedding_engine.configured_model())
            except Exception:  # pylint: disable=broad-except
                self._engine = None
        return self._engine

    def available(self) -> bool:
        """Le modèle d'embeddings sert-il (sinon : recouvrement des mots) ?"""
        return self._model() is not None

    def thresholds(self) -> Tuple[float, float]:
        """(implicit, margin) du calcul utilisé."""
        if self.available():
            return self.implicit, self.margin
        return self._fallback.implicit, self._fallback.margin

    def __call__(self, query: str, texts: Sequence[str]) -> List[float]:
        model = self._model()
        if model is None or not texts:
            return self._fallback(query, texts)
        # pylint: disable=import-outside-toplevel
        import numpy as np

        from core import embedding_engine

        with self._lock:
            missing = [text for text in dict.fromkeys(texts) if text not in self._vectors]
            if missing:
                vectors = np.asarray(embedding_engine.encode_documents(model, missing), dtype="float32")
                for text, vector in zip(missing, vectors):
                    self._vectors[text] = vector / (np.linalg.norm(vector) or 1.0)
            known = [self._vectors[text] for text in texts]
        asked = np.asarray(embedding_engine.encode_queries(model, [query]), dtype="float32")[0]
        asked = asked / (np.linalg.norm(asked) or 1.0)
        return [float(np.dot(asked, vector)) for vector in known]


@dataclass
class RoutedTool:
    """Un outil externe vu par la sélection."""
    name: str                   # serveur__outil
    text: str                   # tool_text : ce qui est comparé au message
    weight: int                 # tokens estimés de sa définition
    definition: Dict[str, Any]  # format Ollama
    read_only: Optional[bool] = None


@dataclass
class RoutedServer:
    """Un serveur connecté, ses outils proposés à l'IA, dans l'ordre du serveur."""
    name: str
    aliases: Tuple[str, ...]
    tools: List[RoutedTool]

    @property
    def weight(self) -> int:
        """Tokens de toutes ses définitions."""
        return sum(tool.weight for tool in self.tools)


@dataclass
class Routing:
    """Ce qui est offert au modèle pour un message."""
    tools: List[Dict[str, Any]] = field(default_factory=list)
    # serveur → outils offerts (noms sans préfixe), dans l'ordre du serveur
    offered: Dict[str, List[str]] = field(default_factory=dict)
    # serveurs lourds offerts à ce message : nommés (ou actifs dans la conversation),
    # ou par quelques outils en lecture seule très proches de la demande
    heavy: List[str] = field(default_factory=list)
    named: List[str] = field(default_factory=list)
    # serveurs non offerts : lourds sans rapport, ou plus de place
    skipped: List[str] = field(default_factory=list)
    # serveurs offerts en partie faute de place (outils proches restés dehors)
    trimmed: List[str] = field(default_factory=list)

    def summary(self) -> str:
        """Une ligne pour le journal."""
        parts = [f"{name} ({len(tools)})" for name, tools in self.offered.items()]
        line = "offerts : " + (", ".join(parts) or "aucun")
        if self.skipped:
            line += " ; non offerts : " + ", ".join(self.skipped)
        return line


def route(message: str, servers: Sequence[RoutedServer], budget: int,
          sticky: Iterable[str] = (), scorer: Optional[Scorer] = None,
          light_only: bool = False, recent_tools: Iterable[str] = ()) -> Routing:
    """Outils externes offerts au modèle pour ce message.

    Args:
        message: le message de l'utilisateur
        servers: serveurs connectés, outils proposés à l'IA seulement
        budget: tokens accordés à l'ensemble des définitions (budget_for)
        sticky: serveurs dont la conversation vient de se servir : offerts comme
            s'ils étaient nommés
        scorer: similarité (message, textes) → scores ; EmbeddingScorer par défaut
        light_only: les serveurs légers seulement (lecture d'avance du prompt)
        recent_tools: outils (serveur__outil) que la conversation vient
            d'appeler : offerts d'abord, s'ils tiennent
    """
    routing = Routing()
    sticky = set(sticky)
    recent = set(recent_tools)
    left = budget
    heavy: List[Tuple[RoutedServer, List[RoutedTool]]] = []
    for server in servers:
        fitting = [tool for tool in server.tools if tool.weight <= budget]
        weight = sum(tool.weight for tool in fitting)
        if not fitting:
            continue
        if weight <= LIGHT_SERVER_TOKENS:
            if weight > left:
                routing.skipped.append(server.name)
                continue
            left -= weight
            routing.offered[server.name] = [_short(tool.name) for tool in fitting]
            routing.tools.extend(tool.definition for tool in fitting)
        else:
            heavy.append((server, fitting))
    if light_only or not heavy:
        routing.skipped.extend(server.name for server, _tools in heavy)
        return routing
    score = scorer or EmbeddingScorer()
    implicit, margin = _thresholds(score)
    for server, fitting in heavy:
        named = server.name in sticky or mentions(message, server.aliases)
        query = without_words(message, server.aliases) if named else message
        scores = score(query, [tool.text for tool in fitting])
        ranked = sorted(range(len(fitting)), key=lambda index: scores[index], reverse=True)
        if named:
            best = scores[ranked[0]] if ranked else 0.0
            entry = [index for index in range(len(fitting))
                     if short_name(fitting[index].name, server.name).lower() in ENTRY_TOOLS]
            used = [index for index in ranked if fitting[index].name in recent]
            close = [index for index in ranked if scores[index] >= best - margin]
            picks, limit = list(dict.fromkeys(used + entry + close)), MAX_HEAVY_TOOLS
        else:
            picks = [index for index in ranked
                     if fitting[index].read_only and scores[index] >= implicit]
            limit = MAX_IMPLICIT_TOOLS
        chosen: List[int] = []
        for index in picks:
            if len(chosen) >= limit:
                break
            if fitting[index].weight <= left:
                chosen.append(index)
                left -= fitting[index].weight
            else:
                routing.trimmed.append(server.name)
        if not chosen:
            routing.skipped.append(server.name)
            continue
        kept = [fitting[index] for index in sorted(chosen)]  # ordre du serveur : prompt stable
        routing.heavy.append(server.name)
        if named:
            routing.named.append(server.name)
        routing.offered[server.name] = [_short(tool.name) for tool in kept]
        routing.tools.extend(tool.definition for tool in kept)
    routing.trimmed = list(dict.fromkeys(routing.trimmed))
    return routing


def _short(name: str) -> str:
    return name.split("__", 1)[-1]


def _thresholds(scorer: Any) -> Tuple[float, float]:
    """(implicit, margin) d'un calcul de similarité ; ceux de Granite par défaut."""
    thresholds = getattr(scorer, "thresholds", None)
    if callable(thresholds):
        return thresholds()
    return (getattr(scorer, "implicit", EmbeddingScorer.implicit),
            getattr(scorer, "margin", EmbeddingScorer.margin))
