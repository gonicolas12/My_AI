import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useApp } from '../stores/app';
import {
  createSessionFolder,
  moveSession,
  renameSession,
  renameSessionFolder,
  toggleSessionFolder,
} from './actions';
import type { SessionFolder, SessionSummary } from './events';

const api = vi.hoisted(() => ({
  renameSession: vi.fn(),
  moveSession: vi.fn(),
  createSessionFolder: vi.fn(),
  renameSessionFolder: vi.fn(),
  saveUiState: vi.fn(() => Promise.resolve({})),
}));
vi.mock('./api', () => ({ api }));

const sync = vi.hoisted(() => ({ getSocket: vi.fn(() => null), refreshSessions: vi.fn() }));
vi.mock('./sync', () => sync);

const SESSIONS: SessionSummary[] = [
  {
    id: 's1',
    name: 'Question A',
    last_modified: null,
    message_count: 2,
    folder_id: null,
    current: true,
  },
  {
    id: 's2',
    name: 'Recette',
    last_modified: null,
    message_count: 4,
    folder_id: 'd1',
    current: false,
  },
];

const FOLDERS: SessionFolder[] = [
  { id: 'd1', name: 'Cuisine' },
  { id: 'd2', name: 'Travail' },
];

const names = () => useApp.getState().sessions.map((session) => session.name);

beforeEach(() => {
  vi.clearAllMocks();
  useApp.setState({ sessions: SESSIONS, sessionFolders: FOLDERS, closedFolders: [], toasts: [] });
});

describe('renameSession', () => {
  it('affiche le nouveau nom tout de suite, puis celui retenu par le serveur', async () => {
    let answer!: (value: { name: string }) => void;
    api.renameSession.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve;
      }),
    );

    const done = renameSession('s1', 'Projet   X');
    expect(names()).toEqual(['Projet   X', 'Recette']);

    answer({ name: 'Projet X' });
    await expect(done).resolves.toBe(true);
    expect(api.renameSession).toHaveBeenCalledWith('s1', 'Projet   X');
    expect(names()).toEqual(['Projet X', 'Recette']);
  });

  it("remet l'ancien nom et affiche le refus du serveur", async () => {
    api.renameSession.mockRejectedValue(new Error('Conversation introuvable.'));

    await expect(renameSession('s1', 'Projet X')).resolves.toBe(false);

    expect(names()).toEqual(['Question A', 'Recette']);
    expect(useApp.getState().toasts.at(-1)?.message).toBe('Conversation introuvable.');
    // La liste est relue : elle reflète ce que le serveur a vraiment enregistré
    expect(sync.refreshSessions).toHaveBeenCalledWith(0);
  });
});

describe('dossiers de conversations', () => {
  const places = () => useApp.getState().sessions.map((session) => session.folder_id);
  const folderNames = () => useApp.getState().sessionFolders.map((folder) => folder.name);

  it('range une conversation tout de suite, et la remet à sa place si le serveur refuse', async () => {
    api.moveSession.mockResolvedValueOnce({ ok: true });
    const done = moveSession('s1', 'd2');
    expect(places()).toEqual(['d2', 'd1']);
    await expect(done).resolves.toBe(true);
    expect(api.moveSession).toHaveBeenCalledWith('s1', 'd2');

    api.moveSession.mockRejectedValueOnce(new Error('Dossier introuvable.'));
    await expect(moveSession('s2', null)).resolves.toBe(false);
    expect(places()).toEqual(['d2', 'd1']);
    expect(useApp.getState().toasts.at(-1)?.message).toBe('Dossier introuvable.');
    expect(sync.refreshSessions).toHaveBeenCalledWith(0);
  });

  it('crée un dossier et y range la conversation qui l’a demandé', async () => {
    api.createSessionFolder.mockResolvedValue({ id: 'd3', name: 'Études' });
    api.moveSession.mockResolvedValue({ ok: true });
    await expect(createSessionFolder('Études', 's1')).resolves.toBe(true);
    expect(folderNames()).toEqual(['Cuisine', 'Travail', 'Études']);
    expect(api.moveSession).toHaveBeenCalledWith('s1', 'd3');

    // Sans conversation, rien à ranger ; déjà relu par sessions.changed, pas de doublon
    api.moveSession.mockClear();
    await expect(createSessionFolder('Études')).resolves.toBe(true);
    expect(api.moveSession).not.toHaveBeenCalled();
    expect(folderNames()).toEqual(['Cuisine', 'Travail', 'Études']);
  });

  it('ne range rien quand le dossier n’a pas été créé', async () => {
    api.createSessionFolder.mockRejectedValue(new Error('refus'));
    await expect(createSessionFolder('Études', 's1')).resolves.toBe(false);
    expect(api.moveSession).not.toHaveBeenCalled();
    expect(places()).toEqual([null, 'd1']);
  });

  it('renomme un dossier sur place, et rend l’ancien nom si le serveur refuse', async () => {
    api.renameSessionFolder.mockResolvedValueOnce({ name: 'Boulot' });
    await expect(renameSessionFolder('d2', 'Boulot')).resolves.toBe(true);
    expect(folderNames()).toEqual(['Cuisine', 'Boulot']);
    api.renameSessionFolder.mockRejectedValueOnce(new Error('refus'));
    await expect(renameSessionFolder('d2', 'Autre')).resolves.toBe(false);
    expect(folderNames()).toEqual(['Cuisine', 'Boulot']);
  });

  it('retient les dossiers repliés, sans ceux qui n’existent plus', () => {
    vi.useFakeTimers();
    useApp.setState({ closedFolders: ['supprimé'] });
    toggleSessionFolder('d1');
    expect(useApp.getState().closedFolders).toEqual(['d1']);
    vi.runAllTimers();
    expect(api.saveUiState).toHaveBeenLastCalledWith({ closed_folders: ['d1'] });
    toggleSessionFolder('d1');
    vi.runAllTimers();
    expect(api.saveUiState).toHaveBeenLastCalledWith({ closed_folders: [] });
    vi.useRealTimers();
  });
});
