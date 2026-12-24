# Autograde Python 수업 · 기관 평가판 R8.5

## 모의 수업 시작

**설치 담당자**는 별도로 전달받은 전체 ZIP의 SHA-256을 먼저 대조하고 새 폴더에 압축을 푸세요. 전용 Mac 또는 Ubuntu 시험 장비에서 일반 사용자로 그 폴더를 엽니다. 아래 두 줄을 함께 실행하면 첫 명령에서 모든 파일이 `OK`일 때만 두 번째 명령이 실행됩니다.

```bash
if command -v sha256sum >/dev/null; then sha256sum -c SHA256SUMS; else shasum -a 256 -c SHA256SUMS; fi &&
python3.12 -ISB Autograde-Classroom.pyz --install-grader
```

두 번째 명령은 장비에 맞는 Python 3.12 채점 이미지를 로컬 Docker에 등록하고 **모의 학생 40명**으로 신규 설치부터 과제 수령, 제출, 재제출, 성적 정산까지 시험합니다. 같은 이미지가 있으면 재사용합니다. 마지막에 표시되는 `Autograde-Trial-…/class.html`을 브라우저에서 열어 결과를 확인하세요. 임시 수업 환경은 종료 시 정리되고 결과 폴더와 등록한 이미지는 남습니다. 운영 서버에서 실행하지 마세요.

**교수자 시연**에는 아래 세 문서 중 목적에 맞는 HTML을 여세요. 인터넷 없이 볼 수 있습니다. 전체 ZIP에는 정답과 비공개 테스트가 있으므로 설치 담당자가 보관하세요.

| 시연 목적 | 열어 볼 문서 |
| --- | --- |
| 기본 모의 수업과 같은 40명 규모의 제출·재제출 흐름 확인 | `ubuntu-class.html` · Ubuntu ARM64 가상 서버 |
| 모의 학생 60명이 함께 제출할 때 접수·결과 공개 시간과 자동 재시도 확인 | `mac-class.html` · Apple Silicon Mac |
| 신규 설치와 복원 점검, R8.4에서 갱신 후 복귀 절차 확인 | `Python-Readiness.html` · 두 환경의 설치 시험 |

두 수업은 장비와 인원이 다릅니다. 각 보고서에서 답안 전송부터 접수 응답까지의 시간과 서버 접수부터 결과 공개까지의 시간을 구분해 보세요. 두 구간은 겹칠 수 있으며 IDE가 결과를 다시 조회해 화면에 표시하는 시간은 포함하지 않습니다.

### 준비할 환경

- macOS 또는 Ubuntu 24.04의 ARM64 또는 x86-64 시험 장비에 Python 3.12와 venv, Git, Nginx, OpenSSL, Node.js 24.15 이상인 24.x 또는 26.x, npm이 필요합니다.
- 컴퓨터와 CPU 종류가 같은 로컬 Linux Docker 엔진을 실행하세요. 로컬 Unix 소켓을 사용할 권한이 필요하며 최초 이미지 등록에는 containerd 이미지 저장소가 필요합니다.
- 내부 포트 18080~18082를 비워 두세요. 채점 이미지는 동봉하지만 서버를 설치할 때 pip·npm 저장소 또는 기관 미러에 접속합니다.
- 실행기는 이미지 등록 전에 Node.js 버전과 Python의 venv·ensurepip, 결과 폴더 쓰기 권한을 확인합니다. 이후 의존성 설치나 시험에 실패해도 이미 등록한 이미지는 남습니다.
- 학생 PC와 실제 계정은 쓰지 않습니다. Python 표준 입출력 수업용 평가판으로 학생 IDE, Docker 엔진, 별도 Python 라이브러리와 C/C++ 컴파일러는 포함하지 않습니다.

### 파일만 검사하거나 인원을 바꾸려면

```bash
python3.12 -ISB Autograde-Classroom.pyz --verify-only
```

설치 압축 파일과 시험 도구, 현재 CPU용 채점 파일을 검사합니다. 이 단계에서는 Docker·서버·네트워크를 사용하지 않습니다. `--install-grader`와 함께 지정할 수 없습니다.

채점 이미지를 등록한 뒤에는 다음처럼 다시 시험할 수 있습니다. `--class-size`에 20~60 사이의 정수를 지정하세요. `--output`은 새로 만들 폴더입니다. 기존 폴더는 덮어쓰지 않으며, 생략하면 현재 위치에 매번 새 폴더를 만듭니다.

```bash
python3.12 -ISB Autograde-Classroom.pyz --class-size 20 --output ./trial-20
```

## 교수자가 확인할 결과

| 확인할 항목 | 확인 방법 |
| --- | --- |
| 재제출 후 표시 | 60점에서 100점으로 오른 학생과 100점에서 60점으로 내려간 학생을 비교하세요. 후자의 최신 점수는 60점, 이전 최고점은 100점입니다. |
| 중복 제출과 정산 | 같은 요청을 다시 보내도 제출이 중복되지 않는지, 최신·최고 점수 기준의 성적표와 제출물 ZIP이 각각 일치하는지 확인합니다. |
| 대기 시간 | 접수는 전송 시작부터 서버의 접수 응답까지, 결과 공개는 서버 접수부터 점수 공개까지 걸린 시간입니다. P95는 관측치의 95% 이상이 해당 시간 안에 끝났다는 뜻입니다. 최대 시간과 자동 재시도 횟수도 함께 봅니다. |
| 범위 | 모의 학생 1명당 두 번 제출합니다. 사전 점검용 1명은 집계에서 제외합니다. 학생별 포털 결과와 이전 최고점, 로그아웃도 검증합니다. |

동봉한 `ubuntu-class.json`과 `mac-class.json`은 같은 이름의 HTML에 대응하는 시험 기록입니다. `ubuntu-switch.json`과 `mac-switch.json`에는 신규 설치와 R8.4 → R8.5 → R8.4 전환 기록이 있습니다. 새로 실행한 시험에서는 종료 코드 0, `class.json`의 `passed` 값 `true`, `class.html` 생성을 모두 확인하세요.

동봉한 기록은 Ubuntu ARM64 가상 서버와 Apple Silicon Mac에서 각각 한 장비 안의 HTTPS 루프백으로 시험한 결과입니다. **20~60명은 시험 도구의 입력 범위**입니다. 실제 수용 인원과 응답 시간은 교내망, 학생 PC와 장비 성능에 따라 달라집니다. 네이티브 AMD64 전체 수업과 기관 운영 승인은 별도로 확인해야 합니다.

### 시험이 멈추면

| 증상 | 다음 조치 |
| --- | --- |
| SHA-256 불일치 | 실행을 중단하고 별도 경로로 확인한 원본 ZIP을 다시 받으세요. ZIP 내부 검사값만으로 배포자를 확인할 수 없습니다. |
| Docker 연결·이미지 검사 실패 | 로컬 엔진, Unix 소켓 권한, CPU, 이미지 저장소를 확인하세요. 같은 이름의 다른 이미지는 보존하고 출처를 확인하세요. |
| 포트 충돌·설치 실패 | 별도 시험 장비에서 포트와 저장 공간, Python 가상환경과 패키지 저장소 접속을 확인하세요. |
| 동시 수업 중단 | `class.json`이 있으면 `failed_stage`와 `guidance`를 확인하세요. 원인을 해결한 뒤 새 결과 폴더로 재시험합니다. 강제 종료로 임시 인증 자료가 남았다면 전용 시험 환경을 폐기하세요. |

## 설치 담당자의 추가 시험

### 채점 이미지 이름 확인

첫 모의 수업을 마친 장비에서 아래 명령을 실행하세요. 로컬 Linux Docker가 `aarch64` 또는 `arm64`이면 첫 줄을 그대로 사용합니다. `x86_64` 또는 `amd64`이면 첫 줄의 파일명을 `Autograde-Python-Grader-linux-amd64.pyz`로 바꾸세요.

```bash
grader=Autograde-Python-Grader-linux-arm64.pyz
python3.12 -ISB "$grader" --check
```

새 설치 장비에 채점 이미지만 먼저 등록하려면 해당 CPU의 파일로 `--verify-only`를 실행한 뒤 `--install`을 사용하세요. 검사에 성공하면 출력된 `docker.io/library/…@sha256:…` 한 줄 전체를 설치 프로필의 `runner_image`로 사용합니다. 설치 압축 파일의 SHA-256과 이미지 이름은 서로 다릅니다.

### 갱신·복귀 모의 시험

별도로 보관한 R8.4 원본 `Autograde-Institution-Python.tar.gz`가 필요합니다. R8.5 ZIP을 푼 폴더에서 Bash로 실행하세요. 이 시험은 전용 장비의 일회용 설치를 사용합니다. 동시 수업 시험은 별도로 실행합니다.

```bash
(
  set -e
  umask 077
  read -r -p '채점기가 출력한 이미지 전체 이름 > ' image
  read -r -p 'R8.4 원본 tar.gz 절대 경로 > ' old
  python3.12 -IB Autograde-Check.pyz \
    --kit Autograde-Institution-Python.tar.gz \
    --sha256 4b9b87bd366aea076d24b5e0af2bdee6327405f1faa8b04bd612e68185c193e8 \
    --image "$image" --report my-switch.json \
    --previous "$old" \
    --previous-sha256 f832ddf8ee6854db58a5c099c5d4b2c4d18000bd5a2ff27f77152bac07b3011f
)
```

`my-switch.json`에서 `fresh`와 `upgrade`가 모두 통과했는지 확인하세요. 기존 제출본, 최신 점수와 최고점 유지, 오래된 백업 거부, 프록시 설정 보존을 점검합니다.

## 기관 설치와 Nginx 검토

`Autograde-Institution-Python.tar.gz`를 기존 설치 경로 밖의 새 폴더에 풀고 `Autograde-Institution-Python/START-HERE.md`에서 내부 검사값을 확인하세요. 신규 설치는 1단계부터, 기존 R8.4 갱신은 9단계부터 진행합니다. 갱신과 복귀 직전마다 쓰기와 채점을 마치고 서버를 중지해 새 백업을 만드세요.

**갱신과 복귀 모두 기존 Nginx 설정을 바꾸거나 다시 읽지 않습니다.** `upgrade-plan`에서 `reviewed_transition`이 `classroom-proxy-r8.4-r8.5`이고 `proxy_policy`가 `manual-review-required`인지 확인합니다. 실습실의 여러 학생이 한 IP를 공유할 때 적용할 요청 제한은 담당자가 별도로 반영해야 합니다.

1. 현재 프록시 설정과 include 파일을 별도로 보관합니다. 외부 Nginx에서 교체되는 프로그램 폴더의 예제를 직접 참조한다면 전환 전에 운영자가 관리하는 고정 경로로 분리하세요.
2. **기존 설치 장비에서** R8.5 ZIP을 푼 폴더로 돌아와 Bash로 아래 명령을 실행합니다. 실제 폴더 경로를 입력하세요. 심볼릭 링크, 기존 출력 폴더, 설치·원본 폴더 내부의 출력 경로는 거부됩니다.

```bash
read -r -p '새 배포본의 Autograde-Institution-Python 폴더 절대 경로 > ' kit
read -r -p '기존 설치 폴더 절대 경로 > ' root
python3.12 -IB export_classroom_proxy.py \
  --source "$kit/source" --profile "$root/deployment.json" \
  --output "$HOME/Autograde-proxy-review-R8.5"
```

3. 생성된 `nginx.conf`와 `nginx-next.locations.conf`를 기존 설정과 함께 비교합니다. **include는 최종 설치 폴더의 `config/nginx-next.locations.conf`를 가리킵니다.** 검토 폴더의 파일을 그대로 실행하지 마세요. 학교 도메인·인증서·허용 대역·기존 서비스와 로그인·기기 인증 제한을 유지합니다.
4. `http` 블록의 `portal_signin`, `portal_course`, `portal_api_reads`, `portal_api_uploads` 영역을 한 번씩 정의하고 학생 로그인·수업 경로와 IDE 조회·제출 경로를 함께 검토합니다. Next.js include는 R8.4와 같습니다. 담당자가 최종 설정을 `nginx -t`로 검사하고 통과한 경우에만 다시 불러옵니다. 전용 Nginx는 `START-HERE.md` 9단계의 설치 경로 지정 명령을 사용하고 학교 공용 Nginx는 기관의 변경 절차를 따르세요.
5. 문제가 있으면 보관한 프록시 설정과 include를 함께 복구한 후 같은 절차로 검사하고 다시 불러오세요. 프로그램 복귀만으로 프록시가 이전 상태로 돌아가지는 않습니다.

### 기관 접속 확인

기관이 승인한 두 HTTPS 주소의 호스트와 필요한 포트까지만 입력하세요. 계정이나 수령 코드는 입력하지 않습니다.

```bash
read -r -p '학생 포털 HTTPS 주소 > ' portal
read -r -p '채점 API HTTPS 주소 > ' api
python3.12 -IB Autograde-Public-Check.pyz --portal-url "$portal" --api-url "$api"
```

포털의 `/app/healthz`·`/readyz`와 API의 `/readyz`·`/v1/healthz`를 확인합니다. 종료 코드 0은 정상, 1은 입력 오류, 2는 경고 또는 장애입니다. 인증서 만료가 14일 이내면 갱신을 준비합니다. 실제 좌석에서는 모의 학생으로 로그인, 수령과 다운로드, 제출과 재제출, 점수 조회, 교수자 정산을 다시 확인하세요.

복원 시 `START-HERE.md` 8단계에 따라 중지한 최신 데이터와 대조하세요. 파기 대장만 있다면 인증·수강 권한과 동의, 성적 공개 취소, 개별 자료 회수·수신자, 좌석 정책을 기관 기록과 대조해야 합니다. 검토가 일치한 백업에만 해당 `snapshot_id`로 `--confirm-access-review`를 지정합니다.

평가판의 채점 파일을 ZIP으로 열면 `inventory.json`과 `notices/`에서 구성요소와 고지문을 확인할 수 있습니다. 운영 전 기관별 검증과 재배포 조건 검토를 진행하세요.
