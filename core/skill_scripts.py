"""
Scripts des skills : My_AI les lance, avec l'accord de l'utilisateur à chaque fois

Un skill peut s'accompagner de scripts (scripts/… surtout, en Python le plus
souvent) que ses instructions demandent de lancer (« python scripts/controler.py
fiche.json »). L'outil run_skill_script du modèle (core/skill_tools.py) les lance
ici, une fois l'utilisateur d'accord (fenêtre, téléphone, carte de la conversation
Code) :

- dans le dossier de travail du skill, outputs/skills/<nom>/ : une copie de ses
  fichiers (sans SKILL.md), remise à jour avant chaque lancement, les fichiers
  joints au message, et ce que les scripts précédents y ont laissé. Les chemins
  relatifs des instructions (« scripts/x.py », « references/y.csv ») y marchent ;
  le skill lui-même (data/skills/) n'est jamais modifié ;
- avec l'interpréteur de son extension : le Python de My_AI (.py, ses
  bibliothèques comprises), node (.js), bash (.sh), PowerShell (.ps1), cmd (.bat),
  s'ils sont installés ;
- au plus RUN_TIMEOUT secondes, arrêté plus tôt si l'utilisateur arrête la
  réponse ; sortie et erreurs rendues au modèle (coupées), fichiers créés ou
  modifiés dans le dossier listés (le chat en montre les cartes).

Pas de bac à sable : le script a les droits de l'utilisateur sur ce PC. D'où
l'accord demandé avant chaque lancement, avec le script et ses arguments.

Empreintes : l'accord ne montrait que le nom du script, et à la dixième demande on
ne relit plus rien. Chaque fichier du skill (SKILL.md excepté) a son empreinte
SHA-256 ; celles que l'utilisateur a validées sont gardées, avec le texte des
scripts qu'il a lus (SkillLibrary.approve_scripts). Avant un lancement, review dit
si rien n'a changé depuis, ou ce qui a été ajouté, modifié ou retiré, d'où que
vienne le changement (import, synchronisation du dossier, modification, autre
programme) : l'accord le montre, avec le code des scripts nouveaux et les lignes
changées des autres. Accepté, il valide ce qui a été montré (approve) ; run ne
lance rien si la copie qui va tourner n'est pas exactement celle-là.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from core.skills import SKILL_FILE, Skill, SkillError, SkillLibrary, _is_binary, _safe_relative
from core.skills import _decode as _decode_text
from utils.control_tokens import quote_marked_text
from utils.logger import setup_logger

logger = setup_logger("skill_scripts")

# Dossiers de travail des skills (relatif au dossier de My_AI, comme les autres sorties)
WORK_ROOT = Path("outputs") / "skills"
# Durée d'un lancement, au plus (s) : un contrôle avec OCR prend quelques minutes
RUN_TIMEOUT = 300
# Sortie et erreurs rendues au modèle, en tout (caractères) ; fichiers produits listés
OUTPUT_MAX = 12_000
PRODUCED_LISTED_MAX = 30
# Fichiers texte que le modèle écrit dans le dossier avant le lancement (files)
INPUT_FILES_MAX = 10
INPUT_FILE_MAX = 1024 * 1024
# Texte d'un fichier lu pour l'accord (et gardé avec la validation, pour un script),
# au plus (caractères) : au-delà, il s'ouvre dans le panneau Skills
TEXT_KEPT_MAX = 200_000

RUNNABLE_SUFFIXES = frozenset({".py", ".js", ".mjs", ".cjs", ".sh", ".bash", ".ps1",
                               ".bat", ".cmd"})
# Ce qu'il faut pour lancer un script, quand ce n'est pas là (message au modèle)
_NEEDS = {".js": "node", ".mjs": "node", ".cjs": "node", ".sh": "bash", ".bash": "bash",
          ".ps1": "PowerShell", ".bat": "Windows (cmd)", ".cmd": "Windows (cmd)"}
_MISSING_MODULE = re.compile(r"ModuleNotFoundError: No module named '([^']+)'")


def is_runnable(relative: str) -> bool:
    """Fichier qu'un lancement sait exécuter (par son extension)."""
    return PurePosixPath(str(relative).replace("\\", "/")).suffix.lower() in RUNNABLE_SUFFIXES


def runnable_files(skill: Skill) -> List[str]:
    """Scripts du skill que run_skill_script peut lancer (chemins relatifs)."""
    try:
        return [path for path, _size in skill.files() if is_runnable(path)]
    except OSError:
        return []


def _python() -> str:
    """Le Python de My_AI, en console : pythonw.exe (lancement épinglé, sans console)
    n'a pas de sortie standard à rendre."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        console = exe.with_name("python.exe")
        if console.is_file():
            return str(console)
    return str(exe)


def _bash() -> Optional[str]:
    """bash de Git (Windows) ou du système ; jamais celui de WSL, qui lancerait le
    script sous Linux, loin des fichiers du dossier de travail."""
    found = shutil.which("bash")
    if os.name != "nt":
        return found
    if found and "system32" not in found.lower():
        return found
    for candidate in (Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin"
                      / "bash.exe",):
        if candidate.is_file():
            return str(candidate)
    return None


def interpreter(relative: str) -> Optional[List[str]]:
    """Début de la commande qui lance ce script, ou None (pas d'interpréteur ici)."""
    suffix = PurePosixPath(str(relative).replace("\\", "/")).suffix.lower()
    if suffix == ".py":
        return [_python(), "-X", "utf8"]
    if suffix in (".js", ".mjs", ".cjs"):
        node = shutil.which("node")
        return [node] if node else None
    if suffix in (".sh", ".bash"):
        bash = _bash()
        return [bash] if bash else None
    if suffix == ".ps1":
        shell = shutil.which("pwsh") or shutil.which("powershell")
        return [shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-File"] if shell else None
    if suffix in (".bat", ".cmd") and os.name == "nt":
        return [os.environ.get("COMSPEC", "cmd.exe"), "/c"]
    return None


def missing_interpreter(relative: str) -> str:
    """Ce qui manque pour lancer ce script (« bash »), vide s'il peut l'être."""
    if interpreter(relative) is not None:
        return ""
    suffix = PurePosixPath(str(relative).replace("\\", "/")).suffix.lower()
    return _NEEDS.get(suffix, suffix or "?")


def work_dir(skill: Skill) -> Path:
    """Dossier de travail du skill (outputs/skills/<nom>/), chemin complet."""
    return (WORK_ROOT / skill.name).resolve()


# ── Empreintes et validation ─────────────────────────────────────────────────


def _digest(data: bytes) -> str:
    """Empreinte d'un contenu : SHA-256, en hexadécimal."""
    return hashlib.sha256(data).hexdigest()


@dataclass
class ScriptReview:
    """Les fichiers d'un skill comparés à ce que l'utilisateur a validé (review), pour
    l'accord avant un de ses scripts (core/skill_tools.script_review_view).

    status : « new » (rien de validé), « approved » (rien n'a changé depuis la
    validation), « changed » (fichiers ajoutés, modifiés ou retirés depuis)."""

    skill: Skill
    status: str
    # Date de la validation à laquelle les fichiers sont comparés (None : aucune)
    approved: Optional[str]
    # Chaque fichier du skill tel qu'il est : empreinte, taille, texte (fichiers texte
    # de TEXT_KEPT_MAX caractères au plus) ; fichiers binaires
    files: Dict[str, str]
    sizes: Dict[str, int]
    texts: Dict[str, str]
    binary: List[str]
    added: List[str] = field(default_factory=list)
    modified: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)
    # Texte validé des fichiers modifiés, quand la validation l'a gardé (les scripts)
    before: Dict[str, str] = field(default_factory=dict)


def review(library: SkillLibrary, skill: Skill) -> ScriptReview:
    """Les fichiers du skill (SKILL.md excepté) tels qu'ils sont, comparés à ceux que
    l'utilisateur a validés (SkillLibrary.script_approval)."""
    files: Dict[str, str] = {}
    sizes: Dict[str, int] = {}
    texts: Dict[str, str] = {}
    binary: List[str] = []
    for relative, _size in skill.files():
        source = skill._inside(relative)  # pylint: disable=protected-access
        if source is None:
            continue
        try:
            data = source.read_bytes()
        except OSError as exc:
            raise SkillError("skills.error.scriptFailed", name=skill.name, file=relative,
                             error=exc) from exc
        files[relative] = _digest(data)
        sizes[relative] = len(data)
        if _is_binary(data):
            binary.append(relative)
            continue
        text = _decode_text(data)
        if len(text) <= TEXT_KEPT_MAX:
            texts[relative] = text
    checked = ScriptReview(skill=skill, status="new", approved=None, files=files,
                           sizes=sizes, texts=texts, binary=binary)
    approval = library.script_approval(skill.id)
    if approval is None:
        return checked
    known = approval["files"]
    checked.approved = approval["approved"]
    checked.added = [path for path in files if path not in known]
    checked.modified = [path for path in files if path in known and known[path] != files[path]]
    checked.removed = sorted(path for path in known if path not in files)
    checked.before = {path: approval["texts"][path] for path in checked.modified
                      if path in approval["texts"]}
    changed = checked.added or checked.modified or checked.removed
    checked.status = "changed" if changed else "approved"
    return checked


def approve(library: SkillLibrary, checked: ScriptReview) -> None:
    """L'utilisateur a accepté les fichiers tels que review les lui a montrés : leurs
    empreintes sont retenues, avec le texte des scripts (ce qui en change ensuite lui
    sera montré). Une validation dont rien n'a changé reste telle quelle (sa date)."""
    if checked.status == "approved":
        return
    texts = {path: text for path, text in checked.texts.items() if is_runnable(path)}
    library.approve_scripts(checked.skill.id, checked.files, texts)


# ── Préparation du dossier de travail ────────────────────────────────────────


def _holds(target: Path, data: bytes, digest: str) -> bool:
    """La copie de travail a déjà exactement ce contenu."""
    try:
        if target.is_symlink() or target.stat().st_size != len(data):
            return False
        return _digest(target.read_bytes()) == digest
    except OSError:
        return False


def _sync(skill: Skill, folder: Path) -> Dict[str, str]:
    """Copie les fichiers du skill (sans SKILL.md) dans son dossier de travail, ceux dont
    le contenu diffère : une copie modifiée depuis, même à taille et date égales, est
    remise comme dans le skill. Renvoie l'empreinte de chaque copie, celle de ce qui y
    est écrit (pas un second regard sur le skill, qui a pu changer entre-temps)."""
    copies: Dict[str, str] = {}
    for relative, _size in skill.files():
        source = skill._inside(relative)  # pylint: disable=protected-access
        if source is None:
            continue
        data = source.read_bytes()
        digest = _digest(data)
        target = folder / PurePosixPath(relative)
        if not _holds(target, data, digest):
            if target.is_symlink():  # jamais écrire au travers d'un lien
                target.unlink()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        copies[relative] = digest
    return copies


def _same(source: Path, target: Path) -> bool:
    """Pièce jointe déjà copiée : même taille, même date."""
    try:
        one, two = source.stat(), target.stat()
    except OSError:
        return False
    return one.st_size == two.st_size and int(one.st_mtime) == int(two.st_mtime)


def _place_attachments(folder: Path, attachments: Sequence[Tuple[str, str]],
                       taken: Iterable[str]) -> List[str]:
    """Fichiers joints, copiés à la racine du dossier sous leur nom ; un nom qui est
    déjà celui d'un fichier du skill garde le fichier du skill."""
    reserved = {name.lower() for name in taken}
    placed = []
    for path, name in attachments:
        safe = _safe_relative(os.path.basename(name or path))
        if not safe or safe.lower() in reserved or safe.lower() == SKILL_FILE.lower():
            continue
        source = Path(path)
        if not source.is_file():
            continue
        target = folder / safe
        try:
            if not _same(source, target):
                shutil.copy2(source, target)
        except OSError as exc:
            logger.warning("Script de skill : pièce jointe non copiée (%s)", exc)
            continue
        placed.append(safe)
    return placed


def _write_inputs(folder: Path, inputs: Dict[str, str], skill_files: Iterable[str]) -> List[str]:
    """Fichiers texte que le modèle donne au script (« files » : nom → contenu)."""
    if len(inputs) > INPUT_FILES_MAX:
        raise SkillError("skills.error.tooManyInputs", limit=INPUT_FILES_MAX)
    reserved = {name.lower() for name in skill_files}
    written = []
    for name, text in inputs.items():
        safe = _safe_relative(str(name))
        if not safe or PurePosixPath(safe).name.lower() == SKILL_FILE.lower():
            raise SkillError("skills.error.badFilePath", file=str(name))
        if safe.lower() in reserved:
            raise SkillError("skills.error.inputIsSkillFile", file=safe)
        data = str(text if text is not None else "").encode("utf-8")
        if len(data) > INPUT_FILE_MAX:
            raise SkillError("skills.error.fileTooBig", source=safe,
                             size=INPUT_FILE_MAX // (1024 * 1024))
        target = folder / PurePosixPath(safe)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written.append(safe)
    return written


def _snapshot(folder: Path) -> Dict[str, Tuple[int, int]]:
    """Fichiers du dossier : chemin relatif → (taille, date)."""
    found: Dict[str, Tuple[int, int]] = {}
    for path in folder.rglob("*"):
        try:
            if path.is_file():
                stat = path.stat()
                found[path.relative_to(folder).as_posix()] = (stat.st_size, stat.st_mtime_ns)
        except OSError:
            continue
    return found


# ── Lancement ────────────────────────────────────────────────────────────────


@dataclass
class ScriptRun:
    """Un lancement : ce qu'il a rendu, et ce qu'il a laissé dans le dossier de travail."""

    skill: str
    script: str
    args: List[str]
    folder: str
    exit_code: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    seconds: float = 0.0
    # Durée permise (s), et si elle a été dépassée ; arrêté avec la réponse
    timeout: float = RUN_TIMEOUT
    timed_out: bool = False
    stopped: bool = False
    # Fichiers créés ou modifiés par le script (chemins complets)
    produced: List[str] = field(default_factory=list)
    # Fichiers joints copiés dans le dossier, fichiers écrits par le modèle (relatifs)
    attachments: List[str] = field(default_factory=list)
    inputs: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out and not self.stopped

    def for_model(self) -> str:
        """Compte rendu du lancement pour le modèle (en anglais, comme ses consignes)."""
        command = " ".join([self.script, *self.args])
        if self.timed_out:
            state = f"stopped after {self.timeout:.0f} s: it had not finished"
        elif self.stopped:
            state = "stopped: the user stopped the reply"
        else:
            state = f"exit code {self.exit_code}, {self.seconds:.1f} s"
        lines = [f"Script « {command} » of the skill « {self.skill} » run in {self.folder} "
                 f"({state})."]
        if self.attachments:
            lines.append("Attached files copied into this folder: "
                         + ", ".join(self.attachments) + ".")
        out, err = _clip_pair(quote_marked_text(self.stdout.strip()),
                              quote_marked_text(self.stderr.strip()))
        lines.append(f"Output:\n{out}" if out else "Output: (nothing)")
        if err:
            lines.append(f"Errors:\n{err}")
        missing = _MISSING_MODULE.search(self.stderr)
        if missing:
            lines.append(f"The Python module « {missing.group(1)} » is missing: this script "
                         "cannot run here. Tell the user (it is installed with pip "
                         "install), and do not invent any result.")
        elif not self.ok:
            lines.append("The script did not succeed: tell the user, with the error, "
                         "and do not invent any result.")
        if self.produced:
            shown = [os.path.relpath(path, self.folder) for path in
                     self.produced[:PRODUCED_LISTED_MAX]]
            more = len(self.produced) - len(shown)
            lines.append("Files created or modified in this folder: " + ", ".join(shown)
                         + (f" and {more} more" if more > 0 else "") + ".")
        return "\n".join(lines)


def _clip(text: str, limit: int) -> str:
    """Début et fin d'une sortie trop longue (l'erreur est souvent à la fin)."""
    if len(text) <= limit:
        return text
    head = limit // 3
    tail = limit - head
    return (f"{text[:head]}\n[… {len(text) - limit} characters cut …]\n"
            f"{text[-tail:]}")


def _clip_pair(out: str, err: str) -> Tuple[str, str]:
    """Sortie et erreurs dans OUTPUT_MAX caractères en tout : chacune garde au moins la
    moitié de la place si elle en a besoin, ce que l'une laisse revient à l'autre."""
    if len(out) + len(err) <= OUTPUT_MAX:
        return out, err
    half = OUTPUT_MAX // 2
    if len(err) <= half:
        return _clip(out, OUTPUT_MAX - len(err)), err
    if len(out) <= half:
        return out, _clip(err, OUTPUT_MAX - len(out))
    return _clip(out, half), _clip(err, OUTPUT_MAX - half)


def _decode(data: bytes) -> str:
    for encoding in ("utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _kill_tree(process: "subprocess.Popen[bytes]") -> None:
    """Arrête le script et ce qu'il a lancé."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                           capture_output=True, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass
    try:
        process.kill()
    except OSError:
        pass


def resolve(library: SkillLibrary, ref: str, script: str) -> Tuple[Skill, str, List[str]]:
    """Skill, script (chemin relatif) et début de commande d'un lancement ; SkillError
    s'il ne peut pas avoir lieu (script inconnu, pas un script, interpréteur absent).
    Vérifié avant de demander l'accord de l'utilisateur."""
    skill = library.require(ref)
    wanted = str(script or "").strip()
    found = skill.find_file(wanted) if wanted else None
    if found is None:
        scripts = runnable_files(skill)
        raise SkillError("skills.error.scriptNotFound", name=skill.name, file=wanted or "?",
                         files=", ".join(scripts) or "—")
    if not is_runnable(found):
        raise SkillError("skills.error.notAScript", name=skill.name, file=found)
    command = interpreter(found)
    if command is None:
        raise SkillError("skills.error.noInterpreter", name=skill.name, file=found,
                         needs=missing_interpreter(found))
    return skill, found, command


def run(library: SkillLibrary, ref: str, script: str, args: Sequence[str] = (), *,
        attachments: Sequence[Tuple[str, str]] = (), inputs: Optional[Dict[str, str]] = None,
        timeout: Optional[float] = None, should_stop: Optional[Callable[[], bool]] = None,
        expected: Optional[Dict[str, str]] = None) -> ScriptRun:
    """
    Lance un script du skill dans son dossier de travail (l'accord de l'utilisateur
    est déjà donné). attachments : fichiers joints, (chemin, nom), copiés dans le
    dossier ; inputs : fichiers texte écrits par le modèle (nom → contenu) ;
    timeout : RUN_TIMEOUT par défaut ; expected : empreintes des fichiers que
    l'utilisateur vient d'accepter (ScriptReview.files), sinon celles de sa dernière
    validation. Si la copie qui va tourner n'est pas exactement celle-là (ou que rien
    n'est validé), rien n'est lancé.
    """
    limit = float(RUN_TIMEOUT if timeout is None else timeout)
    skill, found, command = resolve(library, ref, script)
    if expected is None:
        approval = library.script_approval(skill.id)
        if approval is None:
            raise SkillError("skills.error.scriptsNotApproved", name=skill.name)
        expected = approval["files"]
    folder = work_dir(skill)
    folder.mkdir(parents=True, exist_ok=True)
    copies = _sync(skill, folder)
    if copies != dict(expected):
        logger.warning("Script de skill refusé : %s a changé depuis l'accord", skill.name)
        raise SkillError("skills.error.scriptsChanged", name=skill.name)
    skill_files = list(copies)
    written = _write_inputs(folder, dict(inputs or {}), skill_files)
    placed = _place_attachments(folder, attachments, [*skill_files, *written])
    before = _snapshot(folder)
    arguments = [str(arg) for arg in args]
    result = ScriptRun(skill=skill.name, script=found, args=arguments, folder=str(folder),
                       attachments=placed, inputs=written, timeout=limit)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    started = time.monotonic()
    logger.info("Script de skill lancé : %s / %s %s", skill.name, found, arguments)
    try:
        process = subprocess.Popen(  # noqa: S603 - accord de l'utilisateur demandé avant
            [*command, str(PurePosixPath(found)).replace("/", os.sep), *arguments],
            cwd=str(folder), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env=env, creationflags=flags,
            start_new_session=os.name != "nt")
    except OSError as exc:
        raise SkillError("skills.error.scriptFailed", name=skill.name, file=found,
                         error=exc) from exc
    deadline = started + max(1.0, limit)
    while True:
        try:
            out, err = process.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            if should_stop is not None and should_stop():
                result.stopped = True
            elif time.monotonic() > deadline:
                result.timed_out = True
            else:
                continue
            _kill_tree(process)
            out, err = process.communicate()
            break
    result.seconds = time.monotonic() - started
    result.exit_code = process.returncode
    result.stdout, result.stderr = _decode(out or b""), _decode(err or b"")
    after = _snapshot(folder)
    result.produced = [str(folder / PurePosixPath(relative)) for relative, stamp
                       in sorted(after.items()) if before.get(relative) != stamp]
    return result
