#!/usr/bin/env bash
# Read-only Ubuntu x64 check for an existing installation. Never call the installer.
set -euo pipefail
export PATH=/usr/bin:/bin
unset CDPATH
fail() { printf '점검 중단 · %s\n' "$1" >&2; exit "$2"; }
usage() {
    printf '%s\n' '사용법  bash ./check-ubuntu.sh [--verify-settings] --portal-url HTTPS_포털 --api-url HTTPS_API' \
        '설치된 0.5.34의 두 기본 주소를 항상 대조합니다. 점검 파일만 확인하려면 --verify-only를 사용하세요.'
}

# These pins come from the approved 0.5.34 Linux x64 archive, not the local installation.
version=0.5.34
archive_sha=2925a9f34b694569d91d830ca6c6a6bb418f3c86aa375586ec93df586ad2258a
node_sha=0adde40d1b7dfa57c8bc83cbc319758c3ec6ebba21363bb2fa752ea6b267ad1b
manifest_sha=3009763e633e8c2dc1d5948b2fb2c379edfebca243cc04c3195ac3b1cd6838e4
extension_sha=1532211cb8a3d5a3cd595033ed81392f657112362fe767289cd7f1a5d5b160da
checker_sha=__CHECKER_SHA256__
verify_file() {
    local actual
    [[ -f $1 && ! -L $1 && $(realpath -e -- "$1") == "$1" ]] || return 1
    actual=$(sha256sum < "$1") || return 1
    [[ ${actual%% *} == "$2" ]]
}

here=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
checker=$here/check-ubuntu-classroom.mjs
if [[ ${1:-} == --help ]]; then usage; exit 0; fi
verify_file "$checker" "$checker_sha" || fail '점검 파일이 없거나 변경됐습니다. 원본 ZIP을 새 폴더에 다시 푸세요.' 1
if [[ $# -eq 1 && $1 == --verify-only ]]; then
    printf '%s\n' '점검 모듈 검사값 일치 · 설치본과 서버는 확인하지 않았습니다.'
    exit 0
fi
portal= api= strict=
while (( $# )); do
    case "$1" in
        --verify-settings) [[ -z $strict ]] || { usage; exit 1; }; strict=1; shift ;;
        --portal-url|--api-url)
            [[ $# -ge 2 && -n $2 && $2 != --* ]] || { usage; exit 1; }
            if [[ $1 == --portal-url && -z $portal ]]; then portal=$2
            elif [[ $1 == --api-url && -z $api ]]; then api=$2
            else usage; exit 1; fi
            shift 2 ;;
        *) usage; exit 1 ;;
    esac
done
[[ -n $portal && -n $api ]] || { usage; exit 1; }
[[ $(uname -s) == Linux && $(uname -m) == x86_64 && $(uname -r) != *[Mm]icrosoft* && $EUID != 0 ]] ||
    fail 'Ubuntu x86-64에서 실습할 일반 사용자로 실행하세요.' 1
base=${XDG_DATA_HOME:-"${HOME:?}/.local/share"}
pkg=$base/autograde-ide/$version
receipt=$pkg/.autograde-archive.sha256
[[ $base == /* && -d $pkg && -O $pkg && $(realpath -e -- "$pkg") == "$pkg" &&
   -f $receipt && ! -L $receipt && $(stat -c %s -- "$receipt") == 65 &&
   $(<"$receipt") == "$archive_sha" ]] ||
    fail '이 계정의 승인된 0.5.34 설치 기록을 확인할 수 없습니다. 설치 위치와 버전을 확인하세요.' 2
node=$pkg/runtime/bin/node
verify_file "$pkg/linux-package.json" "$manifest_sha" &&
    verify_file "$pkg/editor/app/extensions/autograde/package.json" "$extension_sha" ||
    fail '설치된 IDE와 확장 버전을 확인하세요. 이 도구는 승인한 0.5.34 시연판 전용입니다.' 2
[[ -x $node ]] && verify_file "$node" "$node_sha" ||
    fail '내장 Node 파일이나 실행 권한이 승인본과 다릅니다. 설치 담당자에게 확인하세요.' 2

# No user-supplied Node preloads, alternative TLS trust or package manager caches.
rc=0
env -i PATH="$PATH" LANG=C.UTF-8 "$node" --use-system-ca "$checker" "$pkg" \
    --practice python --verify-settings --portal-url "$portal" --api-url "$api" || rc=$?
if (( rc != 0 && rc != 2 )); then
    fail '내장 Node 실행에 실패했습니다. 실행 권한과 libatomic1을 확인하세요.' 2
fi
exit "$rc"
