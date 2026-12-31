# Autograde R10.49.63 · 새 장비로 모의 수업 복원하기

**기관 전산 담당자용 · 격리된 시험망 전용**

R10.49.62에서 R10.49.63으로 갱신을 마치고 **.63에서 새 백업을 만든 서버**를 같은 판으로 옮기는 절차입니다. 원본은 중지한 채 보존하고 새 장비 한 대에서만 복원합니다.

**미서명 내부 시험본입니다.** 모의 계정과 합성 과제만 사용하세요. 실제 학생 자료 사용, 실수업·운영 서버 적용, 학생 배포, 정식 서명과 승인 전 판매·외부 배포는 금지합니다. 설치 파일에 비공개 채점 자료가, 백업에 계정과 인증 정보가 들어 있습니다.

## 1. 시작 조건 확인

| 확인할 사항 | 계속할 수 있는 조건 |
| --- | --- |
| 원본 장비 | .63 갱신이 완료됐고 마지막 변경을 포함한 백업과 원본의 최신 자료를 대조할 수 있습니다. |
| 새 장비 | 운영체제·CPU·로그인 방식이 원본과 같습니다. 기존 `classroom.json`의 `installation_id`와 `install_dir` 절대 경로를 그대로 사용할 수 있습니다. 해당 경로에는 아직 아무것도 설치하지 않았습니다. |
| 접근 권한 | 설치 소유자인 일반 계정으로 두 장비에서 작업합니다. 인증서·개인키, 프록시와 필요시 Google 설정을 별도로 보호해 준비했습니다. |
| 복원 기준 | 백업 ID·지문을 별도 관리 대장에 기록할 수 있고, 중지한 원본의 `data` 전체를 백업과 별개로 보관할 수 있습니다. |

**다음 중 하나라도 해당하면 중단하세요.**

- 원본이 .62로 복귀했거나 갱신이 끝났는지 알 수 없습니다. 갱신 직전의 .62 백업만 있습니다.
- 원본을 반납·폐기했거나 원본의 최신 상태를 대조할 수 없습니다. 백업을 풀어 대조용 원본으로 쓰면 이후 삭제된 수업이나 철회한 권한이 되살아날 수 있습니다. 원본 분리 후 복원은 이 절차의 범위 밖입니다.
- 다른 설치 ID나 다른 경로로 바꿔야 합니다. 새 설치 경로에 이미 파일이 있거나 복원이 중단된 흔적이 있습니다. 파일을 지우거나 백업 기록을 고쳐 우회하지 마세요.

**도구를 구분하세요.** .62 설치 ZIP은 설치 재료로만 씁니다. .62용 Setup·Operate·최종 백업 도구와 대조 기록은 .63에 사용하지 않습니다. 교체한 서버에는 갱신 전 프로그램이 없으므로 .62로 복귀하는 명령을 실행하지 마세요.

두 장비에서 각각 전용 Bash 창을 사용합니다. 가상환경은 끄고 예시 경로를 심볼릭 링크가 없는 실제 절대 경로로 바꾸세요. **한 단계가 끝날 때마다 결과를 확인하고 오류가 있으면 다음 명령을 실행하지 마세요.**

## 2. 새 장비 · 설치 파일 세 개 준비

Python 3.12와 venv, Node.js 정식판 24.15 이상 24.x 또는 26.x, npm, Git, Nginx, 로컬 Docker와 원본과 같은 승인된 Linux 채점 이미지가 필요합니다. Ubuntu 24.04에서는 `python3.12-venv`와 ARM64의 `libatomic1`도 확인하세요. 서버 빌드에 필요한 고정 의존성의 공급 경로, 백업·최신 사본·임시 복원본을 위한 공간을 확보하세요.

### 입력 ZIP 선택

1. 교체 도구 `Autograde-Replacement-R10.49.63.zip`을 준비합니다.
2. 원본에 맞는 **.62 설치 ZIP 한 개**를 아래에서 골라 `previous`에 지정합니다. 통합 ZIP 대신 그 안의 `server/`에 있는 Compact ZIP 하나만 사용할 수도 있습니다. 이름을 바꾸지 마세요.
3. 갱신 원본 `Autograde-Portal-Update-R10.49.63.zip`을 준비합니다. 교체 도구가 이 파일에서 .63 서버를 읽습니다.

| 로그인 방식 · 장비 | .62 통합 ZIP | 대체할 수 있는 내부 ZIP |
| --- | --- | --- |
| 표준 · Ubuntu x86-64 | `Autograde-Classroom-R10.49.62-standard-ubuntu-amd64.zip` | `server/Autograde-Compact-standard-ubuntu-amd64.zip` |
| 표준 · Ubuntu ARM64 | `Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip` | `server/Autograde-Compact-standard-ubuntu-arm64.zip` |
| 표준 · Apple Silicon Mac | `Autograde-Classroom-R10.49.62-standard-macos-arm64.zip` | `server/Autograde-Compact-standard-macos-arm64.zip` |
| Google · Ubuntu x86-64 | `Autograde-Classroom-R10.49.62-google-ubuntu-amd64.zip` | `server/Autograde-Compact-google-ubuntu-amd64.zip` |
| Google · Ubuntu ARM64 | `Autograde-Classroom-R10.49.62-google-ubuntu-arm64.zip` | `server/Autograde-Compact-google-ubuntu-arm64.zip` |
| Google · Apple Silicon Mac | `Autograde-Classroom-R10.49.62-google-macos-arm64.zip` | `server/Autograde-Compact-google-macos-arm64.zip` |

아래는 Ubuntu x86-64 표준판 예시입니다. `helper`와 `kit`은 부모만 준비하고 두 폴더 자체는 만들지 마세요.

```bash
umask 077
replacement=/srv/media/Autograde-Replacement-R10.49.63.zip
helper=/srv/media/replacement-63
previous=/srv/media/62/Autograde-Classroom-R10.49.62-standard-ubuntu-amd64.zip
update=/srv/media/Autograde-Portal-Update-R10.49.63.zip
kit=/srv/media/kit-63
if command -v sha256sum >/dev/null
then sha256sum "$replacement" "$previous" "$update"
else shasum -a 256 "$replacement" "$previous" "$update"
fi
```

세 파일 각각의 SHA-256을 **별도 신뢰 경로로 받은 관리 대장**과 대조하세요. Compact ZIP을 선택했다면 해당 내부 ZIP의 지문을 사용합니다. 지문이 없거나 일치하지 않으면 중단하세요. 동봉한 `SHA256SUMS`는 압축을 푼 파일의 손상을 확인하는 용도입니다.

교체 도구 ZIP만 새 비공개 폴더에 풉니다. 이미 검증한 ZIP을 풀었다면 `helper`를 그 경로로 지정하고 압축 해제 명령만 건너뜁니다.

```bash
mkdir -m 700 "$helper" && unzip -q "$replacement" -d "$helper"
```

압축 해제가 끝났다면 내부 파일을 검사합니다.

```bash
(
  cd "$helper" || exit 1
  if command -v sha256sum >/dev/null
  then sha256sum -c SHA256SUMS
  else shasum -a 256 -c SHA256SUMS
  fi
)
```

`Autograde-Replacement.pyz`, `START.html`, `README.md`가 모두 일치하면 설치 파일을 만듭니다.

```bash
python3.12 -ISB "$helper/Autograde-Replacement.pyz" \
  --previous "$previous" --update "$update" --output "$kit" &&
python3.12 -ISB "$helper/Autograde-Replacement.pyz" --verify "$kit"
```

두 결과 모두 `ok=true`, `release=R10.49.63`이고 `edition`과 `target`이 원본 장비와 같아야 합니다. `kit`에는 **.63용 Compact ZIP, Autograde-Setup.pyz, Autograde-Operate.pyz** 세 개만 둡니다. .62와 파일명이 같으므로 폴더째 분리하세요. Compact ZIP은 그대로 둡니다. 이 검사는 파일만 대조하며 서버를 설치하거나 데이터를 복원하지 않습니다.

## 3. 원본 장비 · 마지막 백업과 최신 자료 사본 확보

**이 절만 원본 장비에서 실행합니다.** 담당 교수자와 새 제출을 닫고 진행 중인 채점과 저장을 마칩니다. 모의 학생의 접수번호·시각·코드, 최신 점수·이전 최고점, 성적과 자료의 공개 범위, IDE 저장본·확장 승인 이력을 기록합니다. **수업 보관**은 개인 자료를 파기하므로 실행하지 않습니다.

외부 쓰기와 자동 재기동을 막으세요. `root`는 기존 `install_dir`, `updater`는 별도 대장과 ZIP 전체 지문 및 내부 파일을 확인한 **.63 갱신 ZIP**의 압축 해제 폴더입니다. `vault`는 설치와 갱신 도구 밖에 있는 새 경로로 부모만 준비합니다.

```bash
umask 077
root=/srv/autograde/classroom
updater=/srv/media/unpacked-update-63
vault=/srv/backups/before-replacement-63
python3.12 -ESB "$root/source/scripts/deploy/deploy.py" stop --profile "$root/deployment.json" &&
python3.12 -ESB "$root/source/scripts/deploy/deploy.py" status --profile "$root/deployment.json" &&
python3.12 -ISB "$updater/maintain.py" --root "$root" upgrade-plan
```

`running=false`와 현재 설치판 R10.49.63의 `up-to-date`를 확인합니다. `upgrade-available`이면 **중단**합니다. 여기서는 갱신이나 복귀를 실행하지 않습니다. 이미 갱신 직후 백업했어도 마지막 변경을 담도록 중지 상태에서 별도 백업을 만듭니다.

```bash
python3.12 -ISB "$updater/classroom.py" backup --root "$root" --vault "$vault"
```

1. `backed-up`을 확인하고 `snapshot_id`, **`backup_sha256`**, `closure_sha256`, `plan_sha256`을 별도 대장에 기록합니다. 복원에 사용할 값은 백업 파일 자체의 **`backup_sha256`**입니다.
2. 백업 폴더와 **중지된 원본의 최신 `$root/data` 전체 사본**을 각각 보호해 새 장비로 옮깁니다. 숨김 파일, SQLite 부속 파일, Git 저장소와 VSIX도 포함합니다. 두 폴더는 새 설치 경로 밖에서 서로 겹치지 않게 두고 소유자만 접근하도록 합니다.
3. 원본은 중지 상태로 보존합니다. 이후 원본에 쓰기가 생기면 새 경로로 백업과 최신 자료 사본을 모두 다시 준비합니다. 백업과 최신 이력이 일치하지 않으면 진행하지 않습니다.

## 4. 새 장비 · .63 빈 설치 확인

**이제부터 새 장비에서만 실행합니다.** 2절의 Bash 창으로 돌아가세요. 같은 `installation_id`와 같은 `install_dir`을 지정한 원본 프로필, TLS 파일과 승인된 채점 이미지를 준비합니다. 기존 프록시를 사용한다면 아래 `check`와 `install` 명령에 모두 `--existing-proxy`를 추가하고 프록시 담당자가 포트와 인증서를 확인합니다.

```bash
profile=/srv/private/classroom.json
root=/srv/autograde/classroom
python3.12 -ISB "$kit/Autograde-Setup.pyz" check --profile "$profile" --kits "$kit"
```

설치판·CPU가 일치하고 조치와 별도 확인을 마쳤을 때만 계속합니다.

```bash
python3.12 -ISB "$kit/Autograde-Setup.pyz" install --profile "$profile" --kits "$kit" &&
python3.12 -ISB "$kit/Autograde-Setup.pyz" inspect --profile "$profile" --kits "$kit"
```

**관리자를 만들거나 서버를 시작하지 마세요.** 신규 수업용 안내가 표시되어도 복원 전에는 `$root/data`가 비어 있어야 합니다. 임의로 파일이나 잠금 기록을 삭제하지 마세요.

## 5. 새 장비 · 대조 연습 후 한 번만 복원

`latest`에는 중지한 원본에서 복사한 `state.sqlite3`가 있는 폴더를 지정합니다. 새 설치의 빈 `data` 또는 백업을 풀어 만든 폴더를 지정하면 안 됩니다. ID와 지문은 3절의 독립 대장에서 읽으세요.

```bash
received=/srv/received/backup
latest=/srv/received/latest/data
read -r -p '대장의 snapshot_id  ' sid &&
read -r -p '대장의 backup_sha256  ' digest &&
archive="$received/autograde-backup-$sid.tar.gz" &&
python3.12 -ISB "$kit/Autograde-Operate.pyz" rehearse \
  --profile "$profile" --kits "$kit" --archive "$archive" \
  --sha256 "$digest" --compare-data-root "$latest"
```

`rehearsed`와 대장에 기록한 백업 ID가 일치하는지 확인합니다. 가입·수강·좌석, 과제·공식 제출·채점·공개, 자료·파기 이력, IDE 코드 저장본·확장 승인 및 배포 대조를 확인하세요. 불일치가 있으면 멈춥니다.

**다음 명령은 새 장비에 데이터를 씁니다.** 담당자가 대조 결과를 확인한 뒤에만 실행합니다.

```bash
python3.12 -ISB "$kit/Autograde-Operate.pyz" restore \
  --profile "$profile" --kits "$kit" --archive "$archive" \
  --sha256 "$digest" --compare-data-root "$latest" --confirm "$sid"
```

`restored`와 같은 백업 ID를 확인합니다. 서버는 아직 중지 상태입니다. 다시 연결된 Next.js 분반 수는 전체 수업 수와 다를 수 있습니다. 결과가 불분명하면 복원을 반복하지 말고 두 장비와 백업을 보존합니다.

## 6. 새 장비 · 새 백업을 대조한 뒤 기동

복원 과정에서 인증 상태가 바뀝니다. 새 장비에서 첫 기동 전에 다시 백업합니다. 아래 `--destination`에는 **미리 만든** 소유자 전용 폴더를 지정합니다.

```bash
fresh=/srv/backups/after-replacement-63
mkdir -m 700 "$fresh" &&
python3.12 -ISB "$kit/Autograde-Operate.pyz" backup \
  --profile "$profile" --kits "$kit" --destination "$fresh"
```

`backed_up`을 확인하고 새 백업 ID·파일명·SHA-256을 대장에 따로 기록합니다. 이번에는 **새 장비의 현재 데이터**와 대조합니다.

```bash
read -r -p '새 백업 파일명  ' new_file &&
read -r -p '새 백업 파일 SHA-256  ' new_digest &&
python3.12 -ISB "$kit/Autograde-Operate.pyz" rehearse \
  --profile "$profile" --kits "$kit" --archive "$fresh/$new_file" \
  --sha256 "$new_digest" --compare-data-root "$root/data"
```

`rehearsed`와 새 백업 ID가 일치하면 설치된 서버의 경로를 지정합니다.

```bash
deploy="$root/source/scripts/deploy/deploy.py"
installed="$root/deployment.json"
```

**Google 연동판만** `$root/google-oauth.local.json`을 소유자 전용으로 준비하고 아래 로컬 설정 검사를 통과하세요. 외부 Google 인증은 별도 점검 대상입니다.

```bash
python3.12 -ESB "$deploy" check-google --profile "$installed"
```

표준판과 설정 확인을 마친 Google 연동판은 격리망에서 새 서버만 시작합니다.

```bash
python3.12 -ESB "$deploy" start --profile "$installed" &&
python3.12 -ESB "$deploy" status --profile "$installed"
```

`running=true`를 확인합니다. 기존 프록시는 담당자와 함께 웹·API 주소와 인증서, 접근 범위를 확인합니다. **별도 Nginx를 사용하도록 승인된 경우만** `python3.12 -ESB "$deploy" proxy-start --profile "$installed"`를 실행하세요. 기존 프록시와 중복 기동하지 마세요.

```bash
python3.12 -ESB "$deploy" check --profile "$installed" &&
python3.12 -ISB "$kit/Autograde-Operate.pyz" status --profile "$profile" --kits "$kit"
```

## 7. 교수자와 함께 확인

- **접속과 권한** · 내부·HTTPS 점검과 `ready`를 확인합니다. 시험 PC에서 교수자와 학생 포털을 각각 엽니다. 기존 로그인과 수령 코드가 만료됐는지 확인하고 새로 인증합니다. 수강 분반과 철회 상태, 자료·성적 공개 범위, IDE 작업 저장본과 확장 이력을 대조합니다.
- **기존 기록** · 같은 모의 과제에서 원본과 접수번호, 제출 시각, 코드, 최신 점수와 이전 최고점을 대조합니다. 재로그인하면 이전 창의 전송 키가 사라지므로 과거 제출은 **제출 이력**으로 확인합니다.
- **재제출** · 새 답안을 한 번 제출합니다. 학생과 교수자 화면에서 같은 새 접수번호가 한 건만 늘고 최신 점수와 이전 최고점이 구분되는지 확인합니다. 예를 들어 기존 최고 100점 이후 60점 답안을 제출했다면 최신 60점, 이전 최고 100점입니다.
- **접수 조회** · 별도 준비한 VS Code용 Autograde 0.5.39 시험판에서 전송 후 **접수 확인 필요**가 보이면 같은 창의 **접수 여부 확인**을 선택합니다. 조회만으로 접수와 채점 요청이 늘지 않아야 합니다. **같은 요청으로 다시 보내기**는 실제 전송입니다. 조회 기회가 없었다면 해당 항목은 미점검으로 기록하세요.

결과를 대장에 남기고 원본은 보존하세요. 두 서버에서 동시에 제출을 받지 않습니다. 이 절차의 완료는 실수업 개시나 판매 승인을 의미하지 않습니다.

## 중단 시 대처

| 증상 | 조치 |
| --- | --- |
| 파일 대조 실패 | .62 설치 재료와 .63 갱신 ZIP, 교체 도구의 지문·파일명·판·CPU를 확인합니다. 동명 파일을 덮어쓰지 마세요. |
| `version`, `fresh`, `integrity` | 설치 ID와 절대 경로, 서버 판, 빈 설치 상태를 대조하세요. 기존 설치와 잠금 파일을 보존합니다. |
| `roster_changed`, `roster_unavailable` | 수강 변경 시각과 최신 사본의 완전성·권한을 확인합니다. 원본에 쓰기가 있었다면 중지하고 새 백업과 최신 사본을 함께 준비합니다. |
| `ide_incomplete`, `result_changed`, 이력 불일치 | 원본·백업·새 장비를 보존하고 기동을 보류합니다. 공식 제출, VSIX와 승인·철회 이력 및 저장본의 기준 시점을 확인합니다. |
| 기동 실패 또는 점수 불일치 | 새 접수를 닫고 자동 재기동을 막습니다. 마지막 완료 단계와 오류 코드만 공유하세요. 토큰·비밀번호·요청 키·인증 파일·DB·학생 자료를 전송하지 않습니다. |
