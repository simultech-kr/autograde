"""Only synthetic, ignored, private rehearsal files can be retired and restored."""
from hashlib import sha256
import os
import subprocess

import pytest

if os.name != "posix":
    pytest.skip("Mac maintenance", allow_module_level=True)

from scripts.maintenance import class_check_copies as cleanup


@pytest.fixture
def case(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    root.chmod(0o700)
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("/build/\n")
    base = root / cleanup.copies.BASE
    target, source = base / "run/copy.zip", base / "release/demo/copy.zip"
    sums = base / "release/SHA256SUMS"
    old = 1_600_000_000_000_000_000
    content = b"demo fixture"
    digest = sha256(content).hexdigest()
    for path in (source, target, sums):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if path != sums else f"{digest}  demo/copy.zip\n".encode())
        path.chmod(0o600)
        os.utime(path, ns=(old, old))
    entry = dict(source="release/demo/copy.zip", target="run/copy.zip", manifest="release/SHA256SUMS",
                 digest=digest, size=len(content), original_ns=old, copy_ns=old,
                 manifest_pin=sha256(sums.read_bytes()).hexdigest())
    monkeypatch.setattr(cleanup, "CHECKS", {"sample": entry})
    monkeypatch.setattr(cleanup.vb, "_open_names", lambda _: set())
    return root, target, source, sums


def test_copy_cycle(case):
    root, target, source, sums = case
    saved = target.read_bytes()
    stamp = target.stat().st_mtime_ns
    assert cleanup.run(root, "sample")["status"] == "eligible"
    assert cleanup.run(root, "sample", "apply")["status"] == "removed"
    assert not target.exists() and sums.is_file() and source.read_bytes() == saved
    assert cleanup.run(root, "sample", "verify")["status"] == "retired"
    assert cleanup.run(root, "sample", "restore")["status"] == "restored"
    assert target.read_bytes() == saved and target.stat().st_mtime_ns == stamp
    assert cleanup.run(root, "sample", "restore")["status"] == "present"
    target.write_bytes(b"do not overwrite")
    with pytest.raises(ValueError):
        cleanup.run(root, "sample", "restore")
    assert target.read_bytes() == b"do not overwrite"


@pytest.mark.parametrize("problem", ["manifest", "target", "source", "marked", "open", "tracked", "linked", "race"])
def test_protect_work_in_progress(case, problem, monkeypatch):
    root, target, source, sums = case
    if problem in ("manifest", "target", "source"):
        path = dict(manifest=sums, target=target, source=source)[problem]
        stamp = path.stat().st_mtime_ns
        path.write_bytes(b"x" * path.stat().st_size)
        os.utime(path, ns=(stamp, stamp))
    elif problem == "marked":
        (target.parent / ".in-use").touch()
    elif problem in ("open", "race"):
        responses = iter([set(), set(), {b"/run/copy.zip"}] if problem == "race" else [{b"/run/copy.zip"}])
        monkeypatch.setattr(cleanup.vb, "_open_names", lambda _: next(responses))
    elif problem == "tracked":
        subprocess.run(["git", "-C", root, "add", "-f", "--", target], check=True)
    elif problem == "linked":
        os.link(target, root / "other")
    before = target.read_bytes()
    with pytest.raises(ValueError):
        cleanup.run(root, "sample", "apply")
    assert target.read_bytes() == before and source.is_file()


def test_only_known_working_files():
    records = cleanup.CHECKS.values()
    assert len(records) == len({rec["target"] for rec in records}) == 53
    assert not {rec["source"] for rec in records}.intersection(rec["target"] for rec in records)
    assert sum(rec["size"] for rec in records) == 202266898
    assert all("first/" not in rec["target"] and ".." not in rec["target"] for rec in records)
