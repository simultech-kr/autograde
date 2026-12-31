// Disposable, synthetic Ubuntu X11 test. Only run inside the networkless QA container.
// The packaged launcher, Electron, extension and interactive terminal are all real.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';

assert.equal(process.platform, 'linux');
assert.equal(process.getuid(), 1000);
assert.ok(
  fs.existsSync('/.dockerenv') && Object.keys(os.networkInterfaces()).every((name) => name === 'lo'),
  'Use the isolated QA container with --network=none'
);
const wsl = process.argv[3] === '--wsl-payload';
const interruptFirst = process.argv[wsl ? 4 : 3] === '--interrupt-first';
assert.equal(process.argv.length, 3 + Number(wsl) + Number(interruptFirst), 'PACKAGE_DIR [--wsl-payload] [--interrupt-first]');
const root = fs.realpathSync(process.argv[2]);
const launcher = await import(
  pathToFileURL(path.join(root, wsl ? 'autograde/wsl-launcher.mjs' : 'autograde/linux-launcher.mjs'))
);
const bundle = wsl ? launcher.loadWslBundle(root) : launcher.loadLinuxBundle(root);
assert.equal(fs.realpathSync(process.execPath), path.join(root, bundle.manifest.node));
// No change to the shipped OS detector. On this isolated Linux host the real
// WSLg check must fail. Only the session API gets the Xvfb display descriptor.
if (wsl) assert.throws(() => launcher.inspectWslEnvironment(), {code:'wsl_missing'});
const environment = {gui:'x11', uid:process.getuid(), distribution:'ubuntu-x11-qa'};
const ready = wsl ? launcher.preflightWsl(bundle, {environment}) : launcher.preflightLinux(bundle);
const runSession = (bundle, options) => wsl
  ? launcher.runWslSession(bundle, { ...options, environment })
  : launcher.runLinuxSession(bundle, options);
assert.equal(ready.gui, 'x11');
assert.equal(
  JSON.parse(fs.readFileSync(path.join(bundle.source, 'extensions/autograde/package.json'), 'utf8')).version,
  ready.extensionVersion
);
const base = fs.mkdtempSync('/tmp/ag-pair-');
const current = path.join(base, 'current');
const saved = path.join(base, 'outside.txt');
const home = fs.mkdtempSync('/tmp/ag-original-');
const canary = 'synthetic-only';
fs.writeFileSync(path.join(home, '.bash_history'), canary, { flag: 'wx' });
fs.writeFileSync(path.join(home, '.bashrc'), 'echo reused > "$HOME/old-shell"\n', { flag: 'wx' });
const inherited = {
  ...process.env,
  HOME: home,
  SHELL: '/bin/bash',
  GITHUB_TOKEN: canary,
  PYTHONSTARTUP: path.join(home, 'init.py')
};
const events = [];
const emit = (event) => console.log(JSON.stringify(event));

async function waitFor(probe, description, deadline = 30000) {
  const end = Date.now() + deadline;
  do {
    const result = await probe();
    if (result) return result;
    await sleep(200);
  } while (Date.now() < end);
  throw new Error('Not ready: ' + description);
}

async function workbench(assertLive) {
  const portFile = path.join(current, 'r/user-data/DevToolsActivePort');
  const endpoint = await waitFor(
    async () => {
      assertLive();
      if (!fs.existsSync(portFile)) return;
      const port = fs.readFileSync(portFile, 'utf8').split('\n')[0];
      if (!/^\d{1,5}$/.test(port)) return;
      const origin = 'http://127.0.0.1:' + port;
      const pages = await fetch(origin + '/json/list', { signal: AbortSignal.timeout(3500) })
        .then((r) => r.json())
        .catch(() => []);
      const target = pages.find(
        (p) =>
          p.type === 'page' && p.url.startsWith('vscode-file:') && /\/workbench(?:-dev)?\.html(?:$|[?#])/.test(p.url)
      );
      if (!target) return;
      const url = new URL(target.webSocketDebuggerUrl);
      assert.equal(url.origin, 'ws://127.0.0.1:' + port);
      return url;
    },
    'workbench target',
    90000
  );
  const socket = new WebSocket(endpoint);
  await once(socket, 'open', { signal: AbortSignal.timeout(5000) });
  let id = 0;
  async function command(method, params = {}) {
    const signal = AbortSignal.timeout(6000);
    const reply = once(socket, 'message', { signal });
    socket.send(JSON.stringify({ id: ++id, method, params }));
    let [message] = await reply;
    while (JSON.parse(message.data).id !== id) [message] = await once(socket, 'message', { signal });
    const row = JSON.parse(message.data);
    assert.ok(!row.error && !row.result?.exceptionDetails, 'Workbench request failed: ' + method);
    return row.result;
  }
  const evaluate = async (expression) =>
    (await command('Runtime.evaluate', { expression, returnByValue: true })).result.value;
  const key = async (key, code, number, modifiers = 0) => {
    for (const type of ['rawKeyDown', 'keyUp'])
      await command('Input.dispatchKeyEvent', {
        type,
        key,
        code,
        windowsVirtualKeyCode: number,
        nativeVirtualKeyCode: number,
        modifiers
      });
  };
  return { command, evaluate, key, close: () => socket.close() };
}

async function terminal(ui, env, seat) {
  const visible = await waitFor(
    () =>
      ui.evaluate(
        "document.querySelector('.monaco-workbench .part.editor') && document.title.includes('Autograde IDE')"
      ),
    'editor'
  );
  assert.ok(visible);
  await ui.command('Page.bringToFront');
  await waitFor(() => ui.evaluate("!!document.querySelector('[aria-label*=Autograde]')"), 'Autograde view');
  // The only open folder is the scratch workspace created inside the test
  // container. Never trust the parent folder or reuse a user profile.
  assert.equal(env.AUTOGRADE_LEARNER_WORKSPACE, path.join(current, 'workspace'));
  assert.deepEqual(fs.readdirSync(env.AUTOGRADE_LEARNER_WORKSPACE), []);
  let requested = false;
  await waitFor(async () => {
    const status = await ui.evaluate(`(() => {
      const text = document.body.innerText;
      const trust = [...document.querySelectorAll('.monaco-button')].find(b => b.textContent.includes('Trust Folder'));
      if (trust && text.includes('Creating a terminal process')) { trust.click(); return 'starting'; }
      if (!document.querySelector('.xterm-helper-textarea')) return 'closed';
      return text.replace(/\\s+/g,'').includes('/current/workspace$') ? 'ready' : 'starting';
    })()`);
    // New Terminal creates *another* shell if we repeat it before X11 has
    // drawn the first textarea. Never leave an unobserved shell running.
    if (status === 'closed' && !requested) {
      await ui.evaluate("document.activeElement?.blur()");
      await ui.key('~', 'Backquote', 192, 10);
      requested = true;
    }
    return status === 'ready';
  }, 'Bash prompt');
  await waitFor(() => ui.evaluate("document.body.innerText.includes('Autograde 학습 홈')"), 'built-in Autograde view');
  const evidence = path.join(base, 'terminal-' + seat);
  const line =
    'printf "%s\\n" "$HOME" "$TMPDIR" "$XDG_CONFIG_HOME" "$GITHUB_TOKEN" "$PYTHONSTARTUP" "$HISTFILE" "$PWD" "$BASHPID" > ' +
    evidence + ' && exit\r';
  // Focus and submit to the one xterm in a single renderer task. A delayed
  // notification could otherwise redirect Enter after a separate CDP insert.
  assert.equal(fs.existsSync(evidence), false);
  await waitFor(() => ui.evaluate(`(() => {
    const fields = document.querySelectorAll('.xterm-helper-textarea');
    if (fields.length !== 1) return false;
    const field = fields[0];
    field.focus();
    if (document.activeElement !== field) return false;
    field.dispatchEvent(new InputEvent('input', {
      inputType: 'insertText', data: ${JSON.stringify(line)}, bubbles: true
    }));
    return true;
  })()`), 'terminal focus ' + seat);
  await waitFor(() => fs.existsSync(evidence) && fs.statSync(evidence).size, 'terminal command ' + seat, 18000);
  const [actualHome, tmp, config, token, startup, history, cwd, pid] = fs.readFileSync(evidence, 'utf8').split('\n');
  assert.match(pid, /^[1-9][0-9]*$/);
  assert.equal(actualHome, env.HOME);
  assert.equal(tmp, env.TMPDIR);
  assert.equal(config, env.XDG_CONFIG_HOME);
  assert.equal(cwd, env.AUTOGRADE_LEARNER_WORKSPACE);
  assert.equal(token, '');
  assert.equal(startup, '');
  assert.ok(history.startsWith(actualHome + '/'));
  assert.equal(fs.existsSync(path.join(actualHome, 'old-shell')), false);
  assert.equal(fs.existsSync(path.join(home, 'old-shell')), false);
  fs.unlinkSync(evidence);
  await waitFor(() => !fs.existsSync('/proc/' + pid) &&
    ui.evaluate("!document.querySelector('.xterm-helper-textarea')"), 'terminal exit');
}

const keys = ['HOME', 'TMPDIR', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME'];
let previous;
let interruptedBinding;

// Only the local, post-authentication part of the bundled extension is exercised
// here. There are no accounts, API credentials or network requests in this check.
async function exerciseBinding(env, seat) {
  const { SharedLearningSession, SHARED_AUTH_USED } = await import(
    pathToFileURL(path.join(bundle.source, 'extensions/autograde/out/sharedLearningSession.js'))
  );
  const marker = path.join(current, SHARED_AUTH_USED);
  const read = () => SharedLearningSession.fromEnvironment('Autograde IDE', env);
  assert.equal(fs.existsSync(marker), false);
  const session = await read();
  assert.ok(session && !session.authenticationUsed);
  assert.equal(session.cleanupMode, 'on_exit');
  assert.deepEqual(fs.readdirSync(env.AUTOGRADE_LEARNER_MATERIALS), []);
  if (seat === 2) {
    assert.notEqual(session.id, interruptedBinding.id);
    for (const old of [interruptedBinding.workspace, interruptedBinding.materials]) {
      assert.equal(fs.existsSync(old), false);
    }
    // A stale in-memory extension handle cannot write into a later session.
    await assert.rejects(interruptedBinding.assertWorkspacePath(interruptedBinding.workspace));
  }
  const key = seat === 1 ? '990001' : '990002';
  await session.markAuthenticated(key);
  const reopened = await read();
  assert.equal(reopened.authenticationUsed, true);
  assert.equal(reopened.studentKey, key);
  assert.throws(() => reopened.assertCanAuthenticate());
  assert.equal(fs.statSync(marker).mode & 0o777, 0o600);
  await reopened.assertMaterialsDirectory();
  await reopened.assertWorkspacePath(reopened.workspace);
  for (const dir of [reopened.workspace, reopened.materials]) {
    assert.deepEqual(fs.readdirSync(dir), []);
    fs.writeFileSync(path.join(dir, 'seat.txt'), canary, { flag: 'wx' });
  }
  if (seat === 1) {
    interruptedBinding = reopened;
    await assert.rejects(
      runSession(bundle, {
        runtimeBase: base,
        inherited,
        start() { throw new Error('Unexpected second launch'); }
      }),
      /Another shared IDE session is active/
    );
    await reopened.assertMaterialsDirectory();
  }
}

function interruptEditor(child, env) {
  const marker = JSON.parse(fs.readFileSync(path.join(current, '.autograde-session.json'), 'utf8'));
  assert.equal(marker.phase, 'running');
  assert.equal(marker.launcherPid, process.pid);
  assert.equal(marker.sessionId, env.AUTOGRADE_SESSION_ID);
  assert.equal(marker.root, current);
  assert.equal(marker.idePid, child.pid);
  assert.equal(child.spawnfile, bundle.executable);
  assert.equal(child.exitCode, null);
  assert.equal(child.signalCode, null);
  // Use the ChildProcess we spawned, never a PID read from the environment.
  assert.equal(child.kill('SIGKILL'), true);
}

async function session(seat) {
  let child,
    env,
    result,
    failure,
    done = false;
  const stop = runSession(bundle, {
    runtimeBase: base,
    inherited,
    report: (e) => events.push(e.event),
    start(file, args, opts) {
      assert.ok(args.includes('--use-inmemory-secretstorage'), 'No shared desktop credential store');
      env = opts.env;
      child = spawn(
        file,
        [...args, '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0'],
        opts
      );
      return child;
    }
  })
    .then((exit) => { result = exit; })
    .catch((error) => {
      failure = error;
    })
    .finally(() => {
      done = true;
    });
  let ui;
  try {
    ui = await workbench(() => {
      if (failure) throw failure;
      assert.ok(!done, 'IDE exited before opening');
    });
    for (const key of keys) {
      assert.ok(env[key].startsWith(current + '/'));
      assert.equal(fs.statSync(env[key]).mode & 0o777, 0o700);
      if (previous) {
        assert.notEqual(env[key], previous[key]);
        assert.equal(fs.existsSync(previous[key]), false);
      }
    }
    if (previous) {
      assert.throws(() => fs.writeFileSync(previous.HISTFILE, canary, { flag: 'wx' }), { code: 'ENOENT' });
      assert.equal(fs.readFileSync(saved, 'utf8'), canary);
    }
    const probes = [
      env.HOME,
      env.TMPDIR,
      env.XDG_CONFIG_HOME,
      env.AUTOGRADE_LEARNER_WORKSPACE,
      env.AUTOGRADE_LEARNER_MATERIALS,
      env.VSCODE_PORTABLE
    ];
    for (const folder of probes) assert.equal(fs.existsSync(path.join(folder, 'seat-a.txt')), false);
    await terminal(ui, env, seat);
    if (interruptFirst) await exerciseBinding(env, seat);
    if (!previous) {
      fs.writeFileSync(saved, canary, { flag: 'wx' });
      for (const folder of probes) fs.writeFileSync(path.join(folder, 'seat-a.txt'), canary, { flag: 'wx' });
    }
    previous = env;
    emit({
      event: 'seat-ready',
      seat,
      version: ready.extensionVersion,
      gui: ready.gui,
      sandbox: ready.sandbox,
      terminal: true
    });
    if (interruptFirst && seat === 1) {
      interruptEditor(child, env);
      await stop;
      if (failure) throw failure;
      assert.equal(result.signal, 'SIGKILL');
      assert.equal(child.signalCode, 'SIGKILL');
    }
  } finally {
    ui?.close();
    if (child?.exitCode === null && child.signalCode === null) child.kill('SIGTERM');
    const timer = setTimeout(() => {
      if (child?.exitCode === null && child.signalCode === null) child.kill('SIGKILL');
    }, 5000).unref();
    try {
      await stop;
    } finally {
      clearTimeout(timer);
    }
    if (failure) throw failure;
    assert.equal(fs.existsSync(current), false);
    emit({ event: 'session-cleaned', seat });
  }
}
await session(1);
await session(2);
assert.deepEqual(events, ['ide-started', 'session-cleaned', 'ide-started', 'session-cleaned']);
assert.equal(fs.readFileSync(path.join(home, '.bash_history'), 'utf8'), canary);
assert.deepEqual(fs.readdirSync(home).sort(), ['.bash_history', '.bashrc']);
assert.equal(fs.readFileSync(saved, 'utf8'), canary);
fs.unlinkSync(saved);
fs.rmdirSync(base);
fs.unlinkSync(path.join(home, '.bash_history'));
fs.unlinkSync(path.join(home, '.bashrc'));
fs.rmdirSync(home);
emit({
  event: 'rotation-verified', seats: 2, lateHistoryWrite: 'rejected', outsideFile: 'preserved',
  ...(wsl ? {payload:'wsl2', display:'ubuntu-x11', wslg:false} : {}),
  ...(interruptFirst ? {
    firstEditorExit: 'SIGKILL', localStudentBindings: 2, staleBinding: 'rejected', concurrentLaunch: 'blocked'
  } : {})
});
