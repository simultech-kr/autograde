# R10.49.59 통합 설치본 검토

**내부 배포 담당자용입니다.** 학교에 전달할 후보와 같은 파일을 선택하고 원문 출처를 확인합니다. 각 항목의 재배포 승인, 소스 제공 여부와 발행자 서명은 별도로 확인합니다. 학생에게는 [첫 수업 안내](../guide/first-class-59.html#student)를 전달하세요.

[넓은 화면](../testing/assets/class-review59/catalog-1366.png) · [좁은 화면](../testing/assets/class-review59/catalog-375.png) · [별도로 확보한 고지문](../testing/assets/class-review59/supplement-375.png) · [기존 서버 검토 43건](server-sources-59.md)

## 한 설치판을 검토하는 순서

내부 검토용 ZIP은 `Autograde-Classroom-Review-R10.49.59.zip`입니다. [압축본 대조 기록](../testing/assets/class-review59/archive.json)의 `archive.sha256`과 파일 지문을 비교하고 전체 폴더를 새 위치에 풀어 사용합니다. 서버나 IDE를 설치하는 파일은 포함되지 않습니다.

1. 검토용 폴더 `Autograde-Classroom-Review-R10.49.59`에서 `START.html`을 엽니다. 원문 링크에 필요한 `notices` 폴더와 나머지 파일을 함께 보관합니다. 서버를 시작하거나 로그인할 필요가 없습니다.
2. **검토할 설치판**에서 운영체제와 인증 방식을 선택합니다. **파일 지문 확인**에서 통합 ZIP과 채점기, 좌석 점검 도구의 SHA-256을 배포 대상과 비교합니다. 지문이 일치하지 않으면 해당 파일을 전달하지 않습니다.
3. **Python 채점기**에서 `bash`를 검색합니다. 항목을 열고 **출처와 파일 지문**을 펼치면 설치 버전 `5.2.15-2+b13`과 소스 버전 `5.2.15-2`를 따로 확인할 수 있습니다. **저작권 문서 열기**는 해당 이미지에서 가져온 문서를 새 탭에 표시합니다.
4. **pip 내장 코드**에서 `packaging`을 검색합니다. 보충 자료에만 있는 원문 세 편을 확인합니다. 이 화면에서 읽을 수 있어도 현행 설치본에 포함된 것은 아닙니다. 전달 형태, 고지 추가와 소스 확보가 필요한 항목을 담당자에게 전달합니다.
5. **서버 검토 항목**에서 선택한 판에 해당하는 항목을 확인합니다. **설치·좌석 도구**에서 설치 검사기와 좌석 프로그램, **채점기 실행 파일**에서 실행 코드와 이미지 지문을 확인합니다.
6. **목록 CSV 저장**은 해당 범위에서 검색한 모든 페이지를 저장합니다. 검색어를 지우면 해당 범위 전체가 저장됩니다. **자료 받기**는 여섯 판의 JSON과 선택한 CPU의 CycloneDX 1.6 부분 목록을 제공합니다. 검토 목록과 승인 기록은 별개입니다. 서버 항목은 [검토 회신 절차](source-responses.md)를 따릅니다.

## 실물과 대조한 범위

| 구분 | 확인한 근거 | 검토 시 주의할 점 |
| --- | --- | --- |
| 서버 | Apple Silicon Mac, Ubuntu AMD64·ARM64의 표준판과 Google 연동판 6종에서 서버 검토 항목 43개가 연결됨 | 판별 33~35개가 겹칩니다. 각 판의 항목 수를 합산하지 않습니다. |
| 채점 이미지 | Linux AMD64와 ARM64 각각 Debian 설치 패키지 105개, 소스 이름·버전 73쌍, CPython 3.12.14, pip 25.0.1 | 소스 이름과 버전은 설치 기록의 `Source`에서 가져옵니다. 생략된 필드는 각각 `Package`와 `Version`을 사용합니다. 실제 소스 파일 제공은 확인하지 않았습니다. |
| 공급 원문 | 채점기 안의 고지 124개씩과 별도 보충 자료 21개를 비교하고 동일한 내용은 한 번만 저장 | 경로와 CPU별 연결은 유지합니다. 서로 다른 원문은 109개입니다. 공통 라이선스 문서가 개별 패키지의 적용 조건을 확정하지 않습니다. |
| pip 내부 | CPU마다 18종의 파일 280개를 고정된 pip 원본 자료와 대조 | 개별 고지문 21개는 채점기 밖의 기술 검토 자료입니다. |
| 추가 도구 | 통합 ZIP당 8개 파일, 좌석 프로그램 안의 Python 파일 12개, 검사기와 안내문 생성 경로 및 채점기 시작 파일을 대조 | Python 정적 import와 선언된 리소스를 점검했습니다. 추가 도구 전용 고지 파일은 없으며 동적 의존성과 자체 코드의 권한을 별도로 확인합니다. |

`grader-linux-*.cdx.json`은 CPU마다 125개 항목을 포함합니다. 작성 범위는 채점 이미지이며 `incomplete`로 표시합니다. 학생 IDE, 운영체제에 이미 설치된 Python·Docker·브라우저, 외부 수령 도구와 갱신본은 이 부분 목록에 들어 있지 않습니다. [출시 조건](commercial-readiness.md)

## 원본부터 재현하기

macOS 또는 Ubuntu의 일반 사용자 계정으로 저장소 루트에서 실행합니다. 실물 6종을 다시 조립·대조하므로 통합판뿐 아니라 그때 사용한 서버, 좌석, 갱신, 수령, 실습 자료를 같은 배포 자료 상위 폴더에 둡니다. 원본을 새 위치로 옮겼다면 아래 `media`만 실제 경로로 바꿉니다. 기존 판의 자료를 덮어쓰지 않습니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
supplement="$media/Autograde-Python-R10.49.17-components/sources/Autograde-Pip-Vendor-Review.zip"
out="$media/Autograde-Classroom-Review-R10.49.59"
python3.12 -ISB scripts/build_classroom_review.py \
  --media "$media" --supplement "$supplement" --output "$out"
```

이미 만든 폴더가 있으면 위 생성 명령을 건너뛰고 같은 변수로 다음 명령만 실행합니다. 검토 결과의 지문 파일이 함께 바뀐 경우도 잡기 위해 원본에서 다시 산출합니다.

```bash
python3.12 -ISB scripts/build_classroom_review.py \
  --media "$media" --supplement "$supplement" --output "$out" --check
```

압축본을 만들 때는 생성 명령의 마지막 인수를 `--output "$out.zip"`으로 변경합니다. 압축본을 확인할 때도 같은 경로에 `--check`를 붙이세요. 기존 경로를 덮어쓰지 않습니다. 압축 파일의 SHA-256과 안쪽 `SHA256SUMS` 파일의 SHA-256은 서로 다릅니다.

빌드 때의 스키마 확인도 재현하려면 `jsonschema 4.25.1`, `referencing 0.37.0`이 설치된 Python 3.12 가상환경에서 `-ISB` 대신 `-IB`를 사용하고 `--schemas "$schemas"`를 추가합니다. 지정한 폴더에는 [저장소의 검증기가 지정한 지문](../../scripts/check_mac_trial_sbom.py)과 일치하는 `bom-1.6.schema.json`, `spdx.schema.json`, `jsf-0.82.schema.json`이 있어야 합니다. 검증기는 외부에서 스키마를 가져오지 않습니다. 스키마 옵션을 생략하면 결과에 `schema_checked: false`가 표시됩니다.

## 검증 기록

2026년 12월 28일 두 기종의 스키마를 검사하고 처음부터 다시 생성한 114개 파일을 원본과 대조했습니다. 압축을 푼 뒤 같은 브라우저 시험을 반복했고, 시험 기록과 3개 화면 캡처가 모두 일치했습니다. [파일별 지문](../testing/assets/class-review59/review-files.sha256) · [전체 대조 결과](../testing/assets/class-review59/verified.json) · [회귀 시험](../testing/assets/class-review59/tests.log.txt) · [브라우저 시험](../testing/assets/class-review59/browser.json)

네트워크를 끈 Chrome에서 9개 너비와 두 테마로 메뉴 위치 108건을 비교하고 설치판과 검토 범위 36개 조합을 열었습니다. 검색·페이지 전환, 원문 세 편 열기, CSV 필터, 다운로드한 JSON과 원본의 일치 여부를 확인했습니다. Playwright와 Chrome을 준비한 시험 환경에서 새 경로에 기록을 남길 수 있습니다.

```bash
tmp="$(mktemp -d)"
python3.12 -IB tests/isolated/check_classroom_review_ui.py \
  --root "$out" --output "$tmp/browser"
```

[개발용 복사본 정리](build-storage.md) · [설치본과 좌석 시험](../testing/classroom-59.md)
