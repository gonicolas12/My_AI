/*
 * Carte d'un skill qu'une réponse a créé ou modifié (outils create_skill et
 * update_skill du modèle), sous la réponse comme celle d'un fichier généré, dans
 * le chat comme sur la page Code. Un clic ouvre le panneau Skills sur lui.
 *
 * Fenêtre seulement : sur le téléphone et dans VS Code, la réponse n'a que son
 * texte (et la ligne de l'outil sur la vue Code).
 */

import { Puzzle } from 'lucide-react';

import { useT } from '../../i18n';
import type { SkillCardView } from '../../lib/events';
import { showSkill } from '../../stores/skills';

export function SkillCard({ skill }: { skill: SkillCardView }) {
  const t = useT();
  const label = t('chat.skill.open', { name: skill.name });
  return (
    <div className="my-2 flex w-full max-w-md items-center gap-3 rounded-lg border border-line bg-bg-2 py-2 ps-2.5 pe-3">
      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-accent-soft text-accent">
        <Puzzle size={18} />
      </span>
      <button
        type="button"
        onClick={() => showSkill(skill.id, skill.name)}
        aria-label={label}
        title={label}
        className="group min-w-0 flex-1 text-start"
      >
        <span className="block truncate font-mono text-sm font-medium text-link underline decoration-link/45 underline-offset-2 group-hover:decoration-link">
          {skill.name}
        </span>
        <span className="block truncate text-xs text-fg-3">
          {skill.action === 'created' ? t('chat.skill.created') : t('chat.skill.updated')}
          {skill.description ? ` · ${skill.description}` : ''}
        </span>
      </button>
    </div>
  );
}

export function SkillCards({ skills }: { skills: readonly SkillCardView[] }) {
  if (!skills.length) return null;
  return (
    <>
      {skills.map((skill) => (
        <SkillCard key={skill.id} skill={skill} />
      ))}
    </>
  );
}
