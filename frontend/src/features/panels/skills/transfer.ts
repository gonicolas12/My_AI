/*
 * Import et export des skills (panneau Skills).
 *
 * Import : fichiers .md (SKILL.md), archives .zip et .skill (celles de Claude,
 * de ChatGPT, de Mistral…), dossiers. Dans la fenêtre de l'appli, par leur
 * chemin (dialogue du système, fichiers glissés) ; dans un navigateur, ou pour
 * un fichier sans chemin, leur contenu part d'abord au serveur.
 *
 * Export : au chemin choisi dans le dialogue du système ; dans un navigateur,
 * dans outputs/exports/skills/ (le serveur dit où).
 */

import type { MessageKey } from '../../../i18n';
import {
  ApiError,
  api,
  type SkillExportFormat,
  type SkillImport,
  type SkillSummary,
} from '../../../lib/api';
import { shell } from '../../../lib/shell';
import { notify } from '../../../stores/app';

export const errorText = (error: unknown) =>
  error instanceof ApiError ? error.message : String(error);

/** Formats d'export d'un skill, et leur libellé */
export const EXPORT_FORMATS: { format: SkillExportFormat; label: MessageKey }[] = [
  { format: 'zip', label: 'skills.exportZip' },
  { format: 'skill', label: 'skills.exportSkill' },
  { format: 'md', label: 'skills.exportMd' },
];

/** Types de fichiers acceptés par l'import (champ de fichiers d'un navigateur) */
export const IMPORT_ACCEPT = '.md,.markdown,.zip,.skill';

/** Fichiers sans chemin : envoyés au serveur, leurs chemins pour l'import */
export async function uploadSkillFiles(files: File[]): Promise<string[]> {
  const paths: string[] = [];
  for (const file of files) {
    try {
      paths.push((await api.uploadSkill(file, file.name)).path);
    } catch (error) {
      notify('error', errorText(error));
    }
  }
  return paths;
}

/** Fichiers refusés par un import : un message chacun (le serveur dit lequel et pourquoi) */
export function reportFailures(result: SkillImport): void {
  for (const failure of result.failed) notify('error', failure.error);
}

/** Exporte un skill ; vrai s'il l'a été (dialogue annulé : faux) */
export async function exportSkill(
  skill: SkillSummary,
  format: SkillExportFormat,
): Promise<boolean> {
  let path: string | null = null;
  if (shell.canPickFiles()) {
    path = await shell.saveFile(`${skill.name}.${format}`, format);
    if (!path) return false;
  }
  try {
    await api.exportSkill(skill.id, format, path); // le serveur notifie le chemin
    return true;
  } catch (error) {
    notify('error', errorText(error));
    return false;
  }
}

/** Tous les skills dans une archive .zip, qui se réimporte d'un coup */
export async function exportAllSkills(): Promise<boolean> {
  let path: string | null = null;
  if (shell.canPickFiles()) {
    path = await shell.saveFile('skills.zip', 'zip');
    if (!path) return false;
  }
  try {
    await api.exportSkills(path);
    return true;
  } catch (error) {
    notify('error', errorText(error));
    return false;
  }
}
