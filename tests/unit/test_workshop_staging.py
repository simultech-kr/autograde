"""Exercise the four reviewed workshop copies in isolated, synthetic Git trees."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Mac workshop packaging", allow_module_level=True)

from scripts.maintenance import retired_trial_copies as prior, workshop_staging as kit


KEYS = ("rehearsal-r8.1", "seat-r8.3", "teaching-r90", "teaching-r95")


def test_catalog_is_private_and_has_only_the_reviewed_targets():
    previous = prior.COPIES.copy()
    worker = kit._protocol()
    assert worker is not prior and set(kit.CHECKS) == set(worker.COPIES) == set(KEYS)
    assert not set(KEYS).intersection(previous) and prior.COPIES == previous
    assert set(worker.REBUILT).intersection(KEYS) == {"teaching-r95"}
    assert len({item.target for item in worker.COPIES.values()}) == len(KEYS)
    originals = {"rehearsal-r8.1": "mac-0.5.34", "seat-r8.3": "linux-0.5.34",
                 "teaching-r90": "mac-0.5.34", "teaching-r95": "teaching-r93"}
    for key, item in worker.COPIES.items():
        assert item.target not in {row.source for row in worker.COPIES.values()}
        original = previous[originals[key]]
        assert (item.source, item.digest, item.manifest) == (original.source, original.digest, original.manifest)
        folder = "linux-0.5.34" if key == "seat-r8.3" else "0.5.34"
        assert Path(item.target) == Path(key, folder, Path(original.source).name)
        assert item.digest and item.evidence and item.manifest


@pytest.fixture(params=KEYS)
def example(tmp_path, request, monkeypatch):
    root, key = tmp_path.resolve(), request.param
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("/build/\n")
    worker = kit._protocol()
    item = worker.COPIES[key]
    base = root / worker.BASE
    source, target = base / item.source, base / item.target
    assert all(path.resolve().is_relative_to(root) for path in (base, source, target))
    sums = source.with_suffix(".zip.sha256") if key == "teaching-r95" else source.parent / "SHA256SUMS"
    evidence, extra = target.parent / "SHA256SUMS", target.parent / "workshop.html"
    stamp = time.time() - 3 * 86400

    def write(path, raw, mode=0o644):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(raw)
        path.chmod(mode)
        os.utime(path, (stamp, stamp))
        return sha256(raw).hexdigest()

    payload = b"synthetic archive " + key.encode()
    pin = write(source, payload, item.source_mode)
    write(target, payload, item.mode)
    line = f"{pin}  {source.name}\n"
    original = write(sums, line.encode())
    proof = write(evidence, (line + f"{write(extra, b'lesson')}  {extra.name}\n").encode())
    worker.COPIES[key] = item._replace(digest=pin, manifest=original, evidence=proof, size=len(payload))
    monkeypatch.setattr(kit, "_protocol", lambda: worker)
    monkeypatch.setattr(worker.vb, "idle", lambda path: None)
    return SimpleNamespace(root=root, key=key, worker=worker, source=source, target=target, sums=sums,
                           extra=extra, evidence=evidence, receipt=base / f".retired-trial-{key}.json")


def test_preview_retire_restore_and_repeat(example):
    case = example
    retained = {p: p.read_bytes() for p in (case.source, case.sums, case.extra, case.evidence)}
    result = kit.run(case.root, case.key)
    assert result["status"] == "eligible" and case.target.exists() and not case.receipt.exists()
    result = kit.run(case.root, case.key, apply=True)
    assert result["status"] == "removed" and result["checked_entries"] == 2 and not case.target.exists()
    receipt = case.receipt.read_bytes()
    assert kit.run(case.root, case.key, apply=True)["status"] == "retired"
    assert kit.run(case.root, case.key, restore=True)["status"] == "restored"
    assert case.source.read_bytes() == case.target.read_bytes() and not case.source.samefile(case.target)
    assert kit.run(case.root, case.key, restore=True)["status"] == "present"
    assert all(p.read_bytes() == raw for p, raw in retained.items()) and case.receipt.read_bytes() == receipt


@pytest.mark.parametrize("problem", ["source", "sums", "target", "evidence", "extra", "young", "alias", "hardlink",
                                     "tracked", "in-use", "preserve", "building", "open", "conflicting-options"])
def test_unverified_or_protected_files_are_untouched(example, problem, monkeypatch):
    case = example
    if problem in {"source", "sums", "target", "evidence", "extra"}:
        path = getattr(case, problem)
        stamp = path.stat().st_mtime_ns
        path.write_bytes(b"x" * path.stat().st_size)
        os.utime(path, ns=(stamp, stamp))
    elif problem == "young":
        case.target.touch()
    elif problem in {"alias", "hardlink"}:
        case.target.unlink()
        if problem == "alias":
            case.target.symlink_to(case.source)
        else:
            os.link(case.source, case.target)
    elif problem == "tracked":
        subprocess.run(["git", "-C", case.root, "add", "--force", case.target], check=True)
    elif problem in {"in-use", "building"}:
        (case.target.parent / ("." + problem)).touch()
    elif problem == "preserve":
        (case.source.parent / ".preserve").touch()
    elif problem == "open":
        def busy(_):
            raise ValueError("사용 중")
        monkeypatch.setattr(case.worker.vb, "idle", busy)
    before = {p: p.read_bytes() for p in (case.source, case.sums, case.target, case.extra, case.evidence)}
    with pytest.raises((ValueError, RuntimeError, OSError)):
        kit.run(case.root, case.key, apply=True, restore=problem == "conflicting-options")
    assert all(p.read_bytes() == raw for p, raw in before.items()) and not case.receipt.exists()


def test_restore_refuses_changed_workshop_material(example):
    case = example
    assert kit.run(case.root, case.key, apply=True)["status"] == "removed"
    case.extra.write_bytes(b"edited")
    with pytest.raises((ValueError, RuntimeError, OSError)):
        kit.run(case.root, case.key, restore=True)
    assert not case.target.exists() and case.extra.read_bytes() == b"edited" and case.source.exists()
