// Smoke-test the installed Ubuntu workbench in a fresh synthetic session.
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import fs from 'node:fs';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {pathToFileURL} from 'node:url';

if (process.platform !== 'linux' || process.argv.length !== 3) {
  throw new Error('Usage on a Linux desktop: BUNDLED_NODE scripts/ide/check-linux-workbench.mjs PACKAGE_DIR');
}
const root = fs.realpathSync(process.argv[2]);
const launcher = await import(pathToFileURL(path.join(root, 'autograde/linux-launcher.mjs')));
const bundle = launcher.loadLinuxBundle(root);
const ready = launcher.preflightLinux(bundle);
const base = fs.mkdtempSync('/tmp/ag-gui-');
const profile = path.join(base, 'current/r/user-data');
const activePort = path.join(profile, 'DevToolsActivePort');
let editor, stopped, failure;
const finished = launcher.runLinuxSession(bundle, {
  runtimeBase: base,
  start(executable, args, options) {
    // The port belongs to this disposable QA profile and only listens on loopback.
    editor = spawn(executable, [...args, '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0'], options);
    return editor;
  },
}).then(result => { stopped = result; }, error => { failure = error; });

async function inspectWorkbench(port) {
  const origin = 'http://127.0.0.1:' + port;
  const signal = AbortSignal.timeout(4000);
  const targets = await fetch(origin + '/json/list', {signal}).then(response => response.json());
  const page = targets.find(target => target.type === 'page' && target.url.startsWith('vscode-file:') && /\/workbench(?:-dev)?\.html(?:$|[?#])/.test(target.url));
  if (!page) return;
  const endpoint = new URL(page.webSocketDebuggerUrl);
  if (endpoint.protocol !== 'ws:' || endpoint.hostname !== '127.0.0.1' || endpoint.port !== port) throw new Error('Unexpected workbench inspector endpoint');
  const socket = new WebSocket(endpoint);
  try {
    await once(socket, 'open', {signal});
    const reply = once(socket, 'message', {signal});
    socket.send(JSON.stringify({id: 1, method: 'Runtime.evaluate', params: {
      expression: "document.querySelector('.monaco-workbench .part.editor') && document.title", returnByValue: true,
    }}));
    const [message] = await reply;
    const title = JSON.parse(message.data).result?.result?.value;
    if (typeof title === 'string' && title.trim()) return title;
  } finally {
    socket.close();
  }
}

try {
  const deadline = Date.now() + 120_000;
  let title;
  while (!title && Date.now() < deadline) {
    if (failure) throw failure;
    if (stopped) throw new Error('The IDE exited before the workbench appeared');
    if (fs.existsSync(activePort)) {
      const port = fs.readFileSync(activePort, 'utf8').split('\n')[0];
      if (/^\d{1,5}$/.test(port)) {
        try {
          title = await inspectWorkbench(port);
        } catch (error) {
          // Chromium publishes the port before the target is ready and may replace the first document.
          if (!['ECONNREFUSED', 'ECONNRESET', 'UND_ERR_SOCKET'].includes(error.cause?.code)
              && !['AbortError', 'TimeoutError'].includes(error.name)) throw error;
        }
      }
    }
    if (!title) await delay(300);
  }
  if (!title) throw new Error('The editor workbench did not render within 120 seconds');
  console.log(JSON.stringify({event: 'workbench-ready', version: ready.extensionVersion, gui: ready.gui, sandbox: ready.sandbox, title}));
} finally {
  if (editor?.exitCode === null && editor.signalCode === null) editor.kill('SIGTERM');
  const escalate = setTimeout(() => {
    if (editor?.exitCode === null && editor.signalCode === null) editor.kill('SIGKILL');
  }, 4000).unref();
  try { await finished; } finally { clearTimeout(escalate); }
  if (failure) throw failure;
  if (fs.existsSync(path.join(base, 'current'))) throw new Error('The launcher retained its test session: ' + base);
  fs.rmdirSync(base);
  console.log(JSON.stringify({event: 'session-cleaned'}));
}
