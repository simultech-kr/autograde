"""Pin the role boundary and editor release without needing private teaching materials."""
from io import BytesIO
import json
import os
from zipfile import ZipFile

import pytest

from scripts import build_professor_workshop as workshop
from scripts import check_receipt_runtime_sources as proof

receiving = workshop.receiving
posix_only = pytest.mark.skipif(os.name != "posix", reason="Offline publishing requires POSIX paths")


def test_receipt_is_specific_to_teacher_and_version():
    current = receiving.catalog(workshop.RELEASE)
    old = receiving.catalog()
    assert current.instructor == workshop.NAME
    assert receiving.AUTHOR_PIN == current.packages[current.instructor][2:]
    assert current.versions == {"instructor": workshop.RELEASE, "student": workshop.RELEASE, "institution": "R10.49.28"}
    assert current.packages[receiving.STUDENT] == old.packages[receiving.STUDENT]
    assert current.packages[receiving.OPERATIONS] == old.packages[receiving.OPERATIONS]
    assert old.packages[old.instructor][-1] == workshop.SOURCE == proof.GUIDED
    assert old.instructor not in current.packages
    assert current.packages[current.instructor][-1] != workshop.SOURCE


def test_editor_refuses_mixed_sources_before_building():
    with pytest.raises(ValueError, match="편집기"):
        workshop.editor_page(b"unrelated", b"practice")
    with pytest.raises(ValueError):
        workshop.notices.review({}, review_points=True, workshop=True)


@pytest.mark.parametrize("span", ["head before before after", "after before", "before", "before after after"])
def test_partial_template_does_not_produce_a_lesson_room(span):
    with pytest.raises(ValueError):
        workshop.section(span, "before", "after", "different")


def test_template_can_change_only_with_matching_csp():
    page = "<script>previous</script>" + workshop.lab._pin("previous")
    assert workshop.replace_block(page, "script", "next") == "<script>next</script>" + workshop.lab._pin("next")
    with pytest.raises(ValueError):
        workshop.replace_block(page, "script", "</SCRIPT>")
    with pytest.raises(ValueError):
        workshop.replace_block(page.replace("previous", "old"), "script", "new")


def test_foreign_notices_cannot_stand_in_for_editor():
    with pytest.raises(ValueError):
        proof.demo_inventory(None, guided=False, workshop=True)


@posix_only
def test_no_output_for_unknown_zip_or_changed_output(tmp_path, monkeypatch):
    file = tmp_path.resolve() / "teacher.zip"
    target = file.parent / workshop.NAME
    file.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="원본"):
        workshop.build(file, target)
    assert not target.exists()
    monkeypatch.setattr(workshop, "assemble", lambda _: {"START.html": b"changed"})
    with pytest.raises(ValueError, match="검토한"):
        workshop.build(file, target)
    assert not target.exists()


@posix_only
@pytest.mark.parametrize("change", ["missing", "extra", "tampered", "link"])
def test_folder_check_detects_changes_and_wont_overwrite(tmp_path, change):
    folder = tmp_path.resolve() / "classroom"
    data = {"student/student.zip": b"student", "professor/lab/private.zip": b"private"}
    workshop.publish(folder, data, False)
    workshop.publish(folder, data, True)
    with pytest.raises(workshop.local.Stop):
        workshop.publish(folder, data, False)
    file = folder / "student/student.zip"
    if change == "extra":
        (file.parent / "teacher.zip").write_bytes(b"private")
    elif change == "tampered":
        file.write_bytes(b"private")
    elif change == "link":
        file.unlink()
        file.symlink_to(folder / "professor/lab/private.zip")
    else:
        file.unlink()
    with pytest.raises((ValueError, workshop.local.Stop)):
        workshop.publish(folder, data, True)


@pytest.mark.parametrize("name", ["/absolute", "student/../outside", "professor//test", "custom/lesson"])
def test_published_files_must_be_scoped(tmp_path, name):
    with pytest.raises(ValueError):
        workshop.publish(tmp_path.resolve() / "new", {name: b"x"}, False)


@posix_only
def test_workshop_inventory_needs_its_own_review(monkeypatch, tmp_path):
    path = tmp_path.resolve() / workshop.NAME
    inventory = {"release": workshop.RELEASE, "runtime_match": True, "status": "pending",
                 "production_approved": False, "license_review_complete": False,
                 "independent_binary_versions_confirmed": False, "publisher_verified": False, "pages": []}
    with BytesIO() as stream:
        with ZipFile(stream, "w") as z:
            z.writestr("inventory.json", json.dumps(inventory))
        data = stream.getvalue()
    with ZipFile(path, "w") as z:
        for key in (workshop.notices.PRACTICE, *workshop.notices.PINS):
            z.writestr("lab/" + key, key)
        z.writestr("lab/Browser-Notices.zip", data)
    monkeypatch.setattr(receiving, "AUTHOR_PIN", (path.stat().st_size, workshop.digest(path.read_bytes())))

    def read(_pages, **flags):
        assert flags == {"guided": True, "review_points": True, "workshop": True}
        return data

    monkeypatch.setattr(workshop.notices, "review", read)
    result, meta = proof.demo_inventory(path, guided=True, workshop=True)
    assert meta["inventory_release"] == workshop.RELEASE and result == inventory
    with pytest.raises(ValueError):
        proof.demo_inventory(path, guided=True)
