# Python 교수자 실습 시연 1.5

교수님이 코드를 직접 바꾸면서 학생에게 어떤 피드백이 보이는지 확인하는 3분 시연입니다. 교수자 전용 파일 `Autograde-Python-Workshop-1.5.html`을 개인 폴더에 저장하고 데스크톱 Chrome에서 엽니다. 인터넷 연결, 로그인, 별도 Python 설치가 필요하지 않습니다.

**학생에게는 수업 자료의 ‘학생용 ZIP 저장’으로 받은 파일만 전달하세요.** 교수자 HTML 안에는 정답과 비공개 평가 항목, 과제 등록 ZIP이 들어 있습니다. 열람 전 확인창은 화면 공유 중의 실수를 줄이기 위한 장치입니다. 파일을 가진 사람은 내부 자료도 읽을 수 있습니다.

## 시연 순서

| 시간 | 교수님과 함께 할 일 | 확인할 내용 |
|---|---|---|
| 0~30초 | “25분이 무료이고 이후 15분마다 700원이면 26분에는 얼마일까요?”라고 질문하고 **700원**을 선택합니다. | 나머지 1분도 한 단위입니다. |
| 30~60초 | **실행하고 채점**을 누릅니다. | 60점, 5개 중 3개 통과. 26분에서 기대 출력 700과 실제 출력 0을 확인합니다. |
| 60~100초 | **고칠 줄 찾기 → 한 줄 수정 보기 → 3행 바꾸기**를 누릅니다. | 몫을 구하기 전에 14를 더해 초과 시간을 올림합니다. 이전 결과가 표시되며 아직 재채점되지 않았습니다. |
| 100~140초 | **입력값 직접 테스트**에서 40분과 41분을 각각 **한 번 실행**합니다. | 700과 1400이 출력됩니다. 원하는 1~1440분도 시험할 수 있습니다. 테스트만으로 점수와 회차가 바뀌지 않습니다. |
| 140~180초 | 창을 닫고 **다시 실행하고 채점 → 풀이 비교**를 누릅니다. | 100점, 이전 최고 60점, 40점 상승과 바뀐 3행을 확인합니다. |

[60점 피드백](evidence/python-bicycle-workshop/result.png) · [수정 전후 코드](evidence/python-bicycle-workshop/compare.png) · [학생 연습 화면](evidence/python-bicycle-workshop/student.png)

## 수업으로 이어가기

- **학생 실습**에서 학생은 ZIP을 풀고 `Autograde-Python-Lab.html`을 엽니다. 공개 예제 3개로 연습한 뒤 **저장 → 파일 저장**으로 `main.py`를 받습니다. 공용 PC에 복사본을 남기지 않습니다. 정식 과제는 학생 포털 또는 IDE에서 별도로 제출합니다.
- **교수자 등록** 전에 화면 공유를 중단합니다. **수업 자료 → 교수자용 ZIP 저장**으로 받은 ZIP을 그대로 교수자 포털의 **수업 개요 → 이전 과제 가져오기**에 올립니다. 마감 시각을 지정하고 비공개로 검증한 뒤 공개합니다. [기관 평가본 실습 순서](python-first-tariff.md)와 [Mac 앱 시연](python-bicycle-mac.md)을 참고하세요.
- **연습과 성적**을 구분합니다. 이 HTML은 브라우저 안에서 Python 3.12.7을 실행합니다. 등록 ZIP의 공개 예제 3개와 비공개 2개를 각 20점으로 평가합니다. 입력별 제한은 12초입니다. 운영 서버와 모듈, 실행 제한, 오류 처리가 다를 수 있습니다. 포털 화면은 모의 수업 캡처입니다. 실제 제출이나 성적 기록은 발생하지 않습니다.
- **입력과 기록**은 이 창 안에서 관리합니다. 풀이 비교는 최근 50개까지, 이전 최고는 해당 회차 전의 모든 완료 결과를 기준으로 합니다. 중지·시간 초과는 새 회차가 생기지 않습니다. 필요한 코드는 **.py 저장**으로 내보내세요. **처음부터** 또는 새로고침 시 기록이 사라집니다. 내려받은 파일은 별도로 정리하세요.
- **안전한 시연**을 위해 준비한 예시와 직접 작성한 짧은 코드만 실행하세요. 브라우저에 실학생 제출물이나 신뢰할 수 없는 코드를 복사하지 마세요. 실습이 멈추면 **실행 중지**를 누르고 반복문을 확인합니다. HTML 미리보기만 나타나면 파일을 다운로드하고 Chrome에서 직접 엽니다.

## 재현

[검사 기록과 파일 지문](evidence/python-bicycle-workshop/check.json)을 대조하세요. 이 빌드에는 검토한 25분 수업 자료 폴더, 별도 1.5 교수자용 ZIP, 저장소에 있는 모의 수업 화면 3장이 필요합니다. 25분 폴더 안의 구버전 교수자 ZIP을 선택하면 검사가 실패합니다. 다른 과제나 입력 파일로 바꾸면 지문과 기준을 다시 검토해야 합니다.

저장소 루트에서 실행합니다. Python 3.12 환경을 사용합니다. 빌더는 표준 라이브러리만 사용하며 기존 파일을 덮어쓰지 않습니다. 검증에는 pytest, Playwright Python 패키지와 Chrome이 필요합니다.

```sh
work=$(mktemp -d)
html="$work/Autograde-Python-Workshop-1.5.html"
python -IB scripts/build_bicycle_workshop.py \
  --folder ../output/Autograde-Python-Tariff-25 \
  --instructor ../output/Autograde-Python-Instructor-25min-1.5.zip \
  --output "$html"
python -B -m pytest -q -W error -p no:cacheprovider tests/unit/test_*bicycle_workshop*.py tests/unit/test_python_tariff.py
python -IB tests/isolated/check_bicycle_workshop_runtime.py
python -IB tests/isolated/check_bicycle_workshop.py "$html" --screenshots "$work/screens"
python -IB tests/isolated/check_bicycle_workshop_cases.py "$html"
python -IB tests/isolated/check_bicycle_workshop_history.py "$html"
```

채점 비교는 고정된 합성 프로그램만 사용합니다. 동일한 합성 프로그램을 로컬 Python에서 실행해 서버 채점 함수에 연결하고 브라우저의 5개 항목별 통과 여부와 점수를 대조합니다. 운영망과 배포 서버에 요청하지 않습니다.
