/*
 * Menu MCP : les serveurs MCP dont le chat (fenêtre et téléphone) peut appeler
 * les outils. Chaque serveur montre son état (désactivé, connexion, connecté,
 * erreur et sa cause), s'active ou se désactive à chaud, se relance, se
 * modifie ; ceux ajoutés depuis le menu se suppriment. Un serveur distant
 * montre son adresse et, en OAuth, son compte (se connecter, se déconnecter).
 * Ses outils disent s'ils attendent l'accord de l'utilisateur, et ceux
 * « toujours autorisés » se retirent ici ; ses prompts sont des commandes
 * « /serveur:prompt », ses ressources se joignent par le menu « + » du chat.
 * Les exemples viennent de config.yaml ; les choix du menu vont dans
 * data/mcp_servers.json, ignoré par git (interfaces/desktop/api_mcp.py).
 */

import {
  ChevronDown,
  ChevronRight,
  ExternalLink,
  LoaderCircle,
  LogIn,
  LogOut,
  Pencil,
  Plug,
  Plus,
  RefreshCw,
  RotateCw,
  Trash2,
  TriangleAlert,
} from 'lucide-react';
import { type ReactNode, useEffect, useState } from 'react';

import { Button, IconButton } from '../../../components/ui/Button';
import { ConfirmDialog } from '../../../components/ui/ConfirmDialog';
import { Switch } from '../../../components/ui/Switch';
import { type MessageKey, useT } from '../../../i18n';
import { ApiError, api, type McpListing } from '../../../lib/api';
import { cn } from '../../../lib/cn';
import type { McpErrorKind, McpServer, McpState } from '../../../lib/events';
import { formatDecimal } from '../../../lib/format';
import { shell } from '../../../lib/shell';
import { notify } from '../../../stores/app';
import { applyMcpListing, loadMcp, useMcp } from '../../../stores/mcp';
import { closePanel } from '../../../stores/panels';
import { PanelDialog } from '../PanelDialog';
import { commandLine } from './serverJson';
import { ServerForm } from './ServerForm';

const errorText = (error: unknown) => (error instanceof ApiError ? error.message : String(error));

/** Pastille de chaque état, comme celles des boutons Code et Relay */
const DOT: Record<McpState, string> = {
  disabled: 'bg-line-2',
  connecting: 'pulse-soft bg-accent',
  connected: 'bg-success',
  error: 'bg-error',
};

const ERROR_LABEL: Record<McpErrorKind, MessageKey> = {
  sdk_missing: 'mcp.error.sdk_missing',
  command_not_found: 'mcp.error.command_not_found',
  missing_env: 'mcp.error.missing_env',
  connect_timeout: 'mcp.error.connect_timeout',
  connection_failed: 'mcp.error.connection_failed',
  stopped: 'mcp.error.stopped',
  auth_required: 'mcp.error.auth_required',
  auth_failed: 'mcp.error.auth_failed',
  unreachable: 'mcp.error.unreachable',
};

const CONFIRM_LABEL: Record<'always' | 'never', MessageKey> = {
  always: 'mcp.confirm.always',
  never: 'mcp.confirm.never',
};

/** Changement fait depuis le menu : la liste renvoyée remplace celle du store */
async function change(run: () => Promise<McpListing>, t: ReturnType<typeof useT>) {
  try {
    applyMcpListing(await run());
    return true;
  } catch (error) {
    notify('error', t('common.errorWith', { error: errorText(error) }));
    return false;
  }
}

function StateLine({ server }: { server: McpServer }) {
  const t = useT();
  if (server.state === 'error') {
    const label = server.error_kind ? t(ERROR_LABEL[server.error_kind]) : t('mcp.state.error');
    const detail = server.error_kind === 'connect_timeout' ? null : server.error;
    return (
      <div className="mt-1 space-y-1.5">
        <p className="flex items-start gap-1.5 text-sm text-error">
          <TriangleAlert size={14} className="mt-0.5 shrink-0" />
          <span className="min-w-0">
            {label}
            {detail ? (
              <>
                {' · '}
                <code className="font-mono text-xs break-all">{detail}</code>
              </>
            ) : null}
          </span>
        </p>
        {server.error_kind === 'missing_env' ? (
          <p className="text-xs text-fg-2">{t('mcp.error.missingEnvHint')}</p>
        ) : null}
        {server.error_kind === 'connect_timeout' ? (
          <p className="text-xs text-fg-2">{t('mcp.error.timeoutHint')}</p>
        ) : null}
        {server.error_kind === 'auth_required' &&
        server.auth !== 'oauth' &&
        // Sans jeton, un serveur qui propose la connexion par compte n'a que le bouton
        !(server.oauth_offered && !server.headers.length) ? (
          <p className="text-xs text-fg-2">{t('mcp.error.tokenHint')}</p>
        ) : null}
        {server.error_log ? (
          <div>
            <p className="text-xs text-fg-3">{t('mcp.errorLog')}</p>
            <pre
              dir="ltr"
              className="mt-0.5 max-h-28 overflow-auto rounded-sm bg-bg-3 px-2 py-1.5 font-mono text-2xs whitespace-pre-wrap text-fg-2"
            >
              {server.error_log}
            </pre>
          </div>
        ) : null}
      </div>
    );
  }
  const text =
    server.state === 'connected'
      ? t('mcp.state.connected', { count: server.tools.length })
      : server.state === 'connecting'
        ? t('mcp.state.connecting')
        : t('mcp.state.disabled');
  return <p className="mt-1 text-sm text-fg-2">{text}</p>;
}

/** Compte OAuth d'un serveur distant : connexion en attente, requise, ou faite */
function Account({
  server,
  busy,
  onAction,
}: {
  server: McpServer;
  busy: boolean;
  onAction: (run: () => Promise<McpListing>) => void;
}) {
  const t = useT();
  if (!server.enabled || (server.auth !== 'oauth' && !server.oauth_offered)) return null;
  if (server.state === 'connecting' && server.auth_url) {
    const url = server.auth_url;
    return (
      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-fg-2">
        <LoaderCircle size={14} className="spin text-accent" />
        {t('mcp.auth.waiting')}
        <Button size="sm" variant="ghost" onClick={() => void shell.openExternal(url)}>
          <ExternalLink size={14} /> {t('mcp.auth.openPage')}
        </Button>
      </div>
    );
  }
  if (
    server.state === 'error' &&
    (server.error_kind === 'auth_required' || server.error_kind === 'auth_failed')
  ) {
    return (
      <div className="mt-1.5">
        <Button
          size="sm"
          variant="primary"
          disabled={busy}
          onClick={() => onAction(() => api.loginMcp(server.name))}
        >
          <LogIn size={14} /> {t('mcp.auth.signIn')}
        </Button>
      </div>
    );
  }
  if (!server.signed_in) return null;
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-fg-3">
      {t('mcp.auth.signedIn')}
      <Button
        size="sm"
        variant="ghost"
        disabled={busy}
        onClick={() => onAction(() => api.logoutMcp(server.name))}
      >
        <LogOut size={14} /> {t('mcp.auth.signOut')}
      </Button>
    </div>
  );
}

/** Liste dépliable sous un serveur (outils, prompts, ressources) */
function Section({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-1.5">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="inline-flex items-center gap-1 rounded-sm text-xs text-accent hover:underline"
      >
        {open ? <ChevronDown size={13} /> : <ChevronRight size={13} className="rtl:-scale-x-100" />}
        {label}
      </button>
      {open ? <ul className="mt-2 space-y-1.5 border-s border-line ps-3">{children}</ul> : null}
    </div>
  );
}

function Lists({
  server,
  busy,
  onAction,
}: {
  server: McpServer;
  busy: boolean;
  onAction: (run: () => Promise<McpListing>) => void;
}) {
  const t = useT();
  const resources = server.resources.length + server.templates.length;
  return (
    <>
      {server.tools.length ? (
        <Section label={t('mcp.tools.show', { count: server.tools.length })}>
          {server.tools.map((tool) => (
            <li key={tool.name} data-tool={tool.name} className="flex items-start gap-3">
              <div
                className={cn('min-w-0 flex-1', !(tool.offered && !tool.too_big) && 'opacity-60')}
              >
                <p className="flex flex-wrap items-baseline gap-x-2 text-xs">
                  <code className="font-mono text-fg">{tool.name}</code>
                  {tool.title ? <span className="text-fg-2">{tool.title}</span> : null}
                  {tool.read_only ? (
                    <span className="text-2xs text-success">{t('mcp.tool.readOnly')}</span>
                  ) : null}
                  {tool.destructive ? (
                    <span className="text-2xs text-warning">{t('mcp.tool.destructive')}</span>
                  ) : null}
                  {tool.confirm ? (
                    <span className="text-2xs text-fg-3">{t('mcp.tool.asks')}</span>
                  ) : null}
                  {tool.allowed ? (
                    <span className="inline-flex items-baseline gap-1 text-2xs text-accent">
                      {t('mcp.tool.allowed')}
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          onAction(() => api.allowMcpTool(server.name, tool.name, false))
                        }
                        className="text-fg-3 underline hover:text-fg"
                      >
                        {t('mcp.tool.revoke')}
                      </button>
                    </span>
                  ) : null}
                  {tool.too_big ? (
                    <span className="text-2xs text-warning">{t('mcp.tool.tooBig')}</span>
                  ) : !tool.offered ? (
                    <span className="text-2xs text-fg-3">{t('mcp.tool.notOffered')}</span>
                  ) : null}
                </p>
                {tool.description ? (
                  <p className="line-clamp-2 text-xs text-fg-3">{tool.description}</p>
                ) : null}
              </div>
              {/* Proposé à l'IA : un outil retiré n'est jamais offert au modèle */}
              <Switch
                checked={tool.offered && !tool.too_big}
                disabled={busy || tool.too_big}
                label={t('mcp.tool.offer', { tool: tool.name })}
                onCheckedChange={(offered) =>
                  onAction(() => api.offerMcpTool(server.name, tool.name, offered))
                }
              />
            </li>
          ))}
        </Section>
      ) : null}
      {server.prompts.length ? (
        <Section label={t('mcp.prompts.show', { count: server.prompts.length })}>
          {server.prompts.map((prompt) => (
            <li key={prompt.name}>
              <p className="flex flex-wrap items-baseline gap-x-2 text-xs">
                <code className="font-mono text-fg">/{prompt.command}</code>
                {prompt.title ? <span className="text-fg-2">{prompt.title}</span> : null}
                {prompt.arguments.length ? (
                  <span className="font-mono text-2xs text-fg-3">
                    {prompt.arguments
                      .map((argument) => `${argument.name}${argument.required ? '' : '?'}`)
                      .join(' ')}
                  </span>
                ) : null}
              </p>
              {prompt.description ? (
                <p className="line-clamp-2 text-xs text-fg-3">{prompt.description}</p>
              ) : null}
            </li>
          ))}
        </Section>
      ) : null}
      {resources ? (
        <Section label={t('mcp.resources.show', { count: resources })}>
          {server.resources.map((resource) => (
            <li key={resource.uri} className="text-xs">
              <span className="text-fg">{resource.title || resource.name}</span>{' '}
              <code className="font-mono text-2xs break-all text-fg-3" dir="ltr">
                {resource.uri}
              </code>
            </li>
          ))}
          {server.templates.map((template) => (
            <li key={template.uri_template} className="text-xs">
              <span className="text-fg">{template.title || template.name}</span>{' '}
              <code className="font-mono text-2xs break-all text-fg-3" dir="ltr">
                {template.uri_template}
              </code>
            </li>
          ))}
          <li className="text-2xs text-fg-3">{t('mcp.resources.hint')}</li>
        </Section>
      ) : null}
    </>
  );
}

function ServerRow({
  server,
  onEdit,
  onDelete,
}: {
  server: McpServer;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const remote = server.transport !== 'stdio';
  const line = remote ? (server.url ?? '') : commandLine(server.command, server.args);

  const act = (run: () => Promise<McpListing>) => {
    setBusy(true);
    void change(run, t).finally(() => setBusy(false));
  };

  return (
    <li className="rounded-md border border-line bg-bg px-3.5 py-3" data-server={server.name}>
      <div className="flex items-start gap-3">
        <span
          aria-hidden
          data-state={server.state}
          className={cn('mt-[7px] h-2 w-2 shrink-0 rounded-full', DOT[server.state])}
        />
        <div className="min-w-0 flex-1">
          <p className="flex min-w-0 items-center gap-2 text-sm font-semibold">
            <span className="truncate">{server.name}</span>
            {remote ? (
              <span className="shrink-0 rounded-sm bg-bg-3 px-1.5 text-2xs font-medium text-fg-2">
                {server.transport === 'sse' ? 'SSE' : 'HTTP'}
              </span>
            ) : null}
            {server.source === 'config' ? (
              <span
                title={t('mcp.exampleHint')}
                className="shrink-0 rounded-sm border border-line px-1.5 text-2xs font-medium text-fg-3"
              >
                {t('mcp.example')}
              </span>
            ) : null}
          </p>
          <p className="mt-0.5 truncate font-mono text-xs text-fg-3" title={line} dir="ltr">
            {line}
          </p>
          <StateLine server={server} />
          {server.state === 'connected' && server.mode === 'on_demand' ? (
            // Trop d'outils pour les offrir tous à chaque message (core/mcp_routing.py)
            <p className="mt-1 text-xs text-fg-2">
              {t('mcp.onDemand', {
                name: server.name,
                tokens: formatDecimal(Math.round(server.weight / 100) * 100, 0),
              })}
            </p>
          ) : null}
          <Account server={server} busy={busy} onAction={act} />
          {server.env.length ? (
            <p className="mt-1 text-xs text-fg-3">
              {t('mcp.envList', { list: server.env.join(', ') })}
            </p>
          ) : null}
          {server.headers.length ? (
            <p className="mt-1 text-xs text-fg-3">
              {t('mcp.headersList', { list: server.headers.join(', ') })}
            </p>
          ) : null}
          {server.confirm !== 'auto' ? (
            <p className="mt-1 text-xs text-fg-3">{t(CONFIRM_LABEL[server.confirm])}</p>
          ) : null}
          <Lists server={server} busy={busy} onAction={act} />
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {server.enabled ? (
            <IconButton
              label={t('mcp.restart')}
              size="sm"
              disabled={busy}
              onClick={() => act(() => api.restartMcp(server.name))}
            >
              <RotateCw size={14} />
            </IconButton>
          ) : null}
          <IconButton label={t('common.edit')} size="sm" onClick={onEdit}>
            <Pencil size={14} />
          </IconButton>
          {server.source === 'user' ? (
            <IconButton
              label={t('common.delete')}
              size="sm"
              onClick={onDelete}
              className="hover:text-error!"
            >
              <Trash2 size={14} />
            </IconButton>
          ) : null}
          <span className="ms-1.5 flex items-center">
            <Switch
              checked={server.enabled}
              onCheckedChange={(enabled) => act(() => api.setMcpEnabled(server.name, enabled))}
              label={t('mcp.toggle', { name: server.name })}
              disabled={busy}
            />
          </span>
        </div>
      </div>
    </li>
  );
}

const Notice = ({ children }: { children: ReactNode }) => (
  <p className="flex items-center gap-2 px-1 py-2 text-sm text-fg-2">{children}</p>
);

export default function McpPanel() {
  const t = useT();
  const servers = useMcp((state) => state.servers);
  const sdk = useMcp((state) => state.sdk);
  const [failed, setFailed] = useState('');
  const [tick, setTick] = useState(0);
  const [editing, setEditing] = useState<McpServer | 'new' | null>(null);
  const [deleting, setDeleting] = useState<McpServer | null>(null);

  useEffect(() => {
    let alive = true;
    loadMcp().then(
      () => {
        if (alive) setFailed('');
      },
      (error: unknown) => {
        if (alive) setFailed(errorText(error));
      },
    );
    return () => {
      alive = false;
    };
  }, [tick]);

  const remove = async (server: McpServer) => {
    if (await change(() => api.deleteMcp(server.name), t)) {
      notify('success', t('mcp.toast.deleted'));
    }
  };

  let body: ReactNode;
  if (failed && !servers) {
    body = <Notice>{failed}</Notice>;
  } else if (!servers) {
    body = (
      <Notice>
        <LoaderCircle size={14} className="spin text-accent" /> {t('common.loading')}
      </Notice>
    );
  } else if (!servers.length) {
    body = <Notice>{t('mcp.empty')}</Notice>;
  } else {
    body = (
      <ul className="space-y-2">
        {servers.map((server) => (
          <ServerRow
            key={server.name}
            server={server}
            onEdit={() => setEditing(server)}
            onDelete={() => setDeleting(server)}
          />
        ))}
      </ul>
    );
  }

  return (
    <PanelDialog
      open
      onOpenChange={(open) => {
        if (!open) closePanel();
      }}
      icon={Plug}
      title={t('mcp.title')}
      description={t('mcp.description')}
      width={760}
      flush
    >
      <div className="flex h-full flex-col">
        <div className="flex shrink-0 items-center gap-2 border-b border-line px-5 py-3">
          <Button variant="primary" onClick={() => setEditing('new')} disabled={!servers}>
            <Plus size={15} /> {t('mcp.add')}
          </Button>
          <span className="flex-1" />
          <IconButton label={t('common.refresh')} size="lg" onClick={() => setTick((n) => n + 1)}>
            <RefreshCw size={16} />
          </IconButton>
        </div>
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-5 py-3">
          {!sdk ? (
            <p role="alert" className="flex items-start gap-2 text-sm text-warning">
              <TriangleAlert size={15} className="mt-0.5 shrink-0" /> {t('mcp.sdkMissing')}
            </p>
          ) : null}
          {body}
          <p className="px-1 text-xs text-fg-3">{t('mcp.footnote')}</p>
        </div>
      </div>
      {editing ? (
        <ServerForm server={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />
      ) : null}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        title={t('mcp.delete.title')}
        message={deleting ? t('mcp.delete.message', { name: deleting.name }) : ''}
        confirmLabel={t('common.delete')}
        danger
        onConfirm={() => {
          if (deleting) void remove(deleting);
        }}
      />
    </PanelDialog>
  );
}
