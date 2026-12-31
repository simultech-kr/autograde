#!/bin/bash
# Only on a freshly provisioned offline ARM64 or x86 Ubuntu test VM.
set -euo pipefail
umask 077
cd "$HOME"
test "$(id -u)" = 1000 && test -b /dev/vdb && test -b /dev/vdc
test "$(ls /sys/class/net)" = lo
test -z "$(docker image ls -q)" && test -z "$(docker ps -aq)"
export LANG=C.UTF-8 TERM=dumb PYTHONUNBUFFERED=1
cpu=$(dpkg --print-architecture)
test "$cpu" = arm64 || test "$cpu" = amd64
kit=Autograde-Station-R10.49.61-ubuntu-$cpu.pyz
node --version
python3.12 --version
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
echo "OFFLINE $cpu"
offset=1
transfer(){
    test "$(stat -c %s "$1")" -lt 131072 && test "$offset" -lt 32 || exit 1
    sha256sum "$1"
    dd if="$1" of=/dev/vdb seek="$offset" bs=128K conv=notrunc
    offset=$((offset+1))
    sync
}
clean(){
    test -z "$(docker ps -aq)"
    test -z "$(find /tmp -maxdepth 1 -name 'ag-*' -print -quit)"
}
invoke(){
    local expected=$1 result=$2 status=0
    shift 2
    python3.12 -ISB "$kit" --json "$@" > "$result" || status=$?
    cat "$result"
    case $expected in
        needs_grader|receipt|output) test "$status" = 1 ;;
        *) test "$status" = 0 ;;
    esac
    grep -q "\"code\": \"$expected\"" "$result"
    transfer "$result"
}
for edition in standard google; do
    echo "START $edition"
    date -u
    zip="Autograde-Server-R10.49.61-$edition-ubuntu-$cpu.zip"
    opts=()
    invoke verified "$edition-verified.json" --server "$zip" --verify-only
    if test "$edition" = standard; then
        invoke needs_grader "$edition-check.json" --server "$zip" --preflight
        test -z "$(docker image ls -q)"
        opts=(--install-grader)
    else
        invoke ready "$edition-check.json" --server "$zip" --preflight
    fi
    clean
    echo "PREFLIGHT $edition"
    invoke passed "$edition-passed.json" --server "$zip" --rehearse "$edition" "${opts[@]}"
    test -n "$(docker image ls -q)"
    test "$(ls -A "$edition" | wc -l)" = 4
    for file in receipt.json verified.json RESULT.html summary.json; do transfer "$edition/$file"; done
    invoke rechecked "$edition-recheck.json" --verify-result "$edition"
    invoke output "$edition-reuse.json" --server "$zip" --rehearse "$edition"
    cp -R "$edition" "$edition-altered"
    printf 'X' >> "$edition-altered/RESULT.html"
    invoke receipt "$edition-altered.json" --verify-result "$edition-altered"
    clean
    seats=20
    if test "$edition" = google; then seats=40; fi
    echo "CAPACITY $edition $seats"
    invoke capacity_passed "$edition-capacity.json" --server "$zip" --capacity "$edition-load" --students "$seats"
    invoke rechecked "$edition-load-check.json" --verify-result "$edition-load"
    test "$(ls -A "$edition-load" | wc -l)" = 4
    # Long queue timelines can exceed a single 128 KiB transfer slot.
    gzip -cn "$edition-load/receipt.json" | base64 -w0 > "$edition-load.json.gz.b64"
    transfer "$edition-load.json.gz.b64"
    sha256sum "$edition-load/receipt.json"
    for file in RESULT.html summary.json; do transfer "$edition-load/$file"; done
    sha256sum "$edition-load/verified.json"
    clean
    echo "CLEAN $edition"
    date -u
done
echo FINISHED
