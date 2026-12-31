"""Produce a portable walkthrough or provision a Mac for a pinned live rehearsal."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))
from scripts import prepare_faculty_live_4918 as live
from scripts.build_python_demo import csp, once, packet
from scripts.prepare_python_live_demo import DEMO_SHA, BOOT
from scripts.prepare_offline_classroom import local, Stop

TEMPLATES = HERE / "faculty_tryout"
DEMO = "Autograde-Python-Demo.zip"
SLIDES = {
    "walkthrough.html": ("Autograde-Python-First-Class/operations/R10.49.21/rehearsal.html",
                         "37435116c6483140dfc0636988a6a1e58be0bbfb591980048309b525ecbdfcd7"),
    "opening.html": ("Autograde-Python-First-Class/첫 Python 수업.html",
                     "85c9401081dfcc4a236aba33ffa13e91d95ae12d796db5de1d0ef1a5e11c39a8"),
}
PROXY = {
    "commands/nginx": "81fb06677206dd4b1e92573b434d59040e73df4fa95eee8d40d72fe1677a31f6",
    "nginx/1.31.10/bin/nginx": "29550b7e555bbb26b5a3cac774bb1a85b097eefc3ede94efcbfa013f5463a63c",
    "pcre2/10.49/lib/libpcre2-8.0.dylib": "7c6d313a13cd9e31aa1420a1dd4153b17ce748f74d79fb827469dc4d13376093",
    "openssl@4/4.1.0/lib/libcrypto.4.dylib": "c31b5f9c8fae3fea97c5cfcbfc6748368eea3a58d4747ab26430fd4569e8843b",
    "openssl@4/4.1.0/lib/libssl.4.dylib": "fea2b7c7caee721c47c8929b7e9942ee6c0ff272f7a1fd7353f5645f4f0968c4",
}
CHECK = "실행 환경 점검.command"
COURSE_SETUP_SHA = "928a5a932b5a018a998394c81ca946da0341d56ea2c94ee50a6b22be3c81df0f"
COURSE_TOUR_SHA = "3ae15ac72f28d844cceb73055bdaed853b4841697d59878e1e2010b9992e322e"
PORTABLE_RELEASE = "R10.49.22-r2"
# Instructor handout guard and the server's publication preflight travel
# together. The older R10.49.22 server accepts overlapping disclosure scopes.
REHEARSAL_SERVER = "0fc119a317a614302475be40837916f8657c9c83974b3af153865a33f33b35b7"
# Only the live classroom changes. The portable walkthrough and course guides
# remain the reviewed .22-r2 materials, even on the new Mac installation.
SCOPED_RELEASE = "R10.49.23-focus"
HISTORY_RELEASE = "R10.49.24"
SCOPED_SERVER = "bae4542480e20eb7db5031ca7cfff5f8146d0072305c4cb22dae25f67effc574"
PORTABLE_NAME = f"Autograde-Python-Portable-{PORTABLE_RELEASE}.zip"
PUBLIC_FILES = {"START.html", "walkthrough.html", "opening.html", "practice.html",
                "MAKE-LESSON.html", "Browser-Notices.zip", "00-START-HERE.txt"}


def pin(path, expected, limit):
    data = local(path, limit)
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"검증 기록과 다른 파일입니다. {path.name}")
    return data


def intro(mac):
    page = (TEMPLATES / "live-start.html").read_text(encoding="utf-8")
    if not mac:
        for pattern in (r"<!-- mac:start -->.*?<!-- mac:end -->",
                        r'<a class="primary mac".*?</a>', r'<p class="mac">.*?</p>'):
            page, count = re.subn(pattern, "", page, flags=re.S)
            if count != 1:
                raise ValueError("이동용 안내와 설치용 안내를 구분할 수 없습니다.")
    css, = re.findall(r"<style>(.*?)</style>", page, re.S)
    page = once(once(page, "@@style@@", csp(css)), "@@mode@@", "mac" if mac else "portable")
    if "@@" in page or not mac and ".command" in page:
        raise ValueError("시작 화면을 확인하세요.")
    return page.encode()


def lesson(raw, *, recovery=False):
    # Preserve the exact earlier Mac and portable practice page, including CSP.
    templates = TEMPLATES if recovery else TEMPLATES / "legacy-4921"
    page = raw.decode()
    # The official assignment starts with a stub. This private teaching
    # exercise intentionally starts from a partially correct solution.
    page = once(page, '## 구현과 제출', '## 오답 수정 연습')
    page = once(page, '지금은 임시 값 `-1`을 반환합니다.', '현재 코드는 10분 미만의 나머지를 빠뜨립니다.')
    page = once(page, '완성한 `main.py`를 과제 폴더 최상위에 저장하고 제출하세요.',
                '‘40분·41분 비교 실행’으로 수정 전후의 출력을 확인하세요. 이 연습에서는 제출하지 않습니다.')
    script, = re.findall(r"<script>(.*?)</script>", page, re.S)
    changed = once(script, "‘제출 기록’에서 모의 수업의 점수를 비교하세요.",
                   "‘40분·41분 비교 실행’도 확인하세요. 연습 결과는 제출되지 않습니다.")
    changed = once(changed, "아직 제출되지 않았습니다. main.py를 저장하고 수업의 제출 안내를 확인하세요.",
                   "수정한 코드를 보관하려면 ‘저장’에서 main.py를 받으세요.")
    changed = once(changed, '공식 제출은 수업 안내를 따르세요.', 'PC에 저장한 사본입니다. 서버로 제출되지 않습니다.')
    changed = once(changed, "공용 PC에서 학생 포털을 이용했다면 포털에서도 로그아웃하세요.",
                   "이 화면에서 ‘실습 종료’를 눌러도 다른 탭과 PC에 저장한 파일은 남습니다.")
    changed = once(changed, "모든 실습을 초기화했습니다. 새로 연습할 수 있습니다.",
                   "코드와 실행 기록을 초기화했습니다. 위의 ‘시연 시작으로’를 누르거나 탭을 닫으세요.")
    changed = once(changed, "Python을 시작할 수 없습니다. 원본 HTML을 Chrome에서 다시 열어 주세요.",
                   "Python을 시작할 수 없습니다. Chrome에서 다시 열거나 위의 ‘수업 사진 보기’를 누르세요.")
    changed = once(changed, "반복문의 종료 조건을 확인하세요.",
                   "반복문의 종료 조건을 확인하거나 ‘수업 사진 보기’로 계속하세요.")
    changed = once(changed, "과제 설명을 읽고 main.py를 작성하세요. 예제 실행을 누르면 교수자가 지정한 공개 입력으로 코드를 실행합니다.",
                   "‘예제 실행’에서 31분 요금을 확인한 뒤 ‘40분·41분 비교 실행’으로 두 입력을 비교하세요.")
    submission, = re.findall(r'    element\("h3","3\. 공식 제출이 필요한 수업".*', changed)
    changed = once(changed, submission,
                   '    element("h3","3. 수정 전후 확인하기"),paragraph("‘힌트와 수정 예시 보기’에서 수정한 뒤 '
                   '40분과 41분을 다시 비교하세요. 여기서는 공식 제출과 채점을 하지 않습니다. '
                   '‘수업 사진 보기’의 8단계에서 교수자가 확인한 점수 변화를 볼 수 있습니다."),')
    changed = once(changed, '$("tip").disabled = inlineHint.disabled = value;',
                   '$("tip").disabled = inlineHint.disabled = compareFees.disabled = $("probe-run").disabled = value;')
    changed = once(changed, 'function executeOne(inputs,callback) {',
                   'function executeOne(inputs,callback,probe=false) {')
    changed = once(changed, 'if (!source.value.trim()) {', 'if (!probe && !source.value.trim()) {')
    changed = once(changed, 'code:state.code,inputs}',
                   'code:probe ? "a,b=map(int,input().split())\\nprint(a*b)" : state.code,inputs}')
    changed = once(changed, '$("status").textContent = error;', """$("status").textContent = error;
      if (error === runtimeFailure || error.startsWith("12초")) {
        const photos = $("photos").cloneNode(true);
        photos.id = "retry-photos";
        $("status").append(document.createElement("br"), photos);
      }""")
    if recovery:
        changed = once(changed, "function reset() {", "function reset() {\n  resetCheck();")
        # Cancelling the exit prompt leaves the page open. Notify an interrupted
        # probe before closing the worker so its status cannot hang indefinitely.
        changed = once(changed, '$("clear").onclick = () => {\n  dispose();',
                       '$("clear").onclick = () => {\n  active?.stop();')
    extra = (templates / "rental-comparison.js").read_text(encoding="utf-8")
    changed = once(changed, 'inlineHint.id = "inline-hint";\n$("feedback").after(inlineHint);',
                   'inlineHint.id = "inline-hint";\n$("feedback").after(inlineHint);\n' + extra)
    css, = re.findall(r"<style>(.*?)</style>", page, re.S)
    updated = css + """
#compare-fees{margin:10px 0 0 4px;min-height:44px}
#fee-comparison{table-layout:fixed;width:100%;border-collapse:collapse}
#fee-comparison :is(th,td){padding:10px 4px;text-align:center;overflow-wrap:anywhere;border-bottom:1px solid var(--line)}
#fee-comparison td:nth-child(3){white-space:pre-wrap}
#demo-nav{display:flex;align-items:center;gap:2px 16px;flex-wrap:wrap;font-size:.94rem}
#demo-nav a,#probe-run,#retry-photos{display:inline-flex;align-items:center;min-height:44px;color:var(--blue);font-weight:650}
#demo-nav a:focus-visible,#retry-photos:focus-visible{outline:3px solid var(--blue);outline-offset:1px}
#probe-run{margin-left:auto}
#check noscript,#loading{padding-block:16px}
header[inert],main[inert]{display:none}
@media(scripting:none){#loading,#probe-run{display:none}#check noscript{display:block}}
#check-result{padding:10px 14px;background:var(--soft);border-left:4px solid var(--blue)}
#check-result[data-state=ready]{border-color:var(--ok)}
@media(max-width:580px){#probe-run{margin-left:0;padding-inline:0}}
"""
    page = once(once(page, csp(css), csp(updated)), css, updated)
    # The multi-megabyte interpreter follows the form in the HTML. Do not
    # accept an early click or keystroke before the initial reset binds it.
    page = once(page, '<header>', """<div class="wrap" id="check">
<div id="demo-nav" role="navigation" aria-label="교수자 시연">
<a href="START.html">← 시연 시작으로</a>
<a href="walkthrough.html#p4" id="photos" target="_blank" rel="noopener">수업 사진 보기 (새 탭)</a>
<button id="probe-run" disabled>Python 실행 점검</button>
</div>
<noscript>이 PC에서는 JavaScript가 꺼져 있습니다. ‘수업 사진 보기’를 눌러 계속하세요.</noscript>
<p id="loading">Python 실습을 준비하고 있습니다. 화면이 바뀌지 않으면 ‘수업 사진 보기’를 눌러 계속하세요.</p>
<p role="status" id="check-result" hidden></p>
</div>
<header inert>""")
    page = once(page, '  <noscript>이 파일은 JavaScript와 WebAssembly를 지원하는 브라우저에서 열어 주세요.</noscript>', '')
    page = once(page, '<main class="wrap">', '<main class="wrap" inert>')
    page = once(page, '<span id="step" role="status"></span>',
                '<span id="step" role="status">Python 실습을 준비하는 중입니다.</span>')
    page = once(page, 'id="run">', 'id="run" disabled>')
    changed = once(changed, "\nreset();\n})();", """
reset();
$("loading").hidden = true;
$("run").disabled = false;
document.querySelector("header").inert = false;
document.querySelector("main").inert = false;
""" + (templates / "practice-check.js").read_text(encoding="utf-8") + "\n})();")
    return once(once(page, csp(script), csp(changed)), script, changed).encode()


def authoring(raw):
    page = raw.decode()
    css, = re.findall(r"<style>(.*?)</style>", page, re.S)
    updated = css + "\nheader a{color:var(--ink);display:inline-flex;align-items:center;min-height:44px}\n"
    page = once(once(page, csp(css), csp(updated)), css, updated)
    return once(page, '<header><div class="row"><span>Python 3.12 · 교수자 전용</span>',
                '<header><div class="row"><a href="START.html">← 시연 시작으로</a>'
                '<span>Python 3.12 · 교수자 전용</span>').encode()


def slides(key, raw, mac):
    page = raw.decode()
    if key == "walkthrough.html":
        if not mac:
            page, count = re.subn(r"<p><b>직접 실습하기</b>.*?</p>\s*<p><b>마치기</b>.*?</p>",
                                  '<p>모의 수업을 촬영한 사진입니다. 실제 코드는 <a href="practice.html" '
                                  'target="_blank" rel="noopener">Python 연습 탭</a>에서 실행하세요.</p>', page, flags=re.S)
            if count != 1 or ".command" in page:
                raise ValueError("이동용 안내 문구를 확인하세요.")
        previous = "1~11단계" if 'id="p17"' in page else "1~9단계"
        page = once(page, "새 모의 수업에서 시작합니다.",
                    f"여기부터 별도의 모의 수업입니다. {previous}를 직접 진행했다면 시연을 종료하고 새로 시작하세요."
                    if mac else "여기부터는 학생 세 명이 모두 60점인 별도의 모의 수업을 촬영했습니다.")
    label = "수업 촬영 화면" if key == "walkthrough.html" else "별도 덧셈 수업 · 촬영 화면"
    page = once(page, "<header>", '<div class="tour"><a href="START.html">← 시연 시작으로</a> · ' + label + '</div><header>')
    page = once(page, "</style>", "\n.tour{padding:10px 5%;background:#fff;color:#193c55;font-size:16px}"
                ".tour a{color:#134ea5;background:#fff;text-decoration:underline;padding:6px 0}\n</style>")
    css, = re.findall(r"<style>(.*?)</style>", page, re.S)
    return once(page, "'unsafe-inline'", "'" + csp(css) + "'").encode()


def delivery_editor(archive):
    """Use the current instructor page with only the pinned public lab from the demo."""
    from scripts.build_python_demo import editor
    sys.path.insert(0, str(HERE.parent / "src"))
    try:
        from autograde import python_faculty_studio as studio, python_lab_browser as lab
    finally:
        sys.path.pop(0)
    with ZipFile(BytesIO(archive.read("field/Autograde-Python-Lab.zip"))) as source:
        page = source.read(lab.PAGE)
    if sha256(page).hexdigest() != lab.PAGE_SHA256:
        raise ValueError("과제 제작에 쓰는 Python 실행 환경을 확인하세요.")
    current = studio._from_lab(page)
    if sha256(current).hexdigest() != studio.STUDIO_SHA256:
        raise ValueError("서버용 과제 편집기와 일치하지 않습니다.")
    return editor(current)


def resources(folder, *, mac, readiness_inputs=None):
    from scripts.faculty_browser_evidence import evidence
    materials = {}
    with ZipFile(BytesIO(pin(folder / DEMO, DEMO_SHA, 48 << 20))) as archive:
        practice = lesson(archive.read("faculty/practice.html"), recovery=readiness_inputs is not None)
        editor = (delivery_editor(archive) if readiness_inputs is not None else archive.read("faculty/MAKE-LESSON.html"))
        if mac:
            materials = {
                "faculty/" + live.host.TEACHER: archive.read("faculty/Instructor.zip"),
                "student/" + live.host.STUDENT: archive.read("faculty/student/Autograde-Bicycle.zip"),
                "author": editor,
            }
    pages = {"START.html": intro(mac), "practice.html": practice, "MAKE-LESSON.html": authoring(editor)}
    if readiness_inputs is not None:
        pages["Browser-Notices.zip"] = evidence(pages, release=PORTABLE_RELEASE)
        course_setup(pages, readiness_inputs, mac=mac)
        if mac:
            # Include the reviewed example solutions only. Never copy files
            # from the presenter's live session or downloads directory.
            pages[PORTABLE_NAME] = portable(folder, readiness_inputs=readiness_inputs)
            pages["START.html"] = travel_link(pages["START.html"], pages[PORTABLE_NAME])
    else:
        pages["Browser-Notices.zip"] = evidence(pages)
        for key, (name, digest) in SLIDES.items():
            pages[key] = slides(key, pin(folder / name, digest, 4 << 20), mac)
    if not mac:
        name = "portable-readme.txt" if readiness_inputs is None else "portable-readme-4922.txt"
        guide = (TEMPLATES / name).read_text(encoding="utf-8")
        pages["00-START-HERE.txt"] = guide.replace("\n", "\r\n").encode("utf-8-sig")
    return pages, materials


def portable(folder, *, readiness_inputs=None):
    pages, _ = resources(folder, mac=False, readiness_inputs=readiness_inputs)
    if pages.keys() != PUBLIC_FILES:
        raise ValueError("이동용 시연 파일 목록이 다릅니다.")
    # ZIP entry order participates in the published digest, even if all of
    # the uncompressed files are identical. Keep it independent of assembly.
    common = ("START.html", "practice.html", "MAKE-LESSON.html", "Browser-Notices.zip")
    end = (("00-START-HERE.txt", "walkthrough.html", "opening.html") if readiness_inputs is None else
           ("opening.html", "walkthrough.html", "00-START-HERE.txt"))
    pages = {key: pages[key] for key in common + end}
    pages["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {key}\n"
                                   for key, data in sorted(pages.items())).encode()
    return packet(pages)


def travel_link(start, package, *, name=PORTABLE_NAME):
    section = (TEMPLATES / "transfer-4922.html").read_text(encoding="utf-8")
    section = once(section, "@@zip@@", name)
    section = once(section, "@@size@@", f"{len(package) / 1_000_000:.1f} MB")
    section = once(section, "@@digest@@", sha256(package).hexdigest())
    return once(start.decode(), '<section aria-labelledby="tour-title">',
                section + '<section aria-labelledby="tour-title">').encode()


def history_materials(folder, pages, guide):
    """Only attach the reviewed teacher ZIP, never the contents of a live class."""
    from scripts.build_faculty_start import FIRST_CLASS, LESSON, PORTABLE

    guide = once(guide, "이 Mac의 `Autograde-Python-Class-Mac` 폴더를 엽니다.",
                 "이 안내 파일과 같은 폴더에서 실행하세요.")
    guide = once(guide, "예시 답안 3건을 채점하고 정리 완료 메시지까지 확인합니다.",
                 "포털과 로그인 등 8개 경로가 통과하고 예시 답안 3건의 채점과 임시 수업 정리가 끝나는지 확인합니다.")
    updated = pin(folder / FIRST_CLASS / PORTABLE, LESSON[PORTABLE], 24 << 20)
    # Update the name, displayed size and file digest together. Keep earlier
    # rehearsal modes on their own original release.
    old = pages.pop(PORTABLE_NAME)
    anchor = '<section aria-labelledby="tour-title">'
    old_link = travel_link(anchor.encode(), old).decode()
    new_link = travel_link(anchor.encode(), updated, name=PORTABLE).decode()
    pages["START.html"] = once(pages["START.html"].decode(), old_link, new_link).encode()
    pages[PORTABLE] = updated
    return once(guide, PORTABLE_NAME, PORTABLE)


def launcher(program, manifest, *, check):
    flags = '--check' if check else '"$@"'
    return f"""#!/bin/bash
set -eu
umask 077
unset CDPATH PYTHONPATH PYTHONHOME NODE_OPTIONS NODE_PATH PLAYWRIGHT_NODEJS_PATH
export PATH=/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin NEXT_TELEMETRY_DISABLED=1
fail() {{
  echo "$1" >&2
  echo '같은 폴더에서 START.html을 열면 Python 연습과 수업 사진으로 시연할 수 있습니다.' >&2
  exit 1
}}
cd -P "$(/usr/bin/dirname "$0")" || fail '시연 폴더 위치를 확인하세요.'
[[ ! -L .live && -d .live ]] || fail '설치한 Mac에서 시연 폴더 전체를 확인하세요.'
cd .live
[[ -f launch.py && ! -L launch.py ]] || fail '시연 실행 파일이 없습니다.'
echo '{program}  launch.py' | /usr/bin/shasum -a 256 --status --check - || fail '시연 실행 파일이 변경되었습니다.'
for py in /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12 /opt/homebrew/opt/python@3.12/bin/python3.12 /opt/homebrew/bin/python3.12 /usr/local/bin/python3.12; do
    if [[ -x "$py" ]]; then
        exec "$py" -ISB launch.py --manifest {manifest} {flags}
    fi
done
fail '이 Mac에 Python 3.12가 필요합니다.'
"""


def course_setup(pages, inputs, *, mac=True):
    raw = pin(inputs / "교수자 수업 개설.html", COURSE_SETUP_SHA, 4 << 20)
    tour = pin(inputs / "교수자 시연 17장면.html", COURSE_TOUR_SHA, 4 << 20)
    pages["opening.html"] = slides("opening.html", raw, mac)
    pages["walkthrough.html"] = slides("walkthrough.html", tour, mac)
    if mac:
        pages["교수자 시연 17장면.html"] = tour
    page = pages["START.html"].decode()
    page = once(page, "학생에게는 <b>학생용 연습 ZIP</b>만 주세요.",
                "<b>배포 전 파일 확인</b>에서 보낼 ZIP을 선택하세요. "
                "‘학생용 파일 일치’가 표시된 학생용 연습 ZIP 한 개만 전달하세요.")
    if not mac:
        page = once(page, 'Python 수업 시연 · 교수자 전용', '교수자 전용 · 오프라인 시연')
    page = once(page, '수업 장면별로 보기</h2>', '수업 장면별로 보기 · 17장면</h2>')
    page = once(page, '<section aria-labelledby="other-title">', '<section id="setup" aria-labelledby="other-title">')
    page = once(page, '다른 수업 장면</h2>', '수업 개설과 평가 기준 확인</h2>')
    page = once(page, '<a href="walkthrough.html#p1">사진으로 보기</a>',
                '<a href="walkthrough.html#p1">사진으로 보기</a>\n          <a href="#setup">수업 개설과 평가</a>')
    if not mac:
        page = once(page, '모의 수업을 촬영한 화면입니다. 인터넷 연결 없이 볼 수 있습니다.',
                    '아래는 모의 수업을 촬영한 사진입니다. 학생에게 힌트가 전송되거나 점수가 저장되지는 않습니다.')
    page = once(page, 'href="walkthrough.html#p10"', 'href="walkthrough.html#p12"')
    page = once(page, "새 과제 만들기 · 10–14단계", "새 과제 만들기 · 12–17단계")
    page = once(page, '<div class="grid more">', '''<div class="grid">
        <a href="opening.html#grant">
          <strong>첫 수업을 여는 13단계</strong>
          <p>분반을 만들고 명단을 등록한 뒤, 첫 제출과 재제출 결과까지 확인합니다.</p>
        </a>
        <a href="opening.html#connections">
          <strong>수업에 들어오지 못한 학생 찾기</strong>
          <p>명단과 실제 접속 가능 인원을 대조하고, 브라우저 실습과 제출 권한을 확인합니다.</p>
        </a>
        <a href="walkthrough.html#p10">
          <strong>교수자가 직접 진행한 단계 기록하기</strong>
          <p>10단계에서 스스로 마친 일과 안내를 받은 일을 구분합니다. 실제 관찰은 동의를 받은 뒤 진행하세요.</p>
        </a>
      </div>
      <div class="grid">
        <a href="walkthrough.html#p11">
          <strong>최신 60점과 이전 최고 100점 비교</strong>
          <p>11단계에서 같은 학생의 세 번의 제출과 성적에 반영할 점수를 확인합니다.</p>
        </a>''')
    pages["START.html"] = once(page, '첫 수업 개설과 제출 · 덧셈 예제', '학생의 첫 제출과 재도전 · 덧셈 예제').encode()


def live_server(folder, *, readiness_inputs=None, scoped_followup=False, history=False):
    """Bind the launcher's release label to the server bytes selected for this lesson."""
    if history:
        if scoped_followup or readiness_inputs is None:
            raise ValueError("--history에는 단독 판 선택 및 --readiness-inputs가 필요합니다.")
        from scripts.prepare_python_readiness_update import COHORT
        return HISTORY_RELEASE, pin(readiness_inputs / "standard.tar.gz", COHORT["standard"], 16 << 20)
    if readiness_inputs is not None:
        release, digest = ((SCOPED_RELEASE, SCOPED_SERVER) if scoped_followup
                           else (PORTABLE_RELEASE, REHEARSAL_SERVER))
        return release, pin(readiness_inputs / "standard.tar.gz", digest, 16 << 20)
    if scoped_followup:
        raise ValueError("--scoped-followup에는 --readiness-inputs가 필요합니다.")
    from scripts import build_institution_handoff as pair
    from scripts.prepare_python_feedback_update import OPENING
    inputs = folder / "Autograde-Python-First-Class/operations" / pair.OPENING_RELEASE / pair.OPENING
    size, expected = pair.OPENING_PINS[pair.OPENING]
    with ZipFile(BytesIO(pin(inputs, expected, size))) as bundle:
        kit = bundle.read("standard/" + live.offline.KIT)
    if sha256(kit).hexdigest() != OPENING["standard"]:
        raise ValueError("표준판 설치 묶음의 지문을 확인하세요.")
    return "R10.49.21", kit


def _local_room(runtime, additions):
    """Bind the Mac-only adapter before sealing this new, private rehearsal.

    The server archive, QA sources and previously issued launchers stay
    byte-for-byte unchanged. Fail if the reviewed integration points moved.
    """
    helper = runtime / "mac_room.py"
    host = runtime / "faculty_live.py"
    raw = additions[host]
    if host.is_symlink() or host.read_bytes() != raw:
        raise ValueError("시연용 수업 서버 원본을 확인하세요.")
    code = once(raw.decode(), "import signal\n", "import signal\nimport mac_room\n")
    code = once(code, 'tls.ClassroomHTTPS(IMAGE, "native", source / "web", worker_count=4)',
                'mac_room.MacRoom(tls, temp, IMAGE, TrialError)')
    code = once(code, 'require(all(tls.check_portal(web, api).values()), "포털 또는 채점 API를 확인하세요.")',
                'mac_room.verify(web, api, TrialError)')
    additions[helper] = (TEMPLATES / helper.name).read_bytes()
    with helper.open("xb") as dest:
        dest.write(additions[helper])
    additions[host] = code.encode()
    host.write_bytes(additions[host])


def classroom(kit, runtime, qa, materials, offline_path, *, history=False):
    from scripts import build_python_opening_update as opening
    from scripts import mac_rehearsal_runtime
    with ZipFile(BytesIO(pin(qa, opening.RUNNER, 1 << 20))) as checker:
        materials.update({name: checker.read(name) for name in live.QA})
        lock = checker.read("qa-requirements.txt")
    if sha256(lock).hexdigest() != live.offline.LOCK_PINS["qa-requirements.txt"]:
        raise ValueError("점검용 잠금 파일이 다릅니다.")
    root, additions = live.unpack(runtime, kit, materials)
    if history:
        _local_room(runtime, additions)
    editor = runtime / "수업 자료/MAKE-LESSON.html"
    editor.write_bytes(materials["author"])
    additions[editor] = materials["author"]
    mac_rehearsal_runtime.stage(runtime, root, offline_path)
    print("2/3 · 캠퍼스 서버에 접속하지 않고 웹 포털을 빌드합니다.", flush=True)
    live.build_lesson(root, (kit, lock), offline_path, additions, root / "scripts/deploy/web_vendor")
    live.record_inputs(runtime, root, additions)


def finalize(room, proxy, *, release="R10.49.21"):
    from scripts.faculty_tryout import mac_start
    from scripts.faculty_live import IMAGE
    runtime = room / ".live"
    if proxy:
        for name, expected in PROXY.items():
            dest = runtime / "proxy" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(pin(proxy / name, expected, 8 << 20))
            dest.chmod(0o700 if dest.name == "nginx" else 0o600)
    entry = Path(mac_start.__file__).read_bytes()
    (runtime / "launch.py").write_bytes(entry)
    data = dict(release=release, image=IMAGE, files=mac_start.contents(runtime))
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    (runtime / "runtime.json").write_bytes(raw)
    for name in (BOOT, CHECK):
        start = room / name
        start.write_text(launcher(sha256(entry).hexdigest(), sha256(raw).hexdigest(), check=name == CHECK))
        start.chmod(0o700)
        subprocess.run(["/bin/bash", "-n", start], check=True, timeout=10)


def build(folder, dest, qa, offline_path, proxy, *, readiness_inputs=None, scoped_followup=False, history=False):
    if (platform.system(), platform.machine(), sys.version_info[:2]) != ("Darwin", "arm64", (3, 12)) or os.geteuid() == 0:
        raise ValueError("Apple Silicon Mac의 일반 계정과 Python 3.12로 준비하세요.")
    if os.path.lexists(dest) or dest.parent.resolve(strict=True) != dest.parent:
        raise ValueError("실제 폴더 아래에 새 시연 폴더를 지정하세요.")
    with TemporaryDirectory(dir=dest.parent, prefix=".rehearsal-") as temp:
        room = Path(temp) / "lesson"
        runtime = room / ".live"
        runtime.mkdir(mode=0o700, parents=True)
        print("1/3 · 표준판과 모의 수업 자료를 대조합니다.", flush=True)
        release, kit = live_server(folder, readiness_inputs=readiness_inputs, scoped_followup=scoped_followup,
                                   history=history)
        pages, materials = resources(folder, mac=True, readiness_inputs=readiness_inputs)
        if scoped_followup or history:
            marker = '<p class="notice"><b>시연을 마칠 때</b>'
            steps = ('<p><b>피드백을 보낸 뒤 무엇이 달라졌나요?</b>　공통 피드백에서 A·B의 답안을 확인하고 '
                     '두 사람만 선택해 공개합니다. 완료 화면에서 <b>이번 대상 2명 확인</b>을 열어 두세요. '
                     'A가 답안을 고쳐 제출하면 이 탭에서 <b>새로고침</b>을 누릅니다. '
                     '<b>해당 항목 통과</b>에는 A, <b>재제출 대기</b>에는 B가 보입니다.</p>\n      ')
            if history:
                steps += ('<p><b>명단을 닫았다면</b>　교수자 탭에서 <b>피드백 이후 변화 → 내가 보낸 공통 피드백</b>을 '
                          '열고 공개 시각과 항목을 확인하세요. <b>2명 변화 보기</b>로 다시 비교할 수 있습니다. '
                          '이 Mac에서는 시연 종료와 함께 임시 수업 기록이 삭제됩니다.</p>\n      ')
            pages["START.html"] = once(pages["START.html"].decode(), marker, steps + marker).encode()
        guide = (HERE.parent / "docs/operations/python-presenter-4921.md").read_text(encoding="utf-8")
        # The detailed operations manual is only present in the source checkout.
        body, link, _ = guide.partition("\n추가 안내는 [과제 출제와 제출 절차]")
        if not link or "](python-live-class.md)" in body:
            raise ValueError("시연 안내에서 외부 문서 링크를 확인하세요.")
        body = body.replace("R10.49.21", release, 1)
        if readiness_inputs is not None:
            body = once(body, "10–14단계에서 별도 수업의 새 과제 등록을 볼 수 있습니다.",
                        "10–11단계에서 교수자 실습 기록과 점수 하락을, 12–17단계에서 별도 수업의 새 과제 등록을 볼 수 있습니다.")
            body = once(body, "`Autograde-Python-Portable-R10.49.21-r2.zip` 하나를 복사하세요.",
                        f"시작 화면에서 **다른 PC로 시연 자료 가져가기**를 열어 **교수자용 시연 ZIP 저장**을 누르세요. "
                        f"`{PORTABLE_NAME}` 하나만 복사하세요. 직접 만든 과제와 실습 기록은 포함되지 않습니다.")
            body = body.rstrip() + (
                "\n\n**시연 중 로그아웃했다면**　전환 창에서 **로그아웃된 시연 계정 다시 열기**를 누르고 "
                "해당 역할을 선택하세요. 이전 창에서 아직 제출하지 않은 코드나 작성 중인 내용을 먼저 확인하세요. "
                "새 창에는 저장된 기록만 이어지며, 이전 창의 입력은 자동으로 복사되지 않습니다. "
                "모의 수업이 끝나면 이 기능으로 기록을 복구할 수 없습니다."
                "\n\n**학생용 파일을 보내기 전**　모의 채점과 학생용 문제 미리보기를 마친 뒤 "
                "공개 범위를 확인하고 학생용 연습 ZIP을 받으세요. **배포 전 파일 확인**에서 "
                "전달할 파일을 선택하고 ‘학생용 파일 일치’를 확인하세요. "
                "과제를 수정하면 교수자용 파일도 다시 저장하고 전환 창에서 과제명을 확인하세요."
            )
        if scoped_followup or history:
            name = "Autograde-Python-Class-Mac" if history else "Autograde-Python-Presenter-Mac-Followup"
            body = body.replace("Autograde-Python-Presenter-Mac", name)
            body += ("\n\n**이번 피드백 대상만 확인하기**　A와 B에게 공통 피드백을 공개한 뒤 "
                     "‘이번 대상 2명 확인’을 열어 두세요. A가 다시 제출하면 이 탭에서 ‘새로고침’을 누릅니다. "
                     "‘해당 항목 통과’의 A와 ‘재제출 대기’의 B를 비교하고 A의 코드를 비교하세요. "
                     "같은 로그인에서 공개 후 최대 2시간까지 열 수 있습니다. 다른 PC용 ZIP에는 실시간 서버가 없습니다.")
        if history:
            body = history_materials(folder, pages, body)
            body += ("\n\n**명단을 다시 여는 방법**　교수자 계정으로 ‘피드백 이후 변화 → 내가 보낸 공통 피드백’을 선택합니다. "
                     "공개 시각, 평가 항목, 인원을 확인한 뒤 ‘2명 변화 보기’를 누릅니다. "
                     "수업 서버는 다음 로그인에도 기록을 유지합니다. Mac 시연은 종료 시 임시 수업을 삭제합니다.")
        for name, data in pages.items():
            (room / name).write_bytes(data)
        (room / "교수자 안내.md").write_text(body.rstrip() + "\n", encoding="utf-8")
        classroom(kit, runtime, qa, materials, offline_path, history=history)
        finalize(room, proxy, release=release)
        print("3/3 · 교수자 화면과 합성 답안 세 건을 채점한 뒤 정리를 확인합니다.", flush=True)
        live.host.check_start(room / BOOT)
        subprocess.run([room / BOOT, "--diagnose"], cwd=room, check=True, timeout=75)
        if os.path.lexists(dest):
            raise ValueError("같은 이름의 시연 폴더가 이미 있습니다.")
        room.rename(dest)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--materials", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--portable", action="store_true")
    mode.add_argument("--history", action="store_true",
                      help=f"개인 교수자별 공통 피드백 이력 모의 수업 ({HISTORY_RELEASE}).")
    mode.add_argument("--scoped-followup", action="store_true",
                      help=f"Mac 모의 수업에 후속 지도 대상별 조회를 적용합니다 ({SCOPED_RELEASE}).")
    parser.add_argument("--qa", type=Path)
    parser.add_argument("--offline", type=Path)
    parser.add_argument("--proxy", type=Path)
    parser.add_argument("--readiness-inputs", type=Path,
                        help=".22 수업 안내 2종이 있는 폴더. Mac 설치 시 선택한 판의 standard.tar.gz도 필요합니다 (기본 .22-r2).")
    args = parser.parse_args()
    if args.history and args.readiness_inputs is None:
        parser.error("--history에는 --readiness-inputs가 필요합니다.")
    if args.scoped_followup and args.readiness_inputs is None:
        parser.error("--scoped-followup에는 --readiness-inputs가 필요합니다.")
    os.umask(0o077)
    dest = args.output.absolute()
    try:
        if args.portable:
            if any((args.qa, args.offline, args.proxy)) or dest.suffix != ".zip" or dest.parent.resolve() != dest.parent:
                parser.error("이동용 시연에는 실행 도구와 서버 의존성이 필요하지 않습니다. 새 출력 ZIP을 지정하세요.")
            if args.readiness_inputs is not None and dest.name != PORTABLE_NAME:
                parser.error(f"이동용 파일명은 {PORTABLE_NAME}을 사용하세요.")
            data = portable(args.materials, readiness_inputs=args.readiness_inputs)
            with dest.open("xb") as stream:
                stream.write(data)
            print(sha256(data).hexdigest())
        elif args.qa and args.offline:
            build(args.materials, dest, args.qa, args.offline, args.proxy, readiness_inputs=args.readiness_inputs,
                  scoped_followup=args.scoped_followup, history=args.history)
            print("설치와 모의 수업 점검 완료 ·", dest / "START.html")
        else:
            parser.error("Mac 설치본에는 --qa와 --offline이 필요합니다.")
    except (OSError, Stop, BadZipFile, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"시연 준비 중단 · {error}\n")


if __name__ == "__main__":
    main()
