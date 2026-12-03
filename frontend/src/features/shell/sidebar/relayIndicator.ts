/*
 * Pastille du bouton Relay de la barre latérale, comme celle du bouton Code :
 * arrêté (gris), démarrage ou tunnels en cours (accent qui pulse), actif et
 * joignable (vert), actif mais aucun tunnel ne répond à ce PC (orange),
 * démarrage raté ou trop de codes d'accès erronés (rouge). Son libellé est
 * l'infobulle, et ce que lit un lecteur d'écran.
 */

import { t as translate, type Translate } from '../../../i18n';
import type { RelayStatus } from '../../../lib/events';
import { tunnelView } from '../../panels/relay/tunnels';

export type RelayTone = 'off' | 'busy' | 'success' | 'warning' | 'error';

export interface RelayIndicator {
  tone: RelayTone;
  label: string;
}

/** Couleur de la pastille de chaque état (classes Tailwind) */
export const RELAY_DOT: Record<RelayTone, string> = {
  off: 'bg-line-2',
  busy: 'pulse-soft bg-accent',
  success: 'bg-success',
  warning: 'bg-warning',
  error: 'bg-error',
};

export function relayIndicator(
  relay: RelayStatus | null,
  start: { starting: boolean; failed: boolean },
  t: Translate = translate,
): RelayIndicator {
  if (!relay?.running) {
    if (start.starting) return { tone: 'busy', label: t('relay.starting') };
    if (start.failed) return { tone: 'error', label: t('relay.startFailed') };
    return { tone: 'off', label: t('relay.stopped') };
  }
  if (relay.access_locked) return { tone: 'error', label: t('relay.state.locked') };
  const view = tunnelView(relay, t);
  if (view.busy) return { tone: 'busy', label: t('relay.tunnels.connecting') };
  if (view.tone === 'success') {
    return { tone: 'success', label: t('relay.state.on', { count: relay.clients }) };
  }
  return { tone: 'warning', label: t('relay.state.unreachable') };
}
