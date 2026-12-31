"""Use historical aggregates as in-memory schema fixtures, never as release evidence."""
import json
from pathlib import Path

import pytest

from scripts.portal_installer import field_report as field


ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets"
TOOL = "d" * 64


def fixture(edition="standard", arch="arm64"):
    result = json.loads((ASSETS / "seat107/ubuntu" / edition / "summary.json").read_bytes())
    latest = json.loads((ASSETS / f"seat113/installed-{edition}.json").read_bytes())
    for key in ("archive_sha256", "release_id", "wheel_sha256", "source_commit"):
        result["trial"][key] = latest[key]
    result["trial"]["image"] = field.image(arch)
    result.update(archive_sha256=latest["archive_sha256"], architecture=arch, kit_sha256=TOOL)
    return result


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_release_report_uses_only_verified_totals(edition, arch):
    result = fixture(edition, arch)
    field.validate(result, edition, arch, TOOL)
    html = field.render(result).decode()
    assert "수업 복원 후 제출 80건" in html and "81건" in html and "60점" in html and "100점" in html
    assert "d833beb51633" in html and result["archive_sha256"][:12] in html and TOOL[:12] in html
    assert result["trial"]["replacement"]["original"]["sha256"] not in html
    assert ("Google 로그인" in html) is (edition == "google")
    assert ("ARM64" if arch == "arm64" else "x86-64") in html
    for stage in ("first", "second"):
        for t in result["trial"][stage]["receipt_seconds"].values():
            assert f"{t:.3f}초" in html
    assert "default-src 'none'" in html and "prefers-color-scheme:dark" in html and "@media print" in html
    assert "<script" not in html and "https://" not in html
    assert field.render(result).decode() == html


@pytest.mark.parametrize("edition,arch,pin", [
    ("standard", "arm64", "0" * 64), ("google", "arm64", TOOL), ("standard", "amd64", TOOL),
    ("unknown", "arm64", TOOL), ("standard", "x86", TOOL), ("standard", {}, TOOL),
])
def test_expected_inputs_are_checked_separately(edition, arch, pin):
    with pytest.raises(ValueError):
        field.validate(fixture(), edition, arch, pin)


@pytest.mark.parametrize("field_path,invalid", [
    ("architecture", "amd64"), ("architecture", "unknown"), ("kit_sha256", "<secret>"),
    ("archive_sha256", "b" * 64), ("production_approved", 0), ("temporary_file_bytes", 2),
    ("trial.source_commit", "0" * 40), ("trial.wheel_sha256", "c" * 64), ("trial.release_id", "different"),
    ("trial.platform", "macos"), ("trial.source_files", 459.0), ("trial.image", field.image("amd64")),
    ("trial.routes.1.https.next", 1), ("trial.routes.0.internal.web", False), ("trial.routes.2", None),
    ("trial.routes.2.https.other", True), ("trial.routes", []), ("trial.published", 79),
    ("trial.verified_backup_receipts", 79), ("trial.replacement.original.source_bytes", True),
    ("trial.replacement.original.sha256", "a" * 63), ("trial.replacement.original.private", "secret"),
    ("trial.replacement.replacement_backup_receipts", 80), ("trial.replacement.student_sessions_denied", 39),
    ("trial.replacement.foreign_source_denials", 39), ("trial.replacement.resubmission_score", 100),
    ("trial.replacement.previous_best", 60), ("trial.replacement.separate_physical_host", True),
    ("trial.replacement.exports.1", "latest"), ("trial.scratch_removed", False), ("scratch_removed", False),
    ("trial.first.receipt_seconds.p95", -1), ("trial.first.receipt_seconds.max", 0.01),
    ("trial.second.max_remaining_seconds", 26), ("trial.setup_seconds.max", float("inf")),
    ("trial.drain_seconds", float("nan")), ("trial.setup_seconds.p95", False),
    ("trial.unpublished_on_stop", 41), ("trial.unpublished_on_restart", 0),
    ("trial.unpublished_on_restart", 41), ("trial.temporary_file_bytes", 1 << 63),
    ("trial.timing.submissions", 80), ("trial.timing.running_to_graded_seconds.note", "secret"),
    ("trial.timing.graded_to_publication_seconds.max", -1), ("trial.extra", "secret"), ("extra", "secret"),
])
def test_corrupt_or_unexpected_data_never_appears_in_result(field_path, invalid):
    result = fixture()
    path = [int(k) if k.isdigit() else k for k in field_path.split(".")]
    parent = result
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = invalid
    with pytest.raises(ValueError) as err:
        field.render(result)
    assert "secret" not in str(err.value)


def test_verify_does_not_accept_an_older_run_or_missing_timing():
    result = json.loads((ASSETS / "seat107/ubuntu/standard/summary.json").read_bytes())
    result["architecture"] = "arm64"
    with pytest.raises(ValueError):
        field.render(result)
    result = fixture()
    del result["trial"]["timing"]["receipt_to_publication_seconds"]
    with pytest.raises(ValueError):
        field.render(result)
