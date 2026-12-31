# Ubuntu 24.04에서 시험지·성적·강의 자료가 있는 수업 이전

2026년 12월 29일 한국 시간 · [전산 담당자와 교수자용 절차](../operations/ubuntu-publication.md) · [Ubuntu 실행 기록](assets/seat127/server/summary.json) · [부팅 로그](assets/seat127/server/evidence.json)

## 확인한 범위

**`43753621c90a` 표준판**을 원본과 교체 장비에 각각 설치했습니다. Apple Silicon의 독립된 Ubuntu 24.04 ARM64 가상 서버 두 대를 순서대로 가동했습니다. 각 장비에서 systemd, Docker, 전용 Nginx, HTTPS 포털·API와 채점기를 사용했습니다. 네트워크는 각 가상 장비의 루프백으로 제한했고, 새 장비의 시스템 ID와 부팅 ID, TLS 인증서는 원본과 달랐습니다. 기관 데이터나 운영 서버를 사용하지 않았습니다.

| 교수자·학생의 작업 | 확인한 결과 |
| --- | --- |
| 학생 두 명 등록, 교수자 MFA | 새 장비에서도 다시 인증하고 각 학생에게 허용된 화면과 파일을 확인했습니다. |
| 시험지 배포와 회수 | 교수자가 HTTPS로 PDF를 올려 공개했습니다. 두 학생이 받은 후 회수하자 기존 주소로도 열리지 않았습니다. 별도 공개 시험지를 이전 전후 각각 한 번씩 받았고 교수자 화면에서 학생별로 공개본 2회, 회수본 1회가 유지됐습니다. |
| Git 강의 콘텐츠 | 한 학생에게만 코드를 공개하고 수정본을 배포했습니다. 세 번째 공개는 별도 강의 자료로 진행한 뒤 회수했습니다. 두 서버에서 Git 커밋 세 개와 실제 파일, 배포 이력을 대조했습니다. |
| IDE 자료 권한 | 두 학생이 각각 수령 코드로 IDE API에 연결했습니다. 지정 학생은 최신 파일을 받았습니다. 구판은 409, 회수한 자료는 403, 다른 학생의 요청은 404로 거절했습니다. |
| 개인 자료와 성적표 | 학생은 자기 PDF만 받았습니다. 중간고사 0점과 출석 미입력, 다른 학생의 87점과 9.5점이 서로 구별됐고 미공개 메모는 보이지 않았습니다. |
| 백업 경고 | 마지막 백업 후 추가 다운로드만 있는 경우 일상 점검은 변경 없음이었습니다. 이전 점검은 최신 요청 기록과 다른 백업을 거부했습니다. 시험지 한 건을 추가 공개한 뒤 회수한 경우 운영 카드에 경고가 나타났고 새 백업을 만든 뒤 정상으로 돌아왔습니다. |
| 교체 전후 학기 정산 | 교체 전과 복원 직후 같은 조건으로 최신·최고점 CSV를 받아 비교했습니다. 한 건만 제출된 시점으로, 제출 학생은 60점, 미제출 학생의 점수·총점은 빈칸입니다. 네 파일의 바이트가 모두 같았습니다. |
| 복원과 재제출 | 새 장비에서 복원 확인 후 접속했습니다. 공식 재제출은 100점, 이전 최고점은 60점이었습니다. 교체 장비의 새 백업에도 공식 접수 두 건이 있었습니다. |

시험지의 교수자 업로드, 공개, 회수와 요청 횟수 확인은 실제 HTTP 경로를 사용했습니다. 성적표·개인 자료·Git 초안은 설치된 서비스의 Python 인터페이스로 준비했습니다. Git의 공개·회수는 교수자 HTTPS에서 실행했습니다. IDE 경로는 프로토콜 클라이언트로 검증했습니다. 백업 카드는 설치된 운영 서비스의 실제 판정과 렌더링 데이터를 검사했고 웹 화면은 [별도 Chrome 시험](ubuntu-transfer-review.md)으로 검증했습니다. VM에서 운영체제를 재부팅하거나 실제 실습실 PC의 IDE 창을 조작하지는 않았습니다.

## 운영 도구와 시험 실패 처리

- [오프라인 운영 화면](assets/seat127/browser/summary.json)의 표준판 및 Google 연동판 ZIP 지문 검증, 이름·내용 오류, 재선택, 메뉴 고정, 키보드, 뒤로 가기와 명령 복사 실패 시 선택을 확인했습니다. 클립보드는 시험용 대역을 사용했습니다. macOS Chrome에서 320~1280px 9개 폭과 두 테마로 두 번 확인했습니다. JavaScript가 꺼져도 절차를 읽을 수 있습니다. [큰 화면](assets/seat127/browser/operations-1280.png) · [휴대전화 폭](assets/seat127/browser/operations-375.png)
- 첫 실행에서 서비스 종료 후 남는 `supervisor.lock`을 가동 중으로 오인해 시험이 중지됐습니다. 파일 삭제 없이 실제 잠금을 얻고 제어 소켓이 없는 경우에만 합성 시험지를 변경하도록 시험 코드를 수정했습니다. 다른 프로세스가 잠금을 보유하거나 소켓이 남은 경우 중단하는 시험도 통과했습니다.
- [회귀 시험](assets/seat127/regression.json) 1,032건이 통과했습니다. 같은 1,003건을 다시 실행했을 때 대용량 파일을 쓰는 두 시험의 이름만 달라졌고, XML은 36,849,800바이트에서 149,702바이트로 줄었습니다. 추가 시험은 29건입니다. [정리 내역](assets/seat127/storage.json)은 전용 이미지의 논리 크기를 집계합니다. 실패 원인과 재현 코드를 보존한 후 같은 입력에서 수정한 시험으로 성공을 확인했습니다. 사용 여부와 파일 구성을 확인하고 해당 시험 전용 디스크만 정리했습니다. 실제 여유 공간 증가량은 측정하지 않았습니다.

## 기록만 대조

저장소 루트에서 다음 명령을 실행합니다. 발행한 파일·이전 시험 도구·설치판 및 고정한 합성 기록을 읽습니다. 가상 머신을 부팅하거나 실제 서버의 상태를 변경하지 않습니다. 발행 파일의 지문은 독립적으로 확인한 신뢰 경로로 전달하세요.

```sh
set -eu
proof=docs/testing/assets/seat127
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd ../output && shasum -a 256 -c ../autograde/docs/testing/assets/seat127/media.sha256)
python3.12 -ISB scripts/build_publication_operations.py --media ../output \
  --verify ../output/Autograde-Ubuntu-Operations-43753621c90a.zip
python3.12 -ISB tests/isolated/classroom_vm/check_publication_move.py \
  --media ../output --verify "$proof/server"
```

## 새 환경에서 재시험

화면만 수정할 때는 별도 폴더에 검토용 운영 ZIP을 만들어 아래 첫 명령으로 시험합니다. 서버 설치나 전환을 다시 검증해야 할 경우에만 두 번째 명령을 실행합니다. macOS ARM64, 가상화 권한, Docker, 준비 단계의 네트워크 연결과 검토한 오프라인 의존성, 여유 공간 48 GiB 이상이 필요합니다. 출력과 준비 디렉터리는 모두 새 경로를 사용합니다.

```sh
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_operations_guide.py \
  --media ../output --kit ../output/Autograde-Ubuntu-Operations-43753621c90a.zip \
  --output build/recheck-operator-screen
python3.12 -ISB tests/isolated/classroom_vm/check_publication_move.py --media ../output \
  --node build/station55/node-v26.15.1-linux-arm64.tar.gz --output build/recheck-operator-ubuntu
```

## 인수 전 남은 항목

기관의 실제 장비·별도 좌석과 학교 프록시, 전원 재투입 후 로그인 전 서비스 기동, 장애 복귀와 중단 허용 시간, 실제 기관 인증·배포 서명·지원 절차를 검증해야 합니다. Google 연동판은 설치 파일과 내장 프로그램을 확인한 상태이며 기관 계정 로그인과 해당 판의 서버 교체는 아직 검증하지 않았습니다. 다른 설치판으로의 업그레이드나 재해 복구 승인은 포함되지 않습니다.
