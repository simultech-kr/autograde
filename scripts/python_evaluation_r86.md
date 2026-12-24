# Autograde Python 수업 · 기관 평가판 R8.6

**교수자**는 먼저 [설치·갱신 결과](Python-Readiness.html)를 열어 한 학생의 제출 이력을 확인하세요. **설치 담당자**는 별도 경로로 받은 ZIP의 SHA-256을 대조하고 새 폴더에 압축을 푼 뒤 아래 절차에 따라 시험하세요. 전체 ZIP에는 정답과 비공개 테스트가 포함되어 있으므로 학생에게 배포하지 마세요.

## 교수자 시연

### 설치 없이 보고서 살펴보기

세 보고서는 인터넷 없이 브라우저에서 열 수 있습니다. 동봉한 합성 수업의 기록입니다.

Ubuntu 가상 서버와 macOS 시험은 같은 Mac에서 별도 서버로 진행했고 일부 실행 시간이 겹쳤습니다. 각 서버에 채점 작업자 4개를 사용했습니다. 두 수업의 학생 수를 더해 한 서버의 수용 인원으로 해석하거나 운영체제별 성능을 비교하는 데 사용하지 마세요.

| 보고서 | 확인할 내용 |
| --- | --- |
| [신규 설치와 갱신·복귀](Python-Readiness.html) | R8.5에서 두 번, R8.6으로 갱신한 뒤 한 번, R8.5로 복귀한 뒤 한 번 제출한 학생의 점수와 코드 보존 여부 |
| [Ubuntu 가상 서버 · 40명](ubuntu-class.html) | 첫 제출과 재제출 80건의 접수, 결과 공개, 성적표 및 제출물 대조 |
| [Apple Silicon Mac · 60명](mac-class.html) | 첫 제출과 재제출 120건의 대기 시간, 자동 재시도 횟수와 점수 변화 |

**최신 점수와 이전 최고점**을 구분해 보세요. 60점에서 100점으로 올랐다가 다시 60점을 받은 학생의 최신 점수는 60점, 이전 최고점은 100점입니다. 최신 제출과 최고점 기준으로 각각 정산하면 CSV의 점수와 ZIP에 담긴 코드가 해당 제출본과 일치해야 합니다.

**대기 시간**에서 접수는 전송 시작부터 접수 응답까지, 결과 공개는 서버 접수부터 채점 결과 공개까지입니다. 두 구간은 겹칠 수 있습니다. IDE가 결과를 다시 조회해 화면에 표시하는 시간은 포함하지 않습니다. P95와 최대 시간을 함께 보세요. P95는 전체 관측치의 95% 이상이 해당 시간 안에 끝났다는 뜻입니다.

### 설치한 R8.6에서 수업 설명하기

아래는 **로그인할 수 있는 R8.6 서버**에서 진행합니다. 자동 시험은 종료 시 임시 수업을 정리합니다. 교수자 시연용 분반에 자전거 대여료 예제를 공개하고 모의 학생이 제출한 답안의 최신 테스트 결과를 모두 공개해 두세요.

1. 교수자 계정으로 과제 상세 또는 제출·채점 현황에 들어갑니다. 해당 과제의 **테스트별 학습 현황 → 수업 설명 화면 열기**를 누릅니다. 이 화면은 교수자 전용입니다.
2. 새 탭에서 과제명·평가 요소·힌트를 먼저 읽어 보세요. 교수자가 직접 작성한 문구에 학생 정보나 비공개 답이 없는지 확인하고 **수업 설명 탭만** 공유합니다. 학생 이름, 학번, 개별 점수와 제출 코드는 화면에 표시하지 않습니다.
3. **평가 요소 3**을 고릅니다. 입력 `31`을 보여 주고 30분 무료 이후 1분에 얼마를 내야 하는지 묻습니다. **힌트 보기**에서 몫과 나머지를 설명하고 **예상 출력 보기**를 열어 `500`을 확인합니다.
4. **평가 요소 4**에서는 40분과 41분의 차이를 토론합니다. 비공개 테스트의 입력과 출력은 나오지 않습니다. Python 과제에서 공개와 로컬 연습을 모두 허용한 예제에만 입력과 예상 출력이 표시됩니다.
5. 공유를 끝내고 설명 탭을 닫은 뒤 원래 화면에서 재제출한 학생의 결과를 확인합니다. R8.5로 복귀하기 전에도 설명 탭을 닫으세요. 복귀 후에는 해당 기능을 사용할 수 없습니다.

## 설치 담당자의 모의 수업

### 시험 장비 준비

- 수업용 운영 서버와 분리한 macOS 또는 Ubuntu 24.04 LTS 시험 장비에서 일반 사용자로 실행하세요. 장비의 CPU는 ARM64 또는 x86-64여야 합니다.
- Python 3.12와 venv·ensurepip, Git, Nginx, OpenSSL, Node.js 24.15.0 이상인 24.x 또는 26.x 정식 버전, npm을 준비합니다.
- CPU 종류가 같은 로컬 Linux Docker 엔진과 Unix 소켓 사용 권한이 필요합니다. 최초 이미지 등록에는 containerd 이미지 저장소가 필요합니다.
- 내부 포트 18080~18082를 비워 두세요. 채점 이미지는 포함되어 있으며 서버 설치 시 pip·npm 저장소 또는 기관 미러에 연결합니다.
- 이 평가판은 Python 3.12 표준 입출력 과제를 대상으로 합니다. 학생 IDE, Docker 엔진, 추가 Python 라이브러리와 C/C++ 컴파일러는 별도로 준비해야 합니다.

### 파일 확인과 첫 실행

R8.6 ZIP을 푼 폴더에서 아래 명령을 **Bash**로 실행하세요. Mac의 기본 터미널이 zsh라면 먼저 `bash`를 입력하세요. `SHA256SUMS`에 적힌 15개 파일이 모두 일치하면 설치 압축 파일, 시험 도구, 현재 CPU용 채점 파일을 검사합니다. 이 단계에서는 Docker나 네트워크를 사용하지 않습니다.

```bash
if command -v sha256sum >/dev/null; then sha256sum -c SHA256SUMS; else shasum -a 256 -c SHA256SUMS; fi &&
python3.12 -ISB Autograde-Classroom.pyz --verify-only
```

검사를 통과한 뒤, 아래 명령으로 **모의 학생 40명**의 수령·제출·재제출·정산을 시험합니다. 장비에 맞는 채점 이미지를 로컬 Docker에 등록하며, 동일한 이미지가 있으면 재사용합니다.

```bash
python3.12 -ISB Autograde-Classroom.pyz --install-grader
```

마지막에 표시된 새 결과 폴더의 `class.html`을 엽니다. 정상 종료하면 임시 수업은 정리되고 결과 폴더와 채점 이미지는 남습니다. 이미지 등록 후 시험이 실패해도 이미지는 남습니다. 다시 시험할 때는 아래처럼 인원과 **새 폴더**를 지정할 수 있습니다. `--output`을 생략하면 매번 새 폴더를 만듭니다.

```bash
python3.12 -ISB Autograde-Classroom.pyz --class-size 20 --output ./trial-20
```

### 시험 결과 판정

| 시험 | 필수 항목 수 | 확인할 기록 |
| --- | ---: | --- |
| 신규 설치 | 17 | `fresh`에서 교수자 공개 예제, 비공개 입출력 제외와 학생 접근 거절을 포함한 `teaching` 확인 |
| R8.5 → R8.6 → R8.5 | 19 | `upgrade`에서 전환 확인 `teaching_transition`, 갱신 후 `teaching`, 복귀 후 설명 기능 제거 `teaching_revert` 확인 |
| 동시 수업 | 18 | 신규 설치 항목과 `capacity` 확인. 한 명당 두 번의 제출, 중복 요청 처리, 학생 포털의 결과와 이전 최고점, 두 기준의 정산, 로그아웃 대조 |

동시 수업은 종료 코드 0, `class.json`의 `passed` 값 `true`, `class.html` 생성을 함께 확인하세요. `runs`의 각 시험에서 `passed`와 모든 `checks` 값이 `true`여야 합니다. 사전 점검용 학생 1명은 동시 수업 집계에서 제외합니다. 동봉한 원본 기록은 `ubuntu-class.json`, `mac-class.json`, `ubuntu-switch.json`, `mac-switch.json`입니다.

두 장비에서 각각 로컬 HTTPS로 시험합니다. **20~60명은 시험 도구에서 선택 가능한 인원**입니다. 실제 수용 인원과 응답 시간은 교내망, 학생 PC와 장비 성능에 따라 달라집니다. 동봉 기록의 시험 범위는 Ubuntu ARM64 가상 서버와 Apple Silicon Mac입니다. 네이티브 AMD64 수업과 실제 실습실 검증, 기관 운영 승인은 별도입니다. 보고서의 `production_approved`는 `false`입니다.

### 갱신·복귀 모의 시험

동시 수업 시험을 종료한 뒤 같은 전용 장비에서 진행하세요. 이전 R8.5 원본 `Autograde-Institution-Python.tar.gz`는 별도로 준비합니다.

| 파일 | SHA-256 |
| --- | --- |
| R8.6 설치본 | `8d27430a5eaf98416ad4219c837396c84ded58f8cb3a852930252c2a15d950bb` |
| R8.6 설치 점검 도구 `Autograde-Check.pyz` | `087153190829ad52f46a63b1977d1f2a2a770c789a9640bb6b1073a58830afb9` |
| R8.5 설치본 | `4b9b87bd366aea076d24b5e0af2bdee6327405f1faa8b04bd612e68185c193e8` |

첫 시험에 사용한 채점 파일에서 이미지 이름을 확인합니다. 로컬 Linux Docker가 `x86_64` 또는 `amd64`이면 첫 줄의 파일명을 `Autograde-Python-Grader-linux-amd64.pyz`로 바꾸세요.

```bash
grader=Autograde-Python-Grader-linux-arm64.pyz
python3.12 -ISB "$grader" --check
```

출력된 `docker.io/library/…@sha256:…` 한 줄 전체를 아래 첫 입력란에 사용합니다. 새 장비에 이미지부터 등록할 경우 해당 CPU의 채점 파일로 `--verify-only`를 실행한 뒤 `--install`을 사용합니다.

```bash
(
  set -e
  umask 077
  read -r -p '채점기가 출력한 이미지 전체 이름 > ' image
  read -r -p 'R8.5 원본 tar.gz 절대 경로 > ' old
  python3.12 -IB Autograde-Check.pyz \
    --kit Autograde-Institution-Python.tar.gz \
    --sha256 8d27430a5eaf98416ad4219c837396c84ded58f8cb3a852930252c2a15d950bb \
    --image "$image" --report my-switch.json \
    --previous "$old" \
    --previous-sha256 4b9b87bd366aea076d24b5e0af2bdee6327405f1faa8b04bd612e68185c193e8
)
```

`my-switch.json`의 `fresh`와 `upgrade`를 위 표와 대조하세요. 같은 경로에 결과 파일이 이미 있다면 새 이름을 사용하세요.

## 기관 설치 및 접속 확인

1. 검증한 R8.6 설치 압축 파일을 기존 설치 경로 밖의 새 폴더에 풀고 `Autograde-Institution-Python/START-HERE.md`를 여세요. 신규 설치는 1단계, 기존 R8.5 갱신은 9단계부터 진행합니다. 갱신과 복귀 직전에는 쓰기와 채점을 마친 뒤 서버를 중지하고 새 백업을 만드세요.
2. R8.5에서 갱신할 때 `upgrade-plan`의 `reviewed_transition`이 `instructor-teaching-r8.5-r8.6`인지 확인합니다. R8.6은 R8.5의 수업용 Nginx 설정을 유지합니다. 갱신과 복귀는 운영 중인 프록시를 변경하거나 다시 불러오지 않습니다.
3. 프록시를 비교해야 할 때만 아래 명령을 실행하세요. `export_classroom_proxy.py`는 R8.5에서 검증한 동일한 설정 생성기·템플릿과 기존 설치 프로필을 사용합니다. 도구 안내에 R8.5가 표시될 수 있습니다. **기존 설치 장비**에서 R8.6 ZIP을 푼 폴더로 돌아와 새 검토 폴더를 지정하세요.

```bash
read -r -p 'R8.6의 Autograde-Institution-Python 폴더 절대 경로 > ' kit
read -r -p '기존 설치 폴더 절대 경로 > ' root
python3.12 -IB export_classroom_proxy.py \
  --source "$kit/source" --profile "$root/deployment.json" \
  --output "$HOME/Autograde-proxy-review-R8.6"
```

생성된 `nginx.conf`와 `nginx-next.locations.conf`를 함께 비교합니다. **include는 실제 설치 폴더를 가리킵니다.** 검토용 파일을 그대로 실행하지 마세요. 기관의 도메인, 인증서, 허용 대역과 기존 서비스 설정을 보존하세요. 변경이 필요하면 두 파일을 먼저 백업하고 담당자가 `START-HERE.md` 9단계에 따라 문법 검사 후 적용합니다.

기관이 승인한 포털과 API의 HTTPS 주소를 포트까지 입력하세요. 계정이나 수령 코드는 입력하지 않습니다.

```bash
read -r -p '학생 포털 HTTPS 주소 > ' portal
read -r -p '채점 API HTTPS 주소 > ' api
python3.12 -IB Autograde-Public-Check.pyz --portal-url "$portal" --api-url "$api"
```

포털의 `/app/healthz`·`/readyz`와 API의 `/readyz`·`/v1/healthz`를 확인합니다. 종료 코드 0은 정상, 1은 입력 오류, 2는 경고 또는 장애입니다. 인증서 만료가 14일 이내면 갱신을 준비합니다. 실제 좌석에서 모의 학생의 로그인, 수령·다운로드, 제출·재제출, 점수 확인과 교수자 정산을 다시 시험하세요.

복원 시 `START-HERE.md` 8단계에 따라 중지한 최신 데이터와 대조합니다. 파기 대장만 있다면 인증·수강 권한과 동의, 성적 공개 취소, 개별 자료 회수·수신자, 좌석 정책을 기관 기록과 대조하세요. 검토가 일치한 백업에만 해당 `snapshot_id`로 `--confirm-access-review`를 지정합니다.

## 시험이 멈추면

| 증상 | 다음 조치 |
| --- | --- |
| SHA-256 불일치 | 실행을 중단하고 별도 경로로 확인한 원본 ZIP을 다시 받으세요. ZIP 내부 검사값만으로 배포자를 확인할 수 없습니다. |
| Docker 연결·채점 이미지 확인 실패 | 로컬 엔진과 Unix 소켓 권한, CPU 종류와 이미지 저장소를 확인하세요. 같은 이름의 다른 이미지는 보존하고 출처를 확인하세요. |
| 포트 충돌·설치 실패 | 전용 시험 장비에서 포트와 저장 공간, Python 가상환경과 패키지 저장소 접속을 확인하세요. |
| 시험 중단 | 생성된 JSON에서 `failed_stage`와 `guidance`를 확인하고 원인을 해결한 뒤 새 결과 경로로 다시 시험하세요. 강제 종료로 임시 인증 자료가 남으면 전용 시험 환경을 폐기하세요. |

채점 파일을 ZIP으로 열면 `inventory.json`과 `notices/`에서 구성요소와 고지문을 확인할 수 있습니다. 운영 전 기관별 검증과 재배포 조건 검토를 진행하세요.
