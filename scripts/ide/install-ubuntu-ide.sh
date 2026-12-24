#!/usr/bin/env bash
set -euo pipefail

# The same Linux archive is identified in docs/certification/gs/release-manifest.json.
version=0.5.26
archive_sha256=ace6274b048ce3d6df24b7ef9da8aa54ad91cef13e397a7f56d46b3b589ce7e5
checker_sha256=3004fb5e6719318e96683823e7c1adad3a2112e9b0f6d7f843cc1a64ff946f83
archive="Autograde-IDE-$version-linux-x64.tar.gz"
checker=check-linux-workbench.mjs
classroom_checker=check-ubuntu-classroom.mjs
classroom_sha256=7d061e9155ef0543069fe35f437d873b909668e52175a632f99b869a2002c03c
base_url="https://github.com/simultech-kr/autograde/releases/download/ide-linux-v$version"
classroom_only=false
verify_settings=false
practice=
local_archive=
service_args=()
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)

fail() { printf '설치 중단 · %s\n' "$*" >&2; exit 1; }
has_libatomic() {
    # Both archives carry the same x86-64 Node binary. Read the cache only.
    local tool cache soname abi arrow file
    tool=$(command -v ldconfig || printf '%s' /sbin/ldconfig)
    if cache=$(LC_ALL=C "$tool" -p 2>/dev/null); then
        while read -r soname abi arrow file; do
            if [[ $soname == libatomic.so.1 && $abi == '(libc6,x86-64)' && $arrow == '=>' &&
                  $file == /* && -f $file && -r $file ]]; then return 0; fi
        done <<< "$cache"
        return 1
    fi
    # Minimal desktop images may omit ldconfig or its cache.
    for file in /usr/lib/x86_64-linux-gnu/libatomic.so.1 /lib/x86_64-linux-gnu/libatomic.so.1; do
        if [[ -f $file && -r $file ]]; then return 0; fi
    done
    return 1
}
usage() {
    printf '%s\n' \
        '사용법: bash install-ubuntu-ide.sh [--check-classroom] [--verify-settings] [--practice native|python|all] [--archive 로컬_압축파일] [--base-url HTTPS_미러] [--portal-url HTTPS_포털] [--api-url HTTPS_API]' \
        'Ubuntu x86-64의 일반 사용자 그래픽 세션에서 실행하세요.' \
        '동일한 설치본이 있으면 다시 다운로드하지 않고 편집기와 실습 종료 정리를 점검합니다.' \
        '--check-classroom은 기존 설치에서 포털·API 연결과 선택한 실습 환경만 다시 점검합니다.' \
        '--verify-settings는 지정한 주소와 설치된 IDE의 기본 주소를 대조하고 일치하지 않은 곳에는 연결하지 않습니다.' \
        '--practice는 native(C/C++ 기본값), python(내장 Python 3.12), all(세 언어) 중 하나를 지정합니다.' \
        '--archive는 승인된 로컬 설치 파일을 지정합니다. 두 점검 파일도 이 스크립트와 같은 폴더에 두세요.' \
        '포털·API 주소를 생략하면 IDE 배포본의 설정을 읽습니다. 지정한 주소는 이번 점검에만 사용합니다.' \
        "기관 HTTPS 미러에는 $archive, $checker, $classroom_checker 파일을 둡니다."
}

while (( $# )); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --check-classroom) classroom_only=true; shift ;;
        --verify-settings)
            "$verify_settings" && fail '--verify-settings는 한 번만 지정하세요.'
            verify_settings=true
            service_args+=("$1")
            shift ;;
        --archive)
            [[ $# -ge 2 && -z $local_archive && -n $2 && $2 != --* ]] ||
                fail '--archive 뒤에 로컬 압축 파일 하나를 지정하세요.'
            local_archive=$2
            shift 2 ;;
        --practice)
            [[ $# -ge 2 && -z $practice && $2 =~ ^(native|python|all)$ ]] ||
                fail '--practice는 native, python, all 중 하나만 지정하세요.'
            practice=$2
            service_args+=("$1" "$2")
            shift 2 ;;
        --base-url|--portal-url|--api-url)
            [[ $# -ge 2 && -n $2 && $2 != --* ]] || fail "$1 뒤에 주소를 입력하세요."
            if [[ $1 == --base-url ]]; then base_url=${2%/}; else service_args+=("$1" "$2"); fi
            shift 2 ;;
        *) usage >&2; exit 1 ;;
    esac
done
[[ $base_url =~ ^https://[^/[:space:]@?#]+(/[^[:space:]?#]*)?$ ]] || fail '파일을 제공하는 HTTPS 디렉터리 주소를 확인하세요.'
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || fail '이 설치본은 Ubuntu x86-64 데스크톱용입니다.'
[[ $(uname -r) != *[Mm]icrosoft* ]] || fail 'Windows에서는 WSL2용 실행기를 사용하세요.'
(( EUID != 0 )) || fail '실습석 데스크톱에 로그인한 일반 사용자로 sudo 없이 실행하세요.'
if ! "$classroom_only"; then
    [[ -n ${WAYLAND_DISPLAY:-} || ${DISPLAY:-} == :* ]] || fail '로컬 X11 또는 Wayland 데스크톱의 터미널에서 실행하세요.'
fi

for tool in sha256sum tar flock mktemp; do
    command -v "$tool" >/dev/null || fail "설치에 필요한 $tool 명령을 찾을 수 없습니다."
done
data_home=${XDG_DATA_HOME:-"$HOME/.local/share"}
[[ $data_home == /* ]] || fail 'XDG_DATA_HOME 또는 HOME에 절대 경로를 지정하세요.'
root="$data_home/autograde-ide"
destination="$root/$version"
receipt=.autograde-archive.sha256
umask 077
[[ ! -L $root ]] || fail "설치 경로가 심볼릭 링크입니다: $root"
mkdir -p -- "$root"
[[ -d $root && -O $root ]] || fail "현재 사용자 소유의 설치 경로를 확인하세요: $root"
# Lock the directory itself. A second installer must not race the final rename or menu registration.
exec 9<"$root"
flock -n 9 || fail '이 사용자 계정에서 다른 설치 점검이 진행 중입니다.'

matches_sha256() {
    local actual
    actual=$(sha256sum < "$1") || return 1
    [[ ${actual%% *} == "$2" ]]
}

download() {
    local progress=--silent
    if [[ -t 2 ]]; then progress=--progress-bar; fi
    command -v curl >/dev/null || fail 'HTTPS 다운로드에 필요한 curl을 설치하세요.'
    curl --disable --fail --location --show-error "$progress" --proto '=https' --proto-redir '=https' \
        --connect-timeout 20 --retry 2 --output "$2" -- "$base_url/$1" ||
        fail "다운로드 실패: $base_url/$1 (릴리스 게시 여부 또는 기관의 --base-url, TLS 연결을 확인하세요.)"
}

stage_checker() {
    local name=$1 expected=$2 output=$3
    if [[ -f $script_dir/$name ]] && matches_sha256 "$script_dir/$name" "$expected"; then
        cp -- "$script_dir/$name" "$output" || return 1
    elif [[ -n $local_archive ]]; then
        printf '로컬 설치에 필요한 점검 파일을 확인하세요. %s\n' "$name" >&2
        return 1
    else
        download "$name" "$output" || return 1
    fi
    matches_sha256 "$output" "$expected" || fail "$name 점검 파일의 SHA-256이 일치하지 않습니다."
}

# Older installations have the workbench checker only. Add the verified classroom
# checker without replacing the installed IDE or touching a student's session.
prepare_classroom_checker() (
    local target="$destination/autograde/$classroom_checker" tmp
    if [[ -f $target && ! -L $target ]] && matches_sha256 "$target" "$classroom_sha256"; then return 0; fi
    tmp=$(mktemp -- "$destination/autograde/.classroom-XXXXXXXX") || return 1
    trap 'rm -f -- "$tmp"' EXIT
    stage_checker "$classroom_checker" "$classroom_sha256" "$tmp" || return 1
    mv -T -- "$tmp" "$target"
)

run_classroom_checks() {
    if ! prepare_classroom_checker; then
        printf '수업 준비 · 확인 필요 · 점검 도구를 준비할 수 없습니다. 미러 파일과 설치 폴더 권한을 확인하세요.\n' >&2
        return 2
    fi
    local rc=0
    "$destination/runtime/bin/node" --use-system-ca "$destination/autograde/$classroom_checker" "$destination" "${service_args[@]}" || rc=$?
    if (( rc == 126 || rc == 127 )); then
        printf '수업 준비 · 확인 필요 · 내장 Node 실행 파일과 실행 권한, Ubuntu libatomic1 설치 여부를 확인하세요.\n' >&2
    elif (( rc != 0 && rc != 2 )); then
        printf '수업 준비 · 확인 필요 · 점검 도구 실행 오류 (종료 코드 %s)\n' "$rc" >&2
    fi
    if (( rc != 0 )); then return 2; fi
}

if [[ -e $destination || -L $destination ]]; then
    [[ -d $destination && ! -L $destination && -f $destination/$receipt && ! -L $destination/$receipt &&
        $(<"$destination/$receipt") == "$archive_sha256" ]] ||
        fail "기존 경로의 설치 기록을 확인할 수 없습니다. 폴더를 보존했습니다: $destination"
    printf '기존 설치본 점검 · %s\n' "$destination"
    if "$classroom_only"; then run_classroom_checks; exit; fi
else
    if "$classroom_only"; then fail '이 계정에 설치된 IDE가 없습니다. --check-classroom을 빼고 먼저 설치하세요.'; fi
    has_libatomic || fail '내장 Node 실행에 필요한 libatomic.so.1을 찾지 못했습니다. 실습실 관리자에게 Ubuntu libatomic1:amd64 설치를 요청한 뒤 일반 사용자로 다시 실행하세요.'
    scratch=$(mktemp -d -- "$root/.install-XXXXXXXX")
    trap 'rm -rf -- "$scratch"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    if [[ -n $local_archive ]]; then
        [[ -f $local_archive && ! -L $local_archive ]] || fail '로컬 설치 파일의 경로를 확인하세요.'
        printf '로컬 설치 파일을 복사하고 SHA-256을 검증합니다.\n'
        cp -- "$local_archive" "$scratch/archive" || fail '로컬 설치 파일 복사에 실패했습니다. 디스크 공간과 권한을 확인하세요.'
    else
        printf '다운로드 · %s (약 570 MiB)\n' "$base_url/$archive"
        download "$archive" "$scratch/archive"
    fi
    matches_sha256 "$scratch/archive" "$archive_sha256" || fail '설치 파일의 SHA-256이 일치하지 않습니다.'
    mkdir -- "$scratch/package"
    tar --no-same-owner --no-same-permissions --strip-components=1 -xzf "$scratch/archive" -C "$scratch/package" ||
        fail 'IDE 압축 해제에 실패했습니다. 설치 경로의 디스크 여유와 쓰기 권한을 확인하세요.'
    rm -- "$scratch/archive"
    for executable in bin/autograde-ide bin/install-autograde-desktop runtime/bin/node; do
        [[ -f $scratch/package/$executable && -x $scratch/package/$executable ]] || fail "설치 파일 누락: $executable"
    done
    # A stale cache, an incompatible loader or a noexec mount can still block startup.
    NODE_OPTIONS= NODE_PATH= "$scratch/package/runtime/bin/node" --version >/dev/null ||
        fail '내장 Node가 실행되지 않아 설치를 취소했습니다. 관리자에게 위 오류와 함께 libatomic1:amd64와 설치 경로의 실행 권한을 확인해 달라고 요청하세요.'
    stage_checker "$checker" "$checker_sha256" "$scratch/checker"
    mv -- "$scratch/checker" "$scratch/package/autograde/$checker"
    if [[ -n $local_archive ]]; then
        stage_checker "$classroom_checker" "$classroom_sha256" "$scratch/classroom"
        mv -- "$scratch/classroom" "$scratch/package/autograde/$classroom_checker"
    fi
    printf '%s\n' "$archive_sha256" > "$scratch/package/$receipt"
    mv -T -- "$scratch/package" "$destination"
fi

installed_checker="$destination/autograde/$checker"
[[ -f $installed_checker && ! -L $installed_checker ]] && matches_sha256 "$installed_checker" "$checker_sha256" ||
    fail "설치된 편집기 점검 파일을 확인할 수 없습니다: $installed_checker"
printf '실행 환경 점검 · %s\n' "$destination"
"$destination/bin/autograde-ide" --check || fail '실행 환경 점검에 실패했습니다. 위 오류를 조치한 뒤 같은 명령을 다시 실행하세요.'
printf '편집기 창을 잠시 열어 화면 표시와 종료 후 시험 세션 정리를 확인합니다.\n'
"$destination/runtime/bin/node" "$installed_checker" "$destination" ||
    fail '편집기 또는 시험 세션 정리 점검에 실패했습니다. 위 오류를 확인한 뒤 다시 실행하세요.'
"$destination/bin/install-autograde-desktop" ||
    fail '앱 메뉴 등록에 실패했습니다. 기존 아이콘이 다른 설치본을 가리키면 해당 설치본의 메뉴 등록을 해제한 뒤 다시 실행하세요.'
printf 'IDE 설치 완료 · 편집기 점검과 앱 메뉴 등록이 완료되었습니다.\n'
run_classroom_checks
