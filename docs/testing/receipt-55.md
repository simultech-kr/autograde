# R10.49.55 기관 수령 시험

[기관에서 받은 자료 확인](../operations/receipt-55.md) · [통합판 설치·복원](classroom-55.md) · [원본 서버와 갱신 시험](server-accounts-release.md) · [시험 자료 지문](assets/receipt55/SHA256SUMS)

**내부 평가용 수령 절차를 통과했습니다.** 실제 배포 파일과 일회성 시험 서명을 사용했습니다. 실제 발행자 신원, 키의 유효 상태, 공급자 권리, 기관 현장 인수와 판매 승인은 별도 확인 대상입니다. 시험 키와 시험 서명은 배포하지 않습니다.

## 같은 위치에서 세 가지 작업 선택

![채점기 포함 설치, 서버 전용 설치, 기존 수업 갱신 중 선택하고 받은 네 파일을 대조하는 화면](assets/receipt55/browser/classroom-1366.png)

- **상단**에 설치·갱신 세 가지 작업을 유지합니다. **왼쪽**에는 실제 서버의 장비·설치판과 확인할 ZIP 이름을 둡니다. 갱신을 고르면 두 선택기를 같은 자리에 비활성화합니다.
- 설치 대상이 바뀌면 기존 파일과 결과를 비웁니다. 파일을 개별 수정할 때는 다른 입력을 유지합니다. 네 개를 한 번에 고르거나 서명 관련 세 파일을 먼저 선택할 수 있습니다. 모르는 파일이나 잘못된 묶음이 들어오면 기존 결과를 재사용하지 않습니다.
- [성공](assets/receipt55/browser/verified-1366.png) · [파일 내용 오류](assets/receipt55/browser/damaged-archive-1366.png) · [320px 다크 모드](assets/receipt55/browser/server-dark-320.png)에서 실제 결과를 확인할 수 있습니다. 캡처의 지문 입력란은 가렸습니다.

## 확인한 동작

| 대상 | 통과한 내용 | 근거 |
| --- | --- | --- |
| 설치 자료와 검증 도구 | 채점기 포함 6종과 기존 서버·갱신 7종을 두 목록으로 유지. 원본 13개와 재빌드한 도구의 지문이 일치 | [조립](assets/receipt55/build.json) · [재대조](assets/receipt55/check.json) |
| Mac 터미널 | 13종 각각 전달 폴더 준비, 검사, 전용 사본 생성, 재검사와 원상복구 후 재검사. 다른 목록과 서명, 잘못된 장비·판, 링크, 동일 크기 변경, 출력 폴더 덮어쓰기 등 22개 유형 71건 거부 | [CLI 기록](assets/receipt55/mac.json) |
| Chrome 159 | ZIP 13종 정상 대조. 중복 파일·잘못된 묶음·바뀐 지문과 서명·내용 훼손 등 17종 거부. 검사 중 초기화, 이전·다음 이동과 키보드 입력을 확인. 외부 요청 0건 | [화면 시험](assets/receipt55/browser/summary.json) |
| Ubuntu 24.04 ARM64 | 사용자 1000으로 해당 기종 설치본 4종과 갱신본 1종을 각각 수령·보관·재검사. 표준·Google 두 판의 내부 ZIP 재구성·대조 통과 | [ARM64 컨테이너](assets/receipt55/ubuntu-arm64.json) |
| Ubuntu 24.04 x86-64 | 같은 항목을 Apple Silicon의 Linux AMD64 컨테이너에서 에뮬레이션. 두 판 모두 통과 | [x86-64 컨테이너](assets/receipt55/ubuntu-amd64.json) |
| 코드 회귀 시험 | 306건 통과. 선택지 충돌, 목록 유효 범위, 도구 재현성, 서버·채점기 자료, 기존 수령 도구와 격리 시험을 포함 | [실행 명령과 결과](assets/receipt55/tests.txt) |

**화면에서 발견해 수정한 문제**는 두 가지였습니다. 너비 801px에서 파일명 길이에 따라 같은 행의 입력란 높이가 달라졌고, 지문 입력 후 Enter를 누르면 포커스 이동이 다시 입력한 것으로 처리되어 결과가 사라졌습니다. 수정 뒤 320~1,366px의 너비 10종과 두 테마, 세 작업을 조합한 60개 화면의 정렬을 검사했습니다. Enter로 실행한 결과가 유지되는지도 확인했습니다.

**갱신 파일 대조**에서는 기종마다 기존 .54 서버에서 꺼낸 내부 Compact ZIP과 수령한 .55 갱신본으로 새 파일을 만들었습니다. 이를 수령한 서버 전용 ZIP의 내부 파일과 통합 ZIP의 `server/` 내부 파일에 대조했습니다. 파일 끝까지 세 스트림이 일치했고 원본은 유지됐습니다. 기존 출력 경로에 다시 만드는 요청도 거부했습니다. 이 시험은 기관의 가동 서버를 변경하지 않습니다. 실장비에서의 설치와 실제 수업 데이터 복원은 이 수령 시험의 범위에 포함되지 않습니다.

## 재현

현재 내부 도구는 `Autograde-Receipt-R10.49.55.zip`입니다. 시험 기록에 포함된 지문은 재현 기준입니다. 기관의 실제 수령 시에는 발행자가 관리하는 독립 경로에서 대조하세요.

1. [발행 담당자의 조립 절차](../operations/receipt-55.md#발행배포-담당자)에 따라 수령 도구를 준비합니다. Mac 시험 장비에는 Python 3.12, OpenSSH와 Chrome, Playwright가 필요합니다. 저장소 루트에서 Bash로 실행합니다.
2. Ubuntu 시험에는 로컬 Docker에 고정한 Ubuntu 24.04 이미지와 .54 서버 원본도 필요합니다. 빈 컨테이너가 Python과 OpenSSH를 준비하는 동안에만 네트워크를 사용합니다. 자료를 읽는 게스트는 호스트 마운트와 네트워크 없이 공개키와 시험 서명만 받습니다.
3. 각 실행기는 새 출력 경로를 사용합니다. 시험용 비밀키나 계정 입력은 필요하지 않습니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
tool="$media/Autograde-Receipt-R10.49.55"
mkdir -p build
run="$(mktemp -d "$PWD/build/receipt55.XXXXXXXX")"
python3.12 -ISB scripts/build_classroom55_receipt.py prepare \
  --media "$media" --output "$tool" --check
python3.12 -ISB tests/isolated/check_classroom55_receipt_cli.py \
  --media "$media" --tool "$tool" --output "$run/mac" \
  --sha256 793cd471c9c6bad77f5fd4bf3a16a1625aa68f75da30c4e600888f5f3c188763
python3.12 -IB tests/isolated/check_classroom55_receipt_browser.py \
  --media "$media" --tool "$tool" --output "$run/browser" \
  --sha256 f5d2c05c69963437907ab536d24f700e3702a3e814d73defb05d0ab202679d20
for cpu in arm64 amd64; do
  python3.12 -ISB tests/isolated/check_classroom55_receipt_ubuntu.py \
    --media "$media" --tool "$tool" --arch "$cpu" --output "$run/$cpu.json" \
    --sha256 7aea13f256d262540d402f3585d64de83d7399ae8f853bc7895936e7d27887e7
done
```

[브라우저 검사 코드](../../tests/isolated/check_classroom55_receipt_browser.py) · [터미널 검사 코드](../../tests/isolated/check_classroom55_receipt_cli.py) · [Ubuntu 재구성 시험](../../tests/isolated/check_classroom55_receipt_ubuntu.py)
