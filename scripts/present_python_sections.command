#!/bin/bash
# Mac 개발용. 기존 설치와 Docker 이미지만 사용하며 다른 서버를 실행하거나 업데이트하지 않습니다.
set -eu
umask 077
cd -P -- "$(/usr/bin/dirname "$0")/.."
export PATH="$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PWD/.cache/node-v26.13.0-darwin-arm64/bin:/Applications/Docker.app/Contents/Resources/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
python="$PWD/.cache/asgi-acceptance/bin/python"
if [[ ! -x "$python" ]]; then
  echo "시연용 Python 3.12 환경(.cache/asgi-acceptance)을 준비하세요." >&2
  exit 1
fi
exec "$python" -IB scripts/present_python_sections.py "$@"
