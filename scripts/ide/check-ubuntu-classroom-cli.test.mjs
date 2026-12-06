import assert from 'node:assert/strict';
import { execFile, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import fs from 'node:fs';
import https from 'node:https';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const run = promisify(execFile);
const checker = fileURLToPath(new URL('./check-ubuntu-classroom.mjs', import.meta.url));

test('seat CLI reads package addresses, reports all four checks, and overrides only the requested service', async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ag-seat-cli-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const cert = path.join(dir, 'test.crt');
  const key = path.join(dir, 'test.key');
  const config = path.join(dir, 'tls.cnf');
  fs.writeFileSync(config, '[req]\ndistinguished_name=dn\nx509_extensions=ext\n[dn]\n[ext]\nsubjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:TRUE\n');
  execFileSync('openssl', ['req', '-new', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2',
    '-config', config, '-subj', '/CN=Seat CLI test', '-out', cert, '-keyout', key], { stdio: 'pipe' });
  const requests = [];
  const server = https.createServer({ key: fs.readFileSync(key), cert: fs.readFileSync(cert) }, (req, res) => {
    requests.push(req.url);
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify(req.url === '/app/healthz'
      ? { ok: true, service: 'autograde-instructor-web', contract_version: '1' }
      : { status: 'ready' }));
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => new Promise(resolve => server.close(resolve)));
  const url = 'https://127.0.0.1:' + server.address().port;
  const profileDir = path.join(dir, 'autograde');
  fs.mkdirSync(profileDir);
  const profile = path.join(profileDir, 'runtime-settings.json');
  const settings = JSON.stringify({ 'autograde.studentPortalBaseUrl': url, 'autograde.serviceBaseUrl': url });
  fs.writeFileSync(profile, settings);

  // A regular file cannot hold temporary build directories. Both compiler attempts
  // must report failure while the unrelated HTTPS results are still displayed.
  const env = { ...process.env, NODE_EXTRA_CA_CERTS: cert, TMPDIR: profile };
  async function needsAttention(...args) {
    let output;
    await assert.rejects(run(process.execPath, [checker, dir, ...args], { env, timeout: 15000 }), error => {
      output = error.stdout;
      return error.code === 2;
    });
    return output;
  }

  const defaults = await needsAttention();
  assert.deepEqual(requests.sort(), ['/app/healthz', '/readyz']);
  assert.match(defaults, /\[정상\] 학생 포털/);
  assert.match(defaults, /\[정상\] 채점 API/);
  assert.match(defaults, /\[확인 필요\] C17/);
  assert.match(defaults, /\[확인 필요\] C\+\+17/);
  assert.match(defaults, /확인 필요 \(2\/4 정상\)/);

  requests.length = 0;
  const override = await needsAttention('--api-url', 'http://wrong.example.invalid');
  assert.deepEqual(requests, ['/app/healthz']);
  assert.match(override, /invalid_url/);
  assert.match(override, /확인 필요 \(1\/4 정상\)/);
  assert.equal(fs.readFileSync(profile, 'utf8'), settings);

  fs.unlinkSync(profile);
  requests.length = 0;
  const missing = await needsAttention('--api-url', url);
  assert.deepEqual(requests, ['/readyz']);
  assert.match(missing, /missing_url/);
  assert.match(missing, /\[정상\] 채점 API/);
});
