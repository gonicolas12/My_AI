import { act, render, renderHook, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { TooltipProvider } from '../../components/ui/Tooltip';
import type { CodeAssistantMessage, CodeUserMessage } from '../../lib/events';
import { resetFileLinks } from '../../lib/files';
import { useApp } from '../../stores/app';
import { resetCode, useCode } from '../../stores/code';
import { closePagePreview, openFilePreview, usePreview } from '../../stores/preview';
import { useSkills } from '../../stores/skills';
import { PreviewPane } from '../preview/PreviewPane';
import { CodeReply, CodeUserBubble } from './CodeTurn';
import { usePaneReset } from './usePaneReset';

const api = vi.hoisted(() => ({
  fileLinks: vi.fn(),
  fileText: vi.fn(),
  fileInfo: vi.fn(),
  documentPreview: vi.fn(),
  artifactPreview: vi.fn(),
}));
vi.mock('../../lib/api', () => ({ api, ApiError: class extends Error {} }));

const shell = vi.hoisted(() => ({
  nativePreview: {
    available: vi.fn(() => Promise.resolve(false)),
    show: vi.fn(() => Promise.resolve(true)),
    place: vi.fn(),
    close: vi.fn(),
  },
}));
vi.mock('../../lib/shell', () => ({ shell, externalUrl: (url: string) => url }));

const actions = vi.hoisted(() => ({
  openFile: vi.fn(() => Promise.resolve()),
  revealPath: vi.fn(() => Promise.resolve()),
  savePreviewWidth: vi.fn(),
}));
vi.mock('../../lib/actions', () => actions);

function renderUi(ui: React.ReactNode) {
  return render(<TooltipProvider>{ui}</TooltipProvider>);
}

const USER: CodeUserMessage = {
  message_id: 'code_1',
  role: 'user',
  text: 'Regarde ces fichiers',
  origin: 'mobile',
  timestamp: '2026-11-19T09:00:00',
  attachments: ['photo.png', 'notes.md'],
  files: [
    { name: 'photo.png', path: 'C:/docs/photo.png', type: 'Image' },
    { name: 'notes.md', path: 'C:/docs/notes.md', type: '' },
  ],
};

const REPLY: CodeAssistantMessage = {
  message_id: 'code_1',
  role: 'assistant',
  origin: 'mobile',
  timestamp: '2026-11-19T09:00:05',
  parts: [
    { kind: 'text', segment: 0, text: 'J’ai lu `src/app.ts`, puis le dossier src/lib.' },
    {
      kind: 'tool',
      call_id: 'c1',
      name: 'read_file',
      input: { path: 'src/app.ts' },
      status: 'completed',
      output: 'ok',
    },
    {
      kind: 'text',
      segment: 1,
      text: ['Voici la page :', '', '```html', '<h1>Bonjour</h1>', '```'].join('\n'),
    },
  ],
  text: '',
  status: 'done',
  paths: [
    { text: 'src/app.ts', path: 'C:/ws/src/app.ts', dir: false, name: true },
    { text: 'src/lib', path: 'C:/ws/src/lib', dir: true, name: true },
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  resetFileLinks();
  resetCode();
  api.fileLinks.mockImplementation((paths: string[]) =>
    Promise.resolve({ links: Object.fromEntries(paths.map((path) => [path, `/files/s/t/x`])) }),
  );
  api.fileInfo.mockResolvedValue({ size: 1200, modified: '2026-11-19T09:00:00' });
  api.fileText.mockResolvedValue({ text: 'x', truncated: false });
  usePreview.setState({ open: false, closing: false, page: 'chat', items: [], index: 0 });
  useApp.setState({ tab: 'code' });
});

describe('message de la page Code', () => {
  it('ses pièces jointes sont des noms cliquables, ouverts dans le volet de la page', async () => {
    const user = userEvent.setup();
    renderUi(<CodeUserBubble message={USER} />);
    // Le texte seul dans la bulle, plus de « 📎 nom »
    expect(screen.getByText('Regarde ces fichiers')).toBeInTheDocument();
    expect(screen.queryByText(/📎/u)).toBeNull();
    const notes = screen.getByRole('button', { name: 'notes.md' });
    expect(notes).toHaveAttribute('title', 'Aperçu de C:/docs/notes.md');
    // Une image montre sa vignette
    expect(await screen.findByRole('button', { name: 'photo.png' })).toContainHTML('<img');
    await user.click(notes);
    const state = usePreview.getState();
    expect(state.open).toBe(true);
    expect(state.page).toBe('code');
    expect(state.index).toBe(1);
    expect(state.items.map((item) => (item.kind === 'document' ? item.path : ''))).toEqual([
      'C:/docs/photo.png',
      'C:/docs/notes.md',
    ]);
  });

  it('d’une conversation d’avant leur aperçu : leurs noms seuls, dans la bulle', () => {
    renderUi(<CodeUserBubble message={{ ...USER, files: undefined }} />);
    expect(screen.getByText(/📎 photo\.png/u)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'photo.png' })).toBeNull();
  });
});

describe('réponse de la page Code', () => {
  it('un fichier qu’elle cite s’ouvre dans le volet de la page, un dossier dans l’Explorateur', async () => {
    const user = userEvent.setup();
    renderUi(<CodeReply message={REPLY} isLast />);
    const file = screen.getByRole('link', { name: 'src/app.ts' });
    expect(file).toHaveAttribute('title', 'Aperçu : C:/ws/src/app.ts');
    await user.click(file);
    const state = usePreview.getState();
    expect(state).toMatchObject({ open: true, page: 'code' });
    expect(state.items[0]).toMatchObject({ kind: 'document', path: 'C:/ws/src/app.ts' });
    await user.click(screen.getByRole('link', { name: 'src/lib' }));
    expect(actions.revealPath).toHaveBeenCalledWith('C:/ws/src/lib');
  });

  it('un bloc HTML a son bouton « Aperçu », qui ouvre le volet de la page sur lui', async () => {
    const user = userEvent.setup();
    renderUi(<CodeReply message={REPLY} isLast />);
    await user.click(screen.getByRole('button', { name: 'Afficher l’aperçu de ce bloc' }));
    const state = usePreview.getState();
    expect(state).toMatchObject({ open: true, page: 'code', mid: 'code_1' });
    expect(state.items.map((item) => item.kind)).toEqual(['html']);
  });

  it('montre les outils de la mémoire de My_AI, exécutés sur le PC', () => {
    const memory: CodeAssistantMessage = {
      ...REPLY,
      paths: undefined,
      parts: [
        {
          kind: 'tool',
          call_id: 'm1',
          name: 'remember_fact',
          input: { fact: 'j’indente avec des tabulations', scope: 'project', project: 'api' },
          status: 'completed',
          output: 'Retenu pour le projet api.',
          host: true,
        },
        {
          kind: 'tool',
          call_id: 'm2',
          name: 'search_memory',
          input: { query: 'calendrier du projet' },
          status: 'completed',
          output: 'Documents indexés…',
          host: true,
        },
        {
          kind: 'tool',
          call_id: 'm3',
          name: 'forget_fact',
          input: { fact: 'j’utilise unittest', scope: 'project', project: 'api' },
          status: 'completed',
          output: 'Retiré de la mémoire : il ne sera plus appliqué.',
          host: true,
        },
      ],
    };
    renderUi(<CodeReply message={memory} isLast />);
    expect(screen.getByText('Retenu : j’indente avec des tabulations')).toBeInTheDocument();
    expect(screen.getByText('Oublié : j’utilise unittest')).toBeInTheDocument();
    expect(
      screen.getByText('Recherche de « calendrier du projet » dans la mémoire'),
    ).toBeInTheDocument();
  });

  it('les skills créés ou modifiés ont leur carte sous la réponse, un par skill', async () => {
    const user = userEvent.setup();
    const card = {
      id: 's1',
      name: 'commits',
      description: 'Messages de commit',
      action: 'created' as const,
    };
    const reply: CodeAssistantMessage = {
      ...REPLY,
      paths: undefined,
      parts: [
        {
          kind: 'tool',
          call_id: 'k1',
          name: 'create_skill',
          input: { name: 'Commits' },
          status: 'completed',
          output: 'Skill « commits » créé.',
          host: true,
          skill: card,
        },
        {
          kind: 'tool',
          call_id: 'k2',
          name: 'update_skill',
          input: { name: 'commits' },
          status: 'completed',
          output: 'Skill « commits » modifié.',
          host: true,
          skill: { ...card, action: 'updated' },
        },
        {
          kind: 'tool',
          call_id: 'k3',
          name: 'delete_skill',
          input: { name: 'vieux' },
          status: 'denied',
          output: '[Appel refusé par l’utilisateur]',
          host: true,
        },
      ],
    };
    renderUi(<CodeReply message={reply} isLast />);
    expect(screen.getByText('Création du skill Commits')).toBeInTheDocument();
    expect(screen.getByText('Suppression du skill vieux')).toBeInTheDocument();
    // Créé puis modifié dans la même réponse : une carte, « créé »
    const open = screen.getAllByRole('button', { name: 'Ouvrir le skill « commits »' });
    expect(open).toHaveLength(1);
    expect(screen.getByText('Skill créé · Messages de commit')).toBeInTheDocument();
    await user.click(open[0]!);
    expect(useSkills.getState().focus).toEqual({ id: 's1', name: 'commits' });
  });

  it('montre ce que change un skill au-dessus des boutons, puis dans le détail', async () => {
    const user = userEvent.setup();
    const preview = {
      skill: 'commits',
      name: null,
      description: null,
      lines: [
        { op: 'same' as const, text: '- Salue' },
        { op: 'del' as const, text: '- Va droit au but' },
        { op: 'add' as const, text: '- Fais court' },
        { op: 'gap' as const, text: '' },
      ],
      hidden: 0,
      removed: 1,
      added: 1,
      files_added: ['tarifs.csv'],
      files_replaced: [],
      files_removed: [],
    };
    const tool = {
      kind: 'tool' as const,
      call_id: 'u1',
      name: 'update_skill',
      input: { name: 'commits', old_text: '- Va droit au but', new_text: '- Fais court' },
      status: 'awaiting-approval' as const,
      options: ['allow-once' as const, 'deny' as const],
      host: true,
      preview,
    };
    const waiting: CodeAssistantMessage = { ...REPLY, status: 'streaming', parts: [tool] };
    const { rerender } = renderUi(<CodeReply message={waiting} isLast />);
    expect(screen.getByText('- Va droit au but').tagName).toBe('DEL');
    expect(screen.getByText('- Fais court').tagName).toBe('INS');
    expect(screen.getByText('tarifs.csv')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Autoriser une fois' })).toBeInTheDocument();

    // Refusé : l'aperçu reste, dans le détail de l'appel
    const denied: CodeAssistantMessage = {
      ...REPLY,
      parts: [{ ...tool, status: 'denied', options: undefined, output: '[Call refused]' }],
    };
    rerender(
      <TooltipProvider>
        <CodeReply message={denied} isLast />
      </TooltipProvider>,
    );
    expect(screen.queryByText('- Fais court')).toBeNull();
    await user.click(screen.getByRole('button', { name: /Modification du skill commits/ }));
    expect(screen.getByText('- Fais court')).toBeInTheDocument();
  });

  it('montre les fichiers du script d’un skill au-dessus des boutons, puis dans le détail', async () => {
    const user = userEvent.setup();
    const review = {
      skill: 'verif-cas',
      script: 'scripts/verifier.py',
      status: 'new' as const,
      approved: null,
      removed: [],
      files: [
        {
          path: 'scripts/verifier.py',
          size: 18,
          sha256: 'c'.repeat(64),
          script: true,
          state: 'same' as const,
          binary: false,
          code: 'print("vérifié")\n',
        },
      ],
    };
    const tool = {
      kind: 'tool' as const,
      call_id: 'r1',
      name: 'run_skill_script',
      input: { name: 'verif-cas', script: 'scripts/verifier.py' },
      status: 'awaiting-approval' as const,
      options: ['allow-once' as const, 'deny' as const],
      host: true,
      review,
    };
    const waiting: CodeAssistantMessage = { ...REPLY, status: 'streaming', parts: [tool] };
    const { rerender } = renderUi(<CodeReply message={waiting} isLast />);
    expect(screen.getByText(/Rien n'est encore validé pour ce skill/)).toBeInTheDocument();
    expect(screen.getByText('print("vérifié")')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Autoriser une fois' })).toBeInTheDocument();

    // Lancé : la revue reste, dans le détail de l'appel
    const done: CodeAssistantMessage = {
      ...REPLY,
      parts: [{ ...tool, status: 'completed', options: undefined, output: 'ok' }],
    };
    rerender(
      <TooltipProvider>
        <CodeReply message={done} isLast />
      </TooltipProvider>,
    );
    expect(screen.queryByText('print("vérifié")')).toBeNull();
    await user.click(screen.getByRole('button', { name: /scripts\/verifier\.py/ }));
    expect(screen.getByText('print("vérifié")')).toBeInTheDocument();
  });

  it('passe vidée, le temps d’être refaite après une coupure : pas de bloc, le robot s’anime', () => {
    const { container } = renderUi(
      <CodeReply
        message={{
          ...REPLY,
          status: 'streaming',
          paths: undefined,
          parts: [REPLY.parts[0]!, REPLY.parts[1]!, { kind: 'text', segment: 1, text: '' }],
        }}
        isLast
      />,
    );
    expect(container.querySelectorAll('.md')).toHaveLength(1);
    expect(screen.getByRole('status')).toBeInTheDocument();
  });

  it('en cours : ni liens ni bouton « Aperçu »', () => {
    renderUi(<CodeReply message={{ ...REPLY, status: 'streaming', paths: undefined }} isLast />);
    expect(screen.queryByRole('link', { name: 'src/app.ts' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Afficher l’aperçu de ce bloc' })).toBeNull();
  });
});

describe('volet de chaque page', () => {
  it('ouvert de la page Code, il ne paraît que sur elle', async () => {
    renderUi(
      <>
        <section aria-label="chat">
          <PreviewPane page="chat" />
        </section>
        <section aria-label="code">
          <PreviewPane page="code" />
        </section>
      </>,
    );
    act(() => openFilePreview('C:/ws/src/app.ts'));
    const code = screen.getByRole('region', { name: 'code' });
    expect(await within(code).findByRole('complementary', { name: 'Aperçu' })).toBeInTheDocument();
    expect(
      within(screen.getByRole('region', { name: 'chat' })).queryByRole('complementary'),
    ).toBeNull();
    // Changer de conversation dans le chat ne ferme pas celui de la page Code
    act(() => closePagePreview('chat'));
    expect(usePreview.getState()).toMatchObject({ open: true, closing: false });
    act(() => closePagePreview('code'));
    expect(usePreview.getState().closing).toBe(true);
  });

  it('se ferme quand la conversation Code est effacée, d’où que ce soit', () => {
    useCode.setState({ loaded: true, messages: [USER, REPLY] });
    renderHook(() => usePaneReset());
    act(() => openFilePreview('C:/ws/src/app.ts'));
    // Un message de plus ne le ferme pas
    act(() => useCode.setState({ messages: [USER, REPLY, { ...USER, message_id: 'code_2' }] }));
    expect(usePreview.getState().closing).toBe(false);
    act(() => useCode.setState({ messages: [] }));
    expect(usePreview.getState().closing).toBe(true);
  });
});
