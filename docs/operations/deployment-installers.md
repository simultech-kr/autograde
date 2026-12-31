# 기관 설치형·클라우드 설치형 배포

`scripts/deploy/`의 실행기는 새 설치를 준비하고 Python 서버·Next.js를 실행한다. 이미 설치한 Python 기관 서버의 프로그램을 바꾸려면 [중지 후 버전 전환](#7-python-기관-서버의-버전-전환)으로 이동한다.
두 배포 유형 모두 **기관별 독립 설치와 SQLite**를 사용한다. 클라우드는 실행 위치가 Ubuntu VM인
구성이며, 여러 기관이 하나의 DB를 공유하는 SaaS 모드가 아니다.

## 지원 범위

| 실행기 | 기관 설치형 서버 | 클라우드 설치형 대상 |
|---|---|---|
| `ubuntu.sh` | Ubuntu + Linux Docker Engine | SSH로 접속하는 Ubuntu 서버 |
| `macos.sh` | macOS + Linux 컨테이너를 실행하는 Docker Desktop | SSH로 접속하는 Ubuntu 서버 |
| `windows.ps1` | WSL2의 Ubuntu + 해당 배포판에서 접근 가능한 Linux Docker daemon | WSL2에서 SSH로 접속하는 Ubuntu 서버 |

현재 서버는 POSIX 파일 잠금과 Linux 격리 채점 기능을 사용한다. Windows 네이티브 Python으로
실행하는 방식은 지원하지 않는다. Windows용 학생 IDE의 네이티브 지원 여부와 구분한다.
기관의 상시 운영 대상은 Ubuntu를 우선한다. Mac과 WSL2는 전용 로컬 평가 환경으로 사용할 수
있지만 절전·재부팅·WSL 네트워크·Docker Desktop 시작 조건을 포함한 현장 인수가 필요하다.

현재 실행기는 Python과 Next.js를 하나의 설치 OS 계정으로 관리한다. 서로 다른 프로세스이지만
OS 권한까지 격리한 구성은 아니다. 상용 운영에서는 별도 웹 서비스 계정과 파일 접근 정책을
적용하는 추가 강화·인수 작업이 필요하다. 설치 성공을 전체 제품의 보안 인수 완료로 표시하지 않는다.

스크립트는 다음을 자동 변경하지 않는다.

- 운영 CSV, 학생 DB·자료·계정 및 공개 과제의 채점 이미지
- 학교 DHCP·DNS·방화벽·인증서 저장소, Windows 기능이나 PowerShell 실행 정책
- 클라우드 VM·네트워크·과금 리소스, SSH 호스트 키 신뢰, OS 사용자·자동 시작 서비스 등록

## 1. 실행 환경 준비

서버를 실행할 일반 OS 사용자와 같은 계정으로 설치한다. 설치 경로의 **상위 폴더**는 그 사용자가
쓸 수 있어야 한다. 새로 설치할 때 설치 경로 자체는 아직 없어야 한다. 기존 운영 데이터를 새 설치 경로에
복사하거나 기존 경로를 `install_dir`로 지정하지 않는다.

기관 설치형 호스트와 클라우드 대상 Ubuntu 서버에는 다음이 필요하다.

- Python 3.10 이상과 `venv`, `pip`. Ubuntu는 `python3-venv` 패키지가 필요하다.
- Node.js 26.x 또는 24.15.0 이상인 24.x와 npm. Ubuntu 기본 패키지가 지원 범위에 포함되는지 별도 확인한다.
- Git, Nginx, 설치 계정에서 사용할 수 있는 Linux Docker daemon
- 승인된 고정 채점 이미지의 실제 `repository@sha256:...` 값. Python 과제에는
  [Python 3.12가 포함된 격리 채점 이미지](isolated-instructor-authoring.md)를 사용한다.
- 웹·API의 서로 다른 HTTPS 주소와 두 주소를 포함하는 인증서·개인키
- Python/npm 의존성을 받을 수 있는 네트워크 또는 사전에 구성한 기관 패키지 미러

가상환경 생성부터 패키지 설치까지는 실행기가 수행한다. 학생 PC에 Python·Node를 설치하는
절차가 아니다. Docker와 인증서 접근 권한은 기관 운영자가 준비한다. Docker daemon 접근은
높은 권한이므로 임의의 학생 계정에 부여하지 않는다.

서버용 Python 버전과 채점 이미지 속 Python 버전은 별개다. 저장소의 최신 설치기는
`preflight`로 Node.js 버전, 필수 명령 유무와 Docker 엔진·채점 이미지의 Linux CPU 및
프로필의 다이제스트를 대조한다. Docker 엔진이 `x86_64`이면 `linux/amd64`,
`aarch64`이면 `linux/arm64` 이미지가 필요하다. Node.js가 `libatomic.so.1`을
찾지 못하면 Ubuntu 관리자에게 `libatomic1` 설치를 요청하고 `node --version`을 다시 확인한다.

`plan`은 설정만 읽는다. `preflight`는 대상 서버의 설치 계정으로 실행한다.
설치 폴더를 만들거나 이미지를 내려받거나 실행하지 않는다. 성공 시 `runner_platform`,
`digest_verified`, `will_change: false`를 확인한다. 수업을 열기 전에 실제 제출과
채점까지 별도로 확인한다. 이미 배포된 R10.35 내부 설치기는 이 명령을 포함하지 않는다.
해당 ZIP에서는 동봉한 채점기 도구의 `--check`와 `START.html`을 따른다.

확인 예시:

```sh
python3 --version
node --version
npm --version
git --version
docker info
nginx -v
```

Windows에서는 WSL2 Ubuntu의 최초 사용자 설정을 마치고, 해당 배포판에서 위 명령을 확인한다.
설치 경로와 데이터는 `/home/...` 등 **WSL의 Linux 파일시스템**을 사용한다. `/mnt/c/...`를
운영 데이터 경로로 사용하지 않는다. 저장소와 프로필은 Windows에 두고 실행할 수 있다.

## 2. 설치 프로필 작성

설치 환경에 맞는 파일을 복사한다. `.local` 파일은 Git에 포함되지 않으며 내용은 JSON이다.

```sh
cp config/deployment/institution-ubuntu.example.json config/deployment/classroom.local
```

Mac은 `institution-macos.example.json`, Windows는 `institution-windows-wsl2.example.json`,
클라우드는 `cloud-ubuntu.example.json`을 사용한다. 다음 값은 실제 환경으로 바꾼다.

| 항목 | 설정 내용 |
|---|---|
| `installation_id` | 설치 식별자. 영문 소문자·숫자·하이픈 |
| `install_dir` | 새 설치의 절대 경로. 클라우드에서는 원격 Ubuntu 경로 |
| `web_url` / `api_url` | 서로 다른 HTTPS 주소. 이름이 다르면 둘 다 기본 443 사용 가능 |
| `runner_image` | 승인된 실제 이미지 digest. 예제의 `REPLACE_WITH_...`는 실행할 수 없음 |
| `instructor_assignment_languages` | 선택 항목. `python`, `c+cpp`, `c+cpp+python` 중 하나를 지정한다. 기관·클라우드 설치에서 생략하면 세 언어를 허용한다. |
| `http_server` | 선택 항목. `builtin-pilot`(기본값) 또는 `uvicorn-asgi`. 두 내부 리스너에 같은 HTTP 서버를 사용한다. |
| `tls_certificate` / `tls_key` | 서버 호스트에 준비한 인증서와 개인키의 절대 경로 |
| `allowed_cidrs` | 기관 설치형에서 접근을 허용할 네트워크. 클라우드에서 빈 목록이면 IP 제한 없음 |
| `course_keys` | Next.js 결과 화면에 허용할 실제 분반 키. 처음에는 빈 목록으로 시작 가능 |
| `worker_count` | 채점 worker 수, 1~16. 호스트의 CPU·메모리에 맞춰 선택 |
| `ssh_target` / `ssh_port` | 클라우드 배포에만 사용. 기존 SSH 사용자와 호스트, 포트 |

운영 비밀번호·SSH 개인키·DNS API 자격 증명·인증서 개인키 **내용**을 프로필에 넣지 않는다.
기존 `pilot-local`의 공개본과 제출 영수증을 격리 채점으로 몰래 변환하지 않는다. 기존 자료 이전은
[격리 채점 안내](isolated-instructor-authoring.md)의 별도 검증·전환 절차를 따른다.

### 교수자 루브릭 선택

새 서버 소스에서 **교수자 전용 평가**가 필요한 경우에만 켭니다. 기본값은 꺼짐입니다. 개인 교수자 계정으로 과제별 기준을 만들고 제출본에 적용할 수 있습니다. 학생의 공식 점수는 바뀌지 않습니다. Google 연동 선택과는 별개입니다.

1. 배포에 필요한 파일이 Git에 모두 포함된 동일한 버전을 준비합니다. 구형 설치 ZIP이나 설치 도구에는 이 옵션이 없습니다. 기존 서버의 `pilot.csv`만 바꾸면 기동 또는 복원 검사에서 설치 프로필과 일치하지 않을 수 있습니다.
2. 새 Python 기관 서버는 아래 명령으로 오프라인 설정 화면을 생성할 수 있습니다. 저장소 루트에서 실행하고 표시된 파일을 Chrome에서 엽니다. 비밀번호나 개인키 내용은 입력하지 마세요.

```sh
setup_dir="$(mktemp -d)" &&
python3 -B -m scripts.portal_setup.page > "$setup_dir/START.html" &&
printf '%s\n' "$setup_dir/START.html"
```

3. **채점 환경 → 교수자 루브릭 평가 → 사용**을 선택하고 `classroom.json`을 저장합니다. 이 화면은 Python용입니다. C·C++를 포함하는 설치는 위 프로필에 `"instructor_rubric_web_enabled": true`를 추가하고 `instructor_assignment_languages`와 격리 이미지의 언어를 맞추세요. 따옴표로 감싼 `"true"`나 숫자는 허용하지 않습니다.
4. 같은 소스의 `plan` 명령에 저장한 프로필을 지정합니다. `instructor_rubric_web_enabled`가 `true`인지 확인합니다. 설치 계획은 서버를 변경하지 않습니다. 실제 설치는 아래 운영체제별 사전 점검을 통과한 뒤 진행합니다.

```sh
python3 scripts/deploy/deploy.py plan --profile "$HOME/Downloads/classroom.json"
```

5. 서비스 시작 후 [개인 계정](instructor-personal-auth.md)으로 담당 분반의 **평가 기준·루브릭**을 확인합니다. 수업 웹의 `/readyz`는 이 기능을 켠 경우 기준 저장소와 개인 계정용 평가 저장소도 검사합니다. 기동 시 설정 불일치가 나오면 설치 당시 승인한 프로필과 설정 사본을 대조하세요. [합성 수업 검증 범위](../testing/rubric-oci.md)를 참고하세요.
6. 복원 대상에서는 원래 설치와 같은 루브릭 사용 설정을 선택하세요. 교수자 평가만 바뀌어도 새 백업이 필요합니다. [운영 화면에서 이력 확인](institution-operations.md#루브릭-이력-확인)과 [복원 예제](../testing/rubric-restore.md)를 참고하세요.

### Python 수업용 ASGI 서버 선택

새 설치라면 프로필에서 아래 두 항목을 지정하고 `plan`의 `http_server`를 확인한다.

```json
{
  "instructor_assignment_languages": "python",
  "http_server": "uvicorn-asgi"
}
```

이 두 항목은 전체 프로필에서 복사해 바꿀 부분이다. 설치기는 `[server]` 추가 의존성을 전용 가상환경에 설치하고 웹·API에 같은 설정을 쓴다. 인터넷을 쓰지 않는 기관은 의존성 미러에 `uv.lock`의 `server` 항목과 그 의존 패키지를 준비한다. 사용자에게 노출되는 URL은 HTTPS이며 내부 18080·18081·18082 포트는 127.0.0.1로 한정한다.

이미 설치한 서버의 `deployment.json`과 `pilot.csv`에 지정한 HTTP 서버가 다르면 실행기가 기동을 거부한다. 이 경우 기존 두 파일의 승인된 사본을 복구한다. `status`의 `http_server`가 `plan`과 같은지 확인한다. 전환을 위해 새 프로필을 기존 설치에 덮어쓰지 않는다. [서버 선택·시험과 복귀 절차](asgi-portal.md)를 따라 별도 시험 설치에서 먼저 검증한다.

## 3. 기관 설치형 실행

저장소 루트에서 먼저 `plan`을 실행해 경로·주소·배포 유형을 확인한다. `plan`은 배포하지 않는다.

이 소스로 만든 새 설치판에서는 `install` 뒤에 `setup-status`로 첫 관리자 등록 상태를 먼저 확인한다. 한 줄씩 실행하고 결과에 따라 다음 명령을 고른다. 이미 전달된 `2dd0e0b5835f`에서는 [별도 읽기 전용 점검 도구](first-start.md)를 사용한다.

| `first_admin` | 다음 작업 |
| --- | --- |
| `create`, `resume` | `init-admin`을 실행한다. 비밀번호 입력이 중단됐다면 빈 계정 저장소를 유지한 채 같은 명령으로 이어간다. |
| `ready` | 관리자 등록을 건너뛴다. 인증 설정과 `start`를 확인한다. 다중 인증은 첫 로그인에서 등록한다. |
| `service-active` | `status`로 기동 상태를 확인한다. |
| `restore-pending` | 복원 절차를 완료한다. |
| `review` 또는 점검 오류 | 원본, 설치 경로와 설정을 확인한다. DB를 삭제하거나 계정 초기화를 반복하지 않는다. |

Ubuntu:

```sh
bash scripts/deploy/ubuntu.sh plan --profile config/deployment/classroom.local
bash scripts/deploy/ubuntu.sh preflight --profile config/deployment/classroom.local
bash scripts/deploy/ubuntu.sh install --profile config/deployment/classroom.local
bash scripts/deploy/ubuntu.sh setup-status --profile config/deployment/classroom.local
bash scripts/deploy/ubuntu.sh init-admin --profile config/deployment/classroom.local --username owner --name "기관 관리자"
bash scripts/deploy/ubuntu.sh start --profile config/deployment/classroom.local
bash scripts/deploy/ubuntu.sh status --profile config/deployment/classroom.local
```

macOS:

```sh
bash scripts/deploy/macos.sh plan --profile config/deployment/classroom.local
bash scripts/deploy/macos.sh preflight --profile config/deployment/classroom.local
bash scripts/deploy/macos.sh install --profile config/deployment/classroom.local
bash scripts/deploy/macos.sh setup-status --profile config/deployment/classroom.local
bash scripts/deploy/macos.sh init-admin --profile config/deployment/classroom.local --username owner --name "기관 관리자"
bash scripts/deploy/macos.sh start --profile config/deployment/classroom.local
bash scripts/deploy/macos.sh status --profile config/deployment/classroom.local
```

Windows PowerShell:

```powershell
.\scripts\deploy\windows.ps1 -Command plan -Profile .\config\deployment\classroom.local -Distribution Ubuntu
.\scripts\deploy\windows.ps1 -Command preflight -Profile .\config\deployment\classroom.local -Distribution Ubuntu
.\scripts\deploy\windows.ps1 -Command install -Profile .\config\deployment\classroom.local -Distribution Ubuntu
.\scripts\deploy\windows.ps1 -Command setup-status -Profile .\config\deployment\classroom.local -Distribution Ubuntu
.\scripts\deploy\windows.ps1 -Command init-admin -Profile .\config\deployment\classroom.local -Distribution Ubuntu -Username owner -Name "기관 관리자"
.\scripts\deploy\windows.ps1 -Command start -Profile .\config\deployment\classroom.local -Distribution Ubuntu
.\scripts\deploy\windows.ps1 -Command status -Profile .\config\deployment\classroom.local -Distribution Ubuntu
```

`-Distribution`은 `wsl.exe --list --verbose`에 표시된 Ubuntu 배포판 이름이다. WSL1 배포판은
거절한다. 실행 정책이 스크립트를 막으면 기관의 승인된 스크립트 배포·서명 정책을 따른다.
실행기는 실행 정책을 우회하거나 변경하지 않는다.

`install`은 새 설치 경로에 소스, Python 가상환경, 웹 빌드, 운영 CSV와 설정 파일을 준비한다.
설치가 끝난 뒤 같은 설정과 같은 배포 파일로 반복 실행하면 `already-installed`가 나온다. 전달한 배포 파일이 달라지면 기존 설치를 유지하고 실행을 거절한다.
배포할 서버 소스와 수업 자료는 Git 추적 대상 또는 검증된 배포 파일 목록에 있어야 한다.
`release source is incomplete`가 나오면 표시된 파일이 모두 포함된 릴리스를 준비한다.
새 설치 경로를 만들거나 SSH로 전송하기 전에 누락 파일을 확인한다. 설치한 가상환경에서
실제로 Python 예제의 학생용 ZIP과 교수자용 ZIP을 읽고 격리 포털 설정을 검사한다.

신규 설치의 `pilot.csv`는 `roster_bootstrap_mode,web`과 `seed_pilot_courses,false`를 사용한다.
첫 실행의 수업 목록은 비어 있으며 교수자가 웹에서 수업을 만든다. 기존 DB의 수업과 학생은
그대로 유지한다. 기존 파일에 `seed_pilot_courses`가 없으면 종전 시범 수업 초기화 방식을 유지한다.
`course_keys`는 Next.js 결과 화면의 허용 목록이며 수업을 생성하지 않는다.

### 운영 중인 분반을 결과 화면에 연결하기

첫 분반은 `/instructor/admin#course-registration`에서 만든 뒤 운영 상태로 전환한다.
설치 프로필과 `deployment.json`은 설치 당시의 값으로 유지한다. 배포한 서버의 설치 계정으로
다음 명령을 실행한다. Windows에서는 해당 Ubuntu WSL2 배포판 안에서 실행한다.

```bash
cd /srv/autograde/classroom  # 실제 설치 경로로 바꾼다
ui=(.venv/bin/python -I source/scripts/configure_portal_ui.py --config pilot.csv)
"${ui[@]}" --list
read -r -p '위 목록에서 선택한 분반의 course_key 입력 > ' course
"${ui[@]}" --enable "$course"
"${ui[@]}" --enable "$course" --apply
"${ui[@]}" --list
```

같은 교과목에 여러 분반이 있어도 학기·분반별로 키가 다르다. `--enable`은 지정한 운영 분반만
추가한다. 전체 기능이 꺼져 있을 때는 기존의 비활성 키를 다시 켜지 않는다. `--disable`은
선택한 분반만 제외한다. 마지막 분반을 제외하면 새 결과 화면도 비활성화된다.
두 명령 모두 `--apply`가 없으면 미리보기만 한다. 적용할 때 원본 CSV를 백업한 뒤
두 설정을 함께 바꾼다. 해당 분반의 교수자가 `/app`을 새로고침해 확인한다.
별도 재시작 없이 다음 API 요청부터 적용된다. 교수자 계정과 담당 분반 권한은 그대로 유지된다.

`init-admin`의 비밀번호는 터미널에서 직접 입력한다. 기존 관리자 DB를 삭제하거나 다시
초기화하지 않는다. `start`는 등록된 설치의 Python·Next.js만 실행하고 내부 준비 상태를 확인한다.
프로세스를 실행했다는 것과 외부 HTTPS 접속 검증은 구분한다.

## 4. HTTPS·DNS 공개

설치 결과의 `config/nginx.conf`는 기존 업로드 한도, 실시간 교실 이벤트, 웹/API 구분,
Next.js 경로, Cookie·Origin 처리와 기관 허용 네트워크를 포함한다. 데이터 폴더를 정적 파일
경로로 노출하지 않는다. 인증서와 DNS는 먼저 실제 주소에 맞춰 준비해야 한다.

기존 프록시에 반영할 때는 [포털 설정 예시](../../config/nginx-autograde-portal.conf.example)에서 다음 경로도 함께 검토한다. 일반 웹 요청의 본문 한도는 64 KiB로 유지한다.

| 동작 | 적용할 항목 |
|---|---|
| 과제 초안 만들기·수정 | `/courses/<분반>/instructor/drafts`와 `/drafts/<초안>`에 폼 인코딩된 한글 설명을 포함해 요청당 256 KiB를 허용한다. 검증·공개 등의 하위 경로에는 이 한도를 적용하지 않는다. |
| Python 코드 직접 편집 | 초안의 `python-code/starter`와 `python-code/grading`은 요청당 256 KiB다. 서버 편집기의 파일별 한도는 32 KiB다. ZIP 업로드는 기존 전용 경로로 보낸다. |
| 성적 CSV·학기 제출물 ZIP·과제 제출물 일괄 ZIP | 인증과 조회 조건을 보존한다. 집계·압축이 끝나기를 기다리는 시간을 120초로 두고 응답을 바로 전송한다. `proxy_read_timeout`은 응답을 읽는 두 시점 사이의 제한이다. |
| IDE 제출·서버 저장 | `Content-Length`가 있는 과제 제출물과 학습 중간 저장본을 Python에 바로 전달한다. 웹과 API 모두 프록시 캐시를 끄고 응답을 Nginx 임시 파일에 쓰지 않는다. 서버가 관리하는 원본과 다운로드 파일의 보관 정책은 별도다. |

실행기의 `proxy-start`는 생성한 Nginx 설정을 검사한 뒤 그 프록시를 시작한다. 기본 443은
호스트에 따라 별도의 관리자 권한이 필요하다. **서버 설치·관리자 생성·앱 실행 전체를 root로
실행하지 않는다.** 필요한 경우 프록시 시작만 운영자가 승인한 권한으로 실행한다.

```sh
sudo python3 scripts/deploy/deploy.py proxy-start --profile config/deployment/classroom.local
```

Windows는 WSL Ubuntu 터미널에서 같은 방식으로 프록시 권한을 처리한다. 기존 Nginx가 이미
같은 포트를 사용한다면 두 번째 프록시를 시작하지 말고 생성 설정을 검토하여 기존 배포에
통합한다. 기존 설정을 자동 교체하지 않는다. 사용자 계정·경로·인증서 권한은 함께 검토한다.

기관 설치형에는 내부 DNS용 레코드 안내 파일이 생성된다. 학교 DNS에 등록하거나 독립
실습실 DNS에 적용한 뒤 DHCP를 통해 PC가 해당 DNS를 사용하도록 설정한다. 생성 파일만으로
PC의 DNS가 바뀌지는 않는다. `.local` 대신 소유 도메인의 내부용 하위 이름을 사용한다.

WSL2에서 실습실 다른 PC에 공개할 때는 Windows 호스트에서 WSL의 443까지 실제로 접근할 수
있는지 확인한다. WSL 네트워크 모드·Windows 방화벽·학교 정책은 배포 스크립트가 변경하지 않는다.
Windows 호스트 자체의 localhost 접근 성공만으로 실습실 LAN 접속 성공을 판단하지 않는다.

외부 주소 검증:

```sh
bash scripts/deploy/ubuntu.sh check --profile config/deployment/classroom.local
```

Mac은 `macos.sh check`, Windows는 `windows.ps1 -Command check`를 사용한다. HTTPS 검증을
끄지 않는다. 내부 CA를 사용하면 운영체제·Python·IDE·WSL의 실제 신뢰 저장소에 인증서를
배포한 뒤 시험한다. 교수자 `/instructor/login`에서 MFA를 등록하고 수업·학생·과제 등록을 진행한다.
[개인 교수자 인증 안내](instructor-personal-auth.md)를 따른다.

`check`는 내부 주소와 외부 HTTPS 주소에서 각각 다음 항목을 확인한다. 학생 정보나 로그인 쿠키는 출력하지 않는다. 실패하면 종료 코드 2를 반환한다. 이미 실행 중인 서비스에서 `start`를 다시 실행해 내부 점검이 실패해도 기존 프로세스를 중지하지 않고 해당 항목을 표시한다.

| 실패한 항목 | 확인할 부분 |
|---|---|
| `web`, `api` | 두 서버의 `/readyz`가 각각 준비 완료 JSON을 반환하는지 확인한다. |
| `api_route` | IDE API의 `/v1/healthz`에서 HTTP 200 및 `{"status":"ok","service":"autograde-ide-api","contract_version":"1"}`을 확인한다. `api`가 정상이어도 이 경로는 별도로 검사한다. 내부 실패 시 18080의 실행 버전을 확인한다. HTTPS만 실패하면 Nginx가 `/v1/` 경로를 보존하여 18080으로 전달하는지 점검한다. |
| `next` | `/app/healthz`의 서비스 이름과 계약 버전을 확인한다. HTTP 200이어도 기본 웹 문서가 나오면 실패다. |
| `instructor_portal`, `student_portal` | 각 화면이 불러오는 동일 출처 JavaScript와 CSS의 HTTP 응답, 형식, 크기와 빈 본문을 점검한다. `portal_asset_errors`의 `internal`과 `https`를 비교한다. `js_http_404`는 청크 파일과 라우팅, `css_content_type`은 MIME 설정과 HTML 대체 응답을 확인한다. 내부만 통과하면 Nginx의 Next.js 경로 우선순위를 확인한다. |
| `student_bootstrap` | `/student/api/bootstrap`이 Python으로 전달되는지 확인한다. 익명 응답, 요청 검증용 토큰, 설정과 일치하는 IDE API 주소, 학생용 쿠키가 필요하다. |
| `instructor_login` | `/instructor/login`이 개인 교수자 로그인 폼과 교수자용 쿠키를 반환하는지 확인한다. 두 로그인 경로 모두 `Secure`, `HttpOnly`, 역할별 경로·`SameSite`, 저장 금지 응답을 점검한다. |

점검은 익명 GET만 사용한다. 실제 계정의 MFA 등록, 수강 권한 확인, 브라우저에서의 실행, 실제 제출과 채점은 별도로 시험한다.

## 5. 클라우드 설치형 실행

먼저 기존 Ubuntu VM을 준비하고 일반 설치 계정, 동일한 전제 도구, 설치 상위 폴더의 쓰기 권한,
Docker 접근, TLS 인증서, DNS, 보안 그룹을 설정한다. 클라우드 생성·비용 발생 작업은 수행하지 않는다.
운영자는 해당 호스트의 SSH 키를 별도 신뢰 경로로 확인하고 SSH 접속을 준비한다. 호스트 키
검증을 끄거나 개인키를 소스·프로필에 복사하지 않는다.

자동 전송은 SSH 키 또는 에이전트 인증을 사용한다. `BatchMode=yes`로 비밀번호 대기 없이
실패를 반환하며, `StrictHostKeyChecking=yes`로 등록되지 않은 호스트를 거절한다.

```sh
cp config/deployment/cloud-ubuntu.example.json config/deployment/cloud.local
```

실제 값으로 수정한 뒤 실행한다.

```sh
# Ubuntu에서 배포
bash scripts/deploy/ubuntu.sh plan --profile config/deployment/cloud.local
bash scripts/deploy/ubuntu.sh cloud-deploy --profile config/deployment/cloud.local

# macOS에서 배포
bash scripts/deploy/macos.sh cloud-deploy --profile config/deployment/cloud.local
```

```powershell
# Windows에서 WSL2를 통해 배포
.\scripts\deploy\windows.ps1 -Command cloud-deploy -Profile .\config\deployment\cloud.local -Distribution Ubuntu
```

클라우드 명령은 배포 소스와 프로필을 원격 새 설치로 전달한 후 설치한다. 관리자 비밀번호를
전송하지 않고, 공개 서비스도 자동 시작하지 않는다. 출력된 원격 후속 명령을 사용하여 SSH로
`init-admin`, `start`, `proxy-start`, `check`를 진행한다. 원격에서 이 명령을 실행할 때 프로필의
`deployment`는 `cloud` 그대로 유지한다. `cloud-deploy`를 다시 실행해 기존 설치를 덮어쓰지 않는다.

## 6. 중지·백업·재시작

아래 예시의 백업 디렉터리는 설치의 데이터 폴더 밖에 미리 준비한 보호된 경로여야 한다.

```sh
bash scripts/deploy/ubuntu.sh stop --profile config/deployment/classroom.local
bash scripts/deploy/ubuntu.sh backup --profile config/deployment/classroom.local --destination /var/backups/autograde
bash scripts/deploy/ubuntu.sh start --profile config/deployment/classroom.local
```

Windows는 `-Command backup -Destination /home/운영자/autograde-backups`처럼 WSL 경로를 사용한다.
백업은 계획된 중지 시간에 진행하며 실제 복원 시험은 [기관 운영 안내](institution-operations.md)를
따른다. 백업 검증 후에는 별도 장비에서 복원도 시험한다. 버전 전환을 준비할 때는 백업 후 서버를 중지한 상태로 유지한다.

`stop`은 이 설치가 관리하는 앱·Next.js 프로세스를 정상 종료한다. 다른 Python·Node·Nginx를
이름으로 검색하여 강제 종료하지 않는다. 운영 로그는 설치의 `logs/`에 남는다. OS 자동 시작은
생성된 서비스 예제를 검토하여 별도로 등록한다. Mac의 절전과 Docker Desktop, WSL 배포판의
시작 여부까지 OS 서비스 한 개로 보장된다고 가정하지 않는다.

ASGI를 선택한 설치에서는 수신을 중단하고 진행 중인 요청과 채점 작업이 끝날 시간을 준다. 포털에 75초, 상위 관리 프로세스에 80초를 허용한다. 서비스와 중지 명령은 최대 95초까지 기다린다. `status`에 `running=true`, `control_unavailable=true`가 함께 표시되면 서버 관리 잠금이 유지되는 상태다. 초기화나 종료가 끝날 때까지 기다리고 로그를 살핀다. 잠금이 풀리기 전에는 재시작과 백업을 거부한다.

## 7. Python 기관 서버의 버전 전환

대상은 기관용 Python 압축 파일에서 설치한 `institution`, `uvicorn-asgi`, `python` 조합이다. 일반 Git 설치, 기존 파일럿과 클라우드 설치에는 이 절차를 적용하지 않는다. **프로그램 갱신과 되돌리기 모두 서비스 중단 시간이 필요하다.** 수업 자료와 권한을 유지한 채 프로그램만 교체하며 학생 제출·채점 기록은 뒤로 돌리지 않는다.

### 준비와 호환성 판정

**제출별 피드백을 저장하는 스키마 28**은 검증한 R10.49.11 기관 평가판에서 같은 판의 R10.49.12로 [전환](python-upgrade-1049-12.md)할 때 도입한다. 전환기는 중지된 DB의 사본에서 먼저 이전과 재시작을 확인한다. 프로그램 전환이 성공한 뒤 새 버전을 최초 기동할 때 원본 DB가 변경된다. 이전 프로그램은 변경된 DB를 읽을 수 없다. 최초 기동과 검증을 마친 뒤 새 백업을 생성한다.

R10.49.13은 스키마 28을 유지한다. 기존 설치는 R10.49.12에서 첫 기동과 백업까지 마친 뒤 [기관용 안내](python-r1049-13.md)를 따라 같은 판으로 갱신한다. R10.49.11에서 바로 건너뛰지 않는다. 두 전환 모두 아래 일반 복귀 절차를 사용하지 않는다.

1. 배포 담당자에게서 별도 경로로 받은 SHA-256과 **새 설치 압축 파일**의 해시를 비교한다. 기존 설치 밖에 새 폴더를 만들고 검증한 압축 파일을 푼다. 압축을 푼 `Autograde-Institution-Python` 폴더에서 Ubuntu·WSL2는 `sha256sum -c SHA256SUMS`, macOS는 `shasum -a 256 -c SHA256SUMS`로 파일을 확인한다. 실패하면 중단한다.
2. **새로 푼 `source` 폴더**에서 설치 계정으로 실행한다. 아래 실행기는 그 안의 `scripts/deploy/deploy.py`를 호출한다. 기존 서버 안의 실행기나 가상환경으로 교체 작업을 실행하지 않는다. 프로필은 **기존 절대 설치 경로의 `deployment.json`**을 사용한다. 관리자 계정을 다시 만들지 않는다.
3. `upgrade-plan`은 설치를 변경하지 않는다. 현재와 대상 버전 ID를 기록한다. `up-to-date`이면 마친다. `upgrade-available`이면 `compatibility`와 `free_bytes`를 확인한다. 설치 볼륨에는 기존 프로그램을 보존하면서 새 가상환경·웹 빌드와 검증용 백업 압축 해제본·가장 큰 SQLite DB 사본을 둘 공간이 필요하다. 별도 백업 저장소의 여유도 확인한다.

호환성 검사는 배포본의 서버 wheel과 Python 소스, 잠금 의존성, 설정 생성기와 Nginx 템플릿을 대조한다. 플랫폼 스키마 27, 수집기 6, 교수자·루브릭 1과 같은 번호만으로 승인하지 않는다. 별도 버전 없는 테이블·작업 저장본도 있어 현재 자동 전환은 **저장 코드를 포함한 Python 백엔드가 같은 배포본** 사이로 한정한다. 웹 화면·배포 도구가 바뀐 경우도 계획 확인부터 진행한다. 서버 코드나 데이터 형식이 다르면 별도의 이전 및 복원 시험이 필요하다.

### Ubuntu와 macOS

아래 예시는 Bash에서 한 줄씩 실행하고 오류가 나면 멈춘다. `root`와 `backup_dir`을 실제 경로로 바꾼다. 백업 폴더는 설치 폴더 밖에 준비한 접근 제한 경로를 사용한다.

```bash
umask 077
root=/srv/autograde/classroom
profile="$root/deployment.json"
backup_dir=/var/backups/autograde
launcher=scripts/deploy/ubuntu.sh
if [[ "$(uname -s)" == Darwin ]]; then launcher=scripts/deploy/macos.sh; fi
bash "$launcher" upgrade-plan --profile "$profile"
```

계획을 검토하고 제출·채점이 끝나면 자동 재기동, 배치 작업과 설정 편집을 중지한다. `status`에서 `running`이 `false`일 때 백업한다. 백업 결과의 `archive`와 `sha256`을 별도로 기록한다. 백업 이후 쓰기 작업이 있었다면 새로 백업한다.

```bash
bash "$launcher" stop --profile "$profile"
bash "$launcher" status --profile "$profile"
bash "$launcher" backup --profile "$profile" --destination "$backup_dir"
```

이번 전환용 **수업 백업**의 파일 경로와 SHA-256을 입력한다. `upgraded`와 대상 버전을 확인한 후에만 시작한다.

```bash
read -r -p "수업 백업 파일의 절대 경로 > " archive
read -r -p "별도로 보관한 백업 SHA-256 > " digest
bash "$launcher" upgrade --profile "$profile" --backup "$archive" --backup-sha256 "$digest"
bash "$launcher" start --profile "$profile"
bash "$launcher" check --profile "$profile"
```

### Windows PowerShell과 WSL2 Ubuntu

위 Bash 명령을 WSL2 안에서 실행하거나 PowerShell에서 아래 방법을 사용한다. 새 배포본의 `source` 폴더에서 시작한다. 설치 경로와 보호된 백업 폴더에는 기존 Ubuntu 배포판의 Linux 절대 경로를 입력한다. 실행마다 `$LASTEXITCODE`가 0인지 확인하고, 실패하면 다음 줄을 실행하지 않는다.

```powershell
$deployTool = '.\scripts\deploy\windows.ps1'
$classProfile = '/home/operator/classroom/deployment.json'
$backupDir = '/home/operator/autograde-backups'
$distro = 'Ubuntu'
& $deployTool -Command upgrade-plan -Profile $classProfile -Distribution $distro
```

계획 확인, 자동 재기동과 쓰기 작업 중지, 백업과 결과 기록은 Ubuntu와 같다. `running`이 `false`일 때 백업하고 `upgraded`를 확인한 뒤 시작한다.

```powershell
& $deployTool -Command stop -Profile $classProfile -Distribution $distro
& $deployTool -Command status -Profile $classProfile -Distribution $distro
& $deployTool -Command backup -Profile $classProfile -Distribution $distro -Destination $backupDir
$archive = Read-Host '수업 백업 파일의 WSL 절대 경로'
$digest = Read-Host '별도로 보관한 백업 SHA-256'
& $deployTool -Command upgrade -Profile $classProfile -Distribution $distro -Backup $archive -BackupSha256 $digest
& $deployTool -Command start -Profile $classProfile -Distribution $distro
& $deployTool -Command check -Profile $classProfile -Distribution $distro
```

### 전환 결과에 따른 조치

전환 명령은 성공해도 서비스를 자동으로 시작하지 않는다. 이전 프로그램과 가상환경은 설치 경로 아래 `releases/<uuid>/`에 보관한다. 활성·보관 중인 `source`, `.venv`, 설치 기록과 복구 기록을 직접 수정·이동·삭제하지 않는다. 이전 실행기에서 전환 기능을 지원하지 않아도 작업할 수 있도록 검증한 새 배포본을 보존한다.

**점검에 성공한 경우** 내부와 HTTPS의 여덟 항목씩을 확인한다. 교내 PC에서도 교수자·학생 웹, IDE API의 `/v1/healthz`와 수령·제출을 시험한다. 관리자 MFA 로그인, 분반 목록, 기존 점수와 코드, 모의 학생 재제출 결과를 대조한다. 6절에 따라 중지하고 현재 버전으로 새 백업을 남긴다. 재기동과 `check`에 성공하면 자동 재기동과 수업을 재개한다.

**전환은 끝났지만 프로그램을 되돌릴 경우** 위의 중지·상태 확인·백업을 다시 수행한다. 갱신 직전 백업은 재사용할 수 없다. 현재 설치에서 방금 만든 백업의 경로와 해시로 아래 명령 중 운영체제에 맞는 한 가지만 실행한다.

```bash
read -r -p "새 수업 백업 파일의 절대 경로 > " fresh
read -r -p "새 백업의 SHA-256 > " fresh_digest
bash "$launcher" rollback --profile "$profile" --backup "$fresh" --backup-sha256 "$fresh_digest"
```

```powershell
$fresh = Read-Host '새 수업 백업 파일의 WSL 절대 경로'
$freshDigest = Read-Host '새 백업의 SHA-256'
& $deployTool -Command rollback -Profile $classProfile -Distribution $distro -Backup $fresh -BackupSha256 $freshDigest
```

`rolled-back`과 이전 버전 ID를 확인한다. `start`와 `check`를 실행하고 갱신 뒤 받은 제출물까지 남아 있는지 대조한 후 위 점검 및 백업을 반복한다.

**전환 도중 전원이 꺼지거나 취소된 경우** 서버와 자동 재기동을 중지한 채 새 배포본에서 중단 기록을 확인한다. 터미널을 다시 열었다면 앞에서 사용한 경로 변수를 다시 지정한다.

```bash
bash "$launcher" recover-upgrade --profile "$profile"
```

```powershell
& $deployTool -Command recover-upgrade -Profile $classProfile -Distribution $distro
```

| 결과 | 다음 확인 |
| --- | --- |
| `previous-restored` | 전환 직전 프로그램으로 돌아갔다. |
| `switch-completed` | 이미 확정된 전환이 유지됐다. |
| `no-pending-upgrade` | 미완료 기록이 없다. 실패 후 자동 복구된 경우도 포함한다. |
| 복구 실패 | 중지 상태를 유지한다. 경로와 로그를 확인하고 설치 기록을 보존한 채 담당자에게 문의한다. |

복구 성공 후에는 `upgrade-plan`에서 현재 버전을 다시 확인하고 `start`, `check`, 교내 실습 시험과 백업을 수행한다. `backup_mismatch`가 나오면 쓰기 중지 상태와 설치 경로, 마지막 백업의 경로·해시 및 여유 공간을 점검하고 백업을 다시 만든다. 기존 운영 데이터 위에 복원하거나 잠금 파일을 삭제하지 않는다.

## 설치된 서버 패키지의 기동·중지 시험

운영 중인 설치가 없는 Mac 또는 Ubuntu 시험 호스트에서 일반 계정으로 진행한다. 내부 포트 18080·18081·18082가 비어 있어야 한다. 해당 코드로 빌드한 신뢰할 수 있는 wheel, `uv`의 로컬 패키지 캐시, pytest, Git, Docker, 지원하는 Node.js, 의존성 설치와 프로덕션 빌드를 끝낸 `web/`이 필요하다. `IMAGE`에는 앞서 준비한 Python 채점 이미지의 고정 참조를 사용한다.

```sh
python -m pytest -q -s tests/isolated/test_installed_portal.py \
  --deployment-wheel dist/school_autograde-0.1.0-py3-none-any.whl \
  --isolated-grading-image "$IMAGE" --classroom-next web
```

내장 서버와 ASGI를 각각 빈 임시 디렉터리에 설치하고 합성 관리자·SQLite로 두 번씩 시작하고 중지한다. 각 기동에서 내부 서비스 여덟 항목, 실행한 HTTP 서버와 설정 일치 여부를 확인한다. 마지막으로 시험용 CSV의 서버 선택만 바꿔 시작이 거부되는지 확인한다. 이때 출력되는 `http_server mismatch`는 의도한 결과다. 종료 후 임시 설치를 삭제한다.

2026년 12월 15일 Apple Silicon Mac, Python 3.12.7, Node.js 26.13.0과 Next.js 16.4.6에서 두 구성 모두 통과했다. 시험 중 종료 직후 남은 TCP 연결 때문에 재시작이 간헐적으로 거부되는 문제를 확인했다. 실행기의 사전 포트 확인을 실제 리스너와 맞추고 다른 서비스가 쓰는 포트는 계속 거부하는 회귀 시험을 추가했다. 외부 프록시, 실제 동시 채점과 운영 데이터 복귀는 별도 시험으로 확인한다.

## 배포 인수 기준

자동 회귀에서는 프로필 검증, 명령 인자 보존, 기존 설치 덮어쓰기 거절, 의존성·서비스 오류,
인증서 검증, 원격 명령 경계를 확인한다. 이는 아래 실제 장비 시험을 대체하지 않는다.

1. Ubuntu·Mac·Windows/WSL2 각각에서 신규 설치 → 개인 관리자 MFA → 수업 생성
2. Python 수업은 새 과제에서 **예제 초안 만들기**를 선택하고, 교수자가 정답·오답과 검사를
   검토한 뒤 검증한다. 별도 시험 분반에 공개하고 실습실 PC에서 DNS·HTTPS → 학생 로그인 →
   수령·다운로드 → 제출 → 최신 점수까지 확인한다. [자전거 대여료 예제](python-class-demo.md)의
   부분 점수 코드는 60점, 정답 재제출은 100점이다.
3. 서버·Docker 재시작, 디스크 부족, HTTPS 인증서 오류, 백업·별도 호스트 복원
4. 공유 PC에서 종료 후 정리 및 다음 학생에게 이전 코드·로그인 정보가 보이지 않는지 확인
5. 설치 유형별 승인된 동시 제출 수와 복구 시간 측정

현재 Mac 개발 환경의 검증 결과를 실제 Ubuntu 서버나 Windows 실습실 인수 완료로 표시하지 않는다.

## 자동 검사와 실제 프록시 구문 검사

```sh
python3 -m pytest tests/unit/test_deployment_config.py tests/unit/test_deployment_launchers.py tests/unit/test_deployment_runner.py -q
```

2026-10-29 Mac 개발 환경에서 86개 통과, PowerShell 미설치에 따른 파서 검사 1개는 건너뛰었다.
실제 합성 프로세스의 시작·조회·종료와 주 프로세스 종료 후 하위 프로세스 정리, 다른 프로세스 보존,
긴 교수자 로그인 HTML 판정, 소스 복사 중 변경 감지, SSH 전달 파일 범위와 안전한 압축 해제를 포함한다.
Python/npm 실제 신규 설치 및 실제 SSH 서버 배포 전체를 이 자동 시험이 대신하지는 않는다.

별도로 공식 Nginx의 다음 고정 이미지에서 기관형 443·클라우드형 20010/20000 설정을
실제 `nginx -t`로 검사했다. 두 경우 모두 공백 포함 경로와 사용자·기본 그룹을 확인했다.
시험은 합성 인증서를 사용하며 호스트의 HTTPS 포트를 열거나 인증서 저장소를 바꾸지 않는다.

```sh
python3 scripts/deploy/check_nginx_config.py --image nginx@sha256:51047bea59fed88fbd1f52565d2f5fabcb82d311cf6c9e507a10ce74bb3bc3f0
```

이 검사는 해당 이미지를 로컬에 먼저 준비해야 하며, 실행 중 이미지를 자동으로 내려받지 않는다.
시험 컨테이너의 외부 네트워크는 차단한다. 실제 기관·클라우드 호스트에서 전체 설치와 학생 제출
흐름을 통과한 뒤 그 환경의 지원 상태를 확정한다.
