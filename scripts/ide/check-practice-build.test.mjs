// Included in both Windows build paths after extension compilation.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import test from 'node:test';
import { practiceFiles } from './check-ubuntu-classroom.mjs';

const extension = new URL('../../extensions/vscode/', import.meta.url);
const compiled = fs.existsSync(new URL('out/localPractice.js', extension));
const digest = value => createHash('sha256').update(value).digest('hex');

test('classroom checker is pinned to this build of the Python extension', {
  skip: !compiled && 'Requires the compiled VS Code extension',
}, () => {
  const pkg = JSON.parse(fs.readFileSync(new URL('package.json', extension)));
  const pins = practiceFiles(pkg.version);
  assert.equal(pkg.autogradePythonManifestSha256, pins['resources/local-python/runtime.json']);
  for (const [name, sha] of Object.entries(pins)) {
    const file = fs.readFileSync(new URL(name, extension));
    const actual = name.startsWith('out/') ? file.toString('utf8').replaceAll('\r\n', '\n') : file;
    assert.equal(digest(actual), sha, name + ' must be reviewed before packaging');
  }
});
