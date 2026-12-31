"""The same request can consume completed receipts, never a partially retired tree."""
from hashlib import sha256
import json
import os

import pytest

if os.name != "posix":
    pytest.skip("POSIX storage checks", allow_module_level=True)

from test_ubuntu_seat_update import report, trial


def _proof(root, count, **fields):
    result = dict(temporary_file_bytes=count, passed=True, production_approved=False, **fields)
    (root / "verified.json").write_bytes(trial.vm.encode(result))
    (root / "summary.json").write_bytes(trial.vm.encode(dict(result, scratch_removed=True)))


def _inputs(media, edition):
    return {"old.zip": trial.INSTALLERS[edition, 1], "new.zip": trial.INSTALLERS[edition, 2]}


def _finish(media, both, node, folder, *, separate=True):
    assert both == "both"
    folder.mkdir()
    links = {}
    disk = (16 << 30) + 600
    for edition in trial.EDITIONS:
        root = folder / edition
        (root / "vm").mkdir(parents=True)
        row = report(edition)
        if separate and edition == "google":
            row["guest"]["boot_id"] = "ac350000-1234-4234-a345-012345678902"
        raw = trial.vm.encode(trial.vm.receipt(_inputs(media, edition), row))
        (root / "update.json").write_bytes(raw)
        links[edition] = sha256(raw).hexdigest()
        _proof(root / "vm", disk, receipt_sha256=links[edition])
    _proof(folder, disk * 3, synthetic=True, disks_removed=True, receipts=links, preparation_bytes=640)


@pytest.fixture
def args(tmp_path, monkeypatch):
    location = tmp_path.resolve()
    node = location / "node"
    node.write_bytes(b"pinned node test archive")
    monkeypatch.setattr(trial, "NODE_PIN", sha256(node.read_bytes()).hexdigest())
    monkeypatch.setattr(trial, "manifest", _inputs)
    monkeypatch.setattr(trial.vm, "manifest", _inputs)
    monkeypatch.setattr(trial.vm, "run", lambda *_: pytest.fail("unnecessary VM build"))
    return location / "media", location / "pair", node


def test_success_is_read_only_on_second_request(args, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(trial.vm, "run", _finish)
        first = trial.ensure_pair(*args)
    assert first["reused"] is False and first["scratch_removed"]
    assert trial.ensure_pair(*args) == dict(first, reused=True)
    args[2].write_bytes(b"different")
    with pytest.raises(ValueError):
        trial.ensure_pair(*args)


@pytest.mark.parametrize("scenario", ["partial", "busy", "extra", "same-boot", "changed", "alias",
                                      "wrong-size", "clone-busy", "source-file"])
def test_never_rebuild_or_delete_on_uncertain_output(args, scenario):
    media, folder, node = args
    _finish(media, "both", node, folder, separate=scenario != "same-boot")
    if scenario == "partial":
        (folder / "standard/update.json").unlink()
    if scenario in ("busy", "clone-busy", "wrong-size"):
        home = folder / "google/vm" if scenario == "clone-busy" else folder
        record = home / "summary.json"
        if scenario == "wrong-size":
            record.write_bytes(record.read_bytes().replace(b'"preparation_bytes": 640', b'"preparation_bytes": 641'))
        else:
            record.write_bytes(record.read_bytes().replace(b'"scratch_removed": true', b'"scratch_removed": false'))
    if scenario == "extra":
        (folder / "work-leftover").mkdir()
    if scenario == "source-file":
        (folder / "standard/vm/root.img").write_bytes(b"do not remove")
    if scenario == "changed":
        path = folder / "google/update.json"
        path.write_bytes(path.read_bytes().replace(b'"passed": true', b'"passed": false'))
    if scenario == "alias":
        link = folder.parent / "alias"
        link.symlink_to(folder, target_is_directory=True)
        folder = link

    def snapshot():
        return [(p, p.stat().st_ino, p.read_bytes() if p.is_file() else None) for p in sorted(folder.rglob("*"))]

    before = snapshot()
    with pytest.raises(ValueError):
        trial.ensure_pair(media, folder, node)
    assert snapshot() == before


def test_only_original_small_builder_inputs_may_remain_when_docker_is_busy(args):
    media, folder, node = args
    _finish(media, "both", node, folder)
    base = folder / "work-00abcdef/base"
    empty = base / "autograde-classroom.A01Bc2"
    empty.mkdir(parents=True)
    for name in trial.vm.plan.BASE_FILES:
        target = base / name
        target.parent.mkdir(exist_ok=True)
        if name == "path":
            raw = (str(empty) + "\n").encode()
        elif target.name == "ag-trial":
            raw = trial.vm.arm.run.GUEST.encode()
        else:
            raw = (trial.HERE.parent / name).read_bytes()
            if target.name == "assemble":
                raw = raw.replace(b"truncate -s 10G root.img", b"truncate -s 16G root.img")
        target.write_bytes(raw)
    record = json.loads((folder / "verified.json").read_bytes())
    record.update(preparation_bytes=sum(p.stat().st_size for p in base.rglob("*") if p.is_file()))
    (folder / "verified.json").write_bytes(trial.vm.encode(record))
    (folder / "summary.json").write_bytes(
        trial.vm.encode(dict(record, busy_scratch=True, scratch_removed=False)))
    result = trial.ensure_pair(*args)
    assert result["reused"] and result["disks_removed"] and not result["scratch_removed"]
    leftover = empty / "root.img"
    leftover.write_bytes(b"still in use")
    with pytest.raises(ValueError):
        trial.ensure_pair(*args)
    assert leftover.read_bytes() == b"still in use"
    leftover.unlink()
    script = base / "classroom_vm/assemble"
    script.write_bytes(b"#" * script.stat().st_size)
    with pytest.raises(ValueError):
        trial.verify_pair(media, folder, portable=True)
    base.parent.rename(folder.parent / "not-in-export")
    with pytest.raises(ValueError):
        trial.ensure_pair(*args)
    assert not trial.verify_pair(media, folder, portable=True)["scratch_removed"]
