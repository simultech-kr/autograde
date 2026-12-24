// Invoked by check-macos-classroom.command after native bundle verification.
import { spawnSync } from 'node:child_process';
import { readFileSync, realpathSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { checkClassroomEndpoints, serviceOrigin } from './check-ubuntu-classroom.mjs';

const entry = fileURLToPath(import.meta.url);
const ok = detail => ({ ok: true, detail });
const issue = (detail, action) => ({ ok: false, detail, action });
const reinstall = '승인된 앱을 통째로 다시 복사하고 CPU와 macOS 버전을 확인하세요.';

export async function services(portal, api, { defaults, ...options } = {}) {
  if (!portal && !api) return [];
  // Validate both before contacting either service. Never print URL values or server bodies.
  if (!serviceOrigin(portal) || !serviceOrigin(api)) return [['기관 주소', issue(
    '두 HTTPS 주소가 모두 필요합니다.', '계정 정보, 경로, 검색어 없이 도메인과 포트만 지정하세요.')]];
  const checks = await checkClassroomEndpoints({ portal, api, defaults }, { options });
  return [['학생 포털', checks.portal], ['채점 API', checks.api]];
}

async function loadBundle(directory, asElectron) {
  const root = realpathSync(directory);
  const launcher = pathToFileURL(path.join(root, 'autograde/mac-launcher.mjs'));
  const { loadMacBundle } = await import(launcher);
  const { manifest, source, executable, defaults } = loadMacBundle(root);
  const runtime = asElectron ? executable : path.join(root, manifest.node);
  if (realpathSync(process.execPath) !== realpathSync(runtime) ||
      (asElectron ? !process.versions.electron : process.versions.node !== manifest.nodeVersion) ||
      manifest.distribution !== 'macos-shared-lab-pilot' || !manifest.approvedBuiltins.includes('autograde')) {
    throw new Error('Bundle metadata');
  }
  const extension = path.join(source, 'extensions/autograde');
  const pkg = JSON.parse(readFileSync(path.join(extension, 'package.json')));
  if (pkg.publisher !== 'autograde' || pkg.name !== 'autograde-vscode' ||
      pkg.version !== manifest.extensionVersion || !/^\d+\.\d+\.\d+$/.test(pkg.version)) {
    throw new Error('Extension metadata');
  }
  return { root, executable, extension, version: pkg.version, defaults: defaults ?? {} };
}

async function practice(directory) {
  const { extension } = await loadBundle(directory, true);
  const { runLocalPractice } = createRequire(import.meta.url)(path.join(extension, 'out/localPractice.js'));
  const result = await runLocalPractice({
    entrypoint: 'main.py', stdin: '21\n',
    files: [
      { path: 'main.py', content: 'import sys\nfrom helper import twice\nprint(sys.version_info[:2], "결과", twice(int(input())))' },
      { path: 'helper.py', content: 'def twice(value): return value * 2' },
    ],
  });
  if (result.status === 'timeout') return 3;
  if (result.status !== 'completed' || result.exitCode !== 0 || result.stderr ||
      result.stdout !== '(3, 12) 결과 42\n') return 2;
  console.log('practice-ok');
  return 0;
}

function checkPractice({ root, executable }) {
  const result = spawnSync(executable, [entry, '--practice', root], {
    env: { ELECTRON_RUN_AS_NODE: '1', HOME: '/var/empty', PATH: '/usr/bin:/bin', LANG: 'en_US.UTF-8' },
    cwd: '/var/empty', stdio: ['ignore', 'pipe', 'ignore'], encoding: 'utf8',
    timeout: 20_000, killSignal: 'SIGKILL', maxBuffer: 4096,
  });
  if (result.error?.code === 'ETIMEDOUT' || result.status === 3) return issue(
    '내장 Python 실행 시간 초과', 'CPU와 메모리 여유를 확인하고 다시 점검하세요.');
  return result.status === 0 && result.stdout?.trim() === 'practice-ok'
    ? ok('편집기 Electron · 입력 21 → 결과 42 · 한글 및 모듈 가져오기 확인')
    : issue('내장 Python을 실행하거나 출력을 확인할 수 없습니다.', reinstall);
}

export function printReport(rows, write = console.log) {
  let passed = 1; // codesign completed before the wrapper ran this module.
  for (const [label, result] of rows) {
    if (result.ok) passed++;
    write('[' + (result.ok ? '정상' : '확인 필요') + '] ' + label + ' · ' + result.detail);
    if (!result.ok) write('  ' + result.action);
  }
  const total = rows.length + 1;
  write('점검 결과 · ' + passed + '/' + total + ' 정상');
  return passed === total ? 0 : 2;
}

async function main([directory, portal, api]) {
  if (directory === '--practice') return practice(portal);
  const bundle = await loadBundle(directory, false);
  const [major, minor, patch] = bundle.version.split('.').map(Number);
  const supportsDemo = major > 0 || minor > 5 || (minor === 5 && patch >= 29);
  const extension = supportsDemo ? ok('확장 ' + bundle.version + ' · 내장 Node ' + process.versions.node)
    : issue('설치된 확장 ' + bundle.version, 'Python 수업 시연에는 확장 0.5.29 이상이 포함된 앱을 사용하세요.');
  if (!portal && !api) console.log('로컬 전용 · 기관 서버는 점검하지 않습니다.');
  return printReport([['학생 IDE', extension], ['Python 3.12', checkPractice(bundle)],
    ...await services(portal, api, { defaults: bundle.defaults })]);
}

if (import.meta.main) {
  try { process.exitCode = await main(process.argv.slice(2)); }
  catch {
    console.log('[확인 필요] 앱 구성 또는 내장 실행 파일을 확인하지 못했습니다. ' + reinstall);
    process.exitCode = 2;
  }
}
