# 수업 서버, 과제별 실습 교실과 공식 제출 확인

[교수자 안내](../operations/lesson-monitor.md) · [개발판 통합 검사](assets/seat161/verified.json) · [검사한 소스](assets/seat161/source.sha256) · [보존한 파일](assets/seat161/SHA256SUMS)

**개발판 · Mac 로컬 검증**. 시험용 계정과 임시 SQLite 분반을 사용했습니다. 기존 기관 검토판 `7b9bba1fb0d4`의 배포 파일과 서명은 변경하지 않았습니다.

## 판정

| 확인한 상황 | 결과와 기록 |
| --- | --- |
| 수업 개요와 현황판 | [모의 장애](assets/seat161/overview.json)를 표시한 상태에서 두 화면을 320~1366px의 8개 폭, 밝은·어두운 테마로 확인했습니다. 조회로 발생한 추가 점검 0건. 현황판 새로고침 후 과제 2개에서 3개로 갱신. 발표 중 개인별 명단 바로가기 0개. 기본 교실 2회 조회와 새 교실 리디렉션 2회를 별도로 확인했습니다. |
| 과제와 분반 유지 | [320·390·768·1366px](assets/seat161/flow/flow.json)에서 개요 → 새 교실 → 해당 과제 채점 결과를 확인했습니다. 없는 학번을 검색하고 초기화해도 과제가 유지됐고, 같은 이름의 다른 분반에서 빈 명단을 열었을 때 해당 분반의 관리 화면만 안내했습니다. |
| 공식 접수 후 자동 갱신 | [실시간 전환](assets/seat161/stream/receipt.json)에서 미제출 필터를 켠 채 모의 학생 한 명이 HTTP로 로그인, 수령, 기기 승인, 내려받기, 제출과 상태 조회를 수행했습니다. Chrome에서 서버 전송 이벤트(SSE)를 받아 **공식 제출 1/25명, 미제출 25→24명, 새로고침 0회**를 확인했습니다. 전체 명단으로 돌아가 곧바로 공식 제출 표시를 확인했습니다. |
| 점수 구분 | 다른 시험 과제에 미리 넣어 둔 최신 35점과 이전 최고 95점을 확인했습니다. 실시간 시험은 접수까지만 검사하며 새로 접수한 코드의 채점은 실행하지 않습니다. |
| 회귀 시험 | [서버 527건](assets/seat161/backend.json), [웹 629건](assets/seat161/web.json) 통과. 통합 검사에서 TypeScript 검사와 Next.js 빌드, 교수자·관리자·학생 브라우저 검사 11개 묶음을 통과했습니다. |

**화면 비교** · [PC 개요](assets/seat161/overview-1366.png) · [모바일 개요](assets/seat161/overview-390.png) · [PC 실습 교실](assets/seat161/flow/room-1366.png) · [모바일 실습 교실](assets/seat161/flow/room-390.png) · [첫 접수 직후](assets/seat161/stream/received-390.png) · [수강생이 없는 분반](assets/seat161/flow/results-start-390.png)

캡처는 시각 표시가 포함된 개별 실행에서 골라 보존했습니다. [초기 화면 검사](assets/seat161/preview.json) 이후 웹 테스트가 추가됐습니다. 최종 통합 검사에서는 다시 빌드한 입력 지문, 11개 묶음과 화면별 판정, 접수 결과 및 자동 정리 상태를 [별도 요약](assets/seat161/verified.json)에 기록했습니다. 이 실행에서 지운 임시 화면의 지문은 요약에서 제외했습니다. 소스 대조에는 최종 입력 지문을 사용합니다.

## 기록만 대조

이전 개발판의 보존 기록을 저장소 루트에서 대조합니다. 이후 재제출 표시와 실습 교실이 변경됐습니다. [재제출 개발판의 검증 기록](graded-return.md#기록만-대조)과 [중단·재시작 개발판의 기록](graded-interruption.md#기록만-대조)은 별도로 확인하세요.

```bash
(cd docs/testing/assets/seat161 && shasum -a 256 -c SHA256SUMS)
```

아래 명령은 당시 소스를 그대로 보관한 작업본 전용입니다. 이후 작업본에서는 변경된 파일의 지문이 달라집니다.

```bash
set -eu
records="$PWD/docs/testing/assets/seat161"
shasum -a 256 -c "$records/source.sha256"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB scripts/portal_source_bundle.py --inspect | python3.12 -ISB -c 'import json,sys
from pathlib import Path
observed=json.load(sys.stdin)
expected=json.loads(Path("docs/testing/assets/seat161/verified.json").read_text())
assert observed["inputs_sha256"] == expected["inputs_sha256"]
print(observed["inputs_sha256"])'
```

## 변경 후 다시 시험

Mac 또는 Linux에서 Python 3.12 가상환경에 서버 의존성, pytest와 Playwright를 설치하고 Google Chrome과 Node.js를 준비하세요. 이번 검사는 Node.js 26.13.0으로 실행했습니다. 처음이거나 웹 의존성이 바뀌면 `web`에서 `npm ci`를 실행하세요. 개발 서버가 쓰는 빌드 폴더는 건드리지 않습니다.

```bash
set -eu
umask 077
mkdir -p build
python3.12 -IB tests/isolated/check_lesson_portal.py --output build/lesson-01
python3.12 -IB tests/isolated/check_course_entry.py --output build/entry-01
(cd web && npm test)
```

- `lesson-01`은 처음에 빈 전용 경로를 사용합니다. 통과하면 `summary.json`의 `passed`와 `scratch_removed`가 모두 `true`이고 `verified.json`과 `summary.json`만 남습니다. 이번 성공 실행의 작업 파일은 123,089,076바이트였습니다. 앞선 실패 두 건의 사본도 함께 정리됐습니다. 같은 경로에서 성공 기록이 이미 확정된 경우 새 검사는 다른 전용 경로를 쓰세요.
- 실패하면 진단 폴더를 직접 옮기거나 편집하지 말고 원인을 고쳐 같은 `--output`으로 다시 실행하세요. `waiting.json`이 있으면 해당 사본을 열어 둔 프로그램을 닫고 같은 명령으로 정리만 재개합니다. [잔여 파일 처리](../operations/build-storage.md#시험에-통과했는데-폴더가-남았을-때)를 참고하세요.
- `entry-01`에는 시험용 서버 종료 후 `overview.json`과 캡처 2장만 남습니다. 재실행에는 아직 존재하지 않는 경로가 필요합니다.

서버 회귀 시험은 Bash 또는 zsh에서 다음과 같이 실행합니다. Mac에서는 저장소 밖의 접근 가능한 비공개 임시 폴더를 사용하세요.

```bash
set -eu
umask 077
PYTHONPATH=src:tests/integration PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3.12 -B - \
  tests/unit/test_{lesson_room_entry,operations_readiness,operations_readiness_browser,portal_source_bundle,portal_layout_storage,stable_run,stable_retry,operations,operations_queue,operations_monitor}.py \
  tests/integration/test_{assignment_participation,course_start,course_service_check,operations_readiness_http,operations_browser,instructor_browser_auth,course_deadlines,course_open_submissions,course_overview_counts,course_opening,python_readiness,classroom_stream,classroom_web_api,classroom_live_flow,classroom_navigation,classroom_commands_http}.py <<'PY'
import os, subprocess, sys, tempfile
with tempfile.TemporaryDirectory(dir="/private/tmp" if sys.platform == "darwin" else None) as scratch:
    subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
                    "--basetemp", os.path.join(scratch, "pytest.noindex"), *sys.argv[1:]], check=True)
PY
```

출하 판단 전에는 [기관 운영 점검](../operations/commercial-readiness.md)에 따라 교내 프록시를 경유하는 두 좌석에서 실제 IDE와 채점 작업자까지 연결하세요. 일시적인 수신 중단과 복구, 학생 교대 후 명단·답안 접근 분리를 확인하세요.
