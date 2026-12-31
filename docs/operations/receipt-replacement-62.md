# R10.49.62 수업 서버를 새 장비에 복원하기

**기관 전산 담당자용 · 격리된 모의 수업 전용**입니다. 기존 서버가 R10.49.61에서 R10.49.62로 갱신됐고, 그 서버의 최신 자료를 별도로 대조할 수 있을 때 사용합니다. 설치 파일을 만드는 과정과 수업 데이터를 복원하는 과정은 별개입니다. 원본 장비는 복원과 재제출 확인이 끝날 때까지 중지한 채 보존하세요.

이 도구는 미서명 내부 시험본입니다. 실제 학생 자료를 넣거나 운영 서버에 적용하지 마세요. 설치 파일에는 비공개 채점 자료가, 백업에는 계정과 인증 자료가 포함됩니다. 학생에게 전달하지 마세요.

## 1. 진행할 수 있는지 확인

| 준비물 | 확인할 항목 |
| --- | --- |
| 별도 복원 도구 | `Autograde-Replacement-R10.49.62.zip`을 준비합니다. |
| 이전 판 설치 원본 | .61 서버 ZIP 한 개 또는 그 안의 .61 Compact ZIP 한 개가 필요합니다. 표준판은 `standard`, Google 연동판은 `google`입니다. |
| 갱신 원본 | `Autograde-Portal-Update-R10.49.62.zip`과 중지한 원본 장비에서 사용할 해당 ZIP의 압축 해제 폴더가 필요합니다. |
| 설치 설정 | 기존 `classroom.json`, 설치 ID, 설치 절대 경로, 인증서·개인키, 프록시 설정과 해당 시 Google 설정을 확보합니다. |
| 수업 데이터 | .62로 갱신한 **뒤** 마지막 수업 변경까지 반영한 백업, 별도 대장의 백업 번호·SHA-256, 중지한 원본의 최신 `data` 전체 사본이 필요합니다. 아래 3절에서 준비합니다. |

**중지할 경우**　원본 서버가 아직 .61이거나 .61로 복귀했다면 해당 판의 복원 절차를 사용하세요. .61에서 만든 갱신 직전 백업은 .62에서 사용할 수 없습니다. 최신 원본 사본을 확보할 수 없으면 백업을 풀어 대신 사용하지 마세요. 나중에 철회한 권한이나 삭제한 수업이 복원될 수 있습니다. .61용 최종 백업 도구와 기록도 이 절차에 사용하지 않습니다.

새 장비는 원본과 같은 판·운영체제·CPU 조합을 선택합니다. 지원 대상 이름은 Apple Silicon Mac의 `macos-arm64`, Ubuntu 24.04의 `ubuntu-amd64` 또는 `ubuntu-arm64`입니다. 설치 소유자인 일반 계정에서 Python 3.12와 venv, Node.js 안정판 24.15 이상 24.x 또는 26.x, npm, Git, Nginx, 로컬 Linux 컨테이너를 실행할 Docker와 원본 설정에 맞는 승인된 채점 이미지를 준비하세요. Ubuntu는 `python3.12-venv`, ARM64에서는 `libatomic1`도 확인합니다. 서버와 임시 복원본, 빌드와 백업을 위한 디스크 공간을 확보하세요.

## 2. 새 장비에서 .62 설치 파일 세 개 만들기

기관이 별도 경로로 확인한 SHA-256과 복원 도구 ZIP, .61 입력 ZIP, .62 갱신 ZIP의 **각 파일 전체**를 대조하세요. Linux에서는 `sha256sum`, Mac에서는 `shasum -a 256`을 사용합니다. 신뢰할 대조값이 없거나 하나라도 다르면 중지하세요. 동봉된 지문 목록은 압축 해제 후 파일 손상을 찾는 데 사용합니다.

복원 도구 ZIP만 새 비공개 폴더에 풉니다. 아래는 Ubuntu x86-64 표준판 예시입니다. 모든 경로를 실제 절대 경로로 바꾸세요. 심볼릭 링크를 거치지 않고 같은 장비에서 같은 Bash 창을 사용합니다. 입력 파일 이름을 유지하고 `kit`은 부모만 있고 아직 존재하지 않는 경로로 지정합니다.

```bash
umask 077
helper=/srv/media/replacement-62
previous=/srv/media/61/Autograde-Server-R10.49.61-standard-ubuntu-amd64.zip
update=/srv/media/updates/Autograde-Portal-Update-R10.49.62.zip
kit=/srv/media/kit-62
(
  cd "$helper" || exit 1
  if command -v sha256sum >/dev/null
  then sha256sum -c SHA256SUMS
  else shasum -a 256 -c SHA256SUMS
  fi
)
```

모두 통과한 경우에만 계속합니다. .61 안쪽 ZIP을 쓴다면 위 예시에서 `previous=/srv/media/61/Autograde-Compact-standard-ubuntu-amd64.zip`으로 바꾸세요. 다른 판이나 CPU를 쓰는 경우 두 이름의 뒷부분을 해당 조합에 맞춥니다.

```bash
python3.12 -ISB "$helper/Autograde-Replacement.pyz" \
  --previous "$previous" --update "$update" --output "$kit" &&
python3.12 -ISB "$helper/Autograde-Replacement.pyz" --verify "$kit"
```

두 명령에서 `ok`가 참이고 `release`가 `R10.49.62`인지, `edition`과 `target`이 선택한 판과 장비에 맞는지 확인합니다. `kit`에는 .62용 `Autograde-Compact-…zip`, `Autograde-Setup.pyz`, `Autograde-Operate.pyz` 세 개만 있어야 합니다. 안쪽 ZIP 이름은 .61과 같으므로 폴더를 분리하고 압축을 풀지 마세요. 설정과 백업도 이 폴더 밖에 둡니다. 검증은 파일 대조까지만 수행합니다. 설치와 채점, 외부 접속, 완전한 오프라인 운영은 별도로 시험해야 합니다.

## 3. 원본 장비에서 마지막 변경까지 보존

**이 절만 원본 장비**에서 실행합니다. 새 접수를 닫고 저장과 채점을 마칩니다. 교수자와 함께 모의 학생의 제출 시각·코드·점수·이전 최고점, 자료 공개 범위, IDE 저장본과 확장 승인 이력을 기록합니다. **수업 보관은 개인 정보를 파기하므로 누르지 마세요.** 외부 쓰기와 자동 재기동을 중지합니다. systemd 등으로 관리한다면 해당 서비스와 재기동 타이머를 먼저 멈춥니다.

```bash
umask 077
root=/srv/autograde
updater=/srv/media/unpacked-update-62
vault=/srv/backups/before-replacement-62
python3.12 -ESB "$root/source/scripts/deploy/deploy.py" stop --profile "$root/deployment.json" &&
python3.12 -ESB "$root/source/scripts/deploy/deploy.py" status --profile "$root/deployment.json" &&
python3.12 -ISB "$updater/maintain.py" --root "$root" upgrade-plan
```

`running=false`와 현재 설치판 R10.49.62의 `up-to-date`를 확인하세요. `updater`는 검증한 .62 갱신 ZIP을 푼 경로입니다. `vault`는 설치와 갱신 도구 밖의 새 경로로 부모 폴더만 미리 준비합니다.

```bash
python3.12 -ISB "$updater/classroom.py" backup --root "$root" --vault "$vault"
```

1. `backed-up`을 확인하고 `snapshot_id`, **backup_sha256**, `closure_sha256`을 별도 대장에 기록합니다. 복원에는 백업 파일의 `backup_sha256`을 사용합니다. `plan_sha256`은 작업 계획 지문입니다.
2. 백업 폴더와 **중지한 원본의 `$root/data` 전체**를 각각 별도로 보호해 새 장비로 옮깁니다. 자료 사본에는 숨김 파일과 DB 부속 파일, Git 저장소, VSIX를 포함합니다. 파일을 임의로 지우지 마세요. 백업과 최신 사본은 설치 경로 밖에서 서로 겹치지 않는 소유자 전용 폴더에 둡니다.
3. 이후 원본에 변경이 생겼다면 새 경로에서 백업과 최신 사본 준비를 다시 진행합니다. 최신 여부나 수업 파기 이력을 확인할 수 없으면 복원을 중단합니다.

## 4. 새 장비에 빈 서버 설치

이제부터는 **새 장비**에서 2절의 `kit`을 사용합니다. 원래 `classroom.json`의 `install_dir`과 같은 절대 경로가 새 장비에 아직 없어야 합니다. 원래 프로필에 지정한 TLS 파일과 채점 이미지도 준비합니다. 기존 프록시를 쓰기로 한 경우에만 `check`와 `install` 모두에 `--existing-proxy`를 추가합니다. 이 경우 프록시 담당자가 외부 포트와 인증서를 직접 점검합니다.

```bash
profile=/srv/private/classroom.json
root=/srv/autograde
python3.12 -ISB "$kit/Autograde-Setup.pyz" check --profile "$profile" --kits "$kit"
```

설치판과 CPU가 맞고 조치할 항목이 없는지 확인합니다. 별도 확인 항목도 해결하고 진행하세요.

```bash
python3.12 -ISB "$kit/Autograde-Setup.pyz" install --profile "$profile" --kits "$kit" &&
python3.12 -ISB "$kit/Autograde-Setup.pyz" inspect --profile "$profile" --kits "$kit"
```

**여기서 멈추세요.** 새 수업용 관리자 생성 안내가 보여도 계정을 만들거나 서비스를 시작하지 마세요. 복원 대상의 `data`가 비어 있고 새 설치 설정이 그대로여야 합니다. 기존 설치나 중단된 설치를 지워 빈 경로로 만들지 마세요.

## 5. 새 장비에서 복원 연습 후 실제 복원

`archive`에는 옮긴 백업 파일, `digest`에는 대장의 **backup_sha256**, `latest`에는 중지한 원본의 `state.sqlite3`가 들어 있는 최신 자료 사본 폴더를 지정합니다. 설치 경로 안의 빈 `data`와 구분하세요.

```bash
archive=/srv/received/backup/autograde-backup-실제백업번호.tar.gz
digest=대장에기록한백업파일의64자리SHA256
latest=/srv/received/latest/data
python3.12 -ISB "$kit/Autograde-Operate.pyz" rehearse \
  --profile "$profile" --kits "$kit" --archive "$archive" \
  --sha256 "$digest" --compare-data-root "$latest"
```

`rehearsed`가 나오면 백업 ID를 대장과 대조합니다. 가입·수강 기록, 공식 접수·채점·공개, IDE 저장본·확장 등록과 배포 건수를 확인합니다. 빠지거나 어긋난 항목이 있으면 중지하세요. **아래 명령은 새 장비의 빈 설치에 데이터를 씁니다.** 확인한 백업 ID를 `sid`에 넣어 한 번 실행하세요.

```bash
sid=대장과복원연습에서확인한백업ID
python3.12 -ISB "$kit/Autograde-Operate.pyz" restore \
  --profile "$profile" --kits "$kit" --archive "$archive" \
  --sha256 "$digest" --compare-data-root "$latest" --confirm "$sid"
```

`restored`와 백업 ID를 확인합니다. 다시 연결된 Next.js 분반 수는 전체 수업 수와 다를 수 있습니다. 서버는 아직 중지 상태입니다. 결과가 불확실하면 복원을 반복하지 말고 원본·백업·새 설치를 보존하세요.

## 6. 새 백업과 모의 수업 확인

복원하면서 세션과 인증 상태가 변경됩니다. 기동하기 전에 새 장비의 백업과 복원 연습을 진행합니다. 아래 `--destination`은 위의 `--vault`와 달리 **미리 만든** 전용 폴더를 받습니다.

```bash
fresh=/srv/backups/after-replacement-62
mkdir -m 700 "$fresh" &&
python3.12 -ISB "$kit/Autograde-Operate.pyz" backup \
  --profile "$profile" --kits "$kit" --destination "$fresh"
```

`backed_up`과 새 백업 ID·파일명·SHA-256을 별도 대장에 기록합니다. 새 백업을 대조할 때는 **새 장비의 데이터**를 사용합니다.

```bash
new_archive="$fresh/autograde-backup-새백업번호.tar.gz"
new_digest=새백업의64자리SHA256
python3.12 -ISB "$kit/Autograde-Operate.pyz" rehearse \
  --profile "$profile" --kits "$kit" --archive "$new_archive" \
  --sha256 "$new_digest" --compare-data-root "$root/data"
```

통과하면 격리망에서만 기동합니다. 먼저 새 장비의 실행 경로를 지정합니다. `profile`은 설치에 사용한 `classroom.json`, `installed`는 설치된 서버의 `deployment.json`입니다.

```bash
deploy="$root/source/scripts/deploy/deploy.py"
installed="$root/deployment.json"
```

**Google 연동판만** 보호한 설정을 `$root/google-oauth.local.json`에 소유자 전용 권한으로 준비한 뒤 아래 명령을 실행하세요. 이 명령은 로컬 설정을 확인합니다. 실제 Google 로그인은 별도로 점검합니다.

```bash
python3.12 -ESB "$deploy" check-google --profile "$installed"
```

표준판과 설정 확인을 마친 Google 연동판은 다음 명령으로 시작합니다.

```bash
python3.12 -ESB "$deploy" start --profile "$installed" &&
python3.12 -ESB "$deploy" status --profile "$installed"
```

`running=true`를 확인합니다. 기존 프록시는 담당자와 웹·API 주소, 인증서, 접근 범위를 확인합니다. 별도 프록시가 필요하고 새 장비에서 독립 Nginx 사용이 승인됐다면 `python3.12 -ESB "$deploy" proxy-start --profile "$installed"`를 실행합니다. 기존 프록시와 중복 기동하지 마세요.

```bash
python3.12 -ESB "$deploy" check --profile "$installed" &&
python3.12 -ISB "$kit/Autograde-Operate.pyz" status --profile "$profile" --kits "$kit"
```

1. 내부·HTTPS 점검과 `ready`를 확인하고 실습실 PC에서 교수자와 학생 포털을 각각 엽니다.
2. 이전 세션·수령 코드가 만료됐는지 확인합니다. 관리자는 MFA로 다시 로그인하고 학생은 새로 인증합니다. 계정 권한, 수강 분반, 자료·성적 공개 범위와 철회 상태를 대조합니다.
3. 같은 모의 과제의 이전 제출 시각과 소스, 점수, IDE 저장본 및 확장 이력을 대조합니다. 새 답안을 한 번 제출하고 학생·교수자 양쪽에서 새 접수가 한 건 늘고 최신 점수와 이전 최고점이 구분되는지 확인합니다.
4. 불일치하면 새 접수를 닫고 원본과 새 장비의 기록을 보존합니다. 원본 서버와 복원한 서버에서 동시에 제출을 받지 마세요.

## 문제가 생겼을 때

| 증상 | 조치 |
| --- | --- |
| 파일 대조 실패 | .61 원본과 .62 갱신본, 도구의 지문과 판·CPU를 다시 확인합니다. 서로 다른 버전의 동명 파일을 섞지 마세요. |
| `version` 또는 `fresh` | 백업을 만든 설치 ID와 판, 절대 경로, 관리자 생성·기동 전 상태를 확인합니다. 기존 자료를 지워 해결하지 마세요. |
| `roster_changed`, `roster_unavailable` | 수강 변경 시점과 원본의 쓰기 중지 여부, 최신 DB 전체 사본 및 읽기 권한을 확인합니다. |
| `ide_incomplete`, `result_changed`, 이력 불일치 | 원본과 백업의 기준 시점, 승인·철회 이력, VSIX와 저장본을 확인합니다. 새 서버를 기동하지 마세요. |
| 보고서가 없거나 명령이 중단됨 | 마지막으로 확인된 단계와 오류 코드만 담당자에게 전달합니다. 비밀번호·토큰·개인키·DB·학생 자료는 전송하지 마세요. |
