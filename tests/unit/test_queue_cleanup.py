"""An issued monitor may not change during a cleanup-authorizing batch."""
import os
from pathlib import Path

import pytest

if os.name != "posix":
    pytest.skip("POSIX developer tools", allow_module_level=True)

from scripts import build_queue84 as build
from scripts.maintenance import lab_regression62 as lab


@pytest.mark.parametrize("case", ["removed", "changed", "late", "link", "unchanged", "absent"])
def test_verified_scratch_retirement_rechecks_optional_delivery(monkeypatch, tmp_path, case):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Private .62 replacement required")
    trusted = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    media = tmp_path.resolve() / "media"
    media.mkdir()
    output = media.parent / "evidence"
    program = media / build.NAME
    raw = build.program(trusted)
    original = build.program
    monkeypatch.setattr(build, "program", lambda root: original(trusted) if root == media else pytest.fail())
    if case not in ("absent", "late"):
        program.write_bytes(raw)
    before = lab._queue(media)
    monkeypatch.setattr(lab.institution, "check_station", lambda *a: {})
    monkeypatch.setattr(lab.institution, "check_lab_tools", lambda *a: {})
    marker = b"owned temporary fixture"

    def exercise(project, path, work, modules):
        assert path == media and modules == ("queue_cleanup",)
        (work / "fixture").write_bytes(marker)
        if case in ("removed", "link"):
            program.rename(media / "saved")
            if case == "link":
                program.symlink_to(media / "saved")
        elif case == "late":
            program.write_bytes(raw)
        elif case == "changed":
            program.write_bytes(b"changed")
        return 1

    monkeypatch.setattr(lab.qa_run, "run_tests", exercise)
    args = media, output, ("queue_cleanup",), {}, {}, None, before
    if case in ("absent", "unchanged"):
        result = lab._batch(*args)
        assert result["scratch_removed"] and result["temporary_file_bytes"] == len(marker)
        assert {entry.name for entry in output.iterdir()} == {"verified.json", "summary.json"}
        assert lab._queue(media) == before
    else:
        with pytest.raises((OSError, ValueError)):
            lab._batch(*args)
        assert not (output / "summary.json").exists()
        assert not (output / "verified.json").exists()
        only, = output.glob("work-*/fixture")
        assert only.read_bytes() == marker
