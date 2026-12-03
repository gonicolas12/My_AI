/*
 * Configuration JSON d'un serveur MCP collée dans le formulaire du menu MCP :
 * celle que donne la documentation des serveurs. Formats lus :
 *
 *   {"mcpServers": {"nom": {...}}}   Claude Desktop, Cursor, Windsurf…
 *   {"servers": {"nom": {...}}}      VS Code (mcp.json), avec ses « inputs »
 *   {"mcp": {"servers": {...}}}      VS Code (settings.json)
 *   {"nom": {...}}                   la liste seule
 *   "nom": {...}                     l'entrée copiée sans les accolades autour
 *   {"command": ..., "args": [...]}  un serveur sans son nom
 *
 * Un serveur local a une « command » ; un serveur distant une « url »
 * (« serverUrl » chez Windsurf ; type http, ou sse pour les anciens), avec ses
 * « headers ». Une valeur « ${input:…} » de VS Code (clé demandée à
 * l'installation) arrive vide : à remplir dans le formulaire, son modèle gardé
 * (« Bearer ${input:jeton} » → « Bearer … », où va la valeur saisie).
 */

import type { McpTransport } from '../../../lib/events';

export interface ParsedServer {
  name: string;
  transport: McpTransport;
  command: string;
  args: string[];
  env: Record<string, string>;
  cwd: string | null;
  url: string | null;
  headers: Record<string, string>;
  /** Variables ou en-têtes dont la valeur est à remplir (${input:…} de VS Code) */
  toFill: string[];
  /** Modèle de ceux dont la clé est entourée de texte (« Bearer … ») */
  patterns: Record<string, string>;
}

export type ParseResult =
  { ok: true; servers: ParsedServer[] } | { ok: false; error: 'json' | 'empty' };

type Json = Record<string, unknown>;

const isObject = (value: unknown): value is Json =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

/** Nom accepté par le serveur : lettres, chiffres, - et _, 32 caractères, sans « __ » */
export function serverName(raw: string): string {
  return raw
    .replace(/[^A-Za-z0-9_-]+/g, '-')
    .replace(/_{2,}/g, '_')
    .replace(/^[-_]+|[-_]+$/g, '')
    .slice(0, 32)
    .replace(/[-_]+$/g, '');
}

const VS_CODE_INPUT = /\$\{input:[^}]*\}/;
const VS_CODE_INPUTS = /\$\{input:[^}]*\}/g;

/** Valeurs d'un objet (variables, en-têtes) ; celles à demander restent vides */
function values(
  source: unknown,
  toFill: string[],
  patterns: Record<string, string>,
): Record<string, string> {
  const result: Record<string, string> = {};
  if (!isObject(source)) return result;
  for (const [key, value] of Object.entries(source)) {
    const text =
      typeof value === 'string'
        ? value
        : typeof value === 'number' || typeof value === 'boolean'
          ? String(value)
          : '';
    if (VS_CODE_INPUT.test(text)) {
      result[key] = '';
      toFill.push(key);
      const pattern = text.replace(VS_CODE_INPUTS, '…');
      if (pattern !== '…') patterns[key] = pattern;
    } else {
      result[key] = text;
    }
  }
  return result;
}

/** Adresse d'un serveur distant (« serverUrl » chez Windsurf) */
function urlOf(entry: Json): string | null {
  const url = typeof entry.url === 'string' ? entry.url : entry.serverUrl;
  return typeof url === 'string' && url ? url : null;
}

function transportOf(entry: Json): McpTransport {
  const kind = typeof entry.type === 'string' ? entry.type.toLowerCase() : '';
  if (kind === 'sse') return 'sse';
  if (kind === 'stdio') return 'stdio';
  return urlOf(entry) ? 'http' : 'stdio';
}

function parseOne(name: string, entry: Json): ParsedServer {
  const toFill: string[] = [];
  const patterns: Record<string, string> = {};
  const transport = transportOf(entry);
  return {
    name: serverName(name),
    transport,
    command: typeof entry.command === 'string' ? entry.command : '',
    args: Array.isArray(entry.args) ? entry.args.map((arg) => String(arg)) : [],
    env: values(entry.env, toFill, patterns),
    cwd: typeof entry.cwd === 'string' && entry.cwd ? entry.cwd : null,
    url: urlOf(entry),
    headers: values(entry.headers, toFill, patterns),
    toFill,
    patterns,
  };
}

/** Le JSON tel quel, ou l'entrée « "nom": {...} » remise entre accolades */
function readJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    try {
      return JSON.parse(`{${text.replace(/,\s*$/, '')}}`);
    } catch {
      return undefined;
    }
  }
}

export function parseServersJson(text: string): ParseResult {
  const data = readJson(text.trim());
  if (!isObject(data)) return { ok: false, error: 'json' };

  let entries: Json;
  if (isObject(data.mcpServers)) entries = data.mcpServers;
  else if (isObject(data.mcp) && isObject(data.mcp.servers)) entries = data.mcp.servers;
  else if (isObject(data.servers)) entries = data.servers;
  else if (typeof data.command === 'string' || urlOf(data)) entries = { '': data };
  else entries = data;

  const servers: ParsedServer[] = [];
  for (const [name, entry] of Object.entries(entries)) {
    if (!isObject(entry)) continue;
    const parsed = parseOne(name, entry);
    if (parsed.transport === 'stdio' ? parsed.command : parsed.url) servers.push(parsed);
  }
  return servers.length ? { ok: true, servers } : { ok: false, error: 'empty' };
}

/**
 * Valeur saisie remise dans son modèle : « ghp_x » → « Bearer ghp_x » pour le
 * modèle « Bearer … », gardée telle quelle si elle y est déjà.
 */
export function fillPattern(pattern: string | undefined, value: string): string {
  const parts = pattern?.split('…') ?? [];
  if (parts.length !== 2 || !value) return value;
  const [before = '', after = ''] = parts;
  return value.startsWith(before.trim()) && value.endsWith(after.trim())
    ? value
    : `${before}${value}${after}`;
}

/** Ligne de commande affichée : arguments avec des espaces entre guillemets */
export function commandLine(command: string, args: string[]): string {
  return [command, ...args].map((part) => (/\s/.test(part) ? `"${part}"` : part)).join(' ');
}
