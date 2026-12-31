# Autograde 설치 파일 수령 확인

기관 전산 담당자용 · R10.49.55 내부 평가판

**먼저 확인하세요.** 독립 경로로 확인한 수령 도구 ZIP의 SHA-256과 발행자의 Ed25519 공개키 지문이 필요합니다. 발행자가 이 키를 계속 사용하는지도 확인하세요. 검사 도구가 배포 자료와 한 경로로만 왔거나, 서명이 없거나, 지문을 대조할 수 없으면 설치를 중단하세요. 개인키와 비밀번호는 사용하지 않습니다.

## 1. 전달받은 폴더를 확인합니다

- **수령 도구**는 `Autograde-Receipt-R10.49.55.zip`입니다. Ubuntu에서는 `sha256sum 파일명`, Mac에서는 `shasum -a 256 파일명`으로 지문을 대조한 뒤 빈 폴더에 풉니다.
- **발행자가 별도로 전달한 폴더**는 아래 구조여야 합니다. 설치·갱신 ZIP은 검사 후에 풉니다. 도구에 포함된 `manifests`의 목록은 대조용입니다. 발행자에게서 받은 목록과 구분하세요.

```text
받은 폴더/
├── delivery.json
├── delivery.json.sig
├── publisher.pub
└── artifacts/
    └── 설치 또는 갱신 ZIP 한 개
```

## 2. VERIFY.html을 Chrome에서 엽니다

| 하려는 일 | 상단 메뉴 | 파일명 시작 |
| --- | --- | --- |
| 새 서버에 Python 채점기도 설치 | 채점기 포함 설치 | Autograde-Classroom- |
| 기관에서 별도 채점 이미지를 준비함 | 서버 전용 설치 | Autograde-Server- |
| .54 서버의 기존 수업 유지 | .54 수업 갱신 | Autograde-Portal-Update- |

1. 상단 메뉴에서 작업을 선택합니다. 신규 설치라면 **서버 장비**와 **설치판**을 선택하고 파일 이름을 대조하세요. 갱신은 기존 설치판을 유지합니다.
2. **파일 함께 선택**에서 받은 폴더의 목록·서명·공개키 세 파일을 선택합니다. 이어서 `artifacts`에서 ZIP을 선택합니다. 파일을 한 개씩 지정해도 됩니다.
3. 다른 경로로 확인한 `SHA256:`으로 시작하는 발행자 공개키 지문 전체를 붙여넣고 **서명과 ZIP 확인**을 누릅니다.
4. **목록·서명·공개키 지문·ZIP이 일치합니다**와 내가 받은 ZIP 이름을 확인합니다. 파일을 이동·변경하거나 다시 받으면 재검사하세요. 보관용 사본이 필요하면 아래 터미널 방식으로 진행합니다.

오류가 있으면 해당 파일과 설치 대상부터 확인하세요. 파일 이름을 임의로 바꾸거나 다른 판의 서명을 가져오지 마세요. 목록이 달라도 서명 파일 이름은 같습니다. 같은 배포 폴더의 자료를 사용하세요. 브라우저가 서명 검증을 지원하지 않으면 다음 방법을 사용합니다.

## 3. 터미널에서 검사하거나 사본을 저장합니다

macOS 또는 Ubuntu의 일반 계정에서 Python 3.12와 OpenSSH의 `/usr/bin/ssh-keygen`이 필요합니다. 수령 도구를 푼 폴더에서 실행하세요. 아래 예시는 Ubuntu 24.04 x86-64 표준판에 Python 채점기를 함께 설치하는 경우입니다. 경로와 지문을 실제 값으로 바꾸세요.

```bash
received="/absolute/received"
fingerprint='SHA256:별도경로에서확인한공개키지문'
python3.12 -ISB Autograde-Receive.pyz --classroom standard ubuntu-amd64 \
  --received "$received" --fingerprint "$fingerprint" --check
```

- 채점기 포함 설치는 `--classroom 설치판 장비`, 서버 전용 설치는 `--server 설치판 장비`, .54 갱신은 `--update` 하나만 사용합니다.
- 설치판은 `standard` 또는 `google`, 장비는 `ubuntu-amd64`, `ubuntu-arm64`, `macos-arm64` 중에서 고릅니다.
- 원본 밖에 사본을 보관하려면 `--check` 자리에 `--output /absolute/new-folder`를 사용합니다. 상위 폴더는 있어야 하고 새 폴더는 없어야 합니다. 검사한 ZIP은 `verified/artifacts/`에 있습니다. `receipt.json`은 기관에서 만든 확인 기록입니다. 서명된 증빙으로 쓰지 마세요.

## 4. 확인한 ZIP으로 진행합니다

- **채점기 포함 설치**는 최상위 `START.html`에서 장비 준비를 시작합니다. 발행자가 별도로 제공한 ZIP의 SHA-256도 대조하세요. 안쪽 `server/`의 설치 ZIP은 풀지 않습니다.
- **서버 전용 설치**는 `START.html`에서 장비·설치판과 승인한 채점 이미지 주소를 확인합니다.
- **기존 수업 갱신**은 원본 서버의 설정, 데이터, 운영 도구와 .54 내부 ZIP을 백업하고 복원 연습을 마친 뒤 진행합니다. **갱신 ZIP의 START.html**을 따르세요. 다음 명령은 갱신 후 점검할 .55 내부 ZIP만 새 폴더에 만듭니다. 기존 .54 내부 ZIP과 이름이 같습니다. 원본을 보존하세요.

```bash
python3.12 -ISB Autograde-Rebuild.pyz \
  --previous /absolute/old/Autograde-Compact-standard-ubuntu-amd64.zip \
  --update /absolute/received/artifacts/Autograde-Portal-Update-R10.49.55.zip \
  --output /absolute/new-inspection
```

갱신 성공 후 동봉한 `Autograde-Server-Operations-R10.49.55.zip`을 별도 폴더에 풀고 `OPERATE.html`을 확인하세요. 복귀 시 .54 운영 도구와 원래의 내부 ZIP을 사용합니다.

**범위** · 이 도구는 선택한 설치·갱신 ZIP 하나와 해당 목록의 서명을 대조합니다. 검사 도구, 재구성·운영 보조 도구와 고지 자료는 별도 경로에서 대조한 수령 도구 ZIP에 포함됩니다. 두 목록에는 이 검증 도구가 포함되지 않습니다. 실수업 사용과 재배포는 별도 승인 대상입니다. 설치 자료에는 정답과 비공개 평가 자료가 있으므로 학생과 공유하지 마세요.
