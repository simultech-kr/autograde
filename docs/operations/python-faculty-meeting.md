# 교수자와 함께 하는 Python 수업 시연

**교수님이 문제를 조합해 보고 싶다면** [새 시연본에서 세 문제 묶기](python-score-workbook.md)를 사용하세요. 아래의 기준 점수와 대여료 실습, 성적 공개 시연도 포함합니다.

**첫 2분은 학생의 오답이 어떻게 바뀌는지 보여 주세요.** 기준이 70점이면 70점도 포함되는지 묻고, 교수님이 직접 비교 연산자 한 글자를 고쳐 채점해 볼 수 있습니다.

`Autograde-Python-Faculty-Meeting`에서 `Autograde-Python-Teaching-Demo.zip`을 새 폴더에 전부 풀고 **START.html**을 데스크톱 Chrome으로 여세요. 설치나 로그인이 필요 없습니다. 한 장면을 마치면 새 탭을 닫으세요. 예제는 각각 독립적으로 동작합니다.

![교수자 첫 화면](evidence/python-faculty-meeting/workshop-1366.png)

## 5분 진행표

| 시간 | 보여 줄 행동 | 확인할 결과 |
|---|---|---|
| 0~2분 | **과제 만들기**에서 두 조건을 비교하고 **Python 실습 열기 → 채점 실행**을 누릅니다. 코드의 `score > THRESHOLD`를 `score >= THRESHOLD`로 바꾸고 다시 실행합니다. | 70점이 포함됩니다. [현재 100점과 이전 최고 60점](evidence/python-faculty-meeting/threshold-100.png)을 볼 수 있습니다. |
| 2~3분 | **학생 실습 → 직접 실행하고 고치기**에서 26분 요금 700원을 선택하고 채점합니다. **고칠 줄 찾기 → 한 줄 수정 보기 → 3행 바꾸기**로 고쳐 재채점합니다. | 남은 1분이 요금에 반영됩니다. 코드 비교에서 한 줄의 차이와 40점 상승을 보여 주세요. |
| 3~4분 | **성적 공개 → 오프라인 시연 → 공개 후 비교하기**를 누릅니다. | 학생 A의 실습 점수 100점이 표시됩니다. 학생 B의 시험 0점과 실습 미입력이 구분됩니다. 학교 서버에는 전송되지 않습니다. |
| 4~5분 | **동시 제출**에서 첫 제출과 재제출을 전환합니다. | 20명 실험의 기존 측정값을 보여 줍니다. 최장 31.654초와 29.011초는 설치할 학교의 보장 시간이 아닙니다. |

## 실제 서버에서 이어서 보여 줄 때

| 시연 환경 | 학생 | 진행 방법 |
|---|---|---|
| [Mac 1.10 기본 수업](python-mac-faculty-110.md) | 990001, 990002 | 분반 수업을 끝내고 **수업 점검 → 수업 시작**을 누릅니다. 시연본 **성적 공개**의 환경 선택에서 **Mac 1.10 · 기본 수업**을 고르면 **두 학생 엑셀 받기**가 나타납니다. 중간고사와 출석만 선택해 공개하고 학생 A의 실습 점수를 추가합니다. |
| Mac 1.10 분반 수업 | 990004 | **분반 점검 → 분반 수업 시작**으로 과제 복사, 코드 임시 저장, 공식 제출과 재제출을 시연합니다. 두 학생 엑셀은 사용하지 않습니다. |
| [기관 평가판 R10.49.42](python-shared-ip-1049-42.md) | 990003 | 설치 자료의 **START.html → 첫 수업 진행 순서**를 엽니다. 제출과 재제출 후 학기 정산에서 실습 점수를 반영합니다. |

![Mac 기본 수업 선택과 엑셀 다운로드](evidence/python-faculty-meeting/excel-1366.png)

**학생용 파일만 분리해 배포하세요.** 시연 ZIP에 정답과 비공개 테스트가 있습니다. 과제 작성 탭의 **수업용 파일 받기**에서 학생에게는 시작 ZIP이나 학생용 연습 파일만 제공합니다. 화면을 공유할 때 정답과 개인 정보가 보이지 않는지 먼저 확인하세요. 새 실습에는 모의 학생만 사용합니다.

## 검증과 다시 만들기

교수자용 ZIP SHA-256은 `cd150457c2d2cf2e35f86716b391124bc3767fdcee2d9b4af190cdcb5cf795f7`입니다. 기존 R10.49.41의 교수자 ZIP에서 첫 화면과 성적 안내, 이에 따른 체크섬만 바뀌었습니다. Mac 앱과 서버 설치본은 그대로입니다.

[오프라인 Chrome 검증 결과](evidence/python-faculty-meeting/check.json) · [좁은 화면과 어두운 테마](evidence/python-faculty-meeting/excel-375.png) · [동시 제출 측정 조건](python-teaching-demo.md#4-실습실-서버의-대기시간을-비교하세요)

저장소 루트에서 실행합니다. 출력 경로는 새 폴더를 지정합니다. 브라우저 시험에는 Playwright와 데스크톱 Chrome이 필요합니다.

```sh
set -eu
OUT="$(cd ../output && pwd -P)"
WORK="$(mktemp -d "$PWD/build/faculty.XXXXXX")"
python3.12 -ISB scripts/build_teaching_meeting.py \
  --issued "$OUT/Autograde-Python-Faculty-R10.49.41/Autograde-Python-Teaching-Demo.zip" \
  --output "$WORK/demo"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_teaching_meeting.py \
  "$WORK/demo/Autograde-Python-Teaching-Demo.zip" "$WORK/screens"
```
