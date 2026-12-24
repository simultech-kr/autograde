#!/bin/bash
# Offline, local-only teacher demo. Never switch the operator's Docker context.
set -eu
umask 077
cd -P -- "$(/usr/bin/dirname "$0")"
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != --choose-ide ) ]]; then
  echo "웹 시연은 Start.command, 학생 IDE 시연은 Start-IDE.command를 더블클릭하세요." >&2
  exit 1
fi
for file in server/scripts/prepare-python-demo.command server/scripts/teach-python.command; do
  if [[ -L server || -L server/scripts || -L "$file" || ! -f "$file" || ! -x "$file" || ! -f server/offline/python-arm64.tar ]]; then
    echo "Apple Silicon용 오프라인 ZIP 전체를 새 폴더에 풀고 그 안의 실행 파일을 다시 여세요." >&2
    exit 1
  fi
done
echo "Autograde · Python 교수자 시연"
echo "첫 실행에서 전용 Python 환경을 만들고 로컬 Docker에 동봉한 채점 이미지를 등록합니다."
echo "별도 설치가 필요 없는 수업 미리보기는 class-preview.html을 여세요."
./server/scripts/prepare-python-demo.command --prepare-only
if [[ "${1:-}" == --choose-ide ]]; then
  echo "별도 배포한 Autograde IDE.app을 선택하세요. 취소하면 웹에서 시연을 계속합니다."
  exec ./server/scripts/teach-python.command
fi
exec ./server/scripts/teach-python.command --runtime docker
