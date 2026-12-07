/*
 * Appels d'outils de la page Code : ceux que l'extension VS Code exécute dans
 * son workspace (AGENT_TOOLS de core/agentic_executor.py), ceux de la mémoire
 * de My_AI, exécutés sur le PC (MEMORY_TOOLS, et les cartes remember_fact et
 * forget_fact : une information retenue ou oubliée), et ceux des skills, sur le
 * PC aussi (core/skill_tools.py), avec leur icône et leur libellé (« Lecture de
 * src/app.ts », « Commande npm test », « Retenu : … », « Création du skill … »).
 */

import {
  Brain,
  ExternalLink,
  FileCode2,
  FilePen,
  FilePlus,
  FileSearch,
  FileText,
  FolderOpen,
  Puzzle,
  Search,
  SquareTerminal,
  Wrench,
  type LucideIcon,
} from 'lucide-react';

import type { MessageKey, Translate } from '../../i18n';
import type { CodeToolCall, SkillCardView } from '../../lib/events';

const TOOLS: Record<string, { icon: LucideIcon; label: MessageKey }> = {
  read_file: { icon: FileText, label: 'code.tool.read_file' },
  write_file: { icon: FilePlus, label: 'code.tool.write_file' },
  edit_file: { icon: FilePen, label: 'code.tool.edit_file' },
  list_dir: { icon: FolderOpen, label: 'code.tool.list_dir' },
  glob: { icon: FileSearch, label: 'code.tool.glob' },
  grep: { icon: Search, label: 'code.tool.grep' },
  run_command: { icon: SquareTerminal, label: 'code.tool.run_command' },
  get_active_editor: { icon: FileCode2, label: 'code.tool.get_active_editor' },
  open_file: { icon: ExternalLink, label: 'code.tool.open_file' },
  search_memory: { icon: Brain, label: 'code.tool.search_memory' },
  remember_fact: { icon: Brain, label: 'code.tool.remember_fact' },
  forget_fact: { icon: Brain, label: 'code.tool.forget_fact' },
  use_skill: { icon: Puzzle, label: 'code.tool.use_skill' },
  create_skill: { icon: Puzzle, label: 'code.tool.create_skill' },
  update_skill: { icon: Puzzle, label: 'code.tool.update_skill' },
  delete_skill: { icon: Puzzle, label: 'code.tool.delete_skill' },
  run_skill_script: { icon: SquareTerminal, label: 'code.tool.run_skill_script' },
};

/** Longueur d'une commande ou d'un motif dans le libellé */
const TARGET_LENGTH = 80;

/** Script d'un skill et ses arguments, sur une ligne (« scripts/controler.py fiche.json ») */
function scriptLine(input: Record<string, unknown>): string {
  const script = typeof input.script === 'string' ? input.script : '';
  const args = Array.isArray(input.args) ? input.args.map(String) : [];
  return [script, ...args].join(' ');
}

export function codeToolIcon(name: string): LucideIcon {
  return TOOLS[name]?.icon ?? Wrench;
}

/** Ce que vise l'appel, sur une ligne : chemin, motif, commande, recherche ou information retenue */
export function codeToolTarget(tool: Pick<CodeToolCall, 'name' | 'input'>): string {
  const input = tool.input;
  const value = (key: string) => {
    const field = input[key];
    return typeof field === 'string' ? field : '';
  };
  let target = '';
  if (tool.name === 'run_command') target = value('command');
  else if (tool.name === 'glob' || tool.name === 'grep') target = value('pattern');
  else if (tool.name === 'search_memory') target = value('query');
  else if (tool.name === 'remember_fact' || tool.name === 'forget_fact') target = value('fact');
  else if (tool.name.endsWith('_skill')) target = value('name');
  else if (tool.name === 'run_skill_script') target = scriptLine(input);
  else target = value('path') || (tool.name === 'list_dir' ? '.' : '');
  const line = target.replace(/\s+/g, ' ').trim();
  return line.length > TARGET_LENGTH ? `${line.slice(0, TARGET_LENGTH)}…` : line;
}

/**
 * Cartes d'une réponse : les skills que ses outils ont créés ou modifiés, une par
 * skill (créé puis modifié dans la même réponse : « créé »), dans l'ordre
 */
export function codeSkillCards(tools: readonly CodeToolCall[]): SkillCardView[] {
  const cards = new Map<string, SkillCardView>();
  for (const tool of tools) {
    const skill = tool.skill;
    if (!skill || tool.status !== 'completed') continue;
    const previous = cards.get(skill.id);
    cards.set(skill.id, {
      ...skill,
      action: previous?.action === 'created' ? 'created' : skill.action,
    });
  }
  return [...cards.values()];
}

export function codeToolLabel(tool: Pick<CodeToolCall, 'name' | 'input'>, t: Translate): string {
  const known = TOOLS[tool.name];
  if (!known) return tool.name;
  return t(known.label, { target: codeToolTarget(tool) });
}

/** Arguments à montrer dans le détail : la commande telle quelle, sinon le JSON */
export function codeToolInput(tool: Pick<CodeToolCall, 'name' | 'input'>): string {
  if (tool.name === 'run_command' && typeof tool.input.command === 'string') {
    return tool.input.command;
  }
  return JSON.stringify(tool.input, null, 2);
}
