# Ubuntu 첫 수업 설치와 교체 서버 복원 검증

[AMD64 사전 빌드 설치와 복원](first-class-prebuilt-x86.md) · [설치 담당자 절차](../operations/first-class-ubuntu.md) · [비상 복구 절차](../operations/first-class-recovery.md) · [Mac 시험](first-class-install.md) · [정리 기준](../operations/build-storage.md#첫-수업-ubuntu-시험)

2026년 12월 29일, 검토판 `7b9bba1fb0d4`에 합성 분반과 학생 두 명을 등록했습니다. Apple Silicon Mac에서 표준판과 Google 연동판에 각각 Ubuntu 24.04 ARM64 원본과 교체 VM을 배정했습니다. 동시 실행이나 학교망 연결 없이 한 대씩 시험했습니다.

| 구분 | 확인 결과 |
| --- | --- |
| [표준판 AMD64](assets/seat154/media/standard-amd64.json) · [Google 연동판 AMD64](assets/seat154/media/google-amd64.json) | 설치 ZIP 제작과 목록 대조, 모든 항목 읽기, 오프라인 `START.html` 점검. 이 단계는 매체 검사까지입니다. [후속 AMD64 시험과 미해결 오류](first-class-x86.md)를 확인하세요. |
| [표준판 ARM64](assets/seat154/media/standard-arm64.json) · [Google 연동판 ARM64](assets/seat154/media/google-arm64.json) | 같은 ZIP 검사를 마치고 해당 판의 서버·설치기·런타임으로 VM에서 아래 절차를 진행했습니다. |
| [표준판](assets/seat154/hosts/standard/summary.json) · [Google 연동판](assets/seat154/hosts/google/summary.json) | 관리자 등록 전 기동을 거부하고 등록 중단 후 재개했습니다. systemd 255, Docker 29.1.3, Nginx HTTPS, 내부 경로, 관리자 MFA를 확인했습니다. |
| 최초 실습 | 교수자용 모의 수업 자료를 받아 두 학생의 명단, 개인 PDF와 성적, 비공개 항목을 확인했습니다. IDE API로 첫 학생이 Python 정답을 제출해 100점을 받고 백업했습니다. |
| [교체 장비 시험](assets/seat154/hosts/result.json) | 원본 데이터 디렉터리를 전달하지 않았습니다. 백업과 복구 기록, 시험용 접근 정보를 전달했습니다. 교체 장비의 기기 ID와 인증서가 달랐습니다. 복원 전후의 증빙 다섯 개를 대조했습니다. |
| 복원 후 | 관리자 MFA 재확인, 두 학생의 파일과 성적 분리, 첫 학생 재제출 후 최신 60점과 이전 최고 100점, 다른 학생 미제출, 재백업에서 접수 기록 두 개를 확인했습니다. |
| 거부 시험 | 가동 중인 서비스, 백업 지문 불일치, 잘못된 복구 준비 기록과 파기 이력, 누락되거나 일치하지 않는 접근 검토를 차단했습니다. |

학생용 데스크톱 IDE 조작, 실물 장비와 별도 백업 매체, 학교망, 외부 Google 로그인과 Classroom은 이 시험에 포함되지 않습니다. 접근 검토는 모의 승인입니다. 발행자 서명 및 운영 승인은 남아 있습니다.

**시험에서 고친 문제** · SQLite를 중지한 뒤 읽기 전용 연결을 열어도 WAL 보조 파일이 생성돼 원본 변경 검사가 실패했습니다. 복구 도구에서만 미반영 WAL과 저널을 검사하고 중지된 DB를 변경 없이 읽도록 수정했습니다. 서버 가동 중 내보내기는 계속 커밋된 WAL을 읽습니다. 점수는 숫자 값으로 비교하며 다른 필드의 형식과 기기·파일 지문은 계속 검사합니다.

[설치판 267건](assets/seat154/publication.json) · [복구 255건](assets/seat154/recovery.json) · [전달 도구 50건](assets/seat154/handoff.json) · [가상 서버 검증 및 정리 39건](assets/seat154/guest.json)이 통과했습니다. 묶음 간 중복 검사가 있습니다. 정리 대기 등 마지막 검증기 수정은 단위 시험과 저장된 기록 재검증으로 확인했습니다.

## 기록만 대조

저장소 루트에서 실행합니다. VM이나 설치 파일이 필요 없습니다. [이전 변경분](assets/seat154/previous.diff)은 임시 복사본에만 역으로 적용해 과거 시험 당시의 입력을 대조합니다. 이전 코드를 실행하지 않습니다.

```bash
set -eu
proof=docs/testing/assets/seat154
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_current_portal_records.py
```

## 설치 원본 대조

개발 PC에 원본 매체가 있을 때만 실행합니다. 검토판의 설치기, 운영 묶음, 두 복구 도구와 네 가지 조합의 목록을 대조하고 원본·교체 서버의 입력과 실행 기록을 재검증합니다. ZIP이나 VM 사본을 만들지 않습니다.

```bash
set -eu
media=$(cd ../output && pwd -P)
r=7b9bba1fb0d4
python3.12 -ISB scripts/build_publication_operations.py --release "$r" --media "$media" --verify "$media/Autograde-Ubuntu-Operations-$r.zip"
python3.12 -ISB scripts/build_publication_handoff.py catalog --release "$r" --media "$media" --catalog "$media/Autograde-Ubuntu-Delivery-$r" --check
python3.12 -ISB scripts/build_first_class_recovery.py --media "$media" --verify "$media/Autograde-Ubuntu-Recovery-$r"
python3.12 -ISB tests/isolated/classroom_vm/check_first_class_ubuntu.py --media "$media" --output "$PWD/docs/testing/assets/seat154/hosts" --verify
```

## 설치 안내 화면

표준판과 Google 연동판의 두 CPU 조합을 한 개씩 만들어 대조합니다. Chrome 159에서 375px·1366px와 밝은·어두운 테마 조합 16개로 가로 넘침, 관리자와 모의 수업 안내, 수업·백업 링크 이동을 확인했습니다. 이번에 만든 ZIP 4개 651,689,474바이트는 검증 직후 차례로 삭제했습니다.

Playwright 동기 API와 Chrome이 있는 환경에서 실행합니다. 같은 작업이 중단됐다면 기존 `run` 경로를 사용해 마지막 명령만 다시 실행합니다.

```bash
set -eu
media=$(cd ../output && pwd -P)
run=$(mktemp -d "$PWD/build/first-media.XXXXXXXX")
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_first_class_media.py --media "$media" --output "$run/inspection"
```

## 실제 VM 재시험

설치·채점·복구 동작을 바꿨을 때만 진행합니다. Apple Silicon, Virtualization.framework, Docker, Ubuntu 시험 도구와 지정한 ARM64 Node.js 아카이브가 필요합니다. 준비 단계에서 운영체제 패키지를 가져옵니다. 시험 중 게스트는 루프백만 사용하며 실제 수업 데이터를 넣지 않습니다.

```bash
set -eu
media=$(cd ../output && pwd -P)
parent=$(mktemp -d "$PWD/build/first-ubuntu.XXXXXXXX")
trial="$parent/hosts"
printf '%s\n' "$trial"
python3.12 -ISB tests/isolated/classroom_vm/check_first_class_ubuntu.py \
  --media "$media" --output "$trial" --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz" --wait 86400
```

`Prepared · --resume` 뒤의 64자리 값과 `trial` 절대 경로를 기록합니다. 새 경로를 만들지 말고 같은 터미널에서 아래 절차 중 하나만 진행합니다.

- `result.json` 작성 전 중단되면 원인을 해결하고 마지막 명령에서 `--node`와 파일명을 `--resume`과 기록한 64자리 값으로 교체합니다. 성공한 판은 대조하고 재사용합니다.
- `result.json`을 기록한 뒤 이전 실패 사본만 열려 있으면 최대 24시간 기다립니다. 작업이 종료된 후에도 `pending-*.json`이 있으면 아래 정리 명령을 실행합니다. VM을 기동하지 않습니다.

```bash
python3.12 -ISB tests/isolated/classroom_vm/check_first_class_ubuntu.py \
  --media "$media" --output "$trial" --cleanup --wait 86400
```

`trial_disks_removed`와 `blank_disks_removed`는 통과한 원본·교체 서버 네 대와 공통 준비 디스크를 가리킵니다. 실패 사본은 별도 기록으로 관리합니다. 이번 시험의 이전 표준판 진단 디스크 한 개는 결과 기록 시점에 macOS 가상화 프로세스가 열고 있어 별도 정리를 기다렸습니다. 해당 프로세스를 강제로 종료하거나 실패 기록을 직접 삭제하지 마세요.
