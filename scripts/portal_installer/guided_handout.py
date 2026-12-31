"""Generate the offline guide for an already verified, unpacked Ubuntu course kit."""
import re

from scripts.portal_installer import publication_handout as original
from scripts.ubuntu_release import BOARD, COURSE, SEAT, resolve


_ASSIST = "Autograde-Install-Assist.pyz"
_PREFLIGHT = "ubuntu_course_preflight.py"
_IDENTITY = "Autograde-Installation-Info.py"
_EXTRA = (_ASSIST, _PREFLIGHT, _IDENTITY)
_CHANGED = "원래 설치 안내가 바뀌었습니다. 명령과 단계 순서를 먼저 확인하세요."


def _assist(action):
    option = "" if action == "build-check" else " --directory classroom-setup"
    return original._command(action, f"python3.12 -ISB {_ASSIST} {action} --kit .{option}")


def _once(page, before, after):
    # Do not silently produce an installation guide that mixes two workflows.
    if page.count(before) != 1:
        raise ValueError(_CHANGED)
    return page.replace(before, after, 1)


def _block(page, start, end, text):
    if page.count(start) != 1 or page.count(end) != 1 or page.index(start) >= page.index(end):
        raise ValueError(_CHANGED)
    return page[:page.index(start)] + text + page[page.index(end):]


def render(edition: str, arch: str, pins: dict[str, str], *, release=COURSE) -> bytes:
    """Seven payloads plus this guide are listed in the recipient's SHA256SUMS."""
    if release not in (COURSE, BOARD, SEAT):
        raise ValueError(_CHANGED)
    if (type(pins) is not dict or not set(_EXTRA) <= pins.keys()
            or any(type(key) is not str or type(value) is not str or not re.fullmatch("[a-f0-9]{64}", value)
                   for key, value in pins.items())):
        raise ValueError("설치 파일 일곱 개의 이름과 SHA-256 지문을 확인하세요.")
    base = {name: pin for name, pin in pins.items() if name not in _EXTRA}
    page = original.render(edition, arch, base, release=release).decode("utf-8")
    command = original._command
    fingerprint = resolve(release).manifests[edition][:16]
    extra = "".join(f"<dt>{name}</dt><dd>{pins[name]}</dd>" for name in _EXTRA)
    page = _block(page, "<p>압축을 풀기 전에", '<div class="notice"><strong>새 시험 서버',
        """<p>수령 도구로 공급자 공개키 지문과 서명을 확인한 뒤 압축 해제를 마친 폴더에서 시작합니다.
발행자 지문을 별도 경로로 대조하지 않았거나 수령 중 오류가 발생했다면 여기서 멈추세요.</p>
""")
    page = _block(page, "<p>바깥 ZIP만", '<pre tabindex="0"><code data-step="hash">',
        """<p>이 <code>START.html</code>이 있는 폴더에서 설치 전용 일반 계정으로 Bash를 여세요.
내부 ZIP은 그대로 두고 아래 명령을 한 단계씩 실행하세요. 오류가 나면 다음 단계를 실행하지 마세요.</p>
""")
    page = _once(page, "파일 5개가 모두 일치해야 합니다.", "파일 8개가 모두 일치해야 합니다.")
    page = _once(page, "이 안내서와 아래 네 파일", "이 안내서와 아래 일곱 파일")
    page = _once(page, "구성 파일 4개", "구성 파일 7개")
    page = _once(page, "</dl></details>", extra + "</dl></details>")
    page = _block(page, "<details><summary>선택 사항 · 임시 폴더", '</section>\n<section id="install"',
        f"""<h3>서버 환경 확인</h3>
{command("host", f"python3.12 -ISB {_PREFLIGHT}")}
<p><strong>필수 확인</strong> 항목을 해결한 뒤 같은 명령을 다시 실행하세요.
<strong>권장 확인</strong>이 나오면 설치 위치와 임시 폴더의 여유 공간을 확인하세요.
이 명령은 장비 환경만 검사합니다. 수령할 때 검증한 원본 ZIP은 다시 지정하지 않습니다.</p>
<details><summary>선택 사항 · 임시 폴더에서 먼저 빌드해 보기</summary>
<p>빌드 오류를 미리 확인하거나 재현할 때 실행하세요. <code>built</code>이면 임시 빌드와 정리가 끝난 상태입니다.
서버 설치와 채점 이미지 등록은 다음 단계에서 진행합니다.</p>
{_assist("build-check")}</details>
""")
    page = _once(page, "<h3>설정 파일 준비</h3>", """<div class="notice"><strong>설치 도중 오류가 났다면</strong>
준비 폴더와 설치 기록을 보존하고 <a href="#resume">실패 후 재시도</a>로 이동하세요.</div>
<h3>설정 파일 준비</h3>""")
    page = _once(page, "준비 폴더 밖의 새 절대 경로", "받은 파일과 준비 폴더를 모두 벗어난 새 절대 경로")
    page = _block(page, "<h3>점검을 통과한 설정으로 설치</h3>", "<p>비밀번호는 터미널에서",
        f"""<h3 id="inspect" tabindex="-1">설치 상태 확인</h3>
<p>설정 편집을 마치고 다른 설치 작업이 끝난 뒤 아래 명령을 실행하세요.</p>
{_assist("inspect")}
<ul>
<li><code>new</code> · 아래의 새 설치 명령을 실행하세요.</li>
<li><code>retry_available</code> · 새 설치를 건너뛰고 <a href="#resume">실패 후 재시도</a>를 확인하세요.</li>
<li><code>already_installed</code> · 설치와 첫 관리자 등록을 반복하지 마세요. 기존 운영 도구의 <code>status</code>로 기동 여부를 확인하세요.</li>
</ul>
<h3>새 설치 · <code>new</code>일 때만</h3>
{_assist("install")}
<p><code>installed</code>이면 서버는 정지 상태입니다. <a href="#record">설치판 확인</a>으로 이동하세요.</p>
<details>
<summary id="resume">실패 후 재시도 · 설정과 작업 파일 보존</summary>
<p>원인을 조치한 뒤 이 안내서가 있는 폴더에서 <a href="#inspect">설치 상태 확인</a>의 <code>inspect</code>를 다시 실행하세요.
기존 준비 폴더, 설치 폴더와 재시도 기록은 수정하거나 삭제하지 마세요.</p>
<ul>
<li><code>web_signal</code> 또는 <code>web_build_failed</code> · 01의 임시 빌드로 확인하세요. 반복되면 재시도를 중단하세요.</li>
<li><code>no_space</code> · 설치 및 임시 위치에서 <code>df -h</code>와 <code>df -i</code>로 공간과 파일 수 제한을 확인하세요.</li>
<li><code>busy</code> · 실행 중인 작업이 끝날 때까지 기다리세요. 강제 종료됐거나 설정 변경, 원본 불일치, 수업 기록이 확인되면 기존 경로를 보존하고 담당자에게 문의하세요.</li>
</ul>
<p><strong>다시 확인한 결과가 <code>retry_available</code>일 때만</strong> 아래 명령을 실행합니다.
<code>new</code>이면 설치 전 점검부터 다시 확인하세요. 재시도하면 같은 경로에서 일부 빌드 파일이 다시 생성됩니다.</p>
{_assist("retry")}
<p><code>installed</code>이면 <a href="#record">설치판 확인</a>으로 이동하세요.
문의할 때는 중단된 단계와 코드, 서버 CPU와 도구 버전만 전달하세요. 설정 파일과 원본 로그는 보내지 마세요.</p>
</details>
<h3 id="record" tabindex="-1">설치판 확인</h3>
<p>설치를 마쳤다면 같은 터미널에서 설정과 설치 위치를 읽으세요.</p>
{command("handover", _PROFILE)}
{command("identity", f'python3.12 -ISB {_IDENTITY} --directory "$root"')}
<p>설치 기록에 <strong>{original._EDITIONS[edition]}</strong> · <code>{release}</code>와 지원용 지문
<code>{fingerprint}</code>이 표시되는지 확인하세요. 다르거나 확인할 수 없다면 기동을 중단하고 담당자에게 문의하세요.
이 도구는 설치 기록만 대조합니다. 실제 가동 상태는 아래의 접속 점검으로 확인하세요.</p>
<p>설치 파일까지 대조하려면 기존 터미널을 그대로 두고 새 터미널을 여세요.
독립 수령 안내서 <code>RECEIVE.html</code>의 <strong>03 설치 대조</strong>에 따라 <code>Receive.pyz installed</code>를 실행하세요.
대조가 끝나면 기존 터미널로 돌아오세요.</p>
<h3>첫 관리자 등록</h3>
<p>신규 설치에 성공한 경우에만 한 번 실행하세요. 먼저 관리 명령을 실행할 폴더로 이동하세요.</p>
{command("source", "cd classroom-setup/Autograde-Institution-Python/source")}
""")
    if release in (BOARD, SEAT):
        page = _once(page, "이 도구는 설치 기록만 대조합니다.",
                     "이 판에서는 위 명령으로 설치 기록을 대조하세요. 서버 운영 화면에 판 이름이 표시되지 않을 수 있습니다.")
    if (page.count('data-step="install"') != 1 or page.count('data-step="build-check"') != 1
            or page.count("Autograde-Install.pyz ") != 3):
        raise ValueError(_CHANGED)
    return page.encode("utf-8")


_PROFILE = """profile="$PWD/classroom-setup/classroom.local"
root=$(python3.12 -ISB -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_dir"])' "$profile")"""
