"""Local, ephemeral portal packaging checks should never accumulate new build copies."""
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("isolated portal package QA uses POSIX scratch", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_portal_packages as qa
finally:
    sys.path[:] = saved

from scripts.maintenance import verified_builds

PIN = "a" * 64
KEY = "f" * 64


def package(source=b"exam", *, obsolete=False, extra=False):
    buf = BytesIO()
    with ZipFile(buf, "w") as wheel:
        wheel.writestr("autograde/score.py", b"old" if obsolete else source)
        if extra:
            wheel.writestr("autograde/extra.py", source)
    return {"source/src/autograde/score.py": source, "source/web/main.css": b"site",
            "source/release/trial.whl": buf.getvalue()}


INPUTS = {"src/autograde/score.py": qa.digest(b"exam"), "web/main.css": qa.digest(b"site")}


def test_package_compares_both_source_and_wheel():
    result = qa.compare(package(), INPUTS)
    assert result["source_files"] == 2 and result["python_modules"] == 1


@pytest.mark.parametrize("case", ["extra", "obsolete", "wrong", "web", "wheel"])
def test_reject_different_contents(case):
    raw = package(b"old" if case == "wrong" else b"exam", obsolete=case == "obsolete", extra=case == "extra")
    if case == "web":
        del raw["source/web/main.css"]
    if case == "wheel":
        raw["source/release/other.whl"] = raw["source/release/trial.whl"]
    with pytest.raises(ValueError):
        qa.compare(raw, INPUTS)


@pytest.fixture
def trial(monkeypatch, tmp_path):
    base = tmp_path.resolve()
    source = base / "tools"
    source.mkdir()
    lab = source / "lab.zip"
    lab.write_bytes(b"preserve")
    calls = []

    def build(work, *_):
        calls.append(work)
        (work / "stage.zip").write_bytes(b"temporary")
        return dict(editions={ed: dict(source_files=3, python_modules=2, wheel_sha256=PIN, zip_sha256=PIN)
                              for ed in qa.EDITIONS}, source_commit="c" * 40, candidate_sha256=PIN,
                    candidate_bytes=123)

    monkeypatch.setattr(qa, "build", build)
    monkeypatch.setattr(qa, "fingerprint", lambda *_: (KEY, INPUTS))
    monkeypatch.setattr(verified_builds, "idle", lambda _: None)
    monkeypatch.setattr(verified_builds, "wait_idle", lambda _: None)
    yield (base / "test", source, lab, PIN), calls
    assert lab.read_bytes() == b"preserve"


def test_pass_auto_cleanup_and_reuse(trial):
    args, calls = trial
    first = qa.run(*args)
    assert first["built_now"] and first["scratch_removed"] and not calls[0].exists()
    before = {f: f.stat().st_mtime_ns for f in args[0].iterdir()}
    assert {p.name for p in before} == {"verified.json", "summary.json"}
    assert qa.run(*args) == dict(first, built_now=False)
    assert len(calls) == 1 and before == {f: f.stat().st_mtime_ns for f in args[0].iterdir()}


@pytest.mark.parametrize("changed", ["summary", "verified", "foreign", "pin"])
def test_changed_proof_or_source_never_rebuilt_or_removed(trial, changed):
    args, calls = trial
    qa.run(*args)
    path = args[0] / (changed + ".json")
    if changed == "pin":
        args = (*args[:-1], "b" * 64)
    else:
        path.write_text("{}")
    with pytest.raises(ValueError):
        qa.run(*args)
    if changed != "pin":
        assert path.read_text() == "{}"
    assert len(calls) == 1


def test_failed_build_preserved_until_same_trial_succeeds(trial, monkeypatch):
    args, calls = trial

    def fail(work, *_):
        (work / "inspection").write_text("retain")
        raise RuntimeError("local build failed")

    with monkeypatch.context() as patch:
        patch.setattr(qa, "build", fail)
        with pytest.raises(RuntimeError):
            qa.run(*args)
    previous, = args[0].glob("work-*")
    assert (previous / "inspection").read_text() == "retain"
    assert qa.run(*args)["passed"] and len(calls) == 1
    assert not previous.exists() and not calls[0].exists()


def test_still_open_waits_then_retires_without_rebuild(trial, monkeypatch):
    args, calls = trial

    def busy(_):
        raise verified_builds.StillOpen("indexing")

    with monkeypatch.context() as patch:
        patch.setattr(verified_builds, "idle", busy)
        with pytest.raises(verified_builds.StillOpen):
            qa.run(*args)
    assert len(calls) == 1 and (calls[0] / "stage.zip").is_file()
    assert (args[0] / "waiting.json").is_file()
    assert json.loads((args[0] / "verified.json").read_bytes())["passed"]
    assert not qa.run(*args)["built_now"]
    assert not calls[0].exists() and len(calls) == 1
