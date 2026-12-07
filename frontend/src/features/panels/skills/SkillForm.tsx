/*
 * Création ou modification d'un skill à la main (panneau Skills) : nom,
 * description, instructions en Markdown, et ses fichiers (références, modèles,
 * scripts) : joints par le bouton ou glissés sur le formulaire, retirés d'un
 * clic, le tout à l'enregistrement. Les autres champs de son SKILL.md (license,
 * metadata…) restent tels quels.
 */

import { LoaderCircle, Paperclip, Undo2, X } from 'lucide-react';
import {
  type ChangeEvent,
  createElement,
  type DragEvent,
  type ReactNode,
  useCallback,
  useId,
  useMemo,
  useRef,
  useState,
} from 'react';

import { Button, IconButton } from '../../../components/ui/Button';
import { Dialog } from '../../../components/ui/Dialog';
import { useT } from '../../../i18n';
import { api, type SkillFields, type SkillView } from '../../../lib/api';
import { cn } from '../../../lib/cn';
import { formatSize } from '../../../lib/format';
import { shell } from '../../../lib/shell';
import { notify } from '../../../stores/app';
import { type DropTarget, useFileDrop } from '../../chat/useFileDrop';
import { fileIcon } from '../../preview/fileIcon';
import { baseName } from './skillFiles';
import { SKILL_DESCRIPTION_MAX, skillName } from './skillName';
import { errorText } from './transfer';

/** Taille d'un fichier joint, au plus (core/skills.py, FILE_MAX) */
const FILE_MAX_MB = 10;

/** Fichier joint au skill, envoyé à l'enregistrement */
interface Pending {
  /** Nom dans le skill (un dossier : son nom, ses fichiers dessous) */
  name: string;
  /** Fenêtre de l'appli : chemin du fichier ou du dossier sur le PC */
  path?: string;
  /** Navigateur : son contenu */
  file?: File;
}

/** Les nouveaux fichiers à la suite des autres ; un même nom : le dernier joint */
function merge(current: Pending[], added: Pending[]): Pending[] {
  const names = new Set(added.map((item) => item.name));
  return [...current.filter((item) => !names.has(item.name)), ...added];
}

const inputClass =
  'h-9 w-full rounded-md border border-line bg-bg-3 px-2.5 text-sm text-fg placeholder:text-fg-3 focus:border-accent focus:outline-none';

function Field({
  label,
  hint,
  htmlFor,
  children,
}: {
  label: string;
  hint: string;
  htmlFor: string;
  children: ReactNode;
}) {
  return (
    <div>
      <label htmlFor={htmlFor} className="mb-1.5 block text-sm font-medium">
        {label} <span className="font-normal text-fg-3">({hint})</span>
      </label>
      {children}
    </div>
  );
}

/** Un fichier du skill, ou joint à lui : nom, taille, mention, action */
function FileRow({
  name,
  size,
  badge,
  muted = false,
  accent = false,
  action,
}: {
  name: string;
  size?: number | undefined;
  badge: string;
  muted?: boolean;
  accent?: boolean;
  action: ReactNode;
}) {
  return (
    <li className="flex items-center gap-2 rounded-sm px-1 py-0.5 text-sm">
      {createElement(fileIcon(name), {
        size: 14,
        className: 'shrink-0 text-fg-3',
        'aria-hidden': true,
      })}
      <span
        className={cn(
          'min-w-0 flex-1 truncate font-mono text-xs',
          muted ? 'text-fg-3 line-through' : 'text-fg',
        )}
        title={name}
      >
        {name}
      </span>
      {badge ? (
        <span
          className={cn(
            'shrink-0 rounded-sm px-1 text-2xs font-medium',
            accent ? 'bg-accent-soft text-accent' : 'bg-bg-3 text-fg-2',
          )}
        >
          {badge}
        </span>
      ) : null}
      {size !== undefined ? (
        <span className="shrink-0 text-xs text-fg-3 tabular-nums">{formatSize(size)}</span>
      ) : null}
      {action}
    </li>
  );
}

interface SkillFormProps {
  /** Skill modifié ; null : nouveau skill */
  skill: SkillView | null;
  onClose: () => void;
  onSaved: (skill: SkillView) => void;
}

export function SkillForm({ skill, onClose, onSaved }: SkillFormProps) {
  const t = useT();
  const [fields, setFields] = useState<SkillFields>(() => ({
    name: skill?.name ?? '',
    description: skill?.description ?? '',
    instructions: skill?.instructions ?? '',
  }));
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  // Fichiers joints et fichiers retirés, appliqués à l'enregistrement
  const [added, setAdded] = useState<Pending[]>([]);
  const [removed, setRemoved] = useState<string[]>([]);
  const [dropping, setDropping] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const nameId = useId();
  const descriptionId = useId();
  const instructionsId = useId();

  const addPaths = useCallback((paths: string[]) => {
    if (paths.length)
      setAdded((current) =>
        merge(
          current,
          paths.map((path) => ({ name: baseName(path), path })),
        ),
      );
  }, []);

  const addUploads = useCallback(
    (files: File[]) => {
      const fitting = files.filter((file) => {
        if (file.size <= FILE_MAX_MB * 1024 * 1024) return true;
        notify('error', t('skills.attach.tooBig', { name: file.name, size: FILE_MAX_MB }));
        return false;
      });
      if (fitting.length)
        setAdded((current) =>
          merge(
            current,
            fitting.map((file) => ({ name: file.name, file })),
          ),
        );
    },
    [t],
  );

  // Fichiers glissés sur le formulaire : par leur chemin dans la fenêtre de l'appli,
  // par leur contenu dans un navigateur (un dossier, seulement dans la fenêtre)
  const dropTarget = useMemo<DropTarget>(
    () => ({ onPaths: addPaths, onFiles: addUploads, setDropping }),
    [addPaths, addUploads],
  );
  const drop = useFileDrop('skillFiles', dropTarget);
  // Le panneau, derrière, importe les skills qu'on y dépose : pas ceux-ci
  const dropHandlers = {
    onDragOver(event: DragEvent) {
      event.stopPropagation();
      drop.onDragOver(event);
    },
    onDrop(event: DragEvent) {
      event.stopPropagation();
      drop.onDrop(event);
    },
  };

  const chooseFiles = async () => {
    if (!shell.canPickFiles()) {
      fileInput.current?.click();
      return;
    }
    addPaths(await shell.pickFiles('All'));
  };

  const change =
    (name: keyof SkillFields) => (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setFields((current) => ({ ...current, [name]: event.target.value }));

  const slug = skillName(fields.name);
  const length = fields.description.trim().length;

  const save = async () => {
    // Contrôles du serveur (core/skills.py), refaits ici pour répondre tout de suite
    if (!slug) {
      setError(t('skills.error.name'));
      return;
    }
    if (!length) {
      setError(t('skills.error.description'));
      return;
    }
    if (length > SKILL_DESCRIPTION_MAX) {
      setError(t('skills.error.descriptionTooLong', { max: SKILL_DESCRIPTION_MAX }));
      return;
    }
    if (!fields.instructions.trim()) {
      setError(t('skills.error.instructions'));
      return;
    }
    setBusy(true);
    setError('');
    let saved: SkillView;
    try {
      saved = await (skill ? api.updateSkill(skill.id, fields) : api.createSkill(fields));
    } catch (failure) {
      setError(errorText(failure));
      setBusy(false);
      return;
    }
    // Puis ses fichiers : retirés d'abord (un fichier remplacé est joint à nouveau),
    // joints ensuite. Un refus (fichier trop gros…) est signalé, le skill reste enregistré
    try {
      const gone = removed.filter((path) => !added.some((item) => item.name === path));
      if (gone.length) saved = await api.removeSkillFiles(saved.id, gone);
      const paths = added.flatMap((item) => (item.path ? [item.path] : []));
      if (paths.length) saved = await api.addSkillFiles(saved.id, paths);
      for (const item of added) {
        if (item.file) saved = await api.uploadSkillFile(saved.id, item.file, item.name);
      }
    } catch (failure) {
      notify('error', errorText(failure));
    }
    onSaved(saved);
  };

  const existing = skill?.files ?? [];
  const existingNames = new Set(existing.map((file) => file.path));

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={skill ? t('skills.edit') : t('skills.new')}
      width={720}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button variant="primary" onClick={() => void save()} disabled={busy}>
            {busy ? <LoaderCircle size={15} className="spin" /> : null}
            {t('common.save')}
          </Button>
        </>
      }
    >
      {/* Petit écran : les champs défilent, Annuler et Enregistrer restent visibles */}
      <div
        className="-me-2 max-h-[calc(100vh-13rem)] space-y-3 overflow-y-auto pe-2"
        onKeyDown={(event) => {
          if (event.key === 'Enter' && event.ctrlKey) {
            event.preventDefault();
            void save();
          }
        }}
        {...dropHandlers}
      >
        <Field label={t('skills.field.name')} hint={t('skills.field.nameHint')} htmlFor={nameId}>
          <input
            id={nameId}
            value={fields.name}
            onChange={change('name')}
            placeholder={t('skills.field.namePlaceholder')}
            spellCheck={false}
            autoFocus
            className={cn(inputClass, 'font-mono')}
          />
          {slug && slug !== fields.name.trim() ? (
            <p className="mt-1 text-xs text-fg-3">{t('skills.field.savedAs', { name: slug })}</p>
          ) : null}
        </Field>
        <Field
          label={t('skills.field.description')}
          hint={t('skills.field.descriptionHint')}
          htmlFor={descriptionId}
        >
          <textarea
            id={descriptionId}
            value={fields.description}
            onChange={change('description')}
            placeholder={t('skills.field.descriptionPlaceholder')}
            rows={3}
            className="block w-full resize-y rounded-md border border-line bg-bg-3 px-2.5 py-2 text-sm text-fg placeholder:text-fg-3 focus:border-accent focus:outline-none"
          />
          <p
            className={cn(
              'mt-1 text-end text-xs tabular-nums',
              length > SKILL_DESCRIPTION_MAX ? 'text-error' : 'text-fg-3',
            )}
          >
            {t('skills.field.length', { length, max: SKILL_DESCRIPTION_MAX })}
          </p>
        </Field>
        <Field
          label={t('skills.field.instructions')}
          hint={t('skills.field.instructionsHint')}
          htmlFor={instructionsId}
        >
          <textarea
            id={instructionsId}
            value={fields.instructions}
            onChange={change('instructions')}
            placeholder={t('skills.field.instructionsPlaceholder')}
            rows={10}
            spellCheck={false}
            className="block w-full resize-y rounded-md border border-line bg-bg-3 px-2.5 py-2 font-mono text-xs leading-relaxed text-fg placeholder:font-sans placeholder:text-fg-3 focus:border-accent focus:outline-none"
          />
        </Field>
        <section aria-label={t('skills.field.files')}>
          <div className="mb-1.5 flex items-center gap-2">
            <span className="min-w-0 flex-1 text-sm font-medium">
              {t('skills.field.files')}{' '}
              <span className="font-normal text-fg-3">({t('skills.field.filesHint')})</span>
            </span>
            <Button size="sm" variant="secondary" onClick={() => void chooseFiles()}>
              <Paperclip size={14} /> {t('skills.attach.add')}
            </Button>
          </div>
          <div
            className={cn(
              'rounded-md border border-dashed px-1.5 py-1 transition-colors duration-150',
              dropping ? 'border-accent bg-accent-soft' : 'border-line',
            )}
          >
            {existing.length || added.length ? (
              <ul className="max-h-36 overflow-y-auto">
                {existing.map((file) => {
                  // Remplacé par un fichier joint du même nom : seule la ligne du nouveau reste
                  if (added.some((item) => item.name === file.path)) return null;
                  const gone = removed.includes(file.path);
                  return (
                    <FileRow
                      key={`old:${file.path}`}
                      name={file.path}
                      size={file.size}
                      muted={gone}
                      badge={gone ? t('skills.attach.removed') : ''}
                      action={
                        gone ? (
                          <IconButton
                            size="sm"
                            label={t('skills.attach.keep', { name: file.path })}
                            onClick={() =>
                              setRemoved((current) => current.filter((path) => path !== file.path))
                            }
                          >
                            <Undo2 size={13} />
                          </IconButton>
                        ) : (
                          <IconButton
                            size="sm"
                            label={t('skills.attach.remove', { name: file.path })}
                            onClick={() => setRemoved((current) => [...current, file.path])}
                            className="hover:text-error!"
                          >
                            <X size={13} />
                          </IconButton>
                        )
                      }
                    />
                  );
                })}
                {added.map((item) => (
                  <FileRow
                    key={`new:${item.name}`}
                    name={item.name}
                    size={item.file?.size}
                    badge={
                      existingNames.has(item.name)
                        ? t('skills.attach.replaces')
                        : t('skills.attach.new')
                    }
                    accent
                    action={
                      <IconButton
                        size="sm"
                        label={t('skills.attach.cancel', { name: item.name })}
                        onClick={() =>
                          setAdded((current) => current.filter((other) => other !== item))
                        }
                      >
                        <X size={13} />
                      </IconButton>
                    }
                  />
                ))}
              </ul>
            ) : null}
            <p className="px-1 py-1.5 text-xs text-fg-3">
              {dropping
                ? t('skills.attach.drop')
                : existing.length || added.length
                  ? t('skills.attach.more')
                  : t('skills.attach.empty')}
            </p>
          </div>
          {/* Navigateur : les fichiers choisis partent au serveur à l'enregistrement */}
          <input
            ref={fileInput}
            type="file"
            multiple
            className="hidden"
            data-testid="skill-files-input"
            onChange={(event) => {
              const files = Array.from(event.target.files ?? []);
              event.target.value = '';
              addUploads(files);
            }}
          />
        </section>
        {error ? (
          <p role="alert" className="text-sm text-error">
            {error}
          </p>
        ) : null}
      </div>
    </Dialog>
  );
}
