# 수업 준비 점검판의 기관 인수와 현장 검증

**2026년 12월 30일 · `e0d6c0c18db4` · 표준판과 Google 연동판 · 기관 검토용**

[전산 담당자 절차](../operations/readiness-update.md#인수와-현장-점검) · [수업 개요에서 확인할 내용](../operations/lesson-monitor.md) · [출하 판단](../operations/commercial-readiness.md) · [사본 정리](../operations/build-storage.md)

**현장에서는 [점검 도구 2판](field-review.md)을 사용하세요.** 아래 1판 기록은 서버와 명령 검증에 사용합니다. 2판은 결과 교체 시 확인 표시 초기화와 5분 만료 판정을 추가했습니다.

## 기록과 배포 파일 대조

먼저 검증한 저장소에서 아래 명령을 실행합니다. 파일을 읽기만 하며 가상 서버나 컨테이너를 만들지 않습니다. 배포 자료 없이 기록만 확인하려면 `media=` 앞에서 마치세요.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade180"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_readiness_delivery.py
media="$(cd ../output && pwd -P)"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_readiness_delivery.py --media "$media"
```

`passed=true`는 저장한 증거가 서로 일치한다는 뜻입니다. `live_installations=0`을 확인하세요. 매체를 지정하면 `media_checked=true`여야 합니다. 인수 단계의 Ubuntu AMD64 검사는 항상 필요합니다. `amd64_included`는 별도 에뮬레이션 서버 시험을 뜻합니다. `--include-amd64`는 최초 다중 스레드 설정의 두 판 기록이 모두 있을 때만 성공합니다. [단일 스레드 재시험](#amd64-설치-중단과-재시험)은 별도 명령으로 확인합니다.

## 무엇을 확인했나요?

[자동 시험 633건](assets/grade180/verified-tests.json)이 모두 통과했습니다. Mac 현장 시험에서 정리한 작업 파일은 총 3,889,679,677바이트입니다. [같은 경로에서 다시 검사](assets/grade180/site-reuse.json)했을 때 네 조합 모두 설치를 반복하지 않았고 결과 파일과 검증 기록도 그대로였습니다. 정리한 크기는 파일의 논리 크기 합계입니다.

| 대상 | 확인한 동작 | 근거 |
| --- | --- | --- |
| 기관 인수 | Mac과 Ubuntu 24.04 두 아키텍처에서 표준판·Google 연동판의 신규 설치와 갱신 자료 준비 12가지 조합. 잘못된 공개키 지문과 기존 경로 덮어쓰기 거절, 원본 보존, 임시 키와 환경 정리 | [Mac](assets/grade180/intake-macos.json) · [ARM64](assets/grade180/intake-arm64.json) · [AMD64](assets/grade180/intake-amd64.json) |
| 오프라인 사용 | 인수와 현장 안내 각 64가지 배치에서 키보드 이동과 인쇄 확인. 외부 요청 없이 실행. 현장 안내에서 잘못된 결과를 판별하고 관리자 점검과 담당 교수자 확인을 별도로 요구 | [인수 안내](assets/grade180/intake-guide.json) · [현장 안내](assets/grade180/site-guide.json) |
| Mac 새 설치 | 오프라인 화면에 표시한 Bash 명령으로 판 불일치, 파일만 확인, 내부 8개와 로컬 HTTPS 8개 경로 정상, 서비스 중지를 구분 | [표준판](assets/grade180/site-standard.json) · [Google 연동판](assets/grade180/site-google.json) |
| Mac 갱신 | 이전 설치판을 거부하고 같은 판 갱신 후 검사. 내부는 정상이지만 HTTPS의 `api_route`만 503인 상황을 재현하고 복구 후 재검사 | [표준판](assets/grade180/change-standard.json) · [Google 연동판](assets/grade180/change-google.json) |
| Ubuntu 24.04 ARM64 | 두 판 각각 별도 가상 서버에서 갱신·복귀, 전환 중단 복구와 새 설치. 기본 디스크와 시험용 디스크 자동 정리 | [표준판](assets/grade180/pair/standard/summary.json) · [Google 연동판](assets/grade180/pair/google/summary.json) · [정리](assets/grade180/pair/result.json) · [결과 재사용](assets/grade180/arm64-reuse.json) |

두 Ubuntu 인수 시험은 컨테이너에서 도구 준비에만 네트워크를 사용했습니다. 서버 기동 시험은 위의 가상 서버 기록으로 확인합니다. Mac 현장 시험의 장애는 전용 루프백 프록시에서만 발생시켰습니다. 기관 설정은 변경하지 않았습니다.

### Ubuntu 수업 시험

- 두 시험 학생이 `abc69d6ee0b9`에서 제출하고 갱신 후 다시 제출했습니다. 점수는 각각 100→60점과 60→100점이었습니다. 갱신과 복귀 후 최신 제출물과 최고점 제출물, 개인 자료와 보고서 이력, 미공개 성적표 초안을 대조했습니다. 사용 중인 데이터가 백업보다 새로우면 전환이 양방향 모두 중단됐습니다.
- 프로그램 이동 직후 전환을 중단했습니다. `UPD-RECOVER` 안내에 따라 복구한 후 기존 서비스와 수업 정보를 다시 확인했습니다.
- 별도 빈 폴더에서 새 설치 후 Python 과제 수령과 재제출로 최신 60점과 이전 최고 100점을 확인했습니다. 관리자 점검의 시험 인증서 만료 예고가 담당 교수자의 수업 개요에 표시됐고 관리자 세부 상태 조회는 거부됐습니다. [같은 조건의 Mac 수업 기록](course-submission-readiness.md)과 대조했습니다.

기관 공급용 서명은 없으며 시험에만 임시 서명과 모의 Google 인증을 사용했습니다. 교내망, 실물 학생 PC의 교대, 실제 Google 서비스, 기관별 배포권과 기관 장비의 동시 수용 인원은 별도 검수가 필요합니다. [최신판 40명 재제출과 관리자 점검](readiness-class.md)은 별도 시험이며 [이전 판의 기록](gradebook-class.md)과 구분합니다.

## AMD64 설치 중단과 재시험

[첫 시험 기록](assets/grade181/amd64-first-attempt.json) · Ubuntu 24.04 AMD64를 Apple Silicon에서 QEMU로 실행했습니다. 표준판의 설치 전 검사를 통과했으나, 갱신에 필요한 직전 판 `abc69d6ee0b9`의 `install`에서 `npm failed`와 `SIGSEGV`가 기록되고 종료 코드 1을 받았습니다. 당시 게스트 내 여유 공간은 13,748MiB였습니다. 전환을 시작하지 않았으며 원인은 미확인입니다. 기관 장비에서 이전 판을 새로 설치하다가 실패했다면 작업을 멈추고 원본·로컬 로그와 실패 경로를 보존하세요. 새 설치 도중의 실패에 갱신 복구 명령을 사용하지 않습니다. 지원 요청에는 설치판·운영체제·실패 단계·오류 분류만 포함합니다.

[두 번째 시험 기록](assets/grade184/amd64-retry.json) · 표준판에서 QEMU TCG 호스트 스레드를 `multi`에서 `single`로 바꿨습니다. 가상 CPU는 Nehalem 2개로 유지했습니다. 이전 판 설치, 전환 전후 내부 HTTPS, `e0d6c0c18db4` 전환과 데이터·설정·파일 대조를 마쳤습니다. 이후 수업 준비 항목 다섯 개 중 적어도 하나가 정상 조건을 만족하지 못해 `seat_lesson.py` 176행에서 종료 코드 1로 중단됐습니다. 채점 작업자·Next.js·포털·예제 검증·내보내기 각각의 상태는 남아 있지 않습니다. 해당 시험의 입력 파일과 로그 지문을 다시 대조했습니다. 점검 요청 후 `checking=false` 응답을 받았으므로 전체 600초 대기 한도를 넘긴 실패는 아닙니다. 개별 검사 시간 초과 여부나 특정 구성품 오류는 확인할 수 없습니다. [새 지원 요약](portal-support-review.md)에는 항목별 사유를 넣었습니다. 기존 시험 기록에는 소급되지 않습니다. 복귀, 새 판 신규 설치와 Google 연동판은 이 시험에서 확인하지 못했습니다. 가상 서버의 종료를 확인했습니다.

[개발 소스의 점검 이력](operations-history.md)은 탭을 닫은 후에도 완료한 점검의 항목별 상태와 단계별 시간을 남깁니다. 새 소스에서 실제로 재현한 포털 파일 지연을 위 두 실패의 원인으로 추정하지 않습니다.

**두 번 실패한 경로를 보존합니다.** 두 실패의 단계가 다릅니다. 새 출력 경로를 추가하거나 실패 기록과 임시 디스크를 삭제해 시험 횟수를 초기화하지 않습니다. AMD64 운영 승인 전 실물 Ubuntu 장비에서 상태별 결과와 갱신·복귀, 신규 설치를 두 판 모두 확인해야 합니다.

아래 명령은 단일 스레드 두 판의 완료 기록을 읽기만 합니다. 현재 실패 기록으로는 통과하지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
python3.12 -ISB tests/isolated/classroom_vm/check_readiness_serial.py \
  --media "$media" --output "$PWD/build/grade180/x86" --verify
```

후속 시험용 [진단 코드](../../tests/isolated/classroom_vm/check_readiness_diagnostics.py)는 원래 판정식을 유지하고 실패했을 때 항목·상태·분류만 출력한 뒤 예외를 다시 전달합니다. 자유 형식 응답이나 학생 자료를 출력하지 않습니다. [단위 시험](../../tests/unit/test_readiness_diagnostics.py)으로 분류와 실패 이력 보존을 확인했습니다. 진단용 명령도 `--verify` 전용입니다. 기존 실패 기록에서 누락된 상태를 복원할 수 없습니다.

## 변경 후 재시험

### 안내 화면만 바꿨을 때

Chrome과 전용 Python 환경이 있는 개발용 Mac에서 해당 화면만 다시 검사합니다. 저장한 이전 지문은 변경하지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
python="$PWD/.cache/asgi-acceptance/bin/python"
"$python" -IB tests/isolated/check_readiness_handoff.py --media "$media" \
  --desk "$media/Autograde-Portal-Intake-e0d6c0c18db4" --arch guide
"$python" -IB tests/isolated/check_readiness_site_guide.py --media "$media"
```

인수 도구를 바꾼 경우에만 첫 명령을 `python3.12 -ISB`로 실행하며 `--arch guide`를 `--arch macos`, `--arch arm64`, `--arch amd64`로 바꿔 한 번에 한 환경씩 시험합니다. Ubuntu는 지정된 컨테이너 이미지가 필요합니다.

### 설치와 갱신을 다시 시험할 때

Mac 현장 검사에서는 [같은 시험 환경](gradebook-delivery.md#mac-현장-점검-재시험)을 준비합니다. 각 조합에서 이전 시험 경로가 있으면 `run`에 그대로 지정하세요. 새 환경에서만 `run=$(mktemp -d /private/tmp/aglab.XXXXXXXX)`로 처음 한 번 만들고 경로를 기록합니다. `mode`는 `install` 또는 `update`, `edition`은 `standard` 또는 `google`입니다.

```bash
set -eu
umask 077
mode=install
edition=standard
media="$(cd ../output && pwd -P)"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
"$PWD/.cache/asgi-acceptance/bin/python" -IB tests/isolated/check_readiness_field.py \
  --mode "$mode" --operator "$edition" --media "$media" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "$run/test"
```

Ubuntu 전체 시험이 필요할 때만 [가상 서버 준비](ubuntu-connection-update.md#변경-후-재시험)를 먼저 확인합니다. 다른 설치나 가상 서버가 실행 중이면 기다립니다. 동일 경로로 다시 실행하면 완료 기록을 재사용합니다. `--verify`로 저장한 자료를 대조할 때는 `--node`와 `--work`를 모두 생략합니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
run="$PWD/build/grade180"
vm=tests/isolated/classroom_vm/check_readiness_ubuntu.py
python3.12 -ISB "$vm" --media "$media" --cpu arm64 --output "$run/pair" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
```

ARM64 준비 중 출력한 `--resume` 지문을 보관합니다. 중단된 작업이 실제 종료된 뒤 원래 명령의 `--node`와 경로를 `--resume`과 해당 지문으로 교체하세요. [정리 재개 방법](../operations/build-storage.md#수업-갱신-시험의-임시-디스크)을 따르고 작업 중인 파일과 백업은 지우지 않습니다.
