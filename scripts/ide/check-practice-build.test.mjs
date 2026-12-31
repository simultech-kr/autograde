// Included in both Windows build paths after extension compilation.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import test from 'node:test';
import { practiceFiles } from './check-ubuntu-classroom.mjs';

const extension = new URL('../../extensions/vscode/', import.meta.url);
const digest = value => createHash('sha256').update(value).digest('hex');

test('classroom checker is pinned to this build of the Python extension', () => {
  const pkg = JSON.parse(fs.readFileSync(new URL('package.json', extension)));
  const pins = practiceFiles(pkg.version);
  assert.equal(pkg.autogradePythonManifestSha256, pins['resources/local-python/runtime.json']);
  for (const [name, sha] of Object.entries(pins)) {
    const location = new URL(name, extension);
    assert.ok(fs.lstatSync(location, {throwIfNoEntry:false})?.isFile(), name + ' is missing; compile the extension first');
    const file = fs.readFileSync(location);
    const actual = name.startsWith('out/') ? Buffer.from(file.toString('latin1').replaceAll('\r\n', '\n'), 'latin1') : file;
    assert.equal(digest(actual), sha, name + ' must be reviewed before packaging');
  }
});
