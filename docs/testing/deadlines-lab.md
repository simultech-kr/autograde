# 학생별 마감판 학교 수령과 실습실 인수 시험

[담당자 사용 안내](../operations/deadlines-lab.md) · [사전 검수 화면](assets/grade213/lesson.png) · [두 좌석 화면](assets/grade213/seats.png) · [기록 대조 결과](assets/grade213/verified.json)

**학교 현장 인수는 아직 남아 있습니다.** 실습실 담당자가 시험용 계정으로 수업을 확인한 뒤 서버와 실제 PC 두 대를 점검하는 절차입니다. 여기서는 합성 학교, 임시 서명과 시험용 TLS를 사용했습니다. 학생의 실명·비밀번호나 운영 주문을 사용하지 않았습니다.

## 시험한 자료

`Autograde-School-Lab-3d1ca87cd4ba.zip`은 학교별 발급 확인, 수업 검수와 두 좌석 점검을 한 ZIP에 담습니다. 신청 정보와 설치본은 학교별로 발급한 `shipment`에서 받습니다.

| 자료 | SHA-256 | 수행한 시험 |
| --- | --- | --- |
| [배포 ZIP](assets/grade213/kit.json) | `077bdcec6a38a16b5b3c46bc3f901dd9bbd0e1c351b09c85919741663a1f29c8` | 최종 Chrome 화면과 Mac 표준판 수령·실행·수업·백업 |
| [첫 시험 ZIP](assets/grade213/kit-initial.json) | `ac54191d7175ea0894411ffcfafb53975a0acff8fc8454666ee907fcf7a89330` | 6개 조합의 학교별 수령과 재시도, Mac 표준판 수업, Ubuntu AMD64의 두 판 연결·중단·복구 |

[항목별 대조](assets/grade213/revision.json)에서 바뀐 파일은 `tool/lab/START.html`과 `tool/SHA256SUMS`뿐입니다. 첫 도구의 미완료 단계가 초록색으로 표시되어 ‘미확인’ 문구를 추가했습니다. 점검표 저장 버튼과 만료 후 복귀, 최종 기록의 수령 요청 지문도 보완했습니다. `School-Intake.pyz`, `Lab.pyz`, `Seat.pyz`와 첫 안내 화면은 동일합니다. 첫 ZIP은 정리하고 [시험 기록과 지문](assets/grade213/cleanup.json)을 보관했습니다.

## 검증 결과

| 환경 | 결과 | 범위 |
| --- | --- | --- |
| [학교 수령 Mac](assets/grade213/intake-macos-arm64.json) · [Ubuntu ARM64](assets/grade213/intake-ubuntu-arm64.json) · [Ubuntu AMD64](assets/grade213/intake-ubuntu-amd64.json) | 표준판과 Google 연동판 총 6개 조합에서 각 14번, 총 84번 실행 | 학교용 ZIP 6개 파일을 실제로 풀고 서명 4개와 자료 11개를 대조했습니다. 유효·취소·교체 및 대기 후 재개, 일부 파일 누락, 지난 요청의 응답 거부와 준비 폴더 보존을 확인했습니다. |
| [Mac 표준판 수업](assets/grade213/class.json) | 실제 수령본 설치와 반복 설치, 두 번 기동, 좌석 A·B 각각 8개 항목, 준비 진단 7개 통과 | Apple Silicon에서 시험용 HTTPS 서버를 가동했습니다. 좌석은 같은 Mac에 있는 별도 폴더와 프로세스 두 개입니다. 신뢰하지 않는 인증서를 거부하고 시험 인증서를 프로세스에 한정해 적용한 뒤 정상화했습니다. |
| [Ubuntu 24.04 AMD64](assets/grade213/network.json) | 두 판 모두 ASGI·Next.js·Nginx, 내부와 HTTPS 경로 각 8개, 복구 뒤 두 좌석까지 확인 | 네트워크를 차단한 컨테이너에서 실제 설치 패키지와 모의 설치 상태를 사용했습니다. Docker 소켓이 없는 환경의 전체 기동 거부도 확인했습니다. Google 인증·학생 제출·채점 시험은 포함하지 않았습니다. |
| [최종 화면](assets/grade213/browser.json) | 2개 설치판 × 3개 기종 × 7개 화면 × 6개 폭 × 밝은·어두운 화면, 총 504개 배치 | 오프라인 Chrome의 합성 입력입니다. 외부 요청과 스크립트 오류는 0건입니다. |
| [회귀 시험](assets/grade213/tests.json) | 16개 모듈, 339건 통과, 생략 0건 | 실제 ZIP 재현, 이전 판과 분리, 입력 원본과 기존 출력 파일 보존, 좌석·경로·진단·대장 시험을 포함했습니다. |

### Mac에서 확인한 학습 결과

첫 제출 100점 뒤 교수자가 해당 학생의 마감만 45분 연장했습니다. 재제출 후 최신 점수는 **60점**, 이전 최고점은 **100점**이었습니다. 첫 제출 마감과 다른 학생의 마감은 유지됐고 포털과 IDE용 API에 각자의 기한이 표시됐습니다. 보고서 3개 버전, 학생 간 열람 분리, 백업 접수 2건과 SQLite 29의 무결성을 확인했습니다. [첫 회](assets/grade213/class-initial.json)와 최종판의 결과를 모두 남겼습니다.

관리자 진단과 좌석 연결이 정상이어도 실제 담당자가 직접 확인할 항목은 자동으로 선택되지 않았고 현장 기록 저장이 차단됐습니다. 이 시험은 학생용 데스크톱 IDE 자체의 실행이나 실제 마감 시각까지 대기한 시험을 포함하지 않습니다.

### 중단과 복구

- Ubuntu AMD64에서 신뢰할 수 없는 TLS 상태와 Next.js 중단 시 `room.json`을 발행하지 않았습니다. 중단 중 학생 좌석에서 API 등 5개 경로는 통과했고 Next.js, 교수자 포털과 학생 포털 3개는 실패했습니다. 복구 후 새 요청으로 두 자리를 다시 확인했습니다.
- Chrome에서 46분이 지난 상황을 모의해 여섯 조합 모두 점검표를 이어 열고 기존 표시와 합쳤습니다. 부적절한 점검표 90건에서 이전 입력을 보존했고 사전 검수 미완료, 다른 회차, 구판 보고서로 최종 확인하는 경로를 차단했습니다. 15분과 5분 제한이 지난 경우도 각각 두 차례 확인했습니다.
- 사전 점검표와 최종 기록은 수령 요청의 지문과 대조할 수 있습니다. 사람이 저장한 점검표에 전자서명이 붙지 않으므로 독립적인 신원 증명이나 기관 승인에 사용하지 마세요.

## 기록 대조

저장소의 Bash에서 일반 계정과 Python 3.12, OpenSSH를 사용합니다. 먼저 보관한 기록과 실행 파일을 확인합니다. 아래에서는 Docker나 수업 서버를 시작하지 않습니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade213"
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-School-Lab-3d1ca87cd4ba.zip"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/build_deadlines_lab.py --media "$media" --check
python3.12 -ISB tests/isolated/check_deadlines_lab_records.py --media "$media"
```

`records_verified=true`일 때에도 `live_test=false`입니다. 이전 ZIP과 최종 ZIP은 구분합니다. [Ubuntu 기록](../../tests/isolated/check_deadlines_network.py)과 [Mac 기록](../../tests/isolated/check_deadlines_lab_class.py)만 개별 대조할 수도 있습니다.

```bash
python3.12 -ISB tests/isolated/check_deadlines_network.py \
  --media "$media" --kit "$kit" --verify "$proof/network.json"
python3.12 -ISB tests/isolated/check_deadlines_lab_class.py \
  --media "$media" --verify "$proof/class.json"
```

## 변경 후 재시험

원본 ZIP을 교체하지 말고 새 시험 위치에서 작업합니다. 안내 문구만 달라졌다면 먼저 실행 파일 세 개의 동일성을 확인하고 실제 변경한 화면을 검증합니다. 실행 파일이 달라졌으면 이전 실행 기록으로 통과 처리하지 않습니다.

- [학교별 수령](../../tests/isolated/check_deadlines_lab_intake.py)은 `--media`, `--target`, `--output`으로 실행합니다. 일반 사용자로 Python 3.12 `-ISB`를 사용합니다. 기종은 `macos-arm64`, `ubuntu-arm64`, `ubuntu-amd64`입니다. 각 결과는 배포 폴더 밖의 새 파일에 씁니다.
- [화면](../../tests/isolated/check_deadlines_lab_ui.py)은 Playwright와 Chrome이 있는 Python 3.12에서 `-IB`, `--media`를 사용합니다. `--screenshots`에는 비어 있는 개인 시험 폴더만 지정합니다.
- [Mac 수업](../../tests/isolated/check_deadlines_lab_class.py)은 [Mac 전용 환경과 실행 방법](deadlines-school.md#새-시험이-필요할-때)에서 스크립트 이름만 바꿉니다. 좌석·서버 검사와 운영 진단을 실제로 수행합니다. 공개 서버나 실제 발급 키는 사용하지 않습니다.
- [Ubuntu 구성 시험](../../tests/isolated/check_deadlines_network.py)은 전용 검증 호스트에서 `--verify` 대신 `--node`에 검증된 Linux x64용 Node.js 26.15.1 압축 파일의 절대 경로를 지정합니다. 운영체제 준비에는 패키지 저장소 연결이 필요합니다. 실제 빌드와 두 좌석 시험에는 외부 통신이 필요하지 않습니다.

## 현장에서 남은 확인

실물 Ubuntu AMD64 서버에서 전체 설치와 기동·채점·복원, 교내 DNS와 HTTPS, 서로 다른 PC의 IDE와 교대, Google 기능을 선택한 학교의 승인 계정 및 마감 직전·직후 점수 공개를 확인해야 합니다. 학교별 공식 서명, 소프트웨어 재배포 권리와 실제 기관 인수는 [출하 기준](../operations/commercial-readiness.md#현재-출하-판단)에서 별도로 관리합니다.
