"""Exercise the receipt-bearing 10.48.1 inventory in a disposable Git repository."""
import json
import os
import time

import pytest

if os.name != "posix":
    pytest.skip("Mac build host only", allow_module_level=True)

from scripts.maintenance import faculty_setup_copy as pack
from test_setup_payloads import BODY, digest, sample


@pytest.fixture
def files(sample, monkeypatch):
    setup, _ = sample
    root, trial, archive, receipt, manifest = setup
    monkeypatch.setattr(pack, "FOLDER", trial.parent.name)
    monkeypatch.setattr(pack, "TARGET", trial.name)
    monkeypatch.setattr(pack, "ARCHIVE", archive.name)
    monkeypatch.setattr(pack.vb, "ROOT", root)
    monkeypatch.setattr(pack.sys, "platform", "darwin")
    proof = json.loads(receipt.read_bytes())
    proof.update(release="10.48.1", temporary_cleanup=True, progress_through_scoring=True,
                 setup_and_installed_signature_checked=True)
    receipt.write_text(json.dumps(proof))
    with manifest.open("a") as stream:
        stream.write(f"{digest(receipt)}  {pack.RECEIPT}\n")
    when = int(time.time()) - 2 * pack.vb.AGE
    for path in (receipt, manifest):
        os.utime(path, (when, when))
    monkeypatch.setattr(pack, "PINS", dict(receipt=digest(receipt), sums=digest(manifest), entries=3,
                                          size=len(BODY), mtime=trial.stat().st_mtime_ns))
    return setup


def test_reversible_once(files):
    trial = files.trial
    retained = {p: (digest(p), p.stat().st_ino) for p in files[2:]}
    assert pack.process()["status"] == "eligible" and trial.read_bytes() == BODY
    assert pack.process("apply")["status"] == "removed" and not trial.exists()
    assert pack.process("verify")["status"] == pack.process("apply")["status"] == "packed"
    assert pack.process("restore")["status"] == "restored" and trial.read_bytes() == BODY
    ino = trial.stat().st_ino
    assert pack.process("restore")["status"] == "present"
    with pytest.raises(ValueError):
        pack.process("apply")
    assert trial.stat().st_ino == ino and trial.read_bytes() == BODY
    assert all((digest(p), p.stat().st_ino) == saved for p, saved in retained.items())


@pytest.mark.parametrize("change", ["proof", "sums", "trial", "archive", "keep", "late", "alias", "link"])
def test_preserve_on_change(files, change, monkeypatch):
    trial = files.trial
    if change == "keep":
        (trial.parent / ".keep").touch()
    elif change == "late":
        monkeypatch.setattr(pack.vb, "check_metadata", lambda path: path.write_bytes(b"edited"))
    elif change == "alias":
        trial.with_suffix(".alias").hardlink_to(trial)
    elif change == "link":
        trial.unlink()
        trial.symlink_to(files.archive)
    else:
        getattr(files, change).write_bytes(b"edited")
    with pytest.raises((ValueError, OSError)):
        pack.process("apply")
    assert trial.exists() and all(p.exists() for p in files[2:])


def test_restore_refuses_new_file(files):
    pack.process("apply")
    files.trial.write_bytes(b"local changes")
    with pytest.raises((OSError, ValueError)):
        pack.process("restore")
    assert files.trial.read_bytes() == b"local changes"
