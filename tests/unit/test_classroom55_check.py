"""Exercise the portable checker with an inert local stand-in. Never use Docker."""

import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.classroom55 import check

IMAGE = "docker.io/library/autograde-kit-python-312-" + "a" * 16 + "@sha256:" + "a" * 64
GRADER = "grader/Autograde-Python-Grader-linux-arm64.pyz"
SPEC = {
    "target": "ubuntu-arm64",
    "edition": "standard",
    "release": "R10.49.55",
    "grader": GRADER,
    "runner_image": IMAGE,
}
FAKE = b"""import sys, json, os
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.argv[1:] == ["--verify-only", "--json"]
with open(os.environ["AG_TEST_TRACE"],"a") as stream:
    stream.write("verified\\n")
print("PRIVATE", file=sys.stderr)
print(json.dumps(dict(ok=True, status="verified", arch="arm64", production_approved=False)))
"""


@pytest.fixture
def kit(tmp_path, monkeypatch):
    if sys.version_info[:2] != (3, 12) or os.name != "posix":
        pytest.skip("Kit subprocess requires POSIX Python 3.12")
    root = tmp_path / "기관 내부 PRIVATE"
    files = {
        GRADER: FAKE,
        "START.html": b"kit",
        "server/START.html": b"server",
        "server/Autograde-Compact.zip": b"x" * ((1 << 20) + 17),
        "classroom/START.html": b"guide",
    }
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    spec = dict(
        SPEC, files={name: [len(b), sha256(b).hexdigest()] for name, b in files.items()}
    )
    source = Path(check.__file__).read_text(encoding="utf-8")
    assert source.count("SPEC = None") == 1
    (root / "check.py").write_text(
        source.replace("SPEC = None", "SPEC = " + repr(spec)), encoding="utf-8"
    )
    monkeypatch.setenv("AG_TEST_TRACE", str(tmp_path / "calls"))
    return root


def invoke(root, *args, rc=0):
    child = subprocess.run(
        [sys.executable, "-ISB", root / "check.py", *args, "--json"],
        capture_output=True,
        check=False,
        timeout=8,
    )
    assert child.returncode == rc and not child.stderr
    assert b"PRIVATE" not in child.stdout and os.fsencode(root) not in child.stdout
    row = json.loads(child.stdout)
    assert row["ok"] is (rc == 0) and row["production_approved"] is False
    return row


def test_default_and_recheck_do_not_read_local_profile_or_start_docker(kit, tmp_path):
    assert invoke(kit) == {
        "ok": True,
        "code": "verified",
        "production_approved": False,
        "edition": "standard",
        "release": "R10.49.55",
        "target": "ubuntu-arm64",
        "runner_image": IMAGE,
    }
    (kit / "server/classroom.json").write_text("PRIVATE")
    (kit / "server/install.log").write_text("PRIVATE")
    assert invoke(kit, "--verify-only")["code"] == "verified"
    assert (tmp_path / "calls").read_text().splitlines() == ["verified", "verified"]
    assert not (kit / "__pycache__").exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS aliases only")
def test_mac_system_alias_to_private_temp_directory_is_allowed(kit):
    real = kit.resolve()
    if not str(real).startswith(("/private/var/", "/private/tmp/")):
        pytest.skip("Temporary directory has no macOS alias")
    assert invoke(Path(str(real).removeprefix("/private")))["code"] == "verified"


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "size",
        "bytes",
        "link",
        "directory",
        "hardlink",
        "ancestor",
        "grader",
        "script",
        "fifo",
    ],
)
def test_tamper_fails_before_running_any_subprocess(kit, tmp_path, change):
    original = kit / {
        "directory": "server",
        "grader": GRADER,
        "script": "check.py",
    }.get(change, "server/START.html")
    hidden = tmp_path / "PRIVATE"
    if change == "missing":
        original.unlink()
    elif change == "size":
        original.write_bytes(b"")
    elif change == "bytes":
        original.write_bytes(b"SERVER")
    elif change == "hardlink":
        os.link(original, hidden)
    elif change == "ancestor":
        hidden.symlink_to(kit, target_is_directory=True)
        kit = hidden
    elif change == "fifo":
        original.unlink()
        os.mkfifo(original)
    else:
        original.rename(hidden)
        original.symlink_to(hidden, target_is_directory=change == "directory")
    assert invoke(kit, rc=1)["code"] == "files"
    assert not (tmp_path / "calls").exists()


def test_cli_text_matches_read_only_image_field(monkeypatch, capsys):
    monkeypatch.setattr(
        check, "run", lambda args: {"ok": True, "code": "ready", "runner_image": IMAGE}
    )
    assert check.main(["--check"]) == 0
    out, err = capsys.readouterr()
    assert (
        not err and "[ready]" in out and "대조" in out and out.splitlines()[-1] == IMAGE
    )


def test_active_checks_stop_at_host_guard(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(check, "SPEC", SPEC)
    monkeypatch.setattr(
        check, "os", SimpleNamespace(getuid=lambda: 0, geteuid=lambda: 0)
    )
    monkeypatch.setattr(check, "grader", lambda _, mode: calls.append(mode))
    assert check.check(tmp_path, "--verify-only") == "verified"
    for mode in ("--check", "--install-grader"):
        with pytest.raises(check.Stop, match="account"):
            check.check(tmp_path, mode)
    assert calls == ["--verify-only"] * 3


@pytest.mark.parametrize(
    "args",
    [
        ["--install"],
        ["PRIVATE"],
        ["--json"],
        ["--verify-only", "--check"],
        ["--install-grader", "--install-grader"],
    ],
)
def test_ambiguous_or_extra_options_fail_closed(kit, args, tmp_path):
    assert invoke(kit, *args, rc=1)["code"] == "arguments"
    assert not (tmp_path / "calls").exists()


@pytest.mark.parametrize(
    "target,system,cpu,version,uid,expected",
    [
        ("ubuntu-arm64", "linux", "aarch64", "24.04", 501, None),
        ("ubuntu-amd64", "linux", "x86_64", "24.04", 1000, None),
        ("macos-arm64", "darwin", "arm64", "-", 501, None),
        ("ubuntu-arm64", "linux", "x86_64", "24.04", 1000, "target"),
        ("ubuntu-amd64", "linux", "x86_64", "22.04", 1000, "target"),
        ("macos-arm64", "darwin", "x86_64", "-", 501, "target"),
        ("ubuntu-arm64", "linux", "aarch64", "24.04", 0, "account"),
    ],
)
def test_engine_guard(monkeypatch, target, system, cpu, version, uid, expected):
    monkeypatch.setattr(
        check, "os", SimpleNamespace(getuid=lambda: uid, geteuid=lambda: uid)
    )
    monkeypatch.setattr(check, "sys", SimpleNamespace(platform=system))
    monkeypatch.setattr(
        check,
        "platform",
        SimpleNamespace(
            machine=lambda: cpu,
            freedesktop_os_release=lambda: {"ID": "ubuntu", "VERSION_ID": version},
        ),
    )
    if expected:
        with pytest.raises(check.Stop, match=expected):
            check.host(target)
    else:
        check.host(target)


@pytest.mark.parametrize(
    "mode,events,code,rc",
    [
        ("--check", ["reused"], "ready", 0),
        ("--check", ["missing"], "missing", 2),
        ("--install-grader", ["missing", "installed", "reused"], "installed", 0),
        ("--install-grader", ["missing", "reused", "reused"], "ready", 0),
        ("--install-grader", ["reused"], "ready", 0),
        ("--install-grader", ["identity"], "identity", 2),
        ("--install-grader", ["remote"], "remote", 2),
        ("--install-grader", ["missing", "store"], "store", 2),
        ("--install-grader", ["missing", "installed", "probe"], "probe", 2),
        ("--install-grader", ["wrong_pin"], "grader", 2),
        ("--install-grader", ["duplicate"], "grader", 2),
        ("--install-grader", ["timeout"], "timeout", 2),
    ],
)
def test_explicit_missing_only_then_recheck(
    monkeypatch, tmp_path, capsys, mode, events, code, rc
):
    calls = []
    path = tmp_path / "PRIVATE.pyz"
    steps = iter(["verified", *events])

    def fake(args, **kw):
        assert args[:3] == [sys.executable, "-ISB", path] and args[-1] == "--json"
        assert (
            kw["cwd"] == tmp_path and kw["stderr"] == kw["stdin"] == subprocess.DEVNULL
        )
        calls.append(args[3])
        step = next(steps)
        if step == "timeout":
            raise subprocess.TimeoutExpired("PRIVATE", 10)
        if step == "duplicate":
            raw = b'{"ok":true,"ok":false,"error":"missing","message":"PRIVATE"}'
            return subprocess.CompletedProcess(args, 1, raw)
        if step in check.GRADER_ERRORS:
            obj = {"ok": False, "error": step, "message": "PRIVATE"}
        else:
            obj = {
                "ok": True,
                "production_approved": False,
                "arch": "arm64",
                "status": step,
            }
            if step != "verified":
                obj.update(probe="ok", runner_image=IMAGE)
            if step == "wrong_pin":
                obj.update(status="reused", runner_image="PRIVATE")
        return subprocess.CompletedProcess(
            args, int(not obj["ok"]), json.dumps(obj).encode()
        )

    monkeypatch.setattr(check, "SPEC", SPEC)
    monkeypatch.setattr(check, "host", lambda target: None)
    monkeypatch.setattr(check.subprocess, "run", fake)
    monkeypatch.setattr(
        check, "run", lambda args: {"ok": True, "code": check.check(path, mode)}
    )
    assert check.main([mode, "--json"]) == rc
    out, err = capsys.readouterr()
    assert not err and "PRIVATE" not in out and json.loads(out)["code"] == code
    assert (
        calls == ["--verify-only", "--check", "--install", "--check"][: 1 + len(events)]
    )
