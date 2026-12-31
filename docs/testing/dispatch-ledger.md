# 학교별 발급과 설치 전 확인 시험

2026년 12월 31일 · 시험용 서버 `3405e7cc80d5` · Apple Silicon Mac · 표준판

[공급사 절차](../operations/dispatch-ledger.md) · [학교 절차](../../scripts/school_ledger/README.md) · [실행 결과](assets/grade204/flow.json) · [공급사 화면](assets/grade204/ledger.png)

## 확인 도구

학교에는 다음 ZIP 하나를 자료와 별도로 제공합니다. 학교가 받은 값과 대조할 지문은 독립적인 승인 경로로 확인합니다. 파일 안에 대장, 실제 주문, 서명 키, 채점기 및 서버는 들어 있지 않습니다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Dispatch-Status-3405e7cc80d5.zip` (104,188바이트) | `ff971b46e0f3b6fd01023d0b57bd404aae90b1d70af031a69d95b2210a20e4a7` |
| `tool/School-Status.pyz` | `00f4b0b038e72167224689c03ce40368f89aff8ab4cdea61279b1cdc1baca4f1` |

기존 명세에 쓰인 `School-Receive.pyz`의 지문은 [기존 수령 기록](assets/grade203/media.sha256)과 일치합니다. 새 도구는 그 버전의 검증 모듈과 기존 명세 형식을 사용합니다. 새 도구 자체의 지문은 기존 기관 명세로 확인할 수 없습니다.

## 시험 범위

| 항목 | 확인 결과 |
| --- | --- |
| [관련 자동 시험](assets/grade204/tests.json) | 6개 파일, 156개 통과, 생략 없음. 동시에 같은 번호로 등록, 교체·취소 충돌, 파일 변경, 시각·만료, 백업 지문 오류와 기존 경로 보호 포함 |
| 실제 CLI와 배포 ZIP | 임시 키, 합성 주문 4개, 명령 41회. 서버 자료는 한 세트만 사용. 대장 이력 11건이 복원 후 일치 |
| 유효 응답 | 공통 목록 2개, 학교 명세와 응답의 서명 총 4개 확인. `classroom` 파일 520개 중 서버 준비 파일 503개. 응답 요약은 별도 저장 |
| 거절과 재확인 | 다른 요청의 응답·서명, 수령 폴더 내의 증빙 경로, 서명 누락, 취소·교체 상태에서 새 준비 경로 생성 안 됨. 이전에 유효했던 응답은 교체 후 공급사가 다시 대조할 때 거절 |
| 대장 화면 | Chrome 오프라인, 목록과 상세 창, 폭 320·390·768·1280px, 밝은·어두운 테마 총 16조합. 검색, 필터, 교체 번호, 키보드 복귀 확인. 외부 요청·브라우저 오류 0건 |
| [구판 사본 정리 시험](assets/grade204/storage-tests.json) | 별도 132개 통과. [검증용 사본 3개](assets/grade204/storage.json)를 개별 복원·재대조 후 정리 |

이번 시험은 학교가 서버 설치를 준비하는 지점까지입니다. [기존 명세 수령 6조합과 제출·재제출](school-dispatch.md)은 이전 절차의 결과입니다. 이 기록만으로 새 상태 확인 절차를 Ubuntu 또는 Google 연동판에서 검증했다고 판단할 수 없습니다. 임시 서명을 사용했으며 운영 출하·재배포 승인, 실제 학교 주문과 기관망 설치, 실물 Ubuntu AMD64 기동은 남았습니다.

## 기록 대조

저장소 루트에서 일반 사용자로 실행합니다. 새로 주문을 만들거나 서버를 실행하지 않습니다. 다른 개발 PC에 보관 매체가 없으면 `../output`을 이 판의 별도 보관 원본 경로로 바꿉니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade204"
media="$(cd ../output && pwd -P)"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_ledger_records.py --media "$media"
```

이 결과의 `prior_tests`는 저장된 시험 기록의 건수입니다. 코드를 변경한 경우에는 관련 시험을 다시 실행합니다.

## 재시험

자동 시험은 아래처럼 실행합니다. `.cache/asgi-acceptance`는 이 작업 공간의 시험 가상환경입니다. 외부에 운영용 DB나 실제 키를 요구하지 않습니다.

```bash
set -eu
export AUTOGRADE_ASSISTED_MEDIA="$(cd ../output && pwd -P)"
export PYTHONPATH="src:tests/unit:tests/integration:."
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
.cache/asgi-acceptance/bin/python -B -m pytest -q -p no:cacheprovider \
  tests/unit/test_school_{ledger_store,ledger_cli,ledger_status,ledger_gate,dispatch,receiver_archive}.py \
  tests/unit/test_{teaching_checks,workshop_staging,retired_trial_copies}.py
```

서명 절차나 학교 도구를 변경한 경우에는 Apple Silicon Mac에서 다음 시험을 실행합니다. Chrome과 시험용 가상환경의 Playwright가 필요합니다. 발급 대장과 임시 키, 검증 후 풀어 놓은 자료는 시험 종료 시 임시 경로에서 자동으로 정리합니다. 결과 JSON과 화면을 기존 증거와 분리해 보관하세요.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
work="$(mktemp -d "$PWD/build/status-check-XXXXXXXX")"
python3.12 -ISB scripts/school_ledger/bundle.py --media "$media" --output "$work/status.zip"
python3.12 -ISB tests/isolated/check_ledger_flow.py --media "$media" \
  --archive "$work/status.zip" --screenshot "$work/ledger.png" > "$work/flow.json"
echo "$work"
```

공급사 작업에서 쓰는 `report`는 시점별 내부 사본입니다. 합성 자료 이외의 보고서를 시험 기록으로 남기지 않습니다.
