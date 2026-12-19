/*
 * Actions de l'utilisateur : envoyées par le WebSocket quand il est ouvert,
 * sinon par l'API REST. Un refus du serveur (réponse en cours, message vide…)
 * s'affiche en notification, avec son texte.
 */

import { t } from '../i18n';
import { notify, setTab, useApp } from '../stores/app';
import { followNewTurn } from '../stores/chat';
import { api, type ExportFormat, type UiState } from './api';
import { baseName } from './artifacts';
import type { ClientMessage } from './events';
import { shell } from './shell';
import { getSocket, refreshSessions } from './sync';
import { SocketError } from './ws';

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/** Message par le WebSocket ; repli REST tant que la connexion se rétablit */
async function viaSocket(
  message: ClientMessage,
  fallback: () => Promise<unknown>,
): Promise<Record<string, unknown> | null> {
  const socket = getSocket();
  try {
    if (!socket) throw new SocketError(t('connection.pending'), false);
    return await socket.send(message);
  } catch (error) {
    // Jamais parti : le passer par l'API REST. Parti puis connexion perdue :
    // pas de second envoi, il a peut-être été traité
    if (error instanceof SocketError && !error.sent) {
      await fallback();
      return null;
    }
    throw error;
  }
}

async function attempt<T>(action: () => Promise<T>, level: 'warning' | 'error' = 'warning') {
  try {
    return await action();
  } catch (error) {
    notify(level, errorText(error));
    return undefined;
  }
}

/** Un nouveau tour part d'ici : le fil revient en bas et suit sa réponse (Tk) */
function sent(result: unknown): boolean {
  if (result === undefined) return false;
  followNewTurn();
  return true;
}

export async function sendMessage(text: string): Promise<boolean> {
  return sent(
    await attempt(() => viaSocket({ type: 'chat.send', text }, () => api.send({ text }))),
  );
}

/** Nouvelle variante d'un tour : le message modifié, puis une nouvelle réponse */
export async function editMessage(mid: string, text: string): Promise<boolean> {
  return sent(
    await attempt(() =>
      viaSocket({ type: 'chat.send', text, edit_mid: mid }, () => api.editMessage(mid, text)),
    ),
  );
}

/** Régénère la réponse d'un tour (D5) : nouvelle variante ‹ k/n › du même message */
export async function regenerateAnswer(userMid: string): Promise<boolean> {
  return sent(
    await attempt(() =>
      viaSocket({ type: 'chat.send', text: '', edit_mid: userMid, regenerate: true }, () =>
        api.regenerate(userMid),
      ),
    ),
  );
}

export async function stopGeneration(): Promise<void> {
  await attempt(() => viaSocket({ type: 'chat.stop' }, () => api.stop()));
}

export async function cancelQueued(requestId: string): Promise<void> {
  await attempt(() =>
    viaSocket({ type: 'chat.cancel', request_id: requestId }, () =>
      Promise.reject(new Error(t('connection.pending'))),
    ),
  );
}

/** Réponse à une demande de confirmation ; remember : outil MCP « toujours autorisé » */
export async function answerConfirm(
  confirmId: string,
  accepted: boolean,
  remember = false,
): Promise<void> {
  await attempt(() =>
    viaSocket({ type: 'confirm.response', confirm_id: confirmId, accepted, remember }, () =>
      Promise.reject(new Error(t('connection.pending'))),
    ),
  );
}

/** Le chat, pas la page Code : une conversation s'ouvre là où elle s'affiche */
function showChat(): void {
  if (useApp.getState().tab === 'code') setTab('chat');
}

export async function newConversation(): Promise<void> {
  showChat();
  await attempt(() => api.newConversation());
}

export async function clearConversation(): Promise<void> {
  await attempt(() => api.clear());
}

export async function saveConversation(): Promise<void> {
  const result = await attempt(() => api.save());
  if (result && !result.saved) notify('info', t('actions.nothingToSave'));
}

export async function openSession(id: string): Promise<void> {
  showChat();
  await attempt(() => api.loadSession(id));
}

export async function removeSession(id: string): Promise<void> {
  await attempt(() => api.deleteSession(id));
}

/** Nom d'une conversation de la liste, changé sur place */
function showSessionName(id: string, name: string): void {
  useApp.setState((state) => ({
    sessions: state.sessions.map((session) => (session.id === id ? { ...session, name } : session)),
  }));
}

/**
 * Renomme une conversation (crayon de la barre latérale) : le nouveau nom
 * s'affiche tout de suite, la liste relue après sessions.changed le confirme.
 * Refusé ou en échec : l'ancien nom revient. Vrai si le nom est retenu.
 */
export async function renameSession(id: string, name: string): Promise<boolean> {
  const previous = useApp.getState().sessions.find((session) => session.id === id)?.name;
  showSessionName(id, name);
  const result = await attempt(() => api.renameSession(id, name));
  if (result === undefined) {
    if (previous !== undefined) showSessionName(id, previous);
    refreshSessions(0);
    return false;
  }
  if (result.name !== name) showSessionName(id, result.name);
  return true;
}

// ── Dossiers de conversations ───────────────────────────────────────────────

/** Crée un dossier de conversations, et y range aussitôt une conversation s'il y en a une */
export async function createSessionFolder(
  name: string,
  sessionId: string | null = null,
): Promise<boolean> {
  const folder = await attempt(() => api.createSessionFolder(name));
  if (!folder) return false;
  useApp.setState((state) => ({
    // La liste relue après sessions.changed a pu arriver avant cette réponse
    sessionFolders: state.sessionFolders.some((other) => other.id === folder.id)
      ? state.sessionFolders
      : [...state.sessionFolders, folder],
  }));
  return sessionId === null || moveSession(sessionId, folder.id);
}

/** Range une conversation dans un dossier, ou l'en sort (null) ; refusé, elle revient */
export async function moveSession(id: string, folderId: string | null): Promise<boolean> {
  const show = (folder: string | null) =>
    useApp.setState((state) => ({
      sessions: state.sessions.map((session) =>
        session.id === id ? { ...session, folder_id: folder } : session,
      ),
    }));
  const previous = useApp.getState().sessions.find((session) => session.id === id)?.folder_id;
  show(folderId);
  if ((await attempt(() => api.moveSession(id, folderId))) !== undefined) return true;
  show(previous ?? null);
  refreshSessions(0);
  return false;
}

/** Nom d'un dossier de conversations, changé sur place */
function showFolderName(id: string, name: string): void {
  useApp.setState((state) => ({
    sessionFolders: state.sessionFolders.map((folder) =>
      folder.id === id ? { ...folder, name } : folder,
    ),
  }));
}

export async function renameSessionFolder(id: string, name: string): Promise<boolean> {
  const previous = useApp.getState().sessionFolders.find((folder) => folder.id === id)?.name;
  showFolderName(id, name);
  const result = await attempt(() => api.renameSessionFolder(id, name));
  if (result === undefined) {
    if (previous !== undefined) showFolderName(id, previous);
    refreshSessions(0);
    return false;
  }
  if (result.name !== name) showFolderName(id, result.name);
  return true;
}

/** Supprime un dossier : ses conversations sont gardées, la liste relue les montre hors dossier */
export async function removeSessionFolder(id: string): Promise<void> {
  await attempt(() => api.deleteSessionFolder(id));
}

/** Replie ou ouvre un dossier de conversations ; retenu d'un lancement à l'autre */
export function toggleSessionFolder(id: string): void {
  const { closedFolders, sessionFolders } = useApp.getState();
  const next = closedFolders.includes(id)
    ? closedFolders.filter((other) => other !== id)
    : [...closedFolders, id];
  // Sans les dossiers supprimés depuis
  const kept = next.filter((other) => sessionFolders.some((folder) => folder.id === other));
  useApp.setState({ closedFolders: kept });
  saveUiState('closed_folders', kept);
}

/** Note de 1 à 5 étoiles (RLHF) ; vrai si elle a été enregistrée */
export async function rateAnswer(mid: string, score: number): Promise<boolean> {
  const result = await attempt(() => api.rate(mid, score));
  return result !== undefined;
}

/** Document produit par l'appli → son application (les autres sont refusés) */
export async function openFile(path: string): Promise<void> {
  await attempt(() => api.openFile(path));
}

/** Chemin cité ou joint → Explorateur, fichier sélectionné ; jamais exécuté */
export async function revealPath(path: string): Promise<void> {
  await attempt(() => api.revealFile(path));
}

/** Document produit → copie dans Téléchargements (clic sur le nom dans Tk) */
export async function saveToDownloads(path: string): Promise<void> {
  const result = await attempt(() => api.downloadFile(path), 'error');
  if (result) {
    notify('success', t('actions.downloaded', { name: baseName(path), path: result.path }));
  }
}

const EXPORT_EXTENSIONS: Record<ExportFormat, string> = {
  markdown: 'md',
  html: 'html',
  pdf: 'pdf',
};

/**
 * Export de la conversation (section « Export » de Tk) vers le fichier choisi
 * dans le dialogue du système ; dans un navigateur, dans outputs/exports/
 */
export async function exportConversation(format: ExportFormat): Promise<void> {
  let path: string | null = null;
  if (shell.canPickFiles()) {
    path = await shell.saveFile(`conversation.${EXPORT_EXTENSIONS[format]}`, format);
    if (!path) return; // dialogue annulé
  }
  try {
    const result = await api.exportConversation(format, path);
    notify('success', t('actions.exported', { format: format.toUpperCase(), path: result.path }));
  } catch (error) {
    notify('error', errorText(error));
  }
}

const uiTimers = new Map<string, ReturnType<typeof setTimeout>>();

/** Retient un état de l'interface d'un lancement à l'autre (data/.desktop_state.json) */
function saveUiState<K extends keyof UiState>(key: K, value: UiState[K]): void {
  const previous = uiTimers.get(key);
  if (previous) clearTimeout(previous);
  uiTimers.set(
    key,
    setTimeout(() => {
      uiTimers.delete(key);
      void api.saveUiState({ [key]: value }).catch(() => undefined);
    }, 400),
  );
}

export function setSidebarOpen(open: boolean): void {
  useApp.setState({ sidebarOpen: open });
  saveUiState('sidebar_open', open);
}

export function savePreviewWidth(width: number): void {
  saveUiState('preview_width', width);
}

export function toggleSidebar(): void {
  setSidebarOpen(!useApp.getState().sidebarOpen);
}
