# 패키지 저장소가 차단된 학교에서 처음 설치하기

**기관 평가판 `3405e7cc80d5` · Python 실습 서버 · 전산 담당자용**

[오프라인 설치 안내 화면 열기](../guide/portal-offline.html) · [인수 도우미](history-desk.md) · [시험 결과와 한계](../testing/portal-offline.md)

목적은 **외부 pip·npm 저장소 없이 새 서버를 설치**하는 것입니다. 필요한 패키지는 장비 한 대에 맞는 파일 하나에 담깁니다. 빌드가 끝나면 설치에만 쓰인 캐시를 정리합니다. 서버 기동과 관리자 생성은 별도 단계입니다.

| 대상 | 지금 사용할 수 있는 범위 |
| --- | --- |
| Apple Silicon Mac | 두 판의 네트워크 차단 빌드, 시험 설치, 같은 설정으로 재실행, 교체 장비의 복원 대기를 확인했습니다. |
| Ubuntu 24.04 ARM64 | [두 판의 가상 서버 시험](../testing/portal-offline.md#ubuntu-arm64-신규-설치와-모의-수업)에서 신규 설치, 재실행, HTTPS 접속, 모의 수업 제출·채점과 백업을 확인했습니다. |
| Ubuntu 24.04 AMD64 | 파일 확인과 준비 폴더 누락 처리를 점검했습니다. 전체 설치는 [실물 장비에서 검증](../testing/history-x86.md#실물-amd64에서-점검할-순서)해야 합니다. |

## 1. 설치할 장비에서 준비하기

1. 전용 일반 계정으로 접속합니다. Python 3.12 전체 패키지와 venv, Node.js 24.15 이상 24.x 또는 26.x, npm, Git, Nginx, 로컬 Docker를 준비합니다. 채점 이미지는 미리 등록합니다. TCP 또는 SSH로 연결한 원격 Docker 엔진은 지원하지 않습니다.
2. 전달 폴더에 `portal`과 `offline`이 있다면 [오프라인 설치 자료 수령](offline-order.md) 절차로 두 서명과 신청한 판을 확인하고 `ready` 폴더를 만드세요. `Portal-Offline.pyz`와 `portal-offline.html`이 함께 준비됩니다. **바로 4번으로 이동합니다.**
3. 기존 네 파일만 받았다면 [처음 설치](history-desk.md#학교-전산-담당자가-받을-자료)로 서버 자료를 확인합니다. 기존 서명은 보조 파일에 적용되지 않습니다. 기관 평가 시에는 공급사에 위의 두 폴더와 검증 도구를 요청하세요. 공급사 내부 시험에서만 [한 대용 파일](#공급사에서-장비-한-대용-파일-만들기)을 별도로 준비해 설치 자료와 같은 위치에 놓고, 두 파일의 원본과 지문을 확인합니다.
4. `Autograde-Institution-Python/START-HERE.md` 1~2단계를 따라 `classroom.local`을 준비합니다. Mac은 `source/config/deployment/institution-macos.example.json`, Ubuntu는 `institution-ubuntu.example.json`을 사용합니다. 표준판은 Google 기능을 끈 상태로 두세요. **설정에 사용한 터미널은 `source`에서 열어 둡니다.** 3단계에서 이 터미널의 `profile`과 `root`를 사용합니다.
5. **설치용 Bash 터미널을 하나 더 열고** 아래 그림의 상위 폴더로 이동합니다. `Portal-Offline.pyz`를 사용하면 이전 의존성 ZIP의 활성화 단계는 생략합니다. 선택 사항인 20명 동시 제출 검사는 별도 검사기와 시험 의존성이 있을 때만 설치 전에 진행하세요.

`install_dir`는 준비한 폴더 밖의 새 경로를 지정합니다. 기관 주소·실습실 대역·인증서 경로·채점 이미지 다이제스트를 입력합니다. 준비한 `source` 안의 원본 파일을 편집하지 마세요.

```text
준비한 폴더/                         ← 여기서 Bash 실행
├── portal-offline.html
├── Portal-Offline.pyz
└── Autograde-Institution-Python/
    ├── START-HERE.md
    ├── SHA256SUMS
    ├── classroom.local             ← 기관에서 작성
    └── source/
```

## 2. 안내 화면에서 진행하기

준비한 `portal-offline.html`을 Chrome에서 열고 **받은 설치판**과 **대상 장비**를 확인하세요. 서명을 확인해 준비한 화면은 두 값이 고정됩니다. 내부 시험용 공통 안내 화면에서는 두 값을 직접 선택하세요. 장비 종류는 `uname -m`으로 확인합니다. Apple Silicon은 `arm64`, Ubuntu ARM64는 `aarch64`, AMD64는 `x86_64`입니다.

단계별로 **명령 복사**를 눌러 위의 준비한 폴더에서 Bash로 실행합니다. 복사 권한이 없으면 화면이 선택한 명령을 직접 복사합니다. 명령은 매번 파일 전체의 SHA-256을 먼저 대조합니다. 장비 구성을 바꿨을 때는 2단계 빌드 시험을 권장합니다. 시험 빌드는 저장되지 않으므로 실제 설치할 때 다시 빌드합니다. **마지막 출력에서 `ok`와 `temporary_removed`가 모두 `true`**인지 확인한 뒤 다음 단계로 이동하세요. 화면은 실행 결과를 자동 수집하지 않습니다.

| 선택 | 성공 시 `status` | 확인하는 내용 |
| --- | --- | --- |
| 파일 확인 | `verified` | 내부 목록과 선택한 장비의 의존성 전체를 확인합니다. |
| 빌드 시험 (선택) | `built` | 임시 경로에서 공식 Python 패키지 설치, 서버 모듈 로딩, npm 설치와 Next.js 빌드를 실행합니다. 설치용 설정 파일과 Docker는 사용하지 않습니다. |
| 환경 점검 | `checked` | 기관용 설정과 필수 도구, 로컬 Docker에 등록한 채점 이미지의 지문과 CPU를 검사합니다. 실제 외부 접속과 인증서 검사는 기동 후 진행합니다. |
| 새로 설치 | `installed` | 확인란을 선택한 뒤 실행합니다. `install_dir`에 설치하고 정지 상태로 둡니다. |

`status=installed`이고 `restore_pending=false`이면 **처음 열어 둔 `source` 터미널로 돌아갑니다.** `START-HERE.md` 3단계의 일반 설치 명령은 건너뛰고 **`setup-status`부터** 이어갑니다. 터미널을 닫았다면 `source`에서 다시 열고 2단계의 `profile`과 `root` 변수만 기존 설정으로 복구하세요. `classroom.local`을 덮어쓰지 마세요.

`restore_pending=true`이면 새 관리자 등록과 기동을 보류하고 아래의 **기존 수업 복원**을 따릅니다. `restore_pending=false`로 신규 설치한 장비에서는 [설치 패키지 대조](installed-pack.md) 후 개인 관리자와 MFA를 설정하고 HTTPS 연결과 [첫 수업 준비](history-desk.md#수업-재개-전-확인)를 점검합니다. Google OAuth·Classroom을 사용하는 기관은 별도 승인과 외부 서비스 연결이 필요합니다.

## 3. 중단과 복원

- **`already-installed`**가 나오면 같은 설치가 이미 있습니다. 새 관리자를 만들기 전에 `setup-status`를 확인하세요.
- **`ok=false`**이면 `code`와 `message`를 확인하세요. `kit`은 보조 파일, `prepared`는 설치 자료, `profile`은 서버 설정을 점검합니다. `build`이면 터미널의 첫 번째 빌드 오류를 확인하세요. 화면의 **중단됐다면 어떻게 하나요?**에서 다음 조치를 찾을 수 있습니다. 사용자 홈·임시 경로·URL이 표시되는 빌드 로그는 외부에 그대로 전달하지 마세요.
- **설치 중단** 시 [설치 도우미의 설치 중단 점검](history-desk.md#어떤-작업을-선택할까요)을 따릅니다. 설치 경로·원본·설정을 그대로 둡니다. 재시도가 가능한 상태일 때만 같은 판으로 다시 진행하세요.
- **기존 수업 복원**은 별도 교체 장비에서 진행합니다. 새 교체 장비의 빈 설치 경로와 설정을 먼저 확인하세요. **환경 점검**을 통과하면 그 명령을 다시 복사하세요. 마지막 `python3.12` 줄을 `python3.12 -ISB "$kit" install --prepared "$prepared" --for-restore`로 교체하고 지문 대조를 포함한 전체 명령을 실행하세요. `restore_pending=true`가 나와야 합니다. 관리자 생성·기동을 보류하고 `START-HERE.md`의 **기존 수업 복원** 절차로 이동하세요. 일반 설치를 이 상태로 바꿀 수 없습니다.

## 공급사에서 장비 한 대용 파일 만들기

기관 전달용 파일은 [서명 확인 후 준비](offline-order.md#공급사에서-준비할-때)합니다. 아래는 공급사 내부 평가용 예시입니다. [설치 원본과 구성 명세 대조](../testing/history-supply.md#다시-설치하지-않고-확인하기)를 마친 개발 장비에서 실행합니다. 출력 경로가 이미 있으면 덮어쓰지 않습니다.

```bash
set -eu
mkdir -p "$PWD/build"
work="$(mktemp -d "$PWD/build/offline.XXXXXXXX")"
python3.12 -ISB scripts/build_portal_offline.py \
  --media ../output --edition standard --target macos-arm64 \
  --output "$work/Portal-Offline.pyz"
cp -n docs/guide/portal-offline.html "$work/portal-offline.html"
printf '%s\n' "$work"
```

- `--edition`은 `standard` 또는 `google`, `--target`은 `macos-arm64`, `ubuntu-amd64`, `ubuntu-arm64` 중 하나입니다. 해당 조합 한 개만 생성하면 됩니다.
- 생성된 파일의 `sha256`과 [조합별 검증값](../testing/assets/grade196/profiles.json)을 비교하세요. 테스트용 Python 패키지 5개, 서버 원본, 교수자 계정, 학생 자료, 채점 이미지, 시스템 프로그램과 인증서는 이 파일에 들어 있지 않습니다.
- **운영 출하와 외부 재배포는 보류 중입니다.** [구성 요소별 고지·권리 확인 및 실제 인수 절차](commercial-readiness.md#현재-출하-판단)가 남아 있습니다. 공급사 서명·주문 절차를 이 파일로 대체할 수 없습니다.
