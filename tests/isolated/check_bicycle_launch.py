"""Render SwiftUI offscreen. Only explicit --exercise-* options start disposable classrooms."""
from argparse import ArgumentParser
from pathlib import Path
import os
import plistlib
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


def reference_fixture(work, binary):
    # A signed, data-only test target for checking the two browser handoffs.
    # Neither the placeholder executable nor any HTML is opened by the test.
    bundle = work / "한글 폴더" / "QuizPreview.app"
    contents = bundle / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    shutil.copy2(binary, contents / "MacOS" / "Preview")
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": "org.autograde.pythontest.preview",
        "CFBundlePackageType": "APPL", "CFBundleExecutable": "Preview",
        "CFBundleShortVersionString": "1.13.0", "CFBundleVersion": "14",
    }))
    for name in ("QuizBrief.html", "Notices.html"):
        (contents / "Resources" / name).write_text("<title>" + name + "</title>")
    subprocess.run(["/usr/bin/codesign", "--sign", "-", "--force", bundle],
                   timeout=30, check=True)
    return bundle


def render(folder, app=None, *, exercise_sections=False, exercise_workbook=False):
    if exercise_sections or exercise_workbook:
        if app is None or not __debug__:
            raise ValueError("Use a reviewed app and enable assertions")
        sys.path.insert(0, str(ROOT))
        from scripts.bicycle_mac_payload import identify
        release, _ = identify(app.resolve(strict=True), original=True)
        if exercise_sections and release.version not in ("1.10.0", "1.11.0", "1.12.0", "1.13.0"):
            raise ValueError("The section check requires a reviewed app with draft restoration")
        if exercise_workbook and not release.workbook_stages:
            raise ValueError("The workbook check requires a reviewed app with a verified workbook")
    main = (ROOT / "scripts/bicycle_mac/Launcher.swift").read_text()
    source, entry = main.split("signal(SIGPIPE, SIG_IGN)")
    assert "shared.run()" in entry and "struct Welcome: View" in source
    folder.mkdir(mode=0o700, exist_ok=False)
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        src = work / "main.swift"
        harness = Path(__file__).with_name("bicycle_launch_render.swift").read_text()
        routes = source.replace("Bundle.main.bundleURL",
                                'URL(fileURLWithPath: ProcessInfo.processInfo.environment["TRIAL_APP"]!)')
        src.write_text(routes + harness)
        binary = work / "render"
        subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-target", "arm64-apple-macosx15.0",
                        src, "-o", binary], timeout=120, check=True)
        fixture = reference_fixture(work, binary)
        subprocess.run([binary], env=dict(os.environ, RESULTS=str(folder.resolve()), TRIAL_APP=str(fixture)),
                       cwd=work, timeout=60, check=True)
        if app is not None:
            # Use the real signature check on a relocated bundle. Only the last
            # handoff to the user's desktop is replaced by a recorder.
            app = app.resolve(strict=True)
            assert app.name == "Autograde Python.app" and app.is_dir()
            assert source.count("NSWorkspace.shared.open(") == 3
            routes = routes.split("struct PrimaryAction: ButtonStyle")[0]
            controller = routes
            routes = routes.replace("NSWorkspace.shared.open(", "RecordingDesktop.open(")
            routes = routes.replace("FileManager.default.fileExists(atPath: chrome.path)",
                                    "RecordingDesktop.chromePresent")
            assert "NSWorkspace.shared" not in routes
            preview = Path(__file__).with_name("bicycle_preview_routes.swift").read_text()
            src.write_text(routes + preview)
            subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-target", "arm64-apple-macosx15",
                            src, "-o", binary], timeout=120, check=True)
            for trial in (app, work / "missing.app"):
                subprocess.run([binary], env=dict(os.environ, TRIAL_APP=str(trial)),
                               cwd=work, timeout=90, check=True)
            src.write_text(routes + preview.split("MainActor.assumeIsolated {")[0] + harness)
            subprocess.run(["xcrun", "swiftc", "-D", "REFERENCE_HANDOFF", "-swift-version", "5",
                            "-target", "arm64-apple-macosx15", src, "-o", binary], timeout=120, check=True)
            version = plistlib.loads((app / "Contents/Info.plist").read_bytes())["CFBundleShortVersionString"]
            for trial, expected in ((app, "current" if version == "1.13.0" else "legacy"),
                                    (fixture, "current"), (fixture, "changed")):
                if expected == "changed":
                    (fixture / "Contents/Resources/Notices.html").write_text("unsigned change")
                subprocess.run([binary], env=dict(os.environ, TRIAL_APP=str(trial), EXPECTED=expected),
                               cwd=work, timeout=90, check=True)
            if exercise_sections or exercise_workbook:
                # Use the window's own action, pipe reader, and result handling.
                # Keep the production launcher unchanged and the desktop closed.
                src.write_text(controller + Path(__file__).with_name("bicycle_section_button.swift").read_text())
                subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-target", "arm64-apple-macosx15",
                                src, "-o", binary], timeout=120, check=True)
                for mode, enabled in (("sections", exercise_sections), ("workbook", exercise_workbook)):
                    if enabled:
                        subprocess.run([binary, mode], env=dict(os.environ, TRIAL_APP=str(app)),
                                       cwd=work, timeout=570, check=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--app", type=Path, help="Also check file dispatch against the actual signed Mac app")
    parser.add_argument("--exercise-sections", action="store_true",
                        help="Exercise the section check button using the reviewed app, Docker and Chrome")
    parser.add_argument("--exercise-workbook", action="store_true",
                        help="Exercise the workbook check button using the reviewed app, Docker and Chrome")
    os.umask(0o077)
    args = parser.parse_args()
    render(args.dest, args.app, exercise_sections=args.exercise_sections, exercise_workbook=args.exercise_workbook)
