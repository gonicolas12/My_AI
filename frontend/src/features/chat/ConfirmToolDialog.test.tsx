import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { ToolConfirmView } from '../../lib/events';
import { useChat } from '../../stores/chat';
import { ConfirmToolDialog } from './ConfirmToolDialog';

const actions = vi.hoisted(() => ({ answerConfirm: vi.fn(() => Promise.resolve()) }));
vi.mock('../../lib/actions', () => actions);

const VIEW: ToolConfirmView = {
  confirm_id: 'c1',
  kind: 'mcp_tool',
  server: 'github',
  tool: 'create_issue',
  title: 'Créer un ticket',
  description: 'Ouvre un ticket dans un dépôt.',
  destructive: false,
  arguments: { repo: 'moi/projet', title: 'Bug du menu' },
  source: null,
};

function show(view: Partial<ToolConfirmView> = {}) {
  useChat.setState({ confirm: { ...VIEW, ...view } });
  return render(<ConfirmToolDialog />);
}

beforeEach(() => {
  vi.clearAllMocks();
  useChat.setState({ confirm: null });
});

describe('accord avant un outil MCP qui peut modifier quelque chose', () => {
  it('montre l’outil, son serveur et les arguments de l’appel, puis l’autorise une fois', async () => {
    const user = userEvent.setup();
    show();
    const dialog = screen.getByRole('dialog', { name: 'Autoriser « Créer un ticket » ?' });
    expect(dialog).toHaveTextContent('serveur MCP « github »');
    expect(screen.getByText('github__create_issue')).toBeInTheDocument();
    expect(screen.getByText('Ouvre un ticket dans un dépôt.')).toBeInTheDocument();
    expect(screen.getByText(/"repo": "moi\/projet"/)).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.queryByText(/téléphone/)).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Autoriser' }));
    expect(actions.answerConfirm).toHaveBeenCalledWith('c1', true, false);
  });

  it('« Toujours autoriser » demande de s’en souvenir', async () => {
    const user = userEvent.setup();
    show();
    await user.click(screen.getByRole('button', { name: 'Toujours autoriser' }));
    expect(actions.answerConfirm).toHaveBeenCalledWith('c1', true, true);
  });

  it('Refuser, comme Échap, refuse l’appel', async () => {
    const user = userEvent.setup();
    const view = show();
    await user.click(screen.getByRole('button', { name: 'Refuser' }));
    expect(actions.answerConfirm).toHaveBeenCalledWith('c1', false, false);
    view.unmount();

    vi.clearAllMocks();
    show({ confirm_id: 'c2' });
    await user.keyboard('{Escape}');
    expect(actions.answerConfirm).toHaveBeenCalledTimes(1);
    expect(actions.answerConfirm).toHaveBeenCalledWith('c2', false, false);
  });

  it('signale un outil qui peut supprimer, et une demande venue du téléphone', () => {
    show({ title: null, destructive: true, arguments: {}, source: 'mobile' });
    expect(
      screen.getByRole('dialog', { name: 'Autoriser « create_issue » ?' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('supprimer ou écraser des données');
    expect(screen.getByText(/Demandé depuis le téléphone/)).toBeInTheDocument();
    expect(screen.queryByText("Arguments de l'appel")).toBeNull();
  });

  it('laisse la suppression de fichier à son propre dialogue', () => {
    useChat.setState({
      confirm: { confirm_id: 'd1', kind: 'delete_file', path: 'C:/a.txt', name: 'a.txt' },
    });
    render(<ConfirmToolDialog />);
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
