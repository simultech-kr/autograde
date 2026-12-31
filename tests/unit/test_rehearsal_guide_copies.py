"""Only synthetic rehearsal packages and receipts in a private throwaway Git tree."""
from hashlib import sha256
from io import BytesIO
import json
import os
import stat
import subprocess
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

if os.name != "posix":
    pytest.skip("Mac rehearsal guide maintenance", allow_module_level=True)

from scripts.maintenance import rehearsal_guide_copies as guide


OLD = 1_600_000_000
KEY = "R3"
REJECT = (ValueError, OSError)


def write(path, data):
    path.write_bytes(data)
    path.chmod(0o600)
    os.utime(path, (OLD, OLD))
    return sha256(data).hexdigest()


def package(path, files):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, body in files.items():
            entry = ZipInfo(guide.GUIDE + "/" + name)
            entry.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(entry, body)
    return write(path, data.getvalue())


@pytest.fixture
def case(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    root.chmod(0o700)
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    subprocess.run(["git", "init", "-q", root], check=True)
    write(root / ".gitignore", b"/build/\n")
    base = root / guide.copies.BASE
    home = base / "rehearsal-r3/0.5.34"
    teacher, review = home / "teacher", home / "guide" / guide.GUIDE
    for directory in (teacher, review, home / "qa"):
        directory.mkdir(parents=True)
    source, target = teacher / guide.NAME, review / guide.NAME
    lesson, kit = review / "lesson.txt", teacher / guide.KIT
    trial, proof = home / "qa/teacher-trial.json", review / "SHA256SUMS"
    sums, dist = home / "SHA256SUMS", home / "DISTRIBUTION-SHA256SUMS"
    presenter = home / "Autograde-Python-Presenter-0.5.34-R3.zip"
    payload = b"synthetic test ZIP"
    digest = write(source, payload)
    write(target, payload)
    os.utime(target, ns=(guide.MOMENT, guide.MOMENT))
    kit_pin = write(kit, b"kit")
    evidence = {"kit_sha256": kit_pin, "kit_members_verified": 10,
                "kit": {"fresh_install": True, "backup_and_restore": True,
                        "guided_browser_grading": [60, 100], "previous_best": 60}}
    trial_pin = write(trial, json.dumps(evidence).encode())
    original = write(sums, (f"{digest}  teacher/{source.name}\n{kit_pin}  teacher/{kit.name}\n"
                            f"{trial_pin}  qa/teacher-trial.json\n").encode())
    extra = write(lesson, b"lesson")
    review_pin = write(proof, f"{digest}  {target.name}\n{extra}  {lesson.name}\n".encode())
    presenter_pin = package(presenter, {p.name: p.read_bytes() for p in review.iterdir()})
    dist_pin = write(dist, f"{presenter_pin}  {presenter.name}\n".encode())
    for folder in (root / "build", base, home.parent, home, teacher, review.parent, review, trial.parent):
        folder.chmod(0o700)
        os.utime(folder, (OLD, OLD))
    monkeypatch.setattr(guide, "CHECKS", {KEY: (len(payload), digest, original, review_pin, dist_pin, trial_pin)})
    monkeypatch.setattr(guide.vb, "idle", lambda path: None)
    return SimpleNamespace(root=root, source=source, target=target, kit=kit, lesson=lesson, sums=sums, dist=dist,
                           presenter=presenter, proof=proof, trial=trial, receipt=base / ".rehearsal-guide-R3.json")


def files(case):
    return {p: (p.is_symlink(), p.read_bytes()) for p in (case.root / "build").rglob("*") if p.is_file()}


def test_read_only_then_retire_repeat_and_restore(case):
    original = files(case)
    assert guide.run(case.root, KEY, verify=True)["status"] == "present"
    assert guide.run(case.root, KEY)["status"] == "eligible"
    assert files(case) == original
    assert guide.run(case.root, KEY, apply=True)["status"] == "removed"
    assert not case.target.exists() and stat.S_IMODE(case.receipt.stat().st_mode) == 0o600
    assert json.loads(case.receipt.read_bytes())["mtime_ns"] == guide.MOMENT
    saved = files(case)
    assert saved == {**{p: value for p, value in original.items() if p != case.target}, case.receipt: saved[case.receipt]}
    for kwargs in ({}, {"verify": True}, {"apply": True}):
        assert guide.run(case.root, KEY, **kwargs)["status"] == "retired"
    assert files(case) == saved
    assert guide.run(case.root, KEY, restore=True)["status"] == "restored"
    assert not case.target.samefile(case.source)
    assert case.target.stat().st_mtime_ns == guide.MOMENT and stat.S_IMODE(case.target.stat().st_mode) == 0o600
    assert guide.run(case.root, KEY, restore=True)["status"] == "present"
    assert files(case) == {**saved, case.target: original[case.target]}


@pytest.mark.parametrize("fault", ["target", "source", "kit", "proof", "dist", "sums", "trial", "lesson",
                                   "presenter", "extra", "busy", "tracked", "hardlink", "symlink", "recent",
                                   ".in-use", ".keep", ".building", ".preserve", ".retain", "keep-source", "parent"])
def test_protected_or_changed(case, fault, monkeypatch):
    if fault.startswith("."):
        write(case.source.parent / fault, b"keep")
    elif fault == "keep-source":
        write(case.source.with_suffix(".zip.keep"), b"keep")
    elif fault == "extra":
        write(case.target.parent / "unknown", b"x")
    elif fault == "busy":
        def idle(path):
            if path == case.target:
                raise guide.vb.StillOpen("open")
        monkeypatch.setattr(guide.vb, "idle", idle)
    elif fault == "tracked":
        subprocess.run(["git", "-C", case.root, "add", "-f", "--", case.target], check=True)
    elif fault in ("hardlink", "symlink"):
        case.target.unlink()
        if fault == "hardlink":
            os.link(case.source, case.target)
        else:
            case.target.symlink_to(case.source)
    elif fault == "recent":
        case.target.touch()
    elif fault == "parent":
        real = case.target.parent.rename(case.target.parent.with_name("other"))
        case.target.parent.symlink_to(real)
    else:
        path = getattr(case, fault)
        write(path, b"x" * path.stat().st_size)
        if fault == "target":
            os.utime(path, ns=(guide.MOMENT, guide.MOMENT))
    before = files(case)
    with pytest.raises(REJECT):
        guide.run(case.root, KEY, apply=True)
    assert files(case) == before and not case.receipt.exists()


def test_presenter_entries_checked_even_when_container_digest_matches(case, monkeypatch):
    entries = {p.name: p.read_bytes() for p in case.target.parent.iterdir()}
    entries[case.target.name] = b"unexpected bytes"
    digest = package(case.presenter, entries)
    dist = write(case.dist, f"{digest}  {case.presenter.name}\n".encode())
    pins = guide.CHECKS[KEY]
    monkeypatch.setitem(guide.CHECKS, KEY, (*pins[:4], dist, pins[-1]))
    with pytest.raises(REJECT):
        guide.run(case.root, KEY, apply=True)
    assert case.target.exists() and not case.receipt.exists()


@pytest.mark.parametrize("fault", ["missing-record", "damaged-record", "source", "presenter", "occupied"])
def test_restore_requires_matching_original_receipt_and_vacancy(case, fault):
    guide.run(case.root, KEY, apply=True)
    if fault == "missing-record":
        case.receipt.unlink()
    elif fault == "damaged-record":
        write(case.receipt, b"{}")
    elif fault == "occupied":
        write(case.target, b"unrelated")
    else:
        write(getattr(case, fault), b"changed")
    before = files(case)
    with pytest.raises(REJECT):
        guide.run(case.root, KEY, restore=True)
    assert files(case) == before


@pytest.mark.parametrize("restore", [True, False])
def test_replacement_after_compare_is_never_removed_or_overwritten(case, monkeypatch, restore):
    if restore:
        guide.run(case.root, KEY, apply=True)
    compare = guide.copies._compare

    def replace(*args, **kwargs):
        compare(*args, **kwargs)
        path = case.target.with_name("replacement")
        write(path, b"other" if restore else case.target.read_bytes())
        os.utime(path, ns=(guide.MOMENT, guide.MOMENT))
        path.replace(case.target)

    monkeypatch.setattr(guide.copies, "_compare", replace)
    with pytest.raises(REJECT):
        guide.run(case.root, KEY, apply=not restore, restore=restore)
    assert case.target.read_bytes() == (b"other" if restore else case.source.read_bytes())
    assert not list(case.target.parent.glob(".restore-*"))


@pytest.mark.parametrize("flags", [["--apply"], ["--restore"], ["--case", "R5"], ["--case", "R3", "--apply", "--verify"]])
def test_cli_scope(flags):
    with pytest.raises(SystemExit) as exit_code:
        guide.main(flags)
    assert exit_code.value.code == 2

