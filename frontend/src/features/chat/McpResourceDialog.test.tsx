import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { McpResourceDialog } from './McpResourceDialog';

const api = vi.hoisted(() => ({ mcpResources: vi.fn(), attachMcpResource: vi.fn() }));
vi.mock('../../lib/api', () => ({ api, ApiError: class ApiError extends Error {} }));

const LISTING = {
  resources: [
    {
      server: 'notes',
      uri: 'note://courses',
      name: 'courses',
      title: 'Courses',
      description: '',
      mime_type: 'text/markdown',
    },
    {
      server: 'drive',
      uri: 'file:///rapport.pdf',
      name: 'rapport.pdf',
      title: null,
      description: '',
      mime_type: 'application/pdf',
    },
  ],
  templates: [
    {
      server: 'notes',
      uri_template: 'note://{nom}',
      name: 'note',
      title: 'Une note',
      description: '',
      mime_type: null,
      variables: ['nom'],
    },
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  api.mcpResources.mockResolvedValue(LISTING);
  api.attachMcpResource.mockResolvedValue({});
});

describe('ressource MCP jointe au prochain message', () => {
  it('joint une ressource choisie dans la liste des serveurs connectés', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<McpResourceDialog onClose={onClose} />);
    expect(await screen.findAllByRole('option')).toHaveLength(3);
    expect(screen.getByText('drive · file:///rapport.pdf')).toBeInTheDocument();
    const attach = screen.getByRole('button', { name: 'Joindre' });
    expect(attach).toBeDisabled();

    await user.click(screen.getByRole('option', { name: /Courses/ }));
    expect(screen.getByRole('option', { name: /Courses/ })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    await user.click(attach);
    expect(api.attachMcpResource).toHaveBeenCalledWith({
      server: 'notes',
      uri: 'note://courses',
      name: 'Courses',
      values: null,
    });
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it('complète un modèle d’adresse avant de le joindre, au clavier aussi', async () => {
    const user = userEvent.setup();
    render(<McpResourceDialog onClose={vi.fn()} />);
    const template = await screen.findByRole('option', { name: /Une note/ });
    template.focus();
    await user.keyboard('{Enter}');
    expect(screen.getByText("Complétez l'adresse de la ressource :")).toBeInTheDocument();
    const attach = screen.getByRole('button', { name: 'Joindre' });
    expect(attach).toBeDisabled();

    await user.type(screen.getByRole('textbox', { name: 'nom' }), 'liste');
    await user.click(attach);
    expect(api.attachMcpResource).toHaveBeenCalledWith({
      server: 'notes',
      uri: 'note://{nom}',
      name: null,
      values: { nom: 'liste' },
    });
  });

  it('filtre par la recherche ; sans ressource, le dit', async () => {
    const user = userEvent.setup();
    const view = render(<McpResourceDialog onClose={vi.fn()} />);
    await screen.findAllByRole('option');
    await user.type(screen.getByRole('textbox', { name: 'Rechercher' }), 'rapport');
    expect(screen.getAllByRole('option')).toHaveLength(1);
    view.unmount();

    api.mcpResources.mockResolvedValue({ resources: [], templates: [] });
    render(<McpResourceDialog onClose={vi.fn()} />);
    expect(
      await screen.findByText('Aucun serveur MCP connecté ne propose de ressource.'),
    ).toBeInTheDocument();
  });
});
