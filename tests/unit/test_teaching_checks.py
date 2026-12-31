"""Retire and reconstruct an R9.0 review ZIP only in an isolated synthetic Git tree."""
from hashlib import sha256
import json
import os
import stat
import subprocess
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Mac teaching review copies", allow_module_level=True)

from scripts.maintenance import teaching_checks as tc, verified_builds as vb


KEY = "R9.0"
ARCHIVE = "Autograde-Python-Offline-macOS-arm64.zip"
OLD = 1_600_000_000
REJECTED = (OSError, ValueError)


def write(path, data):
    path.write_bytes(data)
    path.chmod(0o600)
    os.utime(path, (OLD, OLD))
    return sha256(data).hexdigest()


@pytest.fixture
def teaching(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    root.chmod(0o700)
    # An enclosing Git command must not redirect the test's index or worktree.
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.delenv(name, raising=False)
    subprocess.run(["git", "init", "-q", root], check=True)
    write(root / ".gitignore", b"/build/\n")
    course = root / "build/python-class-demo/teaching-r90"
    version = course / "0.5.34"
    review = course / "verified/Autograde-Python-0.5.34"
    for path in (version / "teacher", review):
        path.mkdir(parents=True)
    source, target = version / "teacher" / ARCHIVE, review / ARCHIVE
    source_manifest, review_manifest = version / "SHA256SUMS", review / "SHA256SUMS"
    extra = review / "lesson.html"
    payload = b"synthetic R9.0 offline package"
    digest = write(source, payload)
    write(target, payload)
    lesson = write(extra, b"synthetic lesson")
    original = write(source_manifest, f"{digest}  teacher/{ARCHIVE}\n".encode())
    proof = write(review_manifest, f"{digest}  {ARCHIVE}\n{lesson}  {extra.name}\n".encode())
    for directory in (root / "build", course.parent, course, version, source.parent, review.parent, review):
        directory.chmod(0o700)
        os.utime(directory, (OLD, OLD))
    monkeypatch.setattr(tc, "CHECKS", {KEY: (len(payload), digest, original, proof)})
    monkeypatch.setattr(vb, "idle", lambda _: None)
    return SimpleNamespace(root=root, source=source, target=target, extra=extra,
                           receipt=course.parent / ".teacher-check-R9.0.json",
                           source_manifest=source_manifest, review_manifest=review_manifest)


def files(case):
    return {p: (p.read_bytes(), p.is_symlink()) for p in (case.root / "build").rglob("*") if p.is_file()}


def test_preview_remove_repeat_and_restore_independent_copy(teaching):
    case = teaching
    before = files(case)
    assert tc.run(case.root, KEY)["status"] == "eligible"
    assert files(case) == before
    result = tc.run(case.root, KEY, apply=True)
    assert result["status"] == "removed" and result["checked_entries"] == 2
    assert result["receipt"] == case.receipt.name and stat.S_IMODE(case.receipt.stat().st_mode) == 0o600
    receipt = json.loads(case.receipt.read_bytes())
    assert receipt["digest"] == result["sha256"] == sha256(case.source.read_bytes()).hexdigest()
    assert receipt["mtime_ns"] == OLD * 10**9
    assert not case.target.exists()
    retained = files(case)
    assert all(retained[p] == value for p, value in before.items() if p != case.target)
    assert tc.run(case.root, KEY, apply=True)["status"] == "retired"
    assert files(case) == retained
    assert tc.run(case.root, KEY, restore=True)["status"] == "restored"
    assert case.target.read_bytes() == case.source.read_bytes() == before[case.target][0]
    assert not case.target.samefile(case.source)
    assert stat.S_IMODE(case.target.stat().st_mode) == 0o600
    assert case.target.stat().st_mtime_ns == receipt["mtime_ns"]
    assert tc.run(case.root, KEY, restore=True)["status"] == "present"
    assert files(case) == {**retained, case.target: before[case.target]}


@pytest.mark.parametrize("fault", ["source", "target", "source_manifest", "review_manifest", "extra",
                                   "tracked", "keep", "source-link", "target-link", "hard-link", "recent",
                                   "extra-file", "in-use", "building"])
def test_apply_rejects_changed_or_protected_files_without_retiring_anything(teaching, fault):
    case = teaching
    if fault == "tracked":
        subprocess.run(["git", "-C", case.root, "add", "--force", "--", case.target], check=True)
    elif fault == "keep":
        write(case.target.parent.parent / ".keep", b"retained")
    elif fault in ("in-use", "building"):
        write(case.source.parent / ("." + fault), b"busy")
    elif fault == "extra-file":
        write(case.target.parent / "unlisted.txt", b"unreviewed")
    elif fault == "recent":
        case.target.touch()
    elif fault in ("source-link", "target-link", "hard-link"):
        path, other = ((case.source, case.target) if fault == "source-link" else (case.target, case.source))
        path.unlink()
        if fault == "hard-link":
            os.link(other, path)
        else:
            path.symlink_to(other)
    else:
        path = getattr(case, fault)
        write(path, b"X" * path.stat().st_size)
    before = files(case)
    with pytest.raises(REJECTED):
        tc.run(case.root, KEY, apply=True)
    assert files(case) == before


@pytest.mark.parametrize("options", [{}, {"apply": True}, {"restore": True}])
def test_missing_target_without_retirement_receipt_is_not_reconstructed(teaching, options):
    case = teaching
    case.target.unlink()
    before = files(case)
    with pytest.raises(REJECTED):
        tc.run(case.root, KEY, **options)
    assert files(case) == before


@pytest.mark.parametrize("changed", ["source", "source_manifest", "review_manifest", "extra", "receipt"])
def test_restore_refuses_changed_source_or_review(teaching, changed):
    case = teaching
    assert tc.run(case.root, KEY, apply=True)["status"] == "removed"
    path = getattr(case, changed)
    if changed == "receipt":
        receipt = json.loads(path.read_bytes())
        receipt["digest"] = "0" * 64
        write(path, (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode())
    else:
        write(path, b"X" * path.stat().st_size)
    before = files(case)
    with pytest.raises(REJECTED):
        tc.run(case.root, KEY, restore=True)
    assert not case.target.exists() and files(case) == before
