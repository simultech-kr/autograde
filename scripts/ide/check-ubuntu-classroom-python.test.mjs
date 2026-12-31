import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { checkBundledPython, practiceDigests, practiceFiles } from './check-ubuntu-classroom.mjs';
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
  for (const version of ['0.5.34', '0.5.36', '0.5.38', '0.5.40', '0.5.41', '0.5.42']) {
    assert.deepEqual(practiceDigests(version), practiceDigests('0.5.34'));
    assert.equal(checksPracticeExamples(version), true);
  }
  for (const version of ['0.5.25', '0.5.35', '0.5.37', '0.5.39', '0.5.43', '0.5.42-local', '0.5.41-local', '0.5.340', '0.5.40-local', '0.5.38-local', '0.6.0', ['0.5.33'], undefined]) {
    assert.throws(() => practiceDigests(version), /Unreviewed/);
    assert.throws(() => checksPracticeExamples(version), /Unreviewed/);
  }
});

test('the IDE candidate keeps all four reviewed Python digests and excludes the VSIX preview', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(source, 'package.json')));
  const lock = JSON.parse(fs.readFileSync(path.join(source, 'package-lock.json')));
  assert.equal(pkg.version, '0.5.42');
  assert.equal(lock.version, pkg.version);
  assert.equal(lock.packages[''].version, pkg.version);
  const pins = practiceFiles(pkg.version);
  assert.deepEqual(Object.keys(pins).sort(), [
    'out/localPractice.js', 'out/practiceExamples.js', 'resources/local-practice-worker.mjs',
    'resources/local-python/runtime.json',
  ]);
  assert.deepEqual(pins, practiceFiles('0.5.38'));
  assert.throws(() => practiceFiles('0.5.39'), /Unreviewed/);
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
  for (const name of Object.keys(practiceFiles(manifest.extensionVersion))) {
    const file = path.join(extension, name);
    const bytes = fs.readFileSync(file);
    fs.unlinkSync(file);
    assert.equal((await checkBundledPython(root)).code, 'python_missing', 'missing ' + name);
    fs.writeFileSync(file, Buffer.concat([bytes, Buffer.from(' ')]));
    assert.equal((await checkBundledPython(root)).code, 'python_bundle_invalid', 'changed ' + name);
    fs.writeFileSync(file, bytes);
  }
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
