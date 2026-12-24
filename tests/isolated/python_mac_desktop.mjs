// Test-only adapter. Never add debugging options to a classroom launcher.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import fs from 'node:fs';
import {demoSeat} from '../../scripts/ide/demo-macos-seat.mjs';

const [base, resources, web, api] = process.argv.slice(2);
assert.match(base, /^\/private\/tmp\/agui-[\w-]+$/);
assert.equal(fs.realpathSync(base), base);
assert.deepEqual(fs.readdirSync(base), []);
const {launcher, bundle, options} = await demoSeat(resources, web, api);
// Keep confirmations inside the synthetic Electron window so the test can't
// send keystrokes to an unrelated native system dialog.
bundle.defaults['window.dialogStyle'] = 'custom';
bundle.defaults['files.simpleDialog.enable'] = true;
let editor;
process.once('SIGTERM', () => {
  if (editor && editor.exitCode === null && editor.signalCode === null) editor.kill('SIGTERM');
});
let cleaned = false;
await launcher.runMacSession(bundle, {
  ...options, runtimeBase: base,
  report({event}) { if (event === 'session-cleaned') cleaned = true; },
  start(executable, args, opts) {
    assert.equal(opts.env.VSCODE_DEV, undefined);
    assert.equal(opts.env.NODE_ENV, 'production');
    assert.equal(opts.env.VSCODE_PORTABLE, base + '/current/r');
    assert.equal(args.at(-1), base + '/current/workspace');
    assert.deepEqual(fs.readdirSync(args.at(-1)), []);
    editor = spawn(executable, [...args, '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0'], opts);
    return editor;
  },
});
assert.ok(cleaned && !fs.existsSync(base + '/current'));
