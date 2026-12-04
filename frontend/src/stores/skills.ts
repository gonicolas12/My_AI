/*
 * Skills : révision de la bibliothèque (événement skills.changed, d'où que vienne
 * le changement : panneau, chat, conversation Code, import), que le panneau
 * ouvert relit, et skill à montrer, venu de la carte d'une réponse.
 */

import { create } from 'zustand';

import { openPanel } from './panels';

/** Skill à ouvrir dans le panneau : son identifiant, son nom s'il a disparu depuis */
export interface SkillFocus {
  id: string;
  name: string;
}

interface SkillsState {
  /** Augmente à chaque changement venu du serveur : le panneau ouvert se relit */
  revision: number;
  /** Carte d'une réponse cliquée : le panneau s'ouvre sur ce skill */
  focus: SkillFocus | null;
}

export const useSkills = create<SkillsState>()(() => ({ revision: 0, focus: null }));

/** Carte d'un skill (chat, page Code) : le panneau Skills s'ouvre sur lui */
export function showSkill(id: string, name: string): void {
  useSkills.setState({ focus: { id, name } });
  openPanel('skills');
}

/** Le panneau a pris le skill à montrer */
export function clearSkillFocus(): void {
  if (useSkills.getState().focus !== null) useSkills.setState({ focus: null });
}

/** Un skill a changé (événement skills.changed) */
export function applySkillsChanged(): void {
  useSkills.setState((state) => ({ revision: state.revision + 1 }));
}
