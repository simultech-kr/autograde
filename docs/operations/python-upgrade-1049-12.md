# Python 수업 기관 평가판 갱신 안내

**R10.49.11 → R10.49.12** · 표준판 및 Google 선택판 · 운영자용

이 버전은 교수자의 의견과 학생의 확인 기록을 **해당 제출본**에 연결합니다. 재제출 후에도 어느 코드에 대한 의견인지 추적할 수 있습니다. 수업을 복원할 때 학생이 확인한 기록이나 공개된 내용이 달라지면 자동 복원을 중지합니다.

> **새 프로그램을 처음 시작하면 원본 수업 DB가 스키마 27에서 28로 바뀝니다. 이전 프로그램으로 자동 복귀할 수 없습니다.** 학생 접속을 막은 평가 환경에서 먼저 검증하세요. 현재 운영 서버에서 바로 실행하지 마세요.

## 적용 범위

- 제공된 Python 기관용 R10.49.11 설치에만 적용합니다. 설치 폴더에 `deployment.json`이 있고, Python 수업 전용 Uvicorn 설치여야 합니다. 도구가 현재 판을 읽어 같은 판으로 전환합니다. Google 선택판에서도 기존 기관별 설정을 유지합니다.
- Git 체크아웃에서 `autograde-pilot --config …`로 시작하는 서버와 처음 설치하는 장비에는 이 절차를 적용하지 마세요. 기존 설치에 `install`, `init-admin`이나 학생 명단 가져오기를 반복하면 안 됩니다.
- 아래는 Bash 기준입니다. 설치를 소유하는 일반 사용자로 진행합니다. Python 3.12는 설치 경로 밖에 있어야 합니다. 두 Python 환경 모두 SQLite 3.37 이상이어야 합니다. 기존 Node.js, npm, Git, 채점 이미지, Docker와 HTTPS 연결을 먼저 확인하세요.
- macOS에서 Node.js 26.13.0과 로컬 HTTPS로 검증했습니다. Ubuntu 24.04와 WSL2는 해당 환경의 별도 인수 시험이 필요합니다. WSL2에서는 리눅스 파일 시스템 안에서 작업하세요. 이 묶음은 DNS나 Nginx를 변경하지 않습니다.

## 1. 수업 중에도 가능한 확인

운영자가 **별도 경로로 받은 ZIP의 SHA-256**과 내려받은 파일의 해시를 대조하세요. macOS는 `shasum -a 256 파일명.zip`, Ubuntu는 `sha256sum 파일명.zip`을 사용합니다. 같은 경로에서 받은 해시만으로 배포자를 확인할 수 없습니다. 출처가 확인된 ZIP을 설치 경로 밖의 비공개 폴더에 풀고 `README.md`가 있는 곳에서 진행하세요. 각 단계는 성공을 확인하고 다음으로 넘어갑니다.

```bash
umask 077
if [[ "$(uname -s)" == Darwin ]]; then
  shasum -a 256 -c SHA256SUMS
else
  sha256sum -c SHA256SUMS
fi
```

모두 OK일 때만 아래 `root`를 실제 설치 폴더의 절대 경로로 바꿉니다. 심볼릭 링크나 복사해 둔 설정 폴더는 사용할 수 없습니다.

```bash
root=/srv/autograde/classroom
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
python3.12 -ISB prepare.py --root "$root"
```

| 결과 | 다음 행동 |
| --- | --- |
| `upgrade-available` | 판과 현재·대상 릴리스가 올바른지 확인하고 아래에서 준비합니다. |
| `up-to-date` | 프로그램은 이미 전환됐습니다. 다시 풀지 마세요. 기동, 데이터 이전과 백업은 4단계에서 별도로 확인합니다. |
| 오류 | 작업을 멈추고 5단계를 확인합니다. 판 이름이나 원본 설치 기록을 임의로 바꾸지 마세요. |

```bash
python3.12 -ISB prepare.py --root "$root" --prepare "$PWD/prepared"
new="$PWD/prepared/Autograde-Institution-Python/source"
tool="$new/scripts/deploy/deploy.py"
```

`prepared`는 도구가 새로 만듭니다. 이미 존재하면 기존 파일을 보존하고 중단합니다. 여기까지는 수업 서버와 DB를 변경하지 않습니다. 새 프로그램, 가상환경, 포털 빌드, 백업과 DB 사본을 위한 공간을 확보하세요. 갱신 중 필요한 패키지 원본 또는 기관 캐시도 준비합니다.

## 2. 학생 접속을 중지하고 백업하기

제출과 채점이 모두 끝난 뒤 자동 재기동과 예약 작업을 일시 중지합니다. 수업·분반, 제출 수, 최신 점수와 이전 최고점 등 대조할 항목을 권한이 있는 운영자만 보도록 기록하세요. 교내 프록시의 학생 접속 제한은 점검이 끝날 때까지 유지하세요.

```bash
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running`이 `false`일 때만 진행합니다. 아래 `dest`는 설치 경로 밖에 미리 만든 비공개 백업 폴더로 바꿉니다. 접근 권한은 소유자 전용으로 제한하세요.

```bash
dest=/var/backups/autograde
python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

결과의 `result.archive`와 `result.sha256`을 별도로 보관하세요. **수업 백업의 해시**를 사용합니다. 이전 프로그램 원본, 구성, 키와 백업으로 격리된 복구 환경에서 수업을 열 수 있는지 먼저 확인하세요. 백업 이후 변경이 있었다면 다시 백업하세요.

## 3. 사본에서 이전을 검사하고 프로그램 전환하기

```bash
read -r -p "백업 archive 절대 경로 입력  " archive
read -r -p "별도 보관한 백업 sha256 입력  " digest
python3.12 -B "$tool" upgrade --profile "$profile" --source-root "$new" \
  --backup "$archive" --backup-sha256 "$digest"
```

새 프로그램이 DB 사본에서 이전과 재시작을 시험합니다. 결과의 `status`가 `upgraded`이고 `migration_rehearsal.verified`가 `true`인지 확인하세요. `started`와 `rollback_supported`는 모두 `false`입니다. 이때 원본은 아직 스키마 27입니다. `prepared`와 이전 버전이 있는 `releases`를 삭제하지 마세요.

## 4. 처음 시작한 뒤 수업 재개 판단하기

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

- `internal`과 `https` 각각 여덟 항목이 성공해야 합니다. 이 검사는 교실 좌석 시험이나 운영 승인까지 대신하지 않습니다.
- 교수자 MFA로 로그인하고 수업·분반, 제출 이력, 코드와 점수를 대조합니다. Google을 사용하면 기관에서 켠 기능과 실제 인증도 별도로 확인합니다.
- 전용 합성 수업에서 학생으로 로그인해 과제를 수령하고 Python 답안을 제출합니다. 교수자가 특정 답안에 의견을 남기면 해당 학생만 볼 수 있는지 확인하세요. 학생이 확인한 뒤 더 낮은 점수로 재제출하고 최신 점수와 이전 최고점, 이전 답안의 확인 시각을 대조합니다.
- 이상이 없으면 채점이 끝난 뒤 다시 중지하고, **새 버전의 백업**을 만듭니다. 새 터미널이라면 위에서 정의한 `root`, `profile`, `app`, `dest`를 다시 지정합니다.

```bash
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running`이 `false`인지 확인하고 다음을 실행합니다.

```bash
python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

새 백업 경로와 별도 보관한 새 해시를 입력해 임시 복원 검사를 실행하세요.

```bash
read -r -p "새 백업 archive 입력  " new_archive
read -r -p "새 백업 sha256 입력  " new_digest
"$root/.venv/bin/python" -I -m autograde.operations_cli rehearse-restore \
  "$new_archive" --sha256 "$new_digest" --compare-data-root "$root/data"
```

복원 검사가 성공한 경우에만 다시 시작합니다. 교내 좌석에서도 정상 접속을 확인한 뒤 예약 작업과 학생 접속을 재개하세요.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

## 5. 중단되거나 대조가 실패한 경우

| 상황 | 조치 |
| --- | --- |
| `backup_mismatch` | 수업 백업의 경로, 별도 기록한 해시와 마지막 쓰기 시점을 확인합니다. 현재 데이터가 바뀌었다면 다시 중지해 백업합니다. |
| `schema_source_unverified` 또는 `roster_initialization_missing` | 이전 버전에서 수업을 정상적으로 열 수 있는지와 초기화 기록을 확인합니다. 학생이나 DB 이력을 임의로 삭제하지 마세요. |
| `schema_rehearsal_failed` | 여유 공간, 중지 여부, 스키마 이력과 SQLite 무결성을 확인합니다. 중단으로 남은 `.verify-schema-*` 사본도 수업 정보로 보호합니다. |
| `student_publication_mismatch` | 학생이 확인한 의견이나 공개 내용이 달라집니다. 기존 데이터를 보전하고 최신 백업을 다시 대조합니다. |
| `run/upgrade.json`이 남음 | 아래의 중단 복구 절차를 따릅니다. 파일이나 프로그램 디렉터리를 수동으로 교체하지 마세요. |

중단된 전환은 서비스와 자동 시작을 중지한 상태에서 **설치 밖에 준비한 새 프로그램**으로만 복구합니다. 준비 폴더가 없으면 원래 사용한 검증된 ZIP의 내부 해시를 다시 대조하고 같은 판의 TAR를 별도 빈 비공개 폴더에 푼 뒤 그 안의 `Autograde-Institution-Python/source/scripts/deploy/deploy.py`를 `tool`로 지정합니다. 판이나 전환 기록을 확인할 수 없다면 진행하지 마세요.

```bash
python3.12 -B "$tool" recover-upgrade --profile "$profile"
```

`previous-restored`는 전환 도중 이전 프로그램이 복원된 상태입니다. 원인을 바로잡고 1단계부터 확인합니다. `switch-completed`는 프로그램 전환이 끝난 상태로 4단계로 갑니다. `no-pending-upgrade`는 처리할 중단 기록이 없다는 뜻입니다. 현재 판과 마지막 성공 단계를 다시 확인하세요.

복구 명령은 완료된 DB 이전을 취소하지 않습니다. 첫 기동 이후 문제가 생기면 쓰기를 막고 현재 자료를 보전합니다. 별도 격리 장비에서 백업 당시와 **같은 릴리스와 절대 데이터 경로**로 복원하고 이후 제출, 철회, 파기와 학생 확인 이력을 대조하세요. 기존 기록을 대조할 수 없는 경우에는 권한 검토가 끝날 때까지 학생에게 공개하지 마세요.
