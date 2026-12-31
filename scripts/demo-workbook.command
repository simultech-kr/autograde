#!/bin/zsh
# Local presenter workstation. Nothing is installed by this command.
set -eu
umask 077
export PATH="/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin"
cd -P "${0:A:h}/.."
python="$PWD/.cache/asgi-acceptance/bin/python"
if [[ ! -x "$python" ]]; then
  printf '%s\n' '시연용 Python 환경이 없습니다. 오프라인 시연본의 START.html을 Chrome으로 여세요.' >&2
  exit 1
fi
exec "$python" -IB "$PWD/scripts/score_workbook/preview.py" "$@"
