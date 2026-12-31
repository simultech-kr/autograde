# 기관 설치 도우미와 공급사 전달 화면 검증

**2026년 12월 30일 · 검토판 `e0d6c0c18db4` · macOS · CPython 3.12 · Chrome 159**

[전산 담당자 사용법](../operations/portal-desk.md) · [설치 화면](assets/grade183/desk.png) · [기관 도입 전 확인](../operations/commercial-readiness.md) · [기존 설치·갱신 기록](readiness-delivery.md)

## 확인한 동작

| 검사 | 이번 결과 |
| --- | --- |
| [패키지](assets/grade183/package.json) | 원본 3개에서 필요한 파일만 선택했습니다. 통합 ZIP은 197,307바이트, 9개 파일입니다. 서버, 주문서 서명, 개인키와 공급사 화면을 담지 않습니다. |
| [자동 시험](assets/grade183/verified-tests.json) | 13개 파일에서 217건 통과, 생략 없음. 양쪽 판에 일회용 서명으로 만든 시험용 전달 자료를 사용했습니다. 공개키 지문 불일치, 다른 판, 잘못된 도구, 기존 경로, 중단된 설치, 이전 자료의 혼용을 점검했습니다. |
| [전산 담당자 화면](assets/grade183/browser.json) | 320~1366px 10개 너비와 두 테마에서 선택 화면 320개, 현장 점검 80개를 검사했습니다. 키보드 이동, 복사 실패, 판 선택 유지, 돌아가기 취소, 다른 판 결과 거부, 인쇄 전 만료를 확인했습니다. |
| [공급사 화면](assets/grade183/supplier-browser.json) | 40개 조합에서 상세 목록을 열고 닫아 가로 넘침을 확인했습니다. 로컬 링크 6개를 대조하고 도우미로 이동한 뒤 실제 다운로드 ZIP의 SHA-256도 대조했습니다. 외부 요청은 두 화면 모두 0건입니다. |
| [발행 전 대조](assets/grade183/supplier.json) | 설치판 두 개와 갱신 ZIP, 도우미와 인수 목록, 좌석별 안내·목록 4쌍이 일치했습니다. 좌석 실행 파일 자체는 이번 검사 범위에 포함하지 않았습니다. |

**시험 범위** · 두 운영체제용 명령을 Mac의 Bash에서 실행했습니다. 현장 화면에는 [이전 설치 점검 기록](readiness-delivery.md)을 사용했습니다. 브라우저 시험 중 실제 서버를 기동하거나 외부에 접속하지 않았습니다. 별도 [AMD64 설치 시험](readiness-delivery.md#amd64-설치-중단과-재시험), 실제 교내망과 사용자 장비 검증, 발행자 서명, 배포권·기관 승인이 각각 필요합니다.

## 기록과 배포 파일 대조

저장소 루트에서 실행합니다. 같은 입력을 다시 설치하거나 검증용 사본을 만들지 않습니다. 인수 목록과 통합 도우미의 지문까지 맞아야 판별 구성 목록을 출력할 수 있습니다.

```bash
set -eu
evidence="$PWD/docs/testing/assets/grade183"
media="$(cd ../output && pwd -P)"
(cd "$evidence" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$evidence/source.sha256"
(cd "$media" && shasum -a 256 -c "$evidence/media.sha256")
python3.12 -ISB scripts/check_portal_supplier.py --media "$media" --check-index
```

`media_verified=true`, `seat_guides_checked=4`와 `index_sha256`을 [공급사 검증 기록](assets/grade183/supplier.json)과 대조합니다. `orders_created=0`이고 `production_approved=false`입니다. 아래 명령은 별도 기록 파일을 만들지 않습니다.

```bash
python3.12 -ISB scripts/check_portal_supplier.py --media ../output --inventory standard
python3.12 -ISB scripts/check_portal_supplier.py --media ../output --inventory google
```

- 각 JSON 출력 전체의 SHA-256은 `inventory_sha256`에 있습니다. 표준판과 Google 연동판의 고정 Python 목록은 각각 14건과 22건이며 CPython 3.12의 조건에 맞는 항목은 12건과 20건입니다.
- 공통 웹 잠금 파일의 98개 항목에는 개발·플랫폼 선택 항목이 포함됩니다. Next.js 16.4.6 내부 `semver@7.3.2`를 `semver@7.8.6`으로 교체하는 파일, 서버 wheel과 실습 자료 고지 14건의 위치와 지문도 확인합니다.
- 이 목록은 검토한 설치 ZIP의 구성 근거입니다. 설치 후 OS·채점 컨테이너와 종속 패키지 내부의 모든 코드까지 확인한 전체 SBOM이나 배포권 승인은 별도입니다.

## 변경 후 재시험

문서만 바뀌었다면 위 대조로 충분합니다. 도우미 화면을 검증할 때만 Playwright가 있는 Python 3.12 환경과 Chrome을 사용합니다. 임시 폴더에서 ZIP을 풀어 검사하고 완료 후 제거합니다. `--output`을 생략하면 도구도 임시 폴더에서 조립하므로 공급사 원본에 쓰지 않습니다.

```bash
python3.12 -IB tests/isolated/check_portal_desk.py --media ../output \
  --output ../output/Autograde-Portal-Desk-e0d6c0c18db4
```

도우미 또는 공급사 화면이 **아직 없는 새 매체**를 준비할 때만 아래 두 명령을 해당 순서로 실행합니다. 원래 인수 도구와 ZIP, 현장 점검 도구 2판 ZIP, 중단 점검 도구 ZIP, 두 설치 ZIP과 갱신 매체가 필요합니다. 공급사 화면에는 검토한 좌석 안내서와 목록도 필요합니다. 기존 경로는 덮어쓰지 않습니다.

```bash
python3.12 -ISB scripts/build_portal_desk.py --media ../output \
  --output ../output/Autograde-Portal-Desk-e0d6c0c18db4
python3.12 -ISB scripts/check_portal_supplier.py --media ../output --create-index
```

도구 ZIP이 변경되면 기록된 지문이 맞지 않아 기존 판 공급사 검사가 중단됩니다. 새 지문으로 임의 교체하지 말고 별도 버전에서 두 설치판, 전달 파일과 브라우저 검증을 다시 진행하세요. [이전 시험 사본 정리와 복구](../operations/build-storage.md#구버전-시험-사본을-정리했을-때)를 참고하세요.
