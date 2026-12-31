# 새 작업 환경에서 교수자·학생 포털 검증하기

현재 검사에는 [개인 교수자 세션과 자동 조회](faculty-turnover.md), [학생 좌석 교대와 여러 탭의 로그아웃](shared-turnover.md)이 포함됩니다. 임시 HTTPS 서버 및 Docker에서 실제 채점과 교수자 탭 로그아웃까지 재현하려면 [별도 브라우저 시험](faculty-turnover.md#다시-실행)을 이어서 실행하세요.

[개발판 검사 결과](assets/course-opening/portal.json) · [분반 운영 시작 화면과 재현](course-opening.md) · [.60 화면 비교](assets/field-portal60/index.html) · [.60 자료 지문](assets/field-portal60/SHA256SUMS) · [포털 개발과 역할별 메뉴](../operations/portal-development.md) · [기존 메뉴 변경 이력](portal-navigation.md)

## 언제 실행하나요?

담당자가 새 컴퓨터에서 포털을 인수하거나, 메뉴·권한·성적 표시를 수정한 뒤 실제로 설치부터 화면 확인까지 다시 되는지 점검할 때 사용합니다. 운영 서버나 학생 계정은 필요 없습니다. 소스에 포함된 시험 프로그램을 실행하므로 검토한 저장소에서 실행하세요.

개발 중 기존 의존성을 재사용하고 성공 시 임시 웹 빌드와 화면 캡처를 지우려면 [화면만 빠르게 재검사](../operations/build-storage.md#포털-화면을-반복해서-검사할-때)를 사용하세요. 아래 전체 검사는 서버·웹 테스트와 화면 갤러리도 포함합니다.

## 한 번에 실행

Mac 또는 Ubuntu 일반 계정에서 Git, Python 3.12, uv, npm, Node.js와 데스크톱 Google Chrome을 준비합니다. 웹의 [기준 버전](../../web/.nvmrc)은 Node.js 26.15.1이고 [허용 범위](../../web/package.json)는 24.15 이상 24.x 또는 26.x입니다. 한글 글꼴을 설치하고 첫 실행 시 Python과 npm 패키지를 받을 수 있게 합니다. 관리자 권한이나 사용 중인 포털을 끌 필요는 없습니다.

저장소 루트에서 작업 중인 수정 사항까지 시험하려면 다음 한 줄을 실행합니다.

```sh
python3.12 -ISB scripts/check_portal_checkout.py --worktree
```

커밋된 기준판을 검증할 때는 `--worktree`를 빼세요. 이 경우 수정·신규 파일이 발견되면 설치 전에 중단합니다. Git이 추적하는 파일과 무시되지 않은 새 파일만 임시 폴더에 복사합니다. Git 병합 충돌, 추적 중인 동기화 충돌 사본, 경로를 벗어나는 링크와 필수 파일 누락은 두 모드 모두 거부합니다. 프로젝트의 기존 가상환경, 웹 의존성, 빌드 결과와 운영 설정을 재사용할 필요가 없습니다. 패키지 관리자의 다운로드 캐시는 사용할 수 있습니다.

1. 출력된 새 결과 폴더에서 **index.html**을 엽니다. 기본 위치는 `build/portal-check-…`입니다. 지정하려면 `--output build/qa-01`처럼 실제로 있는 상위 폴더 아래에 새 이름을 줍니다.
2. **검사 과정**에서 중단된 단계와 재시도 방법을 확인합니다. 성공하면 **화면 비교**에서 교수자 제출 현황·과제 관리와 학생 수업·점수·로그아웃 확인 화면을 펼칩니다. 이미지를 누르면 원본이 열립니다.
3. 자동 판정은 종료 코드 0과 [summary.json](assets/field-portal60/summary.json)의 `passed: true`를 함께 요구합니다. [화면별 기록](assets/field-portal60/screens/summary.json)은 각 검사 결과 파일의 상대 경로를 제공합니다. 보고서를 보관할 때 같은 폴더 구조를 유지하세요.

실행 중에는 항상 전체 판정이 미완료입니다. 종료 시 임시 소스와 시험 서버를 정리합니다. 사용 중인 포트의 다른 프로세스를 종료하지 않습니다. 결과 폴더의 로컬 로그에는 개발 경로가 포함될 수 있으므로 외부로 전달하기 전에 검토하세요.

## 시험 데이터가 남는 경우

[묶음별 정리를 적용한 전체 검사](assets/batch92/portal.json)에서 서버 1,655건과 웹 583건, Chrome 10개 묶음을 확인했습니다. [첫 묶음의 모듈과 시험 수](assets/batch92/batch-01.json)부터 [마지막 묶음](assets/batch92/batch-10.json)까지 각 기록이 해당 실행의 소스 지문과 일치했습니다. 서버 시험 정리량의 합계는 1,153,440,390바이트입니다. [정리 조건 시험](assets/batch92/checks.json) · [결과 화면의 링크와 표시 검증](assets/batch92/review.json) · [기록 지문](assets/batch92/SHA256SUMS)

- Python 수집은 `server-fixtures/work-…`에서 실행합니다. 서버 시험은 최대 8개 모듈씩 순서대로 실행하고 `server-fixtures/batch-01/work-…`처럼 매번 새 임시 폴더를 만듭니다. 앞선 시험의 폴더를 pytest에 다시 넘기지 않습니다.
- 한 묶음이 끝나면 수집한 모듈별 시험 수와 실제 결과, 원본과 사본의 포털·시험 파일 지문을 대조합니다. 누락·실패·건너뛰기가 없으면 해당 묶음의 `verified.json`을 기록하고 다시 읽습니다. 그 묶음의 임시 파일을 지운 뒤에만 `summary.json`을 남기고 다음 묶음을 시작합니다.
- `index.html`에서 정리한 묶음 수, 파일 크기의 누적 합과 가장 큰 묶음의 크기를 확인할 수 있습니다. 웹 빌드와 Chrome 화면 검사, 최종 소스 대조까지 마치면 수집 폴더도 정리합니다. 이때 `server-fixtures/summary.json`의 `temporary_file_bytes`는 수집 폴더와 모든 묶음의 합입니다. 같은 값을 두 번 더하지 마세요.
- 실패하거나 중단되면 해당 묶음의 파일과 로그, 이전 묶음의 기록을 유지합니다. 웹 검사에서 중단되면 이미 통과한 서버 묶음의 임시 DB는 남지 않습니다. 이 경우에도 전체 검사는 미완료입니다. 원인을 수정한 뒤 새 출력 경로에서 다시 실행하세요.
- 저장소 안에서 만든 새 결과 폴더에는 자체 `.gitignore`를 넣습니다. 상위 저장소의 설정은 유지합니다. 기존 시스템 임시 폴더와 다른 실행의 자료는 자동 정리 대상에서 제외합니다.

[개발 작업 사본의 최종 검사](assets/lookup89-portal/portal-final.json)에서 서버 1,461건, 웹 573건과 Chrome 9개 묶음이 통과했습니다. 최종 실행에서 합성 시험 파일 981,064,488바이트를 정리하고 기록 두 개가 남은 것을 확인했습니다. [정리 조건 시험](assets/lookup89-portal/tests.json)에는 강제 중단, 링크, 소스 변경과 Git 제외 처리가 포함됩니다. [정리 결과 화면](assets/lookup89-portal/report.json)은 320·375·768·1366px와 두 테마에서 오프라인으로 확인했습니다. [기록 지문](assets/lookup89-portal/SHA256SUMS)을 통해 대조할 수 있습니다.

## 현재 검사의 범위와 판정

[과제 선택과 복귀](assignment-navigation.md)는 교수자와 학생이 같은 분반과 과제를 다시 찾을 수 있는지 검사합니다. 390px 학생 화면과 1440px 교수자 화면을 갤러리에서 확인할 수 있습니다. 이 검사 추가 전의 10개 묶음 통과 기록에는 새 시나리오가 포함되지 않습니다.

### 분반이 없는 교수자와 오래된 링크

[전체 점검](assets/seat121/portal-before-menu.json)에서 서버 1,689건, 웹 601건, 브라우저 10개 묶음이 통과했습니다. 검사 도중 주변 문서·시험 파일이 추가되어 전체 작업 트리 지문은 달라졌습니다. 당시 서버·웹 소스와 지정 시험의 지문은 유지됐습니다. 이후 분반이 없을 때의 메뉴를 다듬고 [수정 후 웹 601건과 브라우저 10개 묶음](assets/seat121/portal-final.json), [분반과 권한별 44개 화면](assets/seat121/course-start.json)을 별도 빌드로 다시 확인했습니다.

| 상황 | 기대 동작 |
| --- | --- |
| [수업이 없는 관리자](assets/seat121/results-admin-1366-light.png) | 상단에 분반 없음 상태, 왼쪽에 안내를 표시합니다. 본문에서 교과목·분반 등록으로 이동할 수 있습니다. |
| 아직 배정되지 않은 교수자 | 수업 배정과 권한 확인 방법을 표시합니다. 등록 권한이 없는 계정에 관리 작업을 제시하지 않습니다. |
| 기존 수업 화면만 허용됨 | 서버에서 받은 수업 선택 경로를 사용합니다. |
| 접근할 수 없는 분반·[과제](assets/seat121/classroom-bad-assignment-320-dark.png) | 잘못된 링크에서 다른 학생의 결과를 노출하지 않습니다. 해당 과제나 분반을 다시 선택하도록 안내합니다. |
| 접근 권한 없음 | 오래된 사용자 메뉴를 비우고 수업의 내용을 요청하지 않습니다. |

회귀시험은 실제 Next.js 빌드와 Chrome을 사용합니다. 로그인과 분반 정보는 합성 응답으로 대체합니다. 시험용 Next.js가 `127.0.0.1`에서 동작할 때 프로젝트 루트에서 아래 명령을 실행하세요. `port`에는 실행 중인 포트 번호를 넣습니다. Python 3.12 환경에 Playwright가 필요합니다.

```sh
port=18082
trial=$(mktemp -d "$PWD/build/course-start.XXXXXXXX")
python3.12 -IB tests/isolated/check_course_start_browser.py --port "$port" --output "$trial/results"
```

밝은·어두운 테마와 320px·1366px에서 화면의 가로 넘침과 안내·복귀 동작을 확인합니다. 이 검사는 현재 개발본을 대상으로 합니다. 기존 기관 설치 ZIP의 화면과 구분하세요.

### 기존 판정 기록

[학기 전체 기록 검사](student-records.md)는 최근 목록에서 빠진 마감 과제와 첫 제출을 엽니다. 결과 화면에서 학생의 전체 과제와 이전 평가 항목을 비교할 수 있습니다. [제출 코드 다운로드 검사](student-sources.md)에서는 Next.js와 JavaScript를 끈 기본 포털에서 최초 답안 ZIP을 받아 파일을 대조합니다. 실행 기록과 Next.js 화면 여섯 장의 지문도 확인합니다.

전체 Python 시험을 수집한 뒤 [지정한 서버 시험 76개 모듈](../../scripts/check_portal_checkout.py)을 실행합니다. 단위시험 24개 모듈과 통합시험 52개 모듈에 분반 운영 시작, 학번·Google 명단 확인, 담당자 권한 변경, 학생 계정 교대와 과제 제출·채점, [동명 과제의 수령과 성적 공개](assignment-choices.md), 백업·복원이 포함됩니다. 실행하지 않은 나머지 Python 시험은 통과 건수에 포함하지 않습니다. 웹은 타입 검사와 전체 단위시험을 마친 후 새 프로덕션 빌드를 사용합니다.

교수자가 선택한 과제의 결과 2페이지를 읽을 때, 다른 과제의 새 제출 때문에 목록을 다시 불러오지 않아야 합니다. [교수자 화면 시험](../../tests/isolated/check_portal_admin_navigation.py)은 합성 학생 25명 중 2페이지에 남은 5개 행을 1366px와 375px에서 대조합니다. 다른 과제에 제출한 뒤 앞뒤 페이지를 이동해도 같은 행이 보여야 합니다. 선택한 과제에 제출하면 갱신 안내를 띄우고, **최신 결과 반영** 후 첫 행에 새 제출이 보여야 합니다. 이 조건이 하나라도 빠지면 화면 검사에 실패합니다.

[화면과 API 결과](assets/switch90/faculty.json) · [전체 포털 검사](assets/switch90/portal.json). 이번 수정은 개발 작업 사본에서 확인했습니다. 이미 발급한 .62와 .63 설치 ZIP은 변경하지 않았습니다.

[Chrome 검사 11개 묶음](../../scripts/portal_browser_smoke.py) 중 `student_handoff`는 별도의 합성 수업에서 다음 세 가지를 검사합니다. 결과는 `screens/student_handoff/results.json`에서 확인할 수 있습니다.

1. 다른 탭에서 보고서를 작성할 때 로그아웃 전에 경고가 표시되는지 1366px와 375px에서 확인합니다. 취소 후 보고서를 저장하고 다시 연 다음 로그아웃 요청이 한 번만 전송되는지 확인합니다.
2. 두 번째 학생이 로그인한 뒤 이전 탭에서 두 번 다시 확인해도 새 학생의 화면이 열리지 않고 수업 API를 호출하지 않는지 확인합니다.
3. 브라우저의 탭 간 통신이 제한된 경우에도 학생의 확인을 거쳐 한 번만 로그아웃하는지 확인합니다.

검사 종료 직전에 원본을 다시 읽어 `summary.json`에 다음 판정을 기록합니다. 실행 중 원본이 바뀌었다면 결과가 어떤 사본을 설명하는지 먼저 확인하세요.

| 판정과 지문 | 해석 |
| --- | --- |
| `portal_unchanged` · `portal_sha256` | 서버와 웹 트리 전체, `pyproject.toml`, `uv.lock`이 시작 시점과 일치해야 통과합니다. |
| `checks_unchanged` · `checks_sha256` | 지정한 Python 시험 모듈과 Chrome 시나리오, 검사 실행기·도우미·결과 화면 서식이 일치해야 통과합니다. |
| `source_unchanged` · `source_sha256` | 시작 시점의 Git 커밋과 복사한 전체 파일을 대조합니다. 위 두 범위 밖의 문서·다른 시험·스크립트도 포함합니다. `--worktree`에서만 이 값이 `false`여도 시작 시점 사본의 검사 결과를 볼 수 있습니다. 전체 저장소의 최종판 검증에는 변경 내용을 검토한 뒤 깨끗한 커밋에서 기본 명령으로 재실행하세요. |

개발용 Python 환경과 Next.js 빌드를 준비한 뒤 화면만 반복해서 확인할 수 있습니다. 아래 명령은 새 시험 서버를 임시 포트에서 엽니다. 이 경우 Python 핵심 시험이나 웹 빌드를 다시 실행하지 않습니다.

```sh
RUN=$(mktemp -d)
.venv/bin/python -B scripts/portal_browser_smoke.py --output "$RUN/screens"
printf '%s\n' "$RUN/screens/summary.json"
```

## R10.49.60 준비 중 수행한 소스 검사

[사용자별 확인 결과와 소스 지문](field-portal-60.md) · [검사 결과와 화면 비교](assets/field-portal60/index.html) · [실행 기록](assets/field-portal60/summary.json)

서버 1,337건과 웹 555건, Chrome 9개 묶음이 통과했습니다. 포털과 지정 시험 파일은 검사 전후에 일치했습니다. 다른 작업이 진행 중이어서 전체 소스 판정은 검사 시작 시점의 사본에 한정됩니다.

## 이전 첫 수업 안내 검사

[첫 수업 실증 기록](first-class-flow.md)에서 명단 변경·활성화·공식 제출 집계가 추가된 소스와 실제 채점 결과를 확인할 수 있습니다. 아래 수치는 이전 검사 기록입니다.

## 초기 검사에서 확인한 범위

[초기 화면 비교](assets/checkout55/index.html) · [당시의 자료 지문](assets/checkout55/SHA256SUMS)

2026년 12월 27일 Apple Silicon Mac에서 임시 사본으로 실행했습니다. Python 3.12.7, uv 0.10.9, Node.js 26.13.0, Next.js 16.4.6, Playwright 1.66.0, Chrome 159를 사용했습니다. 이번 기록은 **커밋 전 작업 사본** 기준입니다. `base_commit`은 출발점이며, `source_sha256`은 복사한 파일의 상대 경로·실행 가능 여부·내용을 취합한 지문입니다. 검사 후 문서나 검사 결과만 추가해도 다음 사본의 지문이 달라집니다.

| 확인 대상 | 결과와 해석 |
| --- | --- |
| 프로젝트 설치 | 잠금 파일로 Python과 웹 의존성 설치, 패키지 일관성, Chrome 샌드박스 시작 확인 |
| Python 시험 수집 | 22,275건 발견. 같은 이름을 쓰던 콘솔·연습 답안 시험 파일을 구분해 함께 수집 |
| 핵심 Python 시험 | 705건 통과. 인증·분반 권한, 학생별 성적, 재제출, 채점, 25명 동시 과제 수령·다운로드와 검사 도구 자체 시험 포함 |
| 웹 | 534건 통과. 타입 검사와 프로덕션 빌드 완료 |
| Chrome | 모의 수업 8개 검사 묶음. [검사기](../../scripts/portal_browser_smoke.py)가 개별 화면의 필수 측정값을 대조 |
| 결과 화면 자체 | [완료와 중단 상태](assets/checkout55/review.json)를 320·375·680·681·768·1366px에서 확인. 가로 넘침 0px. 원본 링크와 키보드 펼치기 확인 |

전체 Python 시험은 수집만 했으며, 통과 건수는 [선택한 모듈](../../scripts/check_portal_checkout.py)에 한정합니다. 웹 시험을 건너뛰거나 취소하면 전체 검사는 중단됩니다. Python 핵심 시험도 지정한 모듈 중 하나라도 실행되지 않거나 개별 항목을 건너뛰면 중단됩니다.

### 다른 개발자에게 소스를 넘기는 경우

현재 변경 내용을 별도 임시 Git 저장소 두 곳에 넣고, 각각 한글과 공백이 있는 경로에 복제했습니다. 원격 연결을 제거하고 기본 명령으로 검사했습니다. 두 환경에서 복제 전후 5,581개 파일의 내용이 같았고 Git 트리와 검사 사본의 지문도 일치했습니다. 실행 후 각 임시 저장소의 `git status`에 변경이 없었습니다.

| Mac에서 확인한 조합 | Python 핵심 시험 | 웹 시험 | 타입 검사·빌드 | Chrome |
| --- | ---: | ---: | --- | --- |
| Node.js 26.15.1 · npm 11.21.3 | 705 | 534 | 통과 | 8개 통과 |
| Node.js 24.18.0 · npm 11.16.0 | 705 | 534 | 통과 | 8개 통과 |

[두 버전의 기록](assets/checkout55/handoff.json)에서 `source_base`는 개발을 시작한 Git 커밋, `base_commit`은 시험용 임시 커밋입니다. 이 기록에는 앞선 화면 비교 문서와 캡처를 포함했습니다. 원격 브랜치에 게시되거나 운영 서버에 설치된 버전을 뜻하지 않습니다.

결과 페이지까지 재검증할 때는 [요약 화면 검사](../../tests/isolated/check_portal_checkout_report.py)에 `--passed`로 완료된 폴더, `--stopped`로 중단된 폴더를 지정합니다. 같은 결과 폴더를 덮어쓰지 않습니다.

## 화면별 판정 기준

| 작업 | 확인한 내용 |
| --- | --- |
| [교수자와 학생 메뉴 이동](assets/checkout55/screens/portal_navigation/geometry.json) | 홈, 수업 선택, 과제 관리, 결과, 실습 교실과 학생 탭 사이에서 정렬과 탐색 순서를 확인 |
| [긴 수업명과 짧은 화면](assets/checkout55/screens/portal_menu_fit/report.json) | 학생 수업명 2종과 너비 15종에서 탭 이동에 따른 위치 이탈 0건. 교수자 선택 메뉴 잘림 0건 |
| [권한 확인 중과 완료 후](assets/checkout55/screens/portal_menu_loading/geometry.json) | 결과와 실습 교실에서 허용·거부 응답과 너비 8종을 조합해 32회 측정 |
| [과제 목록](assets/checkout55/screens/catalog_controls/geometry.json) | 정렬, 과제 선택, 자바스크립트를 껐을 때의 조작 확인 |
| [보관한 분반](assets/checkout55/screens/portal_navigation_archived/geometry.json) | 운영·보관 분반 간 전환 시 Python 및 Next.js 화면에서 메뉴 구성 확인 |
| [관리자](assets/checkout55/screens/portal_admin_navigation/check.json) | 담당 수업, 교과목·분반 관리, 서버·실습실 운영 상단 경로와 필터 확인 |
| [학생 복귀 경로](assets/checkout55/screens/student_navigation_return/check.json) | 홈·과제·학습 자료와 대상 점수로 돌아가는 흐름 확인 |
| [재제출 점수](assets/checkout55/screens/student_attempts_next/check.json) | 6점 → 10점 → 6점 제출에서 최신 6점과 이전 최고 10점 구분. 총점만 공개할 때 항목별 피드백 비공개 확인 |

화면 비교용 학생은 최신 35점·이전 최고 95점으로 미리 구성한 예시입니다. 6점·10점·6점은 별도 재제출 시험입니다. 이 문서에는 화면 8장과 구조화된 측정값을 수록했습니다. 전체 원본은 로컬 실행 결과의 `screens/`에 남습니다.

## 중단되면 어디서 확인하나요?

| 마지막 단계 | 조치 |
| --- | --- |
| 소스 복사 | 터미널 안내와 `git status --short`를 확인합니다. 미커밋 변경을 시험할 목적일 때만 `--worktree`를 사용하세요. |
| 설치와 Chrome 준비 | `sync.log`, `playwright.log`, `pip-check.log`, `chrome.log`, `npm-ci.log` 중 마지막으로 생성된 파일부터 봅니다. Chrome이 실행되지 않으면 일반 계정과 OS의 샌드박스 설정을 확인합니다. |
| 수집 또는 서버 | `collect.log`에서 최초의 모듈 오류를, 마지막 `server-번호.log`에서 실패하거나 건너뛴 시험을 확인합니다. |
| 웹 | `typecheck.log`, `web.log`, `build.log` 중 중단한 작업의 첫 오류를 수정합니다. |
| 화면 | `browser.log`와 `screens/summary.json`을 열고 [모의 서버에서 해당 화면을 직접 확인](../operations/portal-development.md)합니다. |
| 검사 후 소스 대조 | `summary.json`의 세 지문 판정과 `git status --short`를 확인하고 변경을 마친 뒤 새 폴더에서 재실행합니다. |

이 절차는 소스 수준의 회귀 검사입니다. 실제 기관의 Google 계정·Classroom, 공개 HTTPS 주소, 격리 채점기, 물리 좌석과 배포 서명은 [기관 인수 절차](../operations/commercial-readiness.md)와 [통합 설치 시험](classroom-55.md)에서 따로 다룹니다. 이 명령 자체를 Ubuntu 실습실 PC에서 재검증하는 단계도 남아 있습니다.
