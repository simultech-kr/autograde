# 교수자 계정 관리와 분반 권한 확인

[관리자 사용법](../operations/instructor-personal-auth.md) · [메뉴 구조](../architecture/portal-information-architecture.md) · [시험 자료 지문](assets/faculty-accounts/SHA256SUMS)

2026년 12월 27일에 R10.49.54 이후의 개발 소스를 시험했습니다. 같은 변경이 [R10.49.55 설치·갱신 파일](../operations/server-55.md)에 포함됐습니다. [화면 둘러보기](portal-accounts.html)와 [설치 후 시험 결과](server-accounts-release.md)에서 확인할 수 있습니다. 시험용 수업과 계정을 사용했고 운영 서버에는 접속하지 않았습니다.

## 누가 담당 분반을 변경했는지 확인하기

**계정·포털 → 교수자 계정 관리**에서 **계정별 담당 분반**을 선택합니다. 이름 옆의 **이력 보기**를 누르고 **작업 종류**를 **담당 분반**으로 설정합니다. 아래 예시에서 수업 관리자는 담당 교수에게 Python 기초 실습 02분반을 배정한 뒤 회수했습니다. 위쪽 행이 더 최근입니다.

![교수자 권한 추가와 회수 기록](assets/faculty-accounts/grants-1366.png)

같은 기록을 좁은 화면에서는 한 건씩 카드로 읽을 수 있습니다. 필터를 적용하면 해당 결과로 이동합니다. **조회 조건 변경**을 누르면 필터로 돌아갑니다.

![모바일에서 본 권한 변경 두 건](assets/faculty-accounts/grants-390.png)

[계정 생성 화면](assets/faculty-accounts/accounts.png) · [모든 계정의 최근 활동](assets/faculty-accounts/history-1366.png)

## 교수자가 입력을 다시 시도하는 화면

[데스크톱 로그인](assets/faculty-accounts/login-1366.png) · [휴대폰 로그인](assets/faculty-accounts/login-390.png) · [인증 앱 등록 재시도](assets/faculty-accounts/confirm-retry-390.png) · [비밀번호 변경 재시도](assets/faculty-accounts/password-retry-1366.png)

로그인과 인증 앱 등록 중에는 상단에 포털 이름과 돌아갈 곳만 표시합니다. **내 교수자 계정**에서 비밀번호를 변경하다 오류가 나면 원래 메뉴와 해당 양식으로 이동하는 버튼을 유지합니다. 시험 중 설정 키나 복구 코드가 있는 화면은 저장하지 않았습니다.

## 직접 확인한 동작

| 시험 | 결과 |
| --- | --- |
| [임시 HTTPS 서버](assets/faculty-accounts/https.json) | 로컬 Nginx 1.31.10, Next.js 운영 빌드, Uvicorn ASGI와 SQLite를 함께 실행했습니다. API·웹 준비, IDE API 경로, Next.js 상태, 교수자·학생 포털, 학생 세션 시작, 교수자 로그인 8개 항목을 확인했습니다. |
| 관리자와 교수자 | 관리자 최초 MFA 등록, 02분반 개설, 교수자 생성과 배정, 교수자 로그인과 MFA 등록을 완료했습니다. 교수자의 관리 이력 접근은 403으로 거절됐습니다. |
| 잘못된 인증 코드 | 분반 배정 요청을 401로 거절했습니다. 대상 교수자와 분반은 유지하고, 비밀번호와 인증 코드 입력칸은 비웠습니다. |
| 권한 회수 후 서버 재시작 | 기존 교수자 탭은 다음 요청에서 로그인 화면으로 이동했습니다. 관리자 탭의 같은 필터에서 회수와 배정 두 건이 최신순으로 다시 나타났습니다. |
| [두 탭의 로그인](assets/faculty-accounts/tabs.json) | 먼저 로그인한 탭과 최초 MFA 등록 중인 계정을 각각 확인했습니다. 이전 양식 제출은 403으로 막고 안내에서 현재 계정으로 돌아갔습니다. 로그인 성공 전에 동시에 도착한 두 요청의 순서까지 보장하는 시험은 아닙니다. |
| [교수자 로그인과 내 계정](assets/faculty-accounts/access.json) | 너비 320~1920px 10종 × 테마 2종 × 화면 7종을 시험했습니다. 140개 조합에서 로고의 왼쪽 정렬과 가로 넘침을 점검했습니다. 인증 앱 코드 오류 전후와 비밀번호 변경 오류 전후에 메뉴 위치가 유지됐습니다. |
| [인증 재시도](../../tests/integration/test_instructor_personal_retry.py) | 최초 관리자와 담당 교수자가 코드를 5번 잘못 입력한 뒤 6번째 시도에서 429와 대기 시간 60초를 받았습니다. 시험 시계를 61초 진행한 뒤 같은 설정 키로 등록했습니다. 비밀번호 불일치·길이 오류 후에도 일회용 복구 코드는 정상 변경에 한 번만 사용됐습니다. 세션 회수 후에는 양식이 표시되지 않았습니다. |
| [화면 위치](assets/faculty-accounts/layout.json) | Chrome 159에서 너비 320~1920px 15종 × 테마 2종 × 계정 관리·전체 이력·담당 분반·빈 결과 4개 상태를 확인했습니다. 120개 조합에서 상단·수업·계정 메뉴의 위치 변화, 가로 넘침과 검사 대상의 잘림이 없었습니다. |
| [이전 기록과 필터](../../tests/integration/test_instructor_account_history.py) | 111개 로그인보다 앞선 기록 조회, 페이지 이동 중 새 로그인 삽입, 조건 변경, 삭제된 분반, 과거 복구 코드 사용자 표시, 잘못된 링크와 권한 거부를 시험했습니다. |
| [수업 설정의 하위 화면](../../tests/integration/test_instructor_stable_menu.py) | 보관·삭제 확인과 정보·상태 변경 오류 화면에서 선택과 돌아가기 경로가 유지됩니다. 분반 전환은 대상의 설정으로만 이동합니다. 삭제 성공 후에는 교과목·분반 관리로 돌아갑니다. |

## 재현 방법

아래 명령에서 단위·통합 시험 파일 24개에 포함된 **525건이 모두 통과**했습니다. 실행 시간은 185.69초였습니다. 브라우저 시험은 이 숫자에 포함하지 않았습니다.

저장소 루트에서 Python 3.12, 프로젝트 의존성, pytest와 Playwright를 준비합니다. 브라우저 시험은 설치된 Chrome을 사용합니다. `PY`에 해당 Python 실행 경로를 지정합니다. 아래 세 브라우저 시험은 임시 HTTP 서버를 로컬에서만 사용합니다.

```bash
set -eu
umask 077
: "${PY:?시험 환경의 Python 3.12 경로를 지정하세요}"
mkdir -p build
RUN=$(mktemp -d "$PWD/build/accounts.XXXXXXXX")
PYTHONPATH=src "$PY" -B -m pytest -q -p no:cacheprovider \
  tests/unit/test_{instructor_browser_sessions,instructor_identity,instructor_results_settings,operations_portal,deployment_runner,platform_http,platform_http_bundle,platform_asgi,asgi_server,portal_classroom_release}.py \
  tests/integration/test_{instructor_account_history,instructor_personal_retry,instructor_login_tabs,instructor_grant_picker,instructor_browser_auth,instructor_stable_menu,instructor_personal_auth,instructor_task_navigation,portal_ui_navigation,course_privacy_archive_web,course_deletion_web,instructor_web,instructor_runtime,course_start}.py
"$PY" -IB tests/isolated/check_instructor_login_tabs.py
"$PY" -IB tests/isolated/check_instructor_account_access.py "$RUN/access"
"$PY" -IB tests/isolated/check_faculty_accounts.py "$RUN/layout"
```

[HTTPS 시험](../../tests/isolated/check_faculty_accounts_https.py)은 별도 시험 장비에서 실행합니다. 이 시험에는 로컬 Docker, [시험용 채점기](../../scripts/faculty_live.py), Nginx와 Node.js, 빌드한 `web` 폴더와 지문을 확인한 `Autograde-Python-Lab.zip`이 필요합니다. 임시 인증서는 이 시험의 브라우저에만 적용합니다. 기존 서버 설정과 운영체제 신뢰 저장소를 바꾸지 않습니다.

```bash
: "${LAB:?시험용 Python 실습 ZIP의 경로를 지정하세요}"
"$PY" -IB tests/isolated/check_faculty_accounts_https.py --lab "$LAB" --next "$PWD/web" "$RUN/https"
(cd docs/testing/assets/faculty-accounts && shasum -a 256 -c SHA256SUMS)
```

화면 캡처의 시각은 실행할 때마다 달라집니다. 마지막 지문 확인은 보관한 시험 자료의 무결성만 검사합니다. 기관의 프록시가 로그인 응답의 두 `Set-Cookie` 헤더를 각각 전달하는지, 실제 학내망에서 권한 회수 후 새 요청이 차단되는지는 설치 시 다시 확인합니다.
