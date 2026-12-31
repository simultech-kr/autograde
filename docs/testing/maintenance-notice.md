# 포털 점검 공지와 IDE 재제출 확인 시험

[운영 방법](../operations/maintenance-notice.md) · [과제 등록](assets/seat142/teacher.png) · [마감 시각 경고](assets/seat142/deadline.png) · [학생 포털](assets/seat142/student.png)

개발 소스에서 합성 수업과 계정만 사용했습니다. Python 포털과 Next.js 운영 빌드를 루프백에 연결했습니다. 학생 PC의 표준 시간대가 다를 때도 한국 시각으로 안내하는지 확인하기 위해 브라우저 시간대를 미국 서부로 설정했습니다.

| 확인 범위 | 관찰 결과 |
| --- | --- |
| [브라우저 50개 조합](assets/seat142/portal/summary.json) | Chrome에서 학생 과제, 교수자 과제 작성, 제출·채점, 실습 교실, 자바스크립트 없이 보는 과제 작성 화면을 320·390·768·1101·1366px와 두 테마로 검사했습니다. 안내가 화면 밖으로 잘리거나 상위 메뉴를 바꾸지 않았습니다. |
| 점검 전·후 | 마감과 예정 시각이 30분 차이면 안내가 나타나고 31분이면 사라졌습니다. 마감 없음으로 전환할 때도 경고가 사라졌습니다. 공지 조회 응답을 브라우저에서 끊고 다시 연결했을 때 이전 시각과 재확인 안내가 유지되다가 정상으로 돌아왔습니다. |
| 요청 범위 | 학생 로그인 전후 공지 요청에 쿠키·인증 헤더·참조 주소가 없고 공개 시안에서 공지 조회가 발생하지 않았습니다. 서버는 시각 이외의 값을 반환하지 않습니다. |
| [Python 657건과 웹 612건](assets/seat142/tests.txt) | 서버·페이지·패키징 644건과 시각 대조 13건을 따로 실행했습니다. 자정 전후, 다른 포털의 설정 분리, 잘못된 설정, 시간 변경, 편집기에서 공지 중 코드와 포커스 유지, 외부 연결과 상태 변경 요청 거부를 포함합니다. |
| [VS Code 확장 935건](assets/seat142/extension/summary.json) | 격리 복사본에서 TypeScript를 컴파일하고 수동 재전송 전 조회, 이미 접수된 경우, 조회 장애, 구형 서버와 로그인 변경을 포함한 전체 Node 시험을 실행했습니다. 기존 동일 요청 키를 쓰는 전송 계층 재시도는 유지했습니다. |
| [중간 산출물 정리](assets/seat142/retirement/summary.json) | 두 차례 웹 시험의 작업 폴더, 확장 재검증 사본과 최종 검증으로 대체한 임시 파일을 정리했습니다. 네 기록의 논리 크기는 총 264,926,868바이트입니다. 디스크의 실제 여유 공간 변화는 측정하지 않았습니다. |

첫 화면 검증 뒤 공지가 실습 편집기에 가려지는 문제를 수정했습니다. 웹 시험에서 공통 컴포넌트를 불러오지 못한 문제와 테스트 코드의 TypeScript 타입 오류를 바로잡고 웹 전체 시험·운영 빌드와 브라우저 검사를 다시 실행했습니다. [첫 화면 시험](assets/seat142/first/summary.json)과 중복 집계하지 않았습니다.

**인수 범위**는 로컬 소스 검증입니다. 타이머 대조는 모의 systemd 응답을 사용했습니다. [이전 Ubuntu 실험](ubuntu-vault.md)의 예약 실행과 새 기능을 한 배포본에서 함께 검증한 것은 아닙니다. 다음 후보판에서 실제 설치 계정으로 시간 대조, HTTPS와 Nginx, VSIX 설치, 점검 중 중단된 제출과 재개 후 접수·점수, 공용 좌석 교대를 확인해야 합니다.

## 기록만 대조

저장소 루트에서 실행합니다. 원본이 이후 변경되면 해당 소스의 지문은 달라집니다. 당시 기록을 현재 판의 통과 기록으로 사용하지 마세요.

```bash
set -eu
evidence=docs/testing/assets/seat142
(cd "$evidence" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$evidence/source.sha256"
python3.12 -ISB - <<'PY'
from pathlib import Path
from hashlib import sha256
import json
root = Path("docs/testing/assets/seat142")
def read(name):
    return json.loads((root/name).read_bytes())
def proof(name):
    result = read(name + "/summary.json")
    assert result.pop("scratch_removed") is True
    assert result["passed"] and not result["production_approved"]
    assert result == read(name + "/verified.json")
    assert not list((root/name).glob("work-*"))
    return result
portal = proof("portal")
assert portal["layouts"] == 50 and portal["preview_silent"]
assert portal["source"] == proof("retirement")["source"]
for name, digest in portal["images"].items():
    assert sha256((root/name).read_bytes()).hexdigest() == digest
assert proof("extension")["tests"] == 935
assert sum(proof(name)["bytes"] for name in ("first","portal","extension","retirement")) == 264926868
print("화면, 시험과 정리 기록 일치")
PY
```

## 다시 시험하기

개발 환경에서 Python 시험 의존성, Playwright와 Chrome, 프로젝트가 지원하는 Node.js와 `web/node_modules`를 준비합니다. 저장소의 `build` 아래 사용하지 않은 출력 경로를 지정하세요.

```bash
PY=.cache/asgi-acceptance/bin/python
PYTHONPATH="$PWD:$PWD/src:$PWD/tests/integration" "$PY" -B -m pytest -q -p no:cacheprovider \
  tests/unit/test_{web_design_shell,web_design_tokens,web_theme,student_consent_prompt,instructor_draft_browser,instructor_classroom,bicycle_web_runtime,portal_launcher,maintenance,platform_asgi,pilot_portal_drain,pilot_portal_dependencies,pilot_portal_runner_image,python_institution_kit}.py tests/integration/test_instructor_browser.py tests/unit/test_maintenance_clock.py
(cd web && node --test tests/*.test.ts)
"$PY" -IB tests/isolated/check_portal_maintenance.py --output build/maintenance-rehearsal
```

확장은 `extensions/vscode`의 전용 개발 사본에서 `npm test`를 실행합니다. 이 명령은 사본의 `out`을 새로 만듭니다. 운영 IDE 설치 경로에서는 실행하지 마세요.

브라우저 검증기는 웹 의존성을 재설치하지 않습니다. 기존 작업 폴더와 별도인 소스 사본에 운영 빌드를 만들고 Chrome을 종료한 뒤 입력과 결과를 대조합니다. 출력의 `trial/summary.json`에서 `scratch_removed`가 참인지 확인합니다. 실패했거나 사용 중인 복사본은 보존합니다. [보관 기준](../operations/build-storage.md#점검-공지와-실습-편집기)을 따르세요.
