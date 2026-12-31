"""Exercise the ARM64 connection update verifier and scratch lifecycle without large images."""
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu trial storage uses POSIX file identities", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_ubuntu_connection_update as runner
    import connection_update_payload as source
    import check_ubuntu_seat_update as prior
finally:
    sys.path[:] = saved

PINS = {"input.tar": "a" * 64}
SIZE = (16 << 30) + 12345
BLANK = "c" * 64


def report(edition):
    data = source.reference(edition)
    data.pop("retained_empty_directories")
    data.update(platform="ubuntu", scratch_removed=True, bytes=12345,
                guest=dict(ubuntu="24.04", architecture="aarch64", python="3.12.3", node="v26.15.1",
                           boot_id="ac350000-1234-4234-a345-01234567890" + ("1" if edition == "standard" else "2"),
                           network_interfaces=["lo"], containers_remaining=0, checker_sha256=source.CHECKER),
                interruption=dict(after_source_move=True, recovered="previous-restored", repeat_no_pending=True,
                                  same_runtime=True, data_config_unchanged=True, restore_rehearsal=True,
                                  submission_receipts=4, report_revisions=2))
    data["routes"].append(deepcopy(data["routes"][0]))
    return data


@pytest.mark.parametrize("edition", runner.EDITIONS)
def test_loader_and_previous_edition_stay_independent(edition):
    data = report(edition)
    runner.validate(data, edition)
    with pytest.raises(ValueError):
        prior.validate(data, edition)
    assert data == report(edition)
    for text in (source.guest(), source.lesson()):
        compile(text, "trial", "exec")
        assert b"connection_release" in text and b"seat_release" not in text
    assert source.kit.PIN.encode() in source.guest()
    assert b"installed_google_connection" in source.lesson()
    assert source.helpers()["connection_update_ide.py"]


@pytest.mark.parametrize("field,value", [
    ("ide_access_refused_after_rollback", False), ("ide_refresh_refused_after_rollback", False),
    ("pending_approval_refused_after_rollback", False), ("unused_claim_refused_after_rollback", False),
    ("previous_student_cookies_rejected", False), ("current", [100, 100]), ("previous_best", [60, 100]),
    ("google_available", False), ("production_approved", True), ("private_column_hidden", False),
])
def test_missing_class_or_rollback_guarantee_rejected(field, value):
    data = report("google")
    assert data[field] != value
    data[field] = value
    with pytest.raises(ValueError):
        runner.validate(data, "google")


def make_receipt(root, edition, same=False):
    folder = root / edition
    folder.mkdir(mode=0o700)
    row = report(edition)
    if same:
        row["guest"]["boot_id"] = report("standard")["guest"]["boot_id"]
    record = dict(temporary_file_bytes=SIZE, receipt=runner.vm.receipt(PINS, row),
                  passed=True, synthetic=True, production_approved=False)
    encode = runner.stable_run._encoded
    (folder / "verified.json").write_bytes(encode(record))
    (folder / "summary.json").write_bytes(encode(dict(record, scratch_removed=True)))


def test_pair_is_portable_and_fails_closed_on_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "manifest", lambda *_: PINS)
    root = tmp_path.resolve()
    for edition in runner.EDITIONS:
        make_receipt(root, edition)
    expected = runner.summary(runner.pair(None, root), SIZE)
    (root / "result.json").write_bytes(runner.vm.encode(expected))
    assert runner.verify(None, root) == expected
    assert expected["temporary_file_bytes"] == SIZE * 3
    path = root / "google/summary.json"
    valid = path.read_bytes()
    for invalid in (valid + b" ", valid.replace(b"true", b"false", 1)):
        path.write_bytes(invalid)
        with pytest.raises(ValueError):
            runner.verify(None, root)
    path.write_bytes(valid)
    with pytest.raises(ValueError):
        runner.record(root / "standard", "standard", {"input.tar": "b" * 64})
    extra = root / "google/keep"
    extra.write_bytes(b"keep")
    with pytest.raises(ValueError):
        runner.verify(None, root)
    assert extra.read_bytes() == b"keep"


def test_different_boot_required(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "manifest", lambda *_: PINS)
    for edition in runner.EDITIONS:
        make_receipt(tmp_path.resolve(), edition, same=True)
    with pytest.raises(ValueError):
        runner.pair(None, tmp_path.resolve())


def test_retry_keeps_diagnostics_until_success_then_reuses(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media, output = root / "media", root / "work"
    for p in (media, output):
        p.mkdir(mode=0o700)
    monkeypatch.setattr(runner, "manifest", lambda *_: PINS)
    monkeypatch.setattr(runner.vm.plan, "inventory", lambda p: {})
    monkeypatch.setattr(runner.stable_run.verified_builds, "wait_idle", lambda p: None)
    monkeypatch.setattr(runner.stable_run.verified_builds, "idle", lambda p: None)
    monkeypatch.setattr(runner.vm.arm, "_image_identity", lambda *_: (0, 0, SIZE))
    monkeypatch.setattr(runner.vm, "recover", lambda *args: report("standard"))
    opened = []

    def boot(base, home, *_):
        opened.append(home)
        home.mkdir(mode=0o700)
        (home / "guest.log").write_bytes(b"diagnostic")
        if len(opened) == 1:
            raise RuntimeError("interrupted")
        assert (opened[0] / "guest.log").read_bytes() == b"diagnostic"
        (home / "report.raw").touch()
        (home / "input.tar").touch()
        return report("standard"), {"input.tar": (0, 0, SIZE)}

    monkeypatch.setattr(runner.vm, "boot", boot)
    with pytest.raises(RuntimeError, match="interrupted"):
        runner.execute(media, output, "standard", BLANK, {})
    with pytest.raises(ValueError):
        runner.execute(media, output, "standard", "e" * 64, {})
    assert len(opened) == 1
    result = runner.execute(media, output, "standard", BLANK, {})
    assert len(opened) == 2 and all(not p.exists() for p in opened)
    assert runner.execute(media, output, "standard", BLANK, {}) == result
    assert len(opened) == 2 and set(os.listdir(output / "standard")) == runner.RECORDS


def test_base_identity_must_match_before_guest_boot(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media, out = root / "kits", root / "output"
    media.mkdir()
    out.mkdir(mode=0o700)
    disk = out / "prep/base/image"
    before = ({disk: (1, 1, 1)}, 1)
    raw = runner.base_record(out / "prep", before)
    (out / "blank.json").write_bytes(raw)
    monkeypatch.setattr(runner, "sys", type("Mac", (), {"platform": "darwin"}))
    monkeypatch.setattr(runner.os, "uname", lambda: type("Info", (), {"machine": "arm64"}))
    monkeypatch.setattr(runner.vm.plan, "inventory", lambda p: ({disk: (2, 1, 1)}, 1))
    monkeypatch.setattr(runner.vm, "boot", lambda *_: pytest.fail("do not boot"))
    for pin in (None, "d" * 64, sha256(raw).hexdigest()):
        with pytest.raises(ValueError):
            runner.run(media, out, resume=pin)
    assert (out / "blank.json").read_bytes() == raw

@pytest.mark.parametrize("kind", ["waiting", "failures", "redirect"])
def test_rejects_damaged_pending_results_or_unbounded_clones(tmp_path, monkeypatch, kind):
    root = tmp_path.resolve()
    media, output = root / "media", root / "work"
    media.mkdir()
    output.mkdir(mode=0o700)
    monkeypatch.setattr(runner, "manifest", lambda *_: PINS)
    monkeypatch.setattr(runner.stable_run, "attempt", lambda *a, **kw: pytest.fail("leave files alone"))
    folder = output / "standard"
    if kind == "waiting":
        make_receipt(output, "google")
        (output / "google").rename(folder)
        (folder / "waiting.json").touch()
    elif kind == "failures":
        folder.mkdir(mode=0o700)
        for sequence in ("1", "2"):
            (folder / ("failed-" + sequence * 16 + ".json")).touch()
    else:
        folder.symlink_to(media, target_is_directory=True)
    old = set(root.rglob("*"))
    with pytest.raises(ValueError):
        runner.execute(media, output, "standard", BLANK, {})
    assert set(root.rglob("*")) == old

