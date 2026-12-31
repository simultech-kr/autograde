# Python 수업 평가판의 수령과 백업 대조

**교수자 시연은 [첫 수업 안내](python-first-class.md)부터 시작합니다.** 이 절차는 평가판을 전달하는 담당자와 학교 전산 담당자가 사용합니다. 현재 시연 자료에는 실제 발행자 서명이 없습니다. 실제 기관 인수와 상용 배포는 승인 전입니다.

## 파일을 받는 사람

| 담당자 | 받아야 하는 자료 | 확인 후 할 일 |
|---|---|---|
| 교수자 | Portable ZIP 1개 | 압축을 모두 풀고 `START.html`에서 예제를 실행합니다. 교수자 ZIP에는 풀이가 포함됩니다. |
| 학교 전산 담당자 | Cohort, Compare, Classroom-Readiness ZIP 3개 | 설치 후 파일 대조, 기동 후 [수업 준비 점검](classroom-readiness-1049-24.md), 유지보수 중 최신 백업 대조 순서로 진행합니다. |
| 학생 | 교수자가 해당 실습에서 만든 학생용 연습 ZIP | 교수자에게 받은 과제 지침을 따릅니다. 위 네 파일을 학생에게 보내지 않습니다. |

학교가 미리 검수한 독립 경로로 `Autograde-Verify-R10.49.24.zip`을 배포하세요. 수령 폴더에 있는 임의의 HTML 또는 실행 파일을 열어 검증하지 마세요. 검증 도구의 지문, 발행자 공개키 지문과 유효 여부는 인수 담당자에게 별도로 확인합니다. 파일명으로 자료 종류를 확인하고 압축 해제 전에 `VERIFY.html`을 사용하세요. [검증 도구 사용 설명](../../scripts/delivery_signature/cohort.md)에는 터미널 대조 및 백업 점검 절차도 있습니다.

- **발행자 확인이 필요할 때**는 지정된 서명 파일과 별도로 확인한 발행자 지문을 사용하세요. 서명이 다르거나 키를 확인할 수 없으면 전달을 중단합니다.
- **내부 시연 사본 점검**은 ‘파일 내용만 대조’로 진행합니다. 기존 검수 목록과 일치하는지만 확인합니다. 수령 기록을 만들 수 없습니다.
- **다시 내려받거나 수정한 경우**에는 파일을 다시 확인합니다. 예전 수령 기록, 화면 캡처, 압축 파일 내부의 체크섬은 현재 배포의 증명이 아닙니다.

## 검증 도구를 준비하는 사람

검수한 소스와 Python 3.12가 있는 Mac 또는 Ubuntu에서 아래 명령을 실행합니다. `folder`는 교수자 시작 화면 폴더이며 `operations/R10.49.24` 및 `operations/readiness-R10.49.24`가 있어야 합니다. 이미 도구가 준비되어 있으면 생성 단계를 생략하고 확인 명령만 사용합니다.

```bash
umask 077
folder="$(cd ../output/Autograde-Python-First-Class && pwd -P)"
tools="$folder/operations/verification-R10.49.24"
python3.12 -ISB scripts/build_cohort_receiving.py prepare --folder "$folder" --output "$tools"
python3.12 -ISB scripts/build_cohort_receiving.py prepare --folder "$folder" --output "$tools" --check
```

이 도구는 고정한 네 파일의 이름·크기·내용을 검사합니다. 별도의 검수 없이 다른 빌드를 같은 판으로 발행할 수 없습니다. 다른 판의 파일이나 추가 파일을 섞지 마세요. 지문은 다음과 같습니다.

| 대조 대상 | SHA-256 |
|---|---|
| 네 파일의 목록 `delivery.json` | `a7eb0439644e0c58f6162a612b9bcaca867aa7d911b30c7ee9dc9a3c5ab6c55b` |
| 검증기와 안내 `Autograde-Verify-R10.49.24.zip` | `96442d02d46c013030d91543a575bd2e8e8bc7ccf3857f965cab4e86ebcac0f6` |
| 백업 대조 도구 `check_cohort_restore.py` | `1db7bbd299035a9141a8612ed111d47aeb425a55d14c32a9d911108bb218a3ec` |
| 교수자 ZIP의 원본 및 고지 대조 `portable-notices.json` | `3f28dbd724f864f22e7aa4bb4d1b940c67d47f05be196c2091c230b9a211f009` |

교수자 ZIP에 내장한 고지의 이전 판 표기를 보존했습니다. 현재 ZIP에서 같은 구성요소를 썼는지 검토할 수 있도록 실행 화면 두 개와 고지 14건을 원본과 다시 대조합니다. 구성요소의 상용 재배포 가능 여부는 별도 검토 대상입니다. 도구 ZIP 및 백업 도구 자체는 네 파일을 대상으로 하는 서명에 포함되지 않습니다.

## 배포 담당자가 승인된 평가판을 서명할 때

기관이 승인한 평가판 서명 담당자만 이 단계를 실행합니다. 승인된 Ed25519 키가 없으면 여기서 중단합니다. 연습 키는 실제 인수에 사용하지 마세요. 서명자는 별도 장비에서 검수한 `delivery.json` 사본의 지문과 네 파일의 역할을 확인합니다. 목록 원본의 줄바꿈을 변경하지 마세요. [OpenSSH 서명 명령](https://man.openbsd.org/ssh-keygen.1)을 사용합니다.

```bash
ssh-keygen -Y sign -f "$SIGNING_KEY" -n autograde-evaluation-v1@simultech-kr delivery.json
```

개인키는 서명 장비에 둡니다. 서명 파일과 공개키만 전달하고, 키 지문은 별도로 대조합니다. 수령 대상별로 새 폴더를 준비합니다. 아래 명령의 `PROOF`는 서명 파일의 절대 경로, `PUBLIC`은 공개키 파일의 절대 경로, `PIN`은 승인된 `SHA256:` 지문입니다. `DEST`는 소유자만 접근할 수 있는 기존 출력 디렉터리입니다.

```bash
python3.12 -ISB scripts/build_cohort_receiving.py stage --folder "$folder" \
  --audience instructor --signature "$PROOF" --public-key "$PUBLIC" --fingerprint "$PIN" \
  --output "$DEST/instructor"
python3.12 -ISB scripts/build_cohort_receiving.py stage --folder "$folder" \
  --audience institution --signature "$PROOF" --public-key "$PUBLIC" --fingerprint "$PIN" \
  --output "$DEST/institution"
```

교수자에게는 instructor 폴더만, 전산 담당자에게는 institution 폴더만 전달합니다. 각 폴더의 `artifacts`에는 용도에 맞는 ZIP만 들어가며 상위에 공개키, 서명, 서명 대상 목록이 있습니다. 수령자가 사용하는 검증기는 별도 경로로 제공합니다. 서명은 해당 네 파일의 고정된 목록을 대상으로 하며 키 폐기나 유효기간, 발행 기관의 사업 승인 여부를 조회하지 않습니다.

## 유지보수 때 백업을 대조하는 사람

기존 [설치·갱신 절차](python-cohort-1049-24.md)의 4단계에서 R10.49.24를 기동하고 시험한 뒤 다시 중지하여 새 백업을 만듭니다. 기존 복원 예행연습과 [최신 백업 대조](../../scripts/delivery_signature/cohort.md#전산-담당자용-추가-점검--최신-백업과-수업-상태-비교)를 모두 수행합니다. 두 번째 검사는 동일 설치의 마지막 백업인지와 `pilot.csv`, 비교 대상 파일, SQLite 백업의 일치 여부를 추가 확인합니다. 보고서의 `restored`와 `production_approved`는 통과해도 거짓입니다.

- **대조 통과 후**에는 운영자가 따로 보관한 인증서·키 및 외부 구성을 포함해 분리된 시험 장비에 복원하고 접속, 권한, 학생별 점수와 수업 이력을 확인합니다.
- **불일치 시**에는 원본을 그대로 두고 변경 시점, 파기·권한 변경 이력부터 조사합니다. 오래된 백업으로 되돌려 탈퇴·파기 정보를 다시 살리지 마세요.
- **현재 서버가 유실된 경우**에는 원본과의 일치 여부를 확인할 수 없습니다. 이 도구는 그 상황의 복구 프로그램으로 사용할 수 없습니다. [기관 운영·복원 안내](institution-operations.md)를 따릅니다.

## 재현 시험

합성 자료와 일회용 서명 키로 브라우저와 터미널을 교차 확인합니다. 임시 키·자료는 시험 종료 시 삭제합니다. 첫 명령에는 Chrome과 Playwright가 설치된 Python이 필요합니다. 둘째 명령은 별도의 격리 시험 장비에서 검수한 서버 아카이브와 채점 이미지로 실행합니다.

```bash
python3.12 -IB tests/isolated/check_cohort_receiving.py --folder "$folder" \
  --tools "$tools/Autograde-Verify-R10.49.24.zip"
python3.12 -m pytest -q tests/isolated/test_cohort_restore_live.py \
  --rehearse-institution-install --candidate-archive "$ARCHIVE" \
  --candidate-sha256 "$SHA256" --isolated-grading-image "$IMAGE"
```

Ubuntu 24.04 amd64 격리 시험은 기존 `tests/isolated/check_ubuntu_portal.py`의 R10.49.24 `--delivery`와 `--compare`에 `--restore-check "$tools/check_cohort_restore.py"`를 추가합니다. 공개망·호스트 디렉터리·Docker 소켓을 연결하지 않습니다. 실제 장비의 채점·복구 성능은 현장에서 확인해야 합니다.
