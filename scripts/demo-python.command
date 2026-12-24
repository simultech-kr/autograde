#!/bin/bash
# Double-click on a prepared Mac. All mutable data lives in a temporary course.
set -eu
cd "$(dirname "$0")/.."
export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH:$HOME/.docker/bin"
unset PYTHONHOME PYTHONPATH
demo=build/python-class-demo
python="$demo/venv/bin/python"
if [[ ! -x "$python" ]]; then
  python=.venv/bin/python
fi
if [[ ! -x "$python" ]] || ! "$python" -c 'import autograde.python_workshop, cryptography, python_multipart' 2>/dev/null; then
  printf '%s\n' "시연용 서버 설치가 필요합니다. docs/operations/python-class-demo.md의 준비 절차를 확인하세요." >&2
  exit 1
fi
if [[ ! -f "$demo/image.txt" ]]; then
  printf '%s\n' "먼저 검증한 채점 이미지의 전체 이름과 digest를 $demo/image.txt에 한 줄로 저장하세요." >&2
  exit 1
fi
if ! git --version >/dev/null 2>&1; then
  printf '%s\n' "강의자료 시연에 Git이 필요합니다. Git 설치 후 다시 실행하세요." >&2
  exit 1
fi
local_only() {
  printf '%s\n' "이 컴퓨터에서 Docker Desktop을 시작하고 로컬 Linux 엔진을 선택하세요. 원격 Docker 환경에서는 시연을 실행하지 않습니다." >&2
  exit 1
}
# Finder may run the kit hours after preparation, under a different context.
[[ "${DOCKER_HOST:-unix:///}" == unix:///* ]] || local_only
context="$(docker context show 2>/dev/null)" || local_only
[[ "$context" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || local_only
endpoint="$(docker context inspect "$context" --format '{{.Endpoints.docker.Host}}' 2>/dev/null)" || local_only
[[ "$endpoint" == unix:///* ]] || local_only
export DOCKER_CONTEXT="$context"
[[ "$(docker info --format '{{.OSType}}' 2>/dev/null)" == linux ]] || local_only
exec "$python" scripts/demo_python_class.py --open-browser --image "$(cat "$demo/image.txt")" "$@"
