"""Offline profile editor for frozen installation media and source candidates."""
from html import escape
from string import Template

from scripts.portal_compact import guide


def _field(key, title, hint, *, default="", control=""):
    if not control:
        control = f'<input type="text" value="{escape(default)}">'
    attrs = f' id="{key}" required aria-describedby="{key}_hint {key}_error"'
    widget = control.replace(">", attrs + ">", 1)
    return f"""<div class="field">
<label for="{key}">{title}</label>{widget}
<small id="{key}_hint">{hint}</small><p id="{key}_error" class="error" hidden></p></div>"""


def render(version="R10.49.51", *, package=None) -> bytes:
    return _render(version, package=package, source=False)


def render_source() -> bytes:
    """Generate only a profile editor, without promising a signed installation kit."""
    return _render("소스 설치 후보", package=None, source=True)


def _render(version, *, package, source):
    style = guide._STYLE + _CSS
    if package:
        style += package.style
    script = (guide.NAVIGATION + _JS_HEAD + (_SOURCE_SUMMARY if source else _ZIP_SUMMARY)
              + _JS_FORM + (_SOURCE_RUBRIC if source else "") + _JS_DOWNLOAD)
    return _PAGE.substitute(
        version=escape(version),
        manual="#source-steps" if source else "README.md",
        manual_text="소스 설치 절차" if source else "설치 안내 원문",
        summary="설치 대상과 채점 옵션" if source else "필요한 설치 파일",
        summary_hint="서버와 채점 옵션을 선택하세요." if source else "서버를 선택하면 파일 이름이 표시됩니다.",
        notice=("이 설정 파일은 함께 검증한 새 서버 소스에서만 사용하세요. 기존 설치본과 갱신 도구에는 사용할 수 없습니다."
                if source else "설치 ZIP에는 정답이 있으므로 학생과 공유하지 마세요."),
        steps=_SOURCE_STEPS if source else _ZIP_STEPS,
        rubric=(_field("instructor_rubric_web_enabled", "교수자 루브릭 평가",
                       "사용하면 교수자가 과제별 평가 기준을 만들고 제출본의 검사 결과와 연결해 검토할 수 있습니다.",
                       control='<select><option value="off">사용 안 함</option>'
                               '<option value="on">사용</option></select>') if source else ""),
        switcher=package.links("START.html") if package else "",
        intro=("이 설치본의 기종과 판을 확인하고 나머지 항목을 입력하세요. 이 화면은 데이터를 서버로 보내지 않습니다."
               if package else "새 시험 서버의 설정 파일을 만듭니다. 모든 항목을 입력하세요. 이 화면은 데이터를 서버로 보내지 않습니다."),
        brand=guide.BRAND, style=style, style_hash=guide._hash(style),
        script=script, script_hash=guide._hash(script),
        target=package.target_field if package else _field("target", "운영체제와 CPU", "설치할 서버를 기준으로 선택하세요.", control="""
<select><option value="">서버 선택</option>
<option value="ubuntu-amd64">Ubuntu 24.04 · x86-64</option>
<option value="ubuntu-arm64">Ubuntu 24.04 · ARM64</option>
<option value="macos-arm64">macOS · Apple Silicon</option></select>"""),
        edition=package.edition_field if package else _field("edition", "계정 연동", "Google 연동판은 설치 후 별도 인증 설정이 필요합니다.",
                       control='<select><option value="standard">표준판</option>'
                               '<option value="google">Google 연동판</option></select>'),
        installation=_field("installation_id", "설치 ID", "영문 소문자, 숫자, 중간 하이픈으로 1~48자",
                            default="classroom"),
        directory=_field("install_dir", "새 설치 폴더", "서버에 아직 없는 폴더의 절대 경로를 입력하세요. "
                         "소스 폴더와 연결 경로는 피하세요."),
        web=_field("web_url", "교수자·학생 포털 주소", "HTTPS 주소와 필요한 경우 포트만 입력하세요."),
        api=_field("api_url", "IDE용 API 주소", "포털과 다른 호스트나 포트를 사용하세요."),
        networks=_field("allowed_cidrs", "접속 허용 대역", "승인된 IPv4 네트워크를 한 줄에 하나씩 입력하세요. "
                        "예를 들어 192.168.50.0/24는 한 대역, 192.168.50.7/32는 한 기기를 뜻합니다.",
                        control='<textarea rows="3"></textarea>'),
        certificate=_field("tls_certificate", "TLS 인증서 파일 경로", "서버에 있는 인증서의 절대 경로"),
        private_key=_field("tls_key", "TLS 개인키 파일 경로", "개인키의 절대 경로만 입력하세요. 키 내용은 넣지 마세요."),
        image=_field("runner_image", "채점 이미지 참조", "채점 이미지 설치 도구가 출력한 저장소 이름부터 "
                     "@sha256과 64자리 지문까지 모두 붙여 넣으세요.", control='<textarea rows="3"></textarea>'),
        workers=_field("worker_count", "동시 채점 작업자 수", "서버 자원에 맞춰 1~16 사이의 정수를 입력하세요.",
                       control='<input type="number" min="1" max="16" step="1" value="4" inputmode="numeric">'),
    ).encode()


_SOURCE_STEPS = """<ol id="source-steps"><li>설치에 필요한 모든 파일을 Git에 등록한 소스 폴더나 같은 버전의 검증된 설치 소스에서 실행하세요.
Git에 등록하지 않은 과제나 모듈은 설치 시 누락될 수 있습니다.
저장한 파일은 소스 폴더 밖에 보관하고 아래 명령의 <code>classroom.json</code>을 실제 경로로 바꾸세요.</li>
<li>설치 계획에서 서버 주소와 채점 옵션을 확인하세요.
<div class="command"><code>python3 scripts/deploy/deploy.py plan --profile classroom.json</code></div></li>
<li>설치 대상의 개발 도구와 실행 환경을 점검하세요.
<div class="command"><code>python3 scripts/deploy/deploy.py preflight --profile classroom.json</code></div></li>
<li>점검을 통과한 경우에만 새 폴더에 설치하세요. 기존 서버의 설정을 덮어쓰지 마세요.
<div class="command"><code>python3 scripts/deploy/deploy.py install --profile classroom.json</code></div></li></ol>
<p>설치 후에는 관리자 계정 생성과 서비스 시작이 필요합니다. 서버 소스의
<code>docs/operations/deployment-installers.md</code> 안내를 따르세요.</p>
"""

_ZIP_STEPS = """<ol><li>별도 경로로 받은 지문과 설치 도구 및 원본 ZIP을 대조하세요.
<a href="SHA256SUMS">파일별 지문 목록</a>은 복사 오류 확인에 사용합니다.</li>
<li>전용 폴더에 <code>Autograde-Setup.pyz</code>, <code>classroom.json</code>,
<a href="#machine">선택한 원본 ZIP</a>을 함께 놓으세요. ZIP은 풀지 않습니다.</li>
<li>일반 계정으로 이 폴더에서 터미널을 열거나 <code>cd</code>로 이동해 사전 점검을 실행하세요.
<div class="command"><code>python3.12 -ISB Autograde-Setup.pyz check</code></div></li>
<li>점검이 성공한 경우에만 설치하세요. 문제가 있으면 설정을 고친 뒤 다시 저장하고 점검하세요.
<div class="command"><code>python3.12 -ISB Autograde-Setup.pyz install</code></div></li></ol>
<p>설치 후 서버가 자동으로 시작되지 않습니다. <a href="README.md">설치 안내</a>에서 다음 단계를 확인하세요.</p>
"""

_PAGE = Template("""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src '$style_hash'; script-src '$script_hash'">
<title>수업 서버 설정 | Autograde</title><style>$style</style></head>
<body><a class="skip" href="#main">본문으로 이동</a>
<header><div class="bounds">$brand
<nav aria-label="주요 메뉴"><a href="#machine">설치 대상</a><a href="#network">접속 설정</a>
<a href="#grading">채점 환경</a><a href="#export">저장·설치</a></nav></div></header>
<div class="bounds layout">
<aside aria-label="설정 안내"><div>
<strong>기관 설치형 · 시험판</strong><span>$version</span>
<nav aria-label="설정 순서"><a href="#settings">01　장비와 설치 폴더</a>
<a href="#service">02　주소와 인증서</a><a href="#runner">03　이미지와 작업자</a>
<a href="#download">04　설정 파일 받기</a></nav>
<a class="manual" href="$manual">$manual_text <span aria-hidden="true">↗</span></a>
</div></aside>
<main id="main" tabindex="-1">$switcher
<noscript><p class="alert">설정 파일을 생성하려면 JavaScript를 켜세요.
<a href="$manual">$manual_text</a>에서 준비 사항을 확인할 수 있습니다.</p></noscript>
<form id="profile" autocomplete="off" spellcheck="false" novalidate>
<section id="machine" aria-labelledby="title">
<p id="settings" class="label">01　기관 전산 담당자용 · $version</p>
<h1 id="title">수업 서버 설정</h1>
<p>$intro</p>
<div class="grid">$target$edition</div>
<div class="bundle"><strong>$summary</strong>
<code id="archive" aria-live="polite">$summary_hint</code></div>
<div class="grid">$installation$directory</div>
<div class="alert"><strong>모의 수업 전용입니다.</strong>
비밀번호, 인증 키, 학생 정보는 입력하지 마세요. 설정은 다운로드한 파일에 남습니다.
$notice</div>
</section>
<section id="network" aria-labelledby="network-title"><p class="label" id="service">02　주소와 인증서</p>
<h2 id="network-title">접속 설정</h2>
<p>기관에서 승인한 두 주소를 입력하세요. 기본 HTTPS 포트 443은 생략합니다.
학교 DNS와 기존 프록시 설정은 변경하지 않습니다.</p>
<div class="grid">$web$api</div>$networks<div class="grid">$certificate$private_key</div>
</section>
<section id="grading" aria-labelledby="grading-title"><p class="label" id="runner">03　이미지와 작업자</p>
<h2 id="grading-title">채점 환경</h2>
<p>이 설치본은 Python 과제를 채점합니다. 서버의 Linux Docker 엔진에 맞는 승인된 이미지를 먼저 준비하세요.</p>
$image$workers$rubric
</section>
<section id="export" aria-labelledby="export-title"><p class="label" id="download">04　설정 파일 받기</p>
<h2 id="export-title">저장과 설치</h2>
<p>여기서는 입력 형식만 확인합니다. 수업과 분반은 설치 후 관리자 화면에서 등록하세요.</p>
<button type="submit" id="save" disabled>classroom.json 저장</button>
<p id="status" role="status" aria-live="polite" aria-atomic="true"></p>
<h3>설치할 서버에서 진행</h3>
$steps<a class="jump" href="#machine">설치 대상으로 돌아가기 ↑</a>
</section>
</form></main></div><script>$script</script></body></html>""")

_CSS = """
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:24px}
.field{margin-top:22px;min-width:0}
.field label{color:var(--ink)}
.field small{margin-top:6px;line-height:1.5}
input,select,textarea{width:100%;min-width:0;scroll-margin-top:2.5rem}
select,textarea{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--edge);
  border-radius:7px;min-height:44px;padding:7px 12px}
textarea{display:block;resize:vertical;overflow-wrap:anywhere}
.bundle{display:flex;align-items:baseline;gap:12px;margin-top:22px;background:var(--tint);
  border-radius:8px;padding:12px 16px;font-size:15px}
.bundle strong{color:var(--accent);flex-shrink:0}
.bundle code{min-width:0;user-select:all}
.alert{margin-top:22px}
#worker_count{max-width:10em}
#save{background:#184fb7;color:white;border:0;padding:11px 20px;margin-top:18px}
#save:hover{background:#123d8d}
#save:disabled{opacity:.6;cursor:default}
#status:empty{margin:0}
#status{color:var(--accent);font-weight:600}
.error,#status.error{color:var(--warning);background:var(--wash);padding:8px 12px;
  margin-top:6px;border-radius:6px;font-size:15px}
[aria-invalid=true]{border:2px solid var(--warning)}
ol{padding-left:21px}
li+li{margin-top:15px}
@media(max-width:780px){
  .grid{grid-template-columns:minmax(0,1fr)}
  .bundle{display:grid;grid-template-columns:minmax(0,1fr);gap:4px}
}
"""

_JS_HEAD = r"""
const form = byId('profile'), statusLine = byId('status');
const controls = [...form.querySelectorAll('input,textarea,select')];
function showArchive() {
    const target = byId('target').value;
"""

_SOURCE_SUMMARY = """
    const edition = byId('edition').value === 'google' ? 'Google 연동' : '표준';
    const rubric = byId('instructor_rubric_web_enabled').value === 'on' ? '사용' : '사용 안 함';
    byId('archive').textContent = (target || '서버 선택 필요') + ' · ' + edition + ' · 루브릭 ' + rubric;
"""

_ZIP_SUMMARY = """    byId('archive').textContent = target
        ? 'Autograde-Compact-' + byId('edition').value + '-' + target + '.zip'
        : '서버를 선택하면 파일 이름이 표시됩니다.';
"""

_JS_FORM = r"""}
function ipv4(text) {
    const parts = text.split('.');
    if (parts.length !== 4 || !parts.every(p => /^(0|[1-9]\d{0,2})$/.test(p) && +p <= 255)) return null;
    return parts.reduce((acc, p) => acc*256 + Number(p), 0);
}
function multicast(ip) {
    return ip >= 0xe0000000 && ip < 0xf0000000;
}
function originError(text) {
    const match = /^https:\/\/([a-z0-9.-]+)(?::([1-9]\d{0,4}))?$/.exec(text);
    if (!match || text.length > 512) return 'https://로 시작하는 소문자 주소를 입력하세요. 경로와 끝의 /는 제외하세요.';
    const [,host,port] = match;
    if (host.endsWith('.example.edu')) return '예시 도메인 대신 기관에서 승인한 주소를 입력하세요.';
    if (port === '443') return '기본 HTTPS 포트인 :443은 생략하세요.';
    if (+port > 65535 || [18080,18081,18082].includes(+port)) return '내부 서비스와 겹치지 않는 1~65535 포트를 사용하세요.';
    if (/^[0-9.]+$/.test(host)) {
        const ip = ipv4(host);
        if (!ip || multicast(ip)) return '서버의 IPv4 주소를 확인하세요.';
    } else if (host.length > 253 || !host.split('.').every(s => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(s))) {
        return '호스트 이름에 사용할 수 있는 영문 소문자, 숫자, 하이픈과 점을 확인하세요.';
    }
}
function networksError(lines) {
    if (lines.length > 64) return '접속 허용 대역은 최대 64개입니다.';
    const used = new Set();
    for (const [i,text] of lines.entries()) {
        const match = /^([0-9.]+)\/([1-9]|[12][0-9]|3[0-2])$/.exec(text);
        const ip = match ? ipv4(match[1]) : null;
        if (ip === null || multicast(ip)) return (i+1)+'행의 IPv4 주소와 /1~32 접두 길이를 확인하세요.';
        if (ip % 2**(32-Number(match[2]))) return (i+1)+'행에는 대역의 시작 주소를 입력하세요. 한 기기라면 /32를 사용하세요.';
        if (used.has(text)) return (i+1)+'행의 중복 대역을 지우세요.';
        used.add(text);
    }
}
function validate(values) {
    const errors = {};
    const {installation_id, install_dir, tls_certificate, tls_key, web_url, api_url, worker_count, runner_image} = values;
    if (!/^[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?$/.test(installation_id))
        errors.installation_id = '영문 소문자와 숫자를 사용하세요. 하이픈은 중간에만 넣을 수 있습니다.';
    for (const key of ['install_dir','tls_certificate','tls_key']) {
        const path = values[key];
        if (!/^\/[\p{L}\p{N}_. /-]+$/u.test(path) || path.length > 2048 ||
            path.slice(1).split('/').some(p => !p || p === '.' || p === '..' || p.trim() !== p))
            errors[key] = '/로 시작하는 절대 경로를 입력하세요. 빈 구간, . 또는 .. 경로는 사용할 수 없습니다.';
    }
    if (new TextEncoder().encode(install_dir + '/run/control.sock').length > 100)
        errors.install_dir = '설치 경로가 너무 깁니다. 제어 소켓 경로를 포함해 100바이트 이내로 줄이세요.';
    if (tls_certificate === tls_key) errors.tls_key = '인증서와 다른 개인키 파일을 지정하세요.';
    errors.web_url = originError(web_url);
    errors.api_url = originError(api_url) || (web_url === api_url ? '포털과 다른 호스트 또는 포트를 사용하세요.' : '');
    errors.allowed_cidrs = networksError(values.allowed_cidrs.split('\n'));
    if (runner_image.startsWith('registry.example.edu/'))
        errors.runner_image = '예시 저장소 대신 설치한 채점 이미지의 전체 참조를 입력하세요.';
    else if (!/^([a-z0-9][a-z0-9._-]*)(?::[1-9][0-9]{0,4})?(?:\/[a-z0-9]+(?:[._-][a-z0-9]+)*)+@sha256:[0-9a-f]{64}$/.test(runner_image)
        || runner_image.length > 512 || Number(runner_image.split('/')[0].split(':')[1]) > 65535)
        errors.runner_image = '저장소 이름과 @sha256: 뒤의 소문자 16진수 64자 지문을 확인하세요.';
    if (!/^([1-9]|1[0-6])$/.test(worker_count)) errors.worker_count = '1부터 16까지의 정수를 입력하세요.';
    for (const field of controls) {
        if (!values[field.id]) errors[field.id] = field.tagName === 'SELECT' ? '항목을 선택하세요.' : '값을 입력하세요.';
    }
    return errors;
}
function report(field, message) {
    const node = byId(field.id + '_error');
    node.textContent = message || '';
    node.hidden = !message;
    if (message) field.setAttribute('aria-invalid','true');
    else field.removeAttribute('aria-invalid');
}
function readValues() {
    return Object.fromEntries(controls.map(input => [input.id, input.value.trim()]));
}
form.addEventListener('input', () => {
    showArchive();
    statusLine.textContent = '';
    const errors = validate(readValues());
    for (const field of controls) if (field.hasAttribute('aria-invalid')) report(field, errors[field.id]);
});
form.addEventListener('submit', e => {
    e.preventDefault();
    const values = readValues(), errors = validate(values);
    for (const input of controls) report(input, errors[input.id]);
    const bad = controls.filter(input => errors[input.id]);
    statusLine.classList.toggle('error', !!bad.length);
    if (bad.length) {
        statusLine.textContent = '확인할 항목이 ' + bad.length + '개 있습니다. 표시된 값을 수정한 뒤 다시 저장하세요.';
        bad[0].focus({preventScroll:true});
        bad[0].scrollIntoView({block:'center'});
        return;
    }
    const {target, edition, installation_id, install_dir, web_url, api_url, runner_image,
           tls_certificate, tls_key, worker_count, allowed_cidrs} = values;
    const profile = {schema:'autograde.deployment.v1', deployment:'institution',
        platform:target === 'macos-arm64' ? 'macos' : 'ubuntu', google_client_enabled:edition === 'google',
        installation_id, install_dir, web_url, api_url, runner_image, tls_certificate, tls_key,
        worker_count:Number(worker_count), allowed_cidrs:allowed_cidrs.split('\n'),
        http_server:'uvicorn-asgi', instructor_assignment_languages:'python', course_keys:[]};
"""

_SOURCE_RUBRIC = """    if (values.instructor_rubric_web_enabled === 'on') profile.instructor_rubric_web_enabled = true;
"""

_JS_DOWNLOAD = r"""    const file = new Blob([JSON.stringify(profile,null,2)+'\n'], {type:'application/json'});
    const a = document.createElement('a');
    a.href = URL.createObjectURL(file);
    a.download = 'classroom.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    statusLine.textContent = '다운로드 폴더에서 classroom.json을 확인하세요. 파일명에 번호가 붙었다면 최신 파일을 구분하세요.';
});
addEventListener('pageshow',showArchive);
showArchive();
byId('save').disabled = false;
"""


if __name__ == "__main__":
    import sys
    sys.stdout.buffer.write(render_source())
