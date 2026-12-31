"""Check .63 regression cleanup boundaries using only small, synthetic fixtures."""
import json
import os
import subprocess

import pytest

if os.name != "posix":
    pytest.skip("The developer regression runner uses POSIX directory descriptors", allow_module_level=True)

from scripts.maintenance import lookup_regression as suite


@pytest.mark.parametrize("fault", [None, "first", "second", "changed"])
def test_retire_only_batches_confirmed_against_unchanged_originals(tmp_path, monkeypatch, fault):
    base = tmp_path.resolve()
    media, output = base / "media", base / "results"
    media.mkdir()
    original = media / "issued"
    original.write_bytes(b"preserve")
    groups = list(suite.GROUPS)
    assert len(groups) == 5
    names = [name for batch in suite.GROUPS.values() for name in batch]
    assert len(names) == len(set(names))
    calls, checked, sizes = [], [], {}
    receipts = {"verified.json", "summary.json"}

    def originals(path):
        assert path == media
        checked.append(len(calls))
        return {"archive": ("b" if fault == "changed" and len(calls) == 2 else "a") * 64}

    def run_tests(project, source, work, modules):
        index = len(calls)
        key = groups[index]
        assert source == media and work.parent.name == key and work.parents[2] == output
        assert modules == suite.GROUPS[key] and modules
        assert all((project / f"tests/unit/test_{name}.py").is_file() for name in modules)
        assert index in checked
        for previous in calls:
            folder = work.parents[1] / previous
            assert {p.name for p in folder.iterdir()} == receipts
            assert json.loads((folder / "summary.json").read_text())["scratch_removed"] is True
        calls.append(key)
        sizes[key] = (index + 1) * 31
        (work / "fixture").write_bytes(b"x" * sizes[key])
        (work / "alias").symlink_to(original)
        if (index == 0 and fault == "first") or (index == 1 and fault == "second"):
            raise subprocess.CalledProcessError(1, ["pytest"])
        return len(modules) + index

    monkeypatch.setattr(suite, "_originals", originals)
    monkeypatch.setattr(suite.qa_run, "run_tests", run_tests)
    if fault:
        error = ValueError if fault == "changed" else subprocess.CalledProcessError
        with pytest.raises(error):
            suite.run(media, output)
        assert calls == groups[:1 if fault == "first" else 2]
        assert not (output / "summary.json").exists()
        assert not (output / "verified.json").exists()
        outer, = output.glob("work-*")
        failed = outer / calls[-1]
        scratch, = failed.glob("work-*")
        assert (scratch / "fixture").read_bytes() == b"x" * sizes[calls[-1]]
        assert (scratch / "alias").is_symlink()
        assert not (failed / "summary.json").exists()
        for key in calls[:-1]:
            assert {p.name for p in (outer / key).iterdir()} == receipts
            assert json.loads((outer / key / "summary.json").read_text())["passed"] is True
    else:
        result = suite.run(media, output)
        assert calls == groups and len(groups) in checked
        assert {p.name for p in output.iterdir()} == receipts
        assert result == json.loads((output / "summary.json").read_text())
        assert result == dict(json.loads((output / "verified.json").read_text()), scratch_removed=True)
        assert result["passed"] is True and result["production_approved"] is False
        assert result["tests"] == len(names) + sum(range(len(groups)))
        assert result["temporary_file_bytes"] >= sum(sizes.values())
        assert result["batches"].keys() == suite.GROUPS.keys()
        for index, key in enumerate(groups):
            batch = result["batches"][key]
            assert batch["tests"] == len(suite.GROUPS[key]) + index and batch["scratch_removed"] is True
            assert batch["temporary_file_bytes"] == sizes[key]
        assert suite.verify(media, output) == result
    assert original.read_bytes() == b"preserve"


@pytest.mark.parametrize("location", ["existing", "inside", "alias"])
def test_never_reuse_results_or_write_under_delivery(tmp_path, monkeypatch, location):
    base = tmp_path.resolve()
    media = base / "media"
    media.mkdir()
    (media / "issued").write_bytes(b"original")
    output = base / "results"
    if location == "existing":
        output.mkdir()
        (output / "summary.json").write_bytes(b"keep")
    elif location == "inside":
        output = media / "results"
    else:
        (base / "link").symlink_to(media, target_is_directory=True)
        output = base / "link" / "results"
    monkeypatch.setattr(suite, "_originals", lambda _: {"archive": "a" * 64})
    monkeypatch.setattr(suite.qa_run, "run_tests", lambda *a, **kw: pytest.fail("started tests"))
    with pytest.raises((FileExistsError, ValueError)):
        suite.run(media, output)
    if location == "existing":
        assert {p.name for p in output.iterdir()} == {"summary.json"}
        assert (output / "summary.json").read_bytes() == b"keep"
    assert {p.name for p in media.iterdir()} == {"issued"}
    assert (media / "issued").read_bytes() == b"original"


@pytest.mark.parametrize("changed", ["summary.json", "verified.json", "both", "originals"])
def test_recheck_rejects_changed_receipts_and_originals_without_repair(tmp_path, monkeypatch, changed):
    base = tmp_path.resolve()
    media, output = base / "media", base / "results"
    media.mkdir()
    pin = "a" * 64
    monkeypatch.setattr(suite, "_originals", lambda _: {"archive": pin})

    def passed(project, source, work, modules):
        (work / "fixture").write_bytes(b"copy")
        return len(modules)

    monkeypatch.setattr(suite.qa_run, "run_tests", passed)
    suite.run(media, output)
    monkeypatch.setattr(suite.qa_run, "run_tests", lambda *a, **kw: pytest.fail("restarted tests"))
    if changed == "originals":
        pin = "b" * 64
    else:
        for name in ("verified.json", "summary.json"):
            if changed in ("both", name):
                path = output / name
                report = json.loads(path.read_text())
                report["tests"] += 1
                path.write_text(json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n")
    before = {f.name: f.read_bytes() for f in output.iterdir()}
    with pytest.raises(ValueError):
        suite.verify(media, output)
    assert {f.name: f.read_bytes() for f in output.iterdir()} == before
