# R10.49.52 기관용 수업 서버 설치

R10.49.53을 설치하거나 기존 수업을 .53으로 갱신한다면 [새 설치·갱신과 운영 점검](server-53.md)을 따르세요.

**새 시험 서버에는 기종에 맞는 통합 ZIP 하나만 필요합니다.** 실제 운영 서버나 기존 시험 수업이 있는 폴더에 덮어쓰지 마세요. 설치본에는 모범 답안과 비공개 채점 자료가 들어 있습니다. 담당자만 접근 가능한 곳에서 합성 계정으로 시험하세요.

[설치·복원 시험 결과](../testing/server-delivery.md) · [포털 메뉴 변경 비교](../testing/portal-section-menu.html) · [첫 수업 실습](first-portal-class.md)

발행 담당자에게서 서버 ZIP을 받았다면 [수령 파일과 발행자 확인](server-intake.md)을 먼저 진행하세요. 서명된 기관 전달 폴더에는 선택한 ZIP 한 개만 들어 있습니다. 수령 확인 후 아래 2단계로 이동하세요. 1단계는 제작자가 설치본 6종 중 대상 파일을 고를 때 사용합니다.

## 1. 설치할 서버 선택

전달받은 폴더에서 **START.html**을 열어 서버의 운영체제와 CPU, 계정 방식을 선택하세요. 다른 PC에서 받아 옮길 때도 실제 서버를 기준으로 고릅니다.

| 장비 | 터미널에서 `uname -m` | 표준판 파일명 |
| --- | --- | --- |
| Ubuntu 24.04 Intel·AMD | `x86_64` | `Autograde-Server-R10.49.52-standard-ubuntu-amd64.zip` |
| Ubuntu 24.04 ARM64 | `aarch64` | `Autograde-Server-R10.49.52-standard-ubuntu-arm64.zip` |
| Apple Silicon Mac | `arm64` | `Autograde-Server-R10.49.52-standard-macos-arm64.zip` |

포털 자체 계정과 명단을 사용하면 **표준판**, 기관에서 Google 로그인을 시험하면 **Google 연동판**을 선택하세요. 연동판은 파일명에서 `standard`가 `google`로 바뀝니다. 외부 인증에는 기관별 클라이언트 설정이 필요합니다. Classroom 수업 연동은 [별도 기능](google-classroom.md)입니다. Windows 학생 IDE와 서버 운영체제는 따로 선택합니다.

![기종과 계정 방식을 선택한 다음 해당 ZIP만 받는 화면](../testing/assets/compact52/download/choose.png)

**파일 확인**에서 받은 ZIP을 열어 선택한 설치본과 일치하는지 확인하세요. 별도로 전달받은 SHA-256과도 대조합니다. [시험 지문 목록](../testing/assets/compact52/delivery.sha256)은 복사 오류와 판 혼동을 확인하는 자료입니다. 발행자 서명과 재배포 승인은 남아 있습니다.

## 2. 바깥 ZIP만 풀고 설정 저장

1. 서버에 전용 일반 계정을 준비합니다. Python 3.12와 venv, Node.js 26.x 정식판과 npm, Git, Nginx, 로컬 Linux Docker, 담당자가 확인한 채점 이미지와 TLS 인증서가 필요합니다. 학교 DNS, 방화벽, Nginx 설정은 자동 변경하지 않습니다.
2. 전용 계정만 읽을 수 있는 새 작업 폴더에 **통합 ZIP만** 풉니다. 안에 든 `Autograde-Compact-…zip`은 그대로 두세요. 파일명을 바꾸거나 이전 판과 섞지 마세요.
3. 폴더에서 **START.html**을 엽니다. 서버 기종과 판은 이미 정해져 있습니다. 다르면 설치본을 다시 고릅니다. 설치 경로에는 아직 존재하지 않는 별도 절대 경로를 입력하세요.
4. 포털·IDE 주소, 접속 허용 대역, 인증서 경로, 채점 이미지와 작업자 수를 입력합니다. **classroom.json 저장**을 눌러 저장한 파일을 두 명령 파일과 같은 폴더에 놓습니다. 개인키 내용, 수령 코드, 비밀번호를 입력하지 마세요.

![기종과 판이 고정된 설치 화면에서 점검·복원으로 이동할 수 있습니다](../testing/assets/compact52/combined/setting-1280.png)

[작은 화면 예시](../testing/assets/compact52/combined/setting-320.png)에서도 설치와 점검을 전환할 수 있습니다. **점검·복원**은 새 창에서 열리므로 기존 창에서 입력한 설정이 유지됩니다. 창을 닫기 전 파일로 저장합니다.

## 3. 점검·설치·시작

통합 ZIP을 푼 작업 폴더에서 아래 명령을 한 줄씩 실행하세요. 실패하면 **조치**를 확인하고 수정한 뒤 해당 명령을 다시 실행합니다. 설치가 중단돼 대상 폴더가 이미 생겼다면 그 안의 자료와 설치 기록을 먼저 확인하세요.

```sh
python3.12 -ISB Autograde-Setup.pyz check
python3.12 -ISB Autograde-Setup.pyz install
python3.12 -ISB Autograde-Setup.pyz inspect
```

- **새 수업**은 동봉된 `README.md`의 **관리자 만들기와 서비스 시작**을 따릅니다. 관리자 계정과 MFA를 설정하고, 담당자가 기존 프록시와 충돌 여부를 검토한 뒤 HTTPS 경로를 연결합니다.
- **같은 판의 수업 복원**은 관리자를 만들거나 서비스를 시작하기 전에 멈추세요. 새 장비에 동일한 판·설치 ID·경로를 사용하고 `OPERATE.md`의 백업 지문과 최신 자료 대조 단계를 따릅니다. 권한 회수나 파기 이력이 있는 최신 자료가 없으면 복원하지 마세요.
- **기존 .51 시험 서버**는 [수업을 유지하며 포털 메뉴 갱신하기](portal-menu-update.md)를 따르세요. 별도 갱신 ZIP이 필요합니다. 기존 설치 경로에 새로 설치하지 마세요.

## 4. 시작 후 확인

기존 파일을 덮어쓰지 않도록 새 파일 이름으로 결과를 받습니다. `OPERATE.html`에서 **점검표 열기**를 눌러 결과를 확인하세요.

```sh
python3.12 -ISB Autograde-Operate.pyz status --json > status-01.json
```

| 관찰한 상태 | 먼저 확인할 내용 |
| --- | --- |
| 판정 보류 | 서버 시작 여부, 설치 경로, 실행 계정 |
| 내부 경로만 정상 | 공개 주소, TLS 인증서, 허용 대역과 Nginx 전달 설정 |
| [IDE 전용 경로 실패](../testing/assets/compact52/live/wrong-upstream.png) | API용 `/v1/`이 채점 API로 연결되는지 확인 |
| [교수자·학생 화면 실패](../testing/assets/compact52/live/missing-css.png) | `/app`, `/app/student`와 정적 CSS·JavaScript 전달 확인 |
| 16개 경로 통과 | 실습실의 다른 PC로 로그인, 수령·제출·재제출과 점수 확인 |

교수자는 상단에서 담당 수업과 분반을 바꾸고 왼쪽에서 과제와 채점 업무를 선택합니다. 1100px 이하에서는 **수업 메뉴**를 펼칩니다. 학생은 **실습 과제 → 학습 자료 → 내 점수**를 차례로 확인합니다. 수업을 마치면 `OPERATE.md`에 따라 서비스와 쓰기 작업을 중지하고 백업과 복원 연습을 진행하세요. 설치 때 사용한 원본 ZIP, 설정 파일과 백업의 지문을 별도 보호 공간에 보관합니다.
