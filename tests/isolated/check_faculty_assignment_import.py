"""Exercise the approved faculty files in Chrome without transferring the wrong ZIP."""
from hashlib import sha256
from pathlib import Path
import runpy

import pytest

from test_instructor_zip_recovery import _instructor


def test_faculty_assignment_selection(request, monkeypatch, tmp_path):
    path = request.config.getoption("--python-presenter")
    if not path:
        pytest.skip("Pass the absolute path of the faculty ZIP in the reviewed presenter directory")
    hub = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_faculty_start.py"))
    package = Path(path)
    assert package.is_absolute() and package.name == hub["FACULTY"]
    assert request.config.getoption("--python-presenter-sha256") == hub["LESSON"][package.name]
    samples = [
        (package.name, "instructor-only"),
        ("python-tests/Autograde-Python-Studio.zip", "MAKE-LESSON.html"),
        ("bicycle-120/student/Autograde-Python-Lab.zip", "학생용 연습 ZIP"),
        ("bicycle-120/instructor-only/Autograde-Instructor-Python.zip", None),
    ]
    # Read only the pinned samples. Do not scan for ZIPs or send absolute paths.
    with _instructor(request, monkeypatch) as (page, root, course, admin, _, expect):
        page.set_viewport_size({"width": 1240, "height": 930})
        target = root + "/assignments/import"
        assert page.goto(target).ok
        form = page.locator('form[action$="/assignments/import"]')
        get = form.locator
        save = form.get_by_role("button", name="비공개 초안으로 가져오기")
        posts = []
        page.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
        get("[name=no_deadline]").check()
        for i, (name, guidance) in enumerate(samples):
            file = package.parent / name
            raw = hub["_read"](file)
            digest = hub["LESSON"][name]
            assert sha256(raw).hexdigest() == digest
            get("[name=file]").set_input_files(dict(name=file.name, mimeType="application/zip", buffer=raw))
            expect(save).to_be_disabled()
            get("[data-import-preview]").click()
            if guidance:
                expect(get("[data-import-status]")).to_contain_text(guidance)
                expect(get("[data-import-status]")).to_contain_text("전송하지 않았습니다")
                expect(save).to_be_disabled()
                assert not posts
            else:
                for expected in ("자전거", "공개 3개 · 비공개 4개", "120점 만점"):
                    expect(get("[data-import-summary]")).to_contain_text(expected)
                expect(get("[name=review_sha256]")).to_have_value(digest)
                expect(save).to_be_enabled()
                assert posts == [target]
            assert not admin.list_drafts(course)
            form.screenshot(path=tmp_path / f"case{i}.png", animations="disabled")
        save.click()
        expect(page.locator("[data-draft-revision]")).to_have_text("1")
        draft, = admin.list_drafts(course)
        assert draft["visibility"] == "draft" and "자전거" in draft["title"]
        assert posts == [target, target]
