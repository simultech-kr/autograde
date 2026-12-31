# Autograde 포털 개발과 화면 검증

이 문서는 저장소의 Python 서버와 Next.js 웹을 함께 수정하는 개발자용입니다. 수업을 진행하려면 [첫 수업 안내](first-portal-class.md), 기관 설치본을 준비하려면 [서버와 채점기 설치](classroom-55.md)를 보세요.

## 화면과 권한

교수자 화면의 상단은 계정과 포털 이동, 분반 선택을 맡고 왼쪽은 선택한 수업의 작업을 표시합니다. [분반과 권한별 화면 예시](../testing/portal-checkout.md#분반이-없는-교수자와-오래된-링크)를 기준으로 확인하세요. 담당 분반이 없으면 이동할 수 없는 선택창을 숨깁니다. 이때 등록 권한이 확인된 관리자에게는 첫 교과목·분반 등록을 안내하고, 다른 교수자에게는 담당 수업과 권한 확인을 안내합니다.

주소에 명시한 분반 또는 과제가 유효하지 않으면 다른 분반이나 과제의 점수·학생 목록을 대신 열지 않습니다. 이전 화면에 남은 학생 검색 조건도 재선택 링크에 넣지 않습니다. 서버가 허용한 선택 경로가 있으면 해당 업무의 분반 선택 화면을 사용합니다.

| 진입점 | 할 수 있는 일 | 접근 조건 |
| --- | --- | --- |
| `/instructor` | 담당 수업 선택, 과제 작성·검증·공개, 수강생과 자료 관리, 학생별 결과·학기 정산 | Python에서 교수자 인증과 담당 분반, 기능별 권한 확인 |
| `/app` | 제출·채점 현황에서 과제·학생·상태별 검색, 최신 제출과 이전 최고점 비교, 제출 상세로 이동 | 해당 수업에 Next.js 결과 화면이 활성화되고 `results.read` 허용 |
| `/app/classroom` | 학생 카드에서 IDE 연결·최근 활동·공식 제출을 확인하고 상세 창에서 IDE 작업 요청 | `classroom.read` 필요. 작업 요청과 화면 공유는 각각 별도 권한, 지원하는 IDE와 학생 확인 필요 |
| `/app/student` | 가입·로그인, 수강 선택, 과제 수령, 자료 다운로드, 제출 기록과 공개된 내 점수 확인 | 로그인 후 분반별 수강 상태와 과제 공개 범위 적용 |

**교수자**는 상단의 **담당 수업**에서 시작합니다. 관리 권한과 서버 설정에 따라 **교과목·분반 관리**, **서버·실습실 운영**이 보입니다. **교과목·분반 전환**에서 분반을 고르고 **이동**을 눌러야 전환됩니다. 개인 계정은 **계정·포털**에서 관리합니다.

왼쪽 **수업 메뉴**는 **수업 → 과제·평가 → 학습자료 → 수강생 → 설정** 순서입니다. 다른 분반에서만 가능한 업무에는 **다른 수업**을 표시하고 수업 선택으로 연결합니다. 어떤 분반에서도 허용되지 않는 업무는 숨깁니다. 너비 1100px 이하에서는 **수업 메뉴**를 펼쳐 사용하고 Esc로 닫습니다. 본문 위의 위치 경로와 돌아가기 링크로 상위 화면에 복귀합니다.

**학생**의 상단 메뉴는 **내 수업 · 수강 선택 · 내 계정 · 정보 활용 설정**입니다. Google 계정에서는 **수강 선택**이 **수업 연결**로 표시됩니다. 수업을 열면 **실습 과제 · 학습 자료 · 내 점수** 탭이 보입니다. 본인 확인용 활성화 코드는 **내 계정**에서 입력하고, 과제 수령 코드는 IDE에 입력합니다.

과제 설정에 따라 학생은 브라우저에서 Python 코드를 작성·연습하고 답안을 저장하거나 공식 제출할 수 있습니다. 보고서가 연결된 과제에는 실습 보고서가 제공됩니다. **연습 결과는 성적에 반영되지 않습니다.** 공식 제출 후에는 접수번호를 확인합니다. 최신 제출이 채점 중이면 이전 최고점과 구분하고, 점수가 아직 없으면 0점으로 표시하지 않습니다. 총점만 공개하는 과제는 항목별 피드백을 숨깁니다.

## 서버와 웹의 경계

- Next.js는 `/app`과 그 하위 경로를 제공합니다. 브라우저는 같은 출처의 `/instructor/api/v1/`, `/student/api/`를 통해 Python에 요청합니다. 로그인, 분반 권한, 파일 전송, 제출 접수, 채점과 결과 공개는 Python 쪽에서 처리합니다.
- 교수자 메뉴를 바꾸면 [Python 메뉴 정의](../../src/autograde/instructor_navigation.py), [Next.js의 분반별 링크](../../web/src/features/navigation.ts), [공통 화면 틀](../../web/src/components/InstructorUI.tsx)을 함께 확인합니다. URL에 수업이나 과제 식별자가 있어도 서버가 허용한 범위에서만 엽니다.
- **제출·채점 현황**은 자동 확인을 켜면 보이는 탭에서 약 5초마다 변경을 확인합니다. **새 제출 자동 반영**은 검색·상태·테스트 필터가 없는 최근 제출순 첫 페이지에서 동작합니다. 목록이 바뀌었다는 안내가 나오면 **최신 결과 반영**을 누릅니다. **실습 교실**은 서버 전송 이벤트(SSE)를 사용합니다. 재연결 중인 카드는 마지막으로 확인한 상태입니다.
- 두 화면의 공통 색상·간격·글꼴은 [web_tokens.css](../../src/autograde/web_tokens.css)에서 관리합니다. 변경 후 Next.js를 다시 빌드하고 Python과 Next.js를 모두 재시작합니다.

## 새 작업 환경에서 한 번에 검증하기

macOS 또는 Ubuntu에서 일반 계정으로 Python 3.12, Git, uv, [웹 기준 버전](../../web/.nvmrc)의 Node.js, npm, Google Chrome을 준비하세요. [웹 지원 범위](../../web/package.json)는 24.15 이상 24.x 또는 26.x입니다. 저장소 루트에서 다음 명령을 실행합니다.

```sh
python3.12 -ISB scripts/check_portal_checkout.py
```

[검사 도구](../../scripts/check_portal_checkout.py)는 임시 작업 사본에서 의존성을 설치하고 Python 시험 수집과 주요 서버 시험, 웹 타입 검사·단위 시험·빌드, Chrome 화면 시험을 실행합니다. 커밋 전 수정 사항과 새 파일도 포함하려면 `--worktree`를 붙입니다. 결과 폴더의 **index.html**에서 통과 여부와 화면 비교를 열어 보세요. 자동 처리에는 `summary.json`의 `passed`와 종료 코드를 함께 사용합니다. [실행 기록과 오류 해결](../testing/portal-checkout.md)

## 직접 화면을 열고 수정하기

아래 과정은 개발자가 특정 화면을 직접 재현할 때 사용합니다. 모든 터미널은 저장소 루트에서 시작합니다.

**터미널 1**에서 의존성을 설치하고 웹 시험과 배포 모드 빌드를 실행합니다.

```sh
uv sync --locked --python 3.12 --extra dev --extra server --extra discovery
uv pip install --python .venv/bin/python playwright==1.66.0
uv pip check --python .venv/bin/python
cd web
npm ci --include=dev
npm run typecheck && npm test && npm run build
./node_modules/.bin/next start --hostname 127.0.0.1 --port 18285
```

`http://127.0.0.1:18285/app/healthz`는 Next.js 응답만 확인합니다. `/app/preview`와 `/app/preview/portal`은 예시 데이터 화면입니다. 인증과 제출 흐름을 확인하려면 다음 단계에서 Python을 연결하세요.

**터미널 2**에서 임시 SQLite와 모의 계정을 사용하는 시험 서버를 시작합니다.

```sh
PYTHONPATH=src .venv/bin/python -B scripts/check_student_portal_fixture.py \
  --scenario roles --port 18286 --next-port 18285
```

브라우저에서 `http://127.0.0.1:18286/app/student`를 열고 터미널 2에 출력된 시험용 학번과 비밀번호로 로그인합니다. 이 주소는 두 서버를 같은 출처로 연결합니다. 운영 CSV와 실제 학생 계정은 필요 없습니다.

## 회귀 시험

**터미널 3**에서 로그인·분반 권한, 성적 공개와 재제출, 화면 배치를 점검합니다. 아래 파일 선택 문법은 Bash와 Zsh에서 동작합니다.

```sh
PYTHONPATH=src .venv/bin/python -B -m pytest -q -ra \
  tests/unit/test_{instructor_identity,student_scores_view,platform_worker,fixed_stdio_grader}.py \
  tests/integration/test_{instructor_browser_auth,instructor_personal_auth,instructor_login_tabs,student_registration,student_gradebook_http,student_attempt_feedback,python_decimal_grading}.py

RUN=$(mktemp -d)
.venv/bin/python -IB tests/isolated/check_instructor_account_access.py "$RUN/access"
PYTHONPATH=src .venv/bin/python -B tests/isolated/check_student_attempts_next.py --next-port 18285
.venv/bin/python -B tests/isolated/check_portal_navigation.py --port 18286 --output "$RUN/nav"
.venv/bin/python -B tests/isolated/check_portal_menu_fit.py --port 18286 --output "$RUN/menu"
printf '%s\n' "$RUN"
```

- [계정 시험](../testing/faculty-accounts.md)은 합성 교수자 계정을 사용합니다. 학생 재제출 시험은 별도 임시 서버에서 최신 6점과 이전 최고 10점이 구분되는지 확인합니다. 이 시험은 채점 결과를 모의로 입력합니다.
- [화면 이동 시험](../testing/portal-navigation.md)에서는 320~1920px의 너비 8종을 확인합니다. `nav/geometry.json`과 화면 캡처를 검토하고, 추가 배치 시험의 `menu/report.json`에서 학생 메뉴 위치 변경(`shiftedStudentLayouts`)과 교수자 선택 항목 잘림(`clippedFacultySelections`)이 모두 0인지 확인합니다. 시험 후 터미널 2와 1에서 각각 Ctrl+C로 종료합니다.

## 배포 전 확인

기관용 Python 수업 서버는 [검토한 입력으로 두 설치판 만들기](../testing/first-course-release.md#다시-빌드하기)를 따릅니다. 개발용 웹이 빌드되더라도 개별 파일이 설치판에 빠질 수 있습니다. 새 모듈을 추가하면 설치 입력과 상대 경로를 확인하고 ZIP에서 실제 첫 수업을 진행하세요.

위 명령은 로컬 시험용입니다. 기존 소스 설치는 [통합 실행기](pilot-full-stack-launcher.md)의 빌드·사전 검사 절차와 [Nginx 연결](nextjs-pilot.md)을 따릅니다. `web`의 `npm start` 기본 주소는 `127.0.0.1:18082`입니다. 시험용 18285·18286 포트를 외부에 열 필요가 없습니다.

기관 설치본은 [해당 판의 설치·갱신 안내](server-55.md)를 따릅니다. 실제 채점기와 HTTPS 프록시를 통한 제출·재제출은 [격리 수업 시험](../testing/python-https-acceptance.md)으로 별도 확인합니다. Google 연동을 사용하는 기관은 시험용 계정으로 기관의 로그인과 수강 명단 연결도 확인하세요.
