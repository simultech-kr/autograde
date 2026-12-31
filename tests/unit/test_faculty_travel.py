"""Only an intact, selected release may produce the instructor's offline ZIP."""
from hashlib import sha256
from pathlib import Path
import re
import sys
from zipfile import ZIP_STORED, ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_travel as travel
finally:
    sys.path.pop(0)


@pytest.fixture
def handoff(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "기관 원본"
    release = travel.delivery
    files = {name.replace(release.RELEASE, travel.RELEASE): b"instructor answers"
             for name in release.FILES}
    files.update({f"operations/{i}.json": b"admin data" for i in range(15)})
    files.update({
        "check-files.html": b"file check",
        travel.WORKSHOP: b"complete simulation",
        travel.GALLERY: b'<a href="../START.html">return</a>',
        travel.STUDENT: b"student exercise",
    })
    for name, content in files.items():
        item = root / name
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(content)
    manifest = travel.checksums(files)
    (root / "SHA256SUMS").write_bytes(manifest)
    monkeypatch.setattr(release.browser, "GUIDED_MANIFEST", sha256(manifest).hexdigest())
    return root


def test_standalone_package_is_exact_and_repeatable(handoff):
    first, second = (handoff.parent / name for name in ("시연.zip", "second.zip"))
    result = travel.build(handoff, output=first)
    assert travel.build(handoff, output=second) == travel.build(handoff, check=first) == result
    assert first.read_bytes() == second.read_bytes()
    assert result["archive_sha256"] == sha256(first.read_bytes()).hexdigest()
    assert result["bytes"] == first.stat().st_size
    assert result["files"] == 6 and result["audience"] == "instructor"
    assert result["signed"] is False and result["production_approved"] is False
    assets = {"faculty/workshop.html", "faculty/feedback.html", "faculty/student/Autograde-Student-Bicycle.zip"}
    with ZipFile(first) as archive:
        assert len(archive.namelist()) == 6
        assert set(archive.namelist()) == assets | {"README.md", "SHA256SUMS", "START.html"}
        assert all(i.compress_type == ZIP_STORED and i.external_attr >> 16 == 0o100600
                   for i in archive.infolist())
        for name in assets:
            assert archive.read(name) == (handoff / name).read_bytes()
        lines = archive.read("SHA256SUMS").decode().splitlines()
        assert len(lines) == 5
        assert {name: pin for pin, name in (s.split("  ", 1) for s in lines)} == {
            name: sha256(archive.read(name)).hexdigest()
            for name in archive.namelist() if name != "SHA256SUMS"}
        html = archive.read("START.html").decode()
        assert sorted(re.findall(r'href="([^"]+)"', html)) == sorted(assets)
        assert "기관 검토" not in html and "Autograde-Instructor" not in html
        assert html.count(" download ") == 1 and 'id="student" download' in html
        assert "교수자 전용" in html and "교수자 전용" in archive.read("README.md").decode()
        assert "connect-src 'none'" in html and "공식 성적" in html
    assert b"instructor answers" not in first.read_bytes() and b"admin data" not in first.read_bytes()


@pytest.mark.parametrize("change", ["wrong-release", "older-renderer", "student", "missing", "extra",
                                    "admin", "alias", "linked-directory", "symlink", "hardlink"])
def test_wrong_or_incomplete_sources_never_publish(handoff, change, monkeypatch):
    target = handoff.parent / "travel.zip"
    original = handoff / travel.STUDENT
    if change == "wrong-release":
        # Matching student payloads are not sufficient to reuse an older release.
        monkeypatch.setattr(travel.delivery.browser, "GUIDED_MANIFEST", travel.delivery.browser.FOLLOWUP_MANIFEST)
    elif change == "older-renderer":
        monkeypatch.setattr(travel.launch, "RELEASE", travel.delivery.FOLLOWUP)
    elif change == "student":
        original.write_bytes(b"instructor answers")
    elif change == "missing":
        (handoff / travel.WORKSHOP).unlink()
    elif change == "extra":
        (handoff / "uploaded-grades.csv").write_bytes(b"unrelated")
    elif change == "admin":
        (handoff / "operations/0.json").write_bytes(b"changed")
    elif change == "alias":
        alias = handoff.parent / "alias"
        alias.symlink_to(handoff, target_is_directory=True)
        handoff = alias
    elif change == "hardlink":
        (handoff.parent / "duplicate").hardlink_to(original)
    else:
        source = original.parent if change == "linked-directory" else original
        outside = handoff.parent / "outside"
        source.rename(outside)
        source.symlink_to(outside, target_is_directory=outside.is_dir())
    with pytest.raises((ValueError, OSError, travel.offline.Stop)):
        travel.build(handoff, output=target)
    assert not target.exists()


def test_rechecks_bytes_after_source_tree_was_verified(handoff, monkeypatch):
    verify = travel.delivery.verify

    def swap(root, *, release):
        checked = verify(root, release=release)
        (root / travel.STUDENT).write_bytes(b"replacement")
        return checked

    monkeypatch.setattr(travel.delivery, "verify", swap)
    target = handoff.parent / "travel.zip"
    with pytest.raises(ValueError, match="검수 도중"):
        travel.build(handoff, output=target)
    assert not target.exists()


def test_does_not_overwrite_tolerate_tampering_or_use_linked_paths(handoff):
    target = handoff.parent / "travel.zip"
    travel.build(handoff, output=target)
    approved = target.read_bytes()
    with pytest.raises(ValueError):
        travel.build(handoff, output=target)
    assert target.read_bytes() == approved
    alias = target.parent / "alias.zip"
    alias.symlink_to(target)
    with pytest.raises(ValueError):
        travel.build(handoff, check=alias)
    alias.unlink()
    alias.hardlink_to(target)
    with pytest.raises(ValueError):
        travel.build(handoff, check=alias)
    alias.unlink()
    damaged = approved[:-1] + bytes([approved[-1] ^ 1])
    target.write_bytes(damaged)
    with pytest.raises(ValueError, match="기준 파일"):
        travel.build(handoff, check=target)
    assert target.read_bytes() == damaged
    for invalid in (handoff / "wrong.zip", handoff / "faculty/sub.zip", handoff.parent / "wrong.html"):
        with pytest.raises(ValueError):
            travel.build(handoff, output=invalid)
        assert not invalid.exists()
    with pytest.raises(ValueError):
        travel.build(handoff)
    with pytest.raises(ValueError):
        travel.build(handoff, check=target, output=alias)
