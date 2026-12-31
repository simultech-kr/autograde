"""Disposable local Git checkouts and synthetic bytes only."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import time
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Mac staging protection", allow_module_level=True)

from scripts.maintenance import retired_trial_copies as copies


@pytest.fixture
def trial(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("/build/\n")
    key = "mac-0.5.34"
    old = copies.COPIES[key]
    data = b"Synthetic zip\n" * 530
    digest = sha256(data).hexdigest()
    base = root / copies.BASE
    source = base / old.source
    target = base / old.target
    sums = source.parent / "SHA256SUMS"
    evidence = target.parent.parent / "Python-Class-Verification.json"
    receipt = base / f".retired-trial-{key}.json"
    moment = time.time_ns() - 3 * 86400 * 10**9

    def write(path, content, mode):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        path.chmod(mode)
        os.utime(path, ns=(moment, moment))

    write(source, data, old.source_mode)
    write(target, data, old.mode)
    write(sums, f"{digest}  {source.name}\n".encode(), 0o644)
    write(evidence, json.dumps({"packages": {target.relative_to(evidence.parent).as_posix(): digest}}).encode(), 0o600)
    spec = old._replace(digest=digest, size=len(data), manifest=sha256(sums.read_bytes()).hexdigest(),
                        evidence=sha256(evidence.read_bytes()).hexdigest())
    monkeypatch.setattr(copies, "COPIES", {key: spec})
    monkeypatch.setattr(copies.vb, "idle", lambda p: None)
    monkeypatch.setattr(copies.vb, "check_metadata", lambda p: None)

    def call(**opts):
        row, = copies.sweep(root, **opts)
        return row["status"]

    return SimpleNamespace(**locals())


def test_reviewed_pairs_only():
    assert set(copies.PRACTICE) == {"rehearsal-r3", "rehearsal-r4", "rehearsal-r7", "rehearsal-r8.6",
                                    "teaching-r91", "teaching-r92", "teaching-r93", "mac-proof-93"}
    assert len(copies.COPIES) == 16
    initial = {k: v for k, v in copies.COPIES.items() if k not in copies.PRACTICE}
    assert set(initial) == {"portal-1033", "portal-1035", *(
        f"{osname}-0.5.{version}" for osname in ("mac", "linux") for version in (31, 32, 34))}
    names = set()
    for name, spec in copies.COPIES.items():
        assert spec.target not in names and spec.target not in {i.source for i in copies.COPIES.values()}
        names.add(spec.target)
        for path in (spec.source, spec.target):
            assert not Path(path).is_absolute() and ".." not in Path(path).parts
        if name in copies.PRACTICE:
            assert spec.target == name + "/0.5.34/Autograde IDE.app.zip"
            assert spec.evidence == copies.PRACTICE[name]
            folder = "mac-proof-93" if name in {"teaching-r93", "mac-proof-93"} else "0.5.34"
            assert spec.source == folder + "/Autograde IDE.app.zip"
        for pin in (spec.digest, spec.manifest, spec.evidence):
            if pin:
                assert len(bytes.fromhex(pin)) == 32
    assert sum(item.size for item in initial.values()) == 3893937805
    assert sum(copies.COPIES[key].size for key in copies.PRACTICE) == 4972844662


def test_dry_run_retire_restore_and_reuse(trial):
    t = trial
    original = t.source.stat()
    assert t.call() == "eligible"
    assert t.source.read_bytes() == t.target.read_bytes() and not t.receipt.exists()
    assert t.call(apply=True) == "removed"
    assert not t.target.exists() and t.source.read_bytes() == t.data
    marker = t.receipt.read_bytes()
    assert t.receipt.stat().st_mode & 0o777 == 0o600 and len(marker) < 4096
    assert str(t.root).encode() not in marker and t.data not in marker
    assert t.call() == t.call(apply=True) == "retired"
    assert t.call(restore=True) == "restored"
    current = t.target.stat()
    assert current.st_mtime_ns == t.moment and stat.S_IMODE(current.st_mode) == t.spec.mode
    assert current.st_nlink == 1 and current.st_ino != original.st_ino and t.target.read_bytes() == t.data
    assert t.call(restore=True) == "present" and os.path.samestat(current, t.target.stat())
    assert t.call(apply=True) == "removed" and t.receipt.read_bytes() == marker
    assert copies.vb.stamp(t.source.stat()) == copies.vb.stamp(original)


@pytest.mark.parametrize("case", [
    "same-size", "changed-source", "both-replaced", "young", "marked", "building", "tracked",
    "not-ignored", "alias", "hardlink", "source-link", "dir-link", "target-mode", "source-mode",
    "writable-parent", "tracked-manifest", "wrong-proof", "monitor-failed", "active", "tagged", "marker-link",
])
def test_unsafe_or_unknown_inputs_are_retained(trial, monkeypatch, case):
    t = trial
    changed = b"!" + t.data[1:]
    if case in ("same-size", "both-replaced"):
        t.write(t.target, changed, t.spec.mode)
    if case in ("changed-source", "both-replaced"):
        t.write(t.source, changed, t.spec.source_mode)
    if case == "young":
        t.target.touch()
    elif case in ("marked", "building"):
        (t.target.parent.parent / (".keep" if case == "marked" else ".building")).touch()
    elif case in ("tracked", "tracked-manifest"):
        subprocess.run(["git", "-C", t.root, "add", "-f", "--",
                        t.target if case == "tracked" else t.sums], check=True)
    elif case == "not-ignored":
        (t.root / ".gitignore").write_text("")
    elif case in ("alias", "source-link", "dir-link"):
        old = {"alias": t.target, "source-link": t.source, "dir-link": t.target.parent}[case]
        old.rename(t.root / "saved")
        old.symlink_to(t.root / "saved")
    elif case == "hardlink":
        os.link(t.target, t.root / "another")
    elif case == "marker-link":
        t.receipt.symlink_to(t.root / "elsewhere")
    elif case == "target-mode":
        t.target.chmod(0o644)
    elif case == "source-mode":
        t.source.chmod(0o666)
    elif case == "writable-parent":
        t.target.parent.chmod(0o777)
    elif case == "wrong-proof":
        t.write(t.evidence, b"{}", 0o600)
    elif case in ("monitor-failed", "active", "tagged"):
        def blocked(path):
            if case == "monitor-failed":
                raise OSError
            raise copies.vb.StillOpen("busy")
        monkeypatch.setattr(copies.vb, "check_metadata" if case == "tagged" else "idle", blocked)
    original = t.target.read_bytes()
    assert t.call(apply=True) == "retained"
    assert t.target.read_bytes() == original and not t.receipt.exists()


@pytest.mark.parametrize("case", ["missing", "marker-edited", "source-replaced", "new-work", "parent-changed", "keep"])
def test_restore_rejects_unrelated_or_edited_files(trial, case):
    t = trial
    assert t.call(apply=True) == "removed"
    if case == "missing":
        t.receipt.unlink()
    elif case == "marker-edited":
        data = json.loads(t.receipt.read_bytes())
        data["target"] = "other.zip"
        t.receipt.write_text(json.dumps(data))
    elif case == "source-replaced":
        t.source.rename(t.root / "retained")
        t.write(t.source, t.data, t.spec.source_mode)
    elif case == "new-work":
        t.target.write_bytes(b"new user work")
    elif case == "parent-changed":
        t.target.parent.rename(t.root / "old-folder")
        t.target.parent.mkdir()
    else:
        (t.base / ".keep").touch()
    assert t.call(restore=True) == "retained"
    if case == "new-work":
        assert t.target.read_bytes() == b"new user work"
    else:
        assert not t.target.exists()
    assert not (t.base / "other.zip").exists() and not list(t.target.parent.glob(".restore-*"))


def test_receipt_must_exist_before_removal_and_preserves_new_content(trial, monkeypatch):
    t = trial
    record = copies.qa_run._record

    def racing(parent, name, data):
        assert t.target.read_bytes() == t.data
        record(parent, name, data)
        t.target.write_bytes(b"changed in flight")

    monkeypatch.setattr(copies.qa_run, "_record", racing)
    assert t.call(apply=True) == "retained"
    assert t.receipt.exists() and t.target.read_bytes() == b"changed in flight"


def test_publish_never_replaces_file_created_during_restore(trial, monkeypatch):
    t = trial
    assert t.call(apply=True) == "removed"
    publish = os.link

    def racing(*args, **kwargs):
        t.target.write_bytes(b"new file")
        publish(*args, **kwargs)

    monkeypatch.setattr(os, "link", racing)
    assert t.call(restore=True) == "retained" and t.target.read_bytes() == b"new file"
    assert not list(t.target.parent.glob(".restore-*"))


def test_cli_cannot_supply_a_path(trial):
    for flags in (["--only", "../../alternate"], ["--apply", "--restore"], ["--dry-run", "--apply"]):
        with pytest.raises(SystemExit):
            copies.main(flags)


def test_read_back_mismatch_never_published(trial, monkeypatch):
    t = trial
    assert t.call(apply=True) == "removed"
    monkeypatch.setattr(copies, "file_digest", lambda *args: sha256(b"unexpected"))
    assert t.call(restore=True) == "retained"
    assert not t.target.exists() and not list(t.target.parent.glob(".restore-*"))
    assert t.receipt.exists() and t.source.read_bytes() == t.data


def test_skip_when_receipt_cannot_be_saved(trial, monkeypatch):
    def full(*args):
        raise OSError("disk is full")

    monkeypatch.setattr(copies.qa_run, "_record", full)
    assert trial.call(apply=True) == "retained"
    assert not trial.receipt.exists() and trial.target.read_bytes() == trial.data


@pytest.fixture
def practices(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("/build/\n")
    base = root / copies.BASE
    moment = time.time_ns() - 3 * 86400 * 10**9

    def write(path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        path.chmod(0o644)
        os.utime(path, ns=(moment, moment))

    # Two different originals share their filename. No directory inference.
    catalog = dict(copies.COPIES)
    for key in copies.PRACTICE:
        item = catalog[key]
        source, target = base / item.source, base / item.target
        content = (b"revision-93" if key in copies.REBUILT else b"revision-90") * 104
        digest = sha256(content).hexdigest()
        sums = source.with_suffix(".zip.sha256") if key in copies.REBUILT else source.parent / "SHA256SUMS"
        line = f"{digest}  {source.name}\n".encode()
        write(source, content)
        write(target, content)
        write(sums, line)
        local = line + f"{sha256(key.encode()).hexdigest()}  report.txt\n".encode()
        write(target.parent / "SHA256SUMS", local)
        catalog[key] = item._replace(size=len(content), digest=digest, manifest=sha256(line).hexdigest(),
                                     evidence=sha256(local).hexdigest())
    for folder in ("teaching-r90", "teaching-r95", "rehearsal-r8.1"):
        write(base / folder / "0.5.34/Autograde IDE.app.zip", b"unrelated")
    monkeypatch.setattr(copies, "COPIES", catalog)
    monkeypatch.setattr(copies.vb, "idle", lambda p: None)
    monkeypatch.setattr(copies.vb, "check_metadata", lambda p: None)
    return root


def test_practice_group_is_isolated_and_restorable(practices):
    root = practices
    base = root / copies.BASE
    initial = {p: p.read_bytes() for p in base.rglob("*") if p.is_file()}
    targets = {base / copies.COPIES[key].target for key in copies.PRACTICE}
    assert len(targets) == 8
    rows = copies.sweep(root, only="practice", apply=True)
    assert len(rows) == 8 and all(r["status"] == "removed" for r in rows)
    assert {r["key"] for r in rows} == set(copies.PRACTICE)
    assert all(not p.exists() if p in targets else p.read_bytes() == data for p, data in initial.items())
    once = copies.sweep(root, only="teaching-r91", restore=True)
    assert len(once) == 1 and once[0]["status"] == "restored"
    restored = copies.sweep(root, only="practice", restore=True)
    assert sum(row["status"] == "restored" for row in restored) == 7
    assert all(p.read_bytes() == data for p, data in initial.items())


@pytest.mark.parametrize("key", ["teaching-r91", "mac-proof-93"])
@pytest.mark.parametrize("case", ["target-sums", "source-sums", "after-removal", "swapped"])
def test_practice_requires_both_complete_manifests(practices, key, case):
    root = practices
    item = copies.COPIES[key]
    base = root / copies.BASE
    source, target = base / item.source, base / item.target
    own = target.parent / "SHA256SUMS"
    original = source.with_suffix(".zip.sha256") if key in copies.REBUILT else source.parent / "SHA256SUMS"
    proof = original if case == "source-sums" else own
    after = case == "after-removal"
    if after:
        assert copies.sweep(root, only=key, apply=True)[0]["status"] == "removed"
    when = proof.stat().st_mtime_ns
    if case == "swapped":
        other = base / copies.COPIES["rehearsal-r3" if key == "teaching-r91" else "teaching-r93"].target
        proof.write_bytes((other.parent / "SHA256SUMS").read_bytes())
    else:
        proof.write_bytes(proof.read_bytes() + b"\n")
    os.utime(proof, ns=(when, when))
    row, = copies.sweep(root, only=key, apply=not after, restore=after)
    assert row["status"] == "retained" and target.exists() != after


def test_initial_receipt_compatibility_and_selector(trial):
    t = trial
    item = copies.COPIES[t.key]
    # Build the original v1 record independently, including the original field names.
    data = dict(schema="synthetic-trial-copy-v1", key=t.key, original=list(copies.vb.stamp(t.source.stat())),
                parent=list(copies.vb.stamp(t.target.parent.stat())[:3]), mtime_ns=t.moment,
                source=item.source, target=item.target, digest=item.digest, size=item.size, mode=item.mode,
                source_mode=item.source_mode, manifest=item.manifest, evidence=item.evidence)
    data["fingerprint"] = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    t.write(t.receipt, (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(), 0o600)
    t.target.unlink()
    assert copies.sweep(t.root, only="practice", restore=True) == []
    assert t.call(only="initial", restore=True) == "restored" and t.target.read_bytes() == t.data
