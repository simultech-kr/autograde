# Python 시연 설치와 시험

교수자는 [R10.49.22 첫 Python 수업](python-first-class.md)을 열어 보세요. 설치 담당자는 [R10.49.22 시연본 재현과 인수 시험](python-readiness-delivery.md)을 참고하세요. 아래는 구판을 재현할 때 쓰는 절차입니다.

## R10.49.21 시연 자료 다시 만들기

Autograde 저장소의 최상위에서 일반 사용자로 실행합니다. 새 작업 폴더를 사용합니다. 기존 배포본, 운영 데이터와 시스템 Nginx 설정은 변경하지 않습니다. 아래 명령은 이 Mac에서 검증한 빌드 도구 경로를 사용합니다.

### 오프라인 실습과 수업 장면

자료 원본은 `../output`의 `Autograde-Python-Demo.zip`, `Autograde-Python-First-Class/첫 Python 수업.html`, `Autograde-Python-First-Class/operations/R10.49.21/rehearsal.html`입니다. [생성기](../../scripts/prepare_python_rehearsal.py)는 각 지문을 대조한 뒤 필요한 파일만 담습니다. ZIP의 용도는 교수자 시연입니다.

```sh
set -eu
umask 077
out="$(cd ../output && pwd -P)"
scratch="$(mktemp -d)"
scratch="$(cd "$scratch" && pwd -P)"
qa="$PWD/.cache/asgi-acceptance/bin/python"
portable="$scratch/Autograde-Python-Portable-R10.49.21-r2.zip"
"$qa" -IB scripts/prepare_python_rehearsal.py --materials "$out" --portable --output "$portable"
unzip -q "$portable" -d "$scratch/html"
(cd "$scratch/html" && shasum -a 256 -c SHA256SUMS)
"$qa" -IB tests/isolated/check_python_rehearsal.py --home "$scratch/html" --evidence "$scratch/portable-shots"
"$qa" -IB tests/isolated/check_portable_authoring.py --home "$scratch/html" --evidence "$scratch/exports"
```

이동용 2차 ZIP은 16,387,225바이트이며 SHA-256은 `cd96137e6cfe58a02deaad6d8b662573e3ff525f976c1226554ebcd4d24efe0b`입니다. 서버 설치판 번호는 R10.49.21로 유지합니다. 1차 ZIP에는 과제 편집기와 독립 점검이 없으므로 섞어서 풀지 마세요.

- 첫 검사는 Chrome 오프라인 상태에서 320~1280픽셀 화면, JavaScript가 꺼진 환경과 Worker가 차단된 환경의 대체 경로, 점검 전후 코드와 실행 이력, 40분·41분 출력을 확인합니다.
- 두 번째 검사에는 pytest도 필요합니다. 편집기에서 실제 내려받은 교수자용 ZIP과 학생용 ZIP을 분리하고 학생 HTML의 전체 데이터와 비공개 항목 제외 여부를 검사합니다. 학생용 실습에서 작성한 코드를 저장해 `exports/student-work/main.py`와 원문이 일치하는지 확인합니다. 검수 폴더 전체는 교수자용입니다.
- [고지 생성기](../../scripts/faculty_browser_evidence.py)는 실습과 편집기 두 최종 페이지의 브라우저 실행 자료 5개와 고지 원문 14건을 대조합니다. `Browser-Notices.zip` 안의 `inventory.json`은 이 두 파일의 지문, 원본 출처와 별도 확인이 필요한 비교 자료를 기록합니다. 설치 서버, IDE, 채점기와 사용자가 추가한 자료는 범위에 포함되지 않습니다. 지문이 일치해도 공급자 서명과 재배포 승인은 별도로 확인해야 합니다.

### 이 Mac에 모의 수업 설치

같은 셸에서 실행합니다. 위와 같은 자료 외에 표준판을 포함한 `Autograde-Python-Opening-R10.49.21.zip`, 아래 표준판 의존성 캐시와 승인된 로컬 Nginx 묶음을 준비합니다. 빌드에는 Apple Silicon, Python 3.12의 Playwright 1.66.0과 greenlet 3.5.6, Node.js 26.15.1과 npm 11.21.3을 사용했습니다. Chrome은 응용 프로그램 폴더에 설치하고 Docker Desktop에서 [실행기에 지정한 이미지](../../scripts/faculty_live.py)를 사용할 수 있는지 확인하세요.

```sh
proxy="$PWD/build/python-class-demo/test-native-nginx-1.31.10"
export PATH="$PWD/build/python-professor-check/roll17/dependencies/runtime/node/bin:$proxy/commands:$PATH"
export NEXT_TELEMETRY_DISABLED=1
python3.12 -ISB scripts/build_python_acceptance.py --output "$scratch/check.pyz"
lesson="$scratch/Autograde-Python-Presenter-Mac"
"$qa" -IB scripts/prepare_python_rehearsal.py --materials "$out" --output "$lesson" \
  --qa "$scratch/check.pyz" --proxy "$proxy" \
  --offline "$out/Autograde-Python-R10.49.19/operations/offline/standard/macos-arm64.zip"
"$qa" -IB tests/isolated/check_python_rehearsal.py --home "$lesson" --mac --evidence "$scratch/mac-shots"
"$lesson/실행 환경 점검.command"
```

위 폴더는 검수용 임시 경로입니다. 실제 시연용은 `lesson`을 해당 Mac의 새 영구 경로로 지정하고 생성합니다. 실행할 때마다 실행기와 로컬 구성 파일의 일치 여부를 확인합니다. 시연용 Chrome, Git, Docker Desktop과 Python 3.12는 계속 필요합니다. 전체 수업을 다시 시험할 때는 아래 **수업 전체 시험과 화면 안내 만들기** 절차를 진행하세요. 이 시험에는 Playwright와 서버 표준판 의존성이 설치된 검수 가상환경을 사용합니다.

### 이동용 편집기에서 서버까지 시험하기

시연을 종료한 상태에서 위 시험의 `scratch`, `lesson`, `qa` 경로를 유지합니다. 다음 명령은 알려진 합성 수업의 교수자 ZIP과 학생이 저장한 코드 두 파일의 지문을 먼저 대조합니다. 이 명령에 실제 수강생 자료를 사용하지 마세요.

```sh
"$lesson/Python 수업 시작.command" --diagnose
"$qa" -IB tests/isolated/check_live_assignment.py --home "$lesson" \
  --portable "$scratch/exports" --evidence "$scratch/portal-transfer"
```

임시 포털에서 교수자 ZIP을 비공개 초안으로 가져와 검증하고 공개합니다. 학생이 파일을 선택한 후 미리보기와 본인 작성 확인을 거쳐야 제출됩니다. 접수 응답 202, 학생과 교수자 화면의 100점, 제출 1명과 미제출 2명, 기존 과제의 60점 유지 및 보관 후 선택 해제와 임시 수업 정리까지 검사합니다. 브라우저와 서버를 한 대의 Mac에서 실행한 검증입니다.

### 수업 전환과 직접 실습 기록 시험

아래 첫 검사는 브라우저에 가상의 응답을 주고, 나머지 두 검사는 이 Mac의 임시 서버와 채점기를 사용합니다. 각 실행은 새로운 증빙 폴더를 지정합니다.

```sh
"$qa" -IB tests/isolated/check_feedback_desk.py
"$qa" -IB tests/isolated/check_feedback_rehearsal.py --home "$lesson" --desk-review --evidence "$scratch/coach"
"$qa" -IB tests/isolated/check_live_assignment.py --home "$lesson" --desk-setup --feedback "$scratch/coach" --evidence "$scratch/handoff"
```

- 320픽셀 어두운 화면과 1280픽셀 밝은 화면에서 수신자 오류, 파일 수 조회 실패, 과제 전환 중 늦게 도착한 응답, 일부 권한만 켠 상태를 검사합니다.
- 자전거 예제에서 A와 B에게 피드백을 보내고 A의 확인과 수정, 세 학생의 세 차례 제출과 점수 변화를 확인합니다. 가상 선택으로 저장한 진행 기록은 항목과 파일 접근 권한을 확인한 뒤 임시 수업과 함께 삭제합니다. 실제 교수자의 독립 수행 여부는 직접 관찰해야 합니다.
- 새 과제 공개 후 직접 전환하고 권한 설정 화면을 연 다음 학생 실습과 공식 제출로 이어지는지 확인합니다. 종료 전에 다운로드 수와 정리 안내를 검사합니다. `handoff/수업 시연 안내.html`에 두 수업의 17개 화면을 모읍니다. 비공개 채점 기준이 들어 있으므로 교수자만 사용하세요.

## 이전 개발 시연용 설치

[교수자 진행 순서](python-live-class.md) · [기존 오프라인 시연](python-demo.md) · [기관 판매 준비 현황](commercial-readiness.md)

### 설치 범위

Apple Silicon Mac의 일반 사용자 계정에서 실행하는 개발·시연용 설치입니다. 준비 과정에서 현재 작업 트리로 서버 시험판을 만들고, 웹 의존성을 오프라인으로 설치해 Next.js를 빌드합니다. 이전 버전의 기관 설치 파일은 그대로 둡니다. 실행기에는 이 Mac의 도구 위치가 들어 있으므로 다른 Mac에 폴더를 복사하는 경우 새로 설치하세요.

- 이 기기에서 확인한 도구는 Python 3.12.7, Playwright 1.66.0, Chrome, Git, Node.js 26.15.1, npm, Nginx 1.31.10, Docker Desktop입니다. 실행에 사용하는 가상환경에는 서버의 표준판 의존성이 필요합니다. 시스템 Nginx 설정은 변경하지 않습니다.
- 저장소의 [기관용 빌드 도구](../../scripts/build_python_institution.py)에 지정된 uv와 setuptools 휠을 준비하세요. Docker Desktop의 로컬 Linux 엔진에는 [시연 실행기](../../scripts/faculty_live.py)의 `IMAGE`와 일치하는 linux/arm64 채점기가 필요합니다.
- [오프라인 시연 ZIP](python-demo.md#시연용-파일-재생성)과 기존 R10.49.19의 표준판 macOS 의존성 ZIP을 준비합니다. 생성기는 두 파일의 해시와 의존성 일치 여부를 점검합니다. 출력 폴더는 새 이름으로 지정하세요.

저장소 최상위에서 Python 3.12 가상환경을 활성화하고 실행합니다. 시연이 끝날 때까지 해당 가상환경과 도구 경로를 유지하세요.

```sh
out="$(cd ../output && pwd -P)"
lesson="$out/Autograde-Python-Mac-Live"
python -IB scripts/prepare_python_live_demo.py \
  --delivery "$out" \
  --offline "$out/Autograde-Python-R10.49.19/operations/offline/standard/macos-arm64.zip" \
  --output "$lesson"
"$lesson/Python 수업 시작.command" --check
```

설치 중에도 실제 교수자와 합성 학생 세 명의 화면이 열리는지 자동 점검합니다. 이미 설치했다면 마지막 명령만 사용하세요. 한 설치에서 동시에 두 수업을 열 수 없습니다.

## 수업 전체 시험과 화면 안내 만들기

수업 전환 창을 먼저 닫고 아래 두 시험을 순서대로 실행합니다. 첫 시험은 개별 피드백과 학생 세 명의 9건 제출을, 두 번째는 새 과제 제작부터 보관까지 확인합니다. 출력은 교수자 전용입니다.

```sh
checks="$(mktemp -d)"
python -IB tests/isolated/check_feedback_rehearsal.py \
  --home "$lesson" --seat-cycle --evidence "$checks/feedback"
python -IB tests/isolated/check_live_assignment.py \
  --home "$lesson" --feedback "$checks/feedback" --evidence "$checks/new"
open "$checks/new/수업 시연 안내.html"
```

저장 오류 복구 시험은 별도 임시 HTTP 서버와 실제 Chrome으로 진행합니다. OCI 가용성 검사만 대체하며 이 시험에서는 채점하지 않습니다.

```sh
python -B -m pytest -q tests/isolated/test_instructor_zip_recovery.py \
  tests/unit/test_faculty_live.py tests/unit/test_feedback_rehearsal_guide.py \
  --python-editor-browser chrome
```

## 학생과 수업이 없는 기관에서 시작하는 시험

위 Mac 시연과 별개로, 준비한 시험용 Next.js 빌드와 그 옆의 `release/Autograde-Python-Lab.zip`을 이용합니다. `--web`에는 기관용 설치본의 `source/web` 절대 경로를 넣습니다. 저장소 최상위에서 Python 3.12에 프로젝트 의존성과 Playwright를 설치한 시험 환경을 사용합니다. 로컬 Docker와 검증한 채점 이미지, Chrome, Node.js, Nginx를 준비합니다. 실제 고객 DB 또는 계정을 입력하는 단계는 없습니다.

```sh
work=$(mktemp -d)
python -IB tests/isolated/check_first_course.py --web "$web" --evidence "$work/screens" &&
python -ISB tests/isolated/first_course_guide.py "$work/screens" "$work/첫 Python 수업.html"
```

첫 명령은 저장소의 서버 코드로 임시 HTTPS 포털을 시작하고 비어 있는 데이터베이스에서 분반을 개설합니다. 관리자와 교수자가 별도 계정으로 인증 앱을 등록하고, 모의 학생이 초대된 분반을 확인해 신청한 뒤 두 번 제출합니다. 공개 예제 통과와 공식 점수, 피드백, 직전 최고점, 교수자의 최신 점수를 대조합니다. 테스트 종료 시 임시 수업을 정리합니다.

두 번째 명령은 이 시험에서 수집한 합성 화면만 포함하는 오프라인 안내서를 새 파일로 만듭니다. 인증·계정 복구·일회용 코드 화면은 수집하지 않습니다. 실제 수업의 캡처를 대체 입력으로 사용하지 마세요. 설치본 자체를 검수할 때에는 설치 묶음의 해시와 기관 설치 검사 결과도 대조하세요.

## 수업을 멈췄다가 복원하는 시험

같은 시험 환경에서 다음 명령을 실행합니다. `web`은 앞에서 준비한 Next.js 빌드 폴더입니다. 별도의 임시 설치를 사용하며 기존 서버의 데이터나 백업 경로를 받지 않습니다.

```sh
python -IB tests/isolated/check_first_course_recovery.py --web "$web"
```

1. 새 분반에서 학생이 60점 답안을 공식 제출한 뒤 서버를 정상 중지하고 첫 백업을 만듭니다.
2. 서버를 재시작하고 로그인합니다. 서버에 저장한 제출 버전 1을 다시 열어 수정한 뒤 100점을 받습니다.
3. 중지 상태에서 새 백업을 만들고 원본은 같은 임시 설치 안의 별도 경로에 보존합니다. 첫 백업으로 예행연습과 실제 복원을 시도해 둘 다 `submission_history_mismatch`로 거절되고 대상 폴더가 생성되지 않는지 확인합니다.
4. 최신 백업으로 복원해 처음 접수한 두 제출의 코드와 공개 시각까지 비교합니다. 기존 로그인으로 접근할 수 없고 교수자와 학생이 다시 인증해 최신 점수와 이전 기록을 볼 수 있는지 확인합니다. 학생이 버전 2를 다시 열어 본 뒤 임시 자료 전체를 정리합니다.

기관 설치 갱신 검사는 `tests/isolated/test_python_dashboard_upgrade.py`의 `test_python_dashboard_forward_release`에서 별도로 수행합니다. 설치형 검사들은 내부 포트를 공유하므로 한 대에서 판별로 순서대로 실행합니다.

## 확인한 결과와 남은 조건

| 시험 | 확인한 결과 |
| --- | --- |
| ZIP 저장 복구 | 전송 전 단절, 저장 후 단절, 파일 교체, 크기 초과, 응답 불일치, 전체 필터와 마감 없음, 초안 한도 초과를 점검했습니다. 복구 시 기존 초안을 조회하며 변경된 입력은 따로 안내합니다. |
| 교수자 시연 | 정답·예시 오답·시작 코드를 모의 채점한 후 교수자용 ZIP으로 비공개 초안을 생성했습니다. 새 과제의 실습 코드를 보존하고 공식 제출한 A의 100점, B·C의 미제출, 원래 과제의 60점을 구분했습니다. 보관하면 해당 과제 선택이 해제됐습니다. |
| 재제출 | 세 학생 모두 60점 → 100점 → 60점으로 재제출했습니다. 최종 점수 60점과 이전 최고점 100점을 구분했고, 피드백은 고른 두 명에게만 표시했습니다. |
| 기관용 시험판 2종 | 동일 Mac에서 표준판과 Google 모듈 포함판을 각각 새로 설치해 웹 전용 합성 학생 20명과 작업자 8개로 시험했습니다. 각 판에서 제출 40건과 최신 답안 20건 복원이 통과했습니다. |
| 제출 요청부터 점수 확인까지 | 첫 제출·재제출 p95는 표준판 9.28초·9.55초, Google 모듈 포함판 9.47초·9.32초였습니다. 각 한 차례씩 측정한 값이며 다른 장비의 응답 시간은 달라질 수 있습니다. |

표준판의 20명 시험은 초안 한도 오류 안내 문구를 보완하기 전에 진행했습니다. 최종 시연본에서는 해당 변경을 포함해 ZIP 저장과 과제별 채점을 별도로 검증했습니다. 두 설치판의 수업 시험은 로컬 계정을 사용했고 Google OAuth·Classroom의 실제 외부 승인과 실학생 명단 가져오기는 실행하지 않았습니다.

**판매 승인 전**에는 기관의 목표 사양에서 [현장 점검](python-ubuntu-lab-handoff-20.md), 공용 좌석 교대, 설치·업그레이드·백업 복원, 설치 파일 서명과 재배포 라이선스 검토가 필요합니다. Google을 제공할 기관에서는 별도 테스트 계정으로 승인과 권한 철회도 확인하세요.
