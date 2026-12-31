# 학생별 마감판 설치 도우미 검증

2026년 12월 31일 · [전산 담당자 안내](../operations/deadlines-desk.md) · [기존 수업 이전](deadlines-update.md) · [Ubuntu 설치 기록](deadlines-ubuntu.md)

**판정은 기관 시험용입니다.** 표준판과 Google 연동판의 인수, 신규 설치 중단 확인, 갱신 안내와 현장 점검을 한 ZIP에 담았습니다. 실제 학교의 발행 키, 주문, 실습실 장비를 사용하지 않았습니다. 실물 Ubuntu AMD64 서버 설치, 실제 Google 계정, 교내 좌석 교대와 기관 인수는 별도 시험입니다. 직전 판의 학교별 발급 대장, 취소·교체 확인, 오프라인 설치 묶음은 이 도우미의 범위에 포함되지 않습니다.

## 시험 결과

| 검사 | 확인한 범위 |
| --- | --- |
| [최종 도구 ZIP](assets/grade211/desk.json) | Chrome에서 네 작업과 현장 점검 화면을 320~1366px, 밝은·어두운 테마 등 400조건으로 확인했습니다. 외부 요청은 0건입니다. 다른 판의 지문을 거부하고 이미 새 판이면 현장 점검으로 보냅니다. 저장된 결과를 다시 읽어도 새 점검을 대신할 수 없습니다. |
| [Mac에서 표시 명령 8개 실행](assets/grade211/commands.json) | 임시 키와 합성 자료를 사용했습니다. 표준판 503개, Google 연동판 504개 파일과 판별 갱신 파일 5개를 준비했습니다. 다른 판이나 발행자, 기존 출력 경로, 불완전한 점검 입력을 거부했습니다. |
| 서명 확인과 자료 준비 | [Apple Silicon Mac](assets/grade211/intake-macos.json), Ubuntu 24.04 [ARM64](assets/grade211/intake-arm64.json)·[AMD64](assets/grade211/intake-amd64.json) 컨테이너에서 두 판을 대조했습니다. Ubuntu는 의존성 준비 후 네트워크와 호스트 마운트 없이 인수 과정을 진행했습니다. 실제 설치와 기동은 이 시험에 포함하지 않았습니다. |
| [별도 인수 안내](assets/grade211/intake-guide.json) · [신규 설치 점검](assets/grade211/inspect.json) | 스크립트를 끈 인수 안내 64조건과 점검 실행 파일을 확인했습니다. 신규 설치 진단은 읽기 전용입니다. |
| [임시 생성](assets/grade211/compact.json) | 중간 도구를 따로 보관하지 않아도 같은 설치 ZIP과 갱신 자료에서 동일한 도우미를 생성했습니다. 임시 폴더가 제거됐습니다. |
| [회귀 시험](assets/grade211/tests.json) · [이전 시험 사본 정리](assets/grade211/retired.json) | 설치·갱신·학생별 마감 관련 372건과 구판 Ubuntu 관련 152건을 통과했습니다. 두 묶음 모두 건너뛴 시험이 없습니다. |

도우미 `Autograde-Portal-Desk-3d1ca87cd4ba.zip`은 207,482바이트, 내부 파일 9개입니다. 서버 실행 파일과 기관 자료는 별도로 전달합니다. 아래 값은 시험 결과 대조용입니다. 실제 전달 시 지문은 독립된 승인 경로로 확인합니다.

| 구분 | SHA-256 |
| --- | --- |
| 도우미 ZIP | `99fcd73f135b5be21c85227c6f92213e231a23196a1345fd5dc1c249edbbf68e` |
| 도우미 안의 `SHA256SUMS` | `0f7a4925dc392afc04609adcc92ea9ef8ffc154234e958dcc445a9560ea283d0` |
| 발행 대상 목록 `intake/delivery.json` | `a8ac0a3ec87b5d35c6d53c3079e1a3e6da80eb970bb6bca7b7977015294b525b` |

## 기록 대조

저장소 루트에서 설치 전용 일반 계정으로 실행합니다. 처음 두 검사는 저장소만으로 진행할 수 있습니다. 그 뒤에는 원본 보관 폴더가 필요합니다. 점검만으로는 주문이 발급되거나 서버가 기동되지 않습니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade211"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
media="$(cd ../output && pwd -P)"
desk="$media/Autograde-Portal-Desk-3d1ca87cd4ba"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/build_deadlines_desk.py --media "$media" --output "$desk" --check
python3.12 -ISB scripts/build_deadlines_desk.py --media "$media" --output "$desk" --check --from-installers
python3.12 -ISB tests/isolated/check_archived_school.py --media "$media"
```

두 도우미 검사에서 `verified=true`, `zip_sha256` 일치, `orders_created=0`을 확인합니다. 두 번째 검사는 `temporary_removed=true`여야 합니다. 마지막은 [직전 판 학교 인수 기록](assets/grade211/archived.json) 전용입니다. `records_verified=true`, `release=3405e7cc80d5`, `live_test=false`를 확인합니다. 보관한 두 설치 ZIP에서 당시의 `deploy.py`와 `operations_readiness.py`를 데이터로 대조합니다. 현행 설치 도구나 이전 인수 기록은 수정하지 않습니다.

## 원본만 보관할 때

`--from-installers`에는 `Autograde-Portal-Review-3d1ca87cd4ba/candidate/portal`의 두 설치 ZIP, `Autograde-Portal-Maintenance-3d1ca87cd4ba` 폴더와 그 ZIP이 필요합니다. 도우미를 새로 만들려면 아래 예시처럼 이전 출력과 구분된 빈 상위 폴더에서 실행합니다. 인수·설치 진단·현장 점검 자료는 임시 폴더에서만 조립하고 제거합니다. 손상된 자료가 있으면 원본을 다시 확인하세요. 기존 폴더를 지워서 재시도할 필요가 없습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
dest="$(mktemp -d "$PWD/build/desk-review.XXXXXXXX")"
python3.12 -ISB scripts/build_deadlines_desk.py --media "$media" \
  --output "$dest/Autograde-Portal-Desk-3d1ca87cd4ba" --from-installers
```

원본만 보관하는 경우 전체 `media.sha256` 대조 대신 `--check --from-installers`로 해당 최종 ZIP과 폴더를 대조할 수 있습니다. `--check`는 빠진 출력을 복구하지 않습니다. 중간 자료도 보관한다면 첫 번째 기본 검사로 각각의 일치 여부를 확인하세요.

## 변경 후 시험

도우미 화면과 명령을 수정한 경우에만 해당 검사를 반복합니다. Chrome과 Playwright가 설치된 Python 3.12 환경, 검토판 전체 보관 자료와 [Ubuntu 시험 기록](deadlines-ubuntu.md#시험-기록-대조)이 필요합니다. Mac 명령 시험은 Apple Silicon에서 진행합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
desk="$media/Autograde-Portal-Desk-3d1ca87cd4ba"
python3.12 -IB tests/isolated/check_deadlines_desk.py --media "$media" --output "$desk"
python3.12 -ISB tests/isolated/check_deadlines_desk_commands.py --media "$media" --desk "$desk"
python3.12 -IB tests/isolated/check_deadlines_handoff.py --media "$media" --arch guide
python3.12 -ISB tests/isolated/check_deadlines_handoff.py --media "$media" --arch macos
```

Ubuntu 인수 검사는 Docker Desktop이 준비된 시험 Mac에서 마지막 명령의 `--arch`를 `arm64`와 `amd64`로 바꿔 한 번에 한 기종씩 실행합니다. [현장 점검 예시](deadlines-ubuntu.md#개인-마감-현장-시험-예시)에서 수행한 수업 검증과 이 자료 준비 시험은 구분해서 기록합니다.

구판 실습실 시험은 [정리 내역](../operations/build-storage.md#학생별-마감판-도우미와-구판-시험-캐시)을 참고하세요. 당시 시험 코드 두 개의 [차이 기록](assets/grade211/previous.diff)은 임시 사본에만 역으로 적용해 `seat169/source.sha256`과 대조했습니다. 실제 설치 파일에 이 차이를 적용하지 않습니다.
