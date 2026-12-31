"""Exercise the candidate builder with tiny synthetic inputs and an in-process fake toolchain."""
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest

from scripts.ide import build_vscode_candidate as build


def _write(path, data=b"example"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _package(stage, target, issue):
    entries = {
        "[Content_Types].xml": b"<Types/>",
        "extension.vsixmanifest": (b'<PackageManifest><Metadata><Identity Publisher="autograde" '
                                   b'Id="autograde-vscode" Version="0.5.44"/></Metadata></PackageManifest>'),
    }
    for relative in ("package.json", "README.md", "CHANGELOG.md", "DEVELOPMENT.md", "out/extension.js",
                     "media/icon", "resources/offline", "node_modules/dep/package.json"):
        name = relative.lower() if relative in ("README.md", "CHANGELOG.md") else relative
        entries["extension/" + name] = (stage / relative).read_bytes()
    if issue == "notes":
        entries["extension/changelog.md"] = b"unrelated"
    if issue == "extra":
        entries["extension/.env"] = b"unrelated"
    if issue == "binary":
        entries["extension/out/extension.js"] = b"untested"
    with ZipFile(target, "x") as archive:
        for name, data in entries.items():
            archive.writestr(ZipInfo(name), data)


@pytest.fixture
def project(tmp_path):
    base = tmp_path.resolve()
    source, media, node = base / "project", base / "media", base / "bin/node"
    _write(node)
    _write(node.with_name("npm"))
    _write(media / "Autograde-VSCode-0.5.43-79e51591/readme", b"preserved")
    for name in (*build.preview.CONTROL, *build.preview.DOCS, "media/icon", "resources/offline",
                 "node_modules/dep/package.json", "src/extension.ts", "src/test/receipt.test.ts", "out/old.js", ".env"):
        _write(source / name)
    _write(source / "package.json", b'{"version":"0.5.42","private":true}')
    _write(source / "package-lock.json", b'{"version":"0.5.42","packages":{"":{"version":"0.5.42"},'
                                         b'"node_modules/dep":{"version":"0.5.42"}}}')
    _write(source / "CHANGELOG.md", "# 변경 기록\n\n## 0.5.42\n".encode())
    _write(source / "README.md", b"# Autograde\n\noriginal guide\n")
    pins = {paths: build.preview._digest(build.preview._index(source, paths)) for paths in build._pins("0" * 64)}
    calls = []

    def simulate(name, issue=None):
        work = base / name
        work.mkdir()

        def invoke(stage, env, label, *args):
            calls.append(label)
            assert stage.parent == work and stage != source
            assert env["SOURCE_DATE_EPOCH"] == "946684800" and env["TZ"] == "UTC"
            assert env["npm_config_offline"] == "true"
            assert all(Path(env[k]).is_relative_to(work) for k in ("HOME", "TMPDIR", "npm_config_cache"))
            if label == "node":
                return b"darwin-arm64 v26.13.0"
            if label == "test":
                assert args == ("npm", "test") and not (stage / ".env").exists() and not (stage / "out").exists()
                assert json.loads((stage / "package.json").read_bytes()) == {"version": "0.5.44", "private": True}
                lock = json.loads((stage / "package-lock.json").read_bytes())
                assert lock["version"] == lock["packages"][""]["version"] == "0.5.44"
                assert lock["packages"]["node_modules/dep"]["version"] == "0.5.42"
                notes = (stage / "CHANGELOG.md").read_text()
                assert notes.index("0.5.44") < notes.index("0.5.43") < notes.index("0.5.42")
                guide = (stage / "README.md").read_text()
                assert "기존 접수 확인" in guide and "교수자" in guide and "서버" in guide and "original guide" in guide
                for file in ("extension.js", "test/receipt.test.js"):
                    _write(stage / "out" / file)
                    _write(stage / "out" / (file + ".map"))
                count = build.MIN_TESTS - (issue == "incomplete")
                return (f"ℹ tests {count}\nℹ pass {count}\nℹ fail 0\nℹ cancelled 0\nℹ skipped 0\nℹ todo 0\n"
                        "ℹ duration_ms 1.2\n").encode()
            assert label == "package" and args[:3] == ("npm", "run", "package:vsix")
            assert Path(args[-1]) == work / build.NAME
            _package(stage, Path(args[-1]), issue)
            if issue == "recompiled":
                _write(stage / "out/extension.js", b"different")
            if issue == "stage":
                _write(stage / "package.json", b"changed")
            if issue == "drift":
                _write(source / "src/extension.ts", b"new revision")

        return build._build(source, work, node, pins, invoke)

    yield source, media, pins, calls, simulate
    assert (media / "Autograde-VSCode-0.5.43-79e51591/readme").read_bytes() == b"preserved"
    assert json.loads((source / "package.json").read_bytes())["version"] == "0.5.42"
    assert (source / "README.md").read_bytes() == b"# Autograde\n\noriginal guide\n"
    assert "0.5.44" not in (source / "CHANGELOG.md").read_text()
    assert (source / "out/old.js").read_bytes() == b"example"


def test_first_build_and_pinned_rebuild_verify_existing_output_in_place(project):
    _, media, pins, calls, simulate = project
    raw, facts = simulate("first")
    digest = sha256(raw).hexdigest()
    assert facts["vsix_sha256"] == digest and facts["typescript_sha256"] == pins[("src",)]
    assert facts["tests"] == build.MIN_TESTS and facts["test_modules"] == 1
    path = build._store(media, raw, None)
    assert path == media / f"Autograde-VSCode-0.5.44-{digest[:8]}" / "autograde-vscode-0.5.44-local-preview.vsix"
    assert (path.parent / "SHA256SUMS").read_text().splitlines() == [
        sha256(build.README).hexdigest() + "  README.txt", digest + "  " + build.NAME]
    before = {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in path.parent.iterdir()}
    rebuilt, second = simulate("second")
    assert second == facts and build._store(media, rebuilt, digest) == path
    assert before == {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in path.parent.iterdir()}
    assert calls == ["node", "test", "package"] * 2


@pytest.mark.parametrize("issue", ["incomplete", "recompiled", "stage", "drift", "extra", "binary", "notes"])
def test_incomplete_or_unverified_build_cannot_produce_media(project, issue):
    source, media, _, _, simulate = project
    with pytest.raises(ValueError):
        simulate("trial", issue)
    assert (source.parent / "trial/extension.noindex").is_dir()
    assert not list(media.glob("Autograde-VSCode-0.5.44-*"))


@pytest.mark.parametrize("name", ["src/extension.ts", "src/test/added.test.ts", "package.json", "resources/offline",
                                  "node_modules/dep/package.json"])
def test_source_changes_rejected_before_running_any_commands(project, name):
    source, _, _, calls, simulate = project
    path = source / name
    original = path.read_bytes() if path.exists() else None
    _write(path, b"unreviewed")
    with pytest.raises(ValueError):
        simulate("trial")
    assert calls == [] and path.read_bytes() == b"unreviewed"
    if original:
        _write(path, original)


@pytest.mark.parametrize("collision", ["extra", "changed", "symlink", "incomplete", "linked-file"])
def test_destination_collisions_are_read_only(project, collision):
    _, media, _, _, simulate = project
    raw, facts = simulate("first")
    path = build._store(media, raw, None)
    if collision == "symlink":
        other = media / "other"
        path.parent.rename(other)
        path.parent.symlink_to(other)
    elif collision == "linked-file":
        path.rename(media / "other")
        path.symlink_to(media / "other")
    elif collision == "incomplete":
        (path.parent / "README.txt").unlink()
    else:
        _write(path if collision == "changed" else path.parent / "extra", b"keep")
    before = {p: p.read_bytes() for p in path.parent.iterdir()}
    with pytest.raises(ValueError):
        build._store(media, raw, facts["vsix_sha256"])
    assert before == {p: p.read_bytes() for p in path.parent.iterdir()}


def test_second_build_rejects_wrong_pin_before_creating_a_folder(project):
    _, media, _, _, simulate = project
    raw, _ = simulate("first")
    with pytest.raises(ValueError):
        build._store(media, raw, "a" * 64)
    assert not list(media.glob("Autograde-VSCode-0.5.44-*"))


@pytest.mark.parametrize("pin", ["", "0" * 63, "F" * 64, "1" * 64 + "\n", "x" * 64])
def test_invalid_pins_fail_before_creating_trials(tmp_path, pin):
    trial = tmp_path / "trial"
    approved = next(k for k, release in build.RELEASES.items() if release is build.GUARDED)
    for source_pin, vsix_pin in ((pin, None), (approved, pin)):
        with pytest.raises(ValueError, match="SHA-256"):
            build.run(trial, tmp_path, source_pin, vsix_pin)
    assert not trial.exists()


def test_trial_must_be_in_dedicated_directory_and_outside_source(tmp_path):
    media = tmp_path.resolve()
    trial = media / "wrong"
    with pytest.raises(ValueError):
        build.run(trial, media, next(iter(build.RELEASES)))
    assert not trial.exists()


def test_unknown_source_never_borrows_an_existing_version(tmp_path):
    trial = tmp_path / "not-registered"
    with pytest.raises(ValueError, match="확장 버전"):
        build.run(trial, tmp_path, "f" * 64)
    assert not trial.exists()


def test_guarded_release_keeps_previous_readme_and_filename_in_place(project):
    _, media, _, _, simulate = project
    raw, _ = simulate("previous")
    previous = build._store(media, raw, None)
    current = build._store(media, b"guarded", None, release=build.GUARDED)
    assert previous.name == build.NAME and previous.read_bytes() == raw
    assert (previous.parent / "README.txt").read_bytes() == build.README
    assert current.name == "autograde-vscode-0.5.45-local-preview.vsix"
    guide = (current.parent / "README.txt").read_text()
    assert "0.5.45" in guide and "재제출" in guide and "이전 서버에서는" not in guide


def test_recovery_release_keeps_file_ambiguity_and_previous_notes(project, tmp_path):
    source, media, pins, _, _ = project
    stage = tmp_path / "recovery"
    stage.mkdir()
    original = build._inputs(source, pins, stage)
    staged = build._stage(stage, original, build.RECOVERY)
    build.previous._check_stage(stage, staged)
    assert json.loads((stage / "package.json").read_text())["version"] == "0.5.46"
    assert build.RECOVERY.notes.endswith(build.GUARDED.notes)
    for token in ("기존 접수 확인", "현재 답안 새로 제출", "같은 답안 새로 제출", "채점 중단", "같은 코드인지"):
        assert token in (stage / "README.md").read_text() and token in build.RECOVERY.readme.decode()
    assert build.GUARDED.version == "0.5.45"
    assert list(build.RELEASES.values()).count(build.RECOVERY) == 1
    raw = b"recovery"
    vsix = build._store(media, raw, None, release=build.RECOVERY)
    assert vsix.name == "autograde-vscode-0.5.46-local-preview.vsix"
    assert vsix.read_bytes() == raw


def test_retire_failed_copy_only_on_matching_success(project, monkeypatch, tmp_path):
    root = tmp_path.resolve()
    _, media, _, _, _ = project
    monkeypatch.setattr(build, "ROOT", root)
    for name in ("wait_idle", "idle"):
        monkeypatch.setattr(build.stable_run.verified_builds, name, lambda _: None)
    trial = root / "build/ide-trials/retry"
    pin = next(k for k, release in build.RELEASES.items() if release is build.RECOVERY)
    raw = b"new"
    digest = sha256(raw).hexdigest()
    attempts = []

    def compile_trial(source, work, node, pins, *, release):
        assert release is build.RECOVERY
        attempts.append(work)
        _write(work / "compiler-cache")
        if len(attempts) == 1:
            raise ValueError("offline failure")
        return raw, dict(typescript_sha256=pin, vsix_sha256=digest, version=release.version)

    monkeypatch.setattr(build, "_build", compile_trial)
    with pytest.raises(ValueError, match="offline failure"):
        build.run(trial, media, pin)
    assert (attempts[0] / "compiler-cache").exists()
    with pytest.raises(ValueError):
        build.run(trial, media, pin, digest)
    assert len(attempts) == 1 and attempts[0].is_dir()
    assert build.run(trial, media, pin)["scratch_removed"]
    assert len(attempts) == 2 and not any(p.exists() for p in attempts)
    assert {file.name for file in trial.iterdir()} == {"verified.json", "summary.json"}
