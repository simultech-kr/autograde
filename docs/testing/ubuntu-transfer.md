# Ubuntu 수업 서버 교체와 재제출 시험

2026년 12월 29일 한국 시간 · [기관 담당자용 절차](../operations/ubuntu-transfer.md) · [검사 기록](assets/seat125/server/summary.json) · [가상 서버의 단계별 출력](assets/seat125/server/evidence.json)

## 결과와 적용 범위

`6e6e9655ee88` 표준판의 Python 수업에서 **최초 60점 → 서버 교체 → 재제출 100점, 이전 최고점 60점**을 확인했습니다. 새 백업에 공식 접수 두 건이 남았습니다. 전환은 원본이 정지 상태로 남아 있고 백업 직후의 최신 사본을 전달할 수 있는 경우입니다.

| 확인한 대상 | 결과 |
| --- | --- |
| 원본 A | 설치와 관리자 준비, 수강 활성화, 과제 등록, 학생 로그인, IDE 연결과 Docker 채점에 성공했습니다. 정상 중지 후 백업을 생성했습니다. |
| 사전 중단 조건 | 자동 시작이 켜진 원본, 다른 백업 지문, 틀린 직전 기록 지문, 미래 시각과 추가 파일이 있는 사본을 각각 거부했습니다. |
| 교체 장비 B | 다른 시스템 식별자·부팅·TLS 인증서로 설치했습니다. 관리자 생성을 생략한 빈 `restore-pending` 상태에서 A의 기록과 사본을 확인했습니다. |
| 복원 직후 | 새 설치의 중지 상태, 백업 기록, 수업·수강·과제·제출과 파일 지문, 권한 이력 및 인증 폐기를 대조했습니다. |
| 학생 관점 | 새로 로그인해 IDE용 API에서 기존 코드 원본을 다시 받아 SHA-256을 확인했습니다. 재제출 후 학생 포털 응답과 IDE API에서 최신·이전 점수, 제출 ID와 코드 버전을 대조했습니다. |
| 다시 백업 | B를 정상 종료하고 처음 만든 백업에 두 접수가 모두 있는지 설치판의 `verify-backup`으로 확인했습니다. |

Apple Silicon 한 대에서 Ubuntu 24.04 ARM64 가상 서버 두 대를 순서대로 실행했습니다. 각 서버는 자체 systemd, Docker, Nginx, 설치된 Python과 Next.js를 사용했습니다. 외부 네트워크 없이 각 서버의 루프백 HTTPS에 접속했습니다. 실제 IDE 화면이나 별도 PC, Google 실계정, 실물 장비, x86-64에서의 장비 교체, 기관 DNS, 수업 운영 규모와 복구 시간은 이번 검증 범위에서 제외했습니다.

전달용 도구는 [설치 ZIP 네 개](assets/seat125/media.sha256)의 파일과 원본 목록을 확인합니다. `08ca712571a0`과 Google 연동판은 이번 교체 시험에서 원본 대조만 수행했습니다. 이전 판 `98d4db2c0858`은 [기존 교체 기록 및 별도 점검기](relocation.md)를 사용하세요. 기존 점검기의 안내문은 발행 당시 원고에 고정해 최근 온라인 도움말을 변경해도 발행 파일을 대조할 수 있게 했습니다.

## 시각 차이로 인한 중단

첫 시도에서 B의 복원 전 검사가 일반 백업 오류로 중단됐습니다. [중단 기록](assets/seat125/superseded.json)을 남기고 이전 표시 시각을 확인하는 진단을 추가했습니다. 재시험에서 B가 백업보다 약 19초 뒤처졌습니다. B의 시각을 변경하지 않고 기다린 후 대조했습니다. 실제 기관에서는 `clock`이 나오면 양쪽 서버의 시각 동기화를 확인해야 합니다. 이전 시점의 백업을 새로 만들거나 파일의 날짜를 조작하면 안 됩니다.

## 기록만 대조

저장소 루트에서 실행합니다. 소스, 결과, 웹·채점 설치판과 전달용 도구를 읽고 필요한 작은 파일을 메모리에서 조립합니다. Docker를 실행하거나 가상 디스크를 생성하지 않습니다. 마지막 명령은 제공한 매체와 검토한 입력·기록이 일치하는지 확인합니다.

```sh
set -eu
proof=docs/testing/assets/seat125
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd ../output && shasum -a 256 -c ../autograde/docs/testing/assets/seat125/media.sha256)
python3.12 -ISB scripts/build_transfer_check.py --media ../output \
  --verify ../output/Autograde-Ubuntu-Transfer --zip ../output/Autograde-Ubuntu-Transfer.zip
python3.12 -ISB tests/isolated/classroom_vm/check_server_move.py --media ../output \
  --verify "$proof/server"
```

지문은 전달자 인증을 대신할 수 없습니다. 배포 책임자가 별도 신뢰 경로로 승인한 파일을 사용하세요. 저장된 기록에는 합성 장비와 파일의 일회성 지문, 합계와 상태가 있습니다. 합성 로그인 값, 백업과 최신 자료 사본은 포함하지 않습니다.

## 다른 장비 조합으로 다시 검증하기 전

[회귀시험 기록](assets/seat125/regression.json)과 [자동 정리 결과](assets/seat125/storage.json)를 먼저 확인하세요. 아래는 같은 ARM64 표준판을 다시 시험할 때 사용합니다. Apple Silicon, 가상화 권한, Docker와 Ubuntu 준비에 필요한 네트워크, 승인된 기존 입력, 디스크 여유 48 GiB 이상이 필요합니다. `--node`는 시험 장비에 넣을 Linux ARM64 압축 파일입니다.

```sh
python3.12 -ISB tests/isolated/classroom_vm/check_server_move.py --media ../output \
  --node build/station55/node-v26.15.1-linux-arm64.tar.gz --output build/recheck-transfer
```

기존 결과가 있으면 새 출력 이름을 사용합니다. 시험 중 오류가 나면 출력 폴더 안에 있는 `serial.log`에서 마지막 완료 단계를 확인하세요. 임시 폴더의 디스크와 전송 파일은 공유하지 마세요. 준비 단계에서 만드는 Ubuntu 디스크에는 수업 데이터가 없습니다. 두 번째 장비는 첫 장비의 디스크를 재사용하지 않습니다. 전송용 디스크에는 합성 수업과 재로그인용 시험 값만 별도로 담고, B의 포털·인증서·채점 엔진은 독립적으로 설치합니다.

성공 기록을 다시 읽고 열린 파일을 확인한 뒤 전용 디스크와 임시 전송 사본을 자동 정리합니다. `summary.json`의 `scratch_removed=true`와 준비 기록의 `blank_disks_removed=true`를 확인하세요. 가상화 서비스에서 계속 사용하는 준비 파일은 보존합니다. 이번 시험은 준비된 디스크를 재사용해 수정 전후를 비교했고 성공 뒤 빈 디스크·두 쌍의 사본을 정리했습니다. 정리한 파일의 논리 크기와 실제 디스크 여유 변화는 [구분해 기록](../operations/build-storage.md#ubuntu-수업을-다른-서버로-옮기는-시험)합니다.
