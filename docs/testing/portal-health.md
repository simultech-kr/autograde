# 포털 연결 진단 검증

2026년 12월 30일 기준 [전산 담당자 진단 도구](../operations/portal-health.md)를 설치본과 분리해 만들었습니다. 대상은 운영 이력판 `3405e7cc80d5` 및 수업 준비 점검판 `e0d6c0c18db4`입니다. 두 판의 설치 파일은 변경하지 않았습니다. [Ubuntu AMD64 가상 서버에서 발생한 두 중단](history-x86.md)은 미해결 상태입니다. 현재 기록으로 해당 장애의 원인이나 실물 설치 성공 여부를 판정할 수 없습니다.

## 파일과 기록 대조

검증 자료와 함께 보관한 `output`이 저장소 옆에 있는 경우 저장소 루트에서 실행합니다. 운영 서버, 브라우저, Docker, 가상 서버를 띄우지 않습니다. 이전 설치 시험 기록과 이번 진단 도구의 시험 기록을 구분합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade193"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_portal_health_records.py --media "$media"
```

마지막 명령은 저장한 결과와 현재 만든 도구가 일치하는지, 두 판의 설치 ZIP 4개가 정확한지, [정리한 작업 사본](../operations/build-storage.md#구판-설치-작업-사본과-진단-중간-파일)을 원본으로 재현할 수 있는지 확인합니다. `live_server_checked`와 `production_approved`는 모두 `false`입니다.

## 검증 범위

| 검증 | 확인한 내용 |
| --- | --- |
| [관련 자동 시험](assets/grade193/tests.json) | 7개 모듈에서 204건 통과, 건너뜀 0건. 설치판 식별, 작업 중 잠금·파일 변경, 주소·응답 검사, 실행 인자, 부분 생성 후 재개와 기존 파일 보호 포함 |
| [Mac 웹 시험](assets/grade193/live.json) | Apple Silicon에서 두 판의 웹 입력 142개와 공용 코드·배포 입력을 대조했습니다. 실제 Next.js 16.4.6, Node 26.13.0과 Nginx 1.31.10을 루프백에서 실행했습니다. 정상, JS·CSS 각각 404, 학생만 302, JS·CSS 각각 이전 응답, 복구의 7가지 상황을 구분하고 복구 후 정적 파일 16개를 대조했습니다. |
| [최종 실행 파일](assets/grade193/kit.json) | 설치 ZIP의 소스와 wheel 및 시험용으로 빌드한 웹 파일을 조합해 4개 설치 폴더를 모사했습니다. 네 조합의 정상 확인, 현재 표준판에서 신뢰하지 않는 인증서 거부, 현재 Google 연동판에서 이전 CSS·학생 리다이렉트·복구를 확인했습니다. 설치 파일의 내용과 수정 시각을 전후 대조했습니다. 실사용 DB나 외부 Google 인증은 사용하지 않았습니다. |
| [오프라인 Chrome](assets/grade193/browser.json) | [실행 결과 한 줄](assets/grade193/sample.json)과 모의 오류를 사용했습니다. 밝은·어두운 테마와 320~1366px에서 96개 조합, 키보드 조작, 잘못된 결과 10개, 파일 3개, 이전 파일 읽기 완료가 늦는 상황 2개를 확인했습니다. 외부 요청 0건입니다. |
| [Ubuntu 24.04 컨테이너](assets/grade193/linux.json) | ARM64 Mac에서 네트워크와 호스트 파일 연결 없이 실행했습니다. AMD64는 도움말 및 잘못된 설치 경로·파일 거부 4건을 확인했습니다. ARM64 최소 이미지에서는 Python 3.12.3 표준 라이브러리 일부가 빠져 안내와 종료 코드 2만 확인했습니다. 두 컨테이너 모두 종료 후 제거했습니다. |
| [배포 도구](assets/grade193/package.json) | ZIP 82,921바이트의 지문은 `93fa8f7640b26435348a7da9f46c2cb4591d209fbfb6e94e8dd59bfaae96046f`입니다. 생성 직후와 실제 명령 시험 후에 동일한 결과를 확인했습니다. |

**남은 현장 시험**은 Ubuntu의 전체 Python 3.12 환경에서 두 판을 설치하고 학교 인증서를 사용한 정상·복구 진단, 실제 학생 좌석에서 로그인·제출·재제출·교대, 기관의 Google 계정 로그인입니다. 실물 AMD64에서는 [첫 설치와 포털 확인 순서](history-x86.md#실물-amd64에서-점검할-순서)를 따르세요.

## 변경 후 재검사

안내 화면만 변경했다면 새 출력 폴더에서 도구를 만들고 브라우저 시험만 반복하세요. 같은 이름의 기존 ZIP은 덮어쓰지 않습니다. 이미 만든 도구를 대조할 때는 생성 명령에 `--check`를 추가합니다. 시험 전용 폴더에 새로 만들 때의 예입니다.

```bash
set -eu
parent="$(mktemp -d)"
parent="$(cd "$parent" && pwd -P)"
kit="$parent/Autograde-Portal-Health-3405e7cc80d5"
python3.12 -ISB scripts/build_portal_health.py --output "$kit"
python3.12 -ISB scripts/build_portal_health.py --output "$kit" --check
qa="$PWD/.cache/asgi-acceptance/bin/python"
"$qa" -IB tests/isolated/check_portal_health_browser.py \
  --page "$kit/START.html" --sample "$PWD/docs/testing/assets/grade193/sample.json"
```

검사 로직을 변경했다면 다음 명령을 같은 셸에서 한 번에 하나씩 실행합니다. 준비된 Apple Silicon 시험 호스트의 Node·오프라인 npm 캐시·Nginx·Chrome과 Python 3.12 시험 환경이 필요합니다. `18082`가 이미 사용 중이면 기존 서비스를 유지하고 독립된 시험 호스트에서 진행하세요. 마지막 명령은 기록된 두 이미지가 로컬 Docker에 있는 경우에만 실행하세요.

```bash
set -eu
media="$(cd ../output && pwd -P)"
"$qa" -IB tests/isolated/check_portal_health_live.py --media "$media"
"$qa" -IB tests/isolated/check_portal_health_kit.py \
  --media "$media" --folder "$kit" --sample "$parent/result.json"
"$qa" -IB tests/isolated/check_portal_health_browser.py \
  --page "$kit/START.html" --sample "$parent/result.json"
python3.12 -ISB tests/isolated/check_portal_health_linux.py
```

실제 서비스 실행에 쓴 시험용 Next.js·Nginx 작업 폴더는 자동 제거됩니다. 위 예시의 새 도구와 결과는 대조가 끝날 때까지 `$parent`에 남습니다. 결과를 보존한 후 이번 시험이 만든 파일만 정리하세요. 가상 서버 시험이나 기관 설치판의 재빌드는 필요하지 않습니다.
