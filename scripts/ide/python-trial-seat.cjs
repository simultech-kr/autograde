// Only invoked by check-python-linux-trial.py inside a networkless QA container.
// Never emit URLs, claims, headers or response payloads to diagnostic logs.
const assert = require('node:assert/strict');
const { once } = require('node:events');
const fs = require('node:fs');
const http = require('node:http');
const https = require('node:https');
const path = require('node:path');
const { spawn } = require('node:child_process');
const lines = require('node:readline').createInterface({ input: process.stdin })[Symbol.asyncIterator]();
const version = process.argv[2];
const pkg = path.join(process.env.HOME, '.local/share/autograde-ide', version);
const node = path.join(pkg, 'runtime/bin/node');
const installer = path.join(process.env.HOME, 'trial', 'install-python-demo.sh');
let phase = 'local TLS';

function publish(request) {
  process.stdout.write('AG_SEAT ' + JSON.stringify(request) + '\n');
}

async function rpc(request) {
  publish(request);
  const line = await lines.next();
  if (line.done) throw new Error('trial ended');
  return JSON.parse(line.value);
}

async function run(command, args, data = '', expected = 0) {
  const child = spawn(command, args, { stdio: ['pipe', 'pipe', 'pipe'], timeout: 350000 });
  let out = '', err = '';
  child.stdout.setEncoding('utf8').on('data', text => { out += text; });
  child.stderr.setEncoding('utf8').on('data', text => { err += text; });
  child.stdin.end(data);
  const [code] = await once(child, 'close');
  if (code !== expected) {
    if (phase.startsWith('install')) {
      const tags = (out + err).match(/\b[a-z_]+(?:failed|missing|mismatch|invalid|timeout|untrusted|unreachable)\b/g);
      publish({ failure: 'install', phase, code, tags: tags ?? [],
        opened: out.includes('workbench-ready'), cleaned: out.includes('session-cleaned'),
        installed: out.includes('IDE 설치 완료'), desktop: err.includes('메뉴 등록') });
    }
    throw new Error('step failed');
  }
  return out;
}

async function installSeat() {
  const hits = [];
  let misrouted = false;
  const health = https.createServer({
    cert: fs.readFileSync('/qa/test.pem'), key: fs.readFileSync('/qa/test.key'),
  }, (req, res) => {
    hits.push(req.url);
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify(req.url === '/app/healthz'
      ? { ok: true, service: 'autograde-instructor-web', contract_version: '1' }
      : req.url === '/v1/healthz' && !misrouted
        ? { status: 'ok', service: 'autograde-ide-api', contract_version: '1' }
        : { status: 'ready' }));
  });
  health.listen(0, '127.0.0.1');
  await once(health, 'listening');
  try {
    const origin = 'https://127.0.0.1:' + health.address().port;
    assert.equal(fs.existsSync(pkg), false);
    for (const args of [[], ['--check-classroom']]) {
      phase = args.length ? 'install recheck' : 'install fresh';
      console.error('Ubuntu QA start:', phase);
      hits.length = 0;
      const out = await run('/bin/bash', [installer, ...args,
        '--portal-url', origin, '--api-url', origin]);
      assert.deepEqual(hits.sort(), ['/app/healthz', '/readyz', '/v1/healthz']);
      assert.ok(out.includes('3/3 정상') && out.includes('31 → 500') && out.includes('21 → 결과 42'));
      if (!args.length) {
        const events = out.split('\n').filter(line => line.startsWith('{')).map(line => JSON.parse(line));
        assert.deepEqual(events.map(e => e.event), ['ready', 'workbench-ready', 'session-cleaned', 'desktop-installed']);
        assert.equal(events[0].platform, 'linux-desktop');
        assert.equal(events[0].lifetime, 'shared');
        assert.equal(events[0].noSandbox, false);
        assert.equal(events[0].extensionVersion, version);
        assert.equal(events[0].gui, 'x11');
        assert.equal(events[1].gui, 'x11');
        assert.equal(events[1].version, version);
        const shortcut = path.join(process.env.HOME, '.local/share/applications/autograde-ide.desktop');
        assert.deepEqual(events[3].files, [shortcut]);
        assert.equal(events[3].package, pkg);
        assert.ok(fs.readFileSync(shortcut, 'utf8').includes(path.join(pkg, 'bin/autograde-ide')));
      }
      console.error('Ubuntu QA passed:', phase);
    }
    phase = 'install strict settings';
    hits.length = 0;
    const recheck = [installer, '--check-classroom', '--portal-url', origin, '--api-url', origin];
    const strict = await run('/bin/bash', [...recheck, '--verify-settings'], '', 2);
    assert.ok(strict.includes('settings_mismatch') && !strict.includes('3/3 정상'));
    assert.deepEqual(hits, []);
    phase = 'install misrouted API';
    misrouted = true;
    const trouble = await run('/bin/bash', recheck, '', 2);
    assert.ok(trouble.includes('invalid_response') && trouble.includes('/v1/healthz') && trouble.includes('2/3 정상'));
    assert.deepEqual(hits.sort(), ['/app/healthz', '/readyz', '/v1/healthz']);
    console.error('Ubuntu QA passed: mismatched settings and misrouted IDE endpoint rejected');
  } finally { health.close(); }
  phase = 'installed extension';
  console.error('Ubuntu QA start:', phase);
  await run(node, ['/qa/scripts/ide/check-linux-python-ux.cjs', pkg]);
  const manifest = JSON.parse(fs.readFileSync(path.join(pkg, 'linux-package.json')));
  const exe = path.join(pkg, manifest.executable);
  await run('/usr/bin/env', ['ELECTRON_RUN_AS_NODE=1', exe, '/qa/scripts/ide/check-linux-practice.cjs', pkg]);
}

async function exercise() {
  await installSeat();
  console.error('Ubuntu QA passed:', phase);
  phase = 'synthetic class';
  const { port, assignment, claim } = await rpc({ ready: true });
  // Use the same loopback origin in both namespaces. Only this process owns
  // the stdin pipe. The host fixes the target to its disposable classroom.
  let queue = Promise.resolve();
  const api = http.createServer((req, res) => {
    queue = queue.then(async () => {
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      const reply = await rpc({ method: req.method, path: req.url, headers: req.headers,
        body: Buffer.concat(chunks).toString('base64') });
      res.writeHead(reply.status, reply.headers);
      res.end(Buffer.from(reply.body, 'base64'));
    }).catch(() => res.destroy());
  });
  api.listen(port, '127.0.0.1');
  await once(api, 'listening');
  try {
    const ext = path.join(pkg, 'editor/app/extensions/autograde');
    const report = await run(node, ['/qa/scripts/ide/check-python-workshop.cjs', ext],
      JSON.stringify({ origin: 'http://127.0.0.1:' + port, claim, assignment }));
    await queue;
    publish({ result: JSON.parse(report) });
  } finally { api.close(); }
}

exercise().then(() => process.stdin.destroy(), e => {
  publish({ failure: 'assertion', phase, line: Number(e.stack?.match(/python-trial-seat\.cjs:(\d+)/)?.[1] || 0) });
  process.exit(1);
});
