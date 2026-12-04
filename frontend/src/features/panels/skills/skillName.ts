/*
 * Nom d'un skill, comme le serveur l'enregistrera (core/skills.slugify, norme
 * Agent Skills) : minuscules, chiffres et tirets, 64 caractères au plus ; les
 * accents des lettres latines tombent, les autres écritures restent. Le
 * formulaire le montre pendant la saisie ; le serveur reste seul juge.
 */

export const SKILL_NAME_MAX = 64;
export const SKILL_DESCRIPTION_MAX = 1024;

const COMBINING = /\p{M}/u;
const ALNUM = /[\p{L}\p{N}]/u;
// eslint-disable-next-line no-control-regex -- lettre ASCII avant un accent
const ASCII = /^[\u0000-\u007f]$/;

export function skillName(text: string): string {
  let base = '';
  let kept = '';
  for (const char of text.normalize('NFKD')) {
    const combining = COMBINING.test(char);
    if (combining && ASCII.test(base)) continue; // accent d'une lettre latine
    kept += char;
    if (!combining) base = char;
  }
  let slug = '';
  for (const char of kept.normalize('NFC').toLowerCase()) slug += ALNUM.test(char) ? char : '-';
  slug = slug.replace(/-{2,}/g, '-').replace(/^-+|-+$/g, '');
  const chars = Array.from(slug);
  return chars.length > SKILL_NAME_MAX
    ? chars.slice(0, SKILL_NAME_MAX).join('').replace(/-+$/, '')
    : slug;
}
