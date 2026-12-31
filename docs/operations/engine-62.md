# 임시 채점 엔진 운영

**Ubuntu 24.04 전용 시험 서버에서 R10.49.62 Python 채점의 대기 시간을 비교합니다.** 학생이나 교수자가 실행할 작업은 없습니다. 내부 평가용 선택 기능이며 기관 인수와 배포자 서명 전입니다. 시험 분반과 모의 답안만 사용하세요.

## 장비 확인

### 어떤 자료가 남나요?

채점 엔진이 사용하는 이미지와 컨테이너 계층을 서비스 전용 임시 파일시스템에 둡니다. 용량 상한은 1,536 MiB입니다. 시스템이 공간을 미리 전부 할당하지는 않습니다. 서비스가 정상 종료되고 마운트가 해제되면 이 영역이 사라집니다.

**수업 데이터는 일반 디스크에 둡니다.** 설치 폴더, SQLite, 학생 제출물, 점수, 로그, 원본 설치 ZIP과 백업은 임시 영역 밖에 보관하세요. 임시 저장소는 백업이나 개인정보 완전 삭제를 대신할 수 없습니다. 스왑·오류 덤프·비정상 종료 잔여물은 기관 정책에 따라 점검하세요.

### 도입 경계

- 별도 시험 장비에서만 진행합니다. 다른 Docker 서비스와 소켓 활성화, 컨테이너 작업이 없고 재부팅해도 자동으로 시작되지 않아야 합니다. [Docker의 다중 데몬 안내](https://docs.docker.com/reference/cli/dockerd/#run-multiple-daemons)를 확인하세요. 기존 엔진을 자동으로 멈추거나 설정을 바꾸지 않습니다.
- 기관이 준비한 Ubuntu 24.04, systemd, cgroup v2, Linux용 Ubuntu docker.io 29와 containerd 이미지 저장소를 사용합니다. 시험 구성은 ARM64 8 vCPU, 메모리 8 GiB입니다. 이 수치는 최소 사양이나 수용 인원 보장이 아닙니다. 부하 중 메모리와 디스크 여유를 별도로 측정하세요.
- Python 3.12와 venv, Git, Nginx, Node.js 정식판 24.15 이상 24.x 또는 26.x, npm이 필요합니다. 실행기는 운영 계정의 절대 경로 순서를 유지합니다. 첫 `docker`의 실제 경로는 `/usr/bin/docker`여야 합니다. 상대 경로와 상위 폴더를 참조하는 경로는 제외합니다. 여러 버전이 있으면 아래 명령의 버전을 확인하세요. 명령을 찾지 못하거나 구버전이면 기관 담당자가 시험 장비를 준비한 뒤 다시 확인합니다.

```sh
uname -m
systemctl is-active docker.service docker.socket
systemctl is-enabled docker.service docker.socket
systemctl list-sockets --all
pgrep -x dockerd
ls -l /usr/bin/docker /usr/bin/dockerd
/usr/bin/dockerd --version
command -v docker
node --version
npm --version
free -h
df -h /tmp /run
```

**충돌하면 이 단계에서 멈춥니다.** 서비스가 active, activating, enabled이거나 기본 소켓·PID 또는 별도 dockerd가 있으면 기존 관리자가 확인해야 합니다. inactive, disabled 또는 미설치 조회는 0 이외의 종료 코드를 낼 수 있습니다. 비어 있는 장비가 아니면 기존 설치 절차를 유지하세요.

### 받는 파일

전산 담당자는 비공개 폴더에 `Autograde-Engine-R10.49.62` 한 세트와 CPU·로그인 방식이 맞는 원본 통합 ZIP 한 개를 받습니다. ZIP에는 비공개 채점 자료가 있습니다. 학생과 공유하지 마세요.

도구 폴더에서 `SHA256SUMS` 자체의 지문을 독립 경로로 받은 값과 먼저 대조한 뒤 목록 전체를 검사합니다. 파일 대조만으로 발행자 신원이 증명되지는 않습니다. 통합 ZIP은 기존 신규 설치 검증 화면에서도 별도로 대조합니다.

```sh
sha256sum SHA256SUMS
sha256sum --check --strict SHA256SUMS
```

## 서비스 등록

### 관리자만 최초 1회

검증한 원본을 다른 계정이 수정할 수 없는 폴더에 두고 시스템 관리자가 작업합니다. 아래 예시의 `agoperator`는 기관이 미리 만든 전용 서버 운영 계정으로 바꾸세요. 이 계정에는 직접 로그인할 수 있어야 합니다.

**전용 소켓 접근자는 호스트 관리자 수준의 권한을 갖습니다.** 전용 그룹은 신뢰하는 서버 운영 계정만 사용합니다. 교수자, 학생, 일반 실습실 계정이나 범용 웹 계정은 추가하지 마세요. [Docker 권한 안내](https://docs.docker.com/engine/install/linux-postinstall/)를 확인하세요. 이 구성은 별도 호스트 보안 심사를 대체하지 않습니다.

그룹, 설정 폴더, 유닛 또는 같은 이름의 덮어쓰기 설정이 하나라도 있으면 새로 등록하지 마세요. 아래는 읽기 전용 확인 명령입니다. 두 번째 명령은 기존 유닛과 추가 설정이 없어야 하고, 마지막 두 명령은 출력이 없어야 합니다.

```sh
id agoperator
systemctl cat autograde-grader.service
getent group autograde-engine
ls -ld /etc/autograde-grader /run/autograde-grader /run/docker.sock /run/docker.pid 2>/dev/null
```

기관이 승인한 빈 시험 서버에서 관리자 권한으로 아래 블록을 실행합니다. 먼저 맨 아래의 계정명을 확인하고 괄호 전체를 함께 실행하세요. 중간에 실패하면 권한 부여 전에 중단됩니다. 복사 명령은 두 경로에 파일이 모두 없을 때만 실행되며 기존 파일을 덮어쓰지 않습니다.

```sh
(
set -e
/usr/bin/dockerd --validate --config-file="$PWD/daemon.json"
sudo mkdir -m 0755 /etc/autograde-grader
sudo /usr/bin/python3.12 -ISB - <<'PY'
import os, pathlib
targets = (pathlib.Path('/etc/autograde-grader/daemon.json'),
           pathlib.Path('/etc/systemd/system/autograde-grader.service'))
if any(os.path.lexists(p) for p in targets):
    raise SystemExit('existing file')
for p in targets:
    content = pathlib.Path(p.name).read_bytes()
    with p.open('xb') as out:
        out.write(content)
        out.flush()
        os.fchmod(out.fileno(), 0o644)
PY
sudo cmp daemon.json /etc/autograde-grader/daemon.json
sudo cmp autograde-grader.service /etc/systemd/system/autograde-grader.service
sudo systemd-analyze verify /etc/systemd/system/autograde-grader.service
sudo groupadd --system autograde-engine
sudo usermod -aG autograde-engine agoperator
)
```

### 기동할 때마다

처음 등록했다면 관리자가 `sudo systemctl daemon-reload`를 실행합니다. 이 서비스에는 자동 시작 설정이 없습니다. 시작 전에는 기존 서버와 채점 작업이 모두 중지됐는지 확인합니다. 시작 실패 시 강제로 파일을 지우지 마세요.

```sh
sudo systemctl start autograde-grader.service
systemctl is-active autograde-grader.service
systemctl show autograde-grader.service -p MainPID -p FragmentPath -p DropInPaths
```

`active`와 0보다 큰 주 프로세스 번호, 등록한 서비스 경로 및 추가 설정 없음을 확인합니다. 서비스는 자신의 마운트 공간에서 임시 파일시스템과 내장 containerd의 경로를 검사합니다. 일반 셸의 `df`만으로 해당 영역을 판정하지 마세요. [Ubuntu systemd 실행 환경](https://manpages.ubuntu.com/manpages/noble/man5/systemd.exec.5.html)과 [Docker 저장 경로](https://docs.docker.com/engine/daemon/)를 참고하세요.

## 채점기 준비

### 전용 운영 계정으로 다시 로그인

이제부터 서비스 시작·종료 외에는 sudo를 쓰지 않습니다. 새 터미널에서 매번 두 경로를 실제 경로로 지정하세요. 별칭이나 연결 폴더는 쓰지 않습니다. 예시는 Ubuntu ARM64 표준판입니다. x86-64는 `amd64`, Google 로그인판은 `google` 파일을 사용합니다.

```sh
engine="$HOME/Autograde-Engine-R10.49.62/Autograde-Engine-R10.49.62.pyz"
kit="$HOME/Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip"
id -nG
python3.12 -ISB "$engine" status
```

`autograde-engine` 그룹을 확인합니다. 처음 시작했을 때 `needs_grader`와 종료 코드 1이 정상입니다. 이미지가 이미 준비됐으면 `ready`가 나옵니다. 두 경우에만 다음 단계로 진행하세요. 실행 중인 수업이나 다른 컨테이너가 있을 때는 등록하지 않습니다.

### 원본에서 등록하고 모의 입력 확인

```sh
python3.12 -ISB "$engine" prepare --server "$kit"
python3.12 -ISB "$engine" status
python3.12 -ISB "$engine" probe
```

**진행 조건은 installed 또는 present → ready → passed 순서입니다.** 첫 명령은 원본 ZIP과 동봉 채점기의 지문을 검사합니다. 이미 있으면 지문과 실행을 확인해 그대로 사용합니다. 등록에 쓴 전용 임시 사본은 작업 후 정리합니다. 두 번째는 이미지 확인, 세 번째는 모의 파일을 읽기 전용으로 연결해 별도 컨테이너에서 Python 실행을 확인합니다. 서버의 점수 반영까지 확인하려면 다음 단계가 필요합니다.

자동 점검 시 세 명령 끝에 `--json`을 붙일 수 있습니다. `ok`와 `code`를 함께 확인하세요. 계정·프로필·학생 파일은 전달하지 않습니다. `production_approved`는 항상 거짓입니다.

## 포털 연결

### 신규 설치만

검증한 통합 ZIP의 바깥 압축을 비공개 폴더에 풉니다. 최상위 `START.html`에서 `server/START.html`을 열고 설정을 작성해 `server/classroom.json`으로 저장합니다. **내장 안내의 기본 Docker 점검과 포털 기동 명령은 이 안내의 전용 엔진 명령으로 대체합니다.** `check.py`가 보이는 폴더에서 시작합니다. 기존 프록시는 `Autograde-Setup.pyz check`와 `Autograde-Setup.pyz install`에만 `--existing-proxy`를 붙이세요.

```sh
python3.12 -ISB "$engine" run -- python3.12 -ISB check.py --check &&
cd server &&
python3.12 -ISB "$engine" run -- python3.12 -ISB Autograde-Setup.pyz check &&
python3.12 -ISB "$engine" run -- python3.12 -ISB Autograde-Setup.pyz install &&
python3.12 -ISB "$engine" run -- python3.12 -ISB Autograde-Setup.pyz inspect
```

설치 대조 후 최초 관리자, Google 로그인판의 기관 설정, HTTPS 인증서와 프록시는 `START.html`의 해당 단계를 따릅니다. **기존 서버라면 다시 설치하거나 관리자를 만들지 마세요.**

### 포털 시작과 실제 채점 확인

`server/`에서 아래 값을 읽고 `root`가 전용 디스크의 설치 경로와 맞는지 확인합니다. `status`에서 서비스 중단이 확인됐을 때만 아래 시작 명령으로 넘어가세요. 기존 포털이 실행 중이면 `start`를 다시 호출해도 연결이 바뀌지 않습니다.

```sh
root=$(python3.12 -ISB -c 'import json; print(json.load(open("classroom.json", encoding="utf-8"))["install_dir"])')
printf '%s\n' "$root"
deploy="$root/source/scripts/deploy/deploy.py"
profile="$root/deployment.json"
python3.12 -ESB "$deploy" status --profile "$profile"
```

포털을 시작할 때마다 아래 첫 줄을 사용합니다. `run --`은 현재 계정과 이 명령의 하위 프로세스에만 전용 소켓을 전달합니다. **승인한 운영 명령만 실행하세요.** 학생 코드나 임의의 셸 명령을 넣으면 호스트에서 실행됩니다. 다른 서비스 관리자를 통한 자동 시작은 이 절차에서 지원하지 않습니다.

```sh
python3.12 -ISB "$engine" run -- python3.12 -ESB "$deploy" start --profile "$profile"
python3.12 -ESB "$deploy" status --profile "$profile"
```

`running` 확인 후 기존 설치 안내에 따라 프록시를 준비하고 `python3.12 -ESB "$deploy" check --profile "$profile"`을 실행합니다. 내부 8개와 HTTPS 8개 경로를 확인합니다. 교수자 운영 화면에서 Python 예제 점검 후 시험 분반에 모의 답안을 제출하고 재제출합니다. 접수번호, 최신 점수, 이전 최고점, 재기동 후 이력이 모두 맞아야 합니다.

## 종료와 복구

### 수업이 끝났을 때

새 제출을 멈추고 대기·실행 중 채점이 모두 끝났는지 확인합니다. 포털 연결 단계에서 지정한 `deploy`, `profile` 경로를 다시 확인합니다. 엔진이 응답하지 않아도 포털 중지와 상태 확인은 엔진 도구를 거치지 않습니다.

```sh
python3.12 -ESB "$deploy" stop --profile "$profile"
python3.12 -ESB "$deploy" status --profile "$profile"
```

포털이 중지됐고 다른 작업이 없을 때만 운영 계정에서 아래 명령을 실행합니다. 첫 줄의 목록이 비어 있지 않거나 조회가 실패하면 원인을 확인하기 전까지 종료하지 않습니다. 중지 후에는 `inactive`이며 전용 경로가 없어야 합니다. 독립 Nginx는 별도로 관리합니다. 수업 보관은 개인정보를 파기하므로 종료 목적으로 사용하면 안 됩니다.

```sh
python3.12 -ISB "$engine" run -- /usr/bin/docker ps --all --quiet
```

목록이 비었음을 확인한 뒤 시스템 관리자가 실행합니다.

```sh
sudo systemctl stop autograde-grader.service
systemctl is-active autograde-grader.service
test ! -e /run/autograde-grader
```

종료 후 백업은 원래 수업 서버 절차대로 진행합니다. 다음 수업에서는 **서비스 기동 → 채점기 준비 → 포털 시작**을 반복합니다. 재설치하지 않습니다. 재부팅 후에도 동일합니다.

### 중단 후 복구

- 채점 중 장애가 났다면 접수번호와 대기열을 먼저 확인합니다. 학생에게 같은 답안을 중복 제출하도록 요청하지 마세요. 새 제출을 중지하고 포털 상태와 수업 디스크를 확인합니다.
- 관리자만 `sudo journalctl -u autograde-grader.service -b --no-pager -n 40`으로 로컬 로그를 확인합니다. 설정 파일, 원본 답안과 전체 로그는 전송하지 마세요. 잔여 경로, 다른 엔진 또는 공간 부족 문제를 먼저 해결합니다.
- 원본 ZIP과 데이터 백업을 보존하세요. 기존 방식으로 복귀해야 하면 서비스와 전용 엔진을 정상 종료하고 원래 검증된 별도 장비·환경에서 기존 채점기, 데이터, 포털과 모의 제출을 재검증합니다. 원래 장비에 기본 Docker를 켜서 병행하지 않습니다.

### 자주 보는 상태 코드

- `unavailable` · 전용 서비스와 소켓이 준비됐는지 확인합니다. 기본 Docker로 자동 연결하지 않습니다.
- `permission` 또는 `account` · 일반 운영 계정으로 새로 로그인하고 그룹과 전용 소켓 권한을 확인합니다. 소켓을 전체 공개하지 않습니다.
- `configuration` 또는 `engine` · 관리자 소유 설정 원본·소켓·엔진 라벨과 경로를 대조합니다.
- `media` 또는 `identity` · 원본 파일명과 CPU, ZIP 및 이미지 지문을 확인합니다. 기존 태그를 바꾸지 마세요.
- `occupied` · 다른 이미지나 컨테이너를 임의로 지우지 말고 관리자를 통해 사용 여부를 확인합니다.
- `load` 또는 `probe` · 메모리·임시 공간, 입력 파일 권한과 컨테이너 격리 설정을 확인합니다. 전용 시험을 중단하고 점검합니다.
