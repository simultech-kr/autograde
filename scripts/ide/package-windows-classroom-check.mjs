// Build a checkout-free read-only diagnostic for an already installed Windows/WSL2 IDE.
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const repository = fileURLToPath(new URL('../../', import.meta.url));
const revision = 'R8.4';
const modules = [
  'scripts/ide/check-windows-classroom.mjs',
  'scripts/ide/check-ubuntu-classroom.mjs',
  'ide/code-oss/windows-native-bootstrap.mjs',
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

function instructions(version) {
  return Buffer.from([
    '# Windows·WSL2 실습실 점검 도구 ' + revision + ' · 확장 ' + version,
    '',
    '별도로 받은 SHA-256과 점검 ZIP을 대조하고 새 폴더에 모두 푸세요. 같은 버전의 승인된 IDE를 설치하고 실습용 일반 계정으로 그 점검 폴더를 엽니다.',
    '설치 폴더와 수업의 HTTPS 주소 두 개를 준비하세요. 주소에는 도메인과 포트만 입력하세요. 학번·비밀번호·코드는 필요 없습니다.',
    '',
    '## Windows 네이티브 · PowerShell',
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
    '주소 옵션 대신 --verify-only를 사용하면 도구 자체만 확인합니다. 명령 끝에 --json을 추가하면 한 줄로 결과를 표시합니다.',
    '실제 점검의 종료 코드 0은 좌석·Python·포털·채점 API 통과, 1은 도구나 실행 방법 오류, 2는 조치할 항목이 있다는 뜻입니다.',
    'WSL2에서 정상 복구 후 남은 기록만 확인된 경우에는 좌석 점검을 통과합니다. 실행 중인 실습, 정리 대기, 손상된 복구 기록은 담당자가 확인하세요.',
    '이전 실습 자료가 발견되면 좌석 배정을 보류하세요. 파일을 직접 지우지 마세요. 실제 IDE 실행, 과제 제출과 좌석 교대는 별도로 확인하세요.',
    '',
  ].join('\n'));
}

export function build(output, root = repository) {
  root = path.resolve(root);
  const target = path.resolve(output), parent = path.dirname(target);
  if (fs.existsSync(target)) throw new Error('Choose a new output directory');
  const pkgFile = 'extensions/vscode/package.json';
  const { name, publisher, version, autogradePythonManifestSha256 } = JSON.parse(read(root, pkgFile));
  if (name !== 'autograde-vscode' || publisher !== 'autograde' || !/^\d+\.\d+\.\d+$/.test(version) ||
      !/^[0-9a-f]{64}$/.test(autogradePythonManifestSha256)) throw new Error('Invalid extension metadata');
  const files = new Map([...modules, ...references].map(file => [file, read(root, file)]));
  files.set(pkgFile, json({ name, publisher, version, autogradePythonManifestSha256 }));
  files.set('README.md', instructions(version));
  const checksums = () => Object.fromEntries([...files.keys()].sort().map(key => [key, hash(files.get(key))]));
  const manifest = json({ schema: 1, revision, extension: version, modules, files: checksums() });
  files.set('manifest.json', manifest);
  const template = read(root, 'scripts/ide/windows-classroom-entry.mjs').toString();
  files.set('Check.mjs', Buffer.from(template.replace('__MANIFEST_SHA256__', hash(manifest))));
  files.set('SHA256SUMS', Buffer.from(Object.entries(checksums()).map(([file, pin]) => pin + '  ' + file + '\n').join('')));

  fs.mkdirSync(parent, { recursive: true });
  // Reserve the destination exclusively. No prior installation is ever replaced.
  fs.mkdirSync(target, { mode: 0o700 });
  try {
    for (const [name, bytes] of files) {
      const file = path.join(target, name);
      fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
      fs.writeFileSync(file, bytes, { mode: 0o600, flag: 'wx' });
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

if (import.meta.main) {
  const [flag, output, extra] = process.argv.slice(2);
  if (flag !== '--output' || !output || output.startsWith('--') || extra !== undefined) {
    console.error('Usage: node scripts/ide/package-windows-classroom-check.mjs --output NEW_DIRECTORY');
    process.exitCode = 1;
  } else console.log(JSON.stringify(build(output)));
}
