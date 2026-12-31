# Python 수업 시연 · Mac 1.8과 기관판 R10.49.39

다른 분반으로 과제를 복사한 뒤 학생의 재제출까지 이어서 시연하려면 [두 분반 수업 진행 창](python-cross-course-import.md)을 사용하세요. 이 Mac에 준비한 개발용 실행기로 열며 앱 1.8의 기록과 분리됩니다.

준비한 Apple Silicon Mac에서 `Autograde-Python-Bicycle-Mac-1.8/Autograde Python.app`을 엽니다. **빠른 시연 열기**로 시작하세요. 교수자가 실제 제출과 재채점을 보고 싶다면 같은 앱에서 **수업 점검 → 수업 시작**으로 이어갑니다. 두 과정에는 서로 다른 모의 기록을 사용합니다.

![두 가지 시연이 있는 첫 화면](evidence/python-mac-faculty-18/idle-light.png)

교수님이 직접 조작하실 때는 진행자 기기에서 [다섯 가지 작업 관찰표](../testing/python-faculty-session.html)를 여세요. [사용 방법](../testing/python-instructor-evaluation.md) · [관찰표 화면](evidence/python-mac-faculty-18/observation.png)

## 교수님과 함께 확인할 세 가지

| 교수자의 질문 | 시연에서 할 일 | 확인할 내용 |
|---|---|---|
| 학생은 무엇을 고쳐야 하는지 알 수 있나요? | **빠른 시연 열기 → Python 실습 열기**에서 26분에 700원을 고르고 **실행하고 채점**을 누릅니다. **고칠 줄 찾기 → 한 줄 수정 보기 → 3행 바꾸기** 후 다시 채점합니다. | 첫 풀이에서는 추가 1분을 버려 0원이 나옵니다. 수정 후 700원, 이번 100점과 이전 최고 60점, 40점 상승이 표시됩니다. |
| 재제출한 점수가 바로 성적표에 들어가나요? | 시작 탭에서 **성적 공개 → 공개 후 비교하기**로 두 학생을 비교합니다. | 교수자가 확인하고 공개한 항목만 표시됩니다. A의 실습 점수는 100점입니다. B의 중간고사 0점과 미제출 실습의 빈칸을 구분하세요. 이 예시는 별도 모의 성적표입니다. |
| 한꺼번에 제출하면 얼마나 기다려야 하나요? | **동시 제출**에서 첫 제출과 재제출을 번갈아 누릅니다. | Ubuntu 표준판 작업자 4개, 모의 학생 20명, 두 회차의 기록입니다. 첫 제출의 최장 접수 시간은 1.96초, 결과 표시까지는 접수를 포함해 29.00초였습니다. 재제출에서는 각각 1.94초와 28.97초였습니다. 실제 학교 환경의 보장값은 아닙니다. |

Chrome에서 계정과 Docker 없이 진행합니다. [실습 첫 화면](evidence/python-mac-faculty-18/practice-1366.png)과 [코드 및 측정 조건](python-teaching-demo.md)을 참고하세요. 앱이 열리지 않으면 준비한 교수자용 폴더 `Autograde-Python-Faculty-R10.49.39/Autograde-Python-Teaching-Demo`의 `START.html`을 Chrome으로 여세요. 파일을 하나만 옮기면 다른 화면으로 이동할 수 없습니다.

## 서버가 직접 접수하고 채점하는 과정

1. 응용 프로그램 폴더의 Chrome과 Docker Desktop을 준비합니다. **수업 점검**이 끝나면 **수업 시작**을 누릅니다. [어두운 테마 첫 화면](evidence/python-mac-faculty-18/idle-dark.png)과 [Docker를 찾을 수 없는 화면](evidence/python-mac-faculty-18/fail-docker-dark.png)을 참고하세요.
2. [모의 수업 진행 순서](python-bicycle-mac.md#시연-순서)에 따라 교수자가 과제를 등록하고 학생 A로 전환합니다. 기본 과제는 30분 무료, 추가 10분당 500원입니다. **31분**으로 확인하세요. 앞선 예제를 유지하려면 출제할 때 무료 25분, 단위 15분, 단가 700원, 상한 4,200원으로 변경합니다.
3. 첫 제출과 다시 제출을 비교합니다. [교수자 화면](evidence/python-mac-faculty-18/teacher.png)에서 [성적 반영 절차](python-semester-gradebook.md)를 거쳐 [학생 A](evidence/python-mac-faculty-18/student-a.png)와 [학생 B](evidence/python-mac-faculty-18/student-b.png)의 성적을 확인합니다. 두 제출은 서로 다른 접수 건입니다. 재제출 후 성적을 다시 공개하기 전까지 기존 공개본이 유지됩니다.
4. **수업 종료 → 종료 및 정리**로 임시 수업을 닫습니다. 일반 Chrome에 연 탭과 내려받은 파일은 직접 정리합니다. **앱과 빠른 시연에는 정답이 포함돼 있습니다.** 모의 계정을 사용하고 학생에게는 과제에서 만든 학생용 파일만 제공합니다.

## 검증한 범위

[검사 결과와 파일 지문](evidence/python-mac-faculty-18/check.json) · [실제 모의 수업 시험](evidence/python-mac-faculty-18/classroom.json)

- 이 Mac에서 한국어 경로에 압축을 풀어 점검했습니다. 임시 HTTPS 수업에서 로그인, 임시 저장 복구, 두 건의 공식 접수, 실채점, 성적표 엑셀 저장과 재파싱, 공개·변경·중지, 다른 학생과 교수자 메모의 비노출, 정상 종료와 제어 연결 종료에 따른 정리를 확인했습니다. 출제 응답을 잃은 뒤 한 과제만 남는지, 별도 수업에 교수자 ZIP을 가져와 다시 채점할 수 있는지도 시험했습니다.
- 앱에 동봉된 교수자용 파일을 오프라인 Chrome에서 4가지 화면 폭으로 열었습니다. 3개 화면에서 외부 요청과 쿠키가 없었습니다. SwiftUI는 화면에 창을 띄우지 않고 70가지 상태를 검사했습니다. 앱에서 파일을 열 때 서명 확인은 실제로 실행하고, 운영체제에 파일을 전달하는 마지막 호출은 기록기로 대체했습니다. 데스크톱에서 직접 버튼을 누르는 시험은 별도입니다.
- 자전거 실습 관련 단위 테스트 385건이 통과했습니다. [이전 기관판에서 갱신한 뒤 복원한 결과](python-performance-upgrade-checks.md)는 별도 시험입니다.
- [관찰표 기능 시험](evidence/python-mac-faculty-18/observation.json)에서는 세 화면 크기로 일부 작업만 관찰했을 때와 모두 관찰했을 때의 CSV를 검사했습니다. 실제 교수자의 사용성 평가 결과는 현장에서 수집합니다.

## 배포 자료 대조

[배포 전 점검과 서명·공증 절차](python-bicycle-signing.md) · [임시 서명 리허설 기록](evidence/python-bicycle-signing/check.json)

교수자 내부 평가본입니다. 앱 1.8.0 빌드 9는 임시 서명을 사용했습니다. 외부 제공 전 배포 서명과 공증, 고지와 제공 조건 확인, 별도 Mac 및 학교 실습실의 최초 설치와 운영 검증이 남았습니다. Apple Silicon과 macOS 15 이상을 대상으로 만들었고 이번 시험은 macOS 27.2.1 한 대에서 진행했습니다. Google 연동판과의 소스 대조에는 실제 Google 로그인이 포함되지 않습니다.

- `Autograde-Python-Delivery-Review-1.8-R10.49.39/START.html`에서 [고지 원문이 빠진 구성품](evidence/python-mac-faculty-18/missing-1366.png)을 확인합니다. [좁은 화면](evidence/python-mac-faculty-18/review-320.png)도 지원합니다. 구성품 628건 중 고지 미연결 11건, 버전 미확인 15건, 추가 검토 243건이 있습니다. 범주는 중복되며 전체 소프트웨어 구성 목록은 아닙니다.
- `Autograde-Python-Notice-Sources-1.8-R10.49.39/README.md`에서 외부 4종의 10개 검토 번호와 출처를 확인하세요. 근거가 충분하지 않아 해당 항목은 열어 두었습니다. 나머지 한 건은 자체 서버 제공 범위입니다. `follow-up.csv`는 검토 폴더 밖으로 복사해 담당자와 처리 근거를 기록하세요.
- 앱, 기관판 두 종류, 검토 자료와 출처 보충 자료는 각각 별도 폴더로 유지합니다. [검사 기록](evidence/python-mac-faculty-18/check.json)과 각각의 ZIP 지문을 먼저 대조하세요. 검토 자료와 출처 자료 ZIP은 개별 빈 폴더에 풉니다.

다음 명령은 저장소 루트에서 실행합니다. 기존 출력 디렉터리를 재사용하지 않습니다. 새로 빌드한 앱은 자체 검증값이 달라지므로 여기의 시연본 지문을 재사용하지 마세요.

```sh
set -eu
out=$(cd ../output && pwd -P)
q="$PWD/.cache/asgi-acceptance/bin/python"
mac="$out/Autograde-Python-Bicycle-Mac-1.8"
app="$mac/Autograde Python.app"
site="$out/Autograde-Python-Institution-R10.49.39"
review="$out/Autograde-Python-Delivery-Review-1.8-R10.49.39"
work=$(mktemp -d)
(cd "$mac" && shasum -a 256 -c SHA256SUMS)
"$app/Contents/MacOS/AutogradePython" --verify
"$q" -IB scripts/verify_bicycle_delivery.py --mac "$mac" --installation "$site" \
    --review "$review" --manifest-sha256 52f966b6c0a049fe62bff8664af9de3dc32cd8cb90d5f05e9e2a7335aeb6ae0c
"$q" -IB tests/isolated/check_bicycle_launch.py "$work/screens" --app "$app"
samples=scripts/distribution_inputs/classroom-4939
"$q" -IB tests/isolated/check_teaching_demo.py "$app/Contents/Resources/Faculty" "$work/browser" \
    --records "$samples/trial39" --records "$samples/repeat39" --baseline "$samples/base38"
"$q" -IB tests/isolated/check_bicycle_pair.py "$app" "$site"
"$q" -IB tests/isolated/check_python_faculty_session.py docs/testing/python-faculty-session.html "$work/observation"
"$app/Contents/Resources/Engine/Python/bin/python3" -IBS \
    tests/isolated/check_bicycle_mac_publication.py "$work/scores"
printf '%s\n' "$work"
```

마지막 검사는 로컬 Docker와 Chrome을 사용합니다. 검사 출력에는 모의 수강생만 사용하며 확인이 끝나면 표시된 이번 시험 경로를 정리합니다.
