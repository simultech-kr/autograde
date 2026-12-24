"""Check the pinned Mac evaluation's entire offline start and upgrade journey."""
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
from runpy import run_path
import stat
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


WIDTHS = (1366, 320)
UPGRADES = {
    "R10.36": ("R10.35", "faculty-draft-r10.35-r10.36"),
    "R10.37": ("R10.36", "portal-drain-r10.36-r10.37"),
    "R10.38": ("R10.37", "faculty-studio-r10.37-r10.38"),
    "R10.42": ("R10.41", "cafe-review-r10.41-r10.42"),
    "R10.41": ("R10.40", "resume-practice-r10.40-r10.41"),
    "R10.40": ("R10.39", "receipt-recovery-r10.39-r10.40"),
    "R10.39": ("R10.38", "semester-check-r10.38-r10.39"),
}
KIT = "Autograde-Institution-Python.tar.gz"
SECTIONS = ("installed", "differences")


def _safe(name):
    # These reviewed archives need only simple, case-distinct relative file names.
    return all(re.fullmatch(r"[-a-zA-Z0-9_+@.]+", part) and part not in (".", "..")
               for part in name.split("/"))


class Links(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.ids, self.links = set(), []
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        assert tag != "base"
        for key, value in attrs:
            if key == "id":
                assert value and value not in self.ids
                self.ids.add(value)
            if key in ("href", "src", "action"):
                self.links.append(value)


def _unpack(archive, target):
    delivery = run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_portal_delivery.py"))
    # Resolve the exact registered, architecture-specific pairing before opening the ZIP.
    release = next((key for key in UPGRADES if archive.name == f"Autograde-Portal-{key}-macos-arm64.zip"), None)
    if release not in delivery["RELEASES"]:
        raise ValueError("Select a reviewed R10.36–R10.42 Apple Silicon installer")
    pins = delivery["RELEASES"][release]
    faculty = delivery["RELEASES"][delivery["_SERVER_SERIES"][release]]
    expected = delivery["CLASSROOM_TEACHER"] if release in ("R10.40", "R10.41", "R10.42") else faculty["instructor"]
    assert pins["instructor"] == expected and pins["student"] == faculty["student"]
    assert delivery["_paired_release"](Path(pins["instructor"][0]), archive, "arm64") == release
    name, size, pin = pins["institution"]
    assert archive.name == name and not archive.is_symlink() and archive.is_file()
    assert archive.stat().st_size == size
    raw = archive.read_bytes()
    delivery["_entry"]("institution", raw, release)
    digests = {}
    seen = set()
    with ZipFile(BytesIO(raw)) as bundle:
        for entry in bundle.infolist():
            root, _, rel = entry.filename.partition("/")
            assert root == archive.stem and _safe(rel) and stat.S_ISREG(entry.external_attr >> 16)
            assert rel.casefold() not in seen
            seen.add(rel.casefold())
            file = target / rel
            file.parent.mkdir(parents=True, exist_ok=True)
            payload = bundle.read(entry)
            digests[rel] = sha256(payload).hexdigest()
            with file.open("xb") as out:
                out.write(payload)
    lists = {k for k in digests if k.split("/")[-1] == "SHA256SUMS"}
    assert lists == {"SHA256SUMS", *(section + "/SHA256SUMS" for section in SECTIONS)}
    for index in lists:
        scope = index.removesuffix("SHA256SUMS")
        expected = {k[len(scope):]: v for k, v in digests.items() if k.startswith(scope) and k != index}
        lines = (target / index).read_text(encoding="utf-8").splitlines()
        assert sorted(lines) == sorted(f"{v}  {k}" for k, v in expected.items())
    pages = {k: Links((target / k).read_text(encoding="utf-8")) for k in digests if k.endswith(".html")}
    for source, page in pages.items():
        for link in page.links:
            path, _, fragment = link.partition("#")
            assert link and (not path or _safe(path)), link
            dest = (Path(source).parent / path).as_posix() if path else source
            assert dest in digests and (not fragment or fragment in pages[dest].ids), link
    review = json.loads((target / "review.json").read_bytes())
    assert review["release"] == release and review["host"] == "macOS-arm64"
    assert review["files"] == {k: v for k, v in digests.items() if k.startswith("notices/")}
    for key, name in (("kit", KIT), ("inspector", "Autograde-Inspect.pyz"), ("station", "Autograde-Station.pyz"),
                      ("grader", "Autograde-Python-Grader-linux-arm64.pyz"), ("runner", "check-python-institution.pyz")):
        assert review[key + "_sha256"] == digests[name]
    assert review["production_approved"] is False and review["evaluation_only"] is True
    if release in ("R10.39", "R10.40", "R10.41", "R10.42"):
        # Check the paths and nginx defaults from this ZIP, not the developer checkout.
        assert review["source_count"] == (359 if release == "R10.42" else 358)
        with tarfile.open(target / KIT, "r:gz") as tar:
            proxy = tar.extractfile(
                "Autograde-Institution-Python/source/config/nginx-autograde-portal.conf.example").read().decode()
            if release == "R10.42":
                source = "Autograde-Institution-Python/source/src/autograde/"
                bank = tar.extractfile(source + "workshops/python_cafe.json").read()
                assert sha256(bank).hexdigest() == "fc37fa27ad3f11b4b349cf77bfbf4a6c832154feb968599ad38d89cf4ddbfd3b"
                lesson = json.loads(bank)["python-cafe-02-validation"]["tests.json"]
                assert lesson["negative_score"] == 60 and sum(test["weight"] for test in lesson["tests"]) == 100
                assert sum(test["public"] for test in lesson["tests"]) == 2
                assert b"submission-case-changes" in tar.extractfile(source + "instructor_feedback.py").read()
        rule, = (block for block in proxy.split("location ") if "semester-results/" in block.split("{", 1)[0])
        header, body = rule.split("{", 1)
        for suffix in ("grades.csv", "submissions.zip", "check.html"):
            assert re.fullmatch(header.removeprefix("~ ").strip(),
                                "/courses/py101/instructor/semester-results/" + suffix)
        for directive in ("proxy_read_timeout 120s;", "proxy_pass http://127.0.0.1:18081;",
                          "proxy_intercept_errors off;", "access_log off;"):
            assert directive in body.split("}", 1)[0]
    for section, key in zip(SECTIONS, ("installed_report_sha256", "drift_report_sha256"), strict=True):
        assert review[key] == digests[section + "/SHA256SUMS"]
    return review, dict(archive_sha256=pin, files=len(digests), manifests=len(lists),
                        links=sum(len(p.links) for p in pages.values()), notices=len(review["files"]))


def _shot(page, shots, label, width):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, width)
    page.screenshot(path=shots / f"{label}-{width}.png")


def _inventory(page, target, section, review, shots, width):
    inv = json.loads((target / section / "inventory.json").read_bytes())
    passed = section == "installed"
    for key in ("release", "source_commit", "source_count", "kit_sha256"):
        assert inv[key] == review[key]
    # The drift fixture modifies installed files but leaves the lab intact.
    assert inv["passed"] is passed and inv["practice_lab"]["matched"] is True
    page.locator(f'a[href="{section}/index.html"]').click()
    expect(page).to_have_url((target / section / "index.html").as_uri())
    expect(page.locator("header")).to_contain_text(review["release"])
    expect(page.locator("#evidence")).to_contain_text(review["kit_sha256"])
    expect(page.locator("h1")).to_contain_text("차이가 없습니다" if passed else "설치 상태를 확인")
    if not passed:
        assert inv["changed_sources"]
        if review["release"] == "R10.36":
            assert "src/autograde/workshops/faculty/author_draft.js" in inv["changed_sources"]
        elif review["release"] == "R10.37":
            assert inv["changed_sources"] == sorted([
                "src/autograde/pilot_portal_cli.py", "scripts/deploy/deploy.py", "scripts/deploy/supervisor.py",
                "scripts/deploy/upgrade_compatibility.py", "scripts/deploy/upgrade_release.py",
                "scripts/deploy/upgrade_backup.py",
            ])
        elif review["release"] == "R10.38":
            assert inv["changed_sources"] == sorted([
                "src/autograde/instructor_web.py", "src/autograde/python_faculty_studio.py",
                *("src/autograde/workshops/faculty/" + name for name in
                  ("faculty_studio.css", "faculty_studio.html", "faculty_studio.js", "faculty_student_export.js",
                   "studio_runner.js", "studio_notices.json")),
            ])
        elif review["release"] == "R10.42":
            assert inv["changed_sources"] == sorted([
                *("src/autograde/" + name + ".py" for name in (
                    "python_workshop", "instructor_web", "submission_review", "instructor_feedback",
                    "platform_state", "instructor_assignment_style")),
                "scripts/deploy/upgrade_compatibility.py", "src/autograde/workshops/python_cafe.json",
                "web/src/features/student/practicePackage.ts",
            ])
            assert {c["name"] for c in inv["components"] if c["status"] == "mismatch"} == {
                "react", "school-autograde"}
        elif review["release"] == "R10.41":
            assert inv["changed_sources"] == sorted([
                "src/autograde/python_lab_browser.py", "src/autograde/workshops/faculty/studio_notices.json",
                *("web/src/features/student/" + name for name in (
                    "PracticeLaunch.tsx", "PythonSubmission.tsx", "practicePackage.ts")),
            ])
            assert {c["name"] for c in inv["components"] if c["status"] == "mismatch"} == {
                "react", "school-autograde"}
        elif review["release"] == "R10.40":
            assert inv["changed_sources"] == sorted([
                *("src/autograde/" + name + ".py" for name in (
                    "instructor_assignment_handoff", "instructor_student_preview", "python_lab_browser",
                    "python_lab_export")),
                *("web/src/features/student/" + name for name in (
                    "PendingReceipt.tsx", "StudentPortal.tsx", "StudentScores.tsx", "client.ts")),
            ])
            assert {c["name"] for c in inv["components"] if c["status"] == "mismatch"} == {
                "react", "school-autograde"}
        elif review["release"] == "R10.39":
            assert inv["changed_sources"] == sorted([
                *("src/autograde/" + name + ".py" for name in (
                    "platform_http", "instructor_download_web", "instructor_semester_web",
                    "instructor_submission_downloads", "semester_results", "semester_check")),
                *("src/autograde/workshops/semester/" + name for name in (
                    "check.html", "check.css", "check.js", "zip.js", "worker.js", "reconcile.js")),
            ])
            assert {c["name"] for c in inv["components"] if c["status"] == "mismatch"} == {
                "react", "school-autograde"}
        for name in inv["changed_sources"]:
            expect(page.locator("#source-changes")).to_contain_text(name)
    _shot(page, shots, section, width)
    rows = page.locator("tbody tr:visible")
    expect(rows).to_have_count(len(inv["components"]))
    page.locator("#search").fill("school-autograde")
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("school-autograde")
    package, = (c for c in inv["components"] if c["name"] == "school-autograde")
    expect(rows).to_contain_text(package["version"])
    page.locator("#clear").click()
    page.locator("#status").select_option("issue")
    expect(rows).to_have_count(0 if passed else 2)
    return len(inv["components"])


def _journey(page, target, review, shots, width):
    release = review["release"]
    previous, transition = UPGRADES[release]
    home = (target / "START.html").as_uri()
    page.goto(home)
    assert not page.evaluate("navigator.onLine")
    expect(page.locator("header")).to_contain_text(release)
    expect(page.locator("aside")).to_contain_text("Apple Silicon Mac")
    expect(page.locator("#upgrade-title")).to_contain_text(previous)
    _shot(page, shots, "start", width)
    cafe = page.locator("#cafe-review")
    if release == "R10.42":
        page.locator('.hero a[href="#cafe-review"]').press("Enter")
        expect(page).to_have_url(home + "#cafe-review")
        expect(cafe).to_be_in_viewport()
        for term in ("파일 업로드 없이", "화면 공유를 중지", "캠퍼스 카페 실습 3회", "02 초안 만들기",
                     "현재 저장 버전 검증 시작", "검증용 오답 60점", "공개 예제 2개", "연습 ZIP 배포",
                     "웹 공식 제출", "이전 최고 60점", "직전 제출과 코드 비교", "+40점", "새로 통과 2개"):
            expect(cafe).to_contain_text(term)
        assert cafe.evaluate("node=>node.scrollWidth <= node.clientWidth + 1")
        _shot(page, shots, "cafe", width)
        for target_id in ("receipt-recovery", "semester-check"):
            cafe.locator(f'a[href="#{target_id}"]').click()
            expect(page).to_have_url(home + "#" + target_id)
            expect(page.locator("#" + target_id)).to_be_in_viewport()
        page.goto(home)
    else:
        expect(cafe).to_have_count(0)
    upgrade = page.locator("#upgrade")
    upgrade.locator("summary").press("Enter")
    expect(upgrade.locator("ol")).to_be_visible()
    for term in (release, transition, "upgrade-plan", "rollback-plan", "작업본 저장", "백업"):
        expect(upgrade).to_contain_text(term)
    if release in ("R10.37", "R10.38", "R10.39", "R10.40", "R10.41", "R10.42"):
        for term in ("portal_shutdown", "clean", "logs/portal.log"):
            expect(upgrade).to_contain_text(term)
    if release == "R10.39":
        for term in ("R10.38에서는", "500건", "정산 대조 도구를 제공하지 않습니다", "먼저 R10.38로 갱신"):
            expect(upgrade).to_contain_text(term)
    if release == "R10.40":
        for term in ("먼저 R10.39로 갱신", "R10.39로 복귀", "상태 새로고침"):
            expect(upgrade).to_contain_text(term)
    if release == "R10.41":
        for term in ("먼저 R10.40으로 갱신", "R10.40으로 복귀", "파일을 직접 제출"):
            expect(upgrade).to_contain_text(term)
    if release == "R10.42":
        for term in ("개인용 Mac 시연 앱", "파일럿 서버", "먼저 R10.41로 갱신", "R10.41로 복귀",
                     "기존 초안", "main.py"):
            expect(upgrade).to_contain_text(term)
    upgrade.evaluate("node=>node.scrollIntoView()")
    _shot(page, shots, "upgrade", width)
    upgrade.locator('a[href="INSTALL.md"]').click()
    expect(page).to_have_url((target / "INSTALL.md").as_uri())
    for term in ("9. 같은 서버에서 프로그램 갱신하기", transition, "upgrade-plan", "rollback-plan"):
        expect(page.locator("body")).to_contain_text(term)
    if release in ("R10.37", "R10.38", "R10.39", "R10.40", "R10.41", "R10.42"):
        for term in ("portal_shutdown", "clean"):
            expect(page.locator("body")).to_contain_text(term)
    if release in ("R10.38", "R10.39", "R10.40", "R10.41", "R10.42"):
        for term in ("모의 채점 편집기 받기", "MAKE-LESSON.html"):
            expect(page.locator("body")).to_contain_text(term)
    page.goto(home)
    page.locator('#upgrade a[href="#setup"]').click()
    expect(page).to_have_url(home + "#setup")
    for term in ("shasum -a 256 -c SHA256SUMS", "linux-arm64.pyz --verify-only", "macos.sh install"):
        expect(page.locator("#setup")).to_contain_text(term)
    _shot(page, shots, "setup", width)
    studio = page.locator("#faculty-studio")
    if release in ("R10.38", "R10.39", "R10.40", "R10.41", "R10.42"):
        expect(studio).to_be_visible()
        for term in ("모의 채점 편집기 받기", "Python 과제 편집기 받기", "MAKE-LESSON.html",
                     "모의 채점 열기 → 세 코드 실행", "정답과 비공개 테스트", "학생용 연습 ZIP"):
            expect(studio).to_contain_text(term)
        studio.evaluate("node=>node.scrollIntoView()")
        assert studio.evaluate("node=>node.scrollWidth <= node.clientWidth + 1")
        _shot(page, shots, "studio", width)
    else:
        expect(studio).to_have_count(0)
    semester = page.locator("#semester-check")
    recovery = page.locator("#receipt-recovery")
    if release in ("R10.40", "R10.41", "R10.42"):
        expect(recovery).to_be_visible()
        for term in ("실습 설정 열기", "브라우저 실습 · 2/2", "32 KiB", "같은 접수번호",
                     "접수번호만 조회", "점수와 이전 최고점 보기"):
            expect(recovery).to_contain_text(term)
        recovery.evaluate("node=>node.scrollIntoView()")
        assert recovery.evaluate("node=>node.scrollWidth <= node.clientWidth + 1")
        _shot(page, shots, "receipt", width)
    else:
        expect(recovery).to_have_count(0)
    resume = page.locator("#resume-practice")
    if release in ("R10.41", "R10.42"):
        expect(resume).to_be_visible()
        for term in ("웹에서 공식 제출", "웹에서 다시 제출", "main.py", "선택한 파일로 실습", "취소",
                     "작성한 코드를 파일 내용으로 바꾸기", "제출 전 확인하기", "다시 확인", "이 코드로 공식 제출",
                     "학생용 과제 ZIP", "고지 문서", "R10.40의 9개", "R10.41의 14개"):
            expect(resume).to_contain_text(term)
        resume.evaluate("node=>node.scrollIntoView()")
        assert resume.evaluate("node=>node.scrollWidth <= node.clientWidth + 1")
        _shot(page, shots, "resume", width)
    else:
        expect(resume).to_have_count(0)
    if release in ("R10.39", "R10.40", "R10.41", "R10.42"):
        expect(semester).to_be_visible()
        for term in ("성적표와 제출 코드 대조", "학기 과제 정산", "점수 CSV · 제출물 ZIP · 대조 도구",
                     "Chrome", "과제당 500건", "학기 전체 2,000건", "과제나 페이지를 나눠",
                     "기존 Nginx 설정은 자동으로 변경되지 않습니다", "check.html"):
            expect(semester).to_contain_text(term)
        semester.evaluate("node=>node.scrollIntoView()")
        assert semester.evaluate("node=>node.scrollWidth <= node.clientWidth + 1")
        _shot(page, shots, "semester", width)
        semester.locator('a[href="INSTALL.md"]').click()
        expect(page).to_have_url((target / "INSTALL.md").as_uri())
        supplement, separator, guide = page.locator("body").inner_text().partition("\n---\n")
        assert separator and f"{release} 설치 안내 보충" in supplement
        rollback = f"{previous}으로 복귀" if release == "R10.41" else f"{previous}로 복귀"
        for term in (transition, "portal_shutdown", "clean", "백업", "nginx-autograde-portal.conf.example",
                     "semester-results", "grades.csv", "submissions.zip", "check.html", "조회 조건과 인증",
                     "120초", "학기 과제 정산", "실제 학생 자료", rollback, "500건"):
            assert term in supplement, term
        chapter = guide.partition("## 9. 같은 서버에서 프로그램 갱신하기")[2].partition("\n## ")[0]
        for term in ("upgrade-plan", "compatibility.reviewed_transition", "rollback-plan"):
            assert term in chapter
        if release == "R10.42":
            for term in ("캠퍼스 카페 실습 3회", "02 초안 만들기", "직전 제출과 코드 비교", "개인용 Mac 시연 앱"):
                assert term in guide, term
            assert transition in chapter
        page.goto(home + "#setup")
    else:
        expect(semester).to_have_count(0)
    page.locator('#setup a[href="GRADER.md"]').click()
    expect(page).to_have_url((target / "GRADER.md").as_uri())
    expect(page.locator("body")).to_contain_text("Apple Silicon Mac")
    page.goto(home)
    page.locator("#hashes summary").click()
    expect(page.locator("#hashes")).to_contain_text(review["kit_sha256"])
    page.locator("#show-upstream").click()
    visible = page.locator("[data-component]:visible")
    expect(page.locator("#filter")).to_have_value("upstream")
    expect(visible).to_have_count(5)
    page.locator("#reset").click()
    expect(visible).to_have_count(len(review["components"]))
    page.locator("#query").fill("defusedxml")
    expect(visible).to_have_count(1)
    component, = (c for c in review["components"] if c["name"] == "defusedxml")
    expect(visible).to_contain_text(component["version"])
    visible.locator("summary").click()
    expect(visible.locator("a").first).to_be_visible()
    _shot(page, shots, "search", width)
    page.locator("#query").fill("absent-component-demo")
    expect(page.locator("#empty")).to_be_visible()
    page.locator("#reset").click()
    expect(visible).to_have_count(len(review["components"]))
    counts = []
    for section in SECTIONS:
        page.goto(home)
        counts.append(_inventory(page, target, section, review, shots, width))
    assert counts[0] == counts[1]
    return counts[0]


def run(archive, shots):
    if not __debug__:
        raise ValueError("Enable assertions")
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        review, result = _unpack(archive, root)
        shots.mkdir(mode=0o700, parents=True, exist_ok=False)
        errors = []
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
            for width in WIDTHS:
                with browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                         viewport={"width": width, "height": 900},
                                         color_scheme="dark" if width == 320 else "light") as context:
                    context.set_default_timeout(6000)
                    context.on("request", lambda req: errors.append("non-local link")
                               if not req.url.startswith(root.as_uri() + "/") else None)
                    context.on("weberror", lambda _: errors.append("script error"))
                    page = context.new_page()
                    page.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
                    count = _journey(page, root, review, shots, width)
                    assert not errors, errors
            release = review["release"]
            return dict(**result, passed=True, release=release, upgrade=UPGRADES[release][1], offline=True,
                        chrome=browser.version, widths=WIDTHS, components=len(review["components"]),
                        installed=count, production_approved=False)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Provide archive and new screenshot directory")
    print(json.dumps(run(Path(sys.argv[1]), Path(sys.argv[2]))))
