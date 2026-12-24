#!/bin/bash
# The IDE is selected interactively after the same offline preparation as the web demo.
set -eu
cd -P -- "$(/usr/bin/dirname "$0")"
if [[ $# -ne 0 || ! -f ./Start.command || ! -x ./Start.command || -L ./Start.command ]]; then
  echo "ZIP 전체를 새 폴더에 풀고 Start.command와 함께 있는 Start-IDE.command를 더블클릭하세요." >&2
  exit 1
fi
exec ./Start.command --choose-ide
