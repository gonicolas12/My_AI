import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { SkillScriptConfirmView } from '../../lib/events';
import { useChat } from '../../stores/chat';
import { ConfirmSkillScriptDialog } from './ConfirmDeleteDialog';

const actions = vi.hoisted(() => ({ answerConfirm: vi.fn(() => Promise.resolve()) }));
vi.mock('../../lib/actions', () => actions);

const VIEW: SkillScriptConfirmView = {
  confirm_id: 's1',
  kind: 'run_skill_script',
  name: 'verif-cas',
  tool: 'scripts/verifier.py',
  description: 'Vérifie des numéros CAS.',
  arguments: { args: ['64-17-5', '--detail'] },
  source: null,
};

function show(view: Partial<SkillScriptConfirmView> = {}) {
  useChat.setState({ confirm: { ...VIEW, ...view } });
  return render(<ConfirmSkillScriptDialog />);
}

beforeEach(() => {
  vi.clearAllMocks();
  useChat.setState({ confirm: null });
});

describe('accord avant le lancement d’un script de skill', () => {
  it('montre le script, son skill, ses arguments et l’avertissement, puis le lance', async () => {
    const user = userEvent.setup();
    show();
    screen.getByRole('dialog', { name: 'Lancer le script « scripts/verifier.py » ?' });
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Le skill « verif-cas » veut lancer ce script sur ce PC, avec vos droits',
    );
    expect(screen.getByText('64-17-5 --detail')).toBeInTheDocument();
    // Chaque lancement attend son accord : pas de « toujours »
    expect(screen.queryByRole('button', { name: 'Toujours autoriser' })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Lancer' }));
    expect(actions.answerConfirm).toHaveBeenCalledWith('s1', true);
  });

  it('Refuser, comme Échap, refuse le lancement', async () => {
    const user = userEvent.setup();
    show({ arguments: {}, source: 'mobile' });
    expect(screen.getByText(/Demandé depuis le téléphone/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Refuser' }));
    expect(actions.answerConfirm).toHaveBeenCalledWith('s1', false);
    vi.clearAllMocks();
    await user.keyboard('{Escape}');
    expect(actions.answerConfirm).toHaveBeenCalledWith('s1', false);
  });

  it('ne s’affiche que pour un script', () => {
    useChat.setState({
      confirm: {
        confirm_id: 'd1',
        kind: 'delete_skill',
        name: 'verif-cas',
        description: null,
        source: null,
      },
    });
    render(<ConfirmSkillScriptDialog />);
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
