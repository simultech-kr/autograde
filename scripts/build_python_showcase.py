"""Create an offline Python teaching preview from reviewed evidence and an optional public runner."""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from . import build_faculty_tour as tour, build_ubuntu_rehearsal as release, ubuntu_rehearsal_report as report
    from . import prepare_portal_trial as trial, build_portal_field as field, python_web_rehearsal as web
    from . import inspect_portal_runtime as inventory
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_faculty_tour as tour, build_ubuntu_rehearsal as release, ubuntu_rehearsal_report as report
        import prepare_portal_trial as trial, build_portal_field as field, python_web_rehearsal as web
        import inspect_portal_runtime as inventory
    finally:
        sys.path.pop(0)

ROOT = Path(__file__).resolve().parent
VERSION = "R10.48"
CLASSROOM = "Autograde-Python-Classroom-20-Mac-R10.48.html"
# The historical Mac measurements must stay bound to the pair they actually ran.
CURRENT = "R10.49"
MAC_10490_KIT = "81d8e957eb663644df0b08e16ece60b962ce4e0876478540b592239dd89bdfcf"
MAC_10490_RUNNER = "9594287c28564bc2037c66e51480b4dae64781a936342abf2f076c21274125cb"
CURRENT_CLASSROOM = "Autograde-Python-Classroom-20-Mac-R10.49.html"
HOME = '<a href="START.html">← 시연 홈</a>'
REVIEW_EDITION = "R10.49.3 · 표준판"
# Cropped instructor notices from the isolated fractional-score rehearsal.
# Do not copy the rest of the browser session or any instructor input.
REVIEW_IMAGES = {
    "saved-review": "a795981b327e51aea2867b209e3f2c59d69712641f2fe58ea52dcf0b08f4b402",
    "corrected-review": "5d7a03a344a72e57d83d5ffbb4245ed1782d73fe1b038e6bccbf57a889ed3ca9",
    "editor-375": "f06bd071bbd84055869c1bf560269bb06674ae12ecef22dca30dcb2a2335db5c",
}


def _case_review(folder, header):
    body = field._text(ROOT / "faculty_tryout/case-review.html")
    css = field._text(ROOT / "faculty_tryout/case-review.css")
    for key, digest in REVIEW_IMAGES.items():
        raw = release.reference._read(folder.absolute() / (key + ".png"), 256 << 10)
        token = "@@" + key + "@@"
        if sha256(raw).hexdigest() != digest or body.count(token) != 1:
            raise ValueError("출제 점검 화면은 검토된 모의 수업 캡처만 사용하세요.")
        body = body.replace(token, "data:image/png;base64," + b64encode(raw).decode("ascii"))
    return (header.replace("default-src 'none';", "default-src 'none'; img-src data:;")
            .replace("</style>", css + "</style>")
            .replace("Python 수업 시연 ·", "과제 공개 전 점검 ·") + body).encode()


def _with_home(page, marker, *, standalone_tour=False):
    # The tour's stylesheet is already pinned by its CSP. Only insert the link
    # into the bundle, so the separately shared single-file tour stays portable.
    if page.count(marker) != 1:
        raise ValueError("시연 홈으로 돌아가는 링크 위치를 확인하세요.")
    if not standalone_tour:
        page = page.replace("</style>", "header a{color:inherit;font-weight:650;padding:10px 0}</style>")
    return page.replace(marker, marker + HOME).encode()


def _practice_notices(runtime):
    """Use the same verified supplement on the projector and in the public lab."""
    inventory.NOTICES["verify_runtime"](runtime)
    supplement = inventory.NOTICES["extra_notices"]()
    source = ROOT.parent / "src" / inventory.STUDIO_NOTICES
    if json.loads(inventory.kit._read(source, 32 << 10)) != supplement:
        raise ValueError("과제 편집기와 교수자 체험본의 고지 원문이 다릅니다.")
    items = runtime["notices"][:9] + supplement
    if len(items) != 14 or inventory.canonical(items) != inventory.FULL_DIGEST:
        raise ValueError("Python 실행 환경의 고지 14건을 확인하세요.")
    rows, texts = inventory.notice_files(items)
    if len(texts) != len(items):
        raise ValueError("고지 파일의 이름이 중복됩니다.")
    # Keep these readable with scripting disabled. HTML parsers remove the
    # first LF after <pre>, so insert one to preserve leading whitespace.
    sections = "".join(
        f'<details><summary>{escape(row["title"])}</summary>'
        f'<p>출처　<code>{escape(row["source"])}</code></p>'
        f'<pre lang="en" tabindex="0">\n{escape(texts[row["path"]].decode())}</pre></details>'
        for row in rows
    )
    encoded = b64encode(inventory.notice_bundle(texts)).decode("ascii")
    panel = f"""<details id="runtime-notices">
<summary>Python 실행 환경과 오픈소스 고지 14건</summary>
<p>이 체험본은 Python 3.12.7과 Pyodide 0.27.7을 사용합니다. 항목을 열면 출처와 원문을 볼 수 있습니다.</p>
<a download="Autograde-Python-Notices.zip" href="data:application/zip;base64,{encoded}">고지 원문 14건 저장 · ZIP</a>
{sections}</details>"""
    return items, panel


def _practice(lab):
    # Only the reviewed public lab supplies executable bytes. Keep the teacher
    # archive, official tests, other lessons and local profiles out of the page.
    raw = release.reference._read(lab.absolute(), 8 << 20)
    release.reference._check_lab(raw)
    runtime = field._public_runtime(raw)
    items, credits = _practice_notices(runtime)
    runner = field._text(field.RUNNER)
    if (sha256(runner.encode()).hexdigest() != field.RUNNER_HASH or
            not runtime["bridge"].startswith("<script>") or not runtime["bridge"].endswith("</script>")):
        raise ValueError("학생 실습 실행기와 원본을 확인하세요.")
    checks = ROOT.parent / "src/autograde/workshops/python_bicycle/instructor/tests.json"
    cases = [dict(input=c["input"], output=c["output"], hint=c["hint"]) for c in
             json.loads(checks.read_text(encoding="utf-8"))["tests"] if c["public"] is True and c.get("practice") is True]
    if [(c["input"], c["output"]) for c in cases] != [("30\n", "0\n"), ("50\n", "1000\n"), ("31\n", "500\n")]:
        raise ValueError("자전거 수업의 공개 예제와 비교 순서를 다시 확인하세요.")
    root = ROOT / "faculty_tryout"
    return dict(payload=field._json(dict(runtime, cases=cases, notices=items)), credits=credits,
                bridge_hash=field._pin(runtime["bridge"][8:-9]),
                panel=field._text(root / "practice.html"), css=field._text(root / "practice.css"),
                script=runner + "\n" + field._text(root / "practice.js"))


def pages(screens, record, *, lab=None, institution=False, case_review=None):
    # Never attach the incoming JSON, the screenshot directory or an instructor ZIP.
    practice = _practice(lab) if lab is not None else None
    lesson, _, version = tour.reviewed_tour(screens, mac_class=True, practice=practice)
    previous = version == "10.48.0"
    if case_review is not None and (not institution or version != "10.49.2"):
        raise ValueError("출제 점검에는 Mac 10.49.2 수업과 기관 R10.49.3 표준판 기록이 필요합니다.")
    if institution:
        if not practice:
            raise ValueError("기관 시험 기록은 학생 실습 파일과 함께 선택하세요.")
        label = REVIEW_EDITION if case_review is not None else "R10.49.2 · 표준판"
        kit, = [key for key, name in web.EDITIONS.items() if name == label]
        # These captures and 20-seat measurements were made before the
        # dedicated upgrade rehearsal. Do not relabel them with a later runner.
        runner, target = trial.TOOLS_PIN, "classroom-20.html"
        if case_review is None and version == "10.49.2" and (kit, runner) != (trial.KIT_PIN, trial.TOOLS_PIN):
            raise ValueError("현재 Mac 앱과 기관 표준판의 원본이 일치하지 않습니다.")
    elif previous:
        pins = release.RELEASES[VERSION]
        kit, runner, label, target = pins[release.KIT], pins[release.RUNNER], VERSION, CLASSROOM
    elif version == "10.49.0":
        kit, runner, label, target = MAC_10490_KIT, MAC_10490_RUNNER, CURRENT, CURRENT_CLASSROOM
    else:
        raise ValueError("모의 수업의 설치본과 측정 도구를 먼저 확인하세요.")
    profile = dict(release=label, kit_sha256=kit, runner_sha256=runner,
                   image_platform="linux/arm64", arch="arm64", workers=8, guidance={}, require_stages=institution,
                   image_sha256="457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")
    passed, summary = report.render(record, profile, (ROOT / "ubuntu_rehearsal_report.html").read_text("utf-8"), 0)
    if not passed:
        raise ValueError(f"{label} Mac 모의 수업 20명과 두 회차의 채점 결과를 확인하세요.")
    home = (ROOT / "faculty_tryout/showcase.html").read_text("utf-8")
    if previous:
        summary = summary.replace("<main>", """<main>
<p><strong>이전 버전 R10.48의 측정 기록입니다.</strong> 현재 운영 서버와 학교 실습실의 성능은 현장에서 별도로 측정하세요.</p>""")
    else:
        home = (home.replace("10.48.0 모의 수업 기록", f"{version} 모의 수업 기록")
                .replace(CLASSROOM, target)
                .replace("이전 버전 측정 기록 · R10.48", f"Mac 모의 수업 측정 · {label}"))
    lesson_page = _with_home(lesson.decode(), '<header>', standalone_tour=True)
    measurement = _with_home(summary, '<header>')
    if practice:
        # Keep all portal credentials, teacher solutions, prototype screens
        # and private tests out of the file that can be opened on a projector.
        intro = field._text(ROOT / "faculty_tryout/practice-home.html")
        header = home.split("<body>", 1)[0]
        if intro.count("@@credits@@") != 1:
            raise ValueError("체험 안내의 오픈소스 고지 위치를 확인하세요.")
        intro = intro.replace("@@credits@@", practice["credits"])
        header = header.replace("</style>", field._text(ROOT / "faculty_tryout/practice-notices.css") + "</style>")
        start = header + intro.replace("@@app@@", version).replace("@@report@@", target).replace("@@release@@", label)
        if case_review is not None:
            review = _case_review(case_review, header)
            # Keep the earlier three-file handout reproducible. Only this
            # edition has three follow-up activities under the live exercise.
            marker = f'<a href="{target}"><small>03　'
            if start.count(marker) != 1:
                raise ValueError("출제 점검으로 이동할 위치를 확인하세요.")
            start = start.replace(marker, f"""<a href="case-review.html"><small>03　과제 공개 전 점검 · {label}</small>
<h2>정답인데 왜 만점이 아닐까요?　→</h2>
<p>덧셈 문제에서 잘못 입력한 조건을 찾으세요. 교수자 화면에서 저장과 공개가 어떻게 달라지는지 확인합니다.</p></a>
<a href="{target}"><small>04　""")
            start = start.replace("</style>", """
@media(min-width:731px){nav{grid-template-columns:repeat(3,minmax(0,1fr));gap:24px}nav h2{font-size:19px}}
@media(min-width:1000px) and (max-height:820px){.primary{padding:26px 0}nav a{padding:16px 0}}
</style>""")
            return {"START.html": start.encode(), "lesson.html": lesson_page, target: measurement,
                    "case-review.html": review}
        return {"START.html": start.encode(), "lesson.html": lesson_page, target: measurement}
    writing = (ROOT.parent / "design/prototypes/technical-writing.html").read_text("utf-8")
    return {
        "START.html": home.encode(),
        "lesson.html": lesson_page,
        target: measurement,
        "writing.html": _with_home(writing, '<header><div class="wrap bar">'),
    }


def build(screens, record, output, *, lab=None, institution=False, case_review=None):
    if output.suffix != ".zip" or output.parent.resolve(strict=True) != output.absolute().parent:
        raise ValueError("기존 폴더에서 새 ZIP 파일명을 선택하세요.")
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, raw in pages(screens, record, lab=lab, institution=institution, case_review=case_review).items():
            archive.writestr(ZipInfo(name), raw, compress_type=ZIP_DEFLATED)
    data = buffer.getvalue()
    with os.fdopen(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
        stream.write(data)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("screens", "record", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--lab", type=Path, help="검증한 학생용 Autograde-Python-Lab.zip을 넣어 실습 단계에서 Python을 실행합니다.")
    parser.add_argument("--institution", action="store_true", help="Mac 수업 캡처와 별도로 기관 표준판의 동시 제출 기록을 표시합니다.")
    parser.add_argument("--case-review", type=Path, help="기관 R10.49.3의 검토된 출제 점검 캡처 폴더")
    args = parser.parse_args()
    print(build(**vars(args)), args.output.name)
