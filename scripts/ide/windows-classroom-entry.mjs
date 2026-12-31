// Template for Check.mjs. Verify the separately supplied ZIP or Check.mjs hash before running.
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import { registerHooks } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const pin = '__MANIFEST_SHA256__';
const digest = data => createHash('sha256').update(data).digest('hex');
const base = path.dirname(fileURLToPath(import.meta.url));

function read(name) {
  const location = path.join(base, name);
  const stat = fs.lstatSync(location);
  if (!stat.isFile() || stat.nlink !== 1 || stat.size > 256 * 1024 ||
      path.relative(location, fs.realpathSync(location))) throw new Error('invalid file');
  return fs.readFileSync(location);
}

async function verify() {
  const manifest = read('manifest.json');
  if (digest(manifest) !== pin) throw new Error('manifest');
  const { extension, revision, files, modules } = JSON.parse(manifest);
  const sums = { ...files, 'manifest.json': pin, 'Check.mjs': digest(read('Check.mjs')) };
  const expected = Object.keys(sums).sort().map(name => sums[name] + '  ' + name + '\n').join('');
  if (read('SHA256SUMS').toString() !== expected) throw new Error('checksums');
  const code = new Map();
  for (const [name, hash] of Object.entries(files)) {
    const content = read(name);
    if (digest(content) !== hash) throw new Error('file');
    if (modules.includes(name)) code.set(new URL(name, import.meta.url).href, content);
  }
  // Only execute the bytes just checked. The comparison files and any nearby checkout
  // or node_modules are deliberately outside the executable import graph.
  const loaded = new Set();
  registerHooks({
    load(url, context, next) {
      if (url.startsWith('node:')) return next(url, context);
      if (!code.has(url)) throw new Error('unexpected import');
      loaded.add(url);
      return { shortCircuit: true, format: 'module', source: code.get(url) };
    },
  });
  const { main } = await import('./scripts/ide/check-windows-classroom.mjs');
  const { runGuide } = await import('./scripts/ide/windows-field-guide.mjs');
  const { practiceFiles } = await import('./scripts/ide/check-ubuntu-classroom.mjs');
  const pins = practiceFiles(extension);
  const pkg = JSON.parse(read('extensions/vscode/package.json'));
  if (typeof main !== 'function' || typeof runGuide !== 'function' || loaded.size !== modules.length || pkg.version !== extension ||
      pkg.autogradePythonManifestSha256 !== pins['resources/local-python/runtime.json'] ||
      files['extensions/vscode/resources/local-practice-worker.mjs'] !== pins['resources/local-practice-worker.mjs']) {
    throw new Error('incompatible checker');
  }
  return { main, extension, revision, runGuide };
}

const args = process.argv.slice(2);
const json = args.includes('--json');
function report(ok, code, action, extension) {
  console.log(json ? JSON.stringify({ schema: 1, scope: 'kit', ok, code, action, extension }) : action);
  process.exitCode = ok ? 0 : 1;
}

let kit;
try {
  kit = await verify();
} catch {
  report(false, 'kit_integrity', '점검 파일이 없거나 손상되었습니다. 승인된 점검 ZIP을 새 폴더에 다시 푸세요.');
}
if (kit) {
  if (args.includes('--guide')) {
    if (args.length !== 1) report(false, 'usage', '회차 점검은 --guide 단독으로 실행하세요.');
    else {
      try { process.exitCode = await kit.runGuide(kit); }
      catch { report(false, 'check_failed', '좌석 점검을 중단했습니다. 설치 상태와 실습 계정 권한을 확인하세요.'); }
    }
  } else if (args.includes('--verify-only')) {
    if (args.length !== (json ? 2 : 1)) report(false, 'usage', '--verify-only는 --json과만 함께 사용하세요.');
    else report(true, 'kit_verified', '점검 도구 파일만 확인했습니다. 좌석과 서버는 아직 점검하지 않았습니다.', kit.extension);
  } else {
    try { process.exitCode = await kit.main(args); }
    catch { report(false, 'check_failed', '점검을 완료하지 못했습니다. 같은 버전의 IDE와 점검 도구를 사용하세요.'); }
  }
}
