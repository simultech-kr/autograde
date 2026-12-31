# 기관 평가 자료 수령과 현장 인계 · R10.49.50

학교 전산 담당자는 **파일을 열기 전**에 전체 자료를 확인하고, 교수자는 **두 좌석을 점검하기 전**에 이번 모의 수업 결과를 선택합니다. 두 화면 상단의 **배포 파일 확인**과 **실습실 점검**은 항상 같은 위치에 있습니다.

[실습실 운영 순서](portal-field-50.md) · [설치와 갱신](portal-ux-release.md) · [검증 시험과 한계](../testing/portal-institution-50.md)

> **내부 평가 단계**입니다. 현재 원본 7개와 독립 검증 도구를 준비했습니다. 시험은 폐기한 임시 키로 진행했습니다. 기관에 전달할 때는 발행 주체의 서명과 재배포 검토가 필요합니다. 실제 학생이나 운영 서버에 적용하지 마세요.

## 전산 담당자

| 받은 자료 | 사용할 도구 |
| --- | --- |
| ZIP 5개, START.html, SHA256SUMS가 들어 있는 전체 폴더와 서명 | 별도 경로로 확인한 **Autograde-Institution-Verify-R10.49.50.zip** |
| 운영자 ZIP 한 개와 그 파일 목록의 서명 | **Autograde-Portal-Verify-R10.49.50.zip** 안의 VERIFY.html |
| 서명 없는 사내 원본 | 개발팀 내부 재현용입니다. 발행자 신원이나 기관 전달을 확인한 것으로 처리하지 않습니다. |

### 수령 전에

1. 기관의 신뢰할 수 있는 경로에서 검증 도구 ZIP의 지문과 현재 허용된 발행자 지문을 확인합니다. 둘은 서로 다른 값입니다. 키 철회와 허용 판본은 담당 부서에 확인합니다.
2. 검증 도구만 새 폴더에 풉니다. **검증 도구 안의 VERIFY.html**을 열고 전달 폴더의 `artifacts/`에 있는 파일 7개를 한 번에 선택합니다. 그 폴더 바로 위에 있는 `delivery.json.sig`와 별도 확인한 `SHA256:` 공개키 지문을 사용합니다.
3. 브라우저는 선택한 7개만 확인합니다. 외부 저장 장치에서 받았거나 기관용 사본을 만들 때는 [터미널 확인과 새 폴더에 보관](../../scripts/institution_receiving/README.md)을 따릅니다. 터미널은 함께 받은 원본 목록, 공개키, 서명, 추가 파일과 링크도 확인합니다. 기기에 설치할 프로그램을 자동 실행하지 않습니다.
4. 보관한 사본의 `artifacts/START.html`에서 **02 설치·갱신** 또는 **03 실습실 점검**으로 이동합니다. 첫 화면 01은 운영자 ZIP만 받은 경우에 사용합니다. 두 도구는 서로 다른 목록을 확인하므로 서명을 교차 사용할 수 없습니다.

[파일 확인 예시](../testing/assets/institution50/pass.png) · [변경 파일이 있는 경우](../testing/assets/institution50/changed.png)

### 교수자와 같은 시험 회차를 확인할 때

1. [실습실 모의 수업](portal-field-50.md)을 진행합니다. 각 회차의 출력 폴더를 구분하고, 이번 장비에서 저장한 원본 `report.json`을 선택합니다. ZIP의 예시와 다른 장비의 측정을 섞지 마세요.
2. 독립 도구의 **실습실 점검**에서 **원본 열기**를 선택합니다. 판, CPU, 작업자 수, 측정 시작 시각과 두 번의 최장 점수 조회 시간을 대조합니다. 한 번이라도 30초를 넘으면 장비와 부하를 점검하고 다시 측정합니다.
3. 장비와 시험 분반, 두 좌석을 확인한 뒤 [실제 점검표 순서](portal-field-50.md#4-두-좌석에서-수업-흐름-확인)에 따라 진행합니다. **남은 항목**으로 문제가 있는 항목부터 찾아 조치합니다. 다른 학생의 계정이나 코드가 노출되면 실습을 중지합니다.
4. **점검표 저장**을 누르고 내려받은 `Autograde-Visit-…json`이 있는지 확인합니다. 미확인·문제 발견 상태도 저장할 수 있습니다. 인계할 때에는 측정 원본과 함께 회차별로 보호된 폴더에 보관합니다. 발행자 확인 기록 `receipt.json`은 파일 확인용으로 따로 보관합니다.
5. 인계받은 담당자는 같은 `report.json`을 먼저 열고 **점검표 열기**를 누릅니다. 판과 작업자 수가 같아도 다른 회차의 측정 원본은 연결할 수 없습니다. 장비와 좌석을 다시 확인합니다. 브라우저에서 저장을 취소했다면 다시 다운로드하세요.

![측정별 좌석 점검과 문제 항목으로 이동하는 화면](../testing/assets/institution50/visit-1366.png)

기존 실습실 ZIP에서 받은 `Autograde-Field-…json`에는 측정 지문이 없습니다. 해당 ZIP의 `START.html`에서 참고하고 이번 회차에서 각 항목을 다시 확인합니다. 기존 파일의 이름을 바꿔서 가져올 수 없습니다.

**확인 범위**는 기록의 일치 여부입니다. 새 점검표에도 전자서명이나 장비 식별자가 없습니다. 담당자 확인, 장비가 동일하다는 사실, 키 유효성, 실제 운영 승인 여부는 기관이 관리합니다. 완료된 점검표로 실수업을 자동으로 시작하지 않습니다.

## 발행 담당자

검토한 저장소 루트에서 다음 명령으로 재현합니다. 원본과 별개인 검증 도구는 이미 있으면 `prepare` 중 `--check` 명령만 실행하세요. 단계별 출력에 개인키·학생 데이터·운영 설정을 넣지 않습니다.

```bash
set -eu
umask 077
files="$(cd ../output && pwd -P)"
original="$files/Autograde-Institution-R10.49.50"
tools="$files/Autograde-Institution-Verify-R10.49.50"
python3.12 -ISB scripts/build_portal_ux_handoff.py --check "$original"
python3.12 -ISB scripts/build_institution_receiving.py prepare --folder "$original" --output "$tools"
python3.12 -ISB scripts/build_institution_receiving.py prepare --folder "$original" --output "$tools" --check
```

| 검토한 파일 | SHA-256 |
| --- | --- |
| 독립 도구 Autograde-Institution-Verify-R10.49.50.zip | `d7e9e88d2b336166fd7da34525b4d0e206beb95e088ae170b0ee86a6d1342eb2` |
| 전체 서명 대상 delivery.json | `f9e671f5cacee5bd5f2abcf774f8d330aabca5710e605e708859b5798bdc82e6` |
| 원본 6개 지문을 담은 SHA256SUMS | `d6b7f5f04f911f99db4c11e290990946ef773145befadc4be171af5ca7c4aa32` |

**권한이 있는 발행자만** 별도의 서명 환경에서 검토한 `delivery.json` 원본에 서명합니다. 키를 개발 환경이나 수령 기관으로 옮기지 않습니다. 표준 OpenSSH 서명 명령은 다음과 같습니다.

```bash
read -r -p '승인받은 서명 환경의 Ed25519 키 경로 > ' signing_key
ssh-keygen -Y sign -f "$signing_key" -n autograde-evaluation-v1@simultech-kr \
  -O hashalg=sha512 delivery.json
```

발행 담당자는 원래 저장소의 Bash 세션에서 공개키와 서명만 받아 새 전달 폴더를 준비합니다. `$original` 및 `$files`는 위에서 설정한 경로입니다.

```bash
read -r -p '서명과 공개키를 받은 폴더의 실제 절대 경로 > ' proof
read -r -p '기관이 독립적으로 확인한 공개키 지문 > ' fingerprint
python3.12 -ISB scripts/build_institution_receiving.py stage \
  --folder "$original" --output "$files/Autograde-Institution-Delivery-R10.49.50" \
  --signature "$proof/delivery.json.sig" --public-key "$proof/publisher.pub" \
  --fingerprint "$fingerprint"
```

출력의 `signature_verified`가 `true`이고 `files`가 7인지 확인합니다. `production_approved`는 항상 `false`입니다. 실제 외부 전달 전 [검토가 남은 구성요소](../testing/portal-field-50.md)와 계약 조건을 확인하세요. 납품 파일과 도구 자체의 지문·공개키 지문을 각각 독립된 신뢰 경로로 전달합니다. 도구는 외부 전송을 수행하지 않습니다.
