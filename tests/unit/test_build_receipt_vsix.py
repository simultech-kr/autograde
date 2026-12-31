"""Use temporary projects and synthetic VSIX files only. Never invoke the editor, npm or Node."""
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest

from scripts.ide import build_receipt_vsix as build


def _write(path, data=b"example"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _package(stage, target):
    members = {
        "[Content_Types].xml": b"<Types/>",
        "extension.vsixmanifest": (b'<PackageManifest><Metadata><Identity Publisher="autograde" '
                                   b'Id="autograde-vscode" Version="0.5.43"/></Metadata></PackageManifest>'),
    }
    for relative in ("package.json", "CHANGELOG.md", "README.md", "DEVELOPMENT.md", "out/extension.js",
                     "media/icon", "resources/offline", "node_modules/dep/package.json"):
        name = relative.lower() if relative in ("CHANGELOG.md", "README.md") else relative
        members["extension/" + name] = (stage / relative).read_bytes()
    with ZipFile(target, "x") as archive:
        for name, data in members.items():
            archive.writestr(ZipInfo(name), data)


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "repo"
    monkeypatch.setattr(build, "ROOT", root)
    source = root / "extensions/vscode"
    trial = root / "build/ide-trials/check"
    media = root.parent / "output"
    media.mkdir()
    _write(media / "existing/record", b"unrelated")
    _write(root / build.lab_node62.NODE)
    _write((root / build.lab_node62.NODE).with_name("npm"))
    for name in (*build.preview.CONTROL, *build.preview.DOCS, "media/icon", "resources/offline",
                 "node_modules/dep/package.json", "src/extension.ts", "src/test/receipt.test.ts", ".env", "out/old.js"):
        _write(source / name)
    _write(source / "package.json", b'{"version":"0.5.42","private":true}')
    _write(source / "package-lock.json", b'{"version":"0.5.42","packages":{"":{"version":"0.5.42"},'
                                         b'"node_modules/dep":{"version":"0.5.42"}}}')
    _write(source / "CHANGELOG.md", "# 변경 기록\n\n## 0.5.42\n".encode())
    for pin, names in (("PROGRESS_CONTROL", build.preview.CONTROL), ("PROGRESS_DOCS", build.preview.DOCS),
                       ("ASSETS_PIN", ("resources", "media")), ("DEPS_PIN", ("node_modules",)), ("SOURCE", ("src",))):
        monkeypatch.setattr(build if pin == "SOURCE" else build.preview, pin,
                            build.preview._digest(build.preview._index(source, names)))
    state = {"issue": None, "calls": []}

    def invoke(stage, env, label, *args):
        state["calls"].append(label)
        assert env["SOURCE_DATE_EPOCH"] == "946684800" and env["TZ"] == "UTC"
        assert env["npm_config_offline"] == "true" and "TOKEN" not in env
        assert all(Path(env[key]).is_relative_to(stage.parent) for key in ("HOME", "TMPDIR", "npm_config_cache"))
        if label == "node":
            return b"darwin-arm64 v26.13.0"
        if label == "test":
            assert args == ("npm", "test") and stage != source
            assert not (stage / ".env").exists() and not (stage / "out").exists()
            assert json.loads((stage / "package.json").read_bytes()) == {"version": "0.5.43", "private": True}
            lock = json.loads((stage / "package-lock.json").read_bytes())
            assert lock["version"] == lock["packages"][""]["version"] == "0.5.43"
            assert lock["packages"]["node_modules/dep"]["version"] == "0.5.42"
            notes = (stage / "CHANGELOG.md").read_text()
            assert notes.index("0.5.43") < notes.index("0.5.42") and "같은 창" in notes
            for name in ("extension.js", "test/receipt.test.js"):
                _write(stage / "out" / name)
                _write(stage / "out" / (name + ".map"))
            count = 934 if state["issue"] == "incomplete" else 935
            return (f"# tests {count}\n# pass {count}\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
                    "# duration_ms 12.3\n").encode()
        assert label == "package" and args[:3] == ("npm", "run", "package:vsix")
        path = Path(args[-1])
        assert path == stage.parent / build.NAME
        _package(stage, path)
        if state["issue"] == "recompiled":
            _write(stage / "out/extension.js", b"different")
        if state["issue"] == "stage":
            _write(stage / "package.json", b"changed")
        if state["issue"] == "drift":
            _write(source / "src/extension.ts", b"new revision")
        if state["issue"] != "vsix":
            monkeypatch.setattr(build, "VSIX_PIN", sha256(path.read_bytes()).hexdigest())

    monkeypatch.setenv("TOKEN", "unrelated")
    monkeypatch.setattr(build.preview, "_invoke", invoke)
    for probe in ("idle", "wait_idle"):
        monkeypatch.setattr(build.stable_run.verified_builds, probe, lambda _: None)
    yield source, trial, media, state
    assert (media / "existing/record").read_bytes() == b"unrelated"
    assert json.loads((source / "package.json").read_bytes())["version"] == "0.5.42"
    assert "0.5.43" not in (source / "CHANGELOG.md").read_text()
    assert (source / "out/old.js").read_bytes() == b"example"


def test_identical_rebuild_checks_existing_copy_without_replacing_it(project):
    _, trial, media, state = project
    result = build.run(trial, media)
    assert result["tests"] == 935 and result["scratch_removed"] and result["passed"]
    assert not any(result[key] for key in ("signed", "published", "production_approved"))
    assert state["calls"] == ["node", "test", "package"]
    assert not list(trial.glob("work-*"))
    path = media / result["retained"]
    stamp = path.stat()
    assert sha256(path.read_bytes()).hexdigest() == result["vsix_sha256"]
    assert (path.parent / "SHA256SUMS").read_text().splitlines() == [
        sha256(build.README).hexdigest() + "  README.txt", result["vsix_sha256"] + "  " + build.NAME]
    assert build.run(trial.with_name("repeat"), media) == result
    assert path.stat().st_ino == stamp.st_ino and path.stat().st_mtime_ns == stamp.st_mtime_ns


@pytest.mark.parametrize("issue", ["inputs", "incomplete", "stage", "recompiled", "drift", "vsix"])
def test_failed_rebuild_keeps_only_diagnostics(project, issue):
    source, trial, media, state = project
    state["issue"] = issue
    if issue == "inputs":
        _write(source / "src/unreviewed.ts")
    with pytest.raises(ValueError):
        build.run(trial, media)
    if issue == "inputs":
        assert state["calls"] == ["node"]
    assert [p.name.startswith("work-") for p in trial.iterdir()] == [True]
    assert not (media / build.FOLDER).exists()


@pytest.mark.parametrize("collision", ["extra", "altered", "link"])
def test_incompatible_or_linked_destination_is_never_repaired(project, collision):
    _, trial, media, _ = project
    folder = media / build.FOLDER
    if collision == "link":
        folder.symlink_to(media / "existing")
    else:
        build.run(trial, media)
        _write(folder / ("extra" if collision == "extra" else build.NAME), b"keep")
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    with pytest.raises(ValueError):
        build.run(trial.with_name("retry"), media)
    assert before == {p.name: p.read_bytes() for p in folder.iterdir()}


def test_rejects_trial_or_media_in_source(project):
    source, trial, media, state = project
    for attempt, output in ((source / "trial", media), (trial, source)):
        with pytest.raises(ValueError):
            build.run(attempt, output)
    assert not state["calls"]
