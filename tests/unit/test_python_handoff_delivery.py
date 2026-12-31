"""Keep private lesson files off student PCs and reject unreviewed local copies."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_handoff as handoff
    from scripts import build_ubuntu_classroom as ubuntu
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX release builder")


def test_installer_and_teaching_review_agree():
    key = handoff.RELEASE
    package = handoff.review.APPROVED_EDITIONS[key]["institution"]
    assert package[0] == f"operations/Autograde-Python-Institution-{key}.zip"
    assert package[2] == ubuntu.RELEASES[key]
    checker = ubuntu.archive(key)
    assert (len(checker), sha256(checker).hexdigest()) == handoff.SUPPORT[handoff.CHECKER]


def test_reviewed_rebuild_is_independent_of_live_installer(monkeypatch):
    source = ubuntu.build._source
    live = b"# edited installer for the current release\n"

    def read(root, name):
        return live if name == "scripts/prepare_offline_classroom.py" else source(root, name)

    monkeypatch.setattr(ubuntu.build, "_source", read)
    checker = ubuntu.archive("R10.49.11")
    assert (len(checker), sha256(checker).hexdigest()) == handoff.SUPPORT[handoff.CHECKER]
    with ZipFile(BytesIO(ubuntu.archive("R10.49.20"))) as current:
        assert current.read("prepare_offline_classroom.py") == live


@pytest.mark.parametrize("changed", ["prepare_offline_classroom.py.txt", "ubuntu_classroom.py"])
def test_unreviewed_source_cannot_produce_a_historical_checker(monkeypatch, changed):
    source = ubuntu.build._source

    def read(root, name):
        payload = source(root, name)
        return payload + b"# changed\n" if Path(name).name == changed else payload

    monkeypatch.setattr(ubuntu.build, "_source", read)
    with pytest.raises(ValueError, match=r"R10\.49\.11"):
        ubuntu.archive("R10.49.11")


@pytest.mark.parametrize("which", ["original", "rebuilt", "tampered"])
def test_only_pinned_checker_variants_are_valid(tmp_path, monkeypatch, which):
    original, rebuilt = b"original", b"rebuilt for the same server"
    monkeypatch.setitem(handoff.review.APPROVED_EDITIONS, handoff.RELEASE, {})
    monkeypatch.setattr(handoff, "ORIGINAL_4911_CHECKER", (len(original), sha256(original).hexdigest()))
    monkeypatch.setattr(handoff, "SUPPORT", {handoff.CHECKER: (len(rebuilt), sha256(rebuilt).hexdigest())})
    payload = {"original": original, "rebuilt": rebuilt, "tampered": original.upper()}[which]
    (tmp_path / Path(handoff.CHECKER).name).write_bytes(payload)
    if which == "tampered":
        with pytest.raises(ValueError):
            handoff.inputs(tmp_path)
    else:
        assert handoff.inputs(tmp_path) == {handoff.CHECKER: payload}


@pytest.fixture
def demo(tmp_path, monkeypatch):
    source = tmp_path.resolve() / "inputs"
    source.mkdir()
    output = source.parent / "output"
    pack = handoff.review.portal.delivery._pack_preview
    files = {
        "teaching": pack({p: b"private test answer" for p in handoff.TEACHER_FILES}),
        "institution": pack({"README.md": b"guide", **{f"{ed}/classroom-20.{ext}": b"test"
                            for ed in ("standard", "google") for ext in ("html", "json")}}),
        "cafe": b"public lesson",
        "student": pack({"student.html": b"public student"}),
    }
    pins = {}
    for role, data in files.items():
        name = handoff.review.APPROVED_EDITIONS[handoff.RELEASE][role][0]
        (source / Path(name).name).write_bytes(data)
        pins[role] = name, len(data), sha256(data).hexdigest()
    monkeypatch.setitem(handoff.review.APPROVED_EDITIONS, handoff.RELEASE, pins)
    monkeypatch.setattr(handoff, "SUPPORT", {})
    monkeypatch.setattr(handoff.review, "inspect", lambda *_: ({}, {"inventory.json": b"{}"}))
    monkeypatch.setattr(handoff.review, "render", lambda *_: b"review")
    (source / "roster.csv").write_bytes(b"not a delivery input")
    return source, output


def test_public_material_is_exact_and_separate(demo):
    source, output = demo
    first = handoff.handoff(source, output)
    assert first == handoff.handoff(check=output)
    assert b'href="outage.html"' in (output / "START.html").read_bytes()
    guide = (output / "outage.html").read_text()
    assert 'href="START.html"' in guide and "공식 제출 이력" in guide
    assert "<script" not in guide and "https://" not in guide and 'src=' not in guide
    assert "  outage.html" in (output / "SHA256SUMS").read_text()
    assert not (output / "roster.csv").exists()
    assert {p.name for p in (output / "student").iterdir()} == {
        "Autograde-Student-Cafe.zip", "Autograde-Student-Decimal.zip"}
    with ZipFile(output / handoff.CAFE_ZIP) as student:
        assert student.namelist() == ["Autograde-Cafe.html"]
        assert student.read("Autograde-Cafe.html") == (output / "preview/Autograde-Cafe.html").read_bytes()
    for name in handoff.STUDENT_FILES:
        with ZipFile(BytesIO((output / name).read_bytes())) as archive:
            assert all(b"private" not in archive.read(p) for p in archive.namelist())
    with pytest.raises(ValueError):
        handoff.handoff(source, output)
    with pytest.raises(ValueError):
        handoff.handoff(source, source / "subdir")


@pytest.mark.parametrize("problem", ["extra", "renamed", "link", "hash"])
def test_reject_unsafe_repackaging(demo, problem):
    source, output = demo
    handoff.handoff(source, output)
    path = output / handoff.CAFE_ZIP
    if problem == "extra":
        path.with_name("instructor.zip").write_bytes(b"answers")
    elif problem == "renamed":
        path.write_bytes((output / "Autograde-Python-Instructor-Only.zip").read_bytes())
    elif problem == "link":
        path.unlink()
        path.symlink_to(output / "Autograde-Python-Instructor-Only.zip")
    else:
        (output / "SHA256SUMS").write_text("altered")
    with pytest.raises(ValueError):
        handoff.handoff(check=output)


def test_reject_altered_archive_before_unpacking(demo, monkeypatch):
    source, output = demo
    archive = source / "Autograde-Python-Instructor-Only.zip"
    archive.write_bytes(archive.read_bytes()[::-1])
    monkeypatch.setattr(handoff, "ZipFile", lambda *_: pytest.fail("opened unverified ZIP"))
    with pytest.raises(ValueError, match="SHA-256"):
        handoff.handoff(source, output)
    assert not output.exists()
