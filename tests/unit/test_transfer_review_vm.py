"""Offline tests of the two-guest release review and its per-student assertions."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

pytest.importorskip("pwd")
_original = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_transfer_review as review
    import transfer_lesson as lesson
finally:
    sys.path[:] = _original

BASE = "/courses/synthetic/instructor"
CSV = ("학번,이름,연습,총점\r\n990001,,60.0,60.0\r\n990002,,,\r\n").encode("utf-8-sig")
DIGEST = sha256(CSV).hexdigest()


class Teacher:
    """Only accept the two signed URLs in the synthetic instructor page."""
    def __init__(self, body=CSV, *, change=None):
        self.body = body
        self.change = change
        self.downloaded = []

    def request(self, url):
        for policy in ("latest", "best"):
            root = BASE + "/semester-results"
            link = f"{root}/grades.csv?policy={policy}&scope=all&snapshot=test-{policy}"
            if url == root + "?policy=" + policy:
                anchor = '<a href="' + link.replace("&", "&amp;") + '">CSV</a>'
                distractor = anchor.replace("scope=all", "scope=student")
                return (distractor + (self.change(anchor) if self.change else anchor)).encode()
            if url == link:
                self.downloaded.append(policy)
                return self.body[policy] if isinstance(self.body, dict) else self.body
        raise AssertionError("Unexpected export URL")


def test_both_policies_preserve_non_submission_as_blank():
    teacher = Teacher()
    assert lesson.semester(teacher, BASE) == DIGEST
    assert teacher.downloaded == ["latest", "best"]


@pytest.mark.parametrize("a,b", [
    ("60.0,60.0", "59,59"), ("60.0,60.0", "60.0,59.0"), ("990002,,,", "990002,,0,0"),
    ("990002,,,", "990001,,,"), ("990001,,", "990001," + lesson.NOTE + ","),
    ("990002,,,", "990002,,,\r\n990003,,,"), ("연습", ""), ("학번", "ID"),
    ("990002,,,\r\n", ""),
])
def test_even_two_matching_csv_files_cannot_hide_incorrect_results(a, b):
    bad = CSV.replace(a.encode(), b.encode())
    assert bad != CSV
    with pytest.raises((ValueError, AssertionError)):
        lesson.semester(Teacher(bad), BASE)


def test_correct_values_but_different_rows_across_policies_are_rejected():
    changed = CSV.replace(b"990002,,,", b"990002,alternate,,")
    with pytest.raises((AssertionError, ValueError)):
        lesson.semester(Teacher({"best": changed, "latest": CSV}), BASE)


@pytest.mark.parametrize("change", [
    lambda link: "",
    lambda link: link * 2,
    lambda link: link.replace("snapshot=", "missing="),
    lambda link: link.replace("policy=latest", "policy=best"),
    lambda link: link.replace('href="/', 'href="https://outside.invalid/'),
])
def test_bad_grade_links_are_rejected_before_download(change):
    teacher = Teacher(change=change)
    with pytest.raises((AssertionError, ValueError, KeyError)):
        lesson.semester(teacher, BASE)
    assert teacher.downloaded == []


def clients(before):
    saved = {"live": "current", "materials": {lesson.OWNER: ["a", 2], lesson.OTHER: ["b", 3]},
             "archived": ["old", 4]}
    clients = {}
    for key, (mid, revision) in saved["materials"].items():
        grade, attendance = lesson.MARKS[key]
        item = dict(id=mid, revision=revision, file_revision=1, availability="open", requested=not before,
                    filename=key + ".pdf", download_path=f"/student/api/course/synthetic/materials/{mid}/download")
        view = dict(student_key=key, csrf="csrf-" + key, materials={"total": 1, "items": [item]},
                    gradebook=dict(publication_id="current", title="확정 성적", items=[
                        dict(key="column_2", label="중간고사", value=grade),
                        dict(key="column_3", label="출석", value=attendance)]))
        clients[key] = Student(view), None
    return clients, saved


class Student:
    def __init__(self, view):
        self.view = view
        self.calls = []
        self.unauthorized = {"error": {"code": "not_found"}}
        self.content = lesson.pdf(self.view["student_key"])

    def student(self, path):
        assert path == "course/synthetic"
        return self.view

    def request(self, url, *, form, status=200):
        assert form["csrf"] == self.view["csrf"] and form["file_revision"] == 1
        mid = url.split("/")[-2]
        assert url == f"/student/api/course/synthetic/materials/{mid}/download"
        assert form["revision"] == {"a": 2, "b": 3, "old": 4}[mid]
        self.calls.append((mid, status))
        return self.content if status == 200 else self.unauthorized


@pytest.mark.parametrize("before", [True, False])
def test_student_checks_cover_both_recipients_and_the_withdrawn_file(before):
    portals, saved = clients(before)
    lesson.verify("synthetic", portals, saved, before)
    assert portals[lesson.OWNER][0].calls == [("a", 200), ("b", 404), ("old", 404)]
    assert portals[lesson.OTHER][0].calls == [("b", 200), ("a", 404), ("old", 404)]


@pytest.mark.parametrize("change", ["owner", "draft", "other_row", "missing_to_zero", "note",
                                    "prior_receipt", "filename", "content", "denial", "extra"])
def test_student_authorization_and_privacy_must_survive_restore(change):
    portals, saved = clients(False)
    current, other = (portals[key][0] for key in lesson.MARKS)
    book, listing = current.view["gradebook"], current.view["materials"]
    if change == "owner":
        current.view["student_key"] = lesson.OTHER
    elif change == "draft":
        book["publication_id"] = "draft"
    elif change == "other_row":
        book["items"] = other.view["gradebook"]["items"]
    elif change == "missing_to_zero":
        book["items"][1]["value"] = 0
    elif change == "note":
        book["private"] = lesson.NOTE
    elif change == "prior_receipt":
        listing["items"][0]["requested"] = False
    elif change == "filename":
        listing["items"][0]["filename"] = lesson.OTHER + ".pdf"
    elif change == "content":
        current.content = other.content
    elif change == "denial":
        current.unauthorized = {"error": {"code": "invalid_csrf"}}
    else:
        listing["items"].append(other.view["materials"]["items"][0])
    with pytest.raises((AssertionError, ValueError)):
        lesson.verify("synthetic", portals, saved, False)


@pytest.fixture
def common():
    return {"boot_candidate.py": (review.HERE / "boot_candidate.py").read_bytes(),
            "transfer_lesson.py": (review.HERE / "transfer_lesson.py").read_bytes(),
            "Autograde-Transfer.pyz": b"isolated checker input"}


@pytest.fixture
def evidence():
    shared = dict(transfer="3"*64, systemd=255, docker="29.1.3")
    rows = [dict(shared, score=60, length=12, machine="a"*64, boot="b"*64, cert="c"*64,
                 archive="d"*64, proof="f"*64),
            dict(shared, score=100, checked_receipts=2, machine="6"*64, boot="7"*64, cert="8"*64)]
    records = []
    for phase, row, events in zip(("before", "after"), rows, review.move.EVENTS):
        raw = json.dumps(row, sort_keys=True, separators=(",", ":"))
        lines = ["[boot] " + event for event in events]
        lines.insert(events.index("graded-60" if phase == "before" else "ready") + 1,
                     "[publication] " + phase + "-" + DIGEST)
        if phase == "before":
            lines.insert(lines.index("[boot] checked-source"), "[publication] stale-blocked")
        lines += ["[boot] proof-" + sha256(raw.encode()).hexdigest(), "VZ OK", "STOP"]
        records.append(dict(serial="\n".join(lines) + "\n", raw=raw))
    return records


def test_transfer_review_binds_both_guests_to_the_checked_lesson(common, evidence):
    verdict = review.verify(common, evidence)
    assert verdict["passed"] and not verdict["production_approved"]
    assert verdict["synthetic_students"] == 2 and verdict["csv_policies"] == ["latest", "best"]
    assert verdict["csv_sha256"] == DIGEST
    assert all(verdict[k] is True for k in ("teacher_mfa", "private_columns_excluded", "cross_student_denied",
                                             "withdrawn_material_denied", "stale_request_history_blocked"))
    for side in ("source", "target"):
        assert verdict[side]["transfer_lesson.py"] == sha256(common["transfer_lesson.py"]).hexdigest()
    assert verdict["source"]["controller.py"] != verdict["target"]["controller.py"]


@pytest.mark.parametrize("step,old,replacement", [
    (0, "before-", "after-"), (1, "after-", "before-"), (0, DIGEST, DIGEST.upper()),
    (1, DIGEST, "f"*64), (0, DIGEST, DIGEST[:-1]), (0, "[publication] stale-blocked\n", ""),
    (1, "VZ OK", "[publication] stale-blocked\nVZ OK"),
    (0, "stale-blocked", "stale-blocked\n[publication] stale-blocked"),
    (0, "[boot] checked-source\n", ""), (1, "STOP", "HALT"),
])
def test_transfer_rejects_missing_or_altered_publication_and_boot_proof(common, evidence, step, old, replacement):
    serial = evidence[step]["serial"]
    assert old in serial
    evidence[step]["serial"] = serial.replace(old, replacement)
    with pytest.raises(ValueError):
        review.verify(common, evidence)


@pytest.mark.parametrize("change", ["none", "helper", "checker", "diagnostic", "csv", "review", "cleanup", "size"])
def test_replay_only_accepts_the_same_complete_run(common, evidence, tmp_path, monkeypatch, change):
    monkeypatch.setattr(review, "material", lambda _: common)
    verified = dict(review.verify(common, evidence), temporary_file_bytes=30 << 30)
    summary = dict(verified, scratch_removed=True)
    if change == "helper":
        common["transfer_lesson.py"] += b"# changed"
    elif change == "checker":
        common["Autograde-Transfer.pyz"] += b"changed"
    elif change == "diagnostic":
        evidence[1]["serial"] = "another run\n" + evidence[1]["serial"]
    elif change == "csv":
        summary["csv_sha256"] = "0"*64
    elif change == "review":
        verified["teacher_mfa"] = False
    elif change == "cleanup":
        summary["scratch_removed"] = False
    elif change == "size":
        summary["temporary_file_bytes"] = verified["temporary_file_bytes"] = 0
    for name, data in (("evidence", evidence), ("verified", verified), ("summary", summary)):
        (tmp_path / (name + ".json")).write_bytes(review.move.encode(data))
    if change == "none":
        assert review.replay(tmp_path, None) == verified
    else:
        with pytest.raises(ValueError):
            review.replay(tmp_path, None)


def test_no_empty_export_fingerprint_even_if_both_servers_agree(common, evidence):
    for guest in evidence:
        guest["serial"] = guest["serial"].replace(DIGEST, "0" * 64)
    with pytest.raises(ValueError):
        review.verify(common, evidence)
