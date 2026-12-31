# Python 수업 시연 · Mac 1.12

앱에서 시연 안내를 바로 여는 새 버전은 [Mac 1.13 경량판](python-mac-classroom-113.md)을 참고하세요.

**교수자가 방금 만든 문제를 학생은 어떻게 풀고, 교수자는 무엇을 확인할 수 있을까요?** 하나의 모의 분반에서 학생 A의 첫 풀이와 수정한 풀이를 비교하고, 학생 B가 아직 제출하지 않은 상태를 보여 줍니다. 학생의 연습과 실제 성적에 반영되는 공식 제출을 구분하는 데 초점을 둡니다.

## 미팅 전 준비

Apple Silicon Mac, macOS 15 이상, 데스크톱 Chrome과 Docker Desktop이 필요합니다. 발표자 Mac의 `Autograde-Python-Bicycle-Mac-1.12` 폴더에서 **Autograde Python.app**을 엽니다. Python, Node.js, Nginx와 Next.js 포털은 앱에 들어 있습니다. 운영 서버나 개인 Google 계정으로 로그인할 필요가 없습니다.

1. Docker Desktop을 켜고 **수업 묶음 → 묶음 점검**을 누릅니다. 채점기가 없으면 **채점기 준비 → 채점기 추가**를 확인합니다. 점검용 세 과제와 결과는 임시 분반에서만 생성되고 종료 시 사라집니다.
2. [교수자 전용 5분 안내](../../scripts/bicycle_mac/quiz-presenter.html)를 Chrome에서 별도로 엽니다. 발표용으로 복사한 파일 이름은 `Autograde-Python-Quiz-Guide-1.12.html`입니다. 수정 코드는 직접 펼칠 때만 보입니다. **수정 코드를 보기 전에 학생 대상 화면 공유를 멈추세요.**
3. Docker Desktop을 사용할 수 없으면 **수업 묶음 만들기 → 학생 화면 미리보기**에서 브라우저 연습을 보여 주세요. 이 경로에서는 공식 제출이나 성적 반영을 시연할 수 없습니다.

![교수자 시연 시작 화면](evidence/python-quiz-live/workbook-idle-light.png)

## 교수자가 과제를 공개합니다

**묶음 등록 시작 → 교수자 화면 열기**를 선택합니다. **수업 전환** 창을 열어 두세요. 창이 가려졌을 때는 앱의 **수업 전환 창 보기**를 누릅니다.

1. **예제에서 만들기**에서 **최장 연속 통과**만 남기고 통과 기준을 **70점**으로 바꿉니다. [다른 조건과 오프라인 ZIP을 사용하는 방법](python-score-catalog.md)도 있습니다.
2. **과제 목록 확인**에서 1개, 100점을 확인합니다. 아직 코드가 실행되거나 학생에게 공개되지 않습니다. 분반을 확인하고 **비공개 초안 만들기 → 초안 열기**를 누릅니다.
3. 직접 만든 초안에서 문제와 채점 코드를 검토하고 **현재 저장 버전 검증 시작**을 누릅니다. 정답 100점, 예시 오답 60점과 학생 미리보기를 확인합니다. 앱의 **묶음 점검**은 내장된 세 문제를 대상으로 합니다.
4. **학생 공개 → 브라우저 + IDE**에서 연습 ZIP 제공과 웹 제출을 허용하고 공개를 확인합니다. 수령 기간과 제출 기한도 확인하세요. 대시보드에 공개 과제가 나타나야 학생 창을 열 수 있습니다.

## 학생 A가 제출합니다

**수업 전환 → 공개 과제 → 70점 이상 최장 연속 통과 → 학생 A로 열기**를 선택합니다. 안내의 첫 코드를 `longest_streak(scores)` 함수 안에 붙여 넣습니다. `return -1` 한 줄을 들여쓰기부터 교체하면 됩니다. 클립보드 사용이 제한되면 선택된 코드를 직접 복사하세요.

| 학생이 하는 일 | 화면에서 확인할 것 |
|---|---|
| 예제 실행 | 3개 중 2개 통과. 아직 공식 제출은 0회입니다. |
| 제출 전 확인하기 → 이 코드로 공식 제출 | [60점과 수정 힌트 두 개](evidence/python-quiz-live/student-feedback.png). 공개된 입력과 기대 출력은 보이고 비공개 입력은 숨겨져 있습니다. |
| 과제로 돌아가기 → 작성한 코드 이어서 실습 | 첫 풀이에서 총횟수 대신 현재 연속 횟수와 최장 횟수를 각각 추적합니다. |
| 예제 3개 통과 후 다시 제출 | [최신 100점, 이전 최고 60점, 증감 +40](evidence/python-quiz-live/student-score-100.png)을 확인합니다. |

설명할 때는 `71 72 69 70 70 75`를 사용하세요. 다섯 번 통과했지만 69에서 기록이 끊겨 연속으로 통과한 최장 구간은 뒤의 세 번입니다.

## 교수자가 학습 과정을 확인합니다

![서로 다른 두 과제 중 연속 통과를 선택한 수업 전환 창](evidence/python-quiz-live/desk-results.png)

검증 화면에는 두 과제를 공개했습니다. **공개 과제**를 바꾸면 해당 과제의 상태가 표시됩니다. 학생 B는 같은 문제를 열어도 학생 A의 점수나 작성 내용이 보이지 않습니다.

- [제출 결과](evidence/python-quiz-live/teacher-scores.png)에서 [접수 이력](evidence/python-quiz-live/teacher-progress.png)을 열면 [직전 제출과 코드 비교](evidence/python-quiz-live/teacher-comparison.png)로 이동할 수 있습니다. 변경된 코드와 점수를 함께 보면서 수정한 이유를 설명하게 합니다.
- **학기 정산 → 전체 학생 점수 CSV**를 열면 A의 해당 과제는 100점, B의 해당 과제는 빈칸입니다. 정산에 포함된 다른 과제에 미제출 또는 미확정 점수가 있으면 총점도 빈칸입니다.
- **수업 종료 → 종료하고 삭제**를 선택합니다. 수업 전환 창을 닫거나 30분이 지나도 종료됩니다. 역할별 창만 닫으면 분반은 유지됩니다. 시연 앱 밖에 복사한 코드나 내려받은 파일, 클립보드와 오프라인 탭은 따로 정리하세요. 채점기 이미지는 다음 실행을 위해 남습니다.

## 검증과 배포 범위

Mac 1.12.0 빌드 13과 기관 평가판 R10.49.44의 조합입니다. 외부 배포를 승인하기 전까지 앱과 교수자 자료는 발표자만 사용합니다. 학생에게는 학생 실습 HTML이나 IDE 시작 ZIP만 전달하세요. 교수자용 정답과 비공개 테스트가 들어 있는 자료는 별도로 보관하세요. [세부 사용 안내](../../scripts/bicycle_mac/README.md)에서 이전 수업, 분반 이동, 성적표 공개도 확인할 수 있습니다.

| 기록 | 확인 범위 |
|---|---|
| [수업 검증](evidence/python-quiz-live/portal.json) | 임시 HTTPS 분반에서 실제 Next.js 포털, 학생 A·B 로그인, 과제 두 개 공개, 브라우저 공식 제출과 Docker 채점, CSV를 확인했습니다. |
| [실행기와 정리](evidence/python-quiz-live/check.json) | 별도 사용자 설정 폴더, 재실행 차단, 종료와 부모 프로세스 연결 종료, 변조 거부를 검사합니다. |
| [오프라인](evidence/python-quiz-live/offline.json) | 연습장, 학생용 파일, 교수자용 파일이 네트워크 없이 준비되는지 확인합니다. |
| [설치본 비교](evidence/python-quiz-live/delivery.json) | 기관 표준판과 Google 연동판의 공통 소스 370개를 대조했습니다. 외부 Google 계정으로 인증한 시험은 포함하지 않습니다. |
| [서명 준비](evidence/python-quiz-live/preflight.json)와 [리허설](evidence/python-quiz-live/signing.json) | 배포용 인증서가 없는 Mac에서 서명 구조와 실행 권한을 점검했습니다. Node 권한을 제한한 시험 복사본에서 수업을 재현했습니다. |
| [내장 구성품 버전](evidence/python-quiz-live/parents.md) | 독립 버전 확인 및 재배포 조건 검토가 남았습니다. |

별도 실습실 Mac에서의 설치와 종료, Developer ID 서명과 공증, 재배포 조건 검토가 필요합니다. 이 평가본은 기존 운영 서버를 변경하지 않습니다.

### 개발사 재검사

저장소 루트에서 진행합니다. 실제 수업이나 다른 Chrome 자동화 시험과 시간을 겹치지 않도록 합니다. 종료 검사는 사용자 계정의 새 임시 폴더까지 대조합니다.

```sh
set -eu
umask 077
OUT="$(cd ../output && pwd -P)"
Q="$PWD/.cache/asgi-acceptance/bin/python"
MAC="$OUT/Autograde-Python-Bicycle-Mac-1.12"
APP="$MAC/Autograde Python.app"
ZIP="$MAC/Autograde-Python-Mac-Preview.zip"
PIN=b82e84827c6f7998649067bdcc0d15b3f7d2411f47d2b5cb23fad303aa7bab5b
(cd "$MAC" && shasum -a 256 -c SHA256SUMS)
"$Q" -ISB scripts/check_workbook_mac.py --app "$APP" \
  --server "$OUT/Autograde-Python-Institution-R10.49.44/server" \
  --book "$OUT/Autograde-Python-Workbook-R10.49.43"
"$Q" -IB tests/isolated/check_bicycle_mac_sections.py "$ZIP" "$PIN"
"$APP/Contents/Resources/Engine/Python/bin/python3" -IBS tests/isolated/check_mac_quiz.py
"$Q" -IB tests/isolated/check_bicycle_launch.py "$(mktemp -d)/screens" --app "$APP" \
  --exercise-workbook --exercise-sections
```
