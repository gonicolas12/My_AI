import { FileMinus, FilePlus, FileSymlink } from 'lucide-react';

import { useT } from '../../i18n';
import { cn } from '../../lib/cn';
import type { SkillChangeLine, SkillChangePreview } from '../../lib/events';

const MARKS: Record<SkillChangeLine['op'], string> = { same: '', del: '−', add: '+', gap: '' };

function Before({
  label,
  before,
  after,
  mono,
}: {
  label: string;
  before: string;
  after: string;
  mono?: boolean;
}) {
  return (
    <div>
      <p className="mb-1 text-xs text-fg-3">{label}</p>
      <div
        className={cn('overflow-hidden rounded-md border border-line text-xs', mono && 'font-mono')}
      >
        <del
          className="block bg-error-soft px-2.5 py-1 break-words text-fg no-underline"
          dir="auto"
        >
          <span aria-hidden className="me-2 text-error select-none">
            −
          </span>
          {before}
        </del>
        <ins
          className="block bg-success-soft px-2.5 py-1 break-words text-fg no-underline"
          dir="auto"
        >
          <span aria-hidden className="me-2 text-success select-none">
            +
          </span>
          {after}
        </ins>
      </div>
    </div>
  );
}

/** Ligne d'un aperçu : retirée (rouge, −), ajoutée (vert, +), inchangée, ou lignes
 * sautées (⋯). Aussi celles d'un script modifié (ScriptReviewView) */
export function ChangeLine({ line }: { line: SkillChangeLine }) {
  if (line.op === 'gap') {
    return (
      <div className="px-2.5 text-fg-3 select-none" aria-hidden>
        ⋯
      </div>
    );
  }
  const text = line.text || ' ';
  return (
    <div
      className={cn(
        'flex gap-2 px-2.5',
        line.op === 'del' && 'bg-error-soft text-fg',
        line.op === 'add' && 'bg-success-soft text-fg',
        line.op === 'same' && 'text-fg-3',
      )}
    >
      <span
        aria-hidden
        className={cn(
          'w-3 shrink-0 select-none',
          line.op === 'del' && 'text-error',
          line.op === 'add' && 'text-success',
        )}
      >
        {MARKS[line.op]}
      </span>
      {line.op === 'del' ? (
        <del className="min-w-0 break-words whitespace-pre-wrap no-underline" dir="auto">
          {text}
        </del>
      ) : line.op === 'add' ? (
        <ins className="min-w-0 break-words whitespace-pre-wrap no-underline" dir="auto">
          {text}
        </ins>
      ) : (
        <span className="min-w-0 break-words whitespace-pre-wrap" dir="auto">
          {text}
        </span>
      )}
    </div>
  );
}

function Files({
  icon: Icon,
  label,
  paths,
}: {
  icon: typeof FilePlus;
  label: string;
  paths: string[];
}) {
  if (!paths.length) return null;
  return (
    <div>
      <p className="mb-1 text-xs text-fg-3">{label}</p>
      <ul className="space-y-0.5">
        {paths.map((path) => (
          <li key={path} className="flex items-center gap-1.5 text-xs text-fg">
            <Icon size={12} className="shrink-0 text-fg-3" />
            <span className="min-w-0 truncate font-mono" dir="ltr">
              {path}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * Ce que change une modification d'un skill par le modèle (update_skill), montré
 * avant l'accord de l'utilisateur : nom et description avant/après, lignes retirées
 * (rouge, −) et ajoutées (vert, +) des instructions avec deux lignes autour, fichiers
 * ajoutés, remplacés ou retirés. Boîte d'accord du chat et carte de la conversation
 * Code.
 */
export function SkillChangeView({ preview }: { preview: SkillChangePreview }) {
  const t = useT();
  return (
    <div className="space-y-3">
      {preview.name ? (
        <Before
          label={t('skillChange.name')}
          before={preview.name.before}
          after={preview.name.after}
          mono
        />
      ) : null}
      {preview.description ? (
        <Before
          label={t('skillChange.description')}
          before={preview.description.before}
          after={preview.description.after}
        />
      ) : null}
      {preview.lines.length ? (
        <div>
          <p className="mb-1 flex items-center gap-2 text-xs text-fg-3">
            {t('skillChange.instructions')}
            <span className="font-mono text-error">−{preview.removed}</span>
            <span className="font-mono text-success">+{preview.added}</span>
          </p>
          <div className="max-h-72 overflow-auto rounded-md border border-line bg-bg py-1 font-mono text-xs leading-relaxed">
            {preview.lines.map((line, index) => (
              <ChangeLine key={index} line={line} />
            ))}
          </div>
          {preview.hidden ? (
            <p className="mt-1 text-xs text-fg-3">
              {t('skillChange.hidden', { count: preview.hidden })}
            </p>
          ) : null}
        </div>
      ) : null}
      <Files icon={FilePlus} label={t('skillChange.filesAdded')} paths={preview.files_added} />
      <Files
        icon={FileSymlink}
        label={t('skillChange.filesReplaced')}
        paths={preview.files_replaced}
      />
      <Files icon={FileMinus} label={t('skillChange.filesRemoved')} paths={preview.files_removed} />
    </div>
  );
}
