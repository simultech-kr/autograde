"""Synthetic checks for the offline Next.js stage. No npm, network or developer files."""
from base64 import b64encode
from hashlib import sha256, sha512
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import bicycle_web_runtime as stage
finally:
    sys.path.pop(0)


def _archive(entries):
    payload = BytesIO()
    with tarfile.open(fileobj=payload, mode="w:gz") as bundle:
        for name, data in entries.items():
            item = tarfile.TarInfo(name)
            if data is None:
                item.type, item.linkname = tarfile.SYMTYPE, "/tmp"
                bundle.addfile(item)
            else:
                item.size = len(data)
                item.mode = 0o755
                bundle.addfile(item, BytesIO(data))
    raw = payload.getvalue()
    return dict(version="1.0.0", integrity="sha512-" + b64encode(sha512(raw).digest()).decode()), raw


def test_offline_package_keeps_notices_and_validates_before_writing(tmp_path):
    row, raw = _archive({"package/package.json": b'{"version":"1.0.0"}',
                         "package/dist/compiled/name/LICENSE": b"Original notice",
                         "package/dist/main.js": b"js", "package/dist/main.js.map": b"map"})
    module = tmp_path / "module"
    with pytest.raises(ValueError, match="잠금 파일"):
        stage._unpack(module, row, raw + b"bad")
    assert not module.exists()
    stage._unpack(module, row, raw)
    assert (module / "dist/compiled/name/LICENSE").read_bytes() == b"Original notice"
    assert not (module / "dist/main.js").stat().st_mode & 0o111
    assert not (module / "dist/main.js.map").exists()


@pytest.mark.parametrize("filename,data", [
    ("package/../outside", b"ignored"), ("package//outside", b"ignored"),
    ("package/lib/link", None), ("/outside", b"ignored"),
])
def test_rejects_links_and_unsafe_paths(tmp_path, filename, data):
    with pytest.raises(ValueError, match="경로"):
        stage._unpack(tmp_path / "module", *_archive({filename: data}))
    assert not (tmp_path / "outside").exists()


def _build_root(root):
    folder = root / ".next"
    folder.mkdir(parents=True)
    (folder / "BUILD_ID").write_text("abc")
    return folder


def test_matching_reference_keys_and_manifest_are_relocated(tmp_path):
    root = tmp_path.resolve() / "공백 경로/web"
    build = _build_root(root)
    for child in ("cache", "types", "diagnostics", "server"):
        (build / child).mkdir()
    (build / "trace").write_text("trace")
    (build / "server/chunk.js").write_text(str(root / "src/example.tsx"))
    (build / "required-server-files.json").write_text(json.dumps(dict(appDir=str(root)), ensure_ascii=False))
    stage._clean_output(root)
    assert sorted(p.name for p in build.iterdir()) == ["BUILD_ID", "required-server-files.json", "server"]
    assert (build / "server/chunk.js").read_text() == "/autograde/web/src/example.tsx"
    assert json.loads((build / "required-server-files.json").read_bytes()) == dict(appDir="/autograde/web")


@pytest.mark.parametrize("public", [True, False])
def test_leaked_local_build_information_fails_without_changing_public_bytes(tmp_path, public):
    folder = _build_root(tmp_path)
    part = folder / ("static" if public else "server")
    part.mkdir()
    raw = str(tmp_path) if public else "/Users/example/.config"
    (part / "main.js").write_text(raw)
    with pytest.raises(ValueError, match="경로"):
        stage._clean_output(tmp_path)
    assert (part / "main.js").read_text() == raw


@pytest.fixture
def layout(monkeypatch, tmp_path):
    monkeypatch.setattr(stage.sys, "platform", "darwin")
    monkeypatch.setattr(stage.platform, "machine", lambda: "arm64")
    tmp_path = tmp_path.resolve()
    web = tmp_path / "web"
    web.mkdir()
    css = tmp_path / "src/autograde/web_tokens.css"
    css.parent.mkdir(parents=True)
    css.write_text("tokens")
    driver = tmp_path / "driver"
    driver.mkdir()
    exe = driver / "node"
    exe.write_bytes(b"playwright")
    exe.chmod(0o700)
    (driver / "LICENSE").write_bytes(b"node notice")
    monkeypatch.setattr(stage, "DRIVER", sha256(exe.read_bytes()).hexdigest())
    monkeypatch.setattr(stage, "LICENSE", sha256(b"node notice").hexdigest())
    return web, tmp_path / "receipt", exe


@pytest.mark.parametrize("name", ["node_modules", ".next", ".env.local", "next.config.mjs", "extra-link"])
def test_refuses_existing_inputs_and_hidden_files(layout, name):
    web, dest, exe = layout
    entry = web / name
    if name == "extra-link":
        entry.symlink_to(exe)
    else:
        entry.write_bytes(b"keep")
    with pytest.raises(ValueError):
        stage.stage(web, dest, node=exe)
    assert not dest.exists()
    assert entry.read_bytes() == (b"playwright" if entry.is_symlink() else b"keep")


def test_driver_mode_does_not_duplicate_node_or_expose_local_build_settings(monkeypatch, layout):
    web, dest, exe = layout
    (web.parent / "src/autograde/instructor_seat.js").write_text("guard")
    (web.parent / "src/autograde/maintenance_notice.js").write_text("notice")
    (web / "next.config.ts").write_text("original")
    (web / "src").mkdir()
    (web / "src/view.ts").write_text("student")

    def build(work, scratch, node):
        assert node == exe and work.parent.parent == scratch
        assert (work.parent / "src/autograde/web_tokens.css").read_text() == "tokens"
        assert (work.parent / "src/autograde/instructor_seat.js").read_text() == "guard"
        assert (work.parent / "src/autograde/maintenance_notice.js").read_text() == "notice"
        assert (work / "src/view.ts").read_text() == "student"
        (work / "next.config.ts").write_text("build only")
        (work / "next.config.mjs").write_text("portable")
        (work / "node_modules").mkdir()
        _build_root(work)
        return {"next": {"version": "16.4.6"}}, {"ok": True}

    monkeypatch.setattr(stage, "_build", build)
    result = stage.stage(web, dest, node=exe)
    assert result["shared_driver"] is True and result["production_approved"] is False
    assert not (dest / "bin").exists()
    assert (web / "next.config.ts").read_text() == "original"
    assert (web / "next.config.mjs").read_text() == "portable"
    assert (web / ".next/BUILD_ID").is_file() and (web / "node_modules").is_dir()
    assert str(web.parent) not in (dest / "web-runtime.json").read_text()


@pytest.mark.parametrize("alias", [False, True])
def test_maintenance_asset_cannot_be_missing_or_linked(layout, alias):
    web, dest, exe = layout
    client = web / 'src/components/MaintenanceNotice.tsx'
    client.parent.mkdir(parents=True)
    client.write_text('notice')
    if alias:
        (web.parent / 'src/autograde/maintenance_notice.js').symlink_to(exe)
    with pytest.raises(ValueError, match='점검 안내'):
        stage.stage(web, dest, node=exe)
    assert not dest.exists()


@pytest.mark.parametrize("alias", [False, True])
def test_faculty_session_source_is_required_by_the_current_hook(layout, alias):
    web, dest, exe = layout
    client = web / 'src/app/useFacultySession.ts'
    client.parent.mkdir(parents=True)
    client.write_text("guard")
    if alias:
        (web.parent / 'src/autograde/instructor_seat.js').symlink_to(exe)
    with pytest.raises(ValueError, match='교수자 세션'):
        stage.stage(web, dest, node=exe)
    assert not dest.exists()


def test_standalone_node_is_an_executable_copy_with_the_license(monkeypatch, layout):
    web, dest, exe = layout
    (exe.parent / "bin").mkdir()
    exe.rename(exe.parent / "bin/node")
    monkeypatch.setattr(stage, "NODE", stage.DRIVER)
    monkeypatch.setattr(stage, "NODE_HOME", exe.parent)
    dest.mkdir()
    node, _, _ = stage._node(dest, None)
    assert node == dest / "bin/node" and not node.is_symlink()
    assert node.stat().st_mode & 0o100
    assert (dest / "LICENSE").read_bytes() == b"node notice"


def test_failed_build_leaves_sources_and_target_undisturbed(monkeypatch, layout):
    web, dest, exe = layout

    def fail(work, scratch, node):
        (work / "node_modules").mkdir()
        raise ValueError("build interrupted")

    monkeypatch.setattr(stage, "_build", fail)
    with pytest.raises(ValueError, match="interrupted"):
        stage.stage(web, dest, node=exe)
    assert not dest.exists() and not list(web.iterdir())
    (exe.parent / "LICENSE").unlink()
    with pytest.raises(ValueError, match="LICENSE"):
        stage.stage(web, dest, node=exe)
    assert not dest.exists() and not list(web.iterdir())
