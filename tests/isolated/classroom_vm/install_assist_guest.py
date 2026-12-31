"""Guest-only exercise embedded in the offline lesson. No classes or host programs are involved."""
from pathlib import Path
import json
import os
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ASSIST = Path.home() / "Autograde-Install-Assist.pyz"
NPM = """#!/bin/sh
set -eu
if [ "$#" = 2 ] && [ "$1" = run ] && [ "$2" = build ]; then
    mkdir -p .next
    printf '%s\\n' incomplete > .next/partial.txt
    printf '%s\\n' 'Creating an optimized production build ...' >&2
    printf '%s\\n' 'Next.js build worker exited with code: null and signal: SIGSEGV' >&2
    printf '%s\\n' 'QA_PRIVATE_MOCK' >&2
    exit 1
fi
exec @NPM@ "$@"
"""


def retry_build(edition, folder, setup, root, profile, temp):
    assert __debug__ and sys.platform == "linux" and os.uname().machine == "aarch64"
    assert os.getuid() == os.geteuid() == 1000 and Path.home() == Path.cwd() == Path("/home/ubuntu")
    assert set(os.listdir("/sys/class/net")) == {"lo"} and not root.exists()
    assert Path("/dev/vdb").is_block_device() and Path("/dev/vdc").is_block_device()
    config = profile.read_bytes()

    def assist(action, code, *, failure=False, env=None):
        result = subprocess.run(
            [sys.executable, "-ISB", ASSIST, action, "--kit", folder, "--directory", setup, "--json"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=900, env=env)
        assert b"QA_PRIVATE_MOCK" not in result.stdout + result.stderr
        assert b"Traceback" not in result.stdout + result.stderr
        reply = json.loads(result.stdout)
        if reply.get("code") != code or result.returncode != int(failure):
            tag = str(reply.get("code", "empty"))
            print("ASSIST-STOP", action, tag if tag.isascii() and tag.isidentifier() else "unknown", flush=True)
        assert result.returncode == int(failure) and reply["ok"] is (not failure)
        assert reply["action"] == action and reply["code"] == code
        assert profile.read_bytes() == config and not list(temp.iterdir())
        return reply

    # Exercise real npm ci, Python packages, Docker prerequisites and the vendor patch.
    # Only the run-build invocation emits a controlled failure. No signal is actually raised.
    npm = shutil.which("npm")
    assert npm and Path(npm).is_absolute()
    with TemporaryDirectory(dir="/tmp", prefix="qa-npm-") as fixture:
        wrapper = Path(fixture) / "npm"
        wrapper.write_text(NPM.replace("@NPM@", shlex.quote(npm)), encoding="ascii")
        wrapper.chmod(0o700)
        env = dict(os.environ, PATH=fixture + os.pathsep + os.environ["PATH"])
        failed = assist("install", "web_signal", failure=True, env=env)
    assert failed["stage"] == "web_build" and shutil.which("npm") == npm
    marker = root / "source/web/.next/partial.txt"
    state = root / "installation.json"
    record = state.read_bytes()
    assert json.loads(record)["status"] == "failed" and marker.read_bytes() == b"incomplete\n"
    print("AG-BUILD-INTERRUPTED", edition, flush=True)

    deployment = (root / "deployment.json").read_bytes()
    pilot = root / "pilot.csv"
    initial = pilot.read_bytes()
    changed = initial + b"\n"
    pilot.write_bytes(changed)
    denied = assist("retry", "generated_changed", failure=True)
    assert pilot.read_bytes() == changed and state.read_bytes() == record
    assert marker.read_bytes() == b"incomplete\n" and (root / "deployment.json").read_bytes() == deployment
    print("AG-EDIT-PROTECTED", edition, flush=True)

    # The only edit belongs to this fixture. Never restore an instructor's file automatically.
    pilot.write_bytes(initial)
    checked = assist("inspect", "retry_available")
    assert pilot.read_bytes() == initial and state.read_bytes() == record and marker.read_bytes() == b"incomplete\n"
    print("AG-RETRY-CHECKED", edition, flush=True)
    completed = assist("retry", "installed")
    assert not os.path.lexists(marker) and pilot.read_bytes() == initial
    assert (root / "deployment.json").read_bytes() == deployment
    assert json.loads(state.read_bytes())["status"] == "installed"
    print("AG-RETRY-INSTALLED", edition, flush=True)
    return dict(simulated_build_failure=True, failure_stage=failed["stage"], diagnosis=failed["code"],
                edit_refusal=denied["code"], inspect=checked["code"], explicit_retry=completed["code"],
                generated_config_preserved=True, partial_build_removed=True, diagnostic_canary_absent=True)
