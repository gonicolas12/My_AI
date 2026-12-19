/*
 * Client REST du serveur local (interfaces/desktop/server.py).
 *
 * Le jeton du lancement arrive dans le fragment de l'URL (#token=…) : il est
 * lu une fois, retiré de l'adresse, puis gardé dans sessionStorage pour
 * survivre à un rechargement de la page. Chaque requête le présente.
 */

import type {
  AgentInfo,
  AgentsList,
  ApprovalDecision,
  AttachmentView,
  CodeSnapshot,
  CodeState,
  ConversationSnapshot,
  EngineStatus,
  McpConfirmPolicy,
  McpResource,
  McpResourceTemplate,
  McpServer,
  McpTransport,
  MemoryJob,
  RelayStatus,
  ResourceMetrics,
  RunAttachment,
  RunSummary,
  RunView,
  ScriptReview,
  SessionFolder,
  SessionSummary,
  VoiceInputState,
  VoiceOutputState,
} from './events';
import { t } from '../i18n';

const TOKEN_KEY = 'my_ai.token';

let token: string | null = null;

/** Lit le jeton (fragment de l'URL, sinon sessionStorage) et l'ôte de l'adresse. */
export function initToken(): string | null {
  const params = new URLSearchParams(window.location.hash.slice(1));
  const fromHash = params.get('token');
  if (fromHash) {
    token = fromHash;
    try {
      sessionStorage.setItem(TOKEN_KEY, fromHash);
    } catch {
      // stockage indisponible : le jeton reste en mémoire
    }
    params.delete('token');
    const rest = params.toString();
    const url = window.location.pathname + window.location.search + (rest ? `#${rest}` : '');
    window.history.replaceState(null, '', url);
    return token;
  }
  try {
    token = sessionStorage.getItem(TOKEN_KEY);
  } catch {
    token = null;
  }
  return token;
}

export function getToken(): string | null {
  return token;
}

/**
 * Icône d'un site cité (GET /api/favicon), jeton dans l'adresse : une image ne
 * présente pas d'en-tête, et la page n'en charge aucune hors de ce serveur.
 */
export function faviconUrl(host: string): string {
  const params = new URLSearchParams({ host });
  if (token) params.set('token', token);
  return `/api/favicon?${params.toString()}`;
}

/** Réservé aux tests */
export function setToken(value: string | null): void {
  token = value;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }
  let response: Response;
  try {
    response = await fetch(path, { method, headers, body: payload, cache: 'no-store' });
  } catch {
    throw new ApiError(0, t('connection.noResponse'));
  }
  if (!response.ok) {
    let detail = t('connection.httpError', { status: response.status });
    try {
      const data = (await response.json()) as { detail?: unknown };
      if (typeof data.detail === 'string') detail = data.detail;
    } catch {
      // corps vide ou non JSON
    }
    throw new ApiError(response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export interface StatusResponse {
  status: EngineStatus;
  relay: RelayStatus;
  dev: boolean;
  /** Le service de chat répond (GET /api/conversation) */
  chat: boolean;
  /** Seq du dernier événement publié avant la lecture de cet état */
  seq: number;
}

/** GET /api/mcp et réponse des changements du menu MCP */
export interface McpListing {
  servers: McpServer[];
  /** SDK MCP installé (pip install mcp) */
  sdk: boolean;
}

/** Serveur MCP envoyé par le formulaire ; une variable ou un en-tête à null garde sa valeur */
export interface McpServerFields {
  name: string;
  transport: McpTransport;
  command: string;
  args: string[];
  env: Record<string, string | null>;
  cwd: string | null;
  url: string | null;
  headers: Record<string, string | null>;
  auth: 'oauth' | null;
  confirm: McpConfirmPolicy;
  timeout: number;
  enabled: boolean;
}

/** Ressources des serveurs MCP connectés, chacune avec son serveur */
export interface McpResourcesListing {
  resources: (McpResource & { server: string })[];
  templates: (McpResourceTemplate & { server: string })[];
}

export interface UiState {
  sidebar_open?: boolean;
  /** Largeur du volet d'aperçu (px) */
  preview_width?: number;
  /** Dossiers de conversations repliés */
  closed_folders?: string[];
}

/** Page d'aperçu du volet de droite (interfaces/desktop/previews.py) */
/** Dossier glissé dans la saisie : les fichiers joints, les images laissées de côté */
export interface FolderAttachments {
  folder: string;
  attachments: AttachmentView[];
  images_skipped: number;
}

/** Début d'un fichier texte, pour son aperçu (POST /api/files/text) */
export interface FileText {
  text: string;
  /** Fichier plus long : seul son début est là */
  truncated: boolean;
  /**
   * Page web : la même, ses feuilles de style, scripts et images de son dossier
   * dedans (interfaces/html_page.py), quand elle en a ; text reste la source
   */
  page?: string;
}

/** Taille et date d'un fichier, pour l'en-tête de son aperçu (POST /api/files/info) */
export interface FileInfo {
  size: number;
  /** Dernière modification (ISO) */
  modified: string;
}

export interface PreviewView {
  id: string;
  /** native : visionneuse Office de la fenêtre (shell.nativePreview), sans page */
  kind: 'html' | 'svg' | 'document' | 'pdf' | 'native';
  title: string;
  /** Page à charger dans l'iframe isolée, ou le PDF lui-même ; vide pour native */
  url: string;
  /** Document d'origine (aperçu d'un fichier) */
  path: string | null;
}

export interface VoiceStatus {
  input_available: boolean;
  output_available: boolean;
  input_state: VoiceInputState;
  output_state: VoiceOutputState;
  speaking_key: string | null;
  autoread: boolean;
}

/** Résultat de la recherche globale (core/conversation_search.py) */
export interface SearchResult {
  workspace_id: string;
  workspace_name: string;
  message_index: number;
  role: string;
  timestamp: string;
  excerpt: string;
}

export interface FolderView {
  path: string;
  name: string;
  file_count: number;
  chunks: number;
  indexed_at: string;
}

/** Indexation d'un dossier projet en cours */
export interface FolderJob {
  path: string;
  name: string;
  verb: string;
  done: number;
  total: number;
}

export interface FoldersStatus {
  available: boolean;
  session: string | null;
  folders: FolderView[];
  running: FolderJob[];
}

export interface HistoryEntry {
  id: number;
  query: string;
  is_favorite: boolean;
  timestamp: string | null;
}

export type ExportFormat = 'markdown' | 'html' | 'pdf';

export interface SlashCommand {
  /** D'où vient la commande, montré à côté d'elle : prompt de la bibliothèque, skill, serveur MCP */
  kind?: 'prompt' | 'skill' | 'mcp';
  /** Prompt d'un serveur MCP (« /serveur:prompt ») : son serveur */
  server?: string;
  /** Skill (« /nom-du-skill demande ») : ses instructions, puis la demande */
  skill?: boolean;
  /** Skill : son nom (la commande est « skill:nom » quand un prompt porte ce nom) */
  name?: string;
  command: string;
  title: string;
  description: string;
}

/** Travail sur les modèles Ollama (model_setup.py) : pull, apply (Réglages), install (assistant) */
export type ModelAction = 'pull' | 'apply' | 'install';

export interface ModelJob {
  action: ModelAction;
  name: string;
  running: boolean;
  ok: boolean | null;
  fraction: number;
  status: string;
  message: string;
  log: string[];
}

/** Langue de l'interface et des réponses du modèle (language.default de config.yaml) */
export interface LanguageView {
  language: string;
  languages: string[];
}

/** Réglages lus dans config.yaml (settings.py) */
export interface SettingsView {
  base_model: string;
  generation: GenerationParams;
  num_ctx_choices: number[];
  language: string;
  languages: string[];
  relay_auto_start: boolean;
}

export interface GenerationParams {
  temperature: number;
  num_ctx: number;
  timeout: number;
}

/** Modèles d'Ollama : installés (my_ai compris), bases possibles de my_ai */
export interface ModelsView {
  ollama: boolean;
  installed: string[];
  bases: string[];
  base_model: string;
}

/** Assistant de premier lancement : Ollama, matériel, recommandation */
export interface OnboardingInfo {
  ollama: boolean;
  ram_gb: number | null;
  vram_gb: number | null;
  cpu_cores: number | null;
  recommended: string;
  choices: string[];
  job: ModelJob | null;
}

/** Onglets de la Mémoire (memory.py) */
export type MemoryTab = 'facts' | 'document' | 'conversation';

export interface MemoryItem {
  kind: 'fact' | 'vector';
  id: number | string;
  /** Fait */
  category?: string;
  key?: string;
  value?: string;
  source?: string;
  confidence?: number;
  updated_at?: string;
  /** Document ou message de conversation */
  collection?: string;
  content?: string;
  metadata?: Record<string, string | number | boolean | null>;
  provenance: string;
}

/** Document de l'onglet Documents ; ses morceaux (chunks) restent internes */
export interface MemoryDocument {
  kind: 'document';
  id: string;
  /** Nom dans la mémoire : « dossier/chemin » pour un fichier d'un dossier déposé */
  name: string;
  /** Nom affiché : dans un dossier, le chemin du fichier dedans */
  label: string;
  folder: string | null;
  /** Mise en mémoire de sa version actuelle (ISO) */
  created: string;
  /** Type de pièce jointe : PDF, Code, Image… */
  type: string | null;
  /** « manual » : ajouté à la main (bouton Ajouter, dépôt) */
  source: string | null;
}

/** Dossier déposé sur l'onglet Documents, avec ses documents */
export interface MemoryFolder {
  kind: 'folder';
  id: string;
  /** Son identité : deux dossiers du même nom restent distincts */
  key: string;
  name: string;
  files: number;
  /** Recherche qui n'en trouve qu'une partie : tous ses fichiers (« 1 fichier sur 4 ») */
  total?: number;
  created: string;
  source: string | null;
  documents: MemoryDocument[];
}

export type MemoryGroup = MemoryDocument | MemoryFolder;

/**
 * Aperçu d'un document de l'onglet Documents : la copie de son fichier
 * d'origine (path), sinon le texte gardé en mémoire (text)
 */
export interface MemoryDocumentPreview {
  id: string;
  name: string;
  label: string;
  folder: string | null;
  type: string | null;
  created: string;
  path: string | null;
  size: number | null;
  text: string | null;
  truncated: boolean;
}

export interface MemoryPage {
  /** Faits, messages ; onglet Documents : documents et dossiers */
  items: (MemoryItem | MemoryGroup)[];
  total: number;
  page: number;
  pages: number;
  stats: { facts: number; documents: number; conversations: number };
  categories: string[];
  /** Documents ajoutés pas encore rangés */
  jobs: MemoryJob[];
}

/** Fichiers (noms) et dossiers déjà en mémoire (POST /api/memory/documents/existing) */
export interface ExistingItem {
  /** Nom tel qu'envoyé (un chemin pour le dialogue du système) */
  name: string;
  /** Le plus récent du même nom : le document, ou le dossier, qu'il mettrait à jour */
  target: string;
  /** Sa date d'ajout (ISO) */
  created: string;
  /** Combien de documents, ou de dossiers, portent ce nom */
  count: number;
}

export interface ExistingDocuments {
  files: ExistingItem[];
  folders: ExistingItem[];
}

/** Documents ajoutés (POST /api/memory/documents) ; un refus est aussi notifié */
export interface AddedDocuments {
  jobs: MemoryJob[];
  refused: { name: string; message: string }[];
}

/** Prompt de la bibliothèque (prompts.py) */
export interface PromptTemplate {
  id: string;
  command: string | null;
  title: string;
  description: string;
  content: string;
  builtin: boolean;
}

export interface PromptFields {
  title: string;
  command: string;
  description: string;
  content: string;
}

/** Origine d'un skill : panneau, import, chat ou conversation Code */
export type SkillOrigin = 'manual' | 'import' | 'chat' | 'code';

/** Skill de la liste du panneau (skills.py) */
export interface SkillSummary {
  id: string;
  name: string;
  description: string;
  enabled: boolean;
  created: string;
  updated: string;
  origin: SkillOrigin;
  /** Autres fichiers du skill (références, modèles, scripts) */
  file_count?: number;
}

/** Skill entier : instructions, autres champs de l'en-tête de SKILL.md, fichiers */
export interface SkillView extends SkillSummary {
  instructions: string;
  meta: Record<string, string>;
  /** Autres fichiers, chemins relatifs au dossier du skill (« / ») */
  files: { path: string; size: number }[];
  /** Dossier du skill, chemin complet (aperçu d'un de ses fichiers) */
  folder: string;
  /** Version gardée avant la dernière modification du modèle ; null s'il n'en a pas */
  previous?: SkillPrevious | null;
  /** Skill qui a des scripts : ses fichiers comparés à ceux que l'utilisateur a
   * validés (sans le code) ; null sans script */
  scripts?: ScriptReview | null;
}

/** Version gardée d'un skill (SkillLibrary.previous) : by « chat » ou « code », celle
 * d'avant une modification du modèle ; « restore », celle d'avant un retour en arrière */
export interface SkillPrevious {
  name: string;
  description: string;
  saved: string;
  by: string;
}

export interface SkillFields {
  name: string;
  description: string;
  instructions: string;
}

/** Que faire d'un skill importé dont le nom est pris : demander, remplacer, garder les deux */
export type SkillConflictChoice = 'ask' | 'replace' | 'keep';

/** Formats d'export d'un skill : son dossier en archive, ou SKILL.md seul */
export type SkillExportFormat = 'zip' | 'skill' | 'md';

/** Résultat d'un import ; conflict : noms déjà pris, rien n'a été importé */
export interface SkillImport {
  imported: SkillSummary[];
  failed: { source: string; error: string }[];
  conflict: string[];
  message?: string;
}

/** Statistiques de la page Agents (stats_section.py de Tk), sur les fils gardés */
export interface AgentStats {
  /** Agents qui ont répondu */
  tasks: number;
  /** Types d'agents différents employés */
  agents: number;
  /** Part des fils terminés qui ont réussi (%), null tant qu'aucun n'est terminé */
  success_rate: number | null;
}

/** Liste des fils d'exécution de la page Agents, et le seq de sa lecture */
export interface RunsResponse {
  runs: RunSummary[];
  /** Fil en cours, d'où qu'il vienne (page, téléphone, tâche planifiée) */
  active: string | null;
  /** L'exécuteur partagé est occupé (page Agents, mobile ou tâche planifiée) */
  busy: boolean;
  stats: AgentStats;
  seq: number;
}

/** Moniteur de ressources : dernière mesure, et les 60 dernières pour les mini-graphiques */
export interface ResourcesSnapshot {
  metrics: ResourceMetrics;
  history: { cpu: number[]; ram: number[]; gpu: number[]; tps: number[] };
  inferences: number;
  interval: number;
}

/** Planning d'une tâche (core/scheduler.py) */
export type TaskSchedule =
  | { type: 'daily'; at: string }
  | { type: 'weekly'; days: number[]; at: string }
  | { type: 'interval'; seconds: number }
  | { type: 'cron'; expr: string };

/** Statut de la dernière exécution d'une tâche planifiée */
export type ScheduledStatus = 'success' | 'partial' | 'interrupted' | 'deferred' | 'error';

/** Tâche planifiée (data/scheduled_tasks.json), avec son planning et sa source en clair */
export interface ScheduledTask {
  id: string;
  name: string;
  enabled: boolean;
  kind: 'single' | 'workflow' | 'debate';
  task: string;
  nodes: { id: string; agent_type: string; name: string; color: string; icon: string }[];
  connections: { from: string; to: string }[];
  debate: { agent_a: string; agent_b: string; rounds: number } | null;
  schedule: TaskSchedule;
  run_if_missed: boolean;
  created_at: string;
  next_run: string | null;
  last_run: string | null;
  last_status: ScheduledStatus | null;
  last_output_file: string | null;
  /** « tous les jours à 08:00 », « chaque Lun, Jeu à 09:00 »… */
  description: string;
  /** « Agent : WebAgent », « Workflow : 2 agents », « Débat : A vs B » */
  source: string;
}

export interface ScheduleList {
  tasks: ScheduledTask[];
  /** croniter installé : les plannings « cron » sont possibles */
  croniter: boolean;
  /** « Exécuter même l'appli fermée » (Planificateur de tâches de Windows) */
  background: { available: boolean; registered: boolean };
}

/** Champs du dialogue d'une tâche ; la source ne compte qu'à la création */
export interface TaskFields {
  name: string;
  task: string;
  schedule: {
    type: TaskSchedule['type'];
    at?: string;
    days?: number[];
    every?: string;
    unit?: 'minutes' | 'heures';
    expr?: string;
  };
  run_if_missed: boolean;
  source?: {
    kind: 'single' | 'workflow' | 'debate';
    agent?: string;
    agent_a?: string;
    agent_b?: string;
    rounds?: number;
    nodes?: { id: string; agent_type: string; name: string; color: string; icon: string }[];
    connections?: { from: string; to: string }[];
  };
}

/** Nœud ou lien envoyé à l'exécution (identifiants entiers, comme Tk) */
export interface RunRequest {
  task: string;
  nodes: {
    id: number;
    agent_type: string;
    name: string;
    color: string;
    icon: string;
    x: number;
    y: number;
  }[];
  connections: { from: number; to: number }[];
  attachments: { path: string; type: string }[];
}

/** Fichiers choisis ou déposés, vérifiés (zone de tâche des agents, page Code) */
export interface CheckedAttachments {
  attachments: RunAttachment[];
  refused: string[];
}

/** Fichier de workflow : format JSON de WorkflowCanvas.to_dict (Tk) */
export interface WorkflowFile {
  version: string;
  nodes: Record<
    string,
    {
      agent_type: string;
      name: string;
      color: string;
      icon: string;
      x: number;
      y: number;
      status: string;
    }
  >;
  connections: { from: number; to: number }[];
  zoom: number;
  pan_x: number;
  pan_y: number;
}

const post = <T>(path: string, body?: unknown) => request<T>('POST', path, body);

const enc = encodeURIComponent;

export const api = {
  status: () => request<StatusResponse>('GET', '/api/status'),
  shutdown: () => request<{ ok: boolean }>('POST', '/api/shutdown'),

  conversation: () => request<ConversationSnapshot>('GET', '/api/conversation'),
  send: (body: {
    text: string;
    attachment_ids?: string[] | null;
    edit_mid?: string | null;
    regenerate?: boolean;
  }) => request<{ request_id: string }>('POST', '/api/conversation/send', body),
  stop: () => request<{ stopped: boolean }>('POST', '/api/conversation/stop'),
  newConversation: () => request<{ ok: boolean }>('POST', '/api/conversation/new'),
  clear: () => request<{ ok: boolean }>('POST', '/api/conversation/clear'),
  save: () => request<{ saved: boolean }>('POST', '/api/conversation/save'),
  navigate: (mid: string, version: number) =>
    request<{ ok: boolean }>('POST', `/api/conversation/branches/${encodeURIComponent(mid)}`, {
      version,
    }),

  sessions: () =>
    request<{ sessions: SessionSummary[]; folders: SessionFolder[] }>('GET', '/api/sessions'),
  loadSession: (id: string) =>
    request<{ ok: boolean }>('POST', `/api/sessions/${encodeURIComponent(id)}/load`),
  deleteSession: (id: string) =>
    request<{ deleted: boolean }>('DELETE', `/api/sessions/${encodeURIComponent(id)}`),
  /** Nom retenu par le serveur : espaces resserrés, 120 caractères au plus */
  renameSession: (id: string, name: string) =>
    request<{ name: string }>('PUT', `/api/sessions/${encodeURIComponent(id)}/name`, { name }),
  /** folderId null : hors dossier */
  moveSession: (id: string, folderId: string | null) =>
    request<{ ok: boolean }>('PUT', `/api/sessions/${encodeURIComponent(id)}/folder`, {
      folder_id: folderId,
    }),
  createSessionFolder: (name: string) => post<SessionFolder>('/api/session-folders', { name }),
  renameSessionFolder: (id: string, name: string) =>
    request<{ name: string }>('PUT', `/api/session-folders/${enc(id)}/name`, { name }),
  deleteSessionFolder: (id: string) =>
    request<{ deleted: boolean }>('DELETE', `/api/session-folders/${enc(id)}`),

  attachments: () => request<{ attachments: AttachmentView[] }>('GET', '/api/attachments'),
  removeAttachment: (id: string) =>
    request<{ removed: boolean }>('DELETE', `/api/attachments/${encodeURIComponent(id)}`),

  /** Un fichier ; un dossier joint ses fichiers (ChatService.add_folder) */
  addAttachment: (path: string, type?: string) =>
    post<AttachmentView | FolderAttachments>('/api/attachments', { path, type: type ?? null }),
  uploadAttachment: (file: Blob, name: string) => {
    const form = new FormData();
    form.append('file', file, name);
    return post<AttachmentView>('/api/attachments/upload', form);
  },

  rate: (mid: string, score: number) =>
    post<{ rating: number }>(`/api/conversation/messages/${encodeURIComponent(mid)}/rating`, {
      score,
    }),
  slashCommands: (prefix: string) =>
    request<{ commands: SlashCommand[] }>(
      'GET',
      `/api/prompts/commands?prefix=${encodeURIComponent(prefix)}`,
    ),

  /** base : fichier Markdown affiché, dont les images de son dossier s'affichent aussi */
  fileLinks: (paths: string[], base?: string) =>
    post<{ links: Record<string, string | null> }>(
      '/api/files/links',
      base ? { paths, base } : { paths },
    ),
  openFile: (path: string) => post<{ ok: boolean }>('/api/files/open', { path }),
  revealFile: (path: string) => post<{ ok: boolean }>('/api/files/reveal', { path }),
  downloadFile: (path: string) => post<{ path: string }>('/api/files/download', { path }),
  /** Début d'un fichier texte ; 415 pour un fichier binaire */
  fileText: (path: string) => post<FileText>('/api/files/text', { path }),
  fileInfo: (path: string) => post<FileInfo>('/api/files/info', { path }),

  artifactPreview: (body: {
    code: string;
    kind: 'html' | 'svg';
    title: string;
    language: string;
    index: number;
  }) => post<PreviewView>('/api/previews/artifact', body),
  /** native : la fenêtre peut afficher Word, Excel et PowerPoint avec les visionneuses de Windows */
  documentPreview: (path: string, native = false) =>
    post<PreviewView>('/api/previews/document', { path, native }),
  previewInBrowser: (id: string) =>
    post<{ path: string }>(`/api/previews/${encodeURIComponent(id)}/browser`),

  editMessage: (mid: string, text: string) =>
    post<{ request_id: string }>('/api/conversation/send', { text, edit_mid: mid }),
  regenerate: (mid: string) =>
    post<{ request_id: string }>('/api/conversation/send', {
      text: '',
      edit_mid: mid,
      regenerate: true,
    }),

  voiceStatus: () => request<VoiceStatus>('GET', '/api/voice'),
  toggleDictation: () => post<{ state: VoiceInputState }>('/api/voice/input'),
  stopDictation: () => post<{ ok: boolean }>('/api/voice/input/stop'),
  speak: (text: string, key: string) =>
    post<{ state: VoiceOutputState }>('/api/voice/speak', { text, key }),
  stopSpeaking: () => post<{ ok: boolean }>('/api/voice/stop'),
  setAutoread: (enabled: boolean) =>
    request<{ autoread: boolean }>('PUT', '/api/voice/autoread', { enabled }),

  search: (query: string) =>
    request<{ available: boolean; results: SearchResult[] }>(
      'GET',
      `/api/search?q=${encodeURIComponent(query)}`,
    ),
  reindexSearch: () => post<{ available: boolean; messages: number }>('/api/search/reindex'),

  folders: () => request<FoldersStatus>('GET', '/api/folders'),
  attachFolder: (path: string) => post<FolderJob>('/api/folders', { path }),
  reindexFolder: (path: string) => post<FolderJob>('/api/folders/reindex', { path }),
  detachFolder: (path: string) => post<{ detached: boolean }>('/api/folders/detach', { path }),

  history: (query: string, favorites: boolean) =>
    request<{ entries: HistoryEntry[] }>(
      'GET',
      `/api/history?q=${encodeURIComponent(query)}&favorites=${favorites ? 'true' : 'false'}`,
    ),
  toggleFavorite: (id: number) => post<{ is_favorite: boolean }>(`/api/history/${id}/favorite`),
  deleteHistory: (id: number) => request<{ deleted: boolean }>('DELETE', `/api/history/${id}`),

  exportConversation: (format: ExportFormat, path: string | null) =>
    post<{ path: string }>('/api/export', { format, path }),

  uiState: () => request<UiState>('GET', '/api/ui'),
  saveUiState: (state: UiState) => request<UiState>('PUT', '/api/ui', state),

  language: () => request<LanguageView>('GET', '/api/i18n'),
  setLanguage: (language: string) => request<LanguageView>('PUT', '/api/i18n', { language }),
  settings: () => request<SettingsView>('GET', '/api/settings'),
  settingsModels: () => request<ModelsView>('GET', '/api/settings/models'),
  modelJob: () => request<{ job: ModelJob | null }>('GET', '/api/settings/models/job'),
  pullModel: (name: string) =>
    post<{ job: ModelJob | null }>('/api/settings/models/pull', { name }),
  applyModel: (name: string) =>
    post<{ job: ModelJob | null }>('/api/settings/models/apply', { name }),
  saveGeneration: (params: GenerationParams) =>
    request<GenerationParams>('PUT', '/api/settings/generation', params),
  setSettingFlag: (name: 'relay.auto_start', value: boolean) =>
    request<SettingsView>('PUT', '/api/settings/flags', { name, value }),
  restartOnboarding: () => post<{ ok: boolean }>('/api/settings/onboarding/restart'),

  memoryPage: (tab: MemoryTab, query: string, category: string | null, page: number) =>
    request<MemoryPage>(
      'GET',
      `/api/memory?tab=${tab}&q=${encodeURIComponent(query)}&page=${page}` +
        (category ? `&category=${encodeURIComponent(category)}` : ''),
    ),
  addFact: (category: string, text: string) =>
    post<{ id: number }>('/api/memory/facts', { category, text }),
  /** Fichiers à mettre en mémoire, par leur chemin ; lus en arrière-plan (memory.jobs) */
  /** targets : nom de fichier → document qu'il met à jour (« Mettre à jour ») */
  addMemoryDocuments: (paths: string[], targets: Record<string, string> = {}) =>
    post<AddedDocuments>('/api/memory/documents', { paths, targets }),
  /** Fichier sans chemin (dépôt, navigateur) : son contenu part au serveur ; replace :
   * le document qu'il met à jour */
  uploadMemoryDocument: (file: Blob, name: string, replace?: string) => {
    const form = new FormData();
    form.append('file', file, name);
    if (replace) form.append('replace', replace);
    return post<AddedDocuments>('/api/memory/documents/upload', form);
  },
  /** Dossier déposé : ses fichiers et leur chemin dedans, rangés sous son nom */
  uploadMemoryFolder: (folder: string, files: { file: File; path: string }[], target?: string) => {
    const form = new FormData();
    form.append('folder', folder);
    if (target) form.append('target', target);
    for (const { file, path } of files) {
      form.append('paths', path);
      form.append('files', file, file.name);
    }
    return post<AddedDocuments>('/api/memory/documents/folder', form);
  },
  /** Lesquels sont déjà en mémoire : la fenêtre demande s'il faut les mettre à jour */
  memoryDocumentPreview: (document: string) =>
    post<MemoryDocumentPreview>('/api/memory/documents/preview', { document }),
  existingMemoryDocuments: (names: string[], folders: string[]) =>
    post<ExistingDocuments>('/api/memory/documents/existing', { names, folders }),
  deleteMemoryDocument: (document: string) =>
    request<{ ok: boolean }>(
      'DELETE',
      `/api/memory/documents?document=${encodeURIComponent(document)}`,
    ),
  /** Un dossier déposé, par sa clé : un autre dossier du même nom reste */
  deleteMemoryFolder: (key: string) =>
    request<{ ok: boolean }>('DELETE', `/api/memory/folders?folder=${encodeURIComponent(key)}`),
  updateMemory: (tab: MemoryTab, id: number | string, text: string) =>
    request<{ ok: boolean }>('PUT', `/api/memory/${tab}/${encodeURIComponent(String(id))}`, {
      text,
    }),
  deleteMemory: (tab: MemoryTab, id: number | string, atSource: boolean) =>
    request<{ ok: boolean }>(
      'DELETE',
      `/api/memory/${tab}/${encodeURIComponent(String(id))}?at_source=${atSource ? 'true' : 'false'}`,
    ),

  prompts: () => request<{ prompts: PromptTemplate[] }>('GET', '/api/prompts'),
  createPrompt: (fields: PromptFields) => post<PromptTemplate>('/api/prompts', fields),
  updatePrompt: (id: string, fields: PromptFields) =>
    request<PromptTemplate>('PUT', `/api/prompts/${encodeURIComponent(id)}`, fields),
  deletePrompt: (id: string) =>
    request<{ ok: boolean }>('DELETE', `/api/prompts/${encodeURIComponent(id)}`),

  skills: () => request<{ skills: SkillSummary[] }>('GET', '/api/skills'),
  skill: (id: string) => request<SkillView>('GET', `/api/skills/${enc(id)}`),
  createSkill: (fields: SkillFields) => post<SkillView>('/api/skills', fields),
  updateSkill: (id: string, fields: SkillFields) =>
    request<SkillView>('PUT', `/api/skills/${enc(id)}`, fields),
  setSkillEnabled: (id: string, enabled: boolean) =>
    request<SkillSummary>('PUT', `/api/skills/${enc(id)}/enabled`, { enabled }),
  deleteSkill: (id: string) => request<{ ok: boolean }>('DELETE', `/api/skills/${enc(id)}`),
  importSkills: (paths: string[], onConflict: SkillConflictChoice = 'ask') =>
    post<SkillImport>('/api/skills/import', { paths, on_conflict: onConflict }),
  /** Fichier sans chemin (navigateur, fichier glissé) : reçu à part, son chemin pour l'import */
  uploadSkill: (file: Blob, name: string) => {
    const form = new FormData();
    form.append('file', file, name);
    return post<{ path: string }>('/api/skills/upload', form);
  },
  exportSkill: (id: string, format: SkillExportFormat, path: string | null) =>
    post<{ path: string }>(`/api/skills/${enc(id)}/export`, { format, path }),
  exportSkills: (path: string | null) =>
    post<{ path: string }>('/api/skills/export', { format: 'zip', path }),
  /** Fichiers ou dossiers du PC ajoutés au skill (dialogue, glisser-déposer dans la fenêtre) */
  addSkillFiles: (id: string, paths: string[]) =>
    post<SkillView>(`/api/skills/${enc(id)}/files`, { paths }),
  /** Fichier sans chemin (navigateur) ajouté au skill sous ce nom */
  uploadSkillFile: (id: string, file: Blob, name: string) => {
    const form = new FormData();
    form.append('file', file, name);
    form.append('path', name);
    return post<SkillView>(`/api/skills/${enc(id)}/files/upload`, form);
  },
  /** Fichiers retirés du skill (chemins relatifs à son dossier) */
  removeSkillFiles: (id: string, paths: string[]) =>
    post<SkillView>(`/api/skills/${enc(id)}/files/remove`, { paths }),
  restoreSkill: (id: string) => post<SkillView>(`/api/skills/${enc(id)}/restore`, {}),
  /** Valide les fichiers du skill tels qu'ils ont été montrés (chemin → empreinte) ;
   * refusé s'ils ont changé depuis */
  approveSkillScripts: (id: string, files: Record<string, string>) =>
    post<SkillView>(`/api/skills/${enc(id)}/scripts/approve`, { files }),

  mcp: () => request<McpListing>('GET', '/api/mcp'),
  setMcpEnabled: (name: string, enabled: boolean) =>
    request<McpListing>('PUT', `/api/mcp/servers/${enc(name)}/enabled`, { enabled }),
  restartMcp: (name: string) => post<McpListing>(`/api/mcp/servers/${enc(name)}/restart`),
  addMcp: (server: McpServerFields) => post<McpListing>('/api/mcp/servers', server),
  editMcp: (name: string, server: McpServerFields) =>
    request<McpListing>('PUT', `/api/mcp/servers/${enc(name)}`, server),
  deleteMcp: (name: string) => request<McpListing>('DELETE', `/api/mcp/servers/${enc(name)}`),
  loginMcp: (name: string) => post<McpListing>(`/api/mcp/servers/${enc(name)}/login`),
  logoutMcp: (name: string) => post<McpListing>(`/api/mcp/servers/${enc(name)}/logout`),
  allowMcpTool: (name: string, tool: string, allowed: boolean) =>
    request<McpListing>('PUT', `/api/mcp/servers/${enc(name)}/tools/${enc(tool)}/allowed`, {
      allowed,
    }),
  /** Outil proposé à l'IA, ou retiré (jamais offert au modèle) */
  offerMcpTool: (name: string, tool: string, offered: boolean) =>
    request<McpListing>('PUT', `/api/mcp/servers/${enc(name)}/tools/${enc(tool)}/offered`, {
      offered,
    }),
  mcpResources: () => request<McpResourcesListing>('GET', '/api/mcp/resources'),
  attachMcpResource: (body: {
    server: string;
    uri: string;
    name?: string | null;
    values?: Record<string, string> | null;
  }) => post<{ attachments: unknown[] }>('/api/mcp/resources/attach', body),

  startRelay: () => post<RelayStatus>('/api/relay/start', {}),
  stopRelay: () => post<RelayStatus>('/api/relay/stop'),
  /** QR code de la page de routage : lignes de « 0 » et « 1 », marge comprise */
  relayQr: () => request<{ url: string; rows: string[] }>('GET', '/api/relay/qr'),

  agents: () => request<AgentsList>('GET', '/api/agents'),
  createAgent: (name: string, role: string) =>
    post<{ agent: AgentInfo }>('/api/agents/custom', { name, role }),
  editAgent: (key: string, name: string, role: string) =>
    request<{ agent: AgentInfo }>('PUT', `/api/agents/custom/${enc(key)}`, { name, role }),
  deleteAgent: (key: string) =>
    request<{ ok: boolean }>('DELETE', `/api/agents/custom/${enc(key)}`),
  agentRuns: () => request<RunsResponse>('GET', '/api/agents/runs'),
  agentRun: (id: string) =>
    request<{ run: RunView; seq: number }>('GET', `/api/agents/runs/${enc(id)}`),
  startRun: (body: RunRequest) => post<{ run_id: string }>('/api/agents/runs', body),
  stopRun: (id: string) => post<{ stopped: boolean }>(`/api/agents/runs/${enc(id)}/stop`),
  deleteRun: (id: string) => request<{ ok: boolean }>('DELETE', `/api/agents/runs/${enc(id)}`),
  clearRuns: () => request<{ removed: number }>('DELETE', '/api/agents/runs'),
  agentAttachments: (paths: string[]) =>
    post<CheckedAttachments>('/api/agents/attachments', { paths }),
  uploadAgentAttachment: (file: Blob, name: string) => {
    const form = new FormData();
    form.append('file', file, name);
    return post<CheckedAttachments>('/api/agents/attachments/upload', form);
  },
  saveWorkflow: (path: string | null, workflow: WorkflowFile) =>
    post<{ path: string }>('/api/agents/workflow/save', { path, workflow }),
  readWorkflow: (path: string) =>
    post<{ workflow: unknown }>('/api/agents/workflow/read', { path }),
  exportWorkflow: (path: string | null, workflow: WorkflowFile, runId: string | null) =>
    post<{ path: string }>('/api/agents/workflow/export', { path, workflow, run_id: runId }),
  startDebate: (agentA: string, agentB: string, topic: string, rounds: number) =>
    post<{ run_id: string }>('/api/agents/debates', {
      agent_a: agentA,
      agent_b: agentB,
      topic,
      rounds,
    }),
  resources: () => request<ResourcesSnapshot>('GET', '/api/resources'),
  windowFocus: (focused: boolean) => post<{ ok: boolean }>('/api/window/focus', { focused }),
  schedule: () => request<ScheduleList>('GET', '/api/schedule'),
  createScheduledTask: (fields: TaskFields) =>
    post<{ task: ScheduledTask }>('/api/schedule/tasks', fields),
  updateScheduledTask: (id: string, fields: TaskFields) =>
    request<{ task: ScheduledTask }>('PUT', `/api/schedule/tasks/${enc(id)}`, fields),
  deleteScheduledTask: (id: string) =>
    request<{ ok: boolean }>('DELETE', `/api/schedule/tasks/${enc(id)}`),
  enableScheduledTask: (id: string, enabled: boolean) =>
    post<{ task: ScheduledTask }>(`/api/schedule/tasks/${enc(id)}/enabled`, { enabled }),
  runScheduledTask: (id: string) => post<{ ok: boolean }>(`/api/schedule/tasks/${enc(id)}/run`),
  setScheduleBackground: (enabled: boolean) =>
    post<{ registered: boolean; ok: boolean; message: string }>('/api/schedule/background', {
      enabled,
    }),

  code: () => request<CodeSnapshot>('GET', '/api/code'),
  codeState: () => request<{ state: CodeState; seq: number }>('GET', '/api/code/state'),
  sendCode: (text: string, files: { path: string; name: string }[] = []) =>
    post<{ message_id: string }>('/api/code/send', { text, files }),
  codeAttachments: (paths: string[]) =>
    post<CheckedAttachments>('/api/code/attachments', { paths }),
  uploadCodeAttachment: (file: Blob, name: string) => {
    const form = new FormData();
    form.append('file', file, name);
    return post<CheckedAttachments>('/api/code/attachments/upload', form);
  },
  stopCode: () => post<{ stopped: boolean }>('/api/code/stop'),
  clearCode: () => post<{ ok: boolean }>('/api/code/clear'),
  approveCode: (callId: string, decision: ApprovalDecision) =>
    post<{ ok: boolean }>('/api/code/approve', { call_id: callId, decision }),

  onboarding: () => request<OnboardingInfo>('GET', '/api/onboarding'),
  installModel: (name: string) =>
    post<{ job: ModelJob | null }>('/api/onboarding/install', { name }),
  skipOnboarding: () => post<{ ok: boolean }>('/api/onboarding/skip'),
  finishOnboarding: () => post<{ ok: boolean }>('/api/onboarding/finish'),
};
