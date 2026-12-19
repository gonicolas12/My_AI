/*
 * Barre latérale, consacrée à la navigation : nouvelle conversation, page
 * Code (conversation de l'extension VS Code), Relay (accès du téléphone et de
 * VS Code), recherche, conversations et leurs dossiers, dossiers projet,
 * historique ; un clic droit y crée un dossier de conversations. Code et Relay
 * ont chacun leur pastille d'état. En bas, des boutons discrets, de
 * gauche à droite : Réglages, lecture automatique, Connecteurs MCP, Mémoire,
 * Prompts et Skills. L'export de la conversation est en haut à droite de
 * celle-ci (Header.tsx). Fermée au lancement la première fois, puis retenue
 * (Ctrl+B).
 */

import {
  BookText,
  Brain,
  CodeXml,
  FolderPlus,
  PanelLeftClose,
  Plug,
  Puzzle,
  Radio,
  Settings,
  SquarePen,
  Volume2,
  VolumeX,
  type LucideIcon,
} from 'lucide-react';
import { type MouseEvent, useEffect } from 'react';

import { IconButton } from '../../components/ui/Button';
import { ContextMenu, MenuItem } from '../../components/ui/Menu';
import { useContextMenu } from '../../components/ui/useContextMenu';
import { newConversation, toggleSidebar } from '../../lib/actions';
import { cn } from '../../lib/cn';
import { type MessageKey, useT } from '../../i18n';
import { setTab, useApp } from '../../stores/app';
import { useChat } from '../../stores/chat';
import { isGenerating } from '../../stores/chatReducer';
import { useCode } from '../../stores/code';
import { openPanel, type PanelId, usePanels } from '../../stores/panels';
import { useRelayStart } from '../../stores/relay';
import { refreshFolders, startNewFolder, useSidebar } from '../../stores/sidebar';
import { setAutoread, useVoice } from '../../stores/voice';
import { Conversations } from './sidebar/Conversations';
import { RELAY_DOT, relayIndicator } from './sidebar/relayIndicator';
import { SearchBox, SearchResults } from './sidebar/SearchPanel';
import { FoldersSection, HistorySection } from './sidebar/Sections';

/**
 * Panneaux ouverts depuis le bas de la barre latérale (aussi par la palette
 * Ctrl+K), dans l'ordre des boutons ; la lecture automatique suit les Réglages
 */
const PANEL_BUTTONS: { id: PanelId; icon: LucideIcon; label: MessageKey; shortcut?: string }[] = [
  { id: 'settings', icon: Settings, label: 'sidebar.panel.settings', shortcut: 'Ctrl+,' },
  { id: 'mcp', icon: Plug, label: 'sidebar.panel.mcp' },
  { id: 'memory', icon: Brain, label: 'sidebar.panel.memory' },
  { id: 'prompts', icon: BookText, label: 'sidebar.panel.prompts' },
  { id: 'skills', icon: Puzzle, label: 'sidebar.panel.skills' },
];

function PanelButton({ id, icon: Icon, label, shortcut }: (typeof PANEL_BUTTONS)[number]) {
  const t = useT();
  const open = usePanels((state) => state.open === id);
  return (
    <IconButton
      label={t(label)}
      shortcut={shortcut}
      tooltipSide="top"
      active={open}
      onClick={() => openPanel(id)}
    >
      <Icon size={17} />
    </IconButton>
  );
}

/**
 * Page Code : la conversation de l'extension VS Code. Sa pastille dit si VS
 * Code est connecté au Relay, et s'anime pendant une réponse.
 */
function CodeButton() {
  const t = useT();
  const open = useApp((state) => state.tab === 'code');
  const vscode = useCode((state) => state.state.vscode);
  const busy = useCode((state) => state.state.busy);
  const status = busy
    ? t('code.status.busy')
    : vscode
      ? t('code.status.connected')
      : t('code.status.offline');
  return (
    <button
      type="button"
      onClick={() => setTab('code')}
      aria-current={open ? 'page' : undefined}
      className={cn(
        'flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-sm font-medium transition-colors duration-150',
        open ? 'bg-active text-fg' : 'text-fg hover:bg-hover',
      )}
    >
      <CodeXml size={16} className="text-accent" />
      {t('code.title')}{' '}
      <span className="ms-auto flex items-center" title={status}>
        <span className="sr-only">{status}</span>
        <span
          aria-hidden
          className={cn(
            'h-1.5 w-1.5 rounded-full',
            busy ? 'pulse-soft bg-accent' : vscode ? 'bg-success' : 'bg-line-2',
          )}
        />
      </span>
    </button>
  );
}

/**
 * Relay : accès du téléphone et de l'extension VS Code (Ctrl+R), sous le
 * bouton Code et dans le même style. Sa pastille dit s'il est arrêté, en
 * démarrage, actif, injoignable ou en erreur (relayIndicator.ts).
 */
function RelayButton() {
  const t = useT();
  const open = usePanels((state) => state.open === 'relay');
  const relay = useApp((state) => state.relay);
  const starting = useRelayStart((state) => state.starting);
  const failed = useRelayStart((state) => state.failed);
  const { tone, label } = relayIndicator(relay, { starting, failed }, t);
  return (
    <button
      type="button"
      onClick={() => openPanel('relay')}
      aria-haspopup="dialog"
      aria-expanded={open}
      aria-keyshortcuts="Control+R"
      className={cn(
        'flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-sm font-medium transition-colors duration-150',
        open ? 'bg-active text-fg' : 'text-fg hover:bg-hover',
      )}
    >
      <Radio size={16} className="text-accent" />
      {t('sidebar.panel.relay')}{' '}
      <span className="ms-auto flex items-center" title={label}>
        <span className="sr-only">{label}</span>
        <span
          aria-hidden
          data-tone={tone}
          className={cn('h-1.5 w-1.5 rounded-full', RELAY_DOT[tone])}
        />
      </span>
    </button>
  );
}

function AutoreadButton() {
  const t = useT();
  const autoread = useVoice((state) => state.autoread);
  return (
    <IconButton
      label={autoread ? t('sidebar.autoread.on') : t('sidebar.autoread.off')}
      tooltipSide="top"
      aria-pressed={autoread}
      active={autoread}
      onClick={() => void setAutoread(!autoread)}
      className={cn(autoread && 'text-accent hover:text-accent')}
    >
      {autoread ? <Volume2 size={17} /> : <VolumeX size={17} />}
    </IconButton>
  );
}

export function Sidebar() {
  const t = useT();
  const open = useApp((state) => state.sidebarOpen);
  const currentId = useChat((state) => state.conversationId);
  const busy = useChat(isGenerating);
  const searching = useSidebar((state) => state.searched !== null);
  const foldersOpen = useSidebar((state) => state.sections.folders);
  const menu = useContextMenu();

  // Les dossiers projet sont ceux de la session courante
  useEffect(() => {
    if (foldersOpen) void refreshFolders();
  }, [currentId, foldersOpen]);

  /** Clic droit dans la barre, hors d'une conversation ou d'un dossier, qui ont leur menu */
  const openMenu = (event: MouseEvent<HTMLElement>) => {
    if (!(event.target as Element).closest('input')) menu.open(event);
  };

  return (
    <aside
      aria-label={t('sidebar.label')}
      aria-hidden={!open}
      inert={!open}
      onContextMenu={openMenu}
      className={cn(
        'h-full shrink-0 overflow-hidden border-e bg-bg-2 transition-[width,border-color] duration-200 ease-out',
        open ? 'w-[var(--sidebar-width)] border-line' : 'w-0 border-e-0',
      )}
    >
      <div className="flex h-full w-[var(--sidebar-width)] flex-col">
        <div className="flex h-[var(--header-height)] shrink-0 items-center justify-between px-3">
          <span className="ps-1.5 text-lg font-bold text-accent">My_AI</span>
          <IconButton label={t('sidebar.hide')} shortcut="Ctrl+B" onClick={toggleSidebar}>
            <PanelLeftClose size={18} className="rtl:-scale-x-100" />
          </IconButton>
        </div>

        <div className="space-y-1.5 px-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => void newConversation()}
            className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-sm font-medium text-fg transition-colors duration-150 hover:bg-hover disabled:text-fg-3 disabled:hover:bg-transparent"
          >
            <SquarePen size={16} className="text-accent" />
            {t('sidebar.newConversation')}
            <kbd className="ms-auto font-sans text-2xs text-fg-3">Ctrl+N</kbd>
          </button>
          <CodeButton />
          <RelayButton />
          <SearchBox />
        </div>

        <div className="mt-3 flex min-h-0 flex-1 flex-col">
          {searching ? <SearchResults /> : <Conversations />}
          <div className="space-y-0.5 border-t border-line px-2 py-2">
            <FoldersSection />
            <HistorySection />
          </div>
        </div>

        <div className="flex shrink-0 items-center justify-between border-t border-line px-2 py-2">
          <PanelButton {...PANEL_BUTTONS[0]!} />
          <AutoreadButton />
          {PANEL_BUTTONS.slice(1).map((button) => (
            <PanelButton key={button.id} {...button} />
          ))}
        </div>
      </div>

      <ContextMenu {...menu.props} label={t('sidebar.label')}>
        <MenuItem
          icon={<FolderPlus size={15} />}
          onSelect={() => menu.afterClose(() => startNewFolder())}
        >
          {t('sidebar.chatFolder.new')}
        </MenuItem>
      </ContextMenu>
    </aside>
  );
}
