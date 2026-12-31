"""Exercise both pre-double-install layouts using only disposable, local synthetic evidence."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

if sys.platform != "darwin":
    pytest.skip("Mac build workspace", allow_module_level=True)

from scripts.maintenance import legacy_setup_copies as app
from test_setup_payloads import BODY, digest, installer


@pytest.fixture(params=sorted(app.CASES))
def trial(request, tmp_path, monkeypatch):
    root = tmp_path.resolve() / "test"
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("build/\n")
    monkeypatch.setattr(app.vb, "ROOT", root)
    monkeypatch.setattr(app.vb, "idle", lambda p: None)
    monkeypatch.setattr(app.vb, "check_metadata", lambda p: None)
    key = request.param
    pin = dict(app.CASES[key])
    monkeypatch.setitem(app.CASES, key, pin)
    folder = root / app.setup.copies.BASE
    work, kit = folder / pin["work"], folder / pin["kit"]
    trial = work / f"Autograde-Python-Trial-{key}-arm64.pyz"
    archive = kit / f"Autograde-Python-Setup-{key}-arm64.zip"
    single = key == "10.41.2"
    receipt = kit / ("checks/setup.json" if single else "checks/setup/setup.json")
    demo = kit / "checks/demo/trial.json"
    for directory in (work, receipt.parent, demo.parent):
        directory.mkdir(parents=True, exist_ok=True)
    for directory in (root / "build").rglob("*"):
        directory.chmod(0o700)
    trial.write_bytes(BODY)
    installer(archive)
    common = dict(passed=True, synthetic=True, production_approved=False)
    demo.write_text(json.dumps(dict(common, release="R10.41", scores_after_recovery=True,
                                    temporary_directories_removed=True, scores=[60,100,60])))
    receipt.write_text(json.dumps(dict(common, release=key, setup_sha256=digest(archive),
                                       installer_sha256=digest(trial), setup_and_installed_signature_checked=True,
                                       progress_through_scoring=True, temporary_cleanup=True)))
    sums = [Path(str(p)+".sha256") for p in (trial,archive)] if single else [kit/"SHA256SUMS"]
    for index, name in enumerate(sums):
        inputs = [trial,archive]
        name.write_text("".join(f"{digest(p)}  {p.name}\n" for p in ([inputs[index]] if single else inputs)))
    for index, path in enumerate([trial,archive,receipt,demo,*sums]):
        path.chmod(0o600)
        second = int(time.time()) - 3*app.vb.AGE + index
        os.utime(path, (second,second))
    pin.update(setup=digest(receipt), demo=digest(demo), sums=tuple(map(digest,sums)),
               size=len(BODY), mtime=trial.stat().st_mtime_ns)
    return key, trial, archive, demo


def test_restore_preserves_recreated_copy(trial):
    key, target, archive, _ = trial
    original = digest(archive)
    assert app.process(key)["status"] == "eligible" and target.read_bytes() == BODY
    assert app.process(key, "apply")["status"] == "removed"
    assert app.process(key, "verify")["status"] == "packed" and not target.exists()
    assert app.process(key, "restore")["status"] == "restored"
    assert target.read_bytes() == BODY and digest(archive) == original
    with pytest.raises(ValueError):
        app.process(key, "apply")
    assert target.read_bytes() == BODY


@pytest.mark.parametrize("problem", ["keep", "different_zip", "different_record", "link", "busy", "changed"])
def test_ineligible_copy_stays(trial, monkeypatch, problem):
    key, target, archive, demo = trial
    if problem == "keep":
        (archive.parent / ".preserve").touch()
    elif problem == "different_zip":
        archive.write_bytes(b"new")
    elif problem == "different_record":
        demo.write_bytes(b"new")
    elif problem == "link":
        (target.parent / "second").hardlink_to(target)
    elif problem == "busy":
        def busy(path):
            raise RuntimeError("busy")
        monkeypatch.setattr(app.vb, "idle", busy)
    else:
        target.write_bytes(b"new")
    with pytest.raises((ValueError, RuntimeError, OSError)):
        app.process(key, "apply")
    assert target.read_bytes() == (b"new" if problem == "changed" else BODY)
