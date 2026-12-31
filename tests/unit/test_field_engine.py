"""Offline checks of the new engine companion. No live Docker, mount or deployment."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu package checks require POSIX", allow_module_level=True)

from scripts import build_field_engine as build
from scripts.portal_installer import field_engine as app

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/testing/assets/seat116/arm64"
PIN = "a" * 64
engine = app.engine


def fixture(edition="standard"):
    data = json.loads((ASSETS / edition / "summary.json").read_bytes())
    return dict(data, engine_sha256=PIN)


@pytest.mark.parametrize("command", [
    ["run"], ["run", "--"], ["run", "status"], ["run", "--", ""], ["status", "--install-grader"],
    ["prepare"], ["prepare", "--checker", "a", "--checker", "b"], ["prepare", "--server", "old.zip"],
    ["trial", "--archive", "a", "--checker", "c"], ["verify", "--output", "d", "--checker", "c"],
    ["trial", "--checker", "a", "--archive", "b", "--output", "c", "--output", "d"],
])
def test_no_implicit_or_ambiguous_run(command):
    with pytest.raises(SystemExit) as err:
        app.parse(command)
    assert err.value.code == 2


@pytest.mark.parametrize("name", ["/run/docker.pid", "/run/docker.sock"])
@pytest.mark.parametrize("action", ["status", "prepare", "probe", "trial", "run"])
def test_default_service_refused_before_contact(monkeypatch, name, action):
    monkeypatch.setattr(app, "os", SimpleNamespace(environ={}, umask=lambda mask: None,
                                                   path=SimpleNamespace(lexists=lambda p: p == name)))
    monkeypatch.setattr(engine, "local", lambda cpu: None)
    monkeypatch.setattr(engine, "act", lambda *a: pytest.fail("contacted Docker"))
    with pytest.raises(engine.Failure, match="default_engine"):
        app.act(SimpleNamespace(action=action), "arm64", None)


@pytest.mark.parametrize("cpu", ["arm64", "amd64", None])
def test_unknown_bytes_are_not_opened_as_checker(monkeypatch, tmp_path, cpu):
    file = tmp_path.resolve() / "copy.pyz"
    file.write_bytes(b"tampered")
    monkeypatch.setattr(app.check, "payload", lambda *a: pytest.fail("opened mismatched checker"))
    with pytest.raises(engine.Failure, match="media"):
        app.checker(file, cpu)


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_wrong_architecture_never_parsed(monkeypatch, tmp_path, arch):
    body = b"fixture"
    path = tmp_path.resolve() / "fixture"
    path.write_bytes(body)
    monkeypatch.setitem(app.CHECKERS, arch, sha256(body).hexdigest())
    monkeypatch.setattr(app.check, "payload", lambda *a: pytest.fail("opened wrong CPU"))
    with pytest.raises(engine.Failure):
        app.checker(path, next(k for k in app.CHECKERS if k != arch))


@pytest.mark.parametrize("mode,code", [
    ("empty", "installed"), ("present", "present"), ("busy", "occupied"), ("switched", "changed"),
    ("vanished", "changed"), ("not-missing", "changed"), ("failed", "load"), ("invalid", "identity"),
])
def test_registration_only_on_initial_absence(monkeypatch, mode, code):
    env, states, invoked, paths = engine.environment({}), [], [], []
    loaded = mode in ("present", "vanished")
    def info(cpu, child):
        assert cpu == "arm64" and child == env
        states.append(mode)
        return 5 if mode == "switched" and len(states) > 2 else 4
    def invoke(tool, stamp, cpu, child, arg):
        nonlocal loaded
        assert child["DOCKER_HOST"] == engine.HOST and child["DOCKER_CONFIG"] == str(engine.CLIENT)
        assert "DOCKER_CONTEXT" not in child and tool.read_bytes() == b"only the grader"
        assert app._stamp(tool.lstat()) == stamp
        invoked.append(arg)
        paths.append(tool)
        if arg == "--verify-only":
            return "verified"
        if arg == "--check":
            if mode == "invalid":
                raise engine.Failure("identity")
            return "reused" if (loaded and mode != "vanished") or mode == "not-missing" else "missing"
        assert arg == "--install" and not loaded
        loaded = mode == "empty"
        return "installed" if loaded else "unexpected"
    monkeypatch.setattr(app, "exclusive_endpoint", lambda: None)
    monkeypatch.setattr(engine, "info", info)
    monkeypatch.setattr(engine, "image_ready", lambda *a: loaded)
    monkeypatch.setattr(engine, "docker", lambda *a: "occupied" if mode == "busy" else "")
    monkeypatch.setattr(engine.media, "_invoke", invoke)
    assets = ("arm64", {}, b"only the grader", {})
    if mode in ("empty", "present"):
        assert app.prepare(assets, env, 4) == code
        assert invoked[:2] == ["--verify-only", "--check"] and invoked[-1] == "--check"
    else:
        with pytest.raises(engine.Failure, match=code):
            app.prepare(assets, env, 4)
    assert ("--install" in invoked) == (mode in ("empty", "failed"))
    assert not any(p.parent.exists() for p in paths)


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("error", ["none", "edition", "checker", "tool", "damaged", "cleanup", "worker", "extra"])
def test_reports_bind_dedicated_tool_and_release(tmp_path, edition, error):
    out = tmp_path.resolve()
    row = fixture(edition)
    page = app.result_page(row, edition, "arm64", PIN)
    assert "전용 채점 엔진" in page.decode() and PIN[:12].encode() in page
    if error == "edition":
        edition = "standard" if edition == "google" else "google"
    if error == "checker":
        row["kit_sha256"] = app.CHECKERS["amd64"]
    if error == "tool":
        del row["engine_sha256"]
    if error == "damaged":
        page += b"changed"
    if error == "cleanup":
        row["trial"]["scratch_removed"] = False
    if error == "worker":
        row["trial"]["worker_count"] = 8
    if error == "extra":
        row["unreviewed"] = "x"
    (out / "RESULT.html").write_bytes(page)
    (out / "summary.json").write_bytes(app.trial._encode(row))
    (out / "verified.json").write_bytes(app.trial._encode({k: v for k, v in row.items() if k != "scratch_removed"}))
    if error == "none":
        assert app.verify(out, edition, "arm64", PIN) == row
    else:
        with pytest.raises(engine.Failure, match="report"):
            app.verify(out, edition, "arm64", PIN)


def test_delivery_is_standalone_reproducible_and_small(tmp_path):
    folder = tmp_path.resolve()
    result = build.publish(folder, check=False)
    assert result["bytes"] < 160 << 10 and result["production_approved"] is False
    assert result == build.publish(folder, check=True)
    with pytest.raises(FileExistsError):
        build.publish(folder, check=False)
    tool = folder / build.NAME / build.TOOL
    child = subprocess.run([sys.executable, "-ISB", tool, "--help"], cwd=folder, capture_output=True, check=True)
    assert b"trial" in child.stdout and b"verify" in child.stdout
    tool.write_bytes(b"changed")
    with pytest.raises(ValueError):
        build.publish(folder, check=True)
