// Test-only adapter. Never add debugging options to a classroom launcher.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {X509Certificate} from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {demoSeat} from '../../scripts/ide/demo-macos-seat.mjs';

const [base, resources, web, api, mode = 'finish', ca] = process.argv.slice(2);
assert.ok(mode === 'finish' || mode === 'interrupt');
assert.ok(process.argv.length <= 8);
assert.match(base, /^\/private\/tmp\/agui-[\w-]+$/);
assert.equal(fs.realpathSync(base), base);
assert.deepEqual(fs.readdirSync(base), []);
const seat = fs.statSync(base);
assert.equal(seat.uid, process.getuid());
assert.equal(seat.mode & 0o077, 0);

async function installedSeat() {
  assert.equal(process.platform, 'darwin');
  assert.notEqual(web, api);
  for (const value of [web, api]) {
    assert.match(value, /^https:\/\/127\.0\.0\.1:[1-9]\d{3,4}$/);
    assert.equal(new URL(value).origin, value);
    assert.ok(Number(new URL(value).port) >= 1024);
  }
  // Only the public, short-lived classroom_https issuer is needed. Never
  // import it into the Mac keychain or accept an arbitrary certificate list.
  assert.equal(fs.realpathSync(ca), ca);
  assert.equal(path.basename(ca), 'ca.pem');
  const file = fs.statSync(ca);
  assert.ok(file.isFile() && file.nlink === 1 && file.uid === process.getuid() && file.size < 4096);
  const pem = fs.readFileSync(ca, 'utf8');
  const issuer = new X509Certificate(pem);
  assert.equal(issuer.subject, 'CN=Autograde synthetic class');
  assert.ok(issuer.ca && issuer.verify(issuer.publicKey));
  assert.equal(issuer.toString().trim(), pem.trim());
  const launcher = await import(pathToFileURL(path.join(resources, 'autograde/mac-launcher.mjs')));
  const bundle = launcher.loadMacBundle(resources);
  assert.equal(fs.realpathSync(process.execPath), path.join(bundle.resources, bundle.manifest.node));
  Object.assign(bundle.defaults, {
    'autograde.serviceBaseUrl': api, 'autograde.studentPortalBaseUrl': web,
    // The proxy layer would replace Node's additional trust roots with
    // system roots. This isolated run needs native fetch with TLS checks on.
    'http.fetchAdditionalSupport': false, 'http.electronFetch': false,
  });
  return {launcher, bundle, options: {discoveryProfilePath: null}};
}

const {launcher, bundle, options} = ca ? await installedSeat() : await demoSeat(resources, web, api);
// Keep confirmations inside the synthetic Electron window so the test can't
// send keystrokes to an unrelated native system dialog.
bundle.defaults['window.dialogStyle'] = 'custom';
bundle.defaults['files.simpleDialog.enable'] = true;
let editor, cancelled = false;
process.once('SIGTERM', () => {
  cancelled = true;
  if (editor && editor.exitCode === null && editor.signalCode === null) editor.kill('SIGTERM');
});
let cleaned = false, delivered = false;
const result = await launcher.runMacSession(bundle, {
  ...options, runtimeBase: base,
  report({event}) { if (event === 'session-cleaned') cleaned = true; },
  start(executable, args, opts) {
    assert.equal(opts.env.VSCODE_DEV, undefined);
    assert.equal(opts.env.NODE_ENV, 'production');
    assert.equal(opts.env.VSCODE_PORTABLE, base + '/current/r');
    assert.equal(args.at(-1), base + '/current/workspace');
    assert.deepEqual(fs.readdirSync(args.at(-1)), []);
    assert.equal(executable, bundle.executable);
    assert.equal(opts.detached, true);
    assert.equal(opts.env.AUTOGRADE_DISCOVERY_PROFILE_PATH, undefined);
    if (ca) opts.env = {...opts.env, NODE_EXTRA_CA_CERTS: ca, NODE_TLS_REJECT_UNAUTHORIZED: '1'};
    editor = spawn(executable, [...args, '--use-mock-keychain',
      '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0'], opts);
    if (mode === 'interrupt') {
      // Only the test parent owns the write end. A marker can veto sending
      // the signal but cannot specify a target process.
      process.stdin.once('data', command => {
        if (!command.equals(Buffer.from('!')) || !editor.pid || editor.killed ||
            editor.exitCode !== null || editor.signalCode !== null) return;
        let marker;
        try { marker = JSON.parse(fs.readFileSync(base + '/current/.autograde-session.json')); }
        catch { return; }
        if (marker.root !== base + '/current' || marker.launcherPid !== process.pid ||
            marker.idePid !== editor.pid || marker.phase !== 'running') return;
        delivered = editor.kill('SIGKILL');
      });
    }
    return editor;
  },
});
assert.ok(cleaned && !fs.existsSync(base + '/current'));
// Python has already raised the underlying failure. Don't report cancellation
// as an unexpected exit or let an interrupted verification count as success.
if (cancelled) process.exit(1);
assert.equal(delivered, mode === 'interrupt');
assert.equal(result.signal, delivered ? 'SIGKILL' : null);
if (!delivered) assert.equal(result.code, 0);
assert.deepEqual(fs.readdirSync(base), []);
