import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { TooltipProvider } from '../../components/ui/Tooltip';
import type { CodeMessage, MessageView } from '../../lib/events';
import { useApp } from '../../stores/app';
import { useChat } from '../../stores/chat';
import { useCode } from '../../stores/code';
import { Header } from './Header';

vi.mock('../../lib/actions', () => ({ toggleSidebar: vi.fn() }));

const MESSAGE: MessageView = {
  mid: 'u1',
  role: 'user',
  text: 'Bonjour',
  timestamp: null,
  type: 'text',
  attachments: [],
  image_path: null,
};

const renderHeader = () =>
  render(
    <TooltipProvider>
      <Header />
    </TooltipProvider>,
  );

beforeEach(() => {
  useApp.setState({ tab: 'chat', sidebarOpen: true });
  useChat.setState({ messages: [MESSAGE] });
  useCode.setState({ messages: [] });
});

describe('en-tête', () => {
  it('n’a pas de corbeille dans une conversation du chat : l’export, puis l’aide', () => {
    renderHeader();
    const help = screen.getByRole('button', { name: 'Aide' });
    // L'export de la conversation affichée, juste à gauche de l'aide
    const exporting = screen.getByRole('button', { name: 'Exporter la conversation' });
    expect(exporting.nextElementSibling).toBe(help);
    // « Nouvelle conversation » (barre latérale, Ctrl+N) fait déjà ce que faisait la corbeille
    expect(screen.queryByRole('button', { name: /nouvelle conversation/i })).toBeNull();
  });

  it('n’exporte rien sans message, ni sur la page Code', () => {
    useChat.setState({ messages: [] });
    const { unmount } = renderHeader();
    expect(screen.queryByRole('button', { name: 'Exporter la conversation' })).toBeNull();
    unmount();
    useChat.setState({ messages: [MESSAGE] });
    useApp.setState({ tab: 'code' });
    renderHeader();
    expect(screen.queryByRole('button', { name: 'Exporter la conversation' })).toBeNull();
  });

  it('garde celle de la page Code, seule à effacer la conversation de VS Code', () => {
    useApp.setState({ tab: 'code' });
    useCode.setState({ messages: [{} as CodeMessage] });
    renderHeader();
    expect(screen.getByRole('button', { name: /Nouvelle conversation Code/ })).toBeInTheDocument();
  });
});
