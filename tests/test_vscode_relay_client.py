"""
Client du Relay de l'extension VS Code (vscode_extension/src/relayClient.ts).

Le vrai client, compilé par esbuild comme l'extension, face à un serveur
WebSocket local. Demande Node et `npm install` dans vscode_extension/.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

EXTENSION = Path(__file__).resolve().parents[1] / "vscode_extension"

# argv : dossier de l'extension. Chaque essai envoie un gros état complet, un
# message illisible (un essai sur deux) et un petit message, sans attendre.
_ORDER = r"""
const [root] = process.argv.slice(1);
const http = require('http');
const { webcrypto } = require('crypto');
const load = (name) => require(require.resolve(name, { paths: [root] }));
const built = load('esbuild').buildSync({ entryPoints: [root + '/src/relayClient.ts'],
  bundle: true, platform: 'node', format: 'cjs', write: false, logLevel: 'silent' });
const compiled = { exports: {} };
new Function('module', 'exports', 'require', built.outputFiles[0].text)(
  compiled, compiled.exports, require);
const { RelayClient } = compiled.exports;
const { WebSocketServer } = load('ws');
const RUNS = 20;
const raw = webcrypto.getRandomValues(new Uint8Array(32));
const b64 = (bytes) => Buffer.from(bytes).toString('base64url');

(async () => {
  const key = await webcrypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt']);
  const seal = async (message) => {
    const iv = webcrypto.getRandomValues(new Uint8Array(12));
    const plain = Buffer.from(JSON.stringify(message));
    const sealed = await webcrypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, plain);
    return JSON.stringify({ e: b64(Buffer.concat([iv, new Uint8Array(sealed)])) });
  };
  const server = http.createServer((_, res) => res.end('{"status":"ok"}'));
  const sockets = new WebSocketServer({ server });
  const joined = new Promise((resolve) => sockets.on('connection', resolve));
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const client = new RelayClient({ urls: [`http://127.0.0.1:${server.address().port}`],
    token: 't', session: 's', keyB64u: b64(raw) }, 5);
  const seen = [];
  let errors = 0;
  let done;
  client.on('error', () => { errors += 1; });
  client.on('message', (message) => {
    seen.push(message.n);
    if (seen.length === 2 * RUNS) done();
  });
  const all = new Promise((resolve) => { done = resolve; });
  await client.start();
  const peer = await joined;
  for (let i = 0; i < RUNS; i += 1) {
    const state = await seal({ type: 'code_snapshot', n: 2 * i, text: 'a'.repeat(500000) });
    const next = await seal({ type: 'code_done', n: 2 * i + 1 });
    peer.send(state);
    if (i % 2) peer.send('{"e":"AAAA"}');
    peer.send(next);
  }
  await all;
  console.log(JSON.stringify({ seen, errors }));
  process.exit(0);
})().catch((error) => { console.error(error); process.exit(1); });
"""


def test_messages_are_handled_in_the_order_they_arrive():
    """L'état complet renvoyé à la reconnexion passe avant ce qui le suit.

    Les messages étaient déchiffrés en parallèle : un petit message finissait
    avant l'état complet reçu juste avant lui, qui l'effaçait ensuite du chat.
    Un message illisible ne bloque pas ceux qui le suivent.
    """
    node = shutil.which("node")
    if not node:
        pytest.skip("Node n'est pas installé")
    if not all((EXTENSION / "node_modules" / name).is_dir() for name in ("esbuild", "ws")):
        pytest.skip("dépendances de l'extension absentes (npm install dans vscode_extension/)")
    result = subprocess.run([node, "-e", _ORDER, str(EXTENSION)], capture_output=True,
                            text=True, encoding="utf-8", timeout=60, check=False)
    assert result.returncode == 0, result.stderr
    outcome = json.loads(result.stdout)
    assert outcome["seen"] == list(range(40))
    assert outcome["errors"] == 10
