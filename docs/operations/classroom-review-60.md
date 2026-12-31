# 채점기를 포함한 기관 설치판 검토 · R10.49.60

배포 담당자가 기관의 운영체제와 계정 방식에 맞춰 **어떤 서버와 채점기, 좌석 도구를 전달하는지** 확인하는 내부 자료입니다. 서버 검토 항목 43건은 모두 미결입니다. 기술 대조가 끝나도 상용 배포에는 담당자 검토, 발행자 서명, 실장비 검증이 남습니다.

[큰 화면](../testing/assets/classroom-review60/catalog-1366.png) · [작은 화면](../testing/assets/classroom-review60/catalog-375.png) · [원문 확인 예시](../testing/assets/classroom-review60/supplement-375.png) · [설치판 준비](field-release-60.md)

**특정 패키지가 어느 프로그램에 영향을 주는지** 확인하려면 개발사 내부용 [설치판별 구성 탐색](dependencies-60.md)을 사용합니다. 화면에서 서버 검토 번호를 그대로 검색할 수 있습니다. [43건의 기술 대조 목록](../testing/assets/provenance60/checked.json)과 설치판 원본은 그대로 유지합니다.

## 담당자가 확인할 순서

1. 내부 배포 자료 중 `Autograde-Classroom-Review-R10.49.60` 폴더의 `START.html`을 엽니다. **검토할 설치판**에서 기관의 장비와 표준판 또는 Google 연동판을 선택합니다. 화면과 원문 연결을 유지하려면 `notices` 등 폴더 전체를 함께 보관하세요.
2. **파일 지문 확인**에서 통합 ZIP, 서버, 채점기, 좌석 도구의 SHA-256을 확인합니다. 이 판은 검토 시 원본에서 통합 ZIP을 하나씩 메모리에 재구성합니다. 발송 직전에는 [필요한 설치판 한 개를 만들고](field-release-60.md#새-장비에-필요한-파일만-만들기) 실제 파일로 다시 지문을 대조하세요. 값이 다르면 전달을 중지하세요.
3. **서버 검토 항목**에서 검토 번호나 패키지 이름을 검색합니다. 예를 들어 `component-0001`을 열어 항목 지문과 확인할 내용을 보고 `Autograde-Provenance-R10.49.60/START.html`에서 동일한 번호의 근거를 검토합니다. **목록 CSV 저장**은 현재 검색 결과의 모든 페이지를 담습니다. [회신 관리 절차](source-responses.md)를 따르세요.
4. **Python 채점기**에서는 이미지에 포함된 문서를 엽니다. **pip 내장 코드**에서 `packaging`을 찾으면 소스에서 별도로 확보한 원문 세 편이 보입니다. 표시된 자료 중 pip 개별 고지문 21개는 설치판의 채점기 안에 포함되지 않았습니다.
5. **자료 받기**에서 전체 검토 JSON과 선택한 CPU의 CycloneDX 부분 목록을 저장할 수 있습니다. `review.json`의 `server_evidence.inventories`에 각 서버 구성 목록의 상대 경로와 지문을 기록했습니다. 원본은 같은 배포 자료 상위 폴더의 `Autograde-Review-R10.49.60/sbom`에 있습니다.

## 확인 결과

| 범위 | 대조한 근거 |
| --- | --- |
| 설치판 6개 | Mac Apple Silicon, Ubuntu AMD64·ARM64에 각 계정 방식 2개. ZIP 메타데이터를 포함한 지문과 크기가 수령 도구의 고정 목록과 일치했습니다. 갱신·수령 도구, 선택 화면을 포함한 전체 지문 목록도 대조했습니다. |
| 서버 | 6개 설치판의 서버 구성 목록과 기술 근거의 지문, 검토 항목과 설치 대상의 연결 203개를 대조했습니다. 중복을 제외한 검토 항목은 43개입니다. |
| Linux 채점 이미지 | CPU마다 Debian 바이너리 패키지 105개, 소스와 버전 조합 73개, 이미지 원문 124개를 확인했습니다. CPython·pip와 pip 내장 코드 18개를 포함한 CPU별 구성 항목은 125개입니다. 두 목록 모두 CycloneDX 1.6 스키마를 검사했습니다. |
| 확인 범위 밖 | 학생 IDE, 장비의 Docker·Python·브라우저, 전체 공급망의 완전성, 실계정 및 실제 수업에서의 동작은 별도 검사 대상입니다. |

[생성 기록](../testing/assets/classroom-review60/build.json)과 [원본에서 다시 검사한 기록](../testing/assets/classroom-review60/check.json)의 지문 목록 SHA-256이 같았습니다. 검토 파일 114개의 합계는 2,032,865바이트입니다. 재구성한 설치 ZIP 6개는 디스크에 보관하지 않았습니다. [이전 판](../testing/assets/classroom-review60/previous-check.json)은 보관된 실물로 다시 검사해 같은 결과를 확인했습니다.

[오프라인 Chrome 시험](../testing/assets/classroom-review60/browser.json)은 밝은·어두운 화면과 너비 320~1366px에서 메뉴 위치 108회, 설치판과 항목 분류 조합 36개, 구성 목록 다운로드 6회와 원문 링크를 확인했습니다. [자동 시험 115건](../testing/assets/classroom-review60/tests/summary.json)이 모두 통과했고 검사 후 임시 파일이 정리됐습니다. [검사 자료 지문](../testing/assets/classroom-review60/SHA256SUMS)으로 기록을 대조할 수 있습니다.

## 개발사에서 재검사하기

macOS 또는 Ubuntu의 일반 사용자로 저장소 루트에서 실행합니다. `media`에는 이번 판의 Server·Seats·Guide·Intake·Portal-Update·Review·Provenance 원본과 R10.49.55 Practice, 아래 pip 보충 ZIP이 필요합니다. `--release 60`을 반드시 지정합니다. 생략하면 기존 R10.49.59 실물 검사 방식이 적용됩니다.

```sh
set -eu
umask 077
media="$(cd ../output && pwd -P)"
supplement="$media/Autograde-Python-R10.49.17-components/sources/Autograde-Pip-Vendor-Review.zip"
out="$media/Autograde-Classroom-Review-R10.49.60"
python3.12 -ISB scripts/build_classroom_review.py --release 60 \
  --media "$media" --supplement "$supplement" --output "$out" --check
(cd docs/testing/assets/classroom-review60 && shasum -a 256 -c SHA256SUMS)
```

새 검토 폴더를 만들 때만 존재하지 않는 출력 경로를 지정하고 `--check`를 뺍니다. 기존 결과를 덮어쓰지 않습니다. 파일 하나가 필요하다면 새 출력 경로의 끝을 `.zip`으로 지정하세요. 오류가 나면 원본·보충 ZIP과 검토판 번호를 확인합니다. 검증 기준 지문을 바꾸지 마세요.

위 명령은 스키마 파일 없이 내용 일치를 검사하며 `schema_checked`는 거짓입니다. 스키마까지 확인하려면 [지문이 고정된 파일 세 개와 검증 환경](classroom-review-59.md)을 준비하고 해당 가상환경의 `python -IB`를 사용해 `--schemas "$schemas"`를 추가합니다. 다른 판의 같은 이름을 가진 스키마를 지정하면 검사를 중단합니다.
