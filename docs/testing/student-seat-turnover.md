# 자리 이동 뒤 학생 포털과 IDE 권한 확인

[학생·담당자 안내](../operations/student-seat-turnover.md) · [수업별 IDE 연결 해제](../operations/student-ide-connection.md)

개발판을 Mac의 별도 합성 수업에서 확인했습니다. 실제 학생 정보와 기관 서버, Google 실계정은 사용하지 않았습니다. 원격 PC의 브라우저가 계속 실행 중이고 통신할 수 있는 경우와, 연결을 확인할 수 없는 경우를 구분했습니다.

## 확인 결과

| 순서 | 시험과 결과 |
| --- | --- |
| 1. [기존 동작 재현](assets/seat167/before.json) | 격리한 두 브라우저에서 같은 학생이 차례로 로그인했습니다. 이전 브라우저의 요청은 거부됐지만 브라우저 시계를 45초 앞당긴 뒤에도 학생 정보가 표시됐습니다. Next.js 계정 화면과 기존 계정 웹의 재확인 요청은 각각 0건이었습니다. |
| 2. [교대와 일시적 장애](assets/seat167/remote.json) | 탭 간 알림을 끈 채로 이전 창에 초점을 유지했습니다. 브라우저 시계를 20.1초 앞당겨 재확인을 실행하고 이전 로그인 401, 새 로그인 200을 확인했습니다. 이전 화면에서 계정 정보, 입력과 수령 코드가 사라졌습니다. 실제 기관에서 응답까지 20.1초가 걸린다는 측정은 아닙니다. |
| 3. 입력과 복구 | 유효한 로그인이면 입력 중인 값과 초점, 스크롤 위치가 유지됐습니다. 프록시 HTML 오류와 연결 실패에서는 정보를 가렸습니다. 같은 로그인으로 재확인한 뒤 보고서 초안을 복구했고 비밀번호 입력은 비웠습니다. 기존 교대·로그아웃·이력 회귀 시나리오 22개도 통과했습니다. |
| 4. [IDE와 채점](assets/seat167/connection.json) | Nginx HTTPS, Chrome, Next.js, Python, SQLite와 격리 채점 작업자를 연결했습니다. 새 웹 로그인 직후 기존 IDE의 결과 조회는 가능했습니다. 새 자리에서 별도로 해제한 뒤 이전 IDE의 요청은 401, 남은 코드의 승인 요청은 403이었습니다. 기존 제출은 1건, 점수는 100점이며 다른 학생의 IDE 연결이 유지됐습니다. IDE는 HTTP API로 대조했습니다. |
| 5. [화면 배치와 이동](assets/seat167/layout.json) | 교수자·학생 화면 11개 묶음, 74회 캡처를 검사했습니다. 시험용 빌드와 전체 화면 캡처는 정리했습니다. [Next.js](assets/seat167/next.png)와 [기존 웹](assets/seat167/html.png)의 교대 안내만 남겼습니다. |
| 6. [웹](assets/seat167/web.json) · [서버](assets/seat167/backend.json) · [설치 도구](assets/seat167/packaging.json) | 웹 660건, 서버·공통 도구 656건, 기관 설치 도구 390건을 통과했습니다. 합성 Google 인증에서 다른 로그인, 로그아웃, 새 인증 요청이나 인증 응답 지연으로 이전 요청이 취소된 경우 새 학생의 로그인 쿠키가 교체되지 않는지 확인했습니다. |

**현장 확인이 남은 부분** · 기관의 실제 Google 인증과 프록시 쿠키 전달, 기기 절전과 복귀, 공용 PC 로컬 파일 정리, 다른 브라우저 제품의 동작을 별도로 확인하세요. 이 기록으로 운영 승인을 대신할 수 없습니다.

## 기록만 확인

저장소 루트에서 빌드를 만들지 않고 검사합니다. `source.sha256`과 입력 지문은 이 시험 당시의 소스를 가리킵니다. 코드가 변경된 뒤 불일치하면 이전 시험 기록은 그대로 두고 바뀐 범위를 다시 시험합니다.

```bash
set -eu
r=docs/testing/assets/seat167
(cd "$r" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$r/source.sha256"
python3.12 -ISB scripts/portal_source_bundle.py --inspect | python3.12 -ISB -c 'import hashlib,json,sys
from pathlib import Path
r=Path("docs/testing/assets/seat167")
def load(name):
    return json.loads((r/(name+".json")).read_bytes())
before,remote,connection,layout,web,backend,kit=map(load,("before","remote","connection","layout","web","backend","packaging"))
assert before["inputs_sha256"]==load("../seat166/connection")["inputs_sha256"]
assert before["synthetic"] and before["scratch_removed"] and not before["production_approved"]
assert before["clock_advance_seconds"]==45 and len(before["records"])==2
assert all(row==dict(login_required=True,probes=0,stale=True) for row in before["records"].values())
assert all(t["passed"] and t["synthetic"] and t["scratch_removed"] and not t["production_approved"] for t in (remote,connection,layout))
assert remote["inputs_sha256"]==connection["inputs_sha256"]==layout["inputs_sha256"]==json.load(sys.stdin)["inputs_sha256"]
assert remote["old_login_status"]==401 and remote["new_login_status"]==200 and remote["advance_ms"]==20100
assert len(set(remote["regression"]))==22 and remote["channel_disabled"] and remote["focus_unchanged"]
assert remote["report_restored"] and remote["password_cleared"] and remote["claim_removed"]
for name in ("next","html"):
    assert remote["previews"][name]==hashlib.sha256((r/(name+".png")).read_bytes()).hexdigest()
assert connection["old_seat_denials"]==5 and connection["submissions"]==[1,0] and connection["grade"]==100
assert connection["stale_blocked"] and connection["new_login"] and connection["peer_still_connected"]
assert connection["turnover"] and connection["replacement_denials"]==2
assert len(layout["screen_groups"])==11 and layout["screenshots"]==74
assert web["counts"]["tests"]==web["counts"]["pass"]==660
assert backend["passed"]==656 and kit["passed"]==390 and not set(kit["tests"]).intersection(backend["tests"])
for suite in (kit,backend,web):
    if suite is not web:
        assert suite["temporary_removed"] and not suite["skipped"] and not suite["production_approved"]
    for path,pin in suite["tests"].items():
        file=Path("web",path) if suite is web else Path(path)
        assert hashlib.sha256(file.read_bytes()).hexdigest()==pin, path
print("verified",backend["passed"]+kit["passed"],web["counts"]["pass"],len(layout["screen_groups"]))'
```

## 변경 후 시험

[시험 환경 준비](first-class-flow.md) 후 승인된 실습 ZIP과 격리 채점 환경을 사용하는 Mac 일반 계정에서 실행하세요. 아래는 각 시험의 예시 경로입니다. 교대 시험은 의존성이 설치된 웹 작업 폴더와 Chrome이 필요합니다. IDE 연결 해제 시험은 Nginx와 실제 채점 작업자까지 실행합니다. 배치 검사는 별도 시험이므로 메뉴나 화면 구성이 바뀌면 함께 실행하세요.

```bash
set -eu
qa="$PWD/.cache/asgi-acceptance/bin/python"
out="$PWD/build/seat-recheck-01"
lab="$PWD/build/python-professor-check/ship96/work/Autograde-Python-Lab.zip"
"$qa" -IB tests/isolated/check_student_seat_turnover.py --output "$out"
"$qa" -IB tests/isolated/check_ide_disconnect.py --lab "$lab" --output "$out-ide"
"$qa" -IB tests/isolated/check_portal_layout.py --output "$out-layout"
(cd web && node --max-old-space-size=1536 --test --test-concurrency=3 tests/*.test.ts)
```

서버와 패키지 검사를 실행할 때는 먼저 위의 기록 검사를 통해 시험 목록과 경로를 확인합니다. 시험 환경에 설치된 모듈만 사용하세요.

```bash
set -eu
export PYTHONPATH=.:src:tests/integration PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
.cache/asgi-acceptance/bin/python -B - <<'PY'
import json, subprocess, sys, tempfile
from pathlib import Path
for group in ("backend","packaging"):
    record=json.loads(Path("docs/testing/assets/seat167", group+".json").read_text())
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run([sys.executable,"-B","-m","pytest","-q","-p","no:cacheprovider",
                        "--basetemp",folder+"/pytest.noindex",*record["tests"]], check=True)
PY
```

## 임시 사본 관리

- 실패하면 원인을 고친 뒤 **같은 검사의 같은 출력 경로**에서 재시도합니다. 이미 완료된 다른 검사는 반복할 필요가 없습니다. 새 판을 처음 검사할 때만 새 경로를 선택하세요.
- 통과 후 각 경로의 `summary.json`에서 `scratch_removed`가 참인지, `verified.json`과 요약 기록만 남았는지 확인합니다. 이번 세 시험에서 정리 전 측정한 임시 파일의 논리 크기 합은 361,291,457바이트입니다. 실제 회수 공간과는 다릅니다.
- 학생 화면 자료가 필요할 때만 첫 번째 검사에 `--previews "$out-images"`를 추가하세요. 새 폴더에 학생 식별자가 없는 안내 두 장만 보관합니다. 로그, 로그인 정보, 수령 코드와 답안 원문은 배포하지 않습니다.
- 진행 중이거나 파일이 바뀐 작업 사본은 보존합니다. [중간 산출물 정리](../operations/build-storage.md)에서 대기 중인 작업을 확인하세요.
