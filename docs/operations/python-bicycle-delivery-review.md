# Python 시연 앱과 기관 설치판의 배포 전 검토

**현재 평가본**은 [Mac 1.10과 R10.49.41 배포 전 검토](python-mac-faculty-110.md#배포-자료-대조)를 사용하세요. [이전 Mac 1.9와 R10.49.40 기록](python-mac-faculty-19.md#배포-자료-대조)도 보존합니다. 교수자 시연은 [Mac 앱 수업 안내](python-bicycle-mac.md)에서 시작합니다.

## 이전 평가본 1.7과 R10.49.38

이 문서는 개발팀과 기관 전산 담당자가 Mac 앱 1.7과 기관 신규 설치판 R10.49.38을 검토할 때 사용합니다. [새 평가본의 파일 지문과 브라우저 검사](evidence/python-semester-publication/check.json)를 확인하세요. 이전 버전은 [1.6과 R10.49.37](evidence/python-semester-gradebook/check.json), 1.5와 R10.49.36끼리만 검증할 수 있습니다.

[이전 1.5와 .36의 검증 기록](evidence/python-delivery-review/check.json) · [고지 원문 확인 화면](evidence/python-delivery-review/missing-1366.png) · [좁은 화면](evidence/python-delivery-review/review-320.png)

## 검토 순서

검토 ZIP에는 서버 실행 파일이 없습니다. R10.49.38 원본은 신규 시험 설치용입니다. [R10.49.38 갱신 ZIP](python-publication-upgrade-checks.md)에는 같은 두 원본과 .32~.37 설치본을 위한 외부 전환 도구가 들어 있습니다. [검증 결과](evidence/python-publication-update/check.json)에서 ZIP과 별도 안내 화면을 대조하세요.

이전판도 별도 기록을 남겼습니다. 이전 R10.49.37 신규 설치본과 같은 서버 파일을 [기관 갱신 ZIP](python-classroom-update-1049-37.md)에도 사용합니다. 이 ZIP의 전환 도구·프록시 대조·공개 이력 복구 검사는 [별도 갱신 검증 기록](evidence/python-semester-update/check.json)에서 확인하세요. 이전 [기관 갱신 도구](python-classroom-update-1049-36.md)와 [이전 갱신 검증 기록](evidence/python-bicycle-update/check.json)은 R10.49.36에만 해당합니다.

1. 별도로 확인한 기록의 `delivery_review.zip_sha256`과 `Autograde-Python-Delivery-Review-1.7-R10.49.38.zip`을 대조합니다. 같은 ZIP 안의 정보만으로 원본 출처를 판단하지 않습니다.
2. 빈 폴더에 풀고 `START.html`을 엽니다. 앱이나 서버를 설치할 필요가 없습니다. **검토할 환경**을 고릅니다.
3. **고지 원문 없음**에서 이름을 클릭해 같은 구성품의 위치를 확인합니다. `follow-up.csv`를 폴더 밖에 복사하고 담당자, 처리 결과, 근거 문서, 검토일을 기록합니다. 외부 4종은 client-only, @next/font, server-only, unistore입니다. 자체 서버 제공 범위도 한 행으로 관리합니다. 현재 목록 CSV에는 화면에서 고른 조건과 일치하는 모든 페이지가 들어갑니다.
4. **버전 미확인**과 **추가 검토**를 열고 근거를 대조합니다. 내장 코드 버전과 상위 제품 버전을 구분합니다. 조건 검토가 필요한 구성품, 확정되지 않은 버전, 원문이 없는 항목은 서로 겹칩니다.
5. 학생에게는 **과제 페이지에서 생성하는 실습 ZIP**을 제공합니다. 설치판 내부의 기본 ZIP은 고지 9개로 구성된 템플릿입니다. 서버의 [학생 자료 생성 경로](../../src/autograde/python_lab_sharing.py)에서 [보충 고지](../../src/autograde/python_lab_browser.py)를 합칩니다. Mac 앱의 학생용 ZIP과 연습 HTML에서 기본 9개와 보충 5개의 제목, 출처, 원문 및 순서를 대조했습니다. 전체 텍스트는 `lab-notices.txt`에 있습니다.

| 검토 단위 | 구성품 행 | 고지 원문 없음 | 버전 미확인 | 추가 검토 |
|---|---:|---:|---:|---:|
| Mac 앱 1.7 | 374 | 5 | 7 | 205 |
| 기관 표준판 기종별 | 241 | 6 | 8 | 33 |
| Google 연동판 기종별 | 249 | 6 | 8 | 34 |
| 두 기관판의 공통 근거를 합친 전체 | 628 | 11 | 15 | 243 |

서버는 Ubuntu x86-64와 Mac ARM64를 구분합니다. 서버 두 판의 구성품을 합치면 254행입니다. 앱과 서버에 각기 들어간 구성품은 배포 위치가 달라 따로 기록했습니다. 원문 파일은 동일 내용의 사본을 합쳐 349개입니다.

## 검토 자료 재생성

저장소 루트에서 Python 3.12로 실행합니다. 전용 입력 5개가 필요합니다. 두 배포 폴더, R10.49.32 검토 원본, 웹 패키지 원본 `../output/Autograde-Python-R10.49.19/operations/offline/standard/macos-arm64.zip`, Mac 실행 도구 원본 `../output/python-classroom-mac-1049-2/Autograde-Python-Classroom-Setup-10.49.2-arm64.zip`입니다. 기존 자료를 덮어쓰지 않도록 새 경로를 지정합니다.

```sh
set -eu
work=$(mktemp -d)
out="$work/Autograde-Python-Delivery-Review-1.7-R10.49.38"
mac=../output/Autograde-Python-Bicycle-Mac-1.7
site=../output/Autograde-Python-Institution-R10.49.38
python3.12 -IB scripts/build_bicycle_review.py \
  --mac "$mac" --installation "$site" \
  --reference ../output/Autograde-Python-Review-R10.49.32 --output "$out"
python3.12 -IB scripts/verify_bicycle_delivery.py --review "$out" \
  --mac "$mac" --installation "$site" \
  --manifest-sha256 2dcbf0c7f5f7598434299dab459647ab6605265c1d3e300973959f2d24080d9b
```

배포 파일이나 검토 도구 변경 시에는 새 지문과 변경 내용을 독립 검토합니다. 원본 검토 ZIP은 아래 지문과 대조합니다.

```text
202d43f3a8131b2a99062cddbf00d957a748daf0ce42d3da42ce3b046664ceed
```

## 검사 재현

pytest와 Playwright, 로컬 Chrome이 있는 환경에서 실행합니다. 실제 원본이 없는 PC에서는 실물 검사가 건너뛰어질 수 있으므로 결과에서 생략 여부를 확인하세요.

```sh
python3.12 -B -m pytest -q -W error -p no:cacheprovider -rs \
  tests/unit/test_bicycle*review*.py tests/unit/test_bicycle_web_runtime.py \
  tests/unit/test_build_bicycle_institution.py tests/unit/test_build_bicycle_mac.py \
  tests/unit/test_prepare_bicycle_portal.py tests/unit/test_python_tariff.py
python3.12 -B tests/isolated/check_bicycle_delivery_review.py "$out" "$work/screens"
```

구성품 목록의 스키마 검사는 jsonschema 4.25.1과 [기존 검증기](../../scripts/check_mac_trial_sbom.py)에 고정한 세 스키마가 있는 검토 장비에서 진행합니다. 네트워크에서 스키마를 받지 않습니다.

```sh
python3.12 -B - "$out" <<'PY'
import json, sys
from pathlib import Path
from scripts.check_mac_trial_sbom import validate_schema
validate_schema(Path("build/python-professor-check/notice-review/CycloneDX-1.6"),
                json.loads((Path(sys.argv[1]) / "software.cdx.json").read_bytes()))
PY
```

같은 장비에서 세 번 생성한 검토 ZIP의 바이트가 일치했습니다. 원본 파일 검증, 버전 조합과 구성품 검토 관련 테스트 67개, Chrome의 너비 320·375·768·1,366px 오프라인 검색 및 다운로드 검사를 통과했습니다. 출력에는 실서버 데이터나 학생 기록을 넣지 않습니다.

## 판단 범위

이 결과는 지정한 배포 폴더와 설치 기준에 한합니다. Mac 앱의 7,821개 파일은 내용과 실행 비트를 검증합니다. 표준판 436개와 Google 연동판 437개 파일은 각각 압축 내부를 읽어 대조합니다. 설치 시 내려받을 의존성은 보유한 원본과 잠금값을 근거로 표시합니다. CycloneDX 1.6 자료는 부분 목록이며 전이 의존성 전체를 확정하지 않습니다. 실기관 설치 확인, 외부 배포 조건 검토, Mac 서명·공증은 아직 남아 있습니다.
