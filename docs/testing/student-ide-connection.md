# 학생 포털에서 IDE 권한 해제 검증

[학생용 안내와 화면](../operations/student-ide-connection.md) · [실습실 인수 시험](../operations/seat-handover.md) · [서버 정책](../architecture/student-platform.md#학생의-좌석-교대와-연결-해제)

**개발판 · 로컬 검증**. Mac에서 임시 수업과 합성 학생 2명으로 검사했습니다. Next.js 운영 빌드, Chrome, Nginx의 HTTPS 프록시, Python 서버, SQLite, 실제 격리 채점 작업자를 이용했습니다. IDE 측은 프로그램과 같은 HTTP API로 시험했습니다. 설치된 IDE의 화면이나 교내 물리 PC의 원격 파일 정리는 검증 범위에 들어가지 않습니다.

## 관찰 결과

| 시험 | 결과 |
| --- | --- |
| [학생 포털과 IDE API](assets/seat166/connection.json) | 학생 A의 Python 덧셈 답안이 100점으로 공개됐습니다. Escape로 취소하면 초점이 버튼으로 돌아오고 기존 자리에서 조회가 됐습니다. 같은 학생이 새로 연결한 뒤 이전 창에서 확인하면 409로 중단됐습니다. |
| [해제 확인창](assets/seat166/dialog.png) | 320·390·1280px에서 가로 넘침과 버튼 크기를 확인했습니다. 로그인, 승인 후 대기, 미사용 코드가 각각 한 건인 상태에서 해제했습니다. 화면의 수령 코드도 사라졌습니다. |
| 이전 자리에 대한 거부 | 결과 조회, 새 제출, 토큰 갱신, 지연된 승인 교환, 미사용 코드 재사용을 모두 거부했습니다. 해제 전에 시작된 처리까지 취소되는지는 판정하지 않았습니다. |
| 보존 범위 | A의 웹 로그인과 기존 100점, 학생 B의 IDE 연결이 유지됐습니다. A가 새 수령 코드로 로그인하고 같은 접수번호의 점수를 다시 읽은 뒤에도 제출 수는 A 1건, B 0건이었습니다. |
| [서버 회귀 검사](assets/seat166/backend.json) | 429건. 권한 만료, 수강 변경, 서로 다른 학생·분반, 확인 두 건의 경합, 승인 순서, 실패 시 복구, 웹 제출 기록과 활성화 자격의 보존을 확인했습니다. |
| [학생·교수자 웹 시험](assets/seat166/web.json) | 645건. 사라진 응답, 창 전환, 로그인 연장 중 편집기 복귀와 해제 요청 중복 방지를 포함합니다. |
| [기관 설치 입력과 정리](assets/seat166/packaging.json) | 486건. 새 기관용 소스에 서버 모듈과 Next.js 두 파일이 함께 들어가는지 검사했습니다. |
| [브라우저 회귀 검사](assets/seat166/layout.json) | 기존 화면 11개 묶음과 캡처 74장을 검증했습니다. 캡처는 확인 후 자동 정리했습니다. |

### 처음 드러난 문제와 수정

- 닫힌 확인창이 편집기와 같은 이름의 버튼과 빈 `dialog`를 남겼습니다. 기존 로그인 연장 시험과 지연 다운로드 시험이 영향을 받았습니다. 닫힌 상태에서는 창을 렌더링하지 않습니다. 시험은 같은 화면 코드를 프로세스에서 한 번만 변환하고 각 시나리오마다 새 DOM과 모듈을 생성합니다. 디스크에 컴파일 캐시를 만들지 않습니다.
- [25명 동시 Git 제출](../../tests/integration/test_student_platform_25_load.py)에서 다른 시험도 함께 실행한 첫 회에 SQLite 쓰기 대기 시간이 지나 HTTP 503이 발생했습니다. [수정 전 단독 실행](assets/seat166/load.json)은 3회 통과했습니다. 첫 실패 원인을 한 가지로 확정할 수 없습니다.
- 요청 안에서 DB 연결을 재사용하되 권한은 단계마다 새로 확인합니다. [같은 요청을 비교한 시험](../../tests/unit/test_git_submission_connections.py)에서 최초 제출의 쓰기 트랜잭션은 6회에서 3회, 재전송은 4회에서 2회로 줄었습니다. Git 저장 중 별도 연결로 권한 회수가 가능하며 그 경우 접수하지 않습니다.
- [수정 후 반복 시험](assets/seat166/after.json)에서는 다른 시험과 함께 실행한 3회 모두 25명의 최초 요청과 재전송을 확인했습니다. 실제 기관 장비의 처리 한도나 응답 시간을 보증하지 않습니다.

## 기록만 확인

저장소 루트에서 실행합니다. 과거 시험 기록만 확인하려면 `SHA256SUMS` 대조까지 진행합니다. 이후 단계는 현재 소스와 시험 당시의 입력이 같은지도 확인합니다. 다음 개발판에서는 달라질 수 있습니다.

```bash
set -eu
r=docs/testing/assets/seat166
(cd "$r" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$r/source.sha256"
python3.12 -ISB scripts/portal_source_bundle.py --inspect | python3.12 -ISB -c 'import json,hashlib,sys
from pathlib import Path
r=Path("docs/testing/assets/seat166")
def load(name):
    return json.loads((r/(name+".json")).read_bytes())
connection,layout,web,backend,kit,old,new=map(load,("connection","layout","web","backend","packaging","load","after"))
assert all(t["passed"] and t["synthetic"] and t["scratch_removed"] and not t["production_approved"] for t in (connection,layout))
assert connection["inputs_sha256"]==layout["inputs_sha256"]==json.load(sys.stdin)["inputs_sha256"]
assert connection["preview_sha256"]==hashlib.sha256((r/"dialog.png").read_bytes()).hexdigest()
assert connection["old_seat_denials"]==5 and connection["submissions"]==[1,0] and connection["grade"]==100
assert connection["stale_blocked"] and connection["new_login"] and connection["peer_still_connected"]
assert old["isolated_runs"]==new["runs"]==3 and new["parallel_requests_per_run"]==25
assert new["other_checks_running"] and old["earlier_busy_in_mixed_load"]
assert old["sha256"]==new["sha256"]==backend["tests"][new["file"]]
assert len(layout["screen_groups"])==11 and layout["screenshots"]==74
assert web["counts"]["tests"]==web["counts"]["pass"]==645
assert kit["passed"]==486 and backend["passed"]==429
assert not set(kit["tests"]).intersection(backend["tests"])
for suite in (kit,backend,web):
    if suite is not web:
        assert suite["temporary_removed"] and not suite["skipped"] and not suite["production_approved"]
    for path,pin in suite["tests"].items():
        file=Path("web",path) if suite is web else Path(path)
        assert hashlib.sha256(file.read_bytes()).hexdigest()==pin, path
print("verified",backend["passed"]+kit["passed"],web["counts"]["pass"],len(layout["screen_groups"]))'
```

## 변경 후 다시 실행

Mac의 일반 사용자 계정에서 Python 3.12 시험 환경, Playwright, Chrome, Node.js, 설치된 `web/node_modules`, Nginx와 로컬 격리 채점 환경을 준비합니다. [첫 수업 시험 환경](first-class-flow.md)을 확인하고 이전 시험이 실행 중이지 않을 때 진행하세요. 이번 시험은 별도의 승인된 Python 실습 ZIP을 사용했습니다. 저장소 자체만으로 해당 ZIP이 설치되지는 않습니다.

```bash
set -eu
qa="$PWD/.cache/asgi-acceptance/bin/python"
lab="$PWD/build/python-professor-check/ship96/work/Autograde-Python-Lab.zip"
out="$PWD/build/student-ide-check-01"
"$qa" -IB tests/isolated/check_ide_disconnect.py --lab "$lab" --output "$out"
"$qa" -IB tests/isolated/check_portal_layout.py --output "$out-layout"
(cd web && node --max-old-space-size=1536 --test --test-concurrency=3 tests/*.test.ts)
```

마지막 명령의 웹 시험과 별도로 서버 시험을 다시 실행하려면 아래처럼 준비된 가상환경을 사용합니다. 모듈 목록은 위에서 검증한 두 기록에서 가져옵니다.

```bash
set -eu
export PYTHONPATH=.:src:tests/integration PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
.cache/asgi-acceptance/bin/python -B - <<'PY'
from pathlib import Path
import json,subprocess,sys,tempfile
for group in ("packaging","backend"):
    record=json.loads(Path("docs/testing/assets/seat166",group+".json").read_text())
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run([sys.executable,"-B","-m","pytest","-q","-p","no:cacheprovider",
                        "--basetemp",folder+"/pytest.noindex",*record["tests"]],check=True)
PY
```

### 보존 범위

통합 시험의 `--output`에는 전용 경로를 사용하세요. 실패 후 같은 경로로 재시도하면 검증에 성공했을 때 동일 시험으로 확인된 실패 사본과 성공한 빌드를 정리합니다. 파일이 변경됐거나 사용 중이면 삭제하지 않습니다. 완료 후 `summary.json`에서 `scratch_removed`가 참인지, `verified.json`과 `summary.json`만 남았는지 확인합니다. 성공한 검사를 다시 수행할 때는 새 전용 경로를 사용합니다.

기본 명령은 화면을 별도로 보관하지 않습니다. 문서에 넣을 때만 연결 해제 명령에 `--preview "$out.png"`를 추가하세요. 출력 디렉터리 밖의 새 파일에 합성 수업의 확인창 한 장을 남깁니다. 학생 비밀번호, 수령 코드, 접수번호, 토큰이나 원본 시험 데이터베이스를 기록에 넣지 않습니다.
