import { Slash } from 'lucide-react';
import { useRef } from 'react';

import { type MessageKey, useT } from '../../i18n';
import type { SlashCommand } from '../../lib/api';
import { cn } from '../../lib/cn';

type CommandKind = NonNullable<SlashCommand['kind']>;

/** Ce que montre le badge de chaque commande : d'où elle vient */
const KIND_LABELS: Record<CommandKind, MessageKey> = {
  prompt: 'chat.slash.prompt',
  skill: 'chat.slash.skill',
  mcp: 'chat.slash.mcp',
};

/** D'où vient une commande (un serveur d'avant « kind » : ses autres champs le disent) */
function commandKind(command: SlashCommand): CommandKind {
  if (command.kind) return command.kind;
  if (command.server) return 'mcp';
  return command.skill ? 'skill' : 'prompt';
}

interface SlashMenuProps {
  id: string;
  commands: SlashCommand[];
  active: number;
  onHover: (index: number) => void;
  onChoose: (command: SlashCommand) => void;
}

/** Liste des slash commands, au-dessus de la zone de saisie (le focus reste dans le texte) */
export function SlashMenu({ id, commands, active, onHover, onChoose }: SlashMenuProps) {
  const t = useT();
  // Survol pris en compte quand la souris bouge : une liste qui s'ouvre sous un curseur
  // immobile garde sa première commande choisie (Entrée l'insère)
  const pointer = useRef<{ x: number; y: number } | null>(null);
  return (
    <div
      id={id}
      role="listbox"
      aria-label={t('chat.slash.label')}
      className="absolute right-0 bottom-full left-0 z-30 mb-2 max-h-80 overflow-y-auto rounded-lg border border-line bg-bg-2 p-1 shadow-lg"
      style={{ animation: 'fade-in var(--motion-fast) var(--motion-ease)' }}
    >
      {commands.map((command, index) => (
        <div
          // Un serveur MCP « skill » aurait aussi des commandes « skill:… »
          key={`${commandKind(command)}:${command.command}`}
          id={`${id}-${index}`}
          role="option"
          aria-selected={index === active}
          // Le clic ne retire pas le focus de la zone de saisie
          onMouseDown={(event) => event.preventDefault()}
          onPointerMove={(event) => {
            const last = pointer.current;
            pointer.current = { x: event.clientX, y: event.clientY };
            if (last && (last.x !== event.clientX || last.y !== event.clientY)) onHover(index);
          }}
          onClick={() => onChoose(command)}
          className={cn(
            'flex cursor-pointer items-baseline gap-3 rounded-md px-3 py-2 text-sm',
            index === active ? 'bg-accent text-on-accent' : 'text-fg',
          )}
        >
          <span className="inline-flex shrink-0 items-center font-mono font-medium">
            <Slash size={12} className="me-0.5 opacity-70" />
            {command.command}
          </span>
          <span
            className={cn(
              'shrink-0 rounded-sm px-1 text-2xs font-medium',
              index === active ? 'bg-on-accent/20 text-on-accent' : 'bg-bg-3 text-fg-2',
            )}
          >
            {t(KIND_LABELS[commandKind(command)])}
          </span>
          <span className={cn('truncate', index === active ? 'text-on-accent' : 'text-fg-2')}>
            {command.title}
            {command.description ? (
              <span className={index === active ? 'opacity-80' : 'text-fg-3'}>
                {command.title ? ' · ' : ''}
                {command.description}
              </span>
            ) : null}
          </span>
        </div>
      ))}
    </div>
  );
}
