"""Exercise one pinned Mac ZIP on a fresh synthetic Python classroom and two-seat rotation.

Run explicitly on an Apple Silicon desktop with Python 3.12, the project dependencies,
Playwright and an already present local Docker grading image. No signing or approval.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
APP = "Autograde IDE.app"
META = "Contents/Resources/autograde/bundle.json"


class TrialError(ValueError):
    """Only constant test names may be reported, never console output or credentials."""


def require(condition, check):
    if not condition:
        raise TrialError(check)


def checked_manifest(archive, version):
    """Check the pinned bundle's shape before ditto restores framework symlinks."""
    with zipfile.ZipFile(archive) as candidate:
        entries = candidate.infolist()
        require(len(entries) <= 200_000 and sum(i.file_size for i in entries) <= 5 << 30, "ZIP limits")
        paths, links = set(), set()
        for entry in entries:
            name = unicodedata.normalize("NFD", entry.filename.removesuffix("/")).casefold()
            parts = name.split("/")
            kind = stat.S_IFMT(entry.external_attr >> 16)
            require(parts[0] in (APP.casefold(), "__macosx") and not {"", ".", ".."}.intersection(parts)
                    and entry.orig_filename == entry.filename and not set("\\:").intersection(name)
                    and name not in paths and kind in (0, stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK)
                    and not entry.flag_bits & 1, "ZIP layout")
            paths.add(name)
            if kind == stat.S_IFLNK:
                require(parts[0] == APP.casefold() and len(links) < 256 and entry.file_size <= 4096, "ZIP link")
                target = candidate.read(entry).decode("utf-8")
                levels = len(parts) - 1
                descended = False
                for component in target.split("/"):
                    require(component not in ("", ".") and not set("\\:\0").intersection(component), "ZIP link")
                    # Never step back out through an aliased directory. The mock keytar
                    # link uses one leading '..' before descending into packageMocks.
                    require(component != ".." or not descended, "ZIP link")
                    descended = component != ".."
                    levels += -1 if component == ".." else 1
                    require(levels >= 1, "ZIP link")
                links.add(name + "/")
        prefixes = tuple(links)
        require(not any(path.startswith(prefixes) for path in paths), "ZIP link parent")
        member = candidate.getinfo(APP + "/" + META)
        require(0 < member.file_size <= 256 * 1024 and stat.S_IFMT(member.external_attr >> 16)
                in (0, stat.S_IFREG), "Mac manifest")
        raw = candidate.read(member)
        info = json.loads(raw)
        require(info.get("arch") == "arm64" and info.get("distribution") == "macos-shared-lab-pilot"
                and info.get("extensionVersion") == version, "Mac manifest")
        return raw


def unpack(source, pin, folder, version):
    # Hash the private copy that ditto will read, even if the original is being replaced.
    require(source.is_file() and not source.is_symlink() and source.resolve() == source.absolute()
            and source.stat().st_size <= 2 << 30, "local archive")
    private = folder / "pinned.zip"
    shutil.copyfile(source, private)
    with private.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == pin, "archive SHA-256")
    raw = checked_manifest(private, version)
    destination = folder / "extracted"
    destination.mkdir(mode=0o700)
    subprocess.run(["/usr/bin/ditto", "-x", "-k", private, destination], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
    app = destination / APP
    require(app.is_dir() and (app / META).resolve() == app / META and (app / META).read_bytes() == raw,
            "extracted Mac manifest")
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    metadata = subprocess.run(["/usr/bin/codesign", "--display", "--verbose=4", app],
                              capture_output=True, check=True, timeout=30).stderr.splitlines()
    require(b"Identifier=info.cbchoi.autograde.launcher" in metadata and b"Signature=adhoc" in metadata,
            "ad-hoc trial identity")
    return app


def private_console(folder):
    """Keep DemoSeat.start/close and the bundle's supervisor. Supply a test-only seat."""
    spec = importlib.util.spec_from_file_location("trial_console", HERE.parent / "python_demo_console.py")
    console = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(console)
    # Only this local module instance resolves its launcher here. The shipping
    # console, normal lab seat and normal demo seat are never opened or changed.
    console.HERE = folder
    seat = folder / "seat"
    seat.mkdir(mode=0o700)
    adapter = folder / "ide/demo-macos-seat.mjs"
    adapter.parent.mkdir(mode=0o700)
    adapter.write_text(
        "import {demoSeat} from " + json.dumps((HERE / "demo-macos-seat.mjs").as_uri()) + ";\n"
        "const base = " + json.dumps(str(seat)) + ";\n" + r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {spawn} from 'node:child_process';
assert.equal(fs.realpathSync(base), base);
assert.deepEqual(fs.readdirSync(base), []);
const {launcher, bundle, options} = await demoSeat(...process.argv.slice(2));
let cleaned = false;
const result = await launcher.runMacSession(bundle, {
  ...options, runtimeBase: base,
  start(executable, args, opts) {
    assert.equal(args.at(-1), base + '/current/workspace');
    assert.equal(opts.env.VSCODE_PORTABLE, base + '/current/r');
    assert.ok(!args.includes('--disable-workspace-trust'));
    assert.deepEqual(fs.readdirSync(args.at(-1)), []);
    return spawn(executable, [...args, '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0'], opts);
  },
  report({event}) {
    if (event === 'ide-started') process.stdout.write('started\n');
    if (event === 'session-cleaned') cleaned = true;
  },
});
if (!cleaned || (result.code && !result.signal)) process.exitCode = 1;
""", encoding="utf-8")
    return console


def observe_workspace(seat, userdata):
    # Inspect only the new Electron window. Do not click Trust or enter any credentials.
    from playwright.sync_api import Error, sync_playwright

    marker = userdata / "DevToolsActivePort"
    deadline = time.monotonic() + 60
    while not marker.is_file() and seat.status == "running" and time.monotonic() < deadline:
        time.sleep(.1)
    require(marker.is_file() and marker.resolve() == marker and seat.status == "running", "temporary IDE endpoint")
    lines = marker.read_text().splitlines()
    require(len(lines) == 2 and 1024 <= int(lines[0]) <= 65535
            and re.fullmatch(r"/devtools/browser/[a-f0-9-]+", lines[1]), "temporary IDE endpoint")
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(f"ws://127.0.0.1:{int(lines[0])}{lines[1]}", timeout=15000)
        context, = browser.contexts
        page = context.pages[0] if context.pages else context.wait_for_event("page", timeout=30_000)
        page.wait_for_url(re.compile(r"^vscode-file:.*?/workbench\.html(?:$|[?#])"), timeout=60_000)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline and seat.status == "running":
            for frame in page.frames:
                try:
                    if frame.locator("button[data-action=manageTrust]").first.is_visible():
                        return
                except Error:
                    if not frame.is_detached():
                        raise
            page.wait_for_timeout(200)
        raise TrialError("workspace trust control")


def launch(lesson, base):
    seat = lesson.seat
    require(seat.status == "ready" and base.resolve() == base and not any(base.iterdir()), "fresh QA seat")
    try:
        require(lesson.invoke("/launch")[0] == 200 and seat.started.wait(30)
                and seat.status == "running", "IDE launch")
        data = base / "current/r/user-data"
        settings = json.loads((data / "User/settings.json").read_bytes())
        require(settings["autograde.serviceBaseUrl"] == lesson.api.public_base_url
                and settings["autograde.studentPortalBaseUrl"] == lesson.web.public_base_url, "local origins")
        observe_workspace(seat, data)
        original = seat.process
        require(seat.status == "running" and lesson.invoke("/finish")[0] == 409, "early finish")
        require(lesson.invoke("/launch")[0] == 409 and seat.process is original
                and seat.status == "running", "second launch")
    finally:
        seat.close()
    require(seat.status == "cleaned" and seat.process.returncode == 0 and not any(base.iterdir()),
            "launcher cleanup")
    require(lesson.invoke("/finish")[0] == 200, "classroom finish")


def exercise(app, image, folder):
    import demo_python_class as demo
    from check_macos_shared_rotation import check_rotation

    console = private_console(folder)
    seat = console.DemoSeat(app)
    with demo.classroom(image) as session:
        web, _, key, teacher, _, admin, _ = session
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        assignment = demo.publish(demo.Browser(web, auth), f"/courses/{key}/instructor", key, admin)
        lesson = console.Lesson(session, assignment, demo.claim, seat, demo.submit_example)
        launch(lesson, folder / "seat")
    require(not admin.paths.root.exists(), "temporary classroom cleanup")
    return check_rotation(app, image)


def publish(output, version, pin, rotation):
    required = dict(extension=version, platform="macOS", client="bundled-node", graphical=False,
                    synthetic=True, students=2, clean_exits=2, fresh_claims=4, saved_versions_each=2,
                    same_session_account_switch_blocked=True, duplicate_launch_blocked=True,
                    interrupted_launcher_recovered=True, killed_client_cleaned=True,
                    restored_latest_each=True, cold_material_downloads=4, export_preserved=True)
    require(rotation == required and all(type(rotation[key]) is type(value) for key, value in required.items()),
            "seat rotation")
    launch_record = dict(version=version, arch="arm64", signature="ad-hoc", archiveSha256=pin,
                         loopback_launch=True, workspace_trust_control=True, normal_exit_cleanup=True,
                         concurrent_launch_blocked=True, early_finish_blocked=True)
    build = version.split(".")[-1]
    files = {
        f"verify-mac-archive{build}.log": "Extracted Mac ZIP codesign and manifest match\n",
        f"live-seat{build}.log": f"{version} app opened on fresh temporary classroom; matching local origins, "
                                 "concurrent launch and early finish blocked.\nLauncher exit status cleaned 0\n"
                                 "Temporary workspace and classroom removed\n",
        "mac_graphical.json": json.dumps(launch_record, sort_keys=True, indent=2) + "\n",
        "seat-rotation.json": json.dumps(rotation, sort_keys=True, indent=2) + "\n",
    }
    output.mkdir(mode=0o700)
    created = []
    try:
        for name, value in files.items():
            target = output / name
            with target.open("x", encoding="utf-8", newline="\n") as stream:
                created.append(target)
                stream.write(value)
    except BaseException:
        for target in created:
            target.unlink(missing_ok=True)
        output.rmdir()
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True, help="macOS arm64 IDE ZIP")
    parser.add_argument("--sha256", required=True, help="Separately approved SHA-256 of that ZIP")
    parser.add_argument("--image", required=True, help="Local Docker repository@sha256:digest")
    parser.add_argument("--output", required=True, type=Path, help="New directory in an existing parent. "
                        "Under build/ide-trials/NAME use qa beside the ZIP to reclaim its verified expanded app.")
    args = parser.parse_args(argv)
    stage = "preflight"
    try:
        require(sys.platform == "darwin" and platform.machine() == "arm64" and os.geteuid() != 0,
                "ordinary Apple Silicon desktop user required")
        require(re.fullmatch("[0-9a-f]{64}", args.sha256), "expected archive SHA-256")
        require(args.output.parent.is_dir() and args.output.parent.resolve() == args.output.absolute().parent
                and not os.path.lexists(args.output), "new output directory required")
        sys.path[:0] = [str(ROOT / "src"), str(HERE.parent)]
        from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
        version = json.loads((ROOT / "extensions/vscode/package.json").read_bytes())["version"]
        require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version), "extension version")
        image = normalize_runner_image(args.image)
        RunnerImageAvailabilityChecker().check(image)
        folder = Path(tempfile.mkdtemp(prefix="agmac-", dir="/private/tmp"))
        try:
            stage = "extract and verify Mac ZIP"
            app = unpack(args.archive, args.sha256, folder, version)
            stage = "synthetic Mac launch and seat rotation"
            rotation = exercise(app, image, folder)
        finally:
            # Never erase a lease or work directory left by a still-running supervisor.
            if not os.path.lexists(folder / "seat") or not any((folder / "seat").iterdir()):
                shutil.rmtree(folder)
            else:
                print("Synthetic session retained for manual review:", folder, file=sys.stderr)
        stage = "write trial records"
        publish(args.output, version, args.sha256, rotation)
        result = dict(version=version, archiveSha256=args.sha256, deployment_ready=False)
        if args.archive.absolute().parent.parent == ROOT / "build/ide-trials":
            try:
                import runpy
                cleanup = runpy.run_path(str(ROOT / "scripts/maintenance/verified_builds.py"))
                size = cleanup["after_trial"](ROOT, args.archive, args.output, args.sha256)
                if size is not None:
                    result["retired_app_bytes"] = size
            except Exception as error:
                # Keep the signed archive and trial results even if the directory
                # is busy or was changed after validation.
                result["cleanup_pending"] = type(error).__name__
                if type(error).__name__ == "ReviewRequired":
                    result["review_folder"] = str(error)
                elif type(error) is ValueError:
                    result["cleanup_reason"] = str(error)
        print(json.dumps(result))
        return 0
    except Exception as error:
        print(json.dumps({"valid": False, "deployment_ready": False, "stage": stage,
                          "check": str(error) if isinstance(error, TrialError) else type(error).__name__}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
