"""Exercise role boundaries with small, local fixtures and the real verification toolchain."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_python_term_delivery.py"


@pytest.fixture
def trial(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("term_delivery", SCRIPT)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    source = tmp_path.resolve() / "approved"
    source.mkdir()
    preview = b"reviewed example and private answer"
    catalog = source / tool.semester.PACK
    intro = source / tool.INTRO
    with ZipFile(catalog, "w") as z:
        z.writestr("instructor/solution.py", b"SECRET")
        for name in tool.semester.STUDENTS:
            z.writestr("student/" + name, name.encode())
    with ZipFile(intro, "w") as z:
        z.writestr(tool.semester.PREVIEW, preview)
    for role in ("instructor", "institution"):
        for name in tool.PINS[role]:
            path = source / name
            if not path.exists():
                path.write_bytes(preview if name == tool.semester.PREVIEW else name.encode())
            monkeypatch.setitem(tool.PINS[role], name, sha256(path.read_bytes()).hexdigest())
    monkeypatch.setitem(tool.semester.PINS, catalog.name, sha256(catalog.read_bytes()).hexdigest())
    (source / "roster.csv").write_text("synthetic,not-distributable")
    dest = source.parent / "trial"
    options = dict(intro=intro, mac=source, catalog=catalog, notices=source / tool.NOTICES, install=source / tool.INSTALL)
    return tool, dest, options


def test_approved_inputs_only_and_no_overwrite(trial):
    tool, dest, options = trial
    first = tool.build(dest, **options)
    assert first == tool.check(dest)
    assert first["production_approved"] is False and first["artifacts"] == 17
    manifest = json.loads((dest / "verification/delivery.json").read_text())
    students = [r["name"] for r in manifest["artifacts"] if r["audience"] == "student"]
    assert students == list(tool.semester.STUDENTS)
    assert not list(dest.rglob("*.csv"))
    assert {p.name for p in (dest / "student").iterdir()} == set(students)
    for name in students:
        assert (dest / "student" / name).read_bytes() == name.encode()
    with pytest.raises(ValueError):
        tool.build(dest, **options)
    assert first == tool.check(dest)


@pytest.mark.parametrize("role", ["student", "instructor", "institution", "verification", "home", "unexpected"])
def test_changed_or_misplaced_files_block_delivery(trial, role):
    tool, dest, options = trial
    tool.build(dest, **options)
    if role == "unexpected":
        path = dest / "student" / tool.semester.PREVIEW
    elif role == "home":
        path = dest / tool.HOME
    else:
        path = next((dest / role).iterdir())
    path.write_bytes(b"tampered")
    with pytest.raises(ValueError):
        tool.check(dest)


@pytest.mark.parametrize("case", ["corrupt", "link", "rename"])
def test_bad_source_does_not_leave_partially_publishable_folder(trial, case):
    tool, dest, options = trial
    original = options["catalog"]
    if case == "corrupt":
        original.write_bytes(b"invalid")
    else:
        changed = original.with_name("other.zip")
        original.rename(changed)
        if case == "link":
            original.symlink_to(changed)
        else:
            options["catalog"] = changed
    with pytest.raises(ValueError):
        tool.build(dest, **options)
    assert not dest.exists()
    assert [p.name for p in dest.parent.iterdir()] == ["approved"]
