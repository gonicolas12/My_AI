/*
 * Volet d'un skill, à droite du panneau Skills (clic sur un skill, ou sur la
 * carte d'une réponse qui l'a créé ou modifié) : sa description, ses
 * instructions rendues, les autres champs de son SKILL.md et ses fichiers. Un
 * clic sur un fichier l'ouvre dans la fenêtre d'aperçu, au-dessus du panneau,
 * ses voisins à côté (‹ k/n ›). Après une modification du modèle, la version
 * d'avant se remet d'un clic (celle qu'elle remplace est gardée à son tour).
 * Un skill qui a des scripts dit où en est la validation de ses fichiers (leur
 * empreinte, ajoutés ou modifiés depuis) et se valide d'ici, comme à l'import.
 */

import { History, LoaderCircle, Pencil, Puzzle, ShieldCheck, Trash2, X } from 'lucide-react';
import { createElement } from 'react';

import { Button, IconButton } from '../../../components/ui/Button';
import { Menu, MenuContent, MenuItem, MenuTrigger } from '../../../components/ui/Menu';
import { type MessageKey, useT } from '../../../i18n';
import type { SkillOrigin, SkillView } from '../../../lib/api';
import { formatSize, formatWhen } from '../../../lib/format';
import { openAttachmentPreview } from '../../../stores/attachmentPreview';
import { Markdown } from '../../chat/markdown/Markdown';
import {
  Fingerprint,
  RemovedFiles,
  ScriptReviewStatus,
  ScriptStateBadge,
} from '../../chat/ScriptReviewView';
import { fileIcon } from '../../preview/fileIcon';
import { skillFiles } from './skillFiles';
import { EXPORT_FORMATS, exportSkill } from './transfer';

const ORIGINS: Record<SkillOrigin, MessageKey> = {
  manual: 'skills.origin.manual',
  import: 'skills.origin.import',
  chat: 'skills.origin.chat',
  code: 'skills.origin.code',
};

interface SkillDetailProps {
  /** null : le skill se charge */
  skill: SkillView | null;
  /** Le skill n'a pas pu être lu : son message */
  error: string;
  onClose: () => void;
  onEdit: () => void;
  onDelete: () => void;
  /** Remet la version gardée avant la dernière modification */
  onRestore: () => void;
  /** La version gardée est en train d'être remise */
  restoring?: boolean;
  /** Valide les fichiers du skill tels qu'ils sont montrés (skill.scripts) */
  onApproveScripts?: () => void;
  /** La validation est en cours */
  approving?: boolean;
}

export function SkillDetail({
  skill,
  error,
  onClose,
  onEdit,
  onDelete,
  onRestore,
  restoring = false,
  onApproveScripts,
  approving = false,
}: SkillDetailProps) {
  const t = useT();
  let body: React.ReactNode;
  if (error) {
    body = (
      <div className="flex h-full items-center justify-center px-6 text-center text-sm text-fg-2">
        {error}
      </div>
    );
  } else if (!skill) {
    body = (
      <div className="flex h-full items-center justify-center gap-2 text-sm text-fg-2">
        <LoaderCircle size={16} className="spin text-accent" />
        {t('common.loading')}
      </div>
    );
  } else {
    const meta = Object.entries(skill.meta);
    const scripts = skill.scripts ?? null;
    const reviewed = new Map(scripts?.files.map((file) => [file.path, file]) ?? []);
    body = (
      <div className="h-full overflow-y-auto px-5 py-4">
        <p className="text-sm text-fg">{skill.description}</p>
        <p className="mt-1.5 text-xs text-fg-3">
          {[t(ORIGINS[skill.origin] ?? 'skills.origin.manual'), formatWhen(skill.updated)]
            .filter(Boolean)
            .join(' · ')}
        </p>
        <p className="mt-2 text-xs text-fg-2">{t('skills.use', { name: skill.name })}</p>

        {skill.previous ? (
          <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-md border border-line bg-bg px-3 py-2">
            <History size={14} className="shrink-0 text-fg-3" aria-hidden />
            <p className="min-w-0 flex-1 text-xs text-fg-2">
              {t(
                skill.previous.by === 'restore'
                  ? 'skills.previous.beforeRestore'
                  : 'skills.previous.beforeModel',
                {
                  when: formatWhen(skill.previous.saved),
                },
              )}
            </p>
            <Button size="sm" variant="secondary" onClick={onRestore} disabled={restoring}>
              {restoring ? <LoaderCircle size={14} className="spin" /> : null}
              {t('skills.previous.restore')}
            </Button>
          </div>
        ) : null}

        {scripts ? (
          <>
            <h3 className="mt-4 mb-1.5 text-2xs font-semibold tracking-wide text-fg-3 uppercase">
              {t('skills.scripts.title')}
            </h3>
            <div className="space-y-2 rounded-md border border-line bg-bg px-3 py-2.5">
              <ScriptReviewStatus review={scripts} panel />
              <RemovedFiles paths={scripts.removed} />
              {scripts.status !== 'approved' && onApproveScripts ? (
                <Button size="sm" variant="primary" onClick={onApproveScripts} disabled={approving}>
                  {approving ? (
                    <LoaderCircle size={14} className="spin" />
                  ) : (
                    <ShieldCheck size={14} />
                  )}
                  {t('skills.scripts.approve')}
                </Button>
              ) : null}
            </div>
          </>
        ) : null}

        <h3 className="mt-4 mb-1.5 text-2xs font-semibold tracking-wide text-fg-3 uppercase">
          {t('skills.detail.instructions')}
        </h3>
        <div className="rounded-md border border-line bg-bg px-4 py-3">
          {skill.instructions ? (
            <Markdown text={skill.instructions} />
          ) : (
            <p className="text-sm text-fg-3">{t('skills.detail.noInstructions')}</p>
          )}
        </div>

        {skill.files.length ? (
          <>
            <h3 className="mt-4 mb-1.5 text-2xs font-semibold tracking-wide text-fg-3 uppercase">
              {t('skills.detail.files')}
            </h3>
            <ul className="-mx-2">
              {skill.files.map((file, index) => {
                // Skill qui a des scripts : l'empreinte de chaque fichier, et ce qui a
                // changé depuis la validation
                const entry = reviewed.get(file.path);
                return (
                  <li key={file.path}>
                    <button
                      type="button"
                      onClick={() => openAttachmentPreview(skillFiles(skill), index)}
                      title={t('skills.detail.openFile', { name: file.path })}
                      className="flex w-full items-center gap-2 rounded-md px-2 py-1 text-start text-sm transition-colors duration-150 hover:bg-hover focus-visible:bg-hover focus-visible:outline-none"
                    >
                      {createElement(fileIcon(file.path), {
                        size: 14,
                        className: 'shrink-0 text-fg-3',
                        'aria-hidden': true,
                      })}
                      <span className="min-w-0 flex-1 truncate font-mono text-xs text-fg">
                        {file.path}
                      </span>
                      {entry ? (
                        <>
                          {scripts?.status === 'changed' ? (
                            <ScriptStateBadge state={entry.state} />
                          ) : null}
                          <Fingerprint value={entry.sha256} />
                        </>
                      ) : null}
                      <span className="shrink-0 text-xs text-fg-3 tabular-nums">
                        {formatSize(file.size)}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </>
        ) : null}

        {meta.length ? (
          <>
            <h3 className="mt-4 mb-1.5 text-2xs font-semibold tracking-wide text-fg-3 uppercase">
              {t('skills.detail.fields')}
            </h3>
            <dl className="space-y-1 text-xs">
              {meta.map(([key, value]) => (
                <div key={key} className="flex gap-2">
                  <dt className="shrink-0 font-mono text-fg-2">{key}</dt>
                  <dd className="min-w-0 break-words text-fg">{value}</dd>
                </div>
              ))}
            </dl>
          </>
        ) : null}
      </div>
    );
  }

  return (
    <section
      aria-label={skill ? skill.name : t('skills.title')}
      className="flex h-full min-h-0 flex-col"
    >
      {/* Aussi haut que l'en-tête du panneau : leurs bordures s'alignent (--aside-header) */}
      <header
        className="flex shrink-0 items-center gap-2 border-b border-line py-3 ps-4 pe-3"
        style={{ minHeight: 'var(--aside-header, 3.5rem)' }}
      >
        <Puzzle size={16} className="shrink-0 text-accent" aria-hidden />
        <span className="min-w-0 flex-1 truncate font-mono text-sm font-semibold">
          {skill?.name ?? ''}
        </span>
        {skill ? (
          <>
            <Button size="sm" variant="secondary" onClick={onEdit}>
              <Pencil size={14} /> {t('common.edit')}
            </Button>
            <Menu>
              <MenuTrigger asChild>
                <Button size="sm" variant="secondary">
                  {t('skills.export')}
                </Button>
              </MenuTrigger>
              <MenuContent align="end" label={t('skills.export')}>
                {EXPORT_FORMATS.map(({ format, label }) => (
                  <MenuItem key={format} onSelect={() => void exportSkill(skill, format)}>
                    {t(label)}
                  </MenuItem>
                ))}
              </MenuContent>
            </Menu>
            <IconButton label={t('common.delete')} onClick={onDelete} className="hover:text-error!">
              <Trash2 size={15} />
            </IconButton>
          </>
        ) : null}
        <IconButton tooltipSide="left" label={t('skills.detail.close')} onClick={onClose}>
          <X size={17} />
        </IconButton>
      </header>
      <div className="relative min-h-0 flex-1 bg-bg-2">{body}</div>
    </section>
  );
}
