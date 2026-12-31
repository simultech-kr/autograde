"""R10.49.18 and R10.49.19 rehearsal boundaries with small synthetic, local fixtures."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tarfile import TarInfo, open as open_tar
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import prepare_faculty_live_4918 as demo
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac installer uses POSIX file and link checks")


def _zip(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, value in files.items():
            archive.writestr(name, value)
    return stream.getvalue()


def _kit(extra=None):
    folder = "src/autograde/workshops/python_bicycle/instructor/"
    files = {"release/original.whl": b"original", folder + "partial.py": b"partial", folder + "solution.py": b"full"}
    files.update(extra or {})
    files[".autograde-source-manifest.json"] = json.dumps(
        {name: sha256(value).hexdigest() for name, value in files.items()}
    ).encode()
    stream = BytesIO()
    with open_tar(fileobj=stream, mode="w:gz") as archive:
        for name, data in files.items():
            member = TarInfo(str(demo.SOURCE / name))
            member.size = len(data)
            archive.addfile(member, BytesIO(data))
    return stream.getvalue()


@pytest.fixture
def payload(monkeypatch, tmp_path):
    delivery = tmp_path.resolve() / "수령"
    files = {name: name.encode() for name in (*demo.QA, "qa-requirements.txt")}
    qa = _zip(files)
    runner = _zip({"check-python-institution.pyz": qa})
    kit = _kit()
    package = _zip({"standard/Autograde-Institution-Python.tar.gz": kit, "standard/Web-Class.pyz": runner})
    wrapper = _zip({demo.setup.SERVER: package})
    monkeypatch.setitem(demo.setup.CHECKS, demo.setup.SERVER, sha256(package).hexdigest())
    monkeypatch.setitem(demo.offline.WEB_RELEASES, demo.RELEASE + "-standard", demo.offline.WebRelease(
        sha256(kit).hexdigest(), sha256(runner).hexdigest(), sha256(qa).hexdigest(), False))
    for name in demo.PINS:
        path = delivery / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = wrapper if name == demo.SETUP else name.encode()
        path.write_bytes(data)
        monkeypatch.setitem(demo.PINS, name, sha256(data).hexdigest())
    path = delivery / "operations/offline" / demo.OFFLINE
    path.parent.mkdir(parents=True)
    path.write_bytes(b"offline")
    monkeypatch.setitem(demo.setup.OFFLINE, demo.OFFLINE, sha256(b"offline").hexdigest())
    return delivery


def test_release_source_wheel_and_teacher_materials_are_preserved(tmp_path, payload):
    runtime = tmp_path / "runtime"
    (kit, qa), files, bundle = demo.verified_delivery(payload)
    assert qa == b"qa-requirements.txt" and bundle.read_bytes() == b"offline"
    source, added = demo.unpack(runtime, kit, files)
    demo.record_inputs(runtime, source, added)
    assert (source / "release/original.whl").read_bytes() == b"original"
    assert (runtime / "수업 자료/1-60.py").read_bytes() == b"partial"
    assert (runtime / "수업 자료/2-100.py").read_bytes() == b"full"
    assert [p.name for p in (runtime / "수업 자료/학생용").iterdir()] == [demo.host.STUDENT]
    for path in (source / "release/original.whl", runtime / "faculty_live.py"):
        previous = path.read_bytes()
        path.write_bytes(b"modified")
        with pytest.raises(ValueError, match="원본"):
            demo.record_inputs(runtime, source, added)
        path.write_bytes(previous)


@pytest.mark.parametrize("name", [*demo.PINS, "operations/offline/" + demo.OFFLINE])
def test_no_mixed_edition_or_corrupt_input(payload, name):
    (payload / name).write_bytes(b"unreviewed")
    with pytest.raises(ValueError, match=demo.RELEASE):
        demo.verified_delivery(payload)


def test_refuses_linked_instructor_materials(tmp_path, payload):
    path = payload / "faculty" / demo.host.TEACHER
    link = tmp_path / "original"
    path.rename(link)
    path.symlink_to(link)
    with pytest.raises(ValueError, match="연결"):
        demo.verified_delivery(payload)


def test_qa_helpers_never_overwrite_release_files(tmp_path, payload):
    _, files, _ = demo.verified_delivery(payload)
    runtime = tmp_path / "runtime"
    with pytest.raises(FileExistsError):
        demo.unpack(runtime, _kit({demo.QA[0]: b"production"}), files)
    assert (runtime / demo.SOURCE / demo.QA[0]).read_bytes() == b"production"


def test_staging_cleans_up_failed_check_and_preserves_existing_destinations(tmp_path, monkeypatch, payload):
    monkeypatch.setattr(demo.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(demo.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(demo.sys, "version_info", (3, 12))
    monkeypatch.setattr(demo.os, "geteuid", lambda: 501)
    monkeypatch.setattr(demo, "launcher", lambda: "test launcher")
    monkeypatch.setattr(demo.subprocess, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(demo.host, "web_build", lambda root, kit, bundle: None)
    target = tmp_path.resolve() / "수업"

    def fail(start):
        assert start.name == demo.BOOT and start.stat().st_mode & 0o777 == 0o700
        raise ValueError("실행 실패")

    monkeypatch.setattr(demo.host, "check_start", fail)
    with pytest.raises(ValueError, match="실행 실패"):
        demo.prepare(payload, target)
    assert not target.exists() and not list(tmp_path.glob(".live-4918-*"))
    target.write_bytes(b"previous")
    for path in (target, payload / "malformed"):
        with pytest.raises(ValueError, match="설치 폴더"):
            demo.prepare(payload, path)
    assert target.read_bytes() == b"previous"


@pytest.mark.skipif(not Path("/usr/bin/shasum").is_file(), reason="Mac shasum is required")
def test_finder_launcher_relocates_and_does_not_run_altered_files(monkeypatch, tmp_path):
    home = tmp_path / "presenter's home"
    tools = home / "tool ' & $(false)"
    tools.mkdir(parents=True)
    interpreter = tools / "python"
    interpreter.write_text('#!/bin/sh\nprintf "%s" "$*"\n')
    interpreter.chmod(0o700)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(demo.sys, "executable", str(interpreter))
    monkeypatch.setattr(demo.shutil, "which", lambda name: str(tools / name))
    lesson = home / "lesson"
    live = lesson / ".live"
    live.mkdir(parents=True)
    (live / "faculty_feedback_live.py").write_bytes(b"ok")
    (live / "preview-inputs.sha256").write_text(sha256(b"ok").hexdigest() + "  faculty_feedback_live.py\n")
    start = lesson / demo.BOOT
    start.write_text(demo.launcher())
    assert str(home) not in start.read_text()
    start.chmod(0o700)
    moved = lesson.rename(home / "이동한 설치본")
    argv = [moved / demo.BOOT, "--check"]
    assert subprocess.check_output(argv, cwd=tmp_path, text=True) == "-IB faculty_feedback_live.py --check"
    (moved / ".live/faculty_feedback_live.py").write_bytes(b"tampered")
    result = subprocess.run(argv, cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode and not result.stdout and "시연 파일" in result.stderr


@pytest.mark.parametrize("bundled", [True, False])
def test_optional_trial_patch_runs_between_ci_and_build_and_pins_verified_files(tmp_path, monkeypatch, bundled):
    tmp_path = tmp_path.resolve()
    root = tmp_path / demo.SOURCE
    vendor = root / "scripts/deploy/web_vendor"
    kit = (b"kit", b"lock")
    if bundled:
        vendor.mkdir(parents=True)
        monkeypatch.setitem(demo.offline.WEB_RELEASES, demo.VENDOR_RELEASE + "-standard",
                            demo.offline.WebRelease(sha256(kit[0]).hexdigest(), "", "", False))
    target = root / "web/node_modules/next/dist/compiled/semver"
    target.mkdir(parents=True)
    events = []
    files = {}

    def fake_build(path, kit, offline, *, after_install):
        events.append("ci")
        after_install(path / "web")
        events.append("build")

    def fake_check(web, candidate, action):
        assert web == root / "web"
        assert candidate == (vendor if bundled else tmp_path)
        events.append(action)
        if action == "apply":
            for name in ("LICENSE", "package.json", "index.js"):
                (target / name).write_bytes(name.encode())
        return action.encode()

    monkeypatch.setattr(demo.host, "web_build", fake_build)
    monkeypatch.setattr(demo, "check_candidate", fake_check)
    if bundled:
        with pytest.raises(ValueError, match="내장"):
            demo.build_lesson(root, kit, None, files, tmp_path)
        vendor.rmdir()
        with pytest.raises(ValueError, match="원본"):
            demo.build_lesson(root, kit, None, files, None)
        vendor.mkdir()
    demo.build_lesson(root, kit, None, files, None if bundled else tmp_path)
    assert events == ["ci", "apply", "build", "verify"]
    assert files[target / "LICENSE"] == b"LICENSE"
    assert files[target / "index.js"] == b"index.js"
    assert files[target / "package.json"] == b"package.json"
    for action in ("apply", "verify"):
        assert files[tmp_path / f"semver-{action}.json"] == action.encode()


def test_reject_mixed_release_and_wrong_embedded_tool(payload):
    new = payload / demo.VENDOR_SETUP
    new.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="섞여"):
        demo.verified_delivery(payload)
    (payload / demo.SETUP).unlink()
    with pytest.raises(ValueError):
        demo.verified_delivery(payload)
    tool = payload / "scripts/next_semver_rebuild.py"
    tool.parent.mkdir()
    tool.write_bytes(b"not the tool")
    with pytest.raises(ValueError, match="검증 도구"):
        demo.check_candidate(payload / "web", payload / "scripts/deploy/web_vendor", "apply")


@pytest.mark.parametrize("bad", [{"ok": False}, {"ok": True},
                                 {"ok": True, "action": "apply", "production_approved": True},
                                 {"ok": True, "action": "verify", "production_approved": False}])
def test_trial_patch_requires_explicit_matching_receipt(tmp_path, monkeypatch, bad):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess([], 0, json.dumps(bad)))
    with pytest.raises(ValueError, match="검증"):
        demo.check_candidate(tmp_path, tmp_path, "apply")
