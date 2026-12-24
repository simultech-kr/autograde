# Python 수업 배포본 검토

이 자료는 학교 전산 담당자와 제품 배포 담당자가 함께 보는 **평가판 검토 자료**다. 교수자에게 수업을 시연할 때는 [수업 시연 화면과 교수자 키트](../testing/python-release-rehearsal.md#저장한-답안으로-채점하기)를 사용한다. 학생에게 교수자용 시연판이나 운영자용 설치판을 배포하지 않는다.

## R10.20 학기 실습 기관 검토

교수자용 [학기 시연 절차](python-semester.md#교수자-전용-시연-zip)와 [설치본 해시](python-delivery-signatures.md#r1020-mac-시연-후보)를 먼저 확인한다. 이 버전은 선택한 실습이 새 탭에서 바로 열리고 Mac 교수자 앱에서 IDE와 브라우저의 실행 조건을 각각 점검한다. 한 대로 시연하는 학생 IDE는 수업이 연 로컬 주소만 설정하고 주변 서버를 자동으로 찾지 않는다. 기관 실습실의 정규 IDE에서는 기관 설정을 따른다.

기관 담당자는 `institution/Autograde-Class-Mac-Review-R10.20.zip`을 풀고 `REVIEW.html`을 연다. **시험 기록**에서 학생 IDE의 제출 순서, 이전 최고점과 CSV·코드 일치 여부를 본다. `verification/results.json`의 `seat`와 `interruption`은 독립된 시험이다. 전자는 실제 실행 버튼으로 새 좌석에서 앱 연결이 끊겼을 때를, 후자는 별도 임시 학생 창에 강제 종료를 재현한 뒤 재시작하는 과정을 다룬다. 시연 과정에서 실제 학생 계정과 기관 성적표는 사용하지 않는다.

구성요소 명세는 IDE의 구형 npm 선언과 설치된 원본을 대조한다. 선언이 있다는 사실만으로 상용 배포 가능 여부를 판정하지 않는다. R10.19 고지 검토 부록의 경로는 그 당시 버전에 대한 참고 자료다. 새 IDE, 서버와 앱 자체의 이용 조건과 하위 구성요소 적용 범위는 새 설치본 기준으로 확인한다.

### R10.20 파일별 전달과 학생용 ZIP 추출

- 교수자는 `시연-시작.html`과 옆의 `delivery` 폴더를 함께 두거나, 교수자 전용 휴대용 ZIP만 풀어 연다. 휴대용 ZIP에는 학생용 실습 10개와 교수자 화면이 들어 있다. **학생에게 ZIP 전체를 전달하면 정답이 노출된다.**
- 학생에게는 시작 화면의 **학생용 ZIP 받기**에서 받은 해당 회차 연습 ZIP만 보낸다. 전송 전에 **보내기 전 파일 확인**에서 회차를 확인한다.
- 기관은 [검증값](python-delivery-signatures.md#r1020-전달-파일-대조)과 [시연 시험 기록](../testing/python-release-rehearsal.md#r1020-로컬-수업과-좌석-복구)을 대조한다. 명세 1,442항목과 고지 원문 682개가 들어 있다. 우선 검토 대상 26건은 권리 확인을 위한 자료다. 기관 검토 ZIP에는 교수자 앱이 들어 있지 않다.

전체 검토본에서 02회와 04회만 별도로 추출할 때는 아래와 같이 실행한다. 검증 대상 폴더 밖에 아직 없는 경로를 지정한다. 검토한 15개 파일과 도구 3개를 확인한 후 학생용 ZIP 두 개만 복사한다.

```sh
base="$PWD/build/python-class-demo/semester-institution-r1020"
python3.12 -ISB scripts/check_semester_handoff.py "$base/delivery" --release R10.20
python3.12 -ISB scripts/export_semester_materials.py "$base/delivery" \
  --release R10.20 --lesson 02-signal --lesson 04-votes --out "$base/수업자료-02-04"
```

## R10.19 학기 실습 기관 검토

**교수자**는 [오프라인 시연 ZIP](python-semester.md#교수자-전용-시연-zip)을 자신의 PC에 풀어 사용한다. 학생은 한 회차의 연습 ZIP만 받는다. **기관 담당자**는 `institution/Autograde-Class-Mac-Review-R10.19.zip`을 풀어 `REVIEW.html`을 연다. 여기에는 실행 앱과 정답을 담지 않는다.

- **배포 파일**에서 교수자 4개와 학생 10개를 구분한다. 검토 ZIP 자신을 더한 외부 배포 목록은 15개다. [해시와 서명 범위](python-delivery-signatures.md#r1019-전달본-구분)를 확인한다.
- **시험과 인수**에서 IDE 0.5.37의 세 번 제출, 최신 3차 80점과 최고 2차 100점의 CSV·ZIP 대조, 브라우저 시연, 10회 오프라인 모의 채점을 각각 확인한다. 점검표는 현장에서 직접 확인한 항목만 표시해 인쇄한다. 새로고침하면 선택이 초기화된다.
- **구성요소**에서 검토 행 1,423개 중 우선 검토 26건, 직접 연결되지 않은 고지 10개를 확인한다. 고지 원문은 682개이며 구성 명세에는 파일 항목을 포함해 1,442개가 있다. 직접 확인한 재배포 조건과 서명, 현장 검수 결과를 별도로 기록한다.

### R10.19 IDE 고지 추가 검토

**대상** · 제품 개발자와 기관의 배포 검토 담당자가 사용한다. 교수자 수업이나 학생에게 전달할 파일과 분리한다. `Autograde-IDE-Notice-Notes-R10.19.zip`을 모두 풀어 `REVIEW-NOTES.html`을 연다. 이 파일은 기존 15개 배포 목록과 별도의 기술 검토 부록이다. 원본 검토 ZIP과 R10.19 설치본은 그대로 유지한다.

1. **우선 검토**로 원래의 26개 항목을 확인한다. 패키지 이름을 검색하면 같은 버전이 여러 위치에 있는 경우도 따로 표시된다.
2. **미연결 경로**에서 10개 파일을 살펴본다. 7개 상위 패키지에서 9개 하위 고지 경로와 아이콘 1개를 확인했다. 중복을 제외한 고지문은 7종이다. 원래의 분류 기록은 보존했다.
3. **상세 보기**에서 원래 검토 자료, 추가 근거, 실제 IDE 설치 경로와 해시를 대조한다. 이 부록에는 IDE 실행 파일이 들어 있지 않다. 검토 대상만 골라 **목록 인쇄** 또는 **JSON 받기**로 내부 검토를 인계한다. 브라우저에 검토자의 결정을 저장하지 않는다.
4. **전체 구성요소 검토 열기**를 누르면 원래 인수 점검표를 볼 수 있다. R10.19의 내장 학생 IDE는 macOS 13.5 이상이 필요하다. 기존 검토 화면의 macOS 13 안내는 교수자 앱 자체 기준이다.

| 확인한 사실 | 후속 검토 |
| --- | --- |
| 자체 제품 4행 | 상위 제품과 실제 설치 경로의 중복을 구분했다. 기관 계약의 이용 범위와 제품 고지 방식을 확정한다. |
| Code-OSS, 키 저장 대체 모듈, 동봉 원문 및 구형 선언 7행 | 루트 매니페스트와 실제 고지, 대체 모듈의 파일 머리말 및 npm의 과거 선언 형식을 대조했다. 표시 근거의 적용 범위를 확인한다. |
| npm 게시 이력 11행, 8종 | [format](https://registry.npmjs.org/format/0.2.2), [tr46](https://registry.npmjs.org/tr46/0.0.3), [load-yaml-file](https://registry.npmjs.org/load-yaml-file/0.2.0)은 레지스트리 게시 커밋과 나중에 추가된 고지문 후보가 다르다. 그 외 5종의 8개 설치 위치에는 레지스트리의 게시 커밋 정보가 없었다. 원문 적용 근거와 생성 파일의 출처를 따로 확인한다. |
| 네이티브 모듈 2행 | 두 설치본의 차이는 UUID와 서명 영역에 있었다. 실제 소스 빌드 과정 및 발급자 서명은 별도 검증한다. |
| 상위 선언과 다른 2행 | 하나는 상위 문서 예제이고 다른 하나는 실제로 로드되는 node-maintainer 모듈이다. [Orogene 해당 버전의 원문](https://github.com/orogene/orogene/blob/52213c4ace175512f773e27d3f91988cab64f822/LICENSE)과 [Apache 전문](https://www.apache.org/licenses/LICENSE-2.0.txt)을 추가했다. README 일치와 WASM의 빌드 출처 확인을 구분한다. |

**판매 승인 상태** · 기술적으로 설명 가능한 항목도 원문 적용과 재배포 범위의 판단이 남는다. 추가 자료에 기관이나 발급자의 승인 기록은 없다. [원본 및 재현 절차](../testing/python-release-rehearsal.md#r1019-ide-고지-부록-재현)에서 사용한 해시와 시험 범위를 확인한다.

### 학생용 파일만 준비하기

시연 중에는 시작 화면의 **학생용 ZIP 받기**와 **보내기 전 파일 확인**을 사용한다. 여러 회차를 한꺼번에 준비하려면 배포 담당자가 macOS 또는 Ubuntu에서 다음과 같이 실행한다. 전체 전달본에 숨김 파일이 생기거나 원본이 바뀌면 검사가 중단된다.

```sh
base="$PWD/build/python-class-demo/semester-institution-r1019"
python3.12 -ISB scripts/check_semester_handoff.py "$base/delivery" --release R10.19
python3.12 -ISB scripts/export_semester_materials.py "$base/delivery" \
  --release R10.19 --lesson 02-signal --lesson 04-votes --out "$base/week-02-04"
```

배포 폴더 바깥의 새 경로를 지정한다. 출력 폴더에는 지정한 학생용 ZIP 두 개만 들어간다. 원본과 복사본을 비교하고 기존 폴더나 중복 선택, 링크와 잘못된 회차는 거부한다. 교수자 자료, 답안, 미리보기와 검증 도구는 복사하지 않는다. [재현 절차](../testing/python-release-rehearsal.md#r1019-기관-검토본-검증)에서 자세한 검사 범위를 확인한다.

## R10.18 학기 실습 기관 검토

교수자는 [수업 시연 순서](python-semester.md)를 따라 **교수자용 HTML → 모의 채점 → Mac 앱의 제출과 정산**을 보여 준다. 전산 담당자는 별도의 기관 검토 ZIP을 푼 뒤 `REVIEW.html`을 연다. 검토 자료에 교수자용 실행 파일, 실습 정답, 실제 학생의 성적·제출물은 포함하지 않는다.

| 수령자 | 전달할 파일 | 확인할 내용 |
| --- | --- | --- |
| 교수자 | `instructor/Autograde-Python-Faculty.html` | Chrome에서 오프라인으로 예시 오답을 실행하고 직접 수정한다. 예시 답안과 비공개 테스트가 포함된다. |
| 교수자 | `instructor/START.html`, `instructor/Autograde-Class-Mac-arm64.zip`, `instructor/Autograde-Python-Semester-Teacher.zip` | Mac 앱과 10회 실습 자료를 검토한다. 정답을 포함하므로 교수자만 받는다. |
| 학생 | `student/` 안의 해당 회차 ZIP 한 개 | 시작 코드와 공개 예제 2개를 실행한다. 결과를 공식 성적에 반영하지 않는다. |
| 전산 담당자 | `institution/Autograde-Class-Mac-Review-R10.18.zip` | 배포 파일과 구성요소, 고지 원문, 모의 수업 결과, 현장 인수 점검표를 확인한다. |

**전달 전 확인** · 전체 폴더는 배포 담당자만 다룬다. 제작 환경에서 아래 검사로 승인 전 평가본의 구성과 일치하는지 먼저 확인한다. Mac용 Python 3.12 표준 라이브러리만 사용하며 압축을 풀거나 받은 프로그램을 실행하지 않는다. 인수용 검증 도구와 원본 제작용 검증 도구는 [목록과 해시](python-delivery-signatures.md#r1018-기관-검토본)로 구분한다.

```sh
base="$PWD/build/python-class-demo"
handoff="$base/semester-institution-r1018/delivery"
python3.12 -ISB scripts/check_semester_handoff.py "$handoff"
```

이 검사는 4개 폴더의 파일명, 역할, 크기와 SHA-256을 확인한다. 폴더 밖으로 연결된 링크, 추가 파일, 누락 또는 내용 변경이 있으면 실패한다. Finder의 숨김 파일도 포함한다. 실패하면 원본을 보존하고 깨끗한 새 경로에 별도로 준비한다. 서명은 목록과 분리해 전달한다. 검사 성공은 공식 발급자 확인을 대신하지 않는다.

**검토 화면 사용법**

1. **배포 파일**에서 교수자 4개와 학생 10개의 파일명과 해시를 확인한다. 아래에는 Mac 앱 내부 파일 35개를 따로 표시한다. 독립 교수자 HTML과 학기 ZIP은 앱 바깥에 있다.
2. **구성요소 → 우선 검토**에서 1,423개 검토 행 중 26개를 선별한다. 선언 확인 13건, 커밋 확인 11건, 상위 선언과 차이 2건, 파일 차이 2건이다. 한 행에 사유가 여러 개일 수 있다. 직접 연결하지 못한 고지 경로 10개도 확인한다. 고지 원문은 682개다. `SBOM.cdx.json`은 파일을 포함한 구성 명세 1,442개를 기록하며 종속성 전체 검출을 보장하지 않는다.
3. **시험과 인수 → 인수 점검표**에서 기관이 직접 확인한 항목만 표시하고 **점검표만 인쇄**를 누른다. 6개 항목의 선택 상태는 새로고침하면 초기화된다. 인쇄 전 브라우저 머리글과 바닥글을 꺼 로컬 경로 노출을 방지한다.
4. [모의 수업 검증과 시험 재현](../testing/python-release-rehearsal.md#r1018-기관-검토본-검증)을 참조한다. 실습실의 실제 수강 규모, 교수자 단독 설치, 공용 좌석 전환과 수업 후 자료 잔존 여부는 기관에서 별도로 확인한다.

## R10.16 교수자 앱과 학생 실습 파일

**먼저 수령자를 구분한다.** 이 묶음은 Apple Silicon Mac에서 [Python 수업 시연](instructor-mac.md)을 준비하고 학교 전산 담당자가 도입 조건을 검토할 때 쓴다. 한 폴더를 통째로 학급에 공유하면 비공개 채점 자료까지 노출된다.

| 수령자 | 전달할 파일 | 확인할 내용 |
| --- | --- | --- |
| 교수자 | `instructor/START.html`, `instructor/Autograde-Class-Mac-arm64.zip` | 안내서는 단독으로 열린다. 앱에는 정답과 비공개 테스트가 들어 있다. |
| 학생 | `student/`에서 해당 주제의 ZIP 하나 | 01 조건문, 02 반복문, 03 리스트, 04 딕셔너리 중 선택한다. 공개 테스트로 연습한다. |
| 학교 전산 담당자 | `institution/Autograde-Class-Mac-Review-R10.16.zip` | 검토 전용이다. 실제 앱이나 학생 제출물은 들어 있지 않다. |
| 배포 담당자 | `verification/` | 목록과 [서명 대조 도구](python-delivery-signatures.md#r1016-교수자용-mac-앱)가 있다. 공급자 서명은 아직 발급하지 않았다. |

### 학교에서 살펴볼 순서

1. 검토 ZIP을 모두 풀고 `REVIEW.html`을 연다. 인터넷과 서버가 없어도 검색할 수 있다. 원문을 열려면 압축을 푼 폴더 구성을 그대로 둔다.
2. **우선 검토 → 상세 보기**에서 설치 위치와 고지 원문을 확인한다. 다시 전체 목록을 보려면 **필터 초기화**를 누른다.
3. **배포 파일**에서 수령자와 원본 해시를 대조한다. 검토 ZIP 자체는 [별도 해시](python-delivery-signatures.md#r1016-교수자용-mac-앱)를 사용한다. 압축을 푼 폴더에서 `shasum -a 256 -c SHA256SUMS`를 실행하면 내부 파일 696개를 확인한다.
4. **시험과 승인**에서 모의 학생의 재제출 결과와 개인 과제 보관함 복구 기록을 검토한다. 실제 강의실에서는 [교수자 시연 평가](../testing/python-instructor-evaluation.md)를 별도로 진행한다.

검색 목록은 기존 수업 구성 202행과 실제 학생 IDE의 설치 위치 1,221행을 합친 것이다. 고지 원문 682개를 연결했다. 우선 검토 26행은 선언 확인 13건, 커밋 확인 11건, 상위 선언과 다른 항목 2건, 원본과 설치 파일의 차이 2건을 중복 제거한 수다. `@vscode/fs-copyfile`의 네이티브 파일 두 곳은 원본 패키지만으로 설치 파일의 출처를 설명할 수 없어 빌드 기록 확인이 필요하다. 이 목록은 위반 여부를 판정하지 않는다.

`SBOM.cdx.json`은 CycloneDX 1.6 부분 명세다. 앱 아래 1,423개 항목에 서버·채점기, 내장 IDE와 직접 포함 파일을 담았다. 검색 행과 명세 항목은 집계 단위가 다르다. IDE 패키지 매니페스트의 해시와 Python WASM 실행 파일의 해시는 대상 필드로 구분한다. 호스트에 설치하는 Docker Desktop, Git, Python과 중첩 바이너리의 전체 의존성은 범위에 포함하지 않았다. 이전 IDE 카탈로그의 원문은 현재 설치본과 대조한 후보로만 사용한다.

### 배포 담당자가 다시 만드는 방법

아래 경로는 로컬 제작 예시다. Git으로 소스를 받은 환경에서는 검증한 앱, 시험 결과와 기존 검토 ZIP 두 개를 별도로 준비한다. 새 출력 경로를 지정하며 이미 존재하는 배포 폴더는 바꾸지 않는다.

```sh
base="$PWD/build/python-class-demo"
out="$base/mac-institution-r1016/delivery"
mkdir -p "$(dirname "$out")"
python3.12 -IB scripts/build_instructor_release_review.py \
  --trial "$base/mac-class-r1016/delivery" \
  --class-review "$base/teaching-r1012/delivery/R10.12/institution/Autograde-Python-Class-Review-R10.12.zip" \
  --ide-catalog "$base/ide-review-094/verified/Autograde-IDE-0.5.34-Review.zip" \
  --out "$out"
```

재현 시험에는 Playwright를 설치한 Python 3.12, Chrome과 OpenSSH를 사용한다. 지정한 R10.16 파일에만 일회용 시험 키로 서명 검증을 연습한다. 키와 시험 서명은 임시 폴더에서 폐기된다.

```sh
qa="$(mktemp -d)"
unzip -q "$out/institution/Autograde-Class-Mac-Review-R10.16.zip" -d "$qa"
python3.12 -IB tests/isolated/check_mac_review.py \
  "$qa/Autograde-Class-Mac-Review-R10.16/REVIEW.html" \
  --report "$qa/browser.json" --screens "$qa/screens"
python3.12 -IB tests/isolated/check_mac_handoff.py "$out"
```

## R10.12 Python 수업 배포 검토

이 버전은 [덧셈 초안](python-class-demo.md#덧셈-초안으로-시작하기)과 학생 과제 새로고침을 제공하는 교수자 시연판을 대상으로 한다. 기관 서버 R10.10에는 테스트 표 입력까지만 포함된다. 해당 버전의 검토 자료는 [설치본 대조](#r1010-설치본-대조)에서 확인한다.

**교수자 시연 전에** `institution/Autograde-Python-Class-Review-R10.12.zip`의 압축을 모두 풀고 `REVIEW.html`을 연다. 인터넷이나 Python 설치 없이 검색과 인쇄가 가능하다. **상위 원문 적용 검토 → 보기**에서 8개 항목을 먼저 확인한다. 검토 자료 묶음에는 학생 코드, 교사용 답안, 채점기 이미지나 설치 파일이 들어 있지 않다.

| 받을 사람 | 전달할 파일 | 사용 방법 |
|---|---|---|
| Python 수업 담당 교수자 | `instructor/Autograde-Python-Class.zip` | Apple Silicon Mac에서 압축을 모두 풀고 `START.html`을 연다. 정답이 있으므로 강의실에 공유하지 않는다. |
| 학생 전원 | `student/Autograde-Python-Lab.zip` | 네 주제에서 오류를 고치는 체험용이다. 설치 없이 압축을 풀어 Chrome에서 실행한다. |
| 한 주제만 실습할 학생 | `student/Autograde-Python-01-studio.zip`, `02-signal`, `03-route`, `04-votes` 중 해당 ZIP 하나 | 시작 코드와 공개 연습 예제로 직접 푼다. 각 ZIP의 HTML 이름이 같으므로 주제별 폴더에 따로 푼다. |
| 기관 전산·배포 담당자 | `institution/Autograde-Python-Class-Review-R10.12.zip` | 공개 자료와 교수자 자료 6개의 해시, 고지 원문, 구성 명세서를 검토한다. |

### 무엇을 검토하는가

- **학생 실습실**에서 실행 자료 5개와 고지 원문 9개를 확인한다. Pyodide 0.27.7과 CPython 3.12.7을 내장한다. 잠금 파일에 나열된 351개 레코드가 모두 설치됐다고 세지 않는다.
- **교수자 서버**에는 자체 서버 wheel과 외부 wheel 9개가 있다. 외부 패키지의 원문 13개를 확인한다. **서버 내장 명세**에서는 `cryptography`의 공급자 명세에 있는 Rust 관련 항목 40개와 별도 OpenSSL 항목 1개를 검토한다. 이 중 7개에는 공급자가 `excluded`를 명시했다. 검색창에 ‘공급 목록 제외’를 입력하면 해당 항목만 볼 수 있다.
- **상위 원문**은 Cargo 작업 영역에서 버전과 라이선스 선언을 상속하는 8개 항목이다. PyPI 소스 배포본의 선언을 읽고 원문 3개를 설치 패키지의 파일과 대조했다. 나머지 Rust 32개와 OpenSSL은 공급자 명세의 소스 해시와 일치하는 배포본에서 원문 61개를 따로 확보했다. 소스 배포본의 해시는 실행 바이너리의 해시와 구분한다.
- **격리 채점기**에서 실제 arm64 이미지의 Debian 패키지 105개, 공통 고지와 Python·pip를 합쳐 원문 124개를 확인한다. Python 3.12.14에서 채점한다. **pip 내장** 18개는 같은 이미지와 대조된 소스 자료에서 원문 21개를 가져왔다. 기존 pip 증빙에는 두 아키텍처가 기록되어 있지만 이 교수자용 ZIP에는 arm64만 포함된다.
- 검색 화면 **202건**은 원문 위치와 제품·공급자 명세를 함께 보여 준다. 고지 원문 파일은 228개이며 상위 원문을 여러 항목이 참조한다. `SBOM.cdx.json`은 교수자 ZIP을 최상위로 둔 CycloneDX 1.6 부분 명세서다. 구성요소 184개에 파일, 컨테이너와 공급자 제외 항목도 들어 있으므로 서로 다른 라이브러리 총수로 사용하지 않는다. `report.json`에 상세 범위와 근거가 있다.

**판매 전에는 별도 검토가 필요하다.** 소스와 원문을 대조했다는 사실만으로 권리나 공급 조건이 확정되지 않는다. 제3자 고지와 수정·재배포 조건, 소스 제공 범위, 실제 배포자 서명과 학교 환경 인수 결과를 확인한다. 이 절차는 학교 서버나 IDE, 사용자가 설치한 Docker·브라우저 등을 검토하지 않는다.

### 배포 담당자가 같은 결과 만들기

1. [교수자 시연판 조립과 시험](../../examples/python-workshop/browser/README.md#과제별-연습-zip-설치와-확인)에서 `--student-lessons`로 네 주제의 학생용 ZIP까지 검증한다. 교수자 ZIP의 조립 단계에서도 브라우저 실행 파일, 고지, 외부 wheel과 채점기 이미지를 다시 대조하며 인터넷에 연결하지 않는다.
2. 아래 명령은 이미 검증된 R10.12 원본 6개에만 사용한다. 다른 빌드는 원본과 시연 결과를 검토하고 별도 버전으로 등록한다. 옆에 있는 해시 파일만 교체해도 통과하지 않는다. [pip 원문 생성 절차](#r90-검토-자료-열기)에서 만든 검토 ZIP을 준비한다.
3. 첫 실행에서 소스 캐시가 없다면 `--fetch`를 추가한다. 빌드 담당자 컴퓨터에서만 PyPI 소스 1개, crates.io 소스 32개와 OpenSSL 소스 1개를 해시 대조 후 저장한다. 이후에는 네트워크가 필요 없다. 검토용 원문만 배포 폴더로 내보내며 소스 캐시를 학생에게 전달하지 않는다.

```sh
base=build/python-class-demo
review="$base/teaching-r1012"
sources="$base/classroom-review-r102/cache"
mkdir -p "$review/delivery" "$sources"
python3.12 -IB scripts/build_python_class_review.py \
  --release R10.12 --classroom "$review/verified" \
  --runtime "$base/python-browser-r10/runtime" \
  --pip-source "$base/institution-r9.0/Autograde-Pip-Vendor-Review.zip" \
  --sources "$sources" --out "$review/delivery/R10.12"
```

생성 도구는 이미 존재하는 출력 폴더를 덮어쓰지 않는다. 생성된 `verification/delivery.json`은 수령 대상별 7개 ZIP의 목록이다. 공급자의 서명은 들어 있지 않다. [R10.12 서명과 수령 확인](python-delivery-signatures.md#r1012-교수자와-학생용-수업-자료)을 따른다.

### 재현 시험

검사 도구는 신뢰하는 소스에서 실행한다. Chrome 시험은 Playwright가 설치된 환경과 OpenSSH를 사용한다. 임시 시험 키와 서명은 종료할 때 지운다.

```sh
delivery="$review/delivery/R10.12"
name=Autograde-Python-Class-Review-R10.12
scratch=$(mktemp -d)
unzip -q "$delivery/institution/$name.zip" -d "$scratch"
python3.12 -IB tests/isolated/verify_python_class_review.py \
  --release R10.12 --page "$scratch/$name/REVIEW.html" --screenshots "$scratch/screens"
python3.12 -IB tests/isolated/verify_python_class_handoff.py --release R10.12 --delivery "$delivery"
```

화면 검사는 Chrome의 오프라인 상태에서 밝은·어두운 테마, 320~1366px 너비, 검색, 필터, 키보드, 인쇄, 스크립트 비활성화와 원문 연결을 확인한다. 수령 시험은 7개 ZIP 각각에 대해 올바른 수령 대상, 다른 수령 대상과 마지막 1바이트가 다른 파일을 Chrome과 터미널에서 대조한다.

## R10.9 Python 수업 배포 검토

[기존 R10.9 파일](python-delivery-signatures.md#r109-교수자와-학생용-수업-자료)을 재확인할 때는 위 명령에 `--release R10.9`를 지정한다. `review`를 `$base/teaching-r109`로 두고 `--classroom "$review"`를 지정한다. 배포 폴더와 검토 ZIP 이름도 R10.9에 맞춘다.

## R10.7 Python 수업 배포 검토

[이전 시연 원본](python-delivery-signatures.md#r107-교수자와-학생용-수업-자료)을 확인할 때는 위 조립 명령과 두 검사에서 `--release R10.7`을 명시하고 원본 경로는 `--classroom "$review"`로 지정한다. 경로도 `teaching-r107`, `R10.7`로 맞춘다. 각 버전은 같은 이름의 교수자 ZIP을 사용하므로 검증 목록을 섞지 않는다.

## R10.11 교체 서버 설치본 대조

[복원 시험 ZIP](python-delivery-signatures.md#r1011-복원-시험)을 받은 전산 담당자는 **START.html → 전산 담당자용 · 설치 안내서와 설치본 검사**를 연다. [모의 수업 복원](../testing/python-institution-install.md#r1011-교체-서버에서-수업-이어가기)에 사용하는 임시 설치본은 종료 후 자동으로 정리된다. 설치 점검은 별도 서버에서 설치와 갱신을 끝낸 뒤 진행한다.

| 구성 | SHA-256 |
| --- | --- |
| 서버 설치본 | `b0a1243eb175ec4c4946b9949a3a802105a6cb2c436f7fd1e1cd742325b8fea1` |
| 복원 시험 실행기 | `2ee929ee8131681f08a05d712e0645d3d6beb2f22ae185feeae3d8a9ab82844d` |
| R10.11 전용 설치 검사기 | `b2f8e40654510203ea6f394ce7e62b445198c091117b3a7d370df3b1ec63fda9` |

Mac 합성 설치본에서 원본 318개와 구성 기록 112개를 대조했다. 변경 네 건을 감지했고 원상 복구 후 최초 명세와 동일했다. 설치 파일이 일치하면 `inspection/components.cdx.json`도 생성한다. 검사기는 설치 원본의 파일과 패키지를 대조한다. 학생별 자료 공개 상태와 점수 확인은 복원 시험에서 다룬다.

### 복원 평가본 재구성

배포 담당자는 서버 압축 파일, 공통 설치 점검 도구 `Autograde-Check.pyz`, 두 아키텍처용 채점 도구를 준비한 전용 폴더를 `files`로 지정한다. 검사기와 출력 ZIP은 새 경로에 생성한다. 아래 명령은 시험 ZIP을 생성한다. 운영 승인은 별도 절차다.

```bash
python3.12 -ISB scripts/build_installation_review.py --recovery --output "$files/Autograde-Inspect.pyz"
python3.12 -IB scripts/build_recovery_release.py --files "$files" \
  --output "$files/Autograde-Python-Recovery-R10.11.zip"
```

생성기는 [최신 자료](../../scripts/recovery_trial/recovery-latest.json)와 [파기 대장](../../scripts/recovery_trial/recovery-ledger.json)으로 시험한 결과와 시작 화면의 검사값을 확인한 뒤 `scripts/build_recovery_trial.py`로 실행기를 다시 만든다. 검토가 끝난 원본만 포함한다. 합성 인증 자료, 학생 답안과 서버 백업을 묶음에 추가하지 않는다.

## R10.10 설치본 대조

학교 전산 담당자는 [기관용 파일 두 개](python-delivery-signatures.md#r1010-기관-설치-시험)를 확인하고 `Autograde-Installation-Review-R10.10.zip`을 별도 폴더에 푼다. **START.html**에서 기준 설치본과 파일 변경 예시를 비교한다. [모의 수업](../testing/python-institution-install.md#r1010-테스트-표와-설치-패키지-준비)과 [학교 장비의 설치본 검사](#담당자가-실행하는-순서)는 각각 진행한다. 설치 원본은 학생에게 전달하지 않는다.

| 파일 | 내부 평가본 SHA-256 |
| --- | --- |
| `Autograde-Inspect.pyz` | `809e30d44d21cfff511b7c56d33c36f4444ebaa9f7b7e2c7c44382c29ab14f96` |
| `Autograde-Institution-Python.tar.gz` | `9921739bf5c122c980d89ecbe2c5a3d0e38c06368a0f0cc703f95a0bbc4464f4` |

Mac 기준 설치본에서 원본 파일 318개, Python 패키지 13개, 웹 패키지 66개를 확인했다. 설치 도구 1개와 해당 환경에서 설치되지 않은 선택 패키지 32개는 별도로 분류했다. 설치 명세서의 형식은 CycloneDX 1.6이다. 시험용 변경을 검출하고 원본을 복원한 뒤 명세를 다시 대조했다. 학교 장비에서는 운영체제와 CPU에 맞게 선택된 패키지를 확인한다.

## R10.8 설치본 대조

설치 담당자가 [기관용 ZIP 두 개](python-delivery-signatures.md#r108-기관-설치-시험)를 확인한다. `Autograde-Installation-Review-R10.8.zip`의 압축을 별도 폴더에 풀고 **START.html**을 연다. [R10.8 시험 설치](../testing/python-institution-install.md#r108-문법-점검과-정산) 후 [담당자가 실행하는 순서](#담당자가-실행하는-순서)에 따라 검사한다.

| 대조할 파일 | SHA-256 |
| --- | --- |
| `Autograde-Installation-Review-R10.8.zip` | `1a17a889d944daff3db166039193e36c51bd4ba18d7f54f24bf80fcad5d0d381` |
| `Autograde-Inspect.pyz` | `b3625664f98b19a795ed2ce5fba28d32917dfd25abfbeefe92cc94ec9d2ebb8a` |
| `Autograde-Institution-Python.tar.gz` | `0b817534bff5c518949477f023ecf6ca88109e6e23fbdd98c49ccf7128785d44` |

Mac 임시 설치에서 원본 316개를 검사했다. Python 의존성 13개와 npm 패키지 66개를 확인했고 도구 1개와 이 환경에서 설치되지 않은 선택 패키지 32개는 별도로 분류했다. 구성 명세서는 CycloneDX 1.6 스키마 확인을 통과했다. 파일 변경 4건을 검출하고 원본 복원 후 다시 생성한 보고서가 처음과 일치했다. 설치 명세는 장비와 운영체제에 따라 달라질 수 있다.

## R10.4 실습 환경 포함 설치본 대조

전산 담당자는 `Autograde-Installation-Review-R10.4.zip`을 별도 폴더에 풀고 **START.html**을 연다. [기관 시험 설치](../testing/python-institution-install.md#r104-학생-포털-연습-파일) 후 아래 [담당자가 실행하는 순서](#담당자가-실행하는-순서)대로 검사한다. 자료에는 교수자용 채점 파일과 서버 설치본이 포함되어 있어 학생에게 전달하지 않는다. 다음은 내부 시험에서 대조한 값이다. 기관에 배포할 때는 공급자의 서명과 공개키 지문도 별도 확인한다.

| 파일 | SHA-256 |
| --- | --- |
| 전산 담당자용 검토 ZIP | `ffb747811425f38fcf00fa2fa8502e62eec41709b4654c1a9561391da01c89a8` |
| `Autograde-Inspect.pyz` | `9d479f3ea4c079fa8d2c20af61a9861b9da585cade1ed626e61e90fe06c7ccec` |
| `Autograde-Institution-Python.tar.gz` | `bcf704bf59d4403dbd4478fd38ea4d1ca5a557db9ac965cb21ca7e29b3e4e1b4` |

Mac 임시 설치본에서 원본 316개와 연습 ZIP 안의 HTML을 확인했다. 실습 ZIP, README, 서버 모듈, React 패키지를 변경한 시험에서는 구성 명세서 발급이 중단됐다. 원본 복원 후 같은 보고서를 다시 얻었고 CycloneDX 1.6 형식을 검사했다. R9.8로 복귀하면 `source/release/Autograde-Python-Lab.zip`이 남아 있지 않아야 한다.

## R9.8 실제 설치본 대조

파일을 처음 받을 때는 [수령 대상과 배포자 서명 확인](python-delivery-signatures.md#기관-평가판-수령-절차)을 먼저 진행한다. 현재 서명 도구는 임시 키로 연습할 수 있다. 실제 공급자의 서명과 공개키 지문은 별도로 발급해야 한다.

학교 전산 담당자는 `Autograde-Installation-Review-R9.8.zip`을 별도 폴더에 풀고 **START.html**을 연다. 설치 직후와 시험용 파일을 바꾼 뒤의 보고서가 포함되어 있다. 학생, 교수자, 서버 관리자에게 배포하는 자료는 구분한다. 교수자는 [수업 시연 묶음](../testing/python-release-rehearsal.md#r97-브라우저에서-직접-수정하고-채점하기)을 사용한다.

| 파일 | 2026년 12월 16일 시험한 SHA-256 |
| --- | --- |
| 전산 담당자용 검토 ZIP | `5a7c6418ff3f5e7ce870b2373d98814be44d7e5f903ebdd8b3b317466744f6ba` |
| `Autograde-Inspect.pyz` | `99d9ca09a2bfa2572b0749aab928379ee93ca385de01ce3c6cc95f6f75cb8213` |
| [기관 평가판](../testing/python-institution-install.md#r98-분반별-결과-화면-연결) 원본 `Autograde-Institution-Python.tar.gz` | `52c7f942840ec99a52ddd26fde82bc618a91c32fa8842ab4799bddcbec6c19fc` |

### 담당자가 실행하는 순서

1. 별도 경로로 받은 검사값과 ZIP의 SHA-256을 대조한다. Mac에서는 압축을 푼 폴더에서 `shasum -a 256 -c SHA256SUMS`, Ubuntu에서는 `sha256sum -c SHA256SUMS`를 실행한다. 패키지에 기록된 검사값만으로 배포자를 인증할 수는 없다.
2. 이 설치본에 한해 설정과 갱신 작업이 끝난 후 설치 담당자의 일반 사용자 권한으로 아래 명령을 실행한다. 링크가 없는 실제 절대 경로를 사용한다. 설치 폴더 안에는 결과를 쓸 수 없다. 다른 버전은 그 버전용 점검 도구로 확인한다.
3. 결과 폴더에서 검사값을 다시 확인한 뒤 `index.html`을 연다. **확인 필요**로 필터링하고 원본 변경 목록도 함께 확인한다. 교수자에게 수업을 인계하기 전에 **서버·실습실 운영 → 수업 시작 준비 점검**에서 Python 예제 채점과 외부 접속을 확인한다.

```bash
read -r -p '서버 설치 절대 경로를 입력하세요 > ' root
python3.12 -ISB Autograde-Inspect.pyz \
  --kit Autograde-Institution-Python.tar.gz \
  --root "$root" --output my-review
```

| 종료 코드 | 결과 | 조치 |
| ---: | --- | --- |
| 0 | 기준과 일치 | HTML과 `inventory.json`, `components.cdx.json`, `SHA256SUMS`를 함께 보관한다. |
| 1 | 원본, 필수 설치 항목 또는 버전에 차이가 있음 | HTML에서 차이를 확인한다. 복구 전에는 구성 명세서가 생성되지 않는다. |
| 2 | 대조 또는 저장 중단 | 원본 검사값, 설치 상태, 읽기 권한, 링크, 결과 경로를 확인한다. 부분 저장된 결과는 사용하지 않는다. |

이전 결과를 덮어쓰지 않는다. 다시 실행할 때는 `--output`에 새 경로를 지정한다. 관리자 설정이나 학생 기록을 초기화하지 않는다. 서버 주소, 사용자 경로와 학생 개인 자료를 보고서에 넣지 않는다. 알 수 없는 패키지는 임의의 이름을 내보내지 않고 일련번호로 표시한다.

### 무엇을 확인했는가

- 원본 배포 파일의 SHA-256을 도구에 고정했다. 설치된 목록에서 파일을 고르지 않고 배포 원본에 기록된 311개 경로를 대조한다. 설치된 목록 자체도 비교한다. 제품 코드와 실습 파일은 wheel 내부 파일과 비교한다.
- Python은 설치 환경에 맞는 의존성을 선택하고 패키지 이름, 버전과 로컬 `RECORD` 해시를 확인한다. 설치 기록과 파일이 함께 바뀌면 외부 패키지 원본만으로는 판별할 수 없으므로 재설치 시에는 고정된 해시를 사용한다. 생성된 바이트코드 내용과 실행 래퍼는 대조 범위 밖이다.
- 웹은 npm 잠금 목록과 실제 패키지의 이름, 버전, 중첩 설치 위치를 대조한다. 미설치 선택 항목을 누락으로 집계하지 않는다. 무결성 문자열은 레지스트리 패키지를 가리킨다. 생성된 Next.js 결과물과 모든 외부 JavaScript 파일의 바이트 검증은 포함하지 않는다.
- 구성 목록은 [CycloneDX 1.6 JSON](https://cyclonedx.org/docs/1.6/json/)으로 저장한다. 실제로 확인한 서버 패키지와 설치 도구를 기록한다. 미설치 선택 항목, 운영체제, 채점기 이미지, IDE와 라이브러리 내부에 다시 포함된 구성요소까지 전체 공급망을 확인한 것으로 간주하지 않는다. 라이선스 표시는 검토할 선언이며 재배포 조건과 출고 승인은 별도다.
- Apple Silicon Mac의 새 설치본에서 Python 13개, 설치 도구 1개, 웹 66개가 확인됐다. 명세서의 제품 1개와 추가 구성 79개는 [공식 JSON 스키마](https://cyclonedx.org/schema/bom-1.6.schema.json) 검사를 통과했다. 선택 웹 패키지 32개는 미설치였다. 원본 문서, Python 실습 코드, React 버전을 바꾸자 3건을 감지했고 복구 후 최초 결과와 파일 전체가 일치했다. Chrome 오프라인 320·390·768·820·1240px를 첫 화면과 보고서에서 나누어 확인했다. Ubuntu 실물 서버에서는 이 도구를 별도로 확인해야 한다.

### 점검 도구 자체의 재현

개발 저장소 최상위에서 `python3.12 -IB scripts/build_installation_review.py --output Autograde-Inspect.pyz`로 다시 만든다. 도구는 지정한 7개 모듈과 진입점만 포함한다. 자체 시험은 `python3.12 -m pytest -q tests/unit/test_installation_review*.py`로 진행한다.

임시 서버의 설치·변경·복구 시험은 기존 [설치 시험 환경](../testing/python-institution-install.md)에서 R9.8 원본 절대 경로를 `kit`, 미리 준비한 채점 이미지 전체 참조를 `image`로 지정한 뒤 실행한다. 운영 중인 설치 경로를 인자로 사용하지 않는다.

```bash
python3.12 -m pytest -q tests/isolated/test_installation_inventory.py \
  --rehearse-institution-install --isolated-grading-image "$image" \
  --candidate-archive "$kit" \
  --candidate-sha256 52c7f942840ec99a52ddd26fde82bc618a91c32fa8842ab4799bddcbec6c19fc
```

## R9.5 도입 검토 순서

2026년 12월 16일 Mac에서 검토 ZIP 757개 파일의 무결성과 검색 화면의 2,892개 행, 고지 파일 연결을 확인했다. 오프라인 Chrome의 너비 320, 360, 768, 1300px에서 필터 적용과 원문 열기를 시험했다. 교수자 ZIP과 기관 ZIP에서 서버 패키지 내부 파일이 일치했고, 기관 설치본의 원본 목록 309개를 대조했다. Mac 앱은 `codesign --verify --deep --strict`를 통과했다. 공증 여부는 검사하지 않았다.

| 대조할 배포물 | SHA-256 |
| --- | --- |
| 검토 자료 ZIP | `56efa565d96f86f27e4a8d453802d7929fb1f73cba559066a2f1b7895c527f12` |
| 기관 평가판 ZIP | `cca53d6a9a7056b45c247068dafb02f94c55db8d8f44a11bf08837f79a6ebc6f` |
| 교수자 ZIP | `63973c4a92025136348b14072f15df260693a9d524edb0282d52fe508f18c213` |
| Mac IDE 앱 ZIP | `56ecd9c76a2c8d15bf1ba856c8bd41fb84a412e4fa35558c4739671c92341054` |
| Ubuntu 학생 ZIP | `9762a650215941003815beb92a8a8c4631c7f4aaf86ffa8b1eae4b79957a8719` |

1. 별도 경로로 받은 검증값과 `Autograde-Python-Review-R9.5.zip`의 SHA-256을 비교한다. ZIP 전체를 새 폴더에 풀고 `index.html`을 연다. 검토 중에는 네트워크에 연결할 필요가 없다.
2. **검증 파일 보기 → 원본 파일별 SHA-256**에서 교수자 시연 ZIP, 기관 설치 ZIP, Mac 앱 ZIP, Ubuntu 학생 ZIP을 각각 대조한다. 모두 같은 버전 번호의 IDE를 사용해도 빌드와 배포 목적에 따라 파일이 다르다. Ubuntu 학생 ZIP에는 설치 도구가 포함되어 안쪽 IDE 압축 파일과 SHA-256이 다르다.
3. **Mac 원문 미연결**과 **Linux 원문 미연결**에서 자체 구성요소를 먼저 확인한다. 다음으로 **검토 구분 → 선언 확인**에서 라이선스 선언이 비어 있거나 별도 판단이 필요한 위치를 확인한다. 두 필터의 결과는 중복될 수 있다.
4. **별도 원문 후보**를 선택한 뒤 `@vscode/l10n`을 검색한다. 표에 표시된 근거와 커밋 확인 사유를 읽고 원문을 연다. 내장 기능은 **상위 고지 후보**에서 상위 고지의 적용 범위를 확인한다. 추가 근거는 [IDE 고지 검토 문서](python-license-review.md#ide-0534-통합-대조)에 설명했다.
5. **pip 소스 고지**를 선택해 두 채점 이미지의 내장 라이브러리를 확인한다. 별도 원문은 검토 ZIP에만 포함했다. 서버 설치 후에는 실제 설치된 의존성을 Python 14행과 웹 98개 후보 목록에 대조한다.

| 대조 항목 | Mac arm64 | Ubuntu x64 |
| --- | ---: | ---: |
| IDE 설치 위치 | 1,221 | 1,222 |
| 설치본에서 직접 확인한 고지 | 1,067 | 1,067 |
| Git에서 대조한 내장 기능의 상위 고지 후보 | 91 | 91 |
| 외부 패키지의 추가 원문 후보 | 59 | 60 |
| 원문 후보가 없는 자체 구성요소 | 4 | 4 |

IDE와 확장의 원문 파일 461개 경로에서 동일한 내용을 제외하면 454개다. 추가 원문이 있는 위치도 재배포 조건과 최종 고지 범위를 검토한다. Mac 앱은 임시 서명이고 Ubuntu 학생용 설치본은 서명 전이다. Windows용 IDE는 이 검토 범위에 포함하지 않았다. 정식 서명과 공증, 재배포 조건 검토 및 실습실 인수는 별도로 진행한다.

### R9.5 검토 ZIP 재생성

Apple Silicon Mac에서 아래 입력 파일을 준비한다. [기관 설치 시험](../testing/python-institution-install.md#r95-제출별-피드백-보존)에 사용한 파일이 담긴 기관 평가판 ZIP과 교수자 ZIP은 같은 폴더에 둔다. 마지막 명령은 Chrome과 Playwright가 준비된 Python 환경에서 실행한다.

```sh
base=build/python-class-demo
teacher="$base/teaching-r95"
out="$(mktemp -d "$base/review-XXXXXXXX")"
python3.12 -IB scripts/build_python_review.py --release R9.5 \
  --presenter "$teacher/Autograde-Python-Presenter-0.5.34-R9.5.zip" \
  --institution "$teacher/Autograde-Institution-Evaluation-R9.5.zip" \
  --ide-dir "$base/0.5.34" --mac-rebuild "$base/mac-proof-93" \
  --ide-catalog "$base/ide-review-094/verified/Autograde-IDE-0.5.34-Review.zip" \
  --ubuntu "$base/linux-proof-94/Autograde-Ubuntu-0.5.34-R9.4.zip" \
  --pip-notices "$base/institution-r9.0/Autograde-Pip-Vendor-Review.zip" \
  --output "$out/Autograde-Python-Review-R9.5.zip"
python -IB tests/isolated/verify_python_review.py --release R9.5 \
  --archive "$out/Autograde-Python-Review-R9.5.zip" \
  --sha256 56efa565d96f86f27e4a8d453802d7929fb1f73cba559066a2f1b7895c527f12
```

## R9.0 검토 자료 열기

2026년 12월 16일 Mac에서 생성한 `Autograde-Python-Review-R9.0.zip`의 SHA-256은 `e9d7ebf1d478efa2aef23e0134bfe825f7b15514db6e37899164dc88f0a42bc6`이다. 압축을 모두 풀어 `index.html`을 연다. Chrome에서 네트워크를 끄고 360·768·1300px로 검증했다. 압축 파일에는 근거 자료 715개와 화면, 검토 목록, 검사값 목록을 합쳐 718개 파일이 있다.

1. **검증 파일**에서 교수자 실습판, 기관 평가판과 IDE 0.5.34의 검사값을 대조한다. 두 서버 wheel의 SHA-256은 모두 `220dc8e82b45eaa771aec42db7b9e6d3788f48d3a56859ea5c68f607f6451aa5`이다.
2. **구성요소와 고지 원문**에서 **pip 내장 목록**을 선택한다. 두 CPU의 채점 이미지에서 18개 라이브러리의 파일을 각각 280개씩 pip 25.0.1 소스 배포본과 대조했다. 검색 결과 36행에서 고지 원문 총 21개를 열 수 있다. **소스 원문 · 채점기 미동봉**은 운영 검토 자료에만 원문을 추가했다는 뜻이다. 채점기 이미지는 변경하지 않았다.
3. Mac 154곳과 Linux 155곳은 여전히 IDE 구성요소와 고지 원문이 연결되지 않았다. 앱의 내부 서명 검사는 통과했지만 임시 서명(`adhoc`)이다. 공증, 제3자 구성요소 검토와 실제 납품 장비 검증을 마칠 때까지 평가용으로 관리한다.

### R9.0 재구성

아래는 검토한 원본 파일이 있는 Mac에서 새 출력 경로로 작성하는 예다. 최초 준비 시에만 `--fetch`를 지정한다. 이후에는 같은 소스 캐시로 네트워크 없이 반복할 수 있다. 원본 pip 소스 압축 파일의 SHA-256은 `88f96547ea48b940a3a385494e181e29fb8637898f88d88737c5049780f196ea`이고 별도 고지 ZIP은 `932fde6820648d3f8c866b2c845e19d27bb356ffe15460730a1e8f341eefa684`이다.

```sh
base=build/python-class-demo
kits="$base/institution-r9.0/verified"
out="$(mktemp -d "$base/review-XXXXXXXX")"
python3.12 -IB scripts/grading/pip_vendor_notices.py --graders "$kits" \
  --cache "$base/institution-r9.0/pip-sources" --fetch --output "$out/Autograde-Pip-Vendor-Review.zip"
python3.12 -IB scripts/build_python_review.py --release R9.0 \
  --presenter "$base/teaching-r90/Autograde-Python-Presenter-0.5.34-R9.0-Teaching.zip" \
  --institution "$kits/Autograde-Institution-Evaluation-R9.0.zip" --ide-dir "$base/0.5.34" \
  --pip-notices "$out/Autograde-Pip-Vendor-Review.zip" --output "$out/Autograde-Python-Review-R9.0.zip"
python3.12 -IB tests/isolated/verify_python_review.py --release R9.0 \
  --archive "$out/Autograde-Python-Review-R9.0.zip" --sha256 e9d7ebf1d478efa2aef23e0134bfe825f7b15514db6e37899164dc88f0a42bc6
```

## R8.9 이전 검토 기록

2026년 12월 16일 Mac에서 만든 `Autograde-Python-Review-R8.9.zip`의 SHA-256은 `2f9d2cb42d7ba99e97bb2e577297288b977d384c729da11c2c278050aa4be3fc`이다. 크기는 4,527,601바이트다. Chrome 오프라인 검사에서 검증 목록을 포함한 파일 696개와 검색 화면을 확인했다.

1. 담당자가 별도로 전달한 SHA-256과 받은 검토 ZIP의 SHA-256이 같은지 확인한다. 둘이 다르면 새 파일을 요청한다.
2. `Autograde-Python-Review-R8.9.zip` 전체를 압축 해제하고 같은 폴더의 `index.html`을 연다. 웹 서버나 계정은 필요 없다. `index.html`만 복사하면 원문 링크가 끊긴다.
3. **납품 전 확인할 항목**에서 대상 버전과 서명 검사 결과를 확인한다. **검증 파일 → 원본 파일별 SHA-256**에서 실제 전달받은 설치본을 대조한다.
4. **구성요소와 고지 원문**에서 설치 위치, 이름, 버전 또는 라이선스를 검색한다. **Mac 원문 미연결**과 **Linux 원문 미연결**은 선언이 없으면서 원문이 없는 경우도 포함한다. **pip 내장 목록**은 두 아키텍처를 구분한다.
5. 원문은 별도 탭으로 열린다. 파일 원문과 근거 경로가 필요한 경우에는 하단의 고지 색인, 두 구성표, IDE 확인 목록과 채점기 인벤토리를 사용한다. JavaScript를 사용하지 않아도 하단의 파일 링크는 열린다.

### 확인한 범위

| 대상 | R8.9에서 대조한 값 | 남은 확인 |
| --- | --- | --- |
| 교수자용 Mac 키트 | 외부 Python wheel 9개, 고지 파일 13개. 9개 모두 서버 설치 규격의 이름·버전·해시 일치 | 의존성이 포함한 다른 코드와 고지 조건 검토 |
| 기관 서버 | 소스 목록 304개 일치. 교수자와 기관 서버 wheel은 ZIP 해시가 다르며 내부 파일 194개의 경로와 내용은 모두 일치 | 확정 커밋으로 다시 빌드하고 같은 시험 반복. 자체 제품 이용 조건 확정 |
| 서버 설치 후보 | Python 요구사항 14행. 웹 98개 중 일반 15개, 선택 39개, 개발 44개 | 조건부 설치와 플랫폼에 따라 달라지므로 학교에서 설치한 서버의 실제 목록과 대조 |
| Python 채점 | Linux arm64와 amd64 각각 Debian 패키지 105개, CPython·pip 등을 포함한 고지 124개. 교수자용 이미지와 기관용 arm64 이미지 일치 | pip가 내장한 라이브러리 18개씩의 개별 고지 근거. amd64 실제 장비의 실행 검증 |
| IDE와 VSIX | Mac 1,231개, Linux 1,232개, VSIX 23개의 고지 경로. 바이트가 같은 원문을 합쳐 425개로 보관 | 고지 경로 미연결 154곳과 155곳. 플랫폼마다 NOASSERTION 8곳, UNLICENSED 3곳, 선언 없음 2곳. 이 수치는 서로 겹칠 수 있음 |
| 서명 | R8.9 Mac ZIP을 임시 폴더에 새로 풀어 앱과 내부 구성요소를 검사. `codesign --verify --deep --strict` 통과. 임시 서명 `adhoc` | 정식 배포 서명·공증, Windows 배포본 및 학교 실장비 인수 |

검색 결과 2,892건은 설치 경로, 이미지별 항목, 고지 파일 및 설치 후보를 포함한다. 같은 라이브러리가 여러 번 표시될 수 있다. 검색 화면의 **동봉**은 해당 원문을 가져올 수 있다는 뜻이다. 자료 생성기는 재배포나 출시를 승인하지 않는다. 선언을 특정할 수 없는 항목, 내장 코드, 연결되지 않은 원문의 적용 대상은 별도로 확인한다. 자세한 IDE 검토 절차는 [Python IDE 라이선스 검토](python-license-review.md)와 [기관별 IDE 배포](ide-signed-releases.md)를 참고한다.

### R8.9 재구성

저장소 루트에서 Python 3.12를 사용한다. 생성기는 [교수자 시연판](../testing/python-release-rehearsal.md)과 [기관 평가판](../testing/python-institution-install.md)의 원본 ZIP 2개, 같은 버전의 IDE 두 개와 VSIX, `ide-notice-review.json`을 읽는다. [검사기에 고정한 여섯 파일의 SHA-256](../../scripts/build_python_review.py)이 맞아야 한다. 설치 파일의 코드를 실행하거나 새로 내려받지 않는다.

```sh
base=build/python-class-demo
kits="$base/institution-r8.9/verified"
output="$base/Autograde-Python-Review-R8.9.zip"
python3.12 -IB scripts/build_python_review.py \
  --presenter "$kits/0.5.34/Autograde-Python-Presenter-0.5.34-R8.9-Classroom.zip" \
  --institution "$kits/Autograde-Institution-Evaluation-R8.9.zip" \
  --ide-dir "$base/0.5.34" --output "$output"
```

결과물은 새 경로에만 저장한다. 완료 시 표시되는 검증값은 ZIP과 별도 경로로 전달한다. 기존 파일은 덮어쓰지 않는다. Mac은 설치 ZIP을 임시로 복사하고 앱 전체를 풀 수 있는 공간이 필요하다. Mac 이외의 환경에서는 서명 검사 상태가 `not_checked`로 기록되므로 두 검토 ZIP의 SHA-256이 달라진다.

압축을 푼 폴더에서 macOS는 `shasum -a 256 -c SHA256SUMS`, Ubuntu는 `sha256sum -c SHA256SUMS`로 내부 파일을 대조한다. 각 고지 원문은 바이트를 보존한다. HTML 원문도 텍스트 확장자로 저장한다. `review.json`은 추적용 통합 목록이며 학생 정보, 제출 기록, 모범 답안과 실행 파일은 검토 ZIP에 포함하지 않는다.

### R8.9 자동 검사

로컬 Chrome과 Playwright가 설치된 Python 환경에서 신뢰할 수 있는 검증값을 `REVIEW_SHA256`에 넣고 실행한다.

```sh
python3.12 -m pytest -q tests/unit/test_build_python_review.py tests/unit/test_delivery_*.py
python3.12 -IB tests/isolated/verify_python_review.py \
  --archive "$output" --sha256 "${REVIEW_SHA256:?}"
```

브라우저 시험은 외부 연결을 끄고 360·768·1,300px에서 모든 파일 링크의 대상, 단축 필터, 검색, 페이지 전환, 빈 결과 복구와 원문 열기를 확인한다. 이 검사는 R8.9와 IDE 0.5.34에 맞춰져 있다. 변경 버전은 입력 해시, 채점 이미지 출처, 구성요소와 시험 결과를 다시 검토한 뒤 새 목록으로 관리한다.
