# Python 수업 서버 갱신 · R10.49.28

학생이 제출 직후 인터넷 연결을 잃어도 같은 탭에서 접수 여부를 먼저 확인할 수 있습니다. 접수된 답안은 원래 접수번호와 연결됩니다. 서버에 기록이 없을 때는 답안을 다시 검토한 뒤 같은 제출 요청으로 보낼 수 있습니다.

## 설치 방식을 먼저 확인하세요

| 현재 상태 | 진행 방법 |
|---|---|
| R10.49.27 기관 시험 서버 | 설치 폴더에 `deployment.json`, `installation.json`, `source/`, `.venv/`가 있는지 확인하고 1단계로 갑니다. 일반형과 Google 선택형은 현재 사용하는 판을 유지합니다. |
| R10.49.28 기관 시험 서버 | 1단계의 결과가 `up-to-date`이면 4단계에서 기동과 로그인 상태를 확인합니다. |
| R10.49.25 또는 R10.49.26 | 먼저 R10.49.27 도구로 갱신하고 기동과 백업을 확인합니다. 이 도구로 중간 단계를 건너뛸 수 없습니다. |
| 새 시험 서버 | 아래 ‘처음 설치하는 경우’를 따라 빈 경로에 설치하세요. |
| Git에서 직접 실행 중인 서버 | 이 갱신 도구를 사용하지 마세요. 기존 설치 폴더와 DB를 보존하세요. |
| 교수자용 오프라인 시연 | 기존 R10.49.27 교수자 ZIP을 그대로 사용합니다. 제출 복구는 서버에 연결된 학생 포털 기능입니다. |

**학생이 작업하는 동안 갱신하지 마세요.** 로그인과 작업 중인 탭을 미리 마무리하도록 공지하세요. 완료된 전환의 자동 하향 복귀는 지원하지 않습니다. 사전에 기관의 복원 절차와 유지보수 시간을 확보하세요. 기존 서버의 Nginx, TLS, SQLite 데이터, 학생의 제출 기록과 채점 기준은 유지합니다.

이번 묶음은 기관 내부 평가용입니다. 이전 판의 설치 파일 대조 도구와 기록은 이 판에 사용하지 마세요. 외부 Google 로그인과 Classroom 승인 여부는 기관의 계정으로 별도 확인해야 합니다.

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

빌드에는 시간이 걸립니다. 같은 창에서 완료 결과를 기다리세요. `status`가 `upgraded`이고 `started`는 false이며, `schema_verification`에서 `verified`가 true, `from_schema`와 `to_schema`가 28, `data_changed`가 false인지 확인합니다. 다음 명령으로 다시 조회했을 때 `up-to-date`이고 설치 버전이 R10.49.28이어야 합니다.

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

1. `internal`과 `https`의 모든 항목을 확인합니다. 교수자 MFA로 로그인해 명단과 수업 설정, 제출 이력, 최신 점수와 이전 최고점, 피드백 확인 시각을 대조합니다.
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


## 학생에게 안내할 제출 복구 방법

1. 제출 후 응답이 끊기면 **현재 탭을 열어 둔 채** 과제명과 분반을 확인하고 **접수번호만 조회**를 누릅니다. 이때 답안은 전송되지 않습니다.
2. 접수번호가 나타나면 그 제출의 채점을 기다립니다. 이미 접수된 답안을 다시 보내지 마세요.
3. 조회 자체가 실패하면 연결을 확인하고 다시 조회하세요. 조회는 성공했지만 접수 기록이 없다면, 마감 전에 **같은 답안 다시 확인**으로 코드를 읽고 확인란을 체크한 뒤 **같은 답안으로 다시 제출**을 누릅니다.
4. 마감됐거나 미리보기가 사라졌다면 학생 포털에서 **내 수업 → 수업 열기 → 실습 과제 → 공식 제출 이력**을 확인하세요. 교수자에게 문의할 때는 분반, 과제명, 제출 시각, 확인된 접수번호만 알려 주세요.

답안 미리보기는 같은 브라우저 탭에서 유효합니다. 새로고침, 로그아웃, 계정 변경 뒤에 전송 전 답안이 복원되는 것은 아닙니다. 공용 PC에서는 이력 확인 후 로그아웃하고 내려받은 파일을 정리하세요.

## 처음 설치하는 경우

1단계의 ZIP 및 SHA-256 검사를 먼저 진행하세요. 전용 시험 장비에서 `maintain.py`가 있는 폴더를 기준으로 **한 판만** 선택하세요. 아래는 일반형 예시입니다. Google 선택형은 `server/google.tar.gz`를 사용합니다.

```bash
(
  set -eu
  umask 077
  mkdir new-install
  tar -xzf server/standard.tar.gz -C new-install
  cd new-install/Autograde-Institution-Python
  less START-HERE.md
)
```

설치 대상은 새 폴더여야 합니다. 기존 서버의 경로와 DB를 지정하지 마세요. 압축 내부의 설치 안내에 따라 기관 설정 파일, TLS 인증서와 채점기를 준비합니다. 이 묶음에는 Python·npm 의존성 캐시나 Docker 이미지가 들어 있지 않습니다.
