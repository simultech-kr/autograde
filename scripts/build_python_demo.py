"""Build the offline instructor demo. No student accounts, server keys or live URLs."""

import argparse
from base64 import b64decode, b64encode
import gzip
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    from build_python_teaching_4920 import _read, packet
    from build_python_teaching_room_4920 import render
    import inspect_portal_runtime as runtime
finally:
    sys.path.pop(0)

TEMPLATES = HERE / "faculty_tryout"
ROOM = "2a1be02f15859aec3ed282a8eadcdc0506d349454af851c791f6798c5707d710"
REVIEW = "19f8d6b5984b2b37ea73f67adde22bed1ab9a5e204766b4bb3492b39958672c6"
MEASUREMENTS = HERE.parent / "docs/operations/evidence/python-driver"
MAC = "d1d81125decdbc7fec93322ce417f2db5bdb5e99c058702876c91a821f2f03b1"
UBUNTU = "114dd979ad92834ed131c0f1e99f3a325de3445e404947efddb56e999ce05816"


def reviewed(path, digest):
    raw = _read(path, 40 << 20)
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"검토한 원본 파일과 일치하지 않습니다. {path.name}")
    return ZipFile(BytesIO(raw))


def once(text, before, after):
    if not before or text.count(before) != 1:
        raise ValueError("학습 화면 버전을 확인하세요.")
    return text.replace(before, after)


def csp(text):
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode("ascii")


def measurement(name, expected):
    raw = _read(MEASUREMENTS / name, 64 << 10)
    if sha256(raw).hexdigest() != expected:
        raise ValueError("수업 검증 기록을 다시 확인하세요.")
    record = json.loads(raw)
    if not record["synthetic"] or record["production_approved"]:
        raise ValueError("모의 수업 기록만 사용할 수 있습니다.")
    return record


def summary(label, data):
    if not (data["students"] == data["previous_verified"] == data["verified_logouts"] ==
            data["restore"]["verified_latest"] == data["guidance"]["retained"] == 20
            and data["portal_results"] == data["web_submissions"] == 40):
        raise ValueError("20명의 제출과 재제출을 확인하세요.")
    first, final = (data[wave + "_visible_seconds"]["max"] for wave in ("first", "final"))
    return (f"<p><strong>{escape(label)}</strong> · 점수 40건 확인<br>"
            f"점수 표시까지 최대 {first:.1f}초, 재제출은 최대 {final:.1f}초</p>")


def results():
    mac = measurement("mac-std.json", MAC)
    run, = mac["runs"]
    if not mac["passed"] or not run["passed"]:
        raise ValueError("설치 시험 결과를 확인하세요.")
    ubuntu = measurement("ubuntu-std.json", UBUNTU)
    if not (ubuntu["kit_sha256"] == mac["kit_sha256"] and ubuntu["web_class_passed"]
            and ubuntu["reauthenticated"] == 20 and ubuntu["containers_left"] == 0):
        raise ValueError("가상 서버의 재제출 기록을 확인하세요.")
    return (summary("Mac", run["web_capacity"]) +
            summary("Ubuntu 가상 서버", ubuntu["web_capacity"]) +
            "<p>Ubuntu는 Mac에서 다른 CPU를 모의 실행한 환경입니다. 첫 시험에서 로그인이 만료되어 "
            "다음 시험은 20명 모두 재제출 전에 비밀번호를 다시 확인했습니다.</p>")


def practice(lab, initial, corrected):
    """Customize a separate, teacher-only copy. Keep the distributable lab intact."""
    with ZipFile(BytesIO(lab)) as archive:
        name, = archive.namelist()
        html = archive.read(name).decode()
    block, = re.findall(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)
    lesson, = json.loads(block)["lessons"]
    if lesson["id"] != "assigned" or [c["input"] for c in lesson["cases"]] != ["30\n", "50\n", "31\n"]:
        raise ValueError("자전거 실습의 예제를 확인하세요.")
    def literal(s):
        return json.dumps(s, ensure_ascii=False).replace("<", r"\u003c")
    html = once(html, '"starter":' + literal(lesson["starter"]), '"starter":' + literal(initial))
    old_js, = re.findall(r'<script>(.*?)</script>', html, re.S)
    help_js = (TEMPLATES / "python-demo-lab.js").read_text(encoding="utf-8")
    help_js = once(help_js, "@@solution@@", literal(corrected))
    js = once(old_js, "\nreset();\n})();", "\n" + help_js + "\nreset();\n})();")
    js = once(js, "return item.hint || line+", "return rentalHint(item, actual) || item.hint || line+")
    js = once(js, "function render() {", "function render() {\n  demoHint();")
    js = once(js, "function busy(value) {", 'function busy(value) {\n  $("tip").disabled = inlineHint.disabled = value;')
    js = once(js, 'assigned ? "코드를 작성한 뒤 공개 예제 "+n+"개를 실행해 보세요."',
              'assigned ? "공개 예제 "+n+"개를 실행해 계산 결과를 비교하세요."')
    # Keep the previously failed 31-minute example in view after it passes.
    js = once(js, "state.selected = Math.max(0,matches.indexOf(false));",
              "state.selected = count === matches.length && state.history[1]?.code === lesson.starter"
              " ? 2 : Math.max(0,matches.indexOf(false));")
    html = once(once(html, csp(old_js), csp(js)), old_js, js)
    # Keep all original restrictions on the frame, Python worker and network.
    old_css, = re.findall(r'<style>(.*?)</style>', html, re.S)
    css = old_css + """
.bar{min-height:52px;gap:8px;flex-wrap:wrap;padding:5px 0}
#step{font-weight:650;font-size:.94rem;flex:1 1 310px}
#tip{color:var(--blue);background:var(--soft)}
#tip,#clear,#guide{min-height:42px}
#inline-hint{margin-top:10px;min-height:44px}
.heading{margin-top:12px}
@media(min-width:901px){.code,#source{height:clamp(319px,44vh,420px)}}
@media(max-width:580px){#step{flex-basis:100%}#guide{margin-left:0}}
"""
    html = once(once(html, csp(old_css), csp(css)), old_css, css)
    header, = re.findall(r"<header>.*?</header>", html, re.S)
    return once(html, header, """<header><div class="wrap bar">
<span id="step" role="status"></span><button id="tip">힌트 보기</button>
<button id="guide">사용 안내</button><button id="clear">실습 종료</button>
</div></header>""").encode()


def editor(raw):
    """Start on the same lesson. Move focus only when the instructor opens a dialog."""
    html = raw.decode()
    html = once(html, '<span class="brand">autograde</span>', '')
    if html.count(' autofocus>') != 3:
        raise ValueError("편집기 대화상자를 확인하세요.")
    html = html.replace(' autofocus>', '>')
    script, = re.findall(r'<script>(.*?)</script>', html, re.S)
    current = once(script, '\nreplace(lessons[0]);\n', '\nreplace(lessons.find(item=>item.key==="bicycle"));\n')
    current = once(current, 'el("sample").showModal();', 'el("sample").showModal(); el("close").focus();')
    current = once(current, 'studio.showModal();', 'studio.showModal(); el("studio-start").focus();')
    return once(once(html, csp(script), csp(current)), script, current).encode()


def runtime_inventory(files):
    """Check the actual runtime copies and supply the five additional notices
    alongside the pinned, unmodified nine-notice station test fixture.
    """
    pages = (("faculty/practice.html", "practice"), ("faculty/MAKE-LESSON.html", "editor"),
             ("faculty/student/Autograde-Bicycle.zip", "student"),
             ("faculty/student/Autograde-Cafe.zip", "student"),
             ("field/Autograde-Python-Lab.zip", "server"), ("field/START.html", "editor"))
    copies = []
    for path, kind in pages:
        raw = files[path]
        if path.endswith(".zip"):
            with ZipFile(BytesIO(raw)) as archive:
                name, = archive.namelist()
                raw = archive.read(name)
        if path == "field/START.html":
            license_block, = re.findall(rb'<script type="application/json" id="licenses">(.*?)</script>', raw, re.S)
            if runtime.canonical(json.loads(license_block)) != runtime.FULL_DIGEST:
                raise ValueError("실습실 점검 화면의 고지를 확인하세요.")
            packed = raw.split(b'id="bundle">', 1)[1].split(b"</script>", 1)[0]
            raw = gzip.decompress(b64decode(packed, validate=True))
        record, notices, pieces = runtime.read_runtime(raw, kind, path, path)
        if not copies:
            entries, texts = runtime.notice_files(notices)
            common = pieces
        elif common != pieces:
            raise ValueError("실습 파일의 Python 구성요소가 다릅니다.")
        copies.append(dict(path=path, sha256=runtime.digest(files[path]), embedded_notices=record["notices"],
                           additional_notices=[e["path"] for e in entries[record["notices"]:]]))
    inventory = dict(scope="offline Python browser runtime", license_review_complete=False,
                     python="3.12.7", pyodide="0.27.7", assets=common, copies=copies, notices=entries)
    files.update(texts)
    files["notices/browser.json"] = (json.dumps(inventory, indent=2, ensure_ascii=False) + "\n").encode()
    return "".join(
        f'<details><summary>{escape(entry["title"])}</summary>'
        f'<p>{escape(entry["source"])}</p><pre tabindex="0">{escape(texts[entry["path"]].decode())}</pre></details>'
        for entry in entries)


def build(delivery):
    with reviewed(delivery / "Autograde-Python-R10.49.20.zip", ROOM) as room:
        # Select only the pages and inputs needed during this demo.
        kept = ("faculty/MAKE-LESSON.html", "faculty/Instructor.zip", "faculty/student/",
                "faculty/screens/", "screens/", "field/", "walkthrough.html")
        files = {name: room.read(name) for name in room.namelist() if name.startswith(kept)}
        files["faculty/MAKE-LESSON.html"] = editor(files["faculty/MAKE-LESSON.html"])
        files["faculty/practice.html"] = practice(
            files["faculty/student/Autograde-Bicycle.zip"],
            room.read("faculty/first.py").decode(), room.read("faculty/revised.py").decode())
    with reviewed(delivery / "Autograde-Python-Grading-Review.zip", REVIEW) as review:
        for name in review.namelist():
            files["review/" + name] = review.read(name)
    page = (TEMPLATES / "python-demo.html").read_text(encoding="utf-8")
    page = once(page, "@@currentResults@@", results())
    files["START.html"] = render(once(page, "@@notices@@", runtime_inventory(files)), ("style", "script"))
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name, data in sorted(files.items())).encode()
    return packet(files)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--delivery", required=True, type=Path)
    dest = cli.add_mutually_exclusive_group(required=True)
    dest.add_argument("--output", type=Path)
    dest.add_argument("--check", type=Path)
    args = cli.parse_args()
    target = (args.output or args.check).absolute()
    if target.parent.resolve() != target.parent or target.suffix != ".zip":
        cli.error("실제 폴더 아래 ZIP 경로를 사용하세요.")
    try:
        raw = build(args.delivery.resolve(strict=True))
        if args.check:
            if _read(target, 64 << 20) != raw:
                cli.error("교수자 시연 파일과 일치하지 않습니다.")
        else:
            with target.open("xb") as stream:
                stream.write(raw)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    print(sha256(raw).hexdigest(), target.name)
