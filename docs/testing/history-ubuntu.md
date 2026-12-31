# 운영 이력판을 Ubuntu 수업 서버에서 확인하는 방법

**2026년 12월 30일 · 3405e7cc80d5 · Ubuntu 24.04 ARM64 · 기관 도입 전 시험**

[설치 도우미 사용법](../operations/history-desk.md) · [Mac의 동일 수업 검증](operations-install.md) · [기관 인수 절차 검증](history-desk.md) · [출하 전 확인](../operations/commercial-readiness.md)

## 다시 설치하지 않고 확인하기

저장소 루트에서 실행합니다. 서버 프로세스와 새 가상 서버를 만들지 않습니다. 실제 배포 파일이 있는 장비에서는 마지막 명령으로 현재 코드까지 비교하세요.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade190"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_history_release.py
media="$(cd ../output && pwd -P)"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_history_release.py --media "$media" --current
```

- **보존 자료만 있는 경우**에는 `media=` 앞까지 실행합니다. 두 판의 수업 기록과 점검 명령, 인수 기록, Chrome에서 읽은 결과가 같은 버전인지 확인합니다. 이때는 `current_checked`와 `media_checked`가 모두 `false`입니다.
- **현재 개발본 확인**에서는 `passed`, `media_checked`, `current_checked`가 모두 `true`이고 `live_installations`가 0인지 확인합니다. [소스 기준](assets/grade188/current.json)에서 지정한 설치 입력 484개와 빌드 입력 19개를 비교합니다. 다른 버전의 파일을 기존 폴더에 덮어씌우지 마세요. 과거 원본만 확인하려면 `--current`만 빼세요.
- **이번에 확인한 범위**는 두 판의 Ubuntu ARM64 가상 서버입니다. AMD64는 자료 인수를 확인했고 [별도 설치 시험과 진단](history-x86.md)을 진행했습니다. 실제 강의실 PC나 교내망, 기관의 Google 로그인, 상용 주문의 서명과 재배포 조건까지 확인해야 합니다. `production_approved`는 계속 `false`입니다.

## 어떤 동작을 확인했나요?

[표준판 기록](assets/grade190/pair/standard/summary.json)과 [Google 연동판 기록](assets/grade190/pair/google/summary.json)은 각기 다른 가상 서버의 결과입니다. 준비 단계에서 Ubuntu 패키지를 내려받았습니다. 이후 각 가상 서버에는 루프백 인터페이스만 있었습니다. 합성 수업과 모의 Google 인증으로 실행했습니다.

| 상황 | 확인한 결과 |
| --- | --- |
| 신규 설치 | 교수자 화면에서 코드 제출과 보고서 저장을 구분했습니다. 보고서 버전 3개와 연결 점수 100점, 60점을 확인하고 다른 학생의 자료 접근이 거부됐습니다. |
| 직전 판 `e0d6c0c18db4`에서 갱신 | Python 정답과 오답을 각각 100점과 0점으로 채점했습니다. 재제출 전후의 최신 점수와 이전 최고점이 분리됐습니다. 관리자에게 점검 이력과 지원용 TXT가 보이고 일반 교수자에게 관리자 이력 접근이 거부됐습니다. |
| 갱신과 복귀 중 오래된 백업 사용 | 두 방향에서 `UPD-BACKUP-STALE`로 멈췄습니다. 새 백업으로 검증 후 진행해 미공개 성적과 수업 기록을 보존했습니다. |
| 소스 교체 도중 중단 | `UPD-RECOVER` 안내를 받고 직전 버전으로 복귀했습니다. 재시도에서 남은 작업이 없었고 데이터와 설정, 실행 환경을 대조했습니다. 복원 연습에서 제출 접수 4건과 보고서 버전 2개가 유지됐습니다. |
| 현장 점검 | 설치 도우미에서 선택한 명령을 그대로 실행했습니다. 신규 설치 후와 갱신 후 각각 내부 8개, HTTPS 8개 경로를 확인했습니다. 다른 설치판을 선택하거나 직전 버전으로 복귀했을 때 최신판으로 판정하지 않았습니다. 정지한 서버에서 파일만 확인하면 접속은 미점검으로 남습니다. |

[브라우저 확인](assets/grade190/guide.json)에서는 위 다섯 가지 실제 결과를 판별로 불러왔습니다. 별도로 HTTPS API 한 경로가 실패한 사례만 합성해 Nginx 점검 안내와 다음 단계 잠금을 확인했습니다. [자동 시험](assets/grade190/tests.json)은 544건을 통과했고 누락이나 건너뜀은 없었습니다. [사전 검사](assets/grade190/preflight.json) 26건은 합계에 다시 더하지 않습니다.

## 변경 후 재시험

화면만 변경했다면 기존 검증 기록으로 Chrome 검사를 실행하세요. Chrome과 Playwright가 있는 Python 3.12 환경이 필요합니다.

```bash
media="$(cd ../output && pwd -P)"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_history_ubuntu_guide.py \
  --media "$media" --output "$PWD/docs/testing/assets/grade190/pair"
```

설치와 복구 동작을 다시 확인해야 할 때만 [전용 Apple Silicon 장비 준비](ubuntu-connection-update.md#변경-후-재시험)를 먼저 확인합니다. 합성 수업, 다른 VM이나 설치 검증과 겹치지 않게 합니다. 출력 경로는 아래 한 곳을 사용합니다. 이미 합격한 같은 입력에는 [저장 결과](assets/grade190/reuse.json)를 재사용합니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
mkdir -p "$PWD/build/grade190"
python3.12 -ISB tests/isolated/classroom_vm/check_history_ubuntu.py \
  --media "$media" --output "$PWD/build/grade190/pair" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
```

준비가 끝났을 때 출력한 `--resume` 지문을 보관하세요. 이전 명령이 종료된 뒤 같은 입력의 중단된 시험을 재개하려면 위의 `--node`와 경로를 `--resume`과 해당 지문으로 교체합니다. [작업 디스크 정리 기준](../operations/build-storage.md#수업-갱신-시험의-임시-디스크)을 따릅니다. 배포본이 변경되면 이 기록을 새 버전의 근거로 쓰지 않습니다.

[종료 기록](assets/grade190/pair/result.json)에 남은 52,125,964,818바이트는 가상 서버 두 대에서 사용한 시험 파일과 공통 준비 파일의 논리 크기 합계입니다. VM 종료와 검증 성공 후 시험 디스크를 정리했습니다. 희소 파일을 포함하므로 실제 확보한 공간과 차이가 있습니다.
