# 성적과 개인 자료를 확인하며 Ubuntu 수업 서버 교체하기 · 점검기 2판

Ubuntu 24.04 기관 설치판을 운영하는 전산 담당자용입니다. **원본에서 제출을 마감하고, 교체 장비에서 이전 점수와 재제출을 확인한 뒤 한 대만 공개**합니다. 검사기는 설치·복원·서비스 제어를 수행하지 않습니다.

| 순서 | 실행할 곳 | 정상일 때 할 일 |
| --- | --- | --- |
| `source` | 서비스를 멈춘 원본 A | 백업과 최신 자료 사본, 첫 기록을 보호해 전달합니다. |
| `target` | 새로 설치한 빈 장비 B | 백업과 사본을 대조한 뒤 담당자가 복원을 실행합니다. |
| `restored` | 복원했지만 아직 시작하지 않은 B | 전산 담당자와 교수자가 비공개 시험 수업을 진행합니다. |

## 2판에서 확인하는 내용

두 장비 모두 **Autograde-Ubuntu-Transfer-2.zip**을 사용하세요. 승인된 별도 경로의 ZIP 지문과 일치하는지 먼저 확인합니다. 1판 기록은 사용할 수 없습니다. 학생이 자료를 요청한 뒤 백업을 갱신하지 않은 경우에도 이전을 보류합니다. 학생 다운로드를 포함한 모든 쓰기를 중지한 다음 마지막 백업을 만드세요.

세 단계 각각에서 출력의 `version=2`와 `publication_checks` 아래 다섯 값이 모두 `true`인지 확인합니다. 값은 대장의 일치 여부를 뜻합니다. 자료가 없는 수업도 일치할 수 있으므로 교수자가 알고 있는 건수·공개 상태와 따로 비교합니다.

| 항목 | 확인하는 내용 |
| --- | --- |
| `grades` | 엑셀 성적 초안, 공개·숨김, 공개 열과 개인별 값 |
| `materials` | 개인 자료 수신자, 각 판과 파일, 배포·회수 및 요청 기록 |
| `exams` | 시험지, 공개 기간, 회수와 요청 기록 |
| `results` | 과제의 마감·공개 기준, 접수·채점과 결과 공개 |
| `content` | 강의 콘텐츠와 배포 이력 |

설치된 서버의 운영 화면에서 확인하는 항목과 범위가 다릅니다. 새 서버 코드의 백업 알림은 성적표·개인 자료·시험지의 공개 내용과 대상을 확인합니다. 일반 다운로드 요청이나 새 미공개 초안으로는 알림을 띄우지 않습니다. 기존 설치판에 점검기 ZIP을 가져가도 운영 화면은 변경되지 않습니다.

## 1. 두 장비 준비

- 지원 대상으로 등록한 원본은 Python 기관판 `6e6e9655ee88`와 `08ca712571a0`의 표준판 및 Google 연동판입니다. 2판의 이전 시험 범위는 **6e6e9655ee88 표준판, Ubuntu 24.04 ARM64 가상 장비 두 대**입니다. 다른 조합과 실제 기관 환경에서는 먼저 합성 수업으로 인수 시험을 진행하세요.
- 같은 CPU 종류, 같은 설치 ZIP, 같은 기관 ID와 **동일한 절대 설치 경로**, 같은 루브릭 설정 및 채점 이미지 지문이 필요합니다. 장비마다 고유한 Ubuntu 설치와 시스템 식별자가 있어야 합니다. 버전 갱신과 장비 이전은 따로 진행합니다.
- 원본을 읽을 수 없거나 최신 파기·권한 이력을 대조할 수 없는 장애 복구는 이 절차로 진행할 수 없습니다. 담당자에게 마지막 검증 백업과 별도 기록을 인계하고 수업 공개를 보류하세요.
- 제출과 대기 중인 채점이 끝났는지 확인하고, 최종 접수 및 공개 건수와 전환 시각·복귀 책임자를 기록하세요. A에서 쓰는 별도 작업도 모두 중지합니다. B는 승인된 시험 좌석만 접근할 수 있게 준비합니다.
- 설치 계정으로 Docker와 고정한 이미지에 접근할 수 있어야 합니다. 두 서버에 백업·최신 자료 사본·복원 대상·복원 연습용 여유 공간을 확보하세요. 기관이 승인한 암호화 저장소와 전송 수단을 사용합니다. 학생 자료·로그인 비밀·백업을 일반 공유 폴더에 올리지 마세요.

두 장비의 새 Bash에서 **설치 계정**으로 아래를 각각 실행합니다. 전달받은 ZIP 지문은 별도 경로로 확인한 다음 압축을 풀고 `Autograde-Ubuntu-Transfer-2` 폴더로 이동하세요.

```bash
set -eu
umask 077
sha256sum -c SHA256SUMS
tool="$PWD/Autograde-Transfer.pyz"
read -r -p '두 장비에서 사용할 설치 절대 경로 > ' root
cli="$root/source/scripts/deploy/deploy.py"
profile="$root/deployment.json"
unit="autograde-portal@$(id -un).service"
vault=$(mktemp -d "$HOME/server-transfer.XXXXXXXX")
printf '전용 폴더 %s\n' "$vault"
check_move() {
    /usr/bin/python3.12 -ISB "$tool" "$1" --root "$root" --archive "$archive" \
        --sha256 "$pin" --report "$vault/$1.json" "${@:2}"
}
```

자동 시작을 사용하면 해당 장비 관리자에게 서비스 이름을 확인한 뒤 이 인스턴스만 중지·비활성화해 달라고 요청하세요. 설치 도구 전체를 관리자 권한으로 실행하지 마세요.

```bash
printf '%s\n' "$unit"
sudo systemctl disable --now "$unit"
systemctl show "$unit" -p ActiveState -p MainPID -p UnitFileState -p Result
```

`inactive`, `MainPID=0`, `disabled`, `Result=success`를 확인하세요. 자동 시작을 등록하지 않았다면 위 세 줄은 건너뛰고 A에서 기존 수동 종료 절차를 따릅니다. 기관의 프록시는 담당자와 협의해 해당 수업 경로만 차단하세요.

## 2. 원본 A에서 마지막 백업 확인

중지 전 **교수자 → 학기 정산**에서 최신 점수와 최고점 기준으로 각각 CSV를 받고 분반과 학생 수를 확인합니다. 비교용 합성 수업에는 제출·미제출 학생, 0점과 빈칸, 학생별로 다른 PDF와 회수한 배포 자료를 준비합니다. 비교용 내역도 학생 데이터로 취급해 접근을 제한하세요. 중지 후에는 아래 절차를 따릅니다.

```bash
python3.12 -ESB "$cli" status --profile "$profile"
```

`result.running=false`를 확인한 뒤 실행합니다.

```bash
python3.12 -ESB "$cli" backup --profile "$profile" --destination "$vault"
read -r -p 'result.archive 절대 경로 > ' archive
read -r -p 'result.sha256 > ' pin
check_move source
```

`ok=true`와 `next=target`을 확인하세요. 별도 대장에 **백업 생성 당시**의 `sha256`, `snapshot_id`, 점검 결과의 `report_sha256`과 건수를 남기세요. 세 건수는 각각 공식 접수(`receipts`), 채점 결과(`results`), 공개 결과(`published`)입니다. 서로 다르면 미채점 또는 공개 보류 사유를 확인하세요.

A를 계속 중지한 상태에서 아래 세 항목만 B의 전용 폴더에 전달하세요. B의 설치 폴더와 분리하고 B 설치 계정만 읽을 수 있도록 합니다. 폴더 권한은 700, 일반 파일은 소유자 전용으로 유지합니다. 실행 파일 권한을 일괄 변경하지 마세요.

1. 대장에 기록한 백업 한 개를 B의 `$vault/backup.tar.gz`로 저장합니다.
2. `$vault/source.json`은 같은 이름으로 복사합니다. 백업과 기록은 권한 600을 유지합니다.
3. 중지한 A의 `$root/data` 전체를 숨김 파일과 빈 폴더까지 보존해 B의 `$vault/reference`로 복사합니다. `reference/state.sqlite3`가 있어야 합니다. 백업을 풀어서 만든 사본은 사용할 수 없습니다.

A에서 쓰기가 재개되거나 백업이 갱신되면 전환을 중단하고 2단계부터 새 자료로 다시 시작하세요.

## 3. 교체 장비 B에서 복원 전 점검

A와 같은 ZIP을 설치 안내서의 `--prepare` 단계로 풉니다. 설치 안내서에 따라 채점 이미지와 의존성, 새 서버의 TLS 인증서, 기관 설정 파일을 준비하세요. 설치 계획은 `classroom.local`로 가정합니다. **관리자 생성과 시작은 건너뛰세요.**

```bash
read -r -p '준비한 Autograde-Institution-Python 폴더의 절대 경로 > ' setup
plan="$setup/classroom.local"
cd "$setup/source"
bash scripts/deploy/ubuntu.sh preflight --profile "$plan"
bash scripts/deploy/ubuntu.sh install --profile "$plan" --for-restore
python3.12 -ESB "$cli" status --profile "$profile"
```

`result.restore_pending=true`, `result.running=false`를 확인합니다. B의 `data`에 아무것도 복사하지 마세요. 다음 두 지문은 **A에서 따로 보관한 값**을 입력합니다.

```bash
archive="$vault/backup.tar.gz"
read -r -p 'A에서 기록한 백업 SHA-256 > ' pin
read -r -p 'A의 source 단계 report_sha256 > ' first
check_move target --reference "$vault/reference" \
    --previous "$vault/source.json" --previous-sha256 "$first"
```

`ok=true`, `next=restore`일 때만 세 건수를 A와 대조하고 이번 **target**의 `report_sha256`을 대장에 추가합니다. 이 단계에서 복원 연습은 임시 폴더에서만 실행됩니다. 대장·파일·설정이 바뀌면 승인을 보류하고 다시 대조하세요.

## 4. B에서 한 번만 복원하고 시작 전 확인

담당자가 전환을 승인한 뒤 B에서 실행합니다. **실제 복원 명령은 점검 기록을 자동으로 요구하지 않으므로** 3단계를 생략하지 마세요.

```bash
python3.12 -ESB "$cli" restore --profile "$profile" --archive "$archive" \
    --sha256 "$pin" --compare-data-root "$vault/reference"
```

`result.restored=true`, `result.started=false`이고 `result.snapshot_id`가 A와 같은지 확인합니다. **새 백업 생성이나 첫 시작 전에** 아래를 실행하세요.

```bash
read -r -p 'B의 target 단계 report_sha256 > ' second
check_move restored --previous "$vault/target.json" --previous-sha256 "$second"
```

`ok=true`, `next=private_lesson`을 확인합니다. 세 단계 모두 `production_approved=false`입니다. 기관의 실제 공개 승인은 별도입니다. 점검 기록에는 설치 조합, 이전 건별 장비 지문, 합계와 대조용 지문이 있습니다. 기록은 운영 담당자가 보관하고 학생에게 보내지 마세요.

## 5. 학생 접속을 열기 전

1. A의 중지와 B의 비공개 상태를 유지합니다. 새 장비의 TLS·프록시와 공개할 분반을 검토하세요. Google을 사용하는 경우 B에서 인증 파일과 승인된 주소를 준비하고 `check-google`을 실행합니다. 설치판의 기동 절차에 따라 B만 시작하세요. 자동 시작을 선택하면 B에서 새로 구성합니다.
2. 관리자와 합성 학생이 새로 로그인합니다. 실제 좌석에서 새 수령 코드로 IDE를 연결하세요. 과제명·분반·마감, 기존 제출 시각과 코드, 최근 점수·이전 최고점과 공개 상태를 확인합니다. 실제 학생 계정으로 제출하지 마세요.
3. **재제출 전에** 교수자가 동일 분반과 같은 두 기준으로 CSV를 다시 내려받아 이전 파일과 대조합니다. 점수·미제출·열 순서가 같아야 합니다. 합성 학생 두 명으로 각각 로그인해 0점과 미입력, 공개 열과 비공개 메모, 본인에게 보낸 파일을 확인하세요. 다른 학생용 파일과 회수한 파일은 열리지 않아야 합니다.
4. 합성 학생으로 수정본을 제출하고 최신 점수·이전 최고점·코드 이력을 학생 포털과 IDE에서 대조하세요. 교수자는 이전 성적과 철회한 자료의 비공개 상태를 확인합니다.
5. B를 정상 중지하고 새 전용 폴더에 B의 첫 백업을 생성·검증합니다. 복원 직후에는 기존 백업 표시가 최신 성공으로 나오지 않습니다. B를 다시 시작해 수업 시작 준비 점검과 학교 측 인수 확인을 마친 뒤 한 대만 공개하세요.
6. A의 최종 백업, B의 새 백업 및 점검 기록은 담당자가 보관합니다. B에서 실제 접수가 시작된 뒤 A로 바로 돌아가면 새 제출이 사라질 수 있습니다. 접수를 중지하고 B의 최신 자료를 보존한 뒤 대조와 복귀 여부를 결정하세요. 임시 사본은 인수 승인 후 기관 보관 절차에 따라 파기합니다. 도구는 기관 데이터를 삭제하지 않습니다.

## 중단했을 때

| 표시 | 다음 조치 |
| --- | --- |
| `edition` | 두 장비에서 2판을 사용했는지 다시 확인하고 새 전용 폴더에 source 기록부터 만듭니다. |
| `grades`, `materials`, `exams`, `results`, `content` | 위 표의 해당 항목이 일치하지 않습니다. 전환을 멈추고 백업 이후의 변경, 신청·회수와 학생 요청을 확인합니다. 원본을 완전히 정지한 후 새 백업과 새 사본을 함께 준비하세요. |
| `publication` | 배포 대장을 읽을 수 없습니다. 사용한 설치판, 디스크 여유 공간과 백업 원본을 확인하고 자료를 보존합니다. |
| `owner`, `layout`, `report` | 설치 계정과 실제 절대 경로, 전용 폴더 700, 기록 600, 단계별 파일과 지문을 확인하세요. 기존 파일을 덮어쓰지 않습니다. 재검사 시 새 기록 이름을 사용하세요. |
| `machine`, `copy` | A와 다른 B인지, B에서 복원 후 점검하는지 확인하세요. 같은 장비 ID를 복제했다면 전산 담당자와 교체 장비 준비를 재검토하세요. 지문과 건수·실제 파일을 확인합니다. |
| `clock` | 두 장비의 `timedatectl status`를 확인하세요. 전산 담당자가 시각 동기화를 확인한 뒤 같은 단계에서 점검을 다시 실행하세요. 백업 시각이나 자료를 수정하지 마세요. |
| `service`, `stopped`, `changed` | 자동 시작, 예약 작업, 별도 쓰기를 확인하고 완전히 멈춘 뒤 최신 백업부터 대조하세요. 잠금이나 SQLite 저널 파일을 직접 지우지 마세요. |
| `release`, `engine`, `settings`, `stage` | 두 설치판과 이미지 지문, Docker 접근, 설치 계획과 복원 단계를 확인하세요. 복원 완료 후 같은 위치에 다시 설치하지 마세요. |
| `archive`, `backup`, `history`, `access`, `unavailable` | 공개를 멈추고 백업 대장, 최신 파기·접수 이력, 자료와 로그인 폐기 여부, 여유 공간을 확인하세요. 담당자에게 실패한 단계와 오류 코드만 전달하세요. |
