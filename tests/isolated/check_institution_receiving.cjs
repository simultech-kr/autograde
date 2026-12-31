'use strict';

// Offline browser rehearsal only. Use a disposable test key and a trusted
// verifier. Never load the handoff's own HTML or extract any of its ZIPs.
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');

const VERSION = 'R10.49.50';
const CHUNK = 8 << 20;
const WIDTHS = [1366, 1024, 865, 864, 768, 561, 560, 480, 375, 320];
const FILES = [
  'Autograde-Portal-Evidence-R10.49.50.zip', 'Autograde-Portal-Inventory-R10.49.50.zip',
  'Autograde-Portal-R10.49.50-Operator.zip', 'Autograde-Portal-Verify-R10.49.50.zip',
  'Autograde-Ubuntu-Field-R10.49.50.zip', 'SHA256SUMS', 'START.html',
];

function playwright() {
  // Use an installed Node module, or the same pinned driver as the local
  // Python acceptance tests. Neither requires network access at test time.
  for (const id of ['playwright', 'playwright-core']) {
    try { return require(id); } catch (e) { if (e.code !== 'MODULE_NOT_FOUND') throw e; }
  }
  return require('../../.cache/asgi-acceptance/lib/python3.12/site-packages/playwright/driver/package');
}

function readSmall(file, limit) {
  const stat = fs.lstatSync(file);
  assert(stat.isFile() && stat.size > 0 && stat.size <= limit);
  return fs.readFileSync(file);
}

function sha(data) {
  return createHash('sha256').update(data).digest('hex');
}

// Observe the real reads. Pause a large slice deterministically to exercise
// cancellation without crossing the process boundary with any file contents.
function observeReads(limit) {
  const read = Blob.prototype.arrayBuffer;
  const stats = window.readStats = {sizes: [], pause: false};
  Blob.prototype.arrayBuffer = async function () {
    if (this.size > limit) throw new Error('Oversized browser read');
    stats.sizes.push(this.size);
    const data = await read.call(this);
    if (stats.pause && this.size === limit) {
      stats.pause = false;
      await new Promise(resolve => { stats.resume = resolve; });
    }
    return data;
  };
}

async function checkLayout(page) {
  const fit = await page.evaluate(() => {
    const controls = ['artifacts', 'signature', 'fingerprint', 'verify', 'reset']
      .map(id => document.getElementById(id).getBoundingClientRect());
    const links = [...document.querySelectorAll('nav a')].map(a => a.getBoundingClientRect());
    return document.documentElement.scrollWidth <= innerWidth && links.length === 2 &&
      links.every(box => box.height >= 44 && box.left >= 0 && box.right <= innerWidth + 1) &&
      controls.every(box => box.left >= 0 && box.right <= innerWidth + 1 && box.height >= 44) &&
      controls.slice(1, 3).every(box =>
        Math.abs(box.left - controls[0].left) < 1 && Math.abs(box.right - controls[0].right) < 1);
  });
  assert(fit, 'Responsive control layout');
}

async function run(page, files, proof, fingerprint, output, expectedSizes) {
  const input = page.locator('#artifacts');
  const signature = page.locator('#signature');
  const key = page.locator('#fingerprint');
  const verify = page.locator('#verify');
  const reset = page.locator('#reset');
  const message = page.locator('#message');
  const trust = page.locator('#trust');
  const failed = page.locator('#files li[data-state=fail] code');
  const state = value => page.locator('#results[data-state="' + value + '"]').waitFor({timeout: 30000});
  const reads = () => page.evaluate(() => window.readStats.sizes);
  const clearReads = () => page.evaluate(() => { window.readStats.sizes.length = 0; });
  const capture = async name => {
    assert(!(await page.locator('body').innerText()).includes(fingerprint));
    await page.screenshot({path: path.join(output, name + '.png'), fullPage: true,
      animations: 'disabled', mask: [key], maskColor: '#64748b'});
  };
  await state('idle');
  assert(await input.evaluate(el => el.multiple));
  assert.deepEqual((await page.locator('#files li code').allTextContents()).sort(), FILES);
  assert.deepEqual(await page.locator('nav a').evaluateAll(links => links.map(a => a.getAttribute('href'))),
    ['VERIFY.html', 'VISIT.html']);
  assert.equal(await page.locator('nav a[aria-current=page]').getAttribute('href'), 'VERIFY.html');
  await input.setInputFiles(files.toReversed());
  await signature.setInputFiles(proof);
  await key.fill(fingerprint);
  await input.focus();
  for (const field of [signature, key, verify]) {
    await page.keyboard.press('Tab');
    assert(await field.evaluate(el => el === document.activeElement && getComputedStyle(el).outlineStyle !== 'none'));
  }
  await page.keyboard.press('Enter');
  await state('pass');
  assert(await page.locator('#headline').isVisible());
  assert.match(await message.innerText(), /START\.html/);
  assert.equal(await trust.getAttribute('data-state'), 'pass');
  assert.equal(await page.locator('#files li[data-state=pass]').count(), FILES.length);
  const sizes = await reads();
  assert.deepEqual(sizes.toSorted((a, b) => a - b), expectedSizes);
  await checkLayout(page);
  await capture('pass');

  // A corrected or replaced input must invalidate the previous green result.
  await clearReads();
  await key.fill('SHA256:' + (fingerprint[7] === 'A' ? 'B' : 'A') + fingerprint.slice(8));
  await state('idle');
  await verify.click();
  await state('fail');
  assert.equal(await trust.getAttribute('data-state'), 'fail');
  assert.match(await message.innerText(), /지문/);
  assert.deepEqual(await reads(), [fs.statSync(proof).size], 'Read artifact before checking the signer');
  await key.fill(fingerprint);
  await input.setInputFiles(files.slice(0, -1));
  await state('idle');
  await clearReads();
  await verify.click();
  await state('fail');
  assert.deepEqual(await failed.allTextContents(), ['START.html']);
  assert.match(await message.innerText(), /START\.html/);
  assert.deepEqual(await reads(), []);

  // Mutate an independent copy, preserving filename and size.
  const tmp = fs.mkdtempSync(path.join(output, '.changed-'));
  try {
    const changed = path.join(tmp, 'START.html');
    const data = readSmall(files.at(-1), 64 << 10);
    data[data.length - 1] ^= 1;
    fs.writeFileSync(changed, data, {flag: 'wx', mode: 0o600});
    await input.setInputFiles([...files.slice(0, -1), changed]);
    await state('idle');
    await verify.click();
    await state('fail');
    assert.equal(await trust.getAttribute('data-state'), 'pass');
    assert.deepEqual(await failed.allTextContents(), ['START.html']);
    assert.match(await message.innerText(), /START\.html.*내용/);
    assert((await reads()).includes(data.length), 'Did not read the changed file');
    await capture('changed');
    for (const width of WIDTHS) {
      await page.setViewportSize({width, height: 900});
      await page.emulateMedia({colorScheme: [865, 560, 320].includes(width) ? 'dark' : 'light',
        forcedColors: width === 768 ? 'active' : 'none'});
      await checkLayout(page);
    }
    await input.setInputFiles(files);
  } finally {
    fs.rmSync(tmp, {recursive: true, force: true});
  }

  await state('idle');
  await page.evaluate(() => { window.readStats.pause = true; });
  await verify.click();
  await page.waitForFunction(() => typeof window.readStats.resume === 'function');
  await state('working');
  await reset.click();
  await state('idle');
  const count = (await reads()).length;
  await page.evaluate(async () => {
    window.readStats.resume();
    // Let any in-flight Web Crypto callback return and the UI repaint.
    await crypto.subtle.digest('SHA-256', new Uint8Array(8 << 20));
    await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
  });
  assert.equal((await reads()).length, count);
  assert.equal(await page.locator('#results').getAttribute('data-state'), 'idle');
  assert.equal(await trust.getAttribute('data-state'), 'idle');
  assert.equal(await page.locator('#files li[data-state=idle]').count(), FILES.length);
  assert(await input.evaluate(el => el === document.activeElement));
  for (const field of [input, signature, key]) assert(!await field.inputValue());
  assert(await page.evaluate(() => !localStorage.length && !sessionStorage.length));
  return {success: true, keyboard: true, wrong_fingerprint: true, missing_file: true,
    same_size_change: true, reset_during_read: true, largest_read_bytes: Math.max(...sizes)};
}

async function main(args) {
  assert.equal(args.length, 4);
  const [tools, received, fingerprint, destination] = args;
  assert(/^SHA256:[A-Za-z0-9+/]{43}$/.test(fingerprint));
  const artifacts = path.join(received, 'artifacts');
  assert.deepEqual(fs.readdirSync(artifacts).sort(), FILES);
  const files = FILES.map(name => path.resolve(artifacts, name));
  const proof = path.resolve(received, 'delivery.json.sig');
  const raw = readSmall(path.join(tools, 'delivery.json'), 1 << 20);
  assert(raw.equals(readSmall(path.join(received, 'delivery.json'), 1 << 20)));
  const items = JSON.parse(raw).artifacts;
  assert.deepEqual(items.map(item => item.name).sort(), FILES);
  const expectedSizes = [readSmall(proof, 4096).length];
  let total = 0;
  for (const file of files) {
    const info = fs.lstatSync(file);
    const entry = items.find(item => item.name === path.basename(file));
    assert(info.isFile() && info.size === entry.size && info.size <= 640 << 20);
    assert(entry.release === VERSION && entry.audience === 'institution');
    total += info.size;
    for (let start = 0; start < info.size; start += CHUNK) expectedSizes.push(Math.min(CHUNK, info.size - start));
  }
  expectedSizes.sort((a, b) => a - b);
  const output = path.join(fs.realpathSync(path.dirname(destination)), path.basename(destination));
  for (const source of [tools, received]) assert(!output.startsWith(fs.realpathSync(source) + path.sep));
  fs.mkdirSync(output, {mode: 0o700});
  const html = path.resolve(tools, 'VERIFY.html');
  const browser = await playwright().chromium.launch({channel: 'chrome', chromiumSandbox: true});
  let report;
  try {
    const context = await browser.newContext({offline: true, locale: 'ko-KR', serviceWorkers: 'block',
      viewport: {width: WIDTHS[0], height: 900}, acceptDownloads: false});
    let errors = 0, unexpected = 0;
    const url = pathToFileURL(html).href;
    context.on('request', request => { if (request.url() !== url) unexpected++; });
    await context.addInitScript(observeReads, CHUNK);
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    page.on('websocket', () => unexpected++);
    page.on('pageerror', () => errors++);
    page.on('console', msg => { if (msg.type() === 'error') errors++; });
    await page.goto(url);
    const checks = await run(page, files, proof, fingerprint, output, expectedSizes);
    assert.equal((await context.cookies()).length, 0);
    assert.equal(unexpected, 0);
    assert.equal(errors, 0);
    report = {chrome: browser.version(), release: VERSION, widths: WIDTHS, offline: true,
      external_requests: unexpected, errors, files: files.length, bytes: total, checks,
      manifest_sha256: sha(raw), html_sha256: sha(readSmall(html, 256 << 10)),
      test_key_only: true, production_approved: false};
    await context.close();
  } finally {
    await browser.close();
  }
  fs.writeFileSync(path.join(output, 'browser.json'), JSON.stringify(report, null, 2) + '\n',
    {flag: 'wx', mode: 0o600});
  console.log(JSON.stringify(report));
}

main(process.argv.slice(2)).catch(error => {
  // Playwright errors can include input values and local paths.
  const line = error.stack?.match(/check_institution_receiving\.cjs:(\d+)/)?.[1];
  console.error('기관 검증 화면 시험 실패 · ' + error.name + (line ? ' · ' + line + '행' : ''));
  process.exitCode = 1;
});
