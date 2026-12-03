/*
 * Démarrage du Relay, suivi hors de son panneau : la pastille du bouton Relay
 * de la barre latérale montre un démarrage en cours, ou raté, que le panneau
 * soit ouvert ou non. L'état du Relay lui-même (useApp().relay) vient du
 * serveur (événement relay.status).
 */

import { create } from 'zustand';

import { api } from '../lib/api';
import type { RelayStatus } from '../lib/events';
import { useApp } from './app';

interface RelayStartState {
  starting: boolean;
  /** Le dernier démarrage a échoué (remis à zéro au suivant, ou à l'arrêt) */
  failed: boolean;
}

export const useRelayStart = create<RelayStartState>()(() => ({ starting: false, failed: false }));

/** Un seul démarrage à la fois (double effet du StrictMode, Ctrl+R répété) */
let starting: Promise<RelayStatus> | null = null;

export function startRelay(): Promise<RelayStatus> {
  if (!starting) {
    useRelayStart.setState({ starting: true, failed: false });
    starting = api
      .startRelay()
      .then(
        (status) => {
          useApp.setState({ relay: status });
          useRelayStart.setState({ starting: false, failed: !status.running });
          return status;
        },
        (error: unknown) => {
          useRelayStart.setState({ starting: false, failed: true });
          throw error;
        },
      )
      .finally(() => {
        starting = null;
      });
  }
  return starting;
}

export async function stopRelay(): Promise<RelayStatus> {
  const status = await api.stopRelay();
  useApp.setState({ relay: status });
  useRelayStart.setState({ failed: false });
  return status;
}
