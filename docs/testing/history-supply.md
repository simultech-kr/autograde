# 설치 ZIP과 기종별 배포 문서 대조

**운영 이력·실습 보고서 검토판 3405e7cc80d5 · 공급사용 · 발행 전**

기관에 전달할 포털 설치 ZIP을 고르는 단계에서 사용합니다. 구판 `e0d6c0c18db4`와 같은 이름의 파일이 있습니다. **버전이 포함된 상위 폴더**, **설치판**, **서버 환경**을 함께 확인하세요. 실습실 PC용 IDE는 별도로 검사합니다.

[설치 패키지 대조](../operations/installed-pack.md)는 설치가 끝난 뒤에 사용합니다. 아래 공급사 명세에는 설치에 사용할 수 있는 패키지가, [설치 후 명세](installed-pack.md)에는 관찰한 패키지가 기록됩니다. 두 파일의 항목 수는 다를 수 있습니다.

[기관용 설치 구성 확인](../operations/offline-disclosure.md)은 운영 이력판의 서명 확인을 통과한 주문에 맞춰 화면을 하나만 만듭니다. 아래 공급사 내부 검토본의 기종별 원문과 명세를 사용합니다.

## 화면에서 확인하기

1. 저장소 옆 `output`에서 `00-Autograde-3405e7cc80d5.html`을 엽니다. 웹 서버를 실행할 필요가 없습니다. **3 구성 요소와 고지 검토**로 이동합니다.
2. **기종별 고지 검토본**에서 표준판 또는 Google 연동판을 선택하고 실제 서버를 고릅니다. **고지 검토본 받기 · TXT**와 **명세 받기 · JSON**으로 두 파일을 저장합니다.
3. **설치 파일 대조**에서 같은 설치판과 서버 환경을 선택합니다. `Autograde-Portal-Review-3405e7cc80d5/candidate/portal` 안의 해당 설치 ZIP, 방금 받은 TXT와 JSON을 순서대로 선택합니다.
4. 세 파일이 일치하면 **대조 기록 저장 · JSON**으로 결과를 보관합니다. 대조 기록과 구성 명세는 둘 다 JSON입니다. 교체한 파일이 있다면 다시 대조하세요. 불일치가 표시되면 발행을 멈추고 선택한 판과 기종, 다운로드 위치부터 확인합니다.

| 서버 환경 | 표준판 파일 기준 이름 | Google 연동판 파일 기준 이름 |
| --- | --- | --- |
| Apple Silicon Mac | `standard-macos-arm64` | `google-macos-arm64` |
| Ubuntu 24.04 ARM64 | `standard-ubuntu-arm64` | `google-ubuntu-arm64` |
| Ubuntu 24.04 AMD64 | `standard-ubuntu-amd64` | `google-ubuntu-amd64` |

설치 ZIP은 판별로 한 개입니다. 위의 기준 이름에 `.txt` 또는 `.cdx.json`을 붙인 파일은 기종마다 다릅니다. 기관 담당자에게는 승인 후 [기관별 전달 절차](../operations/history-desk.md#공급사-전달-준비)로 필요한 자료만 제공합니다.

`00-Autograde.html`과 `00-Autograde-e0d6c0c18db4.html`은 과거 검토를 재현할 때만 사용합니다.

## 확인한 항목과 남은 결정

- [전달 목록](assets/grade192/supplier.json)에서 설치 ZIP 두 개, 갱신 ZIP과 도우미의 지문을 확인했습니다. [구성 명세](assets/grade192/components.json)에서 설치 입력 기준으로 표준판의 Python 패키지 12개, Google 연동판 20개와 각 기종의 npm 패키지 68개를 대조했습니다. 두 판과 세 기종의 [CycloneDX 1.6 문서 6개](assets/grade192/schema.json)가 형식 검사를 통과했습니다.
- [고지 검토본](assets/grade192/notices.json)은 원문 179개와 보충 자료 7개를 포함합니다. 패키지 자체에서 고지를 찾지 못한 항목은 각 조합에 5개, 중복을 제외하면 9개입니다. **구성 요소와 원문 목록 보기**에서 해당 항목별 출처를 확인하세요. `client-only`의 보충 자료와 Next.js에 포함된 `client-only` 및 `server-only`에 적용할 원문을 확인해야 합니다. **원문 문의 초안 받기**는 파일만 저장합니다. 외부에 문의를 보내지 않았습니다.
- [오프라인 Chrome](assets/grade192/browser.json)에서 밝은 테마와 어두운 테마의 배치 228건, 시작 화면 링크 9개, 고지 화면 다운로드 64건과 [파일 대조 기록 6개](assets/grade192/match.json)를 확인했습니다. 다른 판의 ZIP 또는 다른 기종의 TXT·JSON을 선택한 조합 18건이 거부됐습니다. 별도로 [자동 시험](../../tests/unit/test_history_match.py)에서 이름이 같은 직전 판 ZIP도 거부했습니다.
- 대조가 끝나도 설치 후 전체 소프트웨어 목록, 재배포 조건과 기관 발행용 서명은 별도 확인이 필요합니다. [AMD64 설치 시험 상태](history-x86.md)와 [출하 전 확인 항목](../operations/commercial-readiness.md)을 확인하세요. 실제 주문 발행은 0건입니다.

## 다시 설치하지 않고 확인하기

저장소 루트에서 실행합니다. 첫 명령은 보관한 인수·명세·고지·브라우저 기록 간의 지문을 대조합니다. 매체와 개발본이 있는 장비에서는 이어서 두 번째 검사까지 합니다.

```bash
set -eu
python3.12 -ISB tests/isolated/check_history_supply.py
media="$(cd ../output && pwd -P)"
python3.12 -ISB tests/isolated/check_history_supply.py --media "$media" --current
```

[현재 개발본 검사 결과](assets/grade192/current.json)처럼 `passed`, `media_checked`, `current_checked`가 모두 `true`인지 확인합니다. `browser_replayed=false`는 저장한 화면 시험 결과를 읽었다는 뜻입니다. 새 설치와 주문은 생성하지 않습니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade192"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd ../output && shasum -a 256 -c "$proof/media.sha256")
```

전달 화면이나 원문 대조 기능을 변경했다면 Chrome과 Playwright가 설치된 개발 장비에서 [브라우저 시험](../../tests/isolated/check_history_files_browser.py)을 다시 실행합니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_history_files_browser.py --media ../output
```

전체 [자동 시험 결과](assets/grade192/tests.json)에서 모듈별 지문과 통과 건수를 확인할 수 있습니다. 구판의 설치 자료를 복원할 때는 [구판 도구](../operations/portal-disclosure.md#설치-파일-대조)를 사용하세요.

## 생성이 중단됐을 때

공급사 개발 장비에서 기존 명세 폴더 `Autograde-Components-3405e7cc80d5`가 있고 고지 HTML 생성 중에 중단된 경우입니다. 설치 ZIP과 검토용 패키지 원본, [원문 대조에 필요한 보관 자료](../operations/portal-disclosure.md#재현과-보관)가 있어야 합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
python3.12 -ISB scripts/history_components.py --media "$media" --resume
```

명세 폴더를 원본 전체와 대조합니다. 고지 화면이 없으면 새로 만들고, 이미 있으면 내용만 검증합니다. 명세가 불완전하거나 기존 고지 내용이 다르면 원본을 덮어쓰지 않고 중단합니다. 원래 버전과 파일을 확인하세요. 디렉터리를 복제해 쌓거나 수동으로 고지 파일을 섞지 마세요.

같은 판을 처음 준비할 때는 아래 순서로 진행합니다. 기존 결과는 `--create`를 `--check`로 바꿔 검증합니다. 공급사 검토 파일만 만들고 기관에 발행하지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
python3.12 -ISB scripts/history_supplier.py --media "$media" --create
python3.12 -ISB scripts/history_components.py --media "$media" --create
python3.12 -ISB scripts/history_match.py --media "$media" --create
python3.12 -ISB tests/isolated/check_history_supply.py --media "$media" --current
```
