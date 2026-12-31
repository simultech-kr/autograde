"""Open the actual semester routes with two synthetic students and a revised grader.

PYTHONPATH=src python3.12 -B tests/isolated/check_semester_basis.py NEW_EVIDENCE_DIR
"""
from argparse import ArgumentParser
from contextlib import ExitStack, closing
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from autograde import instructor_semester_web, semester_results
from autograde.workspace import WorkspaceBuilder

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
try:
    from test_course_portal import portal
    from test_instructor_download_http import attach_admin, read_zip
    from test_instructor_semester_web import ROOT, _csv, _extra
    from test_instructor_submission_review import AUTH, submit
    from test_semester_assignment_detail import _publish_new_learner
    from test_student_results_download import _published
finally:
    sys.path.pop(0)


def seed(room, root):
    ui, admin = attach_admin(room, root)
    previous, _, _ = submit(room, root, {"main.py": b"print(6)"})
    _published(admin.state, previous, 6)
    _extra(admin.state)
    fields = asdict(admin.state.get_bundle_assignment("asn_come3105"))
    del fields["created_at"], fields["updated_at"]
    admin.archive_release("come3105", "asn_come3105")
    data = root / "revision"
    data.mkdir()
    tests = [{"title": "합계", "weight": 10, "input": "", "output": "2\n", "public": True}]
    (data / "tests.json").write_text(json.dumps(dict(mode="direct", language="python", tests=tests)))
    digest = WorkspaceBuilder(root / "work").digest_instructor_tree(data).sha256
    fields.update(assignment_id="revised", release_id="v2", title="Python 기초 · 합계",
                  data_path=str(data), dataset_digest=digest)
    _publish_new_learner(room, root, ui, admin.state, fields)
    return digest


def download(page, selector):
    link = page.locator(selector).first
    expect(link).to_be_visible()
    with page.expect_download() as result:
        link.click()
    return result.value.path().read_bytes()


def verify(browser, origin, evidence, digest, policy, theme, width, other):
    attempts, errors = [], []

    def local_get(route):
        request = route.request
        if request.url.startswith(origin + "/") and request.method == "GET":
            route.continue_(headers={**request.headers, "Authorization": AUTH})
        else:
            attempts.append(request.method)
            route.abort()

    label = f"{policy}-{theme}-{width}"
    with browser.new_context(viewport=dict(width=width, height=820), color_scheme=theme,
                             locale="ko-KR", service_workers="block", accept_downloads=True) as context:
        context.route("**/*", local_get)
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.set_default_timeout(8000)
        url = origin + ROOT + "?policy=" + policy
        home = page.goto(url + "&q=0007")
        assert home.ok and "no-store" in home.headers["cache-control"]
        assert "20260001" not in page.locator("main").inner_text()
        expect(page.locator(".semester-export")).to_contain_text("채점 기준 차이 1건")
        page.screenshot(path=evidence / f"{label}-before.png", full_page=True, animations="disabled")
        archive = read_zip(download(page, 'a[href*="submissions.zip"][href*="scope=all"]'))
        assert {b"print(6)", b"print(2)"}.issubset(archive.values())
        if other:
            assert page.goto(url + "&view=assignment&assignment_id=extra02").ok
            expect(page.locator("main")).to_contain_text("다른 과제의 채점 기준 차이 1건")
        page.get_by_role("link", name="과제별 채점 기준 차이 확인", exact=True).click()
        page.wait_for_load_state()
        query = parse_qs(urlsplit(page.url).query)
        assert query["policy"] == [policy] and query["status"] == ["basis"] and "q" not in query
        assert urlsplit(page.url).fragment == "semester-matches"
        results = page.locator("#semester-matches")
        expect(results.locator("tbody tr")).to_have_count(1)
        expect(results).to_contain_text("채점 기준 차이 · 테스트 데이터")
        student = results.get_by_role("link", name="20260001")
        expect(student).to_be_in_viewport(ratio=1)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=evidence / f"{label}-after.png", animations="disabled")
        grades = download(page, '[data-testid="semester-scores"]')
        assert archive["grades.csv"] == grades
        a, b = _csv(grades)
        assert list(a) == ["학번", "이름", "Python 기초 · 합계", "보충 과제 2", "총점"]
        assert [(row["학번"], float(row["Python 기초 · 합계"]), row["총점"]) for row in (a, b)] == [
            ("0007", 10, ""), ("20260001", 6, "")]
        assert digest not in page.content() and all(digest.encode() not in f for f in archive.values())
        student.click()
        expect(page.locator("main")).to_contain_text("채점 기준 차이 · 테스트 데이터")
        assert digest not in page.content() and not attempts and not errors
    return dict(policy=policy, theme=theme, width=width, other_assignment=other, filtered_students=1,
                exported_students=2, visible_on_arrival=True, csv_zip_match=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    output = parser.parse_args().evidence.absolute()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    with ExitStack() as stack:
        # The macOS temp path starts with /var, an alias for /private/var.
        # Use the physical root for both test stores. Production rejects aliases.
        root = Path(stack.enter_context(TemporaryDirectory())).resolve(strict=True)
        room = next(stack.enter_context(closing(portal.__wrapped__(root, None))))
        origin = f"http://127.0.0.1:{room[0].server_address[1]}"
        digest = seed(room, root)
        with sync_playwright() as playwright:
            with playwright.chromium.launch(channel="chrome", headless=True) as browser:
                cases = [verify(browser, origin, output, digest, policy, theme, width, other)
                         for policy, theme in (("latest", "light"), ("best", "dark"))
                         for width, other in ((1366, False), (360, True))]
                files = {m.__name__: sha256(Path(m.__file__).read_bytes()).hexdigest()
                         for m in (instructor_semester_web, semester_results)}
                record = dict(browser=browser.version, synthetic=True, server_sha256=files, cases=cases)
    (output / "verified.json").write_text(json.dumps(record, indent=2) + "\n")
    print(f"Verified {len(cases)} semester review paths and whole-class exports.")


if __name__ == "__main__":
    main()
