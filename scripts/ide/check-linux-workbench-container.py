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
printf '%s  /test.tar.gz\\n' "$2" | sha256sum --check -
tar -xzf /test.tar.gz --no-same-owner
dir="$HOME/$1"
echo "$PRETTY_NAME"
exec dbus-run-session -- xvfb-run -a -s '-screen 0 1440x900x24 -nolisten tcp' \
  timeout 150s "$dir/runtime/bin/node" /check.mjs "$dir"
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--qa-namespace-profile", type=Path)
    args = parser.parse_args()
    archive = args.archive.resolve(strict=True)
    match = re.fullmatch(r"Autograde-IDE-(\d+\.\d+\.\d+)-linux-x64\.tar\.gz", archive.name)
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
    checker = Path(__file__).with_name("check-linux-workbench.mjs").resolve(strict=True)
    if any("," in str(file) for file in (archive, checker)):
        parser.error("Use paths without commas for Docker bind mounts")
    result = subprocess.run([
        "docker", "run", "--pull=never", "--rm", "--init", "--platform=linux/amd64",
        "--network=none", "--user=1000:1000", "--security-opt=no-new-privileges", *flags,
        "--memory=4g", "--shm-size=512m", "--pids-limit=512",
        "--mount", f"type=bind,src={archive},dst=/test.tar.gz,ro",
        "--mount", f"type=bind,src={checker},dst=/check.mjs,ro",
        "--entrypoint=/bin/sh", args.image, "-ec", PROBE, "check", archive.name.removesuffix(".tar.gz"),
        args.sha256], check=True, text=True, stdout=subprocess.PIPE)
    events = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    if ([e["event"] for e in events] != ["workbench-ready", "session-cleaned"]
            or events[0]["version"] != match[1] or events[0]["gui"] != "x11"
            or events[0]["sandbox"] not in {"user-namespace", "setuid-helper"}):
        raise SystemExit("Unverified workbench startup or session cleanup")
    print(result.stdout, end="")


if __name__ == "__main__":
    main()
