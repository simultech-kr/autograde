# Ubuntu 첫 수업판 인수와 서명 확인

> **운영 이력판 `3405e7cc80d5`을 받으셨나요?** [이 판의 설치 도우미](history-desk.md)에서 시작하세요. 아래 안내는 이전 첫 수업판의 파일과 기록을 확인할 때 사용합니다.

**전산 담당자용 · `7b9bba1fb0d4`** · [장비 준비와 파일 선택](../testing/assets/seat155/installation.png) · [현장 점검 화면](../testing/assets/seat155/acceptance.png) · [설치와 모의 수업](first-class-ubuntu.md) · [비상 복구](first-class-recovery.md) · [인수 도구 시험](../testing/first-class-intake.md)

이 판은 별도 Ubuntu 24.04 서버에서 모의 수업을 검토할 때 사용합니다. **서명 없는 내부 검토판으로는 기관 수령 단계에서 설치 파일을 준비할 수 없습니다.** 서버가 없어도 안내 도구와 인수 절차를 먼저 확인할 수 있습니다. 운영 개시와 실제 학생 자료 사용은 기관의 별도 판단이 필요합니다.

## 1. 안내 도구 확인

공급사에서 `Autograde-Ubuntu-Intake-7b9bba1fb0d4` 폴더를 받습니다. 이 폴더는 서명 검증, 서버 점검과 복구 준비에 사용합니다. 서버 ZIP은 따로 받습니다.

기관의 계약 담당자나 사전에 확인한 연락 경로를 통해 다음 값을 받으세요.

- 안내 도구의 `SHA256SUMS` 파일에 대한 SHA-256
- `recovery/SHA256SUMS` 파일에 대한 SHA-256
- 발행자 공개키 지문 `SHA256:…`

안내 도구 폴더에서 앞의 두 값부터 확인합니다. 손에 든 파일로 계산한 값을 별도 확인 값으로 대체하지 마세요.

```bash
sha256sum SHA256SUMS recovery/SHA256SUMS
```

두 지문이 모두 일치할 때만 다음을 실행하세요. 모든 항목에 `OK`가 표시되면 이 폴더의 `START.html`을 엽니다. 설치 명령과 도구는 설치 전용 일반 계정으로 실행합니다.

```bash
sha256sum --strict -c SHA256SUMS
```

상단 **장비 준비 → 파일 수령 → 복구 준비 → 현장 점검**에서 필요한 단계로 이동하세요. 두 화면을 오갈 때 CPU와 로그인 방식만 유지합니다. **명령 복사**가 허용되지 않으면 선택된 명령을 Ctrl+C 또는 ⌘C로 복사합니다.

## 2. 어떤 파일을 받아야 하나요?

대상 서버에서 안내 도구 폴더로 이동해 다음 두 명령을 실행합니다. 안내 **01 서버 환경 확인**과 점검 결과의 필수 항목을 확인합니다.

```bash
dpkg --print-architecture
python3.12 -ISB ubuntu_course_preflight.py
```

**복구 준비 · systemd와 시스템 D-Bus**가 통과해야 합니다. 원본과 교체 서버 모두 설치 계정에서 서비스 중지 상태를 조회할 수 있어야 복구 자료를 검증할 수 있습니다. 시작 프로세스가 systemd여도 시스템 D-Bus 연결이 없으면 이 절차가 중단됩니다.

조회가 실패하면 설치를 보류하고 전산 담당자와 `/run/dbus/system_bus_socket`의 상태, `/usr/bin/systemctl` 설치, 설치 계정의 조회 권한을 확인합니다. 점검은 일반 계정에서 `systemctl show`로 비어 있어야 하는 `autograde-intake-probe.service`의 상태를 확인합니다. 모의 서비스를 등록하거나 시작할 필요가 없습니다. 응답이 없으면 20초 안에 조회를 중단합니다. 담당자가 문제를 해결하면 같은 계정으로 다시 점검하세요.

**복구 준비 · 서버 식별 정보**도 두 장비에서 각각 확인합니다. 복구 도구는 원본과 교체 장비를 구별하기 위해 설치 계정으로 `/etc/machine-id`를 읽습니다. 점검은 일반 파일의 읽기 권한과 형식(숫자와 소문자 a~f로 된 32자리, 전체가 0인 값 제외)을 확인합니다. 파일 내용과 그 지문은 화면과 JSON에 기록하지 않습니다.

이 항목이 실패하면 설치를 보류하고 해당 서버의 전산 담당자에게 파일 형식과 조회 권한 확인을 요청하세요. 식별값을 지원 요청에 첨부하거나 원본 장비의 파일을 교체 장비에 복사하지 마세요. 두 장비의 식별 정보가 실제로 다른지는 복원 연습에서 검증합니다.

**02 받을 파일 선택**에서 서버 CPU와 로그인 방식을 선택합니다. 신청한 값이 맞는지 확인하세요. AMD64 표준판에서 받을 세 파일은 아래와 같습니다.

| 파일 | 용도 |
| --- | --- |
| `Autograde-Classroom-7b9bba1fb0d4-standard-amd64.zip` | 이 서버용 설치 파일 한 개 |
| `delivery.json.sig` | 배포 목록의 서명 |
| `publisher.pub` | 발행자 공개키 |

세 파일만 새 비공개 수령 폴더에 넣으세요. 안내 도구 폴더, 설치 경로, 수령 폴더, 준비 폴더를 분리합니다. 이전 판의 보조 도구나 추가 ZIP은 필요 없습니다. 기관의 원본 확인 전에는 서버 ZIP을 풀지 마세요.

**02**에서 선택한 조합에 맞춰 안내 도구가 Bash 명령을 표시합니다. 해당 명령을 안내 도구 폴더에서 실행합니다. 경로는 링크가 없는 절대 경로로 입력합니다.

1. `Classroom.pyz check`가 신청한 판, CPU, ZIP 내용, 배포 목록 서명과 공개키 지문을 확인합니다. `--expect`는 화면에서 고른 `standard-amd64`, `google-amd64`, `standard-arm64`, `google-arm64` 중 하나입니다.
2. `ubuntu_course_preflight.py --archive`가 대상 서버의 실제 CPU와 ZIP을 비교합니다. 필요한 도구, 로컬 Docker, 내부 포트와 여유 공간을 확인합니다.
3. `Classroom.pyz prepare`가 다시 검증한 뒤 새 준비 폴더에 설치 파일과 안내서를 만듭니다. 기존 폴더를 덮어쓰지 않습니다.

서명만 확인하려면 `VERIFY.html`이나 **설치 파일을 풀지 않고 서명만 확인하기**에서 `Verify.pyz`를 사용할 수 있습니다. 이 결과만으로 장비 점검이나 기관 설치 승인이 완료되지는 않습니다.

## 3. 설치와 인수 점검

새 준비 폴더로 이동해 `sha256sum --strict -c SHA256SUMS`를 실행합니다. 다섯 항목이 모두 일치하면 **준비 폴더의 START.html → 서버 설치**를 따릅니다. [첫 관리자 상태와 수업 시작](first-class-ubuntu.md)에서 `setup-status` 결과를 확인하세요. 원본을 잃어버린 교체 서버에서는 [비상 복구 절차](first-class-recovery.md)를 먼저 따릅니다.

설치 후 **안내 도구 폴더의 START.html → 03 설치와 수업 점검**으로 돌아옵니다.

1. 표시된 `Classroom.pyz installed` 명령을 실행합니다. 수령한 세 파일을 그대로 보존해야 합니다. 마지막 줄에 출력된 `installed.json` 경로를 확인합니다.
2. **인수 점검표 열기**를 선택합니다. 선택한 CPU와 설치판이 주문 정보와 같은지 확인합니다. 다른 기기에서 `handover.html`을 직접 열었다면 두 항목을 다시 고릅니다.
3. 별도로 확인한 **발행자 공개키 지문**을 입력하고 `installed.json`을 선택합니다. 지문이나 설치판을 바꾸면 대조 결과를 다시 확인해야 합니다. 이 기록은 서명된 승인서가 아닙니다. 웹 화면, 채점기와 실제 가동 상태는 별도 점검 대상입니다.
4. 교수자는 모의 학생 두 명으로 첫 제출과 재제출을 시험합니다. 첫 학생의 최신 60점과 이전 최고 100점, 두 번째 학생의 미제출과 개인별 접근 권한을 확인합니다. 공용 PC에서 좌석 교대도 확인합니다. Google 연동판이라면 승인된 외부 시험 계정으로 로그인과 Classroom 권한을 확인합니다.
5. **원본이 정상일 때** [비상 복구 절차 1단계](first-class-recovery.md)에 따라 같은 세대의 `archive.tar.gz`, `source.json`, `closure.json`, `reserve.json`을 분리된 암호화 저장소에 보관합니다. 담당자와 지문, 백업 번호는 별도 대장에 기록하고 교체 장비에서 복구를 연습합니다. 수업 삭제나 권한 변경이 있으면 복구 세트와 대장을 갱신합니다.

### 확인이 중단됐을 때

| 증상 | 처리 |
| --- | --- |
| ZIP만 있거나 서명·지문이 맞지 않음 | 설치를 중단하고 발행자에게 같은 판의 세 파일과 별도 경로의 공개키 지문을 요청합니다. |
| CPU 불일치 | `dpkg --print-architecture`를 설치 대상 서버에서 다시 실행합니다. 파일명 변경으로 해결하지 마세요. |
| 웹 빌드 중단 또는 `SIGSEGV` | 설정과 설치 폴더를 유지합니다. 설치 계정, CPU, Node.js·npm 버전과 신호 이름만 기록하세요. 확인한 ZIP 안의 `START.html`에서 **01 → 임시 폴더에서 먼저 빌드해 보기**를 실행합니다. 같은 오류가 반복되면 서버를 공개하지 말고 공급사 점검을 요청합니다. |
| 설치 경로에 파일이 있음 | 기존 설치와 자료를 보존합니다. 신규 설치, 이전, 복원 중 어느 절차가 필요한지 확인합니다. |
| `installed.json`이 거부됨 | 신청한 판·CPU와 지문, 기록을 생성한 설치 경로를 확인합니다. 원본 ZIP이 있는 상태에서 `installed`로 다시 대조합니다. |
| 원본이 없고 최신 파기 이력이나 외부 대장이 없음 | 복원을 보류하고 독립 보관한 기록을 확인하세요. 백업만으로 최신 상태를 증명할 수 없습니다. |

## 공급사에서 안내 도구 준비

저장소 루트에서 실행합니다. 기존 검증 도구 폴더와 복구 도구 폴더를 사용하며 서버 ZIP을 조립하거나 발행하지 않습니다. 새 경로에 한 번만 생성합니다.

```bash
set -eu
umask 077
media=$(cd ../output && pwd -P)
desk="$media/Autograde-Ubuntu-Intake-7b9bba1fb0d4"
python3.12 -ISB scripts/build_first_class_intake.py --media "$media" --output "$desk"
```

기존 폴더 대조에는 아래 명령만 실행합니다. 두 명령의 `sha256sums`, `recovery_sha256sums`를 독립 대장에 기록합니다. `orders_created=0`, `production_approved=false`가 정상입니다.

```bash
set -eu
media=$(cd ../output && pwd -P)
python3.12 -ISB scripts/build_first_class_intake.py --media "$media" \
  --verify "$media/Autograde-Ubuntu-Intake-7b9bba1fb0d4"
```

공급사가 승인한 목록 서명과 공개키가 준비되면 `scripts/build_publication_handoff.py issue --release 7b9bba1fb0d4`로 요청받은 조합만 발행합니다. `pack`은 내부 검토용입니다. 고객 장비에 서명용 개인키를 전달하지 마세요.
