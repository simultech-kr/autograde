# R10.49.53 출처와 검토 기록 시험

[운영 절차](../operations/server-sources.md) · [검토 화면](assets/sources53/browser/overview.png) · [작은 화면의 상세 근거](assets/sources53/browser/detail.png) · [기록 지문](assets/sources53/SHA256SUMS)

2026년 12월 27일 내부 시험판의 설치 6종과 갱신 1종을 조사했다. 합성 서명 시험은 실제 공급자 회신에 포함하지 않았다. [실제 회신 집계](assets/sources53/receipts.json)는 확인한 회신 묶음 0개, 검토 필요 43건이다. 재배포·출시 승인과 전체 구성요소 명세의 완전성은 확인되지 않았다.

| 자료 | SHA-256 |
| --- | --- |
| Autograde-Sources-R10.49.53.zip | `6f87ab4a372186216731276d877621f4fbcb4e5fb31af0480e79b63594142fa4` |
| 검토 목록 index.json | `43d09cb7bdeb5e15b72fe4c71cda9c30ab86da1108e48f278f43e9ddf46b6842` |
| 기존 검토 ZIP | `8e88df6be88b74eab7978f33bb6553d88d46c2c6a6c36e3b42e63f3bbcd2329c` |

[생성](assets/sources53/built.json) 후 다른 수집본으로 [바이트 단위 대조](assets/sources53/compared.json)를 수행했다. [수령 검사](assets/sources53/audit.json)도 검토 ZIP, 원문 738개, 해제본과 실제 배포 파일 7개의 일치를 확인했다. ZIP 크기는 3,295,369바이트다. 이전 발행본을 수정하지 않았다.

## 검토 범위

| 설치 환경 | 표준판 검토 항목 / 패키지 | Google 연동판 검토 항목 / 패키지 |
| --- | --- | --- |
| Mac ARM64 | 33 / 78 | 34 / 86 |
| Ubuntu AMD64 | 33 / 78 | 34 / 86 |
| Ubuntu ARM64 | 34 / 78 | 35 / 86 |

같은 파일을 여러 설치본이 공유하므로 열을 합산하지 않는다. 실제 외부 패키지는 96개다. 검토 대상 43건은 개별 패키지 17건, 상위 패키지에 포함된 코드 18건과 서버에 포함된 파일 8건이다. 갱신 ZIP은 이 중 서버 관련 8건을 포함한다.

- npm 72개에서 레지스트리 서명 119개가 일치했다. 61개는 만료일이 없는 고정 키, 11개는 기한이 지난 키다. 별도 빌드 증명은 39개에서 확인했다.
- wheel 24개에서 파일명·크기·지문이 일치했다. 12개는 지정된 게시자 증명도 확인했다. 전체 96개 중 45개에는 추가 빌드·게시 증명이 없다.
- 웹 5건은 Next.js의 글꼴 모듈과 관련 데이터, 독립 설치 및 내장된 client-only 두 건, server-only와 unistore다. Ubuntu ARM64용 5건은 libvips·sharp·SWC, cffi와 cryptography다. 상위 패키지의 증명은 하위 코드의 개별 증명으로 집계하지 않았다.
- [내부 담당자 검토](../operations/source-responses.md)는 독립된 임시 서명자 두 명으로 확인했다. 다른 목록, 바뀐 회신, 서명·키 불일치, 겹치는 항목, 출력 경로 충돌을 거부했다. 원문·원문 파일명·개인키·서명 묶음은 상태 화면이나 출력 보고서에 포함하지 않았다.

## 반복 검사

[브라우저 시험](assets/sources53/browser/report.json)은 네트워크가 꺼진 Chrome 159에서 원본 화면과 합성 회신 보고서를 확인했다. 너비 320~1440px 11종과 밝은·어두운 테마에서 상단 메뉴 위치, 열 맞춤, 검색과 필터 복원, 키보드 열기·닫기, 초점 복귀를 확인했다. 각 화면에서 상세 창 146개와 서로 다른 로컬 링크 214개를 확인했다. 외부 요청과 화면 오류는 0건이었다.

[실행 결과](assets/sources53/checks.json)에 검사 범위를 기록했다. [출처 검사](../../scripts/build_portal_sources.py) 관련 테스트와 기존 수령·설치본 검토 테스트 450건이 통과했다. Python 3.12 검증 환경에 pytest를 준비하고 [수집 및 생성 절차](../operations/server-sources.md)에서 설정한 경로를 사용한다.

```sh
export AUTOGRADE_SOURCE_TEST_KITS="$media"
export AUTOGRADE_SOURCES_KIT="$kit"
export AUTOGRADE_SOURCES_SHA256="$pin"
export AUTOGRADE_FOLLOWUP_CACHE="$cache"
export AUTOGRADE_ARM_NODE_CACHE="$cache/arm-node"
export AUTOGRADE_REGISTRY_EVIDENCE="$cache/registry"
"$py" -m pytest -q tests/unit/test_followup_arm_*.py \
  tests/unit/test_followup_audit.py tests/unit/test_followup_dossier.py \
  tests/unit/test_followup_npm_origins.py tests/unit/test_followup_registry.py \
  tests/unit/test_followup_report.py tests/unit/test_followup_responses.py \
  tests/unit/test_portal_components.py tests/unit/test_portal_intake*.py tests/unit/test_access_release.py
```

브라우저 시험은 Playwright와 Chrome이 있는 별도 환경에서 실행한다. 임시 키·문서는 종료 시 삭제된다.

```sh
python3.12 -IB tests/isolated/check_portal_sources.py --kit "$kit" --output "$work/browser"
```
