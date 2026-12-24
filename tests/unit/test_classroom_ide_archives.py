"""Portable classroom overlay, inventory and distribution checks."""
import hashlib
import io
import json
from pathlib import Path
import runpy
import tarfile
import zipfile

import pytest


checks = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/ide/check-classroom-ides.py"))
trial = checks["trial"]
recipe = trial.RECIPE


def editor_files(mac=False):
    files = {key: b"/* Autograde classroom: built-in agent providers disabled. */\n"
             for key in recipe["OVERLAY"]}
    launcher = "mac-launcher.mjs" if mac else "linux-launcher.mjs"
    out = recipe["EDITOR"] + "out/"
    modules = b'"vs/../../node_modules"\n' * 3
    policy = b"_autograde.installCourseExtension _autograde.controlOwnWindowShare autograde.autograde-vscode"
    files.update({"editor/app/package.json": b'{"name":"editor","version":"1.143.0"}',
                  "editor/app/product.json": b'{"defaultChatAgent":{"extensionId":"GitHub.copilot"},'
                                             b'"autogradeManagedExtensions":true}'})
    files.update({
        "autograde/" + launcher: (recipe["ROOT"] / "ide/code-oss" / launcher).read_bytes(),
        recipe["NLS"]: b"[]\n",
        recipe["RENDERER"]: modules + policy + b" AUTOGRADE_LINUX_DESKTOP " + (b"mac" if mac else b"linux"),
        out + "vs/platform/environment/node/argvHelper.js": (
            b'import { fileURLToPath as autogradeFilePath } from "node:url";\n'
            b'const autogradeApp = resolve(autogradeFilePath(new URL("../../../../../", import.meta.url)));\n'
            + b"if (args[0] && resolve(args[0]) === autogradeApp) args.shift();\n" * 2),
        out + "vs/code/node/cli.js": b'cliProcessMain = "./cliProcessMain.js";\n' * 2,
        out + "vs/code/node/cliProcessMain.js": b"export {main};",
        out + "vs/base/common/network.js": modules,
        out + "vs/platform/extensionManagement/common/autogradeExtensionPolicy.js":
            policy + b" assertAutogradeDirectInstallAllowed autogradeManagedExtensions",
        out + "vs/code/electron-browser/workbench/workbench.html":
            b'<link href="../../../workbench/workbench.desktop.main.css"><script src="./workbench.js"></script>',
        out + "vs/code/electron-browser/workbench/workbench.js": b"workbench.desktop.main.js",
        out + "vs/workbench/workbench.desktop.main.css": b".monaco-workbench{} @font-face{src:url(codicon.ttf)}",
        out + "media/codicon.ttf": b"\x00\x01\x00\x00font",
        "editor/app/node_modules/vscode-oniguruma/release/main.js": b"onig",
        "editor/app/node_modules/@vscode/tree-sitter-wasm/wasm/tree-sitter.js": b"WebAssembly",
    })
    for module in ("vscode-oniguruma/release/onig.wasm", "@vscode/tree-sitter-wasm/wasm/tree-sitter.wasm",
                   "@vscode/tree-sitter-wasm/wasm/tree-sitter-python.wasm"):
        files["editor/app/node_modules/" + module] = b"\x00asm\x01\x00\x00\x00test"
    return files


def _archive(path, mac, data, *, link=None):
    if mac:
        with zipfile.ZipFile(path, "w") as archive:
            for key, raw in data.items():
                info = zipfile.ZipInfo(trial.MAC_ROOT + key)
                if key == link:
                    info.external_attr = 0o120777 << 16
                archive.writestr(info, raw)
    else:
        with tarfile.open(path, "w:gz") as archive:
            for key, raw in data.items():
                item = tarfile.TarInfo(recipe["NAME"] + "/" + key)
                if key == link:
                    item.type = tarfile.SYMTYPE
                    item.linkname = "elsewhere"
                    archive.addfile(item)
                    continue
                item.size = len(raw)
                archive.addfile(item, io.BytesIO(raw))


@pytest.mark.parametrize("mac", [False, True])
@pytest.mark.parametrize("issue", ["ok", "provider", "missing", "alias", "binary", "onboarding"])
def test_classroom_editor_paths_and_activation_checks(tmp_path, mac, issue):
    data = editor_files(mac)
    first = next(key for key in data if key.endswith(".js"))
    if issue == "provider":
        data[first] += b"providerService.registerProvider(instantiationService.createInstance(CopilotAgent));"
    elif issue == "missing":
        del data[first]
    elif issue == "binary":
        data["editor/app/extensions/foo/node_modules/@github/copilot-sdk-linux-x64/bin/a"] = b"binary"
    elif issue == "alias":
        data["editor/app/package.json"] = b'{"optionalDependencies":{"@vscode/copilot-api":"1.0"}}'
    elif issue == "onboarding":
        data["editor/app/product.json"] = b"{}"
    path = tmp_path / "package"
    _archive(path, mac, data)
    if issue == "ok":
        assert checks["check_editor"](path, mac=mac) == {
            name: hashlib.sha256(raw).hexdigest() for name, raw in data.items()}
    else:
        with pytest.raises(trial.InvalidTrial):
            checks["check_editor"](path, mac=mac)


@pytest.mark.parametrize("mac", [False, True])
@pytest.mark.parametrize("issue", [
    "dev", "environment", "other-launcher", "oversize", "telemetry", "argv", "cli", "asar", "renderer-asar",
    "renderer-policy", "policy", "messages", "html", "css", "icon", "wasm", "python-grammar", "link",
    "target", "extensionsGallery", "autogradeManagedExtensions",
])
def test_classroom_rejects_incomplete_or_development_desktop(tmp_path, mac, issue):
    files = editor_files(mac)
    launcher = "autograde/mac-launcher.mjs" if mac else recipe["LAUNCHER"]
    renderer = recipe["RENDERER"]
    out = recipe["EDITOR"] + "out/"
    link = None
    if issue == "dev":
        files[launcher] += b"VSCODE_DEV: '0'"
    elif issue == "environment":
        files[launcher] = files[launcher].replace(b"production", b"development")
    elif issue == "other-launcher":
        files[launcher] = editor_files(not mac)[recipe["LAUNCHER"] if mac else "autograde/mac-launcher.mjs"]
    elif issue == "oversize":
        files[launcher] += b" " * (256 << 10)
    elif issue == "telemetry":
        files[launcher] = files[launcher].replace(b"--disable-telemetry", b"")
    elif issue == "argv":
        key = out + "vs/platform/environment/node/argvHelper.js"
        files[key] = files[key].replace(b"args.shift();", b"args = stripAppPath(args) || [];", 1)
    elif issue == "cli":
        key = out + "vs/code/node/cli.js"
        files[key] = files[key].replace(b"./cli", b"./vs/code/node/cli", 1)
    elif issue in ("asar", "renderer-asar"):
        key = renderer if issue == "renderer-asar" else out + "vs/base/common/network.js"
        files[key] = files[key].replace(b"node_modules", b"node_modules.asar.unpacked", 1)
    elif issue == "renderer-policy":
        files[renderer] = files[renderer].replace(b"_autograde.installCourseExtension", b"")
    elif issue == "policy":
        del files[out + "vs/platform/extensionManagement/common/autogradeExtensionPolicy.js"]
    elif issue == "messages":
        files[recipe["NLS"]] = b"{}\n"
    elif issue == "html":
        files[out + "vs/code/electron-browser/workbench/workbench.html"] = b'<script src="./workbench.js"></script>'
    elif issue == "css":
        del files[out + "vs/workbench/workbench.desktop.main.css"]
    elif issue == "icon":
        files[out + "media/codicon.ttf"] = b"not a font"
    elif issue == "wasm":
        files["editor/app/node_modules/vscode-oniguruma/release/onig.wasm"] = b"not wasm"
    elif issue == "python-grammar":
        del files["editor/app/node_modules/@vscode/tree-sitter-wasm/wasm/tree-sitter-python.wasm"]
    elif issue == "link":
        link = renderer
    else:
        key = "editor/app/product.json"
        files[key] = json.dumps({**json.loads(files[key]), issue: False}).encode()
    package = tmp_path / "package"
    _archive(package, mac, files, link=link)
    with pytest.raises(trial.InvalidTrial):
        checks["check_editor"](package, mac=mac)


def test_review_compares_providers_but_allows_platform_specific_renderers(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    args = []
    for kind in ("mac", "linux", "vsix"):
        path = root / kind
        if kind == "vsix":
            path.write_bytes(b"stub")
        else:
            _archive(path, kind == "mac", editor_files(kind == "mac"))
        args.extend(["--" + kind, str(path), "--" + kind + "-sha256", recipe["digest"](path)])
    monkeypatch.setattr(trial, "extension", lambda *_: ({}, {}))
    monkeypatch.setattr(trial, "check_archive", lambda *args, **kwargs: {})
    monkeypatch.setattr(checks["notices"], "worksheet", lambda *args, **kwargs: {"components": []})
    report = root / "report.json"
    assert checks["main"]([*args, "--output", str(report)]) == 0
    data = json.loads(report.read_bytes())
    renderer = recipe["RENDERER"]
    assert data["editor_sha256"]["macos-native"][renderer] != data["editor_sha256"]["linux-native"][renderer]
    assert data["deployment_ready"] is False
    linux = root / "linux"
    files = editor_files()
    provider = next(key for key in recipe["OVERLAY"] if key.endswith(".js"))
    files[provider] += b"// different provider"
    _archive(linux, False, files)
    args[args.index("--linux-sha256") + 1] = recipe["digest"](linux)
    rejected = root / "rejected.json"
    assert checks["main"]([*args, "--output", str(rejected)]) == 1
    assert not rejected.exists()


def test_linux_refresh_only_excludes_exact_sdk_closure_and_rehashes_changed_root():
    changed = editor_files()
    retained = ["editor/app/package.json",
                "editor/app/extensions/html-language-features/node_modules/vscode-jsonrpc/package.json"]
    removed = [folder + "package.json" for folder in recipe["EXCLUDE"]] + [
        "editor/app/node_modules/@github/copilot-sdk/node_modules/zod/package.json",
        "editor/app/node_modules/@vscode/copilot-api/scripts/package.json"]
    inv = {"components": [{"bom-ref": "package:" + key} for key in retained + removed],
           "properties": [{"name": recipe["NOTICE_REF"] + key.replace("package.json", "LICENSE")}
                          for key in retained + removed]}
    found = json.loads(recipe["classroom_inventory"](json.dumps(inv), changed))
    assert [row["bom-ref"] for row in found["components"]] == ["package:" + key for key in retained]
    assert found["properties"] == inv["properties"][:2]
    assert found["components"][0]["hashes"][0]["content"] == hashlib.sha256(changed[retained[0]]).hexdigest()
    inv["components"].pop()
    with pytest.raises(ValueError, match="agent SDK inventory"):
        recipe["classroom_inventory"](json.dumps(inv), changed)


def test_refuses_old_report_and_bad_digest_before_delivery(tmp_path, capsys):
    fake = tmp_path / "example"
    fake.write_text("do not expose")
    report = tmp_path / "review.json"
    args = [s for part in ("mac", "linux", "vsix")
            for s in ("--" + part, str(fake), "--" + part + "-sha256", "a" * 64)]
    args += ["--output", str(report)]
    assert checks["main"](args) == 1
    assert not report.exists() and "do not expose" not in capsys.readouterr().out
    report.write_text("keep")
    assert checks["main"](args) == 1 and report.read_text() == "keep"
