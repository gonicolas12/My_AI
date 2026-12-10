"""
Routes des skills (skills.py, panneau Skills)

  GET    /api/skills                     tous les skills (résumés)
  GET    /api/skills/{id}                un skill entier (instructions, fichiers)
  POST   /api/skills                     crée un skill (nom, description, instructions)
  PUT    /api/skills/{id}                le modifie
  PUT    /api/skills/{id}/enabled        l'active ou le désactive
  DELETE /api/skills/{id}                le supprime
  POST   /api/skills/import              importe des fichiers ou dossiers du PC
  POST   /api/skills/upload              reçoit un fichier sans chemin (navigateur), à importer
  POST   /api/skills/{id}/export         l'exporte (.zip, .skill, .md)
  POST   /api/skills/export              les exporte tous (.zip)
  POST   /api/skills/{id}/files          lui ajoute des fichiers ou dossiers du PC
  POST   /api/skills/{id}/files/upload   lui ajoute un fichier reçu sans chemin (navigateur)
  POST   /api/skills/{id}/files/remove   lui retire des fichiers
  POST   /api/skills/{id}/restore        remet la version d'avant la dernière modification
  POST   /api/skills/{id}/scripts/approve  valide ses fichiers tels qu'ils ont été montrés
                                          (empreintes ; refusé s'ils ont changé depuis)

Un import qui trouve des noms déjà pris (on_conflict « ask ») n'écrit rien et
renvoie ces noms (conflict) : la fenêtre demande s'il faut remplacer les skills
existants ou garder les deux.
"""

from typing import TYPE_CHECKING, Dict, List, Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from core.i18n import tr
from core.skills import DESCRIPTION_MAX, FILE_MAX, FILES_MAX, INSTRUCTIONS_MAX, TOTAL_MAX
from interfaces.desktop.skills import SkillsError

if TYPE_CHECKING:  # pragma: no cover
    from interfaces.desktop.lifecycle import DesktopApp


class SkillBody(BaseModel):
    """POST /api/skills, PUT /api/skills/{id}."""

    name: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=DESCRIPTION_MAX * 2)
    instructions: str = Field(default="", max_length=INSTRUCTIONS_MAX + 1000)


class EnabledBody(BaseModel):
    """PUT /api/skills/{id}/enabled."""

    enabled: bool


class ImportBody(BaseModel):
    """POST /api/skills/import : fichiers (.md, .zip, .skill) ou dossiers du PC."""

    paths: List[str] = Field(default_factory=list, max_length=200)
    on_conflict: Literal["ask", "replace", "keep"] = "ask"


class ExportBody(BaseModel):
    """POST /api/skills/{id}/export, POST /api/skills/export."""

    format: Literal["zip", "skill", "md"] = "zip"
    path: Optional[str] = None  # None : outputs/exports/skills/


class FilesBody(BaseModel):
    """POST /api/skills/{id}/files : fichiers ou dossiers du PC à ajouter (folder :
    sous-dossier du skill où les ranger) ; POST /api/skills/{id}/files/remove :
    fichiers du skill à retirer (chemins relatifs à son dossier)."""

    paths: List[str] = Field(default_factory=list, max_length=FILES_MAX)
    folder: str = Field(default="", max_length=500)


class ScriptsBody(BaseModel):
    """POST /api/skills/{id}/scripts/approve : les fichiers du skill tels que le
    panneau les a montrés (chemin relatif → empreinte SHA-256)."""

    files: Dict[str, str] = Field(default_factory=dict, max_length=FILES_MAX)


async def _run(func, *args):
    """Lecture ou écriture des fichiers hors de la boucle ; refus → 409 avec son message."""
    try:
        return await run_in_threadpool(func, *args)
    except SkillsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def register(api: FastAPI, app: "DesktopApp") -> None:
    """Ajoute les routes des skills à l'application."""
    # Routes enregistrées par leurs décorateurs
    # pylint: disable=unused-variable

    @api.get("/api/skills")
    async def skills():
        return {"skills": await _run(app.skills.list)}

    @api.post("/api/skills/import")
    async def import_skills(body: ImportBody):
        try:
            result = await run_in_threadpool(app.skills.import_paths, body.paths,
                                             body.on_conflict)
        except SkillsError as exc:
            if not exc.conflict:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            return {"imported": [], "failed": [], "conflict": exc.conflict,
                    "message": str(exc)}
        if result["imported"]:
            app.notify("success", tr("skills.imported", count=len(result["imported"])))
        return {**result, "conflict": []}

    @api.post("/api/skills/upload")
    async def upload_skill(file: UploadFile = File(...)):
        data = await file.read(TOTAL_MAX + 1)
        if len(data) > TOTAL_MAX:
            raise HTTPException(status_code=413,
                                detail=tr("skills.error.tooBig", source=file.filename or "",
                                          size=TOTAL_MAX // (1024 * 1024)))
        path = await run_in_threadpool(app.skills.save_upload, file.filename or "", data)
        return {"path": path}

    @api.post("/api/skills/export")
    async def export_all_skills(body: ExportBody):
        path = await _run(app.skills.export_all, body.path)
        app.notify("success", tr("skills.exportedAll", path=path))
        return {"path": path}

    @api.post("/api/skills")
    async def create_skill(body: SkillBody):
        skill = await _run(app.skills.create, body.model_dump())
        app.notify("success", tr("skills.created"))
        return skill

    @api.get("/api/skills/{skill_id}")
    async def skill(skill_id: str):
        return await _run(app.skills.get, skill_id)

    @api.put("/api/skills/{skill_id}")
    async def update_skill(skill_id: str, body: SkillBody):
        skill = await _run(app.skills.update, skill_id, body.model_dump())
        app.notify("success", tr("skills.saved"))
        return skill

    @api.put("/api/skills/{skill_id}/enabled")
    async def enable_skill(skill_id: str, body: EnabledBody):
        return await _run(app.skills.set_enabled, skill_id, body.enabled)

    @api.delete("/api/skills/{skill_id}")
    async def delete_skill(skill_id: str):
        await _run(app.skills.delete, skill_id)
        app.notify("success", tr("skills.deleted"))
        return {"ok": True}

    @api.post("/api/skills/{skill_id}/export")
    async def export_skill(skill_id: str, body: ExportBody):
        path = await _run(app.skills.export, skill_id, body.format, body.path)
        app.notify("success", tr("skills.exported", path=path))
        return {"path": path}

    @api.post("/api/skills/{skill_id}/files")
    async def add_skill_files(skill_id: str, body: FilesBody):
        return await _run(app.skills.add_files, skill_id, body.paths, body.folder)

    @api.post("/api/skills/{skill_id}/files/upload")
    async def upload_skill_file(skill_id: str, file: UploadFile = File(...),
                                path: str = Form(default="", max_length=500)):
        data = await file.read(FILE_MAX + 1)
        name = path or file.filename or ""
        if len(data) > FILE_MAX:
            raise HTTPException(status_code=413,
                                detail=tr("skills.error.fileTooBig", source=name,
                                          size=FILE_MAX // (1024 * 1024)))
        return await _run(app.skills.add_upload, skill_id, name, data)

    @api.post("/api/skills/{skill_id}/files/remove")
    async def remove_skill_files(skill_id: str, body: FilesBody):
        return await _run(app.skills.remove_files, skill_id, body.paths)

    @api.post("/api/skills/{skill_id}/restore")
    async def restore_skill(skill_id: str):
        skill = await _run(app.skills.restore_previous, skill_id)
        app.notify("success", tr("skills.restored"))
        return skill

    @api.post("/api/skills/{skill_id}/scripts/approve")
    async def approve_skill_scripts(skill_id: str, body: ScriptsBody):
        skill = await _run(app.skills.approve_scripts, skill_id, body.files)
        app.notify("success", tr("skills.scriptsApproved"))
        return skill
