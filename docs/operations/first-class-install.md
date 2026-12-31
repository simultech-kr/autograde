# Python 수업 서버를 처음 설치할 때

> **운영 이력판 `3405e7cc80d5`을 받으셨나요?** [이 판의 설치 도우미](history-desk.md)에서 시작하세요. 아래 안내는 이전 첫 수업판의 파일과 기록을 확인할 때 사용합니다.

학생의 IDE 연결 관리가 포함된 새 Mac 검토판을 받았다면 [6927bcf50145 설치 안내](portal-accounts-install.md)를 확인하세요. 아래 설치 파일과 시험 기록은 `7b9bba1fb0d4`용입니다.

**기관 검토판 `7b9bba1fb0d4`** · [설치 선택 화면](../testing/assets/seat153/landing-1366.png) · [휴대폰 화면](../testing/assets/seat153/landing-375.png) · [검증 기록](../testing/first-class-install.md)

처음 설치하는 담당자는 아래 절차를 따르세요. 이미 이 판을 설치했다면 [모의 수업](#교수자와-학생)부터 진행할 수 있습니다. 기존 `2dd0e0b5835f`를 받았다면 [별도 첫 시작 도구](first-start.md)를 사용하세요. 기존 수업이 있는 서버의 갱신에는 이 설치 절차를 사용하지 마세요.

## 전산 담당자

### 설치 파일 선택

1. 전달받은 묶음의 `candidate/portal/START.html`을 브라우저에서 엽니다. **새 수업 시작**은 시험용 빈 서버에서 선택합니다. **백업으로 수업 복원**은 원본과 분리된 교체 장비용입니다.
2. 학번과 비밀번호로 수업을 운영하면 **표준판**을 선택합니다. 학생 Google 로그인이나 교수자 Classroom 연결이 필요하면 **Google 연동판**을 선택합니다. Google 기능은 별도 인증 설정 후 각각 켭니다. 복원 시에는 원래 설치판과 같은 로그인 방식을 선택하세요.
3. 선택한 ZIP 하나만 시험 서버로 옮기세요. 발행자가 다른 경로로 전달한 SHA-256과 실제 ZIP을 비교합니다. 출처나 지문을 확인할 수 없으면 실행을 보류하세요. 이 내부 검토판은 기관 배포 서명과 운영 승인 전입니다.

표준판을 예로 들면 아래와 같습니다. Google 연동판은 파일명과 준비 폴더의 `standard`를 모두 `google`로 바꿉니다. macOS는 `shasum -a 256`, Ubuntu는 `sha256sum`을 사용할 수 있습니다.

```bash
shasum -a 256 Autograde-Portal-standard.zip
```

지문 확인 후 설치 소유자의 일반 계정으로 실행하세요. 준비 경로가 이미 있으면 새 이름을 지정하세요. 이 명령은 서버를 시작하지 않습니다.

```bash
python3.12 -ISB Autograde-Portal-standard.zip --prepare portal-standard
```

`portal-standard/Autograde-Institution-Python/START-HERE.md`에서 기관용 채점 이미지, Python, Node.js, Docker, Nginx, HTTPS 인증서와 설치 프로필을 확인합니다. 기본 명령은 Ubuntu 기준이며 Mac 검증 장비에서는 동봉된 [운영체제별 안내](deployment-installers.md)를 함께 보세요.

### 첫 관리자 등록

설치 안내에 따라 `install`을 마친 후 같은 터미널의 `source` 폴더에서 실행하세요. `profile`은 방금 설치에 쓴 프로필 경로입니다.

```bash
python3.12 -B scripts/deploy/deploy.py setup-status --profile "$profile"
```

| `result.first_admin` | 다음 작업 |
| --- | --- |
| `create` · `resume` | 첫 관리자 등록을 시작하거나 재개합니다. 아래 명령을 한 번 실행하세요. |
| `ready` | 기존 계정을 사용합니다. 설치 안내의 **서버 시작** 단계로 이동하세요. |
| `service-active` | `status`로 가동 여부를 확인하고 기존 관리자 계정으로 접속하세요. |
| `restore-pending` | 원래의 계정과 데이터를 복원하세요. 새 계정을 등록하거나 서버를 켜지 마세요. |
| `review` 또는 오류 | 설치판, 프로필, 중단된 작업과 서비스 상태를 대조하세요. DB·로그·잠금 파일을 그대로 두세요. |

`create` 또는 `resume`일 때만 실행합니다. 실제 담당자가 관리하는 개인 계정명과 표시 이름으로 바꾸세요. 비밀번호는 터미널 질문에 입력합니다.

```bash
python3.12 -B scripts/deploy/deploy.py init-admin --profile "$profile" --username owner --name "기관 관리자"
python3.12 -B scripts/deploy/deploy.py setup-status --profile "$profile"
```

`ready`를 확인한 뒤 서버와 HTTPS 접속을 점검합니다. `/instructor/login`에서 관리자 다중 인증을 등록하고 새 시험 분반에 담당 교수자를 배정합니다. 자동 기동은 첫 로그인과 접속 점검을 마친 뒤 설정하세요.

교체 장비는 `START-HERE.md`의 **기존 수업 복원**에서 `install --for-restore`로 시작합니다. 원본과 같은 판과 백업 당시의 지문을 확인한 뒤 `restore`를 진행하세요. 복원 대기 중에는 `init-admin`을 실행하지 않습니다.

## 교수자와 학생

1. 담당 교수자 계정으로 로그인하고 **모의 수업 준비 → 모두 받기**를 누릅니다. `Autograde-First-Class.zip`을 풀고 안의 `START.html`을 엽니다. 개별 파일도 받을 수 있습니다.
2. 학번 방식의 빈 시험 분반에 `roster.csv`를 올려 두 명을 확인합니다. 각 학생 역할에 다른 브라우저 프로필을 사용합니다. 가입과 수강 신청 후 본인 확인 코드를 각각 전달합니다.
3. `materials.zip`을 풀지 않고 학생별 자료로 등록합니다. `grades.xlsx`에서 **중간고사**와 **개인 확인 문구**만 선택합니다. 공개 전에는 학생에게 성적표가 노출되지 않아야 합니다.
4. **과제 관리 → 새 과제 등록 → 덧셈 초안 만들기**를 선택하고 검증 후 공개합니다. A가 정답을 제출하고 채점 후 검증용 오답을 다시 제출합니다. B는 제출하지 않습니다.

| 학생 | 공개한 개인 자료와 중간고사 | 덧셈 과제 |
| --- | --- | --- |
| A · 990001 | 본인 PDF · 72점 | 최신 60점 · 이전 최고 100점 |
| B · 990002 | 본인 PDF · 98점 | 미제출 |

타인의 PDF, 점수, 제출 정보 또는 교수자 메모가 보이면 시험 분반의 사용을 중단하고 공개 대상과 열 선택을 확인하세요. **서버 설치 ZIP과 교수자용 자료 묶음에는 비공개 파일이 포함됩니다.** 학생에게는 본인용 접속 링크와 확인 코드만 전달합니다.

[학생 로그인부터 과제 제출까지](first-portal-class.md#학생) · [실습 전 점검](first-portal-class.md#수업을-열기-전) · [제품 출시 전 남은 검증](commercial-readiness.md)
