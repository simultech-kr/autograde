"""Private instructor workstation. No network, enrollment, or writing to student media."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import re
from zipfile import ZipFile

import pytest

from scripts import build_python_faculty_rehearsal as rehearsal


def test_saved_zip_check_opens_the_custom_lesson_flow_and_never_a_bicycle_verifier():
    page = rehearsal.landing(facilitated=True, visit=True, delivery=True).decode()
    assert rehearsal.faculty_delivery.RELEASE in page
    assert re.findall(r'href="(.*?)"', page) == [
        "REPORT.html", rehearsal.SCORES, "professor/lab/practice.html",
        "professor/lab/MAKE-LESSON.html", "professor/lab/MAKE-LESSON.html#delivery"]
    assert "교수자용 ZIP과 학생용 연습 ZIP을 모두" in page
    assert 'href="VERIFY.html#student"' not in page and "학생용 파일만 저장" in page
    with pytest.raises(ValueError, match="교수자 시연판"):
        rehearsal.landing(facilitated=True, delivery=True)
    with pytest.raises(ValueError, match="원본 실습 편집기"):
        rehearsal.faculty_delivery.editor(b"not the original")
    with pytest.raises(ValueError, match="내 과제 리허설"):
        rehearsal.faculty_delivery.notices.review({}, delivery=True)


def test_rehearsal_never_sends_feedback_or_links_directly_to_an_answer():
    page = rehearsal.landing().decode()
    # Existing, circulated R10.49.29 workstations must stay byte-identical.
    assert sha256(page.encode()).hexdigest() == "b4ed33f520e7aeed12f3c0f9235f401feea111ba280e27e9a364f26702450548"
    assert page.count('type="radio"') == 12
    assert len(set(re.findall(r'name="(task\d+)"', page))) == 4
    assert page.count('target="_blank" rel="noopener noreferrer"') == 4
    assert re.findall(r'href="(.*?)"', page) == [
        rehearsal.SCORES, "professor/START.html", "professor/START.html", "VERIFY.html#student"]
    assert page.count("정답 포함") == 2
    assert "@media print" in page and 'type="reset"' in page
    assert "default-src 'none'" in page and "form-action 'none'" in page
    assert not re.search(r"<script|https?://|<iframe|download=|type=\"text\"|@@", page, re.I)
    style, = re.findall(r"<style>(.*?)</style>", page, re.S)
    assert b64encode(sha256(style.encode()).digest()).decode() in page


def test_facilitated_steps_keep_all_records_in_the_current_tab_only():
    page = rehearsal.landing(facilitated=True).decode()
    assert re.findall(r'href="(.*?)"', page) == [
        rehearsal.SCORES, "professor/lab/practice.html", "professor/lab/MAKE-LESSON.html", "VERIFY.html#student"]
    assert page.count('target="_blank" rel="noopener noreferrer"') == 4
    assert page.count("정답 포함") == 2 and "화면 공유를 멈추세요" in page
    assert page.count('value="3" checked>미확인') == 4
    assert page.count('type="radio"') == 16 and page.count('data-count="') == 4
    assert "기관 도입 승인은 별도" in page and "다시 점검할 단계" in page
    assert "default-src 'none'" in page and "form-action 'none'" in page
    assert not re.search(r"\b(?:fetch|localStorage|sessionStorage|indexedDB|postMessage|sendBeacon)\b"
                         r"|https?://|<iframe|download=|type=\"text\"|@@", page, re.I)
    for tag in ("style", "script"):
        source, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        pin = b64encode(sha256(source.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page


def test_unrelated_valid_screenshots_cannot_enter_demonstration(tmp_path, monkeypatch):
    monkeypatch.setattr(rehearsal.scores, "render", lambda *a, **kw: b"other-class")
    with pytest.raises(ValueError, match="다섯 화면"):
        rehearsal.approved_scores(tmp_path)


def _mock_zip(entries):
    result = BytesIO()
    with ZipFile(result, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return result.getvalue()


def test_private_workstation_is_checked_as_one_unit(tmp_path, monkeypatch):
    target = tmp_path.resolve() / "teacher"
    app = rehearsal.receiving
    edition = rehearsal.RELEASE
    spec = app.catalog(edition)
    handouts = {app.STUDENT: b"public", app.UPDATE: _mock_zip({"README.md": b"instructions"})}
    key = "lab/bicycle-120/student/" + app.STUDENT

    def verifier(source, output, *, edition):
        assert edition == rehearsal.RELEASE
        output.mkdir()
        (output / "VERIFY.html").write_bytes(b"verifier")
        (output / spec.tool).write_bytes(b"tool")

    monkeypatch.setattr(app.kit, "snapshot", lambda folder, packages: handouts)
    monkeypatch.setattr(app, "prepare", verifier)
    monkeypatch.setattr(rehearsal, "approved_scores", lambda folder: b"synthetic")

    def build(*, check=False, facilitated=False):
        return rehearsal.build(tmp_path, tmp_path, target, check=check, facilitated=facilitated)

    handouts[spec.instructor] = _mock_zip({key: b"another class"})
    with pytest.raises(ValueError, match="학생용"):
        build()
    assert not target.exists()
    handouts[spec.instructor] = _mock_zip({key: b"public", "START.html": b"teacher"})
    with pytest.raises(ValueError, match="실습 파일"):
        build(facilitated=True)
    assert not target.exists()
    result = build()
    assert result == build(check=True)
    assert result["signed"] is result["production_approved"] is False
    assert [p.name for p in (target / "student").iterdir()] == [app.STUDENT]
    for href in re.findall(r'href="(.*?)"', (target / "START.html").read_text(encoding="utf-8")):
        assert (target / href.partition("#")[0]).is_file()
    with pytest.raises(rehearsal.demo.local.Stop, match="이미"):
        build()
    other = target / "student" / "teacher.zip"
    other.write_bytes(b"answers")
    with pytest.raises(ValueError, match="추가"):
        build(check=True)
    other.unlink()
    (target / rehearsal.SCORES).write_bytes(b"altered")
    with pytest.raises((ValueError, rehearsal.demo.local.Stop)):
        build(check=True)


def test_projector_material_only_uses_the_reviewed_synthetic_group():
    data = rehearsal.approved_scores(rehearsal.PANELS)
    assert data.count(b"data:image/png;base64,") == 5
    assert b"<script" not in data and b"https://" not in data
    assert rehearsal.demo.PIN == rehearsal.receiving.PORTAL_PROFESSOR_PIN


def test_faculty_visit_carries_measured_reports_and_only_intended_handouts(tmp_path):
    from scripts import field_briefing as briefing
    import json

    files = {"VERIFY.html": b"verifier", rehearsal.SCORES: b"scores",
             "professor/lab/MAKE-LESSON.html": b"teacher", "professor/lab/practice.html": b"practice",
             "student/" + rehearsal.receiving.STUDENT: b"student",
             "student/grader.zip": b"answers", "INSTALL.md": b"setup",
             rehearsal.receiving.UPDATE: b"server", "server/test.tar": b"server"}
    dest = tmp_path.resolve() / "Faculty"
    info = rehearsal._visit(files, dest, check=False)
    assert info == rehearsal._visit(files, dest, check=True)
    assert not info["production_approved"] and not info["signed"]
    report = (dest / "REPORT.html").read_bytes()
    entries = json.loads(report.split(b'id="examples">', 1)[1].split(b"</script>", 1)[0])
    assert sorted(briefing.identity(row) for row in entries) == [
        (edition, arch, count) for edition in ("google", "standard")
        for arch, count in (("aarch64", 4), ("arm64", 4), ("arm64", 8))]
    for href in re.findall(r'href="(.*?)"', (dest / "START.html").read_text(encoding="utf-8")):
        assert (dest / href.partition("#")[0]).is_file()
    archive = dest.with_suffix(".zip")
    assert sha256(archive.read_bytes()).hexdigest() == info["archive_sha256"]
    with ZipFile(archive) as z:
        assert z.read("REPORT.html") == report
        assert z.namelist() == sorted(["README.md", "START.html", "SHA256SUMS", "VERIFY.html", "REPORT.html",
                                       rehearsal.SCORES, "student/" + rehearsal.receiving.STUDENT,
                                       "professor/lab/MAKE-LESSON.html", "professor/lab/practice.html"])
    archive.write_bytes(b"changed")
    with pytest.raises(ValueError, match="ZIP"):
        rehearsal._visit(files, dest, check=True)
    with pytest.raises(rehearsal.demo.local.Stop):
        rehearsal._visit(files, dest, check=False)
    assert archive.read_bytes() == b"changed"


def test_edited_measurements_cannot_be_shown_to_faculty(monkeypatch):
    from scripts import field_briefing as briefing
    monkeypatch.setattr(briefing.ubuntu.offline, "local", lambda *args: b'{"measured":false}')
    with pytest.raises(ValueError, match="측정 원본"):
        briefing.faculty_report()
