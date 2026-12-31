# 기관용 수업 서버 설치·갱신 자료 받기

**이전 설치판 `6927bcf50145` 전용**입니다. 성적표 복원 기능이 있는 `abc69d6ee0b9`의 자료는 [새 인수 및 현장 점검 안내](gradebook-delivery.md)를 사용하세요. 판별로 인수 도구와 확인할 지문이 다릅니다.

전산 담당자가 **시험 서버**에 설치하거나 기존 시험 서버를 갱신하기 전에 자료의 출처와 구성을 확인하는 절차입니다. 대상은 `6927bcf50145`입니다. 정답을 포함하므로 학생이나 실습실 PC에 복사하지 마세요. [검증 범위와 남은 확인 사항](../testing/assisted-delivery.md)을 먼저 확인하세요.

## 시작 전

- Ubuntu 24.04 또는 Apple Silicon Mac의 설치 소유자 일반 계정으로 진행합니다. Bash, Python 3.12와 `/usr/bin/ssh-keygen`이 필요합니다.
- **도구**는 `Autograde-Portal-Intake-6927bcf50145.zip`입니다. **전달 폴더**는 신청한 서버 ZIP 한 개, `Autograde-Portal-Maintenance-6927bcf50145.zip`, `delivery.json.sig`, `publisher.pub` 네 파일로 구성됩니다. 두 폴더를 합치거나 전달 ZIP을 미리 풀지 마세요.
- 계약 담당자가 승인한 별도 경로로 도구 ZIP과 `SHA256SUMS`의 SHA-256, 발행자 SSH 공개키 지문을 확인합니다. 전달 폴더에서 계산한 공개키 지문을 신뢰 기준으로 삼지 마세요. 개인키를 받을 필요는 없습니다.

## 1. 도구 확인

아래 값은 검토한 파일을 식별하기 위한 값입니다. 별도로 확인한 것과 같은 판이어야 합니다.

| 대상 | SHA-256 |
| --- | --- |
| 인수 도구 ZIP | `5bf31b60a95726dd84355929001469936a400b524052fef0a5db285f11bf5888` |
| 내부 `SHA256SUMS` | `7cb1de9606099bc9b86343baf8fc42642197a0ecebe91878e92d3e59238f8cfb` |

Ubuntu는 `sha256sum`, Mac은 `shasum -a 256`으로 ZIP의 지문을 비교합니다. 같으면 도구만 빈 곳에 풉니다. `START.html`과 같은 위치에서 `SHA256SUMS`의 지문도 비교합니다. 일치할 때만 Ubuntu에서 `sha256sum --check --strict SHA256SUMS`, Mac에서 `shasum -a 256 -c SHA256SUMS`로 세 파일 모두 `OK`인지 확인합니다.

## 2. 작업과 설치판 선택

도구 폴더의 [안내서 화면 예시](../testing/assets/seat173/intake-1366.png)처럼 `START.html`에서 작업과 설치판을 각각 선택합니다. 학번 로그인은 표준판, Google 로그인이나 Classroom 연결을 평가할 때는 Google 연동판입니다. [기관 설정](google-classroom.md)에서 두 기능은 따로 켭니다.

| 작업 | 사용 조건 | 성공하면 열 파일 |
| --- | --- | --- |
| 처음 설치 | 새 시험 서버에 설치할 소스 준비 | `Autograde-Institution-Python/START-HERE.md`. 표준판 499개, Google 연동판 500개의 파일을 확인합니다. [설치 조건](portal-accounts-install.md)을 검토합니다. |
| 같은 서버 갱신 | 기관 설치판 `7b9bba1fb0d4`에서 같은 종류의 `6927bcf50145`로 전환 | 준비 폴더 안 `Autograde-Portal-Maintenance-6927bcf50145`의 Ubuntu용 `START.html` 또는 Mac용 `Mac.html`. 준비 폴더 전체가 다음 단계의 `media`입니다. |

현재 `autograde-pilot` 서버, 다른 버전 또는 설치판 전환에는 이 갱신 절차를 적용하지 마세요. 기존 수업의 데이터 이관은 별도 검증이 필요합니다.

## 3. 검증한 파일만 준비

안내서에 나타난 명령을 도구 폴더의 Bash에서 실행합니다. 전달 폴더의 절대 경로와 별도로 확인한 `SHA256:`으로 시작하는 지문을 입력합니다. `check`가 서명과 두 ZIP을 검사합니다. 검사가 통과하면 두 폴더 바깥에 **아직 없는 준비 폴더**의 절대 경로를 넣습니다. 띄어쓰기가 있어도 입력창에 따옴표를 넣지 않습니다.

- `prepare-new`는 새 설치 소스만, `prepare`는 설치 ZIP 한 개와 진단판 파일 네 개만 만듭니다. 인수 단계에서는 서비스·데이터·프록시를 변경하지 않습니다.
- 파일을 받기만 하고 작업을 미루려면 `check`까지만 실행합니다. 다시 받을 때는 확인을 반복합니다. 같은 준비 폴더를 덮어쓰지 않습니다.
- 발행자 확인 실패 시 공개키 지문과 서명 대상을 확인합니다. 구성 오류는 설치판·파일 수·버전과 숨은 파일까지 확인합니다. 작업 중 자료가 변경됐거나 경로 오류가 나면 파일 복사를 마친 뒤 별도 경로를 사용합니다. 실패한 준비본으로 설치하지 마세요.
- 실제 갱신 전에 [백업·복구와 문제 해결](assisted-update.md)을 확인합니다. 인수 성공만으로 출하·복원·운영 전환이 승인되지는 않습니다.

## 공급사의 발행 절차

저장소 루트에서 검토한 두 설치 ZIP 및 진단판을 대조합니다. `catalog`는 없을 때만 도구를 만들고 `verify`는 기존 도구와 대조합니다. 기관별 전달 폴더는 사전에 만들지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
desk="$media/Autograde-Portal-Intake-6927bcf50145"
if [ ! -e "$desk" ]; then
  python3.12 -ISB scripts/build_assisted_delivery.py catalog --media "$media" --desk "$desk"
fi
python3.12 -ISB scripts/build_assisted_delivery.py verify --media "$media" --desk "$desk"
python3.12 -ISB scripts/build_assisted_delivery.py bundle --media "$media" --desk "$desk"
```

별도 발행 환경에서 `delivery.json` 원본 바이트의 SHA-256이 `85e8ed9de08a0f83d680cb1de0355cf13b25a42ab0d055e931248666a3f8c780`인지 대조하고 목록의 세 ZIP을 검토합니다. 승인된 Ed25519 키로 OpenSSH 분리 서명을 발급합니다. 네임스페이스는 `autograde-evaluation-v1@simultech-kr`, 해시 방식은 SHA-512입니다. 개인키는 서명 환경에만 둡니다.

`signed`에는 공개키와 서명 폴더, `pin`에는 승인된 공개키 지문, `order`에는 매체·도구 폴더 밖의 새 절대 경로를 설정합니다. 표준판 신청 한 건에 다음 명령을 사용합니다. Google 연동판은 `--expect google`을 사용합니다.

```bash
python3.12 -ISB scripts/build_assisted_delivery.py issue \
  --media "$media" --desk "$desk" --expect standard \
  --signature "${signed:?}/delivery.json.sig" --public-key "$signed/publisher.pub" \
  --fingerprint "${pin:?}" --output "${order:?}"
```

`ok`와 `signature_verified`가 모두 참이고 신청한 판과 일치하는지 확인합니다. 네 파일을 한 폴더로, 인수 도구와 검증에 쓸 지문을 분리해 전달합니다. 시험용 서명은 기관 발행에 사용하지 않습니다.
