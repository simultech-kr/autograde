"""Tiny local fixtures for the offline build rehearsal. No child processes or installations."""
from argparse import Namespace
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institution build rehearsal requires macOS or Linux", allow_module_level=True)

from scripts.institution_receiving import receive
from scripts.portal_update import rehearsal as tool


TARGET = "ubuntu-amd64"
EDITION = "standard"
KEY = EDITION + "-" + TARGET
WHEEL = "wheels/fixture-1-py3-none-any.whl"
NPM = str(tool.runtime.cache_path("npm/sample/module.tgz", b"tgz"))
PAYLOADS = {WHEEL: b"wheel", NPM: b"tgz"}
PRIVATE = "private-child-log-identifier"
COMMANDS = [
    ("venv", [Path("/tool/python"), "-m", "venv", "virtual"]),
    ("pip", ["python", "-m", "pip", "install", "-r", "requirements.txt"]),
    ("python_check", ["python", "-m", "pip", "check"]),
    ("npm_ci", ["npm", "ci", "--include=dev"]),
    ("next_build", ["npm", "run", "build"]),
]


def digest(raw):
    return sha256(raw).hexdigest()


def kit_bytes(*, extra=False, wrong=False, missing=False):
    raw = BytesIO()
    with ZipFile(raw, "w") as archive:
        # An executable entry point would raise immediately if evaluated.
        archive.writestr("__main__.py", f"raise AssertionError({PRIVATE!r})")
        archive.writestr("meta.json", b"{}")
        archive.writestr("data/" + digest(b"wheel"), b"bad wheel" if wrong else b"wheel")
        if not missing:
            archive.writestr("data/" + digest(b"tgz"), b"tgz")
        if extra:
            archive.writestr("data/" + digest(b"extra"), b"extra")
    return raw.getvalue()


def bodies(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def case(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    kit = base / "Portal-Offline.pyz"
    kit.write_bytes(kit_bytes())
    installer = base / "installer.zip"
    installer.write_bytes(b"reviewed installer")
    args = Namespace(installer=installer, cache=base / "new cache", from_kit=kit)
    catalog = dict(installers={digest(installer.read_bytes()): dict(
        edition=EDITION, release="e27cbae6b282", server_sha256=digest(b"server"))},
        packages={KEY: {name: digest(raw) for name, raw in PAYLOADS.items()}},
        kits={KEY: digest(kit.read_bytes())})

    def server(stream, edition, pin):
        assert stream.read() == b"reviewed installer" and pin == digest(b"server") and edition == EDITION
        return {"source/example": b"source", "README.md": b"excluded"}

    monkeypatch.setattr(tool, "verified_server", server)
    monkeypatch.setattr(tool, "_target", lambda: TARGET)
    return SimpleNamespace(base=base, args=args, catalog=catalog, kit=kit, installer=installer,
                           cache=args.cache, items=catalog["packages"][KEY])


def test_extract_treats_kit_as_data_only(case, monkeypatch):
    original = ZipFile.read
    opened = []

    def read(self, member, *args, **kwargs):
        name = getattr(member, "filename", member)
        assert name.startswith("data/")
        opened.append(name)
        return original(self, member, *args, **kwargs)

    monkeypatch.setattr(ZipFile, "read", read)
    tool._extract(case.kit, case.catalog["kits"][KEY], case.items, case.cache)
    assert sorted(opened) == sorted("data/" + pin for pin in case.items.values())
    assert bodies(case.cache) == PAYLOADS


@pytest.mark.parametrize("problem", ["fingerprint", "extra", "missing", "wrong"])
def test_rejects_changed_kit_unknown_member_and_payload(case, problem):
    content = kit_bytes(**{problem: True}) if problem != "fingerprint" else kit_bytes()
    case.kit.write_bytes(content)
    pin = digest(content) if problem != "fingerprint" else digest(b"unexpected")
    with pytest.raises(tool.runtime.Stop, match="kit"):
        tool._extract(case.kit, pin, case.items, case.cache)
    assert not case.cache.exists()


@pytest.mark.parametrize("problem", [None, "installer", "changed", "missing", "link", "hardlink"])
def test_inputs_verify_selected_packages_and_copy_only_source(case, problem):
    for name, data in PAYLOADS.items():
        tool.runtime.write(case.cache / name, data)
    tool.runtime.write(case.cache / "npm/unlisted", b"ignore")
    scratch = case.base / "scratch"
    wheel = case.cache / WHEEL
    if problem == "installer":
        case.installer.write_bytes(b"wrong edition")
    elif problem == "changed":
        wheel.write_bytes(b"changed")
    elif problem == "missing":
        wheel.unlink()
    elif problem == "link":
        wheel.symlink_to(wheel.rename(case.base / "original"))
    elif problem == "hardlink":
        os.link(wheel, case.base / "alias")
    result = {}
    args = case.installer, case.cache, case.catalog, TARGET, scratch, result
    if problem:
        with pytest.raises((tool.runtime.Stop, OSError)):
            tool._inputs(*args)
        assert result["phase"] == ("installer" if problem == "installer" else "cache")
        assert "verified_packages" not in result
    else:
        assert tool._inputs(*args) == scratch / "source"
        assert bodies(scratch) == {**PAYLOADS, "source/example": b"source"}
        assert result["verified_packages"] == 2 and result["edition"] == EDITION
        assert result["installer_sha256"] == digest(case.installer.read_bytes())


def test_runner_groups_exact_commands_and_records_failed_attempt(monkeypatch):
    ticks = iter([0, 1, 2, 4, 5, 8, 9, 13, 14, 19, 20, 21])
    monkeypatch.setattr(tool, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    result = dict(timings={})
    calls = []

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        if len(calls) > len(COMMANDS):
            raise subprocess.TimeoutExpired(PRIVATE, 900)

    execute = tool._runner(result, run)
    for index, (phase, argv) in enumerate(COMMANDS, start=1):
        execute(argv, cwd="/tmp", env={"dummy": "ok"})
        assert result["phase"] == ("web_check" if phase in ("npm_ci", "next_build") else phase)
        assert calls[-1] == (list(map(str, argv)), dict(cwd="/tmp", env={"dummy": "ok"}, timeout=900))
        assert result["timings"][phase] == dict(calls=1, total_ms=index*1000, longest_ms=index*1000)
    with pytest.raises(subprocess.TimeoutExpired):
        execute(COMMANDS[-1][1])
    assert result["phase"] == "next_build"
    assert result["timings"]["next_build"] == dict(calls=2, total_ms=6000, longest_ms=5000)
    assert PRIVATE not in json.dumps(result)


@pytest.mark.parametrize("option", [dict(timeout=100), dict(capture=True), dict(initial_identity=True)])
def test_runner_rejects_unreviewed_execution_modes(option):
    result = dict(timings={})
    with pytest.raises(tool.runtime.Stop, match="npm_ci"):
        tool._runner(result, lambda *_a, **_kw: pytest.fail("Unexpected call"))(["npm", "ci"], **option)
    assert result["timings"] == {}


@pytest.fixture
def trial(case, monkeypatch):
    """Exercise real command wrapping and publication, substituting the build subprocess boundary."""
    case.issued, case.killed, case.temp = [], [], []
    case.action = None
    case.after = lambda: None
    case.web_digest = digest(b"web")
    case.steps = COMMANDS

    class Child:
        pid = 1709

        def __init__(self, args, **options):
            assert all(options[k] == subprocess.DEVNULL for k in ("stdin", "stdout", "stderr"))
            assert options["start_new_session"] is True
            self.step = tool._phase(args)
            case.issued.append(self.step)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def wait(self, timeout):
            assert timeout == 900
            if self.step == "next_build":
                if isinstance(case.action, BaseException):
                    raise case.action
                if case.action == "nonzero":
                    return 3
            return 0

    def reserved(*, timeout=900):
        pytest.fail("Original deploy.execute must remain unused")

    @contextmanager
    def isolated(tmp, endpoint, source):
        assert source == tmp / "source" and endpoint is None
        assert bodies(tmp) == {**PAYLOADS, "source/example": b"source"}
        deploy = SimpleNamespace(execute=reserved)
        try:
            yield deploy
        finally:
            case.restored = deploy.execute is reserved

    def build(deploy, source, profile, binaries):
        assert profile == {} and binaries == {}
        # npm may modify files during a build. These bytes cannot become the published cache.
        (source.parent / NPM).write_bytes(b"modified during npm ci")
        (source.parent / "npm/unlisted").write_bytes(PRIVATE.encode())
        for _, args in case.steps:
            deploy.execute(args)
        case.after()
        return case.web_digest

    def temporary(**kwargs):
        item = TemporaryDirectory(dir=kwargs.pop("dir", case.base), **kwargs)
        case.temp.append(Path(item.name))
        return item

    monkeypatch.setattr(tool, "TemporaryDirectory", temporary)
    monkeypatch.setattr(tool, "subprocess", SimpleNamespace(
        Popen=Child, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired))
    monkeypatch.setattr(tool.os, "killpg", lambda pid, sig: case.killed.append((pid, sig)))
    monkeypatch.setattr(tool.runtime, "isolated", isolated)
    monkeypatch.setattr(tool.runtime, "tools", lambda: {})
    monkeypatch.setattr(tool.runtime, "profile_for", lambda *_: {})
    monkeypatch.setattr(tool.runtime, "trial", build)
    return case


def rehearse(trial):
    result = tool.rehearse(trial.args, trial.catalog)
    assert not any(result[k] for k in ("installed", "services_started", "production_approved"))
    assert result["temporary_removed"] is True and all(not p.exists() for p in trial.temp)
    assert PRIVATE not in json.dumps(result) and str(trial.base) not in json.dumps(result)
    if trial.issued:
        assert trial.restored
    return result


def test_new_cache_from_verified_kit_then_read_only_rehearsal(trial):
    original = trial.kit.read_bytes()
    first = rehearse(trial)
    assert first["ok"] and first["phase"] == "complete" and first["web_verified"]
    assert first["cache_created"] and stat.S_IMODE(trial.cache.stat().st_mode) == 0o700
    assert bodies(trial.cache) == PAYLOADS and trial.kit.read_bytes() == original
    trial.args.from_kit = None
    second = rehearse(trial)
    assert second["ok"] and not second["cache_created"] and bodies(trial.cache) == PAYLOADS


@pytest.mark.parametrize("last_complete", ["npm_ci", "next_build"])
def test_web_validation_after_successful_command_has_its_own_phase(trial, last_complete):
    def fail_verification():
        raise ValueError(PRIVATE)

    trial.after = fail_verification
    trial.steps = COMMANDS[:4] if last_complete == "npm_ci" else COMMANDS
    result = rehearse(trial)
    assert trial.issued[-1] == last_complete
    assert result["phase"] == "web_check" and not result["timed_out"]
    assert not result["ok"] and not result["cache_created"] and not trial.cache.exists()


@pytest.mark.parametrize("problem", ["existing", "late", "during_publish", "kit", "installer", "incomplete",
                                     "bad_web", "partial", "new_parent"])
def test_no_partial_publish_or_overwrite(trial, problem, monkeypatch):
    expected = "destination"
    if problem == "existing":
        trial.cache.mkdir()
        (trial.cache / "keep").write_bytes(b"keep")
    elif problem == "late":
        trial.after = trial.cache.mkdir
    elif problem == "during_publish":
        original = receive._publish

        def race(stage, destination):
            destination.mkdir()
            original(stage, destination)

        monkeypatch.setattr(receive, "_publish", race)
    elif problem == "kit":
        expected = "kit"
        trial.after = lambda: trial.kit.write_bytes(b"changed")
    elif problem == "installer":
        expected = "installer"
        trial.after = lambda: trial.installer.write_bytes(b"changed")
    elif problem == "partial":
        expected = "kit"
        original_write = tool.runtime.write

        def interrupted(path, body):
            original_write(path, body)
            if "verified" in path.parts and body == b"wheel":
                raise KeyboardInterrupt(PRIVATE)

        monkeypatch.setattr(tool.runtime, "write", interrupted)
    elif problem == "new_parent":
        target = trial.base / "parent"
        target.mkdir()
        trial.args.cache = trial.cache = target / "cache"

        def replace():
            target.rename(trial.base / "previous")
            target.mkdir()

        trial.after = replace
    elif problem == "incomplete":
        expected = "web_check"
        trial.steps = COMMANDS[:-1]
    elif problem == "bad_web":
        expected = "web_check"
        trial.web_digest = "truncated"
    row = rehearse(trial)
    assert not row["ok"] and not row["cache_created"] and row["phase"] == expected
    if problem == "existing":
        assert not trial.issued and bodies(trial.cache) == {"keep": b"keep"}
    elif problem in ("late", "during_publish"):
        assert trial.cache.is_dir() and not list(trial.cache.iterdir())
    else:
        assert not trial.cache.exists()


@pytest.mark.parametrize("failure", ["nonzero", subprocess.TimeoutExpired(PRIVATE, 900, output=PRIVATE),
                                    KeyboardInterrupt(PRIVATE), RuntimeError(PRIVATE)])
def test_child_errors_are_redacted_and_private_build_is_removed(trial, failure, capsys):
    trial.action = failure
    result = rehearse(trial)
    assert not result["ok"] and result["phase"] == "next_build"
    assert result["timed_out"] is isinstance(failure, subprocess.TimeoutExpired)
    assert result["timings"]["next_build"]["calls"] == 1 and not trial.cache.exists()
    assert not result["web_verified"] and not result["cache_created"]
    assert trial.killed == ([] if failure == "nonzero" else [(1709, signal.SIGKILL)])
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("timeout", [False, True])
def test_cli_prints_one_receipt_and_never_a_local_path_or_child_output(trial, monkeypatch, capfd, timeout):
    if timeout:
        trial.action = subprocess.TimeoutExpired(PRIVATE, 900, output=PRIVATE, stderr=PRIVATE)
    argv = ["program.pyz", "--installer", str(trial.installer), "--cache", str(trial.cache),
            "--from-kit", str(trial.kit)]
    monkeypatch.setattr(sys, "argv", argv)
    mask = os.umask(0o077)
    try:
        assert tool.main(trial.catalog) == int(timeout)
    finally:
        os.umask(mask)
    stdout, stderr = capfd.readouterr()
    assert not stderr and stdout.count("\n") == 1
    assert PRIVATE not in stdout and str(trial.base) not in stdout
    row = json.loads(stdout)
    assert row["ok"] is row["cache_created"] is (not timeout)
    assert row["timed_out"] is timeout
    assert row["phase"] == ("next_build" if timeout else "complete")
    assert row["temporary_removed"] and all(not p.exists() for p in trial.temp)
