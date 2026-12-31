#!/bin/bash
# Usage: bash prepare.sh /path/to/node-v26.15.1-linux-arm64.tar.gz [PRIVATE_OUTPUT_PARENT]
# Only the Ubuntu package build needs network access. Do not boot the VM here.
# The sole stdout line on success names a private, fresh VM directory.
set -euo pipefail
umask 077

fail() {
    printf 'prepare: %s\n' "$1" >&2
    exit 1
}

[[ ( $# == 1 || $# == 2 ) && "$(uname -s)" == Darwin && "$(uname -m)" == arm64 && $UID != 0 && $EUID == "$UID" ]] ||
    fail 'Run as a regular user on Apple Silicon: bash prepare.sh /path/to/node-v26.15.1-linux-arm64.tar.gz [PRIVATE_OUTPUT_PARENT]'
[[ -f "$1" && ! -L "$1" ]] || fail 'Expected a regular Node.js Linux ARM64 tarball.'
node_pin=445cbe20f8dd106dabd470c81bcb0f7758684dac81dc2b68dffcb8af6de927b5
tools=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
entitlements="$tools/../bicycle_vm/boot.entitlements"
[[ -f "$entitlements" && ! -L "$entitlements" ]] || fail 'Missing VM boot entitlements.'
for input in assemble ag-init ag-trial boot.swift; do
    [[ -f "$tools/$input" && ! -L "$tools/$input" ]] || fail "Expected a regular file: $input"
done
[[ "$tools" != *:* ]] || fail 'Docker bind paths cannot contain a colon.'

base=/private/tmp
if [[ $# == 2 ]]; then
    [[ -d "$2" && -O "$2" && ! -L "$2" && -w "$2" && "$2" != *:* &&
       "$2" != *[[:cntrl:]]* && "$(cd -P -- "$2" && pwd -P)" == "$2" ]] ||
        fail 'Expected an absolute, user-owned VM output directory without aliases.'
    base=$2
fi
sandbox=$(mktemp -d "$base/autograde-classroom.XXXXXX")
printf 'Private QA sandbox: %s\n' "$sandbox" >&2
token=${sandbox##*.}
builder=
image=

# Match the entire ID and unique build label. Never remove a tagged image,
# a parent image, an unrelated container or any user-supplied input.
cleanup() {
    local status=$? match
    trap - EXIT HUP INT TERM
    rm -f "$sandbox/node.tgz" || status=1
    if (( status != 0 )); then rmdir "$sandbox" 2>/dev/null || :; fi
    if [[ -n "$builder" ]]; then
        if ! match=$(engine container inspect --format '{{.Id}} {{index .Config.Labels "autograde.qa"}}' "$builder") ||
           [[ "$match" != "$builder $token" ]] || ! engine container rm -f "$builder" >/dev/null; then
            printf 'Check QA builder cleanup for %s\n' "$builder" >&2
            status=1
        fi
    fi
    if [[ -n "$image" ]]; then
        if ! match=$(engine image inspect --format '{{.Id}} {{index .Config.Labels "autograde.qa"}}{{range .RepoTags}} tagged{{end}}' "$image") ||
           [[ "$match" != "$image $token" ]] || ! engine image rm --no-prune "$image" >/dev/null; then
            printf 'Check QA image cleanup for %s\n' "$image" >&2
            status=1
        fi
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

# Verify the private copy used by the builder, never fetch Node or mount the
# caller's source path or its surrounding directory.
cat <"$1" >"$sandbox/node.tgz"
(cd "$sandbox" && printf '%s  node.tgz\n' "$node_pin" | /usr/bin/shasum -a 256 -c - >&2) ||
    fail 'Expected the Node.js 26.15.1 Linux ARM64 tar.gz archive.'
chmod 400 "$sandbox/node.tgz"

# Resolve the selected context once and pin every daemon request, including
# cleanup. Do not change the user's current context or consult a remote host.
endpoint=${DOCKER_HOST:-}
if [[ -n ${DOCKER_CONTEXT:-} || -z "$endpoint" ]]; then
    endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
fi
[[ "$endpoint" == unix:///* && "$endpoint" != *[[:cntrl:]?#]* && -S "${endpoint#unix://}" ]] ||
    fail 'Select a local Docker Unix socket.'
unset DOCKER_CONTEXT DOCKER_HOST
engine() { docker --host "$endpoint" "$@"; }
case "$(engine info --format '{{.OSType}}/{{.Architecture}}')" in
    linux/arm64|linux/aarch64) ;;
    *) fail 'Expected a local Linux ARM64 engine.' ;;
esac
ubuntu=ubuntu@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2
[[ "$(engine image inspect --format '{{.Os}}/{{.Architecture}}' "$ubuntu")" == linux/arm64 ]] ||
    fail 'The pinned Ubuntu ARM64 image must already be present locally.'

created=$(engine create --pull=never --label "autograde.qa=$token" "$ubuntu" /bin/sh -ec '
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -o Acquire::Retries=2
    apt-get install --no-install-recommends -y linux-image-virtual initramfs-tools cpio zstd docker.io iproute2 \
        git python3.12-venv nginx openssl ca-certificates unzip libatomic1 e2fsprogs
    apt-get clean
    ls -l /boot
    test "$(id -u ubuntu)" = 1000
    docker --version
    dockerd --version
    python3.12 --version
    command -v mke2fs
')
[[ "$created" =~ ^[0-9a-f]{64}$ ]] || fail 'Expected a complete builder container ID.'
builder=$created
engine start -a "$builder" >&2
[[ "$(engine container inspect --format '{{.State.Status}} {{.State.ExitCode}}' "$builder")" == 'exited 0' ]] ||
    fail 'Ubuntu package installation did not finish successfully.'
committed=$(engine commit --change "LABEL autograde.qa=$token" "$builder")
[[ "$committed" =~ ^sha256:[0-9a-f]{64}$ ]] || fail 'Expected a complete committed image ID.'
image=$committed
engine export "$builder" |
    engine run --rm --pull=never --network none -i --label "autograde.qa=$token" \
        -v "$tools:/helpers:ro" -v "$sandbox/node.tgz:/inputs/node.tgz:ro" \
        "$image" /bin/bash /helpers/assemble |
    /usr/bin/tar -C "$sandbox" -xf -
for file in Image initrd root.img; do
    [[ -f "$sandbox/$file" && -s "$sandbox/$file" && ! -L "$sandbox/$file" ]] ||
        fail "Incomplete guest file: $file"
done
/usr/bin/xcrun swiftc -swift-version 5 -warnings-as-errors -target arm64-apple-macosx15.0 -O \
    "$tools/boot.swift" -o "$sandbox/boot"
/usr/bin/codesign -f -s - --entitlements "$entitlements" "$sandbox/boot"
/usr/bin/codesign --verify --strict "$sandbox/boot"
printf '%s\n' "$sandbox"
