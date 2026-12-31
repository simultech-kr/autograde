# 임시 채점 엔진 운영

**Ubuntu 24.04 전용 시험 서버 · Python 평가판 `d833beb51633`** 전산 담당자가 모의 학생 40명의 동시 제출과 복원을 확인합니다. 시험 중 채점 서버를 의도적으로 중단합니다. 운영 서버와 학생 PC에서는 실행하지 마세요.

## 장비 확인

### 분리된 시험 장비

- Ubuntu 24.04, systemd, cgroup v2, Ubuntu용 docker.io 29와 containerd 이미지 저장소를 준비합니다. 다른 Docker 엔진이나 소켓이 동작하지 않고 재부팅해도 자동으로 시작되지 않는 전용 장비를 사용하세요.
- Python 3.12와 venv·ensurepip, Node.js 정식판 24.15 이상 24.x 또는 26.x, npm, Git, Nginx와 OpenSSL이 필요합니다. 내부 TCP 18080~18082, UDP 18082를 비워 두세요.
- 채점 이미지와 컨테이너 계층은 최대 1,536 MiB의 서비스 전용 임시 공간에 둡니다. **설치 폴더, SQLite, 제출물, 점수, 백업과 시험 결과는 일반 디스크에 보관합니다.** 서비스가 정상 종료되면 임시 공간은 해제됩니다.

```sh
dpkg --print-architecture
systemctl is-active docker.service docker.socket
systemctl is-enabled docker.service docker.socket
systemctl list-sockets --all
pgrep -x dockerd
command -v docker
/usr/bin/dockerd --version
node --version
npm --version
free -h
df -h /tmp /run
```

**기존 서비스나 소켓이 활성화됐거나 활성화 예정이면 멈추세요.** 기존 엔진을 끄거나 소켓을 바꾸지 않습니다. 서비스 조회는 비활성 상태에서도 0 이외의 종료 코드를 낼 수 있습니다. 운영 계정의 첫 `docker`는 `/usr/bin/docker`여야 합니다.

### 전산 담당자가 받을 파일

같은 버전의 엔진, Ubuntu 검사기와 설치판 폴더를 준비합니다. 설치 ZIP은 압축을 풀지 마세요. 비공개 채점 자료가 있으므로 학생에게 제공하지 않습니다. **엔진 폴더**에서 아래 첫 줄의 지문을 기관이 별도로 받은 값과 대조한 뒤 둘째 줄을 실행합니다. 검사기와 ZIP도 3단계에서 각각 대조합니다.

```sh
sha256sum SHA256SUMS
sha256sum --check --strict SHA256SUMS
```

## 서비스 등록

### 시스템 관리자만 최초 1회

**전용 소켓을 사용하는 계정은 호스트 관리자 수준의 권한을 갖습니다.** 아래 `agoperator`를 신뢰하는 전용 운영 계정으로 바꾸세요. 학생·교수자·공용 웹 계정에는 이 권한을 부여하지 않습니다.

```sh
id agoperator
systemctl cat autograde-grader.service
getent group autograde-engine
ls -ld /etc/autograde-grader /run/autograde-grader /run/docker.sock /run/docker.pid 2>/dev/null
```

운영 계정이 존재하고 기존 유닛·추가 설정·그룹·경로가 모두 없을 때만 새로 등록합니다. 기존 등록이 있으면 관리자가 설정과 서비스 파일을 대조하세요. 일치하면 등록을 생략하고 다르면 중단합니다. 아래 블록은 다른 계정이 수정할 수 없는 검증된 엔진 폴더에서 실행하세요.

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
    with p.open('xb') as out:
        out.write(pathlib.Path(p.name).read_bytes())
        out.flush()
        os.fchmod(out.fileno(), 0o644)
PY
sudo cmp daemon.json /etc/autograde-grader/daemon.json
sudo cmp autograde-grader.service /etc/systemd/system/autograde-grader.service
sudo systemd-analyze verify /etc/systemd/system/autograde-grader.service
sudo groupadd --system autograde-engine
sudo usermod -aG autograde-engine agoperator
sudo systemctl daemon-reload
)
```

### 기동할 때마다

포털이 중지됐고 다른 엔진과 진행 중인 채점이 없을 때 관리자가 실행합니다. 자동 시작은 설정하지 않습니다.

```sh
sudo systemctl start autograde-grader.service
systemctl is-active autograde-grader.service
systemctl show autograde-grader.service -p MainPID -p FragmentPath -p DropInPaths
```

`active`, 0보다 큰 프로세스 번호, 등록한 유닛 경로와 추가 설정 없음을 확인합니다. 실패하면 5단계의 장애 대응을 따르세요.

## 채점기 준비

### 전용 운영 계정으로 다시 로그인

여기부터는 일반 계정으로 Bash를 사용합니다. 매번 새 터미널에서는 세 폴더의 상위 경로를 `media`에 지정합니다. 링크를 거치지 않는 절대 경로를 사용하세요. 아래 예시는 Intel·AMD 표준판입니다. ARM은 `amd64`를 `arm64`로, Google 연동판은 `standard`를 `google`로 바꿉니다.

```sh
umask 077
media="$HOME"
engine="$media/Autograde-Engine-d833beb51633/Autograde-Engine-d833beb51633.pyz"
checker="$media/Autograde-Ubuntu-Check-d833beb51633/Autograde-Check-ubuntu-amd64.pyz"
archive="$media/Autograde-Portal-Python-d833beb51633/Autograde-Portal-standard.zip"
id -nG
sha256sum "$checker" "$archive"
```

`autograde-engine` 그룹과 원본 지문 두 개를 확인합니다. 아래 명령으로 설치판과 초기 엔진 상태를 확인하세요.

```sh
python3.12 -ISB "$checker" --archive "$archive" --verify-only
python3.12 -ISB "$engine" status
```

서비스를 새로 시작하면 채점 이미지가 비어 있습니다. `needs_grader` 또는 이미 준비된 `ready` 상태에서만 진행합니다. 사용 중인 컨테이너가 없어야 합니다.

```sh
python3.12 -ISB "$engine" prepare --checker "$checker" &&
python3.12 -ISB "$engine" status &&
python3.12 -ISB "$engine" probe
```

검사기에서 채점 이미지를 등록하거나 기존 지문을 대조한 뒤 읽기 전용 모의 입력으로 Python 실행을 확인합니다. 세 명령이 모두 성공해야 합니다. **서비스 재시작 후에도 이 단계를 반복합니다.**

## 포털 연결

### 설치 전 모의 수업

포털을 시작하기 전에 새 결과 폴더 이름을 정합니다. 기본 Docker용 검사기의 직접 실행 명령은 사용하지 않습니다. 전용 엔진에서는 아래 `trial`과 `verify`를 사용합니다. 첫 명령은 시험을 진행하고 둘째 명령은 저장된 결과를 다시 대조합니다.

```sh
result="$HOME/result-standard-amd64-01"
python3.12 -ISB "$engine" trial --checker "$checker" --archive "$archive" --output "$result" &&
python3.12 -ISB "$engine" verify --checker "$checker" --archive "$archive" --output "$result"
```

작업자 2개로 웹 20명과 IDE 제출 경로 20명의 첫 제출·재제출을 처리합니다. 시험 서버 중단과 재기동 후 **결과 공개 80건, 복원 후 답안 원본 일치 80건, 추가 제출 후 백업 81건**을 확인하세요. 최신 60점과 이전 최고 100점을 구분합니다. 접수부터 채점 시작까지와 결과 공개까지의 시간을 각각 기록하세요. 결과 폴더는 원본 지문과 함께 보관합니다.

### 이전 결과가 있을 때만 비교하기

일반 검사기로 시험한 결과가 있으면 같은 CPU와 설치판의 전용 엔진 결과와 비교할 수 있습니다. 기본 시험을 위해 이 서버의 엔진을 바꾸지 마세요. 각 폴더에 `summary.json`, `verified.json`, `RESULT.html`이 있어야 합니다. 아래 첫 줄의 경로를 실제 기본 시험 결과 폴더로 바꾸세요. 파일만 읽으므로 서버나 Docker를 실행할 필요가 없습니다.

```sh
baseline="$HOME/baseline-standard-amd64-01"
python3.12 -ISB "$media/Autograde-Engine-d833beb51633/Autograde-Compare.pyz" \
  --baseline "$baseline" --dedicated "$result" --output "$HOME/compare-standard-amd64-01.html"
```

생성된 HTML을 열어 첫 제출 접수 시간과 접수 후 채점 시작까지 걸린 시간을 확인하세요. 마지막 행은 접수부터 결과 공개까지 걸린 전체 시간입니다. 이미 있는 파일은 덮어쓰지 않습니다. 장비와 동시 부하 조건은 시험 담당자가 따로 대조하세요.

### 별도의 시험 포털을 설치할 때

모의 수업의 임시 설치는 성공 후 정리됩니다. 모의 수업만 필요했다면 5단계로 이동하세요. 포털도 시험하려면 설치판 폴더의 `START.html`에서 새 폴더에 설치 자료를 준비하고 `Autograde-Institution-Python/START-HERE.md`를 엽니다. 서버 설치용 의존성과 HTTPS 인증서는 별도로 준비합니다.

**전용 엔진 점검과 채점기 등록은 3단계에서 마쳤습니다. 기본 Docker를 새로 기동하지 마세요.** 아래 명령으로 전용 엔진의 저장소 이름과 다이제스트를 대조합니다. 일치하면 CPU에 맞는 다음 값 전체를 설치 안내서 2단계의 `runner_image`에 지정하세요. 목록에서 생략될 수 있는 `docker.io/library/`도 포함합니다.

```sh
python3.12 -ISB "$engine" run -- /usr/bin/docker image ls --digests --no-trunc
```

- amd64 · `docker.io/library/autograde-kit-python-312-4427763a1ba36f5a@sha256:4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab`
- arm64 · `docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6`

안내서의 `source` 폴더에서 설정한 `profile`을 사용합니다. **새 설치에서만** 아래 명령을 순서대로 실행한 뒤 설치 안내서 3단계에 따라 최초 관리자를 만듭니다. 기존 설치에서는 설치와 관리자 생성을 반복하지 않습니다.

```sh
python3.12 -ISB "$engine" run -- bash scripts/deploy/ubuntu.sh plan --profile "$profile" &&
python3.12 -ISB "$engine" run -- bash scripts/deploy/ubuntu.sh preflight --profile "$profile" &&
python3.12 -ISB "$engine" run -- bash scripts/deploy/ubuntu.sh install --profile "$profile"
```

### 포털을 시작할 때마다

포털이 중지된 상태에서만 시작합니다. `run --`은 해당 명령과 하위 프로세스에만 전용 엔진 연결을 전달합니다. **기관이 승인한 운영 명령만 실행하세요.** 학생 답안이나 임의의 명령을 넣으면 호스트에서 실행됩니다.

```sh
python3.12 -ISB "$engine" run -- bash scripts/deploy/ubuntu.sh start --profile "$profile" &&
bash scripts/deploy/ubuntu.sh status --profile "$profile"
```

`running`이 참이면 안내서 4~6단계에 따라 HTTPS, 관리자 로그인, 모의 과제의 제출과 재제출을 확인하세요. 이미 실행 중인 포털은 엔진을 다시 시작해도 자동으로 연결이 바뀌지 않습니다.

## 종료와 복구

### 포털을 설치한 경우

새 제출을 중지하고 대기·실행 중인 채점이 끝날 때까지 기다립니다. 같은 `source` 폴더에서 설치 프로필을 확인하고 포털부터 중지하세요. 수업 보관은 개인정보 파기 절차이므로 종료에 사용하지 않습니다.

```sh
bash scripts/deploy/ubuntu.sh stop --profile "$profile"
bash scripts/deploy/ubuntu.sh status --profile "$profile"
```

### 모의 수업과 포털 시험 공통

포털 중지와 시험 종료를 확인한 뒤 운영 계정에서 실행합니다. 조회가 실패하거나 목록이 비어 있지 않으면 엔진을 끄지 마세요.

```sh
python3.12 -ISB "$engine" run -- /usr/bin/docker ps --all --quiet
```

목록이 비었을 때만 시스템 관리자가 아래 명령으로 명시적으로 종료합니다. `inactive`와 전용 경로가 사라졌는지 확인합니다. 비활성 상태 조회는 0 이외의 종료 코드를 낼 수 있습니다.

```sh
sudo systemctl stop autograde-grader.service
systemctl is-active autograde-grader.service
test ! -e /run/autograde-grader
```

독립 Nginx와 백업은 설치 안내서에 따라 별도로 관리하세요. 재부팅 후에는 **서비스 기동 → 채점기 준비 → 포털 시작** 순서로 진행합니다.

### 장애 대응

- 권한 오류가 나면 전용 운영 계정의 새 로그인과 그룹을 확인합니다. 소켓을 전체 공개하지 마세요.
- 서비스 시작 실패나 공간 부족 시 관리자만 `sudo journalctl -u autograde-grader.service -b --no-pager -n 40`으로 현장 로그를 확인합니다. 잔여 경로와 컨테이너는 임의로 지우지 않습니다.
- 검사 중단이나 지문 불일치 시 원본과 실패 기록을 보존합니다. 인증 자료가 남을 수 있으므로 작업 폴더와 전체 로그를 공유하지 마세요. 원인을 해결한 후 새 결과 폴더에서 재시험합니다.
- 채점 중 장애가 났다면 접수번호를 확인합니다. 중복 제출을 요청하지 말고 이전 작업 종료와 복구를 확인한 뒤 교수자 화면에서 중단된 답안 한 건부터 재채점하세요.
