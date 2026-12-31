"""Retire failed recipient QA copies only after the matching correction passes."""
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu validation tools", allow_module_level=True)

from scripts.maintenance import verified_builds

spec = spec_from_file_location("recipient_suite", Path(__file__).resolve().parents[1] / "isolated/check_guided_units.py")
suite = module_from_spec(spec)
spec.loader.exec_module(suite)


@pytest.fixture
def failed(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media, output = root / "media", root / "result"
    media.mkdir()
    original = media / "original"
    original.write_text("keep")
    paths = []
    mask = os.umask(0o077)

    def simulate(project, inputs, work, modules):
        paths.append(work)
        (work / "private").write_text("ephemeral")
        (work / "alias").symlink_to(original)
        if len(paths) == 1:
            raise RuntimeError("incomplete")
        return 100

    try:
        monkeypatch.setattr(suite.qa_run, "run_tests", simulate)
        monkeypatch.setattr(verified_builds, "wait_idle", lambda folder: None)
        monkeypatch.setattr(verified_builds, "idle", lambda folder: None)
        with pytest.raises(RuntimeError, match="incomplete"):
            suite.run(media, output, suite.SEAT)
        assert (paths[0] / "private").is_file() and len(list(output.glob("failed-*.json"))) == 1
        yield media, output, paths
        assert original.read_text() == "keep"
    finally:
        os.umask(mask)


def test_matching_recheck_removes_both_private_copies_without_touching_media(failed):
    media, output, paths = failed
    suite.run(media, output, suite.SEAT)
    assert len(set(paths)) == 2 and not any(folder.exists() for folder in paths)
    assert {item.name for item in output.iterdir()} == {"verified.json", "summary.json"}
    with pytest.raises(ValueError):
        suite.run(media, output, suite.SEAT)


@pytest.mark.parametrize("change", ["none", "current", "previous", "late", "receipt", "ticket",
                                    "media", "suite", "new", "replacement", "missing", "still-busy"])
def test_indexed_success_is_never_rebuilt_or_discarded_after_a_change(failed, monkeypatch, change):
    media, output, paths = failed

    def busy(folder):
        raise verified_builds.StillOpen("open")

    monkeypatch.setattr(verified_builds, "idle", busy)
    with pytest.raises(verified_builds.StillOpen):
        suite.run(media, output, suite.SEAT)
    assert len(paths) == 2 and (output / "waiting.json").is_file()
    assert not (output / "summary.json").exists()
    previous, current = paths
    assert previous.exists() and current.exists()
    monkeypatch.setattr(verified_builds, "idle", lambda folder: None)
    if change in {"current", "previous"}:
        ((current if change == "current" else previous) / "private").write_text("preserve")
    elif change == "late":
        monkeypatch.setattr(verified_builds, "idle", lambda folder: (folder / "new").touch())
    elif change == "receipt":
        report = output / "verified.json"
        report.write_bytes(report.read_bytes().replace(b'"tests": 100', b'"tests": 101'))
    elif change == "ticket":
        (output / "waiting.json").write_text('{"scratch":"../media"}')
    elif change == "media":
        media = output.parent / "other"
        media.mkdir()
    elif change == "new":
        (output / "note").write_text("preserve")
    elif change == "replacement":
        current.rename(output.parent / "quarantined")
        current.mkdir(mode=0o700)
    elif change == "missing":
        (output / "waiting.json").unlink()
    elif change == "still-busy":
        monkeypatch.setattr(verified_builds, "wait_idle", busy)
    if change == "none":
        suite.run(media, output, suite.SEAT)
        assert {p.name for p in output.iterdir()} == {"summary.json", "verified.json"}
        assert json.loads((output / "summary.json").read_bytes())["scratch_removed"] is True
    else:
        with pytest.raises(ValueError):
            suite.run(media, output, suite.BOARD if change == "suite" else suite.SEAT)
        assert previous.exists() and current.exists()
        assert not (output / "summary.json").exists()
    assert len(paths) == 2


@pytest.mark.parametrize("change", ["release", "suite", "media", "edited", "marker"])
def test_different_or_unowned_failure_stays_intact(failed, change, monkeypatch):
    media, output, paths = failed
    if change == "media":
        media = media.with_name("different")
        media.mkdir()
    if change == "edited":
        (paths[0] / "note").write_text("keep")
    if change == "suite":
        monkeypatch.setattr(suite, "SEAT_EXTRA", ["changed"])
    if change == "marker":
        next(output.glob("failed-*.json")).unlink()
    with pytest.raises(ValueError):
        suite.run(media, output, suite.BOARD if change == "release" else suite.SEAT)
    assert len(paths) == 1 and (paths[0] / "private").is_file()


@pytest.fixture
def deferred(failed, monkeypatch, capsys):
    media, output, paths = failed

    def guard(folder):
        if folder == paths[0]:
            raise verified_builds.StillOpen("open")

    monkeypatch.setattr(verified_builds, "idle", guard)
    with pytest.raises(ValueError, match="정리 기록"):
        suite.run(media, output, suite.SEAT)
    assert (paths[0] / "private").is_file() and not paths[1].exists()
    assert "Temporary files removed" not in capsys.readouterr().out
    assert len(list(output.glob("pending-*.json"))) == 1
    return failed


def test_open_prior_copy_is_kept_then_released_without_repeating_tests(deferred, monkeypatch, capsys):
    media, output, paths = deferred
    receipts = {p: verified_builds.stamp(p.lstat()) for p in output.glob("*.json")}
    with pytest.raises(ValueError, match="정리 기록"):
        suite.run(media, output, suite.SEAT)
    assert receipts == {p: verified_builds.stamp(p.lstat()) for p in output.glob("*.json")}
    assert (paths[0] / "private").is_file()
    probes = []
    monkeypatch.setattr(verified_builds, "wait_idle", lambda folder: probes.append(("wait", folder)))
    monkeypatch.setattr(verified_builds, "idle", lambda folder: probes.append(("idle", folder)))
    suite.run(media, output, suite.SEAT)
    assert "시험은 다시 실행하지 않았습니다" in capsys.readouterr().out
    assert probes == [("wait", paths[0]), ("idle", paths[0])]
    assert len(paths) == 2 and not paths[0].exists()
    assert {p.name for p in output.iterdir()} == {"verified.json", "summary.json"}
    assert all(receipts[p] == verified_builds.stamp(p.lstat()) for p in output.iterdir())
    with pytest.raises(ValueError):
        suite.run(media, output, suite.SEAT)


@pytest.mark.parametrize("change", [
    "release", "media", "new-medium", "files", "marker", "missing-ticket", "invalid-ticket", "foreign", "report",
    "duplicate", "both-reports", "link", "permissions", "changed-during-wait", "cannot-probe",
])
def test_deferred_cleanup_requires_original_private_records_and_unchanged_inputs(deferred, monkeypatch, change):
    media, output, paths = deferred
    ticket = next(output.glob("pending-*.json"))
    proof = output / "verified.json"
    summary = output / "summary.json"
    if change == "media":
        media = media.with_name("other")
        media.mkdir()
    elif change == "new-medium":
        old = media.with_name("old")
        media.rename(old)
        media.mkdir()
        (media / "original").write_bytes((old / "original").read_bytes())
    elif change == "files":
        (paths[0] / "note").write_text("keep")
    elif change == "marker":
        next(output.glob("failed-*.json")).unlink()
    elif change == "missing-ticket":
        ticket.unlink()
    elif change == "invalid-ticket":
        ticket.write_bytes(b"{}")
    elif change == "foreign":
        (output / "notes").touch()
    elif change == "report":
        summary.write_bytes(b"{}")
    elif change == "duplicate":
        proof.rename(output.parent / "saved")
        proof.write_bytes((output.parent / "saved").read_bytes())
    elif change == "both-reports":
        for path in (proof, summary):
            data = dict(json.loads(path.read_bytes()), tests=123)
            path.write_bytes(suite.stable_run._encoded(data))
    elif change == "link":
        saved = output.parent / "saved"
        ticket.rename(saved)
        ticket.symlink_to(saved)
    elif change == "permissions":
        output.chmod(0o755)
    elif change == "changed-during-wait":
        monkeypatch.setattr(verified_builds, "wait_idle", lambda folder: (folder / "note").touch())
    elif change == "cannot-probe":
        def unavailable(folder):
            raise OSError("cannot list open files")

        monkeypatch.setattr(verified_builds, "wait_idle", unavailable)
    monkeypatch.setattr(verified_builds, "idle", lambda folder: None)
    with pytest.raises((ValueError, OSError)):
        suite.run(media, output, suite.BOARD if change == "release" else suite.SEAT)
    assert len(paths) == 2 and (paths[0] / "private").is_file()


def test_each_deferred_copy_can_be_retired_independently(failed, monkeypatch):
    media, output, paths = failed
    simulate = suite.qa_run.run_tests

    def another_failure(*args):
        simulate(*args)
        raise RuntimeError("another failure")

    with monkeypatch.context() as patch:
        patch.setattr(suite.qa_run, "run_tests", another_failure)
        with pytest.raises(RuntimeError, match="another failure"):
            suite.run(media, output, suite.SEAT)
    held = set(paths)

    def guard(folder):
        if folder in held:
            raise verified_builds.StillOpen()

    monkeypatch.setattr(verified_builds, "wait_idle", guard)
    for count in (2, 1):
        with pytest.raises(ValueError, match="정리 기록"):
            suite.run(media, output, suite.SEAT)
        assert {p for p in paths if p.exists()} == held
        assert len(list(output.glob("pending-*.json"))) == count
        held.pop()
    suite.run(media, output, suite.SEAT)
    assert len(paths) == 3 and not any(p.exists() for p in paths)
    assert {p.name for p in output.iterdir()} == {"verified.json", "summary.json"}
