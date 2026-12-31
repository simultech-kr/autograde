# 성적·개인 자료가 있는 수업의 서버 교체 검증

2026년 12월 29일 한국 시간 · [기관 담당자용 이전 절차](../operations/ubuntu-transfer-review.md) · [백업 경고를 받은 경우](../operations/backup-publications.md)

## 판별 검증 범위

| 검토 대상 | 실행한 시험 | 이 결과로 판단할 수 없는 항목 |
| --- | --- | --- |
| `6e6e9655ee88` 표준판과 이전 점검기 2판 | 서로 다른 Ubuntu 24.04 ARM64 가상 장비 두 대에서 실제 설치, HTTPS 로그인, Docker 채점, 백업·복원, 재제출 | 물리 서버, 외부망, Google 로그인, 다른 버전으로 이동 |
| `43753621c90a` 표준판 및 Google 연동판 | 두 ZIP에서 서버 wheel의 파일 297개씩을 대조하고 격리한 Python에서 실제 성적표 DB, 백업과 준비 점검을 실행 | 해당 판의 Ubuntu 설치·교체, 실제 Google 인증, 운영 배포 승인 |
| 새 운영 화면 | macOS Chrome에서 8개 폭과 두 테마, 세 가지 백업 상태 사이의 변경과 키보드 접근 | 실제 기관 브라우저와 프록시, 기관별 사용자 시험 |

두 서버판을 섞지 마세요. 장비 교체 점검기에 등록한 설치판은 [운영 절차의 1단계](../operations/ubuntu-transfer-review.md#1-두-장비-준비)에 명시했습니다. 이번 시험은 기관 계정, 학생 데이터와 운영 서버를 사용하지 않았습니다.

## 교체 전후 확인한 내용

[실행 결과](assets/seat126/server/summary.json) · [부팅 단계별 기록](assets/seat126/server/evidence.json) · [이전 1판의 공통 시험](ubuntu-transfer.md)

- 독립된 두 가상 장비에서 원본 중지, 백업과 최신 사본 대조, 빈 서버 설치, 복원 후 기동을 순서대로 진행했습니다. 두 장비의 네트워크는 각각 루프백만 사용했습니다. 서버별 인증서와 시스템 식별자가 달랐습니다.
- 합성 학생 두 명, 교수자 MFA, Python 과제 한 개로 확인했습니다. 엑셀 초안과 공개, 철회 및 개인 자료 배포 자료는 설치된 서비스의 Python 인터페이스로 준비했습니다. 조회, 인증, 교수자 CSV와 학생별 파일은 HTTPS로 검증했습니다. 교수자 업로드 폼의 브라우저 조작은 이 시험에 포함되지 않습니다.
- 강의자는 **학기 정산**에서 최신·최고점 기준으로 전체 CSV를 각각 받았습니다. 교체 전과 교체 직후 재제출 전에 파일의 바이트가 일치했습니다. 최초 제출자는 60점, 미제출자의 과제 점수와 총점은 빈칸입니다. 이때 제출은 한 건이라 두 점수 기준의 값은 같습니다.
- 학생 화면은 한 학생의 중간고사 0점과 출석 빈칸, 다른 학생의 87점과 9.5점을 구별했습니다. 비공개 메모와 다른 초안이 보이지 않았습니다. 본인 PDF만 내려받았고, 상대 학생의 자료와 회수한 자료는 404로 거절되었습니다.
- 첫 백업 후 자료 요청 이력이 추가되자 `source`에서 `materials` 오류로 중단했습니다. 중지한 원본에서 새 백업을 만든 뒤 세 단계가 모두 통과했습니다. 이후 새 장비에서 재제출 100점, 이전 최고점 60점, 새 백업 접수 두 건을 확인했습니다.
- 시험지와 Git 강의 콘텐츠의 불일치 검사는 합성 DB 단위 시험에서 확인했습니다. 두 VM에서 해당 항목을 실제로 배포·수령하지는 않았습니다.

## 새 운영 화면과 서버 설치 파일

[표준판과 Google 연동판 결과](assets/seat126/package/summary.json) · [선택한 빌드 입력](assets/seat126/package/build.json) · [화면 검증 조건](assets/seat126/screens/summary.json)

공개 성적표를 백업하고 숨겼을 때 **변경 있음**, 비교 기록이 없을 때 **비교 불가**, 다시 백업했을 때 **변경 없음**을 확인했습니다. 320, 375, 768, 900, 901, 1100, 1101, 1366px의 밝은·어두운 화면에서 운영 페이지의 실제 HTML과 갱신 데이터를 사용했습니다. 외부 상태 점검은 합성 응답이며 실제 학생의 점수는 담지 않습니다.

[데스크톱 경고](assets/seat126/screens/backup-1366.png) · [모바일 경고](assets/seat126/screens/backup-375.png)

## 기록만 대조

저장소 루트에서 실행합니다. 먼저 별도 신뢰 경로로 제공받은 ZIP과 검토판 지문을 확인하세요. 이 절차는 새 VM이나 설치 폴더를 만들지 않습니다. 서버 모듈은 기존 검토판 안에서 검증하고 현재 개발 중인 파일과 구분합니다.

```sh
set -eu
proof=docs/testing/assets/seat126
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd ../output && shasum -a 256 -c ../autograde/docs/testing/assets/seat126/media.sha256)
python3.12 -ISB scripts/build_transfer_review.py --media ../output \
  --verify ../output/Autograde-Ubuntu-Transfer-2.zip
python3.12 -ISB tests/isolated/classroom_vm/check_transfer_review.py \
  --media ../output --verify "$proof/server"
python3.12 -ISB tests/isolated/check_publication_release.py \
  --candidate ../output/Autograde-Portal-Review-43753621c90a/candidate \
  --candidate-sha256 794f567b283574f739cd89879e6c82321bed5cb0c79db9d85a3941c9f8be2c0b \
  --verify "$proof/package"
```

## 다시 실행할 때

[회귀시험 목록](assets/seat126/regression.json) · [정리 기록](assets/seat126/storage.json) · [산출물 관리](../operations/build-storage.md)

1. 새 서버 패키지를 실행해야 할 때만 마지막 명령의 `python3.12 -ISB`를 QA 환경의 `.cache/asgi-acceptance/bin/python -IB`로, `--verify "$proof/package"`를 `--output build/recheck-publication-package`로 바꿉니다. 해당 폴더는 새 경로여야 합니다. 검증한 내장 모듈을 실행하므로 신뢰한 설치본만 사용합니다.
2. 최신 소스 화면은 Chrome과 Playwright를 준비하고 `.cache/asgi-acceptance/bin/python -IB tests/isolated/check_publication_backup_ui.py build/recheck-publication-screen`으로 확인합니다. 화면만 수정한 경우에는 가상 서버를 설치할 필요가 없습니다.
3. 가상 서버 시험은 [ARM64 준비 조건](ubuntu-transfer.md#다른-장비-조합으로-다시-검증하기-전)을 확인합니다. 전용 출력과 준비 폴더가 모두 없는 상태에서만 아래 명령을 실행합니다.

```sh
python3.12 -ISB tests/isolated/classroom_vm/check_transfer_review.py --media ../output \
  --node build/station55/node-v26.15.1-linux-arm64.tar.gz --output build/recheck-transfer-2
```

성공 기록을 다시 읽고 파일 사용 여부를 확인한 뒤 전용 사본을 정리합니다. 실제 부팅 시험은 저장된 기록과 도구가 달라지거나 설치 환경을 바꿨을 때 진행하세요. 이번 시험에서는 해당 실행을 위해 만든 준비 디스크를 한 번 사용하고 교체 서버 종료 후 정리했습니다. 운영용 백업과 기관에서 받은 사본은 자동 정리 대상이 아닙니다.

## 출시 전 남은 검증

기관의 물리 장비와 별도 좌석에서 실제 접속 경로, 설치·이전·복귀, 인수 시간과 서비스 재개 승인을 확인해야 합니다. Google 기능을 선택한 기관은 실계정 로그인과 접근 회수도 확인합니다. 기존 서버에 새 버전을 덮어쓰거나 서로 다른 설치판 사이에서 복원하지 마세요.
