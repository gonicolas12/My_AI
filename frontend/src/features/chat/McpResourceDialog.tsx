/*
 * Ressource MCP jointe au prochain message (menu « + » du chat) : les
 * ressources des serveurs MCP connectés (fichiers, notes, pages…), et leurs
 * modèles d'adresse à compléter (« note://{nom} »). Le PC lit la ressource sur
 * son serveur et la joint comme un fichier choisi (POST /api/mcp/resources/attach).
 */

import { FileText, LoaderCircle, Search } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';

import { Button } from '../../components/ui/Button';
import { Dialog } from '../../components/ui/Dialog';
import { useT } from '../../i18n';
import { ApiError, api, type McpResourcesListing } from '../../lib/api';
import { cn } from '../../lib/cn';
import { notify } from '../../stores/app';

const errorText = (error: unknown) => (error instanceof ApiError ? error.message : String(error));

type Choice =
  | { kind: 'resource'; server: string; uri: string; label: string }
  | { kind: 'template'; server: string; uri: string; label: string; variables: string[] };

export function McpResourceDialog({ onClose }: { onClose: () => void }) {
  const t = useT();
  const [listing, setListing] = useState<McpResourcesListing | null>(null);
  const [failed, setFailed] = useState('');
  const [query, setQuery] = useState('');
  const [chosen, setChosen] = useState<Choice | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    api.mcpResources().then(
      (data) => {
        if (alive) setListing(data);
      },
      (error: unknown) => {
        if (alive) setFailed(errorText(error));
      },
    );
    return () => {
      alive = false;
    };
  }, []);

  const choices = useMemo<Choice[]>(() => {
    if (!listing) return [];
    const wanted = query.trim().toLocaleLowerCase();
    const all: Choice[] = [
      ...listing.resources.map((item) => ({
        kind: 'resource' as const,
        server: item.server,
        uri: item.uri,
        label: item.title || item.name,
      })),
      ...listing.templates.map((item) => ({
        kind: 'template' as const,
        server: item.server,
        uri: item.uri_template,
        label: item.title || item.name,
        variables: item.variables,
      })),
    ];
    return wanted
      ? all.filter((item) =>
          `${item.label} ${item.uri} ${item.server}`.toLocaleLowerCase().includes(wanted),
        )
      : all;
  }, [listing, query]);

  const attach = async () => {
    if (!chosen) return;
    setBusy(true);
    try {
      await api.attachMcpResource({
        server: chosen.server,
        uri: chosen.uri,
        name: chosen.kind === 'resource' ? chosen.label : null,
        values: chosen.kind === 'template' ? values : null,
      });
      onClose();
    } catch (error) {
      notify('error', t('common.errorWith', { error: errorText(error) }));
      setBusy(false);
    }
  };

  const ready =
    chosen !== null &&
    (chosen.kind === 'resource' || chosen.variables.every((name) => values[name]?.trim()));

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={t('chat.mcpResource.title')}
      description={t('chat.mcpResource.description')}
      width={600}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button variant="primary" onClick={() => void attach()} disabled={!ready || busy}>
            {busy ? <LoaderCircle size={15} className="spin" /> : null}
            {t('chat.mcpResource.attach')}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <div className="flex h-9 items-center gap-2 rounded-md border border-line bg-bg-3 px-2.5 focus-within:border-accent">
          <Search size={14} className="shrink-0 text-fg-3" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t('common.searchEllipsis')}
            aria-label={t('common.search')}
            autoFocus
            className="h-full min-w-0 flex-1 bg-transparent text-sm text-fg outline-none placeholder:text-fg-3"
          />
        </div>
        {failed ? <p className="text-sm text-error">{failed}</p> : null}
        {!listing && !failed ? (
          <p className="flex items-center gap-2 text-sm text-fg-2">
            <LoaderCircle size={14} className="spin text-accent" /> {t('common.loading')}
          </p>
        ) : null}
        {listing && !choices.length ? (
          <p className="text-sm text-fg-2">
            {listing.resources.length + listing.templates.length
              ? t('common.noResult')
              : t('chat.mcpResource.empty')}
          </p>
        ) : null}
        {choices.length ? (
          <ul
            role="listbox"
            aria-label={t('chat.mcpResource.title')}
            className="max-h-72 space-y-1 overflow-y-auto"
          >
            {choices.map((item) => {
              const selected = chosen?.server === item.server && chosen.uri === item.uri;
              const choose = () => {
                setChosen(item);
                setValues({});
              };
              return (
                <li
                  key={`${item.server} ${item.uri}`}
                  role="option"
                  aria-selected={selected}
                  tabIndex={0}
                  onClick={choose}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault();
                      choose();
                    }
                  }}
                  className={cn(
                    'flex cursor-pointer items-start gap-2.5 rounded-md px-2.5 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-accent',
                    selected ? 'bg-active text-fg' : 'hover:bg-hover',
                  )}
                >
                  <FileText size={15} className="mt-0.5 shrink-0 text-accent" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate">{item.label}</span>
                    <span className="block truncate font-mono text-2xs text-fg-3" dir="ltr">
                      {item.server} · {item.uri}
                    </span>
                  </span>
                </li>
              );
            })}
          </ul>
        ) : null}
        {chosen?.kind === 'template' ? (
          <div className="space-y-2 rounded-md border border-line bg-bg px-3 py-2.5">
            <p className="text-xs text-fg-3">{t('chat.mcpResource.fill')}</p>
            {chosen.variables.map((name) => (
              <label key={name} className="flex items-center gap-2 text-sm">
                <code className="w-28 shrink-0 truncate font-mono text-xs">{name}</code>
                <input
                  value={values[name] ?? ''}
                  onChange={(event) =>
                    setValues((current) => ({ ...current, [name]: event.target.value }))
                  }
                  spellCheck={false}
                  className="h-8 min-w-0 flex-1 rounded-md border border-line bg-bg-3 px-2 text-sm text-fg focus:border-accent focus:outline-none"
                />
              </label>
            ))}
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
