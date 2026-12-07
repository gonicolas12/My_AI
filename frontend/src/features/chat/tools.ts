/*
 * Appels d'outils : icône et libellé affichés.
 *
 * Le libellé vient du serveur (core/chat_service.py, tool_label, repris de
 * l'interface Tk) ; son emoji de tête est remplacé ici par une icône.
 */

import {
  Brain,
  Calculator,
  Code2,
  FileSearch,
  FilePen,
  FileText,
  FolderOpen,
  FolderPlus,
  MoveRight,
  PenLine,
  Puzzle,
  Search,
  Sparkles,
  SquareTerminal,
  Trash2,
  Wrench,
  type LucideIcon,
} from 'lucide-react';

import { t as translate, type Translate } from '../../i18n';
import type { ToolCallView } from '../../lib/events';

const ICONS: Record<string, LucideIcon> = {
  web_search: Search,
  search_memory: Brain,
  remember_fact: Brain,
  forget_fact: Brain,
  read_local_file: FileText,
  list_directory: FolderOpen,
  generate_code: Code2,
  generate_document: FileText,
  edit_document: FilePen,
  calculate: Calculator,
  search_local_files: FileSearch,
  write_local_file: PenLine,
  move_local_file: MoveRight,
  delete_local_file: Trash2,
  create_directory: FolderPlus,
  use_skill: Puzzle,
  create_skill: Puzzle,
  update_skill: Puzzle,
  delete_skill: Puzzle,
  run_skill_script: SquareTerminal,
  synthesis: Sparkles,
};

export function toolIcon(name: string): LucideIcon {
  return ICONS[name] ?? Wrench;
}

/** Libellé sans l'emoji de tête (« 🔍 Recherche… » → « Recherche… ») */
export function toolText(label: string): string {
  const match = /^[^\p{L}\p{N}«"'(]+/u.exec(label);
  return match ? label.slice(match[0].length) : label;
}

/** Résumé court d'un outil terminé (« 3 sources ») */
export function toolOutcome(tool: ToolCallView, t: Translate = translate): string | null {
  if (tool.ok === undefined) return null;
  if (tool.name === 'web_search' && tool.ok) {
    const count = tool.sources ?? 0;
    return count ? t('chat.tool.sources', { count }) : t('chat.tool.noSource');
  }
  return null;
}
