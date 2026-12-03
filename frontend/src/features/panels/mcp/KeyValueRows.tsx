/*
 * Lignes « nom = valeur » du formulaire d'un serveur MCP : variables
 * d'environnement ou en-têtes HTTP. Les valeurs sont masquées ; une valeur déjà
 * enregistrée n'est jamais renvoyée par le serveur : laissée vide, elle est
 * gardée (envoyée à null).
 */

import { Plus, X } from 'lucide-react';

import { Button, IconButton } from '../../../components/ui/Button';
import { useT } from '../../../i18n';
import { cn } from '../../../lib/cn';
import { keyValueRow, type KeyValueRow } from './keyValues';

const fieldClass =
  'h-9 rounded-md border border-line bg-bg-3 px-2.5 text-sm text-fg placeholder:text-fg-3 focus:border-accent focus:outline-none';

export function KeyValueRows({
  rows,
  onChange,
  namePlaceholder,
  addLabel,
  toFill,
  patterns = {},
}: {
  rows: KeyValueRow[];
  onChange: (rows: KeyValueRow[]) => void;
  namePlaceholder: string;
  addLabel: string;
  /** Noms dont la valeur est à remplir (JSON collé avec ${input:…}) */
  toFill: string[];
  /** Modèle de la valeur à remplir (« Bearer … »), montré à sa place */
  patterns?: Record<string, string>;
}) {
  const t = useT();
  const update = (id: number, patch: Partial<KeyValueRow>) =>
    onChange(rows.map((row) => (row.id === id ? { ...row, ...patch } : row)));
  return (
    <div className="space-y-1.5">
      {rows.map((row) => {
        const missing = toFill.includes(row.key) && !row.value;
        return (
          <div key={row.id} className="flex items-center gap-1.5">
            <input
              value={row.key}
              onChange={(event) => update(row.id, { key: event.target.value })}
              aria-label={namePlaceholder}
              placeholder={namePlaceholder}
              spellCheck={false}
              dir="ltr"
              className={cn(fieldClass, 'w-2/5 shrink-0 font-mono')}
            />
            <input
              type="password"
              value={row.value}
              onChange={(event) => update(row.id, { value: event.target.value })}
              aria-label={t('mcp.form.envValue', { name: row.key || '…' })}
              placeholder={
                row.kept
                  ? t('mcp.form.envKept')
                  : toFill.includes(row.key)
                    ? (patterns[row.key] ?? t('mcp.form.envToFill'))
                    : t('mcp.form.envValuePlaceholder')
              }
              autoComplete="off"
              spellCheck={false}
              dir="ltr"
              className={cn(fieldClass, 'min-w-0 flex-1 font-mono', missing && 'border-warning')}
            />
            <IconButton
              label={t('mcp.form.envRemove', { name: row.key || '…' })}
              size="sm"
              onClick={() => onChange(rows.filter((item) => item.id !== row.id))}
            >
              <X size={14} />
            </IconButton>
          </div>
        );
      })}
      <Button size="sm" variant="ghost" onClick={() => onChange([...rows, keyValueRow()])}>
        <Plus size={14} /> {addLabel}
      </Button>
    </div>
  );
}
