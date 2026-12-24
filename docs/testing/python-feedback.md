# Python 입문 과제의 오류 안내와 공개 전 검증

## 시연 순서

[시연 수업](../operations/python-class-demo.md)을 열고 아직 제출하지 않은 합성 학생으로 자전거 요금 과제를 수령한다. 각 코드 예시를 받은 과제의 `main.py`에 따로 저장한 뒤 공식 제출한다. 과제는 결과 즉시 공개로 설정한다.

1. 첫 줄의 콜론을 빠뜨린다. 문법 검사에 실패하며 테스트는 미검사로 표시된다. IDE 결과에서 첫 줄의 위치와 콜론 안내를 확인한다.

~~~python
if True
    print(0)
~~~

2. 이번에는 이름을 잘못 적는다. 공개 테스트의 상세 결과에서 `NameError`와 두 번째 줄을 확인한다. IDE의 문제 목록에는 여러 테스트에서 반복되는 동일한 오류가 한 건으로 표시된다.

~~~python
minutes = int(input())
print(minute)
~~~

3. 두 번째 줄을 `print(0, end="")`로 바꾼다. 30분에 대한 공개 테스트에서는 마지막 줄바꿈을 안내한다. 계산 규칙을 구현한 뒤 재제출하면 새 결과에 지난 오류가 남지 않는다.

교수자는 과제 상세에서 **테스트별 학습 현황**을 연다. 1번의 문법 오류는 **미검사**, 실행 후 출력이 다른 경우는 **실패** 인원을 눌러 해당 학생의 제출 이력과 코드를 확인한다. 채점 중이거나 점수만 공개된 결과는 이 명단에서 제외한다. 한 학생이 여러 번 제출해도 최신 제출 한 건만 집계한다.
4. 교수자로서 검증할 때는 오답 예제에 `raise ValueError()`를 넣어 본다. 예상 점수가 0점이어도 실행 예외가 있으면 공개되지 않는다. [부분 점수 코드](../../src/autograde/workshops/python_bicycle/instructor/partial.py)로 수정하고 기대 점수를 60점으로 지정하면 모든 테스트가 정상 종료하며 공개 전 검증을 통과한다.

## 공개 범위

| 상황 | 학생에게 표시하는 내용 |
| --- | --- |
| 문법 오류 | 제출 파일의 유효한 줄·열과 들여쓰기, 탭, 콜론, 괄호 또는 따옴표에 관한 수정 안내 |
| 공개 테스트 또는 Hello World 실행 오류 | 표준 Python 오류 11종 중 식별한 유형과 수정 안내, 제출 파일 안에서 확인한 줄 번호 |
| 공개 예시 오답 | 첫 불일치 줄과 함께 정수 값, 소수점, 앞에 붙은 안내 문구, 공백·탭, 줄 수, 마지막 줄바꿈, 출력 없음 등을 구분한다. 31분에 0을 출력한 경우 계산 과정을 확인하라고 안내한다. |
| 비공개 테스트 | 종전의 일반 판정과 교수자가 학생용으로 작성한 평가 요소·수정 가이드. 입력, 예상 출력, 실제 출력, 실행 예외 유형과 위치는 공개하지 않는다. |
| 점수만 공개 | 평가 항목 및 IDE 오류 위치를 제공하지 않는다. |

실행 진단은 신뢰할 수 없는 표준 오류 출력에서 얻는 참고 정보다. 점수 산정에는 사용하지 않는다. 모르는 예외, 범위를 벗어난 위치, 시간·출력 제한 초과에는 오류 위치를 추정하지 않는다. 서버가 선택한 문구와 `main.py`의 위치만 사용한다. IDE용 진단은 중복을 제거하고 제출 한 건당 최대 다섯 건을 보낸다. 교수자의 수정 가이드와 평가 요소는 비공개 테스트에도 학생이 볼 수 있으므로 정답이나 입력값을 적지 않는다.

직전 시연 키트에 등록된 과제에는 기존 채점 안내를 유지한다. 새 안내는 현재 서버에서 새로 검증·공개한 고정 표준입출력 Python 과제에 적용한다. 이미 공개된 결과를 일괄 재채점하지 않는다.

## 반복 시험

로컬 Docker에 Python 3.12 채점 이미지가 준비된 상태에서 저장소의 최상위 경로에서 실행한다. 모든 수업, 계정, 제출물은 시험 중 임시로 생성한다.

~~~sh
python -m pytest -q tests/unit/test_fixed_stdio_grader.py
python -m pytest -q tests/isolated/test_python_feedback.py tests/isolated/test_fixed_stdio_acceptance.py \
  --isolated-grading-image "$(cat build/python-class-demo/image.txt)"
~~~

직접 출제와 배포한 Mac 클라이언트를 별도로 확인할 수 있다. 첫 명령에는 개발용 Playwright Python 모듈과 Chrome이 필요하다. 두 번째 명령에서는 실제 생성한 앱 경로를 지정한다. 학생 수업 서버의 인증 정보는 필요 없다.

~~~sh
python -m pytest -q tests/isolated/test_python_teacher_browser.py \
  --python-editor-browser chrome --isolated-grading-image "$(cat build/python-class-demo/image.txt)"
python -m pytest -q tests/isolated/test_python_classroom.py \
  --mac-ide-app 'build/python-class-demo/0.5.28/Autograde IDE.app' \
  --isolated-grading-image "$(cat build/python-class-demo/image.txt)"
~~~

시험은 실제 HTTP 공개 전 검증과 수령·제출 API, 격리 채점 및 재제출을 다룬다. 학생이 IDE에서 클릭해 오류 위치로 이동하는 과정은 실제 좌석에서 따로 확인한다.

2026년 12월 15일 Apple Silicon Mac에서 Linux ARM64 Docker로 위 격리 시험 18건이 86.90초에 통과했다. 웹에서 오답 예제가 첫 테스트 4점을 받고 두 번째 테스트에서 예외를 일으키면 합계가 기대 점수 4점과 일치해도 공개를 차단했다. 정상 종료하는 4점 예제로 바꾸자 공개됐다. 학생 제출에서는 문법 오류 후 공개 테스트 세 건의 서로 다른 오류 위치를 확인했고, 비공개 테스트의 예외 종류와 값은 결과에 나오지 않았다. 100점 수정본에 남은 이전 진단은 0건이었다.
