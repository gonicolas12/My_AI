import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { SkillUpdateConfirmView } from '../../lib/events';
import { useChat } from '../../stores/chat';
import { ConfirmUpdateSkillDialog } from './ConfirmDeleteDialog';

const actions = vi.hoisted(() => ({ answerConfirm: vi.fn(() => Promise.resolve()) }));
vi.mock('../../lib/actions', () => actions);

const VIEW: SkillUpdateConfirmView = {
  confirm_id: 'u1',
  kind: 'update_skill',
  name: 'redaction-mail',
  description: 'Rédige des e-mails professionnels.',
  preview: {
    skill: 'redaction-mail',
    name: { before: 'redaction-mail', after: 'mail-pro' },
    description: null,
    lines: [
      { op: 'same', text: '- Salue la personne' },
      { op: 'del', text: '- Termine par une formule de politesse' },
      { op: 'add', text: '- Termine par « Bien à vous »' },
      { op: 'gap', text: '' },
    ],
    hidden: 12,
    removed: 1,
    added: 1,
    files_added: ['modeles/relance.md'],
    files_replaced: ['tarifs.csv'],
    files_removed: ['ancien.md'],
  },
  source: null,
};

function show(view: Partial<SkillUpdateConfirmView> = {}) {
  useChat.setState({ confirm: { ...VIEW, ...view } });
  return render(<ConfirmUpdateSkillDialog />);
}

beforeEach(() => {
  vi.clearAllMocks();
  useChat.setState({ confirm: null });
});

describe('accord avant la modification d’un skill', () => {
  it('montre ce qui change : nom, lignes retirées et ajoutées, fichiers, puis modifie', async () => {
    const user = userEvent.setup();
    show();
    screen.getByRole('dialog', { name: 'Modifier le skill « redaction-mail » ?' });
    expect(
      screen.getByText(/la version actuelle reste gardée dans le panneau Skills/),
    ).toBeInTheDocument();
    expect(screen.getByText('redaction-mail').closest('del')).not.toBeNull();
    expect(screen.getByText('mail-pro').closest('ins')).not.toBeNull();
    expect(screen.getByText('- Termine par une formule de politesse').tagName).toBe('DEL');
    expect(screen.getByText('- Termine par « Bien à vous »').tagName).toBe('INS');
    expect(screen.getByText('- Salue la personne')).toBeInTheDocument();
    expect(screen.getByText('Lignes non affichées : 12')).toBeInTheDocument();
    expect(screen.getByText('modeles/relance.md')).toBeInTheDocument();
    expect(screen.getByText('Fichiers remplacés')).toBeInTheDocument();
    expect(screen.getByText('ancien.md')).toBeInTheDocument();
    // Chaque modification attend son accord : pas de « toujours »
    expect(screen.queryByRole('button', { name: 'Toujours autoriser' })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Modifier' }));
    expect(actions.answerConfirm).toHaveBeenCalledWith('u1', true);
  });

  it('Refuser, comme Échap, refuse la modification', async () => {
    const user = userEvent.setup();
    show({ source: 'mobile' });
    expect(screen.getByText(/Demandé depuis le téléphone/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Refuser' }));
    expect(actions.answerConfirm).toHaveBeenCalledWith('u1', false);
    vi.clearAllMocks();
    await user.keyboard('{Escape}');
    expect(actions.answerConfirm).toHaveBeenCalledWith('u1', false);
  });

  it('ne s’affiche que pour une modification', () => {
    useChat.setState({
      confirm: {
        confirm_id: 'd1',
        kind: 'delete_skill',
        name: 'redaction-mail',
        description: null,
        source: null,
      },
    });
    render(<ConfirmUpdateSkillDialog />);
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
