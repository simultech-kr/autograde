# Python 기관 평가판 R10.49.40에서 R10.49.41로

교수자가 수업 개요에서 활성화 코드의 발급·입력 대기 명단을 열 수 있습니다. 학생은 Python 실습 창에서 서버 자동 저장을 선택할 수 있습니다. 기존 수업, 제출 기록, 성적과 서버 임시본을 유지하고 SQLite 스키마 28을 사용합니다. 새 Nginx 설정이나 DB 초기화는 필요하지 않습니다.

기존 R10.49.40의 표준판 또는 Google 연동판에서 **같은 판**으로만 갱신합니다. Git 파일럿이나 직접 변경한 설치 원본에는 적용하지 마세요. 중단된 전환은 복구할 수 있습니다. 전환 완료 후 자동으로 이전 버전으로 내릴 수 없습니다. 기관 적용에 앞서 별도의 시험 설치에서 갱신과 복구를 연습하세요.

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

내부 파일 검사에서 모두 OK이고 계획이 `upgrade-available`, `installed_version=R10.49.40`, `requested_version=R10.49.41`, `compatibility.reviewed_transition=autosave-r10.49.40-r10.49.41`인지 확인합니다. 판과 릴리스 ID를 기록합니다. 이미 .41이고 `up-to-date`이면 2~3단계는 건너뜁니다. 프록시 검사는 생성된 파일만 확인합니다. 실제 Nginx에서 `POST /student/api/course/{분반}/assignments/{과제}/practice-draft`가 기존 학생 포털 API로 전달되고 응답이 캐시되지 않는지 확인하세요. `manual-review`가 나오면 기관 설정을 직접 대조합니다.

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

`status=upgraded`, `installed_version=R10.49.41`, `started=false`, `schema_verification.data_changed=false`를 확인합니다. 재검사에서 `up-to-date`, 복원 연습에서 같은 백업 번호와 2단계의 검사 결과를 확인하기 전에는 수업을 열지 마세요.

## 4. 제한 기동과 수업 확인

Google 클라이언트를 쓰는 기관에서는 먼저 `python3.12 -B "$app" check-google --profile "$profile"`로 로컬 설정을 확인합니다. 시험 장비에서만 접근할 수 있게 한 뒤 진행하세요.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

1. 기동 상태와 연결을 확인하고 이전 기록을 대조하세요. 담당 교수자로 별도의 모의 분반에서 활성화 코드가 필요한 학생을 한 명 신청시킵니다. 발급 대기와 입력 대기 인원이 바뀌는지 확인하세요. 코드 전달 전에는 화면 공유를 중지하세요.
2. 학생이 브라우저에서 실습하고 결과를 즉시 받도록 허용한 Python 과제에서 기존 임시본을 불러옵니다. 모의 계정으로 **서버 임시본 → 자동 저장 켜기**를 선택하고 코드를 수정합니다. 저장 시각이 바뀌고, 실습 창을 다시 연 뒤 **임시본 불러오기**에서 수정 사항을 확인할 수 있어야 합니다. 임시 저장만으로 제출 횟수나 점수가 바뀌면 안 됩니다.
3. 모의 학생의 공식 제출과 재제출 후 최신 점수, 이전 최고점과 공개 성적표를 확인합니다. 새 버전에서도 별도 백업과 복원 연습을 마친 뒤 기관 절차에 따라 수업을 재개하세요.

## 전환 중단 시

응답이 끊어지면 먼저 갱신 프로세스 종료를 확인하세요. **미완료 전환 기록이 남아 있고 서버와 갱신 프로세스가 모두 멈췄을 때만** 아래 두 명령을 순서대로 실행합니다.

```bash
python3.12 -ISB maintain.py --root "$root" recover-upgrade
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`previous-restored`는 이전 프로그램 복구, `switch-completed`는 완료, `no-pending-upgrade`는 처리할 기록이 없음을 뜻합니다. 기존 데이터와 프로필을 삭제하거나 관리자를 초기화하지 마세요. 제출·성적·백업이 불일치하면 접수를 중지한 채 기관 담당자가 최신 기록과 별도 백업을 대조합니다.
