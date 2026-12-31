# Python 수업 5분 시연 · 70점 이상 최장 연속 통과 · R10.49.45

**교수자 회의에서는 `START.html`을 Chrome에서 열고 학생 실습 열기를 누르세요.** 별도 계정이나 Python 설치 없이 점수를 바꾸고 코드를 실행할 수 있습니다. 안내서의 성적 화면은 로컬 시험 분반에서 캡처했습니다. 실시간으로 성적을 기록하려면 아래 포털 절차까지 진행하세요.

## 누구에게 어떤 파일을 전달하나요?

`output/Autograde-Python-Streak-R10.49.45`에 두 파일이 있습니다. 다른 컴퓨터로 옮길 때는 ZIP 전체를 복사한 뒤 압축을 풀어 사용합니다.

| 대상 | 파일 | 사용법 |
|---|---|---|
| 교수자 | `Faculty-Only-Python-Streak-R10.49.45.zip` | 폴더 구조를 유지하고 `START.html`을 엽니다. 두 풀이와 비공개 채점 자료가 포함됩니다. |
| 학생 | `Student-Python-Streak-R10.49.45.zip` | `Autograde-Python-Streak.html`을 엽니다. IDE로 풀려면 `starter.zip`의 README와 시작 코드를 사용합니다. |

학생에게는 **학생용 ZIP만** 전달합니다. 화면을 공유할 때 학생 실습 탭만 선택하세요. 교수자용 코드 창은 다른 창으로 이동하면 닫히지만, 복사한 내용은 클립보드에 남습니다. 공용 PC에서 실습을 마치면 필요한 코드만 개인 저장소로 옮기고 **실습 종료**를 누릅니다. 다운로드한 파일과 클립보드 기록은 직접 정리하세요.

## 5분 진행 순서

| 시간 | 시연할 내용 | 학생에게 확인할 질문 |
|---|---|---|
| 1분 | [과제 준비](evidence/streak-class-45/start-1366.png)에서 공개 3개와 비공개 2개가 각 20점임을 보여 줍니다. | 공개 예제만 맞으면 몇 점까지 확인할 수 있나요? |
| 2분 | [학생 실습](evidence/streak-class-45/question-1366.png)의 71, 72, 69, 70, 70, 75를 한 단계씩 따라갑니다. [세 번째 점수](evidence/streak-class-45/break-1366.png)에서 멈춥니다. | 현재 기록은 0인데 최장이 2인 이유는 무엇인가요? 69를 70으로 바꾸면 최장은 몇 회일까요? |
| 3분 | **처음 점수로 → Python으로 풀기**를 누릅니다. 교수자 화면 2단계에서 첫 풀이를 복사해 편집기 전체를 바꾸고 **예제 실행**을 누릅니다. | 예제 3에서 통과는 5회인데 가장 긴 구간은 왜 3회일까요? |
| 4분 | 수정 전 결과가 2/3인지 확인합니다. 4단계의 수정 코드로 다시 실행해 3/3과 이전 최고 2/3을 확인합니다. | 언제 현재 기록을 초기화하고 언제 최장 기록을 갱신하나요? |
| 5분 | [첫 제출 60점](evidence/streak-class-45/portal/score-60.png)과 [재제출 100점](evidence/streak-class-45/portal/score-100.png)을 보여 줍니다. | [개선된 두 항목](evidence/streak-class-45/portal/case-changes.png)에서 각각 어떤 오류가 해결됐나요? |

## 시험 분반에서 직접 채점하기

1. [기관 평가판](python-quiz-restore.md)에서 별도의 시험 분반과 모의 계정을 준비합니다. 교수자와 학생은 다른 브라우저 프로필로 로그인합니다.
2. 교수자가 **새 과제 등록 → 이전 과제 가져오기**에서 압축을 푼 폴더 안의 `faculty/instructor.zip` 한 개를 선택합니다. **저장 전 확인**에서 마감과 공개 방식을 점검하고 **비공개 초안으로 가져오기**를 누릅니다.
3. 코드와 테스트를 검토하고 실행을 승인합니다. **현재 저장 버전 검증 시작**에서 [정답 100점과 오답 60점](evidence/streak-class-45/portal/validated.png)을 확인합니다. 대상 분반과 학생 미리보기를 점검하고 **브라우저 + IDE → 과제와 브라우저 실습 함께 공개**를 선택합니다.
4. 학생 실습에서 첫 풀이를 실행하고 **저장 → 파일 저장**으로 `main.py`를 받습니다. 학생 포털의 해당 과제에서 **웹에서 공식 제출**을 누릅니다. 파일 미리보기와 본인 작성 확인을 거친 뒤 **이 코드로 공식 제출**을 한 번 누릅니다. 접수 후 채점이 끝나면 60점과 두 항목의 힌트를 확인합니다.
5. 수정본을 같은 방법으로 저장하고 **웹에서 다시 제출**합니다. 동일한 파일명이 있으면 브라우저가 번호를 붙일 수 있습니다. 미리보기에서 수정 내용을 확인하세요. 최신 100점과 이전 최고 60점이 표시됩니다.
6. 교수자가 **학기 정산 → 학생별 과제 결과 → 과제별 점수·제출본 → 코드 변화 보기**에서 [두 제출의 차이](evidence/streak-class-45/portal/comparison.png)를 봅니다. [정산 화면](evidence/streak-class-45/portal/semester.png)과 CSV에서 제출자 100점과 미제출자 두 명의 빈칸을 대조합니다.

## 검증 범위와 재현

- [학생 실습 시험](evidence/streak-class-45/practice.json)은 Chrome에서 너비 320~1366px, 밝은 테마와 어두운 테마, [휴대전화 크기](evidence/streak-class-45/break-375.png), 무한 반복 중단, 저장본 일치와 초기화를 확인했습니다. [교수자 ZIP 시험](evidence/streak-class-45/faculty.json)은 압축 해제 후 상대 경로와 코드 창 동작을 확인했습니다. 두 시험에서 외부 요청은 0건입니다.
- [포털 편집기 시험](evidence/streak-class-45/portal/check.json)과 [학생 실습에서 저장한 두 파일의 실제 제출 시험](evidence/streak-class-45/handoff.json)은 각각 새 로컬 HTTPS 분반에서 진행했습니다. 표준판 설치 파일, Next.js 빌드, Nginx와 Docker 채점기를 사용했습니다. 두 분반은 시험 후 삭제했습니다. [배포 파일 9개 해시](evidence/streak-class-45/release.json)와 [관련 단위시험 결과](evidence/streak-class-45/tests.txt)를 함께 보관했습니다.
- [Ubuntu 20명 동시 제출](python-ubuntu-field-1049-45.md)에서 8회 중 3회는 점수 조회까지 30초를 넘겼습니다. [x86-64 채점과 복원](python-quiz-amd64.md)은 에뮬레이션 결과입니다. 실제 교내망·좌석 교대·기관 Google 계정과 배포 서명은 별도 확인이 필요합니다.

아래 개발자용 명령은 저장소 루트에서 Python 3.12와 Playwright, Chrome을 준비한 뒤 실행합니다. 기존 출력 폴더는 변경하지 않습니다.

```bash
set -eu
out=$(cd ../output && pwd -P)
src="$out/Autograde-Python-Institution-R10.49.45/server"
mkdir -p build
scratch=$(mktemp -d "$PWD/build/lesson.XXXXXXXX")
kit="$scratch/Autograde-Python-Streak-R10.49.45"
python3.12 -IB scripts/streak_class/package.py --server "$src/standard.tar.gz" --output "$kit"
python3.12 -IB tests/isolated/check_streak_practice.py --student "$kit/student/Autograde-Python-Streak.html" --server "$src/standard.tar.gz" --output "$scratch/practice"
python3.12 -IB tests/isolated/check_streak_faculty.py "$kit" "$scratch/guide"
```

같은 셸에서 포털 시험을 추가로 실행합니다. Node.js 26, npm, Nginx, Git, uv, Docker와 지정 채점 이미지가 필요합니다. `cache`에는 개발용으로 준비한 `npm`과 `wheels` 두 폴더의 상위 경로를 지정합니다. 아래는 이번 Mac에서 사용한 경로입니다.

```bash
cache="$PWD/build/python-professor-check/teach61/transfer/airgap/google"
python3.12 -IB tests/isolated/check_streak_lesson.py --server "$src" --offline "$cache" "$scratch/portal"
python3.12 -IB tests/isolated/check_streak_lesson.py --server "$src" --offline "$cache" --handout "$kit" "$scratch/from-file"
```

