# Python 교수자 시연과 수업 자료 전달 · R10.49.30

## 교수님께 처음 보여드릴 때

포털에서 연습 중인 학생에게도 첫 차이를 표시하는 [신규 설치 시험본과 실습 순서](python-portal-practice.md)를 별도로 확인할 수 있습니다. 기존 R10.49.30 파일은 그대로 유지됩니다.

교수자에게 `Autograde-Python-Visit-R10.49.30.zip` 하나만 전달합니다. 압축을 전부 풀고 데스크톱 Chrome으로 `START.html`을 여세요. 교내망 연결, Python 설치와 계정 없이 진행할 수 있습니다. 폴더에는 정답과 비공개 테스트가 있으므로 학생에게 전달하면 안 됩니다.

| 순서 | 교수자 행동 | 확인할 결과 |
|---|---|---|
| 1 | **시연 시작 → Python 실습실 열기 → 예제 실행** | 공개 예제 0/1. 한글 420자와 줄바꿈 중 410번째 문자가 바뀌었습니다. 예상과 실제 출력에서 해당 글자가 강조됩니다. |
| 2 | 두 번째 줄을 `print(s)`로 바꾸고 다시 실행 | 1/1 통과. 기기에서 Python을 실제로 실행합니다. 서버 접수와 성적 반영은 없습니다. |
| 3 | 시작 화면의 **채점 과정 보기** | 동일한 과제를 설치된 서버에서 공식 채점한 기록입니다. 0점에서 100점으로 변했고 교수자와 학생이 같은 이전 최고점을 확인했습니다. 답안이 보이므로 학생들의 풀이 시간에는 열지 마세요. |
| 4 | **학생 자료**에서 `student/Autograde-Python-Lab.zip` 선택 | 내용이 일치할 때만 저장할 수 있습니다. 학생은 시연 오답 대신 시작 코드와 공개 예제 하나를 받습니다. |
| 5 | 화면 공유를 멈춘 뒤 **교수자 준비**에서 확인란 선택 | 출제 화면과 ZIP 대조를 사용할 수 있습니다. 이 확인란은 파일 접근을 통제하지 않습니다. |

**수업에 등록하려면** 교수자 포털의 과제 등록에서 `professor/Autograde-Instructor-Python.zip`을 업로드하고 검증과 공개를 마칩니다. 공개 60점과 비공개 40점입니다. 브라우저 제출을 허용한 수업에서는 학생이 웹으로 제출합니다. 발표용 오답을 시험하는 경우 실제 수강생 대신 전용 합성 학생과 시험 분반을 사용하세요.

**다른 과제를 만들려면** 교수자 준비의 ‘과제 만들기’에서 문제·배점·시작 코드·예제와 검증용 코드를 입력합니다. 모의 채점 후 학생용과 교수자용을 함께 저장하세요. ‘내 과제 파일 대조’는 출제한 편집기에서 생성한 두 파일을 대조합니다. 새 편집기에서 저장한 학생용 연습 화면에는 오류 위치 강조가 포함됩니다. 기존 서버에서 내려받은 편집기와 연습 화면은 다를 수 있으므로 생성할 때 쓴 편집기를 보관하세요.

## 실측 화면과 검증 범위

[공개 예제 실행 화면](evidence/python-1049-30/practice.png)에서 처음 다른 글자의 위치를 확인하고 [Google 선택판의 공식 결과](evidence/python-1049-30/portal.png)에서 공개·비공개 안내 범위를 비교할 수 있습니다. [동일한 시연 ZIP을 사용한 두 판의 시험 결과](evidence/python-1049-30/visit-test-result.json)에 시험한 파일 지문과 점검 내역을 기록했습니다. Apple Silicon Mac의 로컬 HTTPS·Docker 환경에서 표준판은 186.25초, Google 선택판은 187.28초가 걸렸습니다. 이는 임시 서버 설치와 과제 등록, 제출, 복원을 포함한 전체 시험 시간입니다. 실제 Google 서비스와 통신하거나 교내망의 실기기를 시험한 결과는 아닙니다.

## 전산 담당자와 배포 담당자

- [서버 신규 설치와 갱신](python-classroom-update-1049-30.md)과 [Ubuntu 24.04 실습실 시험](python-ubuntu-field-1049-30.md)을 구분하세요. 전자는 기관용 시험 설치, 후자는 준비된 장비에서 모의 학생 20명으로 실행하는 임시 시험입니다.
- [소스 복원과 재빌드](python-source-1049-30.md)는 배포된 서버를 재현합니다. 기준 Git 커밋과 설치 원본의 411개 파일 중 138개가 다르고 36개는 기준 커밋에 없습니다. `git pull`만으로 이 시험판이 재현되지 않습니다.
- [공식 채점 화면과 설치 원본 대조](python-feedback-1049-30.md)에는 별도 실행의 측정치가 담겨 있습니다. 동봉한 `REPORT.html`의 측정치는 이번 현장 검증 도구로 새로 실행한 Mac의 합성 수업입니다. 판마다 작업자 4개, 모의 학생 20명, 제출 40건입니다. 입력부터 포털 API 조회까지의 95백분위는 표준판 첫 12.388초·재제출 12.215초, Google 선택판 첫 12.423초·재제출 12.225초였습니다. 학교 장비의 보장 성능이나 실사용자 평가 결과가 아닙니다.
- 원본 파일 검사와 발행자 서명 검사는 별개입니다. 검증 ZIP을 자료와 독립된 신뢰 경로로 제공하고 파일을 열기 전에 `VERIFY.html`에서 역할을 선택합니다. 원본 지문만 일치하면 발행자는 미확인 상태입니다. 시험 중 생성한 임시 서명과 키는 납품하지 않습니다. 이 자료에는 사용권 승인과 기관 인수 승인이 없습니다.

| 전달 파일 | SHA-256 |
|---|---|
| 교수자용 Autograde-Python-Visit-R10.49.30.zip | `c544ca87d2abbc710ae798dbe74ac42f39e8b8d04c97ebfa70e8c0dce9681956` |
| 학생용 Autograde-Python-Lab.zip | `3507f796a75099c0afe2b162adb2717b18b3baf6c32bd09c39e11d1fe7bab2cc` |
| 전산용 Autograde-Python-Update-R10.49.30.zip | `79554b51e1d9f0cb1f7e22f9d59034db96ff747c0657161289bad4061c3c32c2` |
| 역할별 Autograde-Classroom-Verify-R10.49.30.zip | `60f07817182769a9996ac00c73c9e0e3ff4a4190d55f8518c5d696a6883563fc` |
| 장비 점검 Autograde-Ubuntu-Field-R10.49.30.zip | `cd8ca37ca062e638f3f2081ba4a42babd547e0067a2eea2dfce09a64100304d9` |
| 소스 검증 Autograde-Python-Source-Review-R10.49.30.zip | `5a5db3d0e30e22dff2c59177034c326900c215d541886706763c281faf99ca03` |

기존 R10.49.29.1 시연 폴더의 VERIFY.html은 이전 교수자 실습 파일을 가리킵니다. 기존 시연 ZIP을 유지해야 하는 경우 별도의 `Autograde-Classroom-Verify-R10.49.29.1.zip`을 사용합니다. 이 목록은 .29.1 시연, .29 자전거 연습과 .30 서버만 인식합니다. .30 시연 수령에는 .30 검증 도구를 사용합니다.

## 재현과 회귀 시험

빌드 PC에서만 사용합니다. 원본 저장소에 있는 도구와 합성 과제, Python 3.12의 프로젝트 의존성, pytest, Playwright와 Chrome을 사용합니다. 압축 결과가 검토한 지문과 다르다면 출력을 중단하고 브라우저 버전과 템플릿을 확인합니다. 대상 폴더는 새 경로여야 합니다. 예시의 상위 폴더는 미리 준비합니다.

```bash
BASE="$HOME/Downloads"
UPDATE="$BASE/Autograde-Python-Update-R10.49.30.zip"
CLASS="$BASE/Autograde-Python-Classroom-R10.49.30"
python3.12 -IB scripts/build_python_visit.py --update "$UPDATE" --output "$CLASS" --classroom
python3.12 -IB scripts/build_python_visit.py --update "$UPDATE" --output "$CLASS" --classroom --check
AUTOGRADE_VISIT_DELIVERY="$CLASS" python3.12 -B -m pytest -q tests/isolated/test_python_visit_delivery.py
```

재생성은 기존 폴더를 덮어쓰지 않습니다. `--check`는 합성 과제를 편집기에서 다시 만들고 시연본과 배포 목록, 독립 검증 도구를 바이트 단위로 비교합니다. 마지막 시험은 브라우저와 OpenSSH에서 역할별 파일과 일회성 서명, 서명 없는 자료의 구분 및 과거 목록 거부를 확인합니다.
