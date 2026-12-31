"""Offline, single-assignment professor demonstration from the R10.49.32 editor and public exercise."""
from __future__ import annotations

from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))

from scripts import bicycle_practice as practice, build_coaching_classroom as base
from scripts import faculty_browser_evidence as evidence, build_professor_workshop as store
from scripts.build_cohort_portable import _manifest, _read
from scripts.institution_packages import digest, require

NAME = "Autograde-Python-Bicycle"
EDITOR = "MAKE-LESSON.html"
PUBLIC = "TRY-BICYCLE.html"
COACH = "professor/Coaching.html"
CHECK = "35f5c7bd7b168f3c242a254b31588c13614404e2c7c14619f1beeceefd442e69"
REFERENCE = "8976b7a831e89db7c24a2b433fe5fe3c7db11f125cda2b2aed7d08d0d5fe531a"
TEACHER = "211f544b7e2a2de00d3a7c271a6d00dda5e5e9e5d7a7eae0e6eca9fb41866d31"


def replace(text, old, new):
    require(text.count(old) == 1, f"교수자 편집기의 기준 위치를 확인하세요. {old[:24]}")
    return text.replace(old, new)


def policy_hash(text, tag):
    content, = re.findall(f"<{tag}>(.*?)</{tag}>", text, re.S)
    return "sha256-" + b64encode(sha256(content.encode()).digest()).decode()


def guide(original):
    require(digest(original) == base.visit.EDITOR, "검토한 R10.49.32 과제 편집기가 필요합니다.")
    page = original.decode("utf8")
    previous = {k: policy_hash(page, k) for k in ("style", "script")}

    def change(old, new):
        nonlocal page
        page = replace(page, old, new)

    def source(name):
        return (HERE / ("bicycle_" + name)).read_text(encoding="utf8").strip()

    change("<body>", '<body>\n' + source("home.html") + '\n<div id="teach-edit" hidden>')
    change("</footer>", "</footer>\n</div>")
    change("</style>", source("authoring.css") + "\n</style>")
    change('<span class="private">정답 포함 · 학생 공유 금지</span>', '''<div class="row">
<span class="private">정답 포함 · 학생 공유 금지</span>
<button type="button" id="teach-home">편집 화면 가리기</button></div>''')
    change('<h1>Python 과제 만들기</h1>', '<div class="strip"><h1 id="teach-heading" tabindex="-1">내 수업 준비</h1>'
           '<button class="jump" type="button" id="teach-jump">배포 준비로 이동 ↓</button></div>')
    change('예제를 선택하고 정답과 오답을 실행해 보세요. 학생용 연습 파일과 포털 등록용 과제를 따로 저장할 수 있습니다.',
           '문제와 채점 기준을 수정한 뒤 모의 채점을 진행하세요. 탭을 닫기 전에는 작업본을 저장하세요.')
    change('id="open">ZIP 열기', 'id="open">교수자 ZIP 열기')
    change('과제명<input id="title"', '과제명<input aria-describedby="teach-pair" id="title"')
    change('maxlength="200"></label>\n<label>학생에게 보이는',
           'maxlength="200"><small id="teach-pair" class="teach-tip"></small></label>\n<label>학생에게 보이는')
    change('<h2>모의 채점과 파일 저장</h2>', '<h2 id="teach-step"></h2><p id="teach-action" role="status"></p>')
    change('<label class="check"><input id="approve"', '<p id="teach-stops" class="small"></p>'
           '<label class="check"><input id="approve"')
    change('<div id="feedback-content"></div></details>', '''<div id="feedback-content"></div></details>
<button type="button" class="primary" id="teach-done">공개 범위 확인으로 이동</button>''')
    change('<h3>학생용 실습</h3>', '<h3>학생에게 전달</h3>')
    start = page.index('<button id="download"')
    actions = page[start:page.index('<div class="stack tight" id="student-area">', start)]
    change(actions, "")
    change('<h2>포털에 등록하는 순서</h2>', '<details><summary>포털 등록과 공식 제출 방법</summary>')
    change('과제 관리 → 이전 과제 가져오기', '과제 관리 → 과제 가져오기')
    change('</ol>\n</section>\n</aside>', '''</ol></details>
<a class="coach-link" id="teach-coach-link" href="professor/Coaching.html" target="_blank" rel="noopener noreferrer">자전거 과제 오답 지도 사례 ↗</a>
</section>
</aside>''')
    change('<p class="small" id="student-proof" role="status" data-status=""></p>\n</div></div>',
           '''<p class="small" id="student-proof" role="status" data-status=""></p></div></div>
<div class="stack tight" id="teacher-area"><h3>교수자 포털에 등록</h3>
<p class="private">정답 포함 · 학생 공유 금지</p>
<p class="small">교수자 포털의 과제 가져오기에 이 ZIP을 압축 그대로 올리세요.</p>''' +
           actions.replace(' class="primary"', '') + '''<button type="button" id="teach-file-check" hidden>받은 교수자 ZIP 확인</button>
<p id="teach-file-status" class="small" role="status"></p></div>''')
    change('  replace(lessons[0]);\n});\ninstallDraftActions();', '  replace(bicycleLesson);\n});\ninstallDraftActions();')
    change('if(correction||!el("approve").checked)return;', 'if(!canHandOut()||!el("approve").checked)return;')
    change('  pendingSave={blob,name};', '''  pendingSave={blob,name};
  el("draft-state").dataset.kind=name.endsWith(".zip")?"zip":"draft";''')
    change('  el("draft-verify").hidden=status!=="pending";',
           '  el("draft-verify").hidden=status!=="pending";\n  syncInstructorProof(status,message);')
    change('화면 위의 파일 확인에서 저장한 ZIP을 선택하세요.', '‘받은 교수자 ZIP 확인’에서 저장한 파일을 선택하세요.')
    change('function syncPractice(){\n  syncDelivery();', 'function syncPractice(){\n  guideLesson();\n  syncDelivery();')
    change('replace(lessons[0]);\n</script>', source("authoring.js") + '\n</script>')
    for tag, value in previous.items():
        change(value, policy_hash(page, tag))
    return page.encode()


def original_pages(classroom):
    raw = _read(classroom / base.NAME, *base.receiving.COACHING_PROFESSOR)
    with ZipFile(BytesIO(raw)) as zipfile:
        original = zipfile.read("professor/" + EDITOR)
        coach = zipfile.read(COACH)
    require(digest(original) == base.visit.EDITOR and digest(coach) == base.COACHING_SHA,
            "시연 파일의 버전을 확인하세요.")
    return original, coach


def export_student(original):
    """Run only the frozen editor. No external connection, upload or real course is used."""
    from playwright.sync_api import sync_playwright

    require(digest(original) == base.visit.EDITOR, "오프라인 편집기 지문이 다릅니다.")
    with TemporaryDirectory() as temp, sync_playwright() as pw, \
            pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome, \
            chrome.new_context(offline=True, service_workers="block", locale="ko-KR") as context:
        private = Path(temp).resolve() / EDITOR
        private.write_bytes(original)
        page = context.new_page()
        errors = []
        context.on("request", lambda req: errors.append("network") if req.url.startswith(("https:", "http:")) else None)
        context.on("weberror", lambda err: errors.append("script"))
        page.goto(private.as_uri())
        page.select_option("#preset", "bicycle")
        for action in ("studio-check", "studio-start", "studio-preview", "close"):
            page.click("#" + action, timeout=120000)
        page.check("#approve")
        for selector, expected in (("download", TEACHER), ("student-export", REFERENCE)):
            with page.expect_download() as event:
                page.click("#" + selector)
            raw = event.value.path().read_bytes()
            require(digest(raw) == expected, "기준 자전거 과제와 내보낸 파일의 지문이 다릅니다.")
        require(not errors and not context.cookies(), "오프라인 실습 검증에서 오류가 발생했습니다.")
        return raw


def assemble(classroom, student=None):
    original, coach = original_pages(classroom)
    public = _read(student, 7 << 20, REFERENCE) if student else export_student(original)
    with ZipFile(BytesIO(public)) as student_zip:
        require(student_zip.namelist() == [base.visit.PAGE], "학생에게 보낼 원본 파일을 확인하세요.")
        lesson = student_zip.read(base.visit.PAGE)
    projection = practice.build(lesson)
    require(digest(projection) == CHECK, "공개 시연용 실습 화면이 변경됐습니다.")
    result = {EDITOR: guide(original), PUBLIC: projection, COACH: coach,
              "00-START-HERE.txt": (HERE / "bicycle_lesson_ko.txt").read_bytes()}
    result["professor/Browser-Notices.zip"] = evidence._bundle(
        result, ((EDITOR, "runtime"), (PUBLIC, "data")), base.RELEASE, NAME + ".zip", "자전거 실습과 과제 편집")
    result["SHA256SUMS"] = _manifest(result)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--classroom", type=Path, required=True)
    parser.add_argument("--student", type=Path, help="편집기로 생성한 자전거 학생용 ZIP. 생략하면 Chrome에서 다시 만듭니다.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        require(args.output.name == NAME, f"출력 경로의 마지막 이름은 {NAME}이어야 합니다.")
        files = assemble(args.classroom, args.student)
        packaged = base.build_python_acceptance._archive(files)
        archive = args.output.with_suffix(".zip")
        if not args.check:
            archive = store.local._new(archive)
        store.publish(args.output, files, check=args.check)
        if args.check:
            require(store.local.local(archive, len(packaged)) == packaged, "교수자 시연 ZIP과 검사 결과가 다릅니다.")
        else:
            with archive.open("xb") as stream:
                stream.write(packaged)
        report = dict(sha256=digest(packaged), size=len(packaged), signed=False, production_approved=False,
                      license_review_complete=False, official_submission=False)
        print(json.dumps(dict(report, release=base.RELEASE, checked=args.check, editor=digest(files[EDITOR]),
                             projection=digest(files[PUBLIC]), original_teacher=TEACHER, original_student=REFERENCE)))
    except (OSError, KeyError, ValueError, BadZipFile) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    os.umask(0o077)
    main()
