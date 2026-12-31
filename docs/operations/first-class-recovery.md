# 첫 수업 서버의 백업과 비상 복구

**대상** · Ubuntu 24.04, Python 수업 검토판 `7b9bba1fb0d4`. 원본 A가 정상일 때 준비한 자료로, A에 접속할 수 없을 때 다른 장비 B에서 복구합니다. 시험에는 모의 분반과 합성 계정을 사용합니다. 이 도구에는 운영 공개 승인이 포함되지 않습니다.

| 상황 | 진행할 단계 |
| --- | --- |
| A에서 수업을 운영 중입니다. | 1단계에서 백업과 복구 기록을 함께 만듭니다. |
| 원본을 잃었고 복구 자료와 독립 대장이 모두 있습니다. | A의 접근과 쓰기를 차단하고 2단계부터 진행합니다. |
| 백업만 있거나 최신 파기 기록을 확인할 수 없습니다. | 복구를 보류하고 원본과 별도 대장을 확인합니다. 이 도구로 누락된 사전 기록을 사후 생성할 수 없습니다. |
| B의 복원이 이미 시작됐습니다. | 현재 자료와 기록을 보존하고 4단계에서 확인합니다. 같은 설치나 복원을 반복하지 마세요. |

## 공통 준비

설치 전용 일반 계정으로 Bash에서 실행합니다. 원본과 교체 장비에서 각각 **복구 도구 폴더**로 이동합니다. 경로는 링크와 `..`가 없는 절대 경로를 사용하세요. 한 장비에서는 같은 터미널을 유지하세요. 각 단계의 출력이 예상과 다르면 다음 작업을 멈추세요.

```bash
umask 077
recovery_dir=$(pwd -P)
sha256sum SHA256SUMS
```

발행 담당자가 독립된 경로로 전달한 목록 지문과 일치할 때만 다음을 실행합니다. 폴더 안의 파일과 함께 받은 지문만으로 발행자를 확인할 수 없습니다.

```bash
sha256sum -c SHA256SUMS
```

세 파일이 모두 일치하면 도구 이름과 A의 설치 경로를 지정합니다. B에서도 A와 **같은 설치 경로**를 입력하되 미리 만들지 않습니다.

```bash
setup="$recovery_dir/Autograde-Restore-Setup-7b9bba1fb0d4.pyz"
recovery="$recovery_dir/Autograde-Recovery-7b9bba1fb0d4.pyz"
read -r -p 'A의 설치 절대 경로 > ' root
cli="$root/source/scripts/deploy/deploy.py"
profile="$root/deployment.json"
vault=$(mktemp -d "$HOME/recovery.XXXXXXXX")
printf '이번 작업의 비공개 폴더 %s\n' "$vault"
```

이 도구 묶음에는 서버, 설치 보조기, 채점 이미지, 인증 파일과 백업이 없습니다. 이 자료는 기관이 승인한 별도 경로에서 같은 판으로 준비하세요. 모든 작업 폴더를 설치 경로 밖에 둡니다.

## 1. A에서 장애 전에 준비할 일

교수자가 제출 마감, 채점 완료, 개인 자료·성적 공개와 회수, 미제출·재제출 내역을 확인합니다. 전산 담당자는 추가 쓰기와 예약 작업을 멈추고 **해당 서버**를 종료합니다. 자동 시작을 설정했다면 해당 인스턴스를 정지하고 비활성화하세요. 기관의 다른 서비스는 유지하세요.

별도로 확인한 `Autograde-Ubuntu-Operations-7b9bba1fb0d4.zip`을 풀고 `Autograde-Transfer.pyz`와 `SHA256SUMS`가 있는 폴더를 지정합니다.

```bash
read -r -p '운영 도구 폴더 절대 경로 > ' operations
(cd "$operations" && sha256sum -c SHA256SUMS)
python3.12 -ESB "$cli" status --profile "$profile"
```

검사에 통과하고 `result.running=false`이면 백업합니다.

```bash
python3.12 -ESB "$cli" backup --profile "$profile" --destination "$vault"
```

`result.backup=completed`를 확인하고 출력에서 `archive`, `sha256`, `snapshot_id`를 별도 대장에 기록하세요.

```bash
read -r -p '방금 만든 백업 파일 절대 경로 > ' archive
read -r -p '백업 sha256 > ' pin
python3.12 -ISB "$operations/Autograde-Transfer.pyz" source --root "$root" \
  --archive "$archive" --sha256 "$pin" --report "$vault/source.json"
```

`ok=true`, `version=2`, `phase=source`와 다섯 `publication_checks` 항목이 모두 참인지 확인합니다. 이 절차에서는 `target` 단계로 이동하지 않습니다.

```bash
read -r -p 'source의 report_sha256 > ' source_sha
python3.12 -ISB "$recovery" reserve --root "$root" --archive "$archive" \
  --sha256 "$pin" --vault "$vault" --source-sha256 "$source_sha"
```

`next=offsite`와 같은 `snapshot_id`를 확인합니다. 도구가 외부에 파일을 전송하지는 않습니다. 백업 세대마다 다음 네 파일을 원본과 분리된 기관 승인 암호화 저장소에 복사하고, 지문을 접근 권한이 분리된 대장에 기록하세요. 파일은 설치 계정 소유 `0600`, 폴더는 `0700`으로 보관합니다.

| 보관할 사본 | 별도 대장에 기록할 지문 |
| --- | --- |
| 백업 사본 `archive.tar.gz` | `archive_sha256` |
| `source.json` | `source_sha256` |
| `closure.json` | `closure_sha256` |
| `reserve.json` | `reserve`에서 받은 `report_sha256` |

A의 원본 이름과 파일 내용은 그대로 둡니다. 별도 대장에는 판·설치 설정, 백업 번호와 시각, 담당자도 기록합니다. 비밀번호·토큰·학생별 점수는 기록하지 마세요. **수업 보관·삭제, 동의 철회, 권한, 제출, 성적과 자료 공개 상태가 바뀌면** 외부 변경 기록과 복구 세트를 갱신하세요. 이전 상태를 복구하면 안 되는 경우 해당 세대의 사용을 중단합니다.

## 2. B에 복구 자료와 빈 서버 준비

A가 격리됐는지 확인합니다. B는 A와 다른 시스템 ID를 가진 Ubuntu 24.04 장비여야 합니다. CPU, 로그인 방식, 설치 경로와 ID, 채점 이미지와 루브릭 설정은 A와 같아야 합니다. 기본 로컬 Docker, Node.js, Nginx, TLS, 시각, 복원 공간을 확인하고 **공통 준비**를 실행합니다.

새 `$vault`에 위의 네 파일만 복사하세요. 최신 독립 대장에서 읽은 값을 사용합니다. 백업에서 추출한 파기 기록이나 지금 계산한 지문으로 대장 값을 교체하지 마세요.

```bash
archive="$vault/archive.tar.gz"
read -r -p '대장의 백업 지문 > ' pin
read -r -p '대장의 source 지문 > ' source_sha
read -r -p '최신 파기 이력 지문 > ' closure_sha
read -r -p '대장의 reserve 지문 > ' reserve_sha
(
  cd "$vault" || exit 1
  for value in "$pin" "$source_sha" "$closure_sha" "$reserve_sha"; do
    [[ $value =~ ^[a-f0-9]{64}$ ]] || exit 1
  done
  printf '%s  %s\n' "$pin" archive.tar.gz "$source_sha" source.json \
    "$closure_sha" closure.json "$reserve_sha" reserve.json | sha256sum -c -
)
```

네 지문이 모두 맞고 최신 변경을 입증할 수 있을 때만 진행합니다. 기관이 별도 검증한 같은 판의 `Autograde-Install.pyz`와 설치 ZIP, CPU용 런타임이 있는 **수령 폴더**로 이동하세요. 예시는 표준판 ARM64입니다. Google 연동판은 `google`, x86-64는 `amd64`를 지정합니다.

```bash
portal=Autograde-Portal-standard.zip
runtime=Autograde-Runtime-arm64.zip
python3.12 -ISB Autograde-Install.pyz prepare --archive "$portal" \
  --runtime "$runtime" --directory classroom-setup
```

이미 준비한 경우 `prepare`를 반복하지 마세요. `classroom-setup/classroom.local`의 `installation_id`, `install_dir`와 `instructor_rubric_web_enabled`를 A와 맞춥니다. B의 웹·API 주소, 접근 대역, 인증서와 키 경로를 설정합니다. 기관에서 채점 이미지 등록을 승인한 뒤 다음을 실행합니다.

```bash
python3.12 -ISB Autograde-Install.pyz register-grader --archive "$portal" --runtime "$runtime"
python3.12 -ISB Autograde-Install.pyz preflight --archive "$portal" \
  --runtime "$runtime" --directory classroom-setup
```

`status=checked`를 확인하고 B의 복원 대기 상태를 점검합니다.

```bash
check_autograde_replacement() {
  python3.12 -ISB "$setup" "$1" --archive "$portal" --runtime "$runtime" \
    --directory classroom-setup --source-report "$vault/source.json" --source-sha256 "$source_sha"
}
check_autograde_replacement inspect
```

`status=new`일 때만 다음 한 줄을 실행합니다. 이미 `restore-pending`이면 건너뜁니다.

```bash
check_autograde_replacement install
```

`status=restore-pending`, `restored=false`, `service_started=false`를 확인합니다. B에서는 일반 설치, 첫 관리자 등록, 자동 기동을 하지 마세요. 빈 `data`에 자료를 직접 넣지 않습니다.

## 3. B에서 복원 연습과 변경 검토

```bash
python3.12 -ESB "$cli" status --profile "$profile"
```

`result.running=false`, `result.restore_pending=true`를 확인한 뒤 연습합니다.

```bash
check_autograde_recovery() {
  local phase=$1
  shift
  python3.12 -ISB "$recovery" "$phase" --root "$root" --archive "$archive" \
    --sha256 "$pin" --vault "$vault" --source-sha256 "$source_sha" \
    --closure-sha256 "$closure_sha" --reserve-sha256 "$reserve_sha" "$@"
}
check_autograde_recovery rehearse
```

`phase=rehearse`, `next=review`와 백업 번호를 확인하고 `report_sha256`을 대장에 기록하세요. 담당자와 교수자가 백업 시점부터 마지막 쓰기 시점까지의 독립 기록을 확인합니다.

- 수업 보관·삭제, 동의 철회, 수강 취소, 교수자 권한·MFA, 좌석 토큰과 로그인 연동 상태
- 제출·재제출, 성적 정정과 공개 회수, 개인 자료의 수신자 변경, 강의자료와 과제 버전

근거가 끊겼거나 누락된 제출, 되살아날 권한·성적·자료가 하나라도 있으면 **복원을 보류**하세요. 도구는 백업 이후 변경을 재생하지 않으며 담당자의 실사 여부를 자동으로 확인할 수 없습니다.

## 4. 승인한 백업만 복원하고 검증

검토 완료와 승인자를 기록한 뒤 한 번만 실행하세요.

```bash
read -r -p '대장의 rehearsal 지문 > ' rehearsal_sha
read -r -p '대조 완료한 백업 snapshot_id > ' approved_snapshot
check_autograde_recovery restore --rehearsal-sha256 "$rehearsal_sha" \
  --confirm-access-review "$approved_snapshot" --confirm-changes-reviewed
```

`phase=restore`와 `access_review_confirmed=true`이면 `report_sha256`을 기록합니다. 실패하거나 `next=stop_and_inspect`가 나오면 기동·재설치·재복원을 멈추고 `status`와 작업 기록을 담당자에게 인계하세요. 성공하면 **서버 시작이나 새 백업 전에** 다음을 실행합니다.

```bash
read -r -p '대장의 restored 지문 > ' restored_sha
check_autograde_recovery verify --rehearsal-sha256 "$rehearsal_sha" --restored-sha256 "$restored_sha"
```

`phase=verify`, `next=private_lesson`, 같은 `snapshot_id`와 `report_sha256`을 확인하세요. 검증은 새 복원을 실행하지 않습니다.

## 5. 비공개 시험과 인계

1. Google 연동판은 인증 파일을 B에 따로 제공하고 설치 안내의 `check-google`과 기관 계정 시험을 진행합니다. 표준판은 건너뜁니다.
2. B에서만 설치 안내의 서버 시작과 HTTPS 점검을 진행합니다. 관리자·교수자는 새로 로그인합니다. 복원 전의 로그인 세션과 미사용 과제 수령 코드가 거부되는지 확인합니다.
3. 모의 분반에서 두 학생의 개인 PDF, 공개 성적 열과 미제출 상태를 확인합니다. 예를 들어 A 학생의 백업 전 점수가 100점이면 60점 답안으로 재제출한 뒤 최신 60점과 이전 최고 100점을 확인합니다. 다른 학생의 화면에는 이 제출 결과가 없어야 합니다.
4. B의 채점과 쓰기를 멈춘 뒤 **새 폴더에서** 1단계를 다시 진행합니다. 기관 승인 후 B 한 대만 엽니다. 장애 중 별도로 접수한 과제의 시각과 누락을 대조하세요.
