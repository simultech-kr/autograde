"""Run the real web-only first lesson with a separate instructor watching its live board."""
from argparse import ArgumentParser
from functools import partial
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
DRIVER = "tests/isolated/check_first_course_board.py"
BOARD_CHECK = "two-seat guide and instructor board, web receipts 0/1/1, resubmitted 0/0/1, IDE 0"


def verify(web, output, lab=None):
    # The existing driver creates all identities via distinct browser contexts,
    # starts local HTTPS, and checks the real grader, scores and previous best.
    import check_first_course as first

    publish, exercise, capture = first.publish, first.exercise, first.capture
    stages = []
    teacher = base = None

    def guided_publish(page, course, shots, **options):
        nonlocal teacher, base
        teacher, base = page, course
        assert page.goto(base + "/assignments/new").ok
        guide = page.get_by_test_id("two-seat-trial")
        guide.locator("summary").click()
        expect(guide.locator("li").first).to_be_visible()
        expect(guide).to_contain_text("좌석 A")
        expect(guide).to_contain_text("좌석 B")
        guide.locator(f'a[href="{base}"]').click()
        expect(page.get_by_test_id("course-start")).to_be_visible()
        return publish(page, course, shots, **options)

    def watched_exercise(student, invite, assignment, shots, **options):
        assert teacher.goto(base).ok
        teacher.bring_to_front()
        teacher.locator(f'a[href="{base}?view=board"]').first.click()
        url = urlsplit(teacher.url)
        assert url.path == base and url.query == "view=board"
        board = teacher.locator("[data-course-board]")
        expect(board).to_be_visible()
        # Hold the automatic timer so each change must come from the explicit
        # refresh, without navigating or exposing any student's score.
        board.locator("[data-board-pause]").click()
        expect(board).to_have_attribute("data-state", "paused")

        def observe(stage):
            teacher.bring_to_front()
            sent, again = int(stage > 0), int(stage > 1)
            with teacher.expect_response("**" + base + "/overview/live") as fetched:
                board.get_by_role("button", name="지금 확인", exact=True).click()
            response = fetched.value
            assert response.status == 200 and "no-store" in response.headers["cache-control"]
            assert response.header_value("set-cookie") is None
            body = response.json()
            assert body["schema"] == "autograde.course-board.v1"
            assert body["course"] == base.split("/")[2] and body["selected"] is None and body["total"] == 1
            row, = body["rows"]
            counts = dict(accepted=0, resubmitted=again, published=sent, errors=0, waiting=0)
            assert row == dict(counts, assignment=assignment, submitted=sent, enrolled=1,
                               title=row["title"], due=row["due"])
            lesson = board.locator("[data-board-list] .cb-lesson")
            expect(lesson).to_have_count(1)
            expect(lesson).to_have_attribute("data-assignment", assignment)
            expect(lesson.locator(".cb-rate strong")).to_have_text(f"전체 제출 {sent}명 / 1명")
            for key, n in counts.items():
                expect(lesson.locator(f'[data-count="{key}"]')).to_have_text(f"{n}명")
            expect(board.locator(".cb-feedback")).to_contain_text("반영" if stage else re.compile("확인했습니다|반영"))
            expect(board).to_have_attribute("data-state", "paused")
            assert not any(s in board.inner_text() for s in (first.NUMBER, "0012702", "100점", "60점"))
            stages.append(stage)
            if stage == 2:
                capture(board, "board", shots)
            student.bring_to_front()

        def with_grade(panel, name, folder):
            # Existing screenshot points follow assertions for each public grade.
            capture(panel, name, folder)
            if name in ("hint", "result"):
                observe(1 if name == "hint" else 2)

        observe(0)
        with patch.object(first, "capture", with_grade):
            attempts = exercise(student, invite, assignment, shots, **options)
        assert len(attempts) == 2 and stages == [0, 1, 2]
        print("PASS · " + BOARD_CHECK, flush=True)
        return attempts

    serve = partial(first.first_course_server, lab=lab)
    with (patch.object(first, "first_course_server", serve),
          patch.object(first, "publish", guided_publish),
          patch.object(first, "exercise", watched_exercise)):
        first.verify(web, output, start_flow=True)
    assert stages == [0, 1, 2]


def preflight():
    """Reject missing local prerequisites before allocating a disposable npm install."""
    required = ("node", "npm", "nginx", "openssl", "docker")
    missing = [name for name in required if not shutil.which(name)]
    if missing:
        raise SystemExit("시험 도구를 PATH에서 찾을 수 없습니다. " + ", ".join(missing))
    if os.environ.get("DOCKER_HOST"):
        raise SystemExit("로컬 Docker 컨텍스트를 사용하세요.")

    def check(command):
        try:
            return subprocess.check_output(command, text=True, timeout=15, stderr=subprocess.DEVNULL,
                                           stdin=subprocess.DEVNULL).strip()
        except (OSError, subprocess.SubprocessError):
            raise SystemExit("빌드 전 시험 도구와 채점 이미지 준비 상태를 확인하세요. "
                             + " ".join(command[:2])) from None

    node = re.fullmatch(r"v(\d+)\.(\d+)\.\d+", check(["node", "--version"]))
    if not node or not (node[1] == "26" or (node[1] == "24" and int(node[2]) >= 15)):
        raise SystemExit("웹 시험에는 Node.js 24.15 이상 24.x 또는 26.x가 필요합니다.")
    check(["nginx", "-v"])
    endpoint = check(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])
    if not endpoint.startswith("unix:///") or "\n" in endpoint:
        raise SystemExit("시험 전 로컬 Docker 소켓을 선택하세요.")
    sys.path.insert(0, str(HERE.parents[1] / "scripts"))
    from faculty_live import IMAGE
    if check(["docker", "image", "inspect", "--format", "{{.Os}}", IMAGE]) != "linux":
        raise SystemExit("로컬 Linux 채점 이미지가 필요합니다.")


def packaged(archive, pin, output):
    # Keep archive verification, clean npm build, screenshot allowlist and
    # post-run cleanup identical to the original release test. Stage both drivers.
    preflight()
    import check_first_release as release

    checks = (*release.CHECKS[:-1], BOARD_CHECK, release.CHECKS[-1])
    with (patch.object(release, "HARNESS", (*release.HARNESS, DRIVER)),
          patch.object(release, "DRIVER", DRIVER),
          patch.object(release, "CHECKS", checks),
          patch.object(release, "IMAGES", (*release.IMAGES, "board-375.png", "board-1366.png"))):
        result = release.run(archive, pin, output)
    retained = result.get("retained_empty_directories", 0)
    if result.get("busy_scratch") or not (result.get("scratch_removed") or retained):
        raise SystemExit("Check the retained trial directory before starting another edition.")
    print(f"PASS · {result['edition']} · {len(checks)} checks · retained_empty_dirs={retained}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--web", type=Path, help="Existing Next.js production build folder, parent of .next")
    mode.add_argument("--archive", type=Path, help="Absolute path to the reviewed standard or Google portal ZIP")
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--lab", type=Path, help="Local verified Autograde-Python-Lab.zip for a source run only")
    parser.add_argument("--start-flow", action="store_true", help="Accepted for the original release harness")
    parser.add_argument("--sha256")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -IB as an unprivileged QA user")
    os.umask(0o077)
    if args.archive:
        if not args.sha256 or not args.output or args.evidence or args.lab or args.start_flow:
            parser.error("--archive requires --sha256 and --output only")
        packaged(args.archive, args.sha256, args.output)
    else:
        if not args.evidence or args.output or args.sha256:
            parser.error("--web requires --evidence and optionally --lab")
        verify(args.web, args.evidence, args.lab)
