"""Apply the current disclosure and delivery checks to the pinned Visit editor.

The original handoff and its verification tools are immutable. Build this
instructor-only revision in a new directory, never on top of a prior handoff.
"""
from pathlib import Path

from . import build_professor_workshop as workshop, faculty_pack_notices as notices
from .build_cohort_portable import _manifest, _replace
from .institution_packages import digest, require

RELEASE = "R10.49.29.1"
ASSETS = Path(__file__).resolve().parents[1] / "src/autograde/workshops/faculty"


def editor(raw: bytes) -> bytes:
    require(digest(raw) == notices.WORKSHOP_EDITOR, "원본 실습 편집기를 확인하세요.")
    page = raw.decode()
    js = workshop.block(page, "script")
    first, last = "function checkDisclosure(d){", "function renderFeedbackReview(d){"
    draft = (ASSETS / "author_draft.js").read_text(encoding="utf-8")
    # .29.1 retains its original feedback preview. The .30 portal separately
    # labels shortened public examples for its updated server grader.
    end_disclosure = draft.index("\n// Match the grader's Python str[:400]")
    js = workshop.section(js, first, last, draft[draft.index(first):end_disclosure] + "\n")
    marker = "// Recheck two saved handouts"
    controls = (ASSETS / "faculty_studio.js").read_text(encoding="utf-8")
    js += "\n" + controls[controls.index(marker):]
    page = workshop.replace_block(page, "script", js)
    guide = (ASSETS / "editor.html").read_text(encoding="utf-8")
    start, end = "<h2>포털에 등록하는 순서</h2>", "</ol>\n</section>\n</aside>"
    page = workshop.section(page, start, end, guide[guide.index(start):guide.index(end)])
    return page.encode()


def apply(files):
    lab = {k.removeprefix("professor/lab/"): v for k, v in files.items() if k.startswith("professor/lab/")}
    lab[notices.EDITOR] = editor(lab[notices.EDITOR])
    lab["Browser-Notices.zip"] = notices.review(lab, review_points=True, guided=True, workshop=True, delivery=True)
    del lab["SHA256SUMS"]
    lab["SHA256SUMS"] = _manifest(lab)
    files.update({"professor/lab/" + k: v for k, v in lab.items()})
    professor = {k.removeprefix("professor/"): v for k, v in files.items()
                 if k.startswith("professor/") and k != "professor/SHA256SUMS"}
    files["professor/SHA256SUMS"] = _manifest(professor)
    note = _replace(files["README.md"].decode(), "시연 R10.49.29", f"시연 {RELEASE}")
    files["README.md"] = _replace(
        note, "직접 만든 과제는 편집기의 배포 전 파일 확인을 사용하세요.",
        "직접 만든 과제는 [저장한 ZIP 두 개 대조](professor/lab/MAKE-LESSON.html#delivery)에서 확인하세요. "
        "교수자용 ZIP과 학생용 ZIP을 차례로 고른 뒤 문제와 시작 코드를 읽고, 일치하면 학생용 파일만 다시 저장해 전달합니다. "
        "비공개 채점 기준과 정답은 포털에서 따로 검증하세요.\n"
        "   학생용 연습 화면에서 **사용 안내 → 실행 환경과 오픈소스 고지**를 열면 14개 고지를 읽을 수 있습니다."
    ).encode()
