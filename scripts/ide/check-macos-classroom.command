#!/bin/bash
# Read-only preflight. Never invoke an app, including its Node, before verification.
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
unset CDPATH
here=$(cd -P -- "$(dirname -- "$0")" && pwd)
fail() { printf '점검 중단 · %s\n' "$1" >&2; exit "$2"; }
help() {
    printf '%s\n' \
        '사용법  bash check-macos-classroom.command --expected-cdhash 승인된_64자리_값 [--app 앱_경로]' \
        'HTTPS 점검 추가  --portal-url https://포털주소 --api-url https://채점주소' \
        '앱에 설정된 기본 주소로 학생 포털과 채점 API의 준비 상태 및 /v1/healthz 경로를 점검합니다.' \
        '기본값은 /Applications/Autograde IDE.app 로컬 점검입니다. 학생 정보는 입력하지 마세요.' \
        '시연용 핀 파일이 동봉된 경우 상위 폴더의 앱과 고정한 시연판을 사용합니다.'
}
app=
expected=
portal=
api=
while (( $# )); do
    if [[ $1 == --help || $1 == -h ]]; then help; exit 0; fi
    [[ $# -ge 2 && -n $2 && $2 != --* ]] || { help; exit 1; }
    case "$1" in
        --app) [[ -z $app ]] || fail '앱은 한 개만 지정하세요.' 1; app=$2 ;;
        --expected-cdhash) [[ -z $expected ]] || fail '승인값은 한 개만 지정하세요.' 1; expected=$2 ;;
        --portal-url) [[ -z $portal ]] || fail '포털 주소는 한 개만 지정하세요.' 1; portal=$2 ;;
        --api-url) [[ -z $api ]] || fail 'API 주소는 한 개만 지정하세요.' 1; api=$2 ;;
        *) help; exit 1 ;;
    esac
    shift 2
done
[[ -z $portal && -z $api || -n $portal && -n $api ]] ||
    fail '기관 점검에는 --portal-url과 --api-url을 함께 지정하세요.' 1
[[ $(uname -s) == Darwin && $EUID != 0 ]] || fail '일반 사용자로 Mac에서 실행하세요. sudo는 필요하지 않습니다.' 1

pin="$here/ad-hoc-demo.cdhash"
if [[ -z $expected && -f $pin && ! -L $pin ]]; then
    expected=$(<"$pin")
    if [[ -z $app ]]; then app="$here/../Autograde IDE.app"; fi
    echo '시연용 점검 · 이 폴더와 함께 전달받은 임시 서명판의 값만 대조합니다.'
fi
[[ $expected =~ ^[0-9a-f]{64}$ ]] ||
    fail '배포 담당자가 별도로 확인한 CandidateCDHashFull sha256 64자리를 --expected-cdhash로 지정하세요.' 1
if [[ -z $app ]]; then app='/Applications/Autograde IDE.app'; fi
[[ -d $app && ! -L $app ]] || fail '앱이 없습니다. --app으로 실제 Autograde IDE.app 폴더를 지정하세요.' 2
app=$(cd -P -- "$app" && pwd)
[[ -f $here/check-macos-classroom.mjs && -f $here/check-ubuntu-classroom.mjs ]] ||
    fail '진단 파일이 없습니다. 담당자가 제공한 점검 폴더 전체를 다시 복사하세요.' 2
meta=$(/usr/bin/codesign --display --verbose=4 "$app" 2>&1) ||
    fail '앱의 서명을 읽지 못했습니다. 승인된 앱을 다시 복사하세요.' 2
grep -qx 'Identifier=info\.cbchoi\.autograde\.launcher' <<<"$meta" ||
    fail 'Autograde IDE 앱을 선택했는지 확인하세요.' 2
actual=$(awk -F= '$1 == "CandidateCDHashFull sha256" {print $2}' <<<"$meta")
[[ $actual == "$expected" ]] ||
    fail '승인된 앱과 해시가 다릅니다. 배포 버전과 담당자가 제공한 승인값을 확인하세요.' 2
echo 'Mac 수업 준비 점검 · 앱 내부 파일을 대조합니다.'
/usr/bin/codesign --verify --deep --strict "$app" >/dev/null 2>&1 ||
    fail '앱 서명 또는 내부 파일이 손상됐습니다. 설치본을 다시 복사하고 관리자에게 확인하세요.' 2
if grep -qx 'Signature=adhoc' <<<"$meta"; then
    echo '[정상] 앱 무결성 · 로컬 임시 서명 · Apple 배포 공증은 별도 확인이 필요합니다.'
else
    echo '[정상] 앱 무결성 · Apple 배포 공증은 별도 확인이 필요합니다.'
fi
resources="$app/Contents/Resources"
node="$resources/runtime/bin/node"
[[ -x $node && ! -L $node ]] || fail '내장 Node를 찾을 수 없습니다. 앱 전체를 다시 설치하세요.' 2
cd /var/empty
rc=0
/usr/bin/env -i HOME=/var/empty PATH=/usr/bin:/bin LANG=en_US.UTF-8 \
    "$node" --use-system-ca "$here/check-macos-classroom.mjs" "$resources" "$portal" "$api" \
    </dev/null 2>/dev/null || rc=$?
case "$rc" in
    0|2) exit "$rc" ;;
    *) fail '내장 점검기를 실행하지 못했습니다. Mac CPU, 운영체제 버전과 앱 복사 상태를 확인하세요.' 2 ;;
esac
