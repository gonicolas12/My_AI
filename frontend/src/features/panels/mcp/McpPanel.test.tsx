import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { TooltipProvider } from '../../../components/ui/Tooltip';
import type { McpServer } from '../../../lib/events';
import { setMcpServers, useMcp } from '../../../stores/mcp';
import McpPanel from './McpPanel';

const api = vi.hoisted(() => ({
  mcp: vi.fn(),
  setMcpEnabled: vi.fn(),
  restartMcp: vi.fn(),
  addMcp: vi.fn(),
  editMcp: vi.fn(),
  deleteMcp: vi.fn(),
  loginMcp: vi.fn(),
  logoutMcp: vi.fn(),
  allowMcpTool: vi.fn(),
  offerMcpTool: vi.fn(),
}));
vi.mock('../../../lib/api', () => ({
  api,
  ApiError: class ApiError extends Error {},
}));

const shell = vi.hoisted(() => ({ openExternal: vi.fn() }));
vi.mock('../../../lib/shell', () => ({ shell }));

function server(overrides: Partial<McpServer> = {}): McpServer {
  return {
    name: 'filesystem',
    enabled: false,
    state: 'disabled',
    error_kind: null,
    error: null,
    error_log: '',
    source: 'config',
    transport: 'stdio',
    command: 'npx',
    args: ['-y', '@modelcontextprotocol/server-filesystem', './'],
    env: [],
    cwd: null,
    url: null,
    headers: [],
    auth: null,
    signed_in: false,
    auth_url: null,
    oauth_offered: false,
    timeout: 60,
    confirm: 'auto',
    allowed_tools: [],
    disabled_tools: [],
    weight: 0,
    mode: 'always',
    budget: 8192,
    tools: [],
    prompts: [],
    resources: [],
    templates: [],
    ...overrides,
  };
}

const LIBRARY = server({
  name: 'bibliotheque',
  enabled: true,
  state: 'connected',
  source: 'user',
  command: 'python',
  args: ['C:/Mes serveurs/biblio.py'],
  env: ['API_KEY'],
  tools: [
    {
      name: 'emplacement_livre',
      title: "Emplacement d'un livre",
      description: 'Rayon, étagère et cote.',
      read_only: true,
      destructive: null,
      confirm: false,
      allowed: false,
      offered: true,
      weight: 180,
      too_big: false,
    },
  ],
});
const BRAVE = server({
  name: 'brave_search',
  enabled: true,
  state: 'error',
  error_kind: 'missing_env',
  error: 'BRAVE_API_KEY',
  env: ['BRAVE_API_KEY'],
});
const ABSENT = server({
  name: 'outil_absent',
  enabled: true,
  state: 'error',
  error_kind: 'command_not_found',
  error: 'outil-mcp-introuvable',
  error_log: "'outil-mcp-introuvable' n'est pas reconnu",
  source: 'user',
});

/** Serveur distant : ni commande ni arguments, une adresse */
const remote = (name: string, overrides: Partial<McpServer> = {}) =>
  server({
    name,
    enabled: true,
    source: 'user',
    transport: 'http',
    command: '',
    args: [],
    url: `https://mcp.example/${name}`,
    ...overrides,
  });

const listing = (servers: McpServer[]) => ({ servers, sdk: true });

function renderPanel() {
  return render(
    <TooltipProvider>
      <McpPanel />
    </TooltipProvider>,
  );
}

const row = (name: string) => document.querySelector<HTMLElement>(`[data-server="${name}"]`)!;

beforeEach(() => {
  vi.clearAllMocks();
  useMcp.setState({ servers: null, sdk: true });
  api.mcp.mockResolvedValue(listing([server(), LIBRARY, BRAVE, ABSENT]));
});

describe('menu MCP', () => {
  it('montre chaque serveur, son état, ses outils et la cause d’une erreur', async () => {
    const user = userEvent.setup();
    renderPanel();
    await screen.findByText('bibliotheque');

    const example = within(row('filesystem'));
    expect(example.getByText('Exemple')).toBeInTheDocument();
    expect(example.getByText('Désactivé')).toBeInTheDocument();
    expect(
      example.getByText('npx -y @modelcontextprotocol/server-filesystem ./'),
    ).toBeInTheDocument();
    // Un exemple de config.yaml ne se supprime pas
    expect(example.queryByRole('button', { name: 'Supprimer' })).toBeNull();

    const library = within(row('bibliotheque'));
    expect(library.getByText('Connecté · 1 outil')).toBeInTheDocument();
    expect(library.getByText('python "C:/Mes serveurs/biblio.py"')).toBeInTheDocument();
    expect(library.getByText('Variables : API_KEY')).toBeInTheDocument();
    await user.click(library.getByRole('button', { name: 'Voir son outil' }));
    expect(library.getByText('emplacement_livre')).toBeInTheDocument();
    expect(library.getByText("Emplacement d'un livre")).toBeInTheDocument();
    expect(library.getByText('lecture seule')).toBeInTheDocument();
    expect(library.queryByText('demande confirmation')).toBeNull();

    const brave = within(row('brave_search'));
    expect(brave.getByText(/Variable d'environnement absente/)).toBeInTheDocument();
    expect(brave.getByText('BRAVE_API_KEY', { selector: 'code' })).toBeInTheDocument();
    expect(brave.getByText(/Donnez sa valeur avec Modifier/)).toBeInTheDocument();

    const absent = within(row('outil_absent'));
    expect(absent.getByText(/Commande introuvable/)).toBeInTheDocument();
    expect(absent.getByText('Sortie du serveur')).toBeInTheDocument();
    expect(absent.getByText("'outil-mcp-introuvable' n'est pas reconnu")).toBeInTheDocument();
    expect(absent.getByRole('button', { name: 'Supprimer' })).toBeInTheDocument();
  });

  it('active un serveur à chaud, puis suit son état par l’événement mcp.status', async () => {
    const user = userEvent.setup();
    api.setMcpEnabled.mockResolvedValue(
      listing([server({ enabled: true, state: 'connecting' }), LIBRARY, BRAVE, ABSENT]),
    );
    renderPanel();
    await screen.findByText('bibliotheque');

    await user.click(within(row('filesystem')).getByRole('switch', { name: 'Activer filesystem' }));
    expect(api.setMcpEnabled).toHaveBeenCalledWith('filesystem', true);
    expect(await within(row('filesystem')).findByText('Connexion…')).toBeInTheDocument();

    act(() =>
      setMcpServers([
        server({
          enabled: true,
          state: 'connected',
          tools: [{ ...LIBRARY.tools[0]!, name: 'read_text_file' }],
        }),
        LIBRARY,
        BRAVE,
        ABSENT,
      ]),
    );
    expect(within(row('filesystem')).getByText('Connecté · 1 outil')).toBeInTheDocument();
  });

  it('dit quels outils demandent l’accord, retire un « toujours autorisé », liste prompts et ressources', async () => {
    const user = userEvent.setup();
    const notes = server({
      name: 'notes',
      enabled: true,
      state: 'connected',
      source: 'user',
      command: 'uvx',
      args: ['notes-mcp'],
      confirm: 'always',
      allowed_tools: ['ranger'],
      tools: [
        {
          name: 'ecrire',
          title: '',
          description: '',
          read_only: null,
          destructive: true,
          confirm: true,
          allowed: false,
          offered: true,
          weight: 200,
          too_big: false,
        },
        {
          name: 'ranger',
          title: '',
          description: '',
          read_only: null,
          destructive: null,
          confirm: false,
          allowed: true,
          offered: true,
          weight: 200,
          too_big: false,
        },
      ],
      prompts: [
        {
          name: 'resume',
          title: 'Résumé',
          description: 'Résume un texte',
          arguments: [
            { name: 'texte', description: '', required: true },
            { name: 'ton', description: '', required: false },
          ],
          command: 'notes:resume',
        },
      ],
      resources: [
        {
          uri: 'note://courses',
          name: 'courses',
          title: 'Courses',
          description: '',
          mime_type: 'text/markdown',
        },
      ],
      templates: [
        {
          uri_template: 'note://{nom}',
          name: 'note',
          title: '',
          description: '',
          mime_type: null,
          variables: ['nom'],
        },
      ],
    });
    api.mcp.mockResolvedValue(listing([notes]));
    api.allowMcpTool.mockResolvedValue(
      listing([
        server({
          ...notes,
          allowed_tools: [],
          tools: notes.tools.map((tool) => ({
            ...tool,
            confirm: true,
            allowed: false,
          })),
        }),
      ]),
    );
    renderPanel();
    const card = within(await screen.findByText('notes').then(() => row('notes')));
    expect(card.getByText('Demande confirmation avant chaque outil')).toBeInTheDocument();

    await user.click(card.getByRole('button', { name: 'Voir ses 2 outils' }));
    const ecrire = within(card.getByText('ecrire').closest('li')!);
    expect(ecrire.getByText('peut supprimer ou écraser')).toBeInTheDocument();
    expect(ecrire.getByText('demande confirmation')).toBeInTheDocument();
    const ranger = within(card.getByText('ranger').closest('li')!);
    expect(ranger.getByText(/toujours autorisé/)).toBeInTheDocument();
    await user.click(ranger.getByRole('button', { name: 'retirer' }));
    expect(api.allowMcpTool).toHaveBeenCalledWith('notes', 'ranger', false);
    await waitFor(() => expect(card.queryByText(/toujours autorisé/)).toBeNull());

    await user.click(card.getByRole('button', { name: 'Voir son prompt' }));
    expect(card.getByText('/notes:resume')).toBeInTheDocument();
    expect(card.getByText('texte ton?')).toBeInTheDocument();

    await user.click(card.getByRole('button', { name: 'Voir ses 2 ressources' }));
    expect(card.getByText('note://courses')).toBeInTheDocument();
    expect(card.getByText('note://{nom}')).toBeInTheDocument();
    expect(card.getByText(/Joignez-en une à un message par « \+ »/)).toBeInTheDocument();
  });

  it('gros serveur : outils offerts selon le message, un outil se retire de l’IA', async () => {
    const user = userEvent.setup();
    const tool = (name: string, extra: Partial<McpServer['tools'][number]> = {}) => ({
      name,
      title: null,
      description: '',
      read_only: true,
      destructive: null,
      confirm: false,
      allowed: false,
      offered: true,
      weight: 900,
      too_big: false,
      ...extra,
    });
    const notion = remote('notion', {
      state: 'connected',
      auth: 'oauth',
      signed_in: true,
      mode: 'on_demand',
      weight: 77653,
      tools: [
        tool('notion-search'),
        tool('notion-query-data-sources', { weight: 9700, too_big: true }),
        tool('notion-get-users', { offered: false }),
      ],
    });
    api.mcp.mockResolvedValue(listing([notion]));
    api.offerMcpTool.mockResolvedValue(listing([notion]));
    renderPanel();
    await screen.findByText('notion');
    const card = within(row('notion'));
    expect(
      card.getByText(/Beaucoup d'outils \(≈ 77.700 tokens\) : l'IA ne reçoit que ceux/),
    ).toBeInTheDocument();
    expect(card.getByText(/quand vous nommez « notion »/)).toBeInTheDocument();

    await user.click(card.getByRole('button', { name: 'Voir ses 3 outils' }));
    const search = card.getByRole('switch', { name: "Proposer notion-search à l'IA" });
    expect(search).toBeChecked();
    await user.click(search);
    expect(api.offerMcpTool).toHaveBeenCalledWith('notion', 'notion-search', false);

    const big = within(card.getByText('notion-query-data-sources').closest('li')!);
    expect(big.getByText('trop volumineux pour le modèle')).toBeInTheDocument();
    expect(big.getByRole('switch')).toBeDisabled();
    const off = within(card.getByText('notion-get-users').closest('li')!);
    expect(off.getByText("non proposé à l'IA")).toBeInTheDocument();
    expect(off.getByRole('switch')).not.toBeChecked();
  });

  it('serveurs distants : se connecter au compte, s’en déconnecter, jeton refusé', async () => {
    const user = userEvent.setup();
    const servers = [
      remote('notion', { state: 'error', error_kind: 'auth_required', auth: 'oauth' }),
      // Collé sans OAuth, mais le serveur l'a proposée en refusant l'accès
      remote('linear', {
        state: 'error',
        error_kind: 'auth_required',
        error: 'HTTP 401',
        oauth_offered: true,
      }),
      remote('github', {
        state: 'error',
        error_kind: 'auth_required',
        error: 'HTTP 401',
        headers: ['Authorization'],
      }),
      remote('agenda', { state: 'connected', transport: 'sse', auth: 'oauth', signed_in: true }),
      remote('drive', {
        state: 'connecting',
        auth: 'oauth',
        auth_url: 'https://auth.example/authorize?client_id=x',
      }),
    ];
    api.mcp.mockResolvedValue(listing(servers));
    api.loginMcp.mockResolvedValue(listing(servers));
    api.logoutMcp.mockResolvedValue(listing(servers));
    renderPanel();
    await screen.findByText('notion');

    const notion = within(row('notion'));
    expect(notion.getByText('HTTP')).toBeInTheDocument();
    expect(notion.getByText('https://mcp.example/notion')).toBeInTheDocument();
    expect(notion.getByText(/Connexion requise/)).toBeInTheDocument();
    expect(notion.queryByText(/vérifiez le jeton/)).toBeNull();
    await user.click(notion.getByRole('button', { name: 'Se connecter' }));
    expect(api.loginMcp).toHaveBeenCalledWith('notion');

    const linear = within(row('linear'));
    expect(linear.getByRole('button', { name: 'Se connecter' })).toBeInTheDocument();
    expect(linear.queryByText(/vérifiez le jeton/)).toBeNull();

    const github = within(row('github'));
    expect(github.getByText(/vérifiez le jeton dans les en-têtes/)).toBeInTheDocument();
    expect(github.getByText('En-têtes : Authorization')).toBeInTheDocument();
    expect(github.queryByRole('button', { name: 'Se connecter' })).toBeNull();

    const agenda = within(row('agenda'));
    expect(agenda.getByText('SSE')).toBeInTheDocument();
    expect(agenda.getByText(/Compte connecté/)).toBeInTheDocument();
    await user.click(agenda.getByRole('button', { name: 'Se déconnecter' }));
    expect(api.logoutMcp).toHaveBeenCalledWith('agenda');

    const drive = within(row('drive'));
    expect(drive.getByText(/Connexion en attente dans le navigateur/)).toBeInTheDocument();
    await user.click(drive.getByRole('button', { name: 'Ouvrir la page de connexion' }));
    expect(shell.openExternal).toHaveBeenCalledWith('https://auth.example/authorize?client_id=x');
  });

  it('ajoute un serveur depuis la configuration JSON de sa documentation', async () => {
    const user = userEvent.setup();
    api.addMcp.mockResolvedValue(listing([server(), LIBRARY, BRAVE, ABSENT]));
    renderPanel();
    await screen.findByText('bibliotheque');
    await user.click(screen.getByRole('button', { name: 'Ajouter un serveur' }));

    const dialog = within(screen.getByRole('dialog', { name: 'Ajouter un serveur MCP' }));
    const paste = dialog.getByLabelText(/Coller une configuration JSON/);
    await user.click(paste);
    await user.paste(
      '{"mcpServers": {"brave-search": {"command": "npx", "args": ["-y", "@brave/brave-search-mcp-server"], ' +
        '"env": {"BRAVE_API_KEY": "${input:brave-api-key}"}}}}',
    );
    expect(dialog.getByText('Serveur trouvé : brave-search')).toBeInTheDocument();
    expect(dialog.getByRole('textbox', { name: /^Nom\s*ses outils/ })).toHaveValue('brave-search');
    expect(dialog.getByLabelText(/^Commande/)).toHaveValue('npx');
    expect(dialog.getByLabelText(/^Arguments/)).toHaveValue('-y\n@brave/brave-search-mcp-server');
    const key = dialog.getByLabelText('Valeur de BRAVE_API_KEY');
    expect(key).toHaveAttribute('placeholder', 'à remplir');
    expect(key).toHaveAttribute('type', 'password');
    await user.type(key, 'cle-secrete');

    await user.click(dialog.getByRole('button', { name: 'Ajouter' }));
    await waitFor(() => expect(api.addMcp).toHaveBeenCalledTimes(1));
    expect(api.addMcp).toHaveBeenCalledWith({
      name: 'brave-search',
      transport: 'stdio',
      command: 'npx',
      args: ['-y', '@brave/brave-search-mcp-server'],
      env: { BRAVE_API_KEY: 'cle-secrete' },
      cwd: null,
      url: null,
      headers: {},
      auth: null,
      confirm: 'auto',
      timeout: 60,
      enabled: true,
    });
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: /Ajouter un serveur/ })).toBeNull(),
    );
  });

  it('colle un serveur distant de VS Code : le jeton se tape seul, « Bearer » est gardé', async () => {
    const user = userEvent.setup();
    api.addMcp.mockResolvedValue(listing([server()]));
    renderPanel();
    await screen.findByText('bibliotheque');
    await user.click(screen.getByRole('button', { name: 'Ajouter un serveur' }));

    const dialog = within(screen.getByRole('dialog', { name: 'Ajouter un serveur MCP' }));
    await user.click(dialog.getByLabelText(/Coller une configuration JSON/));
    await user.paste(
      '{"servers": {"github": {"type": "http", "url": "https://api.example/mcp/", ' +
        '"headers": {"Authorization": "Bearer ${input:github_mcp_pat}"}}}}',
    );
    expect(dialog.getByLabelText('Type')).toHaveValue('http');
    expect(dialog.getByLabelText(/^Adresse \(URL\)/)).toHaveValue('https://api.example/mcp/');
    expect(dialog.queryByLabelText(/^Commande/)).toBeNull();
    const token = dialog.getByLabelText('Valeur de Authorization');
    expect(token).toHaveAttribute('placeholder', 'Bearer …');
    await user.type(token, 'ghp_123');

    await user.click(dialog.getByRole('button', { name: 'Ajouter' }));
    await waitFor(() => expect(api.addMcp).toHaveBeenCalledTimes(1));
    expect(api.addMcp).toHaveBeenCalledWith(
      expect.objectContaining({
        name: 'github',
        transport: 'http',
        command: '',
        url: 'https://api.example/mcp/',
        headers: { Authorization: 'Bearer ghp_123' },
        auth: null,
      }),
    );
  });

  it('ajoute un serveur distant à la main : adresse, en-tête, OAuth et confirmation', async () => {
    const user = userEvent.setup();
    api.addMcp.mockResolvedValue(listing([server()]));
    renderPanel();
    await screen.findByText('bibliotheque');
    await user.click(screen.getByRole('button', { name: 'Ajouter un serveur' }));

    const dialog = within(screen.getByRole('dialog', { name: 'Ajouter un serveur MCP' }));
    await user.type(dialog.getByRole('textbox', { name: /^Nom\s*ses outils/ }), 'notion');
    await user.selectOptions(dialog.getByLabelText('Type'), 'http');
    await user.click(dialog.getByRole('button', { name: 'Ajouter' }));
    expect(dialog.getByText("Indiquez l'adresse http(s) du serveur.")).toBeInTheDocument();
    expect(api.addMcp).not.toHaveBeenCalled();

    await user.type(dialog.getByLabelText(/^Adresse \(URL\)/), 'https://mcp.example/mcp');
    await user.click(dialog.getByRole('button', { name: 'Ajouter un en-tête' }));
    await user.type(dialog.getByLabelText("Nom de l'en-tête"), 'X-Espace');
    await user.type(dialog.getByLabelText('Valeur de X-Espace'), 'perso');
    await user.click(dialog.getByRole('switch', { name: 'Connexion par compte (OAuth)' }));
    await user.selectOptions(dialog.getByLabelText("Demander avant d'utiliser un outil"), 'never');
    expect(dialog.getByText(/L'IA pourra utiliser tous les outils/)).toBeInTheDocument();
    await user.selectOptions(dialog.getByLabelText("Demander avant d'utiliser un outil"), 'always');

    await user.click(dialog.getByRole('button', { name: 'Ajouter' }));
    await waitFor(() => expect(api.addMcp).toHaveBeenCalledTimes(1));
    expect(api.addMcp).toHaveBeenCalledWith({
      name: 'notion',
      transport: 'http',
      command: '',
      args: [],
      env: {},
      cwd: null,
      url: 'https://mcp.example/mcp',
      headers: { 'X-Espace': 'perso' },
      auth: 'oauth',
      confirm: 'always',
      timeout: 60,
      enabled: true,
    });
  });

  it('modifie un serveur sans retaper ses clés : une valeur laissée vide est gardée', async () => {
    const user = userEvent.setup();
    api.editMcp.mockResolvedValue(listing([server(), LIBRARY, BRAVE, ABSENT]));
    renderPanel();
    await screen.findByText('bibliotheque');
    await user.click(within(row('bibliotheque')).getByRole('button', { name: 'Modifier' }));

    const dialog = within(screen.getByRole('dialog', { name: 'Modifier bibliotheque' }));
    expect(dialog.getByRole('textbox', { name: /^Nom\s*ses outils/ })).toBeDisabled();
    const key = dialog.getByLabelText('Valeur de API_KEY');
    expect(key).toHaveValue('');
    expect(key).toHaveAttribute('placeholder', 'inchangée (enregistrée)');
    await user.clear(dialog.getByLabelText(/^Délai par appel/));
    await user.type(dialog.getByLabelText(/^Délai par appel/), '90');
    await user.click(dialog.getByRole('button', { name: 'Enregistrer' }));

    await waitFor(() => expect(api.editMcp).toHaveBeenCalledTimes(1));
    expect(api.editMcp).toHaveBeenCalledWith('bibliotheque', {
      name: 'bibliotheque',
      transport: 'stdio',
      command: 'python',
      args: ['C:/Mes serveurs/biblio.py'],
      env: { API_KEY: null },
      cwd: null,
      url: null,
      headers: {},
      auth: null,
      confirm: 'auto',
      timeout: 90,
      enabled: true,
    });
  });

  it('supprime un serveur ajouté, après confirmation', async () => {
    const user = userEvent.setup();
    api.deleteMcp.mockResolvedValue(listing([server(), LIBRARY, BRAVE]));
    renderPanel();
    await screen.findByText('outil_absent');
    await user.click(within(row('outil_absent')).getByRole('button', { name: 'Supprimer' }));
    expect(
      screen.getByText('« outil_absent » sera arrêté et retiré du menu MCP.'),
    ).toBeInTheDocument();
    await user.click(
      within(screen.getByRole('dialog', { name: 'Supprimer le serveur MCP' })).getByRole('button', {
        name: 'Supprimer',
      }),
    );
    expect(api.deleteMcp).toHaveBeenCalledWith('outil_absent');
    await waitFor(() => expect(screen.queryByText('outil_absent')).toBeNull());
  });
});
