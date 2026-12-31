# Ubuntu 24.04 수업 서버를 잃었을 때 복구하는 방법

**사전 준비가 끝난 Python 기관 검토판 `f199b2ad85c3` 전용입니다.** 원본 서버 A의 최신 자료를 읽을 수 없을 때, 별도 보관한 백업과 증빙을 사용해 새 서버 B에서 수업을 복구합니다. 표준판과 Google 연동판 모두 같은 판·CPU·기관 ID·설치 경로·채점 이미지·루브릭 설정을 유지해야 합니다. [시험 범위와 한계](../testing/ubuntu-emergency-recovery.md)를 먼저 확인하세요.

**오프라인 배포본**은 `Autograde-Ubuntu-Emergency-f199b2ad85c3.zip`입니다. 파일 지문을 발행 담당자가 별도 경로로 전달한 값과 대조합니다. 비공개 폴더에 풀고 `README.md`가 있는 위치에서 `sha256sum -c SHA256SUMS`를 실행하세요. 아래에서 참조하는 교체 절차는 `REPLACEMENT.md`입니다. 설치에 필요한 통합 수령본과 발행자 확인 자료도 장애 전에 따로 확보해 두세요.

| 현재 상황 | 조치 |
| --- | --- |
| 아직 A를 운영 중 | 지금 1단계의 사전 준비를 마치고 정기적으로 갱신합니다. |
| 장애가 났지만 정지한 A의 최신 `data`를 읽을 수 있음 | [계획 교체 절차](ubuntu-board-restore.md)로 최신 자료 전체를 대조합니다. 불일치가 나면 원인을 조사합니다. |
| A를 잃었고 사전에 만든 파일 네 개와 독립 대장, 장애 시점까지의 변경 증빙이 있음 | 2단계부터 진행합니다. |
| 백업만 있거나 최신 파기 기록·변경 증빙을 확인할 수 없음 | **복원과 수업 공개를 보류합니다.** 자료를 보존하고 담당자를 지정합니다. 백업을 풀어 원본 대조 자료를 만들거나, 이전 대장으로 바꾸거나, 사고 뒤에 사전 기록을 새로 발급하지 마세요. |

### 함께 사용할 점검표

[비상 복구 점검표](../testing/assets/seat140/recovery.html)를 열거나 별도로 받은 `Autograde-Ubuntu-Recovery-f199b2ad85c3.html`의 지문을 확인하고 브라우저에서 엽니다. **기록 대조**에서 다음 세 파일을 순서대로 엽니다. 각 파일의 지문은 **해당 명령이 성공했을 때 별도 대장에 적어 둔 `report_sha256`**을 사용하세요.

| 언제 | 점검표에서 여는 파일 | 담당자가 할 일 |
| --- | --- | --- |
| 사전 준비 후, 사고 시 다시 확인 | `reserve.json` | 원본의 판과 백업 번호, 시각, 접수·채점·공개 건수를 대조합니다. |
| 복원 연습 후 | `rehearsal.json` | 4단계에서 각 담당자의 증빙을 확인한 뒤 **변경 이력**에 기록합니다. |
| 복원 후 | `restored.json` | 5단계의 검증과 6단계 모의 수업을 진행하며 **복원 확인**에 표시합니다. |

백업, `source.json`, 파기 이력, 성적표와 학생 자료를 이 점검표에 넣지 마세요. 화면에서 확인해도 터미널 명령은 실행되지 않습니다. 지문을 수정하면 그 단계부터 확인 표시가 지워집니다. 이미 복원했다면 보관된 보고서로 다시 대조하세요. 인쇄할 때는 미확인 항목을 확인하고, 작업 후에는 기록을 닫으세요.

## 1. 평상시 A에서 복구 자료 준비

전산 담당자와 교수자가 합성 학생 두 명이 있는 연습 수업으로 전 과정을 먼저 시험합니다. 이 복구 방식은 백업 이후의 변경을 자동으로 재생하지 않습니다. 백업 간격과 허용 중단 시간, 승인자, 사고 중 제출 접수 방법을 정하고 별도 대장에 기록하세요.

A와 B에서는 설치 전용 일반 계정으로 Bash를 사용합니다. `sudo`로 설치 도구를 실행하지 않습니다. 단계마다 출력을 확인한 뒤 다음 블록을 실행하세요. 경로에는 심볼릭 링크와 `..`가 없는 실제 절대 경로를 사용합니다. 오류가 나면 해당 작업을 중지하고 기존 결과를 보존합니다.

**공통 준비**를 A에서 실행합니다. B에서도 2단계를 시작할 때 같은 블록을 새로 실행합니다. 설치·백업과 분리된 위치에 `Autograde-Recovery-f199b2ad85c3.pyz`를 받아 두세요.

```bash
umask 077
read -r -p '설치 절대 경로 > ' root
read -r -p 'Autograde-Recovery-f199b2ad85c3.pyz 절대 경로 > ' recovery
cli="$root/source/scripts/deploy/deploy.py"
profile="$root/deployment.json"
sha256sum "$recovery"
```

출력 지문이 발행 담당자에게 **별도 경로**로 받은 값과 일치해야 합니다. 파일의 SHA-256은 소문자 16진수 64자입니다. 각 장비에서는 준비한 터미널을 유지하세요.

### 제출을 멈추고 마지막 상태 기록

1. 교수자는 채점 대기가 끝난 뒤 같은 분반의 **학기 정산**에서 최신 점수와 최고점 CSV를 각각 받아 별도 보호 저장소에 보관합니다. 공개·회수한 성적과 자료, 미제출·미채점 건수, 수업·권한 변경 상태도 기록합니다.
2. 전산 담당자는 포털과 IDE의 새 접속, 다운로드, 채점 작업과 예약 백업 등 쓰기를 멈춥니다. 자동 시작을 사용한다면 해당 인스턴스의 서비스만 정지하고 비활성화합니다. [서버 교체 절차의 2단계](ubuntu-board-restore.md#2-a에서-마지막-백업을-확정하고-인계)를 참고하세요.
3. 승인한 `Autograde-Ubuntu-Operations-f199b2ad85c3.zip`을 설치 경로 밖의 비공개 위치에 푼 뒤 `Autograde-Transfer.pyz`와 `SHA256SUMS`가 있는 폴더로 이동합니다. 다음 작업용 폴더는 홈 아래에 새로 만들며, 설치·수령 폴더 밖에 있어야 합니다.

```bash
sha256sum -c SHA256SUMS
tool="$PWD/Autograde-Transfer.pyz"
vault=$(mktemp -d "$HOME/recovery.XXXXXXXX")
printf 'A의 전용 폴더 %s\n' "$vault"
/usr/bin/python3.12 -ESB "$cli" status --profile "$profile"
```

검사에 모두 통과하고 `result.running=false`이면 다음을 실행합니다.

```bash
/usr/bin/python3.12 -ESB "$cli" backup --profile "$profile" --destination "$vault"
```

`result.backup=completed`를 확인합니다. 새 백업의 `archive`, `snapshot_id`, `sha256`을 기록하고 같은 값으로 실행합니다.

```bash
read -r -p '방금 만든 백업 파일 절대 경로 > ' archive
read -r -p '백업의 sha256 > ' pin
/usr/bin/python3.12 -ISB "$tool" source --root "$root" --archive "$archive" \
  --sha256 "$pin" --report "$vault/source.json"
```

`ok=true`, `version=2`, `phase=source`를 확인합니다. `publication_checks`의 다섯 항목이 모두 `true`여야 합니다. `counts`의 접수·채점·공개 건수와 건수가 서로 다를 때의 사유를 기록합니다. `source` 출력의 `next=target`은 계획 교체용 안내입니다. 여기서는 **A에서 바로 사전 기록을 발급**합니다.

```bash
read -r -p 'source의 report_sha256 > ' source_sha
/usr/bin/python3.12 -ISB "$recovery" reserve --root "$root" --archive "$archive" \
  --sha256 "$pin" --vault "$vault" --source-sha256 "$source_sha"
```

`ok=true`, `phase=reserve`, `next=offsite`를 확인합니다. `snapshot_id`가 방금 기록한 백업과 일치해야 합니다. 자동으로 다른 장비에 전송되지는 않습니다. 아래 절차에 따라 사본을 만들고 백업 시작 시각과 `created_at`의 시간대도 기록하세요. 모든 단계의 `production_approved=false`는 도구가 운영 공개를 승인하지 않는다는 뜻입니다.

### 두 곳에 분리 보관

설치 계정만 접근할 수 있는 **세대별 새 폴더**에 아래 네 파일을 보관합니다. 별도 장비의 기관 승인 암호화 저장소와 전송 수단을 사용하세요. 폴더는 0700, 파일은 0600으로 하고 파일 내용을 편집하지 마세요. B에 전달하는 백업 사본의 파일명을 `archive.tar.gz`로 통일합니다. A의 원본 이름은 유지합니다.

| 별도 보관할 파일 | 독립 대장에 기록할 값 |
| --- | --- |
| 백업 사본 `archive.tar.gz` | 백업의 `sha256`과 `reserve`의 `archive_sha256`이 일치해야 합니다. |
| `source.json` | `source`의 `report_sha256`과 `reserve`의 `source_sha256`이 일치해야 합니다. |
| `closure.json` | `reserve`의 `closure_sha256`을 최신 수업 보관·삭제 이력의 지문으로 기록합니다. |
| `reserve.json` | `reserve`의 `report_sha256`을 기록합니다. |

독립 대장은 파일 저장소와 권한을 분리하고 변경 이력을 남기세요. 대장에 설치판, 장비 구성, 설치 경로, 기관 ID, 각 파일의 지문, 시각, 백업 번호와 승인자를 기록합니다. 비밀번호·학생 명단·개인 점수·인증 키·토큰은 적지 않습니다. 성적과 제출 내역은 별도 제한 저장소에서 관리하고 대장에는 증빙 위치만 남깁니다.

네 파일의 사본을 다시 읽어 각각의 지문과 대조한 뒤 정상 운영을 재개합니다. 이후의 변경은 A와 별개인 기록으로 계속 남깁니다. **수업 보관·삭제를 완료하면 즉시 최신 파기 대장을 갱신하고 네 파일을 다시 준비**합니다. 새 제출, 점수·권한·공개 변경 후에도 같은 절차로 갱신합니다. 갱신을 마치지 못한 구간은 대장에 표시하고, 최신 상태를 입증할 수 없으면 해당 세대로 복원하지 않습니다. 파기 지문이 같아도 점수나 비밀번호는 바뀌었을 수 있습니다.

## 2. 사고가 나면 A를 격리하고 B 준비

전산 담당자는 장애 발생·발견 시각과 마지막 쓰기 가능 시점을 기록합니다. 자동 복구로 A가 다시 열리지 않도록 A의 접근과 쓰기를 차단합니다. 기관 담당자가 승인한 관리 장비와 시험 좌석만 B에 연결하세요. 장애 중 제출을 별도로 받으면 접수 시각과 보관 위치를 기록합니다.

**사고 전 대장**에서 최신 파기 이력과 네 파일의 지문을 확인합니다. 선택한 세대보다 새 보관·삭제 이력이 있거나 최신 여부를 알 수 없으면 중단하세요. 파일과 함께 도착한 지문, 지금 계산한 파일 지문 또는 백업에서 추출한 기록으로 대장 값을 대신하지 않습니다.

A와 다른 시스템 식별자를 가진 Ubuntu 24.04 장비 B에 설치 계정을 준비합니다. 기본 로컬 Docker, 채점 이미지, 시각 동기화와 백업·복원 연습·실제 복원에 필요한 공간을 확인합니다. 1단계의 **공통 준비**를 B에서 실행합니다. `root`는 A와 같은 절대 경로를 입력하고 폴더는 만들지 않습니다.

```bash
vault=$(mktemp -d "$HOME/recovery.XXXXXXXX")
printf 'B의 전용 폴더 %s\n' "$vault"
```

보관한 네 파일을 위 폴더에 복사합니다. 설치 계정 소유의 일반 파일이어야 합니다. 디렉터리 링크와 파일 링크를 사용하지 마세요. 원본 저장소에 쓰지 않습니다.

```bash
archive="$vault/archive.tar.gz"
source_report="$vault/source.json"
read -r -p '외부 대장의 백업 SHA-256 > ' pin
read -r -p '외부 대장의 source SHA-256 > ' source_sha
read -r -p '최신 파기 대장의 closure SHA-256 > ' closure_sha
read -r -p '외부 대장의 reserve SHA-256 > ' reserve_sha
(
  cd "$vault" || exit 1
  for value in "$pin" "$source_sha" "$closure_sha" "$reserve_sha"; do
    [[ $value =~ ^[0-9a-f]{64}$ ]] || { echo '대장 지문을 확인하세요.' >&2; exit 1; }
  done
  printf '%s  %s\n' "$pin" archive.tar.gz "$source_sha" source.json \
    "$closure_sha" closure.json "$reserve_sha" reserve.json | sha256sum -c -
)
```

**네 파일 모두 일치할 때만** [기관 수령 가이드](ubuntu-board.md#2-서명-확인-후-설치)의 서명 확인과 `Receive.pyz prepare`까지 진행합니다. 이어 [복원 대기 설치](ubuntu-board-restore.md#3-b를-빈-복원-대기-상태로-설치)의 **설정 파일 준비, 채점 이미지 등록, 설치 전 점검**까지 진행합니다. 이미 복원 전용 설치를 시도했다면 기존 폴더를 보존하고 전용 `inspect`로 상태부터 확인합니다.

그 가이드에서 `archive=`로 시작하는 블록 **직전에 멈춥니다**. 이번 백업 이름과 별도 대장의 지문은 위에서 설정한 값을 사용합니다. B의 `autograde-new`에서 승인된 지문과 일치하는 전용 준비 도구를 사용합니다. `portal`과 `runtime`은 위 가이드에 따라 A와 같은 판과 CPU로 지정합니다.

```bash
setup="$(dirname "$kit")/Autograde-Restore-Setup-f199b2ad85c3.pyz"
prepare_recovery_host() {
    /usr/bin/python3.12 -ISB "$setup" "$1" --archive "$portal" --runtime "$runtime" \
      --directory classroom-setup --source-report "$source_report" --source-sha256 "$source_sha"
}
prepare_recovery_host inspect
```

`status=new`인 경우에만 다음 한 줄을 한 번 실행합니다. 이미 `status=restore-pending`이면 건너뜁니다.

```bash
prepare_recovery_host install
```

정상 결과는 `status=restore-pending`입니다. 일반 설치, 첫 관리자 등록, 자동 시작, `Autograde-Transfer.pyz target`과 `restored`는 실행하지 마세요. B의 `data`에 자료를 넣지 않습니다.

## 3. B에서 복원 연습

```bash
/usr/bin/python3.12 -ESB "$cli" status --profile "$profile"
```

`result.restore_pending=true`, `result.running=false`를 확인합니다.

```bash
check_recovery() {
    /usr/bin/python3.12 -ISB "$recovery" "$1" --root "$root" --archive "$archive" \
      --sha256 "$pin" --vault "$vault" --source-sha256 "$source_sha" \
      --closure-sha256 "$closure_sha" --reserve-sha256 "$reserve_sha" "${@:2}"
}
check_recovery rehearse
```

`ok=true`, `phase=rehearse`, `next=review`, `access_review_required=true`를 확인합니다. 사전 기록과 `snapshot_id`가 일치해야 합니다. `$vault/rehearsal.json`과 별도로 `report_sha256`을 대장에 기록합니다. 연습 성공만으로 백업 이후의 제출, 권한, 철회가 확인되지는 않습니다.

## 4. 복원 전 공동 확인

백업 시작 시각부터 A에서 마지막으로 쓰기가 가능했던 시각까지의 변경을 **서버 밖에 남겨 둔 증빙**과 대조합니다. `snapshot_id`의 앞부분은 백업 시작 시각(UTC)이며 `created_at`은 이후에 기록될 수 있습니다. 기록이 비어 있으면 해당 기간의 기록 수집이 계속 작동했는지도 확인하세요. 담당자는 아래 표의 항목마다 대조한 범위와 근거, 미해결 건수를 별도로 기록합니다.

| 담당 | 대조 항목 |
| --- | --- |
| 전산·개인정보 담당 | 최신 보관·삭제 이력, 수강 취소, 동의 철회, 학습내용 삭제, 교수자 권한·비밀번호·MFA 변경, 기기 토큰 회수와 접근 제한 |
| 교수자 | 분반과 과제 변경·삭제·마감, 접수·재제출·채점·정정, 루브릭과 피드백, 공개 점수·숨김 처리, 미완료 접수 내역 |
| 배포 담당 | 개인 자료·시험지의 대상·교체·회수, 수령 기록과 배포 기한, 강의자료 버전, IDE 저장본·정리 정책·확장 승인 |
| 연동 담당 | Google 계정 연결과 해제, 명단 매칭 변경, Classroom 연동 범위와 기관별 기능 상태 |

**복원 보류** 조건은 대조 근거가 끊겼거나, 최신 변경이 백업에 빠졌거나, 철회된 정보나 권한이 되살아날 가능성이 있거나, 미해결 건이 남은 경우입니다. 기존 자료를 보존하고 더 최신 세트와 독립 증빙을 확보하세요. 임의로 파기 대장을 고치거나 확인 옵션을 먼저 넣지 않습니다.

## 5. 한 번만 복원한 뒤 재검증

위 대조가 끝나고 기관의 복원 승인이 기록되면 **담당자가 승인한 백업 번호**를 입력합니다. `--confirm-changes-reviewed`는 담당자의 대조 완료 선언입니다. 아래 명령은 대조한 사실을 자동으로 판단하지 못합니다.

```bash
read -r -p '대장에 기록한 rehearsal의 report_sha256 > ' rehearsal_sha
read -r -p '승인자가 대조한 snapshot_id > ' approved_snapshot
check_recovery restore --rehearsal-sha256 "$rehearsal_sha" \
  --confirm-access-review "$approved_snapshot" --confirm-changes-reviewed
```

`ok=true`, `phase=restore`, `next=verify`, `access_review_confirmed=true`, `running=false`와 승인한 백업 번호를 확인합니다. 명령 출력의 `report_sha256`을 `$vault/restored.json`의 지문으로 대장에 따로 적습니다. **B를 시작하거나 백업하기 전에** 같은 장비에서 아래를 실행합니다.

```bash
read -r -p '대장에 기록한 restored의 report_sha256 > ' restored_sha
check_recovery verify --rehearsal-sha256 "$rehearsal_sha" --restored-sha256 "$restored_sha"
```

`ok=true`, `phase=verify`, `next=private_lesson`, 동일한 `report_sha256`과 `snapshot_id`를 확인합니다. `verify`는 새 기록을 만들지 않습니다. 상태가 그대로라면 검증만 반복할 수 있습니다. 실패하면 서비스를 닫아 두고 작업 기록을 인계하세요. 결과가 불분명할 때는 재설치·재복원이나 잠금 삭제를 하지 마세요.

## 6. 시험 수업과 공개 결정

1. **Google 연동판**은 B에 승인된 인증 파일을 따로 준비하고 `check-google`의 설정 검사와 실제 기관 시험 계정 인증을 구분해 확인합니다. 표준판은 해당 단계를 건너뜁니다.
2. [비공개 모의 수업 절차](ubuntu-board-restore.md#5-b에서-비공개-모의-수업-후-전환)의 1~4번에 따라 B만 수동 기동하고 웹·API·HTTPS와 새 로그인을 확인합니다. 이전 세션과 미사용 수령 코드는 거부되어야 합니다. 합성 학생 두 명으로 본인 자료, 다른 학생 자료 차단, 철회한 시험지와 숨김 성적을 확인합니다.
3. **재제출 전** 최신 점수와 최고점 CSV, 0점과 미입력, 제출 시각과 코드 이력을 백업 전 증빙과 대조합니다. 합성 학생 두 명 중 한 명만 과제를 수정해 재제출합니다. 예를 들어 60점에서 100점으로 바뀌면 최신점·최고점은 100점이고 이전 최고점은 60점입니다. 교수자 현황판에는 제출 1명, 미제출 1명, 재제출 1명이 나와야 합니다.
4. B를 정상 종료하고 **새 전용 폴더**에 B의 첫 백업과 사전 기록을 만듭니다. 1단계에서 B를 새 원본으로 사용하세요. B의 복구 자료를 외부에 보관하고 시험망에서 재기동을 확인합니다. 기존 복원 폴더와 기록은 유지합니다.
5. 대조를 마치고 기관이 운영 공개를 승인하면 B 한 대만 엽니다. 장애 중 별도로 접수한 제출물은 교수자가 중복·누락·접수 시각을 확인해 처리합니다. 운영이 시작된 B에 새 제출이 생기면 이전 서버로 자동 전환하지 마세요.

## 중단하면 무엇을 확인하나요?

복원 명령이 `next=stop_and_inspect`를 반환하면 오류 코드에 관계없이 B의 기동과 복원 재시도를 멈춥니다. `status`로 설치 상태와 실행 여부를 확인하고 전산 담당자에게 인계하세요.

| 오류 코드 | 확인할 내용 |
| --- | --- |
| `archive`, `source`, `reserve`, `closure` | 최신 외부 대장과 원본 파일을 대조합니다. 어디에서 불일치가 생겼는지 모르면 다음 단계로 넘어가지 마세요. |
| `service`, `stopped`, `busy`, `stage` | 해당 서비스의 실행·자동 시작 여부와 진행 중인 작업을 확인합니다. 이미 생성된 데이터나 잠금 파일은 유지합니다. |
| `report`, `layout`, `changed` | 보고서 이름이 이미 사용됐는지, 경로와 권한이 맞는지, 실행 중 외부 쓰기가 있었는지 조사합니다. 기존 파일과 검사 결과를 덮어쓰지 않습니다. |
| `machine`, `release`, `settings`, `engine`, `clock` | B의 시스템 식별자, 설정과 설치판, 채점 이미지, 현재 시각을 점검합니다. 백업 시각과 설치 파일을 직접 바꾸지 마세요. |
| `rehearsal`, `review` | 연습한 B와 승인받은 백업 번호, 연습 지문, 변경 이력 대조 완료 여부를 확인합니다. |
| `history`, `publication`, `restore`, `restored` | B를 기동하지 말고 현재 설치 상태와 실행 단계, 검사 기록을 보존합니다. 담당자가 이력 차이와 실제 복원 여부를 조사할 때까지 재시도하지 마세요. |

## 별도로 보관할 승인 기록

| 시점 | 기록할 내용 |
| --- | --- |
| 장애 접수 | 사건 번호, 장애·격리 시각과 시간대, 담당자, 마지막 쓰기 가능 시각, 별도 접수 방법 |
| 복원 전 | 설치판·장비·백업 번호, 사전 기록 네 지문, 연습 지문, 대조 기간과 항목별 근거, 미해결 건수, 복원 승인자와 승인 시각 |
| 공개 전 | 복원 지문과 검증 시각, 모의 수업 결과, 새로운 백업 번호, 실제 중단 시간, 운영 공개 승인 또는 보류 사유, 책임자와 다음 확인 시각 |

사건 번호와 오류 단계·코드만으로 지원을 요청하세요. 백업, 원본 JSON, 인증 정보, 학생 산출물과 개인 성적은 공개 이슈나 메신저에 올리지 않습니다.
