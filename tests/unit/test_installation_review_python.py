"""Installation audit uses the kit and filesystem, never target Python code."""
from base64 import urlsafe_b64encode
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import zipfile

import pytest


pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX institution venv")
PINS = (
    f"demo-lib==1.0 ; python_full_version < '3.11' --hash=sha256:{'b'*64}\n"
    "demo-lib==2.0 ; python_full_version >= '3.11' and implementation_name != 'PyPy'"
    " and platform_python_implementation != 'PyPy' \\\n"
    f"    --hash=sha256:{'c'*64}\n    # via school-autograde\n"
).encode()
APP = "school_autograde-0.1.0.dist-info"
DEMO = "demo_lib-2.0.dist-info"


@pytest.fixture()
def inspect():
    return runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/installation_review/python_env.py"))["inspect"]


def _build(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as wheel:
        for name, raw in files.items():
            wheel.writestr(name, raw)
    return output.getvalue()


def _install(site, name, version, files, license="MIT"):
    directory = name.replace("-", "_") + "-" + version + ".dist-info"
    files = dict(files)
    files[directory + "/METADATA"] = f"Name: {name}\nVersion: {version}\nLicense: {license}\n".encode()
    records = []
    for path, raw in files.items():
        target = site / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        digest = urlsafe_b64encode(sha256(raw).digest()).rstrip(b"=").decode()
        records.append(f"{path},sha256={digest},{len(raw)}\n")
    (site / directory / "RECORD").write_text("".join(records) + directory + "/RECORD,,\n")
    return files


def _environment(directory, python="3.12", demo="2.0"):
    root = directory.resolve() / ".venv"
    site = root / "lib" / ("python" + python) / "site-packages"
    wheel = _build(_install(site, "school-autograde", "0.1.0", {
        "autograde/__init__.py": b"raise RuntimeError('do not import')",
        "autograde/workshops/lesson.py": b"print(1)",
    }))
    if demo is not None:
        _install(site, "demo-lib", demo, {"demo_lib/__init__.py": b"raise RuntimeError('not imported')"})
    _install(site, "pip", "24.1", {"pip/__init__.py": b""}, license="Internal:/private/teacher")
    return root, site, wheel


@pytest.mark.parametrize(("python", "version"), [("3.10", "1.0"), ("3.11", "2.0"), ("3.12", "2.0"), ("3.14t", "2.0")])
def test_target_interpreter_selects_exact_dependencies_not_auditor(inspect, tmp_path, python, version):
    root, site, wheel = _environment(tmp_path, python, version)
    _install(site, "setuptools", "66.1", {"setuptools/__init__.py": b""})
    rows = {r["name"]: r for r in inspect(root, PINS, wheel)}
    dist = f"demo_lib-{version}.dist-info"
    assert rows["demo-lib"] == {
        "name": "demo-lib", "version": version, "status": "present", "license": "MIT",
        "first_party": False, "path": f"lib/python{python}/site-packages/{dist}",
        "manifest_sha256": sha256((site / dist / "METADATA").read_bytes()).hexdigest(),
    }
    assert rows["school-autograde"]["first_party"] and rows["school-autograde"]["status"] == "present"
    assert rows["pip"]["status"] == "tool" and not rows["pip"]["license"]
    if python in ("3.10", "3.11"):
        assert rows["setuptools"]["status"] == "tool"
    else:
        assert "setuptools" not in rows and rows["unexpected-python-1"]["status"] == "unexpected"


@pytest.mark.parametrize(("version", "status"), [(None, "missing"), ("4.2+private", "mismatch")])
def test_missing_mismatch_and_extra_packages_redact_untrusted_data(inspect, tmp_path, version, status):
    root, site, wheel = _environment(tmp_path, demo=version)
    _install(site, "student-private", "9.3", {"internal.py": b"not exported"})
    rows = inspect(root, PINS, wheel)
    assert rows[0]["status"] == status and rows[0]["version"] == "2.0"
    assert rows[-1]["status"] == "unexpected" and not rows[-1]["version"]
    for value in ("9.3", "private", "internal", "student", "4.2", str(root)):
        assert value not in json.dumps(rows)


@pytest.mark.parametrize("change", ["replace", "remove", "untracked", "metadata", "update-record"])
def test_first_party_verified_against_authenticated_wheel(inspect, tmp_path, change):
    root, site, wheel = _environment(tmp_path)
    example = site / "autograde/workshops/lesson.py"
    if change == "replace":
        example.write_bytes(b"print(2)")
    elif change == "remove":
        example.unlink()
    elif change == "untracked":
        (example.parent / "other.py").write_text("pass")
    elif change == "metadata":
        (site / APP / "METADATA").write_text("Name: changed\nVersion: 0.1.0\n")
    else:
        _install(site, "school-autograde", "0.1.0", {
            "autograde/__init__.py": (site / "autograde/__init__.py").read_bytes(),
            "autograde/workshops/lesson.py": b"print(2)",
        })
    assert next(r for r in inspect(root, PINS, wheel) if r["first_party"])["status"] == "mismatch"


@pytest.mark.parametrize("change", ["replace", "remove", "record", "wrong-identity"])
def test_third_party_record_and_metadata_drift(inspect, tmp_path, change):
    root, site, wheel = _environment(tmp_path)
    file = site / "demo_lib/__init__.py"
    if change == "remove":
        file.unlink()
    elif change == "record":
        (site / DEMO / "RECORD").unlink()
    elif change == "wrong-identity":
        (site / DEMO / "METADATA").write_text("Name: internal\nVersion: 2.0\n")
    else:
        file.write_bytes(b"modified")
    rows = inspect(root, PINS, wheel)
    assert rows[0]["status"] == "mismatch" and "internal" not in json.dumps(rows)


def test_unattributed_files_are_reported_without_paths(inspect, tmp_path):
    root, site, wheel = _environment(tmp_path)
    (site / "teacher.pth").write_text("import os;raise RuntimeError()")
    rows = inspect(root, PINS, wheel)
    assert rows[-1]["status"] == "unexpected" and "teacher" not in json.dumps(rows)


@pytest.mark.parametrize("change", ["lib-link", "root-link", "package-link", "hardlink", "symlink", "fifo", "oversize",
                                     "duplicate", "ambiguous-python", "duplicate-header", "record-path", "cache"])
def test_unsafe_or_ambiguous_installation_rejected(inspect, tmp_path, change):
    root, site, wheel = _environment(tmp_path)
    metadata = site / DEMO / "METADATA"
    other = tmp_path / "private"
    if change in ("lib-link", "root-link", "package-link", "symlink", "hardlink"):
        target = {"lib-link": root / "lib", "root-link": root, "package-link": site / "demo_lib"}.get(change, metadata)
        target.rename(other)
        if change == "hardlink":
            target.hardlink_to(other)
        else:
            target.symlink_to(other)
    elif change == "fifo":
        os.mkfifo(site / "pipe")
    elif change == "oversize":
        with metadata.open("wb") as file:
            file.truncate((1 << 20) + 1)
    elif change == "duplicate":
        (site / "Demo_Lib-2.2.dist-info").mkdir()
    elif change == "ambiguous-python":
        (root / "lib/python3.10").mkdir()
    elif change == "duplicate-header":
        metadata.write_bytes(metadata.read_bytes() + b"Version: 3.1\n")
    elif change == "record-path":
        (site / DEMO / "RECORD").write_text("../../../../private,,\n")
    else:
        cache = site / "autograde/__pycache__"
        cache.mkdir()
        (cache / "extra.cpython-312.pyc").write_bytes(b"unowned")
    with pytest.raises(ValueError, match="^Invalid Python installation inventory$"):
        inspect(root, PINS, wheel)


@pytest.mark.parametrize("invalid", [PINS + PINS, PINS.replace(b"!= 'PyPy'", b"= 'CPython'"),
                                     PINS.replace(b"hash=sha256:", b"hash=md5:"), b"--editable target\n"])
def test_unknown_or_ambiguous_pins_fail_closed(inspect, tmp_path, invalid):
    root, _, wheel = _environment(tmp_path)
    with pytest.raises(ValueError):
        inspect(root, invalid, wheel)


def test_only_generated_cache_and_external_wrappers_are_exempt(inspect, tmp_path):
    root, site, wheel = _environment(tmp_path)
    cache = site / "autograde/__pycache__"
    cache.mkdir()
    (cache / "__init__.cpython-312.pyc").write_bytes(b"cache")
    with (site / APP / "RECORD").open("a") as record:
        record.write("autograde/__pycache__/__init__.cpython-312.pyc,,\n../../../bin/autograde,,\n")
    assert all(row["status"] in {"present", "tool"} for row in inspect(root, PINS, wheel))


def test_changes_during_file_read_fail_closed(inspect, tmp_path, monkeypatch):
    root, site, wheel = _environment(tmp_path)
    metadata = site / DEMO / "METADATA"
    stream = os.fdopen
    changed = []

    def open_file(fd, *args, **kwargs):
        handle = stream(fd, *args, **kwargs)
        if not changed and os.path.samestat(metadata.stat(), os.fstat(fd)):
            metadata.rename(site / "replaced")
            metadata.write_bytes((site / "replaced").read_bytes())
            changed.append(True)
        return handle

    monkeypatch.setattr(os, "fdopen", open_file)
    with pytest.raises(ValueError):
        inspect(root, PINS, wheel)
    assert changed


def test_inspector_needs_only_traversal_permission_above_venv(inspect, tmp_path, monkeypatch):
    root, _, wheel = _environment(tmp_path)
    original = os.open

    def restricted(path, *args, **kwargs):
        if str(path) in (str(root.parent), root.parent.name, "/"):
            raise PermissionError("ancestor cannot be listed")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", restricted)
    assert all(r["status"] in ("present", "tool") for r in inspect(root, PINS, wheel))


@pytest.mark.parametrize("extra", ["../outside.py", "autograde/A.py/../b", "other/module.py",
                                     "autograde/__INIT__.py", "autograde//name.py"])
def test_only_first_party_package_and_dist_info_wheel_paths_allowed(inspect, tmp_path, extra):
    root, _, _ = _environment(tmp_path)
    wheel = _build({
        "autograde/__init__.py": b"", APP + "/METADATA": b"Name: school-autograde\nVersion: 0.1.0\n",
        extra: b"unrecognized",
    })
    with pytest.raises(ValueError):
        inspect(root, PINS, wheel)
