"""A teacher can follow the two-seat guide without exposing the private fixture."""
from html.parser import HTMLParser
from io import BytesIO
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

from autograde.assignment_admin import AssignmentAdminService, RunnerImageAvailabilityChecker
from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads
from autograde.instructor_download_web import _page
from autograde.instructor_trial import render
from autograde.platform_state import PlatformStateStore
from autograde.python_workshop import QUICK_START, build_workshop
from autograde.settings import AppPaths


BASE = "/courses/come2201/instructor"


class Guide(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.elements = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


def test_guide_is_a_closed_disclosure_with_a_single_section_local_destination():
    html = render(BASE)
    tags = Guide(html).elements
    assert tags[:2] == [("details", {"data-testid": "two-seat-trial"}), ("summary", {})]
    assert [attrs for tag, attrs in tags if tag == "a"] == [{"href": BASE}]
    assert not {"input", "form", "button", "script", "iframe"} & {tag for tag, _ in tags}
    for text in ("시험 분반", "모의 학생", "IDE 수락 1명", "전체 제출 0명", "전체 제출 1명",
                 "미제출 1명", "채점·공개 대기", "이전 최고 100점", "최신 60점", "A의 0점", "B의 미제출"):
        assert text in html
    assert html.index("100점이 공개") < html.index("최신 60점") < html.index("A의 0점")
    hostile = BASE + '" onclick="bad'
    assert [attrs for tag, attrs in Guide(render(hostile)).elements if tag == "a"] == [{"href": hostile}]


def test_guide_does_not_inline_private_teacher_material():
    workshop = build_workshop(QUICK_START)
    guide = render(BASE)
    secret, = [case for case in workshop["document"]["tests"] if not case["public"]]
    for key in ("title", "input", "output", "evaluation", "hint"):
        assert secret[key].strip() not in guide
    with ZipFile(BytesIO(workshop["grading"])) as grading:
        for role in ("solution", "negative"):
            for line in grading.read(f"{role}/main.py").decode().splitlines():
                assert line not in guide
    assert ".zip" not in guide and "/downloads" not in guide


def test_actual_draft_downloads_match_guide_and_expected_scores(tmp_path, monkeypatch):
    # This is a download and example check. No grading job or image is started.
    monkeypatch.setattr(RunnerImageAvailabilityChecker, "check", lambda *args: None)
    paths = AppPaths.from_value(tmp_path / "trial").ensure()
    admin = AssignmentAdminService(PlatformStateStore(paths.database), paths, grading_runtime="docker",
                                   runner_image="registry.example.edu/test/grade@sha256:" + "a" * 64)
    course = "come2201"
    draft = admin.create_python_workshop(course, creation_key="two-seat-trial-01", preset=QUICK_START)
    assert draft["visibility"] == "draft" and not draft["published_assignment_id"]
    downloads = InstructorAssignmentDownloads(admin)
    source = dict(draft_id=draft["draft_id"])
    path = f"{BASE}/drafts/{draft['draft_id']}/downloads"
    _, page = _page(SimpleNamespace(_base=lambda _: BASE), {"course_key": course},
                    downloads.catalog(course, **source), path)
    guide = render(BASE)
    read = "x, y = map(int, input().split())\n"
    samples = []
    for role, label, expression in (("solution", "정답 코드 원본", "print(x + y)"),
                                    ("negative", "오답 코드 원본", "print(abs(x + y))")):
        assert label in page and label in guide
        assert f'href="{path}/{role}.zip"' in page
        attachment = downloads.download(course, role, **source)
        with ZipFile(attachment["path"]) as archive:
            assert archive.namelist() == ["main.py"]
            assert archive.read("main.py").decode() == read + expression + "\n"
        # Only execute the two known examples, never code supplied by an upload.
        samples.append(read + expression + "\n")
    assert "print(0)" in guide
    samples.append(read + "print(0)\n")
    scores = []
    for program in samples:
        score = 0
        for case in draft["tests"]:
            output = subprocess.run([sys.executable, "-ISB", "-c", program], input=case["input"],
                                    text=True, cwd=tmp_path, capture_output=True, timeout=5, check=True)
            if output.stdout == case["output"]:
                score += case["weight"]
        scores.append(score)
    assert scores == [100, 60, 0]
    assert admin.get_draft(course, draft["draft_id"]) == draft
