# Ubuntu 24.04에서 원본을 열 수 없는 상황의 복원 확인 · R10.49.61

[담당자용 백업 절차](../operations/final-backup-61.md) · [복사본 대조와 반납 전 확인표](../operations/backup-copy-61.md) · [요약 파일 지문](assets/ubuntu-dr71/SHA256SUMS)

## 반납 결정

[추가 시험](ubuntu-station-61.md#ubuntu-2404-x86-64-에뮬레이션-결과)에서 Ubuntu x86-64 가상 장비에 두 판을 설치해 서비스 시작과 백업 명령, 복원 뒤 재제출까지 확인했습니다. 아래 컨테이너 시험에서 남았던 항목 가운데 실물 장비 확인은 여전히 필요합니다.

사전에 중지한 원본에서 최종 기록을 발급하고 별도 대장을 유지한 경우를 시험했습니다. 원본 접근은 복원 도중에 차단했습니다. **대장 발급 이후의 변경은 새 설치에서 자동으로 확인할 수 없습니다.** 예고 없이 원본을 잃었거나, 계속 쓰기가 있었거나, 별도 대장이 없으면 이 절차로 반납을 승인하지 않습니다.

| 환경 | 확인한 내용 | 남은 확인 |
| --- | --- | --- |
| [Ubuntu ARM64 가상 장비](assets/ubuntu-dr71/verified.json) | 표준판과 Google 연동판을 각각 설치하고 수업에 접속했습니다. 요청을 받는 서비스와 채점기를 실행하고 새 설치에서 복원한 뒤 재제출했습니다. | 실제 실습실 PC, 외부 접속, 브라우저와 IDE의 화면 조작, 실계정 Google 로그인 |
| [Ubuntu x86-64 에뮬레이션](assets/ubuntu-dr71/amd64.json) | 네트워크를 끊은 시험 컨테이너에서 두 판의 패키지를 설치하고 복원 라이브러리와 설치된 배포 도구를 호출했습니다. 삭제된 수업 1건을 포함한 파기 이력, MFA 변경, 확장 승인 취소와 파일 일치를 대조했습니다. | 전체 설치 증빙이 없는 시험 환경이라 최상위 명령은 실행을 거부했습니다. 실기 설치, 서비스 시작과 수강생 제출 시험이 필요합니다. |
| [복사본 전용 대조](assets/ubuntu-dr71/copy.json) | 합성 자료로 만든 두 판의 복사본을 별도 Ubuntu ARM64 가상 장비로 옮겼습니다. 정상 자료, 틀린 기록 지문, 틀린 백업 지문, 다른 판의 설정, 잘린 백업, 바뀐 파기 이력을 판별했습니다. | 대장을 보관한 사람이 정당한 권한을 갖는지, 그 기록이 최신인지와 설치 경로가 일치하는지는 별도로 검토합니다. |

## 재제출 시험

[표준판](assets/ubuntu-dr71/standard.json)과 [Google 연동판](assets/ubuntu-dr71/google.json) 모두 모의 학생이 처음에 60점, 다시 제출해 100점을 받았습니다. 이 시점의 백업과 기록에 공식 접수·채점·공개 각 2건, IDE 저장본 2건과 승인된 확장 1건이 있었습니다. 복원 중 원본 경로 접근을 차단하고, 교체 설치에서 복원 연습과 복원을 실행했습니다. 실제 승인 단계는 합성 입력으로 대신했습니다.

재기동 후 학생의 과제 파일과 개별 PDF 다운로드 이력, IDE 저장본과 확장 이력을 확인했습니다. 재제출 후 최신 점수 60점과 이전 최고점 100점이 구분됐습니다. 가상 장비의 외부 접속 점검은 네트워크가 격리되어 경고로 남았습니다.

**오류 시험은 두 종류입니다.** 실행 중에는 판마다 잘못된 백업 지문, 백업 후 추가 파일, 기록 경로 재사용, 잘못된 기록 지문, 변경된 파기 대장, 다른 백업 ID로 승인, 중복 복원을 각각 거부했습니다. 별도로 [검증기 시험](assets/ubuntu-dr71/negative.json)에서 누락되거나 서로 맞지 않는 보고서와 종료 기록 150건을 거부했습니다. 후자는 수업 중 발생한 사고 건수가 아닙니다.

## 개발자가 재현하는 순서

저장소 최상위에서 실행합니다. 배포용 ZIP과 확인 도구는 [배포 지문](assets/ubuntu-dr71/delivery.json)으로 재대조할 수 있습니다. 미서명 내부 평가본이며 이 지문으로 발행자 신원을 확인할 수 없습니다.

```sh
media=$(cd ../output && pwd -P)
ops="$media/Autograde-Intake-R10.49.61/Autograde-Server-Operations-R10.49.61.zip"
check="$media/Autograde-CheckCopy-R10.49.61"
python3.12 -ISB scripts/build_continuity.py --operations "$ops" --copy-check --output "$check" --check
```

새로 조립할 때만 마지막 `--check`를 빼고 새 출력 폴더를 지정합니다. 기존 `Autograde-Continuity.pyz`와 서버 ZIP은 그대로 유지합니다.

Apple Silicon 개발 장비에서 [기존 Ubuntu 시험](ubuntu-ide-61.md#개발-환경에서-재현)과 같은 오프라인 설치 매체, .61 두 판의 설치 ZIP, `Autograde-Continuity-R10.49.61.zip`, 지정한 Node.js 아카이브가 필요합니다. 시험마다 새 결과 경로를 지정하세요.

```sh
vm=tests/isolated/classroom_vm
run="$PWD/build/ubuntu-recovery-$(date +%Y%m%d-%H%M%S)"
python3.12 -ISB "$vm/ide_rehearsal.py" "$run" --final-only --media "$media" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
python3.12 -ISB "$vm/ide_rehearsal.py" "$run" --final-only --media "$media" --verify
```

`--verify`는 원래 가상 장비 로그, 보고 디스크와 파일 지문을 읽어 확인합니다. 출력은 JSON이며 진행 메시지는 별도 표준 오류로 갑니다. 요약 파일만 받은 경우에는 이 검증을 할 수 없습니다. 복사본 대조는 별도 시험입니다. 수령 장비에서 [담당자용 안내](../operations/backup-copy-61.md)를 따라 복사한 위치를 검사하세요.

x86-64 시험은 로컬 Docker의 Ubuntu 24.04와 지정된 Node.js 아카이브를 사용합니다. 빈 운영체제의 패키지 준비에만 네트워크를 사용하고 수업 시험에는 호스트 폴더와 Docker 소켓을 연결하지 않습니다.

```sh
python3.12 -ISB tests/isolated/check_amd64_final_backup.py \
  --kits "$media/Autograde-Server-R10.49.61" \
  --tool "$media/Autograde-Continuity-R10.49.61/Autograde-Continuity.pyz" \
  --node "$PWD/build/python-professor-check/post18/ubuntu/node-v26.15.1-linux-x64.tar.gz" \
  --output "$PWD/build/amd64-recovery-$(date +%Y%m%d-%H%M%S).json"
```

## 시험용 저장 공간

`--final-only`는 새로 준비한 Ubuntu 기본 디스크만 사용합니다. 검증을 마치면 시험용 복제본과 입력 TAR를 먼저 정리하고 결과를 재검사합니다. 준비 당시의 디렉터리와 파일 목록, 소유자, 장치, 크기와 수정 시각을 다시 확인한 뒤 기본 디스크를 정리합니다. 중단됐거나 예상하지 못한 파일이 있으면 해당 작업 폴더를 보존합니다. 이번 x86-64 성공 실행의 임시 TAR와 컨테이너 쓰기 계층은 총 2,940,084,224바이트였습니다. 복제본, 희소 파일과 공유 계층의 논리 크기는 실제 여유 공간 증가량과 다릅니다.

이번 실행에서 마지막으로 정리한 기본 디스크와 준비 파일의 논리 크기는 17,259,067,254바이트였습니다. 이 단계를 전후해 개발 PC의 여유 공간은 6,641,831,936바이트 늘었습니다. 다른 작업과 공유하는 디스크에서 관측한 값이며, 앞서 정리한 두 가상 장비의 복제본과 x86-64 시험 용량을 여기에 더하지 않습니다. ARM64 시험 폴더에는 재검사 자료 약 4.3MB가 남았습니다.

## 회귀시험

기존 설치·갱신·40명 시험 결과를 다시 읽어 각각 104건, 106건, 60건의 오류 탐지 결과가 이전 기록과 일치함을 확인했습니다. Python 3.12 개발 환경에서 원본 설치 자료를 지정해 아래 9개 모듈의 220개 시험이 모두 통과했습니다. 원본 설치 자료가 없으면 일부 시험을 건너뛰므로 통과 건수와 건너뛴 건수를 함께 확인합니다.

```sh
AUTOGRADE_SOURCE_TEST_KITS="$media" PYTHONPATH=".:src:tests/integration" \
  python3.12 -B -m pytest -p no:cacheprovider -q \
  tests/unit/test_continuity_records.py tests/unit/test_final_backup_tool.py \
  tests/unit/test_qa_run.py tests/unit/test_final_vm_evidence.py \
  tests/unit/test_ubuntu_ide_release.py tests/unit/test_ubuntu_board_release.py \
  tests/unit/test_ubuntu_field_release.py tests/unit/test_ubuntu_seat_release.py \
  tests/unit/test_server_setup.py
```

최종 증빙에는 합성 자료로 확인한 결과와 배포 지문만 포함합니다. 원시 로그, 백업 본문, 학생별 기록과 인증 설정은 배포하지 않습니다.
