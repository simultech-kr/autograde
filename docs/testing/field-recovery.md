# 접수 후 채점 엔진이 중단된 경우의 복구 시험

2026년 12월 29일 한국 시간 · Ubuntu 24.04 ARM64 가상 서버 · Python `d833beb51633`

[전산 담당자와 교수자 절차](../operations/field-queue.md) · [전용 채점 엔진 관리](../operations/field-engine.md) · [실행 기록](assets/seat118/host.json) · [도구 지문](assets/seat118/delivery.json)

**표준판과 Google 연동판에서 장애 4건을 원래 접수로 복구했습니다.** 한 판에 합성 학생 한 명이 먼저 100점을 받은 뒤 서로 다른 60점 답안을 두 번 제출했습니다. 각 판의 최종 이력은 3건, 최신 점수 60점, 이전 최고점 100점입니다.

| 시점 | 표준판 | Google 연동판 | 확인한 동작 |
| --- | --- | --- | --- |
| 제출 직전 엔진 정지 | 통과 | 통과 | 접수 성공 뒤 인프라 장애로 표시했습니다. 복구 전 현재 점수와 공개 시각은 비어 있었습니다. |
| 격리된 답안 실행 중 엔진 종료 | 통과 | 통과 | 해당 시험용 컨테이너가 실행 중인 것을 확인한 뒤 전용 엔진을 중단했습니다. 이전 결과와 새 접수를 구분했습니다. |
| 엔진 재기동 및 채점기 재등록 | 통과 | 통과 | 엔진은 준비됐지만 원래 접수는 중단 상태를 유지했습니다. 전산 담당자의 조회만으로 채점되지 않았습니다. |
| 교수자 복구 후 같은 요청 반복 | 통과 | 통과 | 첫 요청은 성공하고 같은 중단 시각을 사용한 두 번째 요청은 HTTP 409로 거부했습니다. 각 접수의 복구 기록과 결과는 한 건씩 남았습니다. |

## 시험에서 대조한 내용

- 학생 API에서 접수 시각, 제출 ID, 답안 지문과 이전 최고점을 확인했습니다. 학생 웹에서는 중단 표시와 점수 미정 상태를 확인했습니다. 결과를 복구한 후 서버에 보관한 각 답안을 다시 읽어 처음 제출한 지문과 대조했습니다.
- 수업 담당 교수자의 실제 폼에서 원래 접수로 복구했습니다. 같은 제출 요청을 다시 보내도 접수 이력과 제출 횟수가 늘지 않았습니다. 로그아웃, 감독 프로세스 종료와 백업까지 진행했습니다.
- 전산 담당자 도구의 읽기 전용 추적은 장애마다 새로 시작했습니다. 엔진 연결 끊김 → 엔진 정상·기존 접수 중단 → 해당 접수 채점·공개 완료 순서를 확인했습니다. 학생 정보와 서버 원본 로그는 전달용 결과에서 제외했습니다.
- 동일한 가상 서버에서 두 설치판을 차례로 시험했습니다. 네트워크는 루프백만 사용했습니다. 이번 시험은 단일 접수 복구를 검증합니다. [동시 제출 40명](field-engine.md)은 별도 시험입니다. 여러 접수의 동시 장애, 서버 전체 정전, 실제 Google 인증, 실물 Intel·AMD 장비의 복구와 기관 인수는 검증 범위에 포함되지 않습니다.

## 운영자 보고서

[밝은 화면](assets/seat118/light.png) · [어두운 휴대폰 화면](assets/seat118/dark.png) · [화면 점검 결과](assets/seat118/layout.json)

위 이미지는 배치 점검용 합성 예시입니다. 18개 상태를 화면 폭 320~1,366px의 8개 크기와 두 테마로 점검했습니다. 별도 휴대폰 점검 두 건과 주요 상태 네 건의 인쇄 검사도 통과했습니다. [회귀 시험 995건](assets/seat118/regression.json)은 선택한 모듈에 대한 결과입니다.

## 기존 기록 대조

저장소 루트에서 일반 계정으로 실행합니다. `../output`에 같은 버전의 Python 서버, Ubuntu 검사기, 전용 엔진과 대기열 도구 폴더가 필요합니다. 배포물을 확인하고 보관한 기록을 대조합니다. 이 과정에서 가상 서버를 시작하지 않습니다.

```sh
set -eu
media=../output
proof=docs/testing/assets/seat118
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB scripts/build_field_queue.py --output "$media" --check
python3.12 -ISB tests/isolated/classroom_vm/practice/field_recovery.py \
  --media "$media" --verify "$proof"
```

새 배포 폴더를 만들 때만 `--check`를 뺍니다. 기존 폴더는 덮어쓰지 않습니다. 보관 기록의 대조는 재실행이나 외부 기관의 인증을 대신하지 않습니다.

## 새 시험

공급사의 Apple Silicon 개발 장비에서만 재현합니다. [전용 엔진 시험](field-engine.md)의 준비 조건을 따릅니다. 기본 디스크를 준비할 때만 Ubuntu 미러에 접속합니다. 시험은 합성 계정과 별도 가상 디스크를 사용합니다. 운영 장비에서 장애를 발생시키지 마세요.

```bash
set -eu
umask 077
media=../output
node=/path/to/node-v26.15.1-linux-arm64.tar.gz
mkdir -p build
trial=$(mktemp -d "$PWD/build/field-recovery.XXXXXXXX")
python3.12 -ISB tests/isolated/classroom_vm/practice/field_recovery.py \
  --media "$media" --node "$node" --output "$trial/ubuntu"
python3.12 -IB tests/isolated/check_queue84_page.py \
  --field --media "$media" --output "$trial/screens"
```

검사 대상에는 systemd 255와 Docker 29.1.3이 포함됩니다. 버전이 달라지면 해당 시험 환경을 재검토합니다. 시험 준비 중 원본이나 시험 코드가 달라지거나, 예상한 사건의 순서와 신호가 일치하지 않거나, 디스크가 사용 중이면 자동 정리를 보류합니다.

## 중간 사본 정리

[가상 디스크 정리](assets/seat118/cleanup.json) · [이전 ZIP 정리와 복원 경로](assets/seat118/staging.json) · [용량 기록](assets/seat118/storage.json) · [보존 기준](../operations/build-storage.md)

첫 회귀 시험 통과와 화면 검증까지 정리한 파일의 누적 논리 크기는 18,800,264,867바이트입니다. 시험 중 생성했다가 정리한 희소 디스크와 회귀 시험의 임시 자료가 포함되어 있습니다. 실제 가상 서버 시험 폴더의 디스크 사용량은 9,835,116KiB에서 192KiB로 줄었습니다. 과거 교수자용 중간 ZIP 9개는 최종 전달본을 재검증하고 제거했습니다. 다른 시험의 열린 디스크와 문서 수정 후 추가로 실행한 회귀 시험은 합계에서 제외했습니다.
