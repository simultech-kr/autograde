"""Exercise the preview contract with synthetic inputs only. Never invoke Node or VSCE."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import zipfile

import pytest

from scripts.maintenance import ide_receipt_preview as preview


def _write(root, name, content=b"synthetic"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _package(stage, output, issue):
    members = {
        "extension.vsixmanifest": (b'<PackageManifest xmlns="urn:vs"><Metadata><Identity Publisher="autograde" '
                                   b'Id="autograde-vscode" Version="0.5.39"/></Metadata></PackageManifest>'),
        "[Content_Types].xml": b"<Types/>", "extension/readme.md": b"intro", "extension/changelog.md": b"log",
    }
    for key in ("package.json", "DEVELOPMENT.md", "out/extension.js", "resources/offline", "media/icon",
                "node_modules/dep/package.json"):
        members["extension/" + key] = (stage / key).read_bytes()
    if issue == "missing":
        del members["extension/resources/offline"]
    if issue == "wrong version":
        members["extension.vsixmanifest"] = members["extension.vsixmanifest"].replace(b"0.5.39", b"0.5.38")
    if issue == "different JS":
        members["extension/out/extension.js"] += b"extra"
    if issue == "extra":
        members["extension/.env"] = b"unexpected"
    if issue == "link":
        item = zipfile.ZipInfo("extension/out/extension.js")
        item.external_attr = 0o120777 << 16
        members[item] = members.pop(item.filename)
    data = BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for path, content in members.items():
            z.writestr(path, content)
    output.write_bytes(data.getvalue())


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "repo"
    source = root / "extensions/vscode"
    monkeypatch.setattr(preview, "ROOT", root)
    _write(root, preview.lab_node62.NODE)
    _write(root, str(Path(preview.lab_node62.NODE).with_name("npm")))
    for file in preview.CONTROL + preview.DOCS:
        _write(source, file)
    _write(source, "package-lock.json", b'{"packages":{"node_modules/dep":{},"node_modules/build":{"dev":true}}}')
    for file in ("resources/offline", "media/icon", "node_modules/dep/package.json", "node_modules/build/cli",
                 "src/extension.ts", "out/previous.js", ".env", "previous.vsix"):
        _write(source, file)
    for i in range(67):
        _write(source, f"src/test/module{i}.test.ts")
    link = source / "node_modules/.bin/compile"
    link.parent.mkdir()
    link.symlink_to("../build/cli")
    for pin, paths in (("CONTROL_PIN", preview.CONTROL), ("ASSETS_PIN", ("resources", "media")),
                       ("DEPS_PIN", ("node_modules",))):
        monkeypatch.setattr(preview, pin, preview._digest(preview._index(source, paths)))
    state = {"issue": None, "calls": []}

    def fake(stage, env, label, *args):
        state["calls"].append(label)
        issue = state["issue"]
        assert stage != source and env["npm_config_offline"] == "true" and "TOKEN" not in env
        assert all(Path(env[k]).is_relative_to(stage.parent) for k in ("HOME", "TMPDIR", "npm_config_cache"))
        if label == "node":
            return b"darwin-arm64 v26.13.0"
        if label == "test":
            assert args == ("npm", "test")
            assert not any((stage / key).exists() for key in (".env", "previous.vsix", "out/previous.js"))
            assert not os.path.samefile(stage / "src/extension.ts", source / "src/extension.ts")
            assert (stage / "node_modules/.bin/compile").resolve() == stage / "node_modules/build/cli"
            for file in (stage / "src").rglob("*.ts"):
                target = Path("out") / file.relative_to(stage / "src").with_suffix(".js")
                _write(stage, target)
                _write(stage, str(target) + ".map")
            assert issue != "unreachable"
            log = "# tests 700\n# pass 700\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 82.101\n"
            if issue in ("fail", "cancelled", "skipped", "todo"):
                log = log.replace(issue + " 0", issue + " 1")
            if issue == "incomplete":
                log = log.replace("700", "15")
            if issue == "no tests":
                log = log.replace("700", "0")
            return log.replace("# ", "ℹ ").encode()
        assert label == "package" and args[:3] == ("npm", "run", "package:vsix")
        if issue == "source drift":
            _write(source, "src/extension.ts", b"edited")
        if issue == "recompiled":
            _write(stage, "out/extension.js", b"changed during prepublish")
        if issue == "stopped":
            raise KeyboardInterrupt
        _package(stage, Path(args[-1]), issue)
        return b"ok"

    monkeypatch.setenv("TOKEN", "unrelated")
    monkeypatch.setattr(preview, "_invoke", fake)
    return source, root / "evidence", state


@pytest.mark.parametrize("keep", [False, True])
def test_preview_compares_then_discards_only_owned_scratch(synthetic, keep):
    source, output, state = synthetic
    result = preview.run(output, keep)
    assert state["calls"] == ["node", "test", "package"]
    assert json.loads((output / "summary.json").read_bytes()) == result
    assert result["tests"] == 700 and result["test_modules"] == 67 and result["temporary_file_bytes"] > 0
    assert result["scratch_removed"] and not result["production_approved"] and not result["published"]
    saved = output / preview.PREVIEW
    assert saved.exists() == keep and not list(output.glob("work-*"))
    if keep:
        assert sha256(saved.read_bytes()).hexdigest() == result["vsix_sha256"]
    assert (source / "out/previous.js").read_bytes() == b"synthetic"
    with pytest.raises(FileExistsError):
        preview.run(output)


@pytest.mark.parametrize("issue", [
    "missing", "wrong version", "different JS", "extra", "link", "recompiled", "source drift",
    "stopped", "fail", "skipped", "cancelled", "todo", "incomplete", "no tests",
])
def test_preview_failure_preserves_diagnostics_and_never_publishes(synthetic, issue):
    _, output, state = synthetic
    state["issue"] = issue
    with pytest.raises(KeyboardInterrupt if issue == "stopped" else ValueError):
        preview.run(output, True)
    assert [p.name.startswith("work-") for p in output.iterdir()] == [True]


@pytest.mark.parametrize("issue", ["absolute", "symlink", "hardlink", "pin", "unexpected"])
def test_refuses_changed_inputs_before_npm(synthetic, issue):
    source, output, state = synthetic
    if issue == "absolute":
        link = source / "node_modules/.bin/new"
        link.symlink_to(source / "node_modules/build/cli")
    if issue == "symlink":
        (source / "src/other.ts").symlink_to(source / ".env")
    if issue == "hardlink":
        os.link(source / ".env", source / "src/other.ts")
    if issue == "pin":
        _write(source, "package.json", b"changed")
    if issue == "unexpected":
        _write(source, "src/.env")
    with pytest.raises(ValueError):
        preview.run(output)
    assert state["calls"] == ["node"]


def test_refuses_output_in_extension(synthetic):
    source, _, state = synthetic
    with pytest.raises(ValueError):
        preview.run(source / "preview")
    assert state["calls"] == []
