"""Exercise private rubric review against the same student's three real Linux grades."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tarfile
import time

import pytest

from classroom_https import ROOT
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401


def _capture(page, directory, pictures, stage):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    if directory:
        filename = f"{stage}.png"
        data = page.screenshot(full_page=True, animations="disabled")
        with (directory / filename).open("xb") as stream:
            stream.write(data)
        pictures[filename] = sha256(data).hexdigest()


def _author(page, origin, base, assignment, python):
    from playwright.sync_api import expect

    main = page.locator("main")
    assert page.goto(origin + base + "/assignments/" + assignment).ok
    main.get_by_role("link", name="루브릭 작성 (학생 점수 미연결)", exact=True).click()
    criterion = (dict(name="자전거 이용료 계산", c0_title="무료 구간과 추가 요금",
                      c0_description="무료 시간, 구간 올림과 최대 요금을 테스트 5개로 확인합니다.",
                      c0_partial="일부 입력에서만 올바른 요금을 계산합니다.") if python else
                 dict(name="첫 프로그램 실행", c0_title="컴파일과 출력",
                      c0_description="컴파일, 정상 실행, 출력 비교를 순서대로 확인합니다.",
                      c0_partial="일부 검사만 통과했습니다."))
    for field, value in dict(criterion, maximum="100", c0_points="100").items():
        page.locator("#" + field).fill(value)
    page.locator("#c0_cases").select_option(label=f"자동 평가 · 전체 검사 {5 if python else 3}개")
    main.get_by_role("button", name="배점·수준 미리보기", exact=True).click()
    expect(main).to_contain_text("테스트 5" if python else "출력 비교")
    for action in ("이 버전 등록", "평가 사용 승인"):
        page.locator("input[name=confirm]").check()
        main.get_by_role("button", name=action, exact=True).click()
    main.get_by_role("link", name="제출물 선택·루브릭 평가", exact=True).click()


def _review(page, student, ids, directory, pictures, python, scores):
    from playwright.sync_api import expect

    main = page.locator("main")
    for version, points, stage in [(2, 50, "partial"), (1, None, "not-run"), (3, 100, "corrected")]:
        width = 375 if version == 1 else 1366
        page.set_viewport_size({"width": width, "height": 920})
        kind = "최신 제출" if version == 3 else "이전 제출"
        label = f"이 제출 평가 · {student} · 버전 {version} · {kind}"
        main.get_by_role("link", name=label, exact=True).click()
        expect(main).to_contain_text(f"제출 버전 {version} · {kind}")
        if points is None:
            expect(main).to_contain_text("총점 미확정")
            expect(main).to_contain_text("미실행 5개" if python else "미실행 2개")
            expect(main).to_contain_text("문법 검사")
        else:
            expect(main).to_contain_text(f"루브릭 예상 점수 {points} / 100점")
            expect(main).to_contain_text(("테스트 3" if python else "출력 비교") + " · " + ("통과" if points == 100 else "실패"))
        page.locator("input[name=confirm]").check()
        main.get_by_role("button", name="평가 기록 저장", exact=True).click()
        expected = "총점 미확정" if points is None else f"{points}.00 / 100점"
        expect(main).to_contain_text(expected)
        expect(main).to_contain_text("교수자 전용 · 학생 미공개")
        expect(main).to_contain_text(f"제출 버전 {version} · {kind}")
        public = main.locator("dl.ui-metrics div").filter(has_text="이 제출의 자동채점 점수 · 학생 공개")
        expect(public.locator("dd")).to_have_text(f"{scores[version - 1]} / {scores[-1]}점")
        first = main.locator(".rubric-scores > div").first.bounding_box()
        second = public.bounding_box()
        if width == 375:
            assert first["x"] == second["x"] and first["y"] + first["height"] < second["y"]
        else:
            assert first["y"] == second["y"] and first["x"] + first["width"] < second["x"]
        if points is None:
            target = main.get_by_role("link", name="이 제출의 자동채점 결과 확인 (새 탭)", exact=True)
            expect(target).to_have_attribute("href", re.compile(r"/submissions/" + ids[0] + "#review-heading$"))
            with page.expect_popup() as opened:
                target.click()
            source = opened.value
            source.wait_for_load_state()
            assert source.url == page.url.split("/rubrics/")[0] + "/submissions/" + ids[0] + "#review-heading"
            expect(source.locator("#review-heading")).to_be_visible()
            source.close()
        _capture(page, directory, pictures, stage)
        main.get_by_role("link", name="이 제출의 평가 이력", exact=True).click()
        expect(main).to_contain_text(expected)
        main.get_by_role("link", name="제출 목록으로 돌아가기", exact=True).click()


def _ledger(web, ids, grades, python):
    catalog = web.facade.instructor.rubrics
    with catalog.store._connect(read_only=True) as db:
        rows = db.execute("SELECT submission_id,evidence_json,result_json FROM rubric_web_assessments").fetchall()
    assert len(rows) == len(set(ids)) == 3
    evidence = {sid: (json.loads(e), json.loads(r)) for sid, e, r in rows}
    assert len({e["grading_run_id"] for e, _ in evidence.values()}) == 3
    cases = [f"case_{i}" for i in range(1, 6)] if python else ["compile", "execution", "output"]
    outcomes = (["infrastructure_error"] * 5, ["passed", "passed", "failed", "failed", "passed"], ["passed"] * 5) if python else (
        ["failed", "infrastructure_error", "infrastructure_error"], ["passed", "passed", "failed"], ["passed"] * 3)
    for sid, grade, points, statuses in zip(ids, grades, (None, "50", "100"), outcomes, strict=True):
        e, record = evidence[sid]
        assert e["submission_id"] == record["submission_id"] == sid
        assert e["source_digest"] == record["source_digest"] == grade["source_sha256"].removeprefix("sha256:")
        assert e["tests"] == [{"case_id": case, "status": verdict}
                             for case, verdict in zip(cases, statuses, strict=True)]
        assert record["test_evidence_status"] == "verified" and record["total"] == points
        assert not record["publication_allowed"] and not record["gradebook_updated"]


def _compiled(demo, teacher, base, session, student, language, tmp_path):
    web, api, course, _, pins, admin, bundles = session
    draft = admin.create_draft(course, title=language.upper() + " Hello World", language=language)
    path = base + "/drafts/" + draft["draft_id"]
    form = dict(csrf=demo["field"](teacher.request(path), "csrf"), revision=str(draft["revision"]))
    teacher.request(path + "/checks", form=dict(form, trusted_code="yes"), expected=(303,))
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        check = admin.get_draft(course, draft["draft_id"])["latest_check"]
        if check["status"] not in ("queued", "running"):
            break
        time.sleep(.2)
    assert check["status"] == "succeeded"
    assert [case["score"] for case in check["details"]["cases"]] == [10, 5]
    teacher.request(path + "/publish", form=dict(form, confirm="yes"), expected=(303,))
    assignment = admin.get_draft(course, draft["draft_id"])["published_assignment_id"]
    code = demo["claim"](web, course, student, pins[student], assignment)
    client = demo["Browser"](api)
    demo["_authorize_claim"](client, code, assignment)
    filename = "main." + language
    with tarfile.open(fileobj=BytesIO(client.request(f"/v1/assignments/{assignment}/starter")), mode="r:gz") as starter:
        wrong = starter.extractfile(filename).read()
        assert wrong == b"int main(void){return 0;}\n"
    correct = (b'#include <stdio.h>\nint main(void){puts("Hello, World!");return 0;}\n' if language == "c"
               else b'#include <iostream>\nint main(){std::cout << "Hello, World!" << std::endl;}\n')
    submissions = []
    for version, source in enumerate([b"int main(\n", wrong, correct], 1):
        directory = tmp_path / f"version-{version}"
        directory.mkdir()
        (directory / filename).write_bytes(source)
        bundle = bundles.create_from_directory(directory, kind="submission")
        submissions.append(demo["submit_bundle"](client, assignment, bundle))
    return assignment, client, submissions


@pytest.mark.parametrize(("classroom_tls", "language"), [
    pytest.param("python", "python", id="python"),
    pytest.param("c", "c", id="c"),
    pytest.param("cpp", "cpp", id="cpp"),
], indirect=["classroom_tls"])
def test_private_rubric_oci(classroom_tls, language, request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Requires local Chrome or Chromium")
    from playwright.sync_api import sync_playwright

    demo, proxy, session, teacher, base = classroom_tls
    web, api, course, _, pins, admin, bundles = session
    assert proxy.configured_rubrics and {"rubric_catalog", "rubric_assessment"} <= web.readiness_check.module_checks.keys()
    python = language == "python"
    assert proxy.languages == (("python",) if python else ("c", "cpp"))
    scores = [0, 60, 100] if python else [0, 5, 10]
    student = next(iter(pins))
    if python:
        assignment = demo["publish"](teacher, base, course, admin)
        client = demo["connect"](web, api, course, student, pins[student], assignment)
        folder = ROOT / "src/autograde/workshops/python_bicycle/instructor"
        inputs = [b"if True\n    print(0)\n", (folder / "partial.py").read_bytes(), (folder / "solution.py").read_bytes()]
        submissions = [demo["submit"](client, assignment, bundles, source) for source in inputs]
    else:
        assignment, client, submissions = _compiled(demo, teacher, base, session, student, language, tmp_path)
    ids, grades = zip(*submissions, strict=True)
    assert [grade["score"] for grade in grades] == scores and grades[-1]["previous_best"]["score"] == scores[1]
    with admin.state._connection() as db:
        assert db.execute("SELECT rubric_version FROM bundle_assignment_releases WHERE assignment_id=?",
                          (assignment,)).fetchone()[0] == "fixed-stdio-oci-v1"

    def results():
        return [client.request(f"/v1/submissions/{sid}/result")["result"] for sid in ids]

    before = results()
    pictures, errors = {}, []
    directory = os.environ.get("AUTOGRADE_RUBRIC_OCI_PREVIEW")
    if directory:
        directory = Path(directory) / language
        directory.mkdir(mode=0o700, parents=True)
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:\d+", origin)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            context = browser.new_context(locale="ko-KR", ignore_https_errors=True, service_workers="block",
                                          viewport={"width": 1366, "height": 920})
            context.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            name, value = teacher.cookie.split("=", 1)
            context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
            context.on("response", lambda r: errors.append(r.status) if r.status >= 400 else None)
            context.on("weberror", lambda _: errors.append("browser"))
            page = context.new_page()
            page.set_default_timeout(8000)
            _author(page, origin, base, assignment, python)
            _review(page, student, ids, directory, pictures, python, scores)
            assert not errors, errors
        finally:
            browser.close()
    _ledger(web, ids, grades, python)
    assert before == results() and [grade["score"] for grade in before] == scores
    assert demo["Browser"](web).request("/readyz")["status"] == "ready"
    if directory:
        result = dict(language=language, official_before_after=scores, previous_best=scores[1],
                      private_totals=[None, 50, 100], cases=5 if python else 3,
                      submissions=3, screenshots=pictures, production_approved=False)
        with (directory / "result.json").open("x") as out:
            json.dump(result, out, sort_keys=True, indent=2)
            out.write("\n")
