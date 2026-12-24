"""Run native retry, same-class recovery and exit controls with synthetic local processes."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import plistlib
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "scripts/portal_trial/Launcher.swift"
HARNESS = Path(__file__).with_name("mac_trial_launcher.swift")
# This replaces the Python child only inside a fresh, disposable test bundle.
# The marker ensures attempt 2 is still preparing at attempt 1's deadline.
FAKE = r"""
import json
import os
from pathlib import Path
import sys
import time

def expect(command, marker):
    if sys.stdin.readline().strip() != command:
        sys.exit(8)
    Path(marker).touch(exist_ok=False)

def wait_for(marker):
    deadline = time.monotonic() + 7
    while not Path(marker).exists():
        if time.monotonic() >= deadline:
            sys.exit(2)
        time.sleep(.01)

if Path("paused.finish").exists():
    print("READY\nPAUSED 1", flush=True)
    wait_for("expired")
    print("STOPPED", flush=True)
    sys.exit(0)

if Path("practice.retry").exists():
    print("READY", flush=True)
    expect("review-exit", "review.guide")
    print("EXIT_REVIEW", flush=True)
    expect("review-exit", "review.timeout")
    # Simulate an unresponsive browser. Cancelling native exit shows the guide.
    expect("show-guide", "review.cancelled")
    print("PAUSED 300", flush=True)
    expect("show", "resume.first")
    print("REOPENING\nPAUSED 181", flush=True)
    wait_for("fail.reopening")
    print("RESUME_FAILED 150\nPAUSED 145", flush=True)
    expect("show", "resume.second")
    print("RESUME_FAILED 144\nREOPENING\nREADY", flush=True)
    expect("review-exit", "review.disconnected")
    print("PAUSED 300", flush=True)
    expect("finish", "paused.finish")
    print("STOPPED", flush=True)
    sys.exit(0)

if Path("finish.received").exists():
    # A second disposable Launcher starts after the first one shuts down.
    root = Path(__file__).parents[3]
    assert json.loads(Path("settings.json").read_bytes())["layout"] == "portable-v1"
    invoked = Path(os.environ["FAKE_TRIAL_INVOKED_AS"])
    assert invoked.parent.resolve() / invoked.name == root / ".local/venv/bin/python"
    assert os.environ["PATH"].split(":") == [
        str(root / ".local/nginx/commands"), str(root / ".local/bin"),
        "/usr/local/bin", "/Applications/Docker.app/Contents/Resources/bin",
        "/usr/bin", "/bin", "/usr/sbin", "/sbin",
    ]
    if sys.argv[1:] == ["--offline"]:
        Path("offline.started").touch(exist_ok=False)
        print("PRACTICE", flush=True)
        command, marker = "show-guide", "practice.shown"
    elif not Path("practice.shown").exists():
        print("ISSUE docker_engine", flush=True)
        print("ERROR Docker Desktop을 실행하세요.", flush=True)
        sys.exit(1)
    else:
        if len(sys.argv) != 1:
            sys.exit(4)
        print("READY", flush=True)
        command, marker = "finish", "practice.retry"
    expect(command, marker)
    print("STOPPED", flush=True)
    sys.exit(0)

if not Path("first.started").exists():
    Path("first.started").touch(exist_ok=False)
    print("PROGRESS Docker Desktop을 확인합니다.", flush=True)
    print("ISSUE docker_engine", flush=True)
    print("ERROR Docker Desktop을 실행하세요.", flush=True)
    time.sleep(1)
    sys.exit(1)

Path("second.started").touch(exist_ok=False)
wait_for("release.ready")
print("READY", flush=True)
for command in ("show-guide", "finish"):
    expect(command, command + ".received")
print("STOPPED", flush=True)
"""


def check(evidence: Path):
    if sys.platform != "darwin" or os.uname().machine != "arm64":
        raise RuntimeError("Use an Apple Silicon Mac with AppKit and swiftc.")
    original = LAUNCHER.read_text(encoding="utf-8")
    prefix, separator, _ = original.partition("\nsignal(SIGPIPE, SIG_IGN)\n")
    if not separator or "TRIAL_UI_TEST" not in prefix or "let timeout: TimeInterval = 3" not in prefix:
        raise RuntimeError("Review the launcher test guards and bootstrap before running.")
    evidence.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="ag-native-trial-") as tmp:
        root = Path(tmp).resolve()
        home = root / "home"
        home.mkdir(mode=0o700)
        bundle = root / "Retry.app/Contents"
        resources = bundle / "Resources"
        resources.mkdir(parents=True)
        binary = bundle / "MacOS/Retry"
        binary.parent.mkdir()
        (bundle / "Info.plist").write_bytes(plistlib.dumps(dict(
            CFBundleExecutable=binary.name, CFBundlePackageType="APPL",
            CFBundleIdentifier="kr.simultech.autograde.trial.test", CFBundleName="Retry")))
        path = "/usr/bin:/bin:/usr/sbin:/sbin"
        for name in ("venv/bin", "nginx/commands", "bin"):
            (root / ".local" / name).mkdir(parents=True)
        # Synthetic child process for the AppKit state machine. The installed
        # CPython binary itself is exercised by check_mac_trial_setup.py.
        base = root / ".local/python/bin/python3.12"
        base.parent.mkdir(parents=True)
        base.write_text('#!/bin/sh\nexport FAKE_TRIAL_INVOKED_AS="$0"\nexec ' + shlex.quote(sys.executable) + ' "$@"\n')
        base.chmod(0o700)
        (root / ".local/venv/bin/python").symlink_to(base)
        (resources / "settings.json").write_text(json.dumps(dict(python=sys.executable, path=path)))
        (resources / "trial.py").write_text(FAKE, encoding="utf-8")
        # Same-file extension to exercise private controls. Do not make a test
        # command, launch argument or environment variable part of the real app.
        source = root / "main.swift"
        source.write_text(prefix + "\n" + HARNESS.read_text(encoding="utf-8"), encoding="utf-8")
        subprocess.run(["swiftc", "-swift-version", "5", "-target", "arm64-apple-macosx13.0",
                        "-warnings-as-errors", "-DTRIAL_UI_TEST", "-framework", "AppKit",
                        source, "-o", binary], check=True, timeout=180)
        result = subprocess.run([binary, evidence], cwd=root, check=True, timeout=40,
                                env=dict(HOME=str(home), CFFIXED_USER_HOME=str(home), PATH=path,
                                         TMPDIR=str(root), LANG="en_US.UTF-8"),
                                stdout=subprocess.PIPE, text=True)
        if "TRIAL_RETRY_OK" not in result.stdout.splitlines():
            raise RuntimeError("Launcher exited before all retry checks completed.")
        for marker in ("first.started", "second.started", "show-guide.received", "finish.received",
                       "offline.started", "practice.shown", "practice.retry", "review.guide",
                       "review.timeout", "review.cancelled", "review.disconnected", "resume.first",
                       "resume.second", "paused.finish", "expired"):
            if not (resources / marker).is_file():
                raise RuntimeError("Incomplete synthetic child protocol.")
    images = {}
    for panel in ("retry", "practiced", "paused", "resume-failed"):
        for theme in ("light", "dark"):
            file = evidence / f"{panel}-{theme}.png"
            images[file.name] = sha256(file.read_bytes()).hexdigest()
    report = dict(passed=True, synthetic=True, production_approved=False, offscreen=True,
                  launcher_sha256=sha256(original.encode()).hexdigest(), test_timeout_seconds=3,
                  overlap_prevented=True, stale_timeout_ignored=True, retry_reached_ready=True,
                  guide_and_finish_delivered=True, offline_and_return_to_portal=True,
                  live_exit_review_and_fallback=True, explicit_same_class_retry=True, automatic_expiry=True,
                  legacy_and_portable_layouts=True, screenshots=images)
    (evidence / "retry.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified native retry, stale timeout isolation, offline return, exit review, pause, resume and expiry.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--evidence", type=Path, required=True)
    check(parser.parse_args().evidence.resolve())
