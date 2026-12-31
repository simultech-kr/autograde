"""A script-free, edition-specific START.html for the Ubuntu institution handoff."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import re

_RELEASE = "43753621c90a"
_COURSE_RELEASE = "ac34029ae9c2"
_BOARD_RELEASE = "f199b2ad85c3"
_SEAT_RELEASE = "2dd0e0b5835f"
_FIRST_CLASS = "7b9bba1fb0d4"
_INSTALLER = "Autograde-Install.pyz"
_EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
_CPUS = {"amd64": "Intel·AMD 64비트", "arm64": "ARM 64비트"}

_CSS = """
:root{color-scheme:light dark;--paper:#fff;--fg:#14263d;--dim:#4b6074;--line:#d7e0ea;--soft:#f5f8fb;
 --blue:#1059b3;--hint:#eef5ff;--focus:#b95400;--offset:88px}
*{box-sizing:border-box}
html{font:16px/1.65 system-ui,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;scroll-padding-top:var(--offset)}
body{margin:0;color:var(--fg);background:var(--paper);word-break:keep-all;overflow-wrap:anywhere}
header{position:sticky;top:0;background:var(--paper);z-index:2;border-bottom:1px solid var(--line)}
.bar,main,footer{width:min(1024px,92%);margin:auto}
.bar,.brand,nav,nav a,footer,.route{display:flex;align-items:center}
.bar,footer{justify-content:space-between;gap:20px}
.bar{min-height:66px}
a{color:var(--blue);text-underline-offset:4px}
a:focus-visible,summary:focus-visible,pre:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
.brand{gap:10px;text-decoration:none;color:inherit;letter-spacing:-.035em;font-weight:750;font-size:21px}
.brand span{font-size:13px;letter-spacing:0;font-weight:600;border-left:1px solid var(--line);padding-left:10px;color:var(--dim)}
.brand svg{width:30px;color:var(--blue)}
nav{align-self:stretch;gap:24px}
nav a{min-height:44px;height:100%;font-weight:650;font-size:15px;text-decoration:none;
 color:var(--dim);border-bottom:3px solid transparent;padding:4px 2px 1px}
nav a:hover,body:has(#verify:target) [href="#verify"],body:has(#install:target) nav [href="#install"],
body:has(#lesson:target) nav [href="#lesson"],body:has(#backup:target) nav [href="#backup"]{
 border-color:var(--blue);color:var(--blue)}
main{padding:44px 0 56px}
h1,h2,h3,p,ul,ol,dl,dd,pre{margin:0}
h1,h2,h3{line-height:1.35;letter-spacing:-.035em}
h1{font-size:clamp(26px,3.3vw,36px);margin:8px 0 10px;letter-spacing:-.045em}
h2{font-size:25px;margin-bottom:18px}
h2 span{font-size:18px;margin-right:12px;letter-spacing:0}
h3{font-size:19px;margin:24px 0 8px}
.eyebrow,h2 span,.route{font-weight:650;color:var(--blue)}
.eyebrow,.route,footer{font-size:14px}
.lead,footer,summary,.note{color:var(--dim)}
.lead{font-size:17px}
.profile,.check{display:grid;gap:16px}
.profile{grid-template-columns:repeat(3,1fr);padding:18px 0;margin:24px 0 16px;
 border-block:1px solid var(--line)}
.profile div+div{padding-left:24px;border-left:1px solid var(--line)}
.profile dt,.note{font-size:14px}
.profile dt{color:var(--dim)}
.profile dd{font-weight:650;margin-top:2px}
.route{gap:12px;flex-wrap:wrap;min-height:44px}
.route a{padding:9px 14px;min-height:44px;border:1px solid var(--line);border-radius:6px;text-decoration:none}
.route a:hover{background:var(--hint);border-color:var(--blue)}
section{margin-top:34px}
section+section{margin-top:40px;border-top:1px solid var(--line);padding-top:32px}
p+p,li+li,ul,ol,details{margin-top:10px}
ul,ol{padding-left:1.4em}li::marker{color:var(--blue);font-weight:650}
.check{grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px 40px}
.check h3{margin:0 0 6px}
.check p{color:var(--dim)}
.check>div{padding-top:14px;border-top:1px solid var(--line)}
.notice{background:var(--hint);border-left:3px solid var(--blue);padding:16px 20px;margin:16px 0}
pre,.pins{border:1px solid var(--line);border-radius:7px;background:var(--soft)}
pre{white-space:pre-wrap;overflow-wrap:anywhere;word-break:normal;user-select:all;padding:14px 18px;margin:12px 0}
code,.pins dd,pre{font:14px/1.6 ui-monospace,Consolas,monospace}
p code,li code{color:var(--blue);font-size:.93em}
summary{cursor:pointer;padding:10px 0;min-height:44px;font-weight:650;font-size:15px}
summary:hover{color:var(--blue)}
.pins{padding:16px 20px;font-size:14px}
.pins dt{font-weight:650}.pins dt:not(:first-child){margin-top:10px}
.pins dd{color:var(--dim);user-select:all}
footer{border-top:1px solid var(--line);padding:14px 0 24px;flex-wrap:wrap;gap:6px}
footer a{padding:10px 0;font-weight:650}
@media(max-width:780px){
 :root{--offset:118px}
 .bar{display:block}.brand{min-height:52px;font-size:19px}.brand svg{width:26px}
 nav{gap:22px}nav a{min-height:46px}
 main{padding-top:28px}.profile div+div{padding-left:12px}
 .check{grid-template-columns:1fr}
}
@media(max-width:560px){
 .bar,main,footer{width:calc(100% - 36px)}
 nav{justify-content:space-between;gap:4px}nav a{font-size:14px;padding-inline:0}
 main{font-size:15px}.lead{font-size:16px}
 h2{font-size:22px}h3{font-size:18px}
 .profile{grid-template-columns:1fr;gap:6px;padding:14px 0;margin:18px 0 8px}
 .profile div{display:grid;grid-template-columns:80px minmax(0,1fr);align-items:baseline}
 .profile div+div{border:0;padding:0}.profile dd{margin:0}
 .route{gap:8px}.route a{padding:10px 8px}
 section{margin-top:24px}section+section{margin-top:30px;padding-top:24px}
 .notice,pre,.pins{padding:12px 14px}code,.pins dd{font-size:13px}
}
@media(prefers-color-scheme:dark){:root{--paper:#101923;--soft:#19273a;--fg:#edf4ff;
 --dim:#bfcee1;--line:#405067;--blue:#96c7ff;--hint:#192f49;--focus:#ffce81}}
@media print{
 :root{color-scheme:light;--fg:#111;--dim:#222;--blue:#152e55;--paper:#fff;--soft:#fff;--hint:#fff}
 header,.route,footer a{display:none}main,footer{width:100%;padding:0}
 body{font-size:10pt}h2,h3,summary{break-after:avoid}pre,li,.notice,.check>div{break-inside:avoid}
 details:not([open])>*:not(summary){display:block}details::details-content{content-visibility:visible}
}
"""


def _command(step, text):
    return f'<pre tabindex="0"><code data-step="{step}">{escape(text, quote=False)}</code></pre>'


_LESSON = """<div class="check">
<div><h3>과제 수령과 재제출</h3><p>각 좌석에서 학생 포털과 IDE에 연결하세요. 한 학생은 과제를 수령하고 제출한 뒤 답안을 수정해 재제출합니다.
최신 점수와 이전 최고점을 대조하고 두 번째 학생은 미제출 상태로 둡니다.</p></div>"""
_COURSE_LESSON = """<h3>첫 과제의 수락과 제출 구분하기</h3>
<p>가상 학생 두 명이 수강 중인 분반에 새 Python 과제를 공개하세요. 교수자는 <strong>수업 개요 → 진행 중인 과제</strong>에서
제목과 마감을 확인하고, 아래 단계를 마칠 때마다 화면을 새로고침하세요.</p>
<ol>
<li><strong>수락</strong> · 첫 학생만 수령 코드를 IDE에 입력합니다. 아직 제출하지 않았다면 IDE 수락 1명, 전체 제출 0명, 미제출 2명입니다.</li>
<li><strong>공식 제출</strong> · 첫 학생이 답안을 제출합니다. 전체 제출 1명, 미제출 1명으로 바뀌면 <strong>제출 현황</strong>에서 두 학생의 상태를 확인하세요.</li>
<li><strong>재제출</strong> · 점수가 공개되면 첫 학생이 답안을 수정해 다시 제출합니다. 제출 횟수가 늘어도 전체 제출은 1명입니다.</li>
</ol>
<div class="check">
<div><h3>최신 점수와 이전 최고점</h3><p>학생 화면에서 최신 점수는 두 번째 답안과, 이전 최고점은 첫 답안과 대조하세요.
채점·공개 대기 또는 처리 오류가 남아 있으면 제출 이력을 먼저 확인하세요.</p></div>"""


_BOARD_INTRO = """<h3>수업 현황판에서 두 좌석 확인하기</h3>
<p>가상 학생 두 명이 수강 중인 분반에 새 Python 과제를 공개하세요.
<strong>수업 개요 → 진행 중인 과제</strong>에서 제목과 마감을 확인하고 <strong>수업 현황판 열기</strong>를 누르세요.
각 단계에서 자동 확인을 기다리거나 <strong>지금 확인</strong>을 누르세요.</p>
<p>재제출 직후에는 새 점수가 나올 때까지 최신 결과 공개 인원이 줄고 채점·공개 대기 인원이 늘 수 있습니다.
이전 집계라는 표시가 있으면 연결 상태와 마지막 확인 시각을 먼저 확인하세요.</p>
"""
_BOARD_LESSON = _BOARD_INTRO + _COURSE_LESSON[_COURSE_LESSON.index("<ol>"):]
_SEAT_LESSON = _BOARD_LESSON.replace('<div class="check">', """<h3>공용 좌석 교대</h3>
<p>같은 브라우저에서 두 시험 계정을 차례로 사용하세요. 실제 학생 정보는 입력하지 마세요.</p>
<ol>
<li><strong>첫 학생</strong> · 최신 점수와 이전 최고점을 확인합니다. 과제에서 답안을 수정한 뒤
로그아웃을 눌렀다가 취소하고 작성 내용이 그대로인지 확인하세요.</li>
<li><strong>자리 비우기</strong> · 필요한 답안을 저장한 뒤 로그아웃을 완료합니다.
뒤로 가기와 새로고침으로 첫 학생의 코드·점수가 다시 보이지 않는지 확인하세요.</li>
<li><strong>다음 학생</strong> · 두 번째 계정으로 로그인합니다. 본인의 자료와 점수만 보여야 합니다.
첫 학생의 제출 기록이 보이면 좌석 사용을 중단하고 담당자에게 알리세요.</li>
</ol>
<div class="check">""")


_FIRST_LESSON = """<h3>모의 수업 자료와 덧셈 과제</h3>
<ol>
<li>교수자 홈의 <strong>모의 수업 준비 → 모두 받기</strong>에서 받은 ZIP을 풀고 <code>START.html</code>을 여세요.
교수자용 ZIP을 학생에게 보내지 마세요.</li>
<li>학번 방식의 빈 시험 분반에 <code>roster.csv</code>를 반영하세요.
두 학생이 각각 가입하고 수강을 신청하면 본인 확인 코드를 따로 전달하세요.</li>
<li><code>materials.zip</code>은 풀지 않고 학생별 자료로 등록하세요.
<code>grades.xlsx</code>에서 <strong>중간고사</strong>와 <strong>개인 확인 문구</strong>만 공개하세요.
990001은 본인 PDF와 72점, 990002는 본인 PDF와 98점을 확인합니다.</li>
<li><strong>과제 관리 → 새 과제 등록 → 덧셈 초안 만들기</strong>에서 검증 후 공개합니다.
<strong>수업 개요 → 진행 중인 과제 → 수업 현황판 열기</strong>에서 수락과 공식 제출 인원을 대조하세요.
990001은 정답으로 100점을 받은 후 검증용 오답을 다시 제출합니다. 최신 60점과 이전 최고 100점이 보여야 합니다.
990002는 미제출 상태로 둡니다. 최종 제출 인원은 한 명입니다.</li>
</ol>
""" + _SEAT_LESSON[_SEAT_LESSON.index("<h3>공용 좌석 교대"):]


def render(edition: str, arch: str, pins: dict[str, str], *, release: str = _RELEASE) -> bytes:
    """Accept exactly the four payload filenames for this edition and CPU."""
    if (type(edition) is not str or edition not in _EDITIONS
            or type(arch) is not str or arch not in _CPUS):
        raise ValueError("기관 설치판과 장비 종류를 확인하세요.")
    lessons = {_RELEASE: _LESSON, _COURSE_RELEASE: _COURSE_LESSON,
               _BOARD_RELEASE: _BOARD_LESSON, _SEAT_RELEASE: _SEAT_LESSON, _FIRST_CLASS: _FIRST_LESSON}
    if type(release) is not str or release not in lessons:
        raise ValueError("지원하는 기관 설치판의 서버 버전을 확인하세요.")
    lesson = lessons[release]
    new_only = "" if release not in (_BOARD_RELEASE, _SEAT_RELEASE, _FIRST_CLASS) else (
        '<p class="notice"><strong>새 시험 서버 전용</strong> · 기존 수업 폴더를 덮어쓰지 마세요. '
        '구판의 자동 시작 설정과 설치 재시도 기록을 재사용하면 기동이 차단될 수 있습니다.</p>')
    portal = f"Autograde-Portal-{edition}.zip"
    runtime = f"Autograde-Runtime-{arch}.zip"
    operations = f"Autograde-Ubuntu-Operations-{release}.zip"
    files = (portal, _INSTALLER, runtime, operations)
    if (type(pins) is not dict or set(pins) != set(files)
            or any(type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value)
                   for value in pins.values())):
        raise ValueError("원본 네 파일의 이름과 SHA-256 지문을 확인하세요.")
    fingerprints = "".join(f"<dt>{name}</dt><dd>{pins[name]}</dd>" for name in files)
    digest = b64encode(sha256(_CSS.encode()).digest()).decode("ascii")

    def install(action):
        args = f"python3.12 -ISB {_INSTALLER} {action} --archive {portal} --runtime {runtime}"
        if action in ("prepare", "preflight", "install"):
            args += " --directory classroom-setup"
        return _command(action, args)

    def manage(action, options=""):
        return _command(action, f'python3.12 -ESB scripts/deploy/deploy.py {action} --profile "$profile"{options}')

    verify = "umask 077\nsha256sum -c SHA256SUMS"
    handover = """profile="$PWD/classroom-setup/classroom.local"
root=$(python3.12 -ISB -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_dir"])' "$profile")
cd classroom-setup/Autograde-Institution-Python/source"""
    setup = ""
    score_columns = "중간고사와 출석"
    if release == _FIRST_CLASS:
        score_columns = "중간고사와 개인 확인 문구"
        setup = manage("setup-status") + """
<p><code>result.first_admin</code>이 <code>create</code> 또는 <code>resume</code>이면 아래 등록 명령으로 시작하거나 이어가세요.
등록 후 같은 상태 확인 명령을 다시 실행합니다. <code>ready</code>이면 등록을 건너뜁니다.
<code>service-active</code>는 가동 상태를, <code>restore-pending</code>은 복원 절차를 확인하세요.
다른 상태에서는 원본을 그대로 두고 <code>START-HERE.md</code> 3단계를 확인하세요.</p>
"""
    google = ""
    if edition == "google":
        google = f"""<h3>Google 연동판의 인증 설정</h3>
<p>서버를 시작하기 전에 <code>START-HERE.md</code>의 Google 설정에 따라 승인받은 웹 클라이언트 파일을 보호된 경로에 등록하세요.</p>
{manage("check-google")}
<p><code>google_client_ready</code>가 참이면 로컬 설정 확인이 끝납니다. 실제 연결은 인터넷이 허용된 시험 환경에서
기관 플러그인 설정의 학생 로그인과 교수자 Classroom을 각각 선택해 확인하세요. 시험 계정의 접근 권한 회수도 확인합니다.</p>"""

    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{digest}'; script-src 'none'; connect-src 'none'; form-action 'none'; base-uri 'none'">
<title>수업 서버 설치와 점검 · {_EDITIONS[edition]} · {arch} · Autograde</title>
<style>{_CSS}</style>
</head>
<body id="home">
<header><div class="bar">
<a class="brand" href="#home"><svg aria-hidden="true" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="currentColor"/><path d="M7 23 15 8h2l8 15M12 18l4 4 10-11" fill="none" stroke="var(--paper)" stroke-width="2.4" stroke-linejoin="round"/></svg>Autograde <span>기관 설치</span></a>
<nav aria-label="설치와 운영"><a href="#verify">파일 확인</a><a href="#install">서버 설치</a><a href="#lesson">수업 점검</a><a href="#backup">백업·이전</a></nav>
</div></header>
<main>
<div class="eyebrow">Ubuntu 24.04 LTS · 기관 내부 시험용</div>
<h1>Python 수업 서버 설치와 점검</h1>
<p class="lead">전산 담당자는 새 시험 장비에 서버를 설치하고, 교수자와 함께 제출·채점부터 백업과 복원까지 확인하세요.</p>
<dl class="profile">
<div><dt>설치판</dt><dd>{_EDITIONS[edition]}</dd></div>
<div><dt>대상 장비</dt><dd>{_CPUS[arch]} ({arch})</dd></div>
<div><dt>서버 버전</dt><dd>{release}</dd></div>
</dl>
{new_only}<div class="route"><a href="#lesson">교수자 수업 점검 →</a><a href="#backup">기존 수업 이전 →</a></div>
<section id="verify" tabindex="-1">
<h2><span>01</span>받은 파일 확인</h2>
<p>압축을 풀기 전에 기관이 별도 경로로 확인한 공급자 공개키 지문과 서명으로 원본 ZIP을 검증하세요.
이미 풀었다면 검증을 마칠 때까지 명령을 실행하지 마세요. 동봉한 지문만으로는 공급자를 확인할 수 없습니다.</p>
<div class="notice"><strong>새 시험 서버에서만 진행하세요.</strong> 비공개 채점 자료가 들어 있어 학생에게 이 묶음을 배포하면 안 됩니다.
실제 학생의 계정·명단·답안·운영 백업을 가져오지 마세요. 기존 서버의 갱신과 덮어쓰기는 지원하지 않습니다.</div>
<p>바깥 ZIP만 새 비공개 폴더에 풀고 이 안내서가 있는 폴더에서 설치 전용 일반 계정으로 Bash를 여세요.
포털과 실행 환경 ZIP은 풀지 않습니다. 아래 명령은 한 줄씩 실행하고 오류가 나면 그 단계에서 멈추세요.</p>
{_command("hash", verify)}
<p><strong>파일 5개가 모두 일치해야 합니다.</strong> 이 안내서와 아래 네 파일 중 하나라도 누락되거나 다르면 원본을 다시 받으세요.</p>
<details><summary>구성 파일 4개의 SHA-256 지문 보기</summary><dl class="pins">{fingerprints}</dl></details>
<h3>설치 장비와 도구</h3>
{_command("arch", "dpkg --print-architecture")}
<p>결과가 <code>{arch}</code>인지 확인하세요. 다르면 해당 CPU용 묶음을 다시 받으세요.</p>
<ul>
<li>Ubuntu 24.04에 Python 3.12와 venv·ensurepip, Node.js 24.15 이상 24.x 또는 26.x 정식 버전, npm, Git, OpenSSL과 Nginx를 준비하세요.</li>
<li>기본 로컬 Docker 엔진과 containerd 이미지 저장소가 필요합니다. 설치 계정의 소켓 접근을 확인하고 학생에게 Docker 권한을 주지 마세요.</li>
<li>내부 포트 18080~18082가 비어 있어야 합니다. 기존 서비스와 충돌하면 별도 장비를 사용하고 이 포트들을 외부에 열지 마세요.</li>
</ul>
<details><summary>선택 사항 · 임시 폴더에서 먼저 빌드해 보기</summary>
<p>포털과 서버 빌드만 시험합니다. 채점 이미지 등록, 서버 설치와 기동은 다음 단계에서 따로 진행하세요.</p>
{install("build-check")}</details>
</section>
<section id="install" tabindex="-1">
<h2><span>02</span>새 서버 설치</h2>
<p>파일 확인을 마친 같은 폴더에서 진행하세요. 백업을 복원할 때는 여기서 멈추고 <a href="#backup">서버 이전 절차</a>를 따르세요.</p>
<h3>설정 파일 준비</h3>
{install("prepare")}
<p>준비 폴더가 이미 있다면 기존 파일을 보존하고 새 폴더에서 시작하세요.
<code>classroom-setup/classroom.local</code>만 텍스트 편집기로 열고 JSON 형식으로 저장합니다.</p>
<ul>
<li><code>installation_id</code>를 확인하고 <code>install_dir</code>에 준비 폴더 밖의 새 절대 경로를 지정하세요. 설치 계정이 상위 폴더에 쓸 수 있어야 합니다.</li>
<li>웹과 IDE의 HTTPS 주소를 <code>web_url</code>과 <code>api_url</code>에 각각 지정하세요. <code>allowed_cidrs</code>에는 시험 좌석과 관리 장비의 접근 대역을 입력합니다.</li>
<li><code>tls_certificate</code>와 <code>tls_key</code>에는 인증서와 개인키의 절대 경로만 넣으세요. 키 내용과 비밀번호는 적지 마세요.</li>
<li><code>runner_image</code>, 로그인 방식과 서버 유형은 유지하세요. 교수자 비공개 평가를 사용하려면 설치 전에 <code>START-HERE.md</code>의 선택 사항을 확인하세요.</li>
</ul>
<h3>채점 이미지 등록</h3>
<p>등록을 승인받은 뒤 실행하세요. 이 장비의 Docker에 Python 채점 이미지가 남습니다.</p>
{install("register-grader")}
<h3>설치 전 점검</h3>
{install("preflight")}
<p>결과의 <code>status</code>가 <code>checked</code>인지 확인하세요. 실패하면 경로·HTTPS 설정과 Docker 접근 권한을 확인하고 다시 점검합니다.</p>
<h3>점검을 통과한 설정으로 설치</h3>
{install("install")}
<p>처음 설치하면 <code>status</code>가 <code>installed</code>이고 서버는 정지 상태입니다. 오류가 나면 설치 폴더나 수업 자료를 삭제하지 말고 실패 단계와 원인을 먼저 확인하세요.</p>
<h3>첫 관리자 등록</h3>
<p>신규 설치에 성공한 경우에만 한 번 실행하세요. 먼저 같은 터미널에서 아래 세 줄로 관리 명령을 준비합니다.</p>
{_command("handover", handover)}
{setup}<p>비밀번호는 터미널에서 직접 두 번 입력하세요. 첫 관리자는 <code>owner</code>입니다.</p>
{manage("init-admin", ' --username owner --name "기관 관리자"')}
{google}
<h3>수동 시작과 HTTPS 연결</h3>
{manage("start")}
{manage("status")}
<p><code>running</code>이 참이면 <code>classroom-setup/Autograde-Institution-Python/START-HERE.md</code>의
<strong>4. HTTPS로 연결</strong>을 따르세요. 학교 프록시가 있으면 담당자와 경로·인증서·허용 대역을 확인하고 별도 프록시를 시작하지 마세요.
전용 프록시는 승인된 새 경로와 비어 있는 포트에서만 사용하세요.</p>
{manage("check")}
<p>접속 점검 후 관리자는 <code>/instructor/login</code>에서 다중 인증(MFA)을 등록하고 교수자별로 개인 계정과 분반 권한을 설정하세요.</p>
</section>
<section id="lesson" tabindex="-1">
<h2><span>03</span>교수자와 모의 수업 점검</h2>
<p>관리자는 <strong>서버·실습실 운영 → 수업 시작 준비 점검 → 준비 상태 점검</strong>에서 외부 주소, 교수자·학생 포털과 채점 작업자를 확인하세요.
백업이 없다면 아래 절차로 첫 백업을 만들고 다시 점검합니다.</p>
<div class="notice"><strong>가상 학생 2명과 서로 다른 좌석을 준비하세요.</strong> 교수자도 본인 계정으로 MFA를 등록합니다.
<code>START-HERE.md</code> 5~6단계에 따라 한 분반을 만들고 시험 계정만 등록하세요. 학생 IDE는 따로 준비합니다.</div>
{lesson}
<div><h3>성적 공개와 정산</h3><p>{score_columns} 열만 공개해 본인 점수만 보이는지 확인하세요.
교수자 메모는 숨기고 학기 정산 CSV에서 미제출과 0점이 구분되는지 확인합니다.</p></div>
<div><h3>자료와 시험지 회수</h3><p>개인 PDF와 공통 시험지를 배포하세요. 다른 학생의 자료는 열리지 않아야 합니다.
회수 후에는 기존 링크도 차단되고 교수자 화면에는 요청 이력이 남아야 합니다.</p></div>
<div><h3>좌석 교대와 오류 확인</h3><p>로그아웃하고 자리를 바꿔 이전 사용자의 자료가 보이지 않는지 확인하세요.
접수 후 채점이 멈췄다면 먼저 수업 개요의 <strong>중단된 채점 확인</strong>에서 접수 이력을 대조하세요.</p></div>
</div>
</section>
<section id="backup" tabindex="-1">
<h2><span>04</span>백업과 서버 이전</h2>
<p>운영 파일 <code>{operations}</code>을 별도 비공개 폴더에 풀고 그 안의 <code>START.html</code>을 여세요.
<strong>포털 ZIP 선택</strong>에서 검증한 <code>{portal}</code> 원본을 선택합니다. 백업이나 학생 파일은 선택하지 마세요.</p>
<h3>공개 변경 후 백업</h3>
<p>운영 폴더의 <strong>백업 상태</strong> 또는 <code>BACKUP.md</code>에서 화면에 표시된 경고의 뜻을 확인하세요.</p>
<ol>
<li><strong>수업 시작 준비 점검 → 백업 상태 → 점검 내용·해결 방법</strong>에서 성적표·개인 자료·시험지의 변경 여부를 확인하세요.
변경이 있거나 비교할 수 없으면 마지막으로 검증한 백업을 보존합니다.</li>
<li>마지막 제출·채점·자료 수령이 끝나면 자동 시작과 모든 쓰기를 중지하세요. <code>START-HERE.md</code> 7단계에 따라
설치 경로 밖의 새 보호 폴더에 백업하고 SHA-256은 별도로 보관하세요.</li>
<li>백업을 검증하고 다른 장비에서 복원을 연습하세요. ‘변경 없음’ 표시에는 단순 자료 수령 이력이 반영되지 않습니다.
이전 전에는 마지막 다운로드 이후의 백업을 사용하세요.</li>
</ol>
<h3>장비 교체와 복원</h3>
<p>운영 폴더의 <strong>서버 이전</strong> 또는 <code>TRANSFER.md</code>를 따르세요. 같은 CPU·설치판·기관 ID·절대 경로를 사용합니다.
원본을 중지하고 원본의 최신 자료 사본을 백업과 별도로 확보하세요. 원본이나 최신 이력이 없으면 전환을 보류합니다.</p>
<p>빈 교체 장비는 복원 전용 <code>--for-restore</code> 절차로 준비하세요. 관리자 생성과 기동은 건너뜁니다.
복원 후 <code>restored</code> 점검을 통과하면 비공개로 재접속해 권한, 점수, 회수한 자료와 요청 이력을 대조하세요.
재제출 전에 같은 기준으로 학기 정산 CSV도 대조합니다.</p>
<h3>선택 사항 · 재부팅 후 자동 시작</h3>
<p>신규 서버는 설치와 수동 기동 시험 후에만 설정하세요. 교체 서버는 복원과 인수 점검을 먼저 마칩니다.
운영 폴더의 <strong>자동 시작</strong> 또는 <code>BOOT.md</code>를 따라 기존 프록시 유지 여부를 정하세요.
관리자 단계에서는 운영 폴더 내부의 <code>SHA256SUMS</code> 파일 자체에 대한 별도 지문을 확인합니다.
기존 서비스를 덮어쓰지 말고 재부팅 후 실제 좌석에서 다시 시험하세요.</p>
<div class="notice"><strong>전환은 기관 책임자가 결정합니다.</strong> 두 서버를 동시에 열지 마세요.
권한이나 자료가 다르면 양쪽의 기록을 보존하고 공개를 보류하세요. 이 안내서는 운영 배포를 승인하지 않습니다.</div>
</section>
</main>
<footer><span>Autograde · {release} · 기관 내부 시험용</span><a href="#home">처음으로 ↑</a></footer>
</body>
</html>
""".encode("utf-8")
