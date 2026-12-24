"""Inspect new Python classroom archives before handing them to a lab tester.

This check is independent of a previous trial's install/seat receipts. It never
substitutes an unsigned pilot for a release or records an institutional approval.
"""
import argparse
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import tarfile
import tempfile
import zipfile
import zlib

spec = importlib.util.spec_from_file_location("notices", Path(__file__).with_name("python-license-review.py"))
notices = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notices)
trial = notices.trial
require = trial.require
SDK = re.compile(r"(?:@github/copilot(?:-[\w-]+)?|@vscode/copilot-api|@anthropic-ai/(?:sdk|claude-agent-sdk(?:-[\w-]+)?)|@openai/codex(?:-[\w-]+)?)", re.I)
MODULE = re.compile(r"(?:^|/)node_modules/(" + SDK.pattern + r")(?:/|$)", re.I)
EDITOR = trial.RECIPE["EDITOR"]
OUT = EDITOR + "out/"
MODULES = EDITOR + "node_modules/"
WORKBENCH = OUT + "vs/code/electron-browser/workbench/"
RENDERER = trial.RECIPE["RENDERER"]
NLS = trial.RECIPE["NLS"]
MAC_LAUNCHER = "autograde/mac-launcher.mjs"
LINUX_LAUNCHER = trial.RECIPE["LAUNCHER"]
POLICY = (b"_autograde.installCourseExtension", b"_autograde.controlOwnWindowShare",
          b"autograde.autograde-vscode")
ASSETS = {
    WORKBENCH + "workbench.html": (b'href="../../../workbench/workbench.desktop.main.css"', b'src="./workbench.js"'),
    WORKBENCH + "workbench.js": (b"workbench.desktop.main.js",),
    RENDERER.removesuffix(".js") + ".css": (b".monaco-workbench", b"codicon.ttf"),
    OUT + "vs/platform/extensionManagement/common/autogradeExtensionPolicy.js": (
        *POLICY, b"assertAutogradeDirectInstallAllowed", b"autogradeManagedExtensions"),
    OUT + "vs/code/node/cliProcessMain.js": (b"export ",),
    MODULES + "vscode-oniguruma/release/main.js": (b"onig",),
    MODULES + "@vscode/tree-sitter-wasm/wasm/tree-sitter.js": (b"WebAssembly",),
}
BINARIES = {
    OUT + "media/codicon.ttf": b"\x00\x01\x00\x00",
    MODULES + "vscode-oniguruma/release/onig.wasm": b"\x00asm\x01\x00\x00\x00",
    MODULES + "@vscode/tree-sitter-wasm/wasm/tree-sitter.wasm": b"\x00asm\x01\x00\x00\x00",
    MODULES + "@vscode/tree-sitter-wasm/wasm/tree-sitter-python.wasm": b"\x00asm\x01\x00\x00\x00",
}


def check_desktop(key, raw):
    if key in (MAC_LAUNCHER, LINUX_LAUNCHER):
        function = b"function macLaunchSpec(" if key == MAC_LAUNCHER else b"function linuxLaunchSpec("
        require(b"VSCODE_DEV" not in raw and b"development" not in raw
                and all(marker in raw for marker in (
                    function, b"args: [bundle.source,", b"VSCODE_CLI: '1'", b"NODE_ENV: 'production'",
                    b"'--disable-updates'", b"'--disable-telemetry'", b"'--disable-crash-reporter'",
                    b"'--disable-extension=GitHub.copilot'", b"'--disable-extension=GitHub.copilot-chat'")),
                "production classroom launcher")
    elif key == NLS:
        require(raw == b"[]\n", "desktop message index")
    elif key.endswith("/argvHelper.js"):
        require(b'import { fileURLToPath as autogradeFilePath } from "node:url";' in raw
                and b'const autogradeApp = resolve(autogradeFilePath(new URL("../../../../../", import.meta.url)));' in raw
                and raw.count(b"if (args[0] && resolve(args[0]) === autogradeApp) args.shift();") == 2
                and b"args = stripAppPath(args)" not in raw, "desktop app argument handling")
    elif key.endswith("/cli.js"):
        require(raw.count(b'cliProcessMain = "./cliProcessMain.js";') == 2
                and b"./vs/code/node/cliProcessMain.js" not in raw, "desktop CLI module")
    elif key == RENDERER or key.endswith("/network.js"):
        require(raw.count(b'"vs/../../node_modules"') >= 2 and b"vs/../../node_modules.asar" not in raw,
                "desktop unpacked module locations")
        if key == RENDERER:
            require(all(marker in raw for marker in (*POLICY, b"AUTOGRADE_LINUX_DESKTOP")),
                    "compiled desktop policy")
    elif key in BINARIES:
        require(raw.startswith(BINARIES[key]) and len(raw) > len(BINARIES[key]), "desktop font or WASM: " + key)
    else:
        require(all(marker in raw for marker in ASSETS[key]), "desktop runtime asset: " + key)


def verify_file(path, pin):
    require(re.fullmatch("[a-f0-9]{64}", pin) and path.is_file() and not path.is_symlink()
            and notices.directory(path.parent) == path.absolute().parent, "invalid input file")
    require(trial.RECIPE["digest"](path) == pin, "archive SHA-256 mismatch")


def check_editor(path, *, mac):
    root = trial.MAC_ROOT if mac else trial.RECIPE["NAME"] + "/"
    launcher = MAC_LAUNCHER if mac else LINUX_LAUNCHER
    desktop = trial.RECIPE["DESKTOP"] | {NLS, launcher} | ASSETS.keys() | BINARIES.keys()
    expected = trial.RECIPE["OVERLAY"] | desktop
    checked = {}
    total = 0

    def visit(name, regular, size, read):
        nonlocal total
        require(not MODULE.search(name.replace("\\", "/")), "unwanted agent SDK directory")
        if not name.startswith(root) or name[len(root):] not in expected:
            return
        key = name[len(root):]
        maximum = {RENDERER: 48 << 20, launcher: 256 << 10, NLS: 3}.get(key, 8 << 20)
        total += size
        require(regular and key not in checked and 0 < size <= maximum and total <= 96 << 20,
                "invalid editor overlay")
        raw = read()
        require(len(raw) == size, "truncated editor overlay")
        if key in desktop:
            check_desktop(key, raw)
        elif key.endswith("/product.json"):
            product = trial.parse(raw)
            require(isinstance(product.get("defaultChatAgent"), dict)
                    and not product.get("agentSdks"), "onboarding configuration")
            require(product.get("autogradeManagedExtensions") is True and not
                    {"target", "extensionsGallery", "updateUrl", "appCenter", "aiConfig"}.intersection(product),
                    "desktop distribution settings")
        elif key.endswith("/package.json"):
            pkg = trial.parse(raw)
            for group in ("dependencies", "optionalDependencies", "peerDependencies", "devDependencies"):
                require(not any(SDK.fullmatch(name) for name in pkg.get(group, {})), "agent SDK dependency")
        else:
            require(raw.startswith(b"/* Autograde classroom: built-in agent providers disabled. */")
                    and b"providerService.registerProvider(instantiationService.createInstance(" not in raw
                    and b'from "@github/copilot-sdk"' not in raw and b'from "@vscode/copilot-api"' not in raw,
                    "editor provider overlay missing or changed")
        checked[key] = hashlib.sha256(raw).hexdigest()

    if mac:
        with zipfile.ZipFile(path) as archive:
            require(len(archive.infolist()) <= 150_000, "macOS archive size")
            for item in archive.infolist():
                visit(item.filename, (item.external_attr >> 16) & 0o170000 in (0, 0o100000),
                      item.file_size, lambda: archive.read(item))
    else:
        with gzip.open(path, "rb") as stream, tarfile.open(fileobj=stream, mode="r|", bufsize=1024 * 1024) as archive:
            for count, item in enumerate(archive):
                require(count < 150_000 and item.offset_data + item.size < 5 << 30, "Linux archive size")
                visit(item.name, item.isfile(), item.size, lambda: archive.extractfile(item).read())
    # Report only known paths, never archive-supplied names or source excerpts.
    missing = expected - checked.keys()
    require(not missing, "incomplete editor overlay: " + ", ".join(sorted(missing)))
    return checked


def inspect(args):
    out = args.output
    dest = notices.directory(out.parent)
    require(out.suffix == ".json" and ":" not in out.name and not os.path.lexists(out), "new JSON path required")
    verify_file(args.vsix, args.vsix_sha256)
    files, python = trial.extension(args.vsix)
    verify_file(args.vsix, args.vsix_sha256)
    platforms, summaries, overlays = {}, {}, {}
    for mac, key, archive, pin in ((True, "macos-native", args.mac, args.mac_sha256),
                                   (False, "linux-native", args.linux, args.linux_sha256)):
        verify_file(archive, pin)
        summary = trial.check_archive(archive, files, mac=mac)
        overlays[key] = check_editor(archive, mac=mac)
        report = notices.worksheet(archive, pin, summary, mac=mac)
        require(not any(SDK.fullmatch(row["name"]) for row in report["components"]), "SDK package alias")
        platforms[key], summaries[key] = report, summary
    for name in trial.RECIPE["OVERLAY"]:
        if name.endswith(".js"):
            require(overlays["macos-native"][name] == overlays["linux-native"][name],
                    "different editor provider code")
    document = {"schema": "autograde.classroom-package-review.v1", "platforms": platforms,
                "inventory": summaries, "editor_sha256": overlays, "vsix_sha256": args.vsix_sha256,
                "python": python, "extension": trial.VERSION, "license_review_complete": False,
                "deployment_ready": False, "scope": "Archive evidence only. No signing or execution."}
    data = trial.RECIPE["encode"](document)
    require(notices.directory(out.parent) == dest, "output path changed")
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        temp = Path(tmp) / "report"
        temp.write_bytes(data)
        temp.chmod(0o600)
        os.link(temp, dest / out.name)
    return {"report_sha256": hashlib.sha256(data).hexdigest(), "inventory": summaries, "deployment_ready": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("mac", "linux", "vsix"):
        parser.add_argument("--" + option, required=True, type=Path)
        parser.add_argument("--" + option + "-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    try:
        result = inspect(parser.parse_args(argv))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, EOFError, tarfile.TarError,
            zipfile.BadZipFile, zlib.error) as error:
        print(json.dumps({"check": str(error) if isinstance(error, trial.InvalidTrial) else "invalid input or output",
                          "deployment_ready": False}))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
