# 오프라인 신규 설치 자료 수령 시험

**2026년 12월 30일 · Python 수업 서버 `3405e7cc80d5` · 표준판 및 Google 연동판 · 기관 평가용**

[전산 담당자 절차](../operations/offline-order.md) · [안내 화면 캡처](assets/grade198/guide.png) · [운영 출하 전 확인](../operations/commercial-readiness.md)

## 무엇을 확인했나요?

두 목록을 **일회용 시험 키**로 서명하고, 별도 배포하는 도구의 실제 명령으로 수령했습니다. 주문 폴더에 있는 서버 ZIP과 유지보수 ZIP은 기존 목록, 장비별 설치 패키지와 안내 페이지는 새 목록에 맞춰 대조했습니다. 새 목록은 기존 목록의 크기와 SHA-256도 포함합니다. 서명 검증 시 같은 공개키와 별도 지문을 사용했습니다.

| 시험 환경 | 표준판 | Google 연동판 | 거부 시험 |
| --- | ---: | ---: | ---: |
| [Apple Silicon Mac](assets/grade198/macos-arm64.json) | 503개 | 504개 | 14건 |
| [Ubuntu 24.04 ARM64 컨테이너](assets/grade198/ubuntu-arm64.json) | 503개 | 504개 | 14건 |
| [Ubuntu 24.04 AMD64 컨테이너](assets/grade198/ubuntu-amd64.json) | 503개 | 504개 | 14건 |

- **정상 수령 6건.** 설치판과 장비를 대조하고 `check`로 출력 폴더가 생기지 않는지 확인했습니다. `prepare` 후 서버 파일 전체를 `SHA256SUMS`와 대조하고 추가 두 파일과 디렉터리 권한을 확인했습니다. 인증을 마친 패키지의 `verify`가 내장 의존성과 서버 파일 목록의 지문을 확인했습니다.
- **조합당 7건, 총 42건을 거부했습니다.** 다른 기종, 다른 설치판, 잘못된 발행자 지문, 다른 목록에 대한 서명, 설치 패키지 한 바이트 변경, 안내 화면 한 바이트 변경, 기존 결과 덮어쓰기를 각각 거부했습니다. 실패 중간 폴더가 남지 않고 원본 바이트와 기존 준비본이 보존됐습니다.
- **[관련 시험 233건](assets/grade198/tests.json)**이 통과했습니다. 생략 0건입니다. 두 서명에 서로 다른 키를 사용한 경우, 링크·경로 중복, 복사 중 원본이나 목적지 변경, 입출력 중단, 이전 네 파일 도구의 동작을 포함합니다.
- **[오프라인 Chrome 검사](assets/grade198/browser.json)**에서 6개 페이지와 밝고 어두운 테마, 가로 320·390·768·1280px의 화면 배치 240건을 확인했습니다. 설치판과 장비가 고정됐으며 외부 요청이 없었습니다. 24개 Bash 명령의 구문과 누락·변경·링크 거부를 확인했습니다. 클립보드는 모의 허용 및 거부를 사용했습니다.
- **[담당자 문서의 Bash 명령](assets/grade198/instructions.json)** 3개를 Mac에서 실행했습니다. 발급 예시의 기종만 Mac으로 바꿨습니다. 잘못된 도구 지문, 확인 후 취소, 새 폴더 준비와 기존 경로 거부를 확인했습니다.

Ubuntu 시험은 기반 패키지를 준비할 때만 네트워크를 허용했습니다. 시험 주문과 공개키는 이후 외부 경로 연결과 네트워크가 없는 일회용 컨테이너에서 일반 계정으로 확인했습니다. 임시 서명 키는 수령 전에 제거했으며 시험용 주문, 준비본, 임시 컨테이너와 이미지는 정리했습니다. [현재 도구 목록](assets/grade198/catalog.json)에 남긴 주문 건수는 0건입니다.

**검증 한계** · 이 시험에서 서버를 설치하거나 실행하지 않았습니다. [별도 설치 시험](portal-offline.md)은 Mac 및 Ubuntu ARM64 가상 서버를 다룹니다. [실물 AMD64에서 전체 설치](history-x86.md#실물-amd64에서-점검할-순서), 실제 기관의 로그인과 교내망, 공급사의 승인 서명, 재배포 권리 확인이 남아 있습니다. 시험 자료를 기관에 전달하지 마세요.

## 기록과 도구 대조

개발 Mac의 일반 계정에서 저장소 루트를 기준으로 실행하세요. 테스트 키와 주문을 만들지 않고 기존 매체와 도구, 여섯 결과, 안내 화면과 시험 소스를 확인합니다. 마지막 결과에서 `ok=true`, `profiles=6`, `refusals=42`, `orders_created=0`을 확인합니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade198"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_offline_order.py --media ../output --verify
```

별도 보관한 인수 도구를 복구해야 할 때는 [공급사 절차](../operations/offline-order.md#공급사에서-준비할-때)에서 `catalog`를 사용한 뒤 기존 기록과 대조합니다. 도구 지문과 공급사 공개키 지문은 별개입니다.

## 변경 후 시험

화면 동작만 검사할 때는 Chrome과 Playwright가 있는 QA 환경에서 아래 명령으로 충분합니다. 새 설치를 시작하지 않습니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_offline_order_guides.py
```

수령 도구를 변경한 경우 [통합 검사](../../tests/isolated/check_offline_order.py)에서 기종별로 한 번에 하나씩 실행하세요. Ubuntu 시험은 개발 Mac의 로컬 Docker와 고정한 Ubuntu 24.04 기반 이미지가 필요합니다. 이전 AMD64 가상 서버의 설치 실패 경로를 건드리지 않습니다.

```bash
set -eu
for target in macos-arm64 ubuntu-arm64 ubuntu-amd64; do
  python3.12 -ISB tests/isolated/check_offline_order.py --media ../output --target "$target"
done
```

검토 자료가 바뀌면 이전 지문이나 서명에 맞추려고 파일을 덮어쓰지 마세요. 검토 후 새 지문과 증거를 분리하고 서명을 다시 받아야 합니다. [관련 시험 목록](assets/grade198/tests.json)의 8개 모듈은 `AUTOGRADE_ASSISTED_MEDIA`와 `AUTOGRADE_SOURCE_TEST_KITS`에 개발용 매체 폴더의 물리 절대 경로를 지정해 실행했습니다.
