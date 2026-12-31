#!/bin/bash
# Build a disposable Linux ARM64 guest. Only its Ubuntu package build needs
# network access. The VM itself has no network adapter and is not started here.
set -euo pipefail
umask 077

fail() {
    printf 'prepare: %s\n' "$1" >&2
    exit 1
}

[[ $# == 0 && "$(uname -s)" == Darwin && "$(uname -m)" == arm64 && $UID != 0 && $EUID == "$UID" ]] ||
    fail 'Run with bash as a regular user on Apple Silicon, without arguments.'
tools=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
for input in assemble ag-init boot.swift boot.entitlements; do
    [[ -f "$tools/$input" && ! -L "$tools/$input" ]] || fail "Expected a regular file: $input"
done
[[ "$tools" != *:* ]] || fail 'Docker bind paths cannot contain a colon.'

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

sandbox=$(mktemp -d /private/tmp/ag74.XXXXXX)
printf 'Private QA sandbox: %s\n' "$sandbox" >&2
mkdir -m 700 "$sandbox"/{home,shared,unshared,vm}
token=${sandbox##*.}
builder=
image=

# Match the entire ID and unique build label. Never remove a tagged image,
# a parent image, an unrelated container or any file in the sandbox.
cleanup() {
    local status=$? match
    trap - EXIT HUP INT TERM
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

created=$(engine create --pull=never --label "autograde.qa=$token" "$ubuntu" /bin/sh -ec '
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -o Acquire::Retries=2
    apt-get install --no-install-recommends -y linux-image-virtual initramfs-tools cpio zstd docker.io iproute2 socat python3.12-minimal e2fsprogs
    apt-get clean
    ls -l /boot
    command -v socat
    dockerd --version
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
        -v "$tools:/qa:ro" "$image" /bin/bash /qa/assemble "$sandbox/shared" |
    /usr/bin/tar -C "$sandbox/vm" -xf -
for file in Image initrd root.img; do
    [[ -f "$sandbox/vm/$file" && -s "$sandbox/vm/$file" && ! -L "$sandbox/vm/$file" ]] ||
        fail "Incomplete guest file: $file"
done
/usr/bin/xcrun swiftc -swift-version 5 -warnings-as-errors -target arm64-apple-macosx15.0 -O \
    "$tools/boot.swift" -o "$sandbox/vm/boot"
/usr/bin/codesign -f -s - --entitlements "$tools/boot.entitlements" "$sandbox/vm/boot"
printf 'Start the isolated guest with: cd %s/vm && ./boot\n' "$sandbox" >&2
printf '%s\n' "$sandbox"
