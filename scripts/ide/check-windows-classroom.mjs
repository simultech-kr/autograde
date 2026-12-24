// Run from the matching checkout with the installed native or WSL2 Node.
// No launcher startup, session recovery, machine reporting or student credentials.
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { checkClassroomEndpoints, practiceDigests } from './check-ubuntu-classroom.mjs';
import { loadWindowsPackage, packagePath } from '../../ide/code-oss/windows-native-bootstrap.mjs';
import { checkPythonPackage } from '../../ide/code-oss/windows/check-python-package.mjs';
import { assertLinuxStorage, inspectWslEnvironment, loadWslBundle, preflightWsl, wslRuntimeBase }
  from '../../ide/code-oss/wsl-launcher.mjs';

const labels = { seat: '공용 좌석', python: '내장 Python', portal: '학생 포털', api: '채점 API' };
const reinstall = '배포본 해시와 점검 도구 버전을 대조하고 승인된 전체 패키지를 새 폴더에 설치하세요.';
const success = detail => ({ ok: true, code: 'ok', detail, action: '' });
const failure = (code, detail, action) => ({ ok: false, code, detail, action });
const packageFailure = () => failure('package', '배포본과 실행 환경을 확인할 수 없습니다.', reinstall);
const seatPending = native => failure('session_pending', '기존 실습 또는 정리 대기 항목이 있습니다.',
  '사용 중이면 공용 실습 종료를 선택하세요. ' + (native ? '다음 시작 시 정리 정책도 확인하세요. ' : '') +
  '담당자가 정리를 확인하기 전에는 좌석을 넘기거나 파일을 직접 삭제하지 마세요.');

function regular(root, name, limit = 256 * 1024) {
  const file = packagePath(root, name);
  const stat = fs.lstatSync(file);
  if (stat.nlink !== 1 || stat.size > limit) throw new Error('package');
  return fs.readFileSync(file);
}

function installed(host) {
  const native = host.platform === 'win32';
  const root = path.resolve(host.execPath, native ? '../..' : '../../..');
  if (root.startsWith('\\\\') || path.relative(root, fs.realpathSync(root))) throw new Error('package');
  const bundle = native ? loadWindowsPackage(root, host) : loadWslBundle(root, {
    platform: host.platform, arch: host.arch, nodeVersion: host.versions.node, statfs: host.statfs,
  });
  const { manifest } = bundle;
  if (manifest.node !== (native ? 'runtime/node.exe' : 'runtime/bin/node') ||
      path.relative(host.execPath, packagePath(root, manifest.node)) ||
      manifest.executable !== (native ? 'editor/electron/Autograde IDE.exe' : 'editor/electron/autograde-ide') ||
      manifest.editorRoot !== 'editor/app' || typeof manifest.extensionVersion !== 'string' ||
      !/^\d+\.\d+\.\d+$/.test(manifest.extensionVersion)) throw new Error('package');
  packagePath(root, 'editor/app/out/main.js');
  fs.accessSync(packagePath(root, native ? 'Autograde IDE.exe' : 'bin/autograde-ide'), fs.constants.X_OK);
  packagePath(root, native ? 'autograde/windows-native-bootstrap.mjs' : 'autograde/wsl-launcher.mjs');
  return bundle;
}

// shared-session.mjs intentionally keeps recovery claims. They are historical
// metadata, not leases: recoveringPid may have been reused after cleanup.
const firstClaim = /^\.autograde-recovered-([0-9a-f]{24})\.json$/;
const nextClaim = /^\.autograde-recovery-[0-9a-f]{24}-[0-9a-f]{24}\.json$/;

function readWslClaim(file, uid, session, first) {
  const info = fs.lstatSync(file);
  if (!info.isFile() || info.uid !== uid || (info.mode & 0o077) || info.nlink !== 1 ||
      !info.size || info.size > 8192) throw new Error('unsafe claim');
  const fd = fs.openSync(file, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK);
  try {
    const opened = fs.fstatSync(fd);
    if (opened.ino !== info.ino || opened.dev !== info.dev || opened.ctimeMs !== info.ctimeMs) throw new Error('changed');
    const bytes = Buffer.alloc(info.size + 1);
    if (fs.readSync(fd, bytes) !== info.size) throw new Error('changed');
    const line = bytes.toString('utf8', 0, info.size);
    const claim = JSON.parse(line);
    const legacy = first && claim?.schema === 1;
    // Match the launcher's compact encoding. Reject duplicate keys, hidden
    // payloads and successors attributed to a different session.
    if (claim?.sessionId !== session || !Number.isSafeInteger(claim.recoveringPid) || claim.recoveringPid < 1 ||
        (!legacy && (claim.schema !== 2 || typeof claim.claimId !== 'string' || !/^[0-9a-f]{24}$/.test(claim.claimId))) ||
        Object.keys(claim).length !== (legacy ? 3 : 4) ||
        line.replace(/\n$/, '') !== JSON.stringify(claim)) throw new Error('invalid claim');
    return legacy ? session : claim.claimId;
  } finally { fs.closeSync(fd); }
}

function wslSeatStatus(base, uid, before) {
  const names = new Set(), roots = [];
  const dir = fs.opendirSync(base);
  try {
    for (let entry; (entry = dir.readSync());) {
      const root = firstClaim.exec(entry.name);
      if (!root && !nextClaim.test(entry.name)) return seatPending(false);
      if (root) roots.push(root);
      names.add(entry.name);
    }
  } finally { dir.closeSync(); }
  // Every successor must be reached once from an original claim. Never
  // follow an arbitrary path in a record or ignore an orphaned chain.
  for (const [root, session] of roots) {
    const seen = new Set();
    let name = root;
    while (names.delete(name)) {
      if (seen.size >= 64) throw new Error('long chain');
      const id = readWslClaim(path.join(base, name), uid, session, name === root);
      if (seen.has(id)) throw new Error('ambiguous chain');
      seen.add(id);
      name = '.autograde-recovery-' + session + '-' + id + '.json';
    }
  }
  if (names.size) throw new Error('invalid chain');
  const after = fs.lstatSync(base);
  if (before.ino !== after.ino || before.dev !== after.dev || before.ctimeMs !== after.ctimeMs) return seatPending(false);
  return success(roots.length ? '공용 실습 종료 확인 · 이전 복구 기록만 남아 있습니다.' : '공용 실습 폴더가 비어 있습니다.');
}

// Never descend into current/workspace, borrow the launcher's lease,
// read device.json or call either recovery routine.
export function checkSeatDirectory(parent, native, uid) {
  try {
    if (!path.isAbsolute(parent) || parent.startsWith('\\\\') || path.relative(parent, fs.realpathSync(parent)) ||
        !fs.lstatSync(parent).isDirectory()) throw new Error('unsafe');
    const base = native ? path.join(parent, 'AutogradeNative') : path.join(parent, path.basename(wslRuntimeBase(uid)));
    const info = fs.lstatSync(base, { throwIfNoEntry: false });
    if (!info) {
      fs.accessSync(parent, fs.constants.W_OK | fs.constants.X_OK);
      return success('첫 실행 준비 · 이전 공용 실습 폴더 없음');
    }
    if (!info.isDirectory() || (!native && (info.uid !== uid || (info.mode & 0o022)))) throw new Error('unsafe');
    fs.accessSync(base, fs.constants.W_OK | fs.constants.X_OK);
    if (native) {
      const owner = JSON.parse(regular(base, '.autograde-native-root.json', 16_384));
      if (owner.schema !== 1 || typeof owner.sid !== 'string' || !/^S-1-\d+(?:-\d+)+$/.test(owner.sid)) throw new Error('owner');
      const exports = fs.lstatSync(path.join(base, 'exports'), { throwIfNoEntry: false });
      if (exports && !exports.isDirectory()) throw new Error('unsafe');
      const lease = path.join(base, '.lease');
      const lock = fs.lstatSync(lease, { throwIfNoEntry: false });
      if (lock) {
        if (!lock.isFile() || lock.nlink !== 1) throw new Error('unsafe');
        // FileShare.None held by the supervisor prevents read-only open.
        try { fs.closeSync(fs.openSync(lease, 'r')); } catch { return seatPending(native); }
      }
    }
    if (!native) return wslSeatStatus(base, uid, info);
    const sessions = packagePath(base, 'sessions', true);
    fs.accessSync(sessions, fs.constants.W_OK | fs.constants.X_OK);
    const entries = fs.opendirSync(sessions, { bufferSize: 1 });
    try { if (entries.readSync()) return seatPending(native); } finally { entries.closeSync(); }
    return success('공용 실습 폴더가 비어 있습니다.');
  } catch {
    return failure('seat_storage', '공용 실습 경로와 권한을 확인할 수 없습니다.',
      native ? '실습용 Windows 계정의 로컬 NTFS 프로필, 소유 표식과 접근 권한을 확인하세요.' :
        '실습용 WSL 사용자와 /tmp 아래 실습 폴더의 소유권·권한·복구 기록을 확인하세요. 직접 삭제하지 마세요.');
  }
}

function pythonProbe(bundle, spawn) {
  const { root, manifest } = bundle;
  const extension = 'editor/app/extensions/autograde/';
  try {
    // The three JS sources are copied as text. Accept CRLF checkouts but never
    // decode with replacement characters or normalize standalone CR bytes.
    const text = data => data.toString('latin1').replaceAll('\r\n', '\n');
    for (const [name, source] of [
      ['autograde/check-python.mjs', '../../ide/code-oss/windows/check-python.mjs'],
      ['autograde/local-practice-assets.mjs', '../../extensions/vscode/scripts/local-practice-assets.mjs'],
      [extension + 'resources/local-practice-worker.mjs', '../../extensions/vscode/resources/local-practice-worker.mjs'],
    ]) {
      if (text(regular(root, name)) !== text(fs.readFileSync(new URL(source, import.meta.url)))) throw new Error('assets');
    }
    // Same compiled practice runner as the Ubuntu acceptance tool. Normalize tsc's Windows line endings.
    const pins = practiceDigests(manifest.extensionVersion);
    const digest = name => createHash('sha256')
      .update(text(regular(root, extension + 'out/' + name)), 'latin1').digest('hex');
    const pkg = JSON.parse(regular(root, extension + 'package.json'));
    const expected = JSON.parse(fs.readFileSync(new URL('../../extensions/vscode/package.json', import.meta.url)));
    if (pkg.name !== 'autograde-vscode' || pkg.publisher !== 'autograde' || pkg.version !== expected.version ||
        pkg.version !== manifest.extensionVersion || digest('localPractice.js') !== pins.runner ||
        (pins.examples && digest('practiceExamples.js') !== pins.examples) ||
        !(/^[0-9a-f]{64}$/.test(expected.autogradePythonManifestSha256)) ||
        pkg.autogradePythonManifestSha256 !== expected.autogradePythonManifestSha256) {
      throw new Error('assets');
    }
  } catch {
    return failure('assets', '내장 Python 검사 파일이 없거나 배포본과 일치하지 않습니다.', reinstall);
  }
  try {
    const env = Object.fromEntries(Object.entries(process.env).filter(([name]) =>
      /^(SystemRoot|WINDIR|TMP|TEMP|TMPDIR|HOME|USERPROFILE|LOCALAPPDATA|APPDATA|LANG)$/i.test(name)));
    const { python, extension: version } = checkPythonPackage(root, manifest, env, spawn);
    if (typeof python !== 'string') throw new Error('report');
    return { ...success('Python ' + python + ' · 확장 ' + version + ' · 입력 21 → 결과 42 · 모듈·한글 출력·다음 실행 초기화 확인' +
      (practiceDigests(version).examples ? ' · 공개 예제 31 → 500 및 오답 구분 확인' : '')),
      python, extension: version };
  } catch (error) {
    const stage = /\((assets|electron|practice|examples|reset|package)\)/.exec(error?.message)?.[1] ?? 'report';
    const action = {
      electron: '편집기 실행 권한과 WSL의 Linux 공유 라이브러리를 확인하세요.',
      practice: '좌석의 부하와 실행 제한을 확인하고 다시 점검하세요.',
      examples: '공개 예제 비교가 실패했습니다. IDE와 확장의 배포 버전을 확인하세요.',
      reset: '이전 임시 파일의 초기화를 확인하지 못했습니다. 좌석 배정을 보류하고 다시 점검하세요.',
    }[stage];
    return failure(stage, '내장 Python 실행 검사를 통과하지 못했습니다.', action ?? reinstall);
  }
}

function localChecks(host, spawn, linuxTemp) {
  const native = host.platform === 'win32';
  let bundle, environment;
  try {
    if (!native) environment = inspectWslEnvironment(host.wsl);
    bundle = installed(host);
    if (!native) {
      if (!environment.distribution) throw new Error('WSL');
      assertLinuxStorage(linuxTemp, host.statfs);
      preflightWsl(bundle, { environment, sandbox: host.sandbox });
    }
  } catch (error) {
    const actions = {
      wsl_missing: 'Windows에서 학생용 WSL2 배포판을 열어 다시 실행하세요.',
      wsl1_unsupported: 'WSL2 배포판을 사용하세요. WSL1은 지원하지 않습니다.',
      root_user: 'root 대신 실습용 일반 사용자로 다시 실행하세요.',
      gui_unavailable: 'WSLg 그래픽 소켓과 실습용 계정의 화면 연결을 확인하세요.',
      sandbox_unavailable: 'Linux 사용자 네임스페이스 또는 관리자가 설치한 Chromium sandbox를 확인하세요.',
      unsafe_install: 'Windows 공유 드라이브 대신 WSL 내부 Linux 파일 시스템에 설치하세요.',
    };
    const seat = Object.hasOwn(actions, error.code)
      ? failure(error.code, 'WSL2 사전 점검 실패', actions[error.code]) : packageFailure();
    const python = failure('not_run', 'Python 검사를 시작하지 않았습니다.', '공용 좌석 점검 문제를 해결한 뒤 다시 실행하세요.');
    return { checks: { seat, python } };
  }
  const seat = checkSeatDirectory(native ? host.env.LOCALAPPDATA : linuxTemp, native, environment?.uid);
  return { checks: { seat, python: pythonProbe(bundle, spawn) }, defaults: bundle.defaults ?? {} };
}

export async function checkWindowsClassroom({ portal, api }, {
  host = process, spawn, service, linuxTemp = '/tmp',
} = {}) {
  const platform = { win32: 'windows-native', linux: 'wsl2' }[host.platform];
  if (!platform) return { schema: 1, ok: false, code: 'platform', action: '설치한 Windows 또는 WSL2 IDE의 내장 Node를 사용하세요.' };
  const { checks, defaults } = localChecks(host, spawn, linuxTemp);
  // Finish synchronous Electron checks before starting the independent HTTPS timeouts.
  // A missing installation cannot establish the trusted origins for this seat.
  Object.assign(checks, await checkClassroomEndpoints({portal, api, defaults: defaults ?? {}}, {service}));
  return { schema: 1, platform, ok: Object.values(checks).every(check => check.ok), checks };
}

function parseOptions(args) {
  const flags = new Map();
  for (let i = 0; i < args.length; i++) {
    const key = args[i];
    if (flags.has(key) || !['--portal-url', '--api-url', '--json'].includes(key)) return;
    if (key === '--json') flags.set(key, true);
    else if (args[i + 1] && !args[i + 1].startsWith('--')) flags.set(key, args[++i]);
    else return;
  }
  if (flags.has('--portal-url') && flags.has('--api-url')) {
    return { portal: flags.get('--portal-url'), api: flags.get('--api-url') };
  }
}

export async function main(args, { write = console.log, ...probes } = {}) {
  const options = parseOptions(args);
  const report = options ? await checkWindowsClassroom(options, probes) :
    { schema: 1, ok: false, code: 'usage', action: '내장 Node로 --portal-url HTTPS주소 --api-url HTTPS주소 [--json]을 지정하세요.' };
  if (args.includes('--json')) write(JSON.stringify(report));
  else if (!report.checks) write(report.action);
  else {
    for (const [key, label] of Object.entries(labels)) {
      const result = report.checks[key];
      write('[' + (result.ok ? '정상' : '확인 필요') + '] ' + label + ' · ' + result.detail);
      if (result.action) write('  ' + result.code + ' · ' + result.action);
    }
    write('Python 수업 사전 점검 · ' + (report.ok ? '통과' : '확인 필요'));
  }
  return !report.checks ? 1 : report.ok ? 0 : 2;
}

if (import.meta.main) process.exitCode = await main(process.argv.slice(2));
