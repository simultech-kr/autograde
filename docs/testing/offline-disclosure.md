# 기관별 설치 전후 구성 확인 시험

**2026년 12월 30일 · 운영 이력판 `3405e7cc80d5` · 기관 평가용**

[학교 전산 담당자 절차](../operations/offline-disclosure.md) · [화면 캡처](assets/grade199/page.png) · [공급사 원본](history-supply.md) · [서명된 주문 시험](offline-order.md)

## 실제로 대조한 범위

[공급사 명령 시험](assets/grade199/signed.json)에서 표준판과 Google 연동판을 각각 Mac Apple Silicon, Ubuntu 24.04 ARM64·AMD64용으로 준비했습니다. 임시 키로 서명한 주문을 한 번에 하나씩 생성했습니다. 주문을 구성한 파일 7개를 유지하고, 주문 밖에 해당 기종의 검토 화면 하나만 만들었습니다.

- **6개 조합의 생성과 재검사**가 성공했습니다. 다른 설치판, 같은 판의 다른 기종, 기존 파일에 다시 생성하기를 각각 거부했습니다. [담당자용 Bash 명령](assets/grade199/instructions.json)은 표준판 Ubuntu ARM64 시험 주문으로 실행했습니다.
- **[자동 시험 252건](assets/grade199/tests.json)**을 통과했습니다. 서명 거부, 다른 판의 파일, 결과 경로 충돌, 복사 중 원본 변경과 중단, 설치 원본 대조, 기존 수령 도구를 포함합니다.
- **[오프라인 Chrome 시험](assets/grade199/browser.json)**에서 6개 화면의 밝은·어두운 테마와 320·390·768·1280px 배치 912건, 키보드로 저장한 원문·명세·검토 파일 18개의 바이트를 확인했습니다. 라이브러리 29개 표시, 대소문자를 섞은 검색, 결과가 없는 검색, 다시 전체 보기, 상세 항목 펼치기를 확인했습니다. 외부 요청 0건이며 브라우저 저장소와 쿠키가 비어 있었습니다.
- **명세 거부 및 복구를 각 96건** 확인했습니다. 다른 판·기종, 빈 파일, 손상된 JSON, 중복 키, 크기 초과, 잘못 고른 설치 전 명세, 패키지 누락·중복·버전, 메타데이터와 무결성 값, 입력 명세 및 설치 ZIP 지문, 배포 버전과 교체 기록을 확인했습니다. 파일명이 같아도 오류 상태로 바뀌며 정상 파일을 선택하면 복구됩니다. 추가로 두 번의 읽기를 역순으로 완료한 12건에서 마지막 선택이 유지됐습니다.
- 최초 검사에서 설치 전 명세를 다시 선택하면 읽기 실패로 표시했습니다. 해당 형식을 구분하고 필요한 파일명과 생성 절차를 안내하도록 수정했습니다. 이후 6개 조합 모두 다시 생성하고 재검사했습니다.

| 설치 후 명세 | 출처와 검증 한계 |
| --- | --- |
| Mac 2개 | 오프라인 Python·웹 패키지를 실제로 설치한 임시 트리에서 `Installed-Pack.pyz --cyclonedx`를 실행했습니다. 두 결과 모두 [이전 Mac 검증값](assets/grade194/mac.json)과 일치했습니다. 서버 설치 상태 정보는 시험용입니다. |
| Ubuntu 4개 | 기종별 원본 패키지의 메타데이터와 Mac의 시험용 pip 행을 사용한 **합성 명세**입니다. 이후 [Ubuntu 실측 시험](ubuntu-inventory.md)에서 ARM64의 신규 설치본과 AMD64의 빌드 결과를 대조했습니다. |

[재현 기록](assets/grade199/fixtures.json)에는 결과 파일 6개의 SHA-256과 Mac에서 관찰한 설치 도구 pip 정보만 있습니다. 설치 패키지 98종의 기종별 원본과 각 설치 ZIP 안의 서버 wheel을 사용해 입력 명세와 연결하고, 두 Mac 명세의 재구성 결과가 실제 출력과 동일한지 확인합니다. 전체 재검사는 원본을 읽지만 주문·가상 서버·패키지 설치본을 새로 만들지 않습니다.

## 고지 원문과 검토 범위

- 기관용 TXT는 기존 [고지 검토본](assets/grade192/notices.json)의 지문과 원문 수를 먼저 확인합니다. 공급사 전용 머리글을 바꾸고 실제 전달 패키지의 지문과 미해결 항목을 넣습니다. 이후 본문은 줄바꿈과 공백도 유지합니다. 설치 전 CycloneDX는 이전의 [형식 검사](assets/grade192/schema.json)를 통과한 바이트 그대로입니다.
- 세 기종 모두 양쪽 설치판에서 추출한 `@img/sharp-libvips`의 기종별 npm 원본이 일치했습니다. [대조 모듈](../../scripts/portal_components/vips_inventory.py)은 발행 자료의 선언 29개, 기록된 버전 28개, 기종마다 다른 네이티브 바이너리 지문을 확인합니다. 별도 버전이 빠진 `libnsgif`는 추정하지 않습니다. 패키지별 직접 고지 5건과 별도 보충 출처를 구분하고, 두 내장 패키지의 미확인 상태를 유지합니다.
- **검토 HTML 자체는 서명 대상에 포함되지 않습니다.** 다른 승인 경로로 확인한 파일 지문과 대조해야 합니다. 상용 출하·재배포 승인, 제삼자 라이선스 검토 완료, 납품 기관 설치 환경의 무결성, 전체 구성 목록을 증명하지 않습니다. 실제 기관의 자료나 인증키를 시험에 사용하지 않았습니다.

## 기록과 원본 대조

개발 Mac의 일반 계정으로 저장소 루트에서 실행합니다. 기존 공급사 자료와 수령 도구가 있어야 합니다. `ok=true`, `profiles=6`, `orders_created=0`을 확인합니다. `browser_replayed=false`는 이전 화면 검사 기록과 현재 생성 결과를 대조했다는 의미입니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade199"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_offline_disclosure.py --media ../output --verify
```

## 변경 후 시험

화면만 바뀌었다면 아래 한 명령으로 Chrome 검사를 진행합니다. 새 PNG가 필요할 때만 `--screenshot`에 기존 폴더의 새 절대 경로를 추가합니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_offline_disclosure.py --media ../output --browser
```

공급사 발급을 변경했을 때만 아래 명령으로 6개 임시 주문과 화면을 다시 대조합니다. 서명 시험 중에는 기존 운영 주문이나 자체 서명키를 인수로 전달하지 않습니다. 명령이 완료되면 가상 주문, 임시 키, 시험용 HTML이 모두 제거됩니다.

```bash
python3.12 -ISB tests/isolated/check_signed_disclosure.py --media ../output
```

설치 후 점검 도구나 패키지 관련 로직을 변경한 경우에만 [Mac 패키지 시험 환경](installed-pack.md#도구를-변경했을-때)에서 다음을 실행합니다. Mac의 두 판은 같은 원본으로 웹 빌드를 한 번만 수행합니다. 이 명령은 다른 기종의 패키지를 실제로 설치하지 않습니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_offline_disclosure.py --media ../output --mac
```

원본이나 검토 지문이 달라지면 이전 기록을 그대로 두고 변경 내용을 별도 검토합니다. 대용량 원본을 새로 복제하지 마세요.
