# 과제 선택과 목록 복귀 검증

[변경 전후 화면 19장](portal-task-return.html) · [정보 구조와 복귀 경로](../architecture/portal-information-architecture.md#task-context) · [공통 UX 지침](../../design/portal-ux-guidelines.md)

2026년 12월 27일 한국 시간 기준으로 macOS의 Chrome 159에서 합성 계정과 임시 SQLite를 사용했다. Next.js 16.4.6을 배포 모드로 빌드하고 Python 3.12.7 서버에 연결했다. 기관의 실제 계정, 제출물, 성적과 네트워크는 사용하지 않았다.

## 교수자가 확인할 순서

1. **제출·채점 현황**에서 분반과 과제를 고른다. 처음에는 수강생 25명 중 20명만 첫 페이지에 표시된다. **실습 교실**로 이동하면 같은 과제의 학생 카드 25개를 볼 수 있다.
2. 이름이나 학번을 검색한다. 일치하는 학생이 없으면 **검색·필터 초기화**로 복귀한다. 과제를 바꾸면 제출 상태와 조치 필터가 초기화된다. 같은 분반의 검색어는 유지한다.
3. **제출·채점 현황**으로 돌아가 **이력·코드 확인**에서 소스 파일을 연다. 상위 링크를 통해 제출 이력과 목록으로 돌아간다. 과제, 상태, 테스트, 정렬을 확인한다. 상세 주소에는 학생 검색어가 없다. 검색어까지 복원하려면 원래 목록의 브라우저 방문 기록으로 돌아간다.
4. 다른 분반을 고르고 **이동**을 누른다. 이전 분반의 과제와 학생이 남으면 실패다. 분반이 확인된 상태에서 과제가 사라진 경우 **과제 다시 선택**을 누른다. 접속 권한이 변경된 경우에는 재인증한다.
5. 학생이 재제출하면 이전 접수로 연 상세 창이 닫혀야 한다. **이 과제 최신 결과 보기**로 돌아간다. 시험값 90 → 60 → 100에서 마지막 결과는 100점, 이전 최고점은 90점이다.

## 학생이 확인할 순서

- **내 수업**에서 목록을 펼쳐 일곱 번째 실습을 연다. 뒤로 돌아가면 같은 분류와 펼친 목록이 표시되고 제목과 작업 버튼이 화면에 보인다.
- **실습 과제**에서 결과 공개만 보고 한 과제의 점수를 열어 돌아간다. 원래 필터와 초점을 확인한다.
- **학습 자료**에서 검색 후 두 번째 페이지로 이동한다. 다른 탭에 다녀와 뒤로 가면 같은 조건과 페이지가 유지된다. 분반을 직접 바꾸면 이전 검색과 과제 대상을 제거한다.
- 분반 없는 학생 과제 링크는 처음 분반을 선택할 때만 대상을 유지한다. 접근할 수 없는 과제에서는 다른 과제의 점수를 대신 표시하지 않는다.
- 공용 좌석에서는 사용 후 로그아웃한다. 복귀 기능은 같은 로그인에서 목록을 찾아가는 용도다. 로그인 전환 뒤 이전 화면이나 작성 내용을 복원하는 기능이 아니다.

## 결과와 한계

| 항목 | 검증한 내용 | 기록 |
| --- | --- | --- |
| 메뉴와 정렬 | 교수자·학생 9개 화면 × 8개 너비. 320, 375, 640, 768, 1100, 1101, 1366, 1920 CSS px에서 가로 넘침과 메뉴·돌아가기 위치 검사 | [화면 측정](assets/portal-ux50/geometry.json) |
| 기관 관리자 | 8개 너비에서 담당 수업·교과목 및 분반 관리·서버 및 실습실 운영 세 링크를 실제로 열어 HTTP 200 확인. 375px에서 초기화와 다운로드 버튼의 윗선 일치. 320px에서 같은 x 좌표와 8px 간격 | [버튼 위치](assets/portal-ux50/admin.json) |
| 실습 교실 | 1366·375·320px에서 합성 교수자의 메뉴 12개 유지, 모호한 주소 8종씩 차단. 재접속을 포함한 마지막 실행의 실시간 응답 13건 모두 HTTP 200 | [실시간 연결](assets/portal-ux50/room.json) |
| 제출 이력 | 상세 처리기가 있는 서버에서 소스와 목록 복귀 성공. 처리기가 없는 별도 시험 구성의 404에서도 원래 조건으로 복귀 | [이력과 복귀 주소](assets/portal-ux50/detail.json) |
| 학생 복귀 | 1280px 밝은 화면과 375px 어두운 화면에서 분반 이동·과제 필터·홈 펼침·자료 검색 및 페이지 복원 8건 통과 | [브라우저 검사](assets/portal-ux50/student.json) |
| 점수·피드백 | 재제출 후 링크 재사용 거부와 최초 IDE 요청 1회 확인. 채점 중이던 점수를 재공개한 모의 시험은 두 화면 모두 약 1.3초 후 반영 | [교수자](assets/portal-ux50/feedback.json) · [학생](assets/portal-ux50/scores.json) |
| 자동 시험 | Node.js 26.13.0 타입 검사, 웹 테스트 531건, 아래 Python 회귀 시험 191건 통과 | 아래 실행 명령 |

화면 너비는 데스크톱 Chrome의 반응형 시험이다. 실제 휴대전화, 교육기관망과 프록시, 운영 서버의 인증, 실제 Google OAuth와 Classroom, Windows 및 Ubuntu 실습실 단말은 이번 시험 범위에서 제외했다. 화면의 예시 과제 구분값과 접수번호는 합성 데이터다. 시험용 중계 서버의 스트림 해제 지연을 수정했고 운영 서버의 동시 연결 한도는 변경하지 않았다. 측정 시간은 대규모 동시 접속의 응답 시간 보장이 아니다.

## 재현

저장소 루트에서 프로젝트 의존성, Chrome과 Playwright가 준비된 환경을 사용한다. 최종 시험은 별도 웹 복사본에 저장소의 `scripts/next_semver_rebuild.py apply`를 적용한 뒤 빌드했다. 이미 승인된 설치본에 포함된 웹 의존성 정책을 따른다. 운영 폴더에서 빌드하거나 시험 서버를 공개하지 않는다.

첫 터미널에서 Next.js를 실행한다.

```sh
cd web
npm run typecheck -- --incremental false
npm test
npm run build
node node_modules/next/dist/bin/next start -H 127.0.0.1 -p 18292
```

두 번째 터미널에서 합성 계정과 수업을 준비한다. 콘솔에 표시되는 시험용 자격 정보는 시험 기록에 저장하지 않는다.

```sh
PYTHONPATH=src python -B scripts/check_student_portal_fixture.py --scenario roles --port 18293 --next-port 18292
```

세 번째 터미널에서 아래 시험을 실행한다. 중간에 실패하면 새 출력 경로에서 다시 실행한다.

```bash
set -eu
export PYTHONPATH="$PWD:$PWD/src"
out=$(mktemp -d)
python -B tests/isolated/check_portal_navigation.py --port 18293 --output "$out/navigation"
python -B tests/isolated/check_portal_admin_navigation.py --next-port 18292 --output "$out/admin"
python -B tests/isolated/check_instructor_task_return.py --port 18293 --output "$out/classroom"
python -B tests/isolated/check_results_detail_return.py --next-port 18292 --missing-review-port 18293 --output "$out/detail"
python -B tests/isolated/check_student_navigation_return.py --next-port 18292 --output "$out/student"
python -B tests/isolated/check_faculty_feedback_next.py --next-port 18292 --captures "$out/feedback"
python -B tests/isolated/check_student_attempts_next.py --next-port 18292
python -B -m pytest -q tests/integration/test_{instructor_web,instructor_web_api,instructor_results_gateway,instructor_submission_guidance,instructor_submission_review,instructor_task_navigation,portal_ui_navigation,classroom_web_api,classroom_live_flow,classroom_stream,instructor_portal,review_feedback_access,student_claim_navigation}.py tests/unit/test_{classroom_state,instructor_classroom,instructor_results_browser,instructor_results_settings}.py
```

시험 후 두 서버를 종료한다. 중계 서버는 종료 시 임시 데이터베이스를 제거한다.

## 신규 시험 설치 자료

운영자는 [R10.49.50 설치와 수업 재개](../operations/portal-ux-release.md)에서 설치 또는 갱신 방식을 선택한다. [기존 .49 수업 보존 시험](portal-ux-release.md)에서 백업·재제출 결과를 확인할 수 있다.

표준판과 Google 연동판은 동일한 Python 서버 휠을 사용한다. 별도 빌드용 스냅샷의 입력 445개를 확인하고 각 ZIP의 내부 파일 444개와 445개를 검증해 새 폴더로 풀었다. 저장소의 기본 브랜치와 이전 R10.49.49 배포본은 유지했다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Portal-standard.zip` | `4776b4f10c5d256f524f15258b9d414b8dd2d19a23a66cfbce4de00691d67947` |
| `Autograde-Portal-google.zip` | `9148e2c79cc22c4f24f5842392576b9c9d3ff0503d19be5cde273cfe94913b5b` |

두 파일은 새 시험 서버를 위한 내부 평가판이다. 기존 운영 서버 갱신, 발행자 서명, 물리 장비 인수, 라이선스 검토 및 판매 승인 절차는 별도로 남아 있다. ZIP에는 교수자용 정답과 비공개 시험 자료가 있으므로 학생에게 전달하지 않는다.
