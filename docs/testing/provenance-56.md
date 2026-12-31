# 배포 원본과 추가 증거 검증 · R10.49.56

[담당자용 사용 안내](../operations/server-sources-56.md) · [설치·복원 기록](first-class-release.md) · [검토 자료 지문](assets/provenance56/SHA256SUMS)

**2026년 12월 27일 내부 시험 결과** · 기존 목록 43건을 모두 실제 파일 또는 원본 자료와 대조했습니다. 그중 43건에 확인이 더 필요합니다. 원본 목록의 SHA-256은 `f73c00db5e9d3050015f9b8b64c4603cb63b3a8f029b69f02c537689d283c588`로 유지했습니다. 출처 자료의 782개 원본과 별도 보완 보고서 4개를 함께 열 수 있습니다.

## 우선 검토할 사항

| 분야 | 확인한 내용 | 담당자가 추가로 확인할 내용 |
| --- | --- | --- |
| [웹과 자체 서버 26건](assets/provenance56/web/README.md) | React 패키지 11개의 소스와 원래 명세 127개가 같은 버전의 작업본과 일치합니다. 기존 기록과 직접 대조한 웹 파일은 항목별 합계 152개입니다. 원문이 연결된 20건의 실제 고지 위치를 남겼습니다. | SWC 빌드의 실제 링크 목록과 두 소스맵의 해당 버전용 원문, 고지 범위, 자체 서버의 계약상 권한 |
| [Python 7건](assets/provenance56/python/README.md) | 두 설치 유형의 ZIP 12개에서 대상 wheel, 소스 배포물과 동봉 고지를 확인했습니다. pyasn1-modules의 고지 본문이 BSD-2-Clause 기준 본문과 같습니다. | 기관 환경에서의 링크, 공급자 수정과 함께 배포할 자료 |
| [브라우저 실습 6건](assets/provenance56/browser/README.md) | 설치판과 갱신 프로그램 안의 실습 ZIP, 런타임 파일 5개, 빌드 설정 및 패치 경로를 대조했습니다. | 정적 객체의 독립 버전 및 실제로 사용한 링크와 패치 기록 |
| [이미지 처리 4건](assets/provenance56/image/README.md) | 원본 28개와 별도 비교본 하나, 패치 5개를 확인했습니다. Ubuntu ARM64 컨테이너와 AMD64 에뮬레이션에서 실제로 불러온 libvips 8.18.7의 경로와 파일 지문을 대조했습니다. | macOS의 실제 로드 경로, 공급자 빌드 옵션, 고지와 대응 소스 범위 |

대조 자료는 [웹](assets/provenance56/web/report.json), [Python](assets/provenance56/python/report.json), [브라우저](assets/provenance56/browser/report.json), [이미지](assets/provenance56/image/report.json)에 보존했습니다. 이전 버전의 고지만 있는 항목, 버전이 확인되지 않은 내장 코드 또는 경로 표지만 있는 항목을 승인으로 처리하지 않았습니다.

## 업무 화면

[검색·필터 예시](assets/provenance56/screen/filter-1440.png) · [상세 화면](assets/provenance56/screen/detail-1440.png) · [모바일 어두운 테마](assets/provenance56/screen/detail-375.png) · [Chrome 검사 결과](assets/provenance56/screen/report.json)

- **레이아웃** · Chrome 159 오프라인에서 19개 화면 폭, 두 테마와 세 탭의 114개 조합을 검사했습니다. 대표 팝업 152개 조건과 검토 항목 43건의 PC·모바일 상세 화면을 모두 확인했습니다. 메뉴 이동, 외부 통신, 화면 오류는 없었습니다.
- **적용 범위** · 배포판 7개와 분야 4개의 28개 조합, 패키지·배포 파일 팝업 103개와 로컬 링크 348개를 확인했습니다. 선택한 설치판의 항목을 열고 돌아온 뒤 필터 상태를 검사했습니다.
- **저장** · 로컬 HTML에서 직접 TXT를 열어 기존 화면을 잃는 문제를 수정했습니다. 개별 저장 43건은 자동 연속 다운로드 제한을 고려해 최소 650ms 간격으로 시험했습니다. 합본 8개는 해당 화면의 목록과 순서, 개별 원문 바이트를 비교했습니다. CSV에서 수식으로 해석될 수 있는 셀도 확인했습니다.
- **서명과 구분** · 일회성 시험 키로 한 항목을 검토한 별도 보고서는 대기 42건을 표시했고, 회신 원문을 바꾸면 거절했습니다. 개인키와 원문은 포함하지 않으며 서명 회신을 적용한 비공개 보고서는 ZIP으로 생성하지 않습니다. [보완 자료 검사](assets/provenance56/checked.json)의 실물에는 서명이나 시험 회신이 없습니다.

## 재현

1. [원본 ZIP과 보완 자료 확인](../operations/server-sources-56.md#3-원본과-보완-자료-대조)을 실행하세요. 네 분야의 실제 파일 재분석은 위 표의 각 재현 절차를 사용합니다. 보완판 빌드 자체는 고정한 보고서와 원본 ZIP을 사용하며 공급자에게 네트워크 요청을 보내지 않습니다.
2. 저장소 루트에서 Python 3.12, Playwright 및 Chrome이 준비된 전용 시험 환경으로 [화면 검사](../../tests/isolated/check_provenance56.py)를 실행합니다. 설치 서버나 학생 계정은 필요하지 않습니다.

```bash
run="$(mktemp -d)"
python3.12 -IB tests/isolated/check_provenance56.py \
  --kit "$(cd ../output && pwd -P)/Autograde-Provenance-R10.49.56" \
  --output "$run/screen"
```

3. [회귀 시험 기록](assets/provenance56/tests.txt)에서 검증용 캐시와 배포 자료를 확인합니다. 이번 시험에서는 신규 85건과 기존 408건을 합쳐 493건이 통과했습니다. 캐시가 없는 환경에서는 실물 시험이 생략될 수 있으므로 생략 여부도 확인하세요.

추가 근거의 범위는 기존 서버 검토 목록입니다. 전체 제품의 완전한 구성 명세, 실제 기관의 설치·하드웨어 검증, 서명 키 운영, 최종 법무 검토와 판매 승인은 [출시 점검표](../operations/commercial-readiness.md)에 별도로 남깁니다.
