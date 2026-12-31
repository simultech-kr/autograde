#!/bin/bash
# Opt-in. Run from a regular account with a local Docker engine and ~2 GiB free.
# bash check-x86.sh ROOM_ZIP TRUSTED_SHA256 [CPYTHON312_TAR]
# With the same reviewed runtime as check_quiz_amd64.py the entire test runs
# offline in a single container. Omit that argument to provision Python via apt
# in a separate fixture. The classroom ZIP always goes to a non-root offline guest.
set -euo pipefail
umask 077
fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ ( $# == 2 || $# == 3 ) && "$UID" != 0 && "$UID" == "$EUID" && "$2" =~ ^[a-f0-9]{64}$ ]] ||
    fail 'Usage: bash check-x86.sh ROOM_ZIP TRUSTED_SHA256 [CPYTHON312_TAR] (no sudo)'
[[ -f "$1" && ! -L "$1" ]] || fail 'Expected a regular ZIP file.'
if command -v sha256sum >/dev/null; then
    checksum=(sha256sum)
else
    checksum=(shasum -a 256)
fi
actual=$("${checksum[@]}" < "$1")
[[ ${actual%% *} == "$2" ]] || fail 'Classroom ZIP SHA-256 mismatch.'
if [[ $# == 3 ]]; then
    runtime_sha=ebd68c3fa29faceabb9f41d0b9d2553f40313ed82eac2a82acf70f3e0e4d32f4
    [[ -f "$3" && ! -L "$3" ]] || fail 'Expected a regular CPython tar.'
    actual=$("${checksum[@]}" < "$3")
    [[ ${actual%% *} == "$runtime_sha" ]] || fail 'CPython tar SHA-256 mismatch.'
fi
tools=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
[[ -f "$tools/x86-room.py" && ! -L "$tools/x86-room.py" ]] || fail 'Missing QA entry point.'
program=$(cat "$tools/x86-room.py")

endpoint=${DOCKER_HOST:-}
if [[ -n ${DOCKER_CONTEXT:-} || -z "$endpoint" ]]; then
    endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
fi
[[ "$endpoint" == unix:///* && "$endpoint" != *[[:cntrl:]?#]* && -S "${endpoint#unix://}" ]] ||
    fail 'Select a local Docker Unix socket.'
unset DOCKER_CONTEXT DOCKER_HOST DOCKER_TLS_VERIFY DOCKER_CERT_PATH
engine() { docker --host "$endpoint" "$@"; }
ubuntu=ubuntu@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2
[[ "$(engine image inspect --platform linux/amd64 --format '{{.Os}}/{{.Architecture}}' "$ubuntu")" == linux/amd64 ]] ||
    fail 'This check requires the pinned Ubuntu 24.04 amd64 image locally. Nothing was pulled.'
token=$(od -An -N16 -tx1 /dev/urandom | tr -d '[:space:]')
[[ "$token" =~ ^[0-9a-f]{32}$ ]] || fail 'Could not create a private QA label.'
builder=
image=
trial=
cleanup() {
    local status=$? id match
    trap - EXIT HUP INT TERM
    for id in "$trial" "$builder"; do
        [[ -n "$id" ]] || continue
        if ! match=$(engine container inspect --format '{{.Id}} {{index .Config.Labels "autograde.qa"}}' "$id") ||
           [[ "$match" != "$id $token" ]] || ! engine container rm -f "$id" >/dev/null; then
            printf 'Check cleanup of QA container %s\n' "$id" >&2
            status=1
        fi
    done
    if [[ -n "$image" ]]; then
        if ! match=$(engine image inspect --format '{{.Id}} {{index .Config.Labels "autograde.qa"}}{{range .RepoTags}} tagged{{end}}' "$image") ||
           [[ "$match" != "$image $token" ]] || ! engine image rm --no-prune "$image" >/dev/null; then
            printf 'Check cleanup of QA image %s\n' "$image" >&2
            status=1
        fi
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

opts=(--platform linux/amd64 --pull=never --label "autograde.qa=$token")
if [[ $# == 3 ]]; then
    # Read exactly the first file from stdin. The guest verifies both hashes
    # again before extracting anything, even if a host file changed mid-copy.
    launch=(--entrypoint /bin/bash "$ubuntu" -ec '
        umask 077
        mkdir tools
        dd iflag=fullblock,count_bytes bs=1M count="$1" of=runtime.tar status=none
        printf "%s  runtime.tar\n" "$2" | sha256sum --check --quiet
        tar xf runtime.tar -C tools
        export PATH="$PWD/tools/bin:/usr/bin:/bin"
        exec python3.12 -ISBu -c "$3" "$4"
    ' offline "$(wc -c < "$3" | tr -d "[:space:]")" "$runtime_sha" "$program" "$2")
else
    created=$(engine create "${opts[@]}" "$ubuntu" /bin/sh -ec '
        test "$(id -u ubuntu)" = 1000
        if ! command -v python3.12 >/dev/null; then
            export DEBIAN_FRONTEND=noninteractive
            apt-get update -o Acquire::Retries=2
            apt-get install -o Acquire::Retries=2 --no-install-recommends -y python3.12
            apt-get clean
        fi
        dpkg-query -W python3.12
    ')
    [[ "$created" =~ ^[a-f0-9]{64}$ ]] || fail 'Expected a complete builder container ID.'
    builder=$created
    engine start -a "$builder" >&2
    [[ "$(engine container inspect --format '{{.State.Status}} {{.State.ExitCode}}' "$builder")" == 'exited 0' ]] ||
        fail 'Could not prepare the QA fixture.'
    created=$(engine commit --change "LABEL autograde.qa=$token" "$builder")
    [[ "$created" =~ ^sha256:[a-f0-9]{64}$ ]] || fail 'Expected a complete QA image ID.'
    image=$created
    launch=(--entrypoint /usr/bin/python3.12 "$image" -ISBu -c "$program" "$2")
fi

# No bind mounts, volumes, Docker socket, network or elevated privileges in the test.
created=$(engine create "${opts[@]}" --network none --cap-drop ALL --security-opt no-new-privileges \
    -i --user 1000:1000 --workdir /home/ubuntu --env HOME=/home/ubuntu --env LANG=C.UTF-8 \
    "${launch[@]}")
[[ "$created" =~ ^[a-f0-9]{64}$ ]] || fail 'Expected a complete test container ID.'
trial=$created
[[ "$(engine container inspect --format '{{.HostConfig.NetworkMode}} {{.Config.User}} {{len .Mounts}}' "$trial")" == 'none 1000:1000 0' ]] ||
    fail 'Unexpected test isolation.'
if [[ $# == 3 ]]; then
    cat -- "$3" "$1" | engine start -ai "$trial"
else
    engine start -ai "$trial" < "$1"
fi
[[ "$(engine container inspect --format '{{.State.Status}} {{.State.ExitCode}}' "$trial")" == 'exited 0' ]] ||
    fail 'Ubuntu amd64 verification failed.'
