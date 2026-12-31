"""Compare a synthetic student's authenticated records across a portal switch."""
import json
import re
from base64 import urlsafe_b64encode
from hashlib import sha256

import institution_capacity as seats
import seat_publications as publications


def _fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _records(demo, app, course, assignment, student, password, first_submission=None):
    if not __debug__ or student != "990001" or not re.fullmatch(
            r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", app.web.public_base_url):
        raise ValueError("Use the isolated synthetic student and loopback HTTPS")
    assert re.fullmatch("[a-z0-9_-]{1,96}", course) and re.fullmatch("[A-Za-z0-9_-]{1,256}", assignment)
    portal, csrf = seats._login(demo, app.web, student, password)
    path = "/student/api/course/" + course
    current = portal.request(path)["result"]
    assert current["student_key"] == student and current["course"]["course_key"] == course
    csrf_course = current["csrf"]

    # The other student's row and the instructor's unpublished column must remain private.
    book = current["gradebook"]
    score, marker = publications.MARKS[0]
    assert [(i["label"], str(i["value"])) for i in book["items"]] == [
        ("중간고사", str(score)), ("개인 확인 문구", marker)]
    assert all(value not in json.dumps(book) for value in (publications.PRIVATE, publications.MARKS[1][1]))
    item, = current["materials"]["items"]
    assert item["title"] == publications.MATERIAL_TITLE and item["filename"] == student + ".pdf"
    assert re.fullmatch(re.escape(path) + "/materials/mat_[a-f0-9]{32}/download", item["download_path"])
    pdf = portal.request(item["download_path"], form={
        "csrf": csrf_course, "revision": str(item["revision"]), "file_revision": str(item["file_revision"])})
    assert pdf == publications.pdf(student)

    privacy = path + "/privacy"
    consent = portal.request(privacy)["result"]
    assert consent["course_key"] == course and consent["student_key"] == student
    if first_submission is not None:
        assert consent["decision"] == "unanswered" and not consent["history"]
        # A stale copy after a rollback must never revive a withdrawn opt-in.
        for choice in ("granted", "declined"):
            consent = portal.request(privacy, form={
                "csrf": csrf_course, "decision": choice, "policy_version": consent["policy"]["version"],
                "revision": str(consent["revision"])})["result"]
            assert consent["decision"] == choice
    assert consent["decision"] == "declined" and consent["research_allowed"] is False
    assert [entry["decision"] for entry in consent["history"]] == ["declined", "granted"]

    def report(action, **fields):
        reply = portal.request(path + "/assignments/" + assignment + "/report",
                               form=dict(action=action, csrf=csrf_course, **fields))["result"]
        assert reply["student_key"] == student and reply["course_key"] == course and reply["assignment_id"] == assignment
        return reply

    first = "## 실습 관찰\n반납 시간이 바뀔 때 요금을 비교한다."
    second = first + "\n\n경계값은 첫 제출 코드에서 확인했다."
    if first_submission is not None:
        initial = report("load")
        assert not initial["history"] and not initial["head"] and initial["editable"]
        blocks = initial["blocks"]
        assert blocks[0]["title"] == publications.REPORT_TITLE
        base = ""
        for revision, text in enumerate((first, second), 1):
            blocks[0]["markdown"] = text
            if revision == 2:
                blocks[0]["evidence"] = {"kind": "submission", "submission_id": first_submission}
            raw = json.dumps(blocks, separators=(",", ":"), ensure_ascii=False).encode()
            saved = report("save", blocks=urlsafe_b64encode(raw).rstrip(b"=").decode(),
                           base=base, template_version=str(initial["template_version"]))
            assert saved["head"] == saved["commit"] != base and len(saved["history"]) == revision
            base = saved["head"]

    latest = report("load")
    head, prior = latest["history"]
    assert (head["version"], prior["version"]) == (2, 1) and head["commit"] == latest["head"] == latest["commit"]
    original = report("version", commit=prior["commit"])
    assert original["head"] == latest["head"] and original["commit"] == prior["commit"]
    assert original["blocks"][0]["markdown"] == first and original["blocks"][0]["evidence"] is None
    assert latest["blocks"][0]["markdown"] == second
    link = latest["blocks"][0]["evidence"]
    assert link["kind"] == "submission" and link["score"] == link["max_score"] == 100
    if first_submission is not None:
        assert link["submission_id"] == first_submission
    assert report("source", submission_id=link["submission_id"])["evidence"] == link
    portal.request("/student/api/logout", form={"csrf": csrf})
    # Neither download counters nor the list of other, later submissions
    # belongs to the immutable record. Never persist student data or tokens.
    return _fingerprint([current["course"], book, item["id"], item["revision"], item["file_revision"],
                         consent["revision"], consent["policy"]["version"], consent["history"],
                         latest["template_version"], latest["history"], original["blocks"], latest["blocks"]])


def create(demo, app, course, assignment, student, password, submission_id):
    if not submission_id:
        raise ValueError("A published submission is required")
    return _records(demo, app, course, assignment, student, password, submission_id)


def verify(demo, app, course, assignment, student, password, state):
    assert _records(demo, app, course, assignment, student, password) == state
