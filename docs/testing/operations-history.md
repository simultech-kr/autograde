# 수업 준비 점검 이력과 부분 지연 검증

**2026년 12월 30일 · 개발 소스 · macOS Apple Silicon · Python 3.12 · Chrome 159**

[관리자 사용법](../operations/institution-operations.md#완료된-점검-비교와-장애-접수) · [데스크톱](assets/grade186/checks-1366.png) · [모바일](assets/grade186/checks-375.png) · [기존 설치판의 한계](readiness-delivery.md#amd64-설치-중단과-재시험)

## 어떤 문제를 고쳤나

포털 점검은 첫 화면 두 곳, 로그인 준비 두 곳, CSS와 JavaScript 파일을 하나의 제한 시간 안에 검사한다. 마지막 요청이 늦으면 이전에는 앞서 확인한 다섯 항목까지 시간 초과로 표시했다. 지금은 검사 중이던 항목에만 시간 초과를 기록하고, 앞서 확인한 정상과 실패를 구분한다. 시도하지 못한 항목은 확인 보류로 남긴다. 첫 단계도 시작하지 못하면 특정 항목으로 원인을 좁히지 않는다. 제한 시간과 통과 조건은 유지했다.

[실제 HTTPS 지연 시험](../../tests/unit/test_operations_history.py)에서는 로컬 TLS 서버의 학생 화면 JavaScript 응답만 보류했다. 이 시험의 제한 시간은 1.5초, 서버의 기본 포털 제한 시간은 8초다. 정상 5건과 `portal.javascript.timeout` 1건을 확인했다. 보류된 응답을 해제하고 다시 검사하자 두 번째 점검에서 포털이 정상으로 바뀌었다. 늦은 응답은 첫 기록을 바꾸지 않았다. 별도 [단위 시험](../../tests/unit/test_operations_portal.py)에서는 앞선 404와 뒤이은 시간 초과도 구분했다.

**기존 AMD64 설치 검토판의 원인은 미확인이다.** 보존한 두 실행의 원본 로그 지문을 [첫 설치 실패](assets/grade181/amd64-first-attempt.json) 및 [갱신 직후 실패](assets/grade184/amd64-retry.json)와 대조했다. 당시에는 항목별 결과가 없어 위 지연과 같은 원인인지 판단할 수 없다. 세 번째 에뮬레이션을 실행하거나 기존 실패를 통과로 변경하지 않았다.

## 검증 결과

| 범위 | 확인한 결과 |
| --- | --- |
| [관리자 운영 1,013건](assets/grade186/operations.json) | [개인 관리자 HTTP 시험](../../tests/integration/test_operations_history_http.py)에서 요청 직후 탭을 닫고 5분이 지난 뒤에도 완료 이력을 확인했다. 실행 중 중복 요청과 단순 조회는 이력을 만들지 않았다. 최근 10건, 만료·권한·공유 계정 접근 거절, 비공개 정보 제외를 확인했다. |
| [설치 자료 선택 391건](assets/grade186/packaging.json) | 개발 소스로 시험판을 만들 때 이력 모듈을 포함한다. 임의의 로컬 파일이 있으면 자동으로 추가하지 않는다. |
| [실습실 도구와 기존 진단 409건](assets/grade186/seats.json) | R10.49.55~61 점검 도구 7개 판을 보존한 배포 매체와 대조했다. 발행된 도구의 동작과 새 서버의 부분 시간 초과 판정을 따로 검사했다. |
| [이력 화면](assets/grade186/timeline.json)과 [현재 지원 요약](assets/grade186/support.json) | 합성 자료로 오프라인 Chrome에서 각 6개와 4개 조합을 확인했다. 이력은 320·375·1366픽셀의 밝은·어두운 테마에서 메뉴 이동, 접기와 펼치기, 점검 중 안내, 복귀 및 TXT 내려받기 6건을 검사했다. 요약은 갱신 순서와 다운로드 8건을 검사했다. |
| [표준판](assets/grade186/standard.json)과 [Google 연동판](assets/grade186/google.json) | 시험판에서 서버 wheel을 추출해 각각 임시 폴더에 오프라인 설치했다. 276개 모듈과 두 판의 동일한 wheel 지문을 확인했다. 설치 코드에서 합성 오류를 발생시켜 이력 화면, TXT와 서버 이벤트가 같은 항목을 가리키는지 검사했다. |

자동 시험은 서로 겹치지 않는 48개 모듈의 1,813건이다. 브라우저 검사와 패키지 설치 확인은 이 숫자에 더하지 않았다. 검증 후 시험용 서버, Git 사본과 임시 설치 파일을 정리했다. [검증 대상 소스 목록](assets/grade186/source.sha256)은 이 시험 시점에 해당한다. 이전 시험의 소스 지문은 그 시점의 소스와 대조한다.

이력은 완료 시점의 관측값이며 현재 상태와 분리한다. 직전과 이번의 Python 실행 요청이 다르면 점검 범위 변경으로 표시한다. Python 실행을 요청해도 자원 부족이나 이미지 조회 실패로 실행하지 못할 수 있다. 실제 과제 채점, 운영 장비의 성능, 서비스 재시작 후의 로그 보존, 실물 Ubuntu AMD64, Google 실계정, 출하 서명은 이 시험에서 보증하지 않는다.

## 기록만 다시 확인하기

저장소 루트에서 실행한다. 이 명령은 설치나 점검을 시작하지 않는다.

```bash
set -eu
proof=docs/testing/assets/grade186
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB - <<'PY'
from pathlib import Path
import json
root = Path("docs/testing/assets/grade186")
def load(name):
    row = json.loads((root / (name + ".json")).read_bytes())
    assert row["passed"] and row["production_approved"] is False
    return row
groups = [load(n) for n in ("operations", "packaging", "seats")]
assert all(g["scratch_removed"] and not g.get("skipped") for g in groups)
names = [name for g in groups for name in g["modules"]]
assert len(names) == len(set(names)) == 48
assert sum(g["tests"] for g in groups) == 1813
assert len(groups[-1]["verified"]) == 7
kits = [load(n) for n in ("standard", "google")]
assert all(k["trial"] and k["history_verified"] and k["scratch_removed"] for k in kits)
assert kits[0]["wheel_sha256"] == kits[1]["wheel_sha256"]
assert load("timeline")["downloads"] == 6 and load("support")["downloads"] == 8
print("기록 대조 완료")
PY
```

## 변경 후 필요한 검사

개발 Mac에서 [운영 화면 재검사](operations-support.md#새로-확인할-때)의 전용 Python 환경을 사용한다. 화면만 바꾸었다면 아래 두 검사로 시작한다. 이미지를 출력하지 않으며 실제 학생이나 외부 서비스에 접속하지 않는다.

```bash
set -eu
py=.cache/asgi-acceptance/bin/python
"$py" -IB tests/isolated/check_operations_history.py
"$py" -IB tests/isolated/check_support_reasons_view.py
```

로그, 서버 관측 또는 권한 처리 변경 시 [운영 회귀시험](../../scripts/maintenance/operations_regression.py)의 `tests`를 실행한다. 설치 입력이 바뀌면 `packaging`과 `standard`, `google`도 별도로 확인한다. 매체가 있는 개발 장비에서 실습실 도구 검사는 다음 명령을 사용한다.

```bash
set -eu
export AUTOGRADE_SOURCE_TEST_KITS="$(cd ../output && pwd -P)"
export PYTHONPATH="$PWD/src:$PWD:$PWD/tests/integration"
.cache/asgi-acceptance/bin/python -B -m pytest -p no:cacheprovider -q \
  tests/unit/test_public_check_kit.py tests/unit/test_readiness_diagnostics.py \
  tests/unit/test_site55_*.py tests/unit/test_site61_*.py
for n in 55 56 57 58 59 60 61; do
  python3.12 -ISB scripts/build_site55.py --release "$n" --check \
    --output "$AUTOGRADE_SOURCE_TEST_KITS/Autograde-Seats-R10.49.$n"
done
```
