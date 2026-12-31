"""Render the operator AJAX views from real changes to isolated IDE records."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "tests/unit"), str(Path(__file__).resolve().parent)]
from autograde.course_admin import CourseAdminService
from autograde.deployment_backup import create_snapshot
from autograde.extension_distribution import ExtensionDistribution
from autograde.learning_checkpoints import LearningCheckpointStore
from autograde.operations import OperationsService
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_bundle import BundleStore
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from scripts.maintenance.qa_run import attempt
from check_backup_readiness_ui import instructor, observed, run
from test_extension_distribution import vsix


def histories(root):
    paths = AppPaths(root / "school").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    state = PlatformStateStore(paths.database)
    courses = CourseAdminService(state)
    key = courses.create_course(code="qa101", name="QA", year=2027, semester="1")["course_key"]
    courses.set_status(key, "active")
    extensions = ExtensionDistribution(state, paths.root / "ide-extensions")
    release = extensions.upload(key, vsix(), "unlisted.vsix", "unlisted-user")["release_id"]
    extensions.publish(key, release, "unlisted-user")
    backups = root / "storage"
    backups.mkdir()
    create_snapshot(paths, backups)
    ops = OperationsService(paths, read_only_seats=True)
    assert ops.snapshot(force=True)["backup"]["coverage"] == "current"
    store = BundleStore(root / "upload")
    work = LearningCheckpointStore(paths.database.with_name(paths.database.name + ".learning-checkpoints"), store)
    source = root / "source"
    source.mkdir()
    (source / "main.py").write_text("print('student-marker')\n")
    data = store.create_from_directory(source, kind="submission").path.read_bytes()
    work.save(course_key=key, student_identity="private-seat", assignment_id="fixture",
              idempotency_key="attempt1", source=BytesIO(data), content_length=len(data),
              clock=lambda: datetime.now(timezone.utc), authorize=lambda: None)
    reports = {}

    def capture(name):
        backup = ops.snapshot(force=True)["backup"]
        assert backup["coverage"] == ("current" if name == "new_backup" else "ide_changed")
        assert backup["submission_delta"]["receipts"] == 0
        reports[name] = backup

    capture("saved")
    extensions.withdraw(key, release, "unlisted-user")
    capture("withdrawn")
    ledger, = work.root.glob("*/index.json")
    prior = ledger.read_bytes()
    ledger.write_bytes(b"[]")
    capture("unreadable")
    ledger.write_bytes(prior)
    create_snapshot(paths, backups)
    capture("new_backup")
    web = instructor(now=datetime.now(timezone.utc))
    fixtures = {name: observed(web, report["coverage"], backup=report) for name, report in reports.items()}
    text = json.dumps(fixtures, ensure_ascii=False)
    assert not any(value in text for value in
                   (release, key, "unlisted.vsix", "private-seat", "student-marker", "unlisted-user", str(root)))
    return fixtures


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2 or os.geteuid() == 0:
        raise SystemExit("Run with assertions, a regular account and a new output directory.")
    os.umask(0o077)
    output = Path(sys.argv[1]).absolute()
    with attempt(output, ROOT.parent / "output") as (root, result):
        checks = run(output / "browser", ide=True, live=histories(root))
        result.update(checks, passed=True,
                      temporary_file_bytes=sum(p.stat().st_size for p in root.rglob("*")
                                               if not p.is_symlink() and p.is_file()))
