# R10.49.60 수업 포털 검증

**학생이 바뀐 뒤 이전 탭에서 두 번 다시 확인해도 다음 학생의 화면이 열리지 않았고, 수업 요청은 0건이었다.** 교수자와 학생의 주요 화면, 보고서 저장, 재제출 점수 표시까지 합성 수업에서 확인했다.

[검사 결과와 화면 비교](assets/field-portal60/index.html) · [실행 기록](assets/field-portal60/summary.json) · [Chrome 9개 검사](assets/field-portal60/screens/summary.json) · [표준판·Google 연동판 설치본 검증](field-installed-60.md)

## 수업 중 확인한 동작

| 사용자와 상황 | 확인 결과 | 근거 |
| --- | --- | --- |
| 학생이 한 탭에서 보고서를 작성하는 중 다른 탭에서 로그아웃 선택 | 1366px와 375px에서 경고와 두 선택지가 보였다. 취소 후 원래 탭에서 저장하고 다시 열자 같은 내용이 나왔다. 이후 로그아웃 요청은 한 번만 전송됐다. | [로그아웃과 교대](assets/field-portal60/screens/student_handoff/results.json) |
| 탭 사이의 종료 알림을 받을 수 없는 좌석에서 학생 교체 | 이전 탭에서 두 번 다시 확인한 뒤에도 새 학생의 수업에 접근하지 않았다. 통신 제한 상태에서 로그아웃을 선택하면 확인 후 요청이 한 번만 전송됐다. | [시험 절차](../../tests/isolated/check_student_handoff.py) |
| 학생이 과제 결과에서 수업과 자료로 이동하고 재제출 | 1280px와 375px에서 해당 과제와 수업·자료로 복귀했다. 6→10→6점으로 제출했을 때 최신 6점과 이전 최고 10점을 구분하고, 점수만 공개한 경우 상세 피드백을 숨겼다. | [화면 복귀](assets/field-portal60/screens/student_navigation_return/check.json) · [재제출](assets/field-portal60/screens/student_attempts_next/check.json) |
| 교수자가 담당 수업을 바꾸고 보관한 수업을 조회 | `/app?course_key=…`와 `/courses/{course}/instructor`에서 합성 수업 2개의 상태에 맞는 메뉴를 확인했다. 학생 수업·자료·점수와 교수자 과제 목록·결과·교실 화면을 함께 점검했다. | [화면 이동](assets/field-portal60/screens/portal_navigation/geometry.json) · [보관 분반](assets/field-portal60/screens/portal_navigation_archived/geometry.json) |
| 관리자가 운영 상태와 성적 검색 화면을 확인 | 8개 너비에서 `/instructor`, `/instructor/admin`, `/instructor/operations`에 진입했고 검색·다운로드 버튼 배치를 확인했다. | [관리자 화면](assets/field-portal60/screens/portal_admin_navigation/check.json) · [목록과 필터](assets/field-portal60/screens/catalog_controls/geometry.json) |
| 학생·교수자가 좁은 창이나 권한 조회 중 메뉴 사용 | 320~1920px의 15개 너비에서 학생 메뉴 이동 0건, 교수자 선택 항목 잘림 0건이었다. 권한 조회 중 화면 배치도 점검했다. | [너비별 측정](assets/field-portal60/screens/portal_menu_fit/report.json) · [권한 응답 대기](assets/field-portal60/screens/portal_menu_loading/geometry.json) |

![1366px 창에서 보고서 작성 중 로그아웃 확인](assets/field-portal60/screens/student_handoff/confirm-1366.png)
![375px 창에서 세로로 배치한 두 선택지](assets/field-portal60/screens/student_handoff/confirm-375.png)

## 시험 범위와 판정

2026년 12월 28일 macOS arm64에서 Python 3.12.7, uv 0.10.9, Node.js 26.13.0, Next.js 16.4.6, Playwright 1.66.0, Chrome 159.0.8154.113을 사용했다. 시험 전용 SQLite와 로컬 서버를 열고 `/app/healthz`와 `/v1/healthz`의 응답을 대조했다. 실제 학생과 기관 계정을 사용하지 않았다.

| 단계 | 결과 |
| --- | --- |
| Python 수집과 실행 | 전체 23,860건을 수집했다. 이 중 단위시험 20개 모듈과 통합시험 43개 모듈에서 **1,337건을 실행해 모두 통과**했다. 백업·보고서 복구, 학생 교대, 채점 작업자와 수업 준비 상태를 포함한다. |
| 웹 | 타입 검사와 프로덕션 빌드 성공. **555건 통과**. 실패·취소·건너뜀·미구현 항목은 각각 0건이었다. |
| Chrome | **9개 묶음 통과**. 과제 제출에 쓰인 학생과 학번은 모두 합성 데이터다. |
| 결과 화면 자체 | 밝은 테마와 어두운 테마에서 각 8개 너비로 열었다. 가로 넘침 0px, 이미지 2장 로드, 링크 16개와 키보드 펼치기를 확인했다. [표시 검사 기록](assets/field-portal60/review.json) |

[검사 실행기](../../scripts/check_portal_checkout.py)가 시작할 때 복사한 6,481개 파일에 대한 결과다. [전체 지문과 단계별 시간](assets/field-portal60/summary.json)에 `passed: true`가 기록됐고 종료 코드는 0이었다.

| 시작·종료 비교 | 결과 | 의미 |
| --- | --- | --- |
| `portal_unchanged` | 일치 · `0df488db6bd3…` | `src/`, `web/`, `pyproject.toml`, `uv.lock`의 경로·실행 권한·내용이 같다. |
| `checks_unchanged` | 일치 · `f82201a4bf08…` | 선택한 시험 모듈, Chrome 시나리오, 실행기·도우미·서식 76개가 같다. |
| `source_unchanged` | 변경 · 시작 시 `ae33af348e21…` | 위 두 범위 외의 파일도 작업 중이었다. 출발 커밋 `2eae2a11538e`와 수정본 전체를 함께 판정하면 일치하지 않는다. |

따라서 검사한 사본의 포털 회귀는 통과했다. 출시 대상 커밋은 변경 사항을 정리한 뒤 기본 명령으로 다시 확인해야 한다. 실제 기관의 공개 HTTPS 주소, Google 계정, 실습실 좌석과 격리 채점기는 [기관 인수 절차](../operations/commercial-readiness.md)에서 별도로 다룬다.

## 같은 절차로 확인

[사전 준비와 오류별 안내](portal-checkout.md)를 확인하고 저장소 루트에서 실행한다. 커밋 전 사본과 출시 대상 커밋 중 검증할 한 가지를 선택한다.

**작업 중인 소스까지 포함해 검사**

```sh
python3.12 -ISB scripts/check_portal_checkout.py --worktree
```

**변경 사항이 없는 출시 대상 커밋 검사**

```sh
python3.12 -ISB scripts/check_portal_checkout.py
```

출력된 폴더의 `index.html`과 `summary.json`에서 성공 여부와 지문을 확인한다. 종료 시 임시 소스와 의존성은 정리된다. 이 문서에는 로컬 경로가 들어갈 수 있는 로그를 제외하고 실행 요약, 화면별 측정값과 학생 확인창 두 장을 보관했다. 측정 JSON은 공백만 줄였다. 보관 자료를 대조하려면 다음 명령을 사용한다.

```sh
(cd docs/testing/assets/field-portal60 && shasum -a 256 -c SHA256SUMS)
```
