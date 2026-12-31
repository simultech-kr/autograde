#!/bin/bash
set -eu
unset NODE_OPTIONS NODE_PATH NODE_EXTRA_CA_CERTS NODE_TLS_REJECT_UNAUTHORIZED NODE_USE_ENV_PROXY NODE_COMPILE_CACHE NODE_REDIRECT_WARNINGS
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
if [[ @@MODE@@ = embedded ]]; then
  pkg=$(cd -- "$here/.." && pwd -P)
else
  read -r -p '승인된 WSL2 IDE 설치 폴더의 절대 경로를 입력하세요 > ' pkg
fi
if [[ $pkg != /* || $pkg == /mnt/* || ! -f "$pkg/wsl-package.json" || ! -x "$pkg/runtime/bin/node" ||
      ! -x "$pkg/bin/autograde-ide" || $(realpath -- "$pkg/runtime/bin/node") != "$pkg/runtime/bin/node" ]]; then
  echo 'WSL2 Linux 저장소에 설치한 IDE 경로를 확인하세요.'
  exit 1
fi
exec "$pkg/runtime/bin/node" --use-system-ca "$here/Check.mjs" --guide
