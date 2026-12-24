"""Check the real Swift notice gate without opening a browser, app window or student session."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
from tempfile import TemporaryDirectory

LAUNCHER = Path(__file__).resolve().parents[2] / "scripts/portal_trial/Launcher.swift"
HARNESS = r"""
let app = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
print(TrialNotices.portable(app) ? "portable" : "legacy")
if let notice = TrialNotices.verifiedPage(app) {
    guard notice.isFileURL && notice.path == app.deletingLastPathComponent()
        .appendingPathComponent("notices/START.html").path else { exit(2) }
    print("verified")
} else {
    print("refused")
}
"""


def check(evidence: Path, installed: Path | None):
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError("Use an Apple Silicon Mac with the Swift toolchain.")
    original = LAUNCHER.read_bytes()
    prefix, separator, _ = original.decode().partition("\nsignal(SIGPIPE, SIG_IGN)\n")
    if not separator or "#selector(showNotices)" not in prefix or "TrialNotices.verifiedPage(Bundle.main.bundleURL)" not in prefix:
        raise RuntimeError("Review the Launcher entry point before testing.")
    evidence.mkdir(mode=0o700)
    checks = []
    with TemporaryDirectory(dir="/private/tmp", prefix="ag-notices-") as tmp:
        root = Path(tmp)
        source = root / "main.swift"
        source.write_text(prefix + HARNESS, encoding="utf-8")
        harness = root / "inspect"
        subprocess.run(["/usr/bin/xcrun", "swiftc", "-swift-version", "5", "-target", "arm64-apple-macosx13.0",
                        "-warnings-as-errors", "-framework", "AppKit",
                        source, "-o", harness], check=True, timeout=180)
        app = root / "Autograde Python.app"
        resources = app / "Contents/Resources"
        resources.mkdir(parents=True)
        executable = app / "Contents/MacOS/Inspect"
        executable.parent.mkdir()
        shutil.copyfile(harness, executable)
        executable.chmod(0o700)
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
            CFBundleName="Inspect", CFBundleIdentifier="kr.simultech.autograde.notices.test",
            CFBundlePackageType="APPL", CFBundleExecutable=executable.name)))
        settings = resources / "settings.json"
        settings.write_text(json.dumps({"layout": "portable-v1", "web": "a"*64}))
        pin = resources / "Notices.sha256"
        page = root / "notices/START.html"
        page.parent.mkdir()
        data = "<!doctype html><title>오픈소스 고지</title>".encode()
        page.write_bytes(data)
        digest = sha256(data).hexdigest()
        pin.write_text(digest)

        def sign():
            subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", "--timestamp=none", app],
                           check=True, capture_output=True, timeout=30)

        def verify(name, *, target=app, valid=False, portable=True):
            result = subprocess.run([harness, target], check=True, capture_output=True, timeout=10,
                                    cwd=root, env={"PATH": "/usr/bin:/bin", "HOME": tmp, "TMPDIR": tmp}, text=True)
            if result.stdout.splitlines() != ["portable" if portable else "legacy", "verified" if valid else "refused"]:
                raise RuntimeError(f"Notice check failed during {name} ({result.stdout.strip()})")
            checks.append(name)

        verify("unsealed")
        sign()
        verify("normal", valid=True)
        page.write_bytes(data + b"extra")
        verify("changed-page")
        pin.write_text(sha256(page.read_bytes()).hexdigest())
        verify("changed-page-and-pin")
        page.write_bytes(data)
        pin.write_text(digest)
        original_page = root / "outside.html"
        page.rename(original_page)
        verify("missing-page")
        page.symlink_to(original_page)
        verify("page-symlink")
        page.unlink()
        os.link(original_page, page)
        verify("page-hard-link")
        page.unlink()
        os.mkfifo(page)
        verify("page-pipe")
        page.unlink()
        original_page.rename(page)
        outside = root / "outside"
        page.parent.rename(outside)
        page.parent.symlink_to(outside, target_is_directory=True)
        verify("folder-symlink")
        page.parent.unlink()
        outside.rename(page.parent)
        with page.open("wb") as stream:
            stream.truncate((64 << 20) + 1)
        verify("oversize-page")
        page.write_bytes(data)
        for malformed in (digest + "\n", digest.upper(), "0"*64):
            pin.write_text(malformed)
            sign()
            verify("incorrect-pin")
        pin.write_text(digest)
        settings.write_text(json.dumps({"python": "/unused", "path": "/usr/bin"}))
        sign()
        verify("legacy-layout", portable=False)
        if installed is not None:
            verify("installed", target=installed.absolute() / "Autograde Python.app", valid=True)
    result = dict(passed=True, synthetic=True, production_approved=False, launcher_sha256=sha256(original).hexdigest(),
                  installed_checked=installed is not None, checks=checks)
    (evidence / "notice-menu.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"Verified {len(checks)} offline notice checks without opening any documents.")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--prepared", type=Path, help="Optional installed trial directory to verify read-only")
    args = parser.parse_args()
    check(args.evidence, args.prepared)
