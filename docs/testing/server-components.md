# R10.49.52 서버 구성 명세와 검토 화면 시험

2026년 12월 27일 Mac에서 배포 파일을 읽기 전용으로 열어 대조했다. 시험 중 설치 프로그램과 패키지 코드는 실행하지 않았다. 이전 발행물과 그 지문은 변경하지 않았다.

[검토 절차](../operations/server-components.md) · [실제 생성 결과](assets/review52/packaging.json) · [스키마 검사](assets/review52/schema.json) · [브라우저 기록](assets/review52/summary.json) · [파일 지문](assets/review52/SHA256SUMS)

[데스크톱 검토 목록](assets/review52/desktop.png) · [휴대폰 어두운 테마의 항목 상세](assets/review52/mobile-dark.png)

## 실제 설치 파일과의 대조

- [고정한 입력 목록](../../scripts/portal_intake/catalog.py)에서 설치본 여섯 개와 갱신본 한 개의 지문을 읽었다. 검사기에 포함된 기준으로 검증을 마친 바이트만 ZIP으로 열었다. 프로그램 갱신본의 서버 두 개는 각각 같은 판의 세 설치본과 일치한다.
- 여섯 설치본의 npm 배포 파일과 Python wheel 총 492건, 고유 파일 96개를 확인했다. npm은 압축 파일의 SHA-512를 잠금 파일과 비교했고, 이름과 버전은 실제 package.json 또는 METADATA에서 읽었다. 이전 목록에서 설치본에 없는 시험·선택 파일 일곱 개를 제외했다. Ubuntu ARM64 전용 다섯 파일은 지문과 실제 포함 기종을 사용했다.
- 설치본마다 Next.js·undici 내부 근거 파일 148개와 설치 시 교체하는 semver 소스 한 개를 대조했다. 내장 package.json 145개 중 버전 표기가 있는 파일은 10개였다. 나머지는 출처를 구분했다. 동일한 내부 파일 지문을 가진 서로 다른 경로를 합치지 않았다.
- 독립 npm semver, Next.js 원본에 들어 있는 파일, 설치할 때 쓰는 교체 소스를 구분했다. 자체 서버 wheel만 현재 서버의 지문을 사용하며 과거 지문은 대조 기록에 별도 표시한다. 고지문과 부분 파일의 지문은 라이브러리 전체의 해시란에 기록하지 않는다.
- 실제 설치본의 고지 원문 189개와 이전 자료 360개를 포함했다. 이전 검토본의 항목별 버전 표시를 정정한 자료만 사용한다. 설치본에 기록된 최초 목록의 지문과 정정본 지문을 모두 보존했다. 같은 이름을 구분하기 위해 항목 ID와 구성 경로를 함께 쓴다.

| 설치본 | 실제 명세에서 읽은 버전 | 이전 근거의 버전 | 미확인 | 고지문 | 검토 항목 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 표준판 Mac·Ubuntu x86-64 각 | 89 | 144 | 8 | 182 | 33 |
| 표준판 Ubuntu ARM64 | 89 | 144 | 8 | 177 | 34 |
| Google 연동판 Mac·Ubuntu x86-64 각 | 97 | 144 | 8 | 189 | 34 |
| Google 연동판 Ubuntu ARM64 | 97 | 144 | 8 | 184 | 35 |

## 검사 결과

1. 키트 내부 617개 파일과 ZIP을 다시 생성해 바이트 단위로 대조했다. 설치본별 검토 대상은 각 원본의 review.json과 일치했다. 설치·수령 및 구성 관련 Python 시험 56건을 통과했다.
2. [CycloneDX 공식 스키마의 고정 버전](https://github.com/CycloneDX/specification/tree/52dc6af1178c975df9b4e880ed34fee682daa7de/schema)에서 JSON, SPDX, JSF 세 파일의 지문을 확인했다. 오프라인 검사에서 명세서 7개가 통과했다. 형식 검증은 구성의 완전성이나 권리 검토 완료를 의미하지 않는다.
3. 네트워크를 차단한 Chrome 159에서 1440, 768, 390, 320px로 검사했다. 상단 메뉴 위치, 목록 검색·필터, 원문 경로, 키보드 복귀, 기록 다운로드·복원을 확인했다. 새 탭에 열린 7개 명세서의 JSON이 원본과 같았다. 버전·목록 지문 불일치, 누락·추가 항목, 잘못된 상태 등 9종을 거부한 후 기존 기록이 유지됐다.

## 재현

Mac 또는 Linux에서 Python 3.12로 저장소 루트에서 실행한다. 입력 폴더에는 Autograde-Server-R10.49.52, Autograde-Portal-Update-R10.49.52, Autograde-Portal-Evidence-R10.49.50-corrected에 각각 원래 ZIP이 있어야 한다. 새 경로를 선택한다. 브라우저 검사는 Playwright와 Chrome이 필요하다.

```sh
media="$(cd ../output && pwd -P)"
work="$(mktemp -d)"
work="$(cd "$work" && pwd -P)"
python3.12 -ISB scripts/build_portal_components.py --media "$media" --output "$work/review"
python3.12 -ISB scripts/build_portal_components.py --media "$media" --output "$work/review" --check
python3.12 -IB tests/isolated/check_portal_component_review.py --kit "$work/review" --evidence "$work/browser"
python3.12 -m pytest -q tests/unit/test_portal_components.py tests/unit/test_portal_intake.py
```

공식 스키마 파일은 최초에만 내려받는다. 전용 시험 환경에서 다음과 같이 확인한다.

```sh
python3.12 -m venv "$work/checker"
"$work/checker/bin/python" -m pip install 'jsonschema[format-nongpl]==4.25.1'
"$work/checker/bin/python" -IB tests/isolated/check_cyclonedx_schema.py --schemas "$work/schemas" --fetch
"$work/checker/bin/python" -IB tests/isolated/check_cyclonedx_schema.py --schemas "$work/schemas" --documents "$work/review/sbom"
```
