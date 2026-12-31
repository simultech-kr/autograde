"""Opt-in. Exercise the two installed servers against generated offline classroom copies."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import time

import pytest

with pytest.MonkeyPatch.context() as mp:
    mp.syspath_prepend(str(Path(__file__).resolve().parents[1] / "unit"))
    import test_restore_lab_reports as helpers
    from test_restore_lab_reports import _publish, publish, classroom, room, lab  # noqa: F401


def test_rehearse_and_restore_installed_wheel(request, tmp_path):
    current, baseline = [request.config.getoption(name) for name in
                         ("--recovery-python", "--recovery-baseline-python")]
    if not current and not baseline:
        pytest.skip("Specify trusted Python executables of both local installations")
    assert current and baseline
    current, baseline = Path(current).absolute(), Path(baseline).absolute()
    assert current != baseline and current.is_file() and baseline.is_file()
    # Use the synthetic course only when both installed interpreters were supplied.
    lab = request.getfixturevalue("lab")
    root = lab.admin.paths.root
    folder = tmp_path / "vault"

    def launch(py, *args, ok=True):
        p = subprocess.run([py, "-IB", *args], cwd=tmp_path, timeout=120, capture_output=True,
                           env={"PATH": os.environ["PATH"], "HOME": str(tmp_path)})
        assert p.returncode == (0 if ok else 1), p.stderr[-500:]
        return json.loads(p.stdout)

    def snapshot(py):
        return launch(py, "-c", """
import json, sys
from pathlib import Path
import autograde
from autograde.deployment_backup import create_snapshot
from autograde.settings import AppPaths
assert Path(autograde.__file__).is_relative_to(Path(sys.prefix))
print(json.dumps(create_snapshot(AppPaths(Path(sys.argv[1])), Path(sys.argv[2]))))
""", root, folder)

    def rehearse(saved, name, *, error=None):
        path = tmp_path / (name + ".html")
        data = launch(current, "-m", "autograde.operations_cli", "rehearse-restore", saved["archive"],
                      "--sha256", saved["sha256"], "--compare-data-root", root, "--report", path,
                      ok=not error)
        assert data.get("error") == error and data["report_written"]
        body = path.read_text(encoding="utf-8")
        for marker in ("private marker", "990001", "bsub_", str(tmp_path), "test-draft", "AK1-"):
            assert marker not in body
        return data

    helpers.grant(lab)
    sid = helpers.submit(lab, helpers.form(lab)).body["result"]["submission_id"]
    helpers.draft(lab, "test-draft version 1", sid=sid)
    old = snapshot(baseline)
    first = rehearse(old, "before")
    assert first["result"]["checks"]["report_revisions"] == 1
    helpers.draft(lab, "test-draft version 2", sid=sid)
    helpers.configure(lab, enabled=False)
    rejected = rehearse(old, "stale", error="report_history_mismatch")
    assert "submission_comparison" not in rejected
    saved = snapshot(current)
    latest = rehearse(saved, "after")
    assert latest["result"]["checks"]["report_history_compared"]
    assert latest["result"]["checks"]["report_revisions"] == 2
    assert latest["result"]["submission_comparison"]["receipts"]["reference"] == 1
    before = root.rename(tmp_path / "preserved")
    start = time.monotonic()
    response = launch(current, "-m", "autograde.operations_cli", "restore", saved["archive"],
                      "--sha256", saved["sha256"], "--target", root, "--compare-data-root", before)
    duration = time.monotonic() - start
    assert response["result"]["restored"]
    assert response["result"]["checks"]["report_revisions"] == 2
    # The second comparison reopens the restored installation. The old copy
    # stays intact and is never used as a restore destination.
    check = rehearse(saved, "restored")
    assert check["result"]["checks"]["report_history_compared"]
    assert sha256(Path(saved["archive"]).read_bytes()).hexdigest() == saved["sha256"]
    print(json.dumps(dict(synthetic=True, earlier_backup_compatible=True, stale_refused=True,
                          report_revisions=2, submission_receipts=1, services_started=False,
                          installed_restore_seconds=round(duration, 3), restored_history_matches=True,
                          snapshot_sha256_matches=True), sort_keys=True))
