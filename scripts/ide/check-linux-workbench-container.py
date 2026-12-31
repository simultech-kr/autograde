"""Smoke-test an approved amd64 IDE tarball on an isolated Ubuntu X11 desktop.

Use a local Ubuntu 24.04 amd64 image including Electron runtime libraries,
libatomic1, dbus-x11, xvfb, xauth and fonts-dejavu-core. Pass its immutable
Docker image ID and a trusted archive digest. The default container policy may
deny unprivileged user namespaces; in that case the test fails closed.

Optional --qa-namespace-profile takes a locally reviewed Docker seccomp profile
for this disposable test only. The accepted profile is the Moby default (SHA256
3320527d4568265ac97a077609b1bfd4cfd0d789eeb9239b7e094b1526675406) with the
Playwright 1.56.1 'Allow create user namespaces' rule appended, serialized via
Python json.dumps. Never change the Docker daemon or the classroom PC policy.

Add --rotation to open two synthetic student sessions sequentially in the
same disposable container. This checks the actual integrated Bash terminal,
session-local files, late history writes, cleanup and explicit export retention.
It requires the session-specific home directory launcher and a Bash shell.
Use --rotation --interrupt-first to interrupt only the first editor. This also
exercises the packaged extension's local student binding and duplicate-launch
guard. It does not log in to a server or use a real student's credentials.
With --rotation --wsl-payload the real WSL session code runs in Ubuntu X11,
with only its display metadata supplied by the harness. This never attests WSLg.

Build check-linux-workbench.Dockerfile as described there, then run:
  python3.12 scripts/ide/check-linux-workbench-container.py ARCHIVE.tar.gz \
    --image "$(cat /tmp/autograde-x11.id)" --sha256 TRUSTED_ARCHIVE_SHA256

To reproduce the tested container-only profile from locally reviewed copies of
moby/profiles seccomp/default.json and microsoft/playwright v1.56.1
utils/docker/seccomp_profile.json, use the following Python statements and
pass the output path explicitly to --qa-namespace-profile:
  import json, pathlib
  obj = json.loads(pathlib.Path('default.json').read_bytes())
  rules = json.loads(pathlib.Path('seccomp_profile.json').read_bytes())['syscalls']
  obj['syscalls'].append(next(r for r in rules if r.get('comment') == 'Allow create user namespaces'))
  with open('x11-qa.json', 'x') as output:
      output.write(json.dumps(obj))
"""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

QA_PROFILE = "c4d19653bc03add5a4ad1943032a551d0f35c3aab86228a071e9f7a8afa15f30"
PROBE = """
set -eu
. /etc/os-release
test "$ID" = ubuntu
test "$(uname -m)" = x86_64
export HOME="$(mktemp -d)"
export XDG_RUNTIME_DIR="$(mktemp -d)"
cd "$HOME"
cat > test.tar.gz
printf '%s  test.tar.gz\\n' "$2" | sha256sum --check -
tar -xzf test.tar.gz --no-same-owner
rm test.tar.gz
dir="$HOME/$1"
echo "$PRETTY_NAME"
# Use the disposable container's private runtime directory for Xauthority.
# xvfb-run's own temporary directory can race xauth cleanup on Ubuntu.
auth="$(mktemp "$XDG_RUNTIME_DIR/qa.XXXXXX")"
deadline="$3"
shift 3
exec dbus-run-session -- xvfb-run -a -f "$auth" -s '-screen 0 1440x900x24 -nolisten tcp' \
  timeout "$deadline" "$dir/runtime/bin/node" /check.mjs "$dir" "$@"
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--qa-namespace-profile", type=Path)
    parser.add_argument("--rotation", action="store_true", help="Verify two users on the same isolated Ubuntu seat")
    parser.add_argument("--interrupt-first", action="store_true", help="Interrupt the first editor during --rotation")
    parser.add_argument("--wsl-payload", action="store_true", help="Exercise WSL Linux payload sessions on Ubuntu X11 only")
    args = parser.parse_args()
    if args.interrupt_first and not args.rotation:
        parser.error("--interrupt-first requires --rotation")
    archive = args.archive.resolve(strict=True)
    if args.wsl_payload and not args.rotation:
        parser.error("--wsl-payload requires --rotation")
    pattern = (r"Autograde-WSL2-(\d+\.\d+\.\d+)-x64\.tar\.gz" if args.wsl_payload else
               r"Autograde-IDE-(\d+\.\d+\.\d+)-linux-x64\.tar\.gz")
    match = re.fullmatch(pattern, archive.name)
    if not match or not re.fullmatch(r"sha256:[a-f0-9]{64}", args.image):
        parser.error("Expected a versioned Linux x64 archive and local sha256:... image ID")
    with archive.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != args.sha256:
            parser.error("Unexpected archive SHA256")
    flags = []
    if args.qa_namespace_profile:
        profile = args.qa_namespace_profile.resolve(strict=True)
        if hashlib.sha256(profile.read_bytes()).hexdigest() != QA_PROFILE:
            parser.error("Unexpected namespace test profile")
        flags = ["--security-opt", f"seccomp={profile}"]
    script = "check-linux-shared-rotation.mjs" if args.rotation else "check-linux-workbench.mjs"
    checker = Path(__file__).with_name(script).resolve(strict=True)
    if any("," in str(file) for file in (archive, checker)):
        parser.error("Use paths without commas for Docker bind mounts")
    folder = "autograde-wsl-" + match[1] if args.wsl_payload else archive.name.removesuffix(".tar.gz")
    command = [
        "docker", "run", "--pull=never", "--rm", "--init", "--platform=linux/amd64",
        "--network=none", "--user=1000:1000", "--security-opt=no-new-privileges", *flags,
        "--memory=4g", "--shm-size=512m", "--pids-limit=512",
        "-i",
        "--mount", f"type=bind,src={checker},dst=/check.mjs,ro",
        "--entrypoint=/bin/sh", args.image, "-ec", PROBE, "check", folder,
        args.sha256, "320s" if args.rotation else "150s", *(["--wsl-payload"] if args.wsl_payload else []),
        *(["--interrupt-first"] if args.interrupt_first else [])]
    # Avoid leaving large bind mounts open in the desktop VM after the test.
    with archive.open("rb") as src:
        result = subprocess.run(command, stdin=src, check=False, text=True, stdout=subprocess.PIPE)
    if result.returncode:
        # xvfb-run merges the test's stderr into stdout. Report the actual stage
        # without echoing Docker arguments or the host's absolute mount paths.
        stage = re.search(r"^Error: Not ready: ([A-Za-z -]{1,80})$", result.stdout, re.MULTILINE)
        errors = re.findall(r"^  code: '([a-zA-Z0-9_]+)'", result.stdout, re.MULTILINE)
        reason = f"not ready ({stage[1]})" if stage else (errors[-1] if errors else "container or workbench exited")
        raise SystemExit(f"Ubuntu IDE check failed ({result.returncode}): {reason}")
    events = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    expected = (["seat-ready", "session-cleaned"] * 2 + ["rotation-verified"] if args.rotation
                else ["workbench-ready", "session-cleaned"])
    if ([e["event"] for e in events] != expected
            or any(e["version"] != match[1] or e["gui"] != "x11"
                   or e["sandbox"] not in {"user-namespace", "setuid-helper"}
                   for e in events if e["event"].endswith("-ready"))):
        raise SystemExit("Unverified workbench startup or session cleanup")
    receipt = {"event": "rotation-verified", "seats": 2, "lateHistoryWrite": "rejected", "outsideFile": "preserved"}
    if args.wsl_payload:
        receipt.update(payload="wsl2", display="ubuntu-x11", wslg=False)
    if args.interrupt_first:
        receipt.update(firstEditorExit="SIGKILL", localStudentBindings=2, staleBinding="rejected",
                       concurrentLaunch="blocked")
    if args.rotation and ([e["seat"] for e in events[:4]] != [1, 1, 2, 2]
                          or any(e["terminal"] is not True for e in events[:4:2])
                          or events[-1] != receipt):
        raise SystemExit("Unverified seat turnover")
    if args.wsl_payload:
        print(json.dumps(dict(event="archive-verified", sha256=args.sha256, image=args.image)))
    print(result.stdout, end="")


if __name__ == "__main__":
    main()
