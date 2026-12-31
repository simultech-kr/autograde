import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import fs from 'node:fs';
import https from 'node:https';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { printReport, services } from './check-macos-classroom.mjs';

const check = fileURLToPath(new URL('./check-macos-classroom.command', import.meta.url));
const macOS = process.platform === 'darwin' && process.getuid?.() !== 0;
function scratch(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ag-mac-test-'));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  return dir;
}
function cli(args, extra = {}) {
  return spawnSync('/bin/bash', [check, ...args], {
    encoding: 'utf8', timeout: 90_000, env: {...process.env, ...extra},
  });
}

test('offline by default, never forward credentials, paths or partial targets', async () => {
  assert.deepEqual(await services('', ''), []);
  for (const invalid of ['http://127.0.0.1', 'https://student:private@localhost',
    'https://localhost/student', 'https://localhost?student', 'https://localhost:0', '']) {
    const rows = await services(invalid, 'https://127.0.0.1');
    const lines = [];
    assert.equal(rows.length, 1);
    assert.equal(printReport(rows, s => lines.push(s)), 2);
    assert.match(lines.join(' '), /기관 주소/);
    assert.doesNotMatch(lines.join(' '), /student|private|localhost|127\.0/);
  }
});

test('loopback HTTPS health is opt-in, anonymous and fails closed', async t => {
  const dir = scratch(t);
  fs.writeFileSync(path.join(dir, 'tls.cnf'), [
    '[req]', 'distinguished_name=dn', 'x509_extensions=ext', '[dn]', '[ext]',
    'basicConstraints=critical,CA:TRUE', 'subjectAltName=IP:127.0.0.1', '',
  ].join('\n'));
  execFileSync('openssl', ['req', '-new', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
    '-config', 'tls.cnf', '-subj', '/CN=Seat test', '-out', 'test.crt', '-keyout', 'test.key'],
    {cwd: dir, stdio: 'pipe'});
  const cert = fs.readFileSync(path.join(dir, 'test.crt'));
  const calls = [];
  let redirect = false;
  let portalOnly = false;
  const server = https.createServer({cert, key: fs.readFileSync(path.join(dir, 'test.key'))}, (req, res) => {
    calls.push([req.method, req.url, req.headers.cookie, req.headers.authorization]);
    if (redirect && req.url === '/readyz') {
      res.writeHead(302, {Location: '/private'}).end('private data');
      return;
    }
    const body = req.url === '/readyz' ? {status: 'ready', info: 'private'}
      : req.url === '/v1/healthz' && !portalOnly ? {status: 'ok', service: 'autograde-ide-api', contract_version: '1'}
      : {ok: true, service: 'autograde-instructor-web', contract_version: '1'};
    res.writeHead(200, {'content-type': 'application/json'}).end(JSON.stringify(body));
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => { server.closeAllConnections(); server.close(); });
  const url = 'https://127.0.0.1:' + server.address().port;
  const defaults = { 'autograde.studentPortalBaseUrl': url + '/', 'autograde.serviceBaseUrl': url };
  assert.ok((await services(url, url)).every(([, result]) => result.code === 'tls_untrusted'));
  assert.deepEqual(await services('', '', {ca: cert, defaults}), []);
  assert.equal((await services(url, url + '/private', {ca: cert, defaults})).length, 1);
  assert.ok((await services(url, url, {ca: cert, defaults: {}}))
    .every(([, result]) => result.code === 'settings_mismatch'));
  assert.equal(calls.length, 0);
  const rows = await services(url, url, {ca: cert, defaults});
  const expected = ['/app/healthz', '/readyz', '/v1/healthz'].map(route => ['GET', route, undefined, undefined]);
  assert.deepEqual(calls.splice(0).sort(), expected);
  assert.doesNotMatch(JSON.stringify(rows), /127\.0|private/);
  const lines = [];
  const pass = {ok: true, detail: '정상'};
  assert.equal(printReport([['학생 IDE', pass], ['Python', pass], ...rows], s => lines.push(s)), 0);
  assert.match(lines.join(' '), /5\/5 정상/);
  portalOnly = true;
  const misrouted = await services(url, url, {ca: cert, defaults});
  assert.deepEqual(calls.splice(0).sort(), expected);
  assert.deepEqual(misrouted.map(([, result]) => result.code), ['ok', 'invalid_response']);
  assert.equal(printReport(misrouted, s => lines.push(s)), 2);
  assert.match(lines.join(' '), /\/v1\/healthz/);
  portalOnly = false;
  const mismatch = await services(url, url, {ca: cert, defaults: {...defaults, 'autograde.serviceBaseUrl': 'https://api.invalid'}});
  assert.deepEqual(mismatch.map(([, result]) => result.code), ['ok', 'settings_mismatch']);
  assert.deepEqual(calls.splice(0), [expected[0]]);
  redirect = true;
  assert.equal(printReport(await services(url, url, {ca: cert}), s => lines.push(s)), 2);
  assert.match(lines.join(' '), /HTTP 302/);
  assert.doesNotMatch(lines.join(' '), /127\.0|private/);
  assert.deepEqual(calls.sort(), expected);
});

test('native wrapper refuses unverified apps and hides command-line secrets', {skip: !macOS}, t => {
  const dir = scratch(t);
  const wrongApp = path.join(dir, 'private.app');
  fs.mkdirSync(wrongApp);
  const bogus = '0'.repeat(64);
  for (const [args, code] of [
    [['--portal-url', 'https://student:private@localhost'], 1],
    [['--expected-cdhash', 'bad'], 1],
    [['--expected-cdhash', bogus, '--app', wrongApp], 2],
    [['--app', wrongApp, '--app', wrongApp], 1],
  ]) {
    const result = cli(args);
    assert.equal(result.status, code);
    assert.doesNotMatch(result.stdout + result.stderr, /student|private|localhost/);
  }
});

const app = process.env.AUTOGRADE_TEST_MAC_APP;
const hash = process.env.AUTOGRADE_TEST_MAC_CDHASH;
test('approved app runs the Python probe in its Electron only after pinning',
  {skip: !macOS || !app || !hash}, t => {
    const dir = scratch(t);
    const marker = path.join(dir, 'keep');
    fs.writeFileSync(marker, 'unchanged');
    const options = ['--app', app, '--expected-cdhash'];
    const blocked = cli([...options, '0'.repeat(64)]);
    assert.equal(blocked.status, 2);
    assert.match(blocked.stderr, /해시/);
    assert.doesNotMatch(blocked.stdout, /Python/);
    const allowed = cli([...options, hash], {
      AUTOGRADE_SESSION_ROOT: dir, HOME: dir, NODE_OPTIONS: '--require=/must-not-load/private.js',
    });
    assert.equal(allowed.status, 0, allowed.stderr + allowed.stdout);
    assert.match(allowed.stdout, /로컬 전용/);
    assert.match(allowed.stdout, /Electron · 입력 21 → 결과 42/);
    assert.match(allowed.stdout, /3\/3 정상/);
    assert.doesNotMatch(allowed.stdout + allowed.stderr, /private|https:|\/Users\//);
    const mismatch = cli([...options, hash, '--portal-url', 'https://127.0.0.1:1', '--api-url', 'https://127.0.0.1:2']);
    assert.equal(mismatch.status, 2, mismatch.stderr + mismatch.stdout);
    assert.match(mismatch.stdout, /3\/5 정상/);
    assert.match(mismatch.stdout, /기관 서버 설정/);
    assert.match(mismatch.stdout, /autograde\.studentPortalBaseUrl/);
    assert.match(mismatch.stdout, /autograde\.serviceBaseUrl/);
    assert.doesNotMatch(mismatch.stdout + mismatch.stderr, /127\.0|https:|\/Users\//);
    assert.deepEqual(fs.readdirSync(dir), ['keep']);
    assert.equal(fs.readFileSync(marker, 'utf8'), 'unchanged');
  });
