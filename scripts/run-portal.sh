#!/usr/bin/env bash
# Run from any working directory; keep the existing checkout and pilot data.
set -euo pipefail
script_dir="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_dir="$(CDPATH= cd -- "$script_dir/.." && pwd)"
venv_dir="$repo_dir/.venv"
python="$venv_dir/bin/python"

invalid_portal_venv() {
  printf '%s\n' "[launcher] $1" \
    '[launcher] 서버를 시작하지 않았습니다. 시스템 Python에 패키지를 설치하지 마세요.' \
    '[launcher] 정상 가상환경이 따로 있다면 저장소 루트에서 아래 가상환경과 설정 파일 경로를 실제 값으로 바꿔 점검하세요.' \
    '  /path/to/venv/bin/python scripts/run_portal.py --config pilot/portal.https.local --check' \
    '[launcher] 새 가상환경 준비 방법은 docs/operations/pilot-full-stack-launcher.md를 확인하세요.' >&2
  exit 1
}

# An orphaned bin/python symlink can still run the global interpreter.
if [[ ! -f "$venv_dir/pyvenv.cfg" || ! -r "$venv_dir/pyvenv.cfg" || ! -s "$venv_dir/pyvenv.cfg" ]]; then
  invalid_portal_venv '.venv/pyvenv.cfg가 없거나 비어 있거나 읽을 수 없습니다.'
fi
if [[ ! -f "$python" || ! -x "$python" ]]; then
  invalid_portal_venv '.venv/bin/python이 없거나 실행할 수 없습니다. 원본 Python의 설치 상태를 확인하세요.'
fi
if ! "$python" -B -c 'import os, sys
sys.exit(not (sys.prefix != sys.base_prefix and os.path.samefile(sys.prefix, sys.argv[1])))' \
    "$venv_dir" >/dev/null 2>&1; then
  invalid_portal_venv '.venv/bin/python이 이 저장소의 가상환경에서 실행되지 않습니다. Python 경로와 PYTHONHOME 설정을 확인하세요.'
fi
exec "$python" "$script_dir/run_portal.py" "$@"
