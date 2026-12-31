# 웹·IDE 재제출과 40명 분반의 점수 대조

[학생·교수자 안내](../operations/graded-return.md) · [실제 채점 결과](assets/seat162/full.json) · [25명 접수와 화면 회귀시험](assets/seat162/monitor.json) · [서버](assets/seat162/backend.json) · [웹](assets/seat162/web.json)

**개발판 · Mac ARM64 한 대에서 실행한 모의 수업**. 로컬 HTTPS, Nginx, Next.js, Python ASGI, 임시 SQLite, Docker Python 3.12 채점 작업자 4개를 사용했습니다. 수업 두 개를 순서대로 새로 만들었습니다. 실제 수업 계정, 외부 인증과 운영 서버에는 연결하지 않았습니다.

## 확인한 범위

| 시험 | 확인 결과 |
| --- | --- |
| 두 학생, 한 명만 제출 | 빈 설치에서 관리자 MFA 설정, 교수자 생성·분반 배정, 명단 등록, 두 계정 가입·활성화, Python 과제 검증·공개를 거쳤습니다. 제출 학생의 세 결과와 별개로 다른 학생의 같은 과제에는 점수가 없었습니다. |
| 웹 → 웹 → IDE API | 웹 편집기에서 코드 실행 후 60점과 100점을 받은 다음 IDE와 같은 기기 승인·다운로드·제출 API로 60점을 받았습니다. 이전 최고점은 순서대로 없음, 60점, 100점이었습니다. 동일 요청을 한 번 더 보내도 접수번호가 같았습니다. |
| 채점이 끝난 뒤 | 열린 학생 상세 팝업과 채점 결과 목록이 페이지 재로딩 없이 갱신됐습니다. 읽던 목록을 유지한 상태와 최신 반영 후에 Chrome으로 각각 ZIP을 내려받아 `main.py`를 대조했습니다. 모바일 폭 390px의 어두운 테마에서 이전 웹 점수와 최신 버전을 구분하고 최신 결과로 전환했습니다. |
| 40명 동시 제출 2회 | 첫 제출에서 20명씩 100점과 60점, 재제출에서 같은 그룹이 각각 0점과 100점을 받았습니다. 의도적으로 추가 전송한 16건은 모두 기존 접수로 확인됐습니다. 공식 접수 80건, 서로 다른 코드 버전 80개, 로그아웃 40건입니다. |
| 명단과 제출 이력 | 회차별로 20행씩 두 페이지를 읽어 총 80행에서 학생별 현재 점수, 이전 최고점, 다운로드 대상 접수번호를 제출 기록과 대조했습니다. 학생 API와 DB의 코드 지문도 대조했습니다. 현황판 31회 관측, 실습 교실 새로고침 0회, 미제출 40명에서 0명으로 변경, 한 학생의 열린 팝업에서 최신 0점과 이전 최고 100점을 확인했습니다. |
| 시간과 버전 경계 | 변경 없는 서버 신호로 9분 59초에서 10분에 도달하는 경우, 잘못된 시각, 이전 연결에서 늦게 도착한 신호, 연속 제출 후 선행 버전이 뒤늦게 처리되는 경우를 별도 자동 시험으로 확인했습니다. |
| 회귀 시험 | 서버 41개 파일 672건과 웹 632건이 건너뛴 항목 없이 통과했습니다. 별도의 25명 분반에서 공식 접수 1건과 미제출 25→24명을 확인했고 포털 브라우저 검사 11개 묶음을 통과했습니다. 25명 분반은 접수까지만 수행합니다. |

## 처리 시간

각 회차의 40명 중 38번째로 빠른 값인 p95와 가장 오래 걸린 값을 초 단위로 표시했습니다.

| 구간 | 첫 제출 p95 | 첫 제출 최대 | 재제출 p95 | 재제출 최대 |
| --- | ---: | ---: | ---: | ---: |
| 요청 시작 → 공식 접수 응답 | 0.493 | 0.536 | 0.474 | 0.537 |
| 서버 접수 → 점수 공개 | 8.164 | 8.290 | 8.098 | 8.153 |
| 요청 시작 → 학생용 API에서 점수 확인 | 10.711 | 11.494 | 10.299 | 11.328 |

마지막 행에는 학생용 클라이언트의 결과 재조회 간격도 포함됩니다. 로그인부터 과제 파일 수령까지 p95는 4.260초였습니다. 교내망 성능과 실제 IDE 실행 시간은 별도로 측정해야 합니다. 실습실에 적용하기 전에 [좌석 두 대로 연습](../operations/graded-return.md#수업-시작-전-좌석-두-대로-연습하기)한 뒤 실제 장비에서 같은 과제의 접수·채점·재로그인·교대 정리를 대조하세요.

## 기록만 대조

아래 소스 지문은 재제출 시험 당시의 기록입니다. 이후 서버 재시작과 원래 접수의 채점 복구 검사가 추가됐습니다. [후속 개발판 검증 기록](graded-interruption.md#기록만-대조)에서 소스까지 대조할 수 있습니다.

저장소 루트에서 당시 기록과 현재 소스를 대조합니다. 다른 판을 검토할 때는 첫 번째 괄호 안의 명령으로 기록 파일만 확인하고 새 소스에 해당하는 검증 결과를 사용하세요.

```bash
set -eu
records="$PWD/docs/testing/assets/seat162"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$records/source.sha256"
python3.12 -ISB scripts/portal_source_bundle.py --inspect | python3.12 -ISB -c 'import json,sys
from pathlib import Path
root=Path("docs/testing/assets/seat162")
def load(name):
    return json.loads((root / (name + ".json")).read_bytes())
a, b = load("full"), load("monitor")
assert json.load(sys.stdin)["inputs_sha256"] == a["inputs_sha256"] == b["inputs_sha256"]
assert all(x["passed"] and x["scratch_removed"] and x["synthetic"] and not x["production_approved"] for x in (a,b))
assert a["current"] == [60,100,60] and a["best_before"] == [None,60,100]
assert a["instructor_reloads"] == 0 and a["same_receipt_retry"] and a["archive_checks"] == 2
r = a["classroom"]
assert r["students"] == r["logged_out"] == 40
assert r["official_receipts"] == r["distinct_versions"] == r["rows_compared"] == 80
assert r["classroom_reloads"] == 0 and r["pages_compared"] == 4
assert a["private_data_removed"] and r["private_data_removed"]
for run, scores in (("first",{"100":20,"60":20}),("second",{"100":20,"0":20})):
    assert r[run]["score_counts"] == scores and r[run]["replayed"] == 8
assert len(b["screen_groups"]) == 11 and b["receipt"]["missing_after"] == 24
assert load("backend")["passed"] == 672 and load("web")["pass"] == 632
print("재제출 기록과 입력 일치",a["inputs_sha256"])'
```

## 다시 실행

시험용 Mac 또는 Linux에서 Python 3.12 가상환경, 서버 의존성, Playwright와 Chrome, Nginx, 로컬 Docker 엔진을 준비합니다. 이번 웹 검사는 Node.js 26.13.0으로 진행했습니다. `web`의 의존성은 잠금 파일에 맞춰 `npm ci`로 설치해 둡니다. 채점 이미지와 Python 실습 ZIP은 해당 기관 평가판에서 검증한 원본을 사용합니다.

```bash
set -eu
umask 077
mkdir -p build
lab=/절대경로/Autograde-Python-Lab.zip
docker image inspect --format '{{.Id}}' docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6
python3.12 -IB tests/isolated/check_graded_lesson.py --lab "$lab" --output build/graded-01 --with-classroom
cat build/graded-01/summary.json
```

- `--with-classroom`을 생략하면 두 학생의 재제출만 검사합니다. 포함하면 같은 빌드를 두 수업이 순서대로 사용합니다. 두 시험 모두 전용 로컬 포트를 사용합니다. 기존 수업 서버를 재시작하거나 그 설정에 쓰지 않습니다.
- `passed`, `private_data_removed`, `scratch_removed`가 모두 참인지 확인하세요. 이번 통합 검사에서는 빌드 작업 파일 117,510,741바이트를 정리했고 작업 경로에 요약 두 개만 남겼습니다. 보고서에는 시험 계정, 접수번호, 답안, 인증 코드와 내려받은 ZIP을 싣지 않았습니다.
- 실패 시 `FAILED` 뒤에 표시되는 파일·행·오류 종류를 확인하세요. 원인을 고치고 같은 옵션과 전용 경로로 재시도합니다. 성공 후 사용 중인 사본이 남는 경우 [정리 대기 안내](../operations/build-storage.md#시험에-통과했는데-폴더가-남았을-때)를 따릅니다.
- 추가 화면 검사는 [포털 통합 검사](lesson-monitor.md#변경-후-다시-시험)를 이용합니다. 웹 테스트는 `web`에서 `npm test`로 실행합니다. 이번 서버 테스트의 파일 목록은 [서버 검사 기록](assets/seat162/backend.json)에 포함되어 있습니다.

```bash
set -eu
umask 077
PYTHONPATH=src:tests/integration PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3.12 -B - \
  tests/unit/test_{lesson_room_entry,operations_readiness,operations_readiness_browser,portal_source_bundle,portal_layout_storage,stable_run,stable_retry,operations,operations_queue,operations_monitor}.py \
  tests/integration/test_{assignment_participation,course_start,course_service_check,operations_readiness_http,operations_browser,instructor_browser_auth,course_deadlines,course_open_submissions,course_overview_counts,course_opening,python_readiness,classroom_stream,classroom_web_api,classroom_live_flow,classroom_navigation,classroom_commands_http}.py \
  tests/unit/test_{classroom_state,classroom_task_links,instructor_result_labels,instructor_results_browser,instructor_results_settings,next_results_policy,student_portal_fixture,student_scores_view}.py \
  tests/integration/test_{instructor_results_gateway,live_results,student_attempt_feedback,student_portal_home,student_portal_ux,student_results_download,student_results_entry}.py <<'PY'
import os, subprocess, sys, tempfile
with tempfile.TemporaryDirectory(dir="/private/tmp" if sys.platform == "darwin" else None) as scratch:
    subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
                    "--basetemp", os.path.join(scratch, "pytest.noindex"), *sys.argv[1:]], check=True)
PY
```
