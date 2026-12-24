"""Verify that the instructor-only runtime can only come from reviewed public files."""
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import runpy
from zipfile import ZipFile

import pytest


tools = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_faculty_studio.py"))


def test_rejects_unreviewed_input_before_reading_zip_or_writing_any_output(tmp_path):
    with pytest.raises(ValueError, match="편집기"):
        tools["render"](b"teacher file", b"student file")
    with pytest.raises(ValueError, match="검토"):
        tools["_runtime"](b"unreviewed")
    original = tmp_path / "unknown.zip"
    original.write_bytes(b"unknown")
    output = tmp_path / "new.html"
    with pytest.raises(ValueError):
        tools["build"](original, output)
    with pytest.raises(ValueError):
        tools["bundle"](original, None, output)
    assert not output.exists()


def test_reviewed_draft_editor_and_three_server_pairs():
    delivery = tools["delivery"]
    assert sha256(runpy.run_path(str(tools["HERE"] / "python_faculty_lesson.py"))["render"]()).hexdigest() == tools["DRAFT_EDITOR"]
    for suffix in ("", "-ubuntu-arm64", "-ubuntu-amd64"):
        pins = delivery.RELEASES[delivery.DRAFT_RELEASE + suffix]
        assert pins["instructor"] == ("Autograde-Python-Demo-R10.35.2.zip", 24250482,
                                      "8c0380525cfa903f8c857fa2224e2adf8f938910ada46971b7d7a94d0574c3be")
        assert pins["student"] == delivery.RELEASES["R10.35.1"]["student"]


def test_public_shell_excludes_preset_and_private_fields(monkeypatch):
    lab = tools["portal_labs"]
    stage = tools["_runtime"]
    payload = dict(worker="worker", bridge="bridge", assets={}, notices=[], version="3", pyodide="runtime",
                   lessons=[dict(id="private-EXAMPLE")])
    monkeypatch.setattr(tools["delivery"], "_entry", lambda *args: None)
    monkeypatch.setattr(lab, "_amend", lambda page, changes: page)

    def sample():
        buffer = BytesIO()
        with ZipFile(buffer, "w") as student:
            student.writestr(lab.PAGE, b'begin' + tools["SEPARATOR"] + json.dumps(payload).encode() + b'</script>end')
        return buffer.getvalue()

    fields = stage(sample())
    assert "lessons" not in fields
    assert [b64decode(part) for part in fields["studentShell"]] == [b"begin", b"end"]
    payload["answers"] = ["private"]
    with pytest.raises(ValueError, match="공개 실습 환경"):
        stage(sample())


def test_new_classroom_is_explicitly_bound_to_original_public_and_institution_assets():
    releases = tools["delivery"].RELEASES
    source, target = releases["R10.35"], releases["R10.35.1"]
    assert source["student"] == target["student"]
    assert source["institution"] == target["institution"]
    assert source["instructor"][0] != target["instructor"][0]
    assert len(target["instructor"][2]) == 64


def test_current_server_and_tour_are_paired_with_one_exact_portable_release():
    delivery = tools["delivery"]
    previous, current = (delivery.RELEASES[name] for name in ("R10.37", "R10.38"))
    assert previous["student"] == current["student"]
    assert current["instructor"] == ("Autograde-Python-Demo-R10.38.zip", 24279520,
                                    "72394c110ef5e713f8e5767e4f61ec6d9d5345df6cc5c7cbc334f2fa877493c3")
    with pytest.raises(ValueError):
        delivery._paired_release(Path(previous["instructor"][0]), Path(current["institution"][0]))
    with pytest.raises(ValueError):
        delivery._paired_release(Path(current["instructor"][0]), Path(previous["institution"][0]))


def test_new_bundle_refuses_wrong_tour_or_prior_capacity_before_writing(tmp_path, monkeypatch):
    source, view, report, target = [tmp_path / name for name in ("old.zip", "tour", "run", "new.zip")]
    source.write_bytes(b"previous")
    view.write_bytes(b"not approved")
    report.write_bytes(b"earlier rehearsal")
    monkeypatch.setattr(tools["delivery"], "_entry", lambda *args: None)
    with pytest.raises(ValueError, match="시험 결과"):
        tools["bundle"](source, None, target, tour=view)
    with pytest.raises(ValueError, match="시연 화면"):
        tools["bundle"](source, report, target, tour=view)
    monkeypatch.setitem(tools["_installed_bundle"].__globals__, "STUDIO_TOUR", sha256(view.read_bytes()).hexdigest())
    monkeypatch.setattr(tools["capacity"], "_profile", lambda _: ("R10.37",))
    with pytest.raises(ValueError, match="R10.38 동시 제출"):
        tools["bundle"](source, report, target, tour=view)
    assert not target.exists()


def test_blocks_forged_capacity_page_before_publication(tmp_path, monkeypatch):
    faculty = tools["bundle"]
    target = tmp_path / "Autograde-Python-Demo-R10.35.1.zip"
    monkeypatch.setitem(faculty.__globals__, "_bundle", lambda *_: b"unreviewed rehearsal")
    with pytest.raises(ValueError):
        faculty(tmp_path/"prior", tmp_path/"fake", target)
    assert not target.exists()
