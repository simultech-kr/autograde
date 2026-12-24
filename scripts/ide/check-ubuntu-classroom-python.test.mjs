import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { checkBundledPython, practiceDigests } from './check-ubuntu-classroom.mjs';
import { checksPracticeExamples } from './check-linux-practice.cjs';

const source = fileURLToPath(new URL('../../extensions/vscode/', import.meta.url));

test('the installer keeps the reviewed 0.5.26 runner separate from practice examples', () => {
  const legacy = practiceDigests('0.5.26');
  for (let patch = 26; patch <= 33; patch++) {
    const version = '0.5.' + patch;
    assert.deepEqual(legacy, practiceDigests(version));
    assert.equal(checksPracticeExamples(version), false);
  }
  assert.equal(legacy.examples, undefined);
  assert.notEqual(legacy.runner, practiceDigests('0.5.34').runner);
  assert.match(practiceDigests('0.5.34').examples, /^[a-f0-9]{64}$/);
  assert.deepEqual(practiceDigests('0.5.36'), practiceDigests('0.5.34'));
  for (const version of ['0.5.34', '0.5.36']) assert.equal(checksPracticeExamples(version), true);
  for (const version of ['0.5.25', '0.5.35', '0.5.37', '0.5.340', '0.5.36-local', '0.6.0', ['0.5.33'], undefined]) {
    assert.throws(() => practiceDigests(version), /Unreviewed/);
    assert.throws(() => checksPracticeExamples(version), /Unreviewed/);
  }
});

function fixture(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ag-ubuntu-python-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const extension = path.join(root, 'editor/app/extensions/autograde');
  fs.mkdirSync(path.join(extension, 'out'), { recursive: true });
  const pkg = JSON.parse(fs.readFileSync(path.join(source, 'package.json')));
  fs.writeFileSync(path.join(extension, 'package.json'), JSON.stringify(pkg));
  const manifest = { platform: 'linux', editorRoot: 'editor/app', extensionVersion: pkg.version };
  fs.writeFileSync(path.join(root, 'linux-package.json'), JSON.stringify(manifest));
  return { root, manifest, extension };
}

test('missing files, mixed extension versions and changed runners cannot silently use a host Python', async t => {
  const { root, manifest, extension } = fixture(t);
  assert.equal((await checkBundledPython(root)).code, 'python_missing');
  const marker = path.join(root, 'unexpected');
  fs.writeFileSync(path.join(extension, 'out/localPractice.js'),
    "require('node:fs').writeFileSync(" + JSON.stringify(marker) + ", 'unexpected');");
  assert.equal((await checkBundledPython(root)).code, 'python_bundle_invalid');
  assert.ok(!fs.existsSync(marker));
  fs.writeFileSync(path.join(root, 'linux-package.json'), JSON.stringify({ ...manifest, extensionVersion: '0.0.0' }));
  assert.equal((await checkBundledPython(root)).code, 'python_bundle_mismatch');
});

test('the packaged practice code actually executes WASI and rejects damaged standard library files', {
  skip: !fs.existsSync(path.join(source, 'out/localPractice.js')) && 'Compile the VS Code extension first',
}, async t => {
  const { root, manifest, extension } = fixture(t);
  fs.copyFileSync(path.join(source, 'out/localPractice.js'), path.join(extension, 'out/localPractice.js'));
  const exampleFile = path.join(extension, 'out/practiceExamples.js');
  fs.copyFileSync(path.join(source, 'out/practiceExamples.js'), exampleFile);
  fs.cpSync(path.join(source, 'resources'), path.join(extension, 'resources'), { recursive: true });
  const result = await checkBundledPython(root);
  assert.ok(result.ok, result.code);
  assert.ok(result.detail.includes(manifest.extensionVersion));
  assert.match(result.detail, /21 → 결과 42/);
  assert.match(result.detail, /31 → 500/);
  const marker = path.join(root, 'replaced');
  fs.writeFileSync(exampleFile, "require('node:fs').writeFileSync(" + JSON.stringify(marker) + ", 'changed')");
  assert.equal((await checkBundledPython(root)).code, 'python_bundle_invalid');
  assert.ok(!fs.existsSync(marker));
  fs.copyFileSync(path.join(source, 'out/practiceExamples.js'), exampleFile);
  fs.writeFileSync(path.join(extension, 'resources/local-python/python312.zip'), 'truncated');
  const corrupted = await checkBundledPython(root);
  assert.equal(corrupted.code, 'python_bundle_invalid');
  assert.ok(!JSON.stringify(corrupted).includes(root));
});
