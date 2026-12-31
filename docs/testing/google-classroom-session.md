# Google 로그인과 교수자 Classroom 조회의 교대 시험

[설치·운영 안내](../operations/google-classroom.md) · [공용 좌석을 떠났을 때](../operations/student-seat-turnover.md) · [학생 웹 교대 시험](student-seat-turnover.md)

개발판에서 학생 로그인, 학생의 실습 중 로그인 연장, 교수자의 Classroom 조회를 서로 구분합니다. 아래는 합성 계정과 로컬 인증 제공자로 검사한 결과입니다. 기관의 실제 Google 계정과 Classroom 접근 권한은 [현장 점검](#기관의-실제-연동-점검)에서 확인합니다.

![교수자 화면의 한국 시간 만료 시각과 Classroom 조회 종료 버튼](assets/seat168/classroom.png)

교수자 포털의 **Google Classroom 수업 연결**에서 **Classroom 조회 종료**를 누릅니다. 포털 로그인, 분반 연결과 이미 가져온 명단은 유지합니다. 화면 시각은 시험 당시의 예시입니다.

## 무엇을 확인했나요?

| 범위 | 시험 결과 |
| --- | --- |
| [수정 전](assets/seat168/before.json) · [수정 후](assets/seat168/after.json) | 교수자가 새 계정을 연결한 다음 오래 걸린 이전 인증이 완료되는 순서로 재현했습니다. 이전에는 200 응답과 함께 원래 계정으로 되돌아갔습니다. 수정 후 이전 응답은 403으로 끝나며 새 연결과 쿠키를 변경하지 않습니다. |
| [동시 인증](assets/seat168/overlap.json) | 같은 브라우저에서 서로 다른 용도의 인증을 시작하고 완료 순서, 동의 취소, 재시도, 늦은 응답을 바꿨습니다. 수정 전 실패한 13건이 모두 통과했습니다. |
| [실제 브라우저](assets/seat168/browser.json) | Mac Chrome 한 프로필에서 두 탭을 열어 양쪽을 각각 먼저 완료했습니다. Nginx와 HTTPS, ASGI, Next.js를 거쳐 학생 수강 정보와 교수자 수업을 읽었습니다. 교수자 조회 종료와 로그아웃 뒤 학생은 계속 수업을 열 수 있었습니다. |
| 화면과 시간 | 밝은 화면 320·1280px, 어두운 화면 390px에서 가로 넘침이 없고 종료 버튼 높이가 44px 이상이었습니다. 서버의 남은 시간을 한국 시각으로 바꾼 표시가 10분 만료 범위에 있는지도 검증했습니다. |
| 실습 연장과 채점 | 실습 탭의 로그인 연장 버튼과 별도 확인 창을 사용했습니다. 기존 탭에서 확정하기 전에는 로그인이 바뀌지 않았습니다. 연장 후 편집 내용으로 실제 격리 채점기에 제출해 100점을 확인했습니다. |
| [교대](assets/seat168/remote.json) · [로컬 프록시](assets/seat168/proxy.json) | 학생의 두 번째 로그인, 이전 창의 수령 코드 제거, 보고서 초안 복구와 회귀 시나리오 22개를 확인했습니다. 닫힌 탭의 응답은 끝내고, 응답하지 않는 상위 서버에는 502를 전달하며 다음 요청은 200으로 처리했습니다. |
| [서버와 공통 도구](assets/seat168/backend.json) · [기관 설치 도구](assets/seat168/packaging.json) | 776건과 390건, 합계 1,166건이 통과했습니다. [최종 인증 관련 재검사](assets/seat168/focused.json)는 이 합계에 중복으로 넣지 않았습니다. |
| [설치 입력 복원](assets/seat168/bundle.json) | 설치 입력 482개와 제작용 파일 19개를 별도 Git 번들로 묶어 새 경로에서 복원·대조했습니다. 임시 번들과 복원본은 삭제했습니다. 가상 커밋 번호는 검증용입니다. 운영 저장소나 판매용 설치판은 갱신하지 않았습니다. |

## 기관의 실제 연동 점검

기관이 승인한 전용 시험 계정과 합성 수업을 사용하세요. 학생과 교수자는 각자 브라우저 프로필에서 진행합니다. 동일 프로필 검사는 합성 시험에 한정합니다.

1. 기관 관리자는 [Google 연동 설정](../operations/google-classroom.md)을 확인합니다. 이 기관에서 허용한 플러그인만 켜고 웹 공개 주소와 Google에 등록한 콜백 주소를 대조합니다. 개인 교수자 로그인과 MFA를 먼저 확인합니다.
2. 교수자는 Classroom에서 시험용 수업을 읽고 임시 분반에 연결합니다. 두 시험 학생의 학번과 이메일을 포털에 등록하고, 실제 명단과 일치하는 학생만 해당 수업을 열 수 있는지 확인하세요.
3. 학생은 실습을 열고 답안을 작성합니다. 로그인 남은 시간이 3분 이내일 때 연장을 시작하고, 원래 실습 탭에서 연장을 확정한 뒤 작성 내용과 공식 제출 점수를 확인합니다.
4. 교수자는 **조회 시간 확인·종료**에서 표시된 만료 시각을 확인합니다. **Classroom 조회 종료** 후 재조회에 연결이 필요한지, 이미 가져온 명단과 학생 수강 및 기존 점수가 유지되는지 확인합니다.
5. 교수자는 다시 연결하고 이전 탭의 종료 버튼을 눌러 새 연결이 유지되는지 확인합니다. 교수자 로그아웃 후 학생 포털은 유지돼야 합니다. 마지막에 포털과 Google에서 각각 로그아웃하세요.
6. 기록에는 시험판 식별값, OS·브라우저, 성공 여부, 실패 단계와 요청 ID만 남깁니다. 계정, 학번, 쿠키, 토큰, 명단 원문과 인증 콜백 URL은 수집하지 않습니다. 실제 Google 동의·기관 프록시·권한과 좌석 교대 확인 전에는 상용 출하 승인을 보류합니다.

## 기록만 확인

저장소 루트에서 실행합니다. 아래 검사는 추가 서버와 웹 빌드를 만들지 않습니다. 다음 판에서 코드가 바뀌면 이전 기록을 고치지 말고 새 검사로 대조하세요.

```bash
set -eu
r=docs/testing/assets/seat168
(cd "$r" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$r/source.sha256"
python3.12 -ISB scripts/portal_source_bundle.py --inspect | python3.12 -ISB -c 'import hashlib,json,sys
from pathlib import Path
r=Path("docs/testing/assets/seat168")
def load(name):
    return json.loads((r/(name+".json")).read_bytes())
old,new,failed,browser,remote,backend,kit,focused,bundle,proxy=map(load,("before","after","overlap","browser","remote","backend","packaging","focused","bundle","proxy"))
def pin(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
assert old["shared_cookie"] and old["grant_replaced"] and old["late_response"]==200 and old["late_cookie"]
assert not new["shared_cookie"] and not new["grant_replaced"] and not new["late_cookie"] and new["late_response"]==403
assert len(set(failed["failed"]))==13 and failed["source_sha256"]==old["code"]["src/autograde/google_auth_web.py"]
assert failed["tests_sha256"]==pin("tests/integration/test_google_concurrent_flows.py")
assert all(pin(k)==v for k,v in new["code"].items())
assert all(t["passed"] and t["synthetic"] and t["scratch_removed"] and not t["production_approved"] for t in (browser,remote))
assert browser["inputs_sha256"]==remote["inputs_sha256"]==bundle["inputs_sha256"]==json.load(sys.stdin)["inputs_sha256"]
assert bundle["temporary_removed"] and bundle["synthetic_snapshot"] and not bundle["production_approved"]
assert browser["preview_sha256"]==pin(r/"classroom.png") and browser["widths"]==[320,390,1280]
assert browser["first_callbacks"]==["teacher","student"] and browser["editor_renewal_grade"]==100
assert browser["disconnect"] and browser["teacher_logout"] and browser["student_remains_active"]
assert remote["claim_removed"] and remote["report_restored"] and len(set(remote["regression"]))==22
assert proxy["upstream_unavailable"]==502 and proxy["next_request"]==200 and not proxy["traceback"]
assert backend["passed"]==776 and kit["passed"]==390 and not set(kit["tests"]).intersection(backend["tests"])
assert focused["passed"]==86 and focused["tests"].items() <= backend["tests"].items()
for suite in (backend,kit,focused):
    assert suite["temporary_removed"] and not suite["skipped"] and not suite["production_approved"]
    for path,digest in suite["tests"].items():
        assert pin(path)==digest, path
print("verified",backend["passed"]+kit["passed"],"repeat",focused["passed"],"tabs",browser["first_callbacks"])'
```

## 변경 후 시험

Mac 일반 계정에서 Python 3.12, Playwright, Chrome, Node.js, `web/node_modules`, 로컬 Nginx, Docker와 승인된 Python 채점 이미지, Python 실습 ZIP을 준비합니다. [첫 수업 환경](first-class-flow.md)을 참조하세요. 실제 OAuth 키는 필요 없습니다. 아래 예시는 실습 ZIP이 있는 개발 장비에서 각 시험을 순서대로 실행합니다.

```bash
set -eu
qa="$PWD/.cache/asgi-acceptance/bin/python"
lab="$PWD/build/python-professor-check/ship96/work/Autograde-Python-Lab.zip"
out="$PWD/build/seat-google-01"
"$qa" -IB tests/isolated/check_google_flow_tabs.py --lab "$lab" --output "$out"
"$qa" -IB tests/isolated/check_student_seat_turnover.py --output "$out-student"
```

첫 명령에 `--preview "$out.png"`를 붙이면 지정한 새 경로에 합성 조회 패널을 한 장 보관합니다. 시험 원본에는 개인 정보를 넣지 마세요.

서버·공통 도구와 설치 도구는 아래 명령으로 다시 검사합니다. 인증 관련 시험만 필요하면 `("backend", "packaging")`을 `("focused",)`로 바꿉니다.

```bash
set -eu
export PYTHONPATH=.:src:tests/integration PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
.cache/asgi-acceptance/bin/python -B - <<'PY'
from pathlib import Path
import sys,subprocess,json,tempfile
for group in ("backend", "packaging"):
    info=json.loads(Path("docs/testing/assets/seat168",group+".json").read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable,"-B","-m","pytest","-q","-p","no:cacheprovider",
                        "--basetemp",tmp+"/pytest.noindex",*info["tests"]],check=True)
PY
```

### 중간 산출물

시험이 실패해도 먼저 해당 작업이 끝났는지 확인합니다. 같은 입력과 출력 경로에서 재시도하면 성공 후 표식과 일치하는 실패 사본도 정리합니다. 이번에 오류 종료와 Ctrl+C 사례를 추가로 검증했습니다. 표식이 없는 작업은 자동 정리하지 않습니다. 수정 전 생성된 [초기 시험 사본](assets/seat168/scratch.json)은 이번 작업에서 만든 경로와 파일, 변경 여부, 점유 해제, 후속 성공 기록을 따로 대조해 정리했습니다.

성공한 검사마다 `summary.json`에서 `scratch_removed`를 확인하고 `verified.json`과 이 요약만 남았는지 확인합니다. 이미 성공한 검사를 새 판으로 반복할 때는 새 전용 경로를 선택하세요. [빌드와 시험 사본 관리](../operations/build-storage.md)
