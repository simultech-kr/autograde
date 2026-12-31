# Python 수업 시연 · 퀴즈 점수 분석

**학생 역할을 직접 보여 줄 때**는 [Mac 1.13 수업 전환](python-mac-classroom-113.md)에서 시작하세요. [설치 없는 교수자 안내와 기관 평가판](python-classroom-1049-44.md)도 같은 70점 기준을 사용합니다. 아래 개발용 실행기는 교수자 화면 전용입니다.

**교수님이 기준을 바꾸면 무엇이 달라질까요?** 포털에서 기준을 고르면 학생용 문제와 예제, 채점 테스트가 함께 바뀝니다. 시연에서는 70점을 기준으로 통과 횟수와 최장 연속 통과의 차이를 설명합니다.

## 1분 · 임시 분반 열기

준비된 발표자 Mac에서 Docker Desktop을 켜고 Finder로 [demo-python-quiz.command](../../scripts/demo-python-quiz.command)를 두 번 클릭하세요. Chrome에 모의 분반이 열립니다. 교수자 화면에서 시작하므로 개인 계정이나 수업 명단이 필요 없습니다. 다른 PC에 이 파일만 복사해서는 실행할 수 없습니다.

기관 평가판 R10.49.44에서는 **분반 → 과제 관리 → 새 과제 등록**에서 **퀴즈 점수 분석 → 문제와 조건 선택**을 누릅니다. Python 과제를 허용하는 수업에서 사용하세요.

> 시연용 창을 모두 닫거나 30분이 지나면 임시 수업이 사라집니다. 실제 수업 자료를 넣지 마세요. 창에서 내려받아 별도로 보관한 파일은 직접 관리하세요.

## 2분 · 문제를 바꾸고 답을 설명하기

**예제에서 만들기**에서 문제를 하나 이상 고릅니다. 아래는 세 문제를 모두 선택했을 때의 예입니다.

| 문제 | 수업에서 다루는 개념 | 선택 범위 | 시연 설정 |
|---|---|---|---|
| 기준 점수 이상 횟수 | 반복문과 조건을 만족하는 값의 개수 | 50~90점, 5점 단위 | 85점 |
| 최장 연속 통과 | 연속 횟수의 초기화와 최댓값 | 50~90점, 5점 단위 | 70점 |
| 상위 점수 평균 | 정렬과 일부 값의 평균 | 2~5개 | 3개 |

**최장 연속 통과 → 문제와 예제 3개**를 펼칩니다. 입력이 `71 72 69 70 70 75`이면 통과한 점수는 총 5개입니다. 69에서 기록이 끊어져 연속 통과 구간은 앞의 2개와 뒤의 3개로 나뉩니다. **기대 출력은 3**입니다. 기준과 같은 70도 통과한다는 점을 짚어 주세요.

![85점, 70점, 상위 3개로 변경한 교수자 화면](evidence/python-score-catalog/examples-1320.png)

[휴대전화 너비에서 보기](evidence/python-score-catalog/examples-375.png)

## 1분 · 검토하고 비공개로 저장하기

1. **과제 목록 확인**을 누릅니다. 문제당 100점이고 공개 예제 3개와 비공개 테스트 2개가 있습니다. 이 단계에서는 코드 실행, 저장, 공개가 일어나지 않습니다.
2. [문제와 배점](evidence/python-score-catalog/review-1320.png)을 확인합니다. 세 번째 항목을 해제하면 2문제, 합계 200점이 됩니다. **조건 수정**으로 돌아가면 검토와 저장 확인을 다시 거칩니다.
3. 필요하면 주간 일정을 설정합니다. 저장할 분반을 확인하고 **비공개 초안 만들기**를 누릅니다. [저장 결과](evidence/python-score-catalog/receipt-1320.png)에서 선택한 문제마다 **초안 열기**가 표시됩니다.
4. **70점 이상 최장 연속 통과**의 초안을 열어 검증합니다. 정답 100점과 예시 오답 60점을 확인합니다. 학생 미리보기와 수령·제출 일정을 검토한 뒤 이 과제만 공개할 수 있습니다.

이전에 [오프라인 수업 묶음](python-score-workbook.md)으로 같은 문제를 등록했다면 [중복된 문제만 선택할 수 없습니다](evidence/python-score-catalog/partial-375.png). 기존 초안은 **과제 관리**에서 열고 새 문제만 추가하세요. 오프라인에서 만들어 둔 파일이 있으면 **ZIP 가져오기**를 선택하세요. 정답과 비공개 테스트가 든 교수자용 ZIP과 서버 설치본은 학생에게 전달하지 마세요.

## 1분 · 학생이 어디를 고쳤는지 확인하기

실행기는 빈 분반에서 시작합니다. 아래는 별도 모의 수업에서 실제 채점한 화면입니다. 학생은 IDE와 같은 제출 API로 예시 오답을 제출해 60점을 받았고, 실패한 두 항목에서 각각 힌트를 받았습니다. 수정본은 100점이고 이전 최고점은 60점입니다.

![같은 학생의 두 번째 제출과 이전 최고점](evidence/python-score-catalog/progress.png)

[학생별 과제 결과](evidence/python-score-catalog/semester.png)에서 **과제별 점수·제출본 → 접수 이력**을 엽니다. 점수 증감이 **+40**인지 확인한 뒤 **직전 제출과 코드 비교**를 열면 바뀐 부분을 볼 수 있습니다. **전체 학생 점수 CSV**에서 미제출 학생 두 명의 점수는 빈칸입니다.

## 설치·검증 담당자

기관 평가용 **신규 설치** 전용입니다. `Autograde-Python-Institution-R10.49.44/README.md`를 먼저 확인하세요. 기본 수업에는 표준판을 사용합니다. 기존 [Mac 앱 1.11](python-mac-workbook-111.md)은 R10.49.43의 ZIP 등록 기능을 유지합니다.

- [테스트 요약](evidence/python-score-catalog/check.json)과 [설치본 무결성 기록](evidence/python-score-catalog/release.json)
- [표준판 수업](evidence/python-score-catalog/standard.json)과 [Google 연동판 수업](evidence/python-score-catalog/google.json)에서 같은 결과를 확인했습니다. 외부 Google 로그인, 실제 실습실 PC, 운영 전환은 별도 검증 대상입니다.
- [기존 16개 설치본 대조](evidence/python-score-catalog/previous-sources.json)는 이전 버전의 파일 목록과 해시를 확인했습니다. 운영 데이터를 이전하거나 복구한 시험은 포함하지 않습니다.

### 개발사 내부에서 다시 확인하기

발표자 Mac의 저장소 루트에서 실행합니다. 준비된 Python 3.12 가상환경, Chrome, Playwright, 로컬 Docker 채점 이미지와 uv, 의존성 파일, 오프라인 수업 묶음이 필요합니다. 검사 결과는 새 임시 폴더에 저장합니다.

```sh
set -eu
umask 077
Q="$PWD/.cache/asgi-acceptance/bin/python"
OUT="$(cd ../output && pwd -P)"
WORK="$(mktemp -d)"
WORK="$(cd "$WORK" && pwd -P)"
WHEELS="$PWD/build/python-professor-check/teach61/transfer/airgap/google/wheels"
RELEASE="$OUT/Autograde-Python-Institution-R10.49.44"
(cd "$RELEASE" && shasum -a 256 -c SHA256SUMS)
scripts/demo-python-quiz.command --check
"$Q" -IB tests/isolated/check_workbook_preview.py --catalog --output "$OUT"
"$Q" -IB tests/isolated/check_score_catalog_editions.py --server "$RELEASE/server" \
  --wheelhouse "$WHEELS" "$WORK/classes"
```

복원용 원본이 있는 개발용 Mac에서는 동일한 판을 새 폴더에 다시 빌드할 수 있습니다. 이전 설치본과 비교한 뒤 결과를 확인하세요.

```sh
LAB="$OUT/Autograde-Python-Bicycle-Mac-1.11/Autograde Python.app/Contents/Resources/Room/Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip"
"$Q" -ISB scripts/build_score_catalog_institution.py \
  --issued "$OUT/Autograde-Python-Institution-R10.49.43/server" \
  --vault "$OUT/Autograde-Private-Recovery-41-42/Autograde-Python-Vendor-Source-41-42.zip" \
  --lab "$LAB" --wheelhouse "$WHEELS" --output "$WORK/rebuilt"
diff -qr "$RELEASE" "$WORK/rebuilt"
```
