// Test adapter only. Use the packaged launcher and supervisor, but isolate
// the seat and trigger a fault only on the ChildProcess created right here.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';

const [entry, resources, web, api, seat] = process.argv.slice(2);
assert.equal(process.platform, 'darwin');
assert.match(seat, /^\/private\/tmp\/agi-[\w-]+\/s$/);
const home = path.dirname(seat);
assert.equal(home, process.env.HOME);
assert.equal(fs.realpathSync(seat), seat);
assert.ok(resources.startsWith(home + '/Library/Caches/info.cbchoi.autograde.class/'));
for (const dir of [seat, home]) {
  const stat = fs.statSync(dir);
  assert.equal(stat.uid, process.getuid());
  assert.equal(stat.mode & 0o077, 0);
}
assert.deepEqual(fs.readdirSync(seat), []);
const {demoSeat, superviseDemo} = await import(pathToFileURL(entry));
const demo = await demoSeat(resources, web, api);
assert.equal(demo.options.discoveryProfilePath, null);
const again = fs.existsSync(home + '/interrupted');
const trigger = home + '/interrupt';
const note = event => fs.appendFileSync(home + '/fixture.log', event + '\n', {mode:0o600});
note(again ? 'restart' : 'first');
if (again) {
  // Keep confirmations inside the throwaway workbench, never a system dialog.
  demo.bundle.defaults['window.dialogStyle'] = 'custom';
  demo.bundle.defaults['files.simpleDialog.enable'] = true;
  assert.ok(fs.existsSync(trigger));
} else assert.ok(!fs.existsSync(trigger));
let delivered = false, expectedClose = false;
demo.options.runtimeBase = seat;
demo.options.start = (executable, args, opts) => {
  assert.equal(executable, demo.bundle.executable);
  assert.equal(opts.env.VSCODE_PORTABLE, seat + '/current/r');
  assert.equal(opts.env.AUTOGRADE_DISCOVERY_PROFILE_PATH, undefined);
  assert.equal(args.at(-1), seat + '/current/workspace');
  assert.equal(opts.detached, true);
  // This disposable test HOME has no login keychain. Both test children use
  // Code-OSS's extension-test secret storage, without changing the OS or app.
  const testArgs = [...args, '--use-inmemory-secretstorage', '--use-mock-keychain'];
  if (again) testArgs.push('--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0');
  const own = spawn(executable, testArgs, opts);
  note('spawn');
  own.once('close', (code, signal) => {
    expectedClose = again ? code === 0 && signal === null : signal === 'SIGKILL';
    note(signal ? 'signaled' : code === 0 ? 'closed' : 'nonzero');
  });
  if (again) return own; // The student must use the IDE's end-session action.
  const watcher = setInterval(() => {
    if (!fs.existsSync(trigger)) return;
    clearInterval(watcher);
    if (!own.pid || own.signalCode !== null || own.exitCode !== null || own.killed) return note('not-live');
    // A session file can veto a signal. Its contents must never select a PID.
    let marker;
    try { marker = JSON.parse(fs.readFileSync(seat + '/current/.autograde-session.json')); }
    catch { return note('marker-missing'); }
    if (marker.root !== seat + '/current' || marker.launcherPid !== process.pid ||
        marker.idePid !== own.pid || marker.phase !== 'running') return note('marker-mismatch');
    delivered = own.kill('SIGKILL');
    note(delivered ? 'interrupted' : 'not-sent');
  }, 120);
  own.once('close', () => clearInterval(watcher));
  return own;
};
const result = await superviseDemo(demo).catch(error => { note('supervisor-error'); throw error; });
note(result === 32 ? 'cleanup-32' : result === 0 ? 'cleanup-0' : 'cleanup-failed');
assert.equal(delivered, !again);
assert.equal(expectedClose, true);
assert.equal(result, again ? 0 : 32);
assert.deepEqual(fs.readdirSync(seat), []);
fs.writeFileSync(home + (again ? '/stopped' : '/interrupted'), 'ok', {flag:'wx', mode:0o600});
process.exitCode = result;
