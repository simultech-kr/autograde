// Standalone seat diagnostic; distributed beside the installer and run with its bundled Node.
import https from 'node:https';
import { once } from 'node:events';
import { spawn } from 'node:child_process';
import { constants } from 'node:fs';
import * as fs from 'node:fs/promises';
import { tmpdir } from 'node:os';
import * as path from 'node:path';

const healthPaths = { portal: '/app/healthz', api: '/readyz' };
const bodyLimit = 8192;

function networkFailure(code, detail, action) {
  return { ok: false, code, detail, action };
}

function healthEndpoint(kind, baseUrl) {
  if (typeof baseUrl !== 'string' || baseUrl.length > 2048 ||
      !/^https:\/\/[^\/\\\s@?#%]+\/?$/i.test(baseUrl)) return;
  try {
    const url = new URL(baseUrl);
    if (url.port === '0' || url.origin === 'null') return;
    return new URL(healthPaths[kind], url.origin);
  } catch {
    return;
  }
}

function serviceResponse(kind, payload) {
  if (kind === 'api') return payload?.status === 'ready';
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
  const url = healthEndpoint(kind, baseUrl);
  if (!url) return networkFailure('invalid_url', '기관 HTTPS 주소가 없거나 형식이 올바르지 않습니다.',
    '경로·계정 정보·검색 문자열을 제외한 HTTPS 도메인과 포트를 지정하세요.');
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
  return { ...result, target: url.href };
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

async function main(args) {
  const [packageDir, ...options] = args;
  const overrides = new Map();
  for (let i = 0; i < options.length; i += 2) {
    if (!['--portal-url', '--api-url'].includes(options[i]) || !options[i + 1] || options[i + 1].startsWith('--')) {
      throw new Error('점검 주소 옵션과 값을 확인하세요.');
    }
    overrides.set(options[i], options[i + 1]);
  }
  if (!packageDir || packageDir.startsWith('--')) throw new Error('설치된 IDE 폴더를 지정하세요.');
  let defaults;
  try {
    defaults = JSON.parse(await fs.readFile(path.join(packageDir, 'autograde/runtime-settings.json'), 'utf8'));
  } catch {
    // Address overrides and both compiler checks still work with a missing settings file.
  }
  const service = (kind, setting) => {
    const address = overrides.get('--' + kind + '-url') ?? defaults?.[setting];
    if (!address) return networkFailure('missing_url', '배포본 설정에서 점검 주소를 읽을 수 없습니다.',
      'IDE의 autograde/runtime-settings.json을 확인하거나 --' + kind + '-url로 점검할 주소를 지정하세요.');
    return checkService(kind, address);
  };

  console.log('수업 준비 점검 · 학생 계정 없이 포털, 채점 API, C와 C++을 확인합니다.');
  const items = [
    ['학생 포털', service('portal', 'autograde.studentPortalBaseUrl')],
    ['채점 API', service('api', 'autograde.serviceBaseUrl')],
    ['C17', checkCompiler('c')],
    ['C++17', checkCompiler('cpp')],
  ];
  const results = await Promise.allSettled(items.map(([, check]) => check));
  let passed = 0;
  for (const [index, outcome] of results.entries()) {
    const result = outcome.status === 'fulfilled' ? outcome.value :
      { ok: false, code: 'probe_error', detail: '점검을 완료하지 못했습니다.', action: '점검 도구와 실행 환경을 확인하고 다시 실행하세요.' };
    if (result.ok) passed++;
    console.log(`[${result.ok ? '정상' : '확인 필요'}] ${items[index][0]} · ${result.detail}${result.target ? ' · ' + result.target : ''}`);
    if (!result.ok) console.log(`  ${result.code} · ${result.action}`);
  }
  console.log(`수업 준비 상태 · ${passed === items.length ? '준비 완료' : '확인 필요'} (${passed}/${items.length} 정상)`);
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
