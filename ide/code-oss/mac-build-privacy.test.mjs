import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import {tmpdir} from 'node:os';
import {pathToFileURL} from 'node:url';
import {protectMacBuild} from './mac-build-privacy.mjs';

function fixture(t) {
  const parent = fs.mkdtempSync(path.join(tmpdir(), 'autograde-privacy-'));
  t.after(() => fs.rmSync(parent, {recursive: true, force: true}));
  const root = path.join(parent, 'Example.app/Contents/Resources/editor/app');
  const source = path.join(parent, 'private checkout');
  fs.mkdirSync(source);
  fs.mkdirSync(path.join(root, 'out'), {recursive: true});
  const file = path.join(root, 'out/a.js');
  const marker = '//# sourceURL=' + pathToFileURL(path.join(source, 'src/a.js')).href;
  return {root, source, file, marker};
}
const unix = {skip: process.platform === 'win32'};

test('only a terminal sourceURL matching the staged JS module is removed', unix, t => {
  const {root, source, file, marker} = fixture(t);
  fs.writeFileSync(file, 'const s = "file:///public/file";\n' + marker);
  assert.deepEqual(protectMacBuild(root, source), {
    removedSourceUrls: 1, strippedNativeFiles: 0, removedInlineMaps: 0, removedMapBytes: 0,
  });
  assert.equal(fs.readFileSync(file, 'utf8'), 'const s = "file:///public/file";\n');
  assert.equal(protectMacBuild(root, source).removedSourceUrls, 0);
});

test('trim only a matching compiler footer and retain original UTF-8 code bytes', unix, t => {
  const {root, source, file} = fixture(t);
  const marker = '//# sourceMappingURL=data:application/json;base64,';
  const map = module => marker + Buffer.from(JSON.stringify({
    version: 3, sources: [source + '/src/' + module], sourcesContent: ['private'], mappings: 'AA',
  })).toString('base64') + '\n';
  const code = 'console.log("수업");\n';
  for (const bad of [map('b.ts'), map('a.ts') + 'code();', marker + '#', map('a.ts') + map('a.ts')]) {
    fs.writeFileSync(file, code + bad);
    assert.throws(() => protectMacBuild(root, source), /source map/);
    assert.equal(fs.readFileSync(file, 'utf8'), code + bad);
  }
  fs.writeFileSync(file, code + map('a.ts'));
  const counts = protectMacBuild(root, source);
  assert.equal(counts.removedInlineMaps, 1);
  assert.equal(counts.removedMapBytes, map('a.ts').length);
  assert.deepEqual(fs.readFileSync(file), Buffer.from(code));
  assert.equal(protectMacBuild(root, source).removedInlineMaps, 0);
});

test('unrecognized build paths or JS strings block publication without rewriting code', unix, t => {
  const {root, source, file, marker} = fixture(t);
  for (const bytes of [JSON.stringify(source + '/secret'), 'code\n' + marker + '\nmore code',
    'code\n' + marker.replace('src/a.js', 'src/b.js')]) {
    fs.writeFileSync(file, bytes);
    assert.throws(() => protectMacBuild(root, source), /Local build path/);
    assert.equal(fs.readFileSync(file, 'utf8'), bytes);
  }
});

test('never write through links to the checkout', unix, t => {
  const {root, source, file, marker} = fixture(t);
  const original = path.join(source, 'module.js');
  fs.writeFileSync(original, 'keep\n' + marker);
  fs.symlinkSync(original, file);
  assert.equal(protectMacBuild(root, source).removedSourceUrls, 0);
  fs.unlinkSync(file);
  fs.linkSync(original, file);
  assert.throws(() => protectMacBuild(root, source), /independent/);
  assert.throws(() => protectMacBuild(source, source), /staged/);
  assert.equal(fs.readFileSync(original, 'utf8'), 'keep\n' + marker);
});
