#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME"
test "$(id -u)" = 1000
test -b /dev/vdb && test -b /dev/vdc
test "$(ls /sys/class/net)" = lo
test -z "$(docker image ls -q)" && test -z "$(docker ps -aq)"
test "$(dpkg --print-architecture)" = '@CPU@'
test "$(df --output=avail -B1 /tmp | tail -1)" -ge 8589934592
export LANG=C.UTF-8 TERM=dumb PYTHONUNBUFFERED=1
node --version
python3.12 --version
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
printf 'OFFLINE local-engine %s\n' '@CPU@'
offset=1
transfer(){
    test "$(stat -c %s "$1")" -lt 64000
    sha256sum "$1"
    dd if="$1" of=/dev/vdb seek="$offset" bs=128K conv=notrunc
    offset=$((offset+1))
    sync
}
cleanup_check(){
    test -z "$(docker ps -aq)"
    test -z "$(find /tmp \( -name 'ag-practice-*' -o -name 'ag-tools-*' -o -name 'ag-station-*' -o -name 'ag-setup-*' -o -name 'ag-first-*' \) -print -quit)"
}
for edition in @EDITIONS@; do
    kit="$HOME/media54/Autograde-Practice-R10.49.54-$edition-ubuntu-@CPU@.pyz"
    echo "PREFLIGHT $edition"
    date -u
    python3.12 -ISB "$kit" --preflight --json >"preflight-$edition.json" || { cat "preflight-$edition.json";exit 1; }
    cat "preflight-$edition.json"
    transfer "preflight-$edition.json"
    test -z "$(docker image ls -q)"
    cleanup_check
    echo "COLD OK $edition"
done
if [ "@MODE@" = "full" ]; then
    opts=(--install-grader)
    for edition in @EDITIONS@; do
        kit="$HOME/media54/Autograde-Practice-R10.49.54-$edition-ubuntu-@CPU@.pyz"
        echo "START $edition"
        date -u
        result="$HOME/result-$edition"
        python3.12 -ISB "$kit" --rehearse "$result" "${opts[@]}" --json >"summary-$edition.json" || { cat "summary-$edition.json";exit 1; }
        cat "summary-$edition.json"
        transfer "summary-$edition.json"
        opts=()
        test -n "$(docker image ls -q)"
        test "$(ls -A "$result" | wc -l)" = 2
        transfer "result-$edition/rehearsal.json"
        transfer "result-$edition/RESULT.html"
        cleanup_check
        echo "CLEAN $edition"
        date -u
    done
fi
echo FINISHED
