// Standalone seat diagnostic; distributed beside the installer and run with its bundled Node.
import https from 'node:https';
import { once } from 'node:events';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { constants } from 'node:fs';
import * as fs from 'node:fs/promises';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import * as path from 'node:path';

const healthPaths = { portal: '/app/healthz', api: '/readyz', ideApi: '/v1/healthz' };
const settings = { portal: 'autograde.studentPortalBaseUrl', api: 'autograde.serviceBaseUrl' };
const bodyLimit = 8192;

function networkFailure(code, detail, action) {
  return { ok: false, code, detail, action };
}

export function serviceOrigin(baseUrl) {
  if (typeof baseUrl !== 'string' || baseUrl.length > 2048 ||
      !/^https:\/\/[^\/\\\s@?#%\x00-\x1f\x7f]+\/?$/i.test(baseUrl) || /:\/?$/.test(baseUrl)) return;
  try {
    const url = new URL(baseUrl);
    if (url.port === '0' || url.origin === 'null') return;
    return url.origin;
  } catch {
    return;
  }
}

function invalidOrigin() {
  return networkFailure('invalid_url', '기관 HTTPS 주소가 없거나 형식이 올바르지 않습니다.',
    '경로·계정 정보·검색 문자열을 제외한 HTTPS 도메인과 포트를 지정하세요.');
}

function serviceResponse(kind, payload) {
  if (kind === 'api') return payload?.status === 'ready';
  if (kind === 'ideApi') return payload?.status === 'ok' && payload.service === 'autograde-ide-api' &&
    payload.contract_version === '1' && Object.keys(payload).length === 3;
  return payload?.ok === true && payload.service === 'autograde-instructor-web' && payload.contract_version === '1';
}

function statusFailure(status) {
  const detail = `서버가 HTTP ${status}을 반환했습니다.`;
  if (status >= 300 && status < 400)
    return networkFailure('redirect', detail, '프록시에서 상태 확인 경로를 로그인 화면이나 다른 주소로 보내는지 확인하세요.');
  if (status === 401 || status === 403)
    return networkFailure('unauthorized', detail, '상태 확인 경로를 학생 계정 없이 조회할 수 있도록 인증 설정을 확인하세요.');
  if (status === 404)
    return networkFailure('not_found', detail, '포털·API 주소와 Nginx의 상태 확인 경로를 확인하세요.');
  if ([502, 503, 504].includes(status))
    return networkFailure('service_unavailable', detail, '서비스 준비 상태와 Nginx의 전달 대상을 확인하세요.');
  return networkFailure('http_error', detail, '기관 서버의 상태 응답과 프록시 로그를 확인하세요.');
}

function connectionFailure(code, timedOut) {
  if (timedOut || code === 'ETIMEDOUT')
    return networkFailure('timeout', '응답 제한 시간을 초과했습니다.', '좌석의 네트워크와 방화벽, 서버 응답 상태를 확인하세요.');
  if (code === 'ENOTFOUND' || code === 'EAI_AGAIN')
    return networkFailure('dns_error', '서버 이름을 찾을 수 없습니다.', '기관 도메인과 이 좌석의 DNS 설정을 확인하세요.');
  if (code === 'ECONNREFUSED')
    return networkFailure('connection_refused', '서버가 연결을 거부했습니다.', '기관 서버의 리스너, 포트와 방화벽을 확인하세요.');
  if (code === 'CERT_HAS_EXPIRED')
    return networkFailure('tls_expired', 'HTTPS 인증서의 유효기간이 지났습니다.', '좌석 시각과 기관 서버의 인증서 갱신·적용 상태를 확인하세요.');
  if (code === 'CERT_NOT_YET_VALID')
    return networkFailure('tls_not_yet_valid', 'HTTPS 인증서의 유효기간이 시작되지 않았습니다.', '좌석 시각과 서버에 적용한 인증서의 유효기간을 확인하세요.');
  if (code === 'ERR_TLS_CERT_ALTNAME_INVALID')
    return networkFailure('tls_name_mismatch', '인증서의 이름이 서버 주소와 일치하지 않습니다.', '기관이 발급한 인증서에 맞는 HTTPS 도메인을 사용하세요.');
  if (['DEPTH_ZERO_SELF_SIGNED_CERT', 'SELF_SIGNED_CERT_IN_CHAIN', 'UNABLE_TO_VERIFY_LEAF_SIGNATURE',
       'UNABLE_TO_GET_ISSUER_CERT', 'UNABLE_TO_GET_ISSUER_CERT_LOCALLY', 'CERT_UNTRUSTED'].includes(code))
    return networkFailure('tls_untrusted', 'HTTPS 인증서 체인을 신뢰할 수 없습니다.', '기관 서버의 중간 인증서와 좌석의 신뢰 인증기관 설정을 확인하세요.');
  if (/^(CERT_|ERR_TLS_|ERR_SSL_)/.test(code ?? '') || code === 'EPROTO')
    return networkFailure('tls_error', 'HTTPS 인증 또는 협상에 실패했습니다.', '서버의 TLS 설정과 인증서를 확인하세요.');
  return networkFailure('connection_error', '서버 연결 또는 응답 읽기에 실패했습니다.', '주소, 네트워크 연결 및 기관 서버 상태를 확인하세요.');
}

/** Check only the public status contract. No redirects, cookies, tokens or student submissions. */
export async function checkService(kind, baseUrl, { timeoutMs = 5000, ca } = {}) {
  if (!Object.hasOwn(healthPaths, kind)) throw new Error('Unknown service kind');
  const origin = serviceOrigin(baseUrl);
  if (!origin) return invalidOrigin();
  const url = new URL(healthPaths[kind], origin);
  const signal = AbortSignal.timeout(timeoutMs);
  const wrongService = () => networkFailure('invalid_response', 'Autograde 상태 확인 응답을 확인하지 못했습니다.',
    '포털·API 주소와 포트, 프록시가 연결한 서비스를 확인하세요.');
  let request;
  let response;
  let result;
  try {
    request = https.get(url, { signal, agent: false, rejectUnauthorized: true, ca,
      headers: { Accept: 'application/json', 'Accept-Encoding': 'identity' } });
    // ClientRequest can also emit an error *after* headers (including on timeout).
    request.on('error', error => response?.destroy(error));
    [response] = await once(request, 'response', { signal });
    if (response.statusCode !== 200) {
      result = statusFailure(response.statusCode);
    } else if (response.headers['content-type']?.split(';')[0].trim().toLowerCase() !== 'application/json' ||
               (response.headers['content-encoding'] ?? 'identity').toLowerCase() !== 'identity') {
      result = wrongService();
    } else {
      const chunks = [];
      let size = 0;
      for await (const chunk of response) {
        size += chunk.length;
        if (size > bodyLimit) break;
        chunks.push(chunk);
      }
      let payload;
      if (size <= bodyLimit) {
        try { payload = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks))); }
        catch { /* A login page or malformed health payload is not a ready service. */ }
      }
      result = serviceResponse(kind, payload)
        ? { ok: true, code: 'ok', detail: 'HTTPS 연결 및 상태 응답 정상', action: '' } : wrongService();
    }
  } catch (error) {
    result = connectionFailure(error.code, signal.aborted);
  } finally {
    request?.destroy();
  }
  return result;
}

// Validate the pair before starting any network request. A valid requested
// address which differs from a pinned setting only blocks its own service.
export async function checkClassroomEndpoints({ portal, api, defaults }, { service = checkService, options } = {}) {
  const web = serviceOrigin(portal), grading = serviceOrigin(api);
  if (!web || !grading) {
    function reason(value, valid) {
      if (valid) return networkFailure('not_run', '다른 점검 주소에 문제가 있어 연결을 보류했습니다.',
        '포털과 API의 HTTPS 주소를 확인한 뒤 다시 점검하세요.');
      if (value == null || value === '') return networkFailure('missing_url', '점검 주소를 읽을 수 없습니다.',
        '배포본의 autograde/runtime-settings.json 또는 점검 옵션에서 포털과 API 주소를 모두 지정하세요.');
      return invalidOrigin();
    }
    return { portal: reason(portal, web), api: reason(api, grading) };
  }
  async function probe(kind, address) {
    if (defaults !== undefined && serviceOrigin(defaults?.[settings[kind]]) !== address) {
      return networkFailure('settings_mismatch', '설치한 IDE의 기본 주소와 점검 주소가 일치하지 않습니다.',
        '입력한 주소와 기관 서버 설정 또는 배포본의 ' + settings[kind] + ' 값을 대조하세요.');
    }
    try {
      // Both listeners can answer /readyz. Require the IDE-specific contract too.
      const [ready, route] = await Promise.all([service(kind, address, options),
        kind === 'api' ? service('ideApi', address, options) : undefined]);
      if (!ready.ok || kind === 'portal') {
        const { ok, code, detail, action } = ready;
        return { ok, code, detail, action };
      }
      if (route.ok) return { ok: true, code: 'ok', detail: '서버 준비 및 IDE API 연결 확인', action: '' };
      const action = ['not_found', 'invalid_response'].includes(route.code)
        ? '채점 API 포트, Nginx의 /v1/ 전달 대상과 서버의 /v1/healthz 지원 여부를 확인하세요.'
        : route.action;
      return networkFailure(route.code, 'IDE API 경로 /v1/healthz · ' + route.detail, action);
    } catch {
      return networkFailure('service_error', '연결 점검을 완료하지 못했습니다.', '기관 HTTPS 주소와 네트워크 연결을 확인하세요.');
    }
  }
  const [portalResult, apiResult] = await Promise.all([probe('portal', web), probe('api', grading)]);
  return { portal: portalResult, api: apiResult };
}

// Use the Linux IDE's nativePractice.ts compiler paths and language standards.
const languageProbes = {
  c: {
    label: 'C17', names: ['cc', 'clang', 'gcc'], file: 'probe.c', standard: 'c17',
    source: '#include <stdio.h>\n_Static_assert(__STDC_VERSION__ >= 201710L, "C17");\nint main(void) { printf("%d\\n", 6 * 7); return 0; }\n',
  },
  cpp: {
    label: 'C++17', names: ['c++', 'clang++', 'g++'], file: 'probe.cpp', standard: 'c++17',
    source: '#include <iostream>\n#include <optional>\nint main() { std::optional<int> n = 6; std::cout << n.value() * 7 << "\\n"; }\n',
  },
};

// GCC/Clang may start a separate compiler or linker; stop the whole probe on timeout.
function runProbeProcess(command, args, cwd, timeoutMs) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, {
      cwd, detached: true, stdio: ['ignore', 'pipe', 'pipe'],
      env: { PATH: process.env.PATH, LC_ALL: 'C', TMPDIR: cwd, HOME: cwd },
    });
    let stdout = '', stderr = '', timedOut = false;
    child.stdout.setEncoding('utf8').on('data', chunk => { if (stdout.length < 128) stdout += chunk.slice(0, 128 - stdout.length); });
    child.stderr.setEncoding('utf8').on('data', chunk => { if (stderr.length < 4096) stderr += chunk.slice(0, 4096 - stderr.length); });
    const timer = setTimeout(() => {
      timedOut = true;
      try { process.kill(-child.pid, 'SIGKILL'); }
      catch (error) { if (error.code !== 'ESRCH') reject(error); }
    }, timeoutMs);
    child.once('error', error => { clearTimeout(timer); resolve({ error, timedOut }); });
    child.once('close', (status, signal) => { clearTimeout(timer); resolve({ status, signal, stdout, stderr, timedOut }); });
  });
}

function probeFailure(code, detail, action) { return { ok: false, code, detail, action }; }

export async function checkCompiler(kind, {
  compilerDir = '/usr/bin', tempRoot = tmpdir(), compileTimeoutMs = 20000, runTimeoutMs = 3000,
} = {}) {
  const spec = languageProbes[kind];
  if (kind !== 'c' && kind !== 'cpp') throw new TypeError('Unsupported compiler probe');
  let compiler;
  for (const name of spec.names) {
    const file = path.join(compilerDir, name);
    try {
      await fs.access(file, constants.X_OK);
      if ((await fs.stat(file)).isFile()) { compiler = file; break; }
    } catch (error) {
      if (!['ENOENT', 'ENOTDIR', 'EACCES'].includes(error.code)) {
        return probeFailure('compiler_unavailable', '컴파일러 경로 확인 실패', '시스템 컴파일러의 경로와 접근 권한을 확인하세요.');
      }
    }
  }
  if (!compiler) return probeFailure('compiler_missing', spec.label + ' 실행 가능한 컴파일러 없음',
    '좌석 관리자에게 Ubuntu ' + (kind === 'c' ? 'gcc 또는 clang' : 'g++ 또는 clang++') + ' 개발 도구 설치와 실행 권한 확인을 요청하세요.');
  const name = path.basename(compiler);
  let work;
  try {
    work = await fs.mkdtemp(path.join(tempRoot, 'autograde-toolchain-'));
    await fs.writeFile(path.join(work, spec.file), spec.source, { flag: 'wx', mode: 0o600 });
    const args = ['-std=' + spec.standard, spec.file, '-o', 'probe'];
    if (kind === 'c') args.push('-lm');
    const build = await runProbeProcess(compiler, args, work, compileTimeoutMs);
    if (build.timedOut) return probeFailure('compile_timeout', name + ' 컴파일 시간 초과', '좌석의 CPU·디스크 부하를 확인하고 다시 점검하세요.');
    if (build.error || build.status !== 0) {
      const diagnostic = build.stderr ?? '';
      if (build.error?.code === 'ENOSPC' || /no space left on device|disk quota exceeded/i.test(diagnostic)) {
        return probeFailure('compile_no_space', spec.label + ' 빌드 공간 부족', '점검 임시 폴더가 있는 디스크의 여유 공간과 사용자 할당량을 확인하세요.');
      }
      // Only echo a header from our fixed examples; compiler output may contain private paths.
      const header = diagnostic.match(/fatal error:\s*['"<]?(stdio\.h|iostream|optional)['">]?:?\s+(?:no such file or directory|file not found)/i);
      if (header) return probeFailure('standard_header_missing', spec.label + ' 표준 헤더 누락 (' + header[1] + ')',
        kind === 'c' ? '좌석 관리자에게 libc6-dev 헤더의 설치·검색 경로 확인을 요청하세요.' :
          '좌석 관리자에게 설치된 C++ 컴파일러와 호환되는 표준 라이브러리 개발 헤더를 확인해 달라고 요청하세요.');
      if (/cannot (?:find|execute) [`'"‘]?ld(?:\.\w+)?[`'"’]?(?=[:\s]|$)|executable ["']ld["'] doesn't exist/i.test(diagnostic)) {
        return probeFailure('linker_missing', spec.label + ' 링커를 찾을 수 없음', '좌석 관리자에게 binutils 또는 컴파일러가 사용하는 링커의 설치·실행 경로 확인을 요청하세요.');
      }
      if (/(?:cannot find|unable to find library) -l\S|(?:cannot find|cannot open) \S*crt\S*\.o|linker command failed|ld returned \d+ exit status/i.test(diagnostic)) {
        return probeFailure('link_failed', spec.label + ' 예제 링크 실패', '시스템 시작 파일과 C/C++ 표준 라이브러리의 개발 패키지 및 링커 검색 경로를 확인하세요.');
      }
      return probeFailure('compile_failed', spec.label + ' 예제 컴파일·링크 실패 (' + name + ', ' +
        (build.error?.code || build.signal || '종료 ' + build.status) + ')', '컴파일러, 표준 라이브러리 개발 헤더와 링커 설치를 확인하세요.');
    }
    const run = await runProbeProcess('./probe', [], work, runTimeoutMs);
    if (run.timedOut) return probeFailure('run_timeout', spec.label + ' 예제 실행 시간 초과', '좌석의 실행 환경과 부하를 확인하세요.');
    if (run.error || run.status !== 0) return probeFailure('run_failed', spec.label + ' 실행 실패 (' +
      (run.error?.code || run.signal || '종료 ' + run.status) + ')', '임시 경로의 실행 권한과 런타임 라이브러리를 확인하세요.');
    if (run.stdout !== '42\n') return probeFailure('output_mismatch', spec.label + ' 예제의 출력값 불일치', '좌석의 컴파일러와 런타임 구성을 확인하세요.');
    return { ok: true, code: 'ok', detail: spec.label + ' 컴파일·실행 및 출력 42 확인 (' + name + ')', action: '' };
  } catch {
    return probeFailure('workspace_failed', '점검 임시 폴더 또는 파일 사용 실패', '임시 폴더의 권한과 디스크 공간을 확인하세요.');
  } finally {
    if (work) {
      try { await fs.rm(work, { recursive: true, force: true, maxRetries: 2 }); }
      catch { return probeFailure('cleanup_failed', '컴파일 점검 임시 폴더 정리 실패', '좌석 관리자에게 임시 폴더의 소유권과 디스크 상태 확인을 요청하세요.'); }
    }
  }
}

// This file also ships standalone with the Ubuntu installer. The Windows and
// WSL2 probes import the same reviewed digests, independent of the local build.
export function practiceDigests(version) {
  // These builds use the four reviewed Python files from 0.5.38.
  // 0.5.39 was VSIX-only. Never infer support from a version range.
  if (['0.5.34', '0.5.36', '0.5.38', '0.5.40', '0.5.41', '0.5.42'].includes(version)) return {
    runner: 'c0d2488b166175723dd614ad26052e50660a1c5c9fb25b88a1e62b7200540153',
    examples: '0c84280fdb7de1cd64daedfdfdec53070524b023417aecf26bd390aec1d3762a',
  };
  if (typeof version === 'string' && /^0\.5\.(2[6-9]|3[0-3])$/.test(version)) return {
    runner: '831b6ca62e6d39e605a2bb1e42fb14cdea6f256ea9180e4992e9fd265577907e',
  };
  throw new Error('Unreviewed IDE version');
}

const pythonPins = {
  worker: 'ae8be2827dcbb7144dacf532bc542e451fc687be1d524be183cec5a1bb3adbc3',
  runtime: '93d9137edb6493c60e9c802198c5851764b8a1812817e45286c4574a9709dd6d',
};

// Packaging uses this same list before writing a release. A new runner must
// have its own reviewed digest even if the runtime manifest is unchanged.
export function practiceFiles(version) {
  const { runner, examples } = practiceDigests(version);
  return {
    'out/localPractice.js': runner,
    ...(examples ? { 'out/practiceExamples.js': examples } : {}),
    'resources/local-practice-worker.mjs': pythonPins.worker,
    'resources/local-python/runtime.json': pythonPins.runtime,
  };
}

async function readPackageFile(root, relative, digest) {
  const file = path.join(root, relative);
  const stat = await fs.lstat(file);
  if (!stat.isFile() || stat.size > 32 * 1024 * 1024 || await fs.realpath(file) !== file) {
    throw new Error('Invalid package file');
  }
  const bytes = await fs.readFile(file);
  if (digest && createHash('sha256').update(bytes).digest('hex') !== digest) {
    throw new Error('Package file changed');
  }
  return bytes;
}

export async function checkBundledPython(packageDir) {
  const reinstall = '좌석 관리자에게 승인된 IDE 배포본과 점검 도구의 버전을 확인하고 재설치해 달라고 요청하세요.';
  let extension, version, pins;
  try {
    const root = await fs.realpath(packageDir);
    const manifest = JSON.parse(await readPackageFile(root, 'linux-package.json'));
    const prefix = 'editor/app/extensions/autograde/';
    extension = path.join(root, prefix);
    const pkg = JSON.parse(await readPackageFile(root, prefix + 'package.json'));
    version = pkg.version;
    if (manifest.platform !== 'linux' || manifest.editorRoot !== 'editor/app' ||
        manifest.extensionVersion !== version || !/^\d+\.\d+\.\d+$/.test(version) ||
        pkg.publisher !== 'autograde' || pkg.name !== 'autograde-vscode' ||
        pkg.autogradePythonManifestSha256 !== pythonPins.runtime) {
      return probeFailure('python_bundle_mismatch', '설치된 IDE와 Python 확장 정보가 맞지 않습니다.', reinstall);
    }
    pins = practiceDigests(version);
    const runtime = prefix + 'resources/local-python/';
    let index;
    for (const [file, sha] of Object.entries(practiceFiles(version))) {
      const verified = await readPackageFile(root, prefix + file, sha);
      if (file === 'resources/local-python/runtime.json') index = JSON.parse(verified);
    }
    for (const [name, digest] of Object.entries(index.files)) await readPackageFile(root, runtime + name, digest);
  } catch (error) {
    return error.code === 'ENOENT'
      ? probeFailure('python_missing', 'IDE에 내장된 Python 파일이 없습니다.', reinstall)
      : probeFailure('python_bundle_invalid', 'Python 실행 파일 또는 표준 라이브러리 검증 실패', reinstall);
  }
  try {
    // Same child process, WASI memory filesystem and time limits as student
    // practice. No system Python, workspace, credential or server is used.
    const load = createRequire(import.meta.url);
    const { runLocalPractice } = load(path.join(extension, 'out/localPractice.js'));
    const result = await runLocalPractice({
      entrypoint: 'main.py', stdin: '21\n',
      files: [
        { path: 'main.py', content: 'import sys\nfrom helper import twice\nprint(sys.version_info[:2], "결과", twice(int(input())))' },
        { path: 'helper.py', content: 'def twice(value): return 2 * value' },
      ],
    });
    if (result.status === 'timeout')
      return probeFailure('python_timeout', 'Python 예제 실행 시간 초과', '좌석의 CPU와 메모리 부하를 확인한 뒤 다시 점검하세요.');
    if (result.status !== 'completed' || result.exitCode !== 0 || result.stdout !== '(3, 12) 결과 42\n' || result.stderr)
      return probeFailure('python_run_failed', 'Python 버전·입력·모듈·출력 확인 실패', reinstall);
    if (pins.examples) {
      const { comparePracticeOutput } = load(path.join(extension, 'out/practiceExamples.js'));
      const sample = await runLocalPractice({
        entrypoint: 'main.py', stdin: '31\n',
        files: [{ path: 'main.py', content: 'n = max(0, int(input()) - 30)\nprint(((n + 9) // 10) * 500)' }],
      });
      if (sample.status !== 'completed' || sample.exitCode !== 0 || sample.stderr || sample.stdout !== '500\n' ||
          !comparePracticeOutput(sample.stdout, '500\n').match || comparePracticeOutput('0\n', sample.stdout).match)
        return probeFailure('python_examples_failed', '공개 예제 출력 일치·불일치 확인 실패', reinstall);
    }
    const [major, minor, patch] = version.split('.').map(Number);
    const note = major === 0 && (minor < 5 || (minor === 5 && patch < 28))
      ? ' · Python 강의자료 동기화와 새 입력 화면을 함께 사용하려면 확장 0.5.28 이상이 포함된 IDE가 필요합니다.' : '';
    return { ok: true, code: 'ok', detail: '내장 실행 · 입력 21 → 결과 42 · 확장 ' + version + note +
      (pins.examples ? ' · 공개 예제 31 → 500 및 오답 구분 확인' : ''), action: '' };
  } catch {
    return probeFailure('python_run_failed', 'IDE의 Python 실행기를 시작하지 못했습니다.', reinstall);
  }
}

// Ubuntu 0.5.40 supports an optional root-owned institution profile. Verify
// the self-contained parser before use and import the exact bytes checked.
// Never resolve a module or its dependencies through a student directory.
const linuxEndpointsDigest = '80a186552ea3b9a38d88f8862011d04c0fed07ddf8477177ec41d719e936c03b';
export async function installedLinuxSettings(packageDir, io) {
  let defaults;
  let root;
  try { root = await fs.realpath(packageDir); }
  catch { throw new Error('설치된 IDE 폴더를 확인하세요.'); }
  try {
    defaults = JSON.parse(await readPackageFile(root, 'autograde/runtime-settings.json'));
  } catch {
    // Older diagnostics allow explicit URLs without a defaults file.
  }
  try {
    let manifest;
    try { manifest = JSON.parse(await readPackageFile(root, 'linux-package.json')); }
    catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
    if (!['0.5.40', '0.5.41', '0.5.42'].includes(manifest?.extensionVersion)) {
      // A missing or downgraded manifest must not bypass a managed profile.
      try { await fs.lstat(path.join(root, 'autograde/linux-endpoints.mjs')); }
      catch (error) { if (error.code === 'ENOENT') return defaults; throw error; }
      throw new Error('Unexpected launcher version');
    }
    if (manifest.platform !== 'linux' || !defaults || typeof defaults !== 'object' || Array.isArray(defaults)) {
      throw new Error('Invalid launcher settings');
    }
    const bytes = await readPackageFile(root, 'autograde/linux-endpoints.mjs', linuxEndpointsDigest);
    const { applyLinuxEndpoints } = await import('data:text/javascript;base64,' + bytes.toString('base64'));
    return applyLinuxEndpoints(defaults, io);
  } catch {
    throw new Error('기관 서버 설정 또는 설치본을 확인하세요. /etc/autograde/institution-discovery.json과 IDE 점검 도구의 버전을 확인하세요.');
  }
}

async function main(args) {
  const [packageDir, ...options] = args;
  const overrides = new Map();
  for (let i = 0; i < options.length; i++) {
    const key = options[i];
    if (key === '--verify-settings' && !overrides.has(key)) {
      overrides.set(key, true);
      continue;
    }
    if (!['--portal-url', '--api-url', '--practice'].includes(key) || overrides.has(key) ||
        !options[i + 1] || options[i + 1].startsWith('--')) {
      throw new Error('점검 옵션과 값을 확인하세요.');
    }
    overrides.set(key, options[++i]);
  }
  if (!packageDir || packageDir.startsWith('--')) throw new Error('설치된 IDE 폴더를 지정하세요.');
  const practice = overrides.get('--practice') ?? 'native';
  if (!['native', 'python', 'all'].includes(practice)) throw new Error('--practice는 native, python, all 중 하나를 지정하세요.');
  const defaults = await installedLinuxSettings(packageDir);
  const strict = overrides.has('--verify-settings');
  const temporary = !strict && Object.entries(settings).some(([kind, key]) => {
    const override = serviceOrigin(overrides.get('--' + kind + '-url'));
    return override && override !== serviceOrigin(defaults?.[key]);
  });
  if (temporary) console.log('임시 주소 점검 · 설치된 IDE의 기본 주소를 확인하지 않았습니다. 기본 주소와 대조하려면 --verify-settings를 지정하세요.');
  const endpoints = checkClassroomEndpoints({
    portal: overrides.get('--portal-url') ?? defaults?.[settings.portal],
    api: overrides.get('--api-url') ?? defaults?.[settings.api],
    defaults: strict ? (defaults ?? {}) : undefined,
  });

  const languages = { native: 'C/C++', python: 'Python', all: 'Python과 C/C++' };
  console.log('수업 준비 점검 · 학생 계정 없이 포털, 채점 API, ' + languages[practice] + ' 실습 환경을 확인합니다.');
  const items = [
    ['학생 포털', endpoints.then(result => result.portal)],
    ['채점 API', endpoints.then(result => result.api)],
  ];
  if (practice !== 'native') items.push(['Python 3.12', checkBundledPython(packageDir)]);
  if (practice !== 'python') items.push(['C17', checkCompiler('c')], ['C++17', checkCompiler('cpp')]);
  const results = await Promise.allSettled(items.map(([, check]) => check));
  let passed = 0;
  for (const [index, outcome] of results.entries()) {
    const result = outcome.status === 'fulfilled' ? outcome.value :
      { ok: false, code: 'probe_error', detail: '점검을 완료하지 못했습니다.', action: '점검 도구와 실행 환경을 확인하고 다시 실행하세요.' };
    if (result.ok) passed++;
    console.log(`[${result.ok ? '정상' : '확인 필요'}] ${items[index][0]} · ${result.detail}`);
    if (!result.ok) console.log(`  ${result.code} · ${result.action}`);
  }
  const summary = temporary ? '임시 주소 점검' : '수업 준비 상태';
  const completed = temporary ? '점검 통과' : '준비 완료';
  console.log(`${summary} · ${passed === items.length ? completed : '확인 필요'} (${passed}/${items.length} 정상)`);
  return passed === items.length ? 0 : 2;
}

if (import.meta.main) {
  try {
    process.exitCode = await main(process.argv.slice(2));
  } catch (error) {
    console.error('수업 준비 점검 중단 ·', error.message);
    process.exitCode = 1;
  }
}
