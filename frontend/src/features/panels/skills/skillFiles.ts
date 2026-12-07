/*
 * Fichiers d'un skill (panneau Skills) : leurs chemins complets pour la fenêtre
 * d'aperçu, et ceux qu'on lui joint avant d'enregistrer (formulaire).
 */

import type { SkillView } from '../../../lib/api';
import type { PreviewFile } from '../../../stores/attachmentPreview';

/** Chemin complet d'un fichier du skill, avec le séparateur de son dossier */
export function skillFilePath(folder: string, relative: string): string {
  const separator = folder.includes('\\') ? '\\' : '/';
  const base = folder.replace(/[\\/]+$/, '');
  return `${base}${separator}${relative.split('/').join(separator)}`;
}

/** Fichiers du skill pour la fenêtre d'aperçu (titre : leur chemin dans le skill) */
export function skillFiles(skill: Pick<SkillView, 'folder' | 'files'>): PreviewFile[] {
  return skill.files.map((file) => ({
    path: skillFilePath(skill.folder, file.path),
    name: file.path,
  }));
}

/** Nom d'un fichier ou d'un dossier du PC (dernier élément de son chemin) */
export function baseName(path: string): string {
  return (
    path
      .replace(/[\\/]+$/, '')
      .split(/[\\/]/)
      .pop() ?? path
  );
}
