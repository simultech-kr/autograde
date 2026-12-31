"""Offline evidence must follow the actual classroom copies and both source keys."""
import json

import pytest

from scripts import teaching_notice_review as review


@pytest.fixture
def copies(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    records = [dict(key=k, title=k + " (parent)", source=f"https://example.invalid/{k}",
                    sha256=review.digest(k.encode())) for k in [*review.CHECKS, *map(str, range(8))]]
    rows = [dict(name=r["key"], group="browser", status="pending", review_required=True,
                 version="", evidence=r["sha256"], origin=r["source"]) for r in reversed(records[:6])]
    rows.append(dict(group="server", name="PRIVATE-server"))
    listing = root / review.hub.STUDIO / review.TARGETS
    listing.parent.mkdir(parents=True)
    raw = json.dumps(dict(release=review.pack.RELEASE, components=rows)).encode()
    listing.write_bytes(raw)
    monkeypatch.setitem(review.hub.SERVER_FILES, review.TARGETS, review.digest(raw))

    bundle = review.pack.portal.notice_bundle
    inventory = json.dumps(dict(release=review.pack.RELEASE, notices=records)).encode()
    notices = bundle({"inventory.json": inventory})
    monkeypatch.setattr(review.pack, "review", lambda _: notices)
    student = b"student"
    members = {review.NOTICES: notices, review.pack.STUDENT: student, "teacher.zip": b"PRIVATE-answers"}
    faculty = bundle(members)
    pins = {"faculty/" + path: review.digest(data) for path, data in members.items()}
    pins.update({review.hub.FACULTY: review.digest(faculty), review.pack.STUDENT: review.digest(student)})
    monkeypatch.setattr(review.hub, "LESSON", pins)
    return root, faculty, student


def test_review_binds_the_two_copies_and_institution_list_without_private_text(copies):
    text = review.review(*copies).decode()
    assert text == review.review(*copies).decode()
    assert "확인 필요 6건" in text and "실제 포함 버전은 미확인" in text
    assert "PRIVATE" not in text and str(copies[0]) not in text
    for key in review.CHECKS:
        assert text.count(f"`notices/{key}.txt`") == 1
    for pin in (review.digest(copies[1]), review.digest(copies[2]), review.hub.SERVER_FILES[review.TARGETS]):
        assert pin in text


@pytest.mark.parametrize("part", [1, 2])
def test_no_unverified_inputs_opened(copies, monkeypatch, part):
    args = list(copies)
    args[part] += b"changed"
    monkeypatch.setattr(review, "ZipFile", lambda *_: pytest.fail("opened before checking both copies"))
    with pytest.raises(ValueError, match="배포 파일"):
        review.review(*args)


def test_different_student_copy_and_unreproducible_notices_are_rejected(copies, monkeypatch):
    monkeypatch.setitem(review.hub.LESSON, review.pack.STUDENT, review.digest(b"other"))
    with pytest.raises(ValueError, match="학생용 사본"):
        review.review(*copies[:2], b"other")
    monkeypatch.setitem(review.hub.LESSON, review.pack.STUDENT, review.digest(copies[2]))
    monkeypatch.setattr(review.pack, "review", lambda _: b"changed")
    with pytest.raises(ValueError, match="동봉본"):
        review.review(*copies)


@pytest.mark.parametrize("change", ["origin", "evidence", "duplicate", "status", "version", "release", "unpinned"])
def test_review_requires_current_pending_items_with_matching_sources_and_digests(copies, monkeypatch, change):
    path = copies[0] / review.hub.STUDIO / review.TARGETS
    report = json.loads(path.read_bytes())
    rows = report["components"]
    if change == "duplicate":
        rows[0] = rows[1]
    elif change == "release":
        report["release"] = "previous"
    elif change != "unpinned":
        rows[0][change] = "changed"
    raw = json.dumps(report, indent=1).encode()
    path.write_bytes(raw)
    if change != "unpinned":
        monkeypatch.setitem(review.hub.SERVER_FILES, review.TARGETS, review.digest(raw))
    with pytest.raises(ValueError, match="기관|배포판"):
        review.review(*copies)
