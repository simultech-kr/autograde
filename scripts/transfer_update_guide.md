# Python 기관 평가판 R10.49.39에서 R10.49.40으로

기존 기관용 설치본의 수업을 유지하며 **과제 관리 → 이전 과제 가져오기 → 다른 수업에서 가져오기**를 추가합니다. 같은 판의 표준판 또는 Google 연동판만 지원합니다. SQLite 스키마 28과 웹·Nginx 설정을 유지합니다. 이번 전환으로 수강생·점수·과제 파일을 초기화하지 않습니다. 운영 환경에서 사용하기 전에 별도 시험 설치에서 전환과 복구를 점검하세요.

Git 파일럿, R10.49.38 이전 설치본, 직접 변경한 설치 원본은 이 절차에서 제외합니다. 전환 중 실패 시 이전 프로그램을 복구합니다. 완료 후 자동 하향은 지원하지 않습니다.

## 1. 기존 판 확인

기관이 별도로 받은 ZIP의 SHA-256을 확인하고 설치 경로 밖의 빈 폴더에 압축을 풉니다. 설치 소유자 계정의 Bash로 그 폴더에서 작업합니다. 가상환경은 비활성화하고 모든 명령이 성공한 뒤에만 다음 단계로 넘어가세요. Python 3.12, SQLite 3.37 이상, 기존 설치와 같은 Node.js·npm, Python 의존성과 npm 빌드 캐시 또는 패키지 접근이 필요합니다. 시험 중 자동 재시작과 외부 쓰기 작업을 중지하세요.

```bash
umask 077
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
read -r -p '기존 설치 폴더의 실제 절대 경로  ' root
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
df -h "$root" "${TMPDIR:-/tmp}"
python3.12 -ISB maintain.py --root "$root" upgrade-plan
python3.12 -ISB proxy-review.py --root "$root"
```

모두 OK이고 계획이 `upgrade-available`, `installed_version=R10.49.39`, `requested_version=R10.49.40`, `compatibility.reviewed_transition=transfer-r10.49.39-r10.49.40`인지 확인하세요. 현재 판, 버전, 릴리스 ID를 보관합니다. 이미 .40이고 `up-to-date`이면 2~3단계는 건너뜁니다. 프록시 검사는 생성 설정을 읽습니다. 실행 중인 Nginx에서 `/courses/{수업}/instructor/assignments/from-course`의 GET과 POST가 교수자 웹 서버로 전달되는지, 특히 `manual-review`이면 기관 설정을 직접 대조하세요.

## 2. 서비스 중지와 백업

모의 계정의 과제 제출 ID, 이번 점수와 이전 최고점, 코드·피드백과 저장 중인 임시본, 교수자 성적표와 학생에게 공개한 항목을 기록하세요. 채점이 끝나면 접수를 닫습니다. 수업 보관은 학생 정보를 파기하므로 사용하지 마세요. 현재 설치 원본, 설정, 인증서와 기관 인증 정보는 별도 보관합니다.

```bash
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running=false`를 확인한 뒤 설치 폴더와 분리된 보호 저장소에 백업합니다. 아래에서 출력한 백업 파일의 절대 경로와 SHA-256을 같은 터미널에 입력하세요.

```bash
read -r -p '새 백업 폴더의 절대 경로  ' dest
mkdir -m 700 -- "$dest" &&
  python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
"$root/.venv/bin/python" -IB -m autograde.operations_cli export-closure-history \
  --config "$root/pilot.csv" --output "$dest/closure-history.json"
read -r -p '백업 파일의 실제 절대 경로  ' archive
read -r -p '백업 SHA-256  ' digest
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$archive" \
  --sha256 "$digest" --compare-data-root "$root/data"
```

`offline_checks_passed=true`, `restored=false`, `checks.submission_history_compared=true`, `checks.identity_history_compared=true`, `access_review_required=false`를 확인합니다. 백업 번호와 해시, 파기 이력을 별도로 보관하세요. 백업 이후 변경이 있으면 다시 백업하세요.

## 3. 전환과 보존 대조

```bash
python3.12 -ISB maintain.py --root "$root" upgrade \
  --backup "$archive" --backup-sha256 "$digest"
python3.12 -ISB maintain.py --root "$root" upgrade-plan
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$archive" \
  --sha256 "$digest" --compare-data-root "$root/data"
```

`status=upgraded`, `installed_version=R10.49.40`, `started=false`, `schema_verification.data_changed=false`를 확인합니다. 재검사에서 `up-to-date`, 복원 연습에서 같은 백업 번호와 2단계의 검사 결과를 확인하기 전에는 수업을 열지 마세요.

## 4. 제한 기동과 수업 확인

Google 클라이언트를 쓰는 기관에서는 먼저 `python3.12 -B "$app" check-google --profile "$profile"`로 로컬 설정을 확인합니다. 시험 장비에서만 접근할 수 있게 한 뒤 진행하세요.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

기동 상태와 내부·외부 연결을 확인하고 이전 기록을 대조하세요. 담당 교수자로 대상 모의 분반에서 다른 수업의 과제를 비공개 초안으로 가져옵니다. 원본 명단이나 점수는 옮겨지지 않아야 합니다. 새 분반에서 검증하고 공개한 뒤 모의 학생으로 제출·재제출합니다. 새 점수와 이전 최고점, 기존 분반의 학생별 이력과 공개 성적표가 일치하면 새 버전의 백업·복원 연습을 마치고 기관 절차에 따라 재개하세요.

## 전환 중단 시

응답이 끊어지면 먼저 갱신 프로세스 종료를 확인하세요. **미완료 전환 기록이 남아 있고 서버와 갱신 프로세스가 모두 멈췄을 때만** 아래 두 명령을 순서대로 실행합니다.

```bash
python3.12 -ISB maintain.py --root "$root" recover-upgrade
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`previous-restored`는 이전 프로그램 복구, `switch-completed`는 완료, `no-pending-upgrade`는 처리할 기록이 없음을 뜻합니다. 기존 데이터와 프로필을 삭제하거나 관리자를 초기화하지 마세요. 제출·성적·백업이 불일치하면 접수를 중지한 채 기관 담당자가 최신 기록과 별도 백업을 대조합니다.
