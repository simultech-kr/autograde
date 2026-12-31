// Build a checkout-free read-only diagnostic for an already installed Windows/WSL2 IDE.
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { serviceOrigin } from './check-ubuntu-classroom.mjs';
import { checker0541 } from './diagnostic-0541.mjs';

const repository = fileURLToPath(new URL('../../', import.meta.url));
const revision = 'R10.49.104';
const modules = [
  'scripts/ide/check-windows-classroom.mjs',
  'scripts/ide/windows-field-guide.mjs',
  'scripts/ide/windows-field-model.mjs',
  'scripts/ide/check-ubuntu-classroom.mjs',
  'ide/code-oss/windows-native-bootstrap.mjs',
  'ide/code-oss/institution-endpoint.mjs',
  'ide/code-oss/windows/check-python-package.mjs',
  'ide/code-oss/wsl-launcher.mjs',
  'ide/code-oss/learning-profile.mjs',
  'ide/code-oss/shared-session.mjs',
  'ide/code-oss/seat-reporter.mjs',
];
// The installed probe reads these for direct byte comparisons. Never run the copies.
const references = [
  'extensions/vscode/resources/local-practice-worker.mjs',
  'extensions/vscode/scripts/local-practice-assets.mjs',
  'ide/code-oss/windows/check-python.mjs',
];
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const json = value => Buffer.from(JSON.stringify(value, null, 2) + '\n');

function read(root, name) {
  const file = path.join(root, name), stat = fs.lstatSync(file);
  if (!stat.isFile() || stat.nlink !== 1 || !stat.size || stat.size > 256 * 1024 ||
      path.relative(file, fs.realpathSync(file))) throw new Error('Invalid diagnostic input: ' + name);
  // Preserve every byte except Windows line endings in these text-only sources.
  return Buffer.from(fs.readFileSync(file, 'latin1').replaceAll('\r\n', '\n'), 'latin1');
}

function resultsHtml(root, files, version) {
  const model = files.get('scripts/ide/windows-field-model.mjs').toString().replace(/^export /gm, '');
  let page = read(root, 'scripts/ide/windows-field-results.html').toString();
  const origin = Function.prototype.toString.call(serviceOrigin).replaceAll('\r\n', '\n');
  for (const [key, value] of Object.entries({ MODEL: model, ORIGIN: origin, VERSION: version, REVISION: revision })) {
    const token = '@@' + key + '@@';
    if (page.split(token).length !== 2) throw new Error('Missing or repeated field page token: ' + key);
    page = page.replace(token, () => value);
  }
  const pin = tag => {
    const contents = page.split('<' + tag + '>');
    if (contents.length !== 2 || !contents[1].includes('</' + tag + '>')) throw new Error('Invalid field page');
    return "'sha256-" + createHash('sha256').update(contents[1].split('</' + tag + '>')[0]).digest('base64') + "'";
  };
  const policy = "default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; script-src " +
    pin('script') + '; style-src ' + pin('style');
  if (page.split('content="@@CSP@@"').length !== 2) throw new Error('Missing field page policy');
  return Buffer.from(page.replace('@@CSP@@', policy));
}

function instructions(version) {
  return Buffer.from([
    '# Windows·WSL2 실습실 점검 도구 ' + revision + ' · 확장 ' + version,
    '',
    '별도로 받은 SHA-256과 점검 ZIP을 대조하고 새 폴더에 모두 푸세요. 같은 버전의 승인된 IDE를 설치하고 실습용 일반 계정으로 그 점검 폴더를 엽니다.',
    '설치 폴더와 수업의 HTTPS 주소 두 개를 준비하세요. 주소에는 도메인과 포트만 입력하세요. 학번·비밀번호·코드는 필요 없습니다.',
    '기관 배포본은 설치된 기관 정보와 지문, IDE의 포털·채점 API 주소가 모두 일치해야 합니다. 오류가 나면 설정 파일만 교체하지 말고 담당자에게 같은 기관의 전체 설치본을 요청하세요.',
    '',
    '## 설치 점검 또는 모의 학생 교대',
    '',
    '1. Windows에서는 Start-Windows.cmd를 두 번 클릭하세요. 독립 점검판이라면 승인된 로컬 IDE 설치 폴더를 선택합니다. WSL2는 해당 배포판에서 bash ./Start-WSL.sh를 실행하세요.',
    '2. 표시된 두 주소를 확인하고 Y를 누르세요. 회차에서 Enter를 누르면 사전 점검만 합니다. 기관 정책으로 실행이 제한되면 보호 설정을 유지하고 아래 수동 명령을 사용하세요.',
    '3. 좌석 교대 시험은 담당자 PC에서 RESULTS.html을 열고 환경과 좌석 수, 학교가 승인한 서로 다른 두 HTTPS 주소를 지정합니다. 학생 PC에는 영문 회차 여섯 글자와 좌석 번호만 입력합니다.',
    '4. 모의 학생 A로 시험용 답안을 60점 → 100점 → 60점 순으로 제출합니다. 학생과 교수자 화면에서 마지막 접수 번호가 같고 최신 60점과 이전 최고 100점이 구분되는지 각각 확인합니다.',
    '5. A의 서버 저장과 종료 후 이전 자료가 보이면 인계를 중지합니다. 모의 학생 B의 로그인과 수령, 종료를 확인합니다.',
    '6. 승인된 모의 시험에서만 A의 미제출 주석 A1을 서버에서 복원하고 A2로 바꿉니다. 새 버전의 서버 저장 확인 전에는 중단하지 마세요. 담당자가 시험용 IDE의 비정상 종료를 직접 모의합니다.',
    '7. 공식 실행기로 다시 열어 로그인 전 정리, B의 재수령과 격리, A의 새 폴더 복원과 A2를 확인합니다. 이전 사용자 흔적이 보이면 다음 로그인을 중지합니다.',
    '8. 저장을 선택하면 홈 폴더에 v3 JSON 하나가 생깁니다. 담당자에게 전달하고 공용 PC의 사본을 정리하세요. 담당자는 같은 회차·기관 주소의 RESULTS.html에서 8시간 안에 결과를 수합합니다. 이전 v2는 새 시험을 대신할 수 없습니다.',
    '',
    '점검표에는 회차, 좌석 번호, 플랫폼, 버전, 점검 시각, 회차별 주소 지문, 자동 검사 코드와 담당자 응답을 포함합니다. 주소 원문·학생 정보·점수·접수 번호는 저장하지 않습니다. 자동 전송·학생 자료 정리·로그아웃은 수행하지 않습니다. 이 파일은 서명된 인증서가 아닙니다.',
    '',
    '## 수동 점검 · Windows 네이티브 PowerShell',
    '',
    '~~~powershell',
    "$pkg = Read-Host 'Windows IDE 설치 폴더'",
    "$portal = Read-Host '학생 포털 HTTPS 주소'",
    "$api = Read-Host '채점 API HTTPS 주소'",
    '& "$pkg\\runtime\\node.exe" --use-system-ca .\\Check.mjs --portal-url $portal --api-url $api',
    '$LASTEXITCODE',
    '~~~',
    '',
    '## WSL2 · 학생이 사용할 배포판의 Bash',
    '',
    '~~~bash',
    "read -r -p 'WSL 내부 IDE 설치 폴더 > ' pkg",
    "read -r -p '학생 포털 HTTPS 주소 > ' portal",
    "read -r -p '채점 API HTTPS 주소 > ' api",
    '"$pkg/runtime/bin/node" --use-system-ca ./Check.mjs --portal-url "$portal" --api-url "$api"',
    'echo "$?"',
    '~~~',
    '',
    '두 환경을 모두 사용하는 실습실에서는 각 환경을 따로 점검하세요. 설치 폴더는 runtime 폴더가 있는 경로입니다.',
    '주소 옵션 대신 --verify-only를 사용하면 도구 자체만 확인합니다. 명령 끝에 --json을 추가하면 한 줄로 결과를 표시합니다. 대화식 검사는 주소 옵션과 --json 대신 --guide만 사용하세요.',
    '실제 점검의 종료 코드 0은 좌석·Python·포털·채점 API 통과, 1은 도구나 실행 방법 오류, 2는 조치할 항목이 있다는 뜻입니다.',
    'WSL2에서 정상 복구 후 남은 기록만 확인된 경우에는 좌석 점검을 통과합니다. 실행 중인 실습, 정리 대기, 손상된 복구 기록은 담당자가 확인하세요.',
    '이전 실습 자료가 발견되면 좌석 배정을 보류하세요. 파일을 직접 지우지 마세요. 실제 IDE 실행, 과제 제출과 좌석 교대는 별도로 확인하세요.',
    '',
  ].join('\n'));
}

export function build(output, root = repository, { embedded = false, expectedVersion, archive0541 = false } = {}) {
  root = path.resolve(root);
  const target = path.resolve(output), parent = path.dirname(target);
  if (fs.existsSync(target)) throw new Error('Choose a new output directory');
  const pkgFile = 'extensions/vscode/package.json';
  const { name, publisher, version: current, autogradePythonManifestSha256 } = JSON.parse(read(root, pkgFile));
  const version = archive0541 ? '0.5.41' : current;
  if (name !== 'autograde-vscode' || publisher !== 'autograde' || !/^\d+\.\d+\.\d+$/.test(version) ||
      !/^[0-9a-f]{64}$/.test(autogradePythonManifestSha256)) throw new Error('Invalid extension metadata');
  const files = new Map([...modules, ...references].map(file => [file, read(root, file)]));
  if (expectedVersion !== undefined && expectedVersion !== version) throw new Error('Seat check and extension versions differ');
  if (archive0541) {
    const diagnostic = 'scripts/ide/check-ubuntu-classroom.mjs';
    files.set(diagnostic, checker0541(files.get(diagnostic)));
  }
  files.set(pkgFile, json({ name, publisher, version, autogradePythonManifestSha256 }));
  files.set('README.md', instructions(version));
  files.set('RESULTS.html', resultsHtml(root, files, version));
  for (const name of ['Start-Windows.cmd', 'Start-WSL.sh', 'Pick-IDE.ps1']) {
    let text = read(root, 'scripts/ide/' + name).toString().replace('@@MODE@@', embedded ? 'embedded' : 'standalone');
    if (name.endsWith('.ps1')) text = '\ufeff' + text;
    files.set(name, Buffer.from(name.endsWith('.sh') ? text : text.replaceAll('\n', '\r\n')));
  }
  const checksums = () => Object.fromEntries([...files.keys()].sort().map(key => [key, hash(files.get(key))]));
  const manifest = json({ schema: 1, revision, extension: version, modules, files: checksums() });
  files.set('manifest.json', manifest);
  const template = read(root, 'scripts/ide/windows-classroom-entry.mjs').toString();
  files.set('Check.mjs', Buffer.from(template.replace('__MANIFEST_SHA256__', hash(manifest))));
  files.set('SHA256SUMS', Buffer.from(Object.entries(checksums()).map(([file, pin]) => pin + '  ' + file + '\n').join('')));
  if (archive0541) {
    const pin = embedded ? '1a565b950dfaf3e722ccce886371f569d9d54a1af81fce4045f9325df557d490'
      : '8eb9447a565544261d67f34e8abbd8971c041c43b6aaf91ccb05ff08f17603c8';
    if (hash(files.get('SHA256SUMS')) !== pin) throw new Error('Archived seat check differs from 0.5.41');
  }

  fs.mkdirSync(parent, { recursive: true });
  // Reserve the destination exclusively. No prior installation is ever replaced.
  const dirMode = embedded ? 0o755 : 0o700;
  fs.mkdirSync(target, { mode: dirMode });
  try {
    for (const [name, bytes] of files) {
      const file = path.join(target, name);
      fs.mkdirSync(path.dirname(file), { recursive: true, mode: dirMode });
      const mode = name === 'Start-WSL.sh' ? dirMode : embedded ? 0o644 : 0o600;
      fs.writeFileSync(file, bytes, { mode, flag: 'wx' });
    }
    const probe = spawnSync(process.execPath, ['--use-system-ca', 'Check.mjs', '--verify-only', '--json'], {
      cwd: target, encoding: 'utf8', windowsHide: true, timeout: 15_000, maxBuffer: 16_384,
      env: Object.fromEntries(Object.entries(process.env).filter(([key]) => /^(systemroot|windir|lang)$/i.test(key))),
    });
    const receipt = probe.status === 0 && JSON.parse(probe.stdout);
    if (!receipt.ok || receipt.scope !== 'kit' || receipt.extension !== version || receipt.code !== 'kit_verified') {
      throw new Error('Diagnostic imports or Python reference files do not match the kit');
    }
    return { extension: version, files: files.size, entry_sha256: hash(files.get('Check.mjs')),
      sums_sha256: hash(files.get('SHA256SUMS')), production_approved: false };
  } catch (error) {
    fs.rmSync(target, { recursive: true, force: true });
    throw error;
  }
}

export function bundleSeatCheck(payload, manifest) {
  if (!['win32', 'linux'].includes(manifest.platform) || !manifest.extensionVersion) throw new Error('Invalid seat check target');
  return build(path.join(payload, 'windows-check'), repository, {embedded:true, expectedVersion:manifest.extensionVersion});
}

if (import.meta.main) {
  const [flag, output, extra] = process.argv.slice(2);
  if (!['--output', '--output-0541'].includes(flag) || !output || output.startsWith('--') || extra !== undefined) {
    console.error('Usage: node scripts/ide/package-windows-classroom-check.mjs --output NEW_DIRECTORY');
    process.exitCode = 1;
  } else console.log(JSON.stringify(build(output, repository, {archive0541: flag === '--output-0541'})));
}
