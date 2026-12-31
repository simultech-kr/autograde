# R10.49.48 운영자 ZIP의 발행자 확인

기관 전산 담당자가 모의 수업용 운영자 ZIP을 풀기 전에 사용합니다. 검증 도구에는 발행자 서명이나 공개키가 들어 있지 않습니다. **발행자가 서명을 제공하지 않았거나 별도 경로로 지문을 확인할 수 없다면 서명 검증을 진행할 수 없습니다.** 파일과 함께 받은 검증값만으로 발행자를 판단하지 마세요.

## 먼저 준비할 자료

| 자료 | 받을 곳 |
| --- | --- |
| 검증 도구 `Autograde-Portal-Verify-R10.49.48.zip` | 기관이 신뢰하는 경로에서 받습니다. 도구 자체를 열기 전에 그 경로에서 승인한 SHA-256과 대조합니다. |
| 발행자 공개키 지문 | 기관이 따로 확인한 `SHA256:`으로 시작하는 값입니다. 전달 폴더 안의 키에서 직접 계산한 값으로 대체하지 마세요. |
| `artifacts/Autograde-Portal-R10.49.48-Operator.zip`, `delivery.json`, `delivery.json.sig`, `publisher.pub` | 서명 검증을 마친 발행자가 전달합니다. 두 검증 도구는 자체 목록을 사용하므로 받은 목록으로 바꾸지 마세요. |

## 전산 담당자가 확인하는 방법

검증 도구 ZIP만 새 폴더에 풉니다. 운영자 ZIP은 그대로 둡니다. 다음 두 방법 중 하나를 사용하세요.

**브라우저**에서 검증 도구의 `VERIFY.html`을 엽니다. 최신 Chrome에서 운영자 ZIP과 `delivery.json.sig`를 선택하고 별도로 확인한 지문을 입력한 뒤 **서명과 파일 확인**을 누릅니다. 공개키는 서명 안에서 읽습니다. 검사한 파일과 지문은 서버로 보내지 않습니다.

**터미널**에서는 Python 3.12와 OpenSSH 서명 검증을 지원하는 Ubuntu 또는 macOS를 사용합니다. 검증 도구를 푼 폴더에서 Bash로 다음 명령을 실행하세요. 전달 폴더는 링크를 거치지 않는 실제 절대 경로를 입력합니다.

```bash
read -r -p '전달 폴더 절대 경로 > ' received
read -r -p '별도로 확인한 발행자 공개키 지문 > ' fingerprint
python3.12 -ISB Autograde-Verify.pyz --audience institution \
  --artifact "$received/artifacts/Autograde-Portal-R10.49.48-Operator.zip" \
  --signature "$received/delivery.json.sig" --public-key "$received/publisher.pub" \
  --fingerprint "$fingerprint"
```

서명과 파일이 모두 일치해야 합니다. 실패하면 운영자 ZIP을 열지 말고 발행자에게 원본과 서명, 지문을 다시 확인하세요. 성공하면 바깥 ZIP만 새 폴더에 풀고 `Autograde-Portal-R10.49.48/index.html`을 엽니다. 설치·갱신 ZIP에 답안과 비공개 채점 자료가 있으므로 학생에게는 수강 링크만 전달하세요.

오프라인 검증은 키의 철회 여부와 최신판 여부를 조회하지 않습니다. 기관의 신뢰 목록에서 사용 가능한 키인지 별도로 확인하세요. 서명이 일치해도 실수업 운영·판매·재배포 권한이 승인되지는 않습니다. 모의 계정과 시험 자료만 사용하세요.

## 발행 담당자가 준비하는 방법

기존 운영자 ZIP과 검증 도구는 따로 보관합니다. 아래 명령은 신뢰할 수 있는 개발 저장소 루트에서 새 출력 폴더를 사용합니다. `files`는 운영자 ZIP이 있는 실제 경로입니다. 검증 도구가 이미 있다면 첫 번째 `prepare` 명령은 생략하고 `--check`로 대조합니다.

```bash
set -eu
umask 077
files="$(cd ../output && pwd -P)"
tools="$files/Autograde-Portal-Verify-R10.49.48"
python3.12 -ISB scripts/build_portal_receiving.py prepare --folder "$files" --output "$tools"
python3.12 -ISB scripts/build_portal_receiving.py prepare --folder "$files" --output "$tools" --check
```

발행 담당자는 `delivery.json`에 전산 담당자용 파일 하나만 있는지, 기관의 검토 기록과 아래 두 값이 일치하는지 대조합니다.

| 검토한 원본 | SHA-256 |
| --- | --- |
| 운영자 ZIP 41,490,536바이트 | `fd97d4e7f2dd617889585a7089e9a28f49c371173a8f731c33804ce22adcf869` |
| `delivery.json` | `40099803c286498301bd5b13aeb180b75948f5b9be6320c73aa7467d392ca1c3` |

**승인받은 서명 담당자만** 검증 도구의 `delivery.json`을 별도의 서명 환경으로 가져가 원본 바이트에 서명합니다. 기관 평가 전용 Ed25519 개인키를 사용합니다. 개인키를 개발 저장소나 학교, 검증 도구에 보내지 마세요.

```bash
read -r -p '서명 환경의 승인된 키 경로 > ' signing_key
ssh-keygen -Y sign -f "$signing_key" -n autograde-evaluation-v1@simultech-kr \
  -O hashalg=sha512 delivery.json
```

발행 담당자는 서명 담당자에게서 `delivery.json.sig`와 공개키 `publisher.pub`를 받아 다음 절차로 검증한 뒤 새 전달 폴더를 만듭니다. 개인키는 필요하지 않습니다.

```bash
read -r -p '서명과 공개키를 받은 폴더 절대 경로 > ' proof
read -r -p '사전에 등록한 공개키 지문 > ' fingerprint
python3.12 -ISB scripts/build_portal_receiving.py stage --folder "$files" \
  --output "$files/Autograde-Portal-Delivery-R10.49.48" \
  --signature "$proof/delivery.json.sig" --public-key "$proof/publisher.pub" \
  --fingerprint "$fingerprint"
```

`signature_verified`가 `true`인 경우에만 전달 폴더를 사용합니다. 검증 도구와 그 검증값, 발행자 공개키 지문은 전달 폴더와 별개의 신뢰 경로로 안내하세요. `production_approved`는 항상 `false`입니다.
