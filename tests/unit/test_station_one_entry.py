"""Standalone classroom entry: offline rehearsal, explicit image consent, no production approval."""
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys
import warnings
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu rehearsal media require POSIX file semantics", allow_module_level=True)

from scripts import station_one_entry as runner
from scripts.build_station_one import stored


@pytest.fixture
def spec():
    return dict(release="R10.49.54", edition="standard", cpu="amd64", file="practice.pyz",
                installer="install.zip", runner_image="docker.io/library/autograde-kit-python-312-fake@sha256:sample",
                pins={"install.zip": [3, sha256(b"zip").hexdigest()]})


@pytest.mark.parametrize("argv", [[], ["--install-grader"], ["--verify-only", "--install-grader"],
                                  ["--preflight", "--install-grader"], ["--preflight", "--verify-only"],
                                  ["--preflight", "--rehearse", "a"], ["--rehearse"], ["--pre"]])
def test_unambiguous_mode_required(argv, capsys):
    with pytest.raises(SystemExit) as err:
        runner.parse(argv)
    assert err.value.code == 2
    assert "--install-grader" in capsys.readouterr().err


@pytest.mark.parametrize("fault", ["duplicate", "traversal", "unexpected", "missing", "replaced",
                                   "symlink", "hardlink", "parent-link", "oversized", "renamed"])
def test_only_the_exact_file_and_known_destination_are_accepted(tmp_path, spec, fault):
    source = tmp_path / "media"
    source.mkdir()
    bundle = source / spec["file"]
    payload = {"__main__.py": b"print(1)", "install.zip": b"zip"}
    if fault in ("traversal", "unexpected"):
        payload["../extra" if fault == "traversal" else "forgotten.txt"] = b"xyz"
    if fault == "replaced":
        payload["install.zip"] = b"bad"
    if fault == "missing":
        del payload["install.zip"]
    bundle.write_bytes(stored(payload))
    if fault == "symlink":
        target = bundle.rename(source / "alias")
        bundle.symlink_to(target)
    elif fault == "hardlink":
        (source / "alias").hardlink_to(bundle)
    elif fault == "parent-link":
        (tmp_path / "alias").symlink_to(source, target_is_directory=True)
        bundle = tmp_path / "alias" / bundle.name
    elif fault == "duplicate":
        with warnings.catch_warnings(), ZipFile(bundle, "a") as z:
            warnings.simplefilter("ignore", UserWarning)
            z.writestr("install.zip", b"zip")
    elif fault == "oversized":
        spec["pins"]["install.zip"][0] = 180 << 20
    elif fault == "renamed":
        bundle = bundle.rename(source / "other.pyz")
    out = tmp_path / "work"
    out.mkdir()
    with pytest.raises(runner.Stop, match="media"):
        runner.unpack(bundle, out, spec)
    assert not (tmp_path / "extra").exists()


def test_read_only_check_no_dependencies_or_engine(monkeypatch, spec, tmp_path):
    monkeypatch.setattr(runner.sys, "flags", SimpleNamespace(isolated=True, no_site=True, dont_write_bytecode=True))
    monkeypatch.setattr(runner.sys, "version_info", (3, 12))
    monkeypatch.setattr(runner.os, "getuid", lambda: 1000)
    monkeypatch.setattr(runner.os, "geteuid", lambda: 1000)
    bundle = tmp_path / spec["file"]
    bundle.write_bytes(stored({"__main__.py": b"print(1)", "install.zip": b"zip"}))
    calls = []
    monkeypatch.setattr(runner, "station", lambda py, work, s, env, flag: calls.append((work, flag)) or {})
    monkeypatch.setattr(runner, "grader", lambda py, work, s, env, flag: calls.append((work, flag)))
    for name in ("classroom", "engine", "prerequisites", "qa_python"):
        monkeypatch.setattr(runner, name, lambda *a: pytest.fail("read-only verification started rehearsal"))
    outcome = runner.execute(runner.parse(["--verify-only"]), spec, bundle)
    assert outcome["code"] == "verified" and not outcome["ready"]
    assert [flag for _, flag in calls] == ["--verify-only"] * 2
    assert all(not path.exists() for path, _ in calls)


@pytest.mark.parametrize("endpoint", ["tcp://127.0.0.1:2375", "ssh://robot@intranet", "unix:///no.sock#x",
                                      "http://host", "unix://relative", "unix:///dev/null"])
def test_no_remote_or_ambiguous_docker(monkeypatch, endpoint):
    monkeypatch.setenv("DOCKER_HOST", endpoint)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setattr(runner, "run", lambda *a: pytest.fail("unapproved endpoint reached Docker"))
    with pytest.raises(runner.Stop, match="engine"):
        runner.engine({})


@pytest.mark.parametrize("fault", ["parent", "exists", "dotdot", "dangling", "marker", "sudo", "used", "space"])
def test_site_protection(monkeypatch, tmp_path, fault):
    monkeypatch.setattr(runner.sys, "platform", "linux")
    monkeypatch.setattr(runner.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(runner.platform, "freedesktop_os_release", lambda: {"ID": "ubuntu", "VERSION_ID": "24.04"})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    for key in ("AUTOGRADE_CONFIG", "AUTOGRADE_PILOT_CONFIG", "SUDO_USER"):
        monkeypatch.delenv(key, raising=False)
    package = tmp_path / "test.pyz"
    output = tmp_path / "runs" / "result"
    output.parent.mkdir()
    if fault == "parent":
        (tmp_path / "alias").symlink_to(output.parent, target_is_directory=True)
        output = tmp_path / "alias" / "result"
    elif fault == "exists":
        output.mkdir()
    elif fault == "dotdot":
        output = output.parent / ".." / "another"
    elif fault == "dangling":
        output.symlink_to(tmp_path / "missing")
    elif fault == "marker":
        (tmp_path / "deployment.json").write_text("existing")
    elif fault == "sudo":
        monkeypatch.setenv("SUDO_USER", "test")
    elif fault == "used":
        monkeypatch.setenv("AUTOGRADE_PILOT_CONFIG", "live")
    elif fault == "space":
        monkeypatch.setattr(runner.shutil, "disk_usage", lambda path: SimpleNamespace(free=(8 << 30)-1))
    code = "station" if fault in ("sudo", "used", "marker") else "space" if fault == "space" else "output"
    with pytest.raises(runner.Stop, match=code):
        runner.prerequisites("arm64", package, output)
    if fault == "marker":
        assert (tmp_path / "deployment.json").read_text() == "existing"


@pytest.mark.parametrize("fault", ["exists", "busy", "storage"])
def test_image_absence_requires_compatible_empty_engine(monkeypatch, spec, fault):
    def docker(cmd, *_):
        if "image" in cmd:
            return "unverified" if fault == "exists" else ""
        if "ps" in cmd:
            return "busy" if fault == "busy" else ""
        return "[]"

    monkeypatch.setattr(runner, "run", docker)
    with pytest.raises(runner.Stop, match=dict(exists="grader", busy="station", storage="store")[fault]):
        runner.missing_image({}, spec)


@pytest.mark.parametrize("action", ["preflight", "missing", "installed", "reused", "wrong-host", "failed-install"])
def test_empty_engine_requires_explicit_choice(monkeypatch, tmp_path, spec, action):
    monkeypatch.setattr(runner, "engine", lambda env: None)
    monkeypatch.setattr(runner, "qa_python", lambda *_: "venv")
    monkeypatch.setattr(runner, "missing_image", lambda *_: None)
    events = []

    def station(py, work, spec, env, *args):
        events.append(args or ("preflight",))
        if action == "wrong-host":
            raise runner.Stop("station")
        if action != "reused" and (action == "failed-install" or ("--install",) not in events):
            raise runner.Stop("grader")
        return {"rehearsal_passed": bool(args)}

    def grader(py, work, spec, env, flag):
        events.append((flag,))
        return "installed"

    monkeypatch.setattr(runner, "station", station)
    monkeypatch.setattr(runner, "grader", grader)
    argv = ["--preflight"] if action == "preflight" else ["--rehearse", str(tmp_path / "report")]
    if action not in ("preflight", "missing"):
        argv.append("--install-grader")
    args = runner.parse(argv + ["--json"])
    if action in ("missing", "wrong-host", "failed-install"):
        code = dict(missing="needs_grader", **{"wrong-host": "station", "failed-install": "grader"})[action]
        with pytest.raises(runner.Stop, match=code):
            runner.classroom(args, spec, tmp_path, {})
        assert ("--install",) not in events or action == "failed-install"
        assert not any(x[0] == "--rehearse" for x in events)
    else:
        outcome = runner.classroom(args, spec, tmp_path, {})
        if action == "preflight":
            assert not outcome["ready"] and outcome["code"] == "needs_grader"
            assert events == [("preflight",)]
        else:
            assert outcome["rehearsal_passed"] and outcome["grader_installed"] is (action == "installed")
            assert events.count(("--install",)) == int(action == "installed")
            assert events[-2] == ("preflight",) and events[-1][0] == "--rehearse"


@pytest.mark.parametrize(("key", "bad"), [("edition", "google"), ("target", "ubuntu-arm64"),
                         ("external_google_account_tested", True), ("production_approved", True),
                         ("scores", [60, 60, 100]), ("restored", 1), ("previous_best", 60),
                         ("rehearsal_passed", False), ("clean_stops", 1), ("archive_sha256", "0"*64)])
def test_mixed_or_incomplete_trial_is_rejected(key, bad, spec, tmp_path, monkeypatch):
    data = dict(ok=True, action="rehearse", release=spec["release"], target="ubuntu-amd64", edition="standard",
                archive_sha256=spec["pins"]["install.zip"][1], synthetic=True, services_started=True,
                external_google_account_tested=False, production_approved=False, rehearsal_passed=True,
                scores=[60, 100, 60], previous_best=100, clean_stops=2, restored=True, secret="unrelated")
    monkeypatch.setattr(runner, "run", lambda *a, **kw: data)
    assert "secret" not in runner.station("venv", tmp_path, spec, {}, "--rehearse", tmp_path / "result")
    data[key] = bad
    with pytest.raises(runner.Stop, match="receipt"):
        runner.station("venv", tmp_path, spec, {}, "--rehearse", tmp_path / "result")


def test_failure_never_echoes_sensitive_output(monkeypatch, spec, capsys):
    monkeypatch.setattr(runner, "PACK", spec)
    def fail(*args):
        raise OSError("sensitive account or credential")
    monkeypatch.setattr(runner, "execute", fail)
    assert runner.main(["--preflight", "--json"]) == 1
    out, err = capsys.readouterr()
    assert "sensitive" not in out + err
    data = json.loads(out)
    assert data["ok"] is False and data["production_approved"] is False
    assert data["ready"] is False and not data["rehearsal_passed"]


def test_python_environment_uses_pinned_local_paths_only(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(runner, "run", lambda cmd, *args: calls.append(cmd))
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    for i in range(25):
        (wheels / f"{i}.whl").touch()
    runner.qa_python(tmp_path, {})
    install = calls[1]
    assert all(flag in install for flag in ("--isolated", "--no-index", "--no-deps", "--only-binary=:all:"))
    assert install[-25:] == sorted(wheels.iterdir())
    assert calls[2][-1] == "check"


@pytest.mark.parametrize("returncode,body", [(1, '{"ok":true}'), (0, '{"ok":false}'),
                                             (0, '{"ok":1}'), (0, 'not json')])
def test_nonzero_exit_is_never_success(returncode, body, monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=returncode, stdout=body.encode()))
    with pytest.raises(runner.Stop, match="trial"):
        runner.run([], {"HOME": str(tmp_path)}, "trial", structured=True)
