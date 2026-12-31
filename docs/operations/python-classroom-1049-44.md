# Python 수업 시연과 실습실 확인 · R10.49.44

새 시연은 [R10.49.45 교수자 안내와 학생 실습](python-streak-class-45.md)을 사용하세요. 아래 내용은 이전 버전 기록입니다.

> **신규 기관 설치는 [R10.49.45](python-quiz-restore.md)를 사용하세요.** 아래 .44 서버 설치와 시험 기록은 기존 평가 환경을 설명합니다. .44는 오래된 백업과 최신 데이터 사이에서 과제 초안·삭제·브라우저 실습 허용 변경을 놓칠 수 있습니다. [복원 전 대조 방법](python-quiz-recovery-operator.md)을 확인하세요. 교수자용 HTML과 Mac 시연 앱은 그대로 사용합니다.

교수자 미팅에는 **`Autograde-Python-Faculty-R10.49.44.html` 한 파일**을 준비합니다. 브라우저에서 인터넷이나 계정 없이 열 수 있습니다. 반복문 예제는 직접 조작할 수 있고, 출제부터 점수 비교까지는 실제 모의 수업을 캡처한 화면입니다. 새 답안을 입력해 채점할 때는 [Mac 1.13 실행 안내](python-mac-classroom-113.md)를 사용하세요.

자료는 개발용 저장소와 나란히 있는 `output` 폴더에 생성됩니다. 설치 파일과 시연 자료에는 교수자용 풀이가 포함됩니다. 수업 중에는 **수정 코드 보기**를 열기 전에 화면 공유를 멈추세요. 학생에게는 수강 안내 링크나 해당 과제의 학생용 파일만 전달합니다.

## 5분 시연 순서

| 시간 | 보여 줄 화면 | 교수자에게 설명할 내용 |
|---|---|---|
| 1분 | 예제 실행 | 70점 이상은 통과입니다. 세 번째 점수 69에서 현재 기록만 초기화됩니다. 한 단계씩 실행한 뒤 69를 70으로 바꾸면 전체 통과 5회와 최장 연속 3회가 모두 6회로 바뀝니다. |
| 1분 | 문제 선택 → 검증·공개 | 70점 기준의 최장 연속 통과를 선택합니다. 비공개로 저장한 뒤 정답 100점과 예시 오답 60점을 검증합니다. 교수자가 직접 공개할 때까지 학생에게 보이지 않습니다. |
| 1분 | 첫 제출 → 수정 힌트 | 통과한 횟수만 세면 공개 예제 3개 중 2개가 맞습니다. 연습은 점수에 반영되지 않습니다. 공식 제출 후 60점과 테스트 3·5의 힌트를 확인합니다. |
| 1분 | 재제출 → 코드 비교 | 연속 구간별 최댓값을 기억하도록 수정합니다. 학생은 최신 100점과 이전 최고 60점을 보고, 교수자는 두 제출의 코드와 40점 차이를 확인합니다. |
| 1분 | 20명 제출 결과 | 모의 학생 20명 전원이 점수를 보기까지 걸린 시간을 비교합니다. 실제 수업 전에 실습실 장비로 다시 확인합니다. |

![세 번째 69점에서 현재 기록 0과 최장 기록 2를 비교하는 장면](evidence/python-classroom-44/trace-third-69-1366-light.png)

좌우 방향키로 수업 화면을 넘기고 캡처를 눌러 확대합니다. Esc로 확대 창을 닫거나 열린 코드를 가립니다. 복사한 코드는 클립보드에 남습니다. [교수자 화면 검사](evidence/python-classroom-44/faculty.json)와 [과제의 조건과 예시](python-score-catalog.md)를 참고하세요.

## 기관 평가를 위한 준비

| 자료 | 담당자와 용도 |
|---|---|
| `Autograde-Python-Setup-R10.49.44.zip` | 전산 담당자가 별도 시험 서버를 새로 설치합니다. 표준판과 Google 연동판이 들어 있습니다. |
| `Autograde-Ubuntu-Field-R10.49.44.zip` | Ubuntu 24.04 시험 장비 한 대에서 임시 서버와 채점기를 실행해 부하를 측정합니다. 시험 후 서버가 종료됩니다. |
| [Mac 앱 1.13](python-mac-classroom-113.md) | 발표자 Mac과 Docker에서 교수자와 학생 A·B를 오가며 시연합니다. 종료하면 임시 분반이 삭제됩니다. |

1. 전산 담당자가 [원본 파일별 SHA-256](evidence/python-classroom-44/delivery.json)을 별도 경로로 확인합니다. Ubuntu에서는 `sha256sum 파일명`, Mac에서는 `shasum -a 256 파일명`을 사용합니다. 파일 일치 확인과 발행자 서명은 별도입니다.
2. **설치**할 때는 Setup ZIP 전체를 빈 폴더에 풀고 `START.html`에서 설치할 판을 선택합니다. 처음에는 표준판을 권합니다. Google 인증이나 Classroom을 쓸 경우 [기관별 설정](google-classroom.md)과 시험 계정을 따로 준비합니다. 설치 파일 준비 후 `installation/Autograde-Institution-Python/START-HERE.md`를 따라 새 시험 서버와 모의 분반을 만듭니다. 기존 서버를 덮어쓰는 갱신용 파일이 아닙니다.
3. **채점 환경 점검**은 기본 예제 정답 100점·오답 0점을 먼저 확인합니다. 이후 `Python-Class.html`에서 교수자 맞춤 과제의 첫 풀이와 수정 코드를 봅니다. 이 과제의 예시 오답은 일부 항목을 충족하므로 60점입니다.
4. **모의 수업**에는 별도의 Field ZIP을 사용합니다. 새 폴더에 전체를 풀어 `START.html`을 열고 수업 서버와 작업자 수를 선택합니다. 처음 쓰는 시험 장비에서는 채점 이미지 등록을 선택합니다. 자원 여유가 있는 별도 장비에서 4개를 먼저 시험하고 8개와 비교하세요. 설치한 채점 이미지는 시험 종료 뒤에도 남습니다.
5. **결과 대조**에서 방금 시험한 폴더의 `report.json`을 엽니다. 이 장비의 결과 화면은 `RESULT.html`입니다. 배포본의 `RESULTS.html`은 개발팀 측정치입니다. 다른 버전이나 판, 작업자 수가 섞이면 불러오기를 중단합니다. [두 조건 비교 예시](evidence/python-classroom-44/compare-320.png)를 참고하세요.
6. **두 좌석 점검**에는 Setup으로 준비한 시험 서버와 서로 다른 모의 학생 두 명이 필요합니다. 첫 수강 확인 후 두 번째 시험 계정도 등록하세요. 학생 A의 자동 저장·로그아웃·좌석 교대·복원·재제출을 확인하고 학생 B에게 A의 코드가 보이지 않는지 확인합니다. 성적 CSV에서 B의 해당 과제는 빈칸이어야 합니다. 두 학생 모두 제출하는 IDE 과제는 별도로 만듭니다. 시작 화면에서 현장 점검표를 JSON으로 저장하거나 인쇄합니다. 모의 수업 결과로 현장 확인을 대신할 수 없습니다.

## 동시 제출 시험 결과

Ubuntu 24.04.5 ARM64 가상 머신에 가상 CPU 8개와 메모리 8 GiB를 할당했습니다. 작업자 8개로 두 판을 각각 설치한 뒤 새로 부팅해 작업자 4개로 반복했습니다. 조건마다 20명이 처음 제출하고 한 번씩 재제출했습니다. 각 칸은 웹 제출 요청 시점부터 **가장 오래 기다린 학생**의 시간입니다.

| 서버 판 | 작업자 | 최초 접수 | 최초 점수 조회 | 재접수 | 수정 점수 조회 |
|---|---:|---:|---:|---:|---:|
| 표준 | 4 | 1.968초 | 28.992초 | 1.643초 | 28.673초 |
| 표준 | 8 | 2.268초 | 29.299초 | 2.134초 | 26.160초 |
| Google 연동 | 4 | 1.765초 | 28.788초 | 1.515초 | 28.540초 |
| Google 연동 | 8 | 1.951초 | 25.969초 | 1.847초 | 25.882초 |

전체 160건의 점수 조회를 확인했습니다. 조건별로 점수가 오른 10명과 내려간 10명의 이전 결과를 대조했고, 각각 8회 요청을 재전송해도 중복 접수가 발생하지 않았습니다. 모든 학생이 최신 코드를 복원했고 다른 학생의 결과와 코드를 여는 요청은 거절됐습니다.

각 조건을 한 번 측정했고 교내망 지연과 화면 표시 시간은 제외했습니다. 표준판 첫 제출은 작업자 8개에서 오히려 0.307초 늦었습니다. **4개로 시작하고 실제 수업 장비에서 반복 측정**하세요. 이 기록으로 모든 장비에서 30초 안에 결과를 보장할 수 없습니다.

[결과 화면](evidence/python-classroom-44/results-1280.png) · [ARM64 시험 기록](evidence/python-classroom-44/arm64.json) · [amd64 에뮬레이션](evidence/python-classroom-44/amd64.json) · [시험·배포 구성품 비교](evidence/python-classroom-44/media.json)

## 확인 범위와 남은 작업

서버 소스와 제작 도구가 필요한 개발팀은 [개발사 내부 복구 절차](python-quiz-recovery.md)를 따르세요. 설치 담당자와 교수자에게는 위 표의 자료만 전달합니다.

- [표준판](evidence/python-classroom-44/quiz-standard.json)과 [Google 연동판](evidence/python-classroom-44/quiz-google.json)의 설치 파일에서 Python 패키지를 꺼내 Mac의 Chrome과 Docker로 출제·채점했습니다. 초안 3개 가운데 1개만 공개했고, 힌트 두 개, 60점에서 100점으로 수정, 교수자 비교와 미제출 점수 빈칸을 확인했습니다. 20명 시험은 별도의 부하 시험입니다.
- [기관 설치 안내](evidence/python-classroom-44/install-ui.json), [결과 비교](evidence/python-classroom-44/performance-ui.json), [점검표 열기와 인쇄](evidence/python-classroom-44/desk.txt)까지 오프라인 Chrome으로 검사했습니다. ARM64와 amd64용 서버·실행기·의존성은 모의 수업 시험본과 동일합니다. 최종 ZIP은 안내·결과 화면과 검증 목록만 바뀌었습니다.
- 설치 ZIP의 `recovery/RECOVER.md`에 따라 [425개 입력을 복원](evidence/python-classroom-44/restore.json)하고 [두 판의 설치 파일을 원본과 동일하게 재생성](evidence/python-classroom-44/rebuild.json)했습니다. Next.js 9개 경로는 빌드했고 웹 생성물의 바이트 단위 일치 여부는 확인하지 않았습니다. [Git 비교 기록](evidence/python-classroom-44/head_guard.json)에서 확인한 `main`의 `2eae2a1`에는 입력 50개가 빠지고 155개가 달랐습니다. 이 평가판은 Git pull만으로 재현되지 않습니다.
- **외부 판매 전**에 실제 Ubuntu x86-64 장비의 채점과 교내망 두 좌석 교대, 도입 기관의 Google 계정과 권한, 백업 복원, 구성품 재배포 조건과 서명·공증을 확인해야 합니다. amd64는 에뮬레이션에서 압축 실행과 해제 후의 파일 검증만 마쳤습니다. 실운영 서버나 학교 네트워크는 변경하지 않았습니다.

## 개발팀의 재생성·검사 방법

현재 작업 폴더의 개발용 Python 3.12 환경과 기존 검증 자료를 사용합니다. 설치 파일을 다시 만들 때만 .41의 오프라인 의존성이 필요합니다. 기존 ZIP 전체와 두 CPU용 채점기의 지문을 먼저 대조하고, 서버 파일은 .44 두 판에서 가져옵니다. 실제 수업의 기록으로 개발팀 측정값을 바꾸지 마세요.

```sh
set -eu
umask 077
OUT="$(cd ../output && pwd -P)"
Q="$PWD/.cache/asgi-acceptance/bin/python"
TMP="$(mktemp -d "$PWD/build/quiz-44.XXXXXXXX")"
SRC="$OUT/Autograde-Python-Institution-R10.49.44"
OLD="$OUT/Autograde-Ubuntu-Field-R10.49.41/Autograde-Ubuntu-Field-R10.49.41.zip"
RUNS="$PWD/scripts/distribution_inputs/classroom-4944"
DEMO="Autograde-Python-Faculty-R10.49.44.html"
SETUP="Autograde-Python-Setup-R10.49.44.zip"
FIELD="Autograde-Ubuntu-Field-R10.49.44"
"$Q" -IB scripts/build_quiz_faculty.py "$TMP/$DEMO"
"$Q" -IB scripts/pack_quiz_classroom.py --server "$SRC" --output "$TMP/$SETUP"
"$Q" -IB scripts/build_quiz_room.py --source "$OLD" --server "$SRC/server" --output "$TMP/$FIELD" \
    --records "$RUNS/workers4" --records "$RUNS/workers8"
cmp "$OUT/$DEMO" "$TMP/$DEMO"
cmp "$OUT/$SETUP" "$TMP/$SETUP"
cmp "$OUT/$FIELD/$FIELD.zip" "$TMP/$FIELD/$FIELD.zip"
"$Q" -IB tests/isolated/check_quiz_faculty.py "$TMP/$DEMO" --sha256 "$(cut -d' ' -f1 "$OUT/$DEMO.sha256")" --screens "$TMP/faculty"
"$Q" -IB tests/isolated/check_quiz_results.py "$TMP/$FIELD" "$TMP/results"
"$Q" -IB tests/isolated/check_field_desk.py --target 44 --folder "$TMP/$FIELD" --screens "$TMP/desk"
"$Q" -IB tests/isolated/check_draft_trial_link.py --target 44 --folder "$TMP/$FIELD" \
    --records "$RUNS/workers4" --eight "$RUNS/workers8" --screens "$TMP/pair"
```

[회귀 검사](evidence/python-classroom-44/regression.txt)는 시연 화면, 설치·복구 도구, 두 CPU용 묶음과 이전 버전 보존을 포함합니다. 운영 환경이나 지원하지 않는 장비를 검증한 것으로 해석하지 마세요.
