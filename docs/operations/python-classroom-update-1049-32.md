# Python 수업 포털 R10.49.32 · 기관 설치와 갱신

교수자는 Python 과제에서 테스트별 실패 원인과 해당 학생을 확인할 수 있습니다. 학생은 브라우저에서 작성한 코드를 파일로 저장할 수 있습니다. 서버 프로그램과 웹을 함께 교체하며 SQLite 스키마 28을 유지합니다.

이 ZIP은 전산 담당자의 **시험 설치용**입니다. 교수자 시연에는 별도 교수자용 ZIP에서 START.html을 여세요. 전환 전후의 기관 서버 압축 파일과 버전을 혼용하지 마세요. 시험 분반에서 절차를 먼저 검증하고, 학생에게는 수업 링크나 학생용 실습 파일만 전달하세요.

| 현재 환경 | 시작 지점 |
|---|---|
| 기관 설치본 R10.49.31 | 준비 후 1단계부터 진행합니다. 표준판과 Google 선택판을 자동으로 구분합니다. |
| 이미 R10.49.32 | 1단계에서 `up-to-date`를 확인하고 4단계의 수업 확인으로 이동합니다. |
| R10.49.30 이하 | 이전 갱신 도구로 같은 판의 R10.49.31까지 순서대로 갱신하고 기동과 백업을 확인합니다. |
| 신규 시험 설치 | 준비 후 아래 **새로 설치하기**로 이동합니다. |
| Git에서 실행하는 파일럿 서버 | 이 갱신 도구의 대상에서 제외됩니다. 기존 서버와 DB를 유지하고 별도 시험 환경에 새로 설치하세요. |

## 준비

기존 설치 폴더 밖에서 `Autograde-Python-Update-R10.49.32.zip`의 SHA-256을 별도 경로로 확인한 값과 대조하세요. Mac은 `shasum -a 256`, Ubuntu는 `sha256sum` 뒤에 파일명을 붙입니다. 일치하면 새 폴더에 압축을 모두 풉니다. 이전 ZIP과 섞지 마세요. 파일 대조만으로 발행자 신원을 확인할 수는 없습니다.

설치 소유자 계정의 Bash에서 가상환경을 비활성화하고 `maintain.py`가 있는 폴더로 이동하세요. 아래 절차는 한 터미널에서 순서대로 실행하고, 오류가 나면 해당 단계에서 중지합니다.

```bash
umask 077
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
```

모든 항목이 OK인지 확인합니다. 관리 프로그램은 Python 3.12와 SQLite 3.37 이상을 사용합니다. 기존 설치와 같은 빌드 환경에서 Python 가상환경 생성, Node.js 24.15 이상 24.x 또는 26.x, npm, Nginx와 Docker Linux 엔진을 확인하세요. 채점 이미지, 기관 인증 정보와 의존성 캐시는 별도입니다. 설치본과 임시 폴더, 백업 폴더는 서로 분리합니다.

```bash
python3.12 -IB -c 'import sys, sqlite3, ensurepip, venv; print(sys.version, sqlite3.sqlite_version, ensurepip.version())'
node --version
npm --version
nginx -v
docker info --format '{{.OSType}}'
```

## 1. 내 서버가 대상인지 확인

실제 절대 경로를 입력합니다. 설치 폴더 안에는 `deployment.json`, `installation.json`, `source/`, `.venv/`가 있어야 합니다. 경로에 심볼릭 링크를 사용하지 마세요.

```bash
read -r -p '기존 설치 폴더의 절대 경로  ' root
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
df -h "$root"
du -sh "$root"
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

현재 버전이 R10.49.31이고 아래 값이 맞을 때만 진행합니다. `current_release`와 `target_release`를 기록하세요. 새 빌드, 이전 설치 보관과 백업 대조에 필요한 여유 공간을 확보합니다.

| 확인 항목 | 기대값 |
|---|---|
| `status` | `upgrade-available` |
| `edition` | 현재 설치와 같은 `standard` 또는 `google` |
| `installed_version` → `requested_version` | `R10.49.31` → `R10.49.32` |
| `compatibility.reviewed_transition` | `coaching-r10.49.31-r10.49.32` |
| `compatibility.migration_required` | `false` |

## 2. 접수 중지와 백업

**완료된 갱신에는 자동으로 이전 판으로 돌아가는 기능이 없습니다.** 별도 복원 절차와 담당자를 확보하세요. 시험 학생의 제출 기록, 최근 점수와 이전 최고점, 피드백 확인 상태를 기록합니다. 수업 종료를 공지하고 새 접수를 막은 뒤 대기 중인 채점과 과제 검증이 끝날 때까지 기다립니다. 자동 재시작과 외부 쓰기 작업도 멈춥니다.

```bash
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running=false`를 확인하고 설치 폴더 밖의 접근이 제한된 암호화 저장소에 백업합니다. 아직 없는 새 폴더를 지정합니다.

```bash
read -r -p '새 백업 폴더의 절대 경로  ' dest
mkdir -m 700 "$dest" &&
  python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

`result.archive`, `result.sha256`, `result.snapshot_id`를 보관하세요. 이후 자료가 바뀌었다면 다시 백업합니다.

## 3. 버전 전환

방금 만든 **수업 백업 파일**의 경로와 해시를 입력하세요. 설치 ZIP의 해시를 입력하면 검사가 실패합니다.

```bash
read -r -p '전환 전 백업 파일의 절대 경로  ' archive
read -r -p '해당 백업의 SHA-256  ' digest
python3.12 -ISB maintain.py --root "$root" upgrade \
  --backup "$archive" --backup-sha256 "$digest"
```

`status=upgraded`, `inspected_version=R10.49.31`, `installed_version=R10.49.32`, `started=false`, `portal_assets_verified=true`를 확인하세요. `schema_verification`에서 전후 스키마가 모두 28이고 `data_changed=false`인지 확인합니다. 계획을 다시 조회합니다.

```bash
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`up-to-date`와 `R10.49.32`을 모두 확인하고 중지 상태에서만 시작하세요.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

## 4. 수업 확인과 재개

1. 시험 학생과 교수자를 별도 브라우저 프로필로 엽니다. 기존 분반과 과제, 이전 제출 코드와 현재 코드, 최신 점수와 이전 최고점, 피드백 확인 상태를 대조합니다. Google 연동을 실제 사용하는 기관은 승인된 시험 계정으로 해당 기능도 확인하세요.
2. 시험 분반에서 **캠퍼스 자전거 대여료 계산하기**를 공개하고 브라우저 실습과 웹 제출을 허용합니다. 학생 코드 편집기에서 Ctrl+S 또는 ⌘+S를 누릅니다. 취소하고 편집기로 돌아온 뒤 다시 눌러 `main.py`를 저장합니다. **파일 선택 → 선택한 파일로 실습**으로 다시 열고 제출 건수가 그대로인지 확인합니다.
3. 시험 학생이 `print(-12345)`를 공식 제출한 뒤 결과가 공개되면 교수자가 **제출·채점 현황 → 테스트별 학습 현황 → 출력 불일치**에서 학생과 제출 이력을 확인합니다. 정답으로 재제출해 최신 100점과 이전 최고 0점이 보이는지, 출력 불일치 목록에서 학생이 빠지는지 확인합니다. 공용 장비에서 내려받은 답안은 학생이 로그아웃한 뒤에도 남으므로 직접 삭제하고 휴지통을 비웁니다.
4. 2단계를 반복해 전환 후 백업을 새 폴더에 만들고 서버를 중지한 상태에서 아래 명령으로 복원을 예행연습합니다.

```bash
read -r -p '전환 후 백업 파일의 절대 경로  ' latest
read -r -p '전환 후 백업의 SHA-256  ' latest_digest
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$latest" \
  --sha256 "$latest_digest" --compare-data-root "$root/data"
```

`offline_checks_passed`, `checks.submission_history_compared`가 참이면 3단계 끝의 `start`와 `check`를 실행합니다. 확인이 끝난 뒤 자동 재시작과 접수를 재개하세요.

## 중단되었을 때

- 백업 불일치가 나오면 파일과 해시가 같은 백업인지 확인합니다. 변경된 수업 자료가 있으면 새 백업을 만듭니다.
- 전환 실패 후 기존 프로그램을 복구했다는 안내가 나오면 서버는 중지 상태입니다. `upgrade-plan`으로 버전을 재확인하고 원인을 해결하세요. 빌드 결과와 설치 기록을 직접 편집하지 마세요.
- 응답이 끊기면 갱신 작업 종료를 확인하고 `upgrade-plan`부터 실행합니다. 전환 기록이 남았다는 안내가 나온 경우에만 서버와 갱신 작업을 모두 멈춘 상태로 아래 명령을 실행하세요. 기존 `source/`가 비어 있어도 외부 ZIP의 도구를 사용합니다.

```bash
python3.12 -ISB maintain.py --root "$root" recover-upgrade
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`previous-restored`는 이전 프로그램 복구, `switch-completed`는 새 프로그램 전환 완료, `no-pending-upgrade`는 미완료 기록이 없다는 뜻입니다. 어느 경우도 자동 기동하지 않습니다. 설치 기록과 수업 자료를 대조하세요. 문제가 계속되면 백업과 기존 설치를 보존하고 설치 폴더의 `logs/portal.log`, `logs/web.log`, `logs/supervisor.log`를 담당자가 확인합니다.

## 새로 설치하기

운영 환경과 분리된 새 장비에서 진행합니다. 기본은 표준판입니다. Google 선택판은 첫 줄을 `kit=server/google.tar.gz`로 바꿉니다.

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

모두 OK이면 `new-install/Autograde-Institution-Python/START-HERE.md`를 따릅니다. 기존 서버와 설치·데이터 경로를 공유하지 마세요. 수업 확인은 위 4단계의 첫 세 항목으로 시작하고 백업은 새 설치 안내에 따릅니다.
