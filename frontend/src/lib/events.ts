/*
 * Protocole d'événements entre le serveur desktop et la fenêtre.
 *
 * Miroir de interfaces/desktop/events.py : les deux fichiers évoluent ensemble.
 * Chaque événement porte type, conversation_id, message_id, seq (croissant sur
 * toute la vie du serveur) et payload.
 */

// ── État de la conversation (GET /api/conversation, ChatService.snapshot) ──

export type Source = 'desktop' | 'mobile';

export interface AttachmentRef {
  path: string;
  name: string;
  type: string;
}

/**
 * Chemin existant cité dans une réponse : au clic, un fichier s'ouvre dans le
 * volet d'aperçu, un dossier dans l'Explorateur
 */
export interface PathLink {
  /** Tel qu'il apparaît dans la réponse */
  text: string;
  path: string;
  /** Un dossier */
  dir?: boolean;
  /** Fichier de la conversation nommé sans son chemin (« rapport.docx ») : cliquable entier */
  name?: boolean;
}

/**
 * Document ou dossier de la Mémoire cité dans une réponse : au clic, l'onglet
 * Documents s'ouvre sur lui (core/memory_documents.py, memory_links)
 */
export interface MemoryLink {
  /** Tel qu'il apparaît dans la réponse */
  text: string;
  kind: 'document' | 'folder';
  /** Ce que l'onglet Documents cherche */
  name: string;
  /** Dossier d'un fichier : l'onglet l'ouvre en entier, ce fichier en évidence */
  folder?: string | null;
  /** Nom courant (« projet ») : cliquable seulement dans un lien ou du code */
  strict?: boolean;
}

/**
 * Dossier de la Mémoire au nom proche de celui de la question (« mon dossier
 * onedrive »), que la réponse ne cite pas : signalé sous elle (unmentioned_near_folders)
 */
export interface NearFolder {
  name: string;
  /** Nombre de ses fichiers */
  files: number;
}

export interface ToolCallView {
  name: string;
  label: string;
  /** Position dans le texte de la réponse au moment de l'appel */
  at?: number;
  ok?: boolean;
  summary?: string;
  sources?: number;
}

/** Skill qu'une réponse a créé ou modifié : sa carte sous la réponse (fenêtre seulement) */
export interface SkillCardView {
  id: string;
  name: string;
  description: string;
  action: 'created' | 'updated';
}

export interface MessageView {
  mid: string;
  role: 'user' | 'assistant';
  text: string;
  timestamp: string | null;
  type: string;
  attachments: AttachmentRef[];
  image_path: string | null;
  source?: Source;
  thinking?: string;
  thinking_ms?: number;
  tool_calls?: ToolCallView[];
  documents?: string[];
  file_path?: string;
  interrupted?: boolean;
  error?: boolean;
  duration_ms?: number;
  tokens_per_s?: number;
  /** Note de 1 à 5 étoiles (RLHF), figée une fois donnée */
  rating?: number;
  /** Chemins existants cités (réponses seulement), calculés par le serveur */
  paths?: PathLink[];
  /** Documents et dossiers de la Mémoire cités (réponses seulement) */
  memory?: MemoryLink[];
  /** Dossiers de la Mémoire au nom proche de celui de la question, non cités */
  memory_near?: NearFolder[];
  /** Skills que la réponse a créés ou modifiés (outils du modèle) */
  skills?: SkillCardView[];
}

export type TurnKind = 'chat' | 'file' | 'image';

export interface ActiveTurnView {
  request_id: string;
  mid: string;
  kind: TurnKind;
  source: Source;
  reasoning: boolean;
  text: string;
  thinking: string;
  tools: ToolCallView[];
  documents: string[];
  skills?: SkillCardView[];
  status: string;
  filename: string | null;
  started_at: string;
}

export interface QueueItem {
  request_id: string;
  source: Source;
  text: string;
}

export type AttachmentStatus = 'loading' | 'ready' | 'error';

export interface AttachmentView {
  id: string;
  path: string;
  name: string;
  type: string;
  status: AttachmentStatus;
}

/** Suppression d'un fichier demandée par un outil (delete_local_file) */
export interface DeleteConfirmView {
  confirm_id: string;
  kind: 'delete_file';
  path: string;
  name: string;
}

/** Appel d'un outil de serveur MCP qui peut modifier quelque chose (ChatService._confirm_tool) */
export interface ToolConfirmView {
  confirm_id: string;
  kind: 'mcp_tool';
  server: string;
  tool: string;
  title: string | null;
  description: string | null;
  destructive: boolean;
  arguments: Record<string, unknown>;
  /** « mobile » : demandé depuis le téléphone, qui peut aussi répondre */
  source: string | null;
}

/** Suppression d'un skill demandée par le modèle (outil delete_skill) */
export interface SkillDeleteConfirmView {
  confirm_id: string;
  kind: 'delete_skill';
  /** Nom du skill */
  name: string;
  description: string | null;
  /** « mobile » : demandé depuis le téléphone, qui peut aussi répondre */
  source: string | null;
}

/** Lancement d'un script d'un skill demandé par le modèle (outil run_skill_script) */
export interface SkillScriptConfirmView {
  confirm_id: string;
  kind: 'run_skill_script';
  /** Nom du skill */
  name: string;
  /** Script, chemin relatif au skill */
  tool: string;
  description: string | null;
  /** args : arguments du script */
  arguments: Record<string, unknown>;
  /** « mobile » : demandé depuis le téléphone, qui peut aussi répondre */
  source: string | null;
  /** Fichiers du skill comparés à ceux que l'utilisateur a validés */
  review?: ScriptReview;
}

/** Fichier d'un skill dans la revue d'un script (skill_tools.script_review_view) */
export interface ScriptReviewFile {
  /** Chemin relatif au dossier du skill (« / ») */
  path: string;
  size: number;
  /** Empreinte SHA-256, en hexadécimal */
  sha256: string;
  /** Un script que My_AI sait lancer */
  script: boolean;
  /** Depuis la validation : inchangé, ajouté, modifié */
  state: 'same' | 'added' | 'modified';
  binary: boolean;
  /** Texte du script (celui qui va tourner, un script ajouté, tous s'il n'y a pas de
   * validation), et lignes qui suivent, non montrées */
  code?: string;
  more?: number;
  /** Script modifié : ses lignes changées, comme l'aperçu d'une modification */
  lines?: SkillChangeLine[];
  hidden?: number;
  lines_removed?: number;
  lines_added?: number;
  /** Trop long pour la revue : il s'ouvre dans le panneau Skills */
  unread?: boolean;
}

/** Fichiers d'un skill comparés à ce que l'utilisateur a validé : accord avant un de
 * ses scripts (avec le code) et panneau Skills (sans) */
export interface ScriptReview {
  skill: string;
  /** Script qui va tourner (accord) ; null dans le panneau */
  script: string | null;
  /** new : rien de validé ; approved : rien n'a changé depuis ; changed : des fichiers
   * ajoutés, modifiés ou retirés depuis */
  status: 'new' | 'approved' | 'changed';
  /** Date de la validation, null s'il n'y en a pas */
  approved: string | null;
  files: ScriptReviewFile[];
  /** Fichiers retirés depuis la validation */
  removed: string[];
}

/** Ligne de l'aperçu d'une modification de skill : inchangée, retirée, ajoutée, ou
 * lignes inchangées sautées (gap) */
export interface SkillChangeLine {
  op: 'same' | 'del' | 'add' | 'gap';
  text: string;
}

/** Ce que change une modification d'un skill par le modèle (skill_tools.change_preview) */
export interface SkillChangePreview {
  skill: string;
  name: { before: string; after: string } | null;
  description: { before: string; after: string } | null;
  /** Lignes changées des instructions, avec deux lignes de contexte autour */
  lines: SkillChangeLine[];
  /** Lignes de l'aperçu qui ne sont pas montrées (au-delà de 80) */
  hidden: number;
  /** Lignes des instructions retirées et ajoutées */
  removed: number;
  added: number;
  files_added: string[];
  /** Fichiers ajoutés qui remplacent un fichier du même chemin */
  files_replaced: string[];
  files_removed: string[];
}

/** Modification d'un skill demandée par le modèle (outil update_skill) */
export interface SkillUpdateConfirmView {
  confirm_id: string;
  kind: 'update_skill';
  /** Nom du skill */
  name: string;
  description: string | null;
  preview: SkillChangePreview;
  /** « mobile » : demandé depuis le téléphone, qui peut aussi répondre */
  source: string | null;
}

export type ConfirmView =
  | DeleteConfirmView
  | ToolConfirmView
  | SkillDeleteConfirmView
  | SkillScriptConfirmView
  | SkillUpdateConfirmView;

export interface ConversationSnapshot {
  conversation_id: string | null;
  name: string | null;
  seq: number;
  messages: MessageView[];
  branches: Record<string, { count: number; current: number }>;
  active: ActiveTurnView | null;
  queue: QueueItem[];
  attachments: AttachmentView[];
  confirm: ConfirmView | null;
  busy: boolean;
}

export interface SessionSummary {
  id: string;
  name: string;
  last_modified: string | null;
  message_count: number;
  /** Dossier de conversations (null : hors dossier) */
  folder_id: string | null;
  current: boolean;
}

/** Dossier de conversations de la barre latérale ; les dossiers projet sont des FolderView */
export interface SessionFolder {
  id: string;
  name: string;
}

// ── Application ────────────────────────────────────────────────────────────

export type EngineState = 'starting' | 'onboarding' | 'ready' | 'error';

export interface EngineStatus {
  state: EngineState;
  step: string;
  label: string;
  detail: string;
  error: string | null;
  ollama: boolean;
  placement: string | null;
}

export type NotificationLevel = 'info' | 'success' | 'warning' | 'error';

export interface NotificationPayload {
  level: NotificationLevel;
  message: string;
}

/** Tunnel vu de ce PC : pas encore vérifié, joignable (dans le QR code) ou muet */
export type TunnelState = 'checking' | 'ok' | 'dead';

export interface RelayStatus {
  running: boolean;
  port: number | null;
  clients: number;
  tunnels: Record<string, string>;
  tunnel_states?: Record<string, TunnelState>;
  /** Page de routage (QR code) : tunnels joignables seulement ; null tant qu'aucun ne répond */
  url: string | null;
  local_url: string | null;
  /** Code d'accès (sous le QR code) : demandé au téléphone et à VS Code, en plus du lien */
  access_code?: string | null;
  /** Codes d'accès erronés saisis depuis le démarrage du Relay */
  access_failures?: number;
  /** Trop de codes erronés : plus aucun n'est accepté jusqu'au redémarrage */
  access_locked?: boolean;
}

export type VoiceInputState = 'idle' | 'recording' | 'transcribing' | 'error';

export type VoiceOutputState = 'speaking' | 'idle' | 'error';

export interface SchedulerResult {
  task_id: string | null;
  name: string;
  status: string;
  status_text: string;
  summary: string;
  output_file: string | null;
  finished_at: string | null;
  os_toast_shown: boolean;
}

// ── Page Code (interfaces/desktop/code.py, relay/code_hub.py) ─────────────
// Conversation de l'extension VS Code, partagée avec la vue Code du téléphone.

/** D'où vient un message : VS Code, cette fenêtre ou le téléphone */
export type CodeOrigin = 'vscode' | 'desktop' | 'mobile';

export interface CodeState {
  /** Une extension VS Code est connectée au Relay */
  vscode: boolean;
  /** Ses dossiers ouverts (« My_AI », « api, web ») */
  workspace: string | null;
  /** Réponse en cours, d'où que vienne son message */
  busy: boolean;
  message_id: string | null;
  origin: CodeOrigin | null;
}

export type CodeToolStatus =
  'requested' | 'awaiting-approval' | 'running' | 'completed' | 'failed' | 'denied' | 'stopped';

/** Réponses possibles à une demande d'approbation (toolDispatcher.ts de l'extension) */
export type ApprovalDecision = 'allow-once' | 'allow-target' | 'allow-tool' | 'deny';

export interface CodeToolCall {
  call_id: string;
  name: string;
  /** Arguments, les longs textes coupés */
  input: Record<string, unknown>;
  status: CodeToolStatus;
  /** Sortie, coupée à 4000 caractères */
  output?: string;
  /** Approbation demandée : réponses possibles d'ici ; vide = répondue dans VS Code */
  options?: ApprovalDecision[];
  /** Exécuté sur le PC (mémoire de My_AI : search_memory, « retiens que… » ; skills) */
  host?: boolean;
  /** Skill créé ou modifié par cet appel : sa carte sous la réponse */
  skill?: SkillCardView;
  /** Modification d'un skill (update_skill) : ce qu'elle change, montré avec l'accord */
  preview?: SkillChangePreview;
  /** Script d'un skill (run_skill_script) : ses fichiers comparés à ceux que
   * l'utilisateur a validés, montrés avec l'accord */
  review?: ScriptReview;
}

export type CodePart =
  { kind: 'text'; segment: number; text: string } | ({ kind: 'tool' } & CodeToolCall);

export type CodeReplyStatus = 'streaming' | 'done' | 'stopped' | 'error';

export interface CodeUserMessage {
  message_id: string;
  role: 'user';
  text: string;
  origin: CodeOrigin;
  timestamp: string | null;
  attachments: string[];
  /**
   * Leurs chemins sur le PC (aperçu ici, et sur le téléphone et dans VS Code par
   * le Relay) et leur type (file_type_for : icône, vignette d'une image)
   */
  files?: { name: string; path: string; type?: string }[];
}

export interface CodeAssistantMessage {
  message_id: string;
  role: 'assistant';
  origin: CodeOrigin;
  timestamp: string | null;
  /** Texte et appels d'outils, dans l'ordre */
  parts: CodePart[];
  /** Texte final, ou raison de l'échec (status error) */
  text: string;
  status: CodeReplyStatus;
  duration_ms?: number;
  /** Fichiers qu'elle cite ou nomme, une fois terminée (relay/code_links.py) */
  paths?: PathLink[];
}

export type CodeMessage = CodeUserMessage | CodeAssistantMessage;

/** GET /api/code */
export interface CodeSnapshot {
  state: CodeState;
  messages: CodeMessage[];
  seq: number;
}

/** Mesure du moniteur de ressources (ResourceMonitor de Tk) ; CPU et RAM d'Ollama seul */
export interface ResourceMetrics {
  cpu_percent: number;
  ram_used_mb: number;
  ram_total_mb: number;
  ram_percent: number;
  gpu_available: boolean;
  gpu_percent: number;
  gpu_mem_used_mb: number;
  gpu_mem_total_mb: number;
  /** Durée du dernier agent */
  inference_ms: number;
  /** Tokens/s du dernier agent */
  tokens_per_sec: number;
}

/** Document ajouté à la Mémoire (bouton Ajouter, dépôt) : en attente, lu, décrit (image) */
export interface MemoryJob {
  id: string;
  name: string;
  state: 'queued' | 'reading' | 'describing';
  /** Dossier déposé (un seul élément pour tous ses fichiers) : son nom */
  folder?: string | null;
  /** Ses fichiers restants */
  files?: number | null;
  /** Chemin, dans le dossier, du fichier qui se lit */
  current?: string | null;
}

// ── Charges utiles des événements ─────────────────────────────────────────

// ── Menu MCP (core/mcp_client.py, interfaces/desktop/api_mcp.py) ──────────

export type McpState = 'disabled' | 'connecting' | 'connected' | 'error';

export type McpErrorKind =
  | 'sdk_missing'
  | 'command_not_found'
  | 'missing_env'
  | 'connect_timeout'
  | 'connection_failed'
  | 'stopped'
  | 'auth_required'
  | 'auth_failed'
  | 'unreachable';

export type McpTransport = 'stdio' | 'http' | 'sse';

export type McpConfirmPolicy = 'auto' | 'always' | 'never';

export interface McpTool {
  name: string;
  /** Titre lisible donné par le serveur */
  title: string | null;
  description: string;
  read_only: boolean | null;
  destructive: boolean | null;
  /** L'appel attend l'accord de l'utilisateur */
  confirm: boolean;
  /** « Toujours autorisé » */
  allowed: boolean;
  /** Proposé à l'IA (menu MCP) ; poids de sa définition (tokens estimés) ;
   *  plus gros que la place des outils externes : jamais offert au modèle */
  offered: boolean;
  weight: number;
  too_big: boolean;
}

/** Prompt d'un serveur : commande « /serveur:prompt » du chat */
export interface McpPrompt {
  name: string;
  command: string;
  title: string | null;
  description: string;
  arguments: { name: string; description: string; required: boolean }[];
}

export interface McpResource {
  uri: string;
  name: string;
  title: string | null;
  description: string;
  mime_type: string | null;
}

export interface McpResourceTemplate {
  uri_template: string;
  name: string;
  title: string | null;
  description: string;
  mime_type: string | null;
  variables: string[];
}

export interface McpServer {
  name: string;
  enabled: boolean;
  state: McpState;
  error_kind: McpErrorKind | null;
  /** Détail de l'erreur : commande, variable absente, message du serveur */
  error: string | null;
  /** Dernières lignes de la sortie d'erreur du serveur */
  error_log: string;
  /** config : exemple de config.yaml ; user : ajouté depuis le menu */
  source: 'config' | 'user';
  transport: McpTransport;
  command: string;
  args: string[];
  /** Noms des variables d'environnement (leurs valeurs ne quittent pas le PC) */
  env: string[];
  cwd: string | null;
  /** Serveur distant : adresse, noms de ses en-têtes (jeton…), connexion OAuth */
  url: string | null;
  headers: string[];
  auth: 'oauth' | null;
  /** Compte OAuth connecté (jetons gardés sur le PC) */
  signed_in: boolean;
  /** Page de connexion OAuth ouverte, en attente de l'utilisateur */
  auth_url: string | null;
  /** Accès refusé par un serveur qui propose la connexion par compte (OAuth) */
  oauth_offered: boolean;
  timeout: number;
  confirm: McpConfirmPolicy;
  allowed_tools: string[];
  /** Outils retirés (non proposés à l'IA) */
  disabled_tools: string[];
  /** Poids des outils proposés (tokens estimés) ; « always » : offerts à chaque
   *  message, « on_demand » : seulement ceux qui servent le message
   *  (core/mcp_routing.py) ; budget : place de tous les outils externes */
  weight: number;
  mode: 'always' | 'on_demand';
  budget: number;
  tools: McpTool[];
  prompts: McpPrompt[];
  resources: McpResource[];
  templates: McpResourceTemplate[];
}

export interface EventPayloads {
  'engine.status': EngineStatus;
  notification: NotificationPayload;
  'relay.status': RelayStatus;
  /** État des serveurs MCP changé (connexion, erreur, arrêt) */
  'mcp.status': { servers: McpServer[] };
  /** Langue de l'interface changée (Réglages, assistant) : la fenêtre la suit */
  'i18n.language': { language: string };
  'scheduler.result': SchedulerResult;
  /** La liste des tâches planifiées a changé : la page la relit */
  'scheduler.changed': Record<string, never>;
  /** Mesure du moniteur ; inferences : fins d'agents relevées (un point de tokens/s chacune) */
  'resources.sample': { metrics: ResourceMetrics; inferences: number };
  'sessions.changed': Record<string, never>;
  'files.dropped': { paths: string[] };
  'folders.progress': { path: string; name: string; verb: string; done: number; total: number };
  'folders.changed': { path: string | null; ok: boolean };
  /** Documents ajoutés à la Mémoire, pas encore rangés */
  'memory.jobs': { jobs: MemoryJob[] };
  /** Contenu d'un onglet de la Mémoire changé : le panneau ouvert le relit */
  'memory.changed': { tab: 'facts' | 'document' | 'conversation' };
  /** Skills changés (panneau, chat, conversation Code, import) : le panneau ouvert les relit */
  'skills.changed': {
    action: 'created' | 'updated' | 'deleted' | 'enabled' | 'imported';
    skill: Record<string, unknown> | null;
  };
  'models.progress': { fraction: number; status: string };
  'models.log': { line: string };
  'models.done': {
    action: 'pull' | 'apply' | 'install';
    name: string;
    ok: boolean;
    message: string;
  };
  'voice.input': { state: VoiceInputState; message: string };
  'voice.transcript': { text: string };
  'voice.output': { state: VoiceOutputState; key: string | null; message: string };
  'conversation.loaded': {
    reason: 'new' | 'cleared' | 'loaded' | 'restored' | 'edited' | 'navigated';
    snapshot: ConversationSnapshot;
  };
  /** Conversation ouverte renommée (crayon de la barre latérale) */
  'conversation.renamed': { name: string };
  'queue.updated': { items: QueueItem[] };
  'message.user': {
    mid: string;
    request_id: string;
    text: string;
    source: Source;
    timestamp: string;
    attachments: AttachmentRef[];
    image_path: string | null;
  };
  'message.rated': { mid: string; rating: number };
  'assistant.start': {
    mid: string;
    request_id: string;
    kind: TurnKind;
    reasoning: boolean;
    filename: string | null;
  };
  'assistant.token': { text: string };
  'assistant.sync': { text: string };
  'assistant.thinking': { text: string };
  'assistant.thinking_done': { duration_ms: number };
  'assistant.done': {
    mid: string;
    text: string;
    duration_ms: number;
    tokens_per_s: number | null;
    paths?: PathLink[];
    memory?: MemoryLink[];
    memory_near?: NearFolder[];
  };
  'assistant.interrupted': {
    mid: string | null;
    text: string;
    paths?: PathLink[];
    memory?: MemoryLink[];
    memory_near?: NearFolder[];
  };
  'assistant.error': { mid: string | null; message: string };
  'tool.call': { name: string; label: string; args: Record<string, unknown>; at: number };
  'tool.result': { name: string; ok: boolean; summary: string; sources: number };
  'confirm.request': ConfirmView;
  'confirm.closed': { confirm_id: string; accepted: boolean };
  'document.created': { path: string; name: string };
  /** Skills que la réponse en cours a créés ou modifiés (toutes ses cartes) */
  'skill.saved': { skills: SkillCardView[] };
  'file.created': { path: string; name: string };
  'image.progress': { message: string; fraction: number | null };
  'image.created': { path: string; name: string };
  'attachment.added': AttachmentView;
  'attachment.ready': { id: string };
  'attachment.failed': { id: string; message: string };
  'attachment.removed': { id: string };
  'code.state': CodeState;
  'code.user': Omit<CodeUserMessage, 'timestamp'> & { timestamp: string };
  'code.chunk': { message_id: string; segment: number; text: string };
  'code.tool': { message_id: string } & CodeToolCall;
  'code.done': {
    message_id: string;
    text: string;
    status: Exclude<CodeReplyStatus, 'streaming'>;
    timestamp: string;
    duration_ms: number;
    paths?: PathLink[];
  };
  'code.cleared': Record<string, never>;
}

export type EventType = keyof EventPayloads;

export interface ServerEvent<T extends EventType = EventType> {
  type: T;
  conversation_id: string | null;
  message_id: string | null;
  seq: number;
  payload: EventPayloads[T];
}

// ── Page Agents (interfaces/desktop/agents.py) ────────────────────────────

/** Agent de la grille (AgentRelayService.list_agents) */
export interface AgentInfo {
  key: string;
  /** Émoji de Tk (🐍, 🔍…) ; 🧩 pour un agent personnalisé */
  icon: string;
  name: string;
  /** Description courte (rédigée par le modèle pour un agent personnalisé) */
  desc: string;
  color: string;
  custom?: boolean;
  /** Rôle saisi à la création d'un agent personnalisé */
  full_desc?: string;
}

export interface AgentsList {
  builtin: AgentInfo[];
  custom: AgentInfo[];
  default_model: string;
}

/** Statut d'un nœud du canvas (WorkflowCanvas.STATUS_META de Tk) */
export type NodeStatus = 'idle' | 'running' | 'done' | 'error';

export type RunStatus = 'running' | 'done' | 'error' | 'interrupted';

export type RunKind = 'agent' | 'workflow' | 'debate';

/** Origine d'un fil : la page, le téléphone (Relay) ou une tâche planifiée (D37) */
export type RunOrigin = 'desktop' | 'mobile' | 'scheduled';

/** Section d'un nœud, ou « deb_N » pour un tour de débat */
export type SectionId = number | string;

/** Nœud du workflow d'un fil ; identifiant entier (canvas), ou texte (téléphone, tâche planifiée) */
export interface RunNode {
  id: SectionId;
  agent_type: string;
  name: string;
  color: string;
  icon?: string;
  x?: number;
  y?: number;
}

export interface RunSection {
  id: SectionId;
  title: string;
  color: string;
  agent_type: string | null;
  text: string;
  status: 'running' | 'done' | 'error';
  started_at: string | null;
  finished_at: string | null;
  /** Durée de l'agent (ms) et ses tokens/s (relevé de fin de flux d'Ollama) */
  inference_ms?: number | null;
  tokens_per_sec?: number | null;
  /** Fichiers que son résultat cite ou nomme : leur aperçu, dans la fenêtre au premier plan */
  paths?: PathLink[];
}

/** Débat : proposant, opposant, nombre de tours */
export interface RunDebate {
  agent_a: string;
  agent_b: string;
  rounds: number;
}

/** Tâche planifiée d'un fil, et son rapport une fois écrit */
export interface RunSchedule {
  task_id: string | null;
  name: string | null;
  output_file: string | null;
}

export interface RunPlan {
  mode: string;
  /** Étapes du plan : identifiants des nœuds, une étape à plusieurs = en parallèle */
  steps: SectionId[][];
  isolated: SectionId[];
}

export interface RunAttachment {
  path: string;
  name: string;
  type: string;
}

/** Fil d'exécution complet (GET /api/agents/runs/{id}) */
export interface RunView {
  id: string;
  kind: RunKind;
  origin: RunOrigin;
  title: string;
  task: string;
  attachments: RunAttachment[];
  /** Code joint à la tâche, gardé pour le diff des sorties qui le modifient */
  sources: { name: string; text: string }[];
  nodes: RunNode[];
  connections: { from: SectionId; to: SectionId }[];
  plan: RunPlan;
  debate: RunDebate | null;
  schedule: RunSchedule | null;
  mode: string | null;
  status: RunStatus;
  status_text: string;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  sections: RunSection[];
  node_status: Record<string, NodeStatus>;
}

/** Ligne de la liste des fils */
export interface RunSummary {
  id: string;
  kind: RunKind;
  origin: RunOrigin;
  title: string;
  task: string;
  status: RunStatus;
  status_text: string;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  agent_type: string | null;
  color: string | null;
  agents: number;
  /** Tâche planifiée dont le fil est une exécution */
  schedule_task_id: string | null;
}

export interface AgentEventPayloads {
  'agents.run_created': { run: RunView };
  'agents.agent_exec_start': { exec_id: string; mode: string };
  'agents.agent_debate_topic': { exec_id: string; topic: string };
  'agents.agent_section_start': {
    exec_id: string;
    section_id: SectionId;
    title: string;
    color: string;
  };
  /** Suite du texte d'une section ; offset : longueur du texte avant elle */
  'agents.agent_section_delta': {
    exec_id: string;
    section_id: SectionId;
    text: string;
    offset: number;
  };
  /** Texte entier d'une section, quand il ne prolonge pas le précédent */
  'agents.agent_section_text': { exec_id: string; section_id: SectionId; text: string };
  'agents.agent_section_end': {
    exec_id: string;
    section_id: SectionId;
    success: boolean;
    inference_ms?: number | null;
    tokens_per_sec?: number | null;
    /** Fichiers que son résultat cite ou nomme (relay/agent_relay.section_links) */
    links?: PathLink[];
  };
  'agents.agent_node_status': { exec_id: string; node_id: SectionId; status: NodeStatus };
  'agents.agent_exec_end': {
    exec_id: string;
    success: boolean;
    interrupted: boolean;
    status_text: string;
  };
  'agents.agent_exec_error': { exec_id: string; message: string };
  'agents.runs_changed': Record<string, never>;
  'agents.list_changed': Record<string, never>;
}

export type AgentEventType = keyof AgentEventPayloads;

/** Événement de la page Agents (préfixe « agents. ») */
export interface AgentServerEvent<T extends AgentEventType = AgentEventType> {
  type: T;
  conversation_id: string | null;
  message_id: string | null;
  seq: number;
  payload: AgentEventPayloads[T];
}

export type AnyAgentEvent = { [T in AgentEventType]: AgentServerEvent<T> }[AgentEventType];

export type AnyServerEvent = { [T in EventType]: ServerEvent<T> }[EventType] | AnyAgentEvent;

/** Messages de contrôle, hors protocole d'événements */
export interface HelloMessage {
  type: 'hello';
  resumed: boolean;
}

export interface ReplyMessage {
  type: 'reply';
  ref: string | null;
  ok: boolean;
  data?: Record<string, unknown>;
  error?: string;
}

// ── Messages de la fenêtre vers le serveur ────────────────────────────────

export type ClientMessage =
  | {
      type: 'chat.send';
      text: string;
      attachment_ids?: string[] | null;
      edit_mid?: string | null;
      regenerate?: boolean;
    }
  | { type: 'chat.stop' }
  | { type: 'chat.cancel'; request_id: string }
  | { type: 'confirm.response'; confirm_id: string; accepted: boolean; remember?: boolean }
  | { type: 'ping' };

/** Événements qui modifient l'état du chat (CHAT_EVENT_TYPES de events.py) */
const CHAT_PREFIXES = new Set([
  'conversation',
  'queue',
  'message',
  'assistant',
  'tool',
  'confirm',
  'document',
  'skill',
  'file',
  'image',
  'attachment',
]);

export function isChatEvent(type: string): boolean {
  return CHAT_PREFIXES.has(type.split('.')[0] ?? '');
}

export function isAgentEvent(event: AnyServerEvent): event is AnyAgentEvent {
  return event.type.startsWith('agents.');
}

export type CodeEventType = Extract<EventType, `code.${string}`>;

export type AnyCodeEvent = { [T in CodeEventType]: ServerEvent<T> }[CodeEventType];

/** Événement de la page Code (préfixe « code. ») */
export function isCodeEvent(event: AnyServerEvent): event is AnyCodeEvent {
  return event.type.startsWith('code.');
}
