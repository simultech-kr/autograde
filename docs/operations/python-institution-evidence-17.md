# Python 수업 시연과 기관 검토 · R10.49.17

## 다른 PC로 시연을 가져갈 때

**`Autograde-Python-Travel-R10.49.17-Instructor-Only.zip` 하나만 복사**합니다. 새 폴더에 압축을 모두 풀고 Chrome에서 **START.html → 3분 수업 체험 열기**를 선택하세요. 수업 체험, 발표 순서, 교수자 직접 실습 기록, 수업 화면 9장을 인터넷 연결이나 Python 설치 없이 사용할 수 있습니다. 수업 화면은 모의 수업에서 촬영한 예시입니다. 실제 학생이나 운영 서버에 연결되지 않습니다.

* 교수님이 직접 실습하실 때는 체험 탭을 닫고 첫 화면에서 다시 엽니다. 별도로 저장한 관찰 CSV는 PC에 남습니다.
* 체험에는 예시 답안과 비공개 테스트가 있습니다. **학생에게 연습 자료 주기**에서 내려받은 `Autograde-Student-Bicycle.zip`만 학생에게 전달하세요.
* 과제 등록용 파일이 필요하면 [전체 시연 자료](python-feedback-delivery.md)를 사용합니다. 휴대용 ZIP에는 서버 설치, 과제 등록, 구매 검토용 자료가 없습니다.

휴대용 ZIP은 기존 11개 수령 파일의 검증 범위에 포함되지 않는 별도 시연본입니다. 발행자 서명이 없으므로 전달 경로와 별도로 확인한 SHA-256을 대조하세요.

```text
84a580d46b4e998f680481549600921d8572e28e07f25e679708c064835208be
```

## 기관 검토까지 진행할 때

`output/Autograde-Python-Show-R10.49.17.html`을 Chrome에서 엽니다. 시연용 첫 화면은 아래 세 폴더를 상대 경로로 엽니다. 첫 화면만 복사하면 연결이 끊어집니다. 다른 PC에서 교수님이 체험할 때는 [교수자 시연 ZIP](python-feedback-delivery.md)을 전달하고 압축을 모두 풀어 **START.html → 3분 수업 체험 시작**을 사용하세요. 교수자용 ZIP에는 정답과 비공개 테스트가 있습니다.

| 같은 위치에 둘 폴더 | 여는 자료 |
| --- | --- |
| `Autograde-Python-Classroom-R10.49.17` | 오프라인 Python 체험, 서버 수업 화면 9장, 배포할 ZIP 확인 |
| `Autograde-Python-R10.49.17-review-v2` | 기관 구성 명세, 설치 환경별 검토 사항, 소프트웨어 고지 원문 |
| `Autograde-Python-Verify-R10.49.17` | 수령 대상과 원본 확인, 발행자 서명 선택 검증 |

### 교수자에게 시연할 때

**발표 순서와 예상 결과**를 펼치고 **3분 수업 체험 열기**를 누릅니다. 31분부터 요금이 발생하는 상황에서 세 학생이 같은 실수를 했습니다. A와 B에게만 힌트를 보내고 C의 점수 화면과 비교하세요. A의 첫 답안은 40분과 41분을 모두 500원으로 처리합니다. 코드를 고치고 두 예제를 확인해도 점수는 60점입니다. 모의 재제출을 마친 뒤 100점과 이전 최고 60점을 확인합니다. 피드백 이후 변화에서 A의 바뀐 코드와 재제출을 기다리는 B를 찾습니다.

### 교수님이 직접 해 볼 때

수업 체험 탭을 닫고 다시 열어 초기 상태로 시작합니다. 교수님에게 다음 과제를 주고, 직접 수행할 때까지 조작 순서와 정답은 가려 둡니다.

> 세 학생이 함께 틀린 이유를 찾아 A와 B에게 힌트를 보내 주세요. A가 코드를 고친 뒤 실제로 다시 제출했는지, 어떤 부분을 수정했는지 확인해 주세요. 아직 재제출을 기다리는 학생도 찾아 주세요.

시연자가 **교수자 직접 실습 기록**에서 실제로 관찰한 결과를 선택합니다. 교수님이 스스로 해결한 경우 **혼자 완료**, 사용법 안내나 대리 조작이 필요했던 경우 **도움 필요**, 시도했지만 끝내지 못한 경우 **중단**으로 기록합니다. 시도하지 않은 항목은 빈 상태로 둡니다. 한 항목만 선택해도 **기록 CSV 저장**을 사용할 수 있습니다. 예를 들어 첫 단계에서 멈췄다면 첫 항목만 **중단**으로 표시하고 저장합니다. 나머지 세 항목은 CSV에 **미시도**로 남습니다.

CSV에는 평가판, 관찰 항목, 결과만 저장됩니다. 이름과 학번은 입력하지 않습니다. 자동 수집이나 서버 전송은 없으며 탭을 닫거나 새로고침하면 선택이 사라집니다. 직접 저장한 파일은 PC에 남습니다. 이 기록은 사용성 개선을 위한 관찰 자료이며 학교의 도입 승인이나 실제 교내망 시험을 대신하지 않습니다.

## 전산·구매 담당자에게 설명할 때

1. **수업 자료와 기관 검토 → 전달할 ZIP 확인**에서 학생용 원본과 교수자 시연 ZIP을 구별합니다. 학생에게는 `Autograde-Student-Bicycle.zip`만 전달합니다.
2. **구성 명세**에서 사용할 판과 운영체제를 고릅니다. 표준판은 374개, Google 선택판은 382개 구성요소를 확인합니다. 각 환경의 명세에 공통 브라우저 실습과 해당 CPU의 채점기 구성도 포함했습니다. Google 선택판의 패키지 8개가 포함되어도 기관의 관리자 설정에서 기능이 자동으로 켜지지는 않습니다.
3. **근거와 남은 작업**에서 환경과 업무를 선택합니다. 전체 검토 이력 36행 가운데 한 행의 버전을 확인했고, 35행이 검토 대상으로 남아 있습니다. 설치 환경별 점검 CSV는 각각 31행이며 다른 환경과 공통인 항목이 있습니다.
4. 검토 표시를 계속 사용하려면 **기록 저장**으로 JSON을 받아 두세요. 불러올 때 동일한 버전과 판을 사용합니다. 최초 명세와 보완판의 검토 기록은 구분합니다.
5. **수령 파일 검증**은 [별도 검증 도구 안내](python-feedback-receipt.md)에 따라 사용합니다. 시연 PC에서 여는 첫 화면은 발행 도구가 검증하는 배포 원본 11개에 포함되지 않습니다. 서명된 배포 자료는 기관이 신뢰할 수 있는 경로로 공개키 지문을 별도로 확인해야 합니다.

### 검토 범위

구성요소 495개, 중복을 제거한 고지 원문 296개와 브라우저 실행 자료 17개 위치를 대조했습니다. 전체 명세와 판별·운영체제별 명세 4개는 CycloneDX 1.6의 부분 명세입니다. 상위 구성요소 아래에 기록된 내장 파일과 제작 입력은 495개에 추가 합산하지 않습니다.

| 남은 업무 | 건수 | 검토할 내용 |
| --- | ---: | --- |
| 원문·계약 확인 | 6 | 자체 서버 계약, client-only 두 위치, server-only, @next/font, unistore |
| 제작 이력 확인 | 8 | 브라우저에 내장된 6개 항목, Babel 번들, undici 내부 fetch |
| 네이티브 구성 확인 | 8 | 운영체제별 SWC, libvips, cffi, cryptography의 소스와 고지 범위 |
| 보충 원문 검토 | 13 | 배포물 밖에서 확인한 고지의 적용 범위와 저작권 표시 |

이전 판과 같은 공개 소스 근거를 사용한 부분은 [원본 대조 설명](python-institution-evidence-16.md)을 참고하세요. 이번 판에서는 전달 폴더, 서버, 교수자용 실습, 표준판과 Google 선택판의 실제 의존성 ZIP을 각각 대조했습니다. **기관 발행자 서명과 공증, 배포에 대한 사용권 검토, 교수자의 독립 시연 및 실습실 현장 시험이 남아 있습니다.** Google 기능을 사용할 기관은 실제 Google 계정으로 로그인하고 Classroom 접근을 허용·철회한 결과도 점검하세요.

### 원본 확인

| 대상 | SHA-256 |
| --- | --- |
| 로컬 시연 시작 HTML | `7496666476fb258fc2c85959f604fa3e328a1b4137f2996d84acd0beb2a05472` |
| 기관 검토 자료 2판 ZIP | `69c8c6900213fea68eaeaf6a733263ef31c52f9200b97f8dae69b7ad24aba788` |
| 2판 SHA256SUMS | `9e1a8d3d6396642f8033ef9694816fbb9841691415108c8bb569c3d9da5661b1` |
| 최초 구성 명세 ZIP | `22b5681d3697a6c91f2be2ee36e20d7547b5338e9d66c6d30f4e007637aaf732` |
| 최초 구성 명세 SHA256SUMS | `c690432d1b61a0d60c44293f14ae16ac647f0531ff936e66ac2dbec59cc94ac8` |

### 출처 검토 보충 자료

`Autograde-Python-R10.49.17-supplement.zip`을 기존 검토판과 함께 전달합니다. 외부에서 확인한 원문과 배포 당시 실제 포함된 원문을 구분합니다. 기존 검토 35건의 판단은 유지합니다. ZIP의 SHA-256은 `0c48dfb5e4e1851d40e5612da1ea12bd6d1a5071d3de59c103f463b09bfef5f5`입니다.

* `rust/review.csv`는 자체 고지문이 없는 Rust 패키지 70개의 출처 대조표입니다. 소스와 버전이 일치한 SWC 37개, 버전 차이가 있는 [React](https://github.com/facebook/react/blob/fba23062c47c205839c1cff054ae8a5c380eec43/compiler/Cargo.toml) 11개, 기존 참조 20개, 원문 확인이 필요한 2개를 나눴습니다. 소스 대조만으로 최종 바이너리에 들어갔는지는 판단할 수 없습니다.
* `web/evidence.json`은 Mac·Ubuntu의 표준판과 Google 선택판에 들어 있는 [undici 내장 fetch](https://github.com/nodejs/undici/tree/ff9cc5e8556f488c045c884b4de367c5faed8522/lib/web/fetch) 파일 12개를 대조한 기록입니다. [fontkit 고지문](https://github.com/foliojs/fontkit/commit/d65a577ea30bfce9ce84dc8045860b2abbc1968b)은 입력 시점 이후의 자료여서 별도 검토가 필요합니다.

## 개발팀 재현 절차

휴대용 시연 ZIP을 만들 때는 저장소 루트에서 아래 명령을 실행합니다. `--output`은 새 경로에만 기록합니다. 이미 만든 파일은 `--check`로 확인합니다.

```sh
out="$(cd ../output && pwd -P)"
handoff="$out/Autograde-Python-Classroom-R10.49.17"
portable="$out/Autograde-Python-Travel-R10.49.17-Instructor-Only.zip"
python3.12 -ISB scripts/build_faculty_travel.py --handoff "$handoff" --output "$portable"
python3.12 -ISB scripts/build_faculty_travel.py --handoff "$handoff" --check "$portable"
```

Chrome과 Playwright가 준비된 별도 시험 환경에서 다음 명령으로 압축 해제 후 연결, 모의 재제출, 학생 ZIP 내려받기와 공개 예제 실행을 검사합니다.

```sh
python -IB tests/isolated/check_faculty_launch.py --travel-zip "$portable" \
  --sha256 84a580d46b4e998f680481549600921d8572e28e07f25e679708c064835208be \
  --screenshots "$PWD/build/travel-check"
```

저장소 루트에서 Bash와 Python 3.12를 사용합니다. 명세 검증에는 jsonschema와 referencing, 화면 시험에는 Playwright와 Chrome을 준비합니다. 별도 가상환경을 쓸 때는 실행 전에 `BROWSER_PYTHON`에 Playwright가 설치된 Python 경로를 지정합니다. `schemas`는 검증기에서 지정한 CycloneDX 1.6 원본 스키마 세 개를 담은 폴더입니다. 출처 검토 자료를 다시 내려받을 필요는 없습니다.

```bash
set -eu
umask 077
browser_python="${BROWSER_PYTHON:-python3.12}"
out="$(cd ../output && pwd -P)"
kit="$out/Autograde-Python-Classroom-R10.49.17"
initial="$out/Autograde-Python-R10.49.17-components"
review="$out/Autograde-Python-R10.49.17-review-v2"
offline="$out/python-offline-1049-3"
schemas="$PWD/build/python-professor-check/notice-review/CycloneDX-1.6"
work="$(mktemp -d "$PWD/build/review17.XXXXXXXX")"
mkdir "$work/babel" "$work/browser"
cp "$initial/babel/babel-inputs.json" "$initial/babel/"*.txt "$work/babel/"
cp "$initial/browser/source-trees.json" "$work/browser/source-trees.json"
cp "$initial/browser/reference-r10.49.7.json" "$work/browser/source-review.json"
for ext in "" ".zip"
do
  python3.12 -ISB scripts/build_institution_review.py --release R10.49.17 --bundle \
    --handoff "$kit" --offline "$offline" --supplements "$initial/sources" \
    --babel "$work/babel" --browser-sources "$work/browser" --check "$initial$ext"
  python3.12 -ISB scripts/build_institution_lineage.py --release R10.49.17 \
    --review "$initial" --offline "$offline" --sources "$review/evidence" --check "$review$ext"
done
python3.12 -B tests/isolated/check_institution_inventory.py "$review" "$schemas"
"$browser_python" -B tests/isolated/check_institution_evidence.py --release R10.49.17 --root "$review" \
  --sha256sums 9e1a8d3d6396642f8033ef9694816fbb9841691415108c8bb569c3d9da5661b1 \
  --screenshots "$work/evidence"
"$browser_python" -B tests/isolated/check_feedback_review.py --root "$review" --screenshots "$work/catalog"
"$browser_python" -B tests/isolated/check_feedback_audience.py --release R10.49.17 \
  --root "$review" --handoff "$kit" --screenshots "$work/files"
python3.12 -ISB scripts/build_faculty_launch.py --artifacts "$out" --check
"$browser_python" -B tests/isolated/check_faculty_launch.py \
  --page "$out/Autograde-Python-Show-R10.49.17.html" --screenshots "$work/show"
```

새 시연 PC에서는 배포물과 검토 자료 및 압축을 푼 검증 도구를 위 구조로 준비합니다. 최초 한 번 `--check` 대신 `--create`를 사용해 시연 첫 화면을 생성합니다. 원본과 시연 페이지가 일치하지 않거나 같은 이름의 파일이 이미 있으면 덮어쓰지 않습니다.

보충 자료를 같은 이름의 폴더에 풀고 위에서 설정한 경로를 사용해 다음 두 검사를 진행합니다. 폴더는 파일 목록까지 대조하므로 운영체제가 추가한 숨김 파일도 없어야 합니다.

```bash
extra="$out/Autograde-Python-R10.49.17-supplement"
inputs=(--review "$review" --offline "$offline" --web "$extra/web" --rust "$extra/rust/original.zip")
python3.12 -ISB scripts/build_institution_supplement.py "${inputs[@]}" --check "$extra"
python3.12 -ISB scripts/build_institution_supplement.py "${inputs[@]}" --check-archive "$extra.zip"
```

재생성할 때는 검증 옵션을 `--output "$work/supplement"` 또는 `--archive "$work/supplement.zip"`으로 바꿉니다. 원본 검토판의 npm 고지 ZIP까지 다시 만드는 경우에만 `git show 2eae2a1:web/package-lock.json > "$work/original-lock.json"`으로 검토 당시 원본을 꺼내 `scripts/institution_npm_origins.py`에 `--lock "$work/original-lock.json"`을 추가합니다. 현재 개발용 잠금 파일과 예전 설치 묶음을 섞지 마세요.
