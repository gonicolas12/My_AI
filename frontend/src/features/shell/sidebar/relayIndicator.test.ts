import { describe, expect, it } from 'vitest';

import type { RelayStatus } from '../../../lib/events';
import { relayIndicator } from './relayIndicator';

const IDLE = { starting: false, failed: false };

function running(overrides: Partial<RelayStatus> = {}): RelayStatus {
  return {
    running: true,
    port: 8765,
    clients: 2,
    tunnels: { cloudflared: 'https://a.trycloudflare.com' },
    tunnel_states: { cloudflared: 'ok' },
    url: 'https://router.example/#x',
    local_url: 'http://192.0.2.10:8765',
    access_code: '123456',
    ...overrides,
  };
}

describe('pastille du bouton Relay', () => {
  it('arrêté, en démarrage, ou démarrage raté', () => {
    expect(relayIndicator(null, IDLE)).toEqual({ tone: 'off', label: 'Le Relay est arrêté.' });
    expect(relayIndicator(null, { starting: true, failed: false }).tone).toBe('busy');
    expect(relayIndicator(running({ running: false }), { starting: false, failed: true })).toEqual({
      tone: 'error',
      label: 'Impossible de démarrer My_AI Relay.',
    });
  });

  it('actif : appareils connectés, tunnels en cours, injoignables ou accès bloqué', () => {
    expect(relayIndicator(running(), IDLE)).toEqual({
      tone: 'success',
      label: 'Relay actif · 2 appareils connectés',
    });
    expect(relayIndicator(running({ url: null, tunnel_states: {} }), IDLE).tone).toBe('busy');
    expect(relayIndicator(running({ tunnel_states: { cloudflared: 'dead' } }), IDLE).tone).toBe(
      'warning',
    );
    expect(relayIndicator(running({ access_locked: true }), IDLE)).toEqual({
      tone: 'error',
      label: 'Relay bloqué : trop de codes erronés',
    });
  });
});
