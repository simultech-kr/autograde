"""Check a trusted Mac setup ZIP using the real setup engine and an existing local grader."""
from __future__ import annotations

import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import plistlib
import pwd
import re
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

ENGINE = Path(__file__).resolve().parents[2] / "scripts/portal_trial/SetupEngine.swift"
DOCKER = "/usr/local/bin/docker"
MANIFEST = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
IMAGE = f"docker.io/library/autograde-kit-python-312-{MANIFEST[:16]}@sha256:{MANIFEST}"
APP = "Autograde Python.app"
SETUP = "Autograde Python Setup.app"
VERSION = "10.49.2"
BUILD = "1049.2"
INSTALL = "AutogradeTrial-" + BUILD.replace(".", "-")
MINIMUM = "15.0"

# Use the shipping engine directly. The harness supplies a private destination
# without adding test flags or path overrides to the GUI application.
HARNESS = r"""
import Foundation

@main
struct SetupCheck {
    static func main() {
        let args = CommandLine.arguments
        let resources = URL(fileURLWithPath: args[2], isDirectory: true)
        let home = URL(fileURLWithPath: args[3], isDirectory: true)
        guard home.path.hasPrefix("/private/tmp/"), home.lastPathComponent == "TrialHome",
              home != FileManager.default.homeDirectoryForCurrentUser else { exit(10) }
        let engine = SetupEngine(resources: resources, home: home, temporaryDirectory: home.deletingLastPathComponent())
        do {
            if args[1] == "damaged" {
                do { _ = try engine.inspect() } catch SetupIssue.damaged {
                    print("DAMAGED_REJECTED")
                    return
                }
                exit(11)
            }
            if args[1] == "linked" {
                do { _ = try engine.install(register: false, progress: { _ in }) } catch SetupIssue.location {
                    print("LINK_REJECTED")
                    return
                }
                exit(18)
            }
            let readiness = try engine.inspect()
            switch readiness {
            case .existing:
                guard args[1] == "existing" else { exit(12) }
                do { _ = try engine.install(register: false, progress: { _ in }) } catch SetupIssue.existing {
                    print("EXISTING_PRESERVED")
                    return
                }
                exit(13)
            case .missingImage:
                exit(14)
            case .ready:
                if args[1] == "tamper" {
                    // A ZIP with trailing bytes is still readable. Installation
                    // must check the embedded artifact again after preflight.
                    let file = try FileHandle(forWritingTo: resources.appendingPathComponent("Trial.pyz"))
                    try file.seekToEnd()
                    try file.write(contentsOf: Data([0]))
                    try file.close()
                    do { _ = try engine.install(register: false, progress: { _ in }) } catch SetupIssue.damaged {
                        print("CHANGE_REJECTED")
                        return
                    }
                    exit(15)
                }
                guard args[1] == "install" else { exit(16) }
                var stages: [SetupStep] = []
                let path = try engine.install(register: false, progress: { step in
                    stages.append(step)
                    if step == .files {
                        // Observe the bootstrap during installation, so an empty
                        // folder after cleanup cannot pass by checking the wrong TMPDIR.
                        let files = FileManager.default
                        let temp = home.deletingLastPathComponent()
                        guard let entries = try? files.contentsOfDirectory(at: temp, includingPropertiesForKeys: nil)
                            else { exit(20) }
                        let active = entries.filter { $0.lastPathComponent.hasPrefix("ag-setup-python-") }
                        if active.count != 1 ||
                           !files.isExecutableFile(atPath: active[0].appendingPathComponent(".local/python/bin/python3.12").path) {
                            stages.removeAll()
                        }
                    }
                })
                guard stages == [.files, .tools, .grader, .scoring] else { exit(19) }
                print(path.path)
            }
        } catch {
            exit(17)
        }
    }
}
"""


def require(condition, reason):
    if not condition:
        raise SystemExit(reason)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(args):
    os.umask(0o077)
    user = pwd.getpwuid(os.getuid())
    home = Path(user.pw_dir)
    require(sys.version_info[:2] == (3, 12) and platform.system() == "Darwin" and platform.machine() == "arm64"
            and os.getuid() != 0 and Path.home() == home and home.parent == Path("/Users"),
            "Use the standard account home on an Apple Silicon Mac with Python 3.12.")
    require(not any(os.getenv(name) for name in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG")),
            "Run without Docker environment overrides.")
    require(not os.path.lexists(args.evidence) and args.evidence.parent.is_dir()
            and not args.evidence.resolve().is_relative_to(home / "Applications"),
            "Provide a new evidence directory outside the applications folder.")
    require(all(re.fullmatch(r"[0-9a-f]{64}", value) for value in (args.sha256, args.installer_sha256))
            and args.setup.is_file() and digest(args.setup) == args.sha256, "Check both trusted package digests.")
    signature = ["/usr/bin/codesign", "--verify", "--strict"]
    with TemporaryDirectory(dir="/private/tmp", prefix="ag-setup-") as tmp:
        scratch = Path(tmp)
        trial_home = scratch / "TrialHome"
        applications = trial_home / "Applications"
        applications.mkdir(parents=True)
        target = applications / INSTALL
        installed = target / APP
        env = dict(HOME=str(home), LOGNAME=user.pw_name, USER=user.pw_name, TMPDIR=tmp,
                   LANG="en_US.UTF-8", PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")

        def run(command, stage, timeout=30):
            result = subprocess.run(command, env=env, cwd=tmp, stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=timeout, text=True, encoding="utf-8")
            require(result.returncode == 0, f"Setup check failed during {stage} (exit {result.returncode}).")
            return result.stdout.strip()

        def local_engine():
            socket = home / ".docker/run/docker.sock"
            endpoint = "unix://" + str(socket)
            require(socket.is_socket() and socket.stat().st_uid == user.pw_uid
                    and run([DOCKER, "context", "show"], "context check") == "desktop-linux"
                    and run([DOCKER, "context", "inspect", "desktop-linux", "--format",
                             "{{.Endpoints.docker.Host}}"], "socket check") == endpoint,
                    "A local desktop-linux socket owned by this user is required.")
            return run([DOCKER, "--host", endpoint, "image", "inspect", IMAGE, "--format",
                        "{{.Os}}/{{.Architecture}} {{.Id}}"], "pinned grader check")

        extracted = scratch / "extracted"
        run(["/usr/bin/ditto", "-x", "-k", args.setup.resolve(), extracted], "ZIP extraction", 120)
        app = extracted / SETUP
        resources = app / "Contents/Resources"
        payload = resources / "Trial.pyz"
        require(app.is_dir() and payload.resolve(strict=True) == payload and digest(payload) == args.installer_sha256
                and (resources / "Trial.sha256").read_text().strip() == args.installer_sha256,
                "Unexpected setup bundle or embedded installer.")
        run([*signature, app], "setup verification")
        if args.team_id is not None:
            sys.path.insert(0, str(ENGINE.parents[1]))
            try:
                from mac_trial_sign import verify_setup
                verify_setup(app, args.team_id)
            finally:
                sys.path.pop(0)
            assess = ["/usr/sbin/spctl", "--assess", "--type", "execute", "--ignore-cache", "--no-cache"]
            run(["/usr/bin/xcrun", "stapler", "validate", app], "setup notarization ticket")
            run([*assess, app], "setup Gatekeeper assessment")
        compat = runpy.run_path(str(ENGINE.parents[1] / "mac_trial_compat.py"))
        require(compat["audit_tree"](app, MINIMUM) == {"Contents/MacOS/AutogradeSetup": MINIMUM},
                "Unexpected Finder installer architecture or deployment target.")
        with ZipFile(payload) as package:
            source = package.read(APP + "/Contents/Resources/trial.py")
            python_digest = hashlib.sha256(package.read(".local/python/bin/python3.12")).hexdigest()
            targets = compat["audit_payload"](package, json.loads(package.read("index.json")), MINIMUM)
            shipped = {(".local/venv/lib/python3.12/site-packages/" + key.partition("!")[2]
                        if key.startswith("wheels/") else key): value for key, value in targets.items()}
            require(len(shipped) == len(targets) == 77, "Review the native payload inventory.")
            # Deployment versions do not detect a rewritten signature or a stale wheel.
            hashes = {}
            for key in targets:
                path, _, leaf = key.partition("!")
                if leaf:
                    with ZipFile(BytesIO(package.read(path))) as wheel:
                        hashes[".local/venv/lib/python3.12/site-packages/" + leaf] = hashlib.sha256(
                            wheel.read(leaf)).hexdigest()
                else:
                    hashes[path] = hashlib.sha256(package.read(path)).hexdigest()
        engine_digest = digest(ENGINE)
        ui_digest = digest(ENGINE.with_name("Setup.swift"))
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        require(info["CFBundleShortVersionString"] == VERSION
                and info["CFBundleVersion"] == BUILD
                and info["LSMinimumSystemVersion"] == MINIMUM
                and info["AutogradeSetupEngineSHA256"] == engine_digest
                and info["AutogradeSetupUISHA256"] == ui_digest, "Check the packaged setup version and source pins.")
        driver = scratch / "Check.swift"
        driver.write_text(HARNESS)
        binary = scratch / "check"
        run(["/usr/bin/xcrun", "swiftc", "-O", "-framework", "AppKit", "-target", "arm64-apple-macosx15.0",
             "-module-cache-path",
             scratch / "modules", "-o", binary, ENGINE, driver], "Swift compilation", 240)
        require(digest(ENGINE) == engine_digest, "Engine source changed during compilation.")
        image = local_engine()
        require(image.startswith("linux/arm64 sha256:"), "The pinned Linux ARM64 image must already exist.")

        def exercise(action, bundle, expected):
            response = run([binary, action, bundle / "Contents/Resources", trial_home], action, 900)
            require(response.splitlines()[-1:] == [expected], "Unexpected engine response.")
            require(not list(scratch.glob("ag-setup-python-*")), "Temporary setup Python was left behind.")

        clone = scratch / "copy" / SETUP
        shutil.copytree(app, clone)
        run([*signature, clone], "temporary setup verification")
        exercise("tamper", clone, "CHANGE_REJECTED")
        require(not any(applications.iterdir()), "Changed payload created an application.")
        copy_resources = clone / "Contents/Resources"
        shutil.copyfile(payload, copy_resources / "Trial.pyz")
        run([*signature, clone], "restored setup verification")
        (copy_resources / "Trial.sha256").write_text("0" * 64)
        exercise("damaged", clone, "DAMAGED_REJECTED")
        require(not any(applications.iterdir()), "Damaged manifest created an application.")
        print("Verified digest failure and payload change after inspection.", flush=True)

        applications.rmdir()
        unrelated = scratch / "unrelated"
        unrelated.mkdir()
        applications.symlink_to(unrelated, target_is_directory=True)
        exercise("linked", app, "LINK_REJECTED")
        require(applications.is_symlink() and not any(unrelated.iterdir()), "Linked folder was modified.")
        applications.unlink()
        require(local_engine() == image, "Local grader changed before installation.")
        previous = applications / "AutogradeTrial-1049-0"
        previous.mkdir(parents=True)
        (previous / "keep").write_bytes(b"previous installation")
        exercise("install", app, str(installed))
        require(installed.resolve(strict=True) == installed and installed.is_dir()
                and (target / ".local/venv/bin/python").is_file()
                and (installed / "Contents/Resources/trial.py").read_bytes() == source,
                "Installation did not match the trusted trial.")
        run([*signature, installed], "installed app verification")
        marker = target / "keep"
        with marker.open("xb") as stream:
            stream.write(b"preserve")
        exercise("existing", app, "EXISTING_PRESERVED")
        require(marker.read_bytes() == b"preserve" and local_engine() == image,
                "Existing content or the pinned image changed.")
        require(list(previous.iterdir()) == [previous / "keep"]
                and (previous / "keep").read_bytes() == b"previous installation",
                "Setup changed the previous release directory.")
        run([*signature, installed], "existing app verification")
        # Use the actual button action offscreen. Only the destination and
        # UI test entry point differ from the shipping AppKit application.
        ui = scratch / "Interface.swift"
        harness = Path(__file__).with_name("mac_trial_setup.swift")
        ui.write_bytes(ENGINE.with_name("Setup.swift").read_bytes() + b"\n" + harness.read_bytes())
        executable = scratch / "interface"
        run(["/usr/bin/xcrun", "swiftc", "-D", "SETUP_UI_TEST", "-framework", "AppKit",
             "-target", "arm64-apple-macosx15.0", "-module-cache-path", scratch / "modules",
             "-o", executable, ENGINE, ui], "interface compilation", 240)
        require(digest(ENGINE) == engine_digest and digest(ENGINE.with_name("Setup.swift")) == ui_digest,
                "Setup source changed during compilation.")
        click_home = scratch / "ClickHome"
        click_home.mkdir()
        panels = scratch / "panels"
        panels.mkdir()
        response = run([executable, resources, click_home, panels, "live"], "AppKit installation", 900)
        require(response.splitlines()[-1:] == ["UI_OK"], "Incomplete setup button flow.")
        clicked = click_home / "Applications" / INSTALL / APP
        run([*signature, clicked], "AppKit result verification")
        require((clicked / "Contents/Resources/trial.py").read_bytes() == source
                and marker.read_bytes() == b"preserve" and local_engine() == image,
                "Check the installed application, original folder and pinned image.")
        screenshots = {file.name: file.read_bytes() for file in panels.glob("*.png")}
        require(len(screenshots) == 14, "Missing light or dark setup panels.")
        print("Verified AppKit installation and seven light and dark panels.", flush=True)
        # Both installations must work without their installer or its bootstrap interpreter.
        require(not list(scratch.glob("ag-setup-python-*")), "AppKit left a temporary Python behind.")
        app.rename(scratch / "Moved Setup.app")
        require(not payload.exists(), "Embedded installer is still available at its original path.")
        startup = Path(__file__).resolve().with_name("check_mac_trial_startup.py")
        probe = ("from pathlib import Path; import runpy, sys; "
                 "runpy.run_path(sys.argv[1])['check_private_runtime'](Path(sys.argv[2]))")
        for root in (target, clicked.parent):
            course_info = plistlib.loads((root / APP / "Contents/Info.plist").read_bytes())
            require(course_info["CFBundleShortVersionString"] == VERSION and course_info["CFBundleVersion"] == BUILD
                    and course_info["LSMinimumSystemVersion"] == MINIMUM
                    and compat["audit_tree"](root, MINIMUM) == shipped,
                    "Installed native files or deployment versions differ from the reviewed payload.")
            require(all(digest(root / name) == pin for name, pin in hashes.items()),
                    "A native file changed during installation.")
            if args.team_id:
                run([*assess, root / APP], "installed classroom Gatekeeper assessment")
            base = root / ".local/python/bin/python3.12"
            venv = root / ".local/venv/bin/python"
            require(venv.resolve(strict=True) == base == base.resolve(strict=True)
                    and digest(base) == python_digest, "Installed interpreter differs from the reviewed package.")
            run([venv, "-IB", "-c", probe, startup, root], "private interpreter isolation")
            run([venv, "-IB", "-c", "from playwright.sync_api import sync_playwright; "
                 "driver = sync_playwright().start(); driver.stop()"], "Playwright driver startup")
            web = root / ".runtime/Autograde-Institution-Python/source/web"
            run([root / ".local/bin/node", "-e",
                 "const load = require('node:module').createRequire(process.argv[1]);"
                 "if (typeof load('@next/swc-darwin-arm64').transformSync !== 'function') process.exit(1);"
                 "if (!load('sharp').versions.vips) process.exit(2)", web / "package.json"],
                "Next.js native compiler and Sharp image processor")
        print("Verified both private runtimes after moving the setup bundle.", flush=True)
    require(not scratch.exists(), "The temporary setup workspace was not removed.")
    report = dict(passed=True, synthetic=True, production_approved=False, release=VERSION,
                  host_macos=platform.mac_ver()[0], deployment_target=MINIMUM,
                  setup_native_files=1, installed_native_files=len(shipped),
                  installed_targets_checked_twice=True, native_targets=shipped,
                  installed_native_hashes_checked_twice=True, playwright_swc_sharp_loaded_twice=True,
                  developer_team=args.team_id, gatekeeper_and_setup_ticket_checked=bool(args.team_id),
                  setup_sha256=args.sha256, installer_sha256=args.installer_sha256,
                  private_python_sha256=python_digest, private_python_version="3.12.16",
                  bootstrap_observed=True, bootstrap_cleanup=True, independent_after_setup_move=True,
                  setup_engine_source_sha256=engine_digest, setup_ui_source_sha256=ui_digest,
                  grader_manifest_sha256=MANIFEST,
                  setup_and_installed_signature_checked=True, damaged_digest_refused=True,
                  change_after_inspection_refused=True, existing_install_preserved=True, previous_release_preserved=True,
                  linked_parent_refused=True, progress_through_scoring=True,
                  existing_image_reused=True, temporary_cleanup=True, offscreen_install_button=True,
                  screenshots={k: hashlib.sha256(v).hexdigest() for k,v in screenshots.items()})
    args.evidence.mkdir(mode=0o700)
    for name, data in screenshots.items():
        (args.evidence / name).write_bytes(data)
    (args.evidence / "setup.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified private setup, existing app protection and cleanup.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--setup", type=Path, required=True)
    parser.add_argument("--sha256", required=True, type=str.lower)
    parser.add_argument("--installer-sha256", required=True, type=str.lower)
    parser.add_argument("--team-id", help="Require the release signature, stapled setup and Gatekeeper on both apps.")
    parser.add_argument("--evidence", type=Path, required=True)
    try:
        check(parser.parse_args())
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, BadZipFile, plistlib.InvalidFileException) as exc:
        raise SystemExit(f"Setup check stopped ({type(exc).__name__}).") from None
