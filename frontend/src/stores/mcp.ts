/*
 * Serveurs MCP du chat (menu MCP) : lus à l'ouverture du menu, puis tenus à
 * jour par l'événement mcp.status (connexion, erreur, arrêt d'un serveur) et
 * par la réponse de chaque changement fait depuis le menu.
 */

import { create } from 'zustand';

import { api, type McpListing } from '../lib/api';
import type { McpServer } from '../lib/events';

interface McpStoreState {
  /** null : pas encore lus */
  servers: McpServer[] | null;
  /** SDK MCP installé (pip install mcp) */
  sdk: boolean;
}

export const useMcp = create<McpStoreState>()(() => ({ servers: null, sdk: true }));

export function setMcpServers(servers: McpServer[]): void {
  useMcp.setState({ servers });
}

export function applyMcpListing(listing: McpListing): void {
  useMcp.setState({ servers: listing.servers, sdk: listing.sdk });
}

export async function loadMcp(): Promise<void> {
  applyMcpListing(await api.mcp());
}
