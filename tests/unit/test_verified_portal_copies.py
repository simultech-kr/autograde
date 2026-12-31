"""Only retire identical, inactive portal setup copies in a synthetic checkout."""
import hashlib
import json
import os
import subprocess
import time
import zipfile

import pytest

if os.name != "posix":
    pytest.skip("Mac build host only", allow_module_level=True)

from scripts.maintenance import verified_portal_copies as copies


def pin(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(archive, proof):
    folder = proof.parent
    sums = folder / "SHA256SUMS"
    sums.write_text("".join(f"{pin(p)}  {p.relative_to(folder)}\n" for p in (archive, proof)))
    return sums


@pytest.fixture
def trial(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "checkout"
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("build/\n")
    copy = root / "build/python-professor-check/case-a/a.zip"
    copy.parent.mkdir(mode=0o700, parents=True)
    copy.parent.parent.chmod(0o700)
    (root / "build").chmod(0o700)
    delivery = root.parent / "output/delivery-name"
    archive = delivery / "operations/a.zip"
    archive.parent.mkdir(mode=0o700, parents=True)
    with zipfile.ZipFile(archive, "x") as z:
        z.writestr("setup.txt", b"synthetic")
    copy.write_bytes(archive.read_bytes())
    proof = delivery / "classroom-20.json"
    proof.write_text(json.dumps(dict(synthetic=True, passed=True, production_approved=False)))
    sums = manifest(archive, proof)
    for path in (archive, copy, proof, sums):
        path.chmod(0o600)
    now = time.time() + 172800
    monkeypatch.setattr(copies.time, "time", lambda: now)
    monkeypatch.setattr(copies.vb, "idle", lambda path: None)
    monkeypatch.setattr(copies.vb, "check_metadata", lambda path: None)
    monkeypatch.setattr(copies, "SETS", {delivery.name: (pin(sums), "operations/a.zip", ("case-a",))})
    return root, copy, archive, proof, sums


def test_preview_then_apply_only_named_archive(trial):
    root, copy, archive, proof, sums = trial
    notes = copy.parent / "notes.txt"
    notes.write_text("manual work")
    other = copy.parent.parent / "case-b/a.zip"
    other.parent.mkdir()
    other.write_bytes(copy.read_bytes())
    retained = {p: p.read_bytes() for p in (notes, other, archive, proof, sums)}
    preview, = copies.sweep(root)
    assert preview["status"] == "eligible" and copy.read_bytes() == retained[archive]
    result, = copies.sweep(root, apply=True)
    assert result["status"] == "removed" and not copy.exists()
    assert result["sha256"] == pin(archive) and result["bytes"] == archive.stat().st_size
    assert result["files_verified"] == 2
    assert copies.sweep(root, apply=True) == []
    assert all(p.read_bytes() == data for p, data in retained.items())


@pytest.mark.parametrize("change", [
    {"synthetic": False}, {"passed": False}, {"production_approved": True}, {"passed": 1},
])
def test_pinned_manifest_still_requires_a_successful_synthetic_trial(trial, change):
    root, copy, archive, proof, sums = trial
    proof.write_text(json.dumps({**json.loads(proof.read_bytes()), **change}))
    manifest(archive, proof)
    copies.SETS[proof.parent.name] = (pin(sums), "operations/a.zip", ("case-a",))
    row, = copies.sweep(root, apply=True)
    assert row["status"] == "retained"
    assert copy.read_bytes() == archive.read_bytes()


@pytest.mark.parametrize("issue", [
    "changed", "archive", "proof", "repinned", "sums", "fresh", "tracked", "unignored",
    "copy-link", "archive-link", "parent-link", "hardlink", ".keep", ".building", "SHA256SUMS",
    "busy", "uncertain", "metadata", "mode", "nested-git", "writable-parent",
])
def test_unverifiable_copy_is_never_removed(trial, monkeypatch, issue):
    root, copy, archive, proof, sums = trial
    if issue == "changed":
        contents = copy.read_bytes()
        copy.write_bytes(contents[:-1] + bytes([contents[-1] ^ 1]))
    elif issue == "archive":
        archive.write_bytes(b"corrupt")
    elif issue in ("proof", "repinned"):
        proof.write_text('{"passed":false}')
        if issue == "repinned":
            manifest(archive, proof)
    elif issue == "sums":
        sums.write_text("")
    elif issue == "fresh":
        os.utime(copy, (time.time(), time.time()))
    elif issue == "mode":
        copy.chmod(0o644)
    elif issue == "nested-git":
        (copy.parent / ".git").mkdir()
    elif issue == "writable-parent":
        copy.parent.chmod(0o770)
    elif issue == "tracked":
        subprocess.run(["git", "-C", root, "add", "-f", copy], check=True)
    elif issue == "unignored":
        (root / ".gitignore").write_text("")
    elif issue in ("copy-link", "archive-link", "parent-link"):
        path = {"copy-link": copy, "archive-link": archive, "parent-link": copy.parent}[issue]
        path.symlink_to(path.rename(root / "elsewhere"))
    elif issue == "hardlink":
        os.link(copy, root / "other")
    elif issue in (".keep", ".building", "SHA256SUMS"):
        (copy.parent / issue).touch()
    else:
        def blocked(path):
            if issue == "busy":
                raise copies.vb.StillOpen("사용 중")
            raise ValueError("확인 불가")
        monkeypatch.setattr(copies.vb, "check_metadata" if issue == "metadata" else "idle", blocked)
    before = {p: (p.lstat().st_ino, p.read_bytes()) for p in (copy, archive, proof, sums)}
    row, = copies.sweep(root, apply=True)
    assert row["status"] == "retained"
    assert before == {p: (p.lstat().st_ino, p.read_bytes()) for p in before}


@pytest.mark.parametrize("replace", ["copy", "archive", "proof", "sums"])
def test_same_content_replaced_during_final_check_survives(trial, monkeypatch, replace):
    root, copy, archive, proof, sums = trial
    path = {"copy": copy, "archive": archive, "proof": proof, "sums": sums}[replace]
    replacement = root / "replacement"
    replacement.write_bytes(path.read_bytes())
    replacement.chmod(0o600)
    inode = replacement.stat().st_ino
    checks = 0

    def change_during_recheck(candidate):
        nonlocal checks
        if candidate == copy:
            checks += 1
            if checks == 2:
                replacement.replace(path)

    monkeypatch.setattr(copies.vb, "idle", change_during_recheck)
    row, = copies.sweep(root, apply=True)
    assert row["status"] == "retained" and path.stat().st_ino == inode
    assert copy.read_bytes() == archive.read_bytes()


@pytest.mark.parametrize("issue", ["ok", "missing", "changed", "failed", "incorrect", "modified", "keep", "busy"])
def test_feedback_dependency_also_requires_own_final_trial(trial, issue, monkeypatch):
    root, original_copy, archive, proof, sums = trial
    original_copy.unlink()
    name = "operations/offline/standard/macos-arm64.zip"
    target = proof.parent / name
    target.parent.mkdir(parents=True)
    archive.rename(target)
    case = root / "build/python-professor-check/save23"
    work = case / "deps/standard/macos-arm64.zip"
    work.parent.mkdir(parents=True)
    work.write_bytes(target.read_bytes())
    work.chmod(0o600)
    record = case / "feedback-standard-patch24.json"
    record.write_text(json.dumps(dict(synthetic=True, production_approved=False, passed=issue != "failed",
                                      edition="google" if issue=="incorrect" else "standard")))
    record.chmod(0o600)
    monkeypatch.setattr(copies, "FEEDBACK_PACKAGE", proof.parent.name)
    monkeypatch.setattr(copies, "FEEDBACK_RECEIPTS", {"standard": pin(record)})
    copies.SETS[proof.parent.name] = (pin(manifest(target, proof)), "operations/a.zip", ("case-a",))
    if issue == "missing":
        record.unlink()
    if issue == "changed":
        record.write_bytes(b"{}")
    if issue == "keep":
        (case / ".keep").touch()
    checks = []
    def probe(path):
        checks.append(path)
        if issue == "busy":
            raise copies.vb.StillOpen("busy")
        if issue == "modified" and len(checks)==2:
            record.write_bytes(b"{}")
    monkeypatch.setattr(copies.vb, "idle", probe)
    row, = copies.sweep(root, apply=True)
    assert row["status"] == ("removed" if issue == "ok" else "retained")
    assert work.exists() is (issue != "ok") and target.is_file() and proof.exists()
