# Python 수업 시연과 파일 전달

**[R10.26 Python 수업 자료실](python-course-room.md)**에서는 `START-HERE.html`의 **버스 실습 열기**로 시작한다. 아래 R10.23은 이전 자료실을 위한 절차다. 이전 미리보기에는 채점 직후 비공개 입력이 보일 수 있다. 화면을 공유하는 경우 [R10.26 강의실](python-classroom.md)을 이용한다.

## R10.23 교수자 자료실

교수자 PC에서 `START-HERE.html`을 Chrome으로 연다. 자료실의 하위 폴더는 그대로 둔다. 프로젝터에 화면을 공유한다면 예시 풀이와 정답을 보여 줘도 되는 시점인지 먼저 확인한다. **학생에게는 해당 주차의 학생용 ZIP 하나만 전달한다.**

### 처음 3분

1. **실습 02 시작하기**를 누른다. 새 탭에서 예시 오답을 채점하면 60점이 나온다. 학생에게 “신호가 약해졌다가 다시 강해지면 연속 기록은 어떻게 바뀌나요?”라고 묻는다.
2. `if signal >= 70:`과 같은 깊이에 `else:`를 추가한다. 그 아래에서 `current = 0`으로 연속 길이를 초기화한다. `best`는 그대로 둔다. 다시 채점해 현재 100점과 이전 최고점 60점을 함께 확인한다.
3. 실습 탭은 열어 두고 자료실 탭의 **02 반복문**을 눌러 학생용 ZIP을 받는다. 실습 탭으로 돌아가 고친 코드와 점수가 유지되는지 확인한다. 실습 탭을 닫거나 새로고침하면 연습 기록이 사라질 수 있다.

온라인 계정이나 Python 설치가 필요 없는 브라우저 연습이다. 이 점수는 성적표에 반영되지 않는다. 전체 폴더를 복사하기 어렵다면 교수자용 시연 ZIP만 풀고 [시연 시작 파일](python-semester.md#교수자-첫-시연)을 연다.

### 시연 자료 선택

| 받을 사람 | 파일 | 용도 |
| --- | --- | --- |
| 교수자 | `instructor/Autograde-Python-Professor-R10.22.zip` | 3분 오프라인 시연과 실습 02 전달. 검증한 기존 체험판을 유지했다. |
| 교수자 | `instructor/Autograde-Python-Semester-Teacher.zip` | 실습 10개의 문제, 정답, 예시 오답과 비공개 채점 자료 |
| 교수자 | `instructor/START.html`과 `Autograde-Class-Mac-arm64.zip` | Apple Silicon Mac에서 모의 수업, 채점, 재제출, 정산을 직접 진행하는 [준비 절차](instructor-mac.md) |
| 학생 | `student/Autograde-Python-02-signal.zip` 등 | 받은 회차만 별도 폴더에 푼다. 회차별 HTML 이름이 같아 같은 폴더에서 덮어쓸 수 있다. |
| 전산 담당자 | `institution/Autograde-Installation-Review-R10.23.zip` | 압축을 풀고 `START.html`에서 서버와 점검기, 설치 전후 표본을 확인한다. |
| 구성요소 검토 담당자 | `institution/Autograde-Class-Notices-R10.23.zip` | Mac 앱의 구성요소별 고지, 출처와 미결 항목을 검토한다. |

**교수자 화면에서 보여 줄 순서**는 [학기 일정](python-semester.md#주간-일정-만들기) → [기본 실습 일괄 검증](python-semester.md#기본-실습-일괄-검증) → 한 회차만 공개 → 모의 학생 재제출 → 학기 정산이다. 검증 중단 시 해당 회차의 기록을 확인하고 필요한 회차만 다시 선택한다. 공개했더라도 수령 시작 전인 과제는 학생에게 열리지 않는다. 실습실 현황과 학기 정산에서 시작 전 회차가 미제출로 집계되지 않는지도 확인한다.

### 조립 및 점검

배포 담당자는 서로 다른 경로에 보관한 [검증값](python-delivery-signatures.md#r1023-교수자-자료실)과 대조한다. 아래 명령은 저장소 루트에서 실행한다. `INTRO`는 교수자 시연 ZIP, `MAC`은 앱 ZIP과 안내가 함께 있는 폴더, `CATALOG`는 교수자용 10회 ZIP, `INSTALL`과 `NOTICES`는 위 기관용 ZIP 두 개의 경로다. `OUT`과 `SCREENS`에는 아직 없는 새 폴더 경로를 지정한다.

```sh
python3.12 -ISB scripts/build_python_term_delivery.py \
  --intro "$INTRO" --mac "$MAC" --catalog "$CATALOG" \
  --install "$INSTALL" --notices "$NOTICES" --output "$OUT"
python3.12 -ISB scripts/build_python_term_delivery.py --check "$OUT"
python3.12 -IB tests/isolated/check_python_term_delivery.py "$OUT" --screens "$SCREENS"
```

마지막 단계에 Playwright, Chrome과 시험 의존성이 필요하다. [실제 점검 범위](../testing/python-release-rehearsal.md#r1023-자료실과-재제출)를 확인한다. 전달 목록은 교수자 5개, 학생 10개, 기관 2개다. `--check`는 지정한 파일과 자료실 화면, 검증 도구를 대조한다. 검증되지 않은 파일을 같은 디렉터리에 추가하지 않는다. 발행자 개인키를 이 폴더에 넣지 않는다.

### 판매 전 확인

현재는 내부 평가판이다. 브라우저에서 쓴 시험 키는 폐기한다. 공식 발행자 서명과 독립된 경로를 통한 키 지문 전달, Apple 서명과 공증, 구성요소 재배포 권리 검토가 필요하다. 모의 수업 결과는 [담당 교수자의 직접 평가](../testing/python-instructor-evaluation.md#r1023-수업-진행-확인)와 기관의 실제 네트워크 및 실습실 인수 시험과 구분해 기록한다. 실명·학번·실제 제출물은 시연 폴더에 넣지 않는다.
