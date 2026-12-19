/*
 * Conversations de la barre latérale : les dossiers d'abord (repliables, par
 * ordre alphabétique), puis les conversations hors dossier, la plus récente en
 * tête. Une conversation se range par son menu (clic droit › Déplacer vers) ou
 * en la glissant sur un dossier ; la déposer hors des dossiers l'en sort.
 */

import {
  ChevronRight,
  Folder,
  FolderMinus,
  FolderOpen,
  FolderPlus,
  FolderInput,
  MessagesSquare,
  Pencil,
  Trash2,
} from 'lucide-react';
import { type DragEvent, type Ref, useEffect, useMemo, useRef, useState } from 'react';

import { IconButton } from '../../../components/ui/Button';
import { ConfirmDialog } from '../../../components/ui/ConfirmDialog';
import { ContextMenu, MenuItem, MenuSeparator, MenuSub } from '../../../components/ui/Menu';
import { useContextMenu } from '../../../components/ui/useContextMenu';
import { intlLocale, useLocale, useT } from '../../../i18n';
import {
  createSessionFolder,
  moveSession,
  openSession,
  removeSession,
  removeSessionFolder,
  renameSession,
  renameSessionFolder,
  toggleSessionFolder,
} from '../../../lib/actions';
import { cn } from '../../../lib/cn';
import type { SessionFolder, SessionSummary } from '../../../lib/events';
import { formatDay } from '../../../lib/format';
import { useApp } from '../../../stores/app';
import { useChat } from '../../../stores/chat';
import { cancelNewFolder, startNewFolder, useSidebar } from '../../../stores/sidebar';

/** Nom d'une conversation ou d'un dossier : 120 caractères au plus, comme le serveur */
const NAME_MAX = 120;

/** Type d'une conversation glissée : la saisie et le canvas des agents l'ignorent */
const SESSION_MIME = 'application/x-myai-session';

/** Crayon et corbeille d'une ligne : visibles au survol, ou au clavier dans la ligne */
const ITEM_ACTION =
  'flex h-6 w-6 items-center justify-center rounded-sm text-fg-3 opacity-0 transition-opacity duration-150 group-hover/item:opacity-100 group-has-[:focus-visible]/item:opacity-100 hover:bg-hover';

/** Fin de ligne (date, nombre) : au moins la largeur du crayon, qui prend sa place au survol */
const ITEM_END =
  'min-w-6 shrink-0 text-end text-2xs text-fg-3 group-hover/item:opacity-0 group-has-[:focus-visible]/item:opacity-0';

const byName = (locale: string) => {
  const collator = new Intl.Collator(intlLocale(locale), { numeric: true, sensitivity: 'base' });
  return (a: SessionFolder, b: SessionFolder) => collator.compare(a.name, b.name);
};

/**
 * Nom coupé à sa fin s'il est trop long : dir="auto", car un nom latin dans
 * l'interface en arabe (ou l'inverse) serait coupé à son début ; la ligne garde
 * le côté de l'interface
 */
function Name({ children, className }: { children: string; className?: string }) {
  return (
    <span className={cn('flex min-w-0', className)}>
      <span dir="auto" className="truncate">
        {children}
      </span>
    </span>
  );
}

/**
 * Champ d'un nom, à la place de la ligne : Entrée ou un clic ailleurs
 * enregistre, Échap annule. Un nom vide ou inchangé n'est pas enregistré.
 */
function NameField({
  name = '',
  label,
  placeholder,
  onSave,
  onDone,
}: {
  name?: string;
  label: string;
  placeholder?: string;
  onSave: (name: string) => void;
  onDone: (byKeyboard: boolean) => void;
}) {
  const [value, setValue] = useState(name);
  const input = useRef<HTMLInputElement>(null);
  const finished = useRef(false);

  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);

  const finish = (save: boolean, byKeyboard: boolean) => {
    if (finished.current) return;
    finished.current = true;
    const next = value.replace(/\s+/g, ' ').trim();
    if (save && next && next !== name) onSave(next);
    onDone(byKeyboard);
  };

  return (
    <input
      ref={input}
      value={value}
      maxLength={NAME_MAX}
      aria-label={label}
      placeholder={placeholder}
      // Échap annule la saisie, il n'arrête pas la réponse en cours (App.tsx)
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
      className="h-8 w-full rounded-md border border-accent bg-bg px-2.5 text-sm text-fg outline-none placeholder:text-fg-3"
    />
  );
}

/** Renommage d'une ligne : fini au clavier, le focus revient au crayon */
function useRenaming() {
  const [editing, setEditing] = useState(false);
  const pencil = useRef<HTMLButtonElement>(null);
  const refocus = useRef(false);

  useEffect(() => {
    if (editing || !refocus.current) return;
    refocus.current = false;
    pencil.current?.focus();
  }, [editing]);

  const start = () => setEditing(true);
  const done = (byKeyboard: boolean) => {
    refocus.current = byKeyboard;
    setEditing(false);
  };
  return { editing, start, done, pencil };
}

function RowActions({
  pencil,
  renameLabel,
  deleteLabel,
  onRename,
  onDelete,
}: {
  pencil: Ref<HTMLButtonElement>;
  renameLabel: string;
  deleteLabel: string;
  onRename: () => void;
  onDelete: () => void;
}) {
  return (
    <div className="absolute end-1.5 top-1/2 flex -translate-y-1/2 items-center gap-0.5">
      <button
        ref={pencil}
        type="button"
        aria-label={renameLabel}
        onClick={onRename}
        className={cn(ITEM_ACTION, 'hover:text-fg')}
      >
        <Pencil size={13} />
      </button>
      <button
        type="button"
        aria-label={deleteLabel}
        onClick={onDelete}
        className={cn(ITEM_ACTION, 'hover:text-error')}
      >
        <Trash2 size={14} />
      </button>
    </div>
  );
}

/** « Déplacer vers » du menu d'une conversation : les autres dossiers, ou un nouveau */
function MoveItems({ session, onNewFolder }: { session: SessionSummary; onNewFolder: () => void }) {
  const t = useT();
  const locale = useLocale();
  const folders = useApp((state) => state.sessionFolders);
  const filed = folders.some((folder) => folder.id === session.folder_id);
  const others = folders.filter((folder) => folder.id !== session.folder_id).sort(byName(locale));
  return (
    <>
      <MenuSub icon={<FolderInput size={15} />} label={t('sidebar.chatFolder.moveTo')}>
        {others.map((folder) => (
          <MenuItem
            key={folder.id}
            icon={<Folder size={15} />}
            onSelect={() => void moveSession(session.id, folder.id)}
          >
            <Name className="max-w-56">{folder.name}</Name>
          </MenuItem>
        ))}
        {others.length ? <MenuSeparator /> : null}
        <MenuItem icon={<FolderPlus size={15} />} onSelect={onNewFolder}>
          {t('sidebar.chatFolder.new')}
        </MenuItem>
      </MenuSub>
      {filed ? (
        <MenuItem
          icon={<FolderMinus size={15} />}
          onSelect={() => void moveSession(session.id, null)}
        >
          {t('sidebar.chatFolder.remove')}
        </MenuItem>
      ) : null}
    </>
  );
}

function SessionItem({
  session,
  current,
  onDelete,
  onDrag,
}: {
  session: SessionSummary;
  current: boolean;
  onDelete: (session: SessionSummary) => void;
  onDrag: (session: SessionSummary | null) => void;
}) {
  const t = useT();
  const { editing, start, done, pencil } = useRenaming();
  const menu = useContextMenu();
  const row = useRef<HTMLButtonElement>(null);

  if (editing) {
    return (
      <li>
        <NameField
          name={session.name}
          label={t('sidebar.renameLabel')}
          onSave={(name) => void renameSession(session.id, name)}
          onDone={done}
        />
      </li>
    );
  }
  return (
    <li
      className="group/item relative"
      draggable
      onDragStart={(event) => {
        event.dataTransfer.setData(SESSION_MIME, session.id);
        event.dataTransfer.effectAllowed = 'move';
        onDrag(session);
      }}
      onDragEnd={() => onDrag(null)}
      onContextMenu={(event) => menu.open(event, row.current)}
    >
      <button
        ref={row}
        type="button"
        onClick={() => void openSession(session.id)}
        aria-current={current ? 'true' : undefined}
        className={cn(
          'flex w-full items-center gap-2 rounded-md py-1.5 ps-2.5 pe-8 text-start text-sm transition-colors duration-150',
          current ? 'bg-active text-fg' : 'text-fg-2 hover:bg-hover hover:text-fg',
        )}
      >
        <Name className="flex-1">{session.name}</Name>
        <span className={ITEM_END}>{formatDay(session.last_modified)}</span>
      </button>
      <RowActions
        pencil={pencil}
        renameLabel={t('sidebar.renameNamed', { name: session.name })}
        deleteLabel={t('sidebar.deleteNamed', { name: session.name })}
        onRename={start}
        onDelete={() => onDelete(session)}
      />
      <ContextMenu {...menu.props} label={session.name}>
        <MoveItems
          session={session}
          onNewFolder={() => menu.afterClose(() => startNewFolder(session.id))}
        />
        <MenuSeparator />
        <MenuItem icon={<Pencil size={14} />} onSelect={() => menu.afterClose(start)}>
          {t('common.rename')}
        </MenuItem>
        <MenuItem
          icon={<Trash2 size={14} />}
          onSelect={() => menu.afterClose(() => onDelete(session))}
        >
          {t('common.delete')}
        </MenuItem>
      </ContextMenu>
    </li>
  );
}

/** Ligne d'un dossier (sans ses conversations) */
function FolderRow({
  folder,
  count,
  open,
  current,
  onDelete,
}: {
  folder: SessionFolder;
  count: number;
  open: boolean;
  /** Replié sur la conversation affichée : c'est lui qui la signale */
  current: boolean;
  onDelete: (folder: SessionFolder) => void;
}) {
  const t = useT();
  const { editing, start, done, pencil } = useRenaming();
  const menu = useContextMenu();
  const row = useRef<HTMLButtonElement>(null);
  const Icon = open ? FolderOpen : Folder;

  if (editing) {
    return (
      <NameField
        name={folder.name}
        label={t('sidebar.chatFolder.nameLabel')}
        onSave={(name) => void renameSessionFolder(folder.id, name)}
        onDone={done}
      />
    );
  }
  return (
    <div className="group/item relative" onContextMenu={(event) => menu.open(event, row.current)}>
      <button
        ref={row}
        type="button"
        onClick={() => toggleSessionFolder(folder.id)}
        aria-expanded={open}
        className={cn(
          'flex w-full items-center gap-1.5 rounded-md py-1.5 ps-1.5 pe-8 text-start text-sm font-medium transition-colors duration-150',
          current ? 'bg-active text-fg' : 'text-fg-2 hover:bg-hover hover:text-fg',
        )}
      >
        <ChevronRight
          size={14}
          className={cn(
            'shrink-0 text-fg-3 transition-transform duration-150 rtl:-scale-x-100',
            open && 'rotate-90 rtl:-rotate-90',
          )}
        />
        <Icon size={15} className="shrink-0 text-accent" />
        <Name className="flex-1">{folder.name}</Name>
        <span className={cn(ITEM_END, 'tabular-nums')}>{count || ''}</span>
      </button>
      <RowActions
        pencil={pencil}
        renameLabel={t('sidebar.chatFolder.renameNamed', { name: folder.name })}
        deleteLabel={t('sidebar.chatFolder.deleteNamed', { name: folder.name })}
        onRename={start}
        onDelete={() => onDelete(folder)}
      />
      <ContextMenu {...menu.props} label={folder.name}>
        <MenuItem icon={<Pencil size={14} />} onSelect={() => menu.afterClose(start)}>
          {t('common.rename')}
        </MenuItem>
        <MenuItem
          icon={<Trash2 size={14} />}
          onSelect={() => menu.afterClose(() => onDelete(folder))}
        >
          {t('common.delete')}
        </MenuItem>
        <MenuSeparator />
        <MenuItem
          icon={<FolderPlus size={15} />}
          onSelect={() => menu.afterClose(() => startNewFolder())}
        >
          {t('sidebar.chatFolder.new')}
        </MenuItem>
      </ContextMenu>
    </div>
  );
}

/** Où la conversation glissée serait déposée : un dossier, la liste (null) ou nulle part */
type DropTarget = { folderId: string | null } | null;

export function Conversations() {
  const t = useT();
  const locale = useLocale();
  const sessions = useApp((state) => state.sessions);
  const folders = useApp((state) => state.sessionFolders);
  const closed = useApp((state) => state.closedFolders);
  // Sur la page Code, aucune conversation du chat n'est celle affichée
  const onCode = useApp((state) => state.tab === 'code');
  const conversationId = useChat((state) => state.conversationId);
  const currentId = onCode ? null : conversationId;
  const newFolder = useSidebar((state) => state.newFolder);
  const [sessionToDelete, setSessionToDelete] = useState<SessionSummary | null>(null);
  const [folderToDelete, setFolderToDelete] = useState<SessionFolder | null>(null);
  const [dragged, setDragged] = useState<SessionSummary | null>(null);
  const [target, setTarget] = useState<DropTarget>(null);
  const addButton = useRef<HTMLButtonElement>(null);

  const sorted = useMemo(() => [...folders].sort(byName(locale)), [folders, locale]);
  const { filed, unfiled } = useMemo(() => {
    const groups = new Map<string, SessionSummary[]>(folders.map((folder) => [folder.id, []]));
    const rest: SessionSummary[] = [];
    // Dossier inconnu (supprimé entre-temps) : la conversation reste visible, hors dossier
    for (const session of sessions) {
      (groups.get(session.folder_id ?? '') ?? rest).push(session);
    }
    return { filed: groups, unfiled: rest };
  }, [folders, sessions]);

  const onDrag = (session: SessionSummary | null) => {
    setDragged(session);
    setTarget(null);
  };
  const draggedFrom =
    dragged && folders.some((folder) => folder.id === dragged.folder_id)
      ? (dragged.folder_id ?? null)
      : null;
  const dropZone = (folderId: string | null) => ({
    onDragOver(event: DragEvent) {
      if (!dragged) return;
      // Un dossier répond pour lui-même : la liste qui le contient ne s'en mêle pas
      event.stopPropagation();
      if (draggedFrom === folderId) {
        setTarget(null);
        return;
      }
      event.preventDefault();
      event.dataTransfer.dropEffect = 'move';
      setTarget((now) => (now && now.folderId === folderId ? now : { folderId }));
    },
    onDragLeave(event: DragEvent<HTMLElement>) {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setTarget(null);
    },
    onDrop(event: DragEvent) {
      if (!dragged) return;
      event.preventDefault();
      event.stopPropagation();
      onDrag(null);
      if (draggedFrom !== folderId) void moveSession(dragged.id, folderId);
    },
  });

  const item = (session: SessionSummary) => (
    <SessionItem
      key={session.id}
      session={session}
      current={session.id === currentId}
      onDelete={setSessionToDelete}
      onDrag={onDrag}
    />
  );

  return (
    <>
      <div className="flex items-center gap-2 ps-4 pe-3.5 text-2xs font-semibold tracking-wide text-fg-3 uppercase">
        <MessagesSquare size={13} />
        {t('sidebar.conversations')}
        <IconButton
          ref={addButton}
          label={t('sidebar.chatFolder.new')}
          size="sm"
          onClick={() => startNewFolder()}
          className="ms-auto h-6 w-6"
        >
          <FolderPlus size={14} />
        </IconButton>
      </div>
      {/* L'espace sous le titre est dans la liste (pt-1.5) : l'anneau de focus
          de la première ligne y tient, la liste qui défile le couperait sinon */}
      <ul
        className={cn(
          'min-h-0 flex-1 space-y-0.5 overflow-y-auto px-2 pt-1.5 pb-2',
          target?.folderId === null && 'bg-accent-soft',
        )}
        {...dropZone(null)}
      >
        {newFolder ? (
          <li>
            <NameField
              key={newFolder.sessionId ?? ''}
              label={t('sidebar.chatFolder.nameLabel')}
              placeholder={t('sidebar.chatFolder.nameLabel')}
              onSave={(name) => void createSessionFolder(name, newFolder.sessionId)}
              onDone={(byKeyboard) => {
                cancelNewFolder();
                if (byKeyboard) addButton.current?.focus();
              }}
            />
          </li>
        ) : null}
        {sorted.map((folder) => {
          const inside = filed.get(folder.id) ?? [];
          const open = !closed.includes(folder.id);
          return (
            <li
              key={folder.id}
              className={cn('rounded-md', target?.folderId === folder.id && 'bg-accent-soft')}
              {...dropZone(folder.id)}
            >
              <FolderRow
                folder={folder}
                count={inside.length}
                open={open}
                current={!open && inside.some((session) => session.id === currentId)}
                onDelete={setFolderToDelete}
              />
              {open ? (
                <ul className="ms-3 mt-0.5 space-y-0.5 border-s border-line ps-1.5">
                  {inside.length ? (
                    inside.map(item)
                  ) : (
                    <li className="px-2.5 py-1 text-xs text-fg-3">
                      {t('sidebar.chatFolder.empty')}
                    </li>
                  )}
                </ul>
              ) : null}
            </li>
          );
        })}
        {unfiled.map(item)}
        {!sessions.length && !folders.length && !newFolder ? (
          <li className="px-2.5 py-1.5 text-sm text-fg-3">{t('sidebar.noConversation')}</li>
        ) : null}
      </ul>

      <ConfirmDialog
        open={sessionToDelete !== null}
        onOpenChange={(value) => {
          if (!value) setSessionToDelete(null);
        }}
        title={t('sidebar.deleteTitle')}
        message={t('sidebar.deleteDescription', { name: sessionToDelete?.name ?? '' })}
        confirmLabel={t('common.delete')}
        danger
        onConfirm={() => {
          if (sessionToDelete) void removeSession(sessionToDelete.id);
        }}
      />
      <ConfirmDialog
        open={folderToDelete !== null}
        onOpenChange={(value) => {
          if (!value) setFolderToDelete(null);
        }}
        title={t('sidebar.chatFolder.deleteTitle')}
        message={t('sidebar.chatFolder.deleteDescription', { name: folderToDelete?.name ?? '' })}
        confirmLabel={t('common.delete')}
        danger
        onConfirm={() => {
          if (folderToDelete) void removeSessionFolder(folderToDelete.id);
        }}
      />
    </>
  );
}
