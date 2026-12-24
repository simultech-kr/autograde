// Installed beside local-practice-assets.mjs. Never loads a student workspace,
// connects to a server, launches a shell or relies on a system Python or MSVC.
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const file = fileURLToPath(import.meta.url);
const root = path.dirname(path.dirname(file));
const require = createRequire(import.meta.url);
const advice = {
  package: '네이티브 Windows와 WSL 배포본을 구분하고 전체 압축을 새 폴더에 다시 풀어 주세요.',
  assets: '내장 Python 파일 또는 버전이 일치하지 않습니다. 승인된 배포본의 SHA-256을 대조한 뒤 재설치하세요.',
  electron: '설치된 편집기 실행 권한과 지원 OS를 확인하세요. WSL에서는 Linux 공유 라이브러리도 확인하세요.',
  practice: '내장 Python으로 표준입력과 모듈 실행에 실패했습니다. 실행 제한과 좌석 부하를 확인한 뒤 다시 검사하세요.',
  reset: '두 번째 실행에서 이전 임시 파일이 남거나 실행에 실패했습니다. 실습 전 새 배포본으로 다시 확인하세요.',
  examples: '공개 예제의 입력과 출력 비교에 실패했습니다. 확장 버전과 배포본 해시를 확인한 뒤 다시 검사하세요.',
};
function regular(base, name) {
  const target = path.join(base, name);
  if (!fs.lstatSync(target).isFile() || path.relative(base, fs.realpathSync(target)) !== path.normalize(name)) {
    throw new Error('package');
  }
  return target;
}
function read(base, name) {
  return JSON.parse(fs.readFileSync(regular(base, name), 'utf8'));
}

export function inspect(directory, platform, arch) {
  const native = platform === 'win32';
  if (!native && platform !== 'linux') throw new Error('package');
  const manifest = read(directory, native ? 'windows-package.json' : 'wsl-package.json');
  const runtime = native ? 'runtime/node.exe' : 'runtime/bin/node';
  const binary = native ? /^editor\/electron\/[a-zA-Z0-9_-][a-zA-Z0-9_. -]*\.exe$/i : /^editor\/electron\/[a-z0-9][a-z0-9._-]*$/;
  if (manifest.schema !== 1 || manifest.platform !== platform || manifest.arch !== arch ||
      (native ? arch !== 'x64' : !['x64', 'arm64'].includes(arch)) ||
      manifest.editorRoot !== 'editor/app' || manifest.node !== runtime || typeof manifest.executable !== 'string' || !binary.test(manifest.executable) ||
      !/^\d+\.\d+\.\d+$/.test(manifest.extensionVersion)) throw new Error('package');
  return { runtime: regular(directory, runtime), nodeVersion: manifest.nodeVersion, executable: regular(directory, manifest.executable),
    extension: path.join(directory, 'editor/app/extensions/autograde'), extensionVersion: manifest.extensionVersion };
}

export async function checkAssets({extension, extensionVersion}) {
  if (!fs.lstatSync(extension).isDirectory() || path.relative(extension, fs.realpathSync(extension))) throw new Error('assets');
  const pkg = read(extension, 'package.json');
  if (pkg.version !== extensionVersion || pkg.name !== 'autograde-vscode' || pkg.publisher !== 'autograde') throw new Error('assets');
  regular(root, 'autograde/local-practice-assets.mjs');
  const {practiceAssets} = await import('./local-practice-assets.mjs');
  const assets = practiceAssets(extension, pkg.autogradePythonManifestSha256);
  const runtime = JSON.parse(assets.get('resources/local-python/runtime.json'));
  if (!/^3\.12\.\d+$/.test(runtime.version) || !assets.has('resources/local-python/python.wasm') ||
      !assets.has('resources/local-python/python312.zip')) throw new Error('assets');
  regular(extension, 'out/practiceExamples.js');
  return { module: regular(extension, 'out/localPractice.js'), python: runtime.version };
}

export async function exercise(run) {
  const first = await run({entrypoint: 'main.py', files: [
    {path: 'main.py', content: [
      'import sys', 'from helper import double',
      'print(sys.version_info[:2], "결과", double(int(input())))',
      'with open("/tmp/autograde-check", "w") as f: f.write("synthetic")',
    ].join('\n')},
    {path: 'helper.py', content: 'def double(x): return x * 2'},
  ], stdin: '21\n'});
  if (first.status !== 'completed' || first.exitCode !== 0 || first.stderr !== '' || first.stdout !== '(3, 12) 결과 42\n') throw new Error('practice');
  const second = await run({entrypoint: 'main.py', files: [
    {path: 'main.py', content: 'import os\nprint(os.path.exists("/tmp/autograde-check"))'},
  ], stdin: ''});
  if (second.status !== 'completed' || second.exitCode !== 0 || second.stderr !== '' || second.stdout !== 'False\n') throw new Error('reset');
}

// Use the same parser and comparator as the installed extension. An incorrect
// learner solution must execute successfully, but fail the example comparison.
export async function exerciseExamples(run, {parsePracticeExamples, comparePracticeOutput}) {
  const examples = parsePracticeExamples('python-3.12', [
    {title: '무료 시간 직후 첫 1분', input: '31\n', output: '500\n'},
  ]);
  const sample = examples?.[0];
  if (examples?.length !== 1 || sample?.input !== '31\n' || sample.output !== '500\n') throw new Error('examples');
  for (const [formula, output, match] of [['n // 10', '0\n', false], ['(n + 9) // 10', '500\n', true]]) {
    const content = 'n = int(input()) - 30\nprint((' + formula + ') * 500)\n';
    const result = await run({entrypoint:'main.py', files:[{path:'main.py', content}], stdin:sample.input});
    if (result.status !== 'completed' || result.exitCode !== 0 || result.stderr !== '' || result.stdout !== output ||
        comparePracticeOutput(result.stdout, sample.output)?.match !== match) throw new Error('examples');
  }
}

export function runEngine(executable, spawn = spawnSync) {
  const env = Object.fromEntries(Object.entries(process.env)
    .filter(([name]) => !/^(NODE_|ELECTRON_|VSCODE_|AUTOGRADE_|LD_|DYLD_)/i.test(name)));
  // Four sequential WASI runs, each allowing 15 s startup and 5 s execution.
  const result = spawn(executable, [file, '--engine'], {cwd: root, windowsHide: true, timeout: 90_000, killSignal: 'SIGKILL',
    encoding: 'utf8', maxBuffer: 64 * 1024, env: {...env, ELECTRON_RUN_AS_NODE:'1'}});
  if (!result.error && result.status === 0 && result.stdout?.trim() === 'python-check-examples-ok') return;
  const stage = result.stdout?.trim();
  if (result.status === 2 && ['reset', 'practice', 'examples'].includes(stage)) throw new Error(stage);
  throw new Error('electron');
}

async function main() {
  const engine = process.argv[2] === '--engine';
  let stage = 'package';
  try {
    const payload = inspect(root, process.platform, process.arch);
    if (Boolean(process.versions.electron) !== engine || process.argv.length !== (engine ? 3 : 2) ||
        (!engine && payload.nodeVersion !== process.versions.node) ||
        path.relative(engine ? payload.executable : payload.runtime, fs.realpathSync(process.execPath))) throw new Error('package');
    if (engine) {
      stage = 'practice';
      const {runLocalPractice} = require(regular(payload.extension, 'out/localPractice.js'));
      await exercise(runLocalPractice);
      stage = 'examples';
      await exerciseExamples(runLocalPractice, require(regular(payload.extension, 'out/practiceExamples.js')));
      console.log('python-check-examples-ok');
      return;
    }
    stage = 'assets';
    const {python} = await checkAssets(payload);
    stage = 'electron';
    runEngine(payload.executable);
    console.log(JSON.stringify({ok:true, check:'local-python', package:process.platform === 'win32' ? 'windows-native' : 'wsl',
      arch:process.arch, extension:payload.extensionVersion, python, stdin:true, siblingImport:true, unicode:true, freshRun:true,
      practiceExamples:true}));
  } catch (error) {
    if (['reset','practice','examples'].includes(error.message)) stage = error.message;
    if (engine) console.log(stage);
    else console.log(JSON.stringify({ok:false, check:'local-python', stage, message:advice[stage]}));
    process.exitCode = 2;
  }
}

if (process.argv[1] && !path.relative(path.resolve(process.argv[1]), file)) await main();
