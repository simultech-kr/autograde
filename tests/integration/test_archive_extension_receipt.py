"""A rejected instructor review cannot end a student's active IDE submission window."""
from datetime import datetime, timedelta, timezone

import pytest

from autograde.assignment_admin import AssignmentAdminService
from autograde.domain import utc_iso
from autograde.platform_state import PlatformConflict
from autograde.settings import AppPaths
from test_course_portal import portal
from test_individual_deadline_submission import (ASSIGNMENT, COURSE, accept, answer, catalog,
                                                 clone_release, grade, grant, submit)


@pytest.mark.parametrize('bulk', [False, True])
def test_ide_receipt_while_teacher_reviews_new_extension(portal, tmp_path, bulk):
    state = portal[2][COURSE].state
    admin = AssignmentAdminService(state, AppPaths.from_value(tmp_path / "admin-data").ensure())
    now = datetime.now(timezone.utc)
    clone_release(portal, ASSIGNMENT, due_at=now - timedelta(minutes=3))
    grant(state, now + timedelta(minutes=10))
    tokens = accept(portal, ASSIGNMENT)

    def reviewed():
        if bulk:
            return admin.preview_release_batch(COURSE, "archive", [ASSIGNMENT])["fingerprint"]
        return admin.archive_impact(COURSE, ASSIGNMENT)["revision"]

    def archive(review):
        if bulk:
            admin.apply_release_batch(COURSE, "archive", [ASSIGNMENT], review, confirm_extensions=True)
        else:
            admin.archive_release(COURSE, ASSIGNMENT, extension_revision=review)

    earlier = reviewed()
    more = now + timedelta(minutes=15)
    grant(state, more)
    with pytest.raises(PlatformConflict):
        archive(earlier)
    assert catalog(portal, tokens)[0]["can_submit"]
    code = answer(portal, tmp_path)
    status, accepted = submit(portal, tokens, code, "late")
    assert status == 202
    sid = accepted["submission"]["submission_id"]
    initial = state.get_bundle_receipt(sid)
    assert initial.due_at == utc_iso(more)

    archive(reviewed())
    entry, = catalog(portal, tokens)
    assert entry["status"] == "unavailable" and not entry["can_submit"]
    assert submit(portal, tokens, code, "after-archive")[0] == 403
    assert state.get_bundle_receipt(sid) == initial
    assert grade(state, tmp_path, sid, clock=datetime.now(timezone.utc)) == ["published"]
    assert state.get_bundle_receipt(sid) == initial
