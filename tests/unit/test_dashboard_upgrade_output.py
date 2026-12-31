"""Only a verified, successful two-phase comparison can leave the private test directory."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = "AUTOGRADE_TEST_COMPARISON_OUTPUT"
COMPARATOR = "AUTOGRADE_TEST_RECEIPT_COMPARATOR"
pytestmark = pytest.mark.skipif(os.name != "posix", reason="The installation rehearsal requires a POSIX host")


@pytest.fixture
def suite(monkeypatch):
    directory = ROOT / "tests/isolated"
    monkeypatch.syspath_prepend(str(ROOT))
    monkeypatch.syspath_prepend(str(directory))
    monkeypatch.delenv(OUTPUT, raising=False)
    monkeypatch.delenv(COMPARATOR, raising=False)
    return SimpleNamespace(**runpy.run_path(str(directory / "test_python_dashboard_upgrade.py")))


def test_no_output_by_default_and_comparator_required(suite, tmp_path, monkeypatch):
    assert suite._comparison_output() is None
    target = tmp_path.resolve() / "new"
    monkeypatch.setenv(OUTPUT, str(target))
    with pytest.raises(pytest.UsageError, match="AUTOGRADE_TEST_RECEIPT_COMPARATOR"):
        suite._comparison_output()
    monkeypatch.setenv(COMPARATOR, str(target.parent / "tool.pyz"))
    assert suite._comparison_output() == target
    assert not target.exists()


@pytest.mark.parametrize("issue", ["relative", "file", "folder", "broken", "alias", "missing"])
def test_output_requires_new_directory_under_real_parent(suite, tmp_path, monkeypatch, issue):
    parent = tmp_path.resolve()
    output = parent / "evidence"
    if issue == "relative":
        output = Path("relative")
    elif issue == "file":
        output.write_text("keep")
    elif issue == "folder":
        output.mkdir()
    elif issue == "broken":
        output.symlink_to(parent / "gone")
    elif issue == "alias":
        alias = parent / "link"
        alias.symlink_to(parent, target_is_directory=True)
        output = alias / "evidence"
    elif issue == "missing":
        output = output / "absent"
    monkeypatch.setenv(OUTPUT, str(output))
    monkeypatch.setenv(COMPARATOR, str(parent / "test.pyz"))
    with pytest.raises(pytest.UsageError):
        suite._comparison_output()
    if issue == "file":
        assert output.read_text() == "keep"


@pytest.mark.parametrize("problem", ["changed-tool", "different-restored", "extra-data", "none"])
def test_only_pinned_anonymous_results_qualify(suite, tmp_path, monkeypatch, problem):
    from scripts import build_school_intake as intake

    tool = tmp_path / "compare.pyz"
    tool.write_bytes(b"fixture")
    monkeypatch.setitem(suite.COMPARATORS, suite.PORTAL, ("R10.49.29", sha256(tool.read_bytes()).hexdigest(), "index"))
    monkeypatch.setattr(intake.inspector, "reference", lambda *args: {"type": "fixture"})
    safe = b'{"passed":true}\n'
    monkeypatch.setattr(intake, "sample", lambda ref: safe)
    upgraded = restored = safe
    if problem == "changed-tool":
        tool.write_bytes(b"changed after staging")
    elif problem == "different-restored":
        restored = b'{"passed":false}\n'
    elif problem == "extra-data":
        upgraded = restored = b'{"passed":true,"extra":"/private/secret"}\n'
    if problem == "none":
        assert suite._verified_comparison(tool, "standard", suite.PORTAL, upgraded, restored) is upgraded
    else:
        with pytest.raises(pytest.fail.Exception) as exc:
            suite._verified_comparison(tool, "standard", suite.PORTAL, upgraded, restored)
        assert "secret" not in str(exc.value)


def test_output_never_reuses_destination_created_during_rehearsal(suite, tmp_path):
    dest = tmp_path.resolve() / "reserved"
    dest.mkdir()
    existing = dest / "report.json"
    existing.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        suite._save_comparison(dest, b"different")
    assert existing.read_bytes() == b"original"


def test_output_rechecks_parent_at_publication(suite, tmp_path):
    parent = tmp_path.resolve() / "parent"
    target = tmp_path.resolve() / "elsewhere"
    target.mkdir()
    parent.symlink_to(target, target_is_directory=True)
    with pytest.raises(pytest.UsageError, match="parent changed"):
        suite._save_comparison(parent / "report", b"data")
    assert not any(target.iterdir())


@pytest.mark.parametrize("failure", ["exercise", "release", "none"])
def test_retention_runs_after_scenario_and_cleanup(suite, tmp_path, monkeypatch, failure):
    trigger = suite.test_python_dashboard_forward_release
    state = trigger.__globals__
    dest = tmp_path.resolve() / "results"
    options = {"--upgrade-from-archive": "prior", "--candidate-archive": "current",
               "--python-editor-browser": "chrome", "--isolated-grading-runtime": "docker"}
    request = SimpleNamespace(config=SimpleNamespace(getoption=options.get))
    monkeypatch.setitem(state, "sys", SimpleNamespace(platform="darwin", version_info=(3, 12)))
    monkeypatch.setattr(suite.os, "geteuid", lambda: 501)
    monkeypatch.setitem(state, "_transition", lambda *args: (suite.PORTAL, "standard"))
    monkeypatch.setitem(state, "_extract_release", lambda *args: None)
    steps = []

    @contextmanager
    def rehearsal():
        steps.append("start")
        yield
        assert not dest.exists()
        steps.append("close")
        if failure == "release":
            raise RuntimeError("release")

    def exercise(*args):
        assert not dest.exists()
        steps.append("exercise")
        if failure == "exercise":
            raise RuntimeError("exercise")
        return dest, b"verified"

    monkeypatch.setitem(state, "exclusive_rehearsal", rehearsal)
    monkeypatch.setitem(state, "_exercise", exercise)
    if failure != "none":
        with pytest.raises(RuntimeError, match=failure):
            trigger(request, "image")
        assert not dest.exists()
    else:
        trigger(request, "image")
        assert steps == ["start", "exercise", "close"]
        assert [p.name for p in dest.iterdir()] == ["report.json"]
        assert (dest / "report.json").read_bytes() == b"verified"
        assert not (dest.stat().st_mode & 0o077)
        assert not ((dest / "report.json").stat().st_mode & 0o077)
