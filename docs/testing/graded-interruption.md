# 채점 중단 후 서버 재시작과 기존 접수 복구 시험

[학생·교수자 안내](../operations/graded-interruption.md) · [모의 수업](assets/seat163/full.json) · [포털 화면](assets/seat163/monitor.json) · [서버](assets/seat163/backend.json) · [웹](assets/seat163/web.json) · [VS Code 확장](assets/seat163/ide.json)

**개발판 · 합성 계정으로 확인한 범위**. Mac ARM64의 루프백 HTTPS에서 Nginx, Next.js, Python ASGI, SQLite, Chrome, Docker 채점 작업자 4개를 사용했습니다. 교내 서버, 학생의 실제 계정, 공용 좌석과 기관의 네트워크 설정은 사용하지 않았습니다.

## 수업 중 장애를 재현한 방법

1. 빈 시험 서버에 관리자 MFA를 설정하고 담당 교수자, 분반, 수강생 두 명과 Python 과제를 준비했습니다. 한 학생이 웹에서 두 번, IDE가 사용하는 API로 한 번 제출했습니다. 순서대로 60점, 100점, 60점이었고 마지막 제출의 이전 최고점은 100점이었습니다.
2. 네 번째 웹 제출 직전, 시험 프로세스 전용 경로에서 Docker의 해당 채점 실행 한 번에만 종료 코드 125를 반환했습니다. 격리 실행 요청 직전의 일시적인 장애를 모사합니다. 호스트의 Docker 엔진과 기존 컨테이너는 그대로 유지했습니다. 접수 HTTP 202와 서버의 `sandbox_execution_failed`, 학생 화면의 미확정 점수와 교수자 화면의 중단 건수 1을 대조했습니다.
3. 시험용 ASGI 서버를 정상 종료하고 다시 시작했습니다. 접수증과 채점 상태가 유지됐습니다. 교수자의 360px 어두운 화면과 학생의 390px 화면은 가로 스크롤 없이 표시됐습니다. 교수자가 원래 접수에서 다운로드한 ZIP의 `main.py`를 제출 내용과 대조했습니다. 상세 화면을 열어도 재채점은 시작되지 않았습니다.
4. 이전 학생 로그인으로는 401이 반환됐고 접수번호·학생 화면이 가려졌습니다. 기존 로그인으로 계속 조회할 수 있다고 가정한 첫 시험은 이 지점에서 실패했습니다. **다시 확인**과 본인 로그인을 거쳐 수업 링크를 다시 열고 **내 점수**에서 원래 접수번호, 채점 중단과 이전 최고점 100점을 확인했습니다. 브라우저 저장소에 접수 정보를 따로 남기지 않았습니다.
5. 담당 교수자가 이전 실행의 종료를 확인하고 기존 접수로 복구를 요청했습니다. 실제 Docker 채점 후 학생과 교수자 화면에서 100점을 확인했습니다. 네 번째 답안의 제출 요청은 한 번, 복구 요청도 한 번이었습니다. 제출 버전은 4, 직전까지의 최고점은 버전 2의 100점이며 다른 학생의 제출 수는 0이었습니다.

[검사 코드](../../tests/isolated/graded_interruption.py)는 장애를 발생시킨 뒤 재시작하는 시나리오입니다. 채점 중인 프로세스를 SQLite 기록 전후에 강제로 종료하는 경우는 [작업자 경계 시험](../../tests/isolated/test_worker_commit_recovery.py)에서 합성 채점기로 별도 확인합니다. 실제 장비의 전원 장애와 다중 서버 장애는 이 결과로 판정할 수 없습니다.

## 회귀 시험

| 확인 항목 | 결과 |
| --- | --- |
| 같은 빌드의 별도 40명 분반 | 두 차례 동시 제출에서 80건 접수, 추가 재전송 16회 중 신규 접수 0건, 교수자 표 4페이지의 80행 대조, 40명 로그아웃 |
| 요청부터 학생용 API 점수 조회까지 | 첫 제출 p95 10.575초, 최장 11.039초. 재제출 p95 10.312초, 최장 11.285초. p95는 각 회차 40명 중 38번째 값이며 결과 조회 간격을 포함합니다. |
| 서버 823건 | 중단 상태와 이전 제출 구분, 복구 도중 권한 변경, 같은 시각의 연속 중단, 점수 범위와 공개 시각 불일치, 중복 복구 방지와 기존 포털 기능 |
| 웹 635건 | 중단 안내, 본인 접수로 재조회, 이력 첫 페이지 갱신, 다른 학생·과제의 결과 차단과 화면 계약 |
| VS Code 확장 231건 | 동일 파일과 변경 파일 구분, 기존 접수 확인 시 추가 업로드 차단, 새 제출의 명시적 선택, 상태와 공개 점수 확인. 임시 컴파일 후 모의 IDE에서 검사했습니다. |
| 포털 브라우저 | 11개 검사 묶음과 별도 25명 분반에서 한 건 접수 후 미제출 수 25명에서 24명으로 변경 |

운영 승인에는 기관의 실제 장비와 인증서를 사용하는 [좌석 두 대 시험](../operations/graded-return.md#수업-시작-전-좌석-두-대로-연습하기), 새 IDE 설치와 로그인·교대, [기관별 인수](../operations/commercial-readiness.md)가 남아 있습니다.

이후 확장 코드가 변경됐습니다. [0.5.46 설치본의 중단·복구 시험](installed-interruption.md)은 실제 VS Code에서 웹 제출과 IDE 제출을 구분합니다. 이 문서에 남긴 소스 지문은 변경 전 버전 기준입니다.

## 기록만 대조

저장소 루트에서 실행합니다. 소스가 바뀌었다면 첫 번째 괄호 명령으로 당시 보존 기록만 대조하고 현재 소스는 별도로 시험하세요.

```bash
set -eu
records="$PWD/docs/testing/assets/seat163"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$records/source.sha256"
python3.12 -ISB scripts/portal_source_bundle.py --inspect | python3.12 -ISB -c 'import json,sys
from pathlib import Path
root=Path("docs/testing/assets/seat163")
def load(name):
    return json.loads((root / (name + ".json")).read_bytes())
a, b = load("full"), load("monitor")
assert json.load(sys.stdin)["inputs_sha256"] == a["inputs_sha256"] == b["inputs_sha256"]
assert all(x["passed"] and x["scratch_removed"] and x["synthetic"] and not x["production_approved"] for x in (a,b))
assert a["current"] == [60,100,60] and a["best_before"] == [None,60,100]
assert a["instructor_reloads"] == 0 and a["same_receipt_retry"] and a["archive_checks"] == 2
recovery = a["recovery"]
assert all(recovery[k] for k in ("restart","expired_session_blocked","relogin","same_receipt","archive_compared"))
assert recovery["student_posts"] == recovery["retry_requests"] == 1 and recovery["official_after"] == 4
assert recovery["original_score"] is None and recovery["recovered_score"] == recovery["previous_best"] == 100
assert not recovery["peer_submissions"]
r = a["classroom"]
assert r["students"] == r["logged_out"] == 40
assert r["official_receipts"] == r["distinct_versions"] == r["rows_compared"] == 80
assert r["classroom_reloads"] == 0 and r["pages_compared"] == 4
assert a["private_data_removed"] and r["private_data_removed"]
for run, scores in (("first",{"100":20,"60":20}),("second",{"100":20,"0":20})):
    assert r[run]["score_counts"] == scores and r[run]["replayed"] == 8
assert len(b["screen_groups"]) == 11 and b["receipt"]["missing_after"] == 24
assert load("backend")["passed"] == 823 and load("web")["pass"] == 635
assert load("ide")["pass"] == 231 and load("ide")["temporary_removed"]
print("채점 중단·재시작 기록과 입력 일치",a["inputs_sha256"])'
```

## 다시 실행

[기존 실습 시험의 준비물](graded-return.md#다시-실행)을 갖춘 비관리자 계정에서 아래 통합 명령 한 번으로 정상 재제출, 중단·복구, 40명 분반을 검증합니다. `lab`에는 검증된 Python 실습 ZIP의 경로를 지정합니다.

```bash
set -eu
umask 077
mkdir -p build
lab=/절대경로/Autograde-Python-Lab.zip
python3.12 -IB tests/isolated/check_graded_lesson.py --lab "$lab" \
  --output build/rehearsal-recovery-01 --with-interruption --with-classroom
cat build/rehearsal-recovery-01/summary.json
```

- 40명 동시 제출이 필요하지 않다면 첫 실행부터 `--with-classroom`을 생략합니다. 장애 시험은 `--with-interruption`을 지정한 경우에만 수행합니다.
- 실패하면 표시된 파일과 행을 확인하고 같은 옵션과 같은 전용 경로로 다시 실행하세요. 성공 뒤 `passed`, `scratch_removed`, `private_data_removed`와 `recovery.same_receipt`를 확인합니다. `official`은 장애 전 제출 3건, `recovery.official_after`는 복구 후 총 4건입니다.
- 이번 시험은 실패 사본 두 개와 최종 빌드를 자동 정리했습니다. 두 검사의 성공 빌드에서 정리한 파일 크기는 241,102,784바이트입니다. 실패 사본은 이 수치에서 제외했습니다. 두 작업 폴더에는 검증과 정리 요약 파일 네 개만 남았습니다. [화면 검사](lesson-monitor.md#변경-후-다시-시험)도 별도 전용 경로에서 실행합니다. [정리 대기 기록](../operations/build-storage.md#시험에-통과했는데-폴더가-남았을-때)이 있으면 새 빌드를 만들기 전에 기존 경로의 정리부터 확인하세요.
- 서버 검사 파일은 [목록](assets/seat163/backend.json)에서 확인할 수 있습니다. 웹에서는 `npm test`를 실행합니다. 확장 검사는 `extensions/vscode`에서 아래와 같이 전용 임시 경로를 사용합니다.

```bash
python3.12 -IB - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
import json, os, subprocess
names = json.loads(Path("../../docs/testing/assets/seat163/ide.json").read_text())["suites"]
with TemporaryDirectory() as tmp:
    subprocess.run(["node","node_modules/typescript/bin/tsc","--outDir",tmp,"--sourceMap","false"],check=True)
    paths = [str(Path(tmp)/"test"/(name+".test.js")) for name in names]
    subprocess.run(["node","--test",*paths],env={**os.environ,"NODE_PATH":str(Path.cwd()/"node_modules")},check=True)
PY
```
