# 설치판별 구성 요소와 영향 범위 확인

**R10.49.60 내부 검토용** · 개발사 배포 담당자가 기관에 전달할 파일을 고르고, 특정 패키지를 교체할 때 어느 구성 요소를 다시 시험할지 확인하는 절차입니다. [기존 설치판 검토](classroom-review-60.md)에 연결한 별도 도구입니다. 설치 ZIP과 서버, 학생 IDE에는 변경이 없습니다.

[PC 화면](../testing/assets/dependencies60/browser/overview-1366.png) · [작은 화면](../testing/assets/dependencies60/browser/python-dark-360.png) · [이전 판과 비교](../testing/assets/dependencies60/handoff/review.html) · [미결 항목 접수표](../testing/assets/dependencies60/handoff/intake.csv)

## 검토하는 방법

1. 배포 자료 중 `Autograde-Dependencies-R10.49.60` 폴더에서 **START.html**을 엽니다. 인터넷 연결이나 서버 실행은 필요 없습니다. 원문을 열려면 `notices` 폴더가 함께 있어야 합니다.
2. **설치판 선택**에서 계정 방식과 서버 장비를 고릅니다. **파일 받기 → 판독 범위와 설치 파일 지문**에서 실제 통합 ZIP의 파일명과 SHA-256을 대조합니다. 지문이 다르면 이 목록을 해당 ZIP의 근거로 사용하지 마세요. [실제 ZIP 생성 및 대조](field-release-60.md)를 먼저 진행합니다.
3. **구성 탐색**에서 패키지 이름, 버전 또는 검토 번호를 검색합니다. 예를 들어 `next`를 선택하면 포털이 사용하는 패키지와 포털에서 해당 항목까지의 경로를 확인할 수 있습니다. 같은 이름은 범위, 참조 번호와 지문으로 구분합니다. **이전 항목**은 선택과 검색 조건을 함께 복원합니다.
4. **검토 필요**에서 `component-0261`을 열어 담당자가 확인할 내용을 읽습니다. 자체 서버는 .59와 버전 표기가 같아도 파일 지문이 달라졌습니다. [회신 관리 절차](source-responses.md)에 따라 새 파일을 기준으로 검토합니다. 접수표에는 담당자의 실제 회신만 입력합니다.
5. **근거 자료**에서 고지문 원문과 출처를 확인합니다. 서버 이전 자료, 채점 이미지에 들어 있는 원문, pip 소스에서 별도 확보한 원문은 위치를 구분해 표시합니다. 고지문 290개는 파일 내용이 같은 원문을 한 번만 센 값입니다.
6. **파일 받기**에서 선택한 판의 CycloneDX 1.6 구성 명세와 제외 사유, 전체 6종 비교 요약을 저장합니다. 브라우저에서 내려받기를 제한하면 같은 폴더의 `*.cdx.json`, `*.excluded.json`, `summary.json`을 사용합니다.

## 수치의 의미

| 설치판 | 구성 항목 | 의존 선언을 조사한 항목 | 직접 의존 관계 | 서버 검토 필요 |
| --- | ---: | ---: | ---: | ---: |
| 표준판 | 395 | 185 | 355 | Mac ARM64와 Ubuntu AMD64 각 33건, Ubuntu ARM64 34건 |
| Google 연동판 | 403 | 193 | 365 | Mac ARM64와 Ubuntu AMD64 각 34건, Ubuntu ARM64 35건 |

설치판마다 통합 ZIP 자체를 제외한 파일과 프로그램을 셉니다. 서버 검토는 6종에서 겹치는 항목을 합치면 **43건**입니다. 검토 결과나 승인을 자동으로 부여하지 않습니다. 이 도구는 이번 판을 만들 때의 미결 목록을 보여주며 회신을 받은 뒤의 상태는 [검토 기록](source-responses.md)에서 따로 관리합니다.

| 범위 | 확인한 내용 | 해석할 때 주의할 점 |
| --- | --- | --- |
| 웹 포털 | npm 패키지 66개, 직접 관계 93개. 일반 의존 경로 22개, 개발 경로에만 있는 패키지 44개 | 대상 환경과 맞지 않는 30개와 상위 항목이 제외된 2개, 없는 선택적 peer 6건을 따로 기록했습니다. 개발에 쓰이는 파일도 설치 매체에는 포함될 수 있습니다. |
| Python 서버 | 표준판은 자체 서버와 wheel 12개, 직접 관계 13개. Google 연동판은 자체 서버와 wheel 20개, 관계 23개 | CPython 3.12.0, Mac ARM64 11.0 호환 태그 또는 Ubuntu 24.04 glibc 2.39 기준으로 배포판의 선언을 판독합니다. 실제 기관의 Python 버전은 별도로 확인합니다. |
| Linux 채점기 | CPU별 Debian 105개. Depends 176개와 Pre-Depends 75개에서 중복을 합쳐 249개 관계 확인 | 필수 의존과 설치된 제공자를 확인했습니다. 예를 들어 `base-files`의 `awk`는 `mawk`가 제공합니다. `usrmerge`는 설치되지 않아 지정된 대안 `usr-is-merged`로 충족합니다. |

**파일에 포함되는 관계**와 **패키지에서 선언한 의존 관계**를 구분합니다. 검사 대상에서 의존 항목이 없으면 `dependsOn: []`로 기록합니다. 조사하지 않은 항목은 의존 목록에서 생략합니다. 상위 경로에는 가능한 경로 중 하나를 표시합니다. 실제 실행 과정, 학생 IDE, 호스트의 Docker와 운영체제 전체, 모든 내장 코드까지 확인한 명세는 아닙니다. 여섯 파일 모두 `aggregate: incomplete`, 요약은 `full_sbom: false`입니다.

## 개발사에서 재검사하기

macOS 또는 Ubuntu의 일반 사용자로 저장소 루트에서 실행합니다. [채점기 포함 설치판 대조](classroom-review-60.md#개발사에서-재검사하기)에 사용하는 원본, .60 Classroom-Review와 보관된 .59 시험 원본을 준비합니다. 원본 폴더에 새 설치판을 만드는 동안에는 회귀시험을 실행하지 마세요. 시험 중 원본 목록에 파일이 추가되어도 검사가 중단됩니다.

검사에는 Python 3.12 가상환경을 사용합니다. 확인한 패키지는 `packaging 26.4`, `jsonschema 4.25.1`, `referencing 0.37.0`이며 회귀시험에는 `pytest 8.4.2`, 화면 시험에는 `playwright 1.66.0`과 Chrome을 사용했습니다. `schemas`에는 [검증기](../../scripts/check_mac_trial_sbom.py)에 지문이 고정된 `bom-1.6.schema.json`, `spdx.schema.json`, `jsf-0.82.schema.json`이 있어야 합니다. 검사 중에 설치판의 코드를 실행하거나 인터넷에서 패키지를 가져오지 않습니다.

```sh
set -eu
umask 077
media="$(cd ../output && pwd -P)"
schemas="$PWD/build/python-professor-check/notice-review/CycloneDX-1.6"
out="$media/Autograde-Dependencies-R10.49.60"
mkdir -p build
run="$(mktemp -d "$PWD/build/dependencies-60.XXXXXXXX")"
python3.12 -IB scripts/build_classroom_dependencies.py \
  --media "$media" --schemas "$schemas" --output "$out" \
  --check --test-report "$run/tests" >"$run/check.json"
python3.12 -IB tests/isolated/check_classroom_dependencies.py \
  --folder "$out" --output "$run/browser"
(cd "$out" && shasum -a 256 -c SHA256SUMS)
```

처음 만드는 경우 첫 명령의 `--check --test-report "$run/tests"`를 빼고 새 경로에 생성한 뒤 위 순서로 확인합니다. 원본 대조만 하려면 `--check`만 지정합니다. 확인에 성공하면 `tests/summary.json`의 `scratch_removed`가 참입니다. 실패하면 `tests/work-*/tests.log`와 작업 폴더를 보존합니다. [자동 정리 범위](build-storage.md)를 참고하세요.

## 이번 판의 기록

[생성](../testing/assets/dependencies60/build.json)과 [재검사](../testing/assets/dependencies60/check.json)에서 305개 파일, 합계 6,486,151바이트가 일치했습니다. 지문 목록의 SHA-256은 `382804d04aa2b0bfbc99f99f677369ad3a885da45bf07a31922ded26f931cfbd`입니다. [오프라인 Chrome](../testing/assets/dependencies60/browser/browser.json)에서 24개 화면 조합, 메뉴 선택 48회, 이전 항목 복원 24회와 실제 다운로드 18회를 확인했습니다. [회귀시험 263건과 정리 기록](../testing/assets/dependencies60/tests/summary.json) 및 [검사 자료 지문](../testing/assets/dependencies60/SHA256SUMS)을 함께 보관합니다.
