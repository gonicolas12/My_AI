"""Contenu d'un dossier pour le modèle : noms, tailles et dates.

L'outil ``list_directory`` rendait des chemins seuls, les 100 premiers de l'ordre
alphabétique, sous-dossiers compris. À « qu'est-ce qu'il y a eu dans mon dossier
Téléchargements aujourd'hui ? », le modèle n'avait aucune date : il présentait
ces chemins, anciens, comme ceux du jour.

Chaque élément porte ici sa date de création et de modification, le plus récent
en premier (une liste coupée perd donc les plus anciens), et ``period`` laisse
le calcul des dates et le filtre à l'outil plutôt qu'au modèle : « today »,
« last_week », « 2026-11 »…
"""

from __future__ import annotations

import fnmatch
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple

__all__ = ["MAX_ENTRIES", "describe_directory", "describe_file", "parse_period"]

# Au-delà, les plus anciens ne sont plus affichés
MAX_ENTRIES = 100

# Fichiers que l'Explorateur ne montre pas
_HIDDEN_NAMES = {"desktop.ini", "thumbs.db"}

# Période : (premier jour, dernier jour), bornes comprises ; None = sans borne
Period = Tuple[Optional[date], Optional[date]]

_MONTHS = {
    name: number
    for number, names in enumerate((
        ("janvier", "january", "jan"), ("fevrier", "february", "feb"), ("mars", "march"),
        ("avril", "april", "apr"), ("mai", "may"), ("juin", "june"), ("juillet", "july"),
        ("aout", "august", "aug"), ("septembre", "september", "sep", "sept"),
        ("octobre", "october", "oct"), ("novembre", "november", "nov"),
        ("decembre", "december", "dec"),
    ), start=1)
    for name in names
}
_MONTH_NAMES = "|".join(sorted(_MONTHS, key=len, reverse=True))
# Un jour, avec ou sans année : 2026-11-20, 20/11/2026, 20 novembre, november 20,
# 20/11, 11-20. Sans année, le modèle n'a pas à la deviner (il écrivait 2024).
_DATE_RE = re.compile(
    r"(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})"
    r"|(?P<fd>\d{1,2})/(?P<fm>\d{1,2})/(?P<fy>\d{4})"
    rf"|(?P<nd>\d{{1,2}})(?:er)? (?P<nm>{_MONTH_NAMES})\b\.?(?: (?P<ny>\d{{4}}))?"
    rf"|\b(?P<em>{_MONTH_NAMES})\.? (?P<ed>\d{{1,2}})(?:st|nd|rd|th)?(?!\d)(?:,? (?P<ey>\d{{4}}))?"
    r"|(?<![\d/])(?P<sd>\d{1,2})/(?P<sm>\d{1,2})(?![\d/])"
    r"|(?<![\d-])(?P<im>\d{1,2})-(?P<id>\d{1,2})(?![\d-])"
)
_YEAR_MONTH_RE = re.compile(r"(\d{4})-(\d{1,2})")
# « since 20/11 », « depuis septembre » ; « before 2026-01-01 », « jusqu'au 15/11 »
_SINCE_RE = re.compile(r"(?:since|depuis|from|after|apres|a partir d[eu]|>=?) ?(.+)")
_UNTIL_RE = re.compile(r"(?:before|avant|until|jusqu'(?:a|au|en)|<=?) ?(.+)")
_RANGE_RE = re.compile(r" ?\.{2,} ?| (?:to|au|and|et|until|jusqu'au) | - ")
_LEADING_RE = re.compile(r"^(?:(?:du|le|la|les|from|between|entre|in|en|on|the|of|de)\b|l') ?")
_YEAR_RE = re.compile(r"(?:19|20)\d{2}")
# « 7d », « last 3 days », « les 3 derniers jours », « 2 semaines », « 6 mois »
_COUNT_FILLER_RE = re.compile(r"\b(?:the|last|past|les|ces|derniers?|dernieres?)\b")
_COUNT_RE = re.compile(r"(\d{1,4}) ?(d|j|days?|jours?|w|weeks?|semaines?|m|months?|mois)?")
_UNIT_DAYS = {"w": 7, "s": 7, "m": 30}
_MONTH_NAME_RE = re.compile(r"([a-z]+)\.?(?: (\d{4}))?")
_LAST_RE = re.compile(r"\b(?:last|previous|derniere?|precedente?|passee?)\b")


@dataclass
class _Entry:
    name: str
    is_dir: bool
    size: int
    created: Optional[datetime]
    modified: datetime

    @property
    def latest(self) -> datetime:
        """Dernière activité : création (arrivée dans le dossier) ou modification."""
        return max(self.created, self.modified) if self.created else self.modified

    def within(self, period: Period) -> bool:
        """Créé ou modifié pendant la période."""
        first, last = period
        return any(
            (first is None or moment.date() >= first) and (last is None or moment.date() <= last)
            for moment in (self.created, self.modified) if moment
        )


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower().replace("’", "'").replace("_", " "))
    return " ".join("".join(char for char in text if not unicodedata.combining(char)).split())


def _month(year: int, month: int) -> Period:
    following = date(year + month // 12, month % 12 + 1, 1)
    return date(year, month, 1), following - timedelta(days=1)


def _past(today: date, month: int, day: int) -> date:
    """Jour donné sans année : sa dernière occurrence, aujourd'hui compris."""
    candidate = date(today.year, month, day)
    return candidate if candidate <= today else date(today.year - 1, month, day)


def _dates(text: str, today: date) -> List[date]:
    found = []
    for match in _DATE_RE.finditer(text):
        part = match.groupdict()
        if part["y"]:
            found.append(date(int(part["y"]), int(part["m"]), int(part["d"])))
        elif part["fy"]:
            found.append(date(int(part["fy"]), int(part["fm"]), int(part["fd"])))
        elif part["nm"] or part["em"]:
            month = _MONTHS[part["nm"] or part["em"]]
            day, year = int(part["nd"] or part["ed"]), part["ny"] or part["ey"]
            found.append(date(int(year), month, day) if year else _past(today, month, day))
        elif part["sd"]:
            found.append(_past(today, int(part["sm"]), int(part["sd"])))
        else:
            found.append(_past(today, int(part["im"]), int(part["id"])))
    return found


def parse_period(value: object, today: date) -> Optional[Period]:
    """
    Premier et dernier jour demandés par ``period``, ou None sans filtre.

    Accepte « today », « yesterday », « week », « last_week », « month »,
    « last_month », « year », « last_year » (et leurs équivalents français), un
    nombre de jours (« 3d », « 3 derniers jours »), un jour (2026-11-20,
    20/11/2026, 20/11, « 20 novembre »), un mois (2026-11, « novembre »), une
    année (2025), une plage (« 2026-11-01..2026-11-15 », « 2026-09..2026-10 »)
    ou une borne (« since 20/11 », « depuis septembre », « avant 2026-01-01 »).
    Sans année, c'est l'occurrence la plus récente. Lève ValueError pour une
    valeur incomprise.
    """
    text = _plain(str(value or ""))
    if not text or text in ("none", "null", "all", "tout"):
        return None
    return _parse(text, today)


def _parse(text: str, today: date) -> Period:
    since = _SINCE_RE.fullmatch(text)
    if since:
        return _parse(since.group(1), today)[0], None
    until = _UNTIL_RE.fullmatch(text)
    if until:
        first, last = _parse(until.group(1), today)
        return None, last or first
    sides = _RANGE_RE.split(text, maxsplit=1)
    if len(sides) == 2 and any(sides):
        first = _single(sides[0], today)[0] if sides[0] else None
        last = _single(sides[1], today)[1] if sides[1] else None
        if first and last and first > last:     # bornes données à l'envers
            return _single(sides[1], today)[0], _single(sides[0], today)[1]
        return first, last
    return _single(text, today)


def _single(text: str, today: date) -> Period:
    """Une période sans borne ouverte ni plage : un mot-clé, un jour, un mois…"""
    previous = None
    while previous != text:
        previous, text = text, _LEADING_RE.sub("", text)
    last = bool(_LAST_RE.search(text))
    monday = today - timedelta(days=today.weekday())

    found = _dates(text, today)
    if len(found) >= 2:
        return min(found[:2]), max(found[:2])
    if found:
        return found[0], found[0]

    if text in ("today", "aujourd'hui", "aujourdhui", "day", "jour", "ce jour"):
        return today, today
    if text in ("yesterday", "hier"):
        return today - timedelta(days=1), today - timedelta(days=1)
    if re.search(r"\b(?:week|semaine)\b", text) and not re.search(r"\d", text):
        if last:
            return monday - timedelta(days=7), monday - timedelta(days=1)
        return monday, None
    if re.search(r"\b(?:month|mois)\b", text) and not re.search(r"\d", text):
        if last:
            return _month(today.year - (today.month == 1), (today.month - 2) % 12 + 1)
        return today.replace(day=1), None
    if re.search(r"\b(?:year|annee|an)\b", text) and not re.search(r"\d", text):
        if last:
            return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
        return date(today.year, 1, 1), None

    year_month = _YEAR_MONTH_RE.fullmatch(text)
    if year_month:
        return _month(int(year_month.group(1)), int(year_month.group(2)))
    if _YEAR_RE.fullmatch(text):
        return date(int(text), 1, 1), date(int(text), 12, 31)
    count = _COUNT_RE.fullmatch(" ".join(_COUNT_FILLER_RE.sub(" ", text).split()))
    if count:
        days = int(count.group(1)) * _UNIT_DAYS.get((count.group(2) or "d")[0], 1)
        return today - timedelta(days=days), None
    named = _MONTH_NAME_RE.fullmatch(text)
    if named and named.group(1) in _MONTHS:
        month = _MONTHS[named.group(1)]
        # « novembre », dit en mars : celui de l'an dernier
        year = int(named.group(2)) if named.group(2) else today.year - (month > today.month)
        return _month(year, month)
    raise ValueError(text)


def _created_at(path: str, stat: os.stat_result) -> Optional[float]:
    """Date de création de ``path``, quand le système la donne (Windows, macOS)."""
    del path    # lu par les tests, qui choisissent cette date
    birth = getattr(stat, "st_birthtime", None)
    if birth is None and sys.platform == "win32":
        birth = stat.st_ctime      # Python 3.11 : la création, sous Windows
    return birth


def _entry(path: str, name: str) -> Optional[_Entry]:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    created = _created_at(path, stat)
    return _Entry(
        name=name,
        is_dir=os.path.isdir(path),
        size=stat.st_size,
        created=datetime.fromtimestamp(created) if created else None,
        modified=datetime.fromtimestamp(stat.st_mtime),
    )


def _visible(name: str) -> bool:
    return not name.startswith(".") and name.lower() not in _HIDDEN_NAMES


def _entries(folder: str, pattern: str) -> List[_Entry]:
    """Contenu direct du dossier ; avec un filtre, ses sous-dossiers aussi."""
    found: List[_Entry] = []
    if pattern == "*":
        with os.scandir(folder) as scan:
            names = [item.name for item in scan]
        for name in names:
            if _visible(name):
                entry = _entry(os.path.join(folder, name), name)
                if entry:
                    found.append(entry)
        return found
    for root, dirs, files in os.walk(folder):
        dirs[:] = [name for name in dirs if _visible(name)]
        for name in dirs + files:
            if _visible(name) and fnmatch.fnmatch(name.lower(), pattern.lower()):
                full = os.path.join(root, name)
                entry = _entry(full, os.path.relpath(full, folder))
                if entry:
                    found.append(entry)
    return found


def _size(octets: int) -> str:
    if octets < 1024:
        return f"{octets} octets"
    value = float(octets)
    for unit in ("Ko", "Mo", "Go", "To"):
        value /= 1024
        if value < 1024 or unit == "To":
            break
    return f"{value:.0f} {unit}" if value >= 10 else f"{value:.1f} {unit}".replace(".", ",")


def _when(moment: datetime, today: date) -> str:
    days = (today - moment.date()).days
    if days == 0:
        return f"aujourd'hui à {moment:%H:%M}"
    if days == 1:
        return f"hier à {moment:%H:%M}"
    return f"le {moment:%d/%m/%Y} à {moment:%H:%M}"


def _details(entry: _Entry, today: date) -> Tuple[str, str]:
    """(« 342 Ko », « créé aujourd'hui à 09:12, modifié le 12/03/2026 à 14:30 »)."""
    kind = "dossier" if entry.is_dir else _size(entry.size)
    if entry.created and entry.created.date() != entry.modified.date():
        return kind, (f"créé {_when(entry.created, today)}, "
                      f"modifié {_when(entry.modified, today)}")
    return kind, _when(entry.latest, today)


def _line(entry: _Entry, today: date) -> str:
    kind, dates = _details(entry, today)
    return f"- {entry.name + (os.sep if entry.is_dir else '')} ({kind}) — {dates}"


def describe_file(path: str, now: Optional[datetime] = None) -> str:
    """Taille et dates d'un fichier ou d'un dossier, ou chaîne vide s'il est illisible."""
    entry = _entry(path, os.path.basename(path))
    if not entry:
        return ""
    return " — ".join(_details(entry, (now or datetime.now()).date()))


def _count(entries: List[_Entry]) -> str:
    folders = sum(entry.is_dir for entry in entries)
    files = len(entries) - folders
    parts = [f"{files} fichier{'s' if files > 1 else ''}"] if files else []
    if folders:
        parts.append(f"{folders} dossier{'s' if folders > 1 else ''}")
    return " et ".join(parts)


def _period_label(period: Period, today: date) -> str:
    first, last = period
    if last is None or last >= today:
        days = (today - first).days if first else None
        if days == 0:
            return f"aujourd'hui ({today:%d/%m/%Y})"
        if days == 1:
            return f"depuis hier ({first:%d/%m/%Y})"
        if first and days == today.weekday():
            # « cette semaine » : sans ce rappel, le modèle en inventait le début
            return f"cette semaine (depuis le lundi {first:%d/%m/%Y})"
        return f"depuis le {first:%d/%m/%Y}" if first else "jusqu'à aujourd'hui"
    if first is None:
        return f"jusqu'au {last:%d/%m/%Y}"
    if first == last:
        yesterday = "hier, " if (today - first).days == 1 else ""
        return f"{yesterday}le {first:%d/%m/%Y}"
    return f"du {first:%d/%m/%Y} au {last:%d/%m/%Y}"


def _outside(everything: List[_Entry], period: Period) -> str:
    """« Hors période : 5 plus récents, 27 plus anciens. » : ce que le filtre écarte."""
    last = period[1]
    left = [entry for entry in everything if not entry.within(period)]
    newer = sum(last is not None and entry.latest.date() > last for entry in left)
    older = len(left) - newer
    parts = [f"{newer} plus récent{'s' if newer > 1 else ''}"] if newer else []
    if older:
        parts.append(f"{older} plus ancien{'s' if older > 1 else ''}")
    return f" Hors période : {', '.join(parts)}." if parts else ""


def _recent_counts(entries: List[_Entry], today: date) -> str:
    """« Créés ou modifiés aujourd'hui : 3. Hier : 1. » : le compte, déjà fait."""
    counts: Tuple[int, int] = (
        sum(entry.latest.date() == today for entry in entries),
        sum((today - entry.latest.date()).days == 1 for entry in entries),
    )
    text = f" Créés ou modifiés aujourd'hui : {counts[0]}."
    if counts[1]:
        text += f" Hier : {counts[1]}."
    return text


def describe_directory(
    path: str = ".",
    pattern: str = "*",
    period: object = None,
    now: Optional[datetime] = None,
) -> str:
    """
    Contenu d'un dossier, le plus récent en premier, avec taille et dates.

    Args:
        path: dossier à lister (« ~ » et variables d'environnement acceptés)
        pattern: filtre sur les noms (« *.pdf ») ; avec un filtre, les
            sous-dossiers sont parcourus aussi
        period: ne garder que ce qui a été créé ou modifié pendant cette
            période (voir parse_period)
        now: l'instant présent (tests)
    """
    now = now or datetime.now()
    today = now.date()
    folder = os.path.expandvars(os.path.expanduser(str(path or ".")))
    pattern = str(pattern or "*").strip() or "*"
    if pattern == "*.*":
        pattern = "*"
    if not os.path.isdir(folder):
        return f"Erreur : dossier introuvable : {path}"

    note = ""
    try:
        wanted = parse_period(period, today)
    except (ValueError, OverflowError):
        wanted = None
        note = f"(Période « {period} » non comprise : tout est listé.)\n"

    try:
        everything = _entries(folder, pattern)
    except OSError as exc:
        return f"Erreur listage répertoire : {exc}"
    everything.sort(key=lambda entry: (-entry.latest.timestamp(), entry.name.lower()))
    filtered = "" if pattern == "*" else f" (filtre : {pattern})"
    shown_folder = os.path.abspath(folder)

    if not everything:
        return f"Aucun fichier trouvé dans {path} (pattern: {pattern})"

    kept: List[_Entry] = everything
    if wanted:
        kept = [entry for entry in everything if entry.within(wanted)]
        label = _period_label(wanted, today)
        outside = _outside(everything, wanted)
        if not kept:
            return (
                f"{note}Dossier {shown_folder}{filtered} : aucun élément créé ou modifié "
                f"{label}, sur {len(everything)} au total.{outside}\n"
                f"Le plus récent du dossier : {_line(everything[0], today)[2:]}"
            )
        header = (
            f"Dossier {shown_folder}{filtered} — créé ou modifié {label} : "
            f"{_count(kept)}, sur {len(everything)} éléments au total.{outside}"
        )
        recent = ""
    else:
        header = (
            f"Contenu de {shown_folder}{filtered} — {_count(kept)}, "
            "du plus récent au plus ancien."
        )
        recent = _recent_counts(everything, today)

    lines = [note + header, f"Date du jour : {today:%d/%m/%Y}.{recent}", ""]
    lines += [_line(entry, today) for entry in kept[:MAX_ENTRIES]]
    hidden = len(kept) - MAX_ENTRIES
    if hidden > 0:
        lines.append(
            f"({hidden} éléments plus anciens non affichés : précise pattern ou period "
            "pour les voir.)"
        )
    lines += ["", f"Chemin complet d'un élément : {os.path.join(shown_folder, '<nom>')}"]
    return "\n".join(lines)
