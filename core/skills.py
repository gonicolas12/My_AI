"""
Skills de My_AI : savoir-faire réutilisables, au format SKILL.md des Agent Skills

Un skill est un dossier data/skills/<nom>/ : son SKILL.md commence par un
en-tête YAML (name, description ; les autres champs, license, metadata,
allowed-tools…, sont gardés tels quels), puis viennent ses instructions en
Markdown. D'autres fichiers peuvent l'accompagner (références, modèles,
scripts), joints à la création, ajoutés ou retirés ensuite (add_files,
add_paths, remove_files) : le modèle les lit (read_file, documents compris),
My_AI n'exécute pas les scripts. C'est le format de la norme ouverte
agentskills.io : un skill exporté en .zip s'importe ailleurs, et un skill fait
ailleurs s'importe ici (.md seul, ou .zip / .skill qui contient un SKILL.md, un
ou plusieurs).

Le dossier fait foi : un skill copié à la main dans data/skills/ apparaît au
listage suivant. À côté, data/skills/.skills.json garde ce que SKILL.md ne dit
pas : identifiant stable (la carte d'une réponse retrouve un skill renommé
depuis), activé ou non, dates, origine (fenêtre, import, chat, Code).

Nom d'un skill (norme Agent Skills) : 64 caractères au plus, lettres
minuscules, chiffres et tirets, ni au début ni à la fin, jamais deux de suite ;
c'est aussi le nom de son dossier. Les accents des lettres latines tombent
(« Rédaction » → « redaction »), les autres écritures restent (« メール作成 »).
Description : 1 024 caractères au plus, c'est elle qui dit au modèle quand
s'en servir.

Le modèle ne voit que le nom et la description des skills activés ; il en lit
les instructions quand une demande y correspond (core/skill_tools.py) : la
divulgation progressive.

Avant chaque modification du modèle (update_skill, après l'accord de
l'utilisateur), le skill tel qu'il était est gardé dans
data/skills/.history/<identifiant>/ (keep_previous) : le panneau le remet
(restore_previous), et garde à son tour la version qu'il remplace.

Thread-safe : la fenêtre, le Relay et la conversation Code s'en servent depuis
leurs fils.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import threading
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import yaml

from core.i18n import tr
from utils.logger import setup_logger
from utils.text_fold import fold

logger = setup_logger("skills")

# Dossier des skills (relatif au dossier de My_AI, comme data/prompt_templates.json)
SKILLS_DIR = Path("data") / "skills"
# Ce que SKILL.md ne dit pas : identifiants, activé, dates, origine
STATE_FILE = ".skills.json"
SKILL_FILE = "SKILL.md"
# Version d'un skill d'avant la dernière modification du modèle : son dossier copié dans
# .history/<identifiant>/ (dossier caché, que la liste ignore), et <identifiant>.json
# (son nom d'alors, la date, d'où venait la modification)
HISTORY_DIR = ".history"
# Fichiers d'un skill que l'utilisateur a validés avant d'en lancer un script
# (core/skill_scripts.py) : .approved/<identifiant>.json, leurs empreintes SHA-256 et
# le texte des scripts tels qu'il les a vus
APPROVALS_DIR = ".approved"
# Export sans dialogue du système (navigateur) : à côté des exports de conversation
EXPORT_DIR = Path("outputs") / "exports" / "skills"

NAME_MAX = 64
DESCRIPTION_MAX = 1024
INSTRUCTIONS_MAX = 200_000
# Fichiers d'un skill importé : taille de chacun, de l'ensemble, nombre
FILE_MAX = 10 * 1024 * 1024
TOTAL_MAX = 50 * 1024 * 1024
FILES_MAX = 500
# Texte rendu au modèle par une lecture (instructions ou fichier du skill)
MODEL_TEXT_MAX = 24_000

EXPORT_FORMATS = ("zip", "skill", "md")
IMPORT_SUFFIXES = (".md", ".markdown", ".zip", ".skill")
ORIGINS = ("manual", "import", "chat", "code")

# Ce que les archives de macOS et Windows ajoutent sans le vouloir
_IGNORED_PARTS = frozenset({"__macosx", ".ds_store", "thumbs.db", "desktop.ini"})
_CONFLICT_CHOICES = ("ask", "replace", "keep")

_TEXT_SUFFIXES = frozenset({
    ".md", ".markdown", ".txt", ".rst", ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".json",
    ".yaml", ".yml", ".toml", ".ini", ".cfg", ".csv", ".tsv", ".html", ".htm", ".css",
    ".xml", ".svg", ".sh", ".bash", ".ps1", ".bat", ".sql", ".r", ".rb", ".php", ".java",
    ".kt", ".go", ".rs", ".c", ".h", ".cpp", ".hpp", ".cs", ".lua", ".swift", ".dart",
    ".tex", ".log", ".env", ".gitignore", ".jinja", ".j2", ".tmpl", ".template",
})
# Documents dont le texte s'extrait (processors/attachments.py, OCR des PDF scannés compris)
DOCUMENT_SUFFIXES = frozenset({".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".potx"})
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico",
                            ".tif", ".tiff", ".avif"})
# Scripts : My_AI ne les exécute pas (le modèle n'a aucun outil pour cela)
SCRIPT_SUFFIXES = frozenset({".py", ".sh", ".bash", ".ps1", ".bat", ".cmd"})


def file_kind(relative: str) -> str:
    """Nature d'un fichier de skill, pour le modèle : « text », « document » (PDF,
    Word, Excel, PowerPoint : texte extrait), « script » (rangé dans scripts/, ou
    script à la racine du skill), « image », ou « other » (format inconnu : texte
    s'il n'a pas d'octet nul, Skill.is_text)."""
    path = PurePosixPath(str(relative).replace("\\", "/"))
    suffix = path.suffix.lower()
    parts = path.parts
    if suffix in DOCUMENT_SUFFIXES:
        return "document"
    if suffix in IMAGE_SUFFIXES:
        return "image"
    if (len(parts) > 1 and parts[0].lower() == "scripts") or (
            len(parts) == 1 and suffix in SCRIPT_SUFFIXES):
        return "script"
    if suffix in _TEXT_SUFFIXES or not suffix:
        return "text"
    return "other"


# ── Erreurs ──────────────────────────────────────────────────────────────────


class SkillError(Exception):
    """Action refusée : message pour l'utilisateur (langue de l'interface) et
    pour le modèle (en anglais, comme toutes ses consignes)."""

    def __init__(self, key: str, **params: Any):
        self.key = key
        self.params = params
        super().__init__(tr(key, **params))

    def for_model(self) -> str:
        """Le message, en anglais : pour le résultat d'un outil du modèle."""
        return tr(self.key, _lang="en", **self.params)


class SkillNotFound(SkillError):
    """Aucun skill ne porte ce nom (ni cet identifiant)."""

    def __init__(self, ref: str, known: Sequence[str] = ()):
        self.ref = ref
        if known:
            super().__init__("skills.error.notFoundKnown", name=ref,
                             known=", ".join(known[:20]))
        else:
            super().__init__("skills.error.notFound", name=ref)


class SkillConflict(SkillError):
    """Import : des skills portent déjà ces noms ; la fenêtre demande quoi faire."""

    def __init__(self, names: Sequence[str]):
        self.names = list(names)
        super().__init__("skills.error.conflict", names=", ".join(self.names),
                         count=len(self.names))


# ── Noms ─────────────────────────────────────────────────────────────────────


def slugify(text: Any) -> str:
    """Nom de skill tiré d'un texte : minuscules, chiffres et tirets.

    « Rédaction de mails » → « redaction-de-mails » : les accents des lettres
    latines tombent (comme le veut la norme), les autres
    écritures restent telles quelles (« メール作成 », « написание-писем »).
    """
    chars: List[str] = []
    base = ""
    for char in unicodedata.normalize("NFKD", str(text or "")):
        if unicodedata.combining(char) and base.isascii():
            continue  # accent d'une lettre latine
        chars.append(char)
        if not unicodedata.combining(char):
            base = char
    folded = unicodedata.normalize("NFC", "".join(chars)).lower()
    slug = "".join(char if char.isalnum() else "-" for char in folded)
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    if len(slug) > NAME_MAX:
        slug = slug[:NAME_MAX].rstrip("-")
    return slug


def is_valid_name(name: str) -> bool:
    """Nom conforme à la norme : déjà sous sa forme de slug."""
    return bool(name) and len(name) <= NAME_MAX and slugify(name) == name


def _loose_key(text: str) -> str:
    """Forme de comparaison d'un nom : « Rédaction mail » = « redaction-mail »."""
    return re.sub(r"[\s_-]+", "-", fold(str(text or "")).strip()).strip("-")


# ── SKILL.md ─────────────────────────────────────────────────────────────────


def split_frontmatter(text: str) -> Tuple[Optional[str], str]:
    """En-tête YAML (entre deux lignes « --- », en tête du fichier) et corps.

    Sans en-tête : (None, texte entier).
    """
    text = (text or "").lstrip("﻿")
    lines = text.splitlines(keepends=True)
    start = 0
    while start < len(lines) and not lines[start].strip():
        start += 1
    if start >= len(lines) or lines[start].strip() != "---":
        return None, text
    for index in range(start + 1, len(lines)):
        if lines[index].strip() in ("---", "..."):
            return "".join(lines[start + 1:index]), "".join(lines[index + 1:])
    return None, text


_LOOSE_KEY_RE = re.compile(r"^([A-Za-z_][\w.-]*)\s*:\s?(.*)$")


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _loose_frontmatter(block: str) -> Dict[str, Any]:
    """En-tête que YAML refuse (« description: À utiliser quand : … », deux-points
    non protégés, courant dans les skills écrits à la main) : une clé par ligne
    en début de ligne, les lignes en retrait la continuent."""
    data: Dict[str, Any] = {}
    key: Optional[str] = None
    for line in block.splitlines():
        match = _LOOSE_KEY_RE.match(line)
        if match and not line[:1].isspace():
            key = match.group(1)
            value = match.group(2).strip()
            data[key] = "" if value in (">", "|", ">-", "|-", ">+", "|+") else _unquote(value)
        elif key is not None and line.strip():
            previous = str(data.get(key) or "")
            data[key] = f"{previous} {line.strip()}".strip()
    return data


def parse_frontmatter(block: Optional[str]) -> Dict[str, Any]:
    """Champs de l'en-tête (dictionnaire vide s'il n'y en a pas)."""
    if not block or not block.strip():
        return {}
    try:
        data = yaml.safe_load(block)
    except yaml.YAMLError:
        data = _loose_frontmatter(block)
    return data if isinstance(data, dict) else {}


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        return " ".join(_as_text(item) for item in value).strip()
    return str(value).strip()


def render_skill_md(name: str, description: str, instructions: str,
                    meta: Optional[Dict[str, Any]] = None) -> str:
    """SKILL.md : en-tête YAML (name, description, puis les autres champs tels
    quels), une ligne vide, les instructions."""
    header: Dict[str, Any] = {"name": name, "description": description}
    for key, value in (meta or {}).items():
        if key not in ("name", "description"):
            header[key] = value
    yaml_text = yaml.safe_dump(header, allow_unicode=True, sort_keys=False,
                               default_flow_style=False, width=100_000)
    body = (instructions or "").strip()
    return f"---\n{yaml_text}---\n\n{body}\n" if body else f"---\n{yaml_text}---\n"


def _first_heading(body: str) -> str:
    for line in body.splitlines():
        match = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        if match:
            return match.group(1).strip()
    return ""


def _first_paragraph(body: str) -> str:
    """Premier paragraphe de texte (ni titre, ni code, ni liste), pour une description."""
    lines: List[str] = []
    fenced = False
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            fenced = not fenced
            if lines:
                break
            continue
        if fenced:
            continue
        if not stripped:
            if lines:
                break
            continue
        if stripped.startswith(("#", "|", ">", "<", "---")):
            if lines:
                break
            continue
        lines.append(re.sub(r"^[-*+]\s+", "", stripped))
    text = " ".join(lines)
    if len(text) > DESCRIPTION_MAX:
        text = text[:DESCRIPTION_MAX - 1].rsplit(" ", 1)[0] + "…"
    return text


# ── Brouillons (avant enregistrement) ────────────────────────────────────────


@dataclass
class SkillDraft:
    """Skill lu d'un fichier ou saisi, pas encore enregistré."""

    name: str
    description: str
    instructions: str
    meta: Dict[str, Any] = field(default_factory=dict)
    # Autres fichiers du skill : chemin relatif (« / ») → contenu
    files: Dict[str, bytes] = field(default_factory=dict)
    # D'où il vient (messages d'erreur)
    source: str = ""


def draft_from_markdown(text: str, fallback_name: str = "", source: str = "") -> SkillDraft:
    """Brouillon d'un SKILL.md (ou d'un .md quelconque).

    Sans en-tête, ou sans nom ou description dedans : le nom vient du premier
    titre (sinon du nom du fichier), la description du premier paragraphe.
    Fins de ligne de Windows ou du vieux Mac : celles de SKILL.md (« \\n »).
    """
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    block, body = split_frontmatter(text)
    meta = parse_frontmatter(block)
    name = _as_text(meta.pop("name", ""))
    description = _as_text(meta.pop("description", ""))
    if not name:
        name = _first_heading(body) or fallback_name
    if not description:
        description = _first_paragraph(body)
    return SkillDraft(name=name, description=description, instructions=body.strip(),
                      meta=meta, source=source)


def _safe_relative(path: str) -> Optional[str]:
    """Chemin relatif sûr d'un fichier d'archive (« / »), ou None : absolu,
    « .. », lecteur Windows, fichier système ignoré."""
    parts = [part for part in str(path).replace("\\", "/").split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return None
    if re.match(r"^[A-Za-z]:$", parts[0]) or str(path).startswith(("/", "\\")):
        return None
    if any(part.lower() in _IGNORED_PARTS or part.startswith("._") for part in parts):
        return None
    return "/".join(parts)


_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


def _decode(data: bytes) -> str:
    if data[:2] in _UTF16_BOMS:  # « Texte Unicode » d'Excel ou du Bloc-notes
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _is_binary(data: bytes) -> bool:
    """Contenu binaire : un octet nul dans les 4 premiers Ko (hors texte UTF-16)."""
    return data[:2] not in _UTF16_BOMS and b"\x00" in data[:4096]


def _check_sizes(sizes: Iterable[int], source: str) -> None:
    count = 0
    total = 0
    for size in sizes:
        count += 1
        total += size
        if size > FILE_MAX:
            raise SkillError("skills.error.fileTooBig", source=source,
                             size=FILE_MAX // (1024 * 1024))
    if count > FILES_MAX:
        raise SkillError("skills.error.tooManyFiles", source=source, limit=FILES_MAX)
    if total > TOTAL_MAX:
        raise SkillError("skills.error.tooBig", source=source, size=TOTAL_MAX // (1024 * 1024))


def drafts_from_zip(data: bytes, source: str) -> List[SkillDraft]:
    """Skills d'une archive .zip ou .skill : un par SKILL.md qu'elle contient,
    avec les fichiers de son dossier (pas ceux d'un skill rangé plus bas)."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise SkillError("skills.error.badArchive", source=source) from exc
    with archive:
        members: Dict[str, zipfile.ZipInfo] = {}
        for info in archive.infolist():
            if info.is_dir():
                continue
            relative = _safe_relative(info.filename)
            if relative is not None:
                members[relative] = info
        _check_sizes((info.file_size for info in members.values()), source)
        roots = sorted(
            (path.rsplit("/", 1)[0] if "/" in path else "" for path in members
             if path.rsplit("/", 1)[-1].lower() == SKILL_FILE.lower()),
            key=lambda root: (root.count("/"), root),
        )
        if not roots:
            raise SkillError("skills.error.noSkillFile", source=source)
        drafts = []
        for root in roots:
            prefix = f"{root}/" if root else ""
            deeper = [other for other in roots if other != root
                      and (not root or other.startswith(prefix))]
            skill_md = next(path for path in members
                            if path.startswith(prefix) and "/" not in path[len(prefix):]
                            and path[len(prefix):].lower() == SKILL_FILE.lower())
            folder_name = root.rsplit("/", 1)[-1] if root else Path(source).stem
            draft = draft_from_markdown(_decode(archive.read(members[skill_md])),
                                        fallback_name=folder_name, source=source)
            for path, info in members.items():
                if path == skill_md or not path.startswith(prefix):
                    continue
                if any(path.startswith(f"{other}/") for other in deeper):
                    continue
                draft.files[path[len(prefix):]] = archive.read(info)
            drafts.append(draft)
        return drafts


def drafts_from_folder(folder: Path) -> List[SkillDraft]:
    """Skills d'un dossier : lui-même s'il a un SKILL.md, sinon ses sous-dossiers qui en ont un."""
    skill_md = _skill_file_in(folder)
    if skill_md is not None:
        files = {}
        sizes = []
        for path in sorted(folder.rglob("*")):
            if not path.is_file() or path == skill_md:
                continue
            relative = _safe_relative(path.relative_to(folder).as_posix())
            if relative is None:
                continue
            sizes.append(path.stat().st_size)
            _check_sizes(sizes, folder.name)
            files[relative] = path.read_bytes()
        draft = draft_from_markdown(skill_md.read_text(encoding="utf-8", errors="replace"),
                                    fallback_name=folder.name, source=folder.name)
        draft.files = files
        return [draft]
    drafts = []
    for child in sorted(folder.iterdir()):
        if child.is_dir() and _skill_file_in(child) is not None:
            drafts.extend(drafts_from_folder(child))
    if not drafts:
        raise SkillError("skills.error.noSkillFile", source=folder.name)
    return drafts


def drafts_from_bytes(filename: str, data: bytes) -> List[SkillDraft]:
    """Skills d'un fichier reçu : .zip et .skill (archives), .md (SKILL.md seul).

    Un .skill qui n'est pas une archive est lu comme un SKILL.md.
    """
    name = Path(filename).name or "skill"
    suffix = Path(name).suffix.lower()
    if suffix not in IMPORT_SUFFIXES:
        raise SkillError("skills.error.unsupported", source=name)
    if suffix in (".zip", ".skill") and zipfile.is_zipfile(io.BytesIO(data)):
        return drafts_from_zip(data, name)
    if suffix == ".zip":
        raise SkillError("skills.error.badArchive", source=name)
    if len(data) > FILE_MAX:
        raise SkillError("skills.error.fileTooBig", source=name, size=FILE_MAX // (1024 * 1024))
    stem = Path(name).stem
    fallback = "" if stem.lower() in ("skill", "readme") else stem
    return [draft_from_markdown(_decode(data), fallback_name=fallback, source=name)]


def drafts_from_path(path: Path) -> List[SkillDraft]:
    """Skills d'un fichier ou d'un dossier du PC (dialogue, glisser-déposer)."""
    path = Path(path)
    if path.is_dir():
        return drafts_from_folder(path)
    if not path.is_file():
        raise SkillError("skills.error.missingFile", source=path.name)
    if path.stat().st_size > TOTAL_MAX:
        raise SkillError("skills.error.tooBig", source=path.name, size=TOTAL_MAX // (1024 * 1024))
    return drafts_from_bytes(path.name, path.read_bytes())


def _skill_file_in(folder: Path) -> Optional[Path]:
    """SKILL.md du dossier (quelle que soit la casse), ou None."""
    exact = folder / SKILL_FILE
    if exact.is_file():
        return exact
    try:
        for child in folder.iterdir():
            if child.is_file() and child.name.lower() == SKILL_FILE.lower():
                return child
    except OSError:
        return None
    return None


# ── Skill enregistré ─────────────────────────────────────────────────────────


@dataclass
class Skill:
    """Skill de data/skills/ (lu de son SKILL.md et de l'état)."""

    id: str
    name: str
    description: str
    instructions: str
    meta: Dict[str, Any]
    enabled: bool
    created: str
    updated: str
    origin: str
    folder: Path

    def files(self) -> List[Tuple[str, int]]:
        """Autres fichiers du skill : (chemin relatif « / », taille en octets)."""
        found: List[Tuple[str, int]] = []
        try:
            paths = sorted(self.folder.rglob("*"))
        except OSError:
            return found
        for path in paths:
            if not path.is_file():
                continue
            relative = path.relative_to(self.folder).as_posix()
            if relative.lower() == SKILL_FILE.lower() or _safe_relative(relative) is None:
                continue
            try:
                found.append((relative, path.stat().st_size))
            except OSError:
                continue
        return found

    def summary(self) -> Dict[str, Any]:
        """Ce que montrent la liste du panneau et les cartes des réponses."""
        return {"id": self.id, "name": self.name, "description": self.description,
                "enabled": self.enabled, "created": self.created, "updated": self.updated,
                "origin": self.origin}

    def view(self) -> Dict[str, Any]:
        """Tout le skill, pour le panneau : instructions, autres champs, fichiers, et
        son dossier (chemin complet : un clic sur un fichier en ouvre l'aperçu)."""
        view = self.summary()
        view["instructions"] = self.instructions
        view["meta"] = {key: _meta_text(value) for key, value in self.meta.items()}
        view["files"] = [{"path": path, "size": size} for path, size in self.files()]
        view["folder"] = str(self.folder.resolve())
        return view

    def find_file(self, wanted: str) -> Optional[str]:
        """Fichier du skill que désigne un chemin donné par le modèle ou la fenêtre :
        relatif au skill (« references/regles.md »), chemin complet dans son dossier,
        chemin inventé qui finit par l'un de ses fichiers, ou nom seul s'il n'y en a
        qu'un de ce nom. Chemin relatif (« / »), ou None ; SKILL.md n'en est pas un."""
        text = str(wanted or "").strip().strip("«»\"'`").strip()
        if not text:
            return None
        files = [path for path, _size in self.files()]
        normalized = text.replace("\\", "/")
        try:
            candidate = Path(text)
            if candidate.is_absolute():
                resolved = candidate.resolve()
                root = self.folder.resolve()
                if root in resolved.parents:
                    normalized = resolved.relative_to(root).as_posix()
        except (OSError, ValueError):
            pass
        low = normalized.lower()
        while low.startswith("./"):
            low = low[2:]
        exact = [path for path in files if path.lower() == low]
        if exact:
            return exact[0]
        # Chemin complet inventé (« C:/…/fiche-produit/references/regles.md ») : la fin
        ending = [path for path in files if low.endswith("/" + path.lower())]
        if ending:
            return max(ending, key=len)
        base = low.rsplit("/", 1)[-1]
        named = [path for path in files if path.lower().rsplit("/", 1)[-1] == base]
        return named[0] if len(named) == 1 else None

    def _inside(self, relative: str) -> Optional[Path]:
        """Fichier du skill par son chemin relatif, s'il est bien dans son dossier (un
        lien symbolique qui en sort n'est pas suivi)."""
        target = self.folder / PurePosixPath(relative)
        try:
            resolved = target.resolve()
        except OSError:
            return None
        return target if self.folder.resolve() in resolved.parents else None

    def is_text(self, relative: str) -> bool:
        """Fichier qui se lit tel quel (texte, script, ou format inconnu sans octet nul
        au début) : pas un document, une image ou un binaire."""
        kind = file_kind(relative)
        if kind in ("text", "script"):
            return True
        if kind != "other":
            return False
        target = self._inside(relative)
        if target is None:
            return False
        try:
            with open(target, "rb") as handle:
                return not _is_binary(handle.read(4096))
        except OSError:
            return False

    def read_text(self, relative: str, limit: int) -> Optional[str]:
        """Texte d'un fichier texte du skill s'il tient en limit caractères ; None sinon
        (plus long, document, image, binaire, illisible)."""
        target = self._inside(relative)
        if target is None or not self.is_text(relative):
            return None
        try:
            if target.stat().st_size > limit * 4:
                return None
            data = target.read_bytes()
        except OSError:
            return None
        if _is_binary(data):
            return None
        text = _decode(data)
        return text if len(text) <= limit else None


def _meta_text(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return yaml.safe_dump(value, allow_unicode=True, sort_keys=False,
                              default_flow_style=True, width=100_000).strip()
    return _as_text(value)


@dataclass
class ImportResult:
    """Ce qu'un import a fait : skills enregistrés, fichiers refusés (avec la raison)."""

    imported: List[Skill] = field(default_factory=list)
    failed: List[Tuple[str, str]] = field(default_factory=list)

    def view(self) -> Dict[str, Any]:
        return {"imported": [skill.summary() for skill in self.imported],
                "failed": [{"source": source, "error": error} for source, error in self.failed]}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class SkillLibrary:
    """Skills du dossier data/skills/ : lecture, création, modification,
    suppression, activation, import et export."""

    def __init__(self, directory: Path | str = SKILLS_DIR):
        self._dir = Path(directory)
        self._lock = threading.RLock()
        # Dossier → (empreinte de SKILL.md, champs lus) : rien n'est relu s'il n'a pas changé
        self._parsed: Dict[str, Tuple[Tuple[int, int], Tuple[str, str, str, Dict[str, Any]]]] = {}
        # Texte extrait d'un document (PDF, Word…) → (empreinte du fichier, texte) : l'OCR
        # d'un PDF scanné n'est pas refait à chaque lecture
        self._documents: Dict[str, Tuple[Tuple[int, int], str]] = {}
        self._listeners: List[Callable[[str, Dict[str, Any]], None]] = []

    @property
    def directory(self) -> Path:
        return self._dir

    # ── Écoute des changements ───────────────────────────────────────────────

    def add_listener(self, callback: Callable[[str, Dict[str, Any]], None]) -> Callable[[], None]:
        """callback(action, résumé du skill) après chaque changement (created,
        updated, deleted, enabled, imported) ; renvoie de quoi se désinscrire."""
        with self._lock:
            self._listeners.append(callback)

        def remove() -> None:
            with self._lock:
                if callback in self._listeners:
                    self._listeners.remove(callback)
        return remove

    def _changed(self, action: str, skill: Skill) -> None:
        with self._lock:
            listeners = list(self._listeners)
        summary = skill.summary()
        for listener in listeners:
            try:
                listener(action, summary)
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Skills : écouteur en échec (%s)", exc)

    # ── État (.skills.json) ──────────────────────────────────────────────────

    def _state_path(self) -> Path:
        return self._dir / STATE_FILE

    def _load_state(self) -> Dict[str, Dict[str, Any]]:
        try:
            data = json.loads(self._state_path().read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            logger.warning("Skills : %s illisible (%s), état repris de zéro", STATE_FILE, exc)
            return {}
        skills = data.get("skills") if isinstance(data, dict) else None
        if not isinstance(skills, dict):
            return {}
        return {str(name): dict(entry) for name, entry in skills.items()
                if isinstance(entry, dict)}

    def _save_state(self, state: Dict[str, Dict[str, Any]]) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        target = self._state_path()
        tmp = target.with_name(f"{target.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(json.dumps({"version": 1, "skills": state}, ensure_ascii=False,
                                  indent=2), encoding="utf-8")
        os.replace(tmp, target)

    # ── Lecture ──────────────────────────────────────────────────────────────

    def _read(self, folder: Path) -> Optional[Tuple[str, str, str, Dict[str, Any]]]:
        """(nom dans l'en-tête, description, instructions, autres champs) d'un dossier."""
        skill_md = _skill_file_in(folder)
        if skill_md is None:
            return None
        try:
            stat = skill_md.stat()
        except OSError:
            return None
        stamp = (stat.st_mtime_ns, stat.st_size)
        cached = self._parsed.get(str(folder))
        if cached and cached[0] == stamp:
            return cached[1]
        try:
            text = _decode(skill_md.read_bytes())
        except OSError as exc:
            logger.warning("Skills : %s illisible (%s)", skill_md, exc)
            return None
        draft = draft_from_markdown(text, fallback_name=folder.name)
        fields = (draft.name, draft.description, draft.instructions, draft.meta)
        self._parsed[str(folder)] = (stamp, fields)
        return fields

    def _scan(self) -> List[Skill]:
        """Skills du dossier ; l'état suit (nouveaux dossiers ajoutés, disparus oubliés)."""
        with self._lock:
            state = self._load_state()
            changed = False
            skills: List[Skill] = []
            seen = set()
            try:
                folders = sorted(child for child in self._dir.iterdir()
                                 if child.is_dir() and not child.name.startswith("."))
            except FileNotFoundError:
                folders = []
            for folder in folders:
                fields = self._read(folder)
                if fields is None:
                    continue
                _header_name, description, instructions, meta = fields
                name = folder.name
                seen.add(name)
                entry = state.get(name)
                if entry is None or not entry.get("id"):
                    created = _now()
                    entry = {"id": uuid.uuid4().hex[:12], "enabled": True, "created": created,
                             "updated": created, "origin": "manual", **(entry or {})}
                    state[name] = entry
                    changed = True
                skills.append(Skill(
                    id=str(entry["id"]), name=name, description=description,
                    instructions=instructions, meta=dict(meta),
                    enabled=bool(entry.get("enabled", True)),
                    created=str(entry.get("created") or ""),
                    updated=str(entry.get("updated") or ""),
                    origin=str(entry.get("origin") or "manual"), folder=folder))
            for name in [name for name in state if name not in seen]:
                del state[name]
                changed = True
            for key in [key for key in self._parsed if Path(key).name not in seen]:
                del self._parsed[key]
            if changed:
                try:
                    self._save_state(state)
                except OSError as exc:
                    logger.warning("Skills : état non enregistré (%s)", exc)
            return skills

    def list(self) -> List[Skill]:
        """Tous les skills, par nom."""
        return self._scan()

    def enabled(self) -> List[Skill]:
        """Skills activés : ceux que le modèle voit."""
        return [skill for skill in self._scan() if skill.enabled]

    def get(self, ref: str) -> Optional[Skill]:
        """Skill par identifiant, nom exact, ou nom écrit autrement (« Rédaction
        mail » pour « redaction-mail »)."""
        ref = str(ref or "").strip().strip("«»\"'`").strip()
        if not ref:
            return None
        skills = self._scan()
        for skill in skills:
            if skill.id == ref or skill.name == ref:
                return skill
        wanted = {slugify(ref), _loose_key(ref)}
        for skill in skills:
            if skill.name in wanted or _loose_key(skill.name) in wanted:
                return skill
        return None

    def require(self, ref: str) -> Skill:
        """Comme get, mais un skill introuvable lève SkillNotFound (avec les noms connus)."""
        skill = self.get(ref)
        if skill is None:
            raise SkillNotFound(str(ref or ""), [item.name for item in self._scan()])
        return skill

    def read_file(self, ref: str, relative: str) -> str:
        """Texte d'un fichier du skill (le modèle le lit à la demande) : tel quel pour
        un fichier texte, extrait pour un document (PDF, Word, Excel, PowerPoint).

        relative : chemin relatif au skill, ou ce que Skill.find_file sait retrouver
        (chemin complet, nom seul). SKILL.md : ses instructions.
        """
        skill = self.require(ref)
        wanted = str(relative or "").strip()
        if wanted.replace("\\", "/").lower().lstrip("./") == SKILL_FILE.lower():
            return skill.instructions
        found = skill.find_file(wanted)
        root = skill.folder.resolve()
        target = (skill.folder / PurePosixPath(found)).resolve() if found else None
        # Un lien symbolique qui sort du dossier du skill n'est pas suivi
        if target is None or root not in target.parents or not target.is_file():
            raise SkillError("skills.error.fileNotFound", name=skill.name, file=wanted,
                             files=", ".join(path for path, _ in skill.files()) or "—")
        kind = file_kind(found)
        if kind == "document":
            return self._document_text(skill, found, target)
        data = target.read_bytes()
        if kind == "image" or _is_binary(data):
            raise SkillError("skills.error.binaryFile", name=skill.name, file=found,
                             size=max(1, len(data) // 1024))
        return _decode(data)

    def _document_text(self, skill: Skill, relative: str, target: Path) -> str:
        """Texte d'un document du skill, extrait une fois (tant qu'il ne change pas)."""
        stat = target.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
        key = str(target)
        with self._lock:
            cached = self._documents.get(key)
        if cached and cached[0] == stamp:
            return cached[1]
        # Import tardif : les processeurs de documents (PDF, OCR…) sont lourds
        from processors.attachments import \
            read_attachment_text  # pylint: disable=import-outside-toplevel
        try:
            text = read_attachment_text(str(target))
        except (OSError, ValueError) as exc:
            raise SkillError("skills.error.unreadableFile", name=skill.name, file=relative,
                             error=exc) from exc
        with self._lock:
            self._documents[key] = (stamp, text)
        return text

    # ── Écriture ─────────────────────────────────────────────────────────────

    def _validated(self, name: str, description: str, instructions: str,
                   require_instructions: bool = True) -> Tuple[str, str, str]:
        slug = slugify(name)
        if not slug:
            raise SkillError("skills.error.noName")
        description = re.sub(r"\s+", " ", str(description or "")).strip()
        if not description:
            raise SkillError("skills.error.noDescription", name=slug)
        if len(description) > DESCRIPTION_MAX:
            raise SkillError("skills.error.descriptionTooLong", name=slug, max=DESCRIPTION_MAX,
                             length=len(description))
        instructions = str(instructions or "").strip()
        if require_instructions and not instructions:
            raise SkillError("skills.error.noInstructions", name=slug)
        if len(instructions) > INSTRUCTIONS_MAX:
            raise SkillError("skills.error.instructionsTooLong", name=slug,
                             max=INSTRUCTIONS_MAX)
        return slug, description, instructions

    def _write_folder(self, folder: Path, name: str, description: str, instructions: str,
                      meta: Dict[str, Any], files: Dict[str, bytes],
                      keep_from: Optional[Path] = None) -> None:
        """Écrit le skill dans un dossier neuf à côté, puis le met à sa place :
        jamais un skill à moitié écrit."""
        self._dir.mkdir(parents=True, exist_ok=True)
        staging = self._dir / f".tmp-{uuid.uuid4().hex[:10]}"
        staging.mkdir()
        try:
            if keep_from is not None and keep_from.is_dir():
                for path in keep_from.rglob("*"):
                    if not path.is_file():
                        continue
                    relative = path.relative_to(keep_from).as_posix()
                    if relative.lower() == SKILL_FILE.lower():
                        continue
                    target = staging / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, target)
            for relative, data in files.items():
                safe = _safe_relative(relative)
                if safe is None or safe.lower() == SKILL_FILE.lower():
                    continue
                target = staging / PurePosixPath(safe)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            (staging / SKILL_FILE).write_bytes(
                render_skill_md(name, description, instructions, meta).encode("utf-8"))
            old = None
            if folder.exists():
                old = self._dir / f".old-{uuid.uuid4().hex[:10]}"
                os.replace(folder, old)
            os.replace(staging, folder)
            if old is not None:
                shutil.rmtree(old, ignore_errors=True)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise

    def _rewrite(self, skill: Skill, name: str, description: str, instructions: str,
                 meta: Dict[str, Any]) -> Path:
        """Réécrit SKILL.md (et renomme le dossier si le nom change), fichiers gardés."""
        folder = self._dir / name
        content = render_skill_md(name, description, instructions, meta).encode("utf-8")
        if name != skill.name:
            os.replace(skill.folder, folder)
        existing = _skill_file_in(folder)
        target = folder / SKILL_FILE
        tmp = folder / f".{SKILL_FILE}.{uuid.uuid4().hex[:8]}.tmp"
        tmp.write_bytes(content)
        os.replace(tmp, target)
        if existing is not None and existing.name != SKILL_FILE and existing.exists():
            existing.unlink()  # « skill.md » devenu « SKILL.md »
        return folder

    def create(self, name: str, description: str, instructions: str, *,
               meta: Optional[Dict[str, Any]] = None, origin: str = "manual") -> Skill:
        """Nouveau skill ; un nom déjà pris est refusé."""
        name, description, instructions = self._validated(name, description, instructions)
        with self._lock:
            if self.get(name) is not None or (self._dir / name).exists():
                raise SkillError("skills.error.exists", name=name)
            self._write_folder(self._dir / name, name, description, instructions,
                               dict(meta or {}), {})
            state = self._load_state()
            now = _now()
            state[name] = {"id": uuid.uuid4().hex[:12], "enabled": True, "created": now,
                           "updated": now, "origin": origin if origin in ORIGINS else "manual"}
            self._save_state(state)
            skill = self.require(name)
        self._changed("created", skill)
        return skill

    def check_update(self, ref: str, *, name: Optional[str] = None,
                     description: Optional[str] = None,
                     instructions: Optional[str] = None) -> Tuple[str, str, str]:
        """(nom, description, instructions) qu'écrirait update avec ces champs (None :
        inchangé), sans rien écrire ; lève SkillError comme lui (nom pris, trop long…)."""
        with self._lock:
            return self._checked(self.require(ref), name, description, instructions)

    def _checked(self, skill: Skill, name: Optional[str], description: Optional[str],
                 instructions: Optional[str]) -> Tuple[str, str, str]:
        new_name, new_description, new_instructions = self._validated(
            skill.name if name is None or not str(name).strip() else name,
            skill.description if description is None else description,
            skill.instructions if instructions is None else instructions)
        if new_name != skill.name and (self.get(new_name) is not None
                                       or (self._dir / new_name).exists()):
            raise SkillError("skills.error.exists", name=new_name)
        return new_name, new_description, new_instructions

    def update(self, ref: str, *, name: Optional[str] = None, description: Optional[str] = None,
               instructions: Optional[str] = None,
               meta: Optional[Dict[str, Any]] = None) -> Skill:
        """Modifie un skill : les champs donnés (None : inchangé). Son identifiant,
        son état et ses autres fichiers restent."""
        with self._lock:
            skill = self.require(ref)
            new_name, new_description, new_instructions = self._checked(
                skill, name, description, instructions)
            new_meta = dict(skill.meta) if meta is None else dict(meta)
            unchanged = (new_name == skill.name and new_description == skill.description
                         and new_instructions == skill.instructions and new_meta == skill.meta)
            if unchanged:
                return skill
            self._rewrite(skill, new_name, new_description, new_instructions, new_meta)
            state = self._load_state()
            entry = state.pop(skill.name, None) or {"id": skill.id, "enabled": skill.enabled,
                                                     "created": skill.created,
                                                     "origin": skill.origin}
            entry["updated"] = _now()
            state[new_name] = entry
            self._save_state(state)
            self._parsed.pop(str(skill.folder), None)
            updated = self.require(new_name)
        self._changed("updated", updated)
        return updated

    def set_enabled(self, ref: str, enabled: bool) -> Skill:
        """Active ou désactive un skill (un skill désactivé, le modèle ne le voit plus)."""
        with self._lock:
            skill = self.require(ref)
            if skill.enabled == bool(enabled):
                return skill
            state = self._load_state()
            entry = state.setdefault(skill.name, {"id": skill.id, "created": skill.created,
                                                  "updated": skill.updated,
                                                  "origin": skill.origin})
            entry["enabled"] = bool(enabled)
            self._save_state(state)
            skill = self.require(skill.name)
        self._changed("enabled", skill)
        return skill

    # ── Fichiers d'un skill ──────────────────────────────────────────────────

    def _touch(self, skill: Skill) -> None:
        """Date de modification du skill : maintenant (un de ses fichiers a changé)."""
        state = self._load_state()
        entry = state.setdefault(skill.name, {"id": skill.id, "enabled": skill.enabled,
                                              "created": skill.created,
                                              "origin": skill.origin})
        entry["updated"] = _now()
        self._save_state(state)

    def add_files(self, ref: str, files: Dict[str, Any]) -> Skill:
        """
        Ajoute des fichiers au skill (références, modèles, scripts…) ; un fichier
        du même chemin est remplacé.

        files : chemin relatif au skill (« / », dossiers compris) → contenu
        (bytes) ou fichier du PC à copier (chemin). Un SKILL.md n'en est jamais
        un : il ferait, à l'export, un second skill dans l'archive. Tailles et
        nombre : les limites d'un import.
        """
        with self._lock:
            skill = self.require(ref)
            planned: Dict[str, Any] = {}
            for relative, source in files.items():
                safe = _safe_relative(relative)
                if safe is None:
                    raise SkillError("skills.error.badFilePath", file=str(relative))
                if PurePosixPath(safe).name.lower() == SKILL_FILE.lower():
                    raise SkillError("skills.error.reservedFile", file=safe)
                if not isinstance(source, (bytes, bytearray)):
                    source = Path(source)
                    if not source.is_file():
                        raise SkillError("skills.error.missingFile", source=source.name)
                planned[safe] = source
            if not planned:
                return skill
            sizes = {path.lower(): size for path, size in skill.files()}
            for safe, source in planned.items():
                size = len(source) if isinstance(source, (bytes, bytearray)) \
                    else source.stat().st_size
                if size > FILE_MAX:
                    raise SkillError("skills.error.fileTooBig", source=PurePosixPath(safe).name,
                                     size=FILE_MAX // (1024 * 1024))
                sizes[safe.lower()] = size
            _check_sizes(sizes.values(), skill.name)
            for safe, source in planned.items():
                target = skill.folder / PurePosixPath(safe)
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex[:8]}.tmp")
                try:
                    if isinstance(source, (bytes, bytearray)):
                        tmp.write_bytes(bytes(source))
                    else:
                        shutil.copyfile(source, tmp)
                    os.replace(tmp, target)
                except BaseException:
                    tmp.unlink(missing_ok=True)
                    raise
            self._touch(skill)
            updated = self.require(skill.name)
        self._changed("updated", updated)
        return updated

    def add_paths(self, ref: str, paths: Sequence[str], folder: str = "") -> Skill:
        """
        Ajoute au skill des fichiers ou des dossiers du PC (dialogue, glisser-
        déposer) : un fichier sous son nom, un dossier avec ce qu'il contient
        (« references/… »). folder : sous-dossier du skill où les ranger.
        """
        base = _safe_relative(folder) if str(folder or "").strip() else ""
        if base is None:
            raise SkillError("skills.error.badFilePath", file=str(folder))
        prefix = f"{base}/" if base else ""
        files: Dict[str, Any] = {}
        for raw in paths:
            path = Path(str(raw))
            if path.is_dir():
                for child in sorted(path.rglob("*")):
                    if not child.is_file():
                        continue
                    relative = _safe_relative(child.relative_to(path).as_posix())
                    if relative is not None:
                        files[f"{prefix}{path.name}/{relative}"] = child
            elif path.is_file():
                files[f"{prefix}{path.name}"] = path
            else:
                raise SkillError("skills.error.missingFile", source=path.name)
        return self.add_files(ref, files)

    def remove_files(self, ref: str, relatives: Sequence[str]) -> Skill:
        """Retire des fichiers du skill (chemins relatifs, ou ce que Skill.find_file
        retrouve) ; les dossiers qu'ils laissent vides partent avec eux."""
        with self._lock:
            skill = self.require(ref)
            root = skill.folder.resolve()
            targets: List[Path] = []
            for relative in relatives:
                found = skill.find_file(relative)
                if found is None:
                    raise SkillError("skills.error.fileNotFound", name=skill.name,
                                     file=str(relative),
                                     files=", ".join(path for path, _ in skill.files()) or "—")
                targets.append(skill.folder / PurePosixPath(found))
            if not targets:
                return skill
            for target in targets:
                target.unlink(missing_ok=True)
                parent = target.parent
                while parent.resolve() != root and parent.is_dir() and not any(parent.iterdir()):
                    parent.rmdir()
                    parent = parent.parent
            self._touch(skill)
            updated = self.require(skill.name)
        self._changed("updated", updated)
        return updated

    # ── Version précédente ───────────────────────────────────────────────────

    def _history(self, skill_id: str) -> Tuple[Path, Path]:
        """Dossier de la version gardée d'un skill, et ce qu'on en sait (JSON)."""
        root = self._dir / HISTORY_DIR
        return root / skill_id, root / f"{skill_id}.json"

    @staticmethod
    def _copy_skill(skill: Skill, target: Path) -> None:
        """Copie SKILL.md et les fichiers du skill dans target, qui n'existe pas encore
        (ceux de Skill.files : jamais un lien qui sort de son dossier)."""
        target.mkdir(parents=True)
        skill_md = _skill_file_in(skill.folder)
        if skill_md is not None:
            shutil.copy2(skill_md, target / skill_md.name)
        for relative, _size in skill.files():
            source = skill._inside(relative)  # pylint: disable=protected-access
            if source is None:
                continue
            destination = target / PurePosixPath(relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

    @staticmethod
    def _read_info(path: Path) -> Dict[str, Any]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _write_info(path: Path, data: Dict[str, Any]) -> None:
        tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    def keep_previous(self, ref: str, by: str = "chat") -> None:
        """Garde le skill tel qu'il est (SKILL.md et fichiers) avant que le modèle le
        modifie ; cette copie remplace la version qu'il gardait. by : d'où vient la
        modification (chat, code)."""
        with self._lock:
            skill = self.require(ref)
            folder, info = self._history(skill.id)
            folder.parent.mkdir(parents=True, exist_ok=True)
            staging = folder.parent / f".tmp-{uuid.uuid4().hex[:10]}"
            try:
                self._copy_skill(skill, staging)
                if folder.exists():
                    old = folder.parent / f".old-{uuid.uuid4().hex[:10]}"
                    os.replace(folder, old)
                    shutil.rmtree(old, ignore_errors=True)
                os.replace(staging, folder)
            except BaseException:
                shutil.rmtree(staging, ignore_errors=True)
                raise
            self._parsed.pop(str(folder), None)
            self._write_info(info, {"name": skill.name, "saved": _now(), "by": by})

    def previous(self, ref: str) -> Optional[Dict[str, Any]]:
        """Version gardée d'un skill : {name, description, saved, by} (by : chat ou code,
        la modification du modèle qu'elle précède ; restore, un retour en arrière) ;
        None s'il n'en a pas."""
        with self._lock:
            skill = self.require(ref)
            folder, info = self._history(skill.id)
            fields = self._read(folder) if folder.is_dir() else None
            if fields is None:
                return None
            data = self._read_info(info)
            return {"name": str(data.get("name") or skill.name), "description": fields[1],
                    "saved": str(data.get("saved") or ""), "by": str(data.get("by") or "")}

    def restore_previous(self, ref: str) -> Skill:
        """Remet la version gardée d'un skill ; celle qu'elle remplace est gardée à son
        tour (restaurer encore revient où l'on était). Son identifiant, son état et sa
        date de création restent."""
        with self._lock:
            skill = self.require(ref)
            folder, info = self._history(skill.id)
            if not folder.is_dir() or self._read(folder) is None:
                raise SkillError("skills.error.noPrevious", name=skill.name)
            name = slugify(self._read_info(info).get("name") or "") or skill.name
            target = self._dir / name
            if name != skill.name and (self.get(name) is not None or target.exists()):
                raise SkillError("skills.error.exists", name=name)
            # Trois renommages : la version gardée de côté, l'actuelle gardée à sa place,
            # puis la gardée à celle du skill (chaque échec remet ce qui avait bougé)
            aside = folder.parent / f".tmp-{uuid.uuid4().hex[:10]}"
            os.replace(folder, aside)
            try:
                os.replace(skill.folder, folder)
            except BaseException:
                os.replace(aside, folder)
                raise
            try:
                os.replace(aside, target)
            except BaseException:
                os.replace(folder, skill.folder)
                os.replace(aside, folder)
                raise
            for path in (folder, skill.folder, target):
                self._parsed.pop(str(path), None)
            self._write_info(info, {"name": skill.name, "saved": _now(), "by": "restore"})
            state = self._load_state()
            entry = state.pop(skill.name, None) or {"id": skill.id, "enabled": skill.enabled,
                                                     "created": skill.created,
                                                     "origin": skill.origin}
            entry["updated"] = _now()
            state[name] = entry
            self._save_state(state)
            restored = self.require(name)
        self._changed("updated", restored)
        return restored

    # ── Scripts validés ──────────────────────────────────────────────────────

    def _approval_path(self, skill_id: str) -> Path:
        return self._dir / APPROVALS_DIR / f"{skill_id}.json"

    def script_approval(self, ref: str) -> Optional[Dict[str, Any]]:
        """Fichiers du skill que l'utilisateur a validés avant d'en lancer un script
        (core/skill_scripts.py) : {"approved": date, "files": {chemin: empreinte
        SHA-256}, "texts": {chemin: texte des scripts qu'il a lus}} ; None s'il n'a
        rien validé. Gardé sous l'identifiant du skill : un renommage ne change rien."""
        with self._lock:
            skill = self.require(ref)
            data = self._read_info(self._approval_path(skill.id))
        files, texts = data.get("files"), data.get("texts")
        if not isinstance(files, dict) or not data.get("approved"):
            return None
        return {"approved": str(data["approved"]),
                "files": {str(path): str(digest) for path, digest in files.items()},
                "texts": ({str(path): text for path, text in texts.items()
                           if isinstance(text, str)} if isinstance(texts, dict) else {})}

    def approve_scripts(self, ref: str, files: Dict[str, str], texts: Dict[str, str]) -> Skill:
        """Retient ce que l'utilisateur vient de valider : l'empreinte de chaque fichier
        du skill, et le texte des scripts qu'il a lus (ce qui en change ensuite lui est
        montré). Remplace la validation d'avant."""
        with self._lock:
            skill = self.require(ref)
            path = self._approval_path(skill.id)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._write_info(path, {
                "skill": skill.name, "approved": _now(),
                "files": {relative: str(files[relative]) for relative in sorted(files)},
                "texts": {relative: texts[relative] for relative in sorted(texts)
                          if relative in files}})
        self._changed("updated", skill)
        return skill

    def delete(self, ref: str) -> Skill:
        """Supprime un skill et ses fichiers (et la version qu'il gardait, ses scripts
        validés) ; renvoie ce qu'il était."""
        with self._lock:
            skill = self.require(ref)
            trash = self._dir / f".old-{uuid.uuid4().hex[:10]}"
            os.replace(skill.folder, trash)
            shutil.rmtree(trash, ignore_errors=True)
            history, info = self._history(skill.id)
            shutil.rmtree(history, ignore_errors=True)
            info.unlink(missing_ok=True)
            self._approval_path(skill.id).unlink(missing_ok=True)
            state = self._load_state()
            state.pop(skill.name, None)
            self._save_state(state)
            self._parsed.pop(str(skill.folder), None)
        self._changed("deleted", skill)
        return skill

    # ── Import ───────────────────────────────────────────────────────────────

    def _free_name(self, name: str, taken: set) -> str:
        """« nom-2 », « nom-3 »… : un nom libre (garder les deux)."""
        counter = 2
        while True:
            suffix = f"-{counter}"
            candidate = f"{name[:NAME_MAX - len(suffix)].rstrip('-')}{suffix}"
            if candidate not in taken and not (self._dir / candidate).exists():
                return candidate
            counter += 1

    def import_drafts(self, drafts: Sequence[SkillDraft], on_conflict: str = "ask",
                      origin: str = "import",
                      failed: Optional[List[Tuple[str, str]]] = None) -> ImportResult:
        """Enregistre des brouillons lus d'un import.

        on_conflict : « ask » (un nom déjà pris lève SkillConflict, rien n'est
        écrit), « replace » (le skill existant est remplacé, son identifiant
        et son état restent), « keep » (garder les deux : « nom-2 »).
        """
        if on_conflict not in _CONFLICT_CHOICES:
            on_conflict = "ask"
        result = ImportResult(failed=list(failed or []))
        checked: List[Tuple[SkillDraft, str, str, str]] = []
        for draft in drafts:
            try:
                name, description, instructions = self._validated(
                    draft.name, draft.description, draft.instructions,
                    require_instructions=False)
                _check_sizes((len(data) for data in draft.files.values()),
                             draft.source or name)
            except SkillError as exc:
                result.failed.append((draft.source or draft.name or "?", str(exc)))
                continue
            checked.append((draft, name, description, instructions))
        written: List[str] = []
        with self._lock:
            existing = {skill.name: skill for skill in self._scan()}
            names = [name for _draft, name, _description, _instructions in checked]
            if on_conflict == "ask":
                clashes = sorted({name for name in names
                                  if name in existing or names.count(name) > 1})
                if clashes:
                    raise SkillConflict(clashes)
            state = self._load_state()
            taken = set(existing)
            replaced: set = set()
            for draft, name, description, instructions in checked:
                previous = existing.get(name) if on_conflict == "replace" else None
                if previous is not None and name in replaced:
                    previous = None  # deux skills du même nom dans l'import : le second à côté
                if name in taken and previous is None:
                    name = self._free_name(name, taken)
                self._write_folder(self._dir / name, name, description, instructions,
                                   dict(draft.meta), dict(draft.files))
                now = _now()
                if previous is not None:
                    entry = state.get(name) or {"id": previous.id, "enabled": previous.enabled,
                                                "created": previous.created}
                    entry.update(updated=now, origin=origin)
                    replaced.add(name)
                else:
                    entry = {"id": uuid.uuid4().hex[:12], "enabled": True, "created": now,
                             "updated": now, "origin": origin}
                state[name] = entry
                taken.add(name)
                written.append(name)
                self._parsed.pop(str(self._dir / name), None)
            self._save_state(state)
            skills = {skill.name: skill for skill in self._scan()}
        result.imported = [skills[name] for name in written if name in skills]
        for skill in result.imported:
            self._changed("imported", skill)
        return result

    def import_paths(self, paths: Sequence[str], on_conflict: str = "ask",
                     origin: str = "import") -> ImportResult:
        """Importe des fichiers .md, .zip, .skill ou des dossiers du PC."""
        drafts: List[SkillDraft] = []
        failed: List[Tuple[str, str]] = []
        for raw in paths:
            path = Path(str(raw))
            try:
                drafts.extend(drafts_from_path(path))
            except SkillError as exc:
                failed.append((path.name, str(exc)))
            except (OSError, ValueError) as exc:
                failed.append((path.name, tr("skills.error.unreadable", source=path.name,
                                             error=exc)))
        return self.import_drafts(drafts, on_conflict, origin, failed)

    # ── Export ───────────────────────────────────────────────────────────────

    def export(self, ref: str, fmt: str, target: Optional[Path | str] = None) -> Path:
        """Exporte un skill : « zip » ou « skill » (son dossier dans une archive,
        comme le veut la norme), « md » (SKILL.md seul)."""
        if fmt not in EXPORT_FORMATS:
            raise SkillError("skills.error.unknownFormat", format=fmt)
        skill = self.require(ref)
        suffix = ".md" if fmt == "md" else f".{fmt}"
        path = Path(target) if target else EXPORT_DIR / f"{skill.name}{suffix}"
        path.parent.mkdir(parents=True, exist_ok=True)
        skill_md = render_skill_md(skill.name, skill.description, skill.instructions, skill.meta)
        if fmt == "md":
            path.write_bytes(skill_md.encode("utf-8"))
            return path
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            self._add_to_zip(archive, skill, skill_md)
        path.write_bytes(buffer.getvalue())
        return path

    def export_all(self, target: Optional[Path | str] = None) -> Path:
        """Tous les skills dans une archive .zip (un dossier par skill), qui se réimporte
        d'un coup."""
        skills = self._scan()
        if not skills:
            raise SkillError("skills.error.nothingToExport")
        path = Path(target) if target else EXPORT_DIR / "skills.zip"
        path.parent.mkdir(parents=True, exist_ok=True)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for skill in skills:
                self._add_to_zip(archive, skill, render_skill_md(
                    skill.name, skill.description, skill.instructions, skill.meta))
        path.write_bytes(buffer.getvalue())
        return path

    @staticmethod
    def _add_to_zip(archive: zipfile.ZipFile, skill: Skill, skill_md: str) -> None:
        archive.writestr(f"{skill.name}/{SKILL_FILE}", skill_md.encode("utf-8"))
        for relative, _size in skill.files():
            archive.write(skill.folder / PurePosixPath(relative), f"{skill.name}/{relative}")


# ── Bibliothèque du processus ────────────────────────────────────────────────

_LIBRARIES: Dict[str, SkillLibrary] = {}
_LIBRARIES_LOCK = threading.Lock()


def library() -> SkillLibrary:
    """Bibliothèque de SKILLS_DIR, partagée par tout le processus (fenêtre, moteur,
    Relay, conversation Code). Les tests changent SKILLS_DIR : une autre est créée."""
    key = str(Path(SKILLS_DIR).resolve())
    with _LIBRARIES_LOCK:
        found = _LIBRARIES.get(key)
        if found is None:
            found = _LIBRARIES[key] = SkillLibrary(SKILLS_DIR)
        return found
