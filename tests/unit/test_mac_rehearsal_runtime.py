"""The Mac staging policy is tested on synthetic files without installing or running code."""
from base64 import urlsafe_b64encode
import csv
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_rehearsal_runtime as runtime
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac rehearsal requires POSIX paths")


def archive(files):
    result = BytesIO()
    with ZipFile(result, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return result.getvalue()


def fingerprint(raw):
    return "sha256=" + urlsafe_b64encode(sha256(raw).digest()).rstrip(b"=").decode("ascii")


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data)


@pytest.fixture
def lesson(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    live, site, pack = base / ".live", base / "build-only", base / "offline.zip"
    source = live / "source"
    wheel = archive({"example/__init__.py": b"raise AssertionError('not imported')",
                     "example-1.0.dist-info/METADATA": b"Name: example\nVersion: 1.0\n",
                     "example-1.0.dist-info/licenses/LICENSE": b"example",
                     "example-1.0.data/scripts/console": b"/personal/example"})
    wheels = {"wheels/example-1.0-py3-none-any.whl": wheel,
              "wheels/pytest-8.4.2-py3-none-any.whl": b"QA only"}
    write(pack, archive(wheels))
    lock = f"example==1.0 --hash=sha256:{sha256(wheel).hexdigest()}\n".encode()
    write(source / "release/server-requirements.txt", lock)
    reviewed = {}
    for name, (version, _) in runtime.REVIEWED.items():
        info = f"{name}-{version}.dist-info"
        selected = {name + "/__init__.py": b"", info + "/licenses/LICENSE": b"example"}
        skipped = {name + "/__pycache__/bad.pyc": b"secret", info + "/direct_url.json": b"secret"}
        if name == "playwright":
            selected[runtime.NODE] = b"local node"
            skipped["playwright/driver/package/bin/unwanted.sh"] = b"secret"
        else:
            selected["greenlet/_greenlet.cpython-312-darwin.so"] = b"native"
            skipped["greenlet/tests/test.py"] = b"secret"
        entries = []
        for path, data in {**selected, **skipped}.items():
            write(site / path, data)
            entries.append((path, fingerprint(data), len(data)))
        allowed = sorted(e for e in entries if e[0] in selected)
        pin = sha256(json.dumps(allowed, separators=(",", ":")).encode("ascii")).hexdigest()
        reviewed[name] = version, pin
        with (site / info / "RECORD").open("w", newline="") as out:
            csv.writer(out).writerows([*entries, (info + "/RECORD", "", ""), ("../../../bin/cli", "", "")])
    monkeypatch.setattr(runtime, "platform", SimpleNamespace(system=lambda: "Darwin", machine=lambda: "arm64"))
    monkeypatch.setattr(runtime, "sys", SimpleNamespace(version_info=(3, 12)))
    monkeypatch.setattr(runtime.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(runtime, "SITE", site)
    monkeypatch.setattr(runtime, "REVIEWED", reviewed)
    monkeypatch.setattr(runtime, "OFFLINE_PIN", sha256(pack.read_bytes()).hexdigest())
    monkeypatch.setattr(runtime, "LOCK_PINS", {"server-requirements.txt": sha256(lock).hexdigest()})
    return SimpleNamespace(live=live, source=source, pack=pack, wheels=wheels, site=site,
                           output=live / "python-packages", prepare=lambda: runtime.stage(live, source, pack))


def test_private_stage_only_copies_bound_runtime_and_rewrites_records(lesson):
    lesson.prepare()
    folder = lesson.output
    files = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    assert "example/__init__.py" in files and "example-1.0.dist-info/licenses/LICENSE" in files
    assert {p for p in files if (folder / p).stat().st_mode & 0o111} == {runtime.NODE}
    assert all(not (folder / name).stat().st_mode & 0o077 for name in files)
    assert all(b"secret" not in (folder / name).read_bytes() and "pytest" not in name for name in files)
    seen = set()
    for path in folder.glob("*.dist-info/RECORD"):
        with path.open(newline="") as stream:
            for name, pin, size in csv.reader(stream):
                assert name in files and name not in seen
                seen.add(name)
                if pin:
                    raw = (folder / name).read_bytes()
                    assert (fingerprint(raw), str(len(raw))) == (pin, size)
                else:
                    assert (folder / name, size) == (path, "")
    assert seen == files
    with pytest.raises(ValueError):
        lesson.prepare()
    assert (folder / runtime.NODE).read_bytes() == b"local node"


@pytest.mark.parametrize("problem", ["wrong-archive", "wrong-edition", "missing-wheel", "wrong-wheel",
                                    "rewritten-record", "missing", "link", "hardlink", "changed-tool", "traversal"])
def test_mixed_or_modified_inputs_cannot_publish_a_partial_directory(lesson, problem, monkeypatch):
    node = lesson.site / runtime.NODE
    info = next(lesson.site.glob("playwright-*.dist-info")) / "RECORD"
    if problem == "wrong-archive":
        lesson.pack.write_bytes(b"invalid zip")
    elif problem == "wrong-edition":
        (lesson.source / "release/server-requirements.txt").write_bytes(b"other edition")
    elif problem in {"missing-wheel", "wrong-wheel"}:
        key = next(k for k in lesson.wheels if "example" in k)
        if problem == "wrong-wheel":
            lesson.wheels[key] = b"wrong wheel"
        else:
            lesson.wheels.pop(key)
        lesson.pack.write_bytes(archive(lesson.wheels))
        monkeypatch.setattr(runtime, "OFFLINE_PIN", sha256(lesson.pack.read_bytes()).hexdigest())
    elif problem == "missing":
        node.unlink()
    elif problem == "link":
        other = node.rename(lesson.live / "external")
        node.symlink_to(other)
    elif problem == "hardlink":
        os.link(node, lesson.live / "external")
    elif problem == "traversal":
        with info.open("a") as stream:
            stream.write("playwright/../../escape,sha256=" + "A" * 43 + ",1\n")
    else:
        old = node.read_bytes()
        node.write_bytes(b"x" * len(old))
        if problem == "rewritten-record":
            info.write_text(info.read_text().replace(fingerprint(old), fingerprint(node.read_bytes())))
    with pytest.raises((ValueError, OSError)):
        lesson.prepare()
    assert not lesson.output.exists() and not list(lesson.live.glob(".staging-python-*"))


def test_refuses_existing_link_to_external_target(lesson):
    lesson.output.symlink_to(lesson.site, target_is_directory=True)
    with pytest.raises(ValueError):
        lesson.prepare()
    assert lesson.output.is_symlink() and (lesson.site / runtime.NODE).read_bytes() == b"local node"
