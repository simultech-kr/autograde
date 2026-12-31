"""Detached final backups must never acquire a fictitious latest-data comparison."""
from hashlib import sha256

import pytest

from scripts.portal_setup import continuity, ide_recovery as ide


SID = "20261227T140501Z-123456789abc"
DIGEST = "9" * 64
RELEASE = "campus-ffffffffffffffff"
COUNTS = ("history_counts", "official", "roster_counts", "ide_history")


def proof(*, reports=True):
    history = dict(assignments=1, submission_receipts=3, material_objects=1, reference_closures=1)
    if reports:
        history.update(report_templates=1, report_revisions=2)
    record = dict(
        schema="autograde.final-backup.v1", snapshot_id=SID, archive_sha256=DIGEST,
        release_sha256=sha256(RELEASE.encode()).hexdigest(), closure_sha256="a" * 64,
        sealed_utc="2026-12-27T14:06:00Z", history_counts=history,
        official=dict(receipts=3, results=2, published=1),
        roster_counts=dict.fromkeys(ide.TABLES, 1),
        ide_history=dict(learning_checkpoints=2, ide_extension_releases=2, ide_extensions_published=1),
    )
    # Start each mutation from a record the .61 reader accepts.
    continuity.validate(record, SID, DIGEST, RELEASE)
    return record


@pytest.mark.parametrize("field,value", [
    ("schema", "autograde.final-backup.v2"), ("snapshot_id", "20261227T140502Z-123456789abc"),
    ("archive_sha256", "8" * 64), ("release_sha256", "f" * 64),
    ("closure_sha256", "g" * 64), ("closure_sha256", "a" * 63), ("closure_sha256", None),
    ("sealed_utc", "2026-02-30T14:06:00Z"), ("sealed_utc", "2026-1-2T14:06:00Z"),
    ("sealed_utc", "2026-12-27T14:06:00+00:00"), ("sealed_utc", None),
    ("student_key", "not-an-aggregate"),
])
def test_proof_rejects_wrong_binding_format_or_private_fields(field, value):
    record = proof()
    record[field] = value
    with pytest.raises(ValueError):
        continuity.validate(record, SID, DIGEST, RELEASE)


def test_proof_requires_each_header_and_count_group():
    record = proof()
    for key in record:
        incomplete = record.copy()
        del incomplete[key]
        with pytest.raises(ValueError):
            continuity.validate(incomplete, SID, DIGEST, RELEASE)


@pytest.mark.parametrize("sid,digest", [
    (SID + "-copy", DIGEST), (SID, "9" * 63), (SID, "g" * 64),
])
def test_matching_malformed_archive_identifiers_are_still_rejected(sid, digest):
    record = dict(proof(), snapshot_id=sid, archive_sha256=digest)
    with pytest.raises(ValueError):
        continuity.validate(record, sid, digest, RELEASE)


@pytest.mark.parametrize("group", COUNTS)
def test_proof_requires_the_exact_count_schema(group):
    record = proof()
    fields = record[group]
    for replacement in (None, [], dict(fields, student_id=1)):
        with pytest.raises(ValueError):
            continuity.validate(dict(record, **{group: replacement}), SID, DIGEST, RELEASE)
    for field in fields:
        incomplete = fields.copy()
        del incomplete[field]
        with pytest.raises(ValueError):
            continuity.validate(dict(record, **{group: incomplete}), SID, DIGEST, RELEASE)


@pytest.mark.parametrize("group", COUNTS)
@pytest.mark.parametrize("value", [True, 1.0, "1", -1, 2**53])
def test_counts_must_be_nonnegative_safe_integers(group, value):
    record = proof()
    record[group][next(iter(record[group]))] = value
    with pytest.raises(ValueError):
        continuity.validate(record, SID, DIGEST, RELEASE)


@pytest.mark.parametrize("group,field,value", [
    ("official", "published", 3), ("official", "results", 4),
    ("history_counts", "submission_receipts", 4), ("ide_history", "ide_extensions_published", 3),
])
def test_proof_rejects_impossible_totals(group, field, value):
    record = proof()
    record[group][field] = value
    with pytest.raises(ValueError):
        continuity.validate(record, SID, DIGEST, RELEASE)


def detached(restored, *, reports=True):
    record = proof(reports=reports)
    checks = dict(
        record["history_counts"], **record["ide_history"], closure_history_source="record",
        closure_history_compared=True, external_digest_checked=True, legacy_roster_omitted=False,
        identity_history_compared=False, submission_history_compared=False, seat_history_compared=False,
        assignment_history_compared=False, checkpoint_history_compared=False, extension_history_compared=False,
    )
    if reports:
        checks.update(report_history_compared=False)
    reply = dict(snapshot_id=SID, checks=checks, restored=restored,
                 access_review_required=True, access_review_confirmed=restored)
    if restored:
        reply.update(started=False, release_id=RELEASE, restored_course_count=1)
    else:
        reply.update(services_started=False, offline_checks_passed=True, submission_comparison=None)
    continuity.match(reply, record, restored=restored)
    return reply, record


@pytest.mark.parametrize("restored", [False, True])
def test_detached_result_requires_exact_manual_review_and_stopped_service_flags(restored):
    reply, record = detached(restored)
    for key, expected in reply.items():
        if type(expected) is not bool:
            continue
        for wrong in (not expected, int(expected), None):
            with pytest.raises(ValueError):
                continuity.match(dict(reply, **{key: wrong}), record, restored=restored)
    for wrong in (dict(snapshot_id="20261227T140502Z-123456789abc"), dict(checks=None)):
        with pytest.raises(ValueError):
            continuity.match(dict(reply, **wrong), record, restored=restored)


@pytest.mark.parametrize("restored", [False, True])
def test_partial_or_falsely_automatic_history_does_not_qualify(restored):
    reply, record = detached(restored)
    checks = reply["checks"]
    for key, expected in checks.items():
        if key == "legacy_roster_omitted":
            continue
        missing = checks.copy()
        del missing[key]
        if key == "closure_history_source":
            invalid = ["installation", "none"]
        elif type(expected) is bool:
            invalid = [not expected, int(expected)]
        else:
            invalid = [expected + 1, float(expected)]
        for changed in (missing, *(dict(checks, **{key: value}) for value in invalid)):
            with pytest.raises(ValueError):
                continuity.match(dict(reply, checks=changed), record, restored=restored)


def test_detached_rehearsal_must_explicitly_disclaim_submission_comparison():
    reply, record = detached(False)
    del reply["submission_comparison"]
    with pytest.raises(ValueError):
        continuity.match(reply, record, restored=False)
    reply["submission_comparison"] = {"receipts": {"missing": 0}}
    with pytest.raises(ValueError):
        continuity.match(reply, record, restored=False)


@pytest.mark.parametrize("field,value", [
    ("release_id", "other-campus-ffffffffffffffff"), ("release_id", None),
    ("restored_course_count", True), ("restored_course_count", -1), ("restored_course_count", 2**53),
    ("restored_course_count", None),
])
def test_restore_must_bind_its_release_and_include_valid_course_counts(field, value):
    reply, record = detached(True)
    reply[field] = value
    with pytest.raises(ValueError):
        continuity.match(reply, record, restored=True)


@pytest.mark.parametrize("restored", [False, True])
def test_detached_result_cannot_gain_or_lose_a_report_history(restored):
    for reports in (False, True):
        _, record = detached(restored, reports=reports)
        reply, _ = detached(restored, reports=not reports)
        with pytest.raises(ValueError):
            continuity.match(reply, record, restored=restored)
