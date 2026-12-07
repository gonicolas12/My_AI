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
"""

from __future__ import annotations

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

from core.skills import SKILL_FILE, Skill, SkillError, SkillLibrary, _safe_relative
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


# ── Préparation du dossier de travail ────────────────────────────────────────


def _same(source: Path, target: Path) -> bool:
    try:
        one, two = source.stat(), target.stat()
    except OSError:
        return False
    return one.st_size == two.st_size and int(one.st_mtime) == int(two.st_mtime)


def _sync(skill: Skill, folder: Path) -> List[str]:
    """Copie les fichiers du skill (sans SKILL.md) dans son dossier de travail, ceux qui
    ont changé seulement (copie modifiée par un script : remise comme dans le skill)."""
    copied = []
    for relative, _size in skill.files():
        source = skill.folder / PurePosixPath(relative)
        target = folder / PurePosixPath(relative)
        if _same(source, target):
            copied.append(relative)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied.append(relative)
    return copied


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
        """Compte rendu du lancement pour le modèle (en français, comme ses consignes)."""
        command = " ".join([self.script, *self.args])
        if self.timed_out:
            state = f"arrêté au bout de {self.timeout:.0f} s : il ne s'était pas terminé"
        elif self.stopped:
            state = "arrêté : l'utilisateur a arrêté la réponse"
        else:
            state = f"code de sortie {self.exit_code}, {self.seconds:.1f} s"
        lines = [f"Script « {command} » du skill « {self.skill} » lancé dans {self.folder} "
                 f"({state})."]
        if self.attachments:
            lines.append("Fichiers joints copiés dans ce dossier : "
                         + ", ".join(self.attachments) + ".")
        out, err = _clip_pair(self.stdout.strip(), self.stderr.strip())
        lines.append(f"Sortie :\n{out}" if out else "Sortie : (rien)")
        if err:
            lines.append(f"Erreurs :\n{err}")
        missing = _MISSING_MODULE.search(self.stderr)
        if missing:
            lines.append(f"Il manque le module Python « {missing.group(1)} » : ce script ne "
                         "peut pas tourner ici. Dis-le à l'utilisateur (il s'installe avec pip "
                         "install), et n'invente aucun résultat.")
        elif not self.ok:
            lines.append("Le script n'a pas abouti : dis-le à l'utilisateur, avec l'erreur, "
                         "et n'invente aucun résultat.")
        if self.produced:
            shown = [os.path.relpath(path, self.folder) for path in
                     self.produced[:PRODUCED_LISTED_MAX]]
            more = len(self.produced) - len(shown)
            lines.append("Fichiers créés ou modifiés dans ce dossier : " + ", ".join(shown)
                         + (f" et {more} autres" if more > 0 else "") + ".")
        return "\n".join(lines)


def _clip(text: str, limit: int) -> str:
    """Début et fin d'une sortie trop longue (l'erreur est souvent à la fin)."""
    if len(text) <= limit:
        return text
    head = limit // 3
    tail = limit - head
    return (f"{text[:head]}\n[… {len(text) - limit} caractères coupés …]\n"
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
        timeout: Optional[float] = None,
        should_stop: Optional[Callable[[], bool]] = None) -> ScriptRun:
    """
    Lance un script du skill dans son dossier de travail (l'accord de l'utilisateur
    est déjà donné). attachments : fichiers joints, (chemin, nom), copiés dans le
    dossier ; inputs : fichiers texte écrits par le modèle (nom → contenu) ;
    timeout : RUN_TIMEOUT par défaut.
    """
    limit = float(RUN_TIMEOUT if timeout is None else timeout)
    skill, found, command = resolve(library, ref, script)
    folder = work_dir(skill)
    folder.mkdir(parents=True, exist_ok=True)
    skill_files = _sync(skill, folder)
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
