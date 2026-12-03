import { describe, expect, it } from 'vitest';

import { commandLine, fillPattern, parseServersJson, serverName } from './serverJson';

describe('configuration JSON collée dans le menu MCP', () => {
  it('lit le bloc mcpServers de Claude Desktop, plusieurs serveurs à la fois', () => {
    const result = parseServersJson(`{
      "mcpServers": {
        "brave-search": {
          "command": "npx",
          "args": ["-y", "@brave/brave-search-mcp-server", "--transport", "stdio"],
          "env": { "BRAVE_API_KEY": "YOUR_API_KEY_HERE" }
        },
        "git": { "command": "uvx", "args": ["mcp-server-git"] }
      }
    }`);
    expect(result).toEqual({
      ok: true,
      servers: [
        {
          name: 'brave-search',
          transport: 'stdio',
          command: 'npx',
          args: ['-y', '@brave/brave-search-mcp-server', '--transport', 'stdio'],
          env: { BRAVE_API_KEY: 'YOUR_API_KEY_HERE' },
          cwd: null,
          url: null,
          headers: {},
          toFill: [],
          patterns: {},
        },
        {
          name: 'git',
          transport: 'stdio',
          command: 'uvx',
          args: ['mcp-server-git'],
          env: {},
          cwd: null,
          url: null,
          headers: {},
          toFill: [],
          patterns: {},
        },
      ],
    });
  });

  it('VS Code : les clés demandées à l’installation (${input:…}) restent à remplir', () => {
    const result = parseServersJson(`{
      "inputs": [{ "type": "promptString", "id": "brave-api-key", "password": true }],
      "servers": {
        "brave-search": {
          "type": "stdio",
          "command": "npx",
          "args": ["-y", "@brave/brave-search-mcp-server"],
          "env": { "BRAVE_API_KEY": "\${input:brave-api-key}", "PORT": 8080 }
        }
      }
    }`);
    expect(result.ok && result.servers[0]).toMatchObject({
      env: { BRAVE_API_KEY: '', PORT: '8080' },
      toFill: ['BRAVE_API_KEY'],
    });
    expect(parseServersJson('{"mcp": {"servers": {"a": {"command": "npx"}}}}')).toMatchObject({
      ok: true,
      servers: [{ name: 'a' }],
    });
  });

  it('accepte l’entrée copiée sans ses accolades, ou un serveur sans nom', () => {
    expect(
      parseServersJson('"filesystem": { "command": "npx", "args": ["-y", "pkg", "C:/x"] },'),
    ).toMatchObject({ ok: true, servers: [{ name: 'filesystem', args: ['-y', 'pkg', 'C:/x'] }] });
    expect(parseServersJson('{"command": "python", "args": ["serveur.py"]}')).toMatchObject({
      ok: true,
      servers: [{ name: '', command: 'python' }],
    });
  });

  it('lit un serveur distant : adresse, en-têtes à remplir, ancien transport SSE', () => {
    expect(
      parseServersJson(`{"servers": {"github": {"type": "http", "url": "https://api.example/mcp/",
        "headers": {"Authorization": "Bearer \${input:github_mcp_pat}", "X-Lecture": "true"}}}}`),
    ).toEqual({
      ok: true,
      servers: [
        {
          name: 'github',
          transport: 'http',
          command: '',
          args: [],
          env: {},
          cwd: null,
          url: 'https://api.example/mcp/',
          headers: { Authorization: '', 'X-Lecture': 'true' },
          toFill: ['Authorization'],
          patterns: { Authorization: 'Bearer …' },
        },
      ],
    });
    expect(
      parseServersJson(
        '{"mcpServers": {"ancien": {"type": "sse", "url": "https://x.example/sse"}}}',
      ),
    ).toMatchObject({ ok: true, servers: [{ transport: 'sse', url: 'https://x.example/sse' }] });
    // Windsurf : « serverUrl » ; Claude Desktop « streamable-http » ; sans nom
    expect(
      parseServersJson('{"mcpServers": {"w": {"serverUrl": "https://w.example/mcp"}}}'),
    ).toMatchObject({ ok: true, servers: [{ name: 'w', transport: 'http' }] });
    expect(
      parseServersJson('{"type": "streamable-http", "url": "https://s.example/mcp"}'),
    ).toMatchObject({ ok: true, servers: [{ name: '', transport: 'http' }] });
  });

  it('refuse un JSON illisible, ou sans commande ni adresse', () => {
    expect(parseServersJson('{ pas du json')).toEqual({ ok: false, error: 'json' });
    expect(parseServersJson('{"mcpServers": {"a": {"args": []}}}')).toEqual({
      ok: false,
      error: 'empty',
    });
    expect(parseServersJson('{"servers": {"x": {"type": "http"}}}')).toEqual({
      ok: false,
      error: 'empty',
    });
  });

  it('remet la valeur saisie dans son modèle (« Bearer … »)', () => {
    expect(fillPattern('Bearer …', 'ghp_1')).toBe('Bearer ghp_1');
    expect(fillPattern('Bearer …', 'Bearer ghp_1')).toBe('Bearer ghp_1');
    expect(fillPattern('…@example', 'moi')).toBe('moi@example');
    expect(fillPattern(undefined, 'brut')).toBe('brut');
    expect(fillPattern('Bearer …', '')).toBe('');
  });

  it('rend un nom acceptable pour des outils « nom__outil »', () => {
    expect(serverName('@scope/my server__x_')).toBe('scope-my-server_x');
    expect(serverName('a'.repeat(40))).toHaveLength(32);
  });

  it('affiche la ligne de commande, arguments à espaces entre guillemets', () => {
    expect(commandLine('npx', ['-y', 'pkg', 'C:/Mes documents'])).toBe(
      'npx -y pkg "C:/Mes documents"',
    );
  });
});
