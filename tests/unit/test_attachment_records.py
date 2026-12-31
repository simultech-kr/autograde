"""Verify completed classroom records without invoking Docker or an installer."""
import sys

import pytest

if sys.platform not in {"linux", "darwin"}:
    pytest.skip("POSIX packaging checks", allow_module_level=True)

from tests.isolated import verify_attachment_records as records


def check(row, edition):
    return records.check_class(row, edition, records.read("editions")["editions"][edition], records.read("package"))


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_student_download_and_restore(edition):
    assert set(check(records.read(edition), edition)) == {"first", "second"}


@pytest.mark.parametrize(("path", "value"), [
    (("panel", "after"), [34, 7, 0]),
    (("panel", "screen_sha256", "390"), "e" * 64),
    (("totals",), [126, 1, 0]),
    (("browser", "last_id_only"), False),
    (("browser", "recovery_downloads"), 0),
    (("browser", "partial_downloads"), 1),
    (("browser", "claims"), 1),
    (("browser", "submissions"), 1),
    (("browser", "external_requests"), 1),
    (("faculty_denied",), False),
    (("waves", 0, "request_ids"), 39),
    (("waves", 1, "complete"), 39),
    (("waves", 2, "seconds", "p95"), 99),
    (("verified_downloads",), 80),
])
def test_inconsistent_delivery_report_refused(path, value):
    row = records.read("standard")
    target = row["attachment_check"]
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValueError):
        check(row, "standard")


def test_missing_restored_source_refused():
    row = records.read("standard")
    row["restored"]["source_downloads"] = 79
    with pytest.raises(ValueError):
        check(row, "standard")
