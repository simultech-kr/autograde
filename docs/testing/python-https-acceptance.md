# Python 수업의 HTTPS 제출과 Mac 공용 좌석 교대 점검

운영 데이터가 없는 시험용 컴퓨터에서 일반 사용자로 실행한다. 아래 명령은 `autograde` 저장소 최상위에서 같은 셸로 진행한다. 배포용 시연 ZIP에는 개발자용 시험 코드가 포함되지 않는다.

## Python 수업 시험판에서 파일 수정과 재제출 검증

같은 이름으로 다시 저장한 답안이 채점되는지, 응답 유실 뒤에 같은 학생의 제출 횟수가 잘못 늘지 않는지 검증한다. 운영 DB와 분리된 시험용 컴퓨터에 Chrome, Playwright, Nginx, Docker, 잠금 파일에 맞는 오프라인 패키지를 준비한다. 아래 명령에서 `kit`은 새 시험 설치본의 절대 경로, `digest`는 별도 검증한 SHA-256, `IMAGE`는 승인된 Python 채점 이미지의 digest 포함 참조다. 동시에 여러 설치 시험을 돌리지 않는다.

```sh
umask 077
AUTOGRADE_TEST_RECEIPT_RECOVERY=1 AUTOGRADE_TEST_FILE_RESELECTION=1 \
  python -B -m pytest -q -s -ra tests/isolated/test_institution_bulk_class.py \
  --rehearse-institution-install --python-editor-browser chrome \
  --candidate-archive "$kit" --candidate-sha256 "$digest" --isolated-grading-image "$IMAGE"
```

| 시험 상황 | 통과 기준 |
| --- | --- |
| 첫 답안이 서버에 도착하기 전에 연결 종료 | 접수번호 조회 후 같은 답안과 요청 번호로 다시 보내며 한 건만 접수된다. |
| 두 번째 답안이 접수된 직후 응답 유실 | 저장된 접수번호가 조회된다. 코드 재전송 없이 최신 120점과 이전 60점이 표시된다. |
| 세 번째 제출에서 파일 경로·크기·수정 시각은 그대로 두고 내용만 변경 | 다시 선택하면 수정한 내용이 보이고 본인 확인이 해제된다. 다시 확인하고 전송하면 최신 60점, 이전 최고 120점, 총 세 건으로 표시된다. |
| 정산 기준 변경 | 최신 제출은 세 번째 코드와 60점, 최고점은 두 번째 코드와 120점이다. 각각 내보낸 CSV와 ZIP을 대조한다. |

성공한 시험의 `Generated demonstration panels in` 뒤에 표시된 폴더에 합성 계정 화면 다섯 장이 있다. 실제 개인정보와 답안이 없는지 눈으로 확인한 뒤 다음 명령을 실행한다. `panels`는 해당 폴더의 절대 경로다.

```sh
python -IB scripts/build_python_score_walkthrough.py --trial \
  --panels "$panels" --output ./Python-Score-Review.html
```

이 HTML은 오프라인으로 열 수 있다. 교수자 정산의 선택지는 화면 표시만 바꾸며 서버 점수를 수정하지 않는다. 새 캡처에는 `--trial`을 사용한다. 예전 버전의 승인 자료를 재현할 때만 원래 옵션을 사용한다.

## 최신 웹 제출본 복원 시험

[교수자 시연 절차](../operations/python-web-resume.md)와 신규 설치 시험본을 대상으로 한다. 이전 R10.49.7을 갱신하지 않는다.

### 오프라인 시연 재현

시연 자료의 여섯 화면은 특정 시험 회차에서 검토한 모의 학생 화면이다. 편집기 미제출 화면에는 정답이 포함될 수 있으므로 전체 캡처 폴더를 배포하지 않는다. 새로 찍은 화면을 쓰려면 이미지별로 검토한 뒤 빌더의 허용 목록을 갱신한다. Chrome과 Playwright를 설치한 Python 환경에서 실행한다.

```sh
set -eu
umask 077
delivery="$(cd ../output/python-resume-preview && pwd)"
work="$(mktemp -d)"
(cd "$delivery" && shasum -a 256 -c SHA256SUMS)
unzip -q "$delivery/field/Autograde-Field-R10.49.7.zip" -d "$work/field"
python3.12 -ISB scripts/build_python_resume_demo.py \
  --lab "$work/field/Autograde-Python-Lab.zip" --screens "$delivery/evidence/screens" \
  --output "$work/tour.html"
cmp "$work/tour.html" "$delivery/Autograde-Python-Resume.html"
python3.12 -IB tests/isolated/check_python_resume_demo.py "$work/tour.html" "$work/screens"
```

네 화면 폭에서 공개 예제 2/3과 수정 후 3/3, 문법 오류, 실행 중지와 탭 이동, 버전 비교, 새로고침 후 초기화, 외부 요청 부재를 확인한다. 화면 폭은 1366, 320, 390, 768px다.

### 설치본에서 분반 전체의 최신 답안 대조

이 저장소의 시험 환경에서 해시로 고정한 Python 채점 이미지와 Docker를 준비한다. 실운영 장비에서 실행하지 않는다. `IMAGE`는 아래 HTTPS 수업 시험과 같은 형식이다. 압축 파일의 해시는 별도 전달받은 값과 대조한다.

```sh
for edition in standard google
do
  folder="$delivery/operations/$edition"
  kit="$folder/Autograde-Institution-Python.tar.gz"
  (cd "$folder" && shasum -a 256 -c SHA256SUMS)
  digest="$(awk 'NR==1 {print $1}' "$folder/SHA256SUMS")"
  python -m pytest -q -s -ra \
    tests/isolated/test_python_institution_install.py::test_python_institution_from_clean_archive \
    --rehearse-institution-install --candidate-archive "$kit" --candidate-sha256 "$digest" \
    --isolated-grading-image "$IMAGE" --institution-web-class-size 20 --institution-workers 8
done
```

각 판에서 `WEB_RESTORE_METRICS`의 `verified_latest=20`, `stale_denied=1`, `other_student_denied=1`을 확인한다. 시험 도중 각 답안 끝에 고유한 주석을 붙인다. 동일한 점수의 다른 학생 답안을 돌려준 경우도 실패한다. `WEB_CLASS_METRICS`에서 결과 40건, 향상 10명, 하락 10명, 이전 점수·로그아웃 확인 각 20명을 대조한다. API 호출 시험에는 새 브라우저 로그인과 실제 좌석 교대가 포함되지 않는다.

브라우저의 실제 재로그인과 수업 권한 회수는 아래 HTTPS 시험의 `test_student_python_restore_from_server`에서 검증한다. 수업 개요를 읽을 때 정답 본문이 없어야 하며, 학생이 복원을 선택한 후에만 최신 코드가 열려야 한다. 학생의 명시적 제출 전까지 접수 건수가 늘면 실패다.

## 개정 과제의 정산 결과 점검

이 시험은 저장소의 테스트 도구, Python 3.12, pytest, Playwright와 Chrome을 사용한다. 실운영 서버 접속 없이 루프백 HTTP에서 모의 학생 두 명에게 다른 채점 자료를 할당한다. 첫 화면에서 한 명을 검색한 뒤 경고를 따라가면 검색으로 가려졌던 학생과 달라진 평가 항목을 확인할 수 있다. CSV와 ZIP은 분반 두 명을 모두 포함해야 한다.

```sh
check_path="$(mktemp -d)"
PYTHONPATH=src python3.12 -B tests/isolated/check_semester_basis.py "$check_path/screens"
PYTHONPATH=src python3.12 -B tests/isolated/check_large_semester.py "$check_path/exports" --size 100x20
```

설치 패키지를 대조할 때는 [검증된 설치 파일](../operations/commercial-readiness.md#교수자-정산-검증용-기관-신규-설치-시험본)의 SHA-256을 먼저 확인한다. 각 설치 파일의 `source/release`에 있는 서버 wheel을 별도 폴더에 풀어 그 폴더를 `PYTHONPATH`로 지정한다. 결과의 `verified.json`에 적힌 두 모듈의 SHA-256이 해당 폴더의 소스와 일치하는지 대조한다. 설치본마다 새로운 결과 폴더를 쓰고, 같은 이름의 로컬 모듈을 가져오지 않았는지 확인한다.

성적표 ZIP을 만들 때 서버는 내보내기 경로에 심볼릭 링크가 있으면 작업을 중단한다. Mac에서 `/var`를 거치는 임시 시험 경로는 실제 경로와 다를 수 있다. 위 시험은 새로 생성한 자체 임시 폴더만 실제 경로로 확인한다. 운영 저장소의 링크 검사를 끄지 않는다.

## Mac 10.49.8 제출본 복원과 수업 시연

[교수자용 진행표](../operations/python-mac-1049-8.md)와 같은 파일을 시험한다. Apple Silicon Mac에 Chrome, Swift 도구, Playwright가 있는 Python 3.12와 Docker Desktop의 로컬 채점 이미지가 필요하다. 먼저 배포 ZIP과 학생용 파일을 대조하고 오프라인 상태에서 첫 화면과 인쇄를 시험한다.

```sh
set -eu
umask 077
delivery="$(cd ../output/python-classroom-mac-1049-8 && pwd)"
demo="$delivery/Autograde-Python-Professor-10.49.8-arm64.zip"
checks="$(mktemp -d /private/tmp/ag-check.XXXXXXXX)"
(cd "$delivery" && shasum -a 256 -c SHA256SUMS)
python3.12 -IB tests/isolated/check_mac_resume_kit.py "$demo" "$checks/links"
unzip -q "$demo" -d "$checks/demo"
cmp "$delivery/student/Autograde-Python-Lab.zip" "$checks/demo/student/Autograde-Python-Lab.zip"
```

같은 셸에서 두 임시 홈에 설치한다. AppKit 설치 버튼으로 생성한 시험 앱을 그대로 사용한다. 아래 마지막 시험은 실제 마감 시각을 기다린다.

```sh
private_home="/private/tmp/agtrial-$(uuidgen)"
python3.12 -ISB tests/isolated/check_mac_static_setup.py --release 10.49.8 \
  --setup "$checks/demo/mac/Autograde-Python-Classroom-Setup-10.49.8-arm64.zip" \
  --sha256 95691670c6e49acbc5de074fdb7c139d602ab13151868538c954f6e2570ec353 \
  --installer-sha256 57f14b8bdbcb1ca3d02166aec190601f8c3bcbd7f0cb07f5b68e924259d41f25 \
  --keep-install "$private_home" --evidence "$checks/install"
trial="$private_home/ClickHome/Applications/AutogradeTrial-1049-8"
python_bin="$trial/.local/venv/bin/python"
export PATH="$trial/.local/nginx/commands:$trial/.local/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin"
"$python_bin" -IB tests/isolated/check_mac_live_addition.py --prepared "$trial" \
  --instructor "$checks/demo/instructor-only/Autograde-Instructor-Python.zip" --evidence "$checks/addition"
"$python_bin" -IB tests/isolated/check_mac_trial_startup.py --prepared "$trial" --evidence "$checks/startup"
"$python_bin" -IB tests/isolated/check_mac_trial_authoring.py --prepared "$trial" --evidence "$checks/authoring"
"$python_bin" -IB tests/isolated/check_mac_resume_class.py --prepared "$trial" --evidence "$checks/restore"
"$python_bin" -IB tests/isolated/check_mac_resume_class.py --prepared "$trial" --follow-guide --evidence "$checks/one-line"
"$python_bin" -IB tests/isolated/check_mac_trial_policies.py --prepared "$trial" --wait-for-release --evidence "$checks/policies"
printf '%s\n' "$checks" "$private_home"
```

`restore/resume.json`에서 다시 로그인, 새로고침, 브라우저 재시작 후 각각 1·2·3차 제출이 동일하게 복원되고 추가 접수가 없는지 확인한다. 최근 제출은 3차 60점, 공개 최고는 2차 100점이다. 제출한 두 명의 코드와 점수표를 대조하고 미제출 한 명의 점수가 공란인지 확인한다. 검증 기록을 보관한 뒤 이 시험에서 생성한 임시 폴더 두 곳만 정리한다. 외부 배포 서명·공증 시험은 [Mac 배포 검증](../operations/python-mac-trial-signing.md)을 따른다.

`one-line/resume.json`은 교수자가 한 줄씩 수정하는 별도 경로다. 만점 직후 같은 탭의 코드가 살아 있는지 확인한다. 계산식 한 줄을 되돌리고 주석을 붙인 세 번째 제출은 새로고침과 브라우저 재시작 후 모두 복원하므로 복원 버전은 `[1, 2, 3, 3]`, 정식 제출은 세 건이다. 기본 예시로 만든 정산 ZIP과는 만점 답안의 구현이 다르므로 각 수업의 CSV와 ZIP을 섞지 않는다.

## Mac 10.49.7 설치와 교수자 수업 재검증

교수자에게는 [시연 안내](../operations/python-mac-1049-7.md)를 제공한다. 아래 절차는 개발자용이다. Apple Silicon Mac과 Chrome, Docker Desktop의 로컬 채점 이미지, 설치 시험용 Swift 도구와 Playwright가 포함된 Python 3.12가 필요하다. 이전 시연 파일을 덮어쓰지 않는다.

먼저 원본 기관 자료와 통합 ZIP을 대조하고 실제 Chrome에서 설치 ZIP 및 과제 파일 저장, 학생 연습과 모의 채점, 정산 확인을 시험한다. 체크섬이 맞는 ZIP만 새 시험 폴더에서 사용한다.

```sh
set -eu
umask 077
out="$(cd ../output && pwd)"
source_dir="$out/python-institution-1049-7"
demo="$out/python-classroom-mac-1049-7/Autograde-Python-Professor-10.49.7-arm64.zip"
checks="$(mktemp -d /private/tmp/ag-check.XXXXXXXX)"
python3.12 -IB tests/isolated/check_opening_release.py --handoff "$source_dir" --mac-zip "$demo"
unzip -q "$demo" -d "$checks/demo"
(cd "$checks/demo" && shasum -a 256 -c SHA256SUMS)
```

설치 시험은 두 임시 홈에서 실행한다. 이 중 AppKit 설치 버튼으로 만든 한 곳만 후속 수업 시험을 위해 남긴다. `--keep-install`은 아직 존재하지 않는 `/private/tmp` 직속 폴더만 받는다. 임시 설치의 가상 환경에는 절대 경로가 있으므로 이동하지 않는다.

```sh
private_home="/private/tmp/agtrial-$(uuidgen)"
python3.12 -ISB tests/isolated/check_mac_static_setup.py --release 10.49.7 \
  --setup "$checks/demo/mac/Autograde-Python-Classroom-Setup-10.49.7-arm64.zip" \
  --sha256 9532f21a2609630272a5baf8c1b57eef71b00c5f074428be502cf8dfefcc6f8d \
  --installer-sha256 0d9c1f9f014b27cf547541b3284c18a2f85850874494306b48590d0518685cec \
  --keep-install "$private_home" --evidence "$checks/install"
trial="$private_home/ClickHome/Applications/AutogradeTrial-1049-7"
python_bin="$trial/.local/venv/bin/python"
export PATH="$trial/.local/nginx/commands:$trial/.local/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin"
"$python_bin" -IB tests/isolated/check_mac_live_addition.py --prepared "$trial" \
  --instructor "$checks/demo/instructor-only/Autograde-Instructor-Python.zip" --evidence "$checks/addition"
"$python_bin" -IB tests/isolated/check_mac_trial_startup.py --prepared "$trial" --evidence "$checks/startup"
"$python_bin" -IB tests/isolated/check_mac_trial_authoring.py --prepared "$trial" --evidence "$checks/authoring"
"$python_bin" -IB tests/isolated/check_mac_portal_trial.py --prepared "$trial" --instructor-samples --evidence "$checks/settlement"
"$python_bin" -IB tests/isolated/check_mac_trial_policies.py --prepared "$trial" --wait-for-release --evidence "$checks/policies"
printf '%s\n' "$checks" "$private_home"
```

덧셈의 두 접수 번호가 다르고 최신 100점, 이전 최고 70점인지 확인한다. 새 탭에서 가져올 때 기존 파일 선택을 잃지 않아야 한다. 별도 자전거 실습은 3차 60점과 2차 100점의 CSV 및 코드 원본을 대조한다. 마감 시험은 실제 시각을 기다린다. 시험 종료 후 검증 기록을 보관하고 위에서 만든 두 임시 폴더만 정리한다. 설치 버튼은 자동화한 AppKit으로 시험하며 외부 배포 서명·공증과 사용자의 직접 설치 평가는 별도다.

## Google 실습 연장과 20명 모의 수업

2026년 12월 25일 한국 시간 기준으로 Apple Silicon Mac 한 대에서 Google 플러그인 분리 이후의 작업본을 시험했다. 이전에 배포한 R10.48과 R10.48.1의 승인 자료는 그대로 뒀다. [교수자 시연](../operations/python-professor-preview.md)에서 공유할 수 있는 자료를 구분했다.

| 항목 | 실제로 확인한 범위 |
| --- | --- |
| 웹과 서버 | 임시 인증서, 로컬 Nginx, Uvicorn ASGI, Next.js 프로덕션 빌드, SQLite, Chrome, Linux arm64 Docker에서 합성 학생만 사용했다. 교수자 개인 계정, MFA 등록, 수업 권한과 로그아웃을 확인했다. |
| Google로 로그인한 학생 | Google의 계정 선택과 응답은 로컬 시험용 제공자가 대신했다. CSV 대조, 두 탭 사이의 복귀, 계정 확인 후 명시적인 연장, 초안 유지, 100점 제출과 로그아웃은 실제 포털에서 진행했다. 운영 OAuth와 Classroom 접근은 별도 확인이 필요하다. |
| 20명 동시 접속 | 브라우저 20개 세션이 모두 수업에 진입했다. 연습 ZIP 20개를 대조하고 배포 중단 시 재다운로드가 거부되는지 확인했다. |
| 채점 작업자 8개 | 별도 HTTPS 제출 API 시험에서 20명 모두 60점에서 100점으로 올랐다. 고유 접수 40건, 채점 결과 40건, 이전 최고점 20건을 대조했다. 최초 및 재제출에서 4건씩 중복 전송도 확인했다. |
| 접수부터 결과 공개 | 20건 중 19번째까지 최초 제출은 12.877초, 재제출은 13.389초가 걸렸다. API 접수까지의 95백분위는 각각 0.317초와 0.168초다. 기관 장비에서의 보장 시간으로 사용하지 않는다. |
| 마감과 복구 | 마감 후 새 제출은 거부했다. 기존 접수의 재조회와 정산 CSV·ZIP 원본을 확인했다. 복원한 수업에서 이전 IDE 세션을 거부하고 새 수령 코드로 재제출했다. |

### 같은 시험 반복하기

아래 명령은 [준비 절차](#2-mac에서-https-수업-시험)에 맞춰 의존성, 채점 이미지, 로컬 Nginx 이미지와 Chrome을 준비한 뒤 실행한다. `IMAGE`와 `NGINX`는 다이제스트로 고정한다. 연습 ZIP의 HTML은 검증한 실습실의 원본을 사용한다. 명령 출력에서 건너뛴 시험이 없는지 확인한다.

```sh
(cd web && npm run typecheck && npm test && npm run build)
export AUTOGRADE_PYTHON_LAB_HTML="/절대경로/Autograde-Python-Lab.html"
python -m pytest -q -s -ra tests/isolated/test_python_practice_portal.py::test_python_editor_google_renewal \
  tests/isolated/test_python_practice_portal.py::test_student_python_restore_from_server \
  tests/isolated/test_python_practice_portal.py::test_python_editor_multidraft_renewal \
  tests/isolated/test_student_draft_safety.py \
  tests/isolated/test_python_practice_portal.py::test_python_editor_deadline \
  --isolated-grading-image "$IMAGE" --classroom-nginx "$NGINX" --classroom-next web \
  --python-editor-browser chrome --classroom-http-server uvicorn-asgi

python -m pytest -q -s -ra tests/isolated/test_python_https_classroom.py::test_https_python_class_deadline_and_replays \
  tests/isolated/test_python_practice_portal.py::test_classroom_practice_burst \
  tests/isolated/test_python_student_browser_load.py::test_classroom_student_portal_cold_start \
  --isolated-grading-image "$IMAGE" --classroom-nginx "$NGINX" --classroom-next web \
  --python-editor-browser chrome --classroom-http-server uvicorn-asgi \
  --classroom-size 20 --classroom-concurrent-login --classroom-workers 8
```

## R10.3 학생 포털 연습 ZIP

2026년 12월 16일 Apple Silicon Mac 한 대에서 로컬 HTTPS, Nginx, 프로덕션 빌드한 Next.js, SQLite, Python 3.12와 Linux arm64 Docker로 시험했다. 합성 수업의 교수자와 학생은 서로 다른 Chrome 프로필을 사용했다. 학교망의 속도나 실제 학생 장비의 수용 대수를 보장하는 자료로 사용할 수 없다.

- 기본 HTTP 서버와 Uvicorn ASGI 양쪽에서 교수자가 배포를 허용하기 전에는 학생에게 버튼이 없었다. 허용 후 Next.js와 기존 학생 화면에서 로그인하고 최신 ZIP을 받았다. 수정 전 화면에서도 설명을 고친 뒤 다시 받으면 새 설명과 기존 연습 예제가 함께 있었다. 변경 사유, 채점 전용 입력, 교수자 답안은 들어 있지 않았다.
- 배포 중단 후에도 열려 있던 학생 탭에서 재다운로드가 거절되고, IDE 수령 코드 발급과 수락은 가능했다. 받은 HTML에서 예제 두 개를 통과한 `main.py`를 IDE와 같은 제출 API로 보내 실제 격리 채점에서 100점을 받았다.
- 동시 다운로드 시험은 먼저 서로 다른 학생 세션을 준비한다. 같은 시점에 다운로드를 시작하고 각 응답의 SHA-256을 교수자가 확인한 과제별 학생용 ZIP과 대조한다. 이후 배포를 중단하고 같은 세션으로 다시 요청한다.

| Uvicorn ASGI 시험 | 파일 일치 | 다운로드 P95 | 최대 | 중단 후 거절 |
| --- | ---: | ---: | ---: | ---: |
| 합성 학생 20명 | 20/20 | 0.697초 | 0.698초 | 20/20 |
| 합성 학생 60명 | 60/60 | 1.157초 | 1.162초 | 60/60 |
| 합성 학생 60명 재시험 | 60/60 | 0.818초 | 0.823초 | 60/60 |

아래 명령은 실습용 HTML을 만들고, 로컬 Nginx와 Next.js 빌드, Playwright용 Chrome 및 격리 채점용 이미지가 준비된 환경에서 실행한다. `image`는 로컬에서 검토한 이미지의 다이제스트 포함 이름이다. 기본 서버를 검증하려면 `--classroom-http-server builtin-pilot`을 사용한다.

```sh
PYTHONPATH=src AUTOGRADE_PYTHON_LAB_HTML="$PWD/build/python-class-demo/teaching-r103/public/Autograde-Python-Lab.html" \
  python3.12 -m pytest -q -s tests/isolated/test_python_practice_portal.py \
  --classroom-nginx native --classroom-next web --isolated-grading-image "$image" \
  --python-editor-browser chrome --classroom-http-server uvicorn-asgi \
  --classroom-size 60 --classroom-concurrent-login
```

## R9.8 분반 연결 후 20명 동시 제출

2026년 12월 16일 [기관 시험용 R9.8 설치본과 점검 도구](python-institution-install.md#r98-분반별-결과-화면-연결)를 사용했다. Apple Silicon Mac 한 대에서 임시 HTTPS, Nginx, Next.js, Python 3.12, SQLite와 Linux arm64 Docker 채점 작업자 4개를 실행했다. 개인 관리자 계정으로 웹에서 결과 화면을 연결·해제·재연결하고 기존 터미널 절차와 함께 점검했다. 그 뒤 합성 학생 20명으로 자전거 대여료 과제를 두 번씩 제출했다.

| 구간 | P95 | 최대 |
| --- | ---: | ---: |
| 로그인부터 과제 다운로드 | 1.872초 | 2.000초 |
| 첫 제출 접수 응답 | 0.199초 | 0.210초 |
| 첫 제출 접수부터 결과 공개 | 13.184초 | 13.237초 |
| 재제출 접수 응답 | 0.178초 | 0.214초 |
| 재제출 접수부터 결과 공개 | 13.195초 | 13.279초 |

각 구간의 P95는 20명 중 19번째 시간이다. 10명은 60점에서 100점으로, 10명은 100점에서 60점으로 바뀌었다. 학생 포털 점수 40건, 이전 최고점 20건, 정산 다운로드 2종, 중복 요청 8건과 로그아웃 20건을 확인했다. 자동 재시도는 없었다. 시험 결과 JSON의 25개 항목이 모두 참이었다. 인원과 설치본이 다른 아래 시험과의 성능 비교나 실제 학교의 응답 시간 예측에는 사용할 수 없다.

## R9.6 Python 동시 제출 비교

2026년 12월 16일 같은 Apple Silicon Mac에서 R9.5와 R9.6 기관 평가판을 각각 한 번씩 새로 설치했다. 로컬 HTTPS, Nginx, Next.js, Uvicorn, SQLite, 작업자 4개, Linux arm64 Docker 채점기와 Python 3.12를 사용했다. 각 시험에서 합성 학생 60명이 자전거 대여료 과제에 서로 다른 답안을 제출하고 한 번씩 수정했다. 실제 학교망의 성능이나 지원 인원에 대한 보장으로 사용하지 않는다.

| 구간 | 버전 | HTTPS 접수 응답 | 채점 대기 | 채점 실행 | 접수부터 결과 공개 | 가장 늦은 결과 공개 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 첫 제출 | R9.5 | 0.467 | 52.423 | 3.759 | 55.943 | 56.883 |
| 첫 제출 | R9.6 | 0.610 | 35.893 | 2.674 | 38.446 | 38.815 |
| 재제출 | R9.5 | 0.520 | 52.487 | 3.792 | 56.068 | 56.708 |
| 재제출 | R9.6 | 0.681 | 35.652 | 2.629 | 38.197 | 38.526 |

단위는 초다. 마지막 열은 최대값이고 나머지는 60명 중 57번째 시간인 P95다. 전송 시작부터 접수증 수신까지는 첫 제출에서 0.143초, 재제출에서 0.161초 늘었다. 서버의 접수 기록부터 결과 공개까지는 각각 17.497초, 17.871초 줄었다. 접수 응답과 채점 대기는 겹칠 수 있고 구간별 P95는 서로 더하지 않는다.

매 시험에서 최신 점수와 이전 최고점, 포털 결과 120건, 중복 요청 24건, 최신·최고점 두 기준의 학기 정산 CSV와 제출물 ZIP, 로그아웃 60건을 확인했다. 30명의 점수는 올랐고 30명은 내려갔다. 자동 재시도는 없었다.

### 같은 조건으로 다시 측정하기

[기관용 시험 환경](python-institution-install.md)을 준비하고 각 설치본의 SHA-256을 확인한다. 두 설치본은 서로 다른 폴더에 둔다. 아래 개발용 시험은 설치형 평가판의 원본을 임시 환경에 풀어 실행한다. 저장소 루트에서 `QA`는 pytest가 있는 Python 3.12 경로, `IMAGE`는 다이제스트로 지정한 승인된 로컬 채점기, `OLD`와 `NEW`는 R9.5와 R9.6 원본 파일 경로다.

```sh
set -eu
umask 077
out=$(mktemp -d)
run_python_trial() {
  AUTOGRADE_CAPACITY_TIMING=1 PYTHONPATH="$PWD/src" "$QA" -m pytest -qs --tb=short \
    tests/isolated/test_python_institution_install.py::test_python_institution_from_clean_archive \
    --rehearse-institution-install --isolated-grading-image "$IMAGE" --institution-class-size 60 \
    --candidate-archive "$1" --candidate-sha256 "$2" > "$3" 2>&1
}
run_python_trial "$OLD" f3ecc5c45898ac5c4c5d27186bcb2d833fb9315e21c034c04b5eb253c3c20ab1 "$out/before.log"
run_python_trial "$NEW" 3960c8b748e68e2ce7b8109e6fca9387bcca057996e04f165c40ebc10b3700d8 "$out/after.log"
python3.12 -IB scripts/compare_python_trials.py --before "$out/before.log" \
  --after "$out/after.log" --output "$out/timing.html"
echo "$out/timing.html"
```

원시 로그는 시험 담당자만 접근할 수 있게 한다. 비교 도구는 지정한 두 설치본의 성공 기록만 사용하고, 확인한 집계 수치만 오프라인 HTML에 넣는다. 운영 요청 로그를 입력하지 않는다.

### 서로 다른 오류를 낸 학생 20명의 수정과 재제출

수업 중 오류가 섞일 때도 이전 결과를 보존하는지 별도로 확인했다. 첫 제출은 정답 4명, 부분 통과 4명, 문법 오류·실행 오류·비공개 입력에서만 실패·출력 제한·시간 제한·오답이 각각 2명이다. 다음 제출에서는 전원이 100점을 받았다. 같은 입력을 반복한 요청 8건은 기존 접수로 연결됐다. 학생 20명의 첫 제출 피드백과 코드 해시, 다른 학생 결과의 접근 거절, 교수자 명단과 정산 자료의 제출 20명·미제출 3명을 확인했다. 시험 종료 후 해당 채점기 인스턴스에 남은 컨테이너는 0개였다. 60명 기관 설치 시험과는 별개의 시험이다.

Next.js 프로덕션 빌드가 있는 저장소에서 임시 HTTPS 시험용 Nginx와 채점 이미지를 준비한 후 실행한다.

```sh
PYTHONPATH="$PWD/src" "$QA" -m pytest -qs tests/isolated/test_python_mixed_class.py \
  --isolated-grading-image "$IMAGE" --classroom-nginx native --classroom-next web \
  --classroom-http-server uvicorn-asgi --classroom-size 20 --classroom-workers 4
```

### 채점 작업자 강제 종료 후 복구

접수 직후 작업자가 중단되면 다시 시작할 때 저장한 접수 기록으로 채점을 이어간다. 첫 입력 컨테이너 또는 이후 입력 컨테이너가 실행되는 동안 중단되면 교수자가 마감 후 Chrome에서 해당 접수를 한 번만 재시도했다. 세 경우 모두 두 번째 재시작에서 중복 채점 없이 결과가 한 번만 공개됐다. 최신 100점과 이전 최고 60점을 확인했다. 실행 중단 시험에서는 남은 컨테이너가 0개였고 수업 보관 후에는 중단된 실행을 포함한 작업 폴더 3개도 모두 사라졌다.

```sh
PYTHONPATH="$PWD/src" "$QA" -m pytest -qs tests/isolated/test_python_recovery.py \
  --python-editor-browser chrome --isolated-grading-image "$IMAGE"
```

## R9.2 채점 대기와 결과 공개

2026년 12월 16일 Apple Silicon Mac 한 대에서 임시 HTTPS 서버, Nginx, Next.js 프로덕션 빌드, Python 3.12와 Linux arm64 채점기를 사용했다. 실제 계정이나 운영 데이터는 사용하지 않았다.

**마감 전후**. 첫 답안 60점 후 수정한 답안을 서버에 제출했다. 대기와 실행 단계에서만 시험용으로 진행을 지연했다. 별도 Chrome 세션의 학생 화면에는 접수번호와 시각이 유지됐고, 마감 뒤에는 마감 전에 접수한 사실이 표시됐다. 이번 점수는 미확정에서 100점으로 바뀌고 이전 최고점은 60점을 유지했다. 교수자 화면은 보던 명단을 유지한 채 건수를 갱신했다. 교수자가 미완료 목록을 연 뒤 결과를 반영하자 명단에서 사라졌고 결과 공개 필터에서는 최신 답안이 보였다. 양쪽 화면의 가로 넘침을 360px와 1280px에서 확인했다.

**동시 제출**. 작업자 수에 따른 차이를 보려고 같은 PC에서 합성 학생 40명의 두 차례 제출을 구성마다 한 번씩 시험했다. 마지막 시험에서만 교수자 화면을 함께 열었다. 시험마다 접수 80건, 공개 결과 80건, 이전 최고점 40명, 중복 요청 16건, 마감 뒤 같은 요청 복구와 새 요청 거절, 미제출 3명을 포함한 CSV와 ZIP을 확인했다. 아래 시각은 각각의 95백분위이며 단위는 초다.

| 작업자 | 구간 | HTTPS 접수 | 접수 → 실행 시작 | 접수 → 결과 공개 | 마감 후 공개 |
| --- | --- | ---: | ---: | ---: | ---: |
| 4개 | 첫 제출 | 0.365 | 33.547 | 37.200 | 0건 |
| 4개 | 재제출 | 0.427 | 33.301 | 36.803 | 16건 |
| 8개 | 첫 제출 | 0.396 | 20.669 | 25.666 | 0건 |
| 8개 | 재제출 | 0.361 | 20.073 | 24.798 | 4건 |
| 4개와 교수자 화면 | 첫 제출 | 0.447 | 34.819 | 38.541 | 0건 |
| 4개와 교수자 화면 | 재제출 | 0.411 | 33.868 | 37.475 | 16건 |

최종 시험에서 전경 탭의 자동 조회 19건은 명단, 점수, 테스트별 이력을 전송하지 않았다. 최종 집계와 20행 첫 페이지를 같은 방식으로 JSON 직렬화해 비교하면 각각 403바이트와 17,320바이트다. HTTP 헤더와 압축을 포함한 회선 사용량은 측정하지 않았다.

시험 PC에서 8개 작업자를 사용했을 때 대기는 줄었고 채점 실행 자체의 재제출 p95는 3.713초에서 5.094초로 늘었다. 이 수치는 운영 성능 보장이 아니다. 기관 서버 기본값은 그대로 두었다. 배포 전에는 학교 서버의 CPU, 메모리 여유와 강의용 과제의 실행 제한을 검토하고 다른 작업이 없는 환경에서 반복 측정한다. 시험용 HTTPS 프로세스의 복구 확인 주기는 0.2초다.

### 재현 절차

아래 1절에서 환경을 준비한다. 먼저 브라우저를 열지 않고 작업자 수만 바꿔 순서대로 시험한다. 이어서 브라우저 두 세션과 별도 40명 시험을 진행한다. `--classroom-workers`는 이 일회용 시험의 설정만 변경한다. 실제 배포 설정에서 읽은 작업자 수와 서버에서 실행한 작업자 수가 다른 경우 검사를 중단한다.

```sh
for workers in 4 8; do
  AUTOGRADE_CAPACITY_TIMING=1 python -m pytest -q -s \
    tests/isolated/test_python_case_review.py::test_resolved_cohort_includes_every_published_student_once \
    --isolated-grading-image "$IMAGE" --classroom-nginx native --classroom-next web \
    --classroom-http-server uvicorn-asgi --classroom-size 40 --classroom-concurrent-login \
    --classroom-workers "$workers" || break
done
shots="$(mktemp -d)"
AUTOGRADE_CASE_REVIEW_PREVIEW="$shots" python -m pytest -q -s \
  tests/isolated/test_python_live_receipt.py tests/isolated/test_python_case_review.py \
  --isolated-grading-image "$IMAGE" --classroom-nginx native --classroom-next web \
  --classroom-http-server uvicorn-asgi --classroom-size 40 --classroom-concurrent-login \
  --classroom-workers 4 --python-editor-browser chrome
```

다시 시험하면 접수번호·시각·대기 건수와 이미지 검사값이 달라진다. [시연 자료 제작](python-release-rehearsal.md#r92-마감-직전의-재제출)에 앞서 다른 수업의 기록이나 개인 정보가 없는지 검토한다.

## R9.1 재제출 비교와 마감 직전 정산

2026년 12월 16일 Apple Silicon Mac의 로컬 HTTPS에서 합성 학생으로 두 가지 시험을 진행했다. 아래 1절에 따라 환경을 준비하고 웹을 빌드한 뒤 실행한다. 실제 실습실 네트워크를 통한 측정은 별도다.

```sh
python3.12 -m pytest -q -s tests/isolated/test_python_case_review.py \
  --isolated-grading-image "$IMAGE" --classroom-nginx native --classroom-next web \
  --classroom-http-server uvicorn-asgi --classroom-size 40 --classroom-concurrent-login \
  --python-editor-browser chrome
```

**수업 중 확인**. 모의 학생 3명 중 테스트 3을 고친 학생과 두 번 연속 틀린 학생, 다시 틀린 학생을 각각 1명씩 만들었다. 점수가 같은 두 학생도 다른 그룹에서 각자의 최신 코드로 연결됐다. Chrome의 Next.js 명단과 서버가 직접 그린 화면에서 필터·뒤로 가기·갱신·수업 설명을 확인했다. 테스트가 5개인 과제에서 50번 필터를 열었을 때 다른 테스트의 설명이나 학생 명단이 표시되지 않았다.

**마감 직전**. 다른 합성 수업에서 40명이 동시에 로그인해 60점에서 100점으로 재제출했다. 고유 접수 80건, 공개 결과 80건, 이전 최고점 40명과 중복 요청 16건을 대조했다. 비교 목록을 13명 단위 4페이지로 나눠 확인했다. 미제출 학생 3명은 전체 CSV와 ZIP의 수강 명단에 남았다. 자동 재시도는 없었다.

| 구간 | 접수 p95 | 접수부터 작업 시작까지 p95 | 접수부터 결과 공개까지 p95 |
| --- | ---: | ---: | ---: |
| 첫 제출 | 0.389초 | 34.707초 | 38.591초 |
| 재제출 | 0.350초 | 34.025초 | 37.621초 |

재제출은 모두 마감 24초 이상 전에 접수됐고 그중 16건이 마감 뒤에 채점됐다. 마감 뒤에도 기존 요청을 재확인해 원래 접수 결과를 받았다. 새로운 제출은 거절됐다. 이 시험은 같은 장비에서 설치 갱신 시험과 시간이 겹쳤다. 실제 수업 전에는 다른 작업이 없는 전용 서버에서 채점 대기 시간과 작업자 수를 다시 측정한다.

## 1. 시험 환경 준비

Python 3.12, Git, Node.js 26.x 또는 24.15.0 이상인 24.x, npm, 로컬 Linux 컨테이너를 실행할 수 있는 Docker가 필요하다. Mac에서는 Docker Desktop이 저장소와 임시 폴더를 읽을 수 있어야 한다. [격리 채점 이미지 준비](../operations/isolated-instructor-authoring.md#이미지-준비와-설정)에 따라 Python 3.12용 `fixed-stdio` 이미지를 미리 준비한다. 아래 `IMAGE`는 시연 준비가 끝난 Mac의 예다. 다른 컴퓨터에서는 해당 장비에서 승인한 전체 `저장소@sha256:다이제스트`를 지정한다.

```sh
python3.12 -m venv .venv-acceptance
. .venv-acceptance/bin/activate
python -m pip install -e '.[dev,server,discovery]'
python -m pip check
(cd web && npm ci --include=dev && npm run build)
IMAGE="$(cat build/python-class-demo/image.txt)"
docker image inspect "$IMAGE" --format '{{json .RepoDigests}}'
```

## 2. Mac에서 HTTPS 수업 시험

아래 Nginx 이미지를 미리 준비한다. 시험 중 자동으로 내려받지 않는다. `APP`은 압축을 푼 [Mac IDE](../operations/autograde-macos-app.md) 앱 번들의 실제 경로로 맞춘다.

```sh
NGINX='nginx@sha256:51047bea59fed88fbd1f52565d2f5fabcb82d311cf6c9e507a10ce74bb3bc3f0'
APP='build/python-class-demo/0.5.34/Autograde IDE.app'
docker image inspect "$NGINX" --format '{{json .RepoDigests}}'
python -m pytest -q -s -ra tests/isolated/test_python_https_classroom.py \
  --isolated-grading-image "$IMAGE" --classroom-nginx "$NGINX" \
  --classroom-http-server uvicorn-asgi \
  --classroom-size 40 --classroom-concurrent-login --mac-ide-app "$APP"
```

시험이 임시 인증서와 로컬 포트로 Nginx, Next.js, 웹과 API를 연결한다. 설치 도구가 생성한 Python 전용 수업 CSV와 서버 의존성을 검사한다. 선택한 HTTP 서버로 웹과 API를 각각 실행한다. 시스템 신뢰 저장소와 기존 서버 설정은 변경하지 않는다.

비교하려면 같은 컴퓨터에서 시험을 종료한 뒤 `--classroom-http-server builtin-pilot`으로 다시 실행한다. 이 옵션을 생략하면 기존 내장 서버를 사용한다. `Python class HTTPS`의 `http_server`가 의도한 값인지 확인한다. 소스 버전·채점 이미지·동시 로그인 설정·좌석 수를 동일하게 맞추고 두 부하 시험은 동시에 실행하지 않는다.

- 포털과 API 준비 상태, 관리자 MFA 등록·로그아웃, 교수자 수업 권한, 긴 한글 문제 저장과 허용 크기를 넘긴 요청의 거부를 확인한다. 이 시험에서 의도한 초과 요청은 HTTP 413이어야 한다.
- 잘못된 CSRF 값이나 다른 출처의 업로드는 HTTP 403으로 거부하고 초안 버전은 유지한다. 같은 출처의 약 700 KB 학생용 ZIP은 업로드 후 원본과 같은 바이트로 다시 받아야 한다.
- 로그인하지 않은 요청은 실시간 교실에 접근할 수 없다. 교수자에게는 첫 현황을 바로 표시하고, 연결 중 수업 권한을 회수하면 학생 명단이 없는 접근 종료 이벤트를 보낸 뒤 스트림을 닫는다. 권한 회수는 이 시험에서 만든 임시 계정에만 적용한다.
- `--classroom-concurrent-login`을 사용하면 학생들이 함께 로그인해 각자 수령 코드를 발급하고 각자의 IDE 세션으로 예제 파일을 받는다. `setup_seconds_per_student`는 로그인 화면 요청부터 학생용 파일 확인까지의 시간이다. 옵션을 빼면 로그인부터 다운로드까지만 한 명씩 진행하므로 제출 시점의 부하와 구분할 수 있다.
- `Python class HTTPS`에서 첫 제출 60점, 재제출 100점, 이전 최고점 60점을 대조한다. 제출자 40명 기준으로 고유 영수증과 결과는 각각 80건이어야 한다. 마감 뒤 같은 요청은 기존 영수증을 돌려주고 새 제출은 거부해야 한다. 전체 CSV와 ZIP에서는 별도 합성 학생 세 명이 미제출로 남아야 한다.
- `first`와 `resubmission`의 HTTPS 접수, 접수부터 채점 시작, 접수부터 공개까지의 p95와 최댓값을 기관 기준과 비교한다. 마감 전 접수 후 마감 뒤에 공개된 건과 재시도 수도 기록한다.
- `result_read_retries`는 **이미 접수된 제출의 조회**를 다시 시도한 횟수다. HTTP 429와 업로드 혼잡 재시도는 별도 집계한다. 모든 점수가 확인됐어도 재시도 횟수가 있으면 프록시와 서버의 지연을 확인한다.
- `TLS listeners`는 종료 직전 웹과 API 각각의 처리 완료 수, 대기·거부 수, 느린 요청과 시간 초과 수를 출력한다. 학생 계정과 요청 본문은 기록하지 않는다. 클라이언트의 연결 시간 초과는 서버에 도달하지 않았을 수도 있으므로 서버의 `timeouts`가 0이어도 클라이언트의 실패를 누락하지 않는다. 정상 종료 후에는 두 서버의 실행 중·대기 중 요청이 없어야 한다.
- `TLS Mac IDE`에서 앱 내장 클라이언트로 과제 수령, 로컬 실행 중 서버 요청 없음, 오류 위치 안내, 강의자료 재사용과 재제출 점수를 확인한다. 필수 항목이 `SKIPPED`이면 해당 항목은 미검증으로 기록한다.

**Ubuntu에서 서버만 점검할 때**는 일반 사용자의 PATH에 Nginx 실행 파일이 있어야 한다. 1단계를 준비하고 Mac IDE 시험을 제외한 나머지 시험을 실행한다. 기존 Nginx 서비스의 재시작이나 `sudo`는 필요 없다.

```sh
python -m pytest -q -s -ra tests/isolated/test_python_https_classroom.py \
  -k 'not mac_ide' --isolated-grading-image "$IMAGE" \
  --classroom-http-server uvicorn-asgi \
  --classroom-nginx native --classroom-size 40 --classroom-concurrent-login
```

### 같은 공인 IP에서 학생 포털 처음 열기

Chrome과 Playwright를 준비한다. 이 시험에서는 같은 컴퓨터에서 쿠키와 캐시가 독립된 브라우저 컨텍스트를 좌석 수만큼 연다. 수업 시험과 동시에 실행하지 않는다. 시험용 HTTPS 주소만 허용하고 실제 학생 계정은 사용하지 않는다.

```sh
python -m pip install playwright
python -m pytest -q -s -ra tests/isolated/test_python_student_browser_load.py \
  --isolated-grading-image "$IMAGE" --classroom-nginx "$NGINX" \
  --classroom-http-server uvicorn-asgi --classroom-size 40 \
  --python-editor-browser chrome
```

첫 단계는 **학번 입력란이 실제로 보일 때**까지 기다린다. 다음 단계는 동시에 로그인해 각자 본인 학번과 실습 목록 영역, 동의 대화상자를 확인한다. 두 단계 모두 전원이 성공하고 HTTP 오류와 브라우저 실행 오류가 없어야 한다. 로그의 `document`와 `verified`는 시험 진행을 기록한 수치다. 응답 수에는 합산하지 않는다. 정적 파일 개수는 웹 빌드마다 달라질 수 있다.

동시 접속 시험에서는 Chrome 시험 프로세스에만 임시 로컬 프록시를 지정한다. 시험용 HTTPS 주소 하나만 직접 연결하고, 그 밖의 웹 요청은 전달하지 않고 403으로 응답한다. 다른 프로토콜로 같은 주소에 접속했을 때 시험용 차단 응답을 받는지 먼저 검증한다. 학교 네트워크와 운영 프록시 설정은 변경하지 않는다. 응답 유실을 재현하는 단일 화면 시험에서는 지정한 요청을 Playwright로 직접 중단한다.

### 과제 공지부터 학기 정산까지

위에서 준비한 Next.js 빌드, Chrome, Playwright와 채점 이미지로 실행한다. 로컬 Nginx를 쓸 때는 `NGINX=native`를 지정한다. 캡처 폴더가 필요 없으면 `AUTOGRADE_HANDOFF_PREVIEW` 설정을 생략한다.

```sh
AUTOGRADE_HANDOFF_PREVIEW="$(mktemp -d)" python -m pytest -q \
  tests/isolated/test_python_assignment_handoff.py \
  --isolated-grading-image "$IMAGE" --python-editor-browser chrome \
  --classroom-nginx "$NGINX" --classroom-next web --classroom-http-server uvicorn-asgi
```

- 별도 브라우저 프로필에서 교수자가 분반·과제 링크를 복사하고 합성 학생이 로그인한다. 시스템 클립보드는 건드리지 않고 허용과 거부를 모의한다. 복사가 거부되면 공지 문구나 URL이 선택되어야 한다.
- Next.js와 Python 단독 포털 모두에서 학생이 동의 결정을 미루고 수령 코드를 직접 발급한다. IDE와 같은 API를 통해 해당 과제만 수락하고 학생용 파일을 내려받아 두 번 제출한다. 이 시험은 IDE 창을 실행하지 않는다.
- Next.js의 첫 점수는 60점이다. 공개 예제의 31분 힌트와 비공개 항목의 40분·41분 비교 힌트를 확인한다. 재제출하면 이번 점수는 100점, 이전 최고점은 60점이다.
- 분반 전체 ZIP의 CSV를 별도 다운로드한 CSV와 대조한다. 제출자 한 명의 수정본과 미제출자 두 명의 빈 점수를 확인하고, Next.js 경유 시험에서는 실제 교수자 브라우저의 ZIP 다운로드도 검사한다.

## 3. Mac 공용 좌석 교대 시험

별도의 임시 수업과 로컬 HTTP를 사용한다. 두 합성 학생이 번갈아 새 수령 코드로 접속한다.

```sh
python scripts/check_macos_shared_rotation.py --app "$APP" --image "$IMAGE"
```

종료 코드와 마지막 JSON에서 중복 실행·같은 세션의 계정 전환 차단, 학생별 최신 저장본 복원, 실행기 강제 종료 후 다음 시작 시 정리, 클라이언트 강제 종료 후 정리, 외부 내보내기 파일 보존을 확인한다. 도중에 실패하면 활성 세션과 잠금 여부를 확인하기 전에는 남은 임시 좌석을 삭제하지 않는다.

시험 기록에는 소스 커밋, 앱 버전, 이미지 다이제스트, 장비 사양, 집계와 실패 단계만 남긴다. 임시 암호, MFA 키·복구 코드, 수령 코드, 쿠키, 답안과 ZIP은 공유하지 않는다. 두 시험은 내장 모듈을 사용한다. 실제 GUI 조작과 교내 LAN의 연결 품질, 기관 인증서, 실물 공용 PC 교대는 [기관 인수 절차](../operations/product-roadmap.md)에 따라 현장에서 따로 확인한다.

## 4. 2026-12-15 개발 장비 측정

Apple Silicon Mac 한 대에서 Docker Desktop의 Nginx, 임시 인증서, Next.js, SQLite와 Python 3.12 격리 채점기를 사용했다. 아래 값은 개발 중인 코드로 점검한 합성 수업 기록이다. 학교망의 보장 성능으로 사용하지 않는다.

| 시험 | HTTPS 접수 p95 | 접수부터 공개까지 p95 | 마감 이후 공개 |
|---|---:|---:|---:|
| 1차 첫 제출 | 0.972초 | 40.612초 | 0건 |
| 1차 재제출 | 0.990초 | 40.879초 | 20건 |
| 2차 첫 제출 | 0.982초 | 40.620초 | 0건 |
| 2차 재제출 | 1.059초 | 41.442초 | 20건 |

위 두 번은 40명의 로그인·수령·다운로드를 **순차** 처리한 후 40건을 **동시에** 제출했다. 수업마다 80개의 고유 접수증과 결과를 확인했고, 최초 60점과 최신 100점, 이전 최고점 60점이 모든 학생에서 일치했다. 각 시험에서 마감 전 16회의 재전송과 마감 후 1회의 같은 요청은 중복을 만들지 않았다. 마감 뒤 새 제출과 다른 학생의 결과 조회는 거부됐다. API 혼잡·요청 제한에 따른 재시도는 없었다. CSV와 ZIP의 성적표가 동일했고, 제출자 40명과 미제출자 3명을 대조했다.

초기 점검에서 일부 재제출이 503으로 실패했다. 수업 API에 처리 중 32건 외에 최대 32건을 3초까지 순서대로 대기시키고, 한 제출의 순차 DB 작업만 연결을 공유하도록 바꾼 뒤 위 결과를 얻었다. 대기 자체가 접수를 보장하지 않으므로 학생에게 **접수증 확인**을 안내한다. 앞선 두 차례 로그인 화면 조회 중 발생한 20초 시간 초과는 별도 45석 점검과 두 번의 재시험에서 재현되지 않았다. 원인은 미확정이며 기관 인수 시험에서 로그인 단계 지연도 확인한다.

### 40명 동시 로그인부터 정산까지

첫 동시 로그인에서 8명이 503을 받아 웹 서버에도 같은 크기의 별도 대기열을 적용했다. 또한 로그인·수령 코드 발급·기기 인증·목록·파일 수령 각각의 요청 안에서만 SQLite 연결을 재사용했다. 학생별 인증과 수강 권한은 계속 검사한다. 대기열 적용 후 가장 오래 걸린 학생의 파일 수령 시간은 21.32초였으며, 연결 재사용 적용 후 별도 점검에서는 4.05초였다.

이어 `--classroom-concurrent-login`을 켠 전체 시험에서 40명 모두 로그인부터 파일 확인까지 4.151초 이내에 끝냈다. 웹과 API의 429 재시도, API 혼잡 재시도 모두 0건이었다. 첫 제출과 재제출 각 40건의 접수 p95는 1.011초와 1.014초, 접수부터 결과 공개까지의 p95는 40.466초와 41.163초였다. 재제출 20건이 마감 후 공개됐고 80개 접수증, 80개 결과, 40명의 이전 최고점 및 분반 정산을 확인했다.

### 내장 서버와 Uvicorn으로 같은 수업 시험

2026년 12월 15일 Mac M1 Ultra에서 새로 빌드한 Next.js 16.4.6과 Node.js 26.13.0, Docker Desktop의 로컬 Nginx, Python 3.12 전용 이미지, 채점 작업자 4개를 사용했다. HTTP 서버를 변경하며 개발 중인 코드를 반복 시험한 값이다. 실행 순서와 개발 장비의 다른 작업이 달라 두 서버의 성능 우열이나 기관 납품 성능을 판정하는 기준으로 삼지 않는다.

내장 서버로 처음 시도할 때 기기 인증 토큰 응답을 20초 안에 받지 못해 한 차례 수업 시험이 실패했다. 요청이 지연된 위치는 아직 확정되지 않았다. 같은 실행의 한글 초안 시험과 Mac 내장 클라이언트 시험은 통과했다. 아래에는 성적 정산까지 완료한 실행만 기록한다.

| HTTP 서버 | 수령 완료 최대 | 접수 p95 · 첫 제출 / 재제출 | 접수부터 공개 p95 · 첫 제출 / 재제출 | 웹 429 후 재시도 | 마감 뒤 공개한 재제출 |
|---|---:|---:|---:|---:|---:|
| 내장 서버 재시험 | 4.205초 | 1.105초 / 1.001초 | 40.852초 / 40.208초 | 4회 | 19건 |
| Uvicorn 1차 | 4.936초 | 1.215초 / 1.142초 | 41.166초 / 40.843초 | 0회 | 20건 |
| Uvicorn 2차 | 4.286초 | 1.061초 / 1.043초 | 40.894초 / 40.691초 | 3회 | 19건 |
| Uvicorn 3차 · 처리 현황 집계 추가 | 4.381초 | 1.110초 / 1.112초 | 41.081초 / 41.020초 | 3회 | 20건 |

3차 시험의 40명 수업에서 API 요청 420건과 웹 요청 143건이 완료됐다. 웹과 API 모두 서버의 대기열 초과 거부와 시간 초과는 없었다. API에서 처리 시간이 2초 이상인 요청은 1건이었다. 이 값은 Python 서버의 처리 현황이다. 웹 클라이언트가 받은 HTTP 429 응답 3건은 별도로 집계했다.

각 수업에서 동시 로그인한 40명이 모두 제출 후 재제출했다. 고유한 접수증 80건과 결과 80건, 학생별 이전 최고점 60점과 재제출 점수 100점, 별도 미제출 3명, 정산 CSV와 ZIP의 일치를 확인했다. 재제출은 마감 전에 모두 접수했다. 각 실행마다 16회의 마감 전 재전송과 1회의 마감 뒤 재전송에서 기존 접수증을 돌려받았다. 마감 이후 새 제출은 차단됐다.

같은 시험의 Mac IDE 0.5.29 내장 클라이언트로 과제 수령, 연습 중 API 요청 0건, 오류 위치 안내, 자료 다운로드와 재사용, 60점에서 100점으로 재제출을 확인했다. 교수자 MFA, CSRF 거부, 실시간 교실 접속 중 권한 회수, 700,221바이트 학생용 ZIP의 동일 출처 업로드와 원본 대조도 양쪽 서버에서 확인했다. ASGI 설정을 선택한 기관은 설치 도구가 만든 CSV의 선택 결과, 실제 서버 재시작 및 복구, 교내 프록시와 실습실 장비에서의 동시 접속을 별도로 확인한다.

### 프록시 변경 후 설치본 재시험

위 비교 시험 이후 같은 IP에서 화면 파일과 로그인을 함께 요청하는 문제를 추가로 확인했다. 초기 설정에서는 HTML을 40명 모두 받았지만 정적 파일 요청 440건 중 370건이 429로 거절됐다. 시간 안에 학번 입력란까지 표시된 학생은 1명이었다. [Nginx 요청 한도 분리](../operations/asgi-portal.md), 로그인·홈·동의 조회 중 요청 단위 SQLite 연결 재사용, 학생 포털 조회 재시도를 적용했다. 로그인 제출과 동의 변경은 자동 재전송하지 않는다.

최종 시험은 별도 Python 3.12.7 가상환경에 빌드한 서버 wheel과 `[server]` 의존성을 설치하고, Next.js 운영 빌드와 Uvicorn을 사용했다. 실제 학생과 운영 서버에는 접속하지 않았다. 아래 두 시험은 독립적으로 실행했다.

| 구간 | 확인 결과 |
| --- | --- |
| Chrome에서 새로 열기 | 40명 모두 입력란 표시, 정적 파일 440건 모두 성공. 전체 12.646초 |
| 동시에 로그인 | 40명 모두 본인 홈·동의 화면 확인. 전체 3.414초. 로그인·홈·동의 각각 40회 성공 |
| 동시 수령부터 파일 확인 | 40명, 최대 4.334초. 웹·API의 429 재시도 및 API 혼잡 재시도 0회 |
| 첫 제출 / 재제출 | 접수 p95 1.189초 / 1.108초. 접수부터 결과 공개 p95 40.834초 / 40.745초 |
| 점수·정산 | 40명 모두 60점 → 100점, 이전 최고점 60점. 고유 접수증과 결과 각 80건. 미제출 3명과 CSV·ZIP 대조 |
| 마감 처리 | 마감 전 접수한 재제출 20건이 마감 뒤 공개됨. 재전송 17회에 기존 접수증 반환, 마감 뒤 새 제출 거절 |

브라우저의 전체 시간은 Mac 한 대에서 마지막 학생까지 해당 단계가 끝난 시각으로 측정했다. 수업 제출 시험에서 Python 웹 143건 중 2건의 처리 시간이 2초 이상이었다. API 420건에서는 2초 이상이 없었다. 두 서버 모두 대기열 거부와 본문 읽기 시간 초과는 0건이었다. [설치 후 재시작](../operations/deployment-installers.md) 시험에서 같은 wheel로 각 HTTP 서버를 두 번씩 기동·종료했고 서버 선택이 다를 때 시작을 거절하는 것을 확인했다. 기관망의 용량과 장애 복구는 별도 장비에서 재검증한다.

### 복원 보강판과 결과 조회 단절

같은 날 복원 검사를 보강한 서버 wheel로 시험하다가 재제출 40건이 모두 공개된 뒤 학생별 결과를 읽는 HTTPS 요청 한 건이 20초 안에 응답을 받지 못했다. 해당 실행은 실패로 기록했다. 수업 전체를 같은 조건에서 반복한 다음 시험은 통과했다. 지연 지점은 확정되지 않았다. 기관 인수에서는 실제 실습실과 Ubuntu의 Nginx에서 조회 응답 시간, 프록시 연결 지연, 서버 대기열을 함께 확인한다.

시연 도구의 결과 조회 복구를 추가하고 [응답 유실 시험](python-recovery.md#보관한-분반과-수업-중인-분반을-함께-복원하기)을 진행했다. 첫 결과 응답을 버렸을 때 원래 제출 1회와 같은 접수번호의 결과 조회 2회를 확인했다. 별도 최종 40명 시험에서 첫 제출·재제출의 고유 접수증과 결과는 각 80건이었다. 재제출 접수 p95는 1.217초, 접수 후 점수 공개 p95는 40.751초였다. 결과 조회 재시도는 0회였다. 마감 전 접수한 재제출 20건이 마감 뒤에 공개됐고 40명 모두 이전 최고점 60점과 이번 점수 100점이 일치했다.

### 0.5.34 공개 예제와 학기 정산

2026년 12월 15일 Mac 한 대에서 로컬 Nginx, Next.js, Uvicorn ASGI, SQLite와 Docker 채점기를 연결했다. 합성 학생 40명이 동시에 로그인하고 각자 같은 과제를 두 번 제출했다. 학생별 준비 시간의 95백분위는 4.364초였다. 아래 시간은 이 장비의 측정값이다.

| 단계 | HTTPS 접수 p95 | 접수부터 결과 공개 p95 | 점수 | 결과 수 |
| --- | ---: | ---: | ---: | ---: |
| 첫 제출 | 1.092초 | 45.049초 | 60점 | 40 |
| 재제출 | 1.281초 | 42.616초 | 100점 | 40 |

고유 접수번호 80건과 결과 80건을 확인했다. 40명 전원의 이전 최고점은 60점이었다. 마감 전에 접수한 재제출 20건은 마감 뒤에 정상 공개됐다. 마감 뒤 동일 요청은 기존 접수번호를 받았고 새 제출은 거부됐다. 학기 정산 CSV와 전체 제출물 ZIP에서는 제출자 40명의 기록과 원본, 미제출자 3명의 상태를 대조했다. 웹과 API의 대기열 거부와 시간 초과는 0건이다. 실제 교내망과 별도 채점 서버에서도 같은 조건으로 다시 측정한다.

아래 Mac 화면 시험에서 첫 제출과 재제출 직전에 **이 컴퓨터에서 연습 실행 → 공개 예제 3**을 확인한다. 입력 31, 예상 출력 500이 표시되고 실행 버튼을 눌러야 결과가 나타난다. 첫 답안은 0으로 불일치, 수정 답안은 500으로 일치한다. 입력을 41로 직접 바꾸면 기존 예상 출력과 판정이 사라진다. 교수자 전용 테스트 두 건은 선택 목록에 없어야 한다.

### Mac IDE 0.5.33 실습 화면 검증

아래 시험은 임시 수업과 합성 학생을 사용한다. Mac 데스크톱에서 사용자 확인 창을 포함한 수령·편집·제출·종료 흐름을 점검한다. 이 시험의 HTTP 연결은 같은 컴퓨터 안에서만 이뤄진다. 교내 HTTPS 접속 여부는 2절에서 확인한다.

준비한 가상환경에 Playwright가 있어야 한다. `APP`은 검토한 Mac 앱, `IMAGE`는 로컬에 준비된 격리 채점 이미지다. Playwright는 새로 띄운 시험용 Electron 창에만 연결한다. 별도 브라우저 설치는 필요 없다.

```sh
python -m pytest -q -ra tests/isolated/test_python_mac_desktop.py \
  --mac-ide-gui --mac-ide-app "$APP" --isolated-grading-image "$IMAGE"
```

1. 앱의 서명 무결성을 확인하고 새 임시 폴더가 비어 있는지 검사한다. 시험 전용 실행기가 해당 작업 폴더만 신뢰하도록 확인 창을 조작한다.
2. 수령 코드를 학습 홈에 넣어 과제를 받고 `main.py`의 자동 열기와 구문 강조를 확인한다. 답안은 시스템 클립보드를 사용하지 않고 편집기에 붙여넣는다.
3. 첫 제출과 재제출에서 서로 다른 접수번호를 확인한다. 첫 점수는 60점이고 재제출 후에는 이번 점수 100점과 이전 최고점 60점이 함께 보여야 한다.
4. **공용 실습 종료 · 저장 확인 → 실습 종료 → Quit**을 선택한다. 앱이 종료되고 실행기가 세션을 삭제해야 통과한다. 시험 전용 디버깅 포트는 매 실행마다 임시로 열고 앱과 함께 닫는다.

테스트 옵션은 기관 배포용 실행기에 포함하지 않는다. 학생은 시연 시 자신이 신뢰할 수 있는 폴더인지 직접 확인한다.

### 0.5.32 설치본과 Mac 학생 화면

2026년 12월 15일 Mac 한 대에서 합성 수업으로 확인했다. 290개 파일을 대조한 설치용 원본에서 빌드한 Next.js, 설치한 Python wheel, Uvicorn, Nginx 1.31.10, 임시 HTTPS 인증서와 격리 채점 이미지를 사용했다. 학생 계정과 결과는 수업별로 새로 만들었다.

| 구간 | 확인 결과 |
| --- | --- |
| 같은 IP에서 새 Chrome 세션 40개 열기 | 40개 모두 성공했다. 마지막 세션까지 첫 화면 13.602초, 수업 로그인과 홈·동의 확인 3.871초였다. |
| 첫 제출 40건 | 모두 60점이었다. 접수 p95는 1.159초, 접수부터 결과 공개까지 p95는 40.770초였다. |
| 재제출 40건 | 모두 100점이었다. 이전 최고 60점을 40건 확인했다. 접수 p95는 1.110초, 공개까지 p95는 40.509초였다. |
| 마감과 재전송 | 마감 전에 접수한 19건은 마감 후에 공개됐다. 재전송 16회에서 원래 접수증을 확인했다. 마감 뒤 새 제출은 거절했다. |
| 학기 정산 | 고유 접수 80건과 결과 80건이 일치했다. CSV와 전체 제출물 ZIP에서 제출자 40명의 점수와 코드, 미제출자 3명의 상태를 확인했다. |

이 제출 시험에서 API 420건, 웹 143건 중 처리 시간이 2초 이상인 요청은 웹 5건이었다. 양쪽의 대기열 거절과 본문 읽기 시간 초과는 0건이었다. 설치 시험에는 교수자 MFA 및 접근 철회, 한국어 설명 2만 자 수정, ZIP 원본 대조, 내장 클라이언트의 HTTPS 수령·재제출과 강의자료 재사용을 포함했다.

Mac 앱 화면은 별도 로컬 시연 수업으로 확인했다. 임시 프로필에서 이번 수업의 빈 작업 영역만 신뢰하고, 시연 탭에서 받은 코드로 연결했다. 자동으로 열린 과제에서 `main.py`를 편집하고 31분을 입력해 0원에서 500원으로 바뀌는 것을 확인했다. 채점 대기 중 현재 점수는 미공개였고 이전 최고는 60점이었다. 두 번째 공개 후 학생과 교수자 화면 모두 이번 100점과 이전 최고 60점이었다. 작업본 v2가 저장된 뒤 공용 실습을 끝내고 임시 프로필·폴더와 모의 수업이 제거된 것을 확인했다.

같은 설치본으로 Docker Desktop에서 실행한 Nginx를 경유해 별도 수업을 시험했다. 40명의 첫 제출과 재제출에서 고유 접수와 결과가 80건씩 일치했다. 접수 p95는 각각 1.018초와 1.045초, 접수부터 공개까지 p95는 40.514초와 40.969초였다. 마감 전 재제출한 20건은 마감 뒤에 공개됐다. 웹 2건과 API 1건이 2초 이상 걸렸고 대기열 거절과 본문 읽기 시간 초과는 0건이었다. 두 시험의 학생 수를 합산하지 않는다. 할당된 채점 작업자 수와 장비가 다른 환경에서는 결과 공개 시간을 다시 측정해야 한다.

### 0.5.31 설치본과 로컬 Nginx 시험

2026년 12월 15일 Apple Silicon Mac에서 소스 묶음 290개 파일로 Next.js를 다시 빌드했다. 독립 가상환경의 서버 wheel, Uvicorn, Mac에서 실행한 Nginx 1.31.10, 임시 HTTPS 인증서, Docker의 Python 채점 이미지로 시험했다. 실습실 PC와 기관 네트워크의 용량을 측정한 결과로 사용하지 않는다.

| 구간 | 확인 결과 |
| --- | --- |
| 브라우저 | Chrome 40개 세션 최초 화면 13.685초, 동시 로그인 3.547초. 40명 모두 본인 홈과 동의 화면 확인 |
| 별도 합성 수업 | 40명 동시 수령 및 파일 확인 최대 4.553초. 첫 제출과 재제출의 접수 p95는 1.097초, 1.573초 |
| 채점 | 접수부터 결과 공개 p95는 42.551초, 43.090초. 접수증 80개에 결과 80개, 40명 모두 최신 100점과 이전 최고 60점 |
| 마감과 정산 | 마감 전에 접수된 재제출 20건은 마감 뒤 공개됐다. 마감 뒤 신규 접수는 거절됐다. 전체 학생 CSV와 ZIP의 점수, 제출자 40명의 원본 및 미제출자 3명 대조 |
| 모니터링 | 수업 부하 시험 중 웹 143건 중 8건이 2초 이상 걸렸다. API 420건은 모두 2초 미만, 서버의 대기열 거절과 본문 읽기 시간 초과는 모두 0건 |

이전 Docker Desktop 프록시 시험 도중 수락한 과제 목록 요청 1건이 20초 안에 응답을 받지 못했다. 원인은 확정되지 않았다. 현재 IDE와 시연 클라이언트는 과제 목록을 읽는 중 연결이 끊기면 한 번 더 조회한다. 이 Mac용 Nginx 시험에서는 재조회가 발생하지 않았다. 별도 시험에서 복원 직후 첫 과제 목록과 첫 결과 응답을 버려 각각 재조회되는 동안 코드 사용과 답안 제출이 한 번씩만 발생하는지 확인했다.

같은 설치본으로 Docker Desktop의 Nginx를 경유해 40명 동시 수령부터 재제출까지 다시 실행했다. 고유 접수증 80개, 결과 80개와 이전 최고점 40개가 일치했다. 첫 제출과 재제출의 접수 p95는 각각 1.144초와 1.158초, 접수부터 공개까지 p95는 40.605초와 40.407초였다. 과제 목록과 결과의 재조회, 대기열 거절, 본문 읽기 시간 초과는 0건이었다. 2초 이상 걸린 요청은 API 2건, 웹 1건이었다. 이 시험에서 재현되지 않은 이전의 지연 원인은 여전히 조사 대상이다.

### Mac 내장 클라이언트와 좌석 교대

Mac 0.5.28 내장 클라이언트에서 HTTPS 수령, 연습 중 API 요청 0건, 오류 위치 안내, 60점에서 100점으로 재제출, 자료 최초 다운로드와 재사용을 확인했다. 별도 좌석 교대 시험은 합성 학생 두 명의 총 네 번 접속, 각자의 두 번째 서버 저장본 복원, 중복 실행 및 다른 계정으로의 전환 차단, 비정상 종료 뒤 정리와 내보낸 파일 보존을 확인했다.

## 5. 2026-12-16 격리 채점 대기와 60명 동시 실습 검증

Apple Silicon Mac 한 대에서 Python 3.12.7, SQLite, Docker Desktop, 채점 작업자 4개로 합성 수업을 실행했다. 아래 두 시험은 부하와 경로가 다르다. 60명 시험에서는 학생 웹과 IDE의 요청을 HTTPS로 재현했다. 실제 실습실 PC 60대의 브라우저 렌더링이나 학교망 성능은 현장에서 확인해야 한다.

### 실행기 변경 전후 비교

같은 Python 실습에 25명이 동시에 제출하는 로컬 HTTP 시험을 변경 전후 각 세 차례 실행했다. **동시 요청 시작부터 25명 모두의 결과 공개까지** 걸린 시간이다.

| 실행기 | 1회 | 2회 | 3회 | 중앙값 |
| --- | ---: | ---: | ---: | ---: |
| 변경 전 | 30.035초 | 30.389초 | 30.350초 | 30.350초 |
| 변경 후 | 27.326초 | 27.188초 | 27.324초 | 27.324초 |

중앙값이 3.026초 줄었다. 출력 스트림이 닫히면 프로세스 종료 여부를 즉시 다시 확인하고 남은 제한 시간 안에서만 기다린다. 출력 종료만으로 성공을 판정하지 않는다. 채점 규칙과 격리 단위는 동일하며 매회 175개 컨테이너의 생성·실행·제거를 확인했다. 실행기 변경 전후 모두 채점 규칙의 SHA-256은 `8ab6cbb477fc6fd9257f1e2411be28d89dc8834b8ddc8405aa310458714b1a14`였다.

### HTTPS 동시 수령과 두 번의 제출

Mac에서 직접 실행한 Nginx, 임시 인증서, Next.js 운영 빌드와 Uvicorn을 사용했다. 로그인 화면 요청부터 학생별 파일 확인까지 p95는 6.357초였다. 단계별 p95는 각 구간에서 95%의 요청이 그 시간 안에 끝났다는 뜻이다. 각 구간을 따로 계산하므로 서로 더하지 않는다.

| 구간 | 첫 제출 p95 | 재제출 p95 |
| --- | ---: | ---: |
| HTTPS 요청부터 접수 응답까지 | 1.722초 | 1.716초 |
| 서버 접수부터 채점 시작까지 | 51.562초 | 50.949초 |
| 채점 시작부터 결과 생성까지 | 3.827초 | 3.778초 |
| 결과 생성부터 공개까지 | 0.018초 | 0.032초 |
| 서버 접수부터 공개까지 | 55.174초 | 54.664초 |

- 고유 접수증 120개와 결과 120개가 일치했다. 60명 모두 첫 점수 60점, 재제출 100점, 이전 최고점 60점이었다. 분반 정산 CSV와 전체 ZIP에서 제출자 60명의 파일과 미제출자 3명의 빈 점수를 확인했다.
- 마감 전 접수된 재제출 중 36건이 마감 후 공개됐다. 마감 후 새 제출은 거절됐고, 기존 요청 재전송은 기존 접수증을 돌려줬다.
- 웹 203건 중 24건이 2초 이상 걸렸다. API 628건은 모두 2초 미만이었다. 웹과 API 모두 대기열 거절과 본문 읽기 시간 초과는 0건이었다.
- 학생에게 접수증을 먼저 확인하도록 안내한다. 이 시험에서 결과가 늦어진 주된 구간은 작업자 배정을 기다리는 시간이었다. [운영 화면](../operations/institution-operations.md)의 지표는 접수부터 채점 완료까지이며 수동 공개 대기 시간을 제외한다.

### 재현

1절의 환경과 로컬 Nginx 실행 파일을 준비한다. 측정 로그는 `OCI_TIMING`과 `CLASS_TIMING`으로 구분된다. 첫 명령은 각 비교 버전에서 같은 조건으로 실행한다. 두 번째 명령에서만 단계별 계측을 켠다.

```sh
python -m pytest -q -s tests/isolated/test_fixed_stdio_capacity.py -k python-workshop \
  --isolated-grading-image "$IMAGE"
AUTOGRADE_CAPACITY_TIMING=1 python -m pytest -q -s \
  tests/isolated/test_python_https_classroom.py::test_https_python_class_deadline_and_replays \
  --isolated-grading-image "$IMAGE" --classroom-nginx native --classroom-next web \
  --classroom-http-server uvicorn-asgi --classroom-size 60 --classroom-concurrent-login
```

## 6. 분반 링크와 학생 포털의 동시 수령

2026-12-16에 5절의 장비에서 웹 로그인과 SQLite 연결 준비를 수정한 뒤 [분반 링크의 코드 발급 요청](../operations/asgi-portal.md#분반-링크의-수령-코드-발급)을 수업 요청 한도로 분리했다. 같은 IP를 공유하는 합성 학생 60명이 동시에 시작했다. **분반 링크**는 `/courses/…`에서 시작하는 HTML 경로다. **학생 포털**은 Next.js가 사용하는 `/student/api/…`를 호출한다. 두 경로 모두 로그인과 코드 발급 후 실제 IDE API를 통해 각자 과제를 한 번 수락하고 파일을 한 번 받았다. 학생용 압축 파일 내용과 서버의 수락·다운로드 횟수를 확인했다.

| HTTPS 측정 구간 | 변경 전 p95 | 변경 후 p95 |
|---|---:|---:|
| 분반 링크 진입부터 파일 확인까지 | 6.249초 | 2.244초 |
| 분반 링크의 수령 코드 요청 | 2.772초 | 0.354초 |
| 학생 포털 첫 조회부터 파일 확인까지 | 7.255초 | 6.710초 |
| 학생 포털의 수령 코드 요청 | 0.092초 | 0.025초 |

표는 각 조건 한 차례의 관찰값이다. 브라우저 렌더링과 학생이 직접 입력하는 시간은 제외했다. 최종 두 경로 모두 429 재시도는 없었다. 학생 포털 로그인은 서버 전체 초당 8건 제한과 IP별 제한을 유지한다. 학생 60명 중 40명이 로그인 응답을 2초 이상 기다렸고 p95는 6.503초였다. 프록시 대기를 포함하는 이 시간과 Python 리스너에서만 측정한 처리 시간을 구분한다.

### 변경 중 발견한 문제와 재검증

- SQLite 연결 준비와 로그인 화면 생성을 조정한 직후, 같은 IP에서 분반 링크의 로그인과 발급 요청이 웹 한도에 함께 누적됐다. 제출까지 이어지는 시험에서 429를 19회 재시도했다. 로그인 제한은 유지하고 발급 경로만 옮겼다.
- 웹·API 전체 시험을 단독으로 다시 진행했다. 수령까지 p95 2.094초, 첫 제출과 재제출의 접수 응답은 0.498초와 0.617초, 접수부터 공개까지 55.556초와 55.280초였다. 웹 203건과 API 628건에서 리스너 처리 2초 이상, 대기열 거절, 본문 시간 초과는 모두 0건이었다. 웹·API의 429 재시도와 API 혼잡 재시도도 0건이었다. 접수 120건과 결과 120건, 마감 후 공개 36건, 이전 최고점 60건, 분반 전체 CSV·ZIP과 코드가 일치했다.
- 로그인 실패와 웹 화면 부하는 별도 시험이다. 한 Mac에서 채점 부하와 Chrome 60개 컨텍스트를 함께 실행했을 때 첫 화면에서 16개 컨텍스트가 시간 안에 세션 조회를 끝내지 못했다. 같은 HTTP 서버와 프록시를 사용한 브라우저 단독 시험은 60명이 모두 첫 화면과 본인 홈·동의 대화상자를 확인했다. 혼합 부하 실패 원인은 확정하지 않았다. 현장 시험에서는 브라우저와 서버를 다른 장비에 배치한다.
- 이후 첫 세션 조회가 응답 헤더를 주지 않을 때 기존 20초 안에서 GET 한 번을 더 허용했다. Chrome 375px에서 첫 GET을 붙잡고 다음 GET으로 로그인 양식이 뜨는지 확인했다. 별도로 서버에 도달하지 못한 로그인과 서버에 도달해 쿠키만 남은 로그인에서 **로그인 상태 확인**이 각각 재입력과 본인 수업 홈으로 이어졌다. 로그인 POST는 학생이 누른 두 번뿐이었다.
- 최종 빌드의 브라우저 단독 재시험에서도 Playwright가 요청을 가로채는 조건에서는 60명 전원이 첫 화면 제한 시간 30초를 넘었다. 40명으로 줄이면 전원이 양식을 열었으나 최초 조회 한 건이 취소돼 무오류 기준을 통과하지 못했다. 같은 빌드에서 브라우저가 시험 주소로 바로 접속하도록 바꾸고 나머지는 위 로컬 프록시로 차단했다. 첫 측정에서 60명 모두 양식을 열기까지 2.216초, 동시 로그인 시작부터 마지막 학생의 홈과 동의 화면 확인까지 9.054초가 걸렸다. 정적 파일 660건, 세션 조회·로그인·홈·동의 조회 각 60건에서 HTTP 오류와 요청 취소가 없었다. 이 수치는 전체 그룹 완료 시간이다. 측정 방법이 달라졌으므로 서버 성능 개선율로 해석하지 않는다.

### 수령 문제만 빠르게 재현하기

1절의 준비를 끝내고 로컬 Nginx를 사용할 때 저장소 최상위에서 실행한다. 첫 명령은 수령 후 종료하므로 학생 답안을 채점하지 않는다. 두 번째 명령은 앞선 시험이 끝난 다음 실행한다. 응답 유실 시험에는 Playwright와 Chrome이 필요하다.

```sh
python -m pytest -q -s tests/isolated/test_python_startup_capacity.py \
  --isolated-grading-image "$IMAGE" --classroom-nginx native --classroom-next web \
  --classroom-http-server uvicorn-asgi --classroom-size 60
python -m pytest -q -s tests/isolated/test_python_student_browser_load.py \
  --isolated-grading-image "$IMAGE" --classroom-nginx native --classroom-next web \
  --classroom-http-server uvicorn-asgi --classroom-size 60 --python-editor-browser chrome
```

`CLASS_STARTUP`은 단계별 초 단위 p95와 최댓값, 2초 이상 걸린 요청 수, 429 재시도 횟수를 출력한다. 수령 도중 한 번이라도 429가 발생하면 이 시험은 실패한다. 학번·토큰·코드·요청 본문은 이 집계에 포함하지 않는다.

### 채점 중 다른 학생들이 한꺼번에 접속할 때

아래 시험은 임시 분반 한 곳에 두 그룹을 만든다. `--classroom-size`는 그룹당 인원이다. 첫 그룹이 과제를 받고 각자 다른 코드를 한 번씩 제출한다. 서버에 실행 중인 채점 작업이 나타나면 두 번째 그룹의 Chrome 세션을 시작한다. 새로 들어온 학생이 각자 자신의 학번과 공개된 과제명, 동의 화면을 볼 수 있어야 한다. 첫 그룹은 각자 본인의 제출 ID, 코드 해시, 채점 결과와 60점을 대조한다. 첫 그룹의 재제출과 CSV·ZIP은 앞의 학기 정산 시험에서 별도로 다룬다.

```sh
python -m pytest -q -s tests/isolated/test_python_student_browser_load.py::test_next_class_arrives_during_python_grading \
  --isolated-grading-image "$IMAGE" --classroom-nginx native --classroom-next web \
  --classroom-http-server uvicorn-asgi --classroom-size 60 --python-editor-browser chrome \
  --classroom-concurrent-login
```

2026년 12월 16일 위 조건으로 한 번 실행했다. 채점을 시작한 뒤 다른 60명 모두 로그인 양식을 열기까지 2.782초, 로그인 시작부터 마지막 학생의 홈·학번·실습명·동의 화면 확인까지 9.454초가 걸렸다. 브라우저에서 HTTP 오류나 요청 취소는 없었다. 첫 그룹의 제출 60건은 모두 코드와 점수가 맞았다. HTTPS 접수 응답 p95는 0.597초, 접수부터 결과 공개까지 p95는 58.405초였다. 새 그룹은 채점이 시작된 뒤 들어왔으므로 120명이 동시에 답안을 제출한 시험으로 해석할 수 없다. 같은 Mac의 합성 시험으로, 실제 교실에서는 실습실 PC와 채점 서버를 분리해 재검증한다.
