# Ubuntu 24.04 수업 서버 교체와 복원

**Python 기관 검토판 `f199b2ad85c3`의 수업을 새 장비로 옮기는 절차입니다.** 전산 담당자는 원본 A를 멈추고 교체 장비 B에서 복원합니다. 교수자는 공개 전에 학생별 점수와 자료, 재제출을 확인합니다. 전환하는 동안 A와 B에서 동시에 제출을 받지 마세요.

[현장 인수 점검표](../testing/assets/seat139/restore.html) · [수령과 서명 확인](ubuntu-board.md) · [검증 범위와 남은 과제](../testing/ubuntu-board-restore.md)

| 순서 | 장비 | 진행 조건 |
| --- | --- | --- |
| 1. 준비 | A와 B | 같은 설치판·기관·CPU·경로를 확인하고 기록용 폴더를 분리합니다. |
| 2. 마지막 백업 | A | `source` 점검에서 `next=target`을 확인합니다. |
| 3. 복원 전용 설치 | B | 별도 복원 준비 도구로 `restore_pending=true`인 빈 서버를 만듭니다. |
| 4. 대조와 복원 | B | `target`에서 `next=restore` 확인 후 복원을 한 번 실행합니다. `restored`에서 `next=private_lesson`을 확인합니다. |
| 5. 모의 수업 | B | 새 접속, 기존 기록, 자료 권한과 재제출을 검증합니다. B의 새 백업을 확인한 뒤 기관 담당자가 공개를 결정합니다. |

**현장 점검표**는 별도 전달받은 지문과 일치하는 `Autograde-Ubuntu-Restore-f199b2ad85c3.html`을 내려받아 브라우저에서 엽니다. **작업 절차와 명령**에 표시된 운영 ZIP, `Autograde-Transfer.pyz`, 복원 준비 도구의 SHA-256을 기관이 승인한 값 및 실제 파일과 대조합니다. 점검표는 명령을 보여 주며 설치·복원은 담당자가 터미널에서 수행합니다.

**기록 대조**에서 각 단계가 성공할 때마다 별도 대장의 `report_sha256` 64자와 `--report`로 만든 JSON 원본을 순서대로 넣습니다. 줄바꿈을 바꾸거나 파일을 편집기로 다시 저장하지 마세요. 터미널 출력, 백업, 성적 CSV는 선택하지 않습니다. `source`가 일치하면 **작업 절차**의 3단계에 해당 CPU와 로그인 방식에 맞는 점검 명령이 표시됩니다. 아래 명령과 화면 명령은 같은 작업이므로 한쪽에서만 진행하세요.

**원본의 최신 자료를 읽을 수 없다면 여기서 멈추세요.** 이 절차는 정지한 원본의 최신 `data` 전체와 백업을 함께 대조합니다. 최신 파기·권한 이력을 알 수 없는 사고는 마지막 검증 백업과 별도 보관 기록을 담당자에게 인계하고 수업 공개를 보류하세요. 버전 갱신, 판 변경, 다른 설치 경로로의 이전은 이 절차의 범위 밖입니다.

## 1. 장비와 작업 공간 준비

- A와 B는 서로 다른 Ubuntu 시스템 식별자를 가져야 합니다. 같은 CPU 종류, 같은 포털 ZIP과 로그인 방식, 같은 `installation_id`, **동일한 설치 절대 경로**, 같은 채점 이미지 지문과 루브릭 설정을 확인합니다. 같은 PC의 다른 폴더에서는 이 시험을 할 수 없습니다.
- [통합 수령 절차](ubuntu-board.md)의 서명 확인과 `Receive.pyz prepare`까지 마칩니다. B에는 새 `autograde-new` 폴더를 사용합니다. 일반 신규 설치의 **새 설치, 첫 관리자 등록, 시작** 단계는 진행하지 않습니다.
- 양쪽에서 서명 확인을 거친 `Autograde-Ubuntu-Operations-f199b2ad85c3.zip`을 설치 경로 밖의 비공개 폴더에 풉니다. 이전 판의 운영 도구와 기록을 섞지 마세요. B에는 `Autograde-Restore-Setup-f199b2ad85c3.pyz`도 별도로 받아 `autograde-new`의 **상위 폴더**에 둡니다. 도구의 SHA-256을 발행 담당자에게 별도 경로로 받은 값과 비교합니다.
- B는 승인된 시험 좌석만 접근하도록 유지합니다. 두 장비에 백업, 최신 사본, 복원 연습과 실제 복원을 위한 여유 공간을 확보하세요. 설치 전용 일반 계정에서 기본 로컬 Docker와 고정한 채점 이미지를 사용할 수 있어야 합니다. 원격 Docker 컨텍스트는 지원하지 않습니다.
- 각 장비에서 **운영 ZIP을 푼 뒤 `Autograde-Transfer.pyz`가 있는 폴더**를 열고 Bash에서 아래를 한 번 실행합니다. 이후 같은 장비의 단계는 같은 터미널에서 순서대로 진행하세요. 오류가 나거나 기대한 값이 다르면 다음 명령을 실행하지 마세요.

```bash
umask 077
sha256sum -c SHA256SUMS
sha256sum Autograde-Transfer.pyz
tool="$PWD/Autograde-Transfer.pyz"
read -r -p 'A와 B에서 동일한 설치 절대 경로 > ' root
cli="$root/source/scripts/deploy/deploy.py"
profile="$root/deployment.json"
vault=$(mktemp -d "$HOME/server-transfer.XXXXXXXX")
printf '이 장비의 전용 폴더 %s\n' "$vault"
check_move() {
    /usr/bin/python3.12 -ISB "$tool" "$1" --root "$root" --archive "$archive" \
        --sha256 "$pin" --report "$vault/$1.json" "${@:2}"
}
```

`$vault`는 장비별로 다른 경로입니다. 설치 폴더·준비 폴더 밖에 있는지 확인합니다. `$root`에는 심볼릭 링크나 `..`가 없는 실제 절대 경로를 입력합니다. 모든 단계의 `--report`는 새 파일만 받습니다. 재검사할 때는 기존 자료를 보존하고 `check_move` 함수의 `--report` 경로에 새 이름을 지정하세요. 이후 단계의 `--previous`와 대장 지문도 새 기록에 맞춰야 합니다.

## 2. A에서 마지막 백업을 확정하고 인계

1. 교수자가 제출을 마감합니다. 채점 대기가 끝나면 **학기 정산**에서 같은 분반의 최신 점수와 최고점 CSV를 각각 받습니다. 실제 전환 전에 합성 수업으로 연습하세요. 확인용 합성 학생 두 명 중 한 명만 제출하고, 0점과 미입력, 개인 자료, 공개·회수한 시험지, 강의자료의 예상 상태를 기록합니다. 모든 자료는 기관이 승인한 비공개 저장소에서 관리합니다.
2. 포털·IDE의 새 접근, 자료 다운로드, 채점기, 예약 백업과 다른 쓰기를 중지합니다. 자동 시작을 등록했다면 전산 담당자가 해당 설치 계정의 `autograde-portal@<사용자명>.service`만 중지·비활성화합니다. 수동 운영이면 기존 종료 절차를 따릅니다. 학교 프록시와 다른 서비스를 일괄 중지하지 마세요.
3. 서비스 중지와 백업을 확인합니다.

```bash
python3.12 -ESB "$cli" status --profile "$profile"
```

`result.running=false`이고 자동 시작이 해제된 상태에서 실행합니다.

```bash
python3.12 -ESB "$cli" backup --profile "$profile" --destination "$vault"
```

`result.backup=completed`이면 백업 파일, `snapshot_id`, 백업의 `sha256`을 별도 대장에 기록합니다.

```bash
read -r -p 'A에서 생성한 백업 파일 절대 경로 > ' archive
read -r -p '백업 생성 결과의 sha256 > ' pin
check_move source
```

세 단계에서 각각 터미널 출력의 `ok=true`, `version=2`, 판·로그인 방식과 `publication_checks`를 확인합니다. 성적표(`grades`), 개인 자료(`materials`), 시험지(`exams`), 실습 결과(`results`), 강의 콘텐츠(`content`)가 모두 `true`여야 합니다. 자료가 없는 경우에도 일치할 수 있어 교수자가 기대한 공개 상태와 건수를 별도로 확인합니다.

`next=target`이면 **source 결과의 `report_sha256`**과 `counts`의 접수(`receipts`), 채점 결과(`results`), 공개 결과(`published`)를 대장에 남깁니다. 현장 점검표에서 `source.json`을 대조하고 표시된 판과 CPU, 건수를 확인합니다. 접수·채점·공개 건수가 서로 다르면 미채점이나 공개 보류 사유를 확인합니다.

A를 멈춘 상태로 아래 자료를 B의 전용 폴더에 전달합니다. 기관 승인 암호화 전송 수단을 사용하고 B의 설치 계정만 접근하도록 합니다. 폴더 권한은 700, 백업과 점검 기록은 600으로 유지합니다. B에서 사용하는 `source.json`과 `target.json`은 설치 계정 소유, 권한 **0600**인 일반 파일이어야 합니다. 읽기 전용 보관본(0400)은 별도로 두세요. 하드 링크와 심볼릭 링크는 사용할 수 없습니다.

| A에서 보낼 자료 | B에 둘 위치 |
| --- | --- |
| 방금 대조한 백업 파일 | `$vault/backup.tar.gz` |
| A의 `$vault/source.json` 원본 | `$vault/source.json` |
| 정지한 A의 `$root/data` 전체. 숨김 파일과 빈 폴더 포함 | `$vault/reference` 바로 아래에 `state.sqlite3`가 있어야 합니다. |

백업을 풀어 최신 사본을 만들지 마세요. B의 `$root/data`에는 아무것도 복사하지 않습니다. 인계 후 A에서 쓰기가 발생하면 마지막 백업과 대조를 다시 진행하세요.

## 3. B를 빈 복원 대기 상태로 설치

**통합 수령판의 설정 파일 위치**를 먼저 확인하세요. 운영 ZIP 안의 범용 `TRANSFER.md`에서 안내하는 직접 설치 명령 대신 이 절차를 사용합니다.

| 용도 | 경로 |
| --- | --- |
| 설치 전 B의 설정 파일 | `autograde-new/classroom-setup/classroom.local` |
| 준비한 배포 소스 | `autograde-new/classroom-setup/Autograde-Institution-Python/source` |
| 설치 후 관리 명령의 `--profile` | `$root/deployment.json` |
| 설치 후 관리 명령의 실행 파일 | `$root/source/scripts/deploy/deploy.py` |

B의 터미널에서 `autograde-new`로 이동합니다. 다음은 **표준판 ARM64** 예시입니다. Google 연동판이면 `edition=google`, Intel·AMD 64비트면 `arch=amd64`로 바꿉니다. A와 같은 조합인지 확인하세요.

```bash
read -r -p '서명 확인 후 생성한 autograde-new 절대 경로 > ' kit
cd "$kit"
sha256sum -c SHA256SUMS
sha256sum ../Autograde-Restore-Setup-f199b2ad85c3.pyz
edition=standard
arch=arm64
portal="Autograde-Portal-$edition.zip"
runtime="Autograde-Runtime-$arch.zip"
```

처음 준비할 때만 `START.html`의 **설정 파일 준비 → 채점 이미지 등록 → 설치 전 점검**을 아래와 같이 실행합니다. **설치 상태 확인**부터는 이 가이드의 복원 전용 도구를 사용하세요.

이미 새 장비에서 작업을 시작했다면 `classroom-setup`을 보존하고 `prepare`를 반복하지 마세요. 복원 전용 설치까지 시도했다면 일반 설치의 `preflight`는 복원 대기 상태를 거부합니다. 이 경우 아래의 `archive=`로 시작하는 블록부터 실행해 전용 도구의 `inspect` 결과를 확인하세요.

```bash
python3.12 -ISB Autograde-Install.pyz prepare --archive "$portal" --runtime "$runtime" \
    --directory classroom-setup
```

`classroom-setup/classroom.local`만 JSON 형식으로 편집합니다. `installation_id`, `install_dir`와 `instructor_rubric_web_enabled`는 A의 `deployment.json`과 맞춥니다. `install_dir`는 `$root`에 입력한 실제 절대 경로입니다. B에서는 수령·준비 폴더와 전용 폴더 밖에 있어야 하며 **빈 폴더도 미리 만들지 않습니다**. 채점 이미지와 로그인 방식은 선택한 ZIP의 설정을 유지합니다. B의 승인된 웹·API 주소, TLS 인증서와 키 경로, 접근 대역을 설정합니다. 이미지 등록을 승인받고 아래 명령을 진행하세요.

```bash
python3.12 -ISB Autograde-Install.pyz register-grader --archive "$portal" --runtime "$runtime"
python3.12 -ISB Autograde-Install.pyz preflight --archive "$portal" --runtime "$runtime" \
    --directory classroom-setup
```

`status=checked`를 확인합니다. 이제 B로 전달한 원본 점검 기록과 A의 별도 대장을 준비합니다. **`source_sha`는 source 보고서의 지문이고 `pin`은 백업 파일의 지문입니다.** 두 값은 모두 소문자 16진수 64자만 입력하세요.

```bash
archive="$vault/backup.tar.gz"
source_report="$vault/source.json"
read -r -p 'A에서 별도 보관한 백업 sha256 > ' pin
read -r -p 'A의 source 결과 report_sha256 > ' source_sha
python3.12 -ISB ../Autograde-Restore-Setup-f199b2ad85c3.pyz inspect \
    --archive "$portal" --runtime "$runtime" --directory classroom-setup \
    --source-report "$source_report" --source-sha256 "$source_sha"
```

전용 도구의 `inspect`에서 `ok=true`, `edition`, `arch`와 `source_sha256`을 확인합니다. 이 단계는 원본 기록과 설정을 대조합니다. 백업과 최신 사본은 4단계에서 검증합니다.

| 결과 | 진행 방법 |
| --- | --- |
| `status=new` | 아래 `install`을 한 번 실행합니다. 도구가 내부에서 `--for-restore`를 적용합니다. |
| `status=restore-pending` | 이미 빈 복원 대기 서버입니다. 아래 `install`을 건너뛰고 `status`만 확인합니다. |
| `ok=false` | 진행을 멈춥니다. `source`면 원본 파일·지문·권한, `configuration`이면 양쪽 판·설정, `machine`이면 두 장비의 시스템 식별자를 확인합니다. `busy`이면 다른 작업이 끝나기를 기다립니다. `existing` 또는 `install`이면 경로와 설치 기록을 보존하고 담당자에게 인계하세요. |

일반 설치 보조기의 `install`이나 `retry`, 직접 설치 명령을 함께 사용하지 마세요.

```bash
python3.12 -ISB ../Autograde-Restore-Setup-f199b2ad85c3.pyz install \
    --archive "$portal" --runtime "$runtime" --directory classroom-setup \
    --source-report "$source_report" --source-sha256 "$source_sha"
```

`restore-pending`을 확인한 뒤 설치된 서버의 상태를 조회합니다.

```bash
python3.12 -ESB "$cli" status --profile "$profile"
```

설치 도구가 `status=restore-pending`, `restored=false`, `service_started=false`를 반환하고 관리 명령이 `result.restore_pending=true`, `result.running=false`를 표시하는지 확인합니다. **첫 관리자 등록, 기동, 자동 시작 설정은 보류**합니다. 이미 복원 대기 상태라면 재설치하지 말고 상태와 원본을 다시 확인하세요.

## 4. B에서 원본과 대조한 뒤 한 번만 복원

```bash
check_move target --reference "$vault/reference" \
    --previous "$source_report" --previous-sha256 "$source_sha"
```

`next=restore`이고 세 건수와 다섯 공개 항목이 A와 일치해야 합니다. **target 결과의 `report_sha256`**을 대장에 기록하고 현장 점검표에서 `target.json`까지 두 기록이 일치하는지 확인합니다. 이 단계에서는 아직 복원하지 않았습니다. 실제 복원 명령은 target 기록을 자동으로 요구하지 않으므로 담당자가 확인한 뒤 한 번만 실행하세요.

```bash
python3.12 -ESB "$cli" restore --profile "$profile" --archive "$archive" \
    --sha256 "$pin" --compare-data-root "$vault/reference"
```

`result.restored=true`, `result.started=false`와 A의 `snapshot_id`가 일치하는지 확인합니다. **새 백업 생성과 첫 기동 전**에 다음을 실행합니다.

```bash
read -r -p 'B의 target 결과 report_sha256 > ' target_sha
check_move restored --previous "$vault/target.json" --previous-sha256 "$target_sha"
```

`next=private_lesson`과 동일한 세 건수, 다섯 항목의 일치를 확인합니다. **restored 결과의 `report_sha256`**을 대장에 기록하고 점검표에서 `restored.json`까지 세 기록이 일치한 뒤 진행하세요. 각 단계의 `production_approved=false`는 도구가 운영 공개를 승인하지 않는다는 뜻입니다.

## 5. B에서 비공개 모의 수업 후 전환

1. **Google 연동판만** 복원 후 B에 승인된 `$root/google-oauth.local.json`을 별도로 준비합니다. 설치 계정 소유와 권한 600, 기관 ID, 등록한 `web_url` 뒤의 `/auth/google/callback` 주소를 확인합니다. 복원 대기 중에는 실행할 수 없습니다.

   ```bash
   python3.12 -ESB "$cli" check-google --profile "$profile"
   ```

   `result.google_client_ready=true`와 승인된 `result.redirect_uri`를 확인합니다. `result.network_checked=false`이므로 기동 후 기관 시험 계정으로 로그인, 명단 매칭과 선택한 Classroom 권한을 별도 확인합니다. 비밀값은 점검표나 지원 요청에 넣지 마세요.

2. A는 중지한 채 B만 수동으로 시작합니다. 첫 관리자를 다시 만들지 않습니다. `START.html`의 첫 관리자 등록 단계를 건너뛰었으므로 아래처럼 설치된 서버를 가리키는 `$cli`와 `$profile`을 그대로 사용합니다.

   ```bash
   python3.12 -ESB "$cli" start --profile "$profile"
   python3.12 -ESB "$cli" status --profile "$profile"
   ```

   `result.running=true`이면 `$kit/classroom-setup/Autograde-Institution-Python/START-HERE.md`의 **4. HTTPS로 연결**을 참고해 전산 담당자가 B의 `$root/config`와 인증서를 확인합니다. 기관 프록시에서 웹과 API를 연결했다면 다음 프록시 시작 명령은 건너뜁니다. **별도 전용 프록시가 승인되고 설치 계정이 인증서와 빈 포트를 사용할 수 있을 때만** 다음을 실행합니다. 별도 권한이 필요하면 전산 담당자에게 프록시 설정을 요청합니다.

   ```bash
   python3.12 -ESB "$cli" proxy-start --profile "$profile"
   ```

   시험 좌석과 관리 장비만 B에 연결한 상태에서 아래 결과의 `ok=true`와 `result.internal` 및 `result.https`의 각 항목을 확인합니다.

   ```bash
   python3.12 -ESB "$cli" check --profile "$profile"
   ```

3. 교수자와 합성 학생이 새로 로그인합니다. 이전 로그인과 수령 코드가 폐기됐는지 확인합니다. **재제출 전** A와 같은 분반, 같은 기준으로 최신 점수와 최고점 CSV를 받습니다. 학번·점수·미제출·열 순서를 확인하고, 원래 제출 시각과 코드 버전을 대조합니다. 본인 점수·자료·시험지만 열리고 비공개 메모·타인 파일·회수 자료가 보이지 않는지 확인합니다.
4. 새 수령 코드로 IDE를 연결해 합성 학생 한 명만 재제출합니다. 예를 들어 60점에서 100점으로 바뀌면 최신 100점, 이전 최고 60점입니다. 학생 두 명의 현황판은 제출 1명, 미제출 1명, 재제출 1명이어야 합니다. 교수자와 학생이 각각 확인하세요.
5. B를 정상 중지합니다. 새 전용 폴더에 B의 첫 백업을 만들고 검증합니다. 다시 B를 시작해 수업 시작 준비 점검을 수행합니다. 자동 시작을 사용할 경우 B에서 별도로 구성합니다. 승인 후 B 한 대만 공개합니다.

세 기록을 대조한 뒤 **수업 확인**에서 해당 장비로 확인한 항목을 체크하고 **점검표 인쇄**로 결과를 보관합니다. 미확인 항목이 있어도 인쇄할 수 있습니다. 표준판은 **7 / 7**, Google 연동판은 **8 / 8**인지 확인한 뒤 기관 담당자에게 승인을 요청합니다. 이전 단계의 기록을 다시 열거나 페이지를 벗어나면 이후 확인 상태가 지워집니다. 인쇄 후 **기록 닫기**를 누르세요. 점검표는 결과를 서버에 전송하지 않으며 기관의 운영 승인과 별개입니다.

**실패한 경우** 설치 경로나 자료를 초기화하지 마세요. `clock`이면 두 장비의 시각 동기화를 확인하고, `copy`나 공개 항목 불일치가 있으면 A에서 최종 백업과 사본이 같은 상태였는지 확인합니다. `SIGSEGV` 또는 웹 빌드 실패가 반복되면 재시도를 중단합니다. B가 제출을 받기 시작했다면 A로 즉시 되돌리지 말고 먼저 접수를 멈춰 B의 최신 자료를 보존하세요. 지원 요청에는 판·CPU·실패 단계·오류 코드만 포함합니다. 백업과 대장, 임시 데이터 사본은 인수 승인 후 기관의 보관·파기 절차에 따라 처리합니다.
