"""Offline synthetic checks. No Docker, service, npm, or browser launches here."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("POSIX disposable classrooms only", allow_module_level=True)


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated"))
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    import check_first_release
    from scripts.maintenance import verified_builds
    monkeypatch.setattr(verified_builds, "idle", lambda root: None)
    return check_first_release


def zipped(entries):
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        for name, raw in entries.items():
            z.writestr(name, raw)
    return buf.getvalue()


def kit(folder, tool, *, edition="standard", fault=None):
    folder.mkdir()
    code = {"autograde/__init__.py": b"server", "autograde/resource.css": b"style", "autograde/p/__init__.py": b""}
    wheel = dict(code)
    if fault == "missing":
        wheel.pop("autograde/resource.css")
    if fault == "extra":
        wheel["autograde/extra.py"] = b"extra"
    if fault == "changed":
        wheel["autograde/__init__.py"] = b"SERVER"
    blob = zipped(wheel)
    release = dict(source_commit="a" * 40, modified=fault == "dirty", production_approved=False, trial=True,
                   google_client_available=(edition == "google") ^ (fault == "edition"),
                   wheel_sha256="0" * 64 if fault == "wheel-pin" else sha256(blob).hexdigest())
    files = {"START-HERE.md": b"hello", "RELEASE.json": json.dumps(release).encode(),
             "source/release/server.whl": blob, "source/operator-note.txt": b"do not extract"}
    files.update({"source/src/" + name: value for name, value in code.items()})
    for name in (*tool.CONFIG, tool.LAB, "scripts/deploy/deploy.py", "scripts/deploy/deployment_config.py",
                 "web/package.json", "web/package-lock.json", "web/src/main.ts"):
        files["source/" + name] = b"fixture"
    files["SHA256SUMS"] = "".join(
        f"{sha256(value).hexdigest()}  {name}\n" for name, value in sorted(files.items())).encode()
    if fault == "tamper":
        files["source/web/src/main.ts"] = b"tamper"
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            member = tarfile.TarInfo("Autograde-Institution-Python/" + name)
            member.size = len(data)
            tar.addfile(member, BytesIO(data))
    archive = folder / f"Autograde-Portal-{edition}.zip"
    archive.write_bytes(zipped({"__main__.py": b"raise Exception()", edition + ".tar.gz": buf.getvalue()}))
    return archive, sha256(archive.read_bytes()).hexdigest()


@pytest.mark.parametrize("fault", ["pin", "link", "dirty", "edition", "missing", "extra", "changed", "wheel-pin", "tamper"])
def test_untrusted_sources_never_reach_staging(tmp_path, tool, monkeypatch, fault):
    root = tmp_path.resolve()
    archive, pin = kit(root / "media", tool, fault=fault)
    if fault == "pin":
        pin = "0" * 64
    if fault == "link":
        alias = root / archive.name
        alias.symlink_to(archive)
        archive = alias
    monkeypatch.setattr(tool, "_run", lambda *a: pytest.fail("unexpected command"))
    with pytest.raises((OSError, ValueError)):
        tool.run(archive, pin, root / "proof")
    assert not (root / "proof").exists()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_closed_staging_and_minimal_evidence(tmp_path, tool, monkeypatch, edition):
    root = tmp_path.resolve()
    archive, pin = kit(root / "media", tool, edition=edition)
    monkeypatch.setenv("AUTOGRADE_SECRET", "private")
    monkeypatch.setenv("PYTHONPATH", "development")
    commands = []

    def simulate(step, argv, cwd, env):
        commands.append(step)
        assert "AUTOGRADE_SECRET" not in env and "PYTHONPATH" not in env
        if step == "npm ci":
            assert "--offline" in argv
        elif step == "Next.js build":
            (cwd / ".next").mkdir()
            (cwd / ".next/BUILD_ID").write_text("built")
        else:
            assert "--start-flow" in argv and argv[1] == "-IB"
            assert (cwd / "src/autograde/__init__.py").read_bytes() == b"server"
            assert not (cwd / "operator-note.txt").exists()
            assert all((cwd / k).read_bytes() == (tool.ROOT / k).read_bytes() for k in tool.HARNESS)
            shots = cwd / "screens"
            shots.mkdir()
            (shots / "private.png").write_bytes(b"private")
            for name in tool.IMAGES:
                (shots / name).write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x00IEND\xaeB\x60\x82")

    monkeypatch.setattr(tool, "_run", simulate)
    out = root / "proof"
    result = tool.run(archive, pin, out)
    assert commands == ["npm ci", "Next.js build", "classroom"]
    assert result["edition"] == edition and result["passed"] and result["scratch_removed"]
    assert len(result["checks"]) == 7 and result["checks"][3].startswith("membership changed")
    assert not result["production_approved"] and not result["google_signin"]
    assert set(p.name for p in out.iterdir()) == {*tool.IMAGES, "summary.json", "verified.json"}
    assert "private" not in (out / "summary.json").read_text()
    with pytest.raises(ValueError):
        tool.run(archive, pin, out)


def test_failed_rehearsal_has_no_pass_receipt(tmp_path, tool, monkeypatch):
    root = tmp_path.resolve()
    archive, pin = kit(root / "media", tool)
    out = root / "proof"

    def fail(*args):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(tool, "_run", fail)
    with pytest.raises(RuntimeError, match="simulated"):
        tool.run(archive, pin, out)
    assert not (out / "summary.json").exists()
    assert len(list(out.glob("work-*"))) == 1


@pytest.mark.parametrize("relative", ["../leak", "/private", "web/../../outside", "web//src", "web\\src"])
def test_no_unsafe_paths(tmp_path, tool, relative):
    with pytest.raises(ValueError):
        tool._stage(tmp_path, {relative: b"data"})


def test_missing_success_signal_rejects_zero_exit_and_never_prints_child_output(tmp_path, tool, capsys):
    with pytest.raises(ValueError, match="confirmed steps"):
        tool._run("classroom", [sys.executable, "-ISB", "-c", "print('secret')"], tmp_path, {})
    captured = capsys.readouterr()
    assert "secret" not in captured.out + captured.err
