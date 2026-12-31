"""No pip invocation, external package reader or live venv. Use a minimal CPython fixture."""
from io import BytesIO
import os
import stat
from zipfile import ZipFile, ZipInfo

import pytest

from scripts.installed_pack import wheels
from scripts.installation_review import python_env

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution server host")
DIST = "demo_pkg-1.0.dist-info"
META = DIST + "/METADATA"
RECORD = DIST + "/RECORD"
CODE = "demo_pkg/lesson.py"
BINARY = "demo_pkg/compiled.so"
SCRIPT = "demo_pkg-1.0.data/scripts/demo"
FILES = {META: b"Name: demo-pkg\nVersion: 1.0\n", RECORD: b"", DIST + "/WHEEL": b"Wheel-Version: 1.0\n",
         CODE: b"raise AssertionError('cannot be imported')", BINARY: b"\x00\xff", SCRIPT: b"outside"}
APP = "school_autograde-0.1.0.dist-info"
APP_FILES = {APP + "/METADATA": b"Name: school-autograde\nVersion: 0.1.0\n", APP + "/RECORD": b"",
             "autograde/__init__.py": b"pass"}
PINS = b"demo-pkg==1.0 --hash=sha256:" + b"f" * 64 + b"\n"


def _zip(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for name, raw in files.items():
            z.writestr(name, raw)
    return stream.getvalue()


def _record(site, names, current):
    lines = []
    for name in names:
        if name == current:
            lines.append(current + ",,")
        else:
            length, digest = python_env._digest((site / name).read_bytes())
            lines.append(f"{name},{digest},{length}")
    if current == RECORD:
        lines.extend(["../../../bin/demo,,", "demo_pkg/__pycache__/lesson.cpython-312.pyc,,"])
    (site / current).write_text("\n".join(lines) + "\n")


@pytest.fixture
def install(tmp_path):
    venv = tmp_path.resolve() / "venv"
    site = venv / "lib/python3.12/site-packages"
    files = dict(FILES)
    files.pop(SCRIPT)
    for name in ("INSTALLER", "REQUESTED", "direct_url.json"):
        files[DIST + "/" + name] = b"generated"
    for name, raw in (files | APP_FILES).items():
        p = site / name
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        p.write_bytes(raw)
    _record(site, APP_FILES, APP + "/RECORD")
    _record(site, files, RECORD)
    return venv, site, files


def _rows(venv):
    rows = python_env.inspect(venv, PINS, _zip(APP_FILES))
    assert [(r["name"], r["status"]) for r in rows] == [("demo-pkg", "present"), ("school-autograde", "present")]
    return rows


def _pins():
    return {"demo-pkg": wheels.wheel_digest(_zip(FILES))}


def test_original_and_generated_files(install):
    venv, site, _ = install
    cached = site / "demo_pkg/__pycache__/lesson.cpython-312.pyc"
    cached.parent.mkdir()
    cached.write_bytes(b"generated")
    rows = _rows(venv)
    rows.append({"name": "pip", "status": "tool", "first_party": False})
    original = [dict(row) for row in rows]
    assert wheels.verify(venv, rows, _pins()) is None
    assert original == rows
    altered = dict(reversed(list(FILES.items())))
    altered[SCRIPT] = b"different script"
    altered[RECORD] = b"regenerated"
    altered["demo_pkg/"] = b""
    assert wheels.wheel_digest(_zip(altered)) == _pins()["demo-pkg"]


@pytest.mark.parametrize("change", ["source", "binary", "metadata", "removed", "extra", "rename", "untrusted"])
def test_matching_local_record_is_not_sufficient(install, change):
    venv, site, files = install
    if change == "source":
        (site / CODE).write_bytes(b"new")
    elif change == "binary":
        (site / BINARY).write_bytes(b"\x00\x01")
    elif change == "metadata":
        (site / META).write_bytes(FILES[META] + b"extra: text\n")
    elif change == "removed":
        (site / CODE).unlink()
        files.pop(CODE)
    elif change == "extra":
        files["demo_pkg/extra.py"] = b"extra"
        (site / "demo_pkg/extra.py").write_bytes(b"extra")
    elif change == "rename":
        files["demo_pkg/moved.py"] = files.pop(CODE)
        (site / CODE).rename(site / "demo_pkg/moved.py")
    _record(site, files, RECORD)
    rows = _rows(venv)
    wheels.verify(venv, rows, {} if change == "untrusted" else _pins())
    assert [row["status"] for row in rows] == ["mismatch", "present"]


@pytest.mark.parametrize("change", ["link", "root", "record", "changed"])
def test_inconsistent_or_unsafe_input(install, change):
    venv, site, _ = install
    rows = _rows(venv)
    if change == "link":
        (site / CODE).unlink()
        (site / CODE).symlink_to(site / META)
    elif change == "root":
        alias = venv.parent / "alias"
        alias.symlink_to(venv)
        venv = alias
    elif change == "record":
        (site / RECORD).write_text("../../other,,\n")
    else:
        (site / META).write_bytes(b"changed since first inspection")
    with pytest.raises(ValueError):
        wheels.verify(venv, rows, _pins())


def test_existing_errors_do_not_become_success(install):
    venv, _, _ = install
    rows = _rows(venv)
    rows[0]["status"] = "missing"
    wheels.verify(venv, rows, _pins())
    assert [row["status"] for row in rows] == ["missing", "present"]


@pytest.mark.parametrize("name", ["../file", "/abs", "a//b", "a/./b", "a\\b", "demo_pkg-1.0.data/other/file"])
def test_reject_ambiguous_archive_member(name):
    with pytest.raises(ValueError):
        wheels.wheel_digest(_zip({**FILES, name: b"test"}))


def test_reject_nonregular_member():
    link = ZipInfo("demo_pkg/alias")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ValueError):
        wheels.wheel_digest(_zip({**FILES, link: b"other"}))


@pytest.mark.parametrize("data", [b"", b"?", _zip({META: b"empty"}), _zip({RECORD: b"wrong"})])
def test_reject_unknown_wheel(data):
    with pytest.raises(ValueError):
        wheels.wheel_digest(data)
