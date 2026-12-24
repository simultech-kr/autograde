"""The R10.16 offline inspection runs on small fixtures without a Mac or an IDE."""
import ast
from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
import plistlib
import stat
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("payload", ROOT / "scripts/instructor_release_payload.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)
TEACHER = review.RESOURCES + "Teacher.zip"
STUDENT = review.RESOURCES + "Autograde-Python-02-signal.zip"


def literal(path, key):
    # Compare independent pins without running a build script or importing
    # the Mac-specific launcher on a Windows or Linux test host.
    tree = ast.parse((ROOT / path).read_bytes())
    node, = [node for node in tree.body if isinstance(node, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == key for t in node.targets)]
    return ast.literal_eval(node.value)


def test_nested_pins_agree_with_the_accepted_mac_build_inputs():
    assert literal("scripts/build_instructor_mac.py", "STUDENT") == review.STUDENT
    # This verifier only accepts the historical R10.16 app. Its teacher ZIP is
    # pinned by Start-Python-Class-Mac, while R10.18 embeds the semester service.
    assert literal("ide/instructor-mac/Classroom.py", "IDE") == review.IDE
    assert f'CLASS = "{review.TEACHER}"' in (ROOT / "scripts/ide/Start-Python-Class-Mac.command").read_text()
    assert literal("ide/instructor-mac/Classroom.py", "TEACHER") == (
        "b8a046a7083e5383cbcb812478d4acd20c4405d456edc09d329d2fb3508fdd51")
    assert literal("src/autograde/python_lab_browser.py", "PAGE_SHA256") == review.LAB
    assert review._FILES[TEACHER][1] == review.TEACHER
    for name, digest in review.STUDENT.items():
        assert review._FILES[review.RESOURCES + "Autograde-Python-" + name + ".zip"][1] == digest
    for name, digest in (("START.html", review.GUIDE), ("Lab.html", review.LAB), ("IDE.zip", review.IDE)):
        assert review._FILES[review.RESOURCES + name][1] == digest


def fixture(tmp_path, monkeypatch, variant="ok"):
    # The outer synthetic pin is refreshed even on faulty inputs, so these
    # tests exercise the independent entry, identity, metadata and seal gates.
    files = {name: name.encode("ascii") for name in review._FILES}
    files[review.INFO] = plistlib.dumps(review._BUNDLE | ({"CFBundleVersion": "1015"} if variant == "old" else {}))
    seals = {name.removeprefix(review.CONTENTS): {"hash2": sha256(raw).digest()}
             for name, raw in files.items() if name.startswith(review.RESOURCES)}
    if variant == "seal":
        seals.pop("Resources/Teacher.zip")
    files[review.SEAL] = plistlib.dumps({"files2": seals})
    monkeypatch.setattr(review, "_FILES", {n: (len(raw), sha256(raw).hexdigest()) for n, raw in files.items()})

    if variant == "extra":
        files[review.RESOURCES + ".DS_Store"] = b"private"
    elif variant == "hidden":
        files["__MACOSX/._Autograde Class.app"] = b"private"
    elif variant == "missing":
        del files[review.LAUNCHER]
    elif variant in files:
        files[variant] = b"?" * len(files[variant])

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        def write(name, mode, content):
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = mode << 16
            entry.extra = b"UX\x08\x00" + bytes(8)
            if name == TEACHER and variant == "comment":
                entry.comment = b"notes"
            entry.compress_type = zipfile.ZIP_DEFLATED if content else zipfile.ZIP_STORED
            archive.writestr(entry, content)

        for name in sorted(review.DIRECTORIES):
            mode = stat.S_IFLNK if variant == "linked_dir" else stat.S_IFDIR
            write(name, mode | 0o700, b"")
        # ditto uses data descriptors only for regular files.
        archive._seekable = False
        for name, raw in files.items():
            mode = stat.S_IFREG | (0o700 if name == review.LAUNCHER else 0o600)
            if name == TEACHER and variant == "symlink":
                mode = stat.S_IFLNK | 0o600
            if name == TEACHER and variant == "world":
                mode = stat.S_IFREG | 0o644
            write(name, mode, raw)
        if variant == "duplicate":
            with pytest.warns(UserWarning, match="Duplicate name"):
                write(TEACHER, stat.S_IFREG | 0o600, files[TEACHER])
    raw = buffer.getvalue()
    path = tmp_path.resolve() / review.ARCHIVE
    path.write_bytes(raw)
    monkeypatch.setattr(review, "SHA256", sha256(raw).hexdigest())
    monkeypatch.setattr(review, "SIZE", len(raw))
    return path


def test_report_only_contains_pinned_metadata_and_never_extracts(tmp_path, monkeypatch):
    path = fixture(tmp_path, monkeypatch)
    result = review.validate(path)
    assert json.loads(json.dumps(result)) == result
    assert result["release"] == "R10.16" and not result["approved_for_production"]
    assert result["directory_count"] == 5 and len(result["members"]) == 18
    assert result["members"][review.LAUNCHER]["mode"] == "0700"
    assert result["members"][TEACHER] == dict(mode="0600", bytes=len(TEACHER),
                                              sha256=sha256(TEACHER.encode()).hexdigest())
    assert str(tmp_path) not in json.dumps(result)
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("variant", [
    "old", "seal", "symlink", "linked_dir", "world", "extra", "hidden", "missing", "duplicate", "comment",
    review.LAUNCHER, TEACHER, STUDENT, review.RESOURCES + "IDE.zip", review.RESOURCES + "Lab.html",
    review.RESOURCES + "START.html", review.RESOURCES + "Library.py",
])
def test_repackaging_does_not_reauthorize_drift(tmp_path, monkeypatch, variant):
    path = fixture(tmp_path, monkeypatch, variant)
    with pytest.raises(ValueError):
        review.validate(path)


@pytest.mark.parametrize("variant", ["hash", "length", "directory", "missing"])
def test_unreviewed_file_is_rejected_before_zip_parsing(tmp_path, monkeypatch, variant):
    path = fixture(tmp_path, monkeypatch)
    if variant == "hash":
        path.write_bytes(b"x" * review.SIZE)
    elif variant == "length":
        path.write_bytes(b"x")
    else:
        path.unlink()
        if variant == "directory":
            path.mkdir()
    monkeypatch.setattr(zipfile, "ZipFile", lambda *_a, **_kw: pytest.fail("unexpected ZIP parser"))
    with pytest.raises(ValueError):
        review.validate(path)


def test_input_must_not_be_a_symbolic_link(tmp_path, monkeypatch):
    path = fixture(tmp_path, monkeypatch)
    alias = path.with_name("linked.zip")
    try:
        alias.symlink_to(path)
    except OSError:
        pytest.skip("This host cannot create file symlinks")
    with pytest.raises(ValueError):
        review.validate(alias)
