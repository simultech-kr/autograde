import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { build, bundleSeatCheck } from './package-windows-classroom-check.mjs';

const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const entry = fileURLToPath(new URL('./windows-classroom-entry.mjs', import.meta.url));
const cli = fileURLToPath(new URL('./package-windows-classroom-check.mjs', import.meta.url));
const checks = 'scripts/ide/check-windows-classroom.mjs';

function temp(t) {
  const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'windows-seat-kit-')));
  t.after(() => fs.rmSync(tmp, { recursive: true, force: true }));
  return tmp;
}
function run(cwd, file, ...args) {
  const p = spawnSync(process.execPath, ['--use-system-ca', file, ...args], {
    cwd, encoding: 'utf8', timeout: 15_000, windowsHide: true,
  });
  assert.equal(p.error, undefined);
  assert.equal(p.stderr, '');
  return { status: p.status, result: JSON.parse(p.stdout) };
}
const kitCheck = (pathToKit, ...args) => run(os.tmpdir(), path.join(pathToKit, 'Check.mjs'), ...args, '--json');

function sources(tmp) {
  const src = path.join(tmp, 'sources');
  build(src);
  fs.copyFileSync(entry, path.join(src, 'scripts/ide/windows-classroom-entry.mjs'));
  for (const file of ['Start-Windows.cmd', 'Start-WSL.sh', 'Pick-IDE.ps1', 'windows-field-results.html']) {
    fs.copyFileSync(new URL(file, import.meta.url), path.join(src, 'scripts/ide', file));
  }
  return src;
}

test('standalone folder works from a different CWD and needs only bundled Node for verification', t => {
  const tmp = temp(t), out = path.join(tmp, '교육 자료 #1');
  const { result, status } = run(tmp, cli, '--output', out);
  assert.equal(status, 0);
  assert.equal(result.production_approved, false);
  const moved = path.join(tmp, '새 경로 #2');
  fs.renameSync(out, moved);
  const verified = kitCheck(moved, '--verify-only');
  assert.equal(verified.status, 0);
  assert.equal(verified.result.code, 'kit_verified');
  assert.equal(verified.result.scope, 'kit');
  assert.equal(verified.result.extension, result.extension);
  assert.equal(verified.result.checks, undefined);
  assert.equal(kitCheck(moved).result.code, 'usage');
  assert.equal(kitCheck(moved, '--verify-only', '--api-url', 'invalid').status, 1);
  const read = name => fs.readFileSync(path.join(moved, name));
  assert.equal(JSON.parse(read('manifest.json')).revision, 'R10.49.104');
  assert.match(read('README.md').toString(), /R10\.49\.104/);
  assert.match(read('README.md').toString(), /60점 → 100점 → 60점/);
  assert.match(read('RESULTS.html').toString(), /autograde\.ide-seat\.v3/);
  assert.match(read('README.md').toString(), /승인된 모의 시험.*서버 저장 확인 전에는 중단하지 마세요/);
  assert.match(read('Start-Windows.cmd').toString(), /"standalone"=="embedded"/);
  assert.ok(read('Pick-IDE.ps1').subarray(0, 3).equals(Buffer.from([239,187,191])));
  assert.doesNotMatch(read('Start-Windows.cmd').toString(), /Bypass|(?<!\r)\n/i);
  assert.doesNotMatch(read('RESULTS.html').toString(), /@@[A-Z]+@@/);
  assert.equal(kitCheck(moved, '--guide').result.code, 'usage');
  assert.equal(result.entry_sha256, digest(read('Check.mjs')));
  assert.equal(result.sums_sha256, digest(read('SHA256SUMS')));
  const names = fs.readdirSync(moved, { recursive: true })
    .filter(file => fs.lstatSync(path.join(moved, file)).isFile())
    .map(file => file.split(path.sep).join('/')).sort();
  assert.equal(names.length, 23);
  assert.ok(names.includes('ide/code-oss/institution-endpoint.mjs'));
  assert.equal(names.length, result.files);
  const sums = names.filter(name => name !== 'SHA256SUMS').map(name => digest(read(name)) + '  ' + name + '\n');
  assert.equal(read('SHA256SUMS').toString(), sums.join(''));
  assert.match(read('README.md').toString(), /& "\$pkg\\runtime\\node\.exe" --use-system-ca \.\\Check\.mjs/);
  assert.match(read('README.md').toString(), /"\$pkg\/runtime\/bin\/node" --use-system-ca \.\/Check\.mjs/);
  assert.throws(() => build(moved));
  assert.equal(kitCheck(moved, '--verify-only').status, 0);
});

test('builder copies only reviewed modules and reference data, strips settings, never includes session data', t => {
  const tmp = temp(t), src = sources(tmp);
  const pkg = path.join(src, 'extensions/vscode/package.json');
  fs.writeFileSync(pkg, JSON.stringify({ ...JSON.parse(fs.readFileSync(pkg)), testOnly: 'sensitive-sample' }));
  fs.writeFileSync(path.join(src, '.env'), 'sensitive-sample');
  fs.writeFileSync(path.join(src, 'ide/code-oss/runtime-settings.json'), 'sensitive-sample');
  fs.writeFileSync(path.join(src, 'scripts/ide/session.txt'), 'sensitive-sample');
  const a = path.join(tmp, 'a'), b = path.join(tmp, 'b');
  const receipt = build(a, src);
  for (const name of fs.readdirSync(src, { recursive: true }).filter(name => /\.(mjs|cmd|ps1|sh|html)$/.test(name))) {
    const file = path.join(src, name);
    fs.writeFileSync(file, fs.readFileSync(file, 'utf8').replace(/\r?\n/g, '\r\n'));
  }
  assert.deepEqual(receipt, build(b, src));
  fs.rmSync(src, { recursive: true });
  for (const item of fs.readdirSync(a, { recursive: true })) {
    const f = path.join(a, item);
    if (!fs.lstatSync(f).isFile()) continue;
    assert.deepEqual(fs.readFileSync(f), fs.readFileSync(path.join(b, item)));
    const text = fs.readFileSync(f, 'utf8');
    assert.ok(!text.includes(tmp) && !text.includes('sensitive-sample'));
    assert.doesNotMatch(text, /https?:\/\/\w+|PRIVATE KEY/);
  }
  assert.equal(kitCheck(a, '--verify-only').status, 0);
});

test('standalone diagnosis rejects the VSIX-only preview and unknown IDE versions', t => {
  const tmp = temp(t), src = sources(tmp);
  const file = path.join(src, 'extensions/vscode/package.json');
  const pkg = JSON.parse(fs.readFileSync(file));
  for (const version of ['0.5.39', '0.5.43']) {
    fs.writeFileSync(file, JSON.stringify({...pkg, version}));
    const destination = path.join(tmp, version);
    assert.throws(() => build(destination, src), /Diagnostic imports/);
    assert.equal(fs.existsSync(destination), false);
  }
});

test('0.5.41 WSL and field checks reproduce only the original pinned bytes', t => {
  const tmp = temp(t), src = sources(tmp);
  for (const [embedded, pin] of [
    [false, '8eb9447a565544261d67f34e8abbd8971c041c43b6aaf91ccb05ff08f17603c8'],
    [true, '1a565b950dfaf3e722ccce886371f569d9d54a1af81fce4045f9325df557d490'],
  ]) {
    const out = path.join(tmp, embedded ? 'wsl' : 'field');
    const receipt = build(out, src, {embedded, expectedVersion:'0.5.41', archive0541:true});
    assert.equal(receipt.extension, '0.5.41');
    assert.equal(receipt.sums_sha256, pin);
    assert.equal(kitCheck(out, '--verify-only').status, 0);
    assert.equal(digest(fs.readFileSync(path.join(out, 'scripts/ide/check-ubuntu-classroom.mjs'))),
      '18e59bbe458f42ed1432db794d43d75bb1e24e622c72c5abebe04518588d7846');
  }
  const bad = path.join(tmp, 'changed');
  assert.throws(() => build(bad, src, {expectedVersion:'0.5.42', archive0541:true}), /versions differ/);
  fs.appendFileSync(path.join(src, 'scripts/ide/check-ubuntu-classroom.mjs'), '\n// changed\n');
  assert.throws(() => build(bad, src, {archive0541:true}), /Unrecognized classroom diagnostic/);
  assert.ok(!fs.existsSync(bad));
});

test('modified or missing files fail before the seat probe or any connection', t => {
  const out = path.join(temp(t), 'check');
  build(out);
  for (const name of [checks, 'extensions/vscode/scripts/local-practice-assets.mjs', 'RESULTS.html',
    'Start-WSL.sh', 'Start-Windows.cmd', 'Pick-IDE.ps1', 'scripts/ide/windows-field-model.mjs',
    'ide/code-oss/shared-session.mjs', 'ide/code-oss/institution-endpoint.mjs', 'manifest.json', 'SHA256SUMS', 'README.md']) {
    const file = path.join(out, name), bytes = fs.readFileSync(file);
    if (name === 'README.md') fs.unlinkSync(file);
    else fs.appendFileSync(file, '\nthrow new Error("unexpected");\n');
    const { status, result } = kitCheck(out, '--api-url', 'hidden', '--portal-url', 'hidden');
    assert.equal(status, 1);
    assert.equal(result.code, 'kit_integrity');
    assert.ok(!JSON.stringify(result).includes('hidden'));
    assert.ok(!JSON.stringify(result).includes(out));
    fs.writeFileSync(file, bytes);
  }
  assert.equal(kitCheck(out, '--verify-only').status, 0);
});

test('the matching field kit is portable inside both IDE releases and fails closed on a stale version', t => {
  const root = temp(t);
  const {version} = JSON.parse(fs.readFileSync(new URL('../../extensions/vscode/package.json', import.meta.url)));
  const receipts = [];
  for (const platform of ['win32','linux']) {
    const payload = path.join(root, platform, '실습 IDE & 설치');
    const folder = path.join(payload, 'windows-check');
    assert.throws(() => bundleSeatCheck(payload, {platform, extensionVersion:'0.0.0'}), /versions differ/);
    assert.ok(!fs.existsSync(folder));
    receipts.push(bundleSeatCheck(payload, {platform, extensionVersion:version}));
    assert.equal(kitCheck(folder, '--verify-only').result.extension, version);
    assert.match(fs.readFileSync(path.join(folder,'Start-Windows.cmd'),'utf8'), /"embedded"=="embedded"/);
    assert.match(fs.readFileSync(path.join(folder,'Start-WSL.sh'),'utf8'), /embedded = embedded/);
    assert.throws(() => bundleSeatCheck(payload, {platform, extensionVersion:version}), /new output/);
  }
  assert.deepEqual(receipts[0], receipts[1]);
});

test('stale pins, an unreviewed import and linked reference inputs fail with no partial kit', t => {
  const tmp = temp(t), src = sources(tmp), output = path.join(tmp, 'candidate');
  for (const name of [checks, 'extensions/vscode/resources/local-practice-worker.mjs']) {
    const file = path.join(src, name), bytes = fs.readFileSync(file);
    fs.appendFileSync(file, name === checks ? '\nimport "./missing.mjs";\n' : '\n// changed worker\n');
    assert.throws(() => build(output, src), /imports or Python/);
    assert.ok(!fs.existsSync(output));
    fs.writeFileSync(file, bytes);
  }
  const ref = path.join(src, 'ide/code-oss/windows/check-python.mjs');
  fs.linkSync(ref, path.join(src, 'alias'));
  assert.throws(() => build(output, src), /Invalid diagnostic input/);
  assert.ok(!fs.existsSync(output));
});
