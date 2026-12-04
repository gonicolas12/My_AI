/*
 * Barre latérale, consacrée à la navigation : nouvelle conversation, page
 * Code (conversation de l'extension VS Code), Relay (accès du téléphone et de
 * VS Code), recherche, conversations, dossiers projet, historique. Code et
 * Relay ont chacun leur pastille d'état. En bas, des boutons discrets, de
 * gauche à droite : Réglages, lecture automatique, Connecteurs MCP, Mémoire,
 * Prompts et Skills. L'export de la conversation est en haut à droite de
 * celle-ci (Header.tsx). Fermée au lancement la première fois, puis retenue
 * (Ctrl+B).
 */

import {
  BookText,
  Brain,
  CodeXml,
  MessagesSquare,
  PanelLeftClose,
  Pencil,
  Plug,
  Puzzle,
  Radio,
  Settings,
  SquarePen,
  Trash2,
  Volume2,
  VolumeX,
  type LucideIcon,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { Button, IconButton } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import {
  newConversation,
  openSession,
  removeSession,
  renameSession,
  toggleSidebar,
} from '../../lib/actions';
import { cn } from '../../lib/cn';
import type { SessionSummary } from '../../lib/events';
import { type MessageKey, useT } from '../../i18n';
import { formatDay } from '../../lib/format';
import { setTab, useApp } from '../../stores/app';
import { useChat } from '../../stores/chat';
import { isGenerating } from '../../stores/chatReducer';
import { useCode } from '../../stores/code';
import { openPanel, type PanelId, usePanels } from '../../stores/panels';
import { useRelayStart } from '../../stores/relay';
import { refreshFolders, useSidebar } from '../../stores/sidebar';
import { setAutoread, useVoice } from '../../stores/voice';
import { RELAY_DOT, relayIndicator } from './sidebar/relayIndicator';
import { SearchBox, SearchResults } from './sidebar/SearchPanel';
import { FoldersSection, HistorySection } from './sidebar/Sections';

/** Nom d'une conversation renommée : 120 caractères au plus, comme le serveur */
const SESSION_NAME_MAX = 120;

/** Crayon et corbeille d'une conversation : visibles au survol, ou au clavier dans la ligne */
const ITEM_ACTION =
  'flex h-6 w-6 items-center justify-center rounded-sm text-fg-3 opacity-0 transition-opacity duration-150 group-hover/item:opacity-100 group-has-[:focus-visible]/item:opacity-100 hover:bg-hover';

/**
 * Champ de renommage, à la place du nom : Entrée ou un clic ailleurs
 * enregistre, Échap annule. Un nom vide ou inchangé ne part pas au serveur.
 */
function RenameField({
  session,
  onDone,
}: {
  session: SessionSummary;
  onDone: (byKeyboard: boolean) => void;
}) {
  const t = useT();
  const [value, setValue] = useState(session.name);
  const input = useRef<HTMLInputElement>(null);
  const finished = useRef(false);

  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);

  const finish = (save: boolean, byKeyboard: boolean) => {
    if (finished.current) return;
    finished.current = true;
    const name = value.replace(/\s+/g, ' ').trim();
    if (save && name && name !== session.name) void renameSession(session.id, name);
    onDone(byKeyboard);
  };

  return (
    <input
      ref={input}
      value={value}
      maxLength={SESSION_NAME_MAX}
      aria-label={t('sidebar.renameLabel')}
      // Échap annule le renommage, il n'arrête pas la réponse en cours (App.tsx)
      data-own-escape="true"
      onChange={(event) => setValue(event.target.value)}
      onKeyDown={(event) => {
        if (event.key === 'Enter') {
          event.preventDefault();
          finish(true, true);
        } else if (event.key === 'Escape') {
          event.preventDefault();
          finish(false, true);
        }
      }}
      onBlur={() => {
        // Fenêtre quittée (Alt+Tab) : le champ attend son retour
        if (document.hasFocus()) finish(true, false);
      }}
      className="h-8 w-full rounded-md border border-accent bg-bg px-2.5 text-sm text-fg outline-none"
    />
  );
}

function SessionItem({
  session,
  current,
  onDelete,
}: {
  session: SessionSummary;
  current: boolean;
  onDelete: (session: SessionSummary) => void;
}) {
  const t = useT();
  const [editing, setEditing] = useState(false);
  const pencil = useRef<HTMLButtonElement>(null);
  const refocus = useRef(false);

  // Renommage fini au clavier : le focus revient au crayon
  useEffect(() => {
    if (editing || !refocus.current) return;
    refocus.current = false;
    pencil.current?.focus();
  }, [editing]);

  if (editing) {
    return (
      <li>
        <RenameField
          session={session}
          onDone={(byKeyboard) => {
            refocus.current = byKeyboard;
            setEditing(false);
          }}
        />
      </li>
    );
  }
  return (
    <li className="group/item relative">
      <button
        type="button"
        onClick={() => void openSession(session.id)}
        aria-current={current ? 'true' : undefined}
        className={cn(
          'flex w-full items-center gap-2 rounded-md py-1.5 ps-2.5 pe-8 text-start text-sm transition-colors duration-150',
          current ? 'bg-active text-fg' : 'text-fg-2 hover:bg-hover hover:text-fg',
        )}
      >
        <span className="min-w-0 flex-1 truncate">{session.name}</span>
        {/* Au moins la largeur du crayon : le nom ne passe jamais dessous */}
        <span className="min-w-6 shrink-0 text-end text-2xs text-fg-3 group-hover/item:opacity-0 group-has-[:focus-visible]/item:opacity-0">
          {formatDay(session.last_modified)}
        </span>
      </button>
      <div className="absolute end-1.5 top-1/2 flex -translate-y-1/2 items-center gap-0.5">
        <button
          ref={pencil}
          type="button"
          aria-label={t('sidebar.renameNamed', { name: session.name })}
          onClick={() => setEditing(true)}
          className={cn(ITEM_ACTION, 'hover:text-fg')}
        >
          <Pencil size={13} />
        </button>
        <button
          type="button"
          aria-label={t('sidebar.deleteNamed', { name: session.name })}
          onClick={() => onDelete(session)}
          className={cn(ITEM_ACTION, 'hover:text-error')}
        >
          <Trash2 size={14} />
        </button>
      </div>
    </li>
  );
}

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
  const sessions = useApp((state) => state.sessions);
  // Sur la page Code, aucune conversation du chat n'est celle affichée
  const onCode = useApp((state) => state.tab === 'code');
  const currentId = useChat((state) => state.conversationId);
  const busy = useChat(isGenerating);
  const searching = useSidebar((state) => state.searched !== null);
  const foldersOpen = useSidebar((state) => state.sections.folders);
  const [toDelete, setToDelete] = useState<SessionSummary | null>(null);

  // Les dossiers projet sont ceux de la session courante
  useEffect(() => {
    if (foldersOpen) void refreshFolders();
  }, [currentId, foldersOpen]);

  return (
    <aside
      aria-label={t('sidebar.label')}
      aria-hidden={!open}
      inert={!open}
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
          {searching ? (
            <SearchResults />
          ) : (
            <>
              <div className="flex items-center gap-2 px-4 text-2xs font-semibold tracking-wide text-fg-3 uppercase">
                <MessagesSquare size={13} />
                {t('sidebar.conversations')}
              </div>
              {/* L'espace sous le titre est dans la liste (pt-1.5) : l'anneau de focus
                  de la première ligne y tient, la liste qui défile le couperait sinon */}
              <ul className="min-h-0 flex-1 space-y-0.5 overflow-y-auto px-2 pt-1.5 pb-2">
                {sessions.length ? (
                  sessions.map((session) => (
                    <SessionItem
                      key={session.id}
                      session={session}
                      current={!onCode && session.id === currentId}
                      onDelete={setToDelete}
                    />
                  ))
                ) : (
                  <li className="px-2.5 py-1.5 text-sm text-fg-3">{t('sidebar.noConversation')}</li>
                )}
              </ul>
            </>
          )}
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

      <Dialog
        open={toDelete !== null}
        onOpenChange={(value) => {
          if (!value) setToDelete(null);
        }}
        title={t('sidebar.deleteTitle')}
        description={toDelete ? t('sidebar.deleteDescription', { name: toDelete.name }) : ''}
        footer={
          <>
            <Button variant="secondary" onClick={() => setToDelete(null)}>
              {t('common.cancel')}
            </Button>
            <Button
              variant="danger"
              onClick={() => {
                if (toDelete) void removeSession(toDelete.id);
                setToDelete(null);
              }}
            >
              {t('common.delete')}
            </Button>
          </>
        }
      />
    </aside>
  );
}
