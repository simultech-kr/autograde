import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { once } from 'node:events';
import fs from 'node:fs';
import https from 'node:https';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { checkService } from './check-ubuntu-classroom.mjs';

function classroomCertificates(t) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'ag-seat-tls-'));
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const write = (name, content) => fs.writeFileSync(path.join(directory, name), content);
  const read = name => fs.readFileSync(path.join(directory, name));
  const openssl = (...args) => execFileSync('openssl', args, { cwd: directory, stdio: 'pipe' });
  write('ca.cnf', [
    '[req]', 'distinguished_name=dn', 'x509_extensions=root', '[dn]', '[root]',
    'basicConstraints=critical,CA:TRUE', 'keyUsage=critical,keyCertSign,cRLSign',
    '[ca]', 'default_ca=authority', '[authority]', 'database=index', 'serial=serial', 'new_certs_dir=.',
    'certificate=ca.pem', 'private_key=ca.key', 'default_md=sha256', 'default_days=2',
    'policy=policy', 'unique_subject=no', '[policy]', 'commonName=supplied',
    '[leaf]', 'basicConstraints=CA:FALSE', 'extendedKeyUsage=serverAuth', 'subjectAltName=IP:127.0.0.1',
    '[other]', 'subjectAltName=DNS:another.example.invalid',
  ].join('\n') + '\n');
  write('index', '');
  write('serial', '01\n');
  openssl('req', '-new', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-config', 'ca.cnf',
    '-subj', '/CN=Classroom Test CA', '-keyout', 'ca.key', '-out', 'ca.pem');
  openssl('req', '-new', '-newkey', 'rsa:2048', '-nodes', '-config', 'ca.cnf',
    '-subj', '/CN=Test service', '-keyout', 'leaf.key', '-out', 'leaf.csr');
  for (const [name, extensions, validity] of [
    ['valid', 'leaf', []], ['other', 'other', []],
    ['expired', 'leaf', ['-startdate', '200101000000Z', '-enddate', '210101000000Z']],
  ]) {
    openssl('ca', '-batch', '-config', 'ca.cnf', '-extensions', extensions, ...validity, '-notext',
      '-in', 'leaf.csr', '-out', name + '.pem');
  }
  return { ca: read('ca.pem'), key: read('leaf.key'), valid: read('valid.pem'),
    other: read('other.pem'), expired: read('expired.pem') };
}

async function serve(t, key, cert, handle) {
  const server = https.createServer({ key, cert }, handle);
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => {
    server.closeAllConnections();
    return new Promise(resolve => server.close(resolve));
  });
  return 'https://127.0.0.1:' + server.address().port;
}

test('classroom HTTPS probes on loopback', async t => {
  const keys = classroomCertificates(t);
  const opts = { ca: keys.ca };
  await t.test('uses the exact public portal and API contracts without cookies or logins', async t => {
    const requests = [];
    const url = await serve(t, keys.key, keys.valid, (request, response) => {
      requests.push([request.method, request.url, request.headers.authorization, request.headers.cookie]);
      response.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' }).end(JSON.stringify(
        request.url === '/app/healthz' ? { ok: true, service: 'autograde-instructor-web', contract_version: '1' }
          : { status: 'ready' }));
    });
    assert.equal((await checkService('portal', url + '/', opts)).ok, true);
    assert.equal((await checkService('api', url, opts)).ok, true);
    assert.deepEqual(requests, [['GET', '/app/healthz', undefined, undefined], ['GET', '/readyz', undefined, undefined]]);
  });
  await t.test('classifies wrong ports, login redirects, authorization gates and unavailable services', async t => {
    let hits = 0, status = 302;
    const url = await serve(t, keys.key, keys.valid, (_request, res) => {
      hits++;
      res.writeHead(status, { Location: '/login?secret=do-not-echo' }).end('private response body');
    });
    for (const [responseStatus, code] of [[302, 'redirect'], [403, 'unauthorized'], [404, 'not_found'],
         [503, 'service_unavailable'], [500, 'http_error']]) {
      status = responseStatus;
      const result = await checkService('api', url, opts);
      assert.equal(result.code, code);
      assert.match(result.detail, new RegExp(String(status)));
      assert.doesNotMatch(JSON.stringify(result), /do-not-echo|private response body/);
    }
    assert.equal(hits, 5);
  });
  await t.test('rejects a different service, an HTML login page, malformed JSON and oversized bodies', async t => {
    let reply;
    const url = await serve(t, keys.key, keys.valid, (_request, res) => reply(res));
    for (const [kind, contentType, body] of [
      ['portal', 'application/json', '{"ok":true,"service":"other","contract_version":"1"}'],
      ['api', 'application/json', '{"status":"not_ready"}'], ['api', 'application/json', '{'],
      ['api', 'text/html', '<html>Login</html>'], ['api', 'application/json', ' '.repeat(9000) + '{"status":"ready"}'],
    ]) {
      reply = res => { res.writeHead(200, { 'Content-Type': contentType }); res.write(body); res.end(); };
      assert.equal((await checkService(kind, url, opts)).code, 'invalid_response');
    }
  });
  await t.test('enforces the total time budget even if a response stalls after sending headers', async t => {
    const url = await serve(t, keys.key, keys.valid, (_req, res) => {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.write('{');
    });
    assert.equal((await checkService('portal', url, { ...opts, timeoutMs: 160 })).code, 'timeout');
  });
  await t.test('distinguishes expired, hostname-mismatched and untrusted certificates', async t => {
    const respond = (_req, res) => res.end();
    const expired = await serve(t, keys.key, keys.expired, respond);
    assert.equal((await checkService('api', expired, opts)).code, 'tls_expired');
    const wrongName = await serve(t, keys.key, keys.other, respond);
    assert.equal((await checkService('api', wrongName, opts)).code, 'tls_name_mismatch');
    const valid = await serve(t, keys.key, keys.valid, respond);
    assert.equal((await checkService('api', valid)).code, 'tls_untrusted');
  });
});

test('invalid origins fail without printing supplied data or connecting', async () => {
  for (const url of [null, 'http://localhost', 'https://me:do-not-echo@example.com', 'https://localhost/path',
    'https://localhost/?ticket=do-not-echo', 'https://localhost#fragment', 'https://localhost\\@example.com']) {
    const result = await checkService('api', url);
    assert.equal(result.code, 'invalid_url');
    assert.equal(result.target, undefined);
    assert.doesNotMatch(JSON.stringify(result), /do-not-echo|\/path|fragment/);
  }
});

test('a stopped local service reports connection refusal', async () => {
  const listener = net.createServer().listen(0, '127.0.0.1');
  await once(listener, 'listening');
  const { port } = listener.address();
  await new Promise(resolve => listener.close(resolve));
  assert.equal((await checkService('api', 'https://127.0.0.1:' + port)).code, 'connection_refused');
});
