# Autograde · Python 수업 기관 평가판 R10.49.25

교수자는 포털에서 편집기를 내려받아 비공개 채점 기준을 한 번에 추가하고, 학생은 공개 예제만 내려받아 연습합니다. 공식 점수는 서버에서 채점한 제출본을 기준으로 합니다.

**내부 검수용입니다.** 시험 서버와 합성 계정을 사용하세요. 설치 ZIP, 편집기와 교수자용 과제 ZIP에는 비공개 자료가 들어 있습니다. 학생과 화면을 공유하기 전에 교수자 창을 닫으세요.

| 상황 | 시작할 곳 |
|---|---|
| 시험 분반을 준비한 교수자 | 아래 교수자 확인 |
| 첫 설치 | 1단계의 신규 설치 안내 |
| 기관 설치 프로그램으로 R10.49.24 설치 | 1~4단계를 같은 Bash 창에서 진행 |
| Git 저장소에서 직접 실행하거나 Mac 시연본 사용 | 이 설치본으로 덮어쓰지 마세요. 시험 서버를 별도로 준비합니다. |

## 교수자 확인

개인 교수자 계정과 별도의 시험 학생 계정을 다른 브라우저 프로필로 여세요. 시험 분반에서 웹 Python 실습을 허용하고 서버의 채점 환경을 먼저 점검합니다.

1. **새 과제 또는 가져오기 → 오프라인에서 Python 과제 만들기 → 모의 채점 편집기 받기**에서 받은 파일을 데스크톱 Chrome으로 엽니다. 캠퍼스 자전거 과제를 선택합니다.
2. **3 채점 기준 → 여러 테스트 추가 → 예시 채우기**에서 51분과 71분을 개당 10점으로 추가합니다. **정답으로 예상 출력 만들기** 결과는 각각 1500과 2500입니다. 힌트에는 계산 방법을 쓰고 비공개 입력과 정답은 넣지 마세요.
3. 배점 안내를 총점 120점으로 수정하고 검토 후 추가합니다. **모의 채점 열기 → 세 코드 실행**에서 정답 120점, 예시 오답과 시작 코드 각각 0점을 확인합니다.
4. **교수자용 ZIP 받기**로 저장한 파일을 포털에서 가져옵니다. **저장 전 확인**에서 공개 3개와 비공개 4개, 총 120점을 대조하고 비공개 초안으로 등록합니다. 서버 검증과 학생 미리보기를 마치고 시험 분반에만 공개합니다.
5. 학생 창에서 연습 파일에 공개 예제 3개만 보이는지 확인합니다. 일부 구간을 틀린 코드와 수정한 코드를 차례로 제출하고, 다시 낮은 점수를 받았을 때 **최근 점수**와 **이전 최고점**이 구분되는지 확인합니다. 평가 항목을 펼쳐 실패한 기준의 힌트를 읽습니다.
6. 교수자 대시보드에서 같은 학생의 최근 점수, 이전 최고점과 제출 이력을 대조합니다. 학기 정산에서 점수 CSV와 제출 코드를 확인합니다.

기존 100점 예시 과제의 배점은 그대로 유지됩니다. 위에서 만든 120점 과제를 선택하세요.

## 1. 파일과 장비 확인

제공자를 확인하고 별도 경로로 받은 SHA-256과 설치 ZIP을 대조합니다. 기존 설치 밖의 새 폴더에 풀고 `prepare.py`, `SHA256SUMS`, `standard/`, `google/`가 함께 있는 폴더에서 설치 소유자 계정으로 실행하세요. **명령이 실패하거나 표시된 결과가 다르면 다음 단계로 넘어가지 마세요.**

```bash
umask 077
bundle="$(pwd -P)"
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
python3.12 -ISB -c 'import sqlite3, sys; print(sys.version, sqlite3.sqlite_version); sys.exit(sqlite3.sqlite_version_info < (3, 37))'
node --version
npm --version
git --version
docker version
```

모든 파일이 OK인지 확인합니다. Python 3.12, SQLite 3.37 이상, Node.js 안정판 24.15 이상 24.x 또는 26.x, Linux Docker 엔진을 사용합니다. 기관 인증서, 고정한 채점 이미지와 해당 판의 의존성을 준비하세요. 같은 장비의 설치 시험은 내부 포트 18080·18081·18082를 공유하므로 한 번에 하나씩 진행합니다.

**신규 설치**는 `standard/` 또는 `google/` 중 한 곳의 `Autograde-Institution-Python.tar.gz`를 새 폴더에 풀고 `Autograde-Institution-Python/START-HERE.md`를 따릅니다. 첫 분반은 `source/docs/operations/isolated-instructor-authoring.md`를 참고하세요. 설치 후 위 **교수자 확인**으로 돌아가세요. 아래 2~4단계는 기존 서버를 갱신할 때 사용합니다.

**검증 기록**인 `fresh-install.json`은 각 판의 신규 설치 시험에 한정됩니다. 기존 수업 보존은 갱신 후 별도로 확인합니다. Google 선택판은 클라이언트 라이브러리를 포함합니다. Google 로그인과 Classroom 권한은 기관별로 설정하고 전용 시험 계정으로 따로 확인하세요.

### 설치 또는 갱신 후 파일 대조

1. 별도로 받은 `Autograde-Compare-R10.49.25.zip`을 새 폴더에 풀고 `START.html`을 여세요. 이전 판의 검사 도구와 기준 자료를 섞지 마세요.
2. **설치판**과 **서버 장비**를 선택하세요. Google 로그인 사용 여부와 별개로 실제 설치한 패키지를 고릅니다. Mac은 Apple Silicon, Ubuntu 24.04는 x86-64 기준입니다.
3. 검사 도구의 SHA-256을 별도로 확인한 뒤 화면에 표시된 명령을 실행합니다. 설치 폴더는 `deployment.json`이 있는 실제 경로입니다. 검사 결과는 설치 폴더 밖에 저장하세요.
4. 결과 폴더의 `report.json`을 대조 화면에서 열어 확인합니다. 불일치하면 설치판과 장비, 변경·누락·추가 파일을 확인하고 다시 검사하세요. 점검이 끝날 때까지 실제 수업을 열지 마세요.
5. 일치 결과는 검사한 프로그램 파일에만 해당합니다. 수업 데이터 복원, Google 실제 인증, 외부망 접속, 사용 조건과 운영 승인은 별도 항목입니다.

## 2. R10.49.24 갱신 계획 확인

기존 `deployment.json`이 있는 폴더의 실제 절대 경로를 입력합니다. 심볼릭 링크는 사용할 수 없습니다. 첫 명령은 서버를 중지하거나 수업 데이터를 바꾸지 않습니다.

```bash
read -r -p '기존 설치 폴더의 절대 경로  ' root
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
python3.12 -ISB "$bundle/prepare.py" --root "$root"
```

현재 판과 **R10.49.24 · upgrade-available**을 확인합니다. 같은 판으로만 갱신합니다. `up-to-date`라면 전환을 반복하지 마세요. 설치를 인식하지 못하면 기존 프로그램과 데이터를 그대로 두세요. 다음 명령은 대상 프로그램을 아직 존재하지 않는 별도 경로에 풉니다.

```bash
prepared="$bundle/prepared"
python3.12 -ISB "$bundle/prepare.py" --root "$root" --prepare "$prepared"
new="$prepared/Autograde-Institution-Python/source"
tool="$new/scripts/deploy/deploy.py"
```

## 3. 중지와 백업 후 갱신

기존 분반의 명단과 이용 권한, 과제별 웹 실습 설정, 같은 학생의 제출 두 건과 점수, 피드백 확인 시각을 기록합니다. 신규 접수를 닫고 대기 중인 채점과 검증을 마친 뒤 자동 재시작과 데이터 쓰기 작업을 멈추세요. 설정과 인증 키를 보호하고 설치 폴더 밖에 소유자 전용 백업 폴더를 준비합니다. 백업에는 인증 정보가 포함되므로 암호화된 저장소에 보관하세요.

```bash
read -r -p '백업 폴더의 절대 경로  ' dest
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running=false`를 확인한 뒤 백업합니다.

```bash
python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

결과의 `result.archive`, `result.sha256`, `result.snapshot_id`를 백업 대장에 기록합니다. 백업 후 자료가 변경되면 새 백업부터 다시 진행하세요.

```bash
read -r -p '갱신 직전 백업 파일의 절대 경로  ' archive
read -r -p '백업 대장의 SHA-256  ' digest
python3.12 -B "$tool" upgrade --profile "$profile" --source-root "$new" \
  --backup "$archive" --backup-sha256 "$digest"
```

`status=upgraded`, `started=false`, `schema_verification`의 `verified=true`, `from_schema=28`, `to_schema=28`, `data_changed=false`를 확인합니다.

**전환이 중단된 경우** 서버를 중지한 채 준비한 새 설치본에서 `python3.12 -B "$tool" recover-upgrade --profile "$profile"`을 실행합니다. `previous-restored`는 기존 프로그램 복구, `switch-completed`는 새 프로그램 전환 완료, `no-pending-upgrade`는 미완료 기록이 없다는 뜻입니다. 서버는 자동으로 기동하지 않습니다. 2단계의 계획 확인 명령으로 실제 판을 다시 확인하세요. 완료된 갱신의 자동 롤백은 지원하지 않습니다. 데이터가 다르면 덮어쓰지 말고 중지한 사본을 보존하세요.

## 4. 기동, 수업 대조와 복원 예행연습

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

`internal`과 `https`가 모두 통과해야 합니다. 교수자 MFA로 로그인해 갱신 전에 기록한 수강 권한, 과제와 제출 이력, 점수, 피드백을 대조하세요. 별도 학생 PC로 접속해 위 **교수자 확인**을 진행합니다.

모든 쓰기 작업을 마치고 3단계의 **중지 → 상태 확인 → 백업**만 반복합니다. 이번에 새로 기록한 R10.49.25 백업과 해시를 사용합니다.

```bash
read -r -p '갱신 후 최신 백업 파일의 절대 경로  ' latest
read -r -p '이번 백업 대장의 SHA-256  ' latest_digest
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$latest" \
  --sha256 "$latest_digest" --compare-data-root "$root/data"
```

`offline_checks_passed`와 `checks.submission_history_compared`가 참인지 확인합니다. 예행연습은 기존 데이터를 교체하지 않습니다. `submission_history_mismatch`가 나오면 마지막 제출·채점·공개 이후의 백업을 확인하세요. 비교 옵션을 제거해 계속하지 마세요. 복원 절차는 설치본의 `source/docs/operations/institution-operations.md`에 있습니다. 검수를 마치고 시험 서버를 다시 열 때는 이 단계의 기동과 접속 점검을 반복하세요.
