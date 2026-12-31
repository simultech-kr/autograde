"""On-site diagnostics. All synthetic roots and archives stay inside pytest's temporary directory."""
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import signal
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The two supported installation targets use POSIX", allow_module_level=True)

from scripts import build_portal_health as app, check_gradebook_site as reader
from scripts.portal_health import cli


@pytest.fixture
def sample(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "수업 설치본"
    root.mkdir(mode=0o700)
    (root / "run").mkdir()
    (root / "source").mkdir()
    profile = json.loads((app.ROOT / "config/deployment/institution-macos.example.json").read_bytes())
    profile.update(install_dir=str(root), http_server="uvicorn-asgi", instructor_assignment_languages="python",
                   runner_image="registry.example.edu/lab/grader@sha256:" + "a" * 64,
                   web_url="https://portal.invalid", api_url="https://api.invalid")
    (root / "deployment.json").write_text(json.dumps(profile))
    (root / "installation.json").write_bytes(b"{}")
    (root / reader.MANIFEST).write_bytes(b"{}")
    site = SimpleNamespace(MANIFESTS=dict(standard=reader._digest({})), RELEASE=app.current.VERSION,
                           _object=reader._object, MANIFEST=reader.MANIFEST, _digest=reader._digest,
                           _metadata=reader._metadata, _read=reader._read, KNOWN_ERRORS=reader.KNOWN_ERRORS,
                           _inspect=lambda path, edition: "verified")
    monkeypatch.setattr(cli, "inspect_portal", lambda *a, **kw: pytest.fail("unexpected network check"))
    return root, site


@pytest.mark.parametrize("case", ["relative", "symlink", "perms", "unknown", "upgrade", "link", "metadata",
                                  "ambiguous", "unverified", "address", "duplicate"])
def test_invalid_installations_never_start_requests(sample, case):
    root, site = sample
    expected = "installation"
    if case == "relative":
        root = Path("example")
    elif case == "symlink":
        dest = root.parent / "alias"
        dest.symlink_to(root)
        root = dest
    elif case == "perms":
        root.chmod(0o750)
    elif case == "unknown":
        (root / reader.MANIFEST).write_bytes(b'{"unknown":1}')
        expected = "unsupported"
    elif case == "upgrade":
        (root / "run/upgrade.json").touch()
    elif case == "link":
        (root / reader.MANIFEST).unlink()
        (root / reader.MANIFEST).symlink_to(root / "installation.json")
    elif case == "metadata":
        (root.parent / "extra").hardlink_to(root / "installation.json")
    elif case == "ambiguous":
        site.MANIFESTS["google"] = site.MANIFESTS["standard"]
        expected = "unsupported"
    elif case == "unverified":
        site._inspect = lambda *_: "state"
    elif case == "address":
        config = root / "deployment.json"
        config.write_text(config.read_text().replace("https://portal.invalid", "http://portal.invalid"))
        expected = "address"
    elif case == "duplicate":
        (root / reader.MANIFEST).write_bytes(b'{"x":1,"x":1}')
    result = cli.check(root, [site])
    assert result["code"] == expected
    assert not result["ok"] and result["rounds"] == {} and result["release"] is None
    assert str(root) not in json.dumps(result, ensure_ascii=False)


@pytest.mark.parametrize("change", ["none", "state", "root", "profile", "upgrade", "postcheck"])
def test_recheck_and_local_files(sample, change, monkeypatch):
    root, site = sample
    asset = root / "source/web/.next/static/chunks/app.js"
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b"content")

    def visit(local, remote, *, installed_digest):
        assert local == "http://127.0.0.1:18082" and remote == "https://portal.invalid"
        assert installed_digest(cli.STATIC + "chunks/app.js") == sha256(b"content").hexdigest()
        assert installed_digest(cli.STATIC + "chunks/missing.js") is None
        with pytest.raises(ValueError):
            installed_digest(cli.STATIC + "../app.js")
        if change == "state":
            (root / "installation.json").write_bytes(b'{"changed":true}')
        elif change == "root":
            root.rename(root.parent / "old")
            root.mkdir()
        elif change == "profile":
            (root / "deployment.json").unlink()
        elif change == "upgrade":
            (root / "run/upgrade.json").touch()
        elif change == "postcheck":
            site._inspect = lambda *_: "modified"
        return dict(code="ok", rounds={"before": {"health": "ok"}})

    monkeypatch.setattr(cli, "inspect_portal", visit)
    result = cli.check(root, [site])
    assert result["code"] == ("ok" if change == "none" else "changed")
    assert result["ok"] == bool(result["rounds"]) == (change == "none")
    assert not result["production_approved"]


def test_deadline_restores_handler(sample, monkeypatch):
    root, site = sample
    old = signal.getsignal(signal.SIGALRM)
    monkeypatch.setattr(cli, "check", cli._expire)
    assert cli.timed_check(root, [site])["code"] == "timeout"
    assert old == signal.getsignal(signal.SIGALRM)


@pytest.mark.parametrize("args", [[], ["--root", "/folder"], ["--root", "/folder", "--json"],
                                 ["--root", "x", "--root", "y"], ["--json", "--json"], ["--url", "hidden"]])
def test_prompt_and_arguments(args, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["tool", *args])
    monkeypatch.setattr(cli, "sys", SimpleNamespace(version_info=(3, 12),
                        stdin=StringIO("/folder\n"), stderr=sys.stderr,
                        flags=SimpleNamespace(isolated=True, no_site=True, dont_write_bytecode=True)))
    monkeypatch.setattr(cli, "os", SimpleNamespace(getuid=lambda: 123, geteuid=lambda: 123))

    def check(path, _):
        assert path == Path("/folder")
        return cli._report("installation")

    monkeypatch.setattr(cli, "timed_check", check)
    if args.count("--root") > 1 or args.count("--json") > 1 or "--url" in args:
        with pytest.raises(SystemExit) as caught:
            cli.main([])
        assert caught.value.code == 2
        assert "hidden" not in capsys.readouterr().err
    else:
        assert cli.main([]) == 1
        out, err = capsys.readouterr()
        assert ("전체 경로" in err) == (not args)
        if "--json" in args:
            assert json.loads(out)["code"] == "installation"
        else:
            assert cli.ACTIONS["installation"] in out


def test_reproducible_offline_package(tmp_path):
    folder = tmp_path.resolve() / app.FOLDER
    first = app.build(folder)
    assert first == app.build(folder, check=True)
    with pytest.raises(ValueError):
        app.build(folder)
    output = folder.with_suffix(".zip")
    with ZipFile(output) as kit:
        assert sorted(kit.namelist()) == sorted(f"{app.FOLDER}/{name}" for name in first["entries"])
        for name, pin in first["entries"].items():
            assert sha256(kit.read(f"{app.FOLDER}/{name}")).hexdigest() == pin
    with ZipFile(BytesIO((folder / app.COMMAND).read_bytes())) as appzip:
        assert sha256(appzip.read("current_site.py")).hexdigest() == app.current.PIN
        assert sha256(appzip.read("previous_site.py")).hexdigest() == app.previous.PIN
    output.unlink()
    assert first == app.build(folder)
    assert not list(folder.parent.glob(".portal-health-*"))


@pytest.mark.parametrize("case", ["zip", "extra", "link", "bytes", "missing", "wrong_name"])
def test_never_publish_over_partial_or_changed_files(tmp_path, case):
    folder = tmp_path.resolve() / app.FOLDER
    app.build(folder)
    output = folder.with_suffix(".zip")
    if case == "zip":
        output.write_bytes(b"unrelated")
    else:
        output.unlink()
        page = folder / "START.html"
        if case == "extra":
            (folder / "local.txt").touch()
        elif case == "link":
            target = page.rename(folder.parent / "outside")
            page.symlink_to(target)
        elif case == "bytes":
            page.write_bytes(b"local")
        elif case == "missing":
            page.unlink()
        else:
            folder = folder.rename(folder.parent / "unknown")
    for check in (True, False):
        with pytest.raises((ValueError, OSError)):
            app.build(folder, check=check)
    assert not list(folder.parent.glob(".portal-health-*"))
    if case == "zip":
        assert output.read_bytes() == b"unrelated"
    else:
        assert not output.exists()
