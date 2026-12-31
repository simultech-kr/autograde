"""A release in the trash is read-only. Course privacy erasure is permanent."""
import pytest

from autograde.platform_state import PlatformAccessDenied, PlatformConflict
from autograde.rubric_engine import RubricConflict
from test_connected_rubric_assessment import (
    BASE, approve, assessment_form, basic, connected, page, post,
)
from test_course_portal import portal  # noqa: F401 - needed by connected


COURSE = 'come3105'


def trash(c):
    admin = c['ui'].assignments
    assignment = c['document']['assignment_id']
    admin.archive_release(COURSE, assignment)
    admin.delete_release(COURSE, assignment)
    assert c['ui'].catalog.get_release(COURSE, assignment)['visibility'] == 'deleted'


def restore(c):
    release = c['ui'].assignments.restore_release(COURSE, c['document']['assignment_id'])
    # Restoring teacher access must not quietly resume distribution.
    assert not release.active and not release.ready


def receipt(c):
    row, _ = c['state'].get_instructor_submission_review(course_key=COURSE, submission_id=c['sid'])
    return {key: row[key] for key in ('submission_id', 'state', 'source_digest', 'score', 'published_at')}


def records(c):
    with c['catalog'].store._connect(read_only=True) as db:
        return [tuple(row) for row in db.execute(
            'SELECT assessment_id, evidence_json, result_json FROM rubric_web_assessments '
            'WHERE course_key=? AND submission_id=? ORDER BY rowid', (COURSE, c['sid']))]


def pending_save(c):
    evaluator = c['catalog'].assessments
    course = c['courses'].get_course(COURSE)
    principal = c['identities'].authenticate(basic())
    session = {'sid': 'synthetic-lifecycle-review'}
    target = (course, principal, c['row']['rubric_id'], 1, c['sid'], session)
    _, _, ticket = evaluator.prepare(*target)
    return (*target, ticket, [])


def test_trash_blocks_approval_from_open_tab_and_direct_service_until_restored(connected):
    c = connected
    evaluator = c['catalog'].assessments
    headers, body = page(c, c['root'])
    course = c['courses'].get_course(COURSE)
    principal = c['identities'].authenticate(basic())
    row = c['row']
    original = receipt(c)
    trash(c)
    assert post(c, c['root'] + '/approve', headers, body, confirm='yes', digest=row['digest'])[0] == 409
    with pytest.raises(PlatformConflict):
        evaluator.approve(course, principal, row['rubric_id'], row['version'], row['digest'])
    assert evaluator.approval(row) is None
    assert receipt(c) == original
    restore(c)
    approve(c)
    assert evaluator.approval(row)['actor'] == principal.user_id


def test_trash_preserves_prior_review_and_grade_but_rejects_stale_save(connected):
    c = connected
    approve(c)
    original = receipt(c)
    path, headers, body, fields = assessment_form(c)
    status, saved, _ = post(c, path, headers, body, **fields)
    assert status == 303
    first = records(c)
    assert len(first) == 1
    path, headers, body, fields = assessment_form(c)
    fields['review_0_level'] = 'met'
    pending = pending_save(c)
    trash(c)

    assert post(c, path, headers, body, **fields)[0] == 409
    with pytest.raises(PlatformConflict):
        c['catalog'].assessments.save(*pending)
    assert records(c) == first
    assert b'50.00' in page(c, saved['Location'])[1]
    history = page(c, BASE + '/rubrics/history/' + c['sid'])[1]
    assert saved['Location'].encode() in history and b'50.00' in history
    assert receipt(c) == original

    restore(c)
    path, headers, body, fields = assessment_form(c)
    fields['review_0_level'] = 'met'
    assert post(c, path, headers, body, **fields)[0] == 303
    written = records(c)
    assert len(written) == 2 and written[:1] == first
    assert receipt(c) == original


def test_delete_during_source_read_is_rechecked_before_private_review_commit(connected, monkeypatch):
    c = connected
    approve(c)
    pending = pending_save(c)
    evaluator = c['catalog'].assessments
    original = receipt(c)
    source_bytes = c['artifact'].path.read_bytes()
    snapshot = evaluator.source.snapshot

    def delete_after_read(*args, **kwargs):
        result = snapshot(*args, **kwargs)
        # A second instructor deletes the assignment as the first verifies the source.
        trash(c)
        return result

    monkeypatch.setattr(evaluator.source, 'snapshot', delete_after_read)
    with pytest.raises(PlatformConflict):
        evaluator.save(*pending)
    assert c['ui'].catalog.get_release(COURSE, c['document']['assignment_id'])['visibility'] == 'deleted'
    assert records(c) == []
    assert receipt(c) == original and c['artifact'].path.read_bytes() == source_bytes
    with c['catalog'].store._connect(read_only=True) as db:
        assert not db.execute("SELECT 1 FROM rubric_audit WHERE course_key=? AND action='assessed_private_web'",
                              (COURSE,)).fetchone()


def test_archived_course_cannot_gain_approval_or_assessment_via_stale_active_object(connected):
    c = connected
    approve(c)
    pending = pending_save(c)
    course, principal = pending[:2]
    evaluator = c['catalog'].assessments
    second = c['catalog'].store.register(dict(c['document'], version=2), 'fixture')
    c['courses'].set_status(COURSE, 'archived')
    assert course['status'] == 'active' and c['courses'].get_course(COURSE)['status'] == 'archived'
    # Both the main DB's course status and the rubric privacy journal may refuse a write.
    blocked = (PlatformAccessDenied, PlatformConflict, RubricConflict)
    with pytest.raises(blocked):
        evaluator.approve(course, principal, second['rubric_id'], 2, second['digest'])
    with pytest.raises(blocked):
        evaluator.save(*pending)
    assert evaluator.approval(second) is None
    assert records(c) == []
