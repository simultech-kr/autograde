"""Reuse a saved Python assignment across an instructor grading image upgrade."""
import pytest

from autograde.assignment_admin import AssignmentAdminService
from autograde.platform_state import PlatformConflict, PlatformStateStore
from autograde.settings import AppPaths


def test_python_review_after_runner_upgrade(tmp_path, request, isolated_image, isolated_runtime):
    replacement = request.config.getoption("--replacement-grading-image")
    if not replacement:
        pytest.skip("Supply --replacement-grading-image for the second isolated Python runner")
    assert replacement.partition("@")[2] != isolated_image.partition("@")[2]
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    course = "come2201"

    def service(image):
        return AssignmentAdminService(PlatformStateStore(paths.database), paths, grading_runtime=isolated_runtime,
                                      runner_image=image, languages=("python",))

    def validate(admin, draft_id):
        first = admin.queue_check(course, draft_id, 1, True)
        assert first["status"] == "queued"
        assert admin.queue_check(course, draft_id, 1, True)["job_id"] == first["job_id"]
        assert admin.run_one()
        checked = admin.get_check(course, first["job_id"])
        assert checked["status"] == "succeeded", checked["details"].get("error_type")
        assert [case["score"] for case in checked["details"]["cases"]] == [100, 0]
        assert admin.queue_check(course, draft_id, 1, True)["job_id"] == first["job_id"]
        assert admin.get_draft(course, draft_id)["can_publish"]
        return checked

    before = service(isolated_image)
    draft = before.create_python_workshop(course, creation_key="synthetic-python-image-upgrade")
    draft_id = draft["draft_id"]
    old = validate(before, draft_id)
    after = service(replacement)
    stale = after.get_draft(course, draft_id)
    assert stale["validation_outdated"] and not stale["can_publish"]
    with pytest.raises(PlatformConflict, match="환경이 현재 설정과 다릅니다"):
        after.publish(course, draft_id, 1)
    new = validate(after, draft_id)
    assert old["job_id"] != new["job_id"]
    assert after.get_check(course, old["job_id"]) == old
    assert after.get_draft(course, draft_id)["uploads"] == draft["uploads"]
    release = after.publish(course, draft_id, 1)
    assert release.assignment_id == new["assignment_id"] and release.runner_image == replacement and release.ready
    assert not after.state.get_bundle_assignment(old["assignment_id"]).ready
