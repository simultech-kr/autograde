"""Synthetic failures for the R10.49.5 evidence reader, no distribution downloads."""
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import inspect_teaching_runtime as review
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Offline reviewer requires POSIX")
portal = review.portal


def zipped(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return stream.getvalue()


def pin(root, monkeypatch, role, raw):
    name = role + ".zip"
    (root / name).write_bytes(raw)
    monkeypatch.setitem(review.ARCHIVES, role, (name, len(raw), portal.digest(raw)))
    return root / name


@pytest.mark.parametrize("role", ["student", "teaching", "institution"])
@pytest.mark.parametrize("fault", ["changed", "short", "symlink", "alias"])
def test_actual_bytes_not_neighbor_checksums(tmp_path, monkeypatch, role, fault):
    root = tmp_path.resolve()
    path = pin(root, monkeypatch, role, b"original")
    assert review._read(root, role) == b"original"
    if fault in ("alias", "symlink"):
        original = path.rename(root / "renamed")
        if fault == "symlink":
            path.symlink_to(original)
        else:
            path.hardlink_to(original)
    else:
        path.write_bytes(b"modified" if fault == "changed" else b"short")
    (root / "SHA256SUMS").write_text(portal.digest(path.read_bytes()) + "  " + path.name)
    with pytest.raises(ValueError):
        review._read(root, role)


def test_instructor_exercise_must_be_identical_not_just_same_runtime(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    pin(root, monkeypatch, "student", zipped({review.PAGE: b"public"}))
    pin(root, monkeypatch, "teaching", zipped({"practice/" + review.PAGE: b"public!"}))
    with pytest.raises(ValueError, match="덧셈"):
        review.inspect(root)


def test_server_base_not_enough_for_the_student(monkeypatch):
    monkeypatch.setitem(portal.NOTICES, "verify_runtime", lambda data: None)
    notices = [{"title": str(i)} for i in range(14)]
    monkeypatch.setattr(portal, "FULL_DIGEST", portal.canonical(notices))

    def page(items):
        return b'<script type="application/json" id="lab-data">' + json.dumps({"notices": items}).encode() + b"</script>"

    for invalid in (notices[:9], notices[::-1], notices + notices):
        with pytest.raises(ValueError, match="14"):
            review._page(page(invalid), "lab-data")
    with pytest.raises(ValueError, match="블록"):
        review._page(page(notices) * 2, "lab-data")


def test_recipient_tree_requires_exact_files_and_no_overwrite(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    source, output = root / "evidence", root / "review"
    source.mkdir()
    fake = dict(pages=[{}] * 6, notices=[{}] * 14)
    monkeypatch.setattr(review, "inspect", lambda path, release: (fake, {"inventory.json": b"{}", "notices/x": b"a"}))
    monkeypatch.setattr(review, "render", lambda report, files: b"standalone")
    assert review.run(source, output)["production_approved"] is False
    assert review.run(source, output, True)["pages"] == 6
    with pytest.raises(ValueError):
        review.run(source, output)
    with pytest.raises(ValueError):
        review.run(source, source / "unexpected")
    (output / "unreviewed").write_text("extra")
    with pytest.raises(ValueError):
        review.run(source, output, True)
    (output / "unreviewed").unlink()
    (output / "notices/x").write_bytes(b"b")
    with pytest.raises(ValueError):
        review.run(source, output, True)


def test_unregistered_edition_never_falls_back_to_default(tmp_path):
    assert review.RELEASE == "R10.49.5"
    with pytest.raises(ValueError, match="등록"):
        review.inspect(tmp_path.resolve(), "unregistered")


def test_pinned_server_only_update_and_review_identity(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for role in review.ARCHIVES:
        pin(root, monkeypatch, role, role.encode())
    newer = "R10.49.6"
    raw = b"updated-server"
    filename = "Autograde-Python-Institution-R10.49.6.zip"
    pins = {**review.ARCHIVES, "institution": (filename, len(raw), portal.digest(raw))}
    monkeypatch.setitem(review.APPROVED_EDITIONS, newer, pins)
    assert review._read(root, "institution") == b"institution"
    with pytest.raises(FileNotFoundError):
        review._read(root, "institution", newer)
    (root / filename).write_bytes(raw)
    for role in ("teaching", "student"):
        assert review._read(root, role, newer) == review._read(root, role)
    assert review._read(root, "institution", newer) == raw
    (root / filename).write_bytes(raw[::-1])
    with pytest.raises(ValueError, match="SHA-256"):
        review._read(root, "institution", newer)

    report = dict(pages=[], distribution=[], components=[], notices=[], pyodide="test", python="test",
                  release=newer)
    rendered = review.render(report, {"inventory.json": b"{}"}).decode()
    assert f"Autograde-Browser-Notices-{newer}.zip" in rendered
    assert f"Autograde {newer}</title>" in rendered
    assert review.RELEASE not in rendered
