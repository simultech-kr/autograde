# Ubuntu 재부팅 후 수업 서버 자동 시작

**기관 전산 담당자용 · Ubuntu 24.04 · 선택 설치**

한 번 등록하면 로그인 전에도 systemd가 설치 계정으로 포털, 채점 작업자, IDE API와 Next.js를 시작합니다. 기관의 프록시를 유지할지, Autograde 전용 Nginx까지 함께 시작할지 선택하세요. 학교 DNS·방화벽·기존 Nginx 설정은 변경하지 않습니다.

## 1. 적용할 서버 확인

이 도구는 기관 내부 평가용입니다. 설치한 수업 서버와 별도로 검증한 시작 도구를 사용합니다. Ubuntu 24.04 ARM64 가상 서버에서 두 표준판의 재부팅과 재제출을 확인했습니다. Google 연동판은 원본 파일 대조까지 완료했으며 재부팅과 실제 로그인은 별도로 검증해야 합니다. 일반 수업에 적용하기 전에 같은 CPU·설치판·프록시 구성의 실제 장비에서 5단계를 완료하세요.

- 설치와 첫 관리자 생성을 마친 Python 수업 서버 한 대에서 진행합니다. 오프라인 설치판 `08ca712571a0`과 첫 분반 검토판 `6e6e9655ee88` 중 **설치한 판의 파일만** 사용하세요. Google 연동판은 해당 판의 `check-google`도 먼저 통과해야 합니다.
- 기존 수동 실행으로 학생·교수자 포털과 채점을 먼저 시험하세요. 부팅 시점에 설치 계정의 홈, 설치 폴더, Python 3.12, Node.js, 로컬 Docker와 승인된 채점 이미지에 접근할 수 있어야 합니다. 로그인해야 열리는 암호화 홈이나 셸 초기화에만 의존하는 경로는 먼저 점검하세요.
- 일반 설치 계정은 영문 소문자 또는 밑줄로 시작하고 이후 소문자·숫자·밑줄·하이픈을 사용하는 최대 32자 이름이어야 합니다. 한 계정에 한 설치만 연결합니다. 내부 포트가 고정되어 같은 서버에 여러 설치를 동시에 시작할 수 없습니다. 홈 경로에 다른 사용자가 쓸 수 없어야 합니다. 설치 폴더와 서버 자료는 설치 계정 전용으로 유지하세요. Docker는 기본 로컬 소켓을 사용합니다. Docker 운영 권한은 전산 담당자가 승인한 전용 계정에만 부여하세요. 설치 계정의 Python 프로그램을 관리자 권한으로 실행하지 마세요.

| 선택 | 언제 사용하나요? | 부팅 시 HTTPS 담당 |
| --- | --- | --- |
| `existing` | 학교 프록시가 이미 있거나 443 포트가 필요할 때 | 기관이 프록시의 자동 시작, 인증서, 웹·API 경로 및 접근 대역을 관리합니다. |
| `dedicated` | 예를 들어 웹 20010, IDE API 20000을 이 설치 전용으로 사용할 때 | 설치 계정으로 전용 Nginx를 실행합니다. 포트 두 개가 비어 있어야 하며 설치 계정이 인증서와 전용 개인키를 읽을 수 있어야 합니다. |

기존 프록시는 IDE API를 `127.0.0.1:18080`, Python 웹을 `127.0.0.1:18081`, Next.js의 `/app` 경로를 `127.0.0.1:18082`로 연결합니다. 설치 폴더의 `config/nginx.conf`와 `config/nginx-next.locations.conf`에서 상세 경로와 허용 대역을 검토하세요. 내부 포트를 외부에 직접 열지 마세요.

## 2. 전산 담당자가 시작 도구 등록

기관 승인 경로로 받은 `Autograde-Ubuntu-Boot` 폴더를 관리자만 쓸 수 있는 `/root` 아래에 보관합니다. 별도로 신뢰할 수 있는 경로에서 **이 폴더의 SHA256SUMS 파일 자체에 대한 SHA-256 지문**을 받으세요. 압축 파일이나 서버 설치판의 지문과 다릅니다.

관리자 Bash에서 아래 명령을 실행합니다. 기존에 같은 서비스나 다른 자동 시작 작업이 있다면 담당자와 전환 일정을 먼저 정하세요. 설치 폴더가 생성한 `services/autograde.service`는 이 절차에서 사용하지 않습니다.

```bash
systemctl list-unit-files 'autograde-portal@*.service'
systemctl list-units --all 'autograde-portal@*.service'
```

두 목록에 기존 항목이 없을 때만 처음 등록합니다. 지문이 다르거나 대상 경로가 있으면 중단합니다. 실패한 경우 아래 단계를 이어서 실행하지 마세요. 등록 명령에는 권한 있는 전산 담당자의 승인이 필요합니다.

```bash
(
  set -euC
  umask 022
  test "$(id -u)" -eq 0
  cd /root/Autograde-Ubuntu-Boot
  read -r -p '별도로 확인한 SHA256SUMS 지문 64자리 > ' pin
  [[ "$pin" =~ ^[0-9a-f]{64}$ ]]
  printf '%s  SHA256SUMS\n' "$pin" | sha256sum --strict -c -
  sha256sum --strict -c SHA256SUMS
  dest=/usr/local/lib/autograde-boot
  unit=/etc/systemd/system/autograde-portal@.service
  test ! -e "$unit"
  test ! -L "$unit"
  mkdir -m 0755 "$dest"
  install -m 0644 portal_boot.py "$dest/portal_boot.py"
  cat autograde-portal@.service > "$unit"
  cmp portal_boot.py "$dest/portal_boot.py"
  cmp autograde-portal@.service "$unit"
  systemd-analyze verify "$unit"
  systemctl daemon-reload
)
```

## 3. 설치 계정으로 수동 실행 종료

수업 중에는 전환하지 않습니다. 학생에게 미제출 코드 저장을 안내하고 마지막 접수와 채점 완료를 대조하세요. **일반 설치 계정**의 Bash에서 새 터미널을 열 때마다 아래 변수부터 지정합니다. `root`에는 `install_dir`에 지정한 설치 경로를 입력하세요.

```bash
umask 077
read -r -p '설치 폴더의 절대 경로 > ' root
profile="$root/deployment.json"
tool="$root/source/scripts/deploy/deploy.py"
boot=/usr/local/lib/autograde-boot/portal_boot.py
printf '관리자에게 전달할 서비스 이름은 autograde-portal@%s.service\n' "$(id -un)"
/usr/bin/python3.12 -ESB "$tool" status --profile "$profile"
```

수동으로 시작한 이 설치의 포털이 실행 중일 때만 `stop`을 실행합니다. 이미 자동 시작을 사용한다면 6단계로 이동하세요.

```bash
/usr/bin/python3.12 -ESB "$tool" stop --profile "$profile"
/usr/bin/python3.12 -ESB "$tool" status --profile "$profile"
```

`running`이 `false`인지 확인합니다. 종료 중이거나 응답이 없으면 기다렸다가 상태를 다시 조회하세요. 전환 전 설치판 안내서에 따라 백업과 복원 검사를 마칩니다.

**수동 전용 Nginx를 사용한 경우에만** 실행 계정, 프로세스의 시작 인수와 설치 경로, `run/nginx.pid`가 가리키는 프로세스가 일치하는지 확인합니다. 이 설치 계정으로 시작한 전용 프록시가 맞을 때만 아래 종료 명령을 사용하세요. 기관 공용 Nginx는 유지합니다. 소유자를 확인할 수 없다면 서버 관리자에게 확인을 요청하세요.

```bash
nginx -p "$root/" -c "$root/config/nginx.conf" -s quit
```

## 4. 자동 시작 방식 선택

설치 계정에서 다음 두 명령 중 **하나만** 실행하세요. 기관 내부 인증기관을 쓰면 선택한 명령 끝에 `--ca /절대경로/기관-CA.pem`을 추가합니다. 인증서 확인에 사용할 공개 CA 파일을 지정하세요. 개인키를 전달하지 마세요.

```bash
# 학교 프록시 유지
/usr/bin/python3.12 -ISB "$boot" configure --root "$root" --proxy existing
```

```bash
# 전용 Nginx도 함께 시작
/usr/bin/python3.12 -ISB "$boot" configure --root "$root" --proxy dedicated
```

성공하면 설치 계정의 `$HOME/.autograde-boot.json`에 설정이 저장됩니다. 권한은 `0600`이며 기존 파일은 덮어쓰지 않습니다. 아직 자동 시작이 켜지지는 않았습니다.

전산 담당자는 **관리자 Bash**에서 3단계에서 전달받은 이름을 사용합니다. 아래 예시의 `autograde`를 실제 설치 계정 이름으로 바꾸세요. 서비스의 `User=%i`는 이름의 `@` 뒤에 지정한 계정을 사용합니다. 관리자 계정 이름을 넣지 마세요.

```bash
unit=autograde-portal@autograde.service
systemctl cat "$unit"
```

등록한 파일과 일치하고, 승인하지 않은 추가 설정이 없을 때 같은 터미널에서 활성화하세요.

```bash
systemctl enable --now "$unit"
systemctl is-enabled "$unit"
systemctl is-active "$unit"
systemctl show "$unit" -p User -p MainPID -p NRestarts -p Result
```

`enabled`, `active`, 정확한 설치 계정과 0보다 큰 주 프로세스 번호를 확인합니다. 시작 실패 시 등록만 남을 수 있으므로 6단계를 확인하세요.

## 5. 실제 부팅과 수업 점검

`check` 결과에서 `ok`, `enabled`, `docker`와 `internal`, `https`의 각 항목이 모두 `true`여야 합니다. `api_route`는 IDE API, `instructor_login`은 교수자 로그인, `student_bootstrap`은 학생 로그인 준비, `next`는 Next.js 상태를 뜻합니다. 시스템 D-Bus가 없는 최소 설치에서는 서비스 등록 링크와 실제 프로세스 그룹, 소유자, 실행 명령을 대조합니다.

서비스 준비 완료는 내부 8개 경로, 채점 이미지와 선택한 전용 Nginx의 포트가 준비됐다는 뜻입니다. **설치 계정**에서 아래 명령으로 외부 HTTPS까지 확인하세요.

```bash
/usr/bin/python3.12 -ISB /usr/local/lib/autograde-boot/portal_boot.py check
```

1. 서비스 등록·실행 계정과 로컬 Docker, 내부 8개 및 HTTPS 8개 경로가 모두 통과했는지 확인합니다. 별도 실습실 PC에서 `/instructor/login`, `/app/student`, IDE 서버 연결을 확인합니다.
2. 허가된 점검 시간에 전산 담당자가 재부팅합니다. **설치 계정에 로그인하기 전에** 관리자가 4단계의 상태 조회만 반복하고 별도 PC에서 포털을 엽니다. 이때 수동으로 서비스를 시작하면 자동 시작 여부를 판정할 수 없습니다.
3. 설치 계정에서 `check`를 다시 실행합니다. 시험 학생으로 과제를 받아 제출·재제출하고, 교수자 화면에서 최신 점수와 이전 최고점, 재부팅 전 제출 이력을 대조합니다. 실제 Google 로그인과 Classroom은 사용할 때 별도 시험합니다.

점검표에는 설치판, CPU, 프록시 방식, 부팅 시각, 첫 접속 시각, 점검 결과와 실패한 단계만 남깁니다. 계정 비밀번호, 학생 정보, 인증 파일, 로그 전체를 전달하지 마세요.

## 6. 장애 대응과 수동 운영 복귀

서버 시작은 최대 6분, 종료는 최대 130초 동안 기다립니다. 초기 설정 오류가 발생하면 시작을 중지합니다. Docker가 늦게 준비되거나 Next.js가 예기치 않게 중단되면 10초 뒤에 다시 시도합니다. 5분 동안 네 번으로 시작 횟수를 제한합니다. HTTPS 진단 실패만으로 서비스를 재시작하지 않습니다.

설치 정보와 수업·관리자 DB 및 쓰기 기록 파일의 마지막 변경 시각보다 운영체제 시각이 이르면 새 연결을 열기 전에 최대 100초간 기다립니다. 이 검사는 시계가 과거로 돌아간 일부 상황을 감지합니다. 정상 시각을 보장할 수 있도록 기관에서 시각 동기화를 설정하세요. 도구는 장비 시계, 채점 결과, 공개일을 수정하지 않습니다.

| 증상 | 담당자가 할 일 |
| --- | --- |
| 상태에 `clock_wait`가 표시됨 | 관리자가 `timedatectl status`로 서버 시각과 동기화 상태를 확인합니다. 시각이 정상인데도 반복되면 백업에서 복구한 파일의 기록 시각을 확인하세요. 파일이나 성적 시각을 직접 바꾸지 마세요. |
| 등록했는데 시작되지 않음 | 관리자 Bash에서 `systemctl status "$unit" --no-pager`와 `journalctl -b -u "$unit" -n 50 --no-pager`로 이번 부팅의 실패 단계를 확인합니다. 설치 계정과 경로, 복원·갱신 진행 여부, Docker와 승인된 이미지, Google 설정을 확인합니다. |
| 내부 점검 실패 | `logs/portal.log`, `logs/web.log`와 18080~18082 포트를 확인합니다. 다른 설치나 수동 서버가 실행 중이면 소유자를 확인하세요. |
| 내부는 통과하고 HTTPS만 실패 | 두 주소의 DNS, 인증서 체인과 만료일, 접근 허용 범위, 프록시 경로를 확인합니다. 전용 모드에서는 `logs/nginx-error.log`도 확인합니다. 인증서 검증을 끄지 마세요. |
| 재시도 제한에 도달 | 원인을 해결한 뒤 관리자가 `systemctl reset-failed "$unit"`과 `systemctl start "$unit"`을 순서대로 실행하고 5단계를 반복합니다. |

**중단을 수반하는 백업, 갱신, 복원, 프록시 전환 또는 수동 운영 복귀** 전에는 제출과 채점이 끝난 뒤 관리자 Bash에서 해당 인스턴스만 중지하고 자동 시작을 해제합니다. 아래에서 `unit`은 4단계의 실제 서비스 이름입니다.

```bash
systemctl disable --now "$unit"
systemctl show "$unit" -p ActiveState -p UnitFileState -p MainPID -p Result
```

`inactive`, `disabled`, `MainPID=0`, 정상 종료를 확인하고 설치 계정에서 3단계의 `status`도 확인합니다. 오류나 미완료 작업이 있으면 복구하기 전까지 설치 파일과 DB를 보존합니다.

- **기존 설정으로 재개**하려면 관리자가 4단계의 `enable --now`부터 반복합니다.
- **설치판·경로·프록시 방식·CA 변경** 시 설치 계정으로 기존 설정을 보관하고 4단계부터 다시 진행합니다. 새 설치판의 지원 여부를 먼저 확인하세요.

```bash
saved=$(mktemp -d "$HOME/.autograde-boot-backup.XXXXXXXX") &&
  mv -n -- "$HOME/.autograde-boot.json" "$saved/" &&
  printf '이전 설정 보관 위치 %s\n' "$saved"
```

- **수동 운영으로 복귀**하려면 자동 시작을 해제한 상태에서 설치 계정으로 다음 명령을 실행합니다. 3단계에서 정한 경로를 사용합니다. 기존 학교 프록시는 그대로 둡니다. 전용 고포트 프록시를 직접 운영했던 경우에만 `proxy-start`를 실행하세요.

```bash
/usr/bin/python3.12 -ESB "$tool" start --profile "$profile"
# 수동 전용 프록시를 다시 시작할 때만 아래 줄의 주석을 제거합니다.
# /usr/bin/python3.12 -ESB "$tool" proxy-start --profile "$profile"
/usr/bin/python3.12 -ESB "$tool" check --profile "$profile"
```

수동 점검은 자동 시작 설정의 `--ca`를 읽지 않습니다. 기관 CA를 사용한다면 수동 `check` 명령 앞에 `SSL_CERT_FILE=/절대경로/기관-CA.pem`을 붙이세요. 실습실 PC의 실제 접속과 제출도 다시 확인합니다.
