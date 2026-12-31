# Python 실습실의 20명 동시 제출 · Ubuntu 24.04 · R10.49.45

교수자는 **RESULTS.html**에서 과제 제출 후 대기시간을 확인합니다. 전산 담당자는 **START.html**에서 별도 실습실 시험 장비용 명령을 복사하고, 실제 좌석에서 확인한 항목을 기록합니다. 모의 수업 종료 시 임시 서버와 모의 계정이 삭제됩니다. 실수업에는 [기관 설치판과 백업 절차](python-quiz-restore.md)를 사용하세요.

## 교수자가 확인할 결과

비교할 때는 같은 서버 판에서 **채점 작업자 수**만 바꾸세요. 아래 시간은 모의 학생 20명 중 가장 오래 기다린 학생을 기준으로 합니다. 점수 조회에는 제출, 채점 대기, 실제 채점, 결과 공개와 조회 간격이 포함됩니다. 실제 교내망과 학생 브라우저의 표시 시간은 제외했습니다.

| 판 | 작업자 | 첫 접수 | 첫 점수 조회 | 재접수 | 재제출 점수 조회 | 두 회차 30초 목표 |
|---|---:|---:|---:|---:|---:|---|
| 표준판 | 4 | 1.759초 | 28.794초 | 1.518초 | 28.547초 | 충족 |
| Google 연동판 | 4 | 1.644초 | 31.665초 | 1.455초 | 31.501초 | 초과 |
| 표준판 | 8 | 2.459초 | 29.488초 | 2.149초 | 26.163초 | 충족 |
| Google 연동판 | 8 | 2.169초 | 32.201초 | 1.662초 | 28.685초 | 초과 |

**이 시험으로 30초 응답을 보장할 수 없습니다.** Google 연동판에서 첫 점수를 확인하기까지 작업자 4개에서 최대 31.665초, 8개에서 최대 32.201초가 걸렸습니다. 4개에서는 재제출도 목표 시간을 넘겼습니다. 표준판에서는 첫 제출은 4개 설정, 재제출은 8개 설정이 더 빨랐습니다. 각 조합은 한 번씩 측정했습니다. 작업자 수에 따른 경향은 서버 부하와 과제에 따라 바뀔 수 있습니다. Google 로그인이나 Classroom 요청은 보내지 않았으므로 사용자 인증 방식에 지연 원인을 돌릴 수 없습니다.

1. [표준판의 비교 화면](evidence/python-ubuntu-field-45/results-1280.png)에서 첫 제출과 재제출이 목표 시간에 들어오는지 봅니다. 접수와 점수 조회는 시점이 달라 학생이 제출을 반복할 필요가 없습니다.
2. [Google 연동판의 30초 초과 사례](evidence/python-ubuntu-field-45/google-320.png)를 엽니다. 선택한 설정이 목표를 초과하면 같은 판의 다른 작업자 수에서 실제로 측정한 최장 시간과 함께 다음 조치를 안내합니다. 두 설정 모두 초과한 경우에는 서버 부하를 점검하거나 제출 시간을 나눠 다시 측정합니다.
3. 실제 실습실에서도 같은 시험을 진행합니다. **이 PC의 결과 확인**에서 첫 시험의 `report.json`을 열고 [다른 작업자 수와 비교](evidence/python-ubuntu-field-45/compare-1280.png)를 선택합니다. 같은 PC와 같은 서버 판에서 작업자 수만 바꿔 받은 파일을 사용하세요. 이전 버전, 다른 서버 판, 다른 CPU나 같은 설정의 기록은 비교에 섞지 않습니다.

## 현장 시험

저장소와 나란히 있는 `output/Autograde-Ubuntu-Field-R10.49.45`의 폴더 구성을 유지합니다. 정답과 비공개 자료가 들어 있어 **교수자와 담당자에게만** 전달합니다. 배포자 서명은 포함하지 않았습니다. 기관이 별도 경로로 받은 SHA-256과 일치하는지 확인하세요.

- **대상**은 Ubuntu 24.04 시험 PC 한 대입니다. 일반 담당자 계정에서 Python 3.12와 venv, Node.js 24.15 이상 24.x 또는 26.x 정식판, npm, Git, OpenSSL, Nginx, unzip, 로컬 Docker와 containerd 이미지 저장소를 준비합니다. 시험용 포트 18080~18082가 비어 있어야 합니다. 학생에게 Docker 권한을 주지 마세요.
- [시작 화면](evidence/python-ubuntu-field-45/start-1280.png)에서 **표준판**으로 파일 확인부터 진행합니다. ZIP을 직접 실행하는 경우 터미널을 ZIP과 같은 경로에서 엽니다. 아래 명령은 지문이 다른 파일을 실행하지 않습니다.

```bash
echo '3fe85df605c0f68b5873d4c62bf7b4a6350fd7dbb8d6a6e9db0eb497fd47bf37 *Autograde-Ubuntu-Field-R10.49.45.zip' | sha256sum -c - &&
python3.12 -ISB Autograde-Ubuntu-Field-R10.49.45.zip --edition standard
```

- 파일 확인 후 START.html의 **모의 수업 실행**에서 작업자 수를 정하고, 처음 쓰는 장비라면 채점 이미지 등록을 선택합니다. 실행 명령을 같은 폴더에서 실행하세요. **모의 수업 통과**가 표시될 때까지 기다립니다. 채점 이미지는 Docker에 남고, 결과는 홈 폴더에 생성된 `autograde-test-45-…`에 남습니다.
- **장비 점검 통과**는 채점을 시작할 수 있다는 뜻입니다. 모의 수업 성공 여부와 응답시간 목표 충족 여부도 따로 확인하세요. `RESULT.html`은 이번 PC의 개별 결과이고 `RESULTS.html`은 개발팀의 측정 결과입니다.
- [두 좌석에서 직접 확인하기](evidence/python-ubuntu-field-45/field-1280.png)는 자동 시험과 분리되어 있습니다. 별도로 설치한 기관 평가판의 시험 분반과 모의 학생 A·B를 이용합니다. 표준판 10항목에 Google 연동판은 플러그인 권한 1항목이 추가됩니다. 자동 저장과 좌석 교대, 본인 저장본 복원, 60점에서 100점으로 재제출과 미제출 구분, 분반별 공개, 최신 사본 대조와 대체 서버에서의 실제 복원을 확인합니다. 운영 학생 계정이나 실제 수업 데이터는 사용하지 마세요.

## 시험 범위와 확인 자료

Ubuntu 24.04.5 LTS ARM64 가상 머신, 8 vCPU, 메모리 8 GiB, Python 3.12.3, Node.js 26.15.1, 게스트의 로컬 Docker를 사용했습니다. Apple Silicon 호스트는 다른 시험과 공유했습니다. 게스트에는 외부 네트워크와 호스트 Docker 소켓, 공유 폴더를 연결하지 않았습니다. 작업자 수별로 새 디스크를 사용해 표준판 다음에 Google 연동판을 설치했습니다. 네 회차에서 각각 20명씩 두 차례 웹으로 제출했습니다. 합계 160건을 접수하고 160건의 점수 조회를 확인했습니다. 동일 요청 재전송은 별도로 회차당 8건씩 시험했습니다.

- [모의 수업 기록](evidence/python-ubuntu-field-45/vm.json)과 [원본 네 건](../../scripts/distribution_inputs/classroom-4945)을 확인할 수 있습니다. 각 회차에서 10명 성적 상승과 10명 하락, 이전 최고점 20명, 코드 복원과 다른 학생 접근 거부, 피드백, 성적 내보내기와 로그아웃을 검사했습니다.
- [실행 파일 대조](evidence/python-ubuntu-field-45/handoff.json)에서 최초 시험 ZIP과 결과를 넣은 최종 ZIP의 실행 진입점 두 개, 두 CPU용 묶음, 오프라인 의존성과 CPU별 안내 파일이 모두 같았습니다. 서버 두 판의 지문은 기관 설치판과 같습니다.
- [결과 비교](evidence/python-ubuntu-field-45/results.json)와 [오프라인 화면](evidence/python-ubuntu-field-45/browser.json)은 Chrome에서 320px와 1280px로 시험했습니다. 저장한 점검표를 다시 열거나 다른 판의 파일을 거부하는 절차와 한 페이지 인쇄도 확인했습니다.
- [amd64 확인](evidence/python-ubuntu-field-45/amd64.json)은 에뮬레이션한 Ubuntu amd64 컨테이너에서 표준판과 Google 연동판의 실행 경로와 파일 검사 범위입니다. 실제 x86-64 장비의 동시 제출, 학생 IDE와 교내망 두 좌석, 실제 Google 계정 및 기관 승인 시험은 남습니다.

## 개발팀 재현

저장소 루트에서 테스트 의존성이 있는 Python 3.12와 Chrome을 사용합니다. `.44` ZIP은 고정된 의존성과 CPU별 채점기 원본에만 사용합니다. 서버는 `.45` 기관 설치판으로 교체하고, 수업 기록은 해당 서버에서 얻은 것만 허용합니다.

```bash
set -eu
umask 077
OUT="$(cd ../output && pwd -P)"
TEST=$(mktemp -d "$PWD/build/room45.XXXXXXXX")
ROOM=Autograde-Ubuntu-Field-R10.49.45
RUNS="$PWD/scripts/distribution_inputs/classroom-4945"
python3.12 -IB scripts/build_recovery_room.py \
  --source "$OUT/Autograde-Ubuntu-Field-R10.49.44/Autograde-Ubuntu-Field-R10.49.44.zip" \
  --server "$OUT/Autograde-Python-Institution-R10.49.45/server" \
  --output "$TEST/$ROOM" --records "$RUNS/workers4" --records "$RUNS/workers8"
diff -rq "$OUT/$ROOM" "$TEST/$ROOM"
python3.12 -IB tests/isolated/check_field_desk.py --folder "$TEST/$ROOM" --target 45 --screens "$TEST/desk"
python3.12 -IB tests/isolated/check_quiz_results.py "$TEST/$ROOM" "$TEST/results"
python3.12 -IB tests/isolated/check_draft_trial_link.py --folder "$TEST/$ROOM" --target 45 \
  --records "$RUNS/workers4" --eight "$RUNS/workers8" --screens "$TEST/compare"
```

별도 장비에서 새로 측정한 값은 관리자가 START.html에서 직접 확인합니다. 개발용 최초 시험을 다시 할 때는 두 `--records` 대신 `--bootstrap`과 새 출력 폴더를 지정합니다. [전용 VM 시험 도구](../../tests/isolated/classroom_vm)로 두 작업자 설정을 실행하면 같은 부팅에서 나온 한 쌍의 원본을 보존할 수 있습니다. 새 측정값을 기존 발행 기록과 섞지 마세요.
