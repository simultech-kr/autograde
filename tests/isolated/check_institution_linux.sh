#!/bin/bash
# Opt-in Ubuntu ARM64 rehearsal. Invoke via check_institution_receiving.py --linux.
# Only the empty APT fixture uses networking. No bind mounts, host credentials,
# Docker socket in either container, or persistent images. Allow ~1.5 GiB RAM.
set -euo pipefail
umask 077
fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ $# == 3 && $UID != 0 && $UID == "$EUID" ]] ||
    fail 'Expected an independent verifier.pyz, signed test directory and disposable fingerprint (no sudo).'
[[ "$1" == /*/Autograde-Receive.pyz && -f "$1" && ! -L "$1" &&
   "$2" == /* && -d "$2" && ! -L "$2" && "$3" =~ ^SHA256:[A-Za-z0-9+/]{43}$ ]] ||
    fail 'Use absolute paths from the disposable institution trial.'
source_dir=$(cd -P -- "$2" && pwd -P)
[[ "$source_dir" == "$2" && -d "$source_dir/artifacts" && ! -L "$source_dir/artifacts" ]] ||
    fail 'Expected the synthetic delivery without links.'
files=(delivery.json delivery.json.sig publisher.pub
    artifacts/Autograde-Portal-{Evidence,Inventory,Verify}-R10.49.50.zip
    artifacts/Autograde-Portal-R10.49.50-Operator.zip artifacts/Autograde-Ubuntu-Field-R10.49.50.zip
    artifacts/SHA256SUMS artifacts/START.html)
for name in "${files[@]}"; do
    [[ -f "$source_dir/$name" && ! -L "$source_dir/$name" ]] || fail 'Expected all evaluation files.'
done

endpoint=${DOCKER_HOST:-}
if [[ -n ${DOCKER_CONTEXT:-} || -z "$endpoint" ]]; then
    endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
fi
[[ "$endpoint" == unix:///* && "$endpoint" != *[[:cntrl:]?#]* && -S "${endpoint#unix://}" ]] ||
    fail 'Select a local Docker Unix socket.'
unset DOCKER_CONTEXT DOCKER_HOST DOCKER_TLS_VERIFY DOCKER_CERT_PATH
engine() { docker --host "$endpoint" "$@"; }
base=ubuntu@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2
[[ "$(engine image inspect --platform linux/arm64 --format '{{.Os}}/{{.Architecture}}' "$base")" == linux/arm64 ]] ||
    fail 'The pinned Ubuntu 24.04 ARM64 image must already be available locally.'
token=$(od -An -N16 -tx1 /dev/urandom | tr -d '[:space:]')
[[ "$token" =~ ^[0-9a-f]{32}$ ]] || fail 'Cannot label trial.'
builder= image= trial=
cleanup() {
    local status=$? id match
    trap - EXIT HUP INT TERM
    for id in "$trial" "$builder"; do
        [[ -n "$id" ]] || continue
        if ! match=$(engine container inspect --format '{{.Id}} {{index .Config.Labels "autograde.qa"}}' "$id") ||
           [[ "$match" != "$id $token" ]] || ! engine container rm -f "$id" >/dev/null; then
            printf 'Check trial container %s\n' "$id" >&2
            status=1
        fi
    done
    if [[ -n "$image" ]]; then
        if ! match=$(engine image inspect --format '{{.Id}} {{index .Config.Labels "autograde.qa"}}{{range .RepoTags}} tagged{{end}}' "$image") ||
           [[ "$match" != "$image $token" ]] || ! engine image rm --no-prune "$image" >/dev/null; then
            printf 'Check temporary image %s\n' "$image" >&2
            status=1
        fi
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

opts=(--platform linux/arm64 --pull=never --label "autograde.qa=$token" --security-opt no-new-privileges)
id=$(engine create "${opts[@]}" "$base" /bin/bash -ec '
    export DEBIAN_FRONTEND=noninteractive
    printf "Types: deb\nURIs: http://ports.ubuntu.com/ubuntu-ports/\nSuites: noble noble-updates noble-security\nComponents: main\nSigned-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n" >/tmp/trial.sources
    options=(-o Dir::Etc::sourcelist=/tmp/trial.sources -o Dir::Etc::sourceparts=-
        -o Acquire::Retries=1 -o Acquire::http::Timeout=15 -o Acquire::AllowInsecureRepositories=false
        -o APT::Get::AllowUnauthenticated=false -o APT::Update::Error-Mode=any)
    apt-get "${options[@]}" update -qq
    apt-get "${options[@]}" install -qq --no-install-recommends -y python3.12 openssh-client >/dev/null
    apt-get clean
    rm -rf /var/lib/apt/lists/* /tmp/trial.sources
    test "$(id -u ubuntu)" = 1000
    test -x /usr/bin/ssh-keygen
    dpkg-query -W python3.12 openssh-client
')
[[ "$id" =~ ^[0-9a-f]{64}$ ]] || fail 'Could not create the empty APT fixture.'
builder=$id
engine start -a "$builder" >&2
[[ "$(engine container inspect --format '{{.State.Status}} {{.State.ExitCode}} {{len .Mounts}}' "$builder")" == 'exited 0 0' ]] ||
    fail 'Installing the signed Ubuntu dependencies failed.'
id=$(engine commit --change "LABEL autograde.qa=$token" "$builder")
[[ "$id" =~ ^sha256:[0-9a-f]{64}$ ]] || fail 'Expected an ephemeral Linux fixture.'
image=$id

# Feed only the named files over stdin. No directories, release keys or other
# host data are mounted. The signed files and verified copy live only in RAM.
program=$(cat <<'PY'
from hashlib import file_digest, sha256
import json, os, platform, shutil, subprocess, sys
from pathlib import Path
assert os.getuid() == 1000 and sys.version_info[:2] == (3, 12)
# LinuxKit can pre-create down-only tunnel devices even with --network none.
assert len(Path("/proc/net/route").read_text().splitlines()) == 1
assert not any(int(item.read_text(), 16) & 1 for item in Path("/sys/class/net").glob("*/flags")
               if item.parent.name != "lo")
raw = Path("delivery.json").read_bytes()
pin = sys.argv[1]
def invoke(*args, fail=False):
    cp = subprocess.run([sys.executable, "-ISB", "../Autograde-Receive.pyz",
                         "--received", str(Path.cwd()), "--fingerprint", pin, *args],
                        capture_output=True, timeout=30)
    if cp.returncode != int(fail):
        sys.exit("Unexpected verifier result: " + cp.stderr.decode()[:240])
output = Path.cwd().parent / "copy"
invoke("--check")
invoke("--output", output)
invoke("--output", output, fail=True)
receipt = json.loads((output / "receipt.json").read_bytes())
assert receipt["signature_verified"] and not receipt["production_approved"] and not receipt["receipt_signed"]
assert receipt["signer_fingerprint"] == pin and receipt["manifest_sha256"] == sha256(raw).hexdigest()
entries = json.loads(raw)["artifacts"]
assert len(entries) == 7 and receipt["artifacts"] == [
    {key: value for key, value in row.items() if key != "chunks"} for row in entries]
for row in entries:
    dest = output / "artifacts" / row["name"]
    assert not dest.samefile(Path("artifacts") / row["name"]) and not dest.stat().st_mode & 0o077
    with dest.open("rb") as stream:
        assert file_digest(stream, "sha256").hexdigest() == row["sha256"]
with open("artifacts/Autograde-Ubuntu-Field-R10.49.50.zip", "r+b") as stream:
    stream.seek(-1, 2)
    byte = stream.read(1)
    stream.seek(-1, 2)
    stream.write(bytes([byte[0] ^ 1]))
# Release the previous verified copy from tmpfs before testing partial writes.
shutil.rmtree(output)
invoke("--output", output, fail=True)
assert not output.exists() and not list(output.parent.glob(".ag-receive-*"))
versions = dict(row.split() for row in subprocess.check_output(
    ["dpkg-query", "-W", "openssh-client", "python3.12"], text=True).splitlines())
print(json.dumps(dict(ubuntu=platform.freedesktop_os_release()["VERSION_ID"], arch=platform.machine(),
    packages=versions, cli_sha256=sha256(Path("../Autograde-Receive.pyz").read_bytes()).hexdigest(),
    python=platform.python_version(), network=False, signature_verified=True, copied_files=len(entries),
    manifest_sha256=receipt["manifest_sha256"], existing_output_rejected=True, changed_zip_rejected=True,
    ephemeral_key=True, production_approved=False), sort_keys=True))
PY
)
id=$(engine create "${opts[@]}" --network none --cap-drop ALL --read-only --user 1000:1000 \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=1350m,mode=1777 --memory 1792m --pids-limit 64 \
    --env HOME=/tmp --env LANG=C.UTF-8 -i "$image" /bin/bash -ec '
        umask 077
        mkdir -m 700 /tmp/received
        cd /tmp/received
        tar --no-same-owner --no-same-permissions -xf -
        mv Autograde-Receive.pyz ..
        exec /usr/bin/python3.12 -ISB -c "$1" "$2"
    ' offline "$program" "$3")
[[ "$id" =~ ^[0-9a-f]{64}$ ]] || fail 'Could not create the offline trial.'
trial=$id
[[ "$(engine container inspect --format '{{.HostConfig.NetworkMode}} {{.Config.User}} {{.HostConfig.ReadonlyRootfs}} {{len .Mounts}}' "$trial")" == 'none 1000:1000 true 0' ]] ||
    fail 'Unexpected guest isolation.'
COPYFILE_DISABLE=1 tar --format=ustar --no-xattrs --numeric-owner -cf - -C "${1%/*}" Autograde-Receive.pyz \
    -C "$source_dir" "${files[@]}" | engine start -ai "$trial"
[[ "$(engine container inspect --format '{{.State.Status}} {{.State.ExitCode}}' "$trial")" == 'exited 0' ]] ||
    fail 'Ubuntu institution rehearsal failed.'
