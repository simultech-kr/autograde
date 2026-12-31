"""Verify that the four archived maintenance exercises retain their exact outcomes."""
from pathlib import Path
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional update evidence requires macOS or Linux", allow_module_level=True)


@pytest.fixture
def evidence(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_interruptions_update as checker

    proof = checker.read("package.json")
    assert proof.pop("installed_now") is False
    assert proof.pop("media_verified") is True
    return checker, proof


def test_existing_records_are_consistent(evidence):
    checker, proof = evidence
    checker._exact(checker.read("reuse.json"), dict(proof, **checker.records(proof),
                                                    installed_now=False, media_verified=True))


@pytest.mark.parametrize("file,field,replacement", [
    ("package", "installed_now", 0),
    ("package", "updater_sha256", "0" * 64),
    ("standard", "switches.1.backup_checks", 1),
    ("standard", "switches.1.grading_at_switch.running", 1),
    ("standard", "comparisons.0.offline_match", 1),
    ("standard", "resubmissions.previous_best", [60, 100]),
    ("standard", "routes.4.https.next", False),
    ("google", "report_update.submission_delta", 1),
    ("google", "report_update.previous_student_cookies_rejected", False),
    ("google", "switches.2.proxy_changed", True),
    ("google", "after_restore.deadline_grants", 1),
    ("google", "retained_empty_directories", 0),
    ("google", "bytes", True),
    ("incident-standard", "unresolved.1", 0),
    ("incident-standard", "synthetic_result", 0),
    ("incident-standard", "recovery.same_receipt", False),
    ("incident-google", "switches.0.grading_at_switch.interrupted", 0),
    ("incident-google", "recovery.duplicate_status", 200),
    ("incident-google", "recovery.teacher_denied", 200),
    ("incident-google", "recovery.stale_backup_rejected", False),
    ("incident-google", "retries", True),
    ("guide", "browser.external_requests", False),
    ("guide", "browser.extra_field", "unexpected"),
    ("guide", "browser.widths.0", 640),
    ("guide", "bash", {}),
    ("regression", "modules.8", "unrelated"),
    ("regression", "skipped", False),
    ("regression", "production_approved", True),
])
def test_inconsistent_outcome_cannot_pass_record_verification(evidence, monkeypatch, file, field, replacement):
    checker, proof = evidence
    original = checker.read
    target = file + ".json"
    changed = original(target)
    current = changed
    *parts, final = [int(p) if p.isdigit() else p for p in field.split(".")]
    for part in parts:
        current = current[part]
    current[final] = replacement
    monkeypatch.setattr(checker, "read", lambda name: changed if name == target else original(name))
    with pytest.raises(AssertionError):
        checker.records(proof)
