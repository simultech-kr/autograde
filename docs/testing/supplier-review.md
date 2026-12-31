# 학교 설치본의 고지와 새 포털 후보판 대조

2026년 12월 31일 · [공급사 사용 절차](../operations/supplier-review.md) · [학교 구성 명세](school-evidence.md) · [포털 후보판 시험](classwork-protection.md) · [출하 판단](../operations/commercial-readiness.md#현재-출하-판단)

**검토용 자료만 발행했습니다.** 학교 설치본 `3d1ca87cd4ba`의 포털 구성 6개와 새 후보판 `7e38d1d20d87`의 서버 ZIP 2개를 읽었습니다. 기존 학교 수령본, 발급 대장, 검증 지문을 변경하지 않았습니다. 학교용 설치판과 채점기를 새로 발급하거나 실서버에 프로그램을 설치하지 않았습니다.

## 실물 파일에서 확인한 범위

[생성 기록](assets/grade217/review.json)의 HTML은 937,711바이트입니다. 이 파일 안의 단일 ZIP은 653,301바이트입니다. ZIP에는 검토용 원문 256개, 질문 초안 5개, 판별 기록 `evidence.json`, 안내문과 지문 목록이 있습니다. 553개의 문서 참조가 모두 해당 원문에 연결됩니다. 압축 원문을 읽을 때와 저장할 때 같은 바이트를 사용합니다.

| 배포 대상 | Rust 패키지 경로¹ | Git 소스 파일 | 이미지 라이브러리 표식² | 버전 표식 | 함수 정의 | 소스 문구 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Mac ARM64 | 256 | 7 | 29/29 | 6 | 27 | 23 |
| Ubuntu AMD64 | 262 | 7 | 23/29 | 4 | 3 | 22 |
| Ubuntu ARM64 | 259 | 7 | 23/29 | 4 | 3 | 22 |

1. 표준판과 Google 연동판의 같은 기종을 대조하고 Rust 패키지 이름·버전별로 한 번씩 셌습니다. 세 기종 합집합 265개 중 발행 패키지의 원문이 195개, 저장소 참고가 68개, 원문 미확인이 2개입니다. 참고 중 11개는 버전이 달라 따로 표시했습니다. `parcel_sourcemap 2.1.1`, `swc_sourcemap 10.0.2`의 적용 원문은 추가 확인이 필요합니다.
2. 세 가지 근거 중 하나 이상 관찰한 수입니다. 항목별 숫자는 중복됩니다. Ubuntu에서 `cgif`, `libffi`, `fribidi`, `highway`, `proxy-libintl`, `zlib-ng`는 지정한 표식을 찾지 못했습니다. libnsgif의 함수 정의를 찾았지만 정확한 포함 버전은 확인하지 못했습니다. 대상 바이너리를 실행하지 않았으며 이 결과로 전체 링크 목록을 확정할 수 없습니다.

### 컴파일러와 이미지 처리 자료

[컴파일러 검사](../../scripts/school_review/swc.py)는 실제 npm 파일과 내부 바이너리 지문을 대조하고, 파일에 남은 경로를 당시 Cargo.lock과 연결합니다. 레지스트리 패키지 외에 `mdxjs 1.0.4`가 추가로 관찰됐습니다. [발행 커밋의 패키지 정보](https://raw.githubusercontent.com/vercel-labs/mdxjs-rs-turbopack/07688e832d27f04628f77793ad21b35021cd4efb/Cargo.toml)와 [원본 고지](https://raw.githubusercontent.com/vercel-labs/mdxjs-rs-turbopack/07688e832d27f04628f77793ad21b35021cd4efb/license)를 [소스 압축본의 지문과 일곱 파일](assets/grade217/mdxjs.json)으로 확인했습니다. 커밋과 파일명, 원본 소스 지문의 일치까지만 확인합니다. 컴파일 결과 재현은 범위 밖입니다.

[이미지 처리 검사](../../scripts/school_review/images.py)는 기종별 링크 대상과 바이너리의 버전 문자열·함수 정의를 확인합니다. 소스 문구는 검토한 원본 중 한 구성 요소에서만 찾은 긴 문자열과의 일치 건수입니다. 그 문구가 남은 이유나 해당 코드의 실제 호출 여부는 판단하지 않습니다. [기존 소스 자료](school-evidence.md#실제로-대조한-자료)와 함께 검토하세요.

### 간접 의존성 및 새 후보판

- [경계 패키지 검사](../../scripts/school_review/markers.py)는 `client-only` 독립본 및 Next.js에 들어간 `client-only`와 `server-only`의 파일 9개를 포함 위치별로 구분합니다. 원문의 적용 범위가 확인된 사본은 없습니다.
- `@next/env`에 대해 보관했던 JavaScript 재현 기록, `dotenv`와 `dotenv-expand`의 출처, `saxes`의 배포 파일 5개와 발행 커밋의 LICENSE 및 AUTHORS를 대조했습니다. 출처가 확인된 참고 자료는 패키지 안에서 직접 확인한 고지 수에 합산하지 않습니다.
- [설치 입력 대조](../../scripts/school_review/continuity.py)는 별도로 보관한 후보판 지문과 실제 파일을 검사합니다. ZIP 실행부, 판별 정보, Python 패키지의 파일 목록과 RECORD, 의존성 목록, 웹 파일과 실습 자료를 확인했습니다. 소스 묶음은 지문과 Git 헤더의 참조를 확인하고 내부 코드를 실행하지 않습니다.
- 이번 후보판은 서버 Python 파일 1개 추가와 13개 수정이 있습니다. 설치 입력 비교기는 같은 설치 형식에서 서버 최상위 Python 모듈과 자동 생성되는 목록·패키지 차이만 허용합니다. 설치 스크립트, 웹, 외부 패키지, 추가 자료 등이 달라지면 별도 검토를 요구합니다. 변경된 Python 파일 자체에 대한 코드 검토와 새 설치판의 명세 작성은 별도입니다.

## 기록 대조

저장소 루트에서 실행합니다. `M`은 보관 매체의 실제 절대 경로입니다. 외부 연결이나 발급용 키는 필요 없습니다. 먼저 [실제 HTML 검사기](../../tests/isolated/check_supplier_review.py)로 보관 파일을 대조합니다.

```bash
set -eu
M="$(cd ../output && pwd -P)"
U="$PWD/docs/testing/assets/grade217"
DOC="$M/Autograde-Supplier-3d1ca87cd4ba-7e38d1d20d87.html"
PIN=282ea51d8545b0a957eecc6791503e701b478a39b80817180d921815061a4b9d
(cd "$U" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$U/source.sha256"
(cd "$M" && shasum -a 256 -c "$U/media.sha256")
python3.12 -ISB tests/isolated/check_supplier_review.py --html "$DOC" --sha256 "$PIN"
```

[브라우저 기록](assets/grade217/browser.json)은 실제 Chrome에서 네트워크 없이 확인했습니다. 너비 320~1366px 8종, 두 테마, 검토 항목 5개 조합에서 80회 레이아웃을 측정했습니다. 6개 설치 조합을 선택하고 검색·필터 유지, 원문 창과 키보드 복귀, 다운로드 7건의 원본 일치를 확인했습니다. [검토 화면](assets/grade217/screens/review.png) · [모바일 화면](assets/grade217/screens/mobile.png)

[19개 시험 모듈](assets/grade217/tests/summary.json)에서 409건 통과, 건너뜀 0건입니다. 원문 누락, 다른 기종, 변형된 원본, 보호된 승인 상태, 버전이 달라진 참고 문서, 입출력 충돌을 포함합니다. 보관본으로 화면을 다시 확인하려면 위 셸에서 다음 명령을 실행합니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_supplier_review.py \
  --html "$DOC" --sha256 "$PIN" --browser
```

## 원본에서 재검증

원본 매체와 소스 캐시가 있는 공급사 개발 환경에서만 다음 명령을 사용합니다. 이전 [학교판과 검토판 지문](classwork-protection.md#기록-대조)을 먼저 확인합니다. `--check`는 검토본을 다시 만들고 기존 파일과 메모리에서 대조합니다. 새로 만들 때만 `--create`를 사용합니다. 이미 있는 파일은 덮어쓰지 않습니다.

```bash
python3.12 -ISB scripts/build_supplier_review.py --media "$M" \
  --candidate "$M/Autograde-Portal-Review-7e38d1d20d87/candidate" \
  --candidate-sha256 18e91402b22861c2127b9fb6192ffd8db8bd142c2c17e7ae8cc5e4029d542580 \
  --check
```

소스 캐시 보존 범위는 [개발 자료 관리](../operations/build-storage.md#설치-파일-고지-검토)를 따릅니다. 고지 검토만으로 운영 서버 변경, 학교별 발급, 재배포를 승인하지 않습니다.
