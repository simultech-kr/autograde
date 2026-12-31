# Ubuntu 수업 서버 정기 백업과 외부 사본 점검

**백업 중에는 수업 접속과 제출이 중단됩니다.** 교수자와 전산 담당자가 실습·마감 시간을 피해 점검 시간을 정하고 학생에게 미리 알리세요. 첫 시험은 합성 계정 두 개로 진행합니다. 이미 원본 서버를 잃었다면 6단계로 이동하세요.

Ubuntu 24.04의 Python 기관 검토판 `f199b2ad85c3`용입니다. 표준판과 Google 연동판 모두 같은 판의 자동 기동 서비스가 설치되어 있어야 합니다. 이 절차에서는 서버 한 대에 설치 계정 하나와 매일 한 번 실행하는 타이머 하나를 사용합니다.

| 역할 | 점검 전 | 점검 후 |
| --- | --- | --- |
| 교수자 | 새 제출과 자료 변경을 마치고 채점 대기가 없는지 확인합니다. | 학생용 과제, 최신 점수와 최고점, 자료 공개 상태를 확인합니다. |
| 전산 담당자 | 별도 보관소와 대장을 연결하고 비상 연락처와 허용 중단 시간을 기록합니다. | 포털 재접속과 외부 사본을 각각 확인하고 담당자에게 결과를 전달합니다. |

## 1. 설치 파일과 서버 확인

기관이 승인한 별도 경로에서 ZIP과 실행 도구의 SHA-256을 받으세요. `Autograde-Ubuntu-Continuity-f199b2ad85c3.zip`의 지문을 대조한 뒤 전용 폴더에 풀고 같은 이름의 하위 폴더로 이동합니다. `GUIDE.html`은 이 안내서, `START.html`은 상태 점검 화면, `RECOVERY.html`은 비상 복구 절차입니다.

설치 계정의 Bash에서 한 블록씩 실행하세요. 오류가 있으면 중단합니다. 시스템 파일 등록과 서비스 관리에는 전산 담당자의 관리자 권한이 필요합니다. 학생 계정이나 공용 PC에서 실행하지 마세요.

```bash
umask 077
sha256sum -c SHA256SUMS
name=Autograde-Vault-f199b2ad85c3.pyz
tool="/usr/local/lib/autograde-boot/$name"
owner=$(id -un)
portal="autograde-portal@$owner.service"
service="autograde-vault@$owner.service"
timer="autograde-vault@$owner.timer"
systemctl is-enabled "$portal"
systemctl is-active "$portal"
/usr/bin/python3.12 -ISB /usr/local/lib/autograde-boot/portal_boot.py check
```

내부 목록이 모두 일치하고 `enabled`, `active`, `ok=true`여야 합니다. 관리자가 자동 기동 도구 폴더와 상위 경로가 링크 없이 root 소유이며 일반 계정에 쓰기 권한이 없는지 확인합니다. 아래 명령은 관리자가 승인한 실행 도구를 root 소유의 새 파일로만 등록합니다. 이미 있다면 덮어쓰지 말고 지문과 소유권부터 확인하세요.

관리자 인증은 터미널에서 `sudo -v`로 먼저 진행하세요. 실행 도구 파일이 표준 입력으로 전달되므로 비밀번호를 표준 입력에서 읽는 `sudo -S`는 사용하지 마세요.

```bash
read -r -p '별도로 받은 실행 도구 SHA-256 > ' expected
sudo -v
sudo /bin/bash -euc '
  umask 077
  cd /usr/local/lib/autograde-boot
  [[ $(pwd -P) == /usr/local/lib/autograde-boot && $1 =~ ^[0-9a-f]{64}$ ]]
  dest=Autograde-Vault-f199b2ad85c3.pyz
  [[ ! -e $dest && ! -L $dest ]]
  staged=$(mktemp .vault.XXXXXXXX)
  cat > "$staged"
  printf "%s  %s\n" "$1" "$staged" | sha256sum -c -
  chmod 0644 "$staged"
  ln -T "$staged" "$dest"
  unlink "$staged"
' -- "$expected" < "$name"
sha256sum "$tool"
stat -c '%a %U %h %n' "$tool"
```

실행 도구의 지문과 `644 root 1`을 확인합니다. 등록이 중간에 멈추면 관리자가 임시 파일과 시스템 경로를 직접 조사하세요. 남은 임시 파일을 이어서 설치하거나 출처가 불분명한 파일을 실행하지 마세요.

## 2. 저장장치와 시간 선택

기관에서 미리 연결한 **두 개의 독립된 파일시스템**을 사용합니다. 같은 디스크의 폴더만 나눠서는 장비 손실에 대비할 수 없습니다. 원본 서버를 잃어도 두 저장소에 접근할 수 있어야 합니다. 이 도구는 장치를 마운트하거나 학교 네트워크를 변경하지 않습니다.

| 위치 | 내용 | 실행 전 여유 공간 기준 |
| --- | --- | --- |
| 설치 계정 홈의 `.autograde-vault` | 설정, 실행 기록, 작업 중인 로컬 사본 | 수업 데이터 크기의 3배와 64 MiB |
| 서버의 `/tmp` | 복원 연습용 임시 공간 | 수업 데이터 크기와 64 MiB |
| 보관소 `--storage` | 백업 번호별 폴더와 복구 파일 4개 | 수업 데이터 크기와 8 MiB |
| 대장 `--ledger` | 백업 번호별 JSON 기록과 지문 | 1 MiB 이상 |

보관소와 대장은 루트 파일시스템, 설치 경로 및 홈과 장치 번호가 서로 달라야 합니다. 설치 폴더와 홈 밖에 링크가 없는 절대 경로를 준비하세요. 두 장치에서 각각 **비어 있는 전용 하위 폴더**를 선택합니다. 소유자는 설치 계정, 권한은 폴더 0700, 파일 0600입니다. 동기식 쓰기와 기존 대상을 바꾸지 않는 이름 변경을 지원하는지 시험하세요. 할당량과 다음 백업을 위한 여유 공간도 확인하세요.

```bash
read -r -p '보관소 전용 폴더 > ' storage
read -r -p '대장 전용 폴더 > ' ledger
findmnt -T "$storage"
findmnt -T "$ledger"
stat -c '%d %a %U %n' / "$HOME" "$storage" "$ledger"
df -h "$HOME" /tmp "$storage" "$ledger"
date -u
```

`START.html`의 **예약 시각 계산**에서 한국 시각을 UTC로 바꿉니다. 예를 들어 매일 한국 시각 오전 3시는 전날 UTC 18시입니다. 다음 예시의 `18:00`을 승인한 UTC 시각으로 바꾸세요. `--confirm-interruption`은 점검 시간에 수업 서버 일시 중단을 허용합니다. 설정만으로 타이머가 켜지지는 않습니다.

```bash
at=18:00
/usr/bin/python3.12 -ISB "$tool" configure \
  --storage "$storage" --ledger "$ledger" --at "$at" --confirm-interruption
```

`ok=true`, `enabled=false`와 예약 시각을 확인하고 `store_id`, `ledger_id`, 두 템플릿의 지문을 기관의 별도 관리 기록에 보관합니다. 양쪽 저장소에 생긴 `.autograde-store`는 장치를 식별하는 파일입니다. 편집하거나 다른 장치에 복사하지 마세요.

## 3. 등록하고 다음 실행 확인

관리자가 1단계에서 검증한 root 소유 도구로 서비스와 타이머를 직접 생성합니다. 홈의 파일은 대조에만 사용하세요. 다음 명령은 기존 템플릿이 하나라도 있으면 중단합니다.

```bash
sudo /bin/bash -euc '
  umask 077
  cd /etc/systemd/system
  [[ $(pwd -P) == /etc/systemd/system ]]
  for file in autograde-vault@.service autograde-vault@.timer; do
    [[ ! -e $file && ! -L $file ]]
  done
  tool=/usr/local/lib/autograde-boot/Autograde-Vault-f199b2ad85c3.pyz
  staged=$(mktemp -d .vault-units.XXXXXXXX)
  /usr/bin/python3.12 -ISB "$tool" unit --kind service > "$staged/autograde-vault@.service"
  /usr/bin/python3.12 -ISB "$tool" unit --kind timer --at "$1" > "$staged/autograde-vault@.timer"
  for file in autograde-vault@.service autograde-vault@.timer; do
    chmod 0644 "$staged/$file"
    ln -T "$staged/$file" "$file"
    unlink "$staged/$file"
  done
  rmdir "$staged"
' -- "$at"
```

```bash
cmp "$HOME/.autograde-vault/autograde-vault@.service" /etc/systemd/system/autograde-vault@.service
cmp "$HOME/.autograde-vault/autograde-vault@.timer" /etc/systemd/system/autograde-vault@.timer
sudo systemctl daemon-reload
sudo systemd-analyze verify "$service" "$timer"
```

두 비교가 모두 일치하고 서비스 검사도 통과하면 **타이머만** 활성화하세요.

```bash
sudo systemctl enable --now "$timer"
systemctl is-enabled "$timer"
systemctl is-active "$timer"
systemctl show "$timer" -p TimersCalendar -p NextElapseUSecRealtime
systemctl list-timers --all "$timer"
/usr/bin/python3.12 -ISB "$tool" health
```

`enabled`, `active`, 예약 시각과 다음 실행일, `portal_online=true`를 확인하세요. 목록의 현지 시각과 UTC를 구분합니다. 첫 백업 전에는 상태 조회에서 `missing`이 나올 수 있습니다.

- 예약 시각부터 5분 안에 사전 점검이 끝나야 합니다. 이 시간은 백업의 소요 시간과 다릅니다. 예시에서는 UTC 18시 05분부터 시작을 거부합니다. 전원이 꺼져 놓친 예약은 다음 부팅 때 보충하지 않습니다.
- 포털과 저장소, 대장, 공간, 제출 대기를 확인하고 해당 포털만 중단합니다. 사전 점검 이후에도 제출이 들어올 수 있으니 교수자는 점검 시간에 새 제출을 받지 마세요.
- 백업과 복원 연습 후 외부 사본을 다시 읽어 대장과 대조합니다. 성공하면 로컬 임시 사본을 정리합니다. 작업에 실패해도 이 실행이 중단한 포털은 재시작을 시도합니다. 실제 접속은 다시 확인하세요.

## 4. 수업을 열기 전 확인

같은 설치 계정에서 실행합니다. 새 터미널이라면 1단계의 변수 설정을 먼저 하세요. 매번 새 폴더를 만들고 오류로 끝난 결과도 보존합니다.

```bash
umask 077
reports=$(mktemp -d "$HOME/vault-check.XXXXXXXX")
systemctl show "$service" -p Result -p ExecMainStatus -p ActiveState
/usr/bin/python3.12 -ISB "$tool" health
/usr/bin/python3.12 -ISB "$tool" status > "$reports/status.json"
cat "$reports/status.json"
printf '%s\n' "$reports"
```

완료된 백업 서비스는 `inactive`여도 정상입니다. 최근 실행 시각, `Result=success`, 포털의 `portal_online=true`와 상태 기록을 함께 확인하세요. `status`는 타이머 활성화와 일정, 최신 외부 사본, 대장, 최근 시도와 백업 이후 변화를 점검합니다.

1. `START.html`에서 **상태 기록 열기**를 누르고 방금 만든 `status.json`을 선택하세요. 화면은 파일을 만들 당시 상태를 보여 줍니다.
2. 백업 시각과 번호를 확인하고 제출 접수·채점 결과·결과 공개의 증가 건수를 따로 확인하세요. 세 건수를 합산하지 마세요. 표시가 없으면 0건으로 간주하지 않습니다.
3. `copy_verified=true`는 보관된 사본 대조 결과입니다. 이후 변경, 최근 실패 또는 36시간 이상 지난 백업 등으로 `stale`이 뜨면 최신 복구 시점을 다시 확인하세요. 변경 건수가 0이어도 권한·삭제·동의 철회와 마지막 제출의 증빙을 대조합니다.

**교수자 확인**은 시험 학생의 접속, 공개한 자료와 점수, 미제출 인원 순으로 진행하세요. 마지막 백업 이후의 접수와 변경은 별도 기록에 남깁니다. 상태 화면에 백업 압축 파일이나 파기 이력, 인증 정보를 넣지 마세요.

화면은 선택한 파일을 브라우저 안에서만 읽습니다. 서버가 만든 `status.json`과 `verify.json`의 UTF-8 한 줄 출력을 그대로 사용하세요. 파일당 최대 8,192바이트입니다. 편집한 파일, 도구가 출력한 로그, 배포처를 모르는 기록을 사용하지 마세요. 기입된 값이 일치해도 발행자와 최신 시점은 독립 대장에서 확인해야 합니다.

## 5. 오류 대응과 보관 정책

예약을 멈춰야 한다면 **타이머만** 중지합니다. 이미 진행 중인 작업이 끝날 때까지 기다리세요. 내부 로그는 담당자만 확인하고 지원 요청에는 오류 코드와 시각만 전달합니다.

```bash
sudo systemctl disable --now "$timer"
systemctl show "$service" -p ActiveState -p Result
sudo journalctl -u "$service" -n 40 --no-pager
```

| 표시 | 확인할 일 |
| --- | --- |
| `window`, `schedule`, `queued` | 서버 시계와 UTC 시각, 타이머 등록, 채점 대기를 확인합니다. 서비스 직접 실행으로 시간을 우회하지 마세요. |
| `storage`, `capacity` | 장치 연결과 번호, 경로, 쓰기 권한과 할당량을 확인합니다. 빈 로컬 폴더로 대체하지 않습니다. |
| `configuration`, `work`, `ledger`, `copy` | 설정, 로컬 `pending`, 보관소의 미완료 사본과 대장을 보존합니다. 임의로 파일을 지우거나 대장만 다시 만들지 마세요. |
| `health`, `unit`, `service` | 포털과 예약 서비스 로그를 대조합니다. 재기동이 실패했다면 `/run`의 `autograde-vault-계정명.resume`을 보존하고 관리자가 중단 사유와 재개 가능 여부를 확인합니다. |

같은 설정으로 원인을 해결했다면 3단계의 등록 결과를 대조하고 타이머를 다시 활성화합니다. 설정 변경이나 부분 설치 복구는 기존 설정·장치·예약 기록을 분리 보존하고 담당자 검토 후 진행합니다. 기존 폴더에 `configure`를 반복하지 마세요.

보관소에 새 세대가 있지만 대장에 같은 번호가 없다면 해당 세대는 미완료입니다. 보관소에서 계산한 지문으로 새 대장을 만들지 마세요. 설치 계정의 `.autograde-vault/attempt.json`, `pending`, 미완료 사본과 점검 당시의 독립 기록을 함께 검토합니다. 담당자 승인 후 미완료 자료를 예약 경로 밖의 보호된 조사용 위치로 옮기고 다음 승인 시간에 새 백업을 만드세요. 완료된 최신 자료가 양쪽에서 일치하는지 확인할 때까지 수업 복구에 사용하지 마세요.

보관소의 각 세대와 대장의 같은 번호 기록은 자동 삭제되지 않습니다. 기관은 보관 기간, 파기 승인자와 용량 경보를 지정하고 만료 시 예약을 멈춘 뒤 양쪽을 함께 관리하세요. 별도 장비의 암호화, 접근 권한, 변경 불가 사본과 독립 대장 보존은 기관이 설정합니다. 설치 계정이 두 저장소에 쓸 수 있으므로 장치 번호가 다르다는 사실만으로 변조와 동시 손실을 막을 수 없습니다.

## 6. 독립 대장 대조와 장애 복구

평소에는 원본에서 사본을 점검합니다. **원본을 잃은 경우** 먼저 서버를 격리하고 [비상 복구 절차](ubuntu-emergency-recovery.md) 2단계에서 네 파일을 대조한 뒤 교체 장비를 복원 대기 상태로 준비하세요. 교체 장비에서는 복원 연습 전에 아래 검사를 수행합니다. 설치 전용 계정이 같은 UID로 보관소를 읽을 수 있어야 합니다. 원본의 예약을 새로 설정하지 마세요.

기관에서 별도로 보호한 최신 대장 기록에서 `store_id`, `snapshot_id`, `report_sha256`을 가져옵니다. 이때 `report_sha256`은 `reserve.json`의 지문입니다. 아래에서 실행 도구는 1단계에서 대조한 파일의 절대 경로입니다. 설치 경로는 해당 장비에 이미 존재해야 합니다.

```bash
umask 077
read -r -p '검증한 Vault 도구 경로 > ' tool
read -r -p '설치 경로 > ' root
read -r -p '보관소 전용 폴더 > ' storage
read -r -p '장치 번호 store_id > ' store_id
read -r -p '백업 번호 snapshot_id > ' snapshot
read -r -p '독립 대장의 report_sha256 > ' reserve_sha
check=$(mktemp -d "$HOME/vault-copy.XXXXXXXX")
/usr/bin/python3.12 -ISB "$tool" verify --root "$root" --storage "$storage" \
  --store-id "$store_id" --snapshot-id "$snapshot" --reserve-sha256 "$reserve_sha" \
  > "$check/verify.json"
cat "$check/verify.json"
printf '%s\n' "$check"
```

`ok=true`와 `copy_verified=true`를 확인하세요. 같은 번호의 상태 기록이 있으면 `START.html`에서 `status.json`을 연 뒤 **사본 기록 열기**로 `verify.json`을 추가합니다. 이 검사는 지정한 세대의 사본을 대조합니다. 최신 여부나 복원 가능 여부를 보증하지 않습니다.

보관소의 백업 번호 폴더에는 `archive.tar.gz`, `source.json`, `closure.json`, `reserve.json`이 있습니다. 대응하는 대장 항목은 순서대로 `archive_sha256`, `source_sha256`, `closure_sha256`, `report_sha256`입니다. 지문이 다르거나 이후 제출·파기·권한 변경을 확인할 수 없으면 복원을 보류하세요. 이전 세대를 임의로 선택하지 마세요.

복원 연습과 복원, 비공개 수업 점검은 `RECOVERY.html`에서 이어갑니다. 백업 이후 변경은 자동 재생되지 않습니다. 수업 공개에는 기관의 별도 결정이 필요합니다. 실제 기관망과 장치에서 복구 시간과 누락 건수를 기록하세요. [정기 백업 검증](../testing/ubuntu-vault.md)에서 모의 수업의 시험 범위를 확인할 수 있습니다.
