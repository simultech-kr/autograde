"""Only the reviewed, synthetic classroom may enter the Mac professor archive."""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_mac_live_delivery as delivery
    from scripts import mac_trial_sign as sign
    from scripts.portal_trial import live_entry
finally:
    sys.path.pop(0)


def pin(path):
    return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    setup, faculty, preview = (root / name for name in ("setup.zip", "teaching.zip", "slide.png"))
    setup.write_bytes(b"private installer")
    preview.write_bytes(b"synthetic classroom")
    delivery.kit.pack(faculty, {"START.html": b"lesson", "student/practice.zip": b"public"})
    for name, path in (("FACULTY", faculty), ("PREVIEW", preview), ("INSTALLER", setup)):
        monkeypatch.setattr(delivery, name, pin(path))
    (root / "grades.csv").write_bytes(b"must never be copied")
    return setup, faculty, preview, root / delivery.PROFESSOR


def test_reproducible_private_handoff_excludes_unrelated_files(inputs):
    *args, output = inputs
    expected = delivery.build(*inputs)
    with ZipFile(output) as z:
        assert z.read("mac/" + delivery.SETUP) == args[0].read_bytes()
        assert z.read("faculty/student/practice.zip") == b"public"
        assert z.read("faculty/START.html") == b"lesson"
        assert not any("grades.csv" in name for name in z.namelist())
        assert z.read("SHA256SUMS") == delivery.kit.checksums(
            {name: z.read(name) for name in z.namelist() if name != "SHA256SUMS"})
    assert expected == pin(output)
    with pytest.raises(delivery.kit.offline.Stop):
        delivery.build(*inputs)
    new = output.parent / "second"
    new.mkdir()
    assert delivery.build(*args, new / output.name) == expected


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("change", ["tamper", "symlink"])
def test_no_unreviewed_or_linked_artifacts(inputs, index, change):
    path = inputs[index]
    if change == "tamper":
        path.write_bytes(b"replacement")
    else:
        old = path.rename(path.with_suffix(".old"))
        path.symlink_to(old)
    with pytest.raises((ValueError, delivery.kit.offline.Stop)):
        delivery.build(*inputs)
    assert not inputs[-1].exists()


def test_broken_inner_manifest_cannot_be_approved_by_changing_outer_digest(inputs, monkeypatch):
    _, faculty, _, output = inputs
    with ZipFile(faculty, "w") as z:
        z.writestr("START.html", b"modified")
        z.writestr("SHA256SUMS", b"")
    monkeypatch.setattr(delivery, "FACULTY", pin(faculty))
    with pytest.raises(ValueError, match="목록"):
        delivery.build(*inputs)
    assert not output.exists()


def test_professor_and_student_inputs_are_distinct(inputs):
    with pytest.raises(ValueError, match="교수자"):
        delivery.build(*inputs[:-1], inputs[-1].with_name("student.zip"))


def test_delivery_and_review_match():
    assert delivery.INSTALLER == sign.reviewed_lessons()["10.49.14"].setup


@pytest.mark.parametrize("change", ["modified", "extra", "symlink", "hardlink", "missing"])
def test_installed_course_rechecks_samples(tmp_path, monkeypatch, change):
    folder = tmp_path.resolve() / "Samples"
    (folder / "student").mkdir(parents=True)
    pins = {}
    for path in live_entry.SAMPLES:
        item = folder / path
        item.write_text(path)
        pins[path] = pin(item)
    monkeypatch.setattr(live_entry, "SAMPLES", pins)
    live_entry.check_samples(folder)
    sample = folder / "student/Autograde-Student-Bicycle.zip"
    if change == "modified":
        sample.write_bytes(b"other class")
    elif change == "extra":
        (folder / "grades.csv").touch()
    else:
        old = sample.rename(tmp_path / "moved")
        if change == "symlink":
            sample.symlink_to(old)
        if change == "hardlink":
            sample.hardlink_to(old)
    with pytest.raises(ValueError):
        live_entry.check_samples(folder)
