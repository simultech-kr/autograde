# Ubuntu 기관 수령과 설치 파일 검증 기록

[전산 담당자 안내](../operations/guided-delivery.md) · [수령 화면](assets/seat134/receive.html) · [설치 화면](assets/seat134/pages/standard-amd64-1366.png) · [휴대폰 수령 화면](assets/seat134/pages/receive-375.png)

**검토판 `ac34029ae9c2`의 전산 담당자 인수 절차를 검증했습니다.** 시험용 일회성 발행 키를 사용했습니다. 공급사 서명과 기관 운영 승인은 없습니다. 기존 설치 ZIP 네 개의 크기와 지문은 유지했습니다. 별도 지원 ZIP(216,171바이트)에 환경 점검기, 설치 지원 도구, 설치판 판별기와 판별 안내서 네 개가 들어갑니다. 담당자에게는 선택한 안내서 하나만 풀립니다.

## 시험 범위

| 대상 | 통과 기준과 결과 |
| --- | --- |
| Mac ARM64에서 표준판 [amd64](assets/seat134/delivery/standard-amd64/summary.json) · [arm64](assets/seat134/delivery/standard-arm64/summary.json), Google 연동판 [amd64](assets/seat134/delivery/google-amd64/summary.json) · [arm64](assets/seat134/delivery/google-arm64/summary.json) | 판별로 실제 임시 서명을 검증하고 새 폴더에 파일 9개를 준비했습니다. 별도 지문 오류, 로그인 방식·CPU 불일치, 종전 서명, 변경·누락·링크, 기존 폴더와 원본 내부 출력 등 총 68건을 거부했습니다. 설치 파일 비교는 CPU가 같은 두 판에서 실행했습니다. |
| Ubuntu 24.04 x86-64 [표준판](assets/seat134/linux/standard-amd64/summary.json) · [Google 연동판](assets/seat134/linux/google-amd64/summary.json) | Mac에서 x86-64 컨테이너로 두 판을 순서대로 실행했습니다. OpenSSH 준비 단계에만 네트워크를 사용했습니다. 시험에서는 호스트 공유 경로·Docker 소켓·네트워크 없이 수령, 압축 해제와 실제 wheel 설치를 진행했습니다. 원본 및 설치 패키지의 변경 4건을 거부하고 원상 복구 후 다시 통과했습니다. |
| 설치 후 검사 | 원래 설치 도구의 `prepare`로 받은 원본을 사용했습니다. 모의 설치 기록과 별도 환경에 설치한 실제 패키지에서 각 판의 원본 464개와 Python 패키지 파일 297개를 대조했습니다. 두 OS 모두 서버를 기동하지 않았습니다. 실제 설치·수업·백업 인수와 구분합니다. |
| [오프라인 Chrome](assets/seat134/pages/summary.json) | 수령 화면 기본·확장 상태와 네 설치 안내서에서 320·375·560·768·820·1024·1366px, 밝은·어두운 테마 총 84개 조합을 검사했습니다. 외부 요청 0건, 가로 넘침 없음, 선택과 명령 일치, 키보드 이동, 복사 허용·거부 모의 시험을 통과했습니다. |
| [회귀시험](assets/seat134/tests/summary.json) | 11개 모듈 407건 통과, 누락·실패·오류 0건. 신뢰 경로와 설치 기록, 읽는 중 원본 교체, 준비 직전 대상 경로 생성, 중복 인자와 서명 없는 발행 거부를 포함합니다. |
| [기록 불일치](assets/seat134/rejections/summary.json) | 검증 기록과 정리 기록을 함께 바꾼 경우, 잘못된 네트워크·파일 수·모듈·화면 결과 등 11건을 메모리에서 바꿔 모두 거부했습니다. 원본 기록은 그대로 유지했습니다. |

설치 프로그램 전체의 신뢰나 기관 보안 적합성을 보장하지 않습니다. 웹 빌드와 의존성, Python 캐시 내용, 계정·데이터·기동 여부는 이번 파일 검사 범위 밖입니다. [이전 Ubuntu 수업 시험](ubuntu-course-readiness.md), [장애 복구 시험](ubuntu-install-recovery.md)과 [현장 인수 조건](../operations/commercial-readiness.md)을 함께 확인하세요.

## 기록만 대조

개발 저장소 루트에서 실행합니다. 공급사 원본 `../output`과 검토된 독립 수령 폴더가 필요합니다. 대용량 설치 ZIP을 새로 만들거나 가상 장비를 시작하지 않습니다. 수령 도구가 없으면 [공급사 준비](../operations/guided-delivery.md#공급사에서-한-기관분-준비)를 따르세요.

```bash
set -eu
media=../output
catalog="$media/Autograde-Ubuntu-Intake-ac34029ae9c2"
records=docs/testing/assets/seat134
shasum -a 256 -c "$records/source.sha256"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB tests/isolated/check_guided_records.py \
  --media "$media" --catalog "$catalog" --records "$records"
```

`delivery=4`, `linux=2`, `tests=407`, `views=84`, `rejected=72`, `scratch_removed=true`와 `production_approved=false`를 확인합니다. 이 기록은 일관성 검사에 쓰이며 자체 서명은 없습니다. 아래 파일 지문과 발행자의 공개키 지문은 서로 다릅니다.

| 검토 대상 | SHA-256 |
| --- | --- |
| 독립 폴더의 `SHA256SUMS` | `2a7aa906ae403717483f263a55ab4efd176ecb918067f785db326bbf6fe1c4a7` |
| `delivery.json` | `c08660f4bae5f8655eb79e2ab99e12c54ee6125a3002de78de66a2440bfdf1c0` |
| `Receive.pyz` | `2b940ab715e5d2a4f557e4f55596544602f64dda84f220bfd510d625c5a3ac37` |
| `Autograde-Tools-ac34029ae9c2.zip` | `2bb3da2d2feb97f9dc3cc94a95030fc7750286ff8f952bf287487dc3f83a7ef2` |

## 새로 시험할 때

위 명령에서 지정한 `media`와 `catalog`를 사용합니다. 검토한 구성과 지문이 다르면 원본과 수정 내용을 먼저 확인하세요. 기존 기록에 덮어쓰지 마세요. 새 검증은 Mac ARM64의 Python 3.12 시험 환경에서 진행했습니다. 첫 두 명령은 pytest 및 Playwright와 Chrome, 서명 시험은 OpenSSH와 uv가 필요합니다. 화면만 수정하면 화면 시험만 진행할 수 있습니다.

```bash
set -eu
umask 077
run=$(mktemp -d "$PWD/build/intake.XXXXXXXX")
py=.cache/asgi-acceptance/bin/python
"$py" -IB tests/isolated/check_guided_units.py --media "$media" --output "$run/tests"
"$py" -IB tests/isolated/check_guided_pages.py --media "$media" --catalog "$catalog" --output "$run/pages"
python3.12 -ISB tests/isolated/check_guided_delivery.py --media "$media" --catalog "$catalog" --output "$run/delivery"
```

두 판의 x86-64 시험에는 기존 [검증용 빌더](ubuntu-course-readiness.md)와 로컬 Docker가 필요합니다. 준비 단계가 끝나야 임시 서명이 생성됩니다. 설치 시험용 컨테이너와 별도로 준비한 이미지가 제거됐는지 마지막 출력을 확인하세요. 전체 재시험을 마친 경우 아래 두 대조 명령까지 실행합니다.

```bash
python3.12 -ISB tests/isolated/check_guided_linux.py --media "$media" --catalog "$catalog" \
  --work build/fresh80-amd/builder3 --output "$run/linux"
python3.12 -ISB tests/isolated/check_guided_records.py --media "$media" --catalog "$catalog" --records "$run"
python3.12 -ISB tests/isolated/check_guided_rejections.py --media "$media" --catalog "$catalog" \
  --records "$run" --output "$run/rejections"
```

## 저장 공간

[자동 정리](../operations/build-storage.md#기관-수령-시험)는 각 수령·설치 대조·회귀시험에서 성공 기록과 파일 목록을 다시 확인하고 해당 회차의 임시 폴더만 지웁니다. 한 조합의 정리를 확인해야 다음 조합을 시작합니다. `scratch_removed`가 참이 아니면 작업 파일을 보존하고 점유와 실패 원인을 확인하세요. 서명에 사용한 임시 개인키를 보관하지 않습니다.

서버 설치 ZIP 네 개의 총 논리 크기 651,323,122바이트는 상시 보관 사본을 만들지 않은 분량입니다. 실제 디스크 회수량에 더하지 않습니다. 별도로 개발용 [캐시 시험 4건](assets/seat134/storage-tests/summary.json)을 통과한 뒤 [24시간 이상 된 웹 캐시 61개](assets/seat134/web-cache.json)를 정리했습니다. 논리 크기 156,108,784바이트, 전후 파일시스템 여유 변화는 +156,057,600바이트입니다. 기존 웹 빌드와 테스트 실패 기록은 보존했습니다.

마지막으로 [수령 도구 사본·화면 사본과 임시 로그 10개](assets/seat134/cleanup/summary.json)의 대조를 끝내고 546,338바이트를 정리했습니다. 이 단계의 실제 여유 공간 변화는 측정하지 않았습니다. 독립 수령 도구 원본과 검증용 화면은 보존했습니다.
