# 점수 데이터로 배우는 Python · 교수자 시연

**여러 문제를 한 번에 준비하려면** [수업 묶음과 학생 연습장](python-score-workbook.md)을 사용하세요. 아래는 한 문제씩 준비하는 기존 절차입니다.

**시작 파일**은 `Autograde-Python-Score-Workshop-1.0.html`입니다. Mac에서 Chrome으로 여세요. 인터넷 연결과 Python 설치 없이 실행됩니다. 이 파일과 교수자용 ZIP에는 정답과 비공개 테스트가 있습니다. 교수자만 보관하세요.

[교수자용 통합 데모](python-ubuntu-field-1049-41.md)에도 같은 실습이 들어 있습니다. `START.html`에서 **과제 만들기 → Python 과제 만들기**를 선택하세요.

## 2분 시연

1. 첫 문제에서 **기준 점수 70점**과 **예시 오답**을 그대로 두고 **채점 실행**을 누릅니다.
2. 입력이 `70 69 71`일 때 70점과 71점 두 번을 세야 합니다. 예시 오답은 71점 한 번만 세어 60점을 받습니다. **수정 힌트 보기**에서 학습자가 틀린 이유를 확인합니다.
3. 오른쪽 편집기에서 `if score > THRESHOLD:`의 `>`를 `>=`로 바꾸고 다시 실행하세요. **현재 100점, 이전 최고 60점**이 됩니다. [수정 후 결과](evidence/python-course-progression/improved.png)
4. 기준을 75점으로 바꾸세요. 조건, 설명, 입력 예시, 코드, 테스트가 함께 바뀌고 이번 조건의 점수는 미실행으로 돌아갑니다. 70점으로 돌아가면 해당 조건의 코드와 결과를 다시 볼 수 있습니다.

![교수자 실습 화면에서 연속 기록을 합산한 오답을 실행한 결과](evidence/python-course-progression/faculty.png)

| 실습 | 선택 범위 | 학생에게 확인할 개념 |
|---|---|---|
| 01 기준 점수 이상 횟수 | 50점부터 90점까지 5점 간격 | 기준값과 같은 점수도 세는가 |
| 02 최장 연속 통과 | 같은 범위 | 기준 미만이면 지금까지의 연속 횟수만 초기화하는가 |
| 03 상위 점수 평균 | 상위 2~5개 | 점수 전체를 정렬하고 중복 점수를 유지하는가 |

두 번째 문제에서는 `71 72 69 70 70 75`가 좋은 예입니다. 70점 이상은 총 5회지만 연속 기록은 2회와 3회로 나뉩니다. 정답은 3입니다. [채점 항목별 힌트](evidence/python-course-progression/feedback.png)를 보고 학생에게 최장 기록과 현재 기록을 구분해 설명하도록 요청해 보세요.

## 수업에 등록하기

1. **수업용 파일 받기 → 교수자용 ZIP 받기**를 선택합니다. 기본 문제 세 개는 `Autograde-Python-Score-Exercises-1.0/instructor/`에도 준비했습니다. 압축을 풀지 말고 과제당 하나를 사용하세요. [파일 선택 화면](evidence/python-course-progression/downloads.png)
2. 교수자 포털에서 대상 수업을 확인하고 **과제 관리 → 이전 과제 가져오기**를 엽니다. ZIP을 선택한 뒤 **저장 전 확인**에서 과제명과 배점을 확인합니다. [가져오기 확인](evidence/python-course-progression/import.png)
3. 마감 시각 또는 마감 없음을 선택하고 **비공개 초안으로 가져오기**를 누릅니다. 기존 과제는 그대로 유지됩니다. 기본 결과 공개 정책은 즉시 공개입니다. 수업에 맞게 초안을 조정하세요.
4. 채점 코드를 검토하고 검증을 실행합니다. Python 컨테이너 채점 환경이 필요합니다. 정답 100점, 예시 오답 60점과 [학생 미리보기](evidence/python-course-progression/preview.png)를 확인한 뒤 공개합니다.
5. 학생이 포털에서 과제를 수락하고 연습한 뒤 공식 제출합니다. [첫 제출 60점](evidence/python-course-progression/score-60.png), [재제출 100점](evidence/python-course-progression/score-100.png), [교수자 제출·미제출 명단](evidence/python-course-progression/scores.png)에서 같은 과제의 결과를 확인할 수 있습니다.

준비된 [Mac 1.10 시연 앱](python-mac-faculty-110.md)에서는 Docker를 실행하고 **분반 점검 → 분반 수업 시작**으로 이동합니다. 임시 분반은 시연 종료 후 정리됩니다. 운영 수업은 기관 서버에서 진행하세요.

## 학생에게 전달할 파일

| 학습 환경 | 보낼 자료 | 사용 방법 |
|---|---|---|
| Chrome | **학생 연습 HTML** 또는 `student/*-practice.zip` | ZIP은 먼저 풀고 HTML을 엽니다. [공개 예제 3개로 연습](evidence/python-course-progression/student.png)하고 작성한 main.py를 저장합니다. |
| IDE | **학생 시작 ZIP** 또는 `student/*-starter.zip` | 압축을 풀고 README.md를 읽은 후 main.py를 작성합니다. |

학생에게는 선택한 문제의 학생용 파일만 보내세요. 학생 연습과 교수자 모의 점수는 성적부에 기록되지 않습니다. 공식 제출에서는 공개 3개와 비공개 2개를 각각 20점으로 평가합니다. 포털 초안에서 문제나 테스트를 바꿨다면 공개 후 포털에서 새 학생 자료를 내려받아 배포하세요.

**작업 보존** · 편집한 코드는 문제·조건별로 창이 열려 있는 동안 보존됩니다. 모의 채점용 편집은 배포용 템플릿을 바꾸지 않습니다. 직접 작성한 코드는 창을 닫기 전에 **코드 저장**으로 별도 보관하세요. 공용 PC의 다운로드 폴더에 파일이 남습니다.

## 검증 범위와 재현

- [오프라인 Chrome 기록](evidence/python-course-progression/check.json)과 [교실 및 파일 대조](evidence/python-course-progression/classrooms.json)를 확인하세요. 각 조건의 개인 연습 파일과 교수자 ZIP, 학생 시작 ZIP을 검증했습니다. 세 기본 문제는 Mac 앱에서 합성 학생 두 명을 이용해 한 명의 재제출과 다른 한 명의 미제출을 확인했습니다.
- 로컬 개발 장비의 결과입니다. 학교 운영 서버 변경, 외부 계정 로그인, Windows와 Ubuntu의 브라우저 검증, 별도 Mac에서의 최초 실행은 포함하지 않습니다. 기관 배포 전 [출시 준비 상태](commercial-readiness.md)를 확인하세요.
- QA용 Python 3.12와 Playwright, Chrome, 검토된 학생 ZIP, Mac 1.10 시연 앱과 채점 이미지를 준비합니다. 아래 명령은 저장소 루트에서 실행합니다. `cases`는 검사용 정답이 들어 있는 내부 전용 디렉터리입니다.

```sh
set -eu
Q="$PWD/.cache/asgi-acceptance/bin/python"
OUT="$(cd ../output && pwd -P)"
LAB="$OUT/Autograde-Student-Bicycle-6eaa5c454d.zip"
WORK="$(mktemp -d "$PWD/build/score-check.XXXXXX")"
APP="$OUT/Autograde-Python-Bicycle-Mac-1.10/Autograde Python.app"
PYTHONPATH="$PWD:$PWD/src" AUTOGRADE_SCORE_LAB="$LAB" "$Q" -B -m pytest -q tests/unit/test_score_workshop*.py
"$Q" -IB scripts/score_workshop/build.py --lab "$LAB" --output "$WORK/workshop.html"
"$Q" -IB scripts/score_workshop/samples.py --lab "$LAB" --output "$WORK/examples" --cases "$WORK/cases"
"$Q" -IB tests/isolated/check_score_workshop.py "$WORK/workshop.html" "$LAB" "$WORK/browser"
for task in count-70 streak-70 best-3
do
  "$APP/Contents/Resources/Engine/Python/bin/python3" -IBS tests/isolated/check_mac_score_workshop.py \
    "$WORK/cases/$task" "$WORK/$task"
done
```
