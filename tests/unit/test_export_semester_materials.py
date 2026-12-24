"""Verify isolated public exports using only locally generated fixtures."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
from zipfile import ZipFile

import pytest


pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX semester handoff")
SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


@pytest.fixture
def handoff(tmp_path, monkeypatch, request):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import export_semester_materials as tool
    import instructor_release_handoff as builder
    import semester_delivery as semester

    release = getattr(request, "param", semester.NEXT)
    base = tmp_path.resolve()
    root = base / "delivery"
    roles = {**dict.fromkeys(semester.instructor_pins(release), "instructor"),
             **dict.fromkeys(semester.STUDENTS, "student"),
             f"Autograde-Class-Mac-Review-{release}.zip": "institution"}
    entries = []
    for name, role in roles.items():
        path = root / role / name
        path.parent.mkdir(exist_ok=True, parents=True)
        if role == "student":
            with ZipFile(path, "x") as archive:
                archive.writestr("README.md", name)
        else:
            path.write_bytes(b"private synthetic evaluation")
        entries.append(builder._entry(name, role, path, release=release))
    tools = root / "verification"
    tools.mkdir()
    pins = {semester.RELEASE: tool.preflight.PINS, semester.NEXT: tool.preflight.PINS19,
            semester.LOCAL: tool.preflight.PINS20}[release]
    for key in ("delivery.json", "VERIFY.html", "Autograde-Verify.pyz"):
        raw = builder._encode_manifest(entries) if key == "delivery.json" else key.encode()
        (tools / key).write_bytes(raw)
        monkeypatch.setitem(pins, key, sha256(raw).hexdigest())
    return tool, root, base / "public", release


@pytest.mark.parametrize("handoff", ["R10.18", "R10.19", "R10.20"], indirect=True)
def test_public_copies_have_private_modes_and_no_other_files(handoff, monkeypatch, capsys):
    tool, root, out, release = handoff
    monkeypatch.chdir(root.parent)
    args = [root.name, "--lesson", "02-signal", "--lesson", "04-votes", "--out", out.name]
    tool.main(args + ([] if release == "R10.19" else ["--release", release]))
    log = capsys.readouterr().out
    assert release in log and "Teacher" not in log
    assert stat.S_IMODE(out.stat().st_mode) == 0o700
    assert {p.name for p in out.iterdir()} == {"Autograde-Python-02-signal.zip", "Autograde-Python-04-votes.zip"}
    for p in out.iterdir():
        orig = root / "student" / p.name
        assert orig.read_bytes() == p.read_bytes() and not orig.samefile(p)
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
        assert sha256(p.read_bytes()).hexdigest() in log
    assert tool.preflight.check(root, release=release)["counts"]["student"] == 10


def test_single_absolute_export(handoff):
    tool, root, out, _ = handoff
    copied = tool.export(root, ["10-summary"], out)
    name = "Autograde-Python-10-summary.zip"
    assert [p.name for p in out.iterdir()] == [name]
    assert copied == {name: sha256((root / "student" / name).read_bytes()).hexdigest()}


@pytest.mark.parametrize("args", [[], ["--lesson", "all"], ["--lesson", "../instructor"],
                                  ["--lesson", "Autograde-Python-Semester-Teacher.zip"],
                                  ["--lesson", "02-signal", "--lesson", "02-signal"],
                                  ["--lesson", "02-signal", "--release", "R10.18"]])
def test_cli_requires_exact_unique_lesson_and_matching_release(handoff, args):
    tool, root, out, _ = handoff
    with pytest.raises(SystemExit) as error:
        tool.main([str(root), "--out", str(out), *args])
    assert error.value.code in (1, 2)
    assert not out.exists()


@pytest.mark.parametrize("issue", ["missing", "extra", "existing", "nest", "source_link", "folder_link",
                                   "broken", "file_link", "hardlink", "late_zip", "late_manifest", "stage",
                                   "late_target", "wrong_role", "wrong_release"])
def test_refuses_invalid_or_changed_inputs_without_partial_or_overwritten_exports(handoff, monkeypatch, issue):
    tool, root, out, _ = handoff
    student = root / "student" / tool.LESSONS["04-votes"]
    manifest = root / "verification" / "delivery.json"
    if issue == "missing":
        next((root / "institution").iterdir()).unlink()
    elif issue == "extra":
        (root / "student" / "answers.txt").touch()
    elif issue == "existing":
        out.mkdir()
    elif issue == "nest":
        out = root / "student" / "extra"
    elif issue in ("source_link", "folder_link"):
        link = root.parent / "alias"
        if issue == "source_link":
            link.symlink_to(root)
            root = link
        else:
            link.symlink_to(out.parent)
            out = link / out.name
    elif issue == "broken":
        out.symlink_to(out.parent / "missing")
    elif issue == "file_link":
        student.symlink_to(student.rename(root.parent / "zip"))
    elif issue == "hardlink":
        os.link(student, root.parent / "other")
    elif issue in ("late_zip", "late_manifest", "wrong_role", "wrong_release"):
        check = tool.preflight.check

        def change_after_preflight(folder, *, release):
            result = check(folder, release=release)
            if issue == "late_zip":
                student.write_bytes(b"?" * student.stat().st_size)
            elif issue == "late_manifest":
                manifest.write_bytes(manifest.read_bytes() + b" ")
            else:
                data = json.loads(manifest.read_bytes())
                row = next(r for r in data["artifacts"] if r["name"] == student.name)
                if issue == "wrong_role":
                    row["audience"] = "instructor"
                else:
                    row["release"] = "R10.18"
                manifest.write_bytes(json.dumps(data).encode())
                monkeypatch.setitem(tool.preflight.PINS19, manifest.name, sha256(manifest.read_bytes()).hexdigest())
            return result

        monkeypatch.setattr(tool.preflight, "check", change_after_preflight)
    elif issue == "stage":
        copy = tool._copy

        def add_file(source, target, size):
            copy(source, target, size)
            (target.parent / "private").touch()

        monkeypatch.setattr(tool, "_copy", add_file)
    elif issue == "late_target":
        publish = tool._publish

        def concurrent_creation(stage, output):
            output.mkdir()
            publish(stage, output)

        monkeypatch.setattr(tool, "_publish", concurrent_creation)

    with pytest.raises((OSError, ValueError)):
        tool.export(root, ["02-signal", "04-votes"], out)
    assert not list(root.parent.glob(".autograde-student-*"))
    if issue in ("existing", "late_target"):
        assert list(out.iterdir()) == []
    elif issue == "broken":
        assert out.is_symlink()
    else:
        assert not os.path.lexists(out)
