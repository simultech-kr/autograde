// Isolated QA guest only. No host network, input device or clipboard access.
// Never echo the claim, the server response or the complete workbench.
'use strict';
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const { once } = require('node:events');
const https = require('node:https');
const os = require('node:os');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { setTimeout: sleep } = require('node:timers/promises');

const wsl = process.argv[3] === '--wsl-payload';
assert.equal(process.argv.length, 3 + Number(wsl), 'PACKAGE_DIR [--wsl-payload]');
assert.equal(process.platform, 'linux');
assert.equal(process.arch, 'x64');
assert.equal(process.getuid(), 1000);
assert.ok(fs.existsSync('/.dockerenv') && Object.keys(os.networkInterfaces()).every(name => name === 'lo'),
  'Use the isolated QA container with --network=none');

const input = require('node:readline').createInterface({ input: process.stdin })[Symbol.asyncIterator]();
const { chromium } = require('/qa/playwright');
const dir = fs.realpathSync(process.argv[2]);
const root = fs.mkdtempSync('/tmp/agdesk-');
const workspace = path.join(root, 'current/workspace');
const materials = path.join(root, 'current/materials');
const sessionMarker = path.join(root, 'current/.autograde-session.json');
const authMarker = path.join(root, 'current/.autograde-auth-used');
const sessions = new Set();
const read = file => fs.readFileSync(file, 'utf8');
const solution = read('/qa/solution.py');
const draft = solution + '\n# work saved before lab interruption\n';
const tasks = [[60, 100, 60], [100], [100]];
const best = [[null, 60, 100], [null], [100]];
let step = 'initialization';
let saved;
let queue = Promise.resolve();
const emit = value => process.stdout.write('AG_SEAT ' + JSON.stringify(value) + '\n');
async function receive() {
  const line = await input.next();
  assert.ok(!line.done);
  return JSON.parse(line.value);
}
function rpc(data) {
  queue = queue.then(async () => { emit(data); return receive(); });
  return queue;
}
async function until(label, probe, ms = 50000) {
  step = label;
  const limit = Date.now() + ms;
  do {
    const result = await probe();
    if (result) return result;
    await sleep(220);
  } while (Date.now() < limit);
  throw Error('timeout');
}
async function visible(page, selector) {
  for (const frame of page.frames()) {
    const candidate = frame.locator(selector).first();
    try {
      if (await candidate.isVisible()) return candidate;
    } catch (error) {
      if (!frame.isDetached() && !/Execution context was destroyed/.test(error.message)) throw error;
    }
  }
}
async function click(page, selector) {
  const control = await until(selector, () => visible(page, selector));
  await control.evaluate(b => b.click());
}
const home = page => page.locator('.tab[role=tab]').filter({hasText: 'Autograde 학습 홈'}).first().click();
const entries = () => fs.readdirSync(workspace, {recursive: true}).filter(n => path.basename(n) === 'main.py')
  .map(n => path.join(workspace, n));

async function waitForPolling(seat, transition) {
  // Yield to the HTTPS relay between checks. The host observes the real IDE
  // responses and acknowledges a scope only after its coverage is complete.
  await until('classroom polling before ' + transition, async () =>
    (await rpc({seat, polling: transition})).ready === true, seat === 0 ? 32000 : 12000);
}

async function claim(page, seat) {
  step = 'trust';
  await page.locator('.monaco-workbench .part.editor').first().waitFor();
  await click(page, 'button[data-action=manageTrust]');
  assert.deepEqual(fs.readdirSync(workspace), []);
  await page.getByRole('button', {name: /^(Trust|신뢰)$/}).first().click();
  const modal = page.locator('.monaco-modal-editor-block');
  if (await modal.isVisible()) await modal.click({position: {x: 4, y: 4}});
  const box = await until('fresh claim input', () => visible(page, '#claim-code:enabled'));
  assert.equal(await box.inputValue(), '');
  if (wsl) {
    const home = box.locator('xpath=ancestor::main');
    assert.equal(await home.count(), 1);
    assert.equal(await home.getByRole('heading', {name: '교수자에게 내 IDE 창 공유', includeHidden: true}).count(), 0);
  }
  await box.fill((await rpc({claim: seat})).code);
  await click(page, 'form[data-form=claim] button[type=submit]');
  step = 'starter editor';
  const editor = page.locator('.monaco-editor[data-uri$="/main.py"]:visible').first();
  await editor.waitFor();
  const user = seat === 1 ? '990002' : '990001';
  assert.deepEqual(fs.readdirSync(workspace), [user]);
  assert.deepEqual(fs.readdirSync(materials), [user]);
  const binding = JSON.parse(read(authMarker));
  assert.equal(binding.authenticated, true);
  assert.equal(binding.studentKey, user);
  assert.match(binding.sessionId, /^[a-f0-9]{24}$/);
  assert.equal(binding.sessionId, JSON.parse(read(sessionMarker)).sessionId);
  assert.equal(sessions.has(binding.sessionId), false);
  sessions.add(binding.sessionId);
  const files = entries();
  assert.equal(files.length, 1);
  const entry = files[0];
  assert.equal(fs.realpathSync(entry), entry);
  assert.equal(read(entry), read('/qa/main.py'));
  if (seat !== 2) return entry;

  step = 'restore';
  const prompt = page.locator('.monaco-dialog-box:visible').filter({hasText: '이전 서버 작업 저장본'});
  await prompt.waitFor();
  assert.ok((await prompt.innerText()).includes('v' + saved[1]));
  await prompt.getByRole('button', {name: '서버 작업 저장본 복원', exact: true}).click();
  const choice = page.locator('.quick-input-widget .monaco-list-row:visible')
    .filter({hasText: '작업 저장 v' + saved[1] + ' '}).filter({hasText: saved[2]});
  await choice.waitFor();
  await waitForPolling(seat, 'restore');
  await choice.click();
  const restored = await until('confirmed working copy', () => {
    const other = entries().filter(n => n !== entry);
    return other.length === 1 && read(other[0]) === saved[3] && other[0];
  });
  assert.notEqual(path.dirname(restored), path.dirname(entry));
  assert.equal(read(entry), read('/qa/main.py'));
  await home(page);
  await until('selected restored folder', () => visible(page, 'aside [role=status]:has-text("마지막 복원 v' + saved[1] + '")'));
  return restored;
}

async function edit(page, file, text, save) {
  step = 'typing';
  await page.locator('.tab[role=tab]').filter({hasText:'main.py'}).first().click();
  const editor = page.locator('.monaco-editor[data-uri$="/main.py"]:visible').first();
  await editor.locator('.view-lines').click({position: {x: 45, y: 21}});
  await page.keyboard.press('Control+a');
  assert.ok(await page.evaluate(value => {
    const clipboardData = new DataTransfer();
    clipboardData.setData('text/plain', value);
    const paste = new ClipboardEvent('paste', {clipboardData, bubbles: true, cancelable: true});
    document.activeElement.dispatchEvent(paste);
    return paste.defaultPrevented;
  }, text));
  if (save) {
    await page.keyboard.press('Control+s');
    await until('file saved', () => read(file).trim() === text.trim());
  } else {
    assert.notEqual(read(file).trim(), text.trim());
  }
  await home(page);
}

async function submit(page, previous, expected, high) {
  await click(page, 'button[data-action=localPractice]');
  const choice = await until('public example', () => visible(page, '#practice-example:enabled'));
  assert.equal(await choice.locator('option').count(), 4);
  await choice.selectOption('2');
  assert.equal(await (await visible(page, '#stdin')).inputValue(), '31\n');
  await click(page, '#run:enabled');
  await until('local output', () => visible(page, '#comparison[data-match="' + (expected === 100) + '"]'));
  const actual = await visible(page, '#result pre:first-of-type');
  assert.equal(await actual.textContent(), expected === 100 ? '500\n' : '0\n');
  await home(page);
  await click(page, '[data-action=submit]:visible');
  step = 'submission';
  await page.locator('.monaco-dialog-box').getByRole('button', {name:'본인 작업물 확인 후 제출'}).click();
  const labels = ['이번 제출 점수'], values = [expected + ' / 100점'];
  if (high !== null) { labels.push('이전 제출 중 최고점'); values.push(high + ' / 100점'); }
  const result = await until('published score', async () => {
    const panel = await visible(page, '.result .scores');
    if (!panel) return;
    try {
      const row = await panel.evaluate(el => ({
        id: el.closest('.result').querySelector('code')?.innerText,
        labels: [...el.querySelectorAll('dt')].map(e => e.innerText),
        values: [...el.querySelectorAll('dd')].map(e => e.innerText),
        text: el.innerText
      }), undefined, {timeout: 2000});
      if (!row.id || row.id === previous || JSON.stringify(row.values) !== JSON.stringify(values)) return;
      assert.deepEqual(row.labels, labels);
      assert.equal(row.text.trim().replace(/\s+/g, ' '), labels.map((l,i) => l + ' ' + values[i]).join(' '));
      return {receipt: row.id, crop: await panel.screenshot({timeout: 5000})};
    } catch (error) {
      if (!/detached|Execution context was destroyed|not attached/.test(error.message)) throw error;
    }
  }, 110000);
  assert.deepEqual(await rpc({score: expected, best: high, receipt: result.receipt, crop: result.crop.toString('base64')}), {verified:true});
  return result.receipt;
}

async function session(runSession, bundle, seat) {
  let child, stopped, failed, browser;
  const finish = runSession(bundle, {
    runtimeBase: root,
    start(file, args, options) {
      assert.equal(file, bundle.executable);
      assert.equal(args.at(-1), workspace);
      assert.deepEqual(fs.readdirSync(workspace), []);
      assert.deepEqual(fs.readdirSync(materials), []);
      assert.equal(fs.existsSync(authMarker), false);
      assert.ok(args.includes('--use-inmemory-secretstorage'));
      assert.ok(args.includes('--ozone-platform=x11'));
      assert.ok(!args.includes('--no-sandbox'));
      if (wsl) {
        assert.equal(options.env.AUTOGRADE_WSLG, '1');
        assert.equal(options.env.AUTOGRADE_LINUX_DESKTOP, undefined);
      }
      options.env.NODE_EXTRA_CA_CERTS = '/qa/ca.pem';
      child = spawn(file, [...args, '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0'], options);
      return child;
    }
  }).then(r => { stopped = r; }, e => { failed = e; });
  try {
    const portFile = path.join(root, 'current/r/user-data/DevToolsActivePort');
    const port = await until('workbench port', () => {
      if (failed) throw failed;
      assert.ok(!stopped);
      return fs.existsSync(portFile) && Number(read(portFile).split('\n')[0]);
    });
    browser = await chromium.connectOverCDP('http://127.0.0.1:' + port);
    const page = await until('workbench document', () => browser.contexts()[0].pages()
      .find(p => /^vscode-file:.*\/workbench\.html(?:$|[?#])/.test(p.url())));
    page.setDefaultTimeout(50000);
    const file = await claim(page, seat);
    let receipt = null;
    for (const [i, score] of tasks[seat].entries()) {
      if (seat !== 2) await edit(page, file, score === 60 ? read('/qa/partial.py') : solution, true);
      receipt = await submit(page, receipt, score, best[seat][i]);
    }
    if (seat === 0) {
      await edit(page, file, draft, false);
      await click(page, 'button[data-action=checkpointSave]:enabled');
      saved = await until('working copy receipt', async () => {
        const text = await visible(page, 'aside[aria-label="작업 코드 자동 저장"] [role=status]');
        if (!text || read(file).trim() !== draft.trim()) return;
        const match = (await text.innerText()).match(/서버 저장 확인됨.*서버 보관 v(\d+) \([\w-]+, SHA-256 ([a-f0-9]{12})\)/);
        return match && [null, match[1], match[2], read(file)];
      });
      const marker = JSON.parse(read(sessionMarker));
      assert.equal(marker.launcherPid, process.pid);
      assert.equal(marker.phase, 'running');
      assert.equal(marker.idePid, child.pid);
      await waitForPolling(seat, 'exit');
      assert.equal(child.kill('SIGKILL'), true);
    } else {
      await waitForPolling(seat, 'exit');
      await home(page);
      await click(page, 'button[data-action=endSession]:enabled');
      step = 'end session';
      const dialog = page.locator('.monaco-dialog-box');
      await dialog.getByRole('button', {name:'실습 종료', exact:true}).click();
      await dialog.getByRole('button', {name:/^(Quit|Exit|종료)$/}).click();
    }
    await until('session cleanup', () => failed || stopped);
    if (failed) throw failed;
    if (seat === 0) assert.equal(stopped.signal, 'SIGKILL');
    else assert.equal(stopped.code, 0);
    assert.deepEqual(fs.readdirSync(root), []);
  } finally {
    if (child && !stopped && child.exitCode === null && child.signalCode === null) child.kill('SIGTERM');
    await finish;
  }
}

function wslDisplay(launcher, bundle) {
  // Only the unbound evaluation may use this guest's synthetic API and portal.
  assert.equal(bundle.manifest.distribution, 'wsl2-shared-lab-pilot');
  assert.equal(bundle.manifest.institutionProfileSha256, undefined);
  // The shipped detector must reject this Ubuntu guest. Supply only the Xvfb
  // display descriptor to the session API. Keep storage and sandbox probes real.
  assert.throws(() => launcher.inspectWslEnvironment(), {code: 'wsl_missing'});
  assert.doesNotMatch(require('node:os').release(), /microsoft|wsl/i);
  const display = /^:(\d{1,4})(?:\.\d+)?$/.exec(process.env.DISPLAY);
  assert.ok(display && fs.statSync('/tmp/.X11-unix/X' + display[1]).isSocket());
  return {gui: 'x11', uid: process.getuid(), distribution: 'ubuntu-x11-qa'};
}

async function main() {
  const file = wsl ? 'wsl-launcher.mjs' : 'linux-launcher.mjs';
  const launcher = await import(pathToFileURL(path.join(dir, 'autograde', file)));
  const bundle = wsl ? launcher.loadWslBundle(dir) : launcher.loadLinuxBundle(dir);
  assert.equal(fs.realpathSync(process.execPath), path.join(dir, bundle.manifest.node));
  const environment = wsl && wslDisplay(launcher, bundle);
  const ready = wsl ? launcher.preflightWsl(bundle, {environment}) : launcher.preflightLinux(bundle);
  const runSession = wsl
    ? (bundle, options) => launcher.runWslSession(bundle, {...options, environment})
    : launcher.runLinuxSession;
  assert.equal(ready.noSandbox, false);
  assert.equal(ready.gui, 'x11');
  if (wsl) {
    assert.equal(ready.platform, 'wsl2');
    assert.equal(ready.sandbox, 'user-namespace');
  }
  emit({client: wsl ? 'wsl2-x64' : 'linux-x64', version: ready.extensionVersion, gui: ready.gui,
    ...(wsl ? {wslg: false, sandbox: ready.sandbox, share_supported: false} : {})});
  const {api, web} = await receive();
  for (const endpoint of [api, web]) assert.match(endpoint, /^https:\/\/127\.0\.0\.1:\d{4,5}$/);
  Object.assign(bundle.defaults, {
    'autograde.serviceBaseUrl':api, 'autograde.studentPortalBaseUrl':web,
    'http.fetchAdditionalSupport':false, 'http.electronFetch':false,
    'window.dialogStyle':'custom', 'files.simpleDialog.enable':true
  });
  const relay = https.createServer({cert: read('/qa/leaf.pem'), key: read('/qa/leaf.key')}, async (req, res) => {
    try {
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      const response = await rpc({method:req.method, path:req.url, headers:req.headers,
        body:Buffer.concat(chunks).toString('base64')});
      res.writeHead(response.status, response.headers);
      res.end(Buffer.from(response.body, 'base64'));
    } catch { res.destroy(); }
  });
  relay.listen(Number(new URL(api).port), '127.0.0.1');
  await once(relay, 'listening');
  for (const seat of [0, 1, 2]) {
    assert.deepEqual(await receive(), {seat});
    await session(runSession, bundle, seat);
    await queue;
    emit({empty:seat, restored:seat === 2});
  }
  relay.close();
  fs.rmdirSync(root);
  emit({finished:true});
}

main().then(() => process.exit(0), error => {
  const line = Number(error.stack?.match(/linux_desktop\.cjs:(\d+)/)?.[1] || 0);
  // step contains only static source labels, never credentials or page contents.
  console.error('Ubuntu GUI check failed:', step, line, error.name);
  emit({failure: true, line, step});
  process.exit(1);
});
