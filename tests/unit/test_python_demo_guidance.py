"""Keep the two professor demos aligned with their public tests and submission flow."""

import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs/operations"
WORKSHOPS = ROOT / "src/autograde/workshops"
PREVIEW = DOCS / "python-professor-preview.md"
FIRST = DOCS / "python-first-class.md"
INSTALL = ROOT / "scripts/deploy/INSTITUTION-PYTHON.md"


def section(path, title):
    lines = path.read_text(encoding="utf-8").splitlines()
    first = lines.index(title) + 1
    level = len(title.split(" ", 1)[0])
    end = next((i for i in range(first, len(lines))
                if re.match(r"^#{1," + str(level) + r"} ", lines[i])), len(lines))
    return "\n".join(lines[first:end]).replace("**", "")


def assert_steps(text, *steps):
    pos = 0
    for step in steps:
        match = text.find(step, pos)
        assert match >= 0, f"Missing or out-of-order step: {step}"
        pos = match + len(step)


def test_prepare_roster_and_start_course_before_results_or_student_invitations():
    setup = section(INSTALL, "## 5. 관리자 인증과 분반 연결")
    lesson = section(INSTALL, "## 6. 시험 과제 한 개로 수업 흐름 점검")
    assert_steps(setup, "준비 중", "검토한 명단 반영", "이 분반의 수강 신청을 시작합니다",
                 "수업 운영 시작", "준비 중으로 되돌릴 수 없습니다", "이 분반 연결", '--enable "$course"')
    assert_steps(lesson, "학생 초대 링크와 수강 안내", "이 수업 수강 신청", "이용 가능 1명")
    assert "수업 운영 시작하기" not in lesson


def test_cafe_guides_require_two_permissions_and_a_scored_first_submission_before_the_fix():
    case = json.loads((WORKSHOPS / "python_cafe.json").read_bytes())["python-cafe-02-validation"]
    grading = case["tests.json"]
    assert grading["negative_score"] == 60 and "1 <= value < 9" in case["negative.py"]
    practice = [t for t in grading["tests"] if t.get("practice") and t["public"]]
    assert len(practice) == 2 and all(9 not in [int(s) for s in t["input"].split()
                                                if s.lstrip("+-").isdigit()] for t in practice)
    quick = section(PREVIEW, "## 담당 교수자가 직접 해 볼 5분")
    detailed = section(FIRST, "## 파일 없이 바로 출제하기") + section(FIRST, "## 60점에서 100점까지")
    school = section(INSTALL, "### 캠퍼스 카페로 수업 시연하기")
    for flow in (quick, detailed, school):
        assert_steps(flow, "채점 완료 즉시 점수와 피드백 공개", "공개", "연습 ZIP", "웹 공식 제출",
                     "브라우저 실습 준비 완료 · 2/2", "예제 실행", "공개 예제 2/2",
                     "제출 전 확인하기", "이 코드로 공식 제출", "60점", "평가 항목·수정 힌트 보기",
                     "1 <= value <= 9", "100점", "이전 최고 60점")
        assert "31분" not in flow and "2/3" not in flow


def test_bicycle_worked_example_matches_the_three_public_cases():
    source = WORKSHOPS / "python_bicycle/instructor"
    cases = json.loads((source / "tests.json").read_bytes())["tests"]
    expected = [(int(t["input"]), int(t["output"])) for t in cases if t.get("practice") and t["public"]]
    assert expected == [(30, 0), (50, 1000), (31, 500)]
    assert "blocks = extra_minutes // 10" in (source / "partial.py").read_text()
    school = section(INSTALL, "### 자전거 대여료로 수업 시연하기")
    for opening in (PREVIEW, FIRST):
        text = opening.read_text(encoding="utf-8")
        assert_steps(text, "자전거", "2/3", "30분·50분", "31분", "500원 대신 0원")
    assert_steps(school, "partial.py", "2/3 통과", "30분은 0원", "50분은 1,000원",
                 "31분은 500원 대신 0원", "이 코드로 공식 제출", "60점",
                 "solution.py", "3/3", "100점", "이전 최고 60점")
    assert "9잔" not in school


def test_retention_distinguishes_portal_drafts_from_instructor_and_grade_exports():
    school = section(INSTALL, "### 실습을 마칠 때")
    web, ide = school.split("공용 실습실 IDE")
    assert "현재 탭" in web and "main.py 저장" in web and "서버 저장" not in web
    assert "서버 저장" in ide
    for doc in (school, section(FIRST, "## 시연을 마치기 전")):
        assert "교수자용" in doc and "포함되지 않습니다" in doc
        assert_steps(doc, "기준 적용 · 조회", "전체 학생 점수 CSV", "전체 학생 제출물 ZIP", "전체 학생 대조 도구")
    assert "교수자용 학기 ZIP" in section(PREVIEW, "## 담당 교수자가 직접 해 볼 5분")


def test_current_demo_files_and_internal_links_are_findable():
    for path in (PREVIEW, FIRST):
        body = path.read_text(encoding="utf-8")
        for token in ("Autograde-Python-Showcase-10.49.0.zip", "Autograde-Semester-10.49.0-Instructor-Only.zip"):
            assert token in body
        for line in body.splitlines():
            if "10.48" in line:
                assert "구버전" in line
        assert_local_links(path, body)


def assert_local_links(path, body):
    for link in re.findall(r"\]\(([^)]+)\)", body):
        if link.startswith(("https://", "http://", "mailto:")):
            continue
        file, _, anchor = link.partition("#")
        dest = path.parent / file if file else path
        assert dest.is_file(), link
        if anchor:
            headings = re.findall(r"^#+ (.+)$", dest.read_text(encoding="utf-8"), re.MULTILINE)
            assert anchor in {re.sub(r"[^\w -]", "", name.lower()).replace(" ", "-")
                              for name in headings}, link


def test_current_mac_guide_distinguishes_unsaved_input_and_the_portable_edition():
    focus = section(FIRST, "## 공통 힌트를 받은 학생만 확인하기")
    assert_steps(focus, "feedback-24.html", "R10.49.24", "답안 확인", "이번 대상 2명 확인",
                 "해당 항목 통과", "재제출 대기", "다시 살펴보기", "피드백 당시",
                 "내가 보낸 공통 피드백", "2명 변화 보기", "코드 비교", "종료하고 삭제")
    start = section(FIRST, "## R10.49.24 · 5분 시연 순서")
    assert_steps(start, "Autograde-Python-Portable-R10.49.24.zip", "피드백 이후 변화 · 사진 7장",
                 "feedback.html", "합성 계정으로 촬영한 사진",
                 "Python 수업 시작.command", "로그아웃된 시연 계정 다시 열기", "자동으로 옮겨지지",
                 "임시 수업이 종료되면 다시 열 수 없습니다", "학생용 연습 ZIP 받기",
                 "배포 전 파일 확인", "학생용 파일 일치", "이전 확인은 무효")
    for filename in ("python-demo.md", "python-live-class.md"):
        body = (DOCS / filename).read_text(encoding="utf-8")
        assert_steps(body, "python-first-class.md", "python-presenter-4921.md")
    assert "로그아웃된 시연 계정 다시 열기" in (DOCS / "python-live-class.md").read_text(encoding="utf-8")


def test_demo_landing_distinguishes_actual_grading_from_offline_practice_and_seat_checks():
    readme = ROOT / "README.md"
    landing, sep, older = section(readme, "## Python 수업 시연").partition("<details>")
    assert sep and "10.49.15" not in landing and "10.49.7" not in landing
    assert "R10.49.16" not in landing
    assert_local_links(readme, landing)
    assert_steps(landing, "Python 수업 시작.command", "docs/operations/python-live-class.md",
                 "Autograde-Python-Demo.zip", "START.html", "docs/operations/python-demo.md",
                 "공개 예제", "별도 모의 수업", "기존 R10.49.20", "docs/operations/python-r1049-20.md",
                 "학생 배포", "Autograde-Bicycle.zip", "Autograde-Cafe.zip",
                 "정답과 비공개", "실제 제출", "서버 채점", "좌석 점검", "학기 과제 정산")
    # Follow the version-specific link for the older room and its own control names.
    previous = (DOCS / "python-r1049-20.md").read_text(encoding="utf-8")
    assert_steps(previous, "Autograde-Python-R10.49.20.zip", "START.html", "학생 배포",
                 "수업 예제 열기", "Autograde-Bicycle.zip", "오프라인")
    for name in ("python-live-class", "python-demo"):
        assert "python-presenter-4921.md" in (DOCS / (name + ".md")).read_text(encoding="utf-8")
    presenter = DOCS / "python-presenter-4921.md"
    body = presenter.read_text(encoding="utf-8")
    assert_local_links(presenter, body)
    assert_steps(body, "Autograde-Python-Portable-R10.49.21-r2.zip", "START.html",
                 "이 PC에서 Python 실행 점검", "Python 직접 실행",
                 "예제 실행", "힌트와 수정 예시 보기", "수정 예시로 다시 실행", "40분·41분 비교 실행",
                 "과제 만들기", "세 코드 실행", "교수자용 ZIP 받기", "학생용 연습 ZIP 받기",
                 "웹에서 공식 제출", "main.py", "오픈소스 고지 14건",
                 "Autograde-Python-Presenter-Mac", "실행 환경 점검.command", "Python 수업 시작.command",
                 "시연 종료", "종료하고 삭제")
    for name in ("python-r1049-20", "python-field-1049-20", "python-ubuntu-lab-handoff-20",
                 "python-student-windows-4920"):
        assert f"docs/operations/{name}.md" in landing
        doc = DOCS / (name + ".md")
        assert_local_links(doc, doc.read_text(encoding="utf-8"))


def test_archived_workshop_keeps_its_own_handoff_instructions():
    readme = ROOT / "README.md"
    _, landing, older = section(readme, "## Python 수업 시연").split("<details>", 2)
    assert_local_links(readme, landing)
    assert_steps(landing, "Autograde-Python-Feedback-Workshop-R10.49.16.html", "브라우저에서 실행",
                 "모의 기록", "Autograde-Student-Bicycle.zip", "정답과 비공개", "VERIFY.html",
                 "실제 제출", "서버 채점", "좌석 점검", "학기 과제 정산")
    for guide in ("python-feedback-workshop", "python-feedback-receipt", "python-feedback-delivery",
                  "python-feedback-rehearsal", "python-r1049-16", "python-institution-evidence-16"):
        assert f"docs/operations/{guide}.md" in landing
    for file in ("python-feedback-workshop.md", "python-feedback-receipt.md"):
        guide = DOCS / file
        assert_local_links(guide, guide.read_text(encoding="utf-8"))
    assert "Autograde-Python-Feedback-Workshop-R10.49.16.html" in (
        DOCS / "python-feedback-workshop.md").read_text(encoding="utf-8")
    assert "Autograde-Student-Bicycle.zip" in (DOCS / "python-feedback-receipt.md").read_text(encoding="utf-8")
    assert "R10.49.15" in older


def test_older_kits_keep_their_original_demo_and_seat_instructions():
    readme = ROOT / "README.md"
    _, _, older = section(readme, "## Python 수업 시연").split("<details>", 2)
    landing, sep, archive = older.partition("<details>")
    assert sep and "python-mac-1049-2.md" in archive
    assert "10.49.2" not in landing and "python-ubuntu-amd64.md" not in landing
    assert_local_links(readme, landing)
    assert_steps(landing, "Autograde-Python-Resume.html", "모의 학생의 채점 기록", "실제 제출",
                 "별도 신규 설치 시험본", "제출 전", "학기 과제 정산")
    # Reconcile the filenames with the instructions the recipient will see.
    expected = {
        "python-web-resume.md": "Autograde-Python-Resume.html",
        "python-mac-1049-8.md": "Autograde-Python-Professor-10.49.8-arm64.zip",
        "python-mac-1049-7.md": "Autograde-Python-Professor-10.49.7-arm64.zip",
        "python-field-1049-7.md": "Autograde-Field-R10.49.7.zip",
    }
    for guide, filename in expected.items():
        assert guide in landing and filename in landing
        page = (DOCS / guide).read_text(encoding="utf-8")
        assert filename in page
    for guide in ("python-r1049-7", "python-ubuntu-1049-7", "python-upgrade-1049-7"):
        assert f"docs/operations/{guide}.md" in landing
