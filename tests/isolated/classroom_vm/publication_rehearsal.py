"""Run the installed backup and an offline restore rehearsal on a stopped synthetic class."""
import json
from pathlib import Path


def rehearse(home, edition, command, options, py, root, run, digest):
    vault = home / ("vault-" + edition)
    vault.mkdir(mode=0o700)
    response = json.loads(run([*command, "backup", *options, "--destination", vault]).splitlines()[-1])
    saved = response["result"]
    assert response["ok"] and saved["backup"] == "completed"
    archive = Path(saved["archive"])
    assert archive.resolve(strict=True) == archive and archive.parent == vault
    assert digest(archive) == saved["sha256"]
    args = [py, "-IB", "-m", "autograde.operations_cli", "rehearse-restore", archive, "--sha256"]
    compare = ["--compare-data-root", root / "data"]
    run([*args, "0" * 64, *compare], deny=True)
    response = json.loads(run([*args, saved["sha256"], *compare]))
    result = response["result"]
    assert response["ok"] and result["offline_checks_passed"] and result["snapshot_id"] == saved["snapshot_id"]
    assert not result["services_started"] and not result["restored"] and not result["access_review_required"]
    assert result["checks"]["submission_history_compared"] and result["checks"]["identity_history_compared"]
    counts = result["submission_comparison"]
    assert counts == {k: dict(backup=2, reference=2, missing=0, extra=0, changed=0)
                      for k in ("receipts", "results", "published")}
    return dict(archive_verified=True, wrong_pin_rejected=True, restored=False, offline_checks_passed=True,
                identity_compared=True, counts={k: row["backup"] for k, row in counts.items()})
