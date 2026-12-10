/*
 * Revue des fichiers d'un skill avant un de ses scripts (skill_tools.script_review_view) :
 * chaque fichier a son empreinte SHA-256, comparée à celle que l'utilisateur a validée.
 * Rien de validé : le code des scripts ; validés et inchangés : le code du script lancé,
 * replié ; modifiés depuis : les lignes changées d'un script modifié, le code d'un script
 * ajouté, les fichiers retirés. Boîte d'accord du chat, carte de la conversation Code,
 * et, sans le code, volet du panneau Skills et écran d'import.
 */

import {
  FileCode,
  FileMinus,
  FileText,
  ShieldAlert,
  ShieldCheck,
  TriangleAlert,
} from 'lucide-react';
import { createElement } from 'react';

import { type MessageKey, useT } from '../../i18n';
import { cn } from '../../lib/cn';
import type { ScriptReview, ScriptReviewFile } from '../../lib/events';
import { formatSize, formatWhen } from '../../lib/format';
import { ChangeLine } from './SkillChangeView';

const STATES: Record<Exclude<ScriptReviewFile['state'], 'same'>, MessageKey> = {
  added: 'scriptReview.state.added',
  modified: 'scriptReview.state.modified',
};

/** Fichier ajouté ou modifié depuis la validation (rien pour un fichier inchangé) */
export function ScriptStateBadge({ state }: { state: ScriptReviewFile['state'] }) {
  const t = useT();
  if (state === 'same') return null;
  return (
    <span
      className={cn(
        'shrink-0 rounded px-1.5 text-2xs font-medium',
        state === 'added' ? 'bg-success-soft text-success' : 'bg-warning-soft text-warning',
      )}
    >
      {t(STATES[state])}
    </span>
  );
}

/** Début de l'empreinte SHA-256 d'un fichier ; l'empreinte entière en info-bulle */
export function Fingerprint({ value }: { value: string }) {
  const t = useT();
  return (
    <span
      className="shrink-0 font-mono text-2xs text-fg-3"
      title={t('scriptReview.fingerprint', { value })}
      dir="ltr"
    >
      {value.slice(0, 12)}
    </span>
  );
}

/**
 * Où en est la validation des fichiers d'un skill : rien de validé, validés et
 * inchangés depuis, modifiés depuis. panel : le volet du panneau Skills, qui ne
 * montre pas ce qui a changé (l'accord avant le script le montrera).
 */
export function ScriptReviewStatus({ review, panel }: { review: ScriptReview; panel?: boolean }) {
  const t = useT();
  const when = formatWhen(review.approved);
  if (review.status === 'approved') {
    return (
      <p className="flex items-start gap-2 text-sm text-success">
        <ShieldCheck size={15} className="mt-0.5 shrink-0" aria-hidden />
        {t('scriptReview.approved', { when })}
      </p>
    );
  }
  const changed = review.status === 'changed';
  return (
    <p className="flex items-start gap-2 text-sm text-warning" role={changed ? 'alert' : undefined}>
      {createElement(changed ? TriangleAlert : ShieldAlert, {
        size: 15,
        className: 'mt-0.5 shrink-0',
        'aria-hidden': true,
      })}
      {changed
        ? t(panel ? 'skills.scripts.changed' : 'scriptReview.changed', { when })
        : t('scriptReview.new')}
    </p>
  );
}

/** Fichiers du skill avec leur empreinte ; onOpen : un clic ouvre le fichier */
export function ScriptFileList({
  files,
  onOpen,
}: {
  files: ScriptReviewFile[];
  onOpen?: (path: string) => void;
}) {
  return (
    <ul className="space-y-0.5">
      {files.map((file) => {
        const content = (
          <>
            {createElement(file.script ? FileCode : FileText, {
              size: 13,
              className: 'shrink-0 text-fg-3',
              'aria-hidden': true,
            })}
            <span className="min-w-0 flex-1 truncate font-mono text-xs text-fg" dir="ltr">
              {file.path}
            </span>
            <ScriptStateBadge state={file.state} />
            <Fingerprint value={file.sha256} />
            <span className="shrink-0 text-xs text-fg-3 tabular-nums">{formatSize(file.size)}</span>
          </>
        );
        return (
          <li key={file.path}>
            {onOpen ? (
              <button
                type="button"
                onClick={() => onOpen(file.path)}
                className="flex w-full items-center gap-2 rounded-md px-2 py-1 text-start transition-colors duration-150 hover:bg-hover focus-visible:bg-hover focus-visible:outline-none"
              >
                {content}
              </button>
            ) : (
              <div className="flex items-center gap-2 px-2 py-0.5">{content}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Fichiers retirés depuis la validation */
export function RemovedFiles({ paths }: { paths: string[] }) {
  const t = useT();
  if (!paths.length) return null;
  return (
    <div>
      <p className="mb-1 text-xs text-fg-3">{t('skillChange.filesRemoved')}</p>
      <ul className="space-y-0.5">
        {paths.map((path) => (
          <li key={path} className="flex items-center gap-1.5 text-xs text-fg">
            <FileMinus size={12} className="shrink-0 text-fg-3" aria-hidden />
            <span className="min-w-0 truncate font-mono" dir="ltr">
              {path}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Un script de la revue : ses lignes changées, ou son code */
function ScriptBlock({ file, bare }: { file: ScriptReviewFile; bare?: boolean }) {
  const t = useT();
  return (
    <div>
      {bare ? null : (
        <p className="mb-1 flex items-center gap-2 text-xs text-fg-3">
          <FileCode size={12} className="shrink-0" aria-hidden />
          <span className="min-w-0 truncate font-mono text-fg" dir="ltr">
            {file.path}
          </span>
          <ScriptStateBadge state={file.state} />
          {file.lines ? (
            <>
              <span className="font-mono text-error">−{file.lines_removed ?? 0}</span>
              <span className="font-mono text-success">+{file.lines_added ?? 0}</span>
            </>
          ) : null}
        </p>
      )}
      {file.lines ? (
        <div
          dir="ltr"
          className="max-h-72 overflow-auto rounded-md border border-line bg-bg py-1 font-mono text-xs leading-relaxed"
        >
          {file.lines.map((line, index) => (
            <ChangeLine key={index} line={line} />
          ))}
        </div>
      ) : file.code !== undefined ? (
        <pre
          dir="ltr"
          className="max-h-72 overflow-auto rounded-md border border-line bg-bg px-2.5 py-2 font-mono text-xs leading-relaxed whitespace-pre text-fg"
        >
          {file.code}
        </pre>
      ) : null}
      {file.hidden ? (
        <p className="mt-1 text-xs text-fg-3">{t('skillChange.hidden', { count: file.hidden })}</p>
      ) : null}
      {file.more ? (
        <p className="mt-1 text-xs text-fg-3">{t('scriptReview.more', { count: file.more })}</p>
      ) : null}
      {file.unread ? <p className="text-xs text-fg-3">{t('scriptReview.unread')}</p> : null}
    </div>
  );
}

/**
 * Revue des fichiers d'un skill, montrée avec l'accord avant un de ses scripts : où en
 * est leur validation, le code ou les lignes changées des scripts qu'il faut lire, les
 * fichiers retirés, puis tous les fichiers avec leur empreinte (repliés).
 */
export function ScriptReviewView({ review }: { review: ScriptReview }) {
  const t = useT();
  const shown = review.files.filter(
    (file) => file.code !== undefined || file.lines !== undefined || file.unread,
  );
  const folded = review.status === 'approved';
  return (
    <div className="space-y-3">
      <ScriptReviewStatus review={review} />
      {shown.map((file) =>
        folded ? (
          <details key={file.path} className="rounded-md border border-line">
            <summary className="cursor-pointer px-3 py-1.5 text-xs text-fg-2 select-none">
              {t('scriptReview.showCode', { path: file.path })}
            </summary>
            <div className="px-3 pb-2.5">
              <ScriptBlock file={file} bare />
            </div>
          </details>
        ) : (
          <ScriptBlock key={file.path} file={file} />
        ),
      )}
      <RemovedFiles paths={review.removed} />
      <details className="rounded-md border border-line">
        <summary className="cursor-pointer px-3 py-1.5 text-xs text-fg-2 select-none">
          {t('scriptReview.files', { count: review.files.length })}
        </summary>
        <div className="px-1 pb-1.5">
          <ScriptFileList files={review.files} />
        </div>
      </details>
    </div>
  );
}
