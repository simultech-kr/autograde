"""Use small synthetic files only. Keep earlier QA commands' target lists immutable."""
from hashlib import sha256
import os
import subprocess
import time

import pytest

if os.name != "posix":
    pytest.skip("Mac review copies", allow_module_level=True)

from scripts.maintenance import institution_staging as review, retired_trial_copies as previous


@pytest.fixture(params=list(review.CHECKS))
def staged(tmp_path, request, monkeypatch):
    root, key = tmp_path.resolve(), request.param
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("/build/\n")
    worker = review._protocol()
    item = worker.COPIES[key]
    assert item.source == previous.COPIES["mac-0.5.34"].source == "0.5.34/Autograde IDE.app.zip"
    assert item.target == f"institution-{key.lower()}/verified/{item.source}"
    assert not set(review.CHECKS) & previous.COPIES.keys()
    base = root / worker.BASE
    source, target = base / item.source, base / item.target
    other = target.parent / "Python-Demo.html"
    stamp = time.time() - 3 * 86400

    def create(path, body):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(body)
        path.chmod(0o644)
        os.utime(path, (stamp, stamp))
        return sha256(body).hexdigest()

    data = b"synthetic-zip"
    digest = create(source, data)
    create(target, data)
    line = f"{digest}  {source.name}\n"
    manifest = create(source.parent / "SHA256SUMS", line.encode())
    line += f"{create(other, b'example')}  {other.name}\n"
    evidence = create(target.parent / "SHA256SUMS", line.encode())
    worker.COPIES[key] = item._replace(digest=digest, size=len(data), manifest=manifest, evidence=evidence)
    monkeypatch.setattr(review, "_protocol", lambda: worker)
    return root, key, source, target, other


def test_replay_with_retained_original(staged):
    root, key, source, target, other = staged
    assert review.run(root, key)["status"] == "eligible" and target.exists()
    result = review.run(root, key, apply=True)
    assert result["checked_entries"] == 2 and result["status"] == "removed"
    assert not target.exists() and source.is_file() and other.read_bytes() == b"example"
    assert review.run(root, key, apply=True)["status"] == "retired"
    assert review.run(root, key, restore=True)["status"] == "restored"
    assert target.read_bytes() == source.read_bytes() and not target.samefile(source)
    assert review.run(root, key, restore=True)["status"] == "present"


@pytest.mark.parametrize("change", ["other", "manifest", "changed", "young", "alias", "busy", "tracked", "preserve"])
def test_hold_copy_on_any_difference(staged, change):
    root, key, source, target, other = staged
    if change == "other":
        other.write_bytes(b"updated")
    if change == "manifest":
        (target.parent / "SHA256SUMS").write_text("")
    if change == "changed":
        source.write_bytes(b"updated")
    if change == "young":
        target.touch()
    if change == "alias":
        target.unlink()
        target.symlink_to(source)
    if change == "busy":
        (target.parent.parent / ".in-use").touch()
    if change == "tracked":
        subprocess.run(["git", "-C", root, "add", "-f", target], check=True)
    if change == "preserve":
        (source.parent / ".preserve").touch()
    with pytest.raises((OSError, ValueError, RuntimeError)):
        review.run(root, key, apply=True)
    assert target.exists() and source.exists() and other.exists()
