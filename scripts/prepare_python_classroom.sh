#!/usr/bin/env bash
# Prepare only the selected, already-verified trial archive. Never run its installer.
set -eu
umask 077
cd -P -- "$(dirname -- "$0")"
if [ "$#" != 1 ]; then
    echo "사용법  bash prepare.sh standard  또는  bash prepare.sh google" >&2
    exit 2
fi
case "$1" in
    standard) edition="표준판" ;;
    google) edition="Google 연동판" ;;
    *) echo "standard 또는 google 중 하나를 지정하세요." >&2; exit 2 ;;
esac
verify_files() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum -c SHA256SUMS >/dev/null
    else
        shasum -a 256 -c SHA256SUMS >/dev/null
    fi
}
if ! verify_files; then
    echo "수령 파일 검증에 실패했습니다. ZIP의 SHA-256을 확인한 뒤 새 폴더에 다시 풀어 주세요." >&2
    exit 1
fi
if ! mkdir installation; then
    echo "준비용 새 폴더를 만들 수 없습니다. 기존 installation 폴더를 보존하고 다른 빈 경로에서 시작하세요." >&2
    exit 1
fi
tar -xzf "server/$1.tar.gz" -C installation
cd installation/Autograde-Institution-Python
if ! verify_files; then
    echo "설치 파일을 검증할 수 없습니다. 이 폴더에서 설치를 진행하지 마세요." >&2
    exit 1
fi
echo "$edition 압축 해제와 파일 검증을 마쳤습니다. 서버를 설치하려면 다음 안내서를 여세요."
printf '%s\n' "$PWD/START-HERE.md"
