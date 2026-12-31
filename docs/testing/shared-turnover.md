# 공용 PC 자리 교대 검증

[학생과 조교가 사용할 점검표](assets/shared-seat/index.html) · [수정 전 관측](assets/shared-seat/before.json) · [수정 후 관측](assets/shared-seat/after.json) · [전용 브라우저 시작 도구](../operations/python-student-seat.md) · [IDE 작업 폴더](../operations/shared-workspace-checkpoints.md)

**판정은 실습실 확인 전입니다.** 2026년 12월 27일 개발 소스로 Apple Silicon Mac에서 수행했습니다. 시험용 브라우저와 임시 SQLite에 합성 학생을 등록했습니다. 공개 서비스와 실제 학생 계정은 사용하지 않았습니다. 기존 R10.49.59 묶음과 IDE 설치 파일은 그대로입니다.

후속 [IDE 설치본 교대 시험](ide-seat-turnover.md)에서는 같은 좌석에 남은 터미널의 늦은 기록을 재현해 수정했습니다. 이 문서 아래 수치는 설치본 시험 전 웹·실행기 점검 당시의 기록입니다. Windows 네이티브에 별도로 반영한 개발 도구 환경 변수와 임시 기록 경로는 실제 Windows에서 확인해야 합니다.

## 교대 중 발견한 문제와 수정

| 상황 | 수정 전 관측 | 수정 후 확인한 결과 |
| --- | --- | --- |
| 보고서 작성 탭을 떠나 자동 저장이 멈춘 동안 다른 탭에서 로그아웃 | 확인 없이 로그아웃해 보고서 초안 유실 | 작성 중이거나 저장 확인을 기다리는 보고서도 표시합니다. 취소 시 로그아웃 요청이 없고, 다시 저장하고 열면 같은 내용이 나옵니다. 저장을 마친 뒤 로그아웃 요청을 한 번만 보냅니다. |
| 탭 간 종료 알림을 받지 못한 상태에서 다른 학생으로 교체 | 이전 탭에 새 학생의 학번이 표시됨 | 이전 탭의 보고서와 경로를 지우고 안내 화면을 표시합니다. 두 번 다시 확인해도 두 학생의 학번이 나타나지 않았고 해당 탭이 새 학생의 수업을 요청한 횟수는 0회였습니다. 새 학생의 원래 창은 계속 동작합니다. |
| 로그인 교체 또는 비밀번호 변경 시점에 서버가 이전 조회를 처리 중 | 학생 화면이나 자료가 반환되거나 로그아웃이 조회 완료를 기다림 | 늦게 끝나는 개인 조회는 반환 직전에 기존 권한을 다시 검사합니다. 종료된 로그인의 지연 응답으로 새 로그인 쿠키를 덮지 않습니다. 동일 로그인에서 수업 두 개를 동시에 열 수 있습니다. |
| IDE에서 기기 인증·과제 조회·제출 확인 도중 계정 교체 | 지연된 응답이 이전 로그인이나 메뉴를 복구하거나 이전 과제를 제출할 수 있었음 | 기기 로그인과 서버·계정 전환을 구분합니다. 이전 요청이 새 학생의 인증 정보를 지우거나 이전 과제로 제출하지 않도록 현재 과제 정보와 세션을 확인합니다. 이미 접수된 제출은 유지됩니다. |
| 같은 OS 계정으로 공용 IDE를 두 번 실행 | 합성 Mac 자식 프로세스에서 첫 번째 실행의 셸 기록 파일 발견 | 공용 IDE가 세션별 홈과 설정·캐시 경로를 사용합니다. 다음 자식 프로세스에는 이전 파일과 시험용 인증 환경변수가 없고 외부 내보내기 사본은 유지됐습니다. |

[데스크톱](assets/shared-seat/confirm-1366.png) · [375px](assets/shared-seat/confirm-375.png) · [탭 검사 제한](assets/shared-seat/restricted.png) · [계정 변경](assets/shared-seat/changed.png)

### 적용 범위

- 같은 프로필과 같은 로그인에서 열린 탭은 Web Locks로 작업 유무를 알립니다. 잠금 이름에는 이 로그인에서만 쓰는 권한 없는 난수 기반 식별자를 사용합니다. 학번, 보고서 내용, 답안과 접수번호는 주고받지 않습니다. 잠금 조회가 불가능하면 확인할 수 없다고 안내하고 학생이 직접 로그아웃할 수 있습니다. 다른 브라우저·기기의 작업은 감지하지 못합니다.
- 탭 간 로그아웃 알림이 없으면 기존 탭이 다시 활성화될 때 서버에 확인합니다. 탭을 닫는 동작은 서버 로그아웃을 보장하지 않습니다. 새로 연 창이나 전체 새로고침은 브라우저의 현재 쿠키를 사용합니다. 브라우저가 이미 받은 파일·응답은 서버에서 회수할 수 없습니다.
- macOS, Linux, WSL2의 공용 실행 경로에서 IDE가 사용하는 홈과 임시 경로를 분리했습니다. 기관 설정과 업데이트를 담당하는 상위 실행기를 유지합니다. Windows 네이티브 실행기에는 이 경로 변경이 적용되지 않습니다. 공용 OS 계정이 열 수 있는 다른 폴더, 키체인, 클립보드, 외부 저장 사본은 별도 관리가 필요합니다.

## 검증 기록

| 대상 | 결과 |
| --- | --- |
| Node.js 26.13.0, Next.js 16.4.6 | 타입 검사, 웹 시험 555건, 프로덕션 빌드 통과 |
| Chrome 159 두 탭 | 실서버 코드와 임시 SQLite에서 보고서 저장·재열기, 계정 교체, Web Locks 접근 거부 확인. 브라우저 자동화에서는 탭 전환 시 포커스 이벤트를 직접 보강했습니다. |
| 메뉴와 정렬 | [교수자 6개·학생 3개 화면](course-navigation-and-grading.md)에서 너비 320·375·640·768·1100·1101·1366·1920px 확인. 긴 수업명에서도 학생 메뉴 위치 이동과 교수자 선택 항목 잘림이 0건이었습니다. 권한 응답 전후 전환 32건을 확인했습니다. |
| Python 3.12 | [동시 요청·권한 전환 22건](../../tests/integration/test_student_shared_browser.py)을 포함한 32개 파일의 시험 538건 통과 |
| 로컬 HTTPS | Nginx, Uvicorn, Chrome, 격리 채점기에서 로그아웃 재시도, 다른 탭의 Python 초안 경고와 실습 보고서 Git 이력 등 3건 통과 |
| VS Code 확장 | TypeScript 컴파일과 확장 시험 847건 통과 |
| Code-OSS | 생성 권한 마스크 077과 022에서 각각 461건 통과. Windows PowerShell 전용 시험 1건은 두 번 모두 제외했습니다. 실제 Windows·WSLg·Ubuntu 장비 시험은 남았습니다. |
| 오프라인 안내 | 테마 2종과 너비 8종, 이미지 4개, 로컬 링크 8개, 확인란 7개와 인쇄 레이아웃을 확인했습니다. |

## 개발 장비에서 다시 확인

실제 수업에서 시험하지 마세요. 아래 명령은 저장소 루트에서 시작합니다. Python 3.12 프로젝트 의존성과 Playwright, Chrome, Git, Node.js 및 각 프로젝트의 npm 의존성이 필요합니다.

1. [로컬 재현](portal-navigation.md#로컬-재현)의 첫 번째 터미널에서 웹을 빌드하고 18285 포트로 실행합니다.
2. 두 번째 터미널에 다음 명령으로 임시 서버를 띄웁니다. `handoff`는 합성 보고서 한 개와 시험 계정을 준비합니다. 이 준비 단계에서는 학생 코드를 실행하지 않습니다.

```sh
PYTHONPATH=src python3.12 -B scripts/check_student_portal_fixture.py --scenario handoff --port 18286 --next-port 18285
```

3. 세 번째 터미널에서 다음 명령을 실행합니다. 첫 검사는 새 폴더에 합성 화면과 측정 결과를 기록합니다. 시험이 끝나면 두 서버를 각각 Ctrl+C로 중지합니다. 메뉴 시험은 두 번째 터미널의 시나리오를 `roles`로 바꿔 [같은 절차](course-navigation-and-grading.md)로 실행합니다.

```sh
python3.12 -B tests/isolated/check_student_handoff.py --port 18286 --output "build/handoff-$(date +%Y%m%d-%H%M%S)"
PYTHONPATH=src python3.12 -B -m pytest -q tests/integration/test_student_shared_browser.py
(cd extensions/vscode && node_modules/.bin/tsc -p . && node --test out/test/*.test.js)
(umask 077 && node --test ide/code-oss/*.test.mjs)
(umask 022 && node --test ide/code-oss/*.test.mjs)
```

4. 별도의 HTTPS 시험은 비관리자 Nginx, Docker 또는 기관에서 승인한 격리 시험 환경, 이미 준비한 Python 웹 실습 HTML과 검증한 Python 채점 이미지가 필요합니다. `lab_html`에 HTML의 절대 경로, `image`에 로컬 채점 이미지의 전체 저장소 이름과 다이제스트를 지정합니다. 일반 호스트 실행으로 대체하지 않습니다.

```sh
AUTOGRADE_PYTHON_LAB_HTML="$lab_html" python3.12 -B -m pytest -q \
  tests/isolated/test_python_logout_identity.py tests/isolated/test_python_lab_reports.py \
  --python-editor-browser chrome --classroom-nginx native --classroom-http-server uvicorn-asgi \
  --isolated-grading-image "$image"
```

## 기관에서 확인할 조건

- 서버와 웹을 같은 소스로 준비하고 교체할 IDE 설치본에 새 확장과 실행기가 들어 있는지 확인합니다. 각 운영체제에서 시험 사용자 A와 B가 한 좌석을 차례로 사용합니다.
- 포털과 IDE의 보고서·답안·점수·접수 이력, 기관 주소 유지, 터미널 한글 입력, 배포 자료와 내보내기 사본, 강제 종료 후 재시작을 확인합니다. 계정 교체 중 이전 응답이나 파일이 보이면 좌석을 인계하지 않습니다.
- 기관 담당자가 실제 설치·교대 결과를 별도로 기록합니다. 시험 기록에는 기기 종류와 버전, 단계, 성공 여부만 남기고 학생 비밀번호, 인증 코드, 쿠키, 답안은 포함하지 않습니다.
