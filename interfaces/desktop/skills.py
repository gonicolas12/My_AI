"""
Skills de la fenêtre (panneau Skills)

Savoir-faire réutilisables au format SKILL.md (core/skills.py) : liste,
détail, création à la main, modification, fichiers ajoutés ou retirés,
activation, suppression, import (.md, .zip, .skill, dossier) et export (.zip,
.skill, SKILL.md seul, ou tous d'un coup), retour à la version d'avant la
dernière modification du modèle, validation des fichiers d'un skill qui a des
scripts (leurs empreintes, core/skill_scripts.py). La bibliothèque est celle du
processus, que le chat et la conversation Code modifient aussi : chaque changement,
d'où qu'il vienne, est publié à la fenêtre (skills.changed), qui relit le panneau
ouvert.
"""

import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from core import skill_scripts
from core import skills as skills_module
from core.skill_tools import script_review_view
from core.skills import Skill, SkillConflict, SkillError, SkillLibrary
from utils.logger import setup_logger

logger = setup_logger("desktop_skills")

# Fichier reçu sans chemin (navigateur, glisser-déposer) : un dossier par envoi
UPLOAD_DIR = Path("temp") / "skills_import"


class SkillsError(Exception):
    """Action refusée : message affiché. conflict : noms déjà pris (import)."""

    def __init__(self, message: str, conflict: Optional[List[str]] = None):
        super().__init__(message)
        self.conflict = conflict or []


def _run(func: Callable, *args: Any, **kwargs: Any) -> Any:
    try:
        return func(*args, **kwargs)
    except SkillConflict as exc:
        raise SkillsError(str(exc), conflict=exc.names) from exc
    except SkillError as exc:
        raise SkillsError(str(exc)) from exc
    except OSError as exc:
        logger.warning("Skills : %s", exc)
        raise SkillsError(str(exc)) from exc


class SkillsService:
    """Lecture et modification des skills pour le panneau."""

    def __init__(self, library: Optional[Callable[[], SkillLibrary]] = None):
        """
        Args:
            library: bibliothèque des skills (par défaut celle du processus,
                core.skills.library)
        """
        self._library = library or skills_module.library

    def library(self) -> SkillLibrary:
        return self._library()

    def list(self) -> List[Dict[str, Any]]:
        """Tous les skills (résumés, et file_count : leurs autres fichiers), par nom."""
        views = []
        for skill in _run(self._library().list):
            view = skill.summary()
            view["file_count"] = len(skill.files())
            views.append(view)
        return views

    def _view(self, skill: Skill) -> Dict[str, Any]:
        """Tout le skill (Skill.view), la version gardée avant la dernière modification
        du modèle (SkillLibrary.previous : None s'il n'en a pas) et, s'il a des
        scripts, ses fichiers comparés à ceux que l'utilisateur a validés (scripts :
        skill_tools.script_review_view, sans le code : un clic ouvre le fichier)."""
        library = self._library()
        view = skill.view()
        view["previous"] = _run(library.previous, skill.id)
        view["scripts"] = None
        if skill_scripts.runnable_files(skill):
            checked = _run(skill_scripts.review, library, skill)
            view["scripts"] = script_review_view(checked, code=False)
        return view

    def get(self, skill_id: str) -> Dict[str, Any]:
        """Un skill entier : instructions, autres champs de l'en-tête, fichiers, version
        précédente, validation de ses scripts."""
        return self._view(_run(self._library().require, skill_id))

    def approve_scripts(self, skill_id: str, files: Dict[str, str]) -> Dict[str, Any]:
        """Valide les fichiers du skill tels que le panneau les a montrés (files : chemin
        → empreinte). S'ils ont changé depuis, rien n'est validé : l'utilisateur les
        relit d'abord."""
        library = self._library()
        skill = _run(library.require, skill_id)
        checked = _run(skill_scripts.review, library, skill)
        if checked.files != dict(files):
            raise SkillsError(str(SkillError("skills.error.scriptsChangedSince",
                                             name=skill.name)))
        _run(skill_scripts.approve, library, checked)
        return self._view(_run(library.require, skill.id))

    def create(self, fields: Dict[str, str]) -> Dict[str, Any]:
        """Nouveau skill saisi dans le panneau."""
        skill = _run(self._library().create, fields.get("name", ""),
                     fields.get("description", ""), fields.get("instructions", ""),
                     origin="manual")
        return skill.view()

    def update(self, skill_id: str, fields: Dict[str, str]) -> Dict[str, Any]:
        """Nom, description et instructions modifiés ; fichiers et autres champs gardés."""
        skill = _run(self._library().update, skill_id, name=fields.get("name"),
                     description=fields.get("description"),
                     instructions=fields.get("instructions"))
        return self._view(skill)

    def add_files(self, skill_id: str, paths: Sequence[str], folder: str = "") -> Dict[str, Any]:
        """Fichiers ou dossiers du PC ajoutés au skill (dialogue, glisser-déposer) ;
        un fichier du même chemin est remplacé."""
        return self._view(_run(self._library().add_paths, skill_id, list(paths), folder))

    def add_upload(self, skill_id: str, relative: str, data: bytes) -> Dict[str, Any]:
        """Fichier reçu sans chemin (navigateur) ajouté au skill, sous ce chemin."""
        return self._view(_run(self._library().add_files, skill_id, {relative: data}))

    def remove_files(self, skill_id: str, paths: Sequence[str]) -> Dict[str, Any]:
        """Fichiers retirés du skill (chemins relatifs à son dossier)."""
        return self._view(_run(self._library().remove_files, skill_id, list(paths)))

    def restore_previous(self, skill_id: str) -> Dict[str, Any]:
        """Remet la version gardée avant la dernière modification du modèle ; celle
        qu'elle remplace est gardée à son tour."""
        return self._view(_run(self._library().restore_previous, skill_id))

    def folder(self) -> str:
        """Dossier des skills (chemin complet) : la fenêtre en affiche les fichiers."""
        return str(self._library().directory.resolve())

    def set_enabled(self, skill_id: str, enabled: bool) -> Dict[str, Any]:
        """Active ou désactive un skill (désactivé, le modèle ne le voit plus)."""
        return _run(self._library().set_enabled, skill_id, enabled).summary()

    def delete(self, skill_id: str) -> Dict[str, Any]:
        """Supprime un skill et ses fichiers."""
        return _run(self._library().delete, skill_id).summary()

    def import_paths(self, paths: Sequence[str], on_conflict: str = "ask") -> Dict[str, Any]:
        """Importe des fichiers .md, .zip, .skill ou des dossiers.

        Un nom déjà pris, avec on_conflict « ask », lève SkillsError(conflict=noms) :
        rien n'est écrit, la fenêtre demande s'il faut remplacer ou garder les deux.
        """
        return _run(self._library().import_paths, list(paths), on_conflict).view()

    @staticmethod
    def save_upload(filename: str, data: bytes) -> str:
        """Fichier reçu sans chemin (navigateur) : écrit à part, son chemin pour l'import."""
        name = Path(filename or "skill.md").name or "skill.md"
        folder = UPLOAD_DIR / uuid.uuid4().hex[:12]
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        target.write_bytes(data)
        return str(target)

    def export(self, skill_id: str, fmt: str, path: Optional[str]) -> str:
        """Exporte un skill : au chemin choisi dans le dialogue, sinon dans
        outputs/exports/skills/."""
        return str(_run(self._library().export, skill_id, fmt, path or None))

    def export_all(self, path: Optional[str]) -> str:
        """Tous les skills dans une archive .zip (un dossier par skill)."""
        return str(_run(self._library().export_all, path or None))
