# Ubuntu 24.04에서 기관 평가판 시험하기

**이미 접속할 시험 서버가 있으면 [학생 PC 설치](#학생-pc-설치)와 [모의 수업](#모의-수업)만 진행하세요.** 새 시험 서버가 필요하면 [서버 준비](#서버-준비)부터 진행합니다. 일반 학생과 분리된 계정과 빈 시험 분반을 사용하세요.

| 대상 | 준비할 파일 | 확인 범위 |
| --- | --- | --- |
| 학생 PC 한 대 | [0.5.41 설치 스크립트](#github에서-바로-설치) 또는 IDE ZIP | 접속, 제출, 재제출, 좌석 교대와 작업 복원 |
| 평가 서버 한 대 | 기종별로 서명된 `shipment`와 `Autograde-School-Lab-81c570880dc0.zip` | Ubuntu 24.04 AMD64 또는 ARM64에 Python 수업 서버 설치 |
| 실습실 인수 | 위 서버와 서로 다른 실물 PC 두 대 | 관리자가 발급한 같은 점검 회차로 두 좌석 확인 |

`git pull`은 소스와 안내 문서를 갱신합니다. 설치 ZIP, 학교별 서명 자료와 인증서는 별도 전달물입니다. 학생 PC에는 서버 설치 자료, 서명 자료, 교수자용 모의 수업 ZIP을 복사하지 마세요.

## 학생 PC 설치

1. 새 일반 계정으로 Ubuntu 그래픽 데스크톱에 로그인합니다. `dpkg --print-architecture`가 `amd64`여야 합니다. 여유 공간 3 GiB 이상과 GTK, `libatomic1:amd64`, 한글 글꼴, `unzip`이 필요합니다. IDE에는 Node.js와 Python 3.12가 포함됩니다. 관리자 권한으로 IDE를 실행하거나 Chromium 격리 기능을 끄지 마세요.
2. 현재 평가판의 기본 학생 웹 주소는 `https://ai.cbchoi.info:20010`, API 주소는 `https://ai.cbchoi.info:20000`입니다. 다른 서버를 시험한다면 먼저 전산 담당자가 [기관 기본 주소 설정](../../ide/code-oss/linux/INSTALL-LINUX.md#기관-서버를-모든-좌석에서-기본으로-열기)을 확인하고 아래 두 주소도 교체하세요. URL 인수는 설정과 대조할 값입니다. 입력한 주소를 기기에 저장하지 않습니다.
3. GitHub에서 바로 설치하거나 오프라인 전달 ZIP을 사용합니다. 두 경로 모두 동일한 미서명 시험판입니다.

### GitHub에서 바로 설치

Ubuntu 그래픽 터미널에서 일반 계정으로 실행합니다. `curl`, `unzip`, `sha256sum`, `tar`, `flock`과 여유 공간 4 GiB를 준비하세요. 다음 명령은 [GitHub Release](https://github.com/simultech-kr/autograde/releases/tag/ide-linux-v0.5.41)의 스크립트와 525 MiB ZIP, 압축 내부 파일을 대조합니다. 파일을 새로 받을 수 있는 폴더에서 실행하세요.

```bash
curl -qfsSL --proto '=https' --proto-redir '=https' -o install-ubuntu-lab.sh \
  https://github.com/simultech-kr/autograde/releases/download/ide-linux-v0.5.41/install-ubuntu-lab.sh &&
printf '%s  %s\n' baeaa5991f9e628ad40b6efdb33aa309f82b70c772bf6ab90833a9a7ee1b5c4a install-ubuntu-lab.sh | sha256sum -c - &&
bash install-ubuntu-lab.sh
```

편집기 창이 자동으로 닫힐 때까지 기다리세요. **3/3 정상**이면 앱 메뉴의 **Autograde IDE**를 엽니다. 연결 오류가 있으면 학생 로그인 전에 다음 명령으로 재점검합니다. 확인하려는 기관의 두 주소를 입력하세요. 기존 설치를 유지하고 ZIP을 다시 받지 않습니다.

```bash
bash install-ubuntu-lab.sh --check-classroom \
  --portal-url https://ai.cbchoi.info:20010 --api-url https://ai.cbchoi.info:20000
```

종료 코드 1은 다운로드·파일 확인·설치 과정에서 중단된 경우입니다. 설치기 출력을 확인하고 해결한 뒤 같은 명령을 반복하세요. 종료 코드 2는 설치 후 수업 점검에서 문제가 발견된 경우입니다. [연결 진단](ubuntu-seat-0541.md#연결을-다시-확인할-때)을 참고하세요. 정상이라면 [모의 수업](#모의-수업)으로 이동합니다.

### 전달받은 ZIP으로 설치

[시험판 전달 폴더](ubuntu-seat-0541.md#전달-폴더와-설치)의 ZIP을 받은 디렉터리에서 Bash로 실행하세요. 별도 경로로 전달받은 지문도 대조합니다.

```bash
portal=https://ai.cbchoi.info:20010
api=https://ai.cbchoi.info:20000
folder=Autograde-Ubuntu-0.5.41-663f9fe8
(
  set -euo pipefail
  test "$(dpkg --print-architecture)" = amd64
  test "$(id -u)" -ne 0
  test ! -e "$folder" && test ! -L "$folder" || exit 1
  printf '%s  %s\n' f6c08be37df4d4718a76c831bdd73ffb55c42102ad430e8068f1fde6c322ac6e "$folder.zip" | sha256sum -c -
  unzip -n "$folder.zip"
  cd "$folder"
  sha256sum -c SHA256SUMS
  bash ./install-python-demo.sh --verify-settings --portal-url "$portal" --api-url "$api"
)
```

시험 창이 닫히고 **수업 준비 3/3 정상**이 표시되는지 확인합니다. 브라우저로 학생 웹 주소의 `/app/student`를 열고 앱 메뉴에서 **Autograde IDE**를 실행하세요. 3/3은 웹·API·내장 Python의 상태입니다. 실제 채점은 모의 수업에서 확인합니다.

설치가 끝난 계정에서 같은 터미널로 다시 점검하려면 압축을 풀었던 디렉터리의 상위 폴더에서 다음을 실행합니다.

```bash
bash "$folder/install-python-demo.sh" --check-classroom --verify-settings \
  --portal-url "$portal" --api-url "$api"
```

- `settings_mismatch`가 나오면 기관 설정의 두 주소와 점검 주소를 비교합니다. 다른 서버로 학생 정보를 입력하지 마세요.
- `2/3` 또는 `invalid_response`이면 웹 주소의 `/app/healthz`와 API 주소의 `/v1/healthz`를 각각 확인하세요. API 응답의 서비스 이름은 `autograde-ide-api`입니다. [포털 점검](portal-health.md)에서 Nginx와 Next.js 연결을 확인합니다.

## 모의 수업

관리자·교수자·학생은 각각 다른 브라우저 프로필을 사용합니다. 같은 PC에서 학생이 바뀌는 단계는 **같은 실습 계정**으로 시험합니다.

1. 관리자는 웹 주소의 `/instructor/login`에서 개인 계정과 MFA를 확인합니다. **교과목·첫 분반 등록**에서 시험 분반을 만들고 담당 교수자를 배정합니다.
2. 교수자는 **모의 수업 준비 → 모두 받기**에서 받은 파일을 풀고 `START.html`을 엽니다. 빈 학번 방식 분반에 `roster.csv`를 반영하고 A(990001)와 B(990002)만 있는지 확인한 뒤 수업을 시작합니다. 두 학생은 [가입과 수강 신청](first-portal-class.md#학생)을 완료합니다. 학생 계정 활성화 코드는 학생 웹에서 사용합니다.
3. 교수자는 **과제 관리 → 새 과제 등록 → 덧셈 초안 만들기**에서 수령 기간과 채점 직후 결과 공개를 확인하고 검증 후 **브라우저 + IDE**로 공개합니다. 학생 A는 웹에서 해당 과제의 **수령 코드**를 발급받아 IDE 학습 홈에 입력합니다. 과제명과 `main.py`를 확인하고 공개 예제를 실행합니다.
4. 시험 담당자가 A로 접속해 기본 덧셈 과제의 입력문 아래에 `print(x + y)`를 추가하고 **공식 제출**합니다. 100점 확인 후 출력문을 `print(abs(x + y))`로 바꿔 다시 제출합니다. **최신 60점, 이전 최고 100점**과 제출 이력 두 건을 IDE와 웹에서 대조합니다. B는 미제출이어야 합니다. 수업 준비 점검의 Python 정답·오답 100점·0점은 별개 검사입니다.
5. A가 파일에 표시용 주석을 추가하고 **서버 저장** 완료를 확인한 뒤 **공용 실습 종료**를 누르고 웹에서도 로그아웃합니다. B가 새 코드로 같은 자리를 사용할 때 A의 코드·로그인·점수가 보이면 시험을 중단합니다. B 종료 후 A가 새 코드로 재접속해 **서버 작업 저장본 복원**으로 주석을 확인하세요. 공식 제출 횟수는 두 건 그대로여야 합니다. 직접 내보낸 파일은 종료 후에도 남습니다.

## 서버 준비

**학교별 신규 설치용입니다.** 기존 수업을 유지하려면 [갱신과 복귀](attachment-update.md)를 사용하세요. 발급을 직접 담당한다면 공급 장비에서 [한 학교에 발급하기](service-school.md#한-학교에-발급하기)를 따라 준비합니다. 표준판은 `standard`, 기종은 `ubuntu-amd64` 또는 `ubuntu-arm64`입니다. 실제 발급 대장 없이 내부에서 설치만 연습하려면 [별도 직접 설치 절차](direct-install.md)를 사용합니다.

### 전달물 확인

전용 일반 계정에서 Python 3.12 전체 설치와 venv·pip, Git, OpenSSH, OpenSSL, unzip, Nginx, Node.js 24.15 이상인 24.x 또는 정식 26.x와 npm을 준비합니다. 채점에는 로컬 Linux Docker와 containerd 이미지 저장소를 사용합니다. 학교에서 승인한 두 HTTPS 주소, 인증서와 키, 허용할 실습실 접속 대역을 확인하세요. Docker는 서버 설치 계정에서 사용할 수 있어야 합니다.

새 비공개 작업 폴더에 통합 ZIP과 해당 학교의 `shipment`를 두고 그 폴더에서 실행합니다.

```bash
umask 077
work="$(pwd -P)"
dpkg --print-architecture
python3.12 --version
node --version
npm --version
docker info --format '{{.OSType}} {{.Architecture}}'
nginx -v
```

```bash
(
  set -euo pipefail
  zip=Autograde-School-Lab-81c570880dc0.zip
  test -d shipment/order && test -d shipment/support || exit 1
  test ! -e tool && test ! -L tool || exit 1
  printf '%s  %s\n' 79939e61b567ae30049fe8812fc9b946a7fa98a4b23c30b44b723d8488e63150 "$zip" | sha256sum -c -
  unzip -n "$zip"
  (cd tool && sha256sum -c SHA256SUMS)
  python3.12 -ISB tool/School-Intake.pyz
)
```

기관 코드, 발급 번호, 설치판과 공개키 지문을 대조합니다. 생성된 `request.json`의 사본을 [공급 담당자](service-school.md#학교의-요청에-답하기)에게 보내고 `response.json`과 `response.json.sig`를 해당 요청 원본 옆에 둡니다. 24시간 안에 같은 작업 폴더에서 다음 명령을 실행하고 서명 4개와 파일 11개 확인 후 `yes`를 선택합니다.

```bash
python3.12 -ISB tool/School-Intake.pyz
```

### 설치와 기동

아래 예는 첫 요청입니다. 다른 번호이면 실제로 확인한 요청 번호를 사용하세요. 각 단계가 실패하면 원인을 확인한 뒤 해당 단계에서 재개합니다.

```bash
classroom="$work/checks/request-000001/verified/classroom"
ready="$classroom/ready"
prepared="$ready/Autograde-Institution-Python"
grader="$classroom/Autograde-Python-Grader-linux-$(dpkg --print-architecture).pyz"
python3.12 -ISB "$grader" --verify-only && python3.12 -ISB "$grader" --check
```

채점 이미지 미등록으로 확인된 경우에만 `python3.12 -ISB "$grader" --install`을 실행하고 `--check`를 반복합니다. 출력된 `저장소@sha256:…` 전체를 사용하세요.

```bash
cd "$prepared" && sha256sum -c SHA256SUMS
```

검사가 모두 통과하면 **동봉된** 설정을 복사합니다. Git 작업 폴더의 일반 배포 예시와 기본값이 다릅니다.

```bash
profile="$prepared/classroom.local"
cp -n "$prepared/source/config/deployment/institution-ubuntu.example.json" "$profile"
```

`classroom.local`의 `install_dir`은 쓰기 가능한 상위 폴더 아래 아직 없는 절대 경로로 지정합니다. `web_url`, `api_url`, `tls_certificate`, `tls_key`, `allowed_cidrs`, `runner_image`를 수정하고 `uvicorn-asgi`와 `python`은 유지합니다. 표준판은 Google 설정을 추가하지 않습니다.

1. `$ready/portal-offline.html`을 열고 새 터미널에서 해당 `ready` 폴더로 이동하세요. 파일 지문 대조가 포함된 **파일 확인 → 빌드 시험 → 환경 점검 → 새로 설치** 명령을 순서대로 실행합니다. 각 단계가 성공하고 마지막에 `installed`, `restore_pending=false`인지 확인합니다. 동봉 문서의 일반 설치 명령을 반복하지 마세요.
2. 첫 터미널로 돌아가 아래 명령을 실행합니다.

```bash
cd "$prepared/source" && bash scripts/deploy/ubuntu.sh setup-status --profile "$profile"
```

`first_admin`이 `create` 또는 `resume`일 때만 다음 명령을 사용합니다. `restore-pending`이면 관리자 생성과 기동을 멈춥니다.

```bash
bash scripts/deploy/ubuntu.sh init-admin --profile "$profile" --username owner --name '기관 관리자'
bash scripts/deploy/ubuntu.sh setup-status --profile "$profile"
```

`ready` 확인 후 시작합니다.

```bash
bash scripts/deploy/ubuntu.sh start --profile "$profile" &&
bash scripts/deploy/ubuntu.sh status --profile "$profile"
```

`running=true`이면 설치 경로의 `config/nginx.conf`, `config/nginx-next.locations.conf`, `config/DNS-records.txt`를 점검합니다. 기존 프록시가 있는 경우 담당자가 필요한 경로만 반영합니다. 전용 시험 서버에서 승인받은 독립 프록시에 한해 `$prepared/START-HERE.md`의 **4. HTTPS로 연결**을 따릅니다.

```bash
bash scripts/deploy/ubuntu.sh check --profile "$profile"
```

`internal`과 `https`가 각각 8/8이면 학생 PC에서 [모의 수업](#모의-수업)을 진행합니다. [실습실 인수](service-school-lab.md#서버와-두-좌석의-현장-확인)는 사전 검수 후 별도로 시작하세요. 서버 검사부터 15분 안에 두 PC에서 각 8/8, 마지막 5분 내 관리자 운영 점검 7/7과 기록 저장까지 마칩니다.

[기존 검증 결과](../testing/service-school-lab.md)는 Mac에서 실행한 합성 수업입니다. 이번 Ubuntu 장비의 실제 설치와 실물 좌석 결과는 별도 기록으로 보관하세요.
