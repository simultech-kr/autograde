# 시험 서버에 맞는 Autograde 설치본 고르기

현재 [R10.49.52 통합 ZIP](server-delivery.md)은 설치·운영 도구가 함께 들어 있습니다. 아래는 이전 R10.49.51 파일을 받은 경우의 안내입니다.

서버 ZIP을 고른 뒤에는 [화면에서 설치 설정을 만들고 사전 검사하기](portal-setup.md)를 진행하세요. 이 페이지 아래쪽의 수동 준비 절차와 둘 중 한 가지를 사용합니다.

**R10.49.51 기관 시험판**은 새 서버에서 모의 수업을 준비할 때 사용합니다. 기존 R10.49.50 환경의 데이터를 이어서 쓸 때는 [프로그램 갱신·복귀](portal-operations-update.md)를 따르세요. 발행자 서명과 재배포 검토가 끝나지 않았습니다. 정답과 비공개 테스트가 들어 있으므로 학생에게 ZIP을 배포하거나 공개 사이트에 올리지 마세요.

![상단 메뉴와 준비 단계가 고정된 서버 선택 화면](../testing/assets/compact51/picker/choose.png)

## 어떤 파일을 받을까요?

1. 전체 시험 자료가 있으면 폴더 최상단의 `START.html`을 엽니다. ZIP 하나만 받았다면 다음 절의 지문 확인부터 진행하세요.
2. **서버 선택**에서 설치할 장비의 운영체제와 CPU를 고릅니다. 파일을 내려받는 PC와 설치 서버가 다를 수 있어 장비를 임의로 선택하지 않습니다. Ubuntu에서 `uname -m` 결과가 `x86_64`이면 x86-64, `aarch64`이면 ARM64입니다.
3. 자체 계정과 수강 명단으로 시험할 때는 **표준판**을 선택합니다. 별도로 Google 계정 연결을 시험할 때만 **Google 연동판**을 선택합니다. 이 선택으로 기관 계정이 연결되거나 외부 권한이 부여되지는 않습니다.
4. **설치 파일 → ZIP 받기**에서 해당 파일 하나를 받습니다. JavaScript를 껐다면 아래 표로 파일 이름을 확인하세요. 선택을 변경해도 메뉴 순서는 유지됩니다.

| 설치할 시험 서버 | 표준판 | Google 연동판 |
| --- | --- | --- |
| Ubuntu 24.04 x86-64 | `standard-ubuntu-amd64` | `google-ubuntu-amd64` |
| Ubuntu 24.04 ARM64 | `standard-ubuntu-arm64` | `google-ubuntu-arm64` |
| Apple Silicon Mac | `standard-macos-arm64` | `google-macos-arm64` |

파일 이름은 `Autograde-Compact-`로 시작하고 `.zip`으로 끝납니다. 예를 들어 Ubuntu x86-64 표준판은 `Autograde-Compact-standard-ubuntu-amd64.zip`입니다. Windows 학생 IDE와 서버 설치본은 별도로 관리합니다.

## 받은 파일과 설치 상태 확인

1. **파일 확인**에서 받은 ZIP을 선택합니다. 파일은 브라우저에서 읽고 외부로 보내지 않습니다. 판을 바꾸면 이전 파일 선택과 결과가 초기화됩니다. 파일 선택 기능이 없는 브라우저에서는 **터미널에서 확인하는 방법**을 펼치세요.
2. [시험본별 지문](../testing/assets/compact51/SHA256SUMS)과 별도 경로로 확보한 SHA-256을 확인합니다. 목록과의 일치는 잘못 받은 파일을 찾는 데 사용합니다. 지문이 다르거나 신뢰할 수 있는 원본을 확보하지 못한 경우 실행을 중단합니다.
3. ZIP 전체를 전산 담당자만 접근할 수 있는 새 폴더에 풉니다. 그 안의 `START.html`에서 대상과 설치 전제를 확인합니다. Python 3.12와 가상환경 도구, Node.js 26.x, npm, Git, Nginx, Docker, 채점 이미지, 인증서는 별도로 준비합니다. 웹 빌드와 서버 설치에 쓸 Python·npm 의존성은 ZIP에 들어 있습니다.
4. 압축을 푼 폴더에서 전용 터미널을 엽니다. 일반 사용자로 다음 명령을 한 줄씩 실행하세요. 첫 명령에 오류가 있으면 두 번째 명령을 실행하지 마세요.

```sh
python3.12 -ISB prepare.py --output ../class-kit
. ../class-kit/offline.sh
```

5. 같은 터미널에서 `../class-kit/Autograde-Institution-Python/START-HERE.md`의 **신규 설치** 절차를 따릅니다. 준비용 폴더와 실제 설치 경로를 구분합니다. 기존 자료를 지우거나 학교망 설정을 바꿀 필요가 없습니다.
6. 서비스 시작 전에 처음 압축을 푼 폴더로 돌아와 파일을 대조합니다. 아래 경로는 설치 설정의 `install_dir`로 바꾸세요.

```sh
python3.12 -ISB prepare.py --inspect /srv/autograde-test
```

| 결과 | 다음 조치 |
| --- | --- |
| 종료값 0, `ok`가 참 | 파일이 대조 범위에서 일치합니다. 설치 전용 터미널을 닫고 별도 절차로 기동과 [수업 준비 점검](../testing/operations-backup-safety.md)을 진행합니다. |
| 종료값 1, `ok`가 거짓 | `differences`에서 변경·누락 경로, `unexpected`에서 목록 외 파일 수를 확인합니다. 우선 경로와 판을 확인하고 프로그램 실행을 보류합니다. |
| 종료값 2 | 운영체제·CPU, 파일 손상, 링크, 폴더 접근 권한과 남은 공간을 확인합니다. 새 준비 폴더가 필요하면 기존 폴더를 보존하고 다른 이름을 지정합니다. 두 번째 명령의 경로도 함께 변경합니다. |

![상단 파일 확인과 왼쪽 지문 확인이 함께 표시된 실제 비교 결과](../testing/assets/compact51/picker/verify.png)

## 배포 자료 검토

**배포 검토**에서 검색하면 이번 구성의 근거만 확인할 수 있습니다. 같은 이름이 있는 경우 내장 코드와 별도 패키지를 구분합니다. `review.json`의 `prior_board`는 이전 판 검토 ZIP의 경로입니다. 설치본에 포함한 주요 고지 원문은 `NOTICES.txt`에서 확인합니다. 변경된 자체 서버 프로그램의 지문은 `sha256`, 이전 값은 `previous_sha256`입니다.

[모바일 화면](../testing/assets/compact51/picker/choose-mobile.png) · [설치 안내](../testing/assets/compact51/guide/start-1280.png) · [검토 검색 화면](../testing/assets/compact51/guide/start-320.png) · [구성별 시험 결과와 검토 한계](../testing/portal-compact.md)
