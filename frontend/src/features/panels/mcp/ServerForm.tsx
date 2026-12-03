/*
 * Ajout ou modification d'un serveur MCP (menu MCP). Un programme lancé sur ce
 * PC (stdio : commande, arguments, variables) ou un serveur distant (HTTP, ou
 * SSE pour les anciens : adresse, en-têtes comme un jeton, connexion au compte
 * OAuth). L'ajout accepte la configuration JSON donnée par la documentation du
 * serveur (serverJson.ts), un ou plusieurs serveurs à la fois.
 */

import { LoaderCircle } from 'lucide-react';
import { type ReactNode, useId, useState } from 'react';

import { Button } from '../../../components/ui/Button';
import { Dialog } from '../../../components/ui/Dialog';
import { Switch } from '../../../components/ui/Switch';
import { useT } from '../../../i18n';
import { ApiError, api, type McpServerFields } from '../../../lib/api';
import { cn } from '../../../lib/cn';
import type { McpConfirmPolicy, McpServer, McpTransport } from '../../../lib/events';
import { notify } from '../../../stores/app';
import { applyMcpListing } from '../../../stores/mcp';
import { KeyValueRows } from './KeyValueRows';
import { keyValueRow, rowsOf, rowValues, type KeyValueRow } from './keyValues';
import { commandLine, fillPattern, type ParsedServer, parseServersJson } from './serverJson';

const errorText = (error: unknown) => (error instanceof ApiError ? error.message : String(error));

const fieldClass =
  'h-9 rounded-md border border-line bg-bg-3 px-2.5 text-sm text-fg placeholder:text-fg-3 focus:border-accent focus:outline-none';
const inputClass = `${fieldClass} w-full`;
const textareaClass =
  'block w-full resize-y rounded-md border border-line bg-bg-3 px-2.5 py-2 font-mono text-xs leading-relaxed text-fg placeholder:text-fg-3 focus:border-accent focus:outline-none';

function Field({
  label,
  hint,
  htmlFor,
  children,
}: {
  label: ReactNode;
  hint?: ReactNode;
  htmlFor?: string;
  children: ReactNode;
}) {
  return (
    <div>
      <label htmlFor={htmlFor} className="mb-1.5 block text-sm font-medium">
        {label}
        {hint ? <span className="ms-1.5 font-normal text-fg-3">{hint}</span> : null}
      </label>
      {children}
    </div>
  );
}

/** Serveur collé : les champs envoyés tels quels (ajout de plusieurs serveurs d'un coup) */
const pastedFields = (item: ParsedServer): McpServerFields => ({
  name: item.name,
  transport: item.transport,
  command: item.command,
  args: item.args,
  env: item.env,
  cwd: item.cwd,
  url: item.url,
  headers: item.headers,
  auth: null,
  confirm: 'auto',
  timeout: 60,
  enabled: true,
});

export function ServerForm({ server, onClose }: { server: McpServer | null; onClose: () => void }) {
  const t = useT();
  const editing = server !== null;
  const [name, setName] = useState(server?.name ?? '');
  const [transport, setTransport] = useState<McpTransport>(server?.transport ?? 'stdio');
  const [command, setCommand] = useState(server?.command ?? '');
  const [args, setArgs] = useState((server?.args ?? []).join('\n'));
  const [env, setEnv] = useState<KeyValueRow[]>(() =>
    (server?.env ?? []).map((key) => keyValueRow(key, '', true)),
  );
  const [cwd, setCwd] = useState(server?.cwd ?? '');
  const [url, setUrl] = useState(server?.url ?? '');
  const [headers, setHeaders] = useState<KeyValueRow[]>(() =>
    (server?.headers ?? []).map((key) => keyValueRow(key, '', true)),
  );
  const [oauth, setOauth] = useState(server?.auth === 'oauth');
  const [confirm, setConfirm] = useState<McpConfirmPolicy>(server?.confirm ?? 'auto');
  const [timeout, setTimeoutText] = useState(String(server?.timeout ?? 60));
  const [enabled, setEnabled] = useState(server?.enabled ?? true);
  const [pasted, setPasted] = useState('');
  const [batch, setBatch] = useState<ParsedServer[] | null>(null);
  const [pasteNote, setPasteNote] = useState<{ text: string; tone: 'ok' | 'error' } | null>(null);
  const [toFill, setToFill] = useState<string[]>([]);
  const [patterns, setPatterns] = useState<Record<string, string>>({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const ids = {
    paste: useId(),
    name: useId(),
    transport: useId(),
    command: useId(),
    args: useId(),
    cwd: useId(),
    url: useId(),
    confirm: useId(),
    timeout: useId(),
  };
  const remote = transport !== 'stdio';

  const paste = (text: string) => {
    setPasted(text);
    setBatch(null);
    setToFill([]);
    setPatterns({});
    if (!text.trim()) {
      setPasteNote(null);
      return;
    }
    const result = parseServersJson(text);
    if (!result.ok) {
      setPasteNote({
        tone: 'error',
        text: result.error === 'empty' ? t('mcp.form.pasteEmpty') : t('mcp.form.pasteInvalid'),
      });
      return;
    }
    const names = result.servers.map((item) => item.name || '?').join(', ');
    setPasteNote({
      tone: 'ok',
      text: t('mcp.form.pasteFound', { count: result.servers.length, names }),
    });
    const [first] = result.servers;
    if (result.servers.length === 1 && first) {
      if (first.name) setName(first.name);
      setTransport(first.transport);
      setCommand(first.command);
      setArgs(first.args.join('\n'));
      setEnv(rowsOf(first.env));
      setCwd(first.cwd ?? '');
      setUrl(first.url ?? '');
      setHeaders(rowsOf(first.headers));
      setToFill(first.toFill);
      setPatterns(first.patterns);
    } else {
      setBatch(result.servers);
    }
  };

  /** Valeurs des lignes, celles à remplir remises dans leur modèle (« Bearer … ») */
  const filled = (rows: KeyValueRow[]) => {
    const values = rowValues(rows);
    for (const [key, value] of Object.entries(values)) {
      if (typeof value === 'string') values[key] = fillPattern(patterns[key], value);
    }
    return values;
  };

  const fields = (): McpServerFields => {
    const seconds = Number(timeout.replace(',', '.'));
    return {
      name: name.trim(),
      transport,
      command: remote ? '' : command.trim(),
      args: remote
        ? []
        : args
            .split('\n')
            .map((arg) => arg.trim())
            .filter(Boolean),
      env: remote ? {} : filled(env),
      cwd: remote ? null : cwd.trim() || null,
      url: remote ? url.trim() || null : null,
      headers: remote ? filled(headers) : {},
      auth: remote && oauth ? 'oauth' : null,
      confirm,
      timeout: Number.isFinite(seconds) && seconds >= 1 ? Math.min(seconds, 3600) : 60,
      enabled,
    };
  };

  const save = async () => {
    setError('');
    if (batch) {
      setBusy(true);
      let added = 0;
      for (const item of batch) {
        try {
          applyMcpListing(await api.addMcp(pastedFields(item)));
          added += 1;
        } catch (failure) {
          setError(`${item.name || '?'} : ${errorText(failure)}`);
          setBusy(false);
          if (added) notify('success', t('mcp.toast.added', { count: added }));
          return;
        }
      }
      notify('success', t('mcp.toast.added', { count: added }));
      onClose();
      return;
    }
    const sent = fields();
    if (!sent.name) {
      setError(t('mcp.form.nameRequired'));
      return;
    }
    if (!remote && !sent.command) {
      setError(t('mcp.form.commandRequired'));
      return;
    }
    if (remote && !sent.url) {
      setError(t('mcp.form.urlRequired'));
      return;
    }
    setBusy(true);
    try {
      applyMcpListing(await (editing ? api.editMcp(server.name, sent) : api.addMcp(sent)));
      notify('success', editing ? t('mcp.toast.saved') : t('mcp.toast.added', { count: 1 }));
      onClose();
    } catch (failure) {
      setError(errorText(failure));
      setBusy(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={editing ? t('mcp.form.edit', { name: server.name }) : t('mcp.form.new')}
      width={620}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button variant="primary" onClick={() => void save()} disabled={busy}>
            {busy ? <LoaderCircle size={15} className="spin" /> : null}
            {batch
              ? t('mcp.form.addAll', { count: batch.length })
              : editing
                ? t('common.save')
                : t('common.add')}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {!editing ? (
          <Field label={t('mcp.form.paste')} hint={t('mcp.form.pasteHint')} htmlFor={ids.paste}>
            <textarea
              id={ids.paste}
              value={pasted}
              onChange={(event) => paste(event.target.value)}
              autoFocus
              rows={4}
              spellCheck={false}
              dir="ltr"
              placeholder={'{ "mcpServers": { "nom": { "command": "npx", "args": ["-y", "…"] } } }'}
              className={textareaClass}
            />
            {pasteNote ? (
              <p
                role="status"
                className={cn(
                  'mt-1 text-xs',
                  pasteNote.tone === 'error' ? 'text-error' : 'text-success',
                )}
              >
                {pasteNote.text}
              </p>
            ) : null}
          </Field>
        ) : null}

        {batch ? (
          <ul className="space-y-1 rounded-md border border-line bg-bg px-3 py-2">
            {batch.map((item) => (
              <li key={item.name} className="min-w-0 text-sm">
                <span className="font-semibold">{item.name || '?'}</span>{' '}
                <code className="font-mono text-xs text-fg-3" dir="ltr">
                  {item.transport === 'stdio' ? commandLine(item.command, item.args) : item.url}
                </code>
              </li>
            ))}
          </ul>
        ) : (
          <>
            <div className="flex gap-3">
              <div className="min-w-0 flex-1">
                <Field label={t('common.name')} hint={t('mcp.form.nameHint')} htmlFor={ids.name}>
                  <input
                    id={ids.name}
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    disabled={editing}
                    placeholder={t('mcp.form.namePlaceholder')}
                    spellCheck={false}
                    maxLength={32}
                    className={cn(inputClass, 'font-mono disabled:text-fg-3')}
                  />
                </Field>
              </div>
              <div className="w-56 shrink-0">
                <Field label={t('mcp.form.transport')} htmlFor={ids.transport}>
                  <select
                    id={ids.transport}
                    value={transport}
                    onChange={(event) => setTransport(event.target.value as McpTransport)}
                    className={inputClass}
                  >
                    <option value="stdio">{t('mcp.form.transport.stdio')}</option>
                    <option value="http">{t('mcp.form.transport.http')}</option>
                    <option value="sse">{t('mcp.form.transport.sse')}</option>
                  </select>
                </Field>
              </div>
            </div>
            {remote ? (
              <>
                <Field label={t('mcp.form.url')} hint={t('mcp.form.urlHint')} htmlFor={ids.url}>
                  <input
                    id={ids.url}
                    value={url}
                    onChange={(event) => setUrl(event.target.value)}
                    placeholder="https://…/mcp"
                    autoFocus={editing}
                    spellCheck={false}
                    dir="ltr"
                    className={cn(inputClass, 'font-mono')}
                  />
                </Field>
                <Field label={t('mcp.form.headers')} hint={t('mcp.form.headersHint')}>
                  <KeyValueRows
                    rows={headers}
                    onChange={setHeaders}
                    namePlaceholder={t('mcp.form.headerName')}
                    addLabel={t('mcp.form.headerAdd')}
                    toFill={toFill}
                    patterns={patterns}
                  />
                </Field>
                <label className="flex items-start gap-2.5 text-sm">
                  <Switch checked={oauth} onCheckedChange={setOauth} label={t('mcp.form.oauth')} />
                  <span>
                    {t('mcp.form.oauth')}
                    <span className="block text-xs text-fg-3">{t('mcp.form.oauthHint')}</span>
                  </span>
                </label>
              </>
            ) : (
              <>
                <Field
                  label={t('mcp.form.command')}
                  hint={t('mcp.form.commandHint')}
                  htmlFor={ids.command}
                >
                  <input
                    id={ids.command}
                    value={command}
                    onChange={(event) => setCommand(event.target.value)}
                    placeholder="npx"
                    autoFocus={editing}
                    spellCheck={false}
                    dir="ltr"
                    className={cn(inputClass, 'font-mono')}
                  />
                </Field>
                <Field label={t('mcp.form.args')} hint={t('mcp.form.argsHint')} htmlFor={ids.args}>
                  <textarea
                    id={ids.args}
                    value={args}
                    onChange={(event) => setArgs(event.target.value)}
                    rows={3}
                    spellCheck={false}
                    dir="ltr"
                    placeholder={
                      '-y\n@modelcontextprotocol/server-filesystem\nC:\\Users\\…\\Documents'
                    }
                    className={textareaClass}
                  />
                </Field>
                <Field label={t('mcp.form.env')} hint={t('mcp.form.envHint')}>
                  <KeyValueRows
                    rows={env}
                    onChange={setEnv}
                    namePlaceholder={t('mcp.form.envName')}
                    addLabel={t('mcp.form.envAdd')}
                    toFill={toFill}
                    patterns={patterns}
                  />
                </Field>
                <Field label={t('mcp.form.cwd')} htmlFor={ids.cwd}>
                  <input
                    id={ids.cwd}
                    value={cwd}
                    onChange={(event) => setCwd(event.target.value)}
                    placeholder={t('mcp.form.cwdPlaceholder')}
                    spellCheck={false}
                    dir="ltr"
                    className={cn(inputClass, 'font-mono')}
                  />
                </Field>
              </>
            )}
            <div className="flex gap-3">
              <div className="min-w-0 flex-1">
                <Field label={t('mcp.form.confirm')} htmlFor={ids.confirm}>
                  <select
                    id={ids.confirm}
                    value={confirm}
                    onChange={(event) => setConfirm(event.target.value as McpConfirmPolicy)}
                    className={inputClass}
                  >
                    <option value="auto">{t('mcp.form.confirm.auto')}</option>
                    <option value="always">{t('mcp.form.confirm.always')}</option>
                    <option value="never">{t('mcp.form.confirm.never')}</option>
                  </select>
                </Field>
              </div>
              <div className="w-36 shrink-0">
                <Field label={t('mcp.form.timeout')} htmlFor={ids.timeout}>
                  <input
                    id={ids.timeout}
                    value={timeout}
                    onChange={(event) => setTimeoutText(event.target.value)}
                    inputMode="decimal"
                    className={inputClass}
                  />
                </Field>
              </div>
            </div>
            {confirm === 'never' ? (
              <p className="text-xs text-warning">{t('mcp.form.confirm.neverWarning')}</p>
            ) : null}
            <label className="flex items-center gap-2.5 text-sm">
              <Switch
                checked={enabled}
                onCheckedChange={setEnabled}
                label={t('mcp.form.enabled')}
              />
              {t('mcp.form.enabled')}
            </label>
          </>
        )}
        {error ? (
          <p role="alert" className="text-sm text-error">
            {error}
          </p>
        ) : null}
      </div>
    </Dialog>
  );
}
