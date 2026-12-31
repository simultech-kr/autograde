# Python 수업 자료를 전달하기 전 확인하기

교수자는 **VERIFY.html**에서 수령 대상을 **학생**으로 바꾸고 전달할 원본 ZIP을 선택합니다. **파일 확인**을 눌러 학생용으로 일치하는지 확인하세요. [수업 체험 화면](python-feedback-delivery.md)과 정답 ZIP은 교수자 전용입니다. 교수자용 파일의 이름을 학생용으로 바꿔도 검사를 통과하지 않습니다.

**현재 제공하는 검증 도구에는 실제 발행자 서명이 없습니다.** 서명 없이 검사하면 **파일 일치 · 배포자 미확인**으로 표시합니다. 기관이 서명을 요구한다면 이 결과로 전달을 진행하지 마세요. 교내망 연결, 실행 파일의 서명·공증, 저작권 검토와 판매 승인은 각각 별도 절차입니다.

## 1. 받은 자료 확인

R10.49.17 검증 도구 `Autograde-Python-Verify-R10.49.17.zip`의 SHA-256을 발행 담당자가 별도 경로로 제공한 값과 대조한 뒤 새 폴더에 푸세요. 파일을 보내는 경로와 도구의 신뢰를 확인하는 경로를 분리합니다. 수업 자료는 이 검증 ZIP에 들어 있지 않습니다.

| 수령 대상 | 원본 | 확인 후 진행 |
| --- | --- | --- |
| 학생 1개 | `Autograde-Student-Bicycle.zip` | 압축을 풀고 브라우저로 연습하세요. 공식 점수는 포털에서 확인하세요. |
| 교수자 4개 | `workshop.html`, 시연 ZIP, 자전거와 Decimal 과제 등록용 ZIP | [3분 체험](python-feedback-delivery.md)으로 시작하세요. 과제 등록용 ZIP은 압축 그대로 시험 분반에 가져옵니다. |
| 전산 담당자 6개 | 기관 설치 ZIP, Ubuntu·모의 수업·피드백 점검기 3개, 좌석 점검 ZIP, 구성 명세 2판 ZIP | [서버 설치와 검수](python-r1049-17.md) 및 [구성 명세 확인](python-institution-review-17.md)을 진행하세요. |

Chrome에서 **VERIFY.html**을 엽니다. **파일 목록**을 펼치면 해당 역할의 파일명과 용도를 확인할 수 있습니다. 받은 파일을 하나씩 대조하세요. 자료를 온라인으로 올릴 필요가 없습니다. 결과에 표시되는 **파일의 SHA-256**은 해당 원본의 검증값입니다. 아래 표의 `delivery.json`은 11개 파일 전체를 열거한 목록의 검증값입니다.

- **수령 대상이 다릅니다**가 뜨면 공유를 중단하세요. 예를 들어 학생에게 줄 자료를 확인할 때 역할을 교수자로 바꾸어 일치 판정을 받아도 그 자료를 학생에게 줄 수 없습니다.
- **파일 내용이 다릅니다**가 뜨면 다시 다운로드하거나 발행자에게 원본을 요청하세요. 다운로드 과정에서 파일명에 숫자가 추가됐다면 원본과 내용이 일치하는지 확인하기 전까지 사용하지 마세요.
- 서명된 수령 묶음을 받으면 발행자에게 별도로 받은 **묶음 전체의 SHA-256**을 먼저 대조합니다. 새 폴더에 풀고 **files** 안의 자료를 선택하세요. **배포자 서명도 확인**을 켜고 `delivery.json.sig`와 독립적으로 확인한 공개키 지문을 입력합니다. 확인 과정에 개인키나 비밀번호는 필요 없습니다.
- **서명 확인 실패** 시 서명 확인을 끄고 진행하지 마세요. 수령한 공개키와 기관이 미리 확인해 둔 공개키 지문, 배포 목록의 판을 대조하세요. 브라우저가 지원하지 않으면 검증 폴더의 `README.md`에 따라 전산 담당자가 터미널 도구로 확인합니다.

정상적인 서명 확인은 해당 공개키와 배포 목록, 그 안의 대상과 원본 바이트가 일치한다는 의미입니다. 학교가 발행자를 신뢰할지, 누구에게 자료를 보낼지는 학교 담당자가 별도로 결정합니다.

## 2. 검증 도구 기준값

### R10.49.17

| 대상 | SHA-256 |
| --- | --- |
| 검증 ZIP, 52,475바이트 | `87d9a3ca3c0f7897968b4e79920bcc3435dd07dab4ac2789ed0285e6be65931c` |
| 검증 폴더의 SHA256SUMS | `d1236ba027b777b439cb2455326f0286c5f95befe06ff2235ad29fd83ae09bab` |
| 배포 목록 delivery.json | `a83593ee01466bee399967ddb76f5166a867634d3511fca91e120b9c3115a210` |
| VERIFY.html | `90a6bba35bb1e8c2490a4aa54a66d69472b799cd526394cd0afac7e7d5417f96` |
| Autograde-Verify.pyz | `6d16662e3c91df0e2a94fb9c12036bbb1b074c69c3876c59899bf5bccf26b074` |

검증 도구는 해당 버전의 11개 원본만 확인합니다. 새로 만든 과제는 학생 미리보기에서 확인하세요. R10.49.17 교수자 시연 ZIP에서 학생용 파일만 꺼내려면 기관 폴더의 **START.html → 학생에게 보낼 ZIP 확인하기**에서 시연 ZIP을 선택하고 **학생용 ZIP 저장**을 누르세요.

### R10.49.16 유지 기관

같은 버전의 `Autograde-Python-Verify-R10.49.16.zip`을 사용하세요. 이 버전의 체험 파일은 별도로 제공된 `Autograde-Python-Feedback-Workshop-R10.49.16.html`입니다. 아래 명령에서 `release`를 `R10.49.16`으로, `sums`를 다음 표의 SHA256SUMS 검증값으로 바꿉니다. 배포자 서명도 해당 버전의 목록에 발급된 것만 사용하세요. [이전 기관 검토 2판](python-institution-evidence-16.md)과 [서버 설치 안내](python-r1049-16.md)를 함께 확인하세요.

| 대상 | SHA-256 |
| --- | --- |
| 검증 ZIP, 51,156바이트 | `dba453e88977ab95bccc16d6dde5fee8783e71f28df1c1c01b3f61b8681c3f3b` |
| 검증 폴더의 SHA256SUMS | `92b20304d68e5aa42636c92124f5a5e88fdd6d454eaac43676f2bfffe3d96fee` |
| 배포 목록 delivery.json | `8fb881b6ca4a9609e0d163aea6dfa507e7b5c7a80c0b24493ed4232115852cdc` |
| VERIFY.html | `e7cdbaa9728d5c129a89bacb9619ea65d04644862150db120a8fedf59af033e0` |
| Autograde-Verify.pyz | `1dccc07efa679f3d846a497c67e34e73fdd7ec6bffb6bbe518d06342ae6ac67e` |

## 3. 발행 담당자용 재생성과 대조

macOS 또는 Ubuntu에서 Python 3.12를 사용합니다. 저장소 최상위에서 Bash로 실행합니다. `out`에는 `Autograde-Python-Classroom-R10.49.17` 폴더와 `Autograde-Python-R10.49.17-review-v2.zip` 원본이 있어야 합니다. 체험 파일은 수업 폴더의 `faculty/workshop.html`에 있습니다. 검증할 판을 명시하세요. `--release`를 생략하면 기존 R10.49.16이 선택됩니다. 다음 절의 명령도 같은 셸에서 진행합니다.

```bash
set -eu
umask 077
out="$(cd ../output && pwd -P)"
tool="$PWD/scripts/build_feedback_receipt.py"
release=R10.49.17
sums=d1236ba027b777b439cb2455326f0286c5f95befe06ff2235ad29fd83ae09bab
receipt="$out/Autograde-Python-Verify-$release"
for target in "$receipt" "$receipt.zip"; do
  python3.12 -ISB "$tool" check --release "$release" --artifacts "$out" --output "$target"
done
```

새로 생성할 때는 `receipt`에 새 경로를 지정하고 위 반복문 안의 `check`를 `prepare`로 바꿉니다. 기존 폴더와 ZIP은 보존됩니다. 생성 결과의 `signed`와 `production_approved`는 모두 `false`입니다.

## 4. 권한 있는 발행자가 서명한 뒤 역할별로 묶기

검증 폴더를 수정하지 마세요. 발행 담당자는 검증된 `delivery.json` 사본을 별도 발행 경로에서 확인하고, 자체 관리하는 서명 장치에서 OpenSSH Ed25519 분리 서명을 발급합니다. 서명 대상은 줄바꿈을 포함한 배포 목록 전체이며 네임스페이스는 `autograde-evaluation-v1@simultech-kr`입니다. 개인키는 발행 장치에만 둡니다. 서명 파일과 공개키는 검증 폴더 밖에 두고, 신뢰할 지문은 기관의 승인 기록에서 별도로 확인합니다.

아래 예시는 **학생용**입니다. 실제로 승인받은 서명, 공개키 경로와 지문을 설정한 다음에만 진행하세요. `pack`은 명시한 역할의 파일만 새 ZIP에 담습니다. `check-pack`은 발행자가 같은 원본과 서명에서 다시 구성한 결과로 ZIP 전체를 확인합니다.

```bash
audience=student
packet="$out/Autograde-$release-Student.zip"
proof="/발행경로/delivery.json.sig"
pub="/발행경로/signer.pub"
pin="SHA256:기관이별도로확인한지문"
for action in pack check-pack; do
  python3.12 -ISB "$tool" "$action" --release "$release" --receipt "$receipt" --artifacts "$out" \
    --audience "$audience" --signature "$proof" --public-key "$pub" \
    --fingerprint "$pin" --output "$packet"
done
```

| `--audience` | R10.49.17의 ZIP 파일명 | `files/` 안의 파일 수 |
| --- | --- | ---: |
| student | Autograde-R10.49.17-Student.zip | 1 |
| instructor | Autograde-R10.49.17-Instructor-Only.zip | 4 |
| institution | Autograde-R10.49.17-Institution-Only.zip | 6 |

세 묶음에 같은 배포 목록과 서명, 설명 필드를 제외한 공개키가 포함됩니다. 목록에는 다른 역할의 **파일명과 검증값**도 들어 있지만 해당 파일 자체는 포함되지 않습니다. 수령자가 신뢰할 검증 도구는 별도 경로로 전달합니다. `archive_sha256`은 ZIP 전체를 대조하는 값입니다. `signed=true`는 `delivery.json`을 서명 대상으로 검증했다는 뜻이며 `production_approved=false`는 유지됩니다. 파일 전송과 기관 계정 변경은 수행하지 않습니다.

## 5. 다시 시험하기

3절의 변수를 지정한 뒤 Chrome과 Playwright, OpenSSH가 설치된 시험 장비에서 실행합니다. `check_feedback_packets.py`는 역할별 시험 묶음을 만들고 `pack`과 `check-pack`을 실행한 뒤 원본을 대조합니다. 서명 시험은 일회성 시험 키만 생성하고 종료 시 삭제합니다. 실제 발행 키나 학교 계정은 사용하지 않습니다.

```bash
python3.12 -m pytest -q tests/unit/test_feedback_receipt*.py \
  tests/unit/test_delivery_signature_cli.py tests/unit/test_build_delivery_signature.py
mkdir -p build
work="$(mktemp -d "$PWD/build/receipt-check.XXXXXXXX")"
python3.12 -ISB tests/isolated/check_feedback_packets.py --release "$release" --artifacts "$out"
python3.12 -IB tests/isolated/check_feedback_receipt.py --release "$release" \
  --root "$receipt" --sha256sums "$sums" --artifacts "$out" --screenshots "$work/screens"
```

두 버전에서 각각 원본 11개와 역할별 묶음 3개를 대조했습니다. 잘못된 역할로 확인한 11건과 변경된 묶음 3건을 거부했습니다. Chrome 오프라인에서 화면 상태 6종을 폭 320·375·768·1280·1366픽셀과 밝은 테마·어두운 테마로 조합해 버전당 60가지를 검사했습니다.

R10.49.17의 교수자 시연 ZIP은 5구간, 서버 설치 ZIP은 14구간으로 나누어 검사했습니다. 32MiB를 초과하는 파일에 적용하며 구간 크기는 최대 8MiB입니다. 두 ZIP 모두 터미널에서 두 번째 구간을 변경한 경우와 Chrome에서 마지막 구간을 변경한 경우를 거부했습니다. 교수자 ZIP을 학생용으로 이름만 바꾼 사례, 서명·지문 누락, 지문 불일치와 다른 목록에 발급된 서명도 검출했습니다. 실제 발행자가 서명한 자료는 이 시험에 사용하지 않았습니다.
