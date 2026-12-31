# Python 수업 묶음과 학생 연습장

**교수자 포털에서 바로 출제하려면** [R10.49.44 퀴즈 점수 분석](python-score-catalog.md)을 사용하세요. 아래 오프라인 연습장과 같은 문제와 조건을 고를 수 있습니다.

**교수님이 문제를 고르고 학생이 한 파일에서 여러 문제를 이어 풉니다.** 인터넷과 별도의 Python 설치 없이 데스크톱 Chrome으로 실행할 수 있습니다. 연습 결과는 해당 브라우저에서만 확인합니다. 공식 제출과 성적 관리는 수업 서버를 사용합니다.

## 첫 시연 · 이 Mac의 임시 분반

**Mac 앱이 있으면** [Autograde Python 1.11](python-mac-workbook-111.md)에서 **수업 묶음 만들기**와 **묶음 등록 시작**을 사용하세요. 아래는 개발용 저장소에서 여는 절차입니다.

Docker Desktop을 시작하고 Finder에서 [demo-workbook.command](../../scripts/demo-workbook.command)를 두 번 클릭하세요. 준비된 Chrome 창에서 **교수자용 ZIP 한 개를 올려 세 문제를 등록하는 과정**을 보여 줄 수 있습니다. 학교 서버나 Google 계정에 접속할 필요가 없습니다.

1. **3개 선택 · 합계 300점**을 확인하세요. 예시 오답 예상 점수는 교수가 준비한 검증용 풀이의 점수입니다.
2. 2번을 해제해 **합계 200점**으로 바뀌는 것을 보여 주세요. 분반을 확인하고 체크한 뒤 **선택한 과제 가져오기**를 누릅니다. 이 시점에는 학생에게 보이지 않습니다.
3. **초안 열기**에서 설명을 확인하고 정답과 예시 오답을 검증하세요. 다른 조건을 시험하려면 아래 오프라인 시연본에서 새 교수자용 ZIP을 받고 같은 메뉴에서 선택합니다.
4. 시연용 Chrome 창을 모두 닫으면 임시 수업과 그 안의 초안이 삭제됩니다. 다시 실행하면 빈 분반으로 시작합니다. 직접 다운로드한 파일은 남습니다. 실제 학생 정보는 입력하지 마세요.

이 실행기는 발표자 Mac의 Python 3.12 환경, Playwright, Chrome, 로컬 채점 이미지, `output` 아래의 R10.49.43 표준판과 교재를 사용합니다. 새 컴퓨터에는 아래 오프라인 시연 ZIP을 전달하세요.

![교수자 포털에서 확인한 문제 세 개와 평가 기준](evidence/python-workbook-batch/review-1320.png)

## 오프라인 시연 · 교수자와 학생

`Autograde-Python-Workbook-R10.49.43/faculty`에서 `Autograde-Python-Teaching-Demo.zip`을 모두 풀고 **START.html**을 여세요. 정답과 비공개 테스트가 있으므로 이 파일과 교수자 화면은 교수자만 사용합니다.

1. **세 문제 묶기**를 누릅니다. 각 조건을 바꾸거나 이번 시간에 다루지 않을 문제의 선택을 해제할 수 있습니다. 선택한 문제는 원래 번호 순서로 표시됩니다.
2. **학생 화면 미리보기**를 누릅니다. 새 탭에서 두 번째 문제를 열고 **문제와 구현 힌트 보기**로 입력, 출력, 예제와 구현 조건을 확인합니다.
3. 아래와 같이 연속 횟수 대신 총횟수를 세는 풀이를 보여 주세요. 편집기의 `longest_streak` 함수 부분만 바꿉니다. 앞의 상수와 뒤의 입출력 코드는 남겨 둡니다.

```python
def longest_streak(scores):
    count = 0
    for score in scores:
        if score >= THRESHOLD:
            count += 1
    return count
```

4. **예제 실행 → 예제 3**을 엽니다. 80점을 기준으로 입력 `81 82 79 80 80 85`에서 학생 출력은 5, 기대 출력은 3입니다. 79점에서 연속 기록이 끊기고 앞 2회와 뒤 3회로 나뉜다는 힌트를 함께 읽으세요. 다른 문제로 이동해도 편집 내용과 예제별 결과가 남습니다.
5. 풀이를 수정하고 다시 실행합니다. 점수 미달 시 현재 연속 횟수를 0으로 돌리고 각 단계에서 최장 기록을 갱신하면 공개 예제를 모두 통과합니다. 코드가 다시 바뀌면 완료 표시가 해제됩니다.
6. 탭을 닫고 교수자 화면에서 **학생 실습 HTML** 또는 **IDE 시작 ZIP**을 받습니다. 교수자 모의 채점에서 편집한 코드는 학생 자료와 채점 기준에 포함되지 않습니다.

![수업 묶음 선택과 두 종류의 배포 자료](evidence/python-workbook-batch/teacher-1366.png)

![79점에서 연속 기록이 끊긴 이유를 보여 주는 학생 화면](evidence/python-score-workbook/practice-1366.png)

## 준비한 예제

| 문제 | 시연 조건 | 학생이 확인할 기준 |
|---|---|---|
| 01 기준 점수 이상 횟수 | 75점 | 75점도 횟수에 포함합니다. |
| 02 최장 연속 통과 | 80점 | 미통과 때 현재 횟수를 초기화하고 최장 기록을 유지합니다. |
| 03 상위 점수 평균 | 상위 4개 | 전체 점수를 정렬하고 동점을 유지합니다. 정수 나눗셈의 몫을 출력합니다. |

첫 두 문제는 50점부터 90점까지 5점 간격으로 정합니다. 마지막 문제는 상위 2~5개 중 선택합니다. 한 종류당 조건 하나를 넣을 수 있습니다. 같은 문제를 다른 조건으로 또 배포하려면 새 묶음을 만드세요. 개별 과제는 **Python 실습 열기 → 현재 문제 받기**에서 받습니다. 개별 과제에서 여러 문제로 바꾸려면 **수업 묶음 만들기**를 누릅니다.

## 누구에게 어떤 파일을 주나요?

| 사용자 | 보관 위치와 파일 이름 끝부분 | 이용 방법 |
|---|---|---|
| 브라우저를 쓰는 학생 | `student/*-student.html` | 파일을 컴퓨터에 내려받아 Chrome에서 엽니다. 문제별 공개 예제 3개를 실행합니다. |
| IDE를 쓰는 학생 | `student/*-starter.zip` | 전체를 풀고 각 문제의 폴더를 따로 엽니다. 각 폴더에는 README.md와 main.py가 있습니다. |
| 교수자 | `faculty/*-instructor.zip` | **수업 묶음 지원**이 표시된 교수자 포털에 파일 그대로 올립니다. |
| 시연 담당자 | `faculty/Autograde-Python-Teaching-Demo.zip` | 전체를 풀어 START.html을 실행합니다. 교수자와 함께 문제를 고르고 등록용 ZIP을 받는 도구입니다. |

준비된 파일명에 `count-75_streak-80_best-4`가 들어갑니다. 직접 정한 조건으로 바꿨으면 교수자와 학생에게 제공할 양쪽 파일을 같은 화면에서 다시 받으세요. 포털에서 문제나 테스트를 추가 수정하면 변경된 포털의 학생 자료로 교체하세요.

## 학생이 자리를 옮길 때

**풀이 보관 → 전체 코드 저장**으로 여러 문제의 풀이를 JSON 한 파일로 받습니다. 개인 저장 장치에 파일이 저장됐는지 확인하고 **파일 확인했어요**를 누르세요. 다른 자리에서 같은 연습장 HTML을 열고 **풀이 보관 → 풀이 파일 열기**를 선택하세요. 바뀔 코드를 검토한 뒤 **모든 코드 바꾸기**를 누릅니다. 열어 본 코드가 자동 실행되지 않으며 공개 예제 결과는 다시 실행해야 표시됩니다.

문제 구성과 조건, 순서가 다르면 불러오기를 중단하고 편집 중인 내용을 유지합니다. 직접 입력한 값이나 실행 기록, 점수는 전송되지 않습니다. JSON에는 소스 코드가 평문으로 들어갑니다. 공용 PC에서는 **실습 종료**로 편집 내용을 정리하고 브라우저에서 받은 파일과 클립보드에 남은 코드도 확인하세요.

[다른 자리에서 가져오기](evidence/python-score-workbook/restore-1366.png) · [좁은 화면에서 코드 확인](evidence/python-score-workbook/restore-375.png)

## 포털 등록과 제출

1. 교수자 포털에서 대상 분반의 **과제 관리 → Python 학기 ZIP 가져오기**를 열고 **수업 묶음 지원**을 확인합니다. **수업 묶음 만들기 → 교수자용 ZIP**에서 받은 파일 한 개를 압축을 풀지 않고 선택합니다.
2. **과제 목록 확인**을 누릅니다. 전체 배점과 문제별 테스트 수를 확인하고 필요한 문제만 선택합니다. 매주 한 문제씩 진행하려면 **새 학기 주간 일정 설정**에서 첫 주 수령 시작과 마감을 한국 시간으로 지정합니다. 분반을 다시 확인하고 **선택한 과제 가져오기**로 비공개 초안을 만듭니다.
3. 검증에서 정답 100점과 예시 오답 60점, 공개 연습 3개를 확인합니다. 학생 미리보기로 시작 코드와 설명을 검토한 뒤 수업에 맞는 결과 공개 시점을 정하고 과제를 공개합니다.
4. 학생은 문제마다 **저장 → 파일 저장**으로 main.py를 다른 폴더에 보관합니다. 포털의 해당 과제에서 웹 제출이 허용되면 파일을 선택해 내용을 확인하고 공식 제출합니다. IDE에서 제출할 수도 있습니다. 전체 풀이 JSON은 이어 풀 때만 사용합니다.
5. 각 과제는 공개 3개와 비공개 2개가 각 20점입니다. 공식 제출 결과와 힌트를 확인하고 수정합니다. 교수자는 [학기 정산](evidence/python-workbook-batch/semester.png)에서 제출자 총점과 미제출자를 구분할 수 있습니다.

### 다시 가져오거나 잘못 선택한 경우

- **일부만 먼저 등록**한 경우 같은 묶음을 다시 열면 [남은 문제만 선택](evidence/python-workbook-batch/remaining-1320.png)됩니다. 같은 분반에서 다른 묶음으로 가져온 동일 문제도 건너뜁니다. 제목만 바꿔도 중복 검사는 유지됩니다. 기존 단일 ZIP 경로로 등록한 과제는 별도로 확인하세요.
- **확인 중 파일이나 선택 변경** 시 새 목록과 배점을 확인하고 분반 확인란을 다시 선택하세요. 저장 도중 문제가 생기면 선택한 초안을 함께 취소합니다. 동일 요청을 다시 전송하면 [기존 저장 결과](evidence/python-workbook-batch/receipt-375.png)가 열립니다.
- **학생용 파일 또는 수정한 ZIP**을 선택했다면 교수자 화면에서 원본 묶음을 다시 받으세요. 지원 범위는 이 도구에서 만든 점수 실습 1~3개입니다. 직접 수정하려면 먼저 초안으로 가져온 뒤 편집하세요.
- **수업 묶음 지원이 없는 이전 서버**에서는 바깥 ZIP만 풀고 **과제 관리 → 이전 과제 가져오기**에서 안쪽 ZIP을 하나씩 등록하세요. R10.49.42 시연 도구가 생성한 원본 묶음도 R10.49.43에서는 그대로 가져옵니다.

## 검증 기록

- R10.49.43 [표준판](evidence/python-workbook-batch/standard.json)과 [Google 연동판](evidence/python-workbook-batch/google.json)은 각각 한 파일을 검토하고 초안 3개를 만들었습니다. 검증 전 자동 채점과 자동 공개는 모두 0건입니다. 학생의 초안·저장 결과 접근, 잘못된 CSRF 값, 다른 파일로의 교체, 중복 저장을 차단했습니다. 각 판에서 모의 학생의 제출·재제출 6건과 총점 300점을 확인했습니다.
- [발표자 Mac 실행기](evidence/python-workbook-batch/mac.json)에서 두 문제를 저장하고 창을 닫았다가 새로 실행해 빈 분반을 확인했습니다. [새 교재](evidence/python-workbook-batch/offline.json)와 [교수자 시연 ZIP](evidence/python-workbook-batch/meeting.json)도 별도로 점검했습니다.
- [빌드 기록](evidence/python-workbook-batch/editions.json)의 커밋은 평가판 복원 전용입니다. R10.49.42 보관본의 서버 입력 422개 중 가져오기 관련 파일 6개만 교체했습니다. 표준판과 Google 연동판은 같은 서버 wheel을 사용합니다. 이번 파일은 새로운 시험 환경에 설치하는 용도이며 운영 서버 갱신용으로 검증하지 않았습니다.

- [오프라인 브라우저 시험](evidence/python-score-workbook/check.json)에서 1·2·3문제 구성, 미리보기의 실제 Python 실행, 강사용·학생용 파일 구분, 새 브라우저 상태에서의 복원과 잘못된 파일 6종 거절, 320~1366px 화면을 확인했습니다. [교수자 시연 ZIP](evidence/python-score-workbook/meeting.json)의 기존 모의 채점과 성적 비교도 확인했습니다.
- ZIP 생성 코드로 499가지 선택 조합의 공개 문제, 시작 파일, 교수자용 과제 ZIP을 각각 원본과 비교했습니다. 이 수치는 포털에서 499회 수업을 열었다는 의미가 아닙니다.
- R10.49.42 [표준판](evidence/python-score-workbook/standard.json)과 [Google 연동판](evidence/python-score-workbook/google.json) 각각에서 모의 분반에 세 문제를 등록했습니다. Chrome 교수자 화면에서 검증하고 공개한 뒤 IDE API와 로컬 Docker 채점기로 같은 모의 학생의 제출과 재제출을 총 6건씩 확인했습니다. 각 과제의 최신 100점, 이전 최고 60점, 학기 합계 300점, 미제출자 두 명의 점수 CSV 공란을 확인했습니다.
- 개발용 Mac에서의 합성 시험입니다. 실제 Google 계정 인증, 실제 수업망과 다른 장비에서의 확인은 별도입니다. 학생 연습장과 수업 서버 사이에 자동 동기화는 없습니다.

### 개발자 재검사

저장소 루트에서 Python 3.12, Node.js, Playwright, 데스크톱 Chrome을 준비하세요. 수업 서버 검사는 해당 운영체제의 의존성 wheel과 로컬 Docker 채점 이미지가 필요합니다. 임시 검사 폴더에도 비공개 파일이 들어갑니다.

```sh
set -eu
OUT="$(cd ../output && pwd -P)"
Q="$PWD/.cache/asgi-acceptance/bin/python"
WORK="$(mktemp -d "$PWD/build/workbook.XXXXXX")"
DEMO="Autograde-Python-Teaching-Demo"
"$Q" -IB scripts/score_workbook/handoff.py \
  --meeting "$OUT/Autograde-Python-Faculty-Meeting/$DEMO.zip" \
  --lab "$OUT/Autograde-Student-Bicycle-6eaa5c454d.zip" --output "$WORK/book"
"$Q" -IB tests/isolated/check_teaching_meeting.py "$WORK/book/faculty/$DEMO.zip" "$WORK/screen"
"$Q" -IB tests/isolated/check_score_workbook.py "$WORK/book/faculty/$DEMO/workshop.html" "$WORK/browser"
PYTHONPATH="$PWD:$PWD/src" "$Q" -B -m pytest -q --python-editor-browser chrome tests/unit/test_*workbook*.py tests/unit/test_score_workshop*.py tests/unit/test_teaching_meeting.py tests/isolated/test_instructor_workbook_browser.py tests/integration/test_instructor_term_import.py
WHEELS="$PWD/build/python-professor-check/teach61/transfer/airgap/google/wheels"
"$Q" -IB tests/isolated/check_workbook_preview.py --output "$OUT"
for edition in standard google
do
  "$Q" -IB tests/isolated/check_workbook_batch.py --server "$OUT/Autograde-Python-Institution-R10.49.43/server" \
    --wheelhouse "$WHEELS" --edition "$edition" \
    "$WORK/book/faculty/Autograde-Python-count-75_streak-80_best-4-instructor.zip" "$WORK/$edition"
done
```

### 개발사 내부 재빌드

위 변수와 복원용 원본, Python 3.12.7, Git, uv 0.10.9가 필요합니다. 이 Mac에서 검증한 환경입니다. 학생용 자전거 예제와 서버의 실습실 원본은 서로 다른 ZIP입니다. 아래 명령은 해시를 대조한 이전 표준판에서 실습실을 읽습니다. 복원본은 개발사 내부에서만 보관하세요.

```sh
"$Q" -IB - "$OUT" "$WORK" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, str(Path.cwd() / "scripts"))
from python_source_4942 import load_engine
engine = load_engine()
archive = Path(sys.argv[1]) / "Autograde-Python-Institution-R10.49.42/server/standard.tar.gz"
files, _ = engine.archive(archive, "standard", engine.RELEASES[42])
(Path(sys.argv[2]) / "lab.zip").write_bytes(files["source/" + engine.LAB])
PY
# --issued로 검증된 R10.49.43 표준판에서 이전 버전의 파일 6개를 복원합니다.
"$Q" -ISB scripts/build_workbook_institution.py \
  --issued "$OUT/Autograde-Python-Institution-R10.49.43/server" \
  --vault "$OUT/Autograde-Private-Recovery-41-42/Autograde-Python-Vendor-Source-41-42.zip" \
  --lab "$WORK/lab.zip" --wheelhouse "$WHEELS" --output "$WORK/institution"
(cd "$WORK/institution" && shasum -a 256 -c SHA256SUMS)
```
