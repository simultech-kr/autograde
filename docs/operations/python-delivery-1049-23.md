# Autograde · Python 수업 기관 평가판 R10.49.23

**내부 검수용입니다.** 운영망에서 분리한 장비와 합성 계정으로 시험하세요. 설치 파일과 교수자용 편집기에는 학생에게 공개하면 안 되는 자료가 있습니다. 아래 절차는 기관 배포 승인이나 실사용자 검증을 대신하지 않습니다.

| 담당자와 상황 | 시작할 곳 |
|---|---|
| 교수자 · 시험 분반이 이미 준비됨 | 아래 **교수자 확인** |
| 전산 담당자 · 처음 설치함 | **1. 파일과 장비 확인** 후 신규 설치 안내 |
| 전산 담당자 · 기관 설치 프로그램으로 R10.49.22를 설치함 | **1~4단계**를 같은 Bash 창에서 진행 |
| Git 저장소에서 직접 실행 중이거나 Mac 시연본을 사용함 | 이 갱신 도구를 적용하지 마세요. 기존 설치와 데이터를 유지하세요. |

## 교수자 확인

**기존 수업부터 확인하세요.** 분반의 **과제 관리 → Python 배포 점검**을 누릅니다. 검색 조건에 맞는 현재 페이지의 웹 등록 Python 공개본을 점검합니다. 다음 페이지가 있으면 이어서 확인하세요. 예약 과제도 포함합니다. 점검은 최초 배포 자료와 최신 설명을 읽으며 과제, 제출물, 점수, 공개 상태를 변경하지 않습니다.

- **검토 필요**가 표시되면 해당 과제의 설명, 시작 코드, 테스트와 힌트를 확인합니다. 노출이 확인된 과제는 새 접근을 중단하고 기존 제출 기록을 보존하세요. 수령·제출 이력이 있으면 과제를 보관하고 수정본을 새로 검증합니다. 기존에 전달된 파일은 회수되지 않습니다.
- **확인 불가**는 점검을 마치지 못한 상태입니다. 등록 파일과 원본을 대조하고 복구 후 다시 확인하세요.
- 미공개 초안은 편집 화면에서 확인합니다. 이전에 검증을 통과한 초안도 현재 기준으로 학생용 파일을 다시 확인해야 공개할 수 있습니다.

화면 공유를 끄고 테스트용 분반을 선택합니다. 이미 공개한 과제는 그대로 두고 **새 과제 만들기 → 덧셈 초안 만들기**에서 다음을 확인하세요.

1. **공개 범위 충돌을 재현합니다.** 두 번째 비공개 항목의 입력과 예상 출력을 잠시 첫 번째 공개 항목과 동일하게 바꿉니다. 마지막 줄바꿈까지 같게 하고 공개 여부는 그대로 둡니다. 두 항목의 번호와 공개 범위 경고를 확인하세요. 이대로 초안을 저장해도 검증과 공개가 차단되어야 합니다.
2. **연습 예제도 확인합니다.** 두 번째 항목도 공개로 바꾸되 첫 번째 항목만 제출 전 연습에 포함합니다. 같은 입력에 연습 제공 여부가 다르다는 경고를 확인합니다. 원래의 두 번째 항목으로 되돌리거나 새 덧셈 초안을 만드세요. 공백 하나만 바꿔 검사를 통과시키지 말고 다른 조건을 시험하도록 입력과 예상 출력을 함께 정합니다.
3. **정상 과제를 검증합니다.** 원본 덧셈 예제는 정답 100점, 검증용 오답 60점입니다. 시험 분반과 마감일을 확인하고 **학생에게 과제 공개**를 누릅니다. **브라우저 실습 설정**에서 연습 ZIP 배포와 웹 공식 제출을 허용합니다.
4. **재제출을 확인합니다.** 합성 학생으로 `x, y = map(int, input().split())` 다음 줄에 `print(abs(x + y))`를 작성해 공식 제출합니다. 이후 `print(x + y)`로 고쳐 재제출합니다. 교수자와 학생 화면에서 최신 100점, 이전 최고 60점과 두 코드 버전을 대조하세요.

**학생에게 ZIP을 직접 전달할 때**는 과제 관리의 **이전 과제 가져오기 → 오프라인에서 Python 과제 만들기 → 모의 채점 편집기 받기**를 사용합니다. 경량 편집기에서는 코드를 실행할 수 없습니다. 이전에 내려받은 편집기는 서버 갱신 후에도 그대로 남으므로 새로 받으세요.

1. Chrome에서 편집기를 열고 **모의 채점 열기 → 세 코드 실행 → 학생용 문제 확인**을 진행합니다. 문제 설명, 시작 코드, 평가 요소와 힌트에 정답이나 비공개 입력이 없는지 직접 확인한 뒤 검토란을 선택합니다.
2. 교수자용 ZIP은 포털 등록에만 사용하세요. **학생용 연습 ZIP 받기 → 배포 전 파일 확인**에서 전달할 파일을 고릅니다. 교수자용 ZIP은 경고가 뜨고, 현재 과제의 학생용 ZIP은 **학생용 파일 일치**와 과제명, 파일명이 표시되어야 합니다. 학생에게는 확인한 학생용 파일 한 개만 전달하세요.
3. 수정하면 다시 검토하고 두 파일을 새로 받습니다. 파일 대조는 편집기가 생성한 내용과의 일치 여부를 확인합니다. 표현을 바꾼 풀이까지 판별하지는 않습니다. 기존 ZIP의 공개 범위가 충돌하면 **비공개 초안**에서 수정한 후 다시 검증하세요. 다운로드한 파일은 로그아웃 후에도 기기에 남습니다.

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

**검증 기록**인 `fresh-install.json`은 판별 신규 설치 시험에 한정됩니다. 기존 수업 보존은 갱신 후 별도로 확인합니다. Google 선택판은 클라이언트 라이브러리를 포함합니다. Google 로그인과 Classroom 권한은 기관별로 설정하고 전용 시험 계정으로 따로 확인하세요.

## 2. R10.49.22 갱신 계획 확인

기존 `deployment.json`이 있는 폴더의 실제 절대 경로를 입력합니다. 심볼릭 링크는 사용할 수 없습니다. 첫 명령은 서버를 중지하거나 수업 데이터를 바꾸지 않습니다.

```bash
read -r -p '기존 설치 폴더의 절대 경로  ' root
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
python3.12 -ISB "$bundle/prepare.py" --root "$root"
```

현재 판과 **R10.49.22 · upgrade-available**을 확인합니다. 같은 판으로만 갱신합니다. `up-to-date`라면 전환을 반복하지 마세요. 설치를 인식하지 못하면 기존 프로그램과 데이터를 그대로 두세요. 다음 명령은 대상 프로그램을 아직 존재하지 않는 별도 경로에 풉니다.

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

모든 쓰기 작업을 마치고 3단계의 **중지 → 상태 확인 → 백업**만 반복합니다. 이번에 새로 기록한 R10.49.23 백업과 해시를 사용합니다.

```bash
read -r -p '갱신 후 최신 백업 파일의 절대 경로  ' latest
read -r -p '이번 백업 대장의 SHA-256  ' latest_digest
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$latest" \
  --sha256 "$latest_digest" --compare-data-root "$root/data"
```

`offline_checks_passed`와 `checks.submission_history_compared`가 참인지 확인합니다. 예행연습은 기존 데이터를 교체하지 않습니다. `submission_history_mismatch`가 나오면 마지막 제출·채점·공개 이후의 백업을 확인하세요. 비교 옵션을 제거해 계속하지 마세요. 복원 절차는 설치본의 `source/docs/operations/institution-operations.md`에 있습니다. 검수를 마치고 시험 서버를 다시 열 때는 이 단계의 기동과 접속 점검을 반복하세요.
