"""Verify the shipped Python visit ZIP against a disposable local instructor portal."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

from autograde.assignment_import_help import VISIT_ASSIGNMENT
from test_instructor_zip_recovery import _instructor

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_classroom_receiving as receiving, build_practice_visit as visit
finally:
    sys.path.pop(0)


def test_real_visit_bundle_reselected_as_private_assignment(request, monkeypatch, tmp_path):
    folder = os.environ.get("AUTOGRADE_VISIT_DELIVERY")
    if not folder:
        pytest.skip("Set AUTOGRADE_VISIT_DELIVERY to the R10.49.31 classroom handoff")
    catalog = receiving.catalog(visit.RELEASE)
    files = receiving.kit.snapshot(Path(folder).absolute(), catalog.packages, "instructor")
    raw = files[catalog.instructor]
    _reselect(request, monkeypatch, tmp_path, catalog.instructor, raw)


def test_current_coaching_direct_registration(request, monkeypatch, tmp_path):
    package = os.environ.get("AUTOGRADE_COACHING_PROFESSOR")
    if not package:
        pytest.skip("Set AUTOGRADE_COACHING_PROFESSOR to the reviewed .32 professor ZIP")
    from test_institution_own_lesson import COACHING_VISIT
    private = Path(package).resolve(strict=True)
    assert private.stat().st_size == COACHING_VISIT[0]
    raw = private.read_bytes()
    assert sha256(raw).hexdigest() == COACHING_VISIT[1]
    _reselect(request, monkeypatch, tmp_path, private.name, raw)


def _reselect(request, monkeypatch, tmp_path, presentation, raw):
    assert VISIT_ASSIGNMENT == visit.TEACHER
    with ZipFile(BytesIO(raw)) as archive:
        teacher, student = archive.read(visit.TEACHER), archive.read(visit.STUDENT)
    with _instructor(request, monkeypatch) as (page, root, course, admin, _, expect):
        target = root + "/assignments/import"
        assert page.goto(target).ok
        page.set_viewport_size({"width": 320, "height": 900})
        form = page.locator('form[action$="/assignments/import"]')
        picker = form.locator("#assignment-archive")
        preview = form.locator("[data-import-preview]")
        status = form.locator("[data-import-status]")
        save = form.get_by_role("button", name="비공개 초안으로 가져오기")
        posts = []
        page.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
        form.locator("[name=no_deadline]").check()
        for name, data, hint in (
            (presentation, raw, VISIT_ASSIGNMENT),
            (Path(visit.STUDENT).name, student, "학생용 연습 ZIP"),
            (Path(visit.TEACHER).name, teacher, None),
        ):
            path = tmp_path / name
            path.write_bytes(data)
            picker.set_input_files(path)
            expect(save).to_be_disabled()
            if name == presentation:
                expect(preview).to_be_disabled()
            else:
                preview.click()
            if hint:
                expect(status).to_contain_text(hint)
                expect(status).to_contain_text("전송하지 않았습니다")
                if name == presentation and os.environ.get("AUTOGRADE_CASE_REVIEW_PREVIEW"):
                    status.screenshot(path=str(Path(os.environ["AUTOGRADE_CASE_REVIEW_PREVIEW"]) / "python-import.png"))
                assert not posts
            else:
                for label in ("문자열 한 줄을 그대로 출력하기", "공개 1개 · 비공개 1개", "100점 만점"):
                    expect(form.locator("[data-import-summary]")).to_contain_text(label)
                expect(form.locator("[name=review_sha256]")).to_have_value(sha256(teacher).hexdigest())
                expect(save).to_be_enabled()
                assert posts == [target]
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not admin.list_drafts(course)
        save.click()
        expect(page.locator("[data-draft-revision]")).to_have_text("1")
        draft, = admin.list_drafts(course)
        assert draft["visibility"] == "draft" and draft["title"] == "문자열 한 줄을 그대로 출력하기"
        assert posts == [target, target]
