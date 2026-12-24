# Python 웹 제출 인수 시험

[R10.32 포털 편집기 시연](python-browser-practice.md)에서 파일 선택 없이 실습하는 절차를 확인한다. [R10.31 웹 전용 60명 시험](python-web-classroom.md)에는 동시 조회 한도 변경과 당시 설치본 식별값이 있다.

R10.30 기관 설치본은 수업에 등록된 모의 학생과 전용 HTTPS 시험 서버에서만 확인한다. 실제 수업의 데이터나 인증서를 복사하지 않는다. 실행 중인 수업 서버와 내부 포트가 겹치므로 별도 호스트에서 순서대로 시험한다.

## 수업 장면

[교수자 안내](../operations/isolated-instructor-authoring.md#ide-설치-없이-python-파일-제출하기)와 [자전거 대여료 시연](../operations/python-student-feedback.md#설치형-서버에서-확인하기)을 사용한다.

| 관찰 지점 | 통과 조건 |
| --- | --- |
| 과제 운영 | 공개 직후에는 웹 제출을 할 수 없다. 연습 ZIP 허용만으로 공식 제출 버튼이 생기지 않는다. |
| 미리보기 | 파일을 열면 제출할 코드가 보인다. 본인 작성 확인 전에는 제출할 수 없다. 375px 어두운 화면과 1366px 밝은 화면에서 페이지 가로 스크롤이 없다. |
| 첫 제출 | IDE 수령 기록이 없는 모의 학생이 ZIP의 HTML을 오프라인으로 열고 예제 2개를 통과한다. 내보낸 코드를 로그인한 포털에서 제출하면 60점, 이전 최고점 없음으로 표시된다. |
| 피드백 | 문법 점검과 5개 평가 항목을 확인한다. 잘못 처리한 두 항목이 열리고 31분 요금에 대한 힌트가 보인다. 비공개 입출력은 노출되지 않는다. |
| 재제출 | 예제 3개를 통과한 수정본을 새 접수번호로 제출한다. 100점, 이전 최고점 60점, 직전 대비 +40점을 확인한다. |
| 교수자 정산 | 첫 제출과 재제출 직후 각각 최신 기준 CSV와 전체 ZIP을 내려받는다. 학번, 접수번호, 점수, 코드 해시, 압축 안의 답안 원본을 대조한다. |
| 중단 | 웹 제출을 꺼도 이전 성적과 별도로 허용한 연습 ZIP은 유지된다. 비활성화 전의 요청으로 다시 제출할 수 없다. |

## 재현 절차

Python 3.12, Playwright와 Chrome, Nginx, 기관 설치 도구에 맞는 Node.js 및 npm, 검증한 격리 채점 이미지가 있는 테스트 호스트를 사용한다. 설치 안내의 선행 조건을 먼저 충족한다. 아래 입력값에는 절대 경로, 별도 전달받은 검증값, 로컬에서 사용할 수 있는 digest 고정 이미지 주소를 순서대로 입력한다.

```bash
read -r -p "R10.30 기관 설치본 > " kit
read -r -p "기관 설치본 SHA-256 > " pin
read -r -p "채점 이미지 주소 > " image
trial="$(mktemp -d)"
PYTHONPATH=src python3.12 -B -m pytest -p no:cacheprovider -q -s \
  tests/isolated/test_python_institution_install.py --rehearse-institution-install \
  --candidate-archive "$kit" --candidate-sha256 "$pin" \
  --isolated-grading-image "$image" --python-editor-browser chrome \
  --basetemp "$trial/browser"
```

화면 캡처와 두 번의 CSV 및 ZIP은 새 임시 폴더 아래에 생성된다. 검증 결과와 답안은 교수자 전용이다. `--basetemp`에는 항상 새 하위 경로를 사용한다. 기존 경로를 지정하면 pytest가 폴더를 비운다.

## 업데이트와 복귀

R10.28 설치본이 있는 경우 같은 시험에서 브라우저 옵션과 임시 경로 옵션을 빼고 아래 두 인수를 추가한다. 기존 서버를 교체하지 않고 로컬에 임시 설치해 검사한다.

```bash
--upgrade-from-archive "$previous" --upgrade-from-sha256 "$previous_pin"
```

기존 60점과 100점 기록을 확인하고 업데이트 후 웹으로 60점 답안을 추가한다. 같은 요청을 반복해도 한 건만 남아야 한다. 웹 제출을 중단하고 복귀하면 새 웹 접수는 거부되며, 기존 세 버전과 점수는 유지된다. IDE에서 한 번 더 제출한 뒤 총 네 버전과 최신 60점, 최고 100점의 CSV·ZIP을 대조한다.

테스트 도구의 기본 시험은 브라우저 조작 없이 HTTPS 요청과 IDE 결과 조회로 웹 제출을 검사한다. 별도 브라우저 시험을 통과해야 파일 선택·미리보기·자동 갱신까지 확인한 것으로 기록한다.

## 2026년 12월 16일 시험 결과

소스 `91d2819`에서 수정 파일 없이 만든 기관 설치본을 Apple Silicon Mac, Python 3.12.7, Nginx, Next.js, SQLite, Docker Linux arm64에서 시험했다. 실제 수업 데이터는 사용하지 않았다. 기관 설치본의 SHA-256과 연결된 두 개의 독립 결과 보고서와 브라우저 실행 기록을 생성했다.

| 시험 | 확인 결과 |
| --- | --- |
| 서버·배포 회귀 | 1,180건 통과 |
| Next.js | Node.js 26.13.0에서 타입 검사와 228건 통과 |
| 신규 설치 및 이전 설치에서 갱신·복귀 | 각각 29개와 37개 검사 통과. R10.28로 복귀했을 때 기존 웹 제출이 조회되며 새 웹 접수는 거부됨 |
| Chrome 159 | 다른 프로필의 교수자와 학생이 실습을 진행. IDE 수령 이력이 없는 학생의 첫 답안과 수정본을 실제로 채점하고 정산 ZIP의 코드까지 대조 |
| 동시 수업 | IDE 제출 API로 모의 학생 20명, 채점 작업자 4개, 제출 40건, 의도적인 중복 확인 8회, 자동 재시도 0회. 상승과 하락 각 10명. 이전 최고점과 로그아웃 모두 20명 확인 |
| 95백분위 | 첫 제출과 재제출의 접수 응답은 0.201초와 0.203초, 채점 결과는 13.096초와 13.144초 |

시연 시작 페이지 원본은 [python_web_demo.html](../../scripts/python_web_demo.html)이다. 전달할 때는 상대 경로가 연결된 교수자 ZIP을 사용한다. `Autograde-Python-Demo/START-HERE.html`과 같은 위치에 R10.29 교수자용 오프라인 HTML, `student/`에 학생 전용 실습 ZIP, `samples/`에 이번 브라우저 시험의 PNG·CSV·ZIP만 들어 있다. 실제 수업의 성적이나 답안을 시연 자료로 사용하지 않는다.

| 검사 대상 | SHA-256 |
| --- | --- |
| 교수자용 Autograde-Python-Demo-R10.30.zip | `efef442ab8c0fd354b79b74503ee5046b49977ca652bd51f02332cf18de8ca91` |
| 학생용 Autograde-Python-Lab.zip | `b6a5767fc743a2de0afdf4012c780e472197bf9d246d57718300b5520b5c979f` |
| 기관용 Autograde-Institution-Python.tar.gz | `1119bc3b3adc24de60a84ca15d13cf90d173510f9a9bee15bfca2dc6816d5cdb` |
| check-python-institution.pyz | `0802da57b0238ff78f0080a4ca8f8bf1e8657ba6f92a5f86ac5af6c51b775580` |

동시 수업 측정은 이 장비의 IDE 제출 경로에 한정된다. 기관의 Ubuntu 호스트와 실제 네트워크, 브라우저로만 제출하는 전체 분반은 따로 시험한다. 의존성 파일과 연습 실행 파일이 R10.28과 같아도 새 설치본의 재배포 검토·발행자 서명·기관 인수는 별도다.
