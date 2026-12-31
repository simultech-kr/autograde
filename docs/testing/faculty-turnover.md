# 교수자용 공용 PC에서 로그인과 좌석 교대 확인하기

[로그아웃과 분실 복구](../operations/instructor-personal-auth.md#로그아웃과-분실-복구) · [상단 메뉴 구조](../architecture/portal-information-architecture.md) · [포털 검증 환경](portal-checkout.md) · [기관 설치판별 검증](first-class-release.md)

**적용 범위**는 [R10.49.57 기관 평가판](../operations/classroom-57.md)과 같은 소스로 Python 서버와 Next.js를 함께 갱신한 개인 교수자 웹 로그인입니다. [신규 설치와 갱신 시험](faculty-release.md)에서 두 화면의 로그아웃과 기존 탭을 확인했습니다. .56 설치본, 공유 Basic 인증, 학생·IDE 로그인에는 적용되지 않습니다.

## 수업 전후에 보이는 화면

| 수업을 마칠 때 | 만료가 가까울 때 |
| --- | --- |
| ![계정·포털을 펼친 모습](assets/faculty-idle/menu-375.png) | ![종료 전 저장과 연장 안내](assets/faculty-idle/warning-375.png) |
| 분반 메뉴를 찾지 않고 상단 **계정·포털 → 로그아웃**을 누른다. | 필요한 내용을 저장하고 **계속 사용**을 누른다. 최대 로그인 시간을 넘기면 다시 로그인한다. |

| 다른 탭에서 돌아왔는데 연결이 끊겼을 때 | 로그아웃하거나 계정이 바뀌었을 때 |
| --- | --- |
| ![조회 내용을 가리고 다시 확인](assets/faculty-turnover/offline-375.png) | ![교수자 화면 종료 후 로그인 상태 확인](assets/faculty-turnover/ended-375.png) |
| [PC 화면](assets/faculty-turnover/offline-1366.png) · 확인하는 동안 학생 성적과 상세 창을 함께 가린다. 연결이 돌아오면 같은 로그인을 확인하고 보던 화면을 복원한다. | [PC 화면](assets/faculty-turnover/ended-1366.png) · 이전 탭의 입력과 결과를 제거한다. **로그인 상태 확인**에서 다시 시작한다. |

## 시험 결과

2026년 12월 27일 Apple Silicon Mac의 임시 데이터베이스와 합성 계정을 사용했다. 학교 계정이나 학생의 실제 성적은 사용하지 않았다.

[새 작업 사본 검사](assets/faculty-idle/checkout.json)에서 5,802개 파일을 별도 경로로 옮기고 Python과 웹 의존성을 설치했다. 서버 핵심 시험 816건, 웹 542건, 운영용 Next.js 빌드와 Chrome 화면 8개 묶음이 통과했다. 전체 Python 시험 22,549건은 수집만 했으며 그중 지정된 핵심 시험을 실행했다. 이 기록의 작업 사본 지문은 당시 시험 대상에 해당한다. 이후 분반 권한 회수 시나리오와 문서·검증 자료를 보완했다.

| 시험 | 확인한 동작 | 자료 |
| --- | --- | --- |
| 두 탭 이상, HTTPS와 실제 채점 | 빈 분반에 과제를 공개하고 합성 답안을 채점했다. 자동 확인을 끈 결과표, 학생 상세를 연 교실, 명단 검색, 내 계정 입력의 네 화면에서 세션 응답을 지연했다. 같은 로그인일 때만 검색·선택·입력을 유지했다. | [시험 결과](assets/faculty-turnover/checks.json) · [코드](../../tests/isolated/check_faculty_turnover.py) |
| 연결 단절과 복구 | Chrome에서 오프라인 전환 후 재시도와 온라인 복구를 확인했다. 상세 창 위에서 Esc를 세 번 연달아 눌러도 보호 화면을 해제하지 않았고 복귀 후 원래 상세 창을 유지했다. | [화면 지문](assets/faculty-turnover/SHA256SUMS) |
| 다른 탭 로그아웃 | Python 화면에서 로그아웃하면 Next.js의 두 화면을 종료했다. 반대 방향과 브라우저 뒤로 가기도 확인했다. 같은 교수자가 다시 로그인해 정상 응답 200을 받아도 새 로그인이라면 기존 화면을 열지 않았다. | [로그인 변경과 뒤로가기 기록](assets/faculty-turnover/checks.json) |
| 유휴 시간과 MFA | 가상 시계에서 110초가 남았을 때 알림이 표시됐다. 직접 연장한 후 30분간 활동이 없으면 401로 종료했다. 다른 탭 로그아웃 시 설정 키·복구 코드가 열린 문서에서 제거됐다. 조교의 분반 권한을 회수하자 다음 자동 확인에서 401로 기존 화면을 종료했다. | [시간과 응답 기록](assets/faculty-idle/report.json) · [320px](assets/faculty-idle/expired-320.png) · [코드](../../tests/isolated/check_faculty_idle.py) |
| 권한과 시간 경계 | 5초 간격 조회와 열린 교실 이벤트 스트림이 유휴 만료를 미루지 않는다. 만료·교체·권한 회수, 이전 양식의 POST, CSRF·출처 불일치, 10분 최초 등록·8시간 절대 제한, 기존 Basic 방식도 확인했다. | [서버 시험](../../tests/integration/test_instructor_session_activity.py) · [브라우저 예외 시험](../../web/tests/faculty-seat.test.ts) |
| 메뉴 정렬 | 320·375·1366px에서 개인 교수자 메뉴 항목의 왼쪽 선, 44px 이상의 높이, 겹침과 가로 넘침을 확인했다. 추가로 교수자·학생 메뉴, 보관 분반과 재제출 결과를 검사했다. | [밝은 메뉴](assets/faculty-idle/menu-1366.png) · [가로 320px 알림](assets/faculty-idle/warning-320.png) · [메뉴 8개 묶음](assets/faculty-idle/navigation.json) |

## 동작 기준

- 계정과 분반 권한을 확인하는 책임은 Python 서버에 있다. 로그인별 비교값은 동일 로그인인지 구분하는 용도로만 쓴다. 값만 제출해서 성적이나 계정 정보를 읽을 수 없다.
- 새 탭으로 이동해 문서가 숨겨질 때 내용과 제목을 가린다. 다시 보이거나 창이 포커스를 되찾으면 표시 전에 확인한다. 탭 간 신호에는 확인 요청만 실린다. 신호를 지원하지 않는 환경도 복귀와 기한 확인을 수행한다.
- 로그인 상태를 확인하는 GET은 유휴 시간을 연장하지 않는다. 실제 클릭·키 입력에 따른 활동 통지는 1분 간격으로 제한하고, **계속 사용**은 직접 확인한다. 직전 1분 안의 활동은 서버에서 중복 기록하지 않는다.
- 이미 보는 중인 화면은 일시적인 백그라운드 점검 실패만으로 편집 내용을 버리지 않는다. 다른 탭에서 돌아오거나 마지막 확인 기한을 넘기면 재확인 전까지 가린다. 비활성 탭이나 통신이 불가능한 환경에서는 모든 창에 즉시 종료 통지가 도달한다고 보장할 수 없다.
- 브라우저에서 내려받은 파일, 자동 완성 정보, 다른 서비스의 세션까지 정리하지 않는다. 공용 PC에서는 자리를 비울 때 OS 화면 잠금을 사용하고, 수업이 끝나면 각 서비스에서 로그아웃한다.

## 다시 실행

Mac의 저장소 루트에서 Python 3.12와 개발 의존성, 로컬 Chrome과 Playwright를 사용한다. [새 작업 환경 검사](portal-checkout.md)의 기본 서버 시험에 세션 회귀 시험이 포함되어 있다. 아래의 임시 HTTPS 실채점은 별도다.

```bash
set -eu
umask 077
mkdir -p build
run="$(mktemp -d "$PWD/build/faculty-check.XXXXXXXX")"
uv sync --locked --extra dev --extra server --extra discovery
uv pip install --python .venv/bin/python playwright==1.66.0
.venv/bin/python -B -m pytest -q tests/integration/test_instructor_session_activity.py
.venv/bin/python -IB tests/isolated/check_faculty_idle.py "$run/idle"
(cd web && npm ci --no-audit --no-fund && npm run typecheck && npm test && npm run build)
.venv/bin/python -B scripts/portal_browser_smoke.py --output "$run/navigation"
```

실채점은 Nginx, OpenSSL, Git, 로컬 Docker와 [시험용 ARM64 이미지](../../scripts/faculty_live.py)가 있는 환경에서 실행한다. `LAB`은 [지문이 고정된 학생 실습 ZIP](../../src/autograde/python_lab_browser.py) 경로다. 서버는 임시 포트와 인증서를 사용한다. 운영 설정을 넘기지 않는다.

```bash
LAB="$PWD/release/Autograde-Python-Lab.zip"
test -f "$LAB"
.venv/bin/python -IB tests/isolated/check_faculty_turnover.py \
  --web "$PWD/web" --lab "$LAB" --out "$run/turnover"
(cd "$run/turnover" && shasum -a 256 --quiet -c SHA256SUMS)
```

[시험 요약과 적용 범위](assets/faculty-idle/tests.txt) · [자료 지문](assets/faculty-idle/SHA256SUMS)

## 기관의 두 좌석에서 확인

1. 시험용 교수자와 모의 학생만 사용한다. 좌석 A에서 실습 교실과 성적표를 따로 열고, 좌석 B에서 모의 학생이 첫 제출과 재제출을 한다.
2. A에서 학생 상세를 열고 다른 탭의 계정 메뉴에서 로그아웃한다. 결과표와 교실로 돌아가서 이름·성적·검색값이 남지 않는지 확인한다. 브라우저 뒤로 가기도 확인한다.
3. A에서 새 계정으로 로그인한다. 원래 탭에는 종료 안내만 보여야 한다. B에서도 학생 포털과 IDE를 종료하고 다음 사용자가 이전 제출이나 코드를 볼 수 없는지 확인한다.
4. A에서 자동 갱신만 켜고 30분 동안 조작하지 않는다. 연장하지 않았을 때 만료되는지 확인한다. 같은 시험을 기관 프록시와 실제 브라우저 정책 아래에서 반복한다.
5. 시험 전용 조회 계정으로 새로 로그인한 뒤, 별도 관리자 브라우저에서 그 계정의 시험 분반 권한을 회수한다. A에서 다음 상태 확인 때 기존 수업 화면이 종료되는지 확인한다. 실수업 계정은 사용하지 않는다.
6. 결과가 다르면 해당 좌석 사용을 중지하고 시각, 화면 이름, HTTP 상태, 요청 ID만 기록한다. 학생 화면, 다운로드 파일, 로그인 쿠키, MFA 키를 장애 기록에 넣지 않는다.

이 기록은 한 대의 Mac에서 수행한 합성 시험이다. 실제 학교 프록시와 물리 좌석 시험은 기관에서 별도로 기록한다.
