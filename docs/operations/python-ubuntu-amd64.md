# Python 수업 포털 · Ubuntu 24.04 LTS x86-64 평가판

## R10.48.1 학생 답안 이어 쓰기

전산 담당자는 `Autograde-Rehearsal-R10.48.1-ubuntu-amd64.zip`의 SHA-256이 `9d8c158967af72b0136920b908340fb848421795e5956014e3748e806a382b65`인지 대조한 뒤, 이전 버전과 다른 새 폴더에 압축을 풉니다. 이 파일은 합성 수업용입니다.

1. `START.html`을 열고 장비, 파일과 채점기를 점검합니다. 외부 패키지 저장소를 사용할 수 없으면 [오프라인 의존성 준비](python-offline-classroom.md)를 먼저 진행합니다.
2. 새 장비에는 `INSTALL-R10.48.1.md`의 신규 설치 절차를 적용합니다. R10.48에서 갱신할 때는 모든 학생이 코드를 저장하고 로그아웃한 뒤 백업과 복귀 방법을 확인합니다. R10.47은 R10.48로 먼저 갱신합니다. 이 파일의 머리말에서 이번 버전과 하단의 기존 공통 안내를 구분합니다.
3. 같은 호스트에서 설치 시험을 하나씩 실행합니다. 합성 계정으로 [학생 홈에서 이어 쓰기와 재제출](python-student-continuity.md)을 확인한 다음, 좌석 교대와 학기 정산을 확인합니다. 실습실 점검용 ZIP은 동일한 과제를 사용하는 R10.46 버전입니다.

네트워크를 차단한 Ubuntu 24.04.5 x86-64 에뮬레이션에서 웹 설치와 HTTPS, 교수자 MFA, 학생 가입과 로그인 및 학생 화면 테스트 89건을 확인했습니다. 준비 점검 10건 중 9건을 통과했습니다. 이 환경에는 Docker 엔진이 없어 실제 교내 장비의 격리 채점과 동시 수업은 별도로 확인해야 합니다.

## R10.47 설치와 실습실 좌석 점검

전산 담당자가 `Autograde-Rehearsal-R10.47-ubuntu-amd64.zip`을 받아 **새 시험 폴더**에 풉니다. SHA-256은 `c0ef9133c8c318461691e49cc5e55a26e2b3b89c93558045df0fba444282a1b5`입니다. 학교 서버의 기존 설정을 변경하기 전에 시험 환경에서 결과표를 확인하세요.

1. Ubuntu 24.04 x86-64에서 `START.html`을 엽니다. 아래 R10.46과 같은 장비 조건에서 **장비와 파일 점검 → 채점기 준비 → 모의 수업 실행**을 따릅니다. 20명, 제출 40건의 시험을 마친 후 교수자에게 `result.html`을 전달합니다.
2. **설치 안내서 열기**로 준비한 폴더에서 `INSTALL-R10.47.md`를 따릅니다. 새 서버는 1단계, R10.46에서 갱신할 때는 [백업과 갱신](../../scripts/deploy/INSTITUTION-PYTHON.md#9-같은-서버에서-프로그램-갱신하기)부터 진행합니다. 모의 시험이 끝나면 임시 서버는 종료됩니다.
3. 기관 HTTPS 접속이 준비된 후 **실습실 점검**에서 교수자에게 `Autograde-Field-R10.46.zip`을 전달합니다. 두 서버 버전은 동일한 학생용 실습 ZIP을 사용합니다. 교수자는 이 파일을 풀고 [START.html에서 회차와 좌석을 준비](python-field.md#실습실에서-한-회차-진행하기)합니다. 학생에게는 해당 회차의 좌석 점검 파일만 전달합니다.

Apple Silicon에서 Ubuntu 24.04.5 x86-64를 에뮬레이션해 압축 해제와 안내서, 파일 해시를 확인했습니다. 동봉한 Linux x86-64 채점기를 별도로 실행해 R10.47 서버 wheel로 정답과 오답 각 5개 항목에서 100점과 0점을 확인했습니다. Chrome 320px와 1366px에서 경로 11개와 ZIP 다운로드 해시, 모의 클립보드의 명령 4개를 확인했습니다. 실물 Ubuntu 서버의 전체 설치와 학교망 접속은 현장에서 점검해야 합니다.

내부 제작자는 **R10.47 원본, 별도 실습실 ZIP과 R10.35 채점기 원본**을 준비해 아래 명령으로 대조합니다. 새 파일을 만들 때는 `--verify`를 `--output`으로 바꾸고 빈 경로를 지정합니다.

```bash
read -r -p 'R10.47 서버와 점검기가 있는 폴더 > ' release
read -r -p 'R10.35 ubuntu-amd64.zip 원본 경로 > ' prior
read -r -p 'Autograde-Field-R10.46.zip 경로 > ' field
python3.12 -ISB scripts/build_ubuntu_rehearsal.py --release R10.47 \
  --kit "$release/Autograde-Institution-Python.tar.gz" \
  --runner "$release/check-python-institution.pyz" --carrier "$prior" --field "$field" \
  --verify "$release/Autograde-Rehearsal-R10.47-ubuntu-amd64.zip"
```

### 수업 담당 교수자에게 전달할 과제

설치와 수업 점검을 마친 뒤 담당 교수자에게만 `Autograde-Cafe-Transfer-R10.47-Instructor-Only.zip`을 전달합니다. SHA-256은 `0ffc53c3676df6768577c4fe38a7d1ca3234e498f104fc269cc31cb5e2edf7e1`입니다. 압축을 풀고 `START.html`을 연 뒤 **과제 관리 → Python 학기 ZIP 가져오기**에서 `Cafe-3-Instructor-Only.zip`을 선택합니다. 모의 분반에 가져온 과제 3개는 비공개 상태입니다. 처음에는 **02 주문 수량 검증**만 검증하고 공개하세요. 학생에게는 공개한 과제의 링크만 전달하세요.

## R10.46 교수자용 결과표와 모의 수업

**전산 담당자용** `Autograde-Rehearsal-R10.46-ubuntu-amd64.zip`에는 기관 서버, 설치 점검기, 장비 점검기와 Linux x86-64 Python 채점기가 들어 있다. **교수자용** `Autograde-Cafe-Transfer-R10.46-Instructor-Only.zip`은 별도로 전달한다. 학생에게는 어느 쪽도 배포하지 않는다.

1. 실습실 PC가 아닌 **설치할 서버**에서 `uname -m`이 `x86_64`인지 확인한다. 기존 수업이 없는 Ubuntu 24.04 시험 서버에 전용 일반 사용자 계정과 로컬 Docker 엔진을 준비한다. Docker 사용 권한은 설치 계정에만 부여한다.
2. 별도 경로로 받은 ZIP의 SHA-256을 대조하고 새 폴더에 압축을 푼다. `START.html`을 열고 **장비와 파일 점검 → 채점기 준비 → 모의 수업 실행** 순으로 진행한다. 설치 계정에서 Docker 접근, Python 3.12, Node.js 24.15 이상 24.x 또는 26.x, Nginx와 패키지 저장소 접근이 필요하다. 기존 웹 서버의 설정은 자동으로 수정하지 않는다.
3. 임시 서버용 포트 18080~18082가 비어 있어야 한다. 20명이 웹으로 두 번씩 제출한다. 시험이 끝나면 표시된 폴더에서 **result.html**을 열어 통과 여부를 확인한다. **확인 필요**가 나오면 안내에 따라 조치하고 3단계를 다시 실행한다. 시험을 통과해도 운영 서버가 설치된 상태는 아니다.
4. **설치 안내서 열기**로 새 폴더에 서버 설치 자료를 푼다. ZIP 최상위의 **INSTALL-R10.46.md**를 열고 화면에 출력된 `Autograde-Institution-Python` 폴더에서 실행한다. 압축 안의 `START-HERE.md`는 R10.44 기준이다. 기존 R10.44 기관 서버는 먼저 R10.45로 갱신하고 새 백업을 만든 다음 R10.46으로 옮긴다. [갱신과 복귀 절차](../../scripts/deploy/INSTITUTION-PYTHON.md#9-같은-서버에서-프로그램-갱신하기)를 따른다.
5. 교수자가 모의 분반의 [새 학기 주간 일정 설정](isolated-instructor-authoring.md#새-학기-주간-일정-설정)에서 휴강일을 반영하고, 한 과제만 검증하고 공개한다. 실제 학교망에서 수령 전후의 접근과 성적 정산을 확인한다.

### 교수자에게 결과를 전달할 때

전산 담당자는 `rehearsal.*/result.html` 한 파일만 전달한다. 오프라인에서 열거나 A4 한 장으로 인쇄할 수 있다. 교수자는 모의 학생 20명의 공식 제출 40건, 점수 조회 40건과 두 가지 정산 기준을 확인한다. 표의 대기 시간은 회차마다 짧은 순서로 19번째와 마지막 학생의 기록이다. 실제 좌석에서 측정한 수업 보장 시간으로 해석하지 않는다.

같은 폴더의 `result.json`은 전산 담당자가 보관한다. 결과표는 이 버전의 서버·시험 도구·채점 이미지 해시, Ubuntu 버전과 CPU, 작업자 4개, 학기 ZIP 일정 검사와 웹 시험 기록이 일치해야 통과로 표시한다. 점검기를 실행하기 전에 파일 검사나 장비 점검이 중단되면 결과표가 생기지 않는다. 이때는 1단계로 돌아간다. 다른 환경의 기록이나 변경된 파일을 운영 승인 자료로 사용할 수 없다.

### 확인한 범위

Apple Silicon Mac에서 Ubuntu 24.04.5 x86-64 컨테이너의 파일 검사와 설치 안내서 추출을 확인했다. 별도로 이 묶음의 Linux x86-64 채점 이미지를 에뮬레이션했다. R10.46의 실제 서버 wheel로 정답과 오답에 각각 5개 테스트를 실행해 100점과 0점을 확인했다. Ubuntu 실물 서버의 설치·접속 검증과 기관 인수는 남아 있다. 아래의 R10.35 설치 기록은 이전 버전에만 해당한다.

| R10.46 배포 자료 | SHA-256 |
| --- | --- |
| 전산 담당자용 ZIP | `d904724f5df5fea6297f12dd4759c40604c51e2b156fb6417c2754c6753c104f` |
| 교수자용 ZIP | `db280dd722a9609260d8995bc57c1d0220436361688adffd5271de1193274d06` |

파일별 해시는 발행자 서명을 대신하지 않는다. 검토본을 다시 만들려면 저장소 루트에서 다음 명령을 사용한다. `prior`는 심사를 마친 **이전 x86-64 평가본의 파일**을 가리킨다. 이 파일에서 같은 채점기, 장비 점검기, 관련 고지 원문만 재사용한다. 이전 서버 wheel, 설치 명세와 시험 결과는 포함하지 않는다.

```bash
read -r -p 'R10.46 서버와 점검기가 있는 폴더 > ' release
read -r -p 'R10.35 ubuntu-amd64.zip 원본 경로 > ' prior
python3.12 -ISB scripts/build_ubuntu_rehearsal.py --release R10.46 \
  --kit "$release/Autograde-Institution-Python.tar.gz" \
  --runner "$release/check-python-institution.pyz" --carrier "$prior" \
  --verify "$release/Autograde-Rehearsal-R10.46-ubuntu-amd64.zip"
```

위 명령은 ZIP을 메모리에서 다시 만들어 기존 파일과 비교한다. 새 파일을 만들 때는 `--verify`를 `--output`으로 바꾸고 아직 없는 경로를 지정한다.

## R10.35 설치 자료와 검증 이력

### 어느 파일을 열어야 하나요?

| 용도 | 파일과 첫 동작 |
| --- | --- |
| 교수자에게 시연 | `Autograde-Python-Demo-R10.35.1.zip`을 풀고 `START-HERE.html`을 연다. [시연 안내](python-faculty-portal.md)에서 3분 둘러보기와 직접 실습 중 하나를 고른다. |
| 학생에게 공개 예제 제공 | `student/Autograde-Python-Lab.zip`만 제공한다. 교수자 ZIP에는 정답과 비공개 채점 항목이 들어 있다. |
| 교내 서버에서 시험 설치 | **설치할 서버**에서 `uname -m`을 실행한다. `x86_64`이면 `Autograde-Portal-R10.35-ubuntu-amd64.zip`, `aarch64`이면 [Ubuntu ARM64 설치본](python-ubuntu-evaluation.md)을 준비한다. |

amd64는 Intel과 AMD의 64비트 x86 서버에서 쓰는 이름이다. 교수자의 노트북이나 학생 PC의 CPU로 설치본을 고르면 안 된다. 서버용 두 자료실은 포털 버전과 학생 실습이 같고 Docker 채점 이미지와 설치 대조 기록이 다르다.

기관용 ZIP 크기는 55,947,300바이트다. 전달받은 파일을 다음 값과 대조한다.

```text
3f067c5bf608667d64594e30abdd111eaa0c4ce4f67f5f304c7ed34aa01baeb4  Autograde-Portal-R10.35-ubuntu-amd64.zip
```

### 새 서버를 준비하는 순서

파일을 먼저 확인하려면 [오프라인 설치본 대조](python-package-review.md)에서 **Ubuntu 24.04 · x86-64**를 선택한다. 웹 패키지 5건의 출처 대조와 원문도 여기서 확인할 수 있다.

1. 실제 학생 데이터가 없는 시험 서버와 설치 전용 일반 사용자 계정을 준비한다. 설치 계정에는 로컬 Docker 엔진에 접근할 권한이 필요하다. 학생에게 이 권한을 주지 않는다.
2. 전달받은 ZIP의 SHA-256을 별도 경로로 받은 값과 대조한다. 발행자 검증에는 별도 서명과 신뢰하는 발행자의 키가 필요하다. 평가판의 동봉된 해시로 발행자 신원을 확인할 수는 없다.
3. 새 폴더에 압축을 푼 뒤 `START.html`에서 **설치 순서 보기**를 누른다. 같은 폴더에서 아래 두 명령을 실행한다. 누락·불일치나 확인 필요 항목이 있으면 해결하고 다시 실행한다.

```bash
sha256sum -c SHA256SUMS
python3 -ISB check-ubuntu.py
```

준비 점검은 OS·CPU·실행 계정·Python·Git·Nginx·OpenSSL·npm·Node.js·Docker를 확인한다. 파일을 설치하지 않고 학생 정보를 읽지 않는다. `python3 -ISB check-ubuntu.py --json`은 같은 결과를 전산 담당자에게 전달할 때 쓴다.

| 확인 필요 항목 | 조치 |
| --- | --- |
| Python | Ubuntu의 CPython 3.12와 `python3.12-venv`를 준비한다. 설치 스크립트는 `python3`을 호출한다. 같은 터미널에서 `python3 --version`이 3.12인지 확인한 뒤 `python3 -ISB check-ubuntu.py`를 다시 실행한다. |
| Node.js | 24.15 이상인 24.x 또는 26.x 정식 버전이 필요하다. `libatomic.so.1` 오류가 나면 관리자에게 `libatomic1` 설치를 요청한다. |
| Docker 연결 | 설치 계정에서 `docker info`가 실행되는지, 로컬 Unix 소켓과 Linux x86-64 엔진을 쓰는지 확인한다. |
| 이미지 저장소 | 첫 설치에는 containerd 이미지 저장소가 필요하다. 기존 서버의 Docker 설정을 바꾸기 전에 기관 운영자와 변경 범위를 검토한다. |

4. 파일을 확인한 다음 **시험 서버에만** 채점 이미지를 등록한다. `--install`은 Docker에 이미지를 저장한다. 기존 이미지 점검에는 `--check`를 사용한다.

```bash
python3.12 -ISB Autograde-Python-Grader-linux-amd64.pyz --verify-only
python3.12 -ISB Autograde-Python-Grader-linux-amd64.pyz --install
python3.12 -ISB Autograde-Python-Grader-linux-amd64.pyz --check
```

5. 출력된 이미지 참조 전체를 `runner_image`에 넣는다. `START.html`의 03·04단계에 따라 두 HTTPS 주소, 인증서와 설치 경로를 검토한다. 내부 압축 파일을 풀면 `START-HERE.md`에 교수자 계정 생성, 서버 시작, 실제 채점과 복구 방법이 있다. pip와 npm은 패키지 저장소, 기관 미러 또는 사전에 준비한 캐시가 필요하다.
6. 같은 터미널에서 `docker image inspect`의 출력이 `linux`이고 저장소 이름과 `@sha256:` 뒤 64자리가 일치하는지 확인한다. Docker가 출력에서 `docker.io/library/`를 생략할 수 있다. 프로필에는 채점기가 제공한 전체 주소를 유지한다. `plan`에서는 설치 경로와 두 주소를 확인한다. `will_change`가 `false`여야 한다. 설치 후에는 `INSTALL.md` 3단계의 `init-admin`부터 진행한다. 터미널을 다시 열었다면 2단계의 `profile`, `root`, `image` 변수를 설정하되 기존 프로필을 덮어쓰지 않는다.
7. 모의 분반에서 과제를 공개한다. 학생용 좌석에서 연습 ZIP을 받고 답안을 60점 → 100점 → 60점 순서로 제출한다. 마지막 제출에서 최신 60점과 이전 최고 100점을 확인한다. 교수자 화면에서 최신·최고점 기준으로 각각 분반 성적표와 전체 제출물 ZIP을 받고 선택된 점수에 맞는 코드가 들어 있는지 비교한다.

### 실물 서버에서 동시 제출을 시험하려면

별도의 시험 서버에서 실행한다. 기존 서비스가 없는 상태에서 내부 포트 18080~18082가 비어 있어야 한다. 아래 명령은 웹 전용 모의 학생 20명을 사용한다. 설치본 원본, 채점 이미지와 새 보고서 경로가 필요하다. 첫 시험이 끝난 뒤 인원수를 20~60 범위에서 조정하고 매번 새 결과 경로를 지정한다.

```bash
umask 077
python3.12 -ISB check-python-institution.pyz \
  --kit Autograde-Institution-Python.tar.gz \
  --sha256 cef5def4adee5cd9b5d2c7044144f8666de25ab6f17fd2f0299919781a5f7493 \
  --image docker.io/library/autograde-kit-python-312-4427763a1ba36f5a@sha256:4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab \
  --web-class-size 20 --report ubuntu-amd64-web20.json
```

`passed`와 `runs[].checks`를 확인한다. 실패하면 `failed_stage`와 `guidance`를 먼저 본다. 합성 시험이 통과해도 실제 학교망의 인증서, 방화벽, 브라우저, 좌석 교대와 동시 접속 성능은 수업 장소에서 점검해야 한다.

### 검증 범위

Ubuntu 24.04.5 LTS를 x86-64로 에뮬레이션했다. Node.js 26.13.0, Python 3.12.3, Docker 29.1.3의 로컬 Linux amd64 엔진을 사용했다. 설치 전 점검 10개를 통과했다. 격리 채점기에서 R10.35 서버 wheel에 포함된 예제의 정답과 오답을 각 5개 항목으로 실행해 100점과 0점을 확인했다. `grading.json`의 실행 시간은 CPU 에뮬레이션을 포함한다.

소스 343개를 대조하고 변경 9건과 누락 3건을 검출했다. 복원 후 설치 명세와 처음 설치한 명세가 일치했다. 첫 시험은 Next.js 빌드 도중 시험 도구의 450초 제한에 걸렸다. QEMU 재시험에서는 `AUTOGRADE_QEMU_REHEARSAL=1`로 외부 시험 도구의 대기 시간만 늘렸다. 설치 프로그램의 제한과 검사 항목은 그대로 유지했다.

설치 검토 화면에는 구성 요소 230건이 있다. **직접 고지 미확인** 필터에 나오는 `@img/sharp-libvips-linux-x64`, `@next/env`, `@next/swc-linux-x64-gnu`, `client-only`, `saxes` 5건은 원본 패키지에 동봉된 고지 자료가 확인되지 않았다. 별도 출처와 재배포 조건을 검토해야 한다.

[ARM64에서 측정한 60명 동시 제출 결과](python-ubuntu-evaluation.md)는 x86-64 서버의 성능을 증명하지 않는다. 발행자 서명, 구성 요소별 재배포 검토와 기관 인수는 별도다.
