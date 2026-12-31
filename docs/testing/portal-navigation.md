# 포털 메뉴와 과제 관리 화면 검증

[현재 개발판의 교실·제출 현황과 학생 과제·점수 전환](assignment-navigation.md)에서 화면과 검사 결과를 볼 수 있습니다.

개발 소스에서 [320px 화면 전후 비교](assets/course-navigation/index.html)와 [메뉴 정렬·오류 복귀·채점 결과 검증](course-navigation-and-grading.md)을 확인했습니다. 아래 설치판의 검증 결과와 구분합니다.

[R10.49.58 메뉴 비교](assets/operations58/tour/operations.html) · [실제 설치 결과](operations-release.md) · [자동 갱신과 정렬 검증](operations-live.md) · [학생 탭과 교수자 메뉴 좌표](assets/operations-live/portal-fit.json)

[개발 중인 소스로 메뉴·점수 화면 다시 검증하기](portal-checkout.md) · [교수자와 학생 포털을 직접 실행하기](../operations/portal-development.md)

**R10.49.55**에서 [교수자 계정·담당 분반·관리 이력](portal-accounts.html)을 오갈 때도 상단 업무와 왼쪽 수업 메뉴가 같은 위치를 유지하는지 시험했습니다. [시험 범위와 설치판별 결과](server-accounts-release.md)

**R10.49.54 설치본과 갱신본**에서 [짧은 화면과 긴 수업명의 메뉴 위치](portal-menu-fit.html)를 다시 확인했습니다. [설치 시험과 지원 범위](server-menu-fit-release.md) · [기관 시험 절차](../operations/server-54.md) · [.53 권한 확인 중 정렬 시험](server-access-release.md)

## R10.49.54 설치 전 소스 검증

[수정 전후 화면 열기](portal-menu-fit.html) · [수정 전 좌표](assets/menu-fit/before/report.json) · [수정 후 좌표](assets/menu-fit/after/report.json) · [회귀 검사 코드](../../tests/isolated/check_portal_menu_fit.py) · [파일 지문](assets/menu-fit/SHA256SUMS)

2026년 12월 27일에 수정 전과 수정 후 소스를 별도 디렉터리에서 각각 프로덕션 빌드했다. Apple Silicon Mac, Chrome 159, Node.js 26.13.0, Next.js 16.4.6, Python 3.12의 로컬 합성 수업을 사용했다. 학생 API는 과목명만 시험용 짧은 이름과 긴 이름으로 교체했다. 출시 ZIP이나 운영 서버에는 적용하지 않았다.

| 작업 | 수정 전 | 수정 후 |
| --- | --- | --- |
| 실습 과제 → 학습 자료 → 내 점수 | 수업명 2종 × 너비 15종 중 6개 조합에서 탭이 움직였다. 680px에서 탭의 상단 좌표가 344 → 388 → 344px이었다. | 30개 조합에서 메뉴 7개와 제목의 좌표가 유지됐다. 같은 예시의 탭 상단은 344px이었다. |
| 교수자가 수업 설정 열기 | 1366×768에서 선택 항목이 770~814px로 화면 밖에 있었다. | 710~754px에 보였다. 이 분반의 12개 메뉴를 전부 표시했고, 더 낮은 화면에서는 왼쪽만 스크롤했다. |
| 교수자 메뉴가 잘리는지 확인 | 설정 6개 해상도와 Next.js 제출·채점 현황 1개 해상도 중 4개에서 선택 항목이 잘렸다. | 같은 7개 조건에서 잘림이 없었다. 창 크기를 다시 바꾸는 7건도 통과했다. 본문 시작점은 0px을 유지했다. |
| 점수에서 학습 자료 2페이지로 뒤로가기 | 수업 조회가 늦으면 이전 화면에 남아 있던 자료로 검색이 한 번 더 시작됐다. | 현재 방문의 자료 목록이 도착한 뒤 2페이지를 한 번 조회했다. 필터를 바꾸면 1페이지로 돌아갔다. [지연 응답 시험](../../web/tests/student-course-login.test.ts) |

기존 [역할별 9개 화면](assets/menu-fit/roles.json)과 [운영·보관 분반 4개 화면](assets/menu-fit/sections.json)을 각각 너비 8종에서 확인했다. [권한 지연·거부 32건](assets/menu-fit/authorization.json), [과제 목록과 선택](assets/menu-fit/catalog.json), 웹 534건, 교수자·메뉴 관련 Python 440건과 타입 검사를 통과했다. [실행 기록](assets/menu-fit/checks.json)

Mac에서 처음 Python 검사의 임시 경로를 Documents 아래로 지정하자 이전 CLI 과제의 원본 디렉터리 열기 2건이 거부됐다. 시스템 임시 경로에서 동일한 440건을 다시 실행했다. 링크 검사는 유지했다. Mac에서 기존 CLI 채점 자료를 내보낼 때 서버 계정이 상위 폴더까지 읽을 수 있는 전용 경로를 사용한다.

## 권한을 확인하는 동안의 화면 이동

[데스크톱·휴대폰 전환 비교](portal-section-menu.html#access) · [권한 응답 전후 좌표](assets/portal-menu-loading/geometry.json) · [역할별 좌표](assets/portal-menu-loading/roles.json) · [분반별 좌표](assets/portal-menu-loading/sections.json) · [파일 지문](assets/portal-menu-loading/SHA256SUMS)

2026년 12월 27일 R10.49.52 발행 후 **개발 소스**를 별도 디렉터리에서 빌드했다. 서버 ZIP의 버전과 내용은 유지했다. Mac의 Chrome 159에서 임시 SQLite와 로컬 Next.js를 연결했다. 운영 계정과 실제 학생 자료는 사용하지 않았다.

- **문제** — 접근 권한을 다시 조회하는 동안 왼쪽 패널과 상단 분반 선택 영역이 없어졌다. 좁은 화면에서는 수업 이름이 나타날 때 경로의 마지막 항목이 다음 줄로 내려가 제목이 20px 이동했다.
- **변경** — 메뉴와 분반 선택에 필요한 공간을 유지하고, 권한 확인 전에는 이전 계정의 링크와 수업 정보를 렌더링하지 않는다. 휴대폰에서는 수업명 안에서 먼저 줄을 바꾼다.
- **결과** — 제출·채점 현황과 실습 교실에서 권한 응답을 보류한 뒤 정상 응답과 403 응답을 각각 확인했다. 너비 320, 375, 640, 768, 1100, 1101, 1366, 1920px에서 총 32회 측정했다. 이 합성 교수자 계정에서 제목과 본문 시작점, 상단, 분반 영역, 포털 버튼의 반올림 좌표 차이는 0px이었다. 계정별로 관리 메뉴 수가 다르면 분반 선택란 너비는 조정될 수 있다.
- **회귀 시험** — 교수자 6개 화면과 학생 3개 화면, 운영·보관 분반 4개 화면을 같은 8개 너비에서 시험했다. 오프라인 비교 자료 3종의 상단 탭도 8개 너비와 두 테마의 48개 조합에서 대조했다.

아래의 보관 분반 시험과 같은 서버에서 다음 명령으로 권한 전환을 재현한다. 저장 경로의 상위 폴더를 준비하고, 시험마다 새 폴더를 사용한다.

```sh
python3.12 -IB tests/isolated/check_portal_menu_loading.py --port 18286 --output "build/menu-access-$(date +%s)"
python3.12 -IB tests/isolated/check_portal_review.py
```

## 기존 설치본과 갱신본

**R10.49.52의 상단 메뉴와 왼쪽 패널**은 [신규 설치 후 확인](server-delivery.md)과 [기존 수업 갱신 후 확인](portal-menu-update.md) 두 경로로 시험했습니다.

[역할별 화면](portal-navigation.html) · [분반 전환](portal-section-menu.html) · [정렬과 복귀](portal-task-return.html)

세 화면 비교 자료의 상단 탭은 같은 위치에 있다. **분반 전환**에서 수업 개요와 제출·채점 현황을 바꿔 보며 왼쪽 메뉴의 위치를 비교할 수 있다. **역할별 화면**에서 교수자를 선택해도 과제 목록과 전체 선택 후 바로가기가 유지된다.

비교 자료 자체는 [오프라인 Chrome 검사기](../../tests/isolated/check_portal_review.py)로 확인했다. 320, 375, 640, 700, 701, 1100, 1366, 1920px에서 밝은 화면과 어두운 화면을 적용해 3개 페이지의 상단 메뉴 좌표와 본문 시작점, 링크, 이미지, 가로 넘침을 확인했다. 48건이 통과했다. 320px과 1366px에서는 역할별 화면을 차례로 열었다. 아래의 실제 포털 시험과 구분한다.

```sh
python3.12 -IB tests/isolated/check_portal_review.py
```

## 분반 전환과 메뉴 정렬

[변경 전후 화면과 다크 모드 캡처](portal-section-menu.html) · [운영·보관 분반의 메뉴 좌표](assets/portal-section-menu/sections.json) · [교수자·학생 9개 화면의 측정값](assets/portal-section-menu/portal.json)

Python 수업 개요와 Next.js 제출·채점 현황에서 보관 분반의 ‘다른 수업’ 안내 때문에 학기 정산 행이 44px에서 60px로 커졌다. 안내 공간을 확보해 두 분반의 12개 행 높이를 44px로 맞췄다. 두 화면에서 보관 분반의 학기 정산을 누르면 운영 분반만 선택할 수 있다. 수업 접근 권한은 바꾸지 않았다.

로컬 소스에서 320, 375, 640, 768, 1100, 1101, 1366, 1920px을 시험했다. 기존 9개 화면 72건과 두 화면에서 분반별로 비교한 32건이 통과했다. 각 항목의 왼쪽 위치, 위쪽 위치, 너비, 높이와 글자 시작점을 대조했다. 분반 비교에서는 1100px 이하에서 메뉴를 펼친 뒤 측정했다. 1100px과 1920px에서는 Chrome의 고대비 색상 모의를 사용했다. 고대비 테두리를 표시해도 글자 시작점이 유지된다.

1100.5px은 브라우저 미디어 쿼리 응답을 모의해 두 화면에서 Escape 키를 눌러도 메뉴가 사라지지 않는지 검사했다. 실제 메뉴는 [공통 스타일](../../src/autograde/web_tokens.css)의 접힘 조건과 동일한 조건으로 전환한다. Next.js 타입 검사와 프로덕션 빌드가 성공했고 웹 테스트 532건이 통과했다. [메뉴 검사기](../../tests/isolated/check_portal_navigation.py)로 측정한 결과는 Apple Silicon Mac의 Chrome과 로컬 시험 서버를 사용했다.

아래 재현 절차의 기본 시험을 마친 다음, 임시 Python 서버를 중지하고 두 번째와 세 번째 터미널에서 각각 다음 명령을 실행한다. 두 번째 분반은 임시 SQLite 안에서만 보관 상태가 된다. 이미 발행한 R10.49.51 시험 ZIP에는 이후의 메뉴 변경이 포함되지 않는다.

```sh
PYTHONPATH=src python3.12 -B scripts/check_student_portal_fixture.py --scenario roles --archived-peer --port 18286 --next-port 18285
PYTHONPATH=src python3.12 -B tests/isolated/check_portal_navigation.py --archived-peer --port 18286 --output "build/section-review-$(date +%Y%m%d-%H%M%S)"
```

[과제 선택·복귀와 버튼 정렬 비교](portal-task-return.html) · [분반 전환 및 복귀 재시험](portal-task-return.md)

[R10.49.49 수업 메뉴와 채점 상태별 화면 비교](portal-lab-release.html) · [8개 화면 너비에서 측정한 결과](portal-lab-release.md)

[데스크톱·모바일 화면 비교](portal-navigation.html) · [메뉴 구조](../architecture/portal-information-architecture.md) · [UX 기준](../../design/portal-ux-guidelines.md)

## R10.49.48 교수자 과제 관리

[과제 목록](portal-navigation.html#catalog)을 열고 **데스크톱**과 **모바일**을 번갈아 선택한다. 화면을 바꿔도 선택한 너비가 유지된다. 캡처의 학생과 성적은 모두 시험용이다.

1. [이전 과제 관리 화면](portal-navigation.html#assignments)과 **과제 목록**을 비교한다. 새 목록에서는 선택 상자와 과제 제목이 같은 줄에 놓인다. 모바일에서는 **과제 검색·필터**가 접혀 첫 번째 과제의 마감과 학생 현황까지 보인다.
2. [전체 선택 후](portal-navigation.html#selected) 화면에서는 과제 7개를 모두 선택하고 목록 끝까지 내렸다. 선택 개수와 **보관 검토**, **삭제 검토**, **선택 해제**가 상단에 남아 있고 마지막 과제를 가리지 않는지 확인한다.

[320px 다크 모드 화면](assets/portal-classroom/catalog-320.png)과 [너비별 측정값](assets/portal-classroom/geometry.json)도 확인할 수 있다. 8개 너비에서 가로 스크롤이 생기지 않았고, 첫 과제를 선택해도 **이 페이지 전체 선택** 상자의 위치가 바뀌지 않았다.

## 역할별 메뉴

먼저 같은 역할 안에서 화면을 전환하며 메뉴 위치를 비교하고, 마지막에 역할을 바꿔 권한 차이를 확인한다.

| 확인할 동작 | 통과 기준 |
| --- | --- |
| 담당 수업에서 과제 관리 선택 | 수업을 아직 고르지 않았으면 가능한 수업만 보여 준다. 분반 선택 후 과제 관리로 이어진다. |
| 과제 관리 → 제출·채점 현황 → 실습 교실 → 수업 개요 | 상단, 왼쪽 업무 목록, 돌아가기의 기준선이 유지된다. 선택한 항목이 강조되고, 교실은 실시간 연결된다. |
| 교과목·분반 변경 | 선택만 하면 기존 화면을 유지한다. **이동**을 누르면 해당 분반에서 같은 업무를 연다. 이전 분반의 학생과 과제 선택은 넘기지 않는다. |
| 권한이 다른 분반 | 다른 담당 수업에서만 가능한 업무는 수업 선택으로 연결한다. 권한이 전혀 없는 업무는 메뉴에 노출하지 않고 서버에서도 검증한다. |
| 좁은 화면에서 수업 메뉴 열기 | 같은 순서로 펼쳐지고 Esc로 닫으면 초점이 열기 버튼으로 돌아온다. 키보드만으로 수업을 전환할 수 있다. |
| 학생의 실습 과제 → 학습 자료 → 내 점수 | 상단 4개 메뉴와 수업 탭 3개의 위치가 유지되고 현재 탭을 읽을 수 있다. |

## 로컬 재현

저장소 루트에서 시작한다. 프로젝트 의존성과 Playwright가 설치된 Python 3.12 환경, 로컬 Google Chrome, 웹 프로젝트가 지원하는 Node.js를 사용한다. 운영 데이터와 외부 로그인은 필요 없다.

첫 번째 터미널에서 웹을 빌드하고 실행한다. 의존성이 준비되어 있다면 `npm ci`는 생략할 수 있다.

```sh
cd web
npm ci
npm run typecheck && npm test && npm run build
./node_modules/.bin/next start --hostname 127.0.0.1 --port 18285
```

두 번째 터미널에서 임시 SQLite가 있는 시험 서버를 실행한다.

```sh
PYTHONPATH=src python3.12 -B scripts/check_student_portal_fixture.py --scenario roles --port 18286 --next-port 18285
```

세 번째 터미널에서 아래 명령을 실행한다. 출력 폴더는 매번 새로 생성된다.

```sh
mkdir -p build
PYTHONPATH=src python3.12 -B tests/isolated/check_portal_menu_fit.py --port 18286 --output "build/portal-fit-$(date +%Y%m%d-%H%M%S)"
PYTHONPATH=src python3.12 -B tests/isolated/check_portal_navigation.py --port 18286 --output "build/portal-review-$(date +%Y%m%d-%H%M%S)"
PYTHONPATH=src python3.12 -B tests/isolated/check_catalog_controls.py --port 18286 --output "build/catalog-review-$(date +%Y%m%d-%H%M%S)"
```

두 시험은 320, 375, 640, 768, 1100, 1101, 1366, 1920px에서 화면을 확인한다.

- 메뉴 시험은 교수자 화면 6개와 학생 화면 3개를 확인하고 `9 screens × 8 widths verified`를 출력한다. [기존 메뉴 측정값](assets/portal-navigation/geometry.json)에는 이전 과제 관리 화면이 포함돼 있다.
- 과제 목록 시험은 `8 widths, both preview paths verified`를 출력한다. JavaScript를 켰을 때와 껐을 때 모두 검색, 선택, 보관 검토, 취소, 상세 화면 이동과 목록 복귀를 확인한다. 실제로 과제를 보관하거나 삭제하지 않는다.

시험을 마친 후 두 서버를 Ctrl+C로 종료한다.

관리자 2개 화면은 별도로 Python이 렌더링한 HTML에서 운영 메뉴가 켜진 상태를 모의하여 확인했다. 운영 서비스 실행과 기관별 권한 검증은 설치 환경에서 다시 점검한다. 배포 시 Python 서버와 Next.js를 같은 버전으로 업데이트하고 두 프로세스를 재시작한다.
