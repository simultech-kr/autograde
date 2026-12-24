#!/bin/bash
# The operator chooses an already installed app. Browser requests never supply paths.
set -eu
cd -P -- "$(/usr/bin/dirname "$0")"
app=""
if [[ "$(uname -s)" == Darwin && $# -eq 0 ]]; then
  if ! app=$(/usr/bin/osascript - 2>/dev/null <<'APPLE'
try
  set chosen to choose file with prompt "학생 실습에 사용할 Autograde IDE.app을 선택하세요. 취소하면 웹 시연만 시작합니다." of type {"com.apple.application-bundle"}
  return POSIX path of chosen
on error number -128
  return ""
end try
APPLE
  ); then
    echo "앱 선택 창을 열 수 없어 웹 시연으로 시작합니다." >&2
    app=""
  fi
fi
if [[ -n "$app" ]]; then
  app=${app%/}
  if [[ "$app" == /*.app && -d "$app" && -f "$app/Contents/Resources/autograde/bundle.json" ]]; then
    # The server verifies the selected bundle and code signature before launch.
    exec ./demo-python.command --teach --mac-ide-app "$app"
  fi
  echo "Autograde IDE.app을 확인하지 못해 웹 시연으로 시작합니다. IDE를 쓰려면 앱 ZIP 전체를 먼저 풀어 주세요." >&2
fi
exec ./demo-python.command --teach "$@"
