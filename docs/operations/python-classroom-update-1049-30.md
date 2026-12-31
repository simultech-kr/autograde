# Python 수업 서버 설치와 갱신 · R10.49.30

`Autograde-Python-Update-R10.49.30.zip`은 **기관 검토용**입니다. 운영망과 분리한 시험 장비와 모의 학생을 사용하세요. 이번 판은 Python 공개 테스트에서 처음 다른 출력의 위치를 표시합니다. 교수자가 공개 범위를 바꿀 때 문제 설명 표에 비공개 예제가 남아 있으면 해당 행을 안내합니다. 운영 중인 서버에 덮어쓰지 마세요.

교수자 시연만 필요하면 별도 `Autograde-Python-Visit-R10.49.29.1.zip`의 `START.html`을 사용하세요. 이번 판의 첫 차이 안내는 설치한 포털에서 공식 채점한 결과로 확인합니다. 이 갱신 도구는 기존 수업의 점수를 다시 계산하지 않습니다.

| 시작할 곳 | 진행 방법 |
|---|---|
| 처음 설치 | 공통 준비 후 **A. 새 설치**로 이동하세요. 첫 Python 시연에는 외부 계정 설정이 필요 없는 **표준판**을 권장합니다. |
| R10.49.29 기관 설치본 | 공통 준비 후 **B. 기존 서버 갱신**을 따르세요. 표준판은 표준판으로, Google 선택판은 Google 선택판으로만 갱신합니다. |
| 이미 R10.49.30 | B의 계획 조회 결과가 `up-to-date`이면 **C. 접속과 수업 확인**으로 이동하세요. |
| R10.49.28 이하 | 해당 버전의 안내에 따라 같은 판의 R10.49.29까지 순서대로 갱신하고 기동과 백업을 확인하세요. |
| Git에서 직접 실행하는 서버, 교수자 시연 ZIP | 이 도구로 갱신할 수 없습니다. 기존 파일과 DB를 보존하고 별도 장비에서 A를 진행하세요. |

## 공통 준비

별도 경로로 전달받은 SHA-256과 ZIP의 해시를 대조하세요. Ubuntu와 WSL2에서는 `sha256sum Autograde-Python-Update-R10.49.30.zip`, Mac에서는 `shasum -a 256 Autograde-Python-Update-R10.49.30.zip`을 사용합니다. 일치하면 기존 설치 폴더 밖의 새 폴더에 전부 풀고 `maintain.py`가 보이는 곳에서 시작하세요. 이전 판의 검사기·검사 결과나 다른 묶음의 파일을 섞지 마세요.

| 시험 환경 | 실행 위치 | 신규 설치 예제와 실행 파일 |
|---|---|---|
| Ubuntu 24.04 | 설치 전용 일반 계정의 Bash | `institution-ubuntu.example.json` · `ubuntu.sh` |
| macOS | 터미널에서 `bash` 실행, Docker Desktop의 Linux 엔진 사용 | `institution-macos.example.json` · `macos.sh` |
| Windows WSL2 | Ubuntu 24.04 배포판의 Bash에서 실행. ZIP·설치·백업 모두 `/home/…` 아래 별도 경로 사용. `/mnt/c`는 피하세요. | `institution-windows-wsl2.example.json` · `ubuntu.sh` |

설치 소유자 계정으로 가상환경을 비활성화하고 한 Bash 창에서 진행하세요. 명령이 실패하면 그 단계에서 멈추세요.

```bash
umask 077
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
```

모두 OK이면 장비를 확인합니다.

```bash
python3 --version
python3.12 -IB -c 'import sys, sqlite3, ensurepip, venv; print(sys.version, sqlite3.sqlite_version, ensurepip.version())'
node --version
npm --version
openssl version
git --version
nginx -v
docker info --format '{{.OSType}}'
```

- `python3`과 `python3.12` 모두 Python 3.12를 사용하고 SQLite는 3.37 이상이어야 합니다. Ubuntu에서 `ensurepip`가 없으면 해당 Python의 `python3-venv` 설치를 확인하세요.
- Node.js는 24.15 이상 24.x 또는 26.x 정식 버전을 사용합니다. pip·npm 의존성을 받을 수 있어야 합니다. 새 빌드와 기존 설치 보관, 백업 검증 공간을 확보하세요.
- Docker 출력은 `linux`여야 합니다. 기관이 검토한 Python 3.12 채점 이미지, 인증서, 웹·IDE API용 서로 다른 HTTPS 주소를 준비하세요. 이 ZIP에는 채점 이미지, 의존성 캐시, 기관 인증 정보가 없습니다.

## A. 새 설치

**한 판만** 선택하세요. 아래는 표준판입니다. Google 로그인이 필요하면 첫 줄만 `kit=server/google.tar.gz`로 바꾸세요.

```bash
kit=server/standard.tar.gz
(
  set -eu
  mkdir new-install
  tar -xzf "$kit" -C new-install
  cd new-install/Autograde-Institution-Python
  if command -v sha256sum >/dev/null; then
    sha256sum -c SHA256SUMS
  else
    shasum -a 256 -c SHA256SUMS
  fi
)
```

검사에 성공하면 설치 안내서를 여세요.

```bash
cd new-install/Autograde-Institution-Python
less START-HERE.md
```

1. `START-HERE.md` 1~4단계를 따릅니다. Mac은 `sha256sum -c` 대신 `shasum -a 256 -c`를 사용합니다. `source`로 이동한 뒤 `config/deployment/`의 예제와 `scripts/deploy/`의 실행 파일은 위 표에 맞게 선택하세요. 기존 서버의 경로나 DB를 지정하지 마세요.
2. `install_dir`은 압축을 푼 폴더 밖에 아직 존재하지 않는 절대 경로로 설정합니다. `runner_image`에는 검토한 `저장소@sha256:64자리해시`를 지정하고 `course_keys`는 `[]`로 둡니다. `plan`에서 두 주소와 경로를 확인하고 `preflight`에서 `digest_verified`가 참인지 확인한 뒤 설치하세요.
3. Google 선택판에서 연동을 시험하려면 설치 전에 `"google_client_enabled": true`를 설정합니다. 설치 후 `google-oauth.local.json`을 권한 600으로 배치하고 `check-google`을 실행하세요. 웹 주소에 `/auth/google/callback`을 붙인 주소가 등록된 주소와 같아야 합니다. 학생 Google 로그인과 교수자 Classroom은 **기관 플러그인 설정**에서 각각 켜고 별도 시험 계정으로 확인합니다.
4. 설치기가 생성한 Nginx·DNS 예시를 담당자와 검토하세요. 기존 학교 설정을 자동으로 변경하지 않습니다. WSL2에서는 시험 PC에서 Windows 호스트를 거쳐 Ubuntu로 접속할 수 있는지도 확인하세요.
5. 안내서 5단계에서 개인 관리자 MFA를 등록하고 준비 중인 시험 분반에 교수자와 모의 학생 명단을 등록합니다. **수업 운영 시작**을 누르면 학생이 수강 신청할 수 있고 준비 중으로 돌아갈 수 없습니다. 그 뒤 관리자가 **수업 설정 → 교수자 결과 화면 → 이 분반 연결**을 선택합니다. 6단계의 모의 학생 수강 신청과 활성화를 마치고 C로 이동하세요.

## B. 기존 서버 갱신

### 1. 변경 없이 계획 조회

기존 설치 폴더에는 `deployment.json`, `installation.json`, `source/`, `.venv/`가 있어야 합니다. 설치와 백업 경로는 심볼릭 링크를 거치지 않는 실제 절대 경로로 입력하세요. Google 연동 중이면 기존 기관의 인증 파일과 권한을 유지하세요. 갱신 도구가 설치판을 감지하므로 압축 파일을 직접 고르거나 풀 필요가 없습니다.

```bash
read -r -p '기존 설치 폴더의 절대 경로  ' root
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`result`에서 `inspected_version`이 `R10.49.29`, `edition`이 기존 판(`standard` 또는 `google`), `status`가 `upgrade-available`인지 확인합니다. `compatibility.reviewed_transition`은 `feedback-r10.49.29-r10.49.30`, `compatibility.migration_required`는 `false`여야 합니다. `current_release`와 `target_release`를 기록하세요.

### 2. 중지와 백업

**완료된 전환은 자동으로 이전 버전으로 돌아갈 수 없습니다.** 기관의 복원 절차를 확보하고 시험 분반의 명단·설정, 이전 제출과 최신 제출, 점수, 피드백 확인 상태를 기록하세요. 학생에게 작업 종료를 알리고 새 접수를 막은 뒤 채점과 과제 검증이 끝날 때까지 기다립니다. 서비스 자동 재시작과 DB 쓰기 작업을 중지합니다.

```bash
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running`이 `false`일 때만 설치 폴더 밖의 소유자 전용 암호화 저장소에 백업합니다. 저장소 아래에 아직 없는 새 폴더 경로를 지정하고 폴더 생성에 성공한 뒤 백업하세요.

```bash
read -r -p '새 백업 폴더의 절대 경로  ' dest
mkdir -m 700 "$dest" &&
  python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

`result.archive`, `result.sha256`, `result.snapshot_id`를 기록합니다. 백업 후 자료가 바뀌면 다시 백업하세요.

### 3. 전환

방금 만든 **수업 백업 파일**의 경로와 SHA-256을 입력합니다.

```bash
read -r -p '전환 전 백업 파일의 절대 경로  ' archive
read -r -p '해당 백업의 SHA-256  ' digest
python3.12 -ISB maintain.py --root "$root" upgrade \
  --backup "$archive" --backup-sha256 "$digest"
```

빌드가 끝나면 `status=upgraded`, `started=false`, `portal_assets_verified=true`와 백업의 `snapshot_id`를 확인하세요. `schema_verification`에서 `verified=true`, `from_schema=28`, `to_schema=28`, `data_changed=false`를 확인합니다. 계획을 다시 조회하세요.

```bash
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`up-to-date`와 `R10.49.30`를 확인합니다. 서버가 중지된 상태에서만 `start`를 실행하세요.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

## C. 접속과 수업 확인

1. `check` 결과에서 `internal`과 `https`의 각 8개 항목이 모두 참인지 확인합니다. 시험 PC에서 웹 주소 뒤에 `/instructor/login`과 `/app/student`를 붙여 각각 엽니다. 갱신했다면 기존 계정·수강 권한·과제·제출·점수·피드백을 전환 전 기록과 대조하세요.
2. 관리자 **서버·실습실 운영 → 수업 시작 준비 점검**에서 **Python 3.12 예제 채점 포함**을 선택하고 정답 100점·오답 0점을 확인합니다. 이 결과만으로 실제 학교 환경의 운영 준비가 완료되지는 않습니다.
3. 별도 시험 분반에서 자전거 대여료 예제를 검증하고 점수와 피드백을 즉시 공개하도록 설정합니다. 과제 공개 후 **브라우저 실습 설정**에서 웹 제출까지 허용하세요. 원본 예제의 첫 부분 정답으로 60점을 확인합니다.
4. 모의 학생이 **웹에서 다시 제출 → Python 답안 파일 선택**에서 `main.py`를 열고 미리보기에서 본인 작성 확인을 선택합니다. 같은 파일을 수정·저장한 뒤 **Python 답안 파일 다시 선택**으로 같은 경로의 파일을 엽니다. 새 코드가 표시되고 확인란이 해제되는지 확인하세요. 정답을 검토하고 다시 확인한 뒤 재제출합니다. 학생 화면에서 **이번 점수 100점 · 이전 최고 60점**, 교수자 화면에서 두 제출의 시각·코드 차이와 점수를 대조하세요.
5. 포털에서 받은 Python 편집기로 입력 한 줄을 그대로 출력하는 시험 과제를 만드세요. 공개 예제의 입력과 예상 출력에 420자 문자열을 사용합니다. 학생용 연습에는 전체 문자열이 있고 상세 결과 미리보기에서는 앞 400자를 확인한 뒤 전체를 펼칠 수 있습니다. 공개 예제의 410번째 문자만 잘못 출력하는 답안으로 공식 제출하세요. 학생용 평가 항목에서 **첫 차이 1행 410열**과 생략 안내를 확인합니다. 비공개 예시에는 위치와 값이 나오지 않아야 합니다.
6. 교수자용 ZIP과 학생용 연습 ZIP을 저장합니다. 편집기의 **저장한 ZIP 두 개 대조**에서 두 칸에 교수자용 ZIP을 넣어 전달 중지 경고를 확인하세요. 두 번째 칸을 학생용 파일로 바꾸고 내용 일치를 확인합니다. 교수자용 파일에는 정답이 있습니다.
7. 갱신한 서버는 B의 2단계를 반복하여 **전환 후** 백업을 별도 폴더에 만들고, 서버를 중지한 상태에서 아래 복원 예행연습을 진행하세요. 신규 설치는 `START-HERE.md`의 백업 절차를 따릅니다.

```bash
read -r -p '전환 후 백업 파일의 절대 경로  ' latest
read -r -p '전환 후 백업의 SHA-256  ' latest_digest
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$latest" \
  --sha256 "$latest_digest" --compare-data-root "$root/data"
```

`offline_checks_passed`와 `checks.submission_history_compared`가 참이면 B의 `start`와 `check`를 다시 실행하세요. 확인이 끝나면 시험 환경의 자동 재시작과 접수를 재개합니다.

## 문제가 생겼을 때

| 증상 | 조치 |
|---|---|
| 해시·설치판·스키마 불일치 | 중단하고 ZIP 원본과 설치 기록을 대조하세요. DB·설치 기록·잠금 파일은 그대로 둡니다. |
| `backup_mismatch` | 백업 파일과 SHA-256이 같은 백업의 값인지 확인합니다. 자료가 바뀌었다면 중지 상태에서 새 백업을 만듭니다. |
| 전환 응답이 끊김 | 실행 중인 갱신 작업이 끝난 뒤 `upgrade-plan`으로 먼저 상태를 확인합니다. 중복 실행하지 마세요. |
| 기동이나 HTTPS 점검 실패 | 접수를 중지하고 설치 폴더의 `logs/portal.log`, `logs/web.log`, `logs/supervisor.log`와 포트 점유, 인증서·Nginx 연결을 확인합니다. 설치 폴더에서 직접 `npm ci`를 실행하지 마세요. |
| 학생이 제출 직후 응답을 받지 못함 | 같은 탭에서 **접수번호만 조회**를 누릅니다. 조회에 성공했고 기록이 없으며 마감 전인 경우에만 **같은 답안 다시 확인 → 같은 답안으로 다시 제출**을 사용하세요. 탭을 닫았다면 먼저 공식 제출 이력을 확인합니다. |

**미완료 전환 기록이 남았다는 안내가 나온 경우에만** 서버와 갱신 작업이 모두 멈췄는지 확인하고 아래 명령을 실행하세요.

```bash
python3.12 -ISB maintain.py --root "$root" recover-upgrade
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`previous-restored`는 이전 프로그램 복구, `switch-completed`는 전환 완료, `no-pending-upgrade`는 미완료 기록이 없다는 뜻입니다. 자동으로 기동하지 않습니다. 재조회한 버전과 기존 자료가 일치할 때만 기동하세요. 복구에 실패하거나 자료 대조 결과가 다르면 기존 설치와 백업을 보존하고 기관 담당자와 별도 복원 환경에서 확인하세요.
