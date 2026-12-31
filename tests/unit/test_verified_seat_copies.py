"""Exercise Ubuntu kit retention with tiny, synthetic copies and an isolated Git root."""
import hashlib
import json
import os
import shutil
import subprocess
import zipfile

import pytest

if os.name != "posix":
    pytest.skip("Mac build host only", allow_module_level=True)

from scripts.maintenance import verified_seat_copies as kits


def pin(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def seat(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "checkout"
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("build/\n")
    target = root / "build/seat100/kit1"
    target.mkdir(mode=0o700, parents=True)
    target.parent.chmod(0o700)
    (target / "install.sh").write_bytes(b"approved")
    (target / "install.sh").chmod(0o755)
    (target / "kit").write_bytes(b"content")
    delivery = root.parent / "output" / f"Autograde-IDE-Ubuntu-{kits.RELEASE}"
    delivery.mkdir(parents=True)
    archive = delivery / f"Autograde-Ubuntu-{kits.RELEASE}.zip"
    with zipfile.ZipFile(archive, "x") as z:
        for path in target.iterdir():
            z.write(path, archive.stem + "/" + path.name)
    (delivery / "START.html").write_text("start")
    hashes = {name: pin(delivery / name) for name in (archive.name, "START.html")}
    (delivery / "SHA256SUMS").write_text("".join(f"{v}  {k}\n" for k, v in hashes.items()))
    evidence = root / "docs/testing/assets/seat100"
    evidence.mkdir(parents=True)
    for name in ("portal", "classroom", "rebuild"):
        (evidence / f"{name}.json").write_text('{"passed": true}')
    (evidence / "delivery.json").write_text(json.dumps(dict(
        files=hashes, checksums_sha256=pin(delivery / "SHA256SUMS"))))
    sums = evidence / "SHA256SUMS"
    sums.write_text("".join(f"{pin(p)}  {p.name}\n" for p in evidence.iterdir()))
    monkeypatch.setattr(kits, "PROOF", pin(sums))
    monkeypatch.setattr(kits.builds, "idle", lambda path: None)
    return root, target, archive, evidence


def test_only_exact_copies_after_verification(seat):
    root, target, archive, evidence = seat
    original = pin(archive)
    for name in ("from-zip", "other"):
        shutil.copytree(target, target.parent / name)
    assert [r["status"] for r in kits.sweep(root)] == ["verified", "verified"]
    assert target.exists()
    rows = kits.sweep(root, True)
    assert [(r["status"], r["bytes"]) for r in rows] == [("removed", 15)] * 2
    assert not target.exists() and not (target.parent / "from-zip").exists()
    assert (target.parent / "other/kit").read_bytes() == b"content"
    assert pin(archive) == original and (evidence / "delivery.json").exists()
    assert not kits.sweep(root, True)


def test_second_runner_cannot_retire(seat):
    root, target, _, _ = seat
    with kits.builds.exclusive(target.parent), pytest.raises(BlockingIOError):
        kits.sweep(root, True)
    assert target.exists()


def test_previous_watcher_must_finish(seat, monkeypatch):
    root, target, _, _ = seat
    log = target.parent / "idle-recheck.log"
    log.touch()

    def busy(path):
        if path == log:
            raise ValueError("사용 중")

    monkeypatch.setattr(kits.builds, "idle", busy)
    with pytest.raises(ValueError, match="사용 중"):
        kits.sweep(root, True)
    assert target.exists()


@pytest.mark.parametrize("issue", ["missing", "extra", "changed", "mode", "link", "hardlink",
                                   "tracked", "keep", "building", "broken", "guide", "proof",
                                   "receipt", "busy", "uncertain", "changed_before_move"])
def test_preserve_unverified(seat, issue, monkeypatch):
    root, target, archive, evidence = seat
    entry = target / "kit"
    if issue == "missing":
        entry.unlink()
    elif issue == "extra":
        (target / "notes").write_text("student")
    elif issue == "changed":
        entry.write_bytes(b"altered")
    elif issue == "mode":
        entry.chmod(0o755)
    elif issue == "link":
        entry.rename(root / "other")
        entry.symlink_to(root / "other")
    elif issue == "hardlink":
        os.link(entry, root / "other")
    elif issue == "tracked":
        subprocess.run(["git", "-C", root, "add", "-f", entry], check=True)
    elif issue in ("keep", "building"):
        (target.parent / ("." + issue)).touch()
    elif issue == "broken":
        archive.write_bytes(b"broken")
    elif issue == "guide":
        (archive.parent / "START.html").write_text("changed")
    elif issue == "proof":
        (evidence / "SHA256SUMS").write_text("")
    elif issue == "receipt":
        (evidence / "portal.json").write_text("{}")
    elif issue == "changed_before_move":
        def change(path):
            (path / "kit").write_bytes(b"altered")
        monkeypatch.setattr(kits.builds, "check_metadata", change)
    else:
        def unavailable(path):
            raise ValueError("사용 중" if issue == "busy" else "열린 파일 확인 불가")
        monkeypatch.setattr(kits.builds, "idle", unavailable)
    row, = kits.sweep(root, True)
    assert row["status"] == "retained"
    assert (target / "install.sh").read_bytes() == b"approved"


@pytest.mark.parametrize("change", ["release", "still_open", "replaced"])
def test_only_retry_open_unchanged_copy(seat, monkeypatch, change):
    root, target, _, _ = seat
    clock = [0.0]

    def idle(path):
        if clock[0] == 0 or change == "still_open":
            raise ValueError("사용 중")

    def wait(seconds):
        clock[0] += seconds
        if change == "replaced":
            target.rename(root / "other")
            shutil.copytree(root / "other", target)

    monkeypatch.setattr(kits.builds, "idle", idle)
    monkeypatch.setattr(kits.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(kits.time, "sleep", wait)
    row, = kits.sweep(root, True, 1)
    assert clock[0] == 60
    assert row["status"] == ("removed" if change == "release" else "retained")
    assert target.exists() == (change != "release")
