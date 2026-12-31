# Python 수업 서버 갱신 · R10.49.27

**R10.49.25 또는 R10.49.26** 기관 시험 서버를 R10.49.27로 갱신합니다. 기존 설치판을 자동으로 확인해 일반형과 Google 선택형 중 같은 판을 적용합니다. 갱신 중에는 로그인이 중단되므로 수업이 끝난 뒤 진행하세요.

| 현재 상황 | 처리 방법 |
|---|---|
| 설치 폴더에 `deployment.json`, `installation.json`, `source/`, `.venv/`가 있음 | 소유자 계정으로 1단계부터 진행합니다. |
| 이미 R10.49.27로 전환함 | 계획에 `up-to-date`가 표시되면 4단계에서 기동 상태와 수업 자료만 대조합니다. |
| Git에서 직접 실행하거나 교수자용 오프라인 실습을 사용함 | 이 도구를 사용하지 마세요. 설치 폴더나 기존 DB에 덮어쓰지 마세요. |
| 신규 설치, 다른 버전, 다른 설치판으로 변경 | 이 도구의 대상이 아닙니다. 현재 서버를 유지하고 별도 시험 장비에서 검토합니다. |

이 묶음은 **기관 내부 평가용**입니다. 완료된 전환의 자동 하향 복귀는 지원하지 않습니다. 설치 전 기관의 복원 절차와 유지보수 시간을 확보하세요. 기존 Nginx, TLS, 인증 정보, SQLite DB, 과제와 제출물을 그대로 유지합니다. 채점 규칙이나 이미 공개한 과제 설명은 고치지 않습니다.

화면이 포함된 운영 도구는 **START.html**에서 아래 명령을 단계별로 복사할 수 있습니다. **설치 파일 대조**를 열고 갱신 후 생성한 검사 결과를 확인하세요. 필요한 파일은 이 PC에서만 읽습니다.

## 1. 변경 없이 계획 확인

먼저 별도로 받은 ZIP의 SHA-256과 대조하세요. 설치 폴더 밖의 새 폴더에 모두 풀고, `maintain.py`가 있는 폴더에서 Bash로 실행합니다. 기존 설치 때 사용한 Python 3.12와 SQLite 3.37 이상, Node.js 24.15 이상 24.x 또는 26.x, npm과 채점용 Docker 환경이 필요합니다. pip·npm 잠금 파일에 맞는 설치 의존성과 빌드 공간을 확보하세요. 이 ZIP에는 의존성 캐시가 포함되지 않습니다.

Google 선택형에서 클라이언트 설정을 켰다면 기존 설치 폴더의 `google-oauth.local.json`과 파일 권한(600), 기관 ID 및 웹 주소 뒤에 `/auth/google/callback`을 붙인 리디렉션 URI를 확인하세요. 누락되거나 다른 기관의 설정이면 갱신을 중지합니다. 이 파일을 갱신 도구에 복사하거나 외부에 보내지 마세요. 실제 Google 로그인과 Classroom 사용 동의는 기관에서 별도로 시험합니다.

```bash
umask 077
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
```

전부 OK인 경우에만 계속하세요. 이후 명령은 같은 창에서 순서대로 진행합니다. 경로는 링크를 거치지 않는 실제 절대 경로를 사용하세요.

```bash
read -r -p '기존 설치 폴더의 절대 경로  ' root
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`result.inspected_version`은 확인한 기존 버전입니다. `result.edition`과 예상한 설치판이 일치하고 `status`가 `upgrade-available`이면 다음 단계로 넘어갑니다. `current_release`와 `target_release`를 기록하세요. `migration_required`는 false여야 합니다. 오류가 나면 작업을 중단하세요.

## 2. 중지하고 즉시 백업

- 시험 분반에서 수강 권한, 과제별 웹 연습·제출 설정, 학생 한 명의 이전 제출과 최신 제출, 각각의 점수와 피드백 확인 상태를 기록합니다.
- 신규 접수를 닫고 대기 중인 채점과 과제 검증을 완료하세요. 서비스 자동 재시작과 DB 쓰기 작업을 중지합니다. 비밀 정보가 포함된 백업은 설치 폴더 밖의 소유자 전용 암호화 저장소에 둡니다.

```bash
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running`이 false인지 확인하고 백업합니다.

```bash
read -r -p '백업 폴더의 절대 경로  ' dest
python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

`result.archive`, `result.sha256`, `result.snapshot_id`를 백업 대장에 기록하세요. 뒤이어 자료를 변경했다면 새 백업이 필요합니다.

## 3. 전환

```bash
read -r -p '방금 생성한 백업 파일의 절대 경로  ' archive
read -r -p '해당 백업의 SHA-256  ' digest
python3.12 -ISB maintain.py --root "$root" upgrade \
  --backup "$archive" --backup-sha256 "$digest"
```

빌드에는 시간이 걸립니다. 같은 창에서 완료 결과를 기다리세요. `status`가 `upgraded`이고 `started`는 false이며, `schema_verification`에서 `verified`가 true, `from_schema`와 `to_schema`가 28, `data_changed`가 false인지 확인합니다. 다음 명령으로 다시 조회했을 때 `up-to-date`이고 설치 버전이 R10.49.27이어야 합니다.

```bash
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

| 문제가 생긴 경우 | 조치 |
|---|---|
| `backup_mismatch` | 사용 중인 백업 파일과 해시를 대조하고 변경이 있었다면 중지 상태에서 다시 백업합니다. |
| 응답이 끊기거나 전환 결과를 읽지 못함 | 실행 중인 갱신 작업이 끝났는지 확인한 다음 계획을 다시 조회합니다. 중복 전환을 시도하지 마세요. |
| 미완료 전환 기록이 남음 | 서버와 갱신 작업이 모두 멈췄는지 확인한 뒤 아래 복구 명령을 실행합니다. |
| 설치판 불일치, 자료 변경, 스키마 확인 실패 | 기존 설치와 백업을 보존합니다. 설치 기록과 원본을 대조하세요. DB나 전환 기록을 직접 편집하지 마세요. |

미완료 기록이 남은 경우에만 실행합니다.

```bash
python3.12 -ISB maintain.py --root "$root" recover-upgrade
```

`previous-restored`는 원래 프로그램 복구, `switch-completed`는 전환 완료, `no-pending-upgrade`는 미완료 기록이 없다는 뜻입니다. 자동으로 기동하지 않습니다. 계획을 다시 조회해 버전을 확인하세요.

## 4. 기동과 수업 대조

서버가 이미 가동 중이라면 `check`만 실행합니다.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

1. `internal`과 `https`의 모든 항목을 확인합니다. **설치 파일 대조**에서 설치판과 장비를 선택한 뒤 결과의 변경·누락·추가 항목을 확인합니다. 교수자 MFA로 로그인해 명단과 수업 설정, 제출 이력, 최신 점수와 이전 최고점, 피드백 확인 시각을 대조합니다.
2. 포털에서 Python 편집기를 **새로** 받습니다. 자전거 예제의 첫 배점을 20점에서 40점으로 바꾸면 설명 불일치 안내가 나오고 다운로드가 차단됩니다. 설명을 고친 후 총점 120점을 확인하세요.
3. 시험 학생으로 기존 과제의 만점과 결과 공개 조건을 확인합니다. 시험 분반에서만 재제출을 진행하고 코드 비교와 점수 변화를 확인합니다.
4. 외부 접수를 재개하기 전 새 백업을 만들고 아래 명령으로 복원을 예행연습합니다. 2단계의 중지와 백업을 반복한 뒤 **전환 후** 만든 파일을 사용합니다.

```bash
read -r -p '전환 후 백업 파일의 절대 경로  ' latest
read -r -p '전환 후 백업의 SHA-256  ' latest_digest
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$latest" \
  --sha256 "$latest_digest" --compare-data-root "$root/data"
```

`offline_checks_passed`와 `checks.submission_history_compared`가 참인지 확인하세요. 결과가 다르면 기존 설치를 보존하고 복원 대상을 검토합니다. 확인 후 4단계의 기동과 접속 검사를 다시 실행하고 접수 및 서비스 자동 재시작을 재개하세요.
