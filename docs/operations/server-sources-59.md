# R10.49.59 구성 요소 검토

통합판을 전달할 때는 [Python 채점기와 좌석 도구 검토](classroom-review-59.md)에서 같은 설치판을 선택해 확인하세요.

[시작 안내](classroom-59.md) · [원본 782건의 대조 결과](../testing/assets/provenance59/source-audit.json) · [대기 건수](../testing/assets/provenance59/checked.json) · [공급자 회신 접수](source-responses.md)

**43건 모두 추가 검토가 필요합니다.** 설치 파일 및 공개 배포처 기록과 대조한 결과를 각 항목에 붙였습니다. 이 기록만으로 재배포 권한이 주어지지는 않습니다. 아래 범위는 서버 전용 설치본 여섯 개와 갱신본 한 개입니다. 통합판의 채점기와 학생 IDE는 따로 검토합니다.

[직전 설치본](server-sources-58.md)과 비교할 때 Python 배포 파일이 달라졌습니다. [가져온 파일의 차이](../testing/assets/refresh59/source-change-review.json)에서 두 판의 운영 화면, 학생 데이터 조회 코드 및 Python 패키지 파일 목록을 확인하세요. 이 자료는 코드 변경 검토용입니다. 공급자에게는 해당하는 항목의 원문과 지문을 사용하세요.

## 담당자가 보는 화면

개발 소스의 [.58과 .59 비교표](../testing/assets/operations-safety/review/review.html)는 자체 서버 구성 요소 1건과 Python 관련 증빙이 달라진 7건을 먼저 보여줍니다. 이전 판의 검토 결과는 승계하지 않습니다. [접수표 입력과 서명 절차](source-responses.md)를 따라 현재 판의 회신을 확인하세요.

1. 평가판 시작 화면의 **배포 검토 → 항목별 기술 자료**를 열고 **배포 파일**에서 서버의 OS·CPU와 인증 방식을 선택합니다.
2. **이 파일의 검토 항목 보기**로 범위를 줄인 뒤, **확인 범위**에서 담당 분야를 고릅니다. 표준판은 Mac ARM64와 Ubuntu x86-64가 각각 33건, Ubuntu ARM64가 34건입니다. Google 연동판은 각각 34건·34건·35건입니다. 갱신 파일에는 8건이 걸립니다. 같은 구성 요소가 여러 파일에 포함되므로 건수는 합산하지 않습니다.
3. **기술 대조 결과 → 추가 확인할 내용**에서 배포에 필요한 근거를 확인합니다. 항목별 원문과 지문, 실제 배포 대상, 누락된 고지나 이용 조건을 대조합니다. **검토 메모 저장**과 **메모 모아 저장**은 작업용입니다. 목록 CSV를 편집해도 원본의 검토 상태는 변하지 않습니다.

| 담당 분야 | 고유 항목 | 검토 기록 |
| --- | ---: | --- |
| 웹과 자체 서버 | 26 | [웹 패키지와 자체 빌드](../testing/assets/provenance59/web/report.json) |
| Python | 7 | [설치용 wheel](../testing/assets/provenance59/python/report.json) |
| 브라우저 실습 | 6 | [브라우저 런타임과 표준 라이브러리](../testing/assets/provenance59/browser/report.json) |
| 이미지 처리 | 4 | [플랫폼별 이미지 구성](../testing/assets/provenance59/image/report.json) |

## 원본 대조와 회신

저장소 루트에서 실행합니다. Python 3.12 검증용 환경에는 [출처 대조 전용 의존성](../../scripts/portal_followup/requirements.txt)을 설치합니다. 아래 지문은 이번 제작본 기준입니다. 외부에서 수령할 때는 독립적으로 확인한 지문을 사용합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Sources-R10.49.59"
board="$media/Autograde-Provenance-R10.49.59"
pin=cf99a7a63454aa786dc43bcd60501b048ce05804dbc57178ff8489594b84df97
zip_pin=4e56e7f638ed477bcda6c48473967e04567cf8f8171b843be3753a8918ddb71c
.venv-sources/bin/python -IB scripts/build_portal_sources.py audit --release 59 \
  --media "$media" --kit "$kit/Autograde-Sources-R10.49.59.zip" \
  --sha256 "$zip_pin" --unpacked "$kit"
python3.12 -ISB scripts/build_portal_provenance.py --release 59 --media "$media" --output "$board" --check
cmp "$kit/index.json" "$board/index.json"
python3.12 -ISB scripts/portal_followup/responses.py status --index "$kit/index.json" --index-sha256 "$pin"
```

발행 시점에 접수한 서명 회신은 0건입니다. [회신 절차](source-responses.md)에 따라 해당 판의 원본 목록과 일치하는 증거 및 서명을 확인합니다. 이전 판의 승인을 자동으로 옮기지 않습니다. 사내 검토용 출력은 별도의 새 폴더에 두고 원본 키트와 분리합니다. 원문과 개인키는 전달용 자료에 넣지 않습니다.

[출처 대조 재현 명령](../testing/assets/provenance59/tests.txt) · [필터 화면](../testing/assets/provenance59/screen/filter-1440.png) · [휴대폰 상세](../testing/assets/provenance59/screen/detail-375.png)
