"""Exercise only synthetic bytes in a private ignored directory."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

import pytest

if os.name != "posix":
    pytest.skip("Only supported on the packaging host", allow_module_level=True)

from scripts.maintenance import semester_staging as trial, retired_trial_copies as original


@pytest.fixture(params=["R10.19", "R10.20"])
def sample(request, tmp_path, monkeypatch):
    root = tmp_path.resolve()
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("/build/\n")
    key = request.param
    worker = trial._protocol()
    assert not set(trial.CHECKS).intersection(original.COPIES)
    item = worker.COPIES[key]
    base = root / worker.BASE
    source, target = base / item.source, base / item.target
    stamp = time.time() - 3 * 86400

    def old(path, raw):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        path.chmod(0o600)
        os.utime(path, (stamp, stamp))
        return hashlib.sha256(raw).hexdigest()

    data = b"private synthetic demo\n"
    pin = old(source, data)
    old(target, data)
    for dest in (source.parent, target.parent):
        proof = old(dest / "SHA256SUMS", f"{pin}  {target.name}\n".encode())
    live = json.dumps(dict(release=key, mac_zip_sha256=pin, scores=[80, 100, 80], production_approved=False,
                           synthetic=True, receipts_match=True, seat_clean=True, temporary_home_removed=True))
    path, _ = trial.CHECKS[key]
    monkeypatch.setitem(trial.CHECKS, key, (path, old(base / path, live.encode())))
    worker.COPIES[key] = item._replace(digest=pin, size=len(data), manifest=proof, evidence=proof)
    monkeypatch.setattr(trial, "_protocol", lambda: worker)
    return root, key, source, target, base / path


def test_round_trip(sample):
    root, key, source, target, _ = sample
    assert trial.run(root, key)["status"] == "eligible" and target.exists()
    assert trial.run(root, key, apply=True)["status"] == "removed" and not target.exists()
    assert trial.run(root, key, apply=True)["status"] == "retired"
    assert trial.run(root, key, restore=True)["status"] == "restored"
    assert target.read_bytes() == source.read_bytes() and not target.samefile(source)
    assert trial.run(root, key, restore=True)["status"] == "present"


@pytest.mark.parametrize("problem", ["proof", "tracked", "changed", "busy", "preserve", "link", "young"])
def test_hold(sample, problem):
    root, key, source, target, live = sample
    if problem == "proof":
        live.write_text("{}")
    if problem == "tracked":
        subprocess.run(["git", "-C", root, "add", "--force", target], check=True)
    if problem == "changed":
        source.write_bytes(b"x" * source.stat().st_size)
    if problem == "busy":
        (target.parent / ".in-use").touch()
    if problem == "preserve":
        (source.parent / ".preserve").touch()
    if problem == "link":
        target.unlink()
        target.symlink_to(source)
    if problem == "young":
        target.touch()
    with pytest.raises((OSError, ValueError, RuntimeError)):
        trial.run(root, key, apply=True)
    assert target.exists() and source.exists()
