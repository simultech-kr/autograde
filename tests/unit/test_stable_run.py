"""Do not discard a fixture that changed while waiting for the OS to release it."""
from contextlib import nullcontext
import json
import os
from pathlib import Path

import pytest

from scripts.maintenance import stable_run as runner


pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX local QA host")
PASS = dict(passed=True, production_approved=False, cases=2, name="합성 수업")


@pytest.mark.parametrize("held", [0, 6, 20])
def test_indexer_release_does_not_require_a_second_build(folders, monkeypatch, held):
    output, media = folders
    monkeypatch.setattr(runner, "_LARGE_TREE", 2)
    probes = []

    def wait(path):
        probes.append(path)
        if len(probes) <= held:
            raise runner.verified_builds.StillOpen("indexing")

    monkeypatch.setattr(runner.verified_builds, "wait_idle", wait)
    monkeypatch.setattr(runner.verified_builds, "idle", lambda path: None)
    key = "b" * 64
    try:
        with runner.attempt(output, media, retry_key=key) as (work, proof):
            (work / "file").write_text("temporary")
            proof.update(PASS)
    except runner.verified_builds.StillOpen:
        assert held == 20 and (output / "waiting.json").is_file()
        with runner.attempt(output, media, retry_key=key) as (copy, result):
            assert copy is None and result == PASS
    assert probes == [work] * (held + 1)
    assert not work.exists() and set(os.listdir(output)) == {"verified.json", "summary.json"}
    assert json.loads((output / "summary.json").read_bytes()) == dict(PASS, scratch_removed=True)


@pytest.fixture
def folders(tmp_path):
    base = tmp_path.resolve()
    media = base / "input"
    media.mkdir()
    (media / "source").write_bytes(b"kept")
    older = base / "work-old"
    older.mkdir()
    (older / "unrelated").write_bytes(b"kept")
    yield base / "report", media
    assert (media / "source").read_bytes() == (older / "unrelated").read_bytes() == b"kept"


@pytest.mark.parametrize("step", ["wait_idle", "idle"])
@pytest.mark.parametrize("change", ["none", "add", "modify", "replace", "alias", "rename", "evidence",
                                    "same_evidence", "busy", "error", "chmod", "other"])
def test_discard_requires_unchanged_tree_and_report(folders, monkeypatch, step, change):
    output, media = folders
    proof = output / "verified.json"
    saved = output.parent / "saved"

    def intervene(work):
        assert json.loads(proof.read_bytes()) == PASS
        if change == "add":
            (work / "nested/new").write_text("keep")
        if change == "modify":
            (work / "nested/data").write_text("modified")
        if change == "chmod":
            (work / "nested").chmod(0o750)
        if change == "other":
            (output / "unrelated").touch()
        if change in {"replace", "alias"}:
            work.rename(saved)
            if change == "alias":
                work.symlink_to(media, target_is_directory=True)
            else:
                work.mkdir()
                (work / "extra").touch()
        if change == "rename":
            output.rename(saved)
            output.mkdir()
        if change == "evidence":
            proof.write_bytes(b"{}")
        if change == "same_evidence":
            proof.rename(saved)
            proof.write_bytes(saved.read_bytes())
        if change == "busy":
            raise runner.verified_builds.StillOpen()
        if change == "error":
            raise OSError()

    for probe in ("wait_idle", "idle"):
        monkeypatch.setattr(runner.verified_builds, probe, intervene if step == probe else lambda work: None)
    ok = change in {"none", "busy"}
    with nullcontext() if ok else pytest.raises((ValueError, RuntimeError, OSError)):
        with runner.attempt(output, media) as (work, record):
            (work / "nested").mkdir()
            (work / "nested/data").write_text("original")
            (work / "alias").symlink_to(media)
            (work / "results.xml").write_text("unchanged")
            record.update(PASS)
    root = saved if change in {"replace", "alias"} else saved / work.name if change == "rename" else work
    assert (root / "results.xml").is_file() == (change != "none")
    summary = output / "summary.json"
    assert summary.exists() == ok
    if ok:
        assert json.loads(proof.read_bytes()) == PASS
        assert json.loads(summary.read_bytes()) == dict(PASS, scratch_removed=change == "none",
                                                       **({"busy_scratch": True} if change == "busy" else {}))


@pytest.mark.parametrize("failure", ["exception", "failed", "approval", "reserved", "empty"])
def test_never_retire_failed_work(folders, monkeypatch, failure):
    output, media = folders
    monkeypatch.setattr(runner.verified_builds, "wait_idle", lambda _: pytest.fail("too early"))
    with pytest.raises((ValueError, RuntimeError)):
        with runner.attempt(output, media) as (work, record):
            (work / "notes").write_text("keep")
            if failure == "exception":
                raise RuntimeError("failed")
            if failure != "empty":
                record.update(PASS, passed=failure != "failed", production_approved=failure == "approval")
            if failure == "reserved":
                record["scratch_removed"] = True
    assert (work / "notes").read_text() == "keep"
    assert set(output.iterdir()) == {work}


def test_reject_ambiguous_destinations(folders):
    output, media = folders
    alias = output.parent / "alias"
    alias.symlink_to(media)
    for path in (Path("relative"), output.parent / "work-old", media / "new", alias / "new"):
        with pytest.raises((FileExistsError, ValueError)):
            with runner.attempt(path, media):
                pytest.fail("unexpected attempt")


@pytest.mark.parametrize("busy", [(), ("wait_idle",), ("idle",), ("idle", "wait_idle"),
                                  ("wait_idle", "idle"), ("wait_idle",) * 3, ("idle",) * 3])
def test_transient_open_restarts_the_probe_pair_but_not_the_test(folders, monkeypatch, busy):
    output, media = folders
    attempts = []
    proof = output / "verified.json"
    stamps = set()

    def probe(step, path):
        assert path == scratch and (path / "notes").read_text() == "original"
        assert json.loads(proof.read_bytes()) == PASS and not (output / "summary.json").exists()
        stamps.add(runner.verified_builds.stamp(proof.lstat()))
        if step == "wait_idle":
            attempts.append([])
        attempts[-1].append(step)
        if len(attempts) <= len(busy) and busy[len(attempts) - 1] == step:
            raise runner.verified_builds.StillOpen()

    monkeypatch.setattr(runner.verified_builds, "wait_idle", lambda path: probe("wait_idle", path))
    monkeypatch.setattr(runner.verified_builds, "idle", lambda path: probe("idle", path))
    with runner.attempt(output, media) as (scratch, record):
        (scratch / "notes").write_text("original")
        record.update(PASS)
    retained = len(busy) == 3
    pair = ["wait_idle", "idle"]
    expected = [["wait_idle"] if step == "wait_idle" else pair for step in busy]
    assert attempts == (expected if retained else expected + [pair])
    assert stamps == {runner.verified_builds.stamp(proof.lstat())}
    assert scratch.exists() == retained
    assert json.loads((output / "summary.json").read_bytes()) == dict(
        PASS, scratch_removed=not retained, **({"busy_scratch": True} if retained else {}))


@pytest.mark.parametrize("change", ["contents", "directory", "proof", "error", "unavailable"])
def test_second_probe_does_not_adopt_a_new_baseline_or_retry_other_errors(folders, monkeypatch, change):
    output, media = folders
    calls = []

    def probe(path):
        calls.append(path)
        if len(calls) == 1:
            raise runner.verified_builds.StillOpen()
        assert len(calls) == 2
        if change == "contents":
            (path / "results.xml").write_text("modified")
        elif change == "directory":
            path.rename(output / "original")
            path.mkdir()
        elif change == "proof":
            proof = output / "verified.json"
            proof.write_bytes(proof.read_bytes() + b" ")
        elif change == "error":
            raise OSError("cannot inspect")
        elif change == "unavailable":
            raise ValueError("no file listing")
        raise runner.verified_builds.StillOpen()

    monkeypatch.setattr(runner.verified_builds, "wait_idle", lambda path: None)
    monkeypatch.setattr(runner.verified_builds, "idle", probe)
    with pytest.raises((ValueError, OSError)):
        with runner.attempt(output, media) as (scratch, record):
            (scratch / "results.xml").write_text("original")
            record.update(PASS)
    assert calls == [scratch, scratch] and not (output / "summary.json").exists()
    saved = output / "original" if change == "directory" else scratch
    assert (saved / "results.xml").read_text() == ("modified" if change == "contents" else "original")
