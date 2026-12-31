# 기관에서 설치 파일을 받는 방법

[수령 화면 미리 보기](../testing/assets/receipt55/browser/classroom-1366.png) · [도구에 동봉한 사용법](../../scripts/classroom55/receipt/README.md) · [시험 결과](../testing/receipt-55.md)

**현재 발행 상태** · R10.49.55 기관 내부 시험용입니다. 실제 발행자 서명, 공급자 검토와 수업 운영 승인은 남아 있습니다. 지금은 검증 화면을 살펴보고 내부 시험 절차를 재현할 수 있습니다. 발행자의 정식 서명이 없으면 기관 설치와 갱신을 중단하세요. 별도 서명 흐름을 거치지 않는 개발용 시험과 구분합니다.

## 전산 담당자

### 1. 작업을 고릅니다

기관이 받을 설치·갱신 ZIP은 한 개입니다. **학생 PC가 아닌 서버 장비 기준**으로 선택하세요. 이미 운영 중인 서버를 새 설치 ZIP으로 덮어쓰지 마세요.

| 상황 | 상단 메뉴 | 확인할 ZIP 이름 | 확인 후 |
| --- | --- | --- | --- |
| 새 서버에 Python 채점기까지 필요 | 채점기 포함 설치 | `Autograde-Classroom-R10.49.55-…zip` | [채점기 확인과 서버 설치](classroom-55.md) |
| 기관에 별도 채점 이미지가 있음 | 서버 전용 설치 | `Autograde-Server-R10.49.55-…zip` | [새 장비 설치](server-55.md#2-새-장비에-설치하고-기동) |
| 기관 설치형 .54에서 수업 중 | .54 수업 갱신 | `Autograde-Portal-Update-R10.49.55.zip` | [백업·점검 파일 준비·갱신·복귀](server-55.md#5-54-수업을-55로-갱신) |

표준판은 `standard`, Google 연동판은 `google`입니다. 서버 장비는 Mac Apple Silicon이면 `macos-arm64`, Ubuntu 24.04에서는 `uname -m`이 `x86_64`이면 `ubuntu-amd64`, `aarch64`이면 `ubuntu-arm64`를 선택합니다. .54 갱신은 기존 설치판과 장비를 유지합니다. Git 서버는 [기존 서버 갱신 안내](first-portal-class.md#전산-담당자)를 따릅니다.

### 2. 설치 파일을 열기 전에 발행자를 확인합니다

1. 기관에서 신뢰하는 별도 연락 경로로 **수령 도구 ZIP의 SHA-256**, 발행자 공개키의 **SHA256 지문**과 해당 키의 현재 사용 여부를 확인하세요. 파일에 적힌 지문 하나만으로 발행자를 판단하지 마세요.
2. `Autograde-Receipt-R10.49.55.zip`의 SHA-256을 확인합니다. Mac은 `shasum -a 256 파일명`, Ubuntu는 `sha256sum 파일명`을 사용합니다. 값이 다르면 열지 마세요. 일치하면 수령 도구를 독립된 빈 폴더에 풀고 **VERIFY.html**을 Chrome에서 엽니다.
3. 상단 작업을 고릅니다. 새 설치라면 왼쪽에서 장비와 설치판을 고릅니다. .54 갱신에는 장비와 설치판을 입력하지 않습니다.
4. **파일 함께 선택**을 눌러 발행자가 전달한 폴더의 `delivery.json`, `delivery.json.sig`, `publisher.pub` 세 파일을 선택합니다. 그다음 `artifacts` 안의 ZIP 한 개를 선택합니다. 이미 같은 위치에 있는 네 파일은 함께 선택할 수 있습니다. 수령 도구의 대조용 목록을 대신 선택하지 마세요.
5. 별도로 받은 공개키 지문 전체를 붙여 넣고 **서명과 ZIP 확인**을 누릅니다. [성공 화면](../testing/assets/receipt55/browser/verified-1366.png)의 파일 이름이 요청한 설치판과 같은지 대조합니다. 검사한 파일을 바꾸거나 다시 받으면 재확인합니다.

**입력 오류가 있으면** 문제가 된 파일을 다시 고릅니다. 작업·장비·설치판 변경과 묶음 재선택은 기존 파일과 지문을 비웁니다. [ZIP 내용 불일치](../testing/assets/receipt55/browser/damaged-archive-1366.png)는 원본을 다시 받아야 합니다. 발행자 공개키 지문이 다르면 진행을 멈추고 발행 담당자와 별도로 확인하세요. [좁은 화면과 어두운 테마](../testing/assets/receipt55/browser/server-dark-320.png)에서도 같은 상단 메뉴를 사용합니다.

### 3. 필요한 경우 확인한 사본을 보관합니다

터미널에서 검사하면 원본을 그대로 두고 새 폴더에 사본과 기록을 만들 수 있습니다. 개인키나 비밀번호는 필요하지 않습니다. 수령 도구를 푼 위치에서 [터미널 사용법](../../scripts/classroom55/receipt/README.md)을 따릅니다. 성공하면 `verified/artifacts/`의 ZIP을 사용하고 `receipt.json`은 내부 확인 기록으로 보관합니다. 기록은 서명되지 않습니다.

**학생에게 전달할 자료**는 수령 도구나 설치 ZIP에 들어 있는 전체 폴더가 아닙니다. 설치 후 [학생 안내](first-portal-class.md#교수자)에서 별도 저장한 학생용 파일과 필요한 접속 정보만 전달하세요.

## 발행·배포 담당자

### 1. 서명 범위를 선택합니다

판매·실수업 승인과는 별개로 발행 담당자가 내부 평가용 서명을 결정합니다. 아래 두 목록은 범위가 다릅니다. 서명 도구, 개인키와 기관의 승인 기록은 이 저장소와 배포 폴더 밖에서 관리합니다.

| 배포 내용 | 서명할 원문 | 검토 범위 |
| --- | --- | --- |
| 채점기 포함 설치 6종 | `manifests/classroom/delivery.json` | [서버·채점기 대조 기록](../testing/classroom-55.md) 및 추가 구성물의 고지·재배포 검토 |
| 서버 전용 6종과 .54 갱신 1종 | `manifests/server/delivery.json` | [기존 서버 수령 목록](../../scripts/portal_intake/delivery55.json)과 바이트가 같습니다. [원본 검토 43건](server-sources-55.md)을 확인합니다. |

기관은 이 중 필요한 ZIP 하나만 받습니다. 발행자 서명은 **선택한 목록 전체**에 적용됩니다. 예를 들어 통합판을 전달하려면 해당 목록의 6종을 모두 확인하고 승인해야 합니다. 두 목록을 합치거나 다른 목록의 서명을 사용하지 마세요.

### 2. 대조해 둔 원본으로 검증 도구를 만듭니다

배포 담당자의 Mac 또는 Ubuntu에서 저장소 루트를 열고 실행합니다. `../output`에 같은 판의 Classroom, Server, Portal-Update, Intake 원본이 필요합니다. 이미 완성한 수령 도구를 재검사할 때는 생성 명령을 건너뛰고 `--check` 명령을 사용하세요.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
tool="$media/Autograde-Receipt-R10.49.55"
python3.12 -ISB scripts/build_classroom55_receipt.py prepare --media "$media" --output "$tool"
python3.12 -ISB scripts/build_classroom55_receipt.py prepare --media "$media" --output "$tool" --check
```

원본 ZIP의 크기·전체 및 구간별 지문, 대조 목록과 도구를 확인합니다. 검증 도구 안의 보조 파일은 목록 두 개의 서명 범위 밖에 있습니다. 기관에 수령 도구의 지문을 독립 경로로 제공하세요. 기존 `Autograde-Intake-R10.49.55.zip`은 서버 전용 설치와 갱신만 처리합니다. 매뉴얼과 CLI 명령 선택지가 다르므로 두 도구는 각각 다른 폴더에 풉니다.

### 3. 승인된 서명으로 ZIP 하나를 준비합니다

승인된 외부 서명 절차에서 선택한 목록 **원문 그대로**를 서명합니다. 이번 기관 평가용 프로필은 OpenSSH SSHSIG, Ed25519, 네임스페이스 `autograde-evaluation-v1@simultech-kr`, 해시 `sha512`입니다. 파일 재저장, 줄바꿈 변환이나 JSON 재정렬을 하지 마세요. 개인키는 이 단계의 입력이 아닙니다.

서명과 공개키를 받은 뒤 아래 예시의 절대 경로와 지문을 실제 값으로 바꾸세요. 위 셸에서 계속 실행합니다. 출력은 원본과 분리된 새 폴더여야 합니다.

```bash
proof="/absolute/approved-classroom"
fingerprint='SHA256:별도경로에서승인한지문'
python3.12 -ISB scripts/build_classroom55_receipt.py stage \
  --media "$media" --classroom standard ubuntu-amd64 \
  --signature "$proof/delivery.json.sig" --public-key "$proof/publisher.pub" \
  --fingerprint "$fingerprint" --output "/absolute/new-transfer"
```

서버 전용은 `--server standard ubuntu-amd64`, 기존 수업 갱신은 `--update`로 바꾸고 위 표의 서버용 서명을 사용합니다. 서명이 없거나 대상이 다르면 전달 폴더를 만들지 않습니다. `signature_verified`와 실제 `artifact`를 확인하세요. 정상 수령을 위해 새 폴더에 다른 파일을 추가하지 마세요. 목록, 서명, 공개키, ZIP 한 개와 별도로 도구·지문을 전달합니다.

[시험 결과와 재현 명령](../testing/receipt-55.md) · [배포 전 확인할 일](commercial-readiness.md)
