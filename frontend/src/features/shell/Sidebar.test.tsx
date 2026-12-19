import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { TooltipProvider } from '../../components/ui/Tooltip';
import type { SessionFolder, SessionSummary } from '../../lib/events';
import { useApp } from '../../stores/app';
import { usePanels } from '../../stores/panels';
import { useRelayStart } from '../../stores/relay';
import { useSidebar } from '../../stores/sidebar';
import { Sidebar } from './Sidebar';

const actions = vi.hoisted(() => ({
  renameSession: vi.fn(() => Promise.resolve(true)),
  openSession: vi.fn(() => Promise.resolve()),
  removeSession: vi.fn(() => Promise.resolve()),
  newConversation: vi.fn(() => Promise.resolve()),
  toggleSidebar: vi.fn(),
  setSidebarOpen: vi.fn(),
  exportConversation: vi.fn(() => Promise.resolve()),
  createSessionFolder: vi.fn(() => Promise.resolve(true)),
  moveSession: vi.fn(() => Promise.resolve(true)),
  renameSessionFolder: vi.fn(() => Promise.resolve(true)),
  removeSessionFolder: vi.fn(() => Promise.resolve()),
  toggleSessionFolder: vi.fn(),
}));
vi.mock('../../lib/actions', () => actions);

const SESSIONS: SessionSummary[] = [
  {
    id: 's1',
    name: 'Question A',
    last_modified: '2026-11-12T09:00:00',
    message_count: 2,
    folder_id: null,
    current: true,
  },
  {
    id: 's2',
    name: 'Recette de tarte',
    last_modified: '2026-11-10T18:00:00',
    message_count: 4,
    folder_id: null,
    current: false,
  },
];

const PENCIL = 'Renommer « Question A »';
const FIELD = 'Nouveau nom de la conversation';

function renderSidebar() {
  useApp.setState({ sidebarOpen: true, sessions: SESSIONS });
  return render(
    <TooltipProvider>
      <Sidebar />
    </TooltipProvider>,
  );
}

const field = () => screen.queryByRole('textbox', { name: FIELD });

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('renommer une conversation', () => {
  it('a son crayon juste à gauche de la corbeille', () => {
    renderSidebar();
    const pencil = screen.getByRole('button', { name: PENCIL });
    const trash = screen.getByRole('button', { name: 'Supprimer « Question A »' });
    expect(pencil.nextElementSibling).toBe(trash);
  });

  it('enregistre le nom saisi avec Entrée, puis rend le focus au crayon', async () => {
    const user = userEvent.setup();
    renderSidebar();
    await user.click(screen.getByRole('button', { name: PENCIL }));

    const input = field()!;
    expect(input).toHaveValue('Question A');
    expect(input).toHaveFocus();
    // Tout le nom est sélectionné : la saisie le remplace
    await user.keyboard('  Mon   projet {Enter}');

    expect(actions.renameSession).toHaveBeenCalledWith('s1', 'Mon projet');
    expect(field()).toBeNull();
    expect(screen.getByRole('button', { name: PENCIL })).toHaveFocus();
  });

  it('annule avec Échap, sans arrêter la réponse en cours', async () => {
    const user = userEvent.setup();
    renderSidebar();
    await user.click(screen.getByRole('button', { name: PENCIL }));
    // App.tsx laisse Échap à ce champ (ownsEscape)
    expect(field()).toHaveAttribute('data-own-escape', 'true');

    await user.keyboard('Autre nom{Escape}');

    expect(actions.renameSession).not.toHaveBeenCalled();
    expect(field()).toBeNull();
    expect(screen.getByText('Question A')).toBeInTheDocument();
  });

  it('enregistre aussi quand le champ perd le focus, pas quand la fenêtre le perd', async () => {
    const user = userEvent.setup();
    const hasFocus = vi.spyOn(document, 'hasFocus').mockReturnValue(false);
    renderSidebar();
    await user.click(screen.getByRole('button', { name: PENCIL }));
    await user.keyboard('Projet X');

    // Alt+Tab : le champ attend
    act(() => field()!.blur());
    expect(field()).not.toBeNull();
    expect(actions.renameSession).not.toHaveBeenCalled();

    hasFocus.mockReturnValue(true);
    act(() => field()!.focus());
    act(() => field()!.blur());
    expect(actions.renameSession).toHaveBeenCalledWith('s1', 'Projet X');
    expect(field()).toBeNull();
  });

  it("n'envoie ni un nom vide ni un nom inchangé", async () => {
    const user = userEvent.setup();
    renderSidebar();
    await user.click(screen.getByRole('button', { name: PENCIL }));
    await user.keyboard('{Enter}');
    await user.click(screen.getByRole('button', { name: PENCIL }));
    await user.keyboard('{Backspace}   {Enter}');

    expect(actions.renameSession).not.toHaveBeenCalled();
    expect(screen.getByText('Question A')).toBeInTheDocument();
  });

  it('ne renomme que la conversation de son crayon', async () => {
    const user = userEvent.setup();
    renderSidebar();
    await user.click(screen.getByRole('button', { name: 'Renommer « Recette de tarte »' }));
    expect(field()).toHaveValue('Recette de tarte');
    await user.keyboard('Tarte aux pommes{Enter}');
    expect(actions.renameSession).toHaveBeenCalledWith('s2', 'Tarte aux pommes');
    expect(actions.openSession).not.toHaveBeenCalled();
  });
});

describe('dossiers de conversations', () => {
  const FOLDERS: SessionFolder[] = [
    { id: 'd2', name: 'Travail' },
    { id: 'd1', name: 'cuisine' },
  ];
  const NEW_FIELD = 'Nom du dossier';
  const newField = () => screen.findByRole('textbox', { name: NEW_FIELD });
  const folderRow = (name: string) =>
    screen.getByRole('button', { name: new RegExp(`^${name}`), expanded: true });
  const sessionRow = (name: string) => screen.getByRole('button', { name: new RegExp(`^${name}`) });

  /** « Recette de tarte » dans « cuisine », « Question A » hors dossier */
  function renderFolders() {
    const view = renderSidebar();
    act(() =>
      useApp.setState({
        sessions: [SESSIONS[0]!, { ...SESSIONS[1]!, folder_id: 'd1' }],
        sessionFolders: FOLDERS,
      }),
    );
    return view;
  }

  afterEach(() => {
    useApp.setState({ sessionFolders: [], closedFolders: [] });
    useSidebar.setState({ newFolder: null, searched: null });
  });

  it('montre les dossiers par ordre alphabétique, avant les conversations hors dossier', () => {
    renderFolders();
    const cuisine = folderRow('cuisine');
    expect(
      screen
        .getAllByRole('button', { name: /^(cuisine|Travail|Question A|Recette)/ })
        .map((button) => button.querySelector('span.truncate')?.textContent),
    ).toEqual(['cuisine', 'Recette de tarte', 'Travail', 'Question A']);
    expect(within(cuisine.closest('li')!).getByText('Recette de tarte')).toBeInTheDocument();
    expect(within(folderRow('Travail').closest('li')!).getByText('Dossier vide')).toBeVisible();
  });

  it('replie un dossier, qui signale alors la conversation affichée', async () => {
    const user = userEvent.setup();
    renderFolders();
    await user.click(folderRow('cuisine'));
    expect(actions.toggleSessionFolder).toHaveBeenCalledWith('d1');
    act(() => useApp.setState({ closedFolders: ['d1'] }));
    expect(screen.queryByText('Recette de tarte')).toBeNull();
    expect(screen.getByRole('button', { name: /^cuisine/ })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
  });

  it('garde visible une conversation dont le dossier n’existe plus', () => {
    renderFolders();
    act(() => useApp.setState({ sessionFolders: [] }));
    expect(sessionRow('Recette de tarte')).toBeVisible();
  });

  it('crée un dossier par un clic droit n’importe où dans la barre', async () => {
    const user = userEvent.setup();
    renderSidebar();
    fireEvent.contextMenu(screen.getByText('My_AI'), { clientX: 40, clientY: 300 });
    await user.click(await screen.findByRole('menuitem', { name: 'Nouveau dossier' }));

    const input = await newField();
    await waitFor(() => expect(input).toHaveFocus());
    await user.keyboard('  Études &  café ☕ {Enter}');
    expect(actions.createSessionFolder).toHaveBeenCalledWith('Études & café ☕', null);
    expect(screen.queryByRole('textbox', { name: NEW_FIELD })).toBeNull();
  });

  it('crée aussi un dossier par le bouton, et l’annule par Échap ou sans nom', async () => {
    const user = userEvent.setup();
    renderSidebar();
    const button = screen.getByRole('button', { name: 'Nouveau dossier' });
    await user.click(button);
    expect(await newField()).toHaveAttribute('data-own-escape', 'true');
    await user.keyboard('Brouillon{Escape}');
    expect(button).toHaveFocus();
    await user.click(button);
    await user.keyboard('   {Enter}');
    expect(screen.queryByRole('textbox', { name: NEW_FIELD })).toBeNull();
    expect(actions.createSessionFolder).not.toHaveBeenCalled();
  });

  it('ferme la recherche, qui cacherait le nouveau dossier', async () => {
    const user = userEvent.setup();
    renderSidebar();
    act(() => useSidebar.setState({ searched: 'tuples', query: 'tuples' }));
    fireEvent.contextMenu(screen.getByText('My_AI'));
    await user.click(await screen.findByRole('menuitem', { name: 'Nouveau dossier' }));
    expect(await newField()).toBeVisible();
    expect(useSidebar.getState().searched).toBeNull();
  });

  it('laisse le clic droit d’un champ de saisie tranquille', () => {
    renderSidebar();
    fireEvent.contextMenu(screen.getByRole('textbox', { name: 'Recherche globale' }));
    expect(screen.queryByRole('menu')).toBeNull();
  });

  it('range une conversation par « Déplacer vers », qui ne propose que les autres dossiers', async () => {
    const user = userEvent.setup();
    renderFolders();
    fireEvent.contextMenu(sessionRow('Recette de tarte'));
    const menu = await screen.findByRole('menu', { name: 'Recette de tarte' });
    // Un seul menu : le clic droit ne remonte pas jusqu'à la barre
    expect(screen.getAllByRole('menu')).toHaveLength(1);
    within(menu).getByRole('menuitem', { name: 'Déplacer vers' }).focus();
    await user.keyboard('{ArrowRight}');
    await screen.findByRole('menuitem', { name: 'Travail' });
    expect(screen.queryByRole('menuitem', { name: 'cuisine' })).toBeNull();
    fireEvent.click(screen.getByRole('menuitem', { name: 'Travail' }));
    expect(actions.moveSession).toHaveBeenCalledWith('s2', 'd2');
  });

  it('crée un dossier depuis une conversation, et l’y range', async () => {
    const user = userEvent.setup();
    renderFolders();
    fireEvent.contextMenu(sessionRow('Question A'));
    (await screen.findByRole('menuitem', { name: 'Déplacer vers' })).focus();
    // Hors dossier : rien à retirer
    expect(screen.queryByRole('menuitem', { name: 'Retirer du dossier' })).toBeNull();
    await user.keyboard('{ArrowRight}');
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Nouveau dossier' }));
    const input = await newField();
    await waitFor(() => expect(input).toHaveFocus());
    await user.keyboard('Python{Enter}');
    expect(actions.createSessionFolder).toHaveBeenCalledWith('Python', 's1');
  });

  it('retire, renomme et supprime par le menu d’une conversation', async () => {
    const user = userEvent.setup();
    renderFolders();
    fireEvent.contextMenu(sessionRow('Recette de tarte'));
    await user.click(await screen.findByRole('menuitem', { name: 'Retirer du dossier' }));
    expect(actions.moveSession).toHaveBeenCalledWith('s2', null);

    fireEvent.contextMenu(sessionRow('Question A'));
    await user.click(await screen.findByRole('menuitem', { name: 'Renommer' }));
    await waitFor(() => expect(field()).toHaveFocus());
    await user.keyboard('Réponse B{Enter}');
    expect(actions.renameSession).toHaveBeenCalledWith('s1', 'Réponse B');

    fireEvent.contextMenu(sessionRow('Question A'));
    await user.click(await screen.findByRole('menuitem', { name: 'Supprimer' }));
    const dialog = await screen.findByRole('dialog', { name: 'Supprimer la conversation ?' });
    expect(actions.removeSession).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole('button', { name: 'Supprimer' }));
    expect(actions.removeSession).toHaveBeenCalledWith('s1');
  });

  it('renomme et supprime un dossier, en disant que ses conversations restent', async () => {
    const user = userEvent.setup();
    renderFolders();
    await user.click(screen.getByRole('button', { name: 'Renommer le dossier « cuisine »' }));
    expect(await newField()).toHaveValue('cuisine');
    await user.keyboard('Recettes{Enter}');
    expect(actions.renameSessionFolder).toHaveBeenCalledWith('d1', 'Recettes');

    fireEvent.contextMenu(folderRow('cuisine'));
    await user.click(await screen.findByRole('menuitem', { name: 'Supprimer' }));
    const dialog = await screen.findByRole('dialog', { name: 'Supprimer le dossier ?' });
    expect(dialog).toHaveTextContent('Ses conversations sont gardées');
    await user.click(within(dialog).getByRole('button', { name: 'Supprimer' }));
    expect(actions.removeSessionFolder).toHaveBeenCalledWith('d1');
  });

  it('range une conversation glissée sur un dossier, ou l’en sort sur la liste', () => {
    renderFolders();
    const transfer = { setData: vi.fn(), effectAllowed: '', dropEffect: '' };
    const drag = { dataTransfer: transfer };
    const travail = folderRow('Travail').closest('li')!;
    const cuisine = folderRow('cuisine').closest('li')!;
    const list = travail.parentElement!;

    fireEvent.dragStart(sessionRow('Question A').closest('li')!, drag);
    // fireEvent rend faux quand le dépôt est accepté (preventDefault)
    expect(fireEvent.dragOver(travail, drag)).toBe(false);
    expect(travail.className).toContain('bg-accent-soft');
    fireEvent.drop(travail, drag);
    expect(actions.moveSession).toHaveBeenLastCalledWith('s1', 'd2');
    expect(travail.className).not.toContain('bg-accent-soft');

    fireEvent.dragStart(sessionRow('Recette de tarte').closest('li')!, drag);
    // Son propre dossier n'est pas une destination, la liste autour non plus à travers lui
    expect(fireEvent.dragOver(cuisine, drag)).toBe(true);
    expect(list.className).not.toContain('bg-accent-soft');
    expect(fireEvent.dragOver(list, drag)).toBe(false);
    fireEvent.drop(list, drag);
    expect(actions.moveSession).toHaveBeenLastCalledWith('s2', null);
    expect(actions.moveSession).toHaveBeenCalledTimes(2);
  });

  it('ignore ce qui n’est pas une conversation (fichier, texte)', () => {
    renderFolders();
    const travail = folderRow('Travail').closest('li')!;
    expect(fireEvent.dragOver(travail, { dataTransfer: { types: ['Files'] } })).toBe(true);
    fireEvent.drop(travail, { dataTransfer: { types: ['Files'] } });
    expect(actions.moveSession).not.toHaveBeenCalled();
  });
});

describe('Relay sous Code, connecteurs MCP en bas', () => {
  afterEach(() => {
    usePanels.setState({ open: null });
    useApp.setState({ relay: null });
    useRelayStart.setState({ starting: false, failed: false });
  });

  it('le Relay suit le bouton Code, dans son style, avec sa pastille d’état', async () => {
    const user = userEvent.setup();
    renderSidebar();
    const code = screen.getByRole('button', { name: /^Code/ });
    const relay = screen.getByRole('button', { name: /^Relay/ });
    // Juste après Code, en haut de la barre
    expect(code.nextElementSibling).toBe(relay);
    expect(relay.className).toBe(code.className);
    expect(relay).toHaveAccessibleName('Relay Le Relay est arrêté.');
    expect(relay.querySelector('[data-tone]')).toHaveAttribute('data-tone', 'off');

    act(() =>
      useApp.setState({
        relay: {
          running: true,
          port: 8765,
          clients: 1,
          tunnels: { cloudflared: 'https://a.trycloudflare.com' },
          tunnel_states: { cloudflared: 'ok' },
          url: 'https://router.example/#x',
          local_url: 'http://192.0.2.10:8765',
        },
      }),
    );
    expect(relay.querySelector('[data-tone]')).toHaveAttribute('data-tone', 'success');
    expect(relay).toHaveAccessibleName('Relay Relay actif · 1 appareil connecté');

    act(() => useRelayStart.setState({ starting: false, failed: true }));
    act(() => useApp.setState({ relay: null }));
    expect(relay.querySelector('[data-tone]')).toHaveAttribute('data-tone', 'error');

    await user.click(relay);
    expect(usePanels.getState().open).toBe('relay');
    expect(relay).toHaveAttribute('aria-expanded', 'true');
  });

  it('range le bas de la barre : Réglages, lecture, MCP, Mémoire, Prompts, Skills', async () => {
    const user = userEvent.setup();
    renderSidebar();
    const mcp = screen.getByRole('button', { name: 'Connecteurs MCP' });
    const row = mcp.parentElement!;
    expect(
      Array.from(row.querySelectorAll('button')).map((b) => b.getAttribute('aria-label')),
    ).toEqual([
      'Réglages',
      'Lecture automatique : désactivée',
      'Connecteurs MCP',
      'Mémoire',
      'Prompts',
      'Skills',
    ]);
    expect(row.querySelectorAll('button[aria-label^="Relay"]')).toHaveLength(0);
    // L'export n'est plus là : en haut de la conversation affichée (Header.tsx)
    expect(screen.queryByRole('button', { name: 'Exporter la conversation' })).toBeNull();

    await user.click(mcp);
    expect(usePanels.getState().open).toBe('mcp');
    await user.click(screen.getByRole('button', { name: 'Skills' }));
    expect(usePanels.getState().open).toBe('skills');
  });
});
