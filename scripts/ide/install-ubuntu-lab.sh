#!/usr/bin/env bash
# Standalone entry point for the exact, unsigned Ubuntu lab release.
set -euo pipefail
umask 077
unset CDPATH NODE_OPTIONS NODE_PATH
version=0.5.41
folder=Autograde-Ubuntu-0.5.41-663f9fe8
url="https://github.com/simultech-kr/autograde/releases/download/ide-linux-v$version/$folder.zip"
zip_sha=f6c08be37df4d4718a76c831bdd73ffb55c42102ad430e8068f1fde6c322ac6e
tar_sha=663f9fe8586b60b1d89c472fc5cb8f84dd2297e33205396996d7d1ea6578acd2
node_sha=0adde40d1b7dfa57c8bc83cbc319758c3ec6ebba21363bb2fa752ea6b267ad1b
checker_sha=18e59bbe458f42ed1432db794d43d75bb1e24e622c72c5abebe04518588d7846
installer_sha=ad0742f549c7f32fdf38b17dc3841cbd13f01ed6986c5b0588f8e7352480bf7e
fail() { printf '설치 중단 · %s\n' "$*" >&2; exit 1; }
usage() {
    printf '%s\n' "Autograde IDE $version · Ubuntu Desktop 24.04 x86-64 · 미서명 평가판" \
        'bash install-ubuntu-lab.sh [--check-classroom] [--portal-url https://WEB --api-url https://API]' \
        '일반 사용자로 실행하세요. 처음에는 ZIP을 내려받아 설치합니다. 이미 설치된 경우 서버와 Python만 다시 확인합니다.' \
        '--check-classroom은 다운로드와 설치를 하지 않습니다. 주소 옵션은 기관 설정과 대조하며 설정 파일을 변경하지 않습니다.'
}
matches() {
    local sum
    [[ -f $1 && ! -L $1 ]] || return 1
    sum=$(sha256sum < "$1") || return 1
    [[ ${sum%% *} == "$2" ]]
}
check_only=false
portal= api=
while (( $# )); do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        --check-classroom) check_only=true; shift ;;
        --portal-url|--api-url)
            [[ $# -ge 2 && $2 =~ ^https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?/?$ ]] ||
                fail '포털과 API는 경로가 없는 HTTPS 주소로 입력하세요.'
            if [[ $1 == --portal-url ]]; then
                [[ -z $portal ]] || fail '포털 주소가 중복됐습니다.'
                portal=$2
            else
                [[ -z $api ]] || fail 'API 주소가 중복됐습니다.'
                api=$2
            fi
            shift 2 ;;
        *) usage >&2; exit 1 ;;
    esac
done
args=(--verify-settings)
if [[ -n $portal || -n $api ]]; then
    [[ -n $portal && -n $api && ${portal%/} != "${api%/}" ]] ||
        fail '웹과 API 각각의 주소를 함께 지정하세요.'
    args+=(--portal-url "$portal" --api-url "$api")
fi

[[ $(uname -s) == Linux && $(uname -m) == x86_64 && $(uname -r) != *[Mm]icrosoft* &&
   -r /etc/os-release ]] || fail 'Ubuntu Desktop 24.04 x86-64용입니다.'
. /etc/os-release
[[ ${ID:-} == ubuntu && ${VERSION_ID:-} == 24.04 ]] || fail 'Ubuntu 24.04에서 실행하세요.'
(( EUID != 0 )) || fail 'sudo 없이 일반 사용자로 실행하세요.'
base=${XDG_DATA_HOME:-"${HOME:?}/.local/share"}
root="$base/autograde-ide"
dest="$root/$version"
[[ $base == /* && ! -L $root && ! -L $dest ]] || fail '사용자 설치 위치와 링크를 확인하세요.'
printf 'Autograde IDE %s · Ubuntu 실습실 평가판\n' "$version"

# Reuse a manually installed copy too. Do not download the ZIP for a health check.
if [[ -e $dest ]]; then
    node="$dest/runtime/bin/node"
    checker="$dest/autograde/check-ubuntu-classroom.mjs"
    receipt="$dest/.autograde-archive.sha256"
    [[ -O $root && -d $dest && -O $dest && -x $node && -f $receipt && ! -L $receipt &&
       $(stat -c %s -- "$receipt") == 65 && $(<"$receipt") == "$tar_sha" ]] &&
        matches "$node" "$node_sha" && matches "$checker" "$checker_sha" ||
        fail "기존 설치본의 기록 또는 구성 파일이 다릅니다. 기존 폴더를 보존했습니다. $dest"
    menu="$base/applications/autograde-ide.desktop"
    if "$check_only" || { [[ -f $menu && ! -L $menu ]] && grep -Fq -- "$dest/bin/autograde-ide" "$menu"; }; then
        exec 9<"$root"
        flock -n 9 || fail '같은 계정에서 이미 설치 또는 점검 중입니다.'
        printf '기존 설치본 사용 · 다운로드 생략\n'
        "$node" --use-system-ca "$checker" "$dest" --practice python "${args[@]}" || exit 2
        exit 0
    fi
    printf '앱 메뉴 등록 미확인 · 설치 도구를 다시 받아 편집기와 메뉴를 점검합니다.\n'
fi
"$check_only" && fail '설치본이 없습니다. --check-classroom을 빼고 처음 설치하세요.'
[[ -n ${WAYLAND_DISPLAY:-} || ${DISPLAY:-} == :* ]] || fail '그래픽 데스크톱 터미널에서 실행하세요.'
for tool in curl unzip tar sha256sum flock mktemp; do
    command -v "$tool" >/dev/null || fail "$tool 명령이 필요합니다. 설치 환경을 확인하세요."
done
mkdir -p -- "$root"
[[ -d $root && ! -L $root && -O $root ]] || fail '설치 디렉터리의 소유권을 확인하세요.'
exec 8<"$root"
flock -n 8 || fail '다른 설치 작업이 진행 중입니다.'
scratch=$(mktemp -d -- "$root/.download-XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
printf 'GitHub Release에서 설치 파일 다운로드 · 약 525 MiB\n'
progress=--silent
if [[ -t 2 ]]; then progress=--progress-bar; fi
curl --disable --fail --location --show-error "$progress" --proto '=https' --proto-redir '=https' \
    --connect-timeout 20 --retry 2 --max-filesize 550870295 --output "$scratch/release.zip" -- "$url" ||
    fail 'GitHub 다운로드에 실패했습니다. 네트워크와 릴리스 접근 여부를 확인하세요.'
matches "$scratch/release.zip" "$zip_sha" || fail 'ZIP SHA-256 불일치로 설치하지 않았습니다.'
unzip -q "$scratch/release.zip" -d "$scratch" || fail '압축을 풀 수 없습니다. 디스크 여유 공간을 확인하세요.'
rm -- "$scratch/release.zip"
bundle="$scratch/$folder"
(cd "$bundle" && sha256sum --check --strict SHA256SUMS) || fail '내부 파일 검증에 실패했습니다.'
matches "$bundle/install-python-demo.sh" "$installer_sha" || fail '설치기 지문이 일치하지 않습니다.'
# The packaged installer acquires its own lock and rechecks the destination.
exec 8<&-
bash "$bundle/install-python-demo.sh" "${args[@]}"
printf '설치 및 수업 준비 완료 · 앱 메뉴에서 Autograde IDE를 실행하세요.\n'
