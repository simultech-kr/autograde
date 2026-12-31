# Python 기관 평가판 R10.49.41에서 R10.49.42로

같은 IP를 쓰는 실습실에서 학생의 Python 임시 저장 요청을 공식 제출과 분리합니다. 새 포털은 임시 저장 요청이 HTTP 429로 거절되면 코드를 그대로 두고 재시도 방법을 안내합니다. **서버 갱신과 Nginx 설정 반영은 별도 작업입니다.** 도구는 기관의 기존 Nginx 파일을 수정하거나 Nginx를 다시 불러오지 않습니다. 수업, 성적과 서버 임시본은 기존 SQLite 스키마 28에 유지합니다.

기존 R10.49.41의 표준판 또는 Google 연동판에서 **같은 판**으로만 갱신합니다. Git 파일럿이나 직접 변경한 설치 원본에는 적용하지 마세요. 중단된 전환은 복구할 수 있습니다. 전환 완료 후 자동으로 이전 버전으로 내릴 수 없습니다. 기관 적용에 앞서 별도의 시험 설치에서 갱신과 복구를 연습하세요.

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

내부 파일 검사에서 모두 OK이고 계획이 `upgrade-available`, `installed_version=R10.49.41`, `requested_version=R10.49.42`, `compatibility.reviewed_transition=shared-ip-r10.49.41-r10.49.42`인지 확인합니다. 판과 릴리스 ID를 기록합니다. 이미 .42이고 `up-to-date`이면 2~3단계는 건너뛰고 프록시와 실습을 확인하세요.

### Nginx 검토

`proxy-review.py`가 비교하는 대상은 설치 폴더 안의 설정 두 개입니다. 실제 서비스 설정의 위치와 적용 여부는 기관 담당자가 별도로 확인합니다.

- **review-needed / shared-course** · .41 기본 설정으로 임시 저장과 공식 제출이 한도를 공유합니다. 아래 명령으로 설치 폴더와 도구 폴더 밖의 새 파일에만 후보를 생성합니다. 경로에는 도메인과 인증서 위치가 포함되므로 외부에 공개하지 마세요.
- **separate-ready / dedicated** · 설치 폴더에 이미 .42 설정이 있습니다. 후보를 다시 만들 필요가 없습니다.
- **custom-config / manual-review** · 기관 전용 설정을 그대로 보관하고 담당자가 직접 대조합니다. 이 경우 후보를 생성할 수 없습니다.

```bash
read -r -p 'review-needed인 경우에만 입력할 새 후보 파일의 절대 경로  ' proposal
python3.12 -ISB proxy-review.py --root "$root" --candidate "$proposal"
```

기존 설정과 활성 사이트를 별도로 백업하세요. `proxy/config/nginx-autograde-portal.conf.example`의 `portal_drafts` 한도, `POST /student/api/course/{분반}/assignments/{과제}/practice-draft` 전용 위치와 `@practice_draft_busy` 응답을 함께 검토합니다. 이 변경은 IP별 초당 32건, `burst=160 delay=40`을 적용하며 프록시가 거절한 경우에만 HTTP 429, `Retry-After: 2`, `Cache-Control: no-store`를 돌려줍니다. 공식 제출과 로그인 한도, 인증서, 교내망 접근 범위, Next.js 연결 및 기관별 설정은 유지하세요. 검토가 끝났을 때만 담당자가 기관 절차에 따라 변경하고 실제 구성으로 `nginx -t`에 통과한 후 반영합니다. 검사에 실패하면 적용하지 말고 보관한 설정과 대조하세요.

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

`status=upgraded`, `installed_version=R10.49.42`, `started=false`, `schema_verification.data_changed=false`를 확인합니다. 재검사에서 `up-to-date`, 복원 연습에서 같은 백업 번호와 2단계의 검사 결과를 확인하기 전에는 수업을 열지 마세요.

## 4. 제한 기동과 수업 확인

Google 클라이언트를 쓰는 기관에서는 먼저 `python3.12 -B "$app" check-google --profile "$profile"`로 로컬 설정을 확인합니다. 시험 장비에서만 접근할 수 있게 한 뒤 진행하세요.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

1. 기동과 연결 상태, 이전 기록을 대조하세요. 실제 Nginx에 임시 저장 한도가 분리돼 있는지 확인합니다. 제출과 저장 요청이 같은 한도에 남아 있다면 기관 설정을 다시 검토합니다.
2. 브라우저 실습과 즉시 피드백을 허용한 모의 분반에서 두 학생이 같은 IP로 로그인합니다. 한 학생이 기존 임시본을 불러온 뒤 **서버 임시본 → 자동 저장 켜기**를 선택하고 코드를 수정합니다. 저장 시각을 확인합니다. 두 학생이 로그아웃하고 자리를 바꿔 로그인한 다음 자신의 코드만 복원되는지 점검합니다. 임시 저장은 제출 횟수와 점수를 바꾸지 않습니다.
3. 시험 장비에서 요청 한도에 도달하면 학생은 창을 유지합니다. 자동 저장을 켠 경우 짧은 429 대기 후 최신 코드로 한 번만 다시 시도합니다. 창을 벗어나거나 계정이 바뀌면 중단합니다. 자동 저장이 중지되거나 직접 작업을 거절당하면 표시된 시간이 지난 뒤 **서버 임시본 → 임시본 상태 확인**에서 저장 시각을 확인하세요. 다른 창에서 바뀐 코드가 있으면 덮어쓰기 전에 개인 저장소에 현재 코드를 보관하세요.
4. 모의 학생의 공식 제출과 재제출 후 이번 점수, 이전 최고점과 공개 성적표를 확인합니다. 접수가 불분명하면 재제출하기 전에 접수번호부터 조회합니다. 새 버전에서도 별도 백업과 복원 연습을 마친 뒤 기관 절차에 따라 수업을 재개합니다.

## 전환 중단 시

응답이 끊어지면 먼저 갱신 프로세스 종료를 확인하세요. **미완료 전환 기록이 남아 있고 서버와 갱신 프로세스가 모두 멈췄을 때만** 아래 두 명령을 순서대로 실행합니다.

```bash
python3.12 -ISB maintain.py --root "$root" recover-upgrade
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`previous-restored`는 이전 프로그램 복구, `switch-completed`는 완료, `no-pending-upgrade`는 처리할 기록이 없음을 뜻합니다. 기존 데이터와 프로필을 삭제하거나 관리자를 초기화하지 마세요. 제출·성적·백업이 불일치하면 접수를 중지한 채 기관 담당자가 최신 기록과 별도 백업을 대조합니다.
