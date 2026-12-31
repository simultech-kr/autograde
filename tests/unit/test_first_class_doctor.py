"""Build-only Ubuntu diagnostic, with tiny local probes and a synthetic installer receipt."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

pytest.importorskip("fcntl", reason="POSIX Ubuntu diagnostic")
from scripts import build_first_class_doctor as builder
from scripts.portal_installer import first_class_doctor as doctor

SECRET = "sensitive-do-not-include"
IMAGES = {k: builder.image(k) for k in ("amd64", "arm64")}
CHOICE = "standard-amd64"


def _receipt(choice, **changes):
    edition, arch = choice.split("-")
    response = {"ok": True, "action": "build-check", "release": "7b9bba1fb0d4", "edition": edition,
                "arch": arch, "image": IMAGES[arch], "installed": False, "offline": True, "ready": True,
                "temporary_removed": True}
    response.update(changes)
    return json.dumps(response)


def _probe(folder, name, text):
    program = folder / name
    program.write_text(f"#!/bin/sh\nprintf '%s\\n' '{text}'\n")
    program.chmod(0o700)


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    kit, tools = folder / SECRET, folder / "tools"
    kit.mkdir(mode=0o700)
    tools.mkdir()
    _probe(tools, "node", "v24.18.0")
    _probe(tools, "npm", "11.16.0")
    monkeypatch.setenv("PATH", str(tools))
    monkeypatch.setenv("NODE_OPTIONS", SECRET)
    monkeypatch.setenv("TOKEN", SECRET)
    monkeypatch.setenv("TMPDIR", str(kit))

    def host(report):
        report.update(cpu=report["arch"], ubuntu="24.04")

    monkeypatch.setattr(doctor, "_host", host)

    def create(choice=CHOICE, *, code=None):
        edition, arch = choice.split("-")
        script = f"""import os, sys
from pathlib import Path
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert Path(sys.argv[0]).parent == Path.cwd() != Path({str(kit)!r})
assert os.environ['HOME'] == os.environ['TMPDIR'] == str(Path.cwd())
assert os.environ['npm_config_offline'] == 'true'
assert 'NODE_OPTIONS' not in os.environ and 'TOKEN' not in os.environ
assert sys.argv[1:] == ['build-check', '--archive', '{kit}/Autograde-Portal-{edition}.zip',
                       '--runtime', '{kit}/Autograde-Runtime-{arch}.zip']
print('{SECRET}', file=sys.stderr)
""" + (code or f"print({_receipt(choice)!r})")
        launcher = builder.installer._bundle({"__main__.py": script.encode()})
        pins = {}
        for name in doctor.members(edition, arch):
            body = launcher if name == doctor.PROGRAM else name.encode()
            (kit / name).write_bytes(body)
            pins[name] = sha256(body).hexdigest()
        return kit, choice, {choice: pins}, IMAGES

    return create


@pytest.mark.parametrize("choice", sorted(doctor.CHOICES))
@pytest.mark.parametrize("version", ("v24.15.0", "v26.13.1"))
def test_real_subprocess_is_build_only_and_offline(prepared, choice, version):
    args = prepared(choice)
    kit = args[0]
    setup = kit / "classroom-setup"
    setup.mkdir(mode=0o700)
    (setup / "classroom.local").write_text(SECRET)
    _probe(kit.parent / "tools", "node", version)
    report = doctor.check(*args)
    edition, arch = choice.split("-")
    assert report == dict(action="build-check", arch=arch, cpu=arch, code="built", edition=edition,
                          grading_verified=False, installed=False, message=doctor.SUCCESS, node=version, npm="11.16.0",
                          ok=True, production_approved=False, release="7b9bba1fb0d4",
                          schema="autograde.first-class-build-check.v1", signal=None, stage="build-check",
                          temporary_removed=True, ubuntu="24.04")
    assert (setup / "classroom.local").read_text() == SECRET


@pytest.mark.parametrize("name", list(doctor.members("standard", "amd64")))
def test_each_member_pinned_before_probe(prepared, monkeypatch, name):
    args = prepared()
    (args[0] / name).write_text("changed")
    monkeypatch.setattr(doctor, "_run", lambda *_: pytest.fail("tampered kit executed"))
    report = doctor.check(*args)
    assert not report["ok"] and report["code"] == "input" and report["node"] is None


@pytest.mark.parametrize("change", ("symlink", "hardlink", "public", "unknown", "setup_alias", "relative"))
def test_rejects_aliases_and_extra_files(prepared, change):
    kit, *rest = prepared()
    path = kit / doctor.PROGRAM
    if change == "symlink":
        path.symlink_to(path.rename(kit.parent / "alias"))
    elif change == "hardlink":
        os.link(path, kit.parent / "alias")
    elif change == "public":
        kit.chmod(0o755)
    elif change == "unknown":
        (kit / "npm").touch()
    elif change == "setup_alias":
        (kit / "classroom-setup").symlink_to(kit.parent)
    else:
        kit = Path(kit.name)
    result = doctor.check(kit, *rest)
    assert result["code"] == "input" and not result["ok"]


def test_changed_during_run_is_never_success(prepared):
    args = prepared(code=f"Path(sys.argv[3]).write_bytes(b'changed')\nprint({_receipt(CHOICE)!r})")
    result = doctor.check(*args)
    assert result["code"] == "input" and not result["ok"] and result["temporary_removed"]


def test_worker_segv_diagnosis_suppresses_secret_terminal_and_oversized_lines(prepared, capsys):
    report = doctor.check(*prepared(code=r"""
print('z' * 100000, file=sys.stderr)
print('\033[31mNext.js build worker exited with code: null and signal: SIGSEGV\033[0m', file=sys.stderr)
print('npm failed (exit 1)', file=sys.stderr)
print('sensitive-do-not-include', file=sys.stdout)
sys.exit(1)"""))
    assert report["code"] == "web_signal" and report["stage"] == "web_build" and report["signal"] == "SIGSEGV"
    assert report["message"] == "Next.js 빌드 작업자가 SIGSEGV 신호로 종료됐습니다. 원인은 확인되지 않았습니다. 설치를 중단하고 이 점검 결과만 공급사에 전달하세요."
    assert report["node"] == "v24.18.0" and report["npm"] == "11.16.0" and report["temporary_removed"]
    assert not any(report[k] for k in ("ok", "installed", "grading_verified", "production_approved"))
    assert SECRET not in json.dumps(report) and capsys.readouterr() == ("", "")


@pytest.mark.parametrize(("line", "code"), [
    ("npm error ENOSPC", "no_space"),
    ("SIGSEGV", "unknown"),
    ("Next.js build worker exited with code: null and signal: SIGSECRET", "web_build_failed"),
    ("creating an optimized production build", "web_build_failed"),
    ("pip failed with error", "python"),
    ("Permission denied", "permission_denied"),
])
def test_failure_classes_without_signal_guess(prepared, line, code):
    report = doctor.check(*prepared(code=f"print({line!r}, file=sys.stderr)\nsys.exit(1)"))
    assert not report["ok"] and report["signal"] is None and report["code"] == code


@pytest.mark.parametrize("bad", [
    _receipt(CHOICE, ready=1), _receipt(CHOICE, installed=True), _receipt(CHOICE, action="install"),
    _receipt("google-amd64"), _receipt("standard-arm64"), _receipt(CHOICE, extra=SECRET),
    _receipt(CHOICE, release="other"), _receipt(CHOICE, temporary_removed=False),
    _receipt(CHOICE).replace('"ok": true', '"ok": false, "ok": true'), SECRET,
])
def test_refuse_forged_receipt_even_if_process_exited_zero(prepared, bad):
    report = doctor.check(*prepared(code=f"print({bad!r})"))
    assert report["code"] == "receipt" and not report["ok"] and SECRET not in str(report)


@pytest.mark.parametrize(("tool", "version"), [
    ("node", "v24.14.99"), ("node", "v26.1.0-rc.1"), ("node", "v25.8.0"),
    ("node", SECRET), ("npm", f"11.9.0 {SECRET}"),
])
def test_rejects_unsupported_or_malformed_tools(prepared, tool, version):
    args = prepared()
    _probe(args[0].parent / "tools", tool, version)
    result = doctor.check(*args)
    assert not result["ok"] and result["code"] == "node_runtime" and SECRET not in str(result)


def test_timeout_and_unbounded_stdout_are_stopped_and_cleaned(prepared, monkeypatch):
    report = doctor.check(*prepared(code="print('x'*200000)"))
    assert report["code"] == "output_limit" and report["temporary_removed"]
    run = doctor._run

    def short(argv, env, work, timeout, stage):
        return run(argv, env, work, 0.2 if stage == "build-check" else timeout, stage)

    monkeypatch.setattr(doctor, "_run", short)
    report = doctor.check(*prepared(code="import time\ntime.sleep(10)"))
    assert report["code"] == "timeout" and not report["ok"] and report["temporary_removed"]


@pytest.mark.parametrize("path", (".", "kit", "link"))
def test_refuses_unsafe_tool_paths(prepared, monkeypatch, path):
    args = prepared()
    kit = args[0]
    if path == "link":
        tools = kit.parent / "tools"
        (tools / "node").unlink()
        (tools / "node").symlink_to(kit / doctor.PROGRAM)
        (kit / doctor.PROGRAM).chmod(0o700)
    else:
        monkeypatch.setenv("PATH", str(kit) if path == "kit" else ".")
    assert doctor.check(*args)["code"] == "path"


def test_rejects_unsupported_host(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(doctor.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(doctor.platform, "freedesktop_os_release", lambda: dict(ID="ubuntu", VERSION_ID="24.04"))
    report = {"arch": "amd64", "ubuntu": None}
    with pytest.raises(doctor.Failure, match="unsupported_host"):
        doctor._host(report)
    assert report["cpu"] == "arm64" and report["ubuntu"] == "24.04"


def test_standalone_pyz_is_deterministic_and_rejects_mismatches_and_install_cli(tmp_path, monkeypatch):
    archives = {e: e.encode() for e in ("standard", "google")}
    profile = replace(builder.resolve(builder.FIRST_CLASS),
                      archives={e: sha256(p).hexdigest() for e, p in archives.items()})
    monkeypatch.setattr(builder.receiving, "PROFILE", profile)
    monkeypatch.setattr(builder, "resolve", lambda _: profile)
    monkeypatch.setattr(builder.portal, "reviewed", lambda media, *, release: archives)
    data = builder.build(tmp_path)
    assert data == builder.build(tmp_path)
    with ZipFile(BytesIO(data)) as archive:
        assert not any(f.endswith(("install_assist.py", "offline_install.py")) for f in archive.namelist())
        script = archive.read("__main__.py")
        assert profile.installer.encode() in script
        assert all(choice.encode() in script for choice in doctor.CHOICES)
    path = tmp_path / builder.NAME
    path.write_bytes(data)
    for args in ([], ["--expect", "google-arm64"], ["install"], ["--directory", SECRET], ["--json"]):
        result = subprocess.run([sys.executable, "-ISB", path, "--json", "--expect", CHOICE,
                                 "--kit", tmp_path / SECRET, *args], check=False, timeout=10, capture_output=True)
        assert result.returncode == 1 and not result.stderr and SECRET.encode() not in result.stdout
        response = json.loads(result.stdout)
        assert not response["ok"] and response["stage"] == "input" and not response["production_approved"]
    monkeypatch.setattr(builder.installer, "build", lambda *, release: b"wrong")
    with pytest.raises(ValueError):
        builder.build(tmp_path)
