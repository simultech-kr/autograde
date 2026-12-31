"""Offline, single-edition Ubuntu installation guide. No browser scripts or live links."""
from base64 import b64encode
from hashlib import sha256
import re

from scripts.portal_installer import ubuntu_handout


_CSS = ubuntu_handout._CSS + """
nav {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.55rem}
nav a {display:flex;align-items:center;min-height:44px}
nav a:nth-child(n+5) {border-color:var(--accent);color:var(--accent)}
pre {white-space:pre-wrap;overflow-wrap:anywhere;margin:.7rem 0;user-select:all;
 font:.92rem/1.6 ui-monospace,Consolas,monospace;padding:.8rem 1rem;
 background:var(--code);color:var(--mono);border-radius:.5rem}
.setup {list-style:none;margin:.85rem 0;padding:0}
.setup li {padding:.7rem .85rem;background:var(--wash);border-radius:.4rem}
.setup b {display:block;color:var(--accent)}
@media (max-width:46rem) {
 nav {grid-template-columns:1fr 1fr}
 nav a {justify-content:center;text-align:center}
 pre {font-size:.86rem}
}
@media print {
 nav {display:none}
 .setup li {padding:.28rem 0}
 pre {border:1px solid #888;font-size:9pt;padding:.45rem;break-inside:avoid}
 section#install {break-before:page}
 aside,.go {break-inside:avoid}
}
"""


# The original, pinned guide still ships separately. Reuse its rehearsal,
# result criteria and recovery steps without modifying that release's HTML.
def _section(document: str, key: str) -> str:
    tag = f'<section id="{key}">'
    _, found, rest = document.partition(tag)
    body, closed, _ = rest.partition("</section>")
    if not found or not closed or document.count(tag) != 1 or "<section" in body:
        raise ValueError("기존 모의 수업 안내의 구성을 확인하세요.")
    return tag + body + closed


def render(edition: str, arch: str, archive_sha256: str, checker_sha256: str, installer_sha256: str) -> str:
    """Render only the exact CPU and edition supplied in the handoff."""
    rehearsal = ubuntu_handout.render(edition, arch, archive_sha256, checker_sha256)
    if type(installer_sha256) is not str or not re.fullmatch("[0-9a-f]{64}", installer_sha256):
        raise ValueError("설치 도구의 SHA-256 값을 확인하세요.")
    digest = b64encode(sha256(_CSS.encode()).digest()).decode("ascii")
    variant = ubuntu_handout._EDITION[edition]
    machine = ubuntu_handout._ARCH[arch]
    checker = f"Autograde-Check-ubuntu-{arch}.pyz"
    archive = f"Autograde-Portal-{edition}.zip"
    installer = "Autograde-Install.pyz"
    output = "classroom-setup"
    cmd = f"python3.12 -ISB {installer}"
    check = f"python3.12 -ISB {checker} --archive {archive}"
    options = f"--archive {archive} --checker {checker} --directory {output}"
    google = ('<p>Google 로그인과 Classroom 연동은 기관에서 승인한 시험 계정으로 따로 확인하세요. '
              'Google 인증 파일은 설치 후 안내서의 Google 설정 단계에서 등록합니다.</p>'
              if edition == "google" else "")
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{digest}'">
<title>Autograde · {variant} · {arch} 오프라인 설치</title>
<style>{_CSS}</style>
</head>
<body>
<main id="main">
<header><div class="brand"><b aria-hidden="true">A</b>Autograde</div>
<span class="version">기관 평가판 · 08ca712571a0</span></header>
<p class="profile">Ubuntu 24.04 LTS · {machine} ({arch}) · {variant}</p>
<h1>모의 수업과 오프라인 설치</h1>
<p>먼저 가상 학생 40명의 제출·재제출과 백업 복원을 점검합니다. 결과를 확인한 뒤 같은 장비에 수업 서버를 새로 설치할 수 있습니다.</p>
<nav aria-label="점검과 설치 순서">
<a href="#prepare">01 장비 준비</a><a href="#verify">02 파일 대조</a>
<a href="#run">03 모의 수업</a><a href="#report">04 결과 확인</a>
<a href="#install">05 설정 작성</a><a href="#preflight">06 설치 점검</a>
<a href="#apply">07 서버 설치</a><a href="#grading">교수자 안내</a>
</nav>
<aside><strong>기관 전산 담당자용 · 새 시험 장비에서만 실행하세요.</strong>
운영 서버 갱신과 기존 수업 복원에는 해당 절차를 따르세요. 비공개 채점 자료가 포함된 묶음이므로 학생에게 배포하지 마세요.
이번 시험에는 실제 학생의 명단, 비밀번호나 답안이 필요하지 않습니다.</aside>

{_section(rehearsal, "prepare")}

<section id="verify">
<h2><span>02</span>파일 대조와 장비 점검</h2>
<p>기관에서 승인한 배포자의 공개키 지문과 원본 ZIP 서명을 확인했는지 점검하세요.
압축을 푼 폴더에서 안내서와 세 파일을 대조합니다. 한 파일이라도 누락되거나 지문이 다르면 실행을 멈추고 원본을 다시 받으세요.</p>
<code data-step="hash">sha256sum -c SHA256SUMS</code>
<dl>
<dt>{checker}</dt><dd class="digest">{checker_sha256}</dd>
<dt>{archive}</dt><dd class="digest">{archive_sha256}</dd>
<dt>{installer}</dt><dd class="digest">{installer_sha256}</dd>
</dl>
<h3>설치판과 검사기 확인</h3>
<code data-step="verify">{check} --verify-only</code>
<h3>등록된 채점 이미지와 장비 확인</h3>
<code data-step="check">{check} --check</code>
<p>이 명령은 채점 이미지를 등록하지 않습니다. 다음 단계에서 장비 점검 결과에 맞는 항목을 선택하세요.</p>
</section>

{_section(rehearsal, "run")}

{_section(rehearsal, "report")}

<section id="install">
<h2><span>05</span>설치 폴더와 기관 설정 준비</h2>
<p>모의 수업을 통과하고 새 서버 설치를 승인받은 경우에 진행하세요. 바깥 ZIP을 푼 폴더에서 같은 사용자로 명령을 실행합니다.</p>
<code data-step="prepare">{cmd} prepare {options}</code>
<p>이 명령은 설치 자료와 설정 초안을 만듭니다. <span class="file">{output}</span> 폴더가 이미 있으면 내용을 먼저 확인하고 보존하세요.</p>
<h3>설치 전에 반드시 수정할 파일</h3>
<p><span class="file">{output}/classroom.local</span>을 텍스트 편집기로 엽니다. 기관의 실제 값으로 수정한 뒤 JSON 형식으로 저장하세요.</p>
<ul class="setup">
<li><b>기관 식별자와 설치 경로</b><span class="file">installation_id</span>를 확인하고 <span class="file">install_dir</span>에 새 절대 경로를 지정하세요.
설치 계정이 상위 폴더에 쓸 수 있어야 합니다. 설치 자료 폴더 밖에 두세요.</li>
<li><b>웹과 IDE 주소</b><span class="file">web_url</span>과 <span class="file">api_url</span>에 각각 기관이 승인한 HTTPS 주소를 입력하세요.
<span class="file">allowed_cidrs</span>에는 실습실과 점검 장비의 접속 대역을 지정하세요.</li>
<li><b>인증서와 개인키</b><span class="file">tls_certificate</span>와 <span class="file">tls_key</span>에는 파일 경로만 입력하세요.
비밀번호와 개인키 내용은 넣지 마세요.</li>
</ul>
<aside><strong>채점 이미지 고정</strong> · <span class="file">runner_image</span>는 이 장비의 {arch}용 이미지로 지정돼 있습니다.
값을 변경하지 마세요. 모의 수업에서 확인한 로컬 Docker 엔진을 그대로 사용합니다.</aside>
</section>

<section id="preflight">
<h2><span>06</span>설치 전 최종 점검</h2>
<p>편집한 설정을 저장한 뒤 바깥 ZIP을 푼 폴더에서 실행하세요. 설치 경로와 두 HTTPS 주소를 기관의 계획과 대조합니다.</p>
<code data-step="preflight">{cmd} preflight {options}</code>
<p>오류가 나면 설치를 멈추세요. 설정 파일의 값과 새 경로를 확인합니다. 이미지 오류는 02단계에서 같은 장비의 CPU와 Docker 접근 권한을 다시 확인하세요.</p>
<p class="go">점검을 통과한 경우에만 설치하세요. 설정을 수정했거나 장비가 바뀌었다면 다시 점검하세요.</p>
</section>

<section id="apply">
<h2><span>07</span>오프라인 설치와 첫 관리자 준비</h2>
<p>완성한 설정의 새 경로에 서버를 설치합니다. 설치가 끝날 때까지 같은 터미널을 유지하세요.</p>
<code data-step="install">{cmd} install {options}</code>
<p>오류가 나면 기존 파일을 지우지 말고 실패 단계와 메시지를 확인하세요. 설치가 완료되면 첫 관리자 생성과 서버 시작을 별도로 진행합니다.</p>
<h3>설치 성공 후에만 진행</h3>
<p>다음 파일을 열어 두세요.</p>
<p class="file">{output}/Autograde-Institution-Python/START-HERE.md</p>
<p>바깥 ZIP을 푼 폴더에서 아래 세 줄을 순서대로 실행합니다. 설정 경로와 설치 경로를 현재 터미널에 지정하고 관리 명령을 실행할 위치로 이동합니다.</p>
<pre data-step="handover">profile="$PWD/{output}/classroom.local"
root=$(python3.12 -ISB -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_dir"])' "$profile")
cd {output}/Autograde-Institution-Python/source</pre>
<p>이제 같은 터미널에서 첫 관리자 이름을 정하고 비밀번호를 두 번 입력하세요. 설치 명령은 다시 실행하지 않습니다.</p>
<code data-step="admin">python3.12 -ESB scripts/deploy/deploy.py init-admin --profile "$profile" --username owner --name "기관 관리자"</code>
<p>이후 <span class="file">START-HERE.md</span>의 <strong>3단계 → 서버 시작</strong>으로 이동합니다.
안내서의 <span class="file">bash scripts/deploy/ubuntu.sh</span> 부분은 <span class="file">python3.12 -ESB scripts/deploy/deploy.py</span>로 실행할 수 있습니다.
이렇게 하면 <span class="file">python3</span> 명령이 없는 장비에서도 설치에 사용한 Python 3.12로 관리합니다.
이미 완료한 설치 명령은 건너뜁니다. 관리자 생성 후 <strong>서버 시작</strong>과 접속 점검을 따르세요.</p>{google}
<p class="go">설치 도구는 서비스를 시작하거나 학교 네트워크를 변경하지 않습니다. 수업 전 교내망 접속, 학생 로그인, 실습실 좌석 교대와 다른 장비에서의 복원도 검증하세요.</p>
</section>

{_section(rehearsal, "grading")}
<footer><span>Autograde · 기관 내부 평가용</span><a href="#main">처음으로 ↑</a></footer>
</main>
</body>
</html>
"""
