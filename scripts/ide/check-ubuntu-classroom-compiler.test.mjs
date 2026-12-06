import assert from 'node:assert/strict';
import { accessSync, constants } from 'node:fs';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { checkCompiler } from './check-ubuntu-classroom.mjs';

async function setup(t) {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'autograde-readiness-test-'));
  t.after(() => fs.rm(root, {recursive: true, force: true}));
  const compilerDir = path.join(root, 'system tools'), tempRoot = path.join(root, 'private builds');
  await fs.mkdir(compilerDir);
  await fs.mkdir(tempRoot);
  return {
    options: {compilerDir, tempRoot, compileTimeoutMs: 2000, runTimeoutMs: 1500},
    tool: (name, body) => fs.writeFile(path.join(compilerDir, name), '#!/bin/sh\nset -eu\n' + body + '\n', {mode: 0o700}),
    clean: async () => assert.deepEqual(await fs.readdir(tempRoot), []),
  };
}

function makeProgram(body) {
  return "cat > probe <<'PROBE'\n#!/bin/sh\n" + body + "\nPROBE\nchmod 700 probe";
}
const posix = {skip: process.platform === 'win32'};

test('each missing language identifies its own installation action', async t => {
  const fixture = await setup(t);
  for (const [language, tool] of [['c','gcc'],['cpp','g++']]) {
    const result = await checkCompiler(language, fixture.options);
    assert.equal(result.code, 'compiler_missing');
    assert.equal(result.ok, false);
    assert.ok(result.action.includes(tool));
  }
  await fixture.clean();
});

test('falls back to clang++ and verifies the selected standard and program output', posix, async t => {
  const f = await setup(t);
  await f.tool('clang++', '[ "$1" = "-std=c++17" ]\n' + makeProgram("printf '42\\n'"));
  const result = await checkCompiler('cpp', f.options);
  assert.ok(result.ok, result.detail);
  assert.match(result.detail, /clang\+\+/);
  await f.clean();
});

test('compile failure reports toolchain troubleshooting and preserves the sibling language result', posix, async t => {
  const f = await setup(t);
  await f.tool('cc', makeProgram("printf '42\\n'"));
  await f.tool('c++', "echo 'fatal error: standard header not found' >&2; exit 1");
  const [c, cpp] = await Promise.all(['c','cpp'].map(language => checkCompiler(language, f.options)));
  assert.equal(c.ok, true);
  assert.equal(cpp.code, 'compile_failed');
  assert.match(cpp.action, /헤더/);
  await f.clean();
});

for (const [language, diagnostic, expected] of [
  ['c', 'fatal error: stdio.h: No such file or directory', 'standard_header_missing'],
  ['cpp', "fatal error: 'iostream' file not found", 'standard_header_missing'],
  ['cpp', 'fatal error: optional: No such file or directory', 'standard_header_missing'],
  ['c', "collect2: fatal error: cannot find 'ld'", 'linker_missing'],
  ['cpp', "clang++: error: unable to execute command: Executable \"ld\" doesn't exist!", 'linker_missing'],
  ['cpp', '/usr/bin/ld: cannot find -lstdc++: No such file or directory', 'link_failed'],
  ['c', 'ld.lld: error: cannot open Scrt1.o: No such file or directory', 'link_failed'],
  ['c', 'Fatal error: cannot create output: No space left on device', 'compile_no_space'],
]) {
  test('classifies ' + diagnostic + ' without disclosing compiler paths', posix, async t => {
    const f = await setup(t);
    await f.tool(language === 'c' ? 'cc' : 'c++', "cat >&2 <<'DIAGNOSTIC'\n/private-example/student-source: " + diagnostic + "\nDIAGNOSTIC\nexit 1");
    const result = await checkCompiler(language, f.options);
    assert.equal(result.code, expected);
    assert.doesNotMatch(result.detail + result.action, /private-example|student-source/);
    await f.clean();
  });
}

for (const [description, program, expected] of [
  ['wrong output', makeProgram("printf '41\\n'"), 'output_mismatch'],
  ['compile timeout', '/bin/sleep 10', 'compile_timeout'],
  ['run timeout', makeProgram('/bin/sleep 10'), 'run_timeout'],
  ['missing output executable', 'exit 0', 'run_failed'],
]) {
  test('returns a distinct cause and cleans generated files for ' + description, {...posix, timeout: 5000}, async t => {
    const f = await setup(t);
    await f.tool('cc', program);
    if (expected === 'compile_timeout') f.options.compileTimeoutMs = 150;
    if (expected === 'run_timeout') f.options.runTimeoutMs = 150;
    const result = await checkCompiler('c', f.options);
    assert.equal(result.ok, false);
    assert.equal(result.code, expected);
    assert.ok(result.action.length > 0);
    await f.clean();
  });
}

test('an unavailable scratch directory is actionable and does not run the probe', posix, async t => {
  const f = await setup(t);
  await f.tool('cc', 'exit 42');
  const result = await checkCompiler('c', {...f.options, tempRoot: path.join(f.options.tempRoot, 'missing')});
  assert.equal(result.code, 'workspace_failed');
  await f.clean();
});

for (const [language, candidates] of [['c',['cc','clang','gcc']],['cpp',['c++','clang++','g++']]]) {
  const available = process.platform === 'linux' && candidates.some(name => {
    try { accessSync('/usr/bin/' + name, constants.X_OK); return true; }
    catch { return false; }
  });
  test('compiles, runs and cleans the fixed example with the real Linux ' + language + ' toolchain',
    {skip: !available && 'Requires the corresponding system compiler on Linux'}, async t => {
      const f = await setup(t);
      const result = await checkCompiler(language, {tempRoot: f.options.tempRoot});
      assert.ok(result.ok, JSON.stringify(result));
      await f.clean();
    });
}
