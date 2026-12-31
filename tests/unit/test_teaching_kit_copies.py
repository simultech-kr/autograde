"""Exercise the R10 work-copy checks only in disposable local synthetic Git trees."""
from hashlib import sha256
import json
import os
import stat
import subprocess
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Mac teaching kit maintenance", allow_module_level=True)

from scripts.maintenance import teaching_kit_copies as kits


OLD = 1_600_000_000_000_000_000
REJECT = (ValueError, OSError)


def write(path, data, at=OLD):
    path.write_bytes(data)
    path.chmod(0o600)
    os.utime(path, ns=(at, at))
    return sha256(data).hexdigest()


@pytest.fixture
def case(tmp_path, monkeypatch, request):
    key = getattr(request, "param", "R10.3")
    root = tmp_path.resolve()
    root.chmod(0o700)
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    subprocess.run(["git", "init", "-q", root], check=True)
    write(root / ".gitignore", b"/build/\n")
    base = root / kits.copies.BASE
    home = base / ("teaching-r" + key[1:].replace(".", ""))
    delivery = home / "delivery" / key
    target = (home / "verified" if key == "R10.12" else home) / kits.NAME
    source = delivery / "instructor" / kits.NAME
    sums, proof = (delivery / "verification" / name for name in ("SHA256SUMS", "delivery.json"))
    for folder in (target.parent, source.parent, sums.parent):
        folder.mkdir(parents=True)
    receipt = base / f".teaching-kit-{key}.json"
    data = b"fixture"
    digest = write(source, data, OLD + 1_000_000)
    write(target, data)
    item = dict(audience="instructor", name=kits.NAME, size=len(data), release=key, sha256=digest, chunks=[digest])
    evidence = write(proof, json.dumps(dict(schema="autograde.delivery.v1", production_approved=False,
                                           artifacts=[item])).encode())
    pin = write(sums, f"{evidence}  delivery.json\n".encode())
    monkeypatch.setitem(kits.CHECKS, key, (OLD, OLD + 1_000_000, pin))
    monkeypatch.setattr(kits.vb, "idle", lambda _: None)
    return SimpleNamespace(root=root, base=base, source=source, target=target, receipt=receipt,
                           proof=proof, sums=sums, key=key, run=lambda **kw: kits.run(root, key, **kw))


def files(case):
    return {p: (p.read_bytes(), p.lstat().st_mode, p.lstat().st_mtime_ns)
            for p in case.base.rglob("*") if p.is_file()}


@pytest.mark.parametrize("case", list(kits.CHECKS), indirect=True)
def test_proof_and_exact_recovery(case):
    original = files(case)
    assert case.run()["status"] == "eligible"
    with pytest.raises(REJECT):
        case.run(verify=True)
    assert files(case) == original
    assert case.run(apply=True)["status"] == "removed"
    assert case.run(verify=True)["status"] == case.run(apply=True)["status"] == "retired"
    stored = files(case)
    assert stored == {**{k: v for k, v in original.items() if k != case.target}, case.receipt: stored[case.receipt]}
    assert case.run(restore=True)["status"] == "restored"
    assert not case.source.samefile(case.target)
    assert case.run(restore=True)["status"] == "present"
    assert files(case) == {**stored, case.target: original[case.target]}
    assert stat.S_IMODE(case.target.stat().st_mode) == 0o600


@pytest.mark.parametrize("fault", ["source", "target", "proof", "sums", "receipt", "tracked", "busy",
                                   "mtime", "perms", "hardlink", "symlink", "parent", ".building",
                                   ".keep", ".retain", ".preserve", ".in-use", "metadata", "race"])
def test_protection(case, fault, monkeypatch):
    if fault.startswith("."):
        write(case.target.parent / fault, b"stop")
    elif fault == "tracked":
        subprocess.run(["git", "-C", case.root, "add", "-f", case.target], check=True)
    elif fault == "mtime":
        os.utime(case.target, ns=(OLD + 1_000_000, OLD + 1_000_000))
    elif fault == "perms":
        case.source.chmod(0o644)
    elif fault == "hardlink":
        os.link(case.target, case.root / "copy")
    elif fault == "symlink":
        case.target.unlink()
        case.target.symlink_to(case.source)
    elif fault == "parent":
        before = case.source.parent
        before.rename(case.root / "copy")
        before.symlink_to(case.root / "copy")
    elif fault in ("busy", "metadata"):
        def deny(path):
            if path == case.target:
                raise ValueError
        monkeypatch.setattr(kits.vb, "idle" if fault == "busy" else "check_metadata", deny)
    elif fault == "race":
        save = kits.qa_run._record

        def changed(*args):
            save(*args)
            write(case.source.with_suffix(".zip.preserve"), b"keep")
        monkeypatch.setattr(kits.qa_run, "_record", changed)
    else:
        write(getattr(case, fault), b"changed", OLD + 1_000_000 if fault == "source" else OLD)
    before = files(case)
    with pytest.raises(REJECT):
        case.run(apply=True)
    assert all(files(case)[k] == v for k, v in before.items())
    assert case.target.exists()


@pytest.mark.parametrize("collision", ["content", "receipt", "link", "missing"])
def test_recovery_never_overwrites_or_guesses(case, collision):
    case.run(apply=True)
    if collision == "content":
        write(case.target, b"manual!")
    elif collision == "receipt":
        write(case.receipt, b"{}")
    elif collision == "link":
        case.target.symlink_to(case.source)
    else:
        case.receipt.unlink()
    before = files(case)
    with pytest.raises(REJECT):
        case.run(restore=True)
    assert files(case) == before


@pytest.mark.parametrize("flags", [["--apply"], ["--restore"], ["--case", "R10.4", "--apply"],
                                    ["--case", "R10.3", "--apply", "--verify"]])
def test_cli_rejects_bulk_or_invalid_mutations(flags):
    with pytest.raises(SystemExit) as caught:
        kits.main(flags)
    assert caught.value.code == 2
