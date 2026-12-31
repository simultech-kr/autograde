# 운영 이력판 설치 도우미 검증

**2026년 12월 30일 · 대상 서버 3405e7cc80d5 · 기관 검토용**

[전산 담당자 사용법](../operations/history-desk.md) · [Mac 설치·갱신·복귀](operations-install.md) · [출하 전 남은 항목](../operations/commercial-readiness.md)

## 검증한 범위

| 대상 | 결과 |
| --- | --- |
| [자동 시험](assets/grade189/tests.json) | 17개 파일, 404건 통과, 건너뜀 0건. 아래 도구별 시험과 구판 회귀 시험 포함. 도구·설치 ZIP 누락, 업데이트 버전 혼합, 다른 판 선택, 서명 불일치와 기존 경로 덮어쓰기 거부 확인 |
| 자료 인수 | [Apple Silicon Mac](assets/grade189/intake-macos.json), Ubuntu 24.04 [ARM64](assets/grade189/intake-arm64.json)와 [AMD64](assets/grade189/intake-amd64.json). 환경별 두 설치판, 신규와 갱신 준비를 합쳐 12개 조합. 임시 키로 합성 주문을 서명하고 안내 화면의 Bash 명령을 실행. 표준판 501개, Google 연동판 502개와 갱신 준비 파일 5개를 원본과 대조. 지문 불일치와 기존 폴더 재사용을 거부하고 주문과 준비 파일 보존 확인 |
| [최종 도우미 ZIP](assets/grade189/desk.json) | 실제 전달할 도우미 ZIP을 임시 폴더에 풀고 Chrome에서 확인. 320~1366px 10개 너비와 두 테마, 설치판·운영체제·작업 조합 320개, 연결 범위별 현장 화면 80개. 직전 판 지문에 따른 판 선택, 갱신 완료 판정, 탭 전환, 오류 후 재입력, 복사 실패 시 선택, 뒤로 이동, 재검사와 인쇄 직전 만료 확인 |
| 개별 안내 | [인수 화면](assets/grade189/intake-guide.json) 64개와 [현장 화면](assets/grade189/site-guide.json) 64개. 판별로 잘못된 결과 8건과 진행 파일 10건을 거부. 외부 요청 0건. 저장한 이전 기록은 참고용으로만 열림 |
| [신규 설치 중단 점검](assets/grade189/inspect.json) | 두 버전의 실제 설치 ZIP 네 개와 합성 설치 중단 기록을 조합. 판별로 8개 상태를 대조하고 원본·시험 설치 사본이 변경되지 않은 것을 확인. 이 표의 404건과 중복되는 시험이 있으므로 합산하지 않음 |

모든 서명 주문은 시험용입니다. 시험 종료 후 임시 키·주문·준비본과 시험 컨테이너 이미지를 정리했습니다. Ubuntu에서는 빈 컨테이너의 의존성을 준비할 때만 네트워크를 사용했습니다. 인수 중 호스트를 마운트하지 않았으며 서버를 설치하지 않았습니다. 운영 이력판의 [AMD64 설치 시험 상태](history-x86.md)와 [기종별 전달 파일 대조](history-supply.md)를 확인하세요. 이전 AMD64 가상 서버의 [설치와 점검 중단 기록](readiness-delivery.md#amd64-설치-중단과-재시험)은 별도로 보존했습니다.

브라우저에서는 [Mac 설치 시험](operations-install.md)의 두 설치판에서 수집한 내부·HTTPS 경로별 응답 상태를 사용했습니다. 실패 응답은 합성했습니다. 교내망이나 실제 학생의 접속을 확인한 결과로 쓰지 마세요. 후속 [Ubuntu ARM64 가상 서버 시험](history-ubuntu.md)에서는 실제 설치와 복구 후의 현장 명령 결과도 확인했습니다. AMD64 서버 설치, 실제 기관 Google 계정, 실물 좌석 교대와 동시 접수, 재배포 조건과 공급사 서명은 추가 확인이 필요합니다.

## 파일과 기록 대조

검증 당시 저장소 루트에서 실행합니다. 원본 매체가 없으면 앞의 두 명령으로 기록과 검사 프로그램을 확인할 수 있습니다. 서명 주문, 설치본, 가상 서버를 새로 만들지 않습니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade189"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
media="$(cd ../output && pwd -P)"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/build_history_desk.py --media "$media" \
  --output "$media/Autograde-Portal-Desk-3405e7cc80d5" --check
```

마지막 명령은 설치 ZIP 두 개와 갱신 도구, 발행 전 인수 자료, 설치 중단 점검, 현장 점검, 통합 ZIP과 그 내용을 대조합니다. `verified=true`, `reviewed_installers=2`, `orders_created=0`과 [기록한 지문](assets/grade189/desk.json)을 확인하세요. `delivery_signature_checked=false`는 이 단계에서 기관 주문의 서명을 검사하지 않았다는 뜻입니다. 원본 코드와 갱신 전 판을 확인할 때는 [이전 판과 새 판 비교](operations-install.md#기록과-배포-파일-대조)도 진행하세요.

## 변경 후 검사

도우미 화면만 바뀌었다면 Chrome 검사를 실행하세요. 새 작업 사본을 시험할 때는 아래 명령의 `--output`을 생략합니다. 임시 폴더에만 생성한 뒤 정리합니다. 이미 보존한 매체에 새 파일을 덮어쓰지 마세요.

```bash
media="$(cd ../output && pwd -P)"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_history_desk.py \
  --media "$media" --output "$media/Autograde-Portal-Desk-3405e7cc80d5"
```

개별 인수·현장 화면을 변경한 경우에만 해당 명령을 사용합니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_history_handoff.py --media ../output --arch guide
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_history_site_guide.py --media ../output
```

인수 도구를 다시 만들거나 설치 파일 수가 바뀌면 새 판의 원본과 지문을 먼저 확인하세요. 아래 시험은 임시 서명과 합성 주문을 만듭니다. 전용 Mac에서 `macos`로 먼저 확인하고 검증한 Ubuntu 컨테이너 이미지가 있는 경우에만 `arm64`, `amd64`를 각각 실행합니다. Ubuntu 인수용 컨테이너와 실제 설치용 가상 서버는 별개입니다.

```bash
python3.12 -ISB tests/isolated/check_history_handoff.py --media ../output --arch macos
```

원본 제작 도구는 [인수](../../scripts/build_history_delivery.py), [설치 중단 점검](../../scripts/build_history_inspect.py), [현장 점검](../../scripts/build_history_site.py), [통합 도우미](../../scripts/build_history_desk.py) 순서로 확인합니다. 실제 수업 자료와 운영용 서명키는 재시험에 사용하지 마세요.
