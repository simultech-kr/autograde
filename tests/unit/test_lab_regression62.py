"""A verified lab toolset is not a successful classroom or a signed release."""
import json
import os
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("The developer release checker needs POSIX file descriptors", allow_module_level=True)

from scripts import check_institution_release as command
from scripts.maintenance import lab_regression62 as suite


@pytest.mark.parametrize("args", [[], ["--check-station", "folder"], ["--release", "61", "--check-lab"]])
def test_must_request_the_full_lab_check(args, monkeypatch, tmp_path):
    monkeypatch.setattr(command, "verify", lambda *a, **k: pytest.fail("started verification"))
    monkeypatch.setattr(sys, "argv", ["check", "--media", str(tmp_path), "--lab-regression", "new", *args])
    with pytest.raises(SystemExit) as result:
        command.main()
    assert result.value.code == 2 and not list(tmp_path.iterdir())


@pytest.mark.parametrize("fault", ["station", "tools", "node", "python", "later", "changed", "existing", "inside", None])
def test_retire_each_verified_batch_and_preserve_failed_batch(
        tmp_path, monkeypatch, fault, capsys):
    base = tmp_path.resolve()
    media = base / "media"
    media.mkdir()
    original = media / "keep"
    original.write_bytes(b"issued")
    output = (media if fault == "inside" else base) / "results"
    if fault == "existing":
        output.mkdir()
        (output / "summary.json").write_bytes(b"existing")
    station = dict(release="R10.49.62", checksums_sha256="a"*64)
    tools = dict(windows_checksums_sha256="b"*64, timing_review={"sha256": "c"*64},
                 readiness={"sha256": "d"*64})
    order = []

    def check(name, record):
        def verify(path, *args):
            assert path == media
            changed = (fault == name and name in order) or (
                fault == "changed" and name == "station" and order.count("python") == 2)
            order.append(name)
            return dict(record, changed=True) if changed else record
        return verify

    def node(project, work):
        assert work.parent == output
        order.append("node")
        (work / "node.log").write_bytes(b"ok")
        (work / "link").symlink_to(original)
        if fault == "node":
            raise subprocess.CalledProcessError(1, ["node"])
        return dict(tests=5)

    def python(project, source, work, modules):
        assert source == media and work.parents[2] == output
        key = work.parent.name
        assert modules == suite.GROUPS[key]
        for prior in list(suite.GROUPS)[:order.count("python")]:
            # Previous kit copies are already gone before another suite starts.
            batch = work.parents[1] / prior
            assert {p.name for p in batch.iterdir()} == {"verified.json", "summary.json"}
            assert json.loads((batch / "summary.json").read_text())["scratch_removed"]
        assert len(modules) == len(set(modules))
        assert all((project / f"tests/unit/test_{n}.py").is_file() for n in modules)
        order.append("python")
        (work / "copy").write_bytes(b"test")
        (work / "original-link").symlink_to(original)
        if fault == "python" or (fault == "later" and order.count("python") == 2):
            raise subprocess.CalledProcessError(1, ["pytest"])
        return 11

    monkeypatch.setattr(command, "verify", lambda *a, **kw: dict(production_approved=False))
    monkeypatch.setattr(suite.institution, "check_station", check("station", station))
    monkeypatch.setattr(suite.institution, "check_lab_tools", check("tools", tools))
    monkeypatch.setattr(suite.lab_node62, "run", node)
    monkeypatch.setattr(suite.qa_run, "run_tests", python)
    monkeypatch.setattr(sys, "argv", ["check", "--release", "62", "--media", str(media),
                                      "--check-lab", "--lab-regression", str(output)])
    if fault:
        with pytest.raises(SystemExit) as stopped:
            command.main()
        assert stopped.value.code == 1
        if fault == "existing":
            assert (output / "summary.json").read_bytes() == b"existing"
        elif fault == "inside":
            assert not output.exists()
        else:
            assert next(output.glob("work-*/node.log")).read_bytes() == b"ok"
            if fault != "node":
                assert [p.read_bytes() for p in output.glob("work-*/*/work-*/copy")] == [b"test"]
                assert len(list(output.glob("work-*/*/summary.json"))) == int(fault in ("later", "changed"))
            assert not (output / "summary.json").exists()
    else:
        command.main()
        result = json.loads(capsys.readouterr().out)["lab_regression"]
        assert order == ["station", "tools", "node"] + ["python", "station", "tools"] * len(suite.GROUPS)
        assert result == json.loads((output / "summary.json").read_text())
        assert set(result["batches"]) == set(suite.GROUPS)
        assert result["tests"] == 5 + 11 * len(suite.GROUPS)
        assert result["largest_batch_bytes"] == 4
        assert result["temporary_file_bytes"] > 2 + 4 * len(suite.GROUPS)
        assert all(b["temporary_file_bytes"] == 4 for b in result["batches"].values())
        assert result["readiness_sha256"] == "d" * 64
        assert result["scratch_removed"] and not result["physical_seats_verified"]
        assert not result["production_approved"]
        assert {p.name for p in output.iterdir()} == {"verified.json", "summary.json"}
    assert original.read_bytes() == b"issued"


@pytest.mark.parametrize("variation", ["unchanged", "added", "removed", "altered", "alias"])
def test_optional_engine_change_preserves_current_scratch(tmp_path, monkeypatch, variation):
    from scripts import build_engine83 as builder
    root = tmp_path.resolve()
    media, output = root / "kits", root / "run"
    media.mkdir()
    engine = media / builder.NAME
    if variation != "added":
        builder.publish(media, check=False)
    initial = suite._engine(media)
    assert (initial is None) == (variation == "added")
    monkeypatch.setattr(suite.institution, "check_station", lambda *_: {})
    monkeypatch.setattr(suite.institution, "check_lab_tools", lambda *_: {})

    def run_tests(project, source, work, modules):
        (work / "working-copy").write_bytes(b"scratch")
        if variation in ("removed", "alias"):
            engine.rename(root / "saved")
            if variation == "alias":
                engine.symlink_to(root / "saved", target_is_directory=True)
        elif variation == "altered":
            (engine / "START.html").write_text("different")
        elif variation == "added":
            builder.publish(media, check=False)
        return 1

    monkeypatch.setattr(suite.qa_run, "run_tests", run_tests)
    if variation == "unchanged":
        observations = iter((910, 731))
        monkeypatch.setattr(suite, "_free", lambda folder: next(observations))
        result = suite._batch(media, output, ("engine83",), {}, {}, initial)
        assert result["scratch_removed"] and result["tests"] == 1
        assert (result["free_bytes_before_cleanup"], result["free_bytes_after_cleanup"]) == (910, 731)
        assert result["temporary_file_bytes"] == len(b"scratch")
        assert set(p.name for p in output.iterdir()) == {"summary.json", "verified.json"}
    else:
        with pytest.raises(ValueError):
            suite._batch(media, output, ("engine83",), {}, {}, initial)
        assert next(output.glob("work-*/working-copy")).read_bytes() == b"scratch"
        assert not (output / "summary.json").exists()


def test_storage_stats_unavailable_does_not_authorize_or_block_cleanup(monkeypatch, tmp_path):
    def unavailable(_):
        raise PermissionError

    monkeypatch.setattr(os, "statvfs", unavailable)
    assert suite._free(tmp_path) is None

