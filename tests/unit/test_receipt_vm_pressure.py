"""Boundary checks for the .62 Ubuntu trial, without guest devices, Docker or actual student accounts."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The offline ARM trial requires POSIX file descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("receipt_vm_pressure", ROOT / "tests/isolated/receipt_vm_pressure.py")
trial = module_from_spec(SPEC)
SPEC.loader.exec_module(trial)


def test_no_guest_no_installer(monkeypatch, tmp_path):
    monkeypatch.setattr(trial, "_guest", lambda: False)
    monkeypatch.setattr(trial, "_server", lambda *args: pytest.fail("Opened media outside disposable VM"))
    with pytest.raises(ValueError, match="dedicated Ubuntu"):
        trial.run(SimpleNamespace(), tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.fixture
def media(tmp_path, monkeypatch):
    archive = trial.current.UPDATE
    folder = tmp_path.resolve() / Path(archive).stem
    folder.mkdir()
    with ZipFile(folder / archive, "x") as bundle:
        for edition in ("standard", "google"):
            bundle.writestr(f"server/{edition}.tar.gz", edition.encode())
            monkeypatch.setitem(trial.current.ARCHIVES, edition, sha256(edition.encode()).hexdigest())
    monkeypatch.setitem(trial.current.DELIVERIES, archive, sha256((folder / archive).read_bytes()).hexdigest())
    return tmp_path.resolve(), folder / archive


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_edition_must_match_both_pins(media, monkeypatch, edition):
    folder, archive = media
    assert trial._server(folder, edition) == edition.encode()
    monkeypatch.setitem(trial.current.ARCHIVES, edition, "0" * 64)
    with pytest.raises(ValueError, match="server archive"):
        trial._server(folder, edition)
    with archive.open("ab") as f:
        f.write(b"modified")
    with pytest.raises(ValueError, match="update ZIP"):
        trial._server(folder, edition)


def test_reject_alias_to_media(media):
    folder, archive = media
    other = archive.rename(archive.with_suffix(".sent"))
    archive.symlink_to(other)
    with pytest.raises(ValueError):
        trial._server(folder, "standard")


def _sample():
    records = {
        "WEB_CLASS_METRICS": dict(submissions=80, portal_results=80, previous_verified=40,
                                  verified_exports=2, verified_logouts=40),
        "WEB_RESTORE_METRICS": dict(verified_latest=40),
        "WEB_GUIDANCE_METRICS": dict(acknowledged=40),
        "WEB_CLASS_TIMING first": dict(stage=1),
        "WEB_CLASS_TIMING final": dict(stage=2),
    }
    monitor = SimpleNamespace(lags=[.1] * 80, late_lags=[], pauses={3: 40}, after_minute={},
                              states={"published": 80, "queued": 40}, reads=[.2] * 120,
                              waves=[{"running_peak": 4}, {"running_peak": 3}])
    return records, monitor


def _summary(records, monitor):
    return trial._measurements(SimpleNamespace(record=records.__getitem__), monitor, 40, max, 72)


def test_both_waves_and_aggregate_only():
    records, monitor = _sample()
    monitor.request_payload = "sensitive"
    summary = _summary(records, monitor)
    assert summary["refresh"]["samples"] == 80
    assert summary["refresh"]["late_publication_to_visible_seconds"] is None
    assert summary["portal_reads"]["requests"] == 120
    assert summary["waves"]["first"]["stage"] == 1 and summary["waves"]["final"]["stage"] == 2
    assert "sensitive" not in json.dumps(summary)
    monitor.late_lags.append(.1)
    assert _summary(records, monitor)["refresh"]["late_publication_to_visible_seconds"] == .1


@pytest.mark.parametrize("collection", ["waves", "lags", "reads"])
def test_no_partial_wave_accepted(collection):
    records, monitor = _sample()
    getattr(monitor, collection).pop()
    with pytest.raises((AssertionError, ValueError)):
        _summary(records, monitor)


@pytest.mark.parametrize("field", ["portal_results", "submissions", "previous_verified", "verified_exports", "verified_logouts"])
def test_missing_student_or_export_is_failure(field):
    records, monitor = _sample()
    records["WEB_CLASS_METRICS"][field] -= 1
    with pytest.raises(AssertionError):
        _summary(records, monitor)
