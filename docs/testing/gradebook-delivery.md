# 수업 서버 인수와 현장 점검 검증

**2026년 12월 30일 · `abc69d6ee0b9` · 기관 검토용**

[전산 담당자 절차](../operations/gradebook-delivery.md) · [출하 판단](../operations/commercial-readiness.md) · [설치와 성적표 복원](gradebook-install.md) · [보관 용량 확인](../operations/build-storage.md)

## 기록과 배포 파일 대조

`abc69d6ee0b9`의 소스 목록과 배포 파일은 당시 지문으로 대조합니다. 현재 작업 폴더에서 달라진 서버 파일 4개는 [수업 준비 점검판](course-submission-readiness.md)의 지문으로 따로 확인합니다.

검증에 사용한 저장소 루트에서 일반 사용자로 실행합니다. 수업 서버, 가상 서버 또는 Docker를 실행하지 않습니다. 조회만 필요하다면 `python3.12 -ISB tests/isolated/check_gradebook_delivery.py`만 사용해도 됩니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade176"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB tests/isolated/check_gradebook_baseline.py
media="$(cd ../output && pwd -P)"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_gradebook_baseline.py --media "$media"
python3.12 -ISB tests/isolated/check_gradebook_delivery.py --media "$media"
```

확인할 값은 `passed: true`, `media_checked: true`, `live_installations: 0`입니다. `production_approved`와 `publisher_verified`는 항상 `false`입니다. 검토용 Git 번들의 식별자와 운영 서버의 브랜치는 별도로 관리합니다. 이 절차는 전달받은 기록을 대조합니다. 현재 운영 서버가 정상인지는 [현장 점검](../operations/gradebook-delivery.md#3-현장-점검)으로 따로 확인하세요.

## 검증한 사용자 흐름

| 담당자 | 수행한 작업 | 확인 결과 |
| --- | --- | --- |
| 자료 인수 | [Mac](assets/grade176/intake-macos.json), Ubuntu 24.04 [ARM64](assets/grade176/intake-arm64.json)·[AMD64](assets/grade176/intake-amd64.json) 컨테이너에서 표준판·Google 연동판의 처음 설치와 갱신 준비 | 총 12가지 조합에서 준비 완료. 틀린 공개키 지문과 기존 폴더 덮어쓰기 거부. 임시 키를 사용한 모의 인수이며 시험 개인키와 준비 폴더 정리 |
| 신규 설치 | Apple Silicon Mac에서 [표준판](assets/grade176/site-standard.json)과 [Google 연동판](assets/grade176/site-google.json) 설치 후 현장 점검 화면의 Bash 명령 실행 | 한글과 공백이 포함된 경로 처리. 다른 판 거부. 파일만 대조한 상태와 내부 8개·HTTPS 8개 정상 상태를 구분. 전체 중지 후 양쪽 8개씩 실패 표시 |
| 기존 설치 갱신 | `6927bcf50145`에서 같은 판으로 전환. [표준판](assets/grade176/change-standard.json)과 [Google 연동판](assets/grade176/change-google.json) 모두 이전 버전 거부, 백업 복원 연습 2회, 갱신과 접속 장애 복구 | 시험용 Nginx의 IDE 경로 하나만 HTTP 503으로 변경. 내부 8개 성공과 HTTPS 1개 실패를 구분하고 조치 안내를 확인. 원래 설정으로 복원 후 16개 모두 통과 |
| 오프라인 안내서 | [인수 화면](assets/grade176/intake-guide.json)과 [현장 점검 화면](assets/grade176/site-guide.json)을 Chrome에서 각각 64개 조합으로 확인 | 키보드 탐색과 인쇄 확인. 외부 요청 0건. 현장 점검 화면에서 판별로 잘못된 입력 10건을 거부. [넓은 화면](assets/grade176/guide/site-1366.png) · [모바일 화면](assets/grade176/guide/site-390.png) |

시험용 명단과 별도 HTTPS 인증서, 임시 서명 키, 모의 Google 인증 제공자를 사용했습니다. 실제 공급사 서명·발행, 학교 계정·교내망, 교체 장비의 전원 차단과 실습실의 학생 교대는 기관별 확인 사항입니다.

## 저장 공간과 재시도

- [Mac 현장 점검 4건](assets/grade176/site-reuse.json)의 설치 사본과 임시 자료 3,889,461,183바이트를 정리했습니다. 같은 명령으로 입력과 기록을 다시 읽어 새 설치가 생기지 않고 두 기록 파일이 변경되지 않는 것을 확인했습니다.
- Ubuntu ARM64는 [두 판의 결과](assets/grade176/pair/result.json)를 확인한 뒤 기본 디스크와 시험 사본을 정리했습니다. 논리 크기 합계는 52,125,831,650바이트입니다. [같은 명령으로 재실행](assets/grade176/arm64-reuse.json)했을 때 `reused`가 `true`였습니다. 새 시험을 시작하기 전에 부팅 도구의 Swift 빌드와 서명 검증을 먼저 수행하도록 보완했고, 그 사전 검사만 따로 실행해 임시 실행 파일이 정리되는 것도 확인했습니다.
- [회귀시험 433건](assets/grade176/verified-tests.json)이 통과했고 건너뛴 시험은 없습니다. 재시도 중 기존 사본이 바뀌거나 링크가 생긴 경우 보존하는 시험을 포함합니다. 사용하지 않는 [이전 pytest 캐시](assets/grade176/pytest-cleanup.json)도 정리했습니다. 마지막 실패 기록은 유지했습니다.
- 위 크기는 시험별로 처리한 **파일의 논리 크기**입니다. 디스크의 실제 여유 공간과 다를 수 있습니다. 재생성에 필요한 원본 ZIP·빌더·의존성, 다른 사용자의 자료와 실행 중인 가상 디스크는 포함하지 않습니다.

## Ubuntu 수업 서버

[ARM64 표준판](assets/grade176/pair/standard/summary.json)과 [ARM64 Google 연동판](assets/grade176/pair/google/summary.json)은 Ubuntu 24.04에서 다른 부팅 기록으로 검증했습니다. 각 판에서 독립된 합성 수업과 실제 채점 작업자 두 개를 사용했습니다.

- 성적표 공개본 3개와 비공개 복원 초안, 학생 2명의 비율 표시, 숨김 열 제외 및 재공개를 확인했습니다. 초안이 있는 상태에서는 복귀 계획과 실제 프로그램 복귀가 모두 거부됐습니다.
- 늦게 받은 답안까지 4건을 보존했습니다. 마지막 제출 점수는 각각 60점과 100점, 이전 최고점은 100점과 60점입니다. 개인 자료, 실습 보고서, 기존 IDE 연결 해제 상태도 대조했습니다.
- 오래된 백업 거부와 전환 도중 중단을 재현했습니다. 복구가 필요한 상태를 확인하고 명시적으로 복구한 뒤 정상 접속과 데이터 보존을 재검사했습니다.

Ubuntu 24.04 AMD64 에뮬레이션에서도 [표준판](assets/grade176/x86/standard/summary.json)과 [Google 연동판](assets/grade176/x86/google/summary.json)이 같은 항목을 통과했습니다. 두 번 모두 복귀 후 이미 만료된 기기의 연결 요청은 거부됐습니다. 전환 도중 중단된 상태에서는 복구가 필요하다는 진단을 표시했고, 복구 후 기존 제출 4건과 보고서 버전 2건을 확인했습니다. AMD64 호스트의 임시 파일 477,370,494바이트가 정리됐고 [같은 명령을 반복](assets/grade176/amd64-reuse.json)해도 VM이 시작되지 않고 네 개의 기록이 유지됐습니다.

시험 종료 후 이 작업의 로컬 `build/grade176` 할당량은 160KiB였습니다. 이전 작업의 [구버전 사본 정리](../operations/build-storage.md#구버전-시험-사본을-정리했을-때)는 별도로 집계했습니다. 검수 자료의 `00-Autograde.html`에서 9개 로컬 안내와 3개 위치 링크를 확인했습니다. 화면 폭 320~1920px, 밝은 테마와 어두운 테마 24개 조합에서 가로 넘침이 없었습니다.

## 화면과 인수 재시험

시험용 Mac의 Chrome과 Python 3.12 Playwright 환경에서 실행합니다. 문구·레이아웃만 바뀌었을 때는 새 가상 서버를 만들지 마세요. 도구의 지문을 새로 검토한 뒤 해당 화면 검사만 실행합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
desk="$media/Autograde-Portal-Intake-abc69d6ee0b9"
browser_python="$PWD/.cache/asgi-acceptance/bin/python"
"$browser_python" -IB tests/isolated/check_gradebook_handoff.py \
  --media "$media" --desk "$desk" --arch guide
"$browser_python" -IB tests/isolated/check_gradebook_site_guide.py
```

인수 방식이 바뀌면 위 셸에서 다음 단계도 실행합니다. Ubuntu 시험은 Docker와 지정된 기본 이미지를 사용합니다. 빈 컨테이너에서 도구를 준비할 때 패키지 네트워크가 필요할 수 있습니다. 인수 시험 단계는 오프라인으로 진행합니다.

```bash
for arch in macos arm64 amd64; do
  python3.12 -ISB tests/isolated/check_gradebook_handoff.py \
    --media "$media" --desk "$desk" --arch "$arch" || exit 1
done
```

## Mac 현장 점검 재시험

[설치 시험에 사용한 도구와 오프라인 입력](gradebook-install.md)을 준비합니다. `mode`는 `install` 또는 `update`, `edition`은 `standard` 또는 `google`입니다. 아래 첫 블록은 조합별로 처음 한 번만 실행합니다. 경로를 기록해 두고, 같은 조합을 반복할 때는 그 경로를 `run`에 다시 지정합니다. 결과 폴더가 없는 상태에서 시작합니다.

```bash
set -eu
umask 077
run=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
printf '%s\n' "$run"
```

```bash
set -eu
mode=install
edition=standard
media="$(cd ../output && pwd -P)"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
"$PWD/.cache/asgi-acceptance/bin/python" -IB "tests/isolated/check_gradebook_site_$mode.py" \
  --media "$media" --operator "$edition" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "$run/test"
```

반복 실행 시 `Reused verified`를 확인합니다. 실패 기록이나 정리 대기 기록만 있으면 [재시도 기준](../operations/build-storage.md#성적표-기관-인수와-현장-점검-시험)에 따릅니다. 기존 서버에 연결하는 명령이 아닙니다. 로컬 시험 서비스 포트와 별도 오프라인 입력이 필요합니다.

## Ubuntu 재시험

게스트 실행 방식이나 갱신 코드가 바뀐 경우에만 [가상 서버 준비 조건](ubuntu-connection-update.md#변경-후-재시험)을 확인합니다. 같은 Mac에서 시험을 중복 실행하지 마세요. 아래는 개발 장비에서 최초 검증에 사용한 경로입니다. 같은 검증을 반복하면 완료된 판을 재사용합니다. 재현 환경을 새로 마련하는 경우 `run`에 전용 `build/grade숫자` 경로를 한 번 배정해 두세요.

```bash
set -eu
umask 077
run="$PWD/build/grade176"
mkdir -p "$run"
media="$(cd ../output && pwd -P)"
vm=tests/isolated/classroom_vm/check_gradebook_ubuntu.py
python3.12 -ISB "$vm" --media "$media" --cpu arm64 --output "$run/pair" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
python3.12 -ISB "$vm" --media "$media" --cpu amd64 --output "$run/x86" \
  --node "$PWD/build/field82/node-v24.18.0-linux-x64.tar.gz" \
  --work "$PWD/build/fresh80-amd/builder3"
```

ARM64 준비가 끝나면 `Prepared · --resume` 뒤의 지문을 기록합니다. 중단되면 먼저 실제 작업이 끝났는지 확인한 뒤 위 ARM64 명령의 `--node`와 파일 경로를 `--resume`과 해당 지문으로 바꿉니다. AMD64는 같은 명령과 같은 경로로 재시도합니다. 같은 판의 실패 표시가 두 개 쌓이면 새 사본을 만들지 않습니다. 검증된 사본의 정리 재개는 허용합니다. 진행 중인 복제본이나 기본 디스크를 수동으로 지우지 마세요.
