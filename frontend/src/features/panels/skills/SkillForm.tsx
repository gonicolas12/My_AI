/*
 * Création ou modification d'un skill à la main (panneau Skills) : nom,
 * description, instructions en Markdown. Les autres champs de son SKILL.md
 * (license, metadata…) et ses autres fichiers restent tels quels.
 */

import { LoaderCircle } from 'lucide-react';
import { type ChangeEvent, type ReactNode, useId, useState } from 'react';

import { Button } from '../../../components/ui/Button';
import { Dialog } from '../../../components/ui/Dialog';
import { useT } from '../../../i18n';
import { api, type SkillFields, type SkillView } from '../../../lib/api';
import { cn } from '../../../lib/cn';
import { SKILL_DESCRIPTION_MAX, skillName } from './skillName';
import { errorText } from './transfer';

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
  const nameId = useId();
  const descriptionId = useId();
  const instructionsId = useId();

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
    try {
      const saved = await (skill ? api.updateSkill(skill.id, fields) : api.createSkill(fields));
      onSaved(saved);
    } catch (failure) {
      setError(errorText(failure));
      setBusy(false);
    }
  };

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
      <div
        className="space-y-3"
        onKeyDown={(event) => {
          if (event.key === 'Enter' && event.ctrlKey) {
            event.preventDefault();
            void save();
          }
        }}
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
            rows={14}
            spellCheck={false}
            className="block w-full resize-y rounded-md border border-line bg-bg-3 px-2.5 py-2 font-mono text-xs leading-relaxed text-fg placeholder:font-sans placeholder:text-fg-3 focus:border-accent focus:outline-none"
          />
        </Field>
        {error ? (
          <p role="alert" className="text-sm text-error">
            {error}
          </p>
        ) : null}
      </div>
    </Dialog>
  );
}
