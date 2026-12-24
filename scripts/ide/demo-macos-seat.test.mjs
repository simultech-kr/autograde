import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import test from 'node:test';
import { superviseDemo } from './demo-macos-seat.mjs';

async function run({code = 0, signal = null, shutdown = false, start = true, clean = true, fail = false}) {
  const owner = new EventEmitter();
  let output = '';
  owner.stdout = {write: value => { output += value; }};
  const launcher = {async runMacSession(_bundle, {report}) {
    if (start) report({event:'ide-started'});
    if (shutdown) owner.emit('SIGTERM');
    if (fail) throw new Error('no confirmation');
    if (clean) report({event:'session-cleaned'});
    return {code, signal};
  }};
  try {
    const status = await superviseDemo({launcher}, owner);
    return [status, output];
  } finally {
    assert.equal(owner.listenerCount('SIGTERM'), 0);
  }
}

test('normal close or forwarded TERM is accepted only after cleanup', async () => {
  for (const options of [{}, {shutdown:true}, {code:1, signal:'SIGTERM', shutdown:true}]) {
    assert.deepEqual(await run(options), [0, 'started\n']);
    assert.deepEqual(await run({...options, clean:false}), [1, 'started\n']);
  }
});

test('an interrupted IDE reports cleanup and does not masquerade as a successful exit', async () => {
  for (const options of [{code:23}, {code:1, signal:'SIGKILL', shutdown:true},
    {code:1, signal:'SIGTERM'}, {code:1, signal:'SIGSEGV'}, {code:1, signal:'SIGABRT'}]) {
    assert.deepEqual(await run(options), [32, 'started\ninterrupted-cleaned\n']);
    assert.deepEqual(await run({...options, clean:false}), [1, 'started\n']);
  }
});

test('an unstarted IDE and supervisor errors are never marked as cleaned', async () => {
  assert.deepEqual(await run({start:false}), [1, '']);
  await assert.rejects(run({fail:true}), /no confirmation/);
});
