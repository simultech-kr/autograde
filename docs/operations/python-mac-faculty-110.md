# 교수자용 Python 수업 시연 · Mac 1.10

[Mac 1.11 수업 묶음](python-mac-workbook-111.md)에서는 세 문제를 고르고 교수자용 ZIP으로 한꺼번에 등록할 수 있습니다. 아래 화면과 시험 결과는 1.10 기준입니다.

**교수님이 새 문제를 직접 고르실 때** [점수 데이터로 배우는 Python](python-course-progression.md)을 엽니다. 기준 점수나 반영 개수를 선택하면 문제와 테스트가 함께 바뀝니다. 오프라인으로 채점해 본 뒤 이 앱의 과제 관리에서 가져올 수 있습니다.

**첫 시연은 ‘수업 흐름 보기’로 시작하세요.** 학생 한 명이 60점에서 멈췄을 때 어떤 힌트를 받고, 무엇을 고쳐 다시 제출했는지 보여 줄 수 있습니다. 교수님이 직접 코드를 고치려면 **빠른 시연 열기**를 선택하세요.

![교수자용 Mac 앱 시작 화면](evidence/python-mac-faculty-110/idle-light.png)

## 시연 전 준비

1. 준비된 Apple Silicon Mac에서 `Autograde-Python-Bicycle-Mac-1.10/Autograde Python.app`을 엽니다. macOS 15 이상과 Chrome을 사용합니다. 정답과 비공개 채점 자료가 있어 교수자만 사용합니다. 학생에게는 수업 포털의 수강 링크를 제공합니다.
2. **수업 흐름 보기**는 수강 확인부터 코드 비교까지 여섯 장면을 엽니다. 방향키로 이동하고 화면을 눌러 확대할 수 있습니다. [어두운 테마](evidence/python-mac-faculty-110/idle-dark.png)에서도 같은 버튼을 사용합니다.
3. **빠른 시연 열기**는 인터넷과 Docker가 없어도 Python 코드를 실행합니다. 모의 성적표와 예전 Ubuntu 시험 결과도 볼 수 있습니다. 이 화면에서 연습한 코드는 학교 서버에 제출되지 않습니다.
4. 실제 제출과 채점을 보여 주려면 Docker Desktop을 실행하고 **분반 점검**을 누릅니다. 처음이라면 [채점기 준비 및 오류 해결](python-bicycle-mac.md#실제-제출을-위한-수업-시작-전)을 따릅니다. [점검 통과](evidence/python-mac-faculty-110/check-passed-light.png)를 확인한 후 **분반 수업 시작**을 누릅니다.

### 교수님이 직접 코드를 바꿔 보는 순서

| 선택한 기능 | 확인할 경계값 | 코드에서 바꿀 계산 |
|---|---|---|
| 빠른 시연 열기 | 25분 무료, 26분부터 15분마다 700원 | `extra_minutes // 15` → `(extra_minutes + 14) // 15` |
| 분반 수업 시작 또는 기본 수업 | 30분 무료, 31분부터 10분마다 500원 | `extra_minutes // 10` → `(extra_minutes + 9) // 10` |

두 문제에서 무료 시간과 요금 단위가 다릅니다. 처음에는 초과 1분의 요금이 왜 0원인지 학생 화면의 피드백에서 찾아보세요. 그다음 한 줄만 고치고 다시 실행합니다. [빠른 시연의 첫 결과](evidence/python-mac-faculty-110/run-60.png) · [코드 수정 후 결과](evidence/python-mac-faculty-110/run-100.png)

### 실제 채점과 코드 비교

1. **분반 수업 시작**에서 [이전 과제를 새 분반으로 복사](python-cross-course-import.md)합니다. 02분반의 새 마감 일시를 지정하고 검증한 뒤 채점 직후 결과 공개를 선택합니다. 정답, 개인 정보나 비공개 테스트가 보이는 동안에는 화면 공유를 멈춥니다.
2. 학생 창에서 첫 풀이를 붙여 넣고 **자동 저장 켜기**를 누릅니다. 한 줄을 고친 후 입력을 잠시 멈춥니다. 저장 완료를 확인한 뒤 새로고침하고 다시 실습을 엽니다. **서버 임시본 → 임시본 불러오기 → 임시본으로 바꾸기**에서 수정한 코드를 확인합니다. 이때 제출 횟수는 0회입니다.
3. 공개 예제 3개 중 2개를 통과하는 첫 풀이를 공식 제출합니다. **60점**과 실패한 항목의 힌트를 확인합니다. 표의 두 번째 계산식으로 바꾼 뒤 예제 3개가 통과하면 다시 제출합니다. 최신 점수 **100점**, 이전 최고점 **60점**을 확인합니다.
4. 교수자 화면의 **이력·코드 확인 → 직전 제출과 코드 비교**에서 한 줄의 변경으로 통과한 두 항목을 살펴봅니다. 창을 찾지 못하면 [수업 진행 창 보기](evidence/python-mac-faculty-110/sections-ready-dark.png)를 누릅니다.
5. **수업 종료 → 종료 및 정리**를 선택합니다. 분반 수업은 30분, 기본 수업은 45분 뒤 자동으로 종료됩니다. 수업에 사용한 임시 DB, 코드와 점수는 정리됩니다. 브라우저에서 직접 받은 파일과 복사한 코드는 남을 수 있습니다. 강제 종료나 정전 후 삭제는 보장하지 않으므로 합성 계정만 사용합니다.

### 두 학생의 공개 점수 비교

분반 수업을 끝내고 **수업 점검 → 수업 시작**을 누릅니다. 새 모의 수업에는 학생 A와 B가 있습니다. [시험·출석과 실습 결과를 함께 공개](python-semester-gradebook.md)하기 전에 [교수자 미리보기](evidence/python-mac-faculty-110/teacher.png)에서 포함할 항목을 확인하세요.

| 학생 화면 | 중간고사 | 출석 | 실습 합계 |
|---|---:|---:|---:|
| [학생 A](evidence/python-mac-faculty-110/student-a.png) | 87 | 8 | 100 |
| [학생 B](evidence/python-mac-faculty-110/student-b.png) | 0 | 10 | 미입력 |

학생 B의 시험 0점과 실습 미제출이 구분됩니다. 학생 화면에는 교수자 메모가 표시되지 않습니다. 공개를 중단하면 이 성적표에 접근할 수 없습니다.

## 배포 자료 대조

**내부 시연용 Mac 1.10.0, 빌드 11**입니다. [기관 평가판 R10.49.41](python-classroom-1049-41.md)의 두 서버와 공통 입력 367개를 대조했습니다. 일반 학교 서버와 실시간으로 연동하지 않습니다.

| 자료 | SHA-256 |
|---|---|
| Autograde-Python-Mac-Preview.zip | `26bf0ceb3073612e994f5b749e25f66d098a81e8de07edcdf72b47e59211f7d3` |
| Autograde-Python-Delivery-Review-1.10-R10.49.41.zip | `8cb35e94c3aadeb4278cf6389430e6617d9a6f9ab481b1fe4083094260bcd973` |
| Autograde-Python-Notice-Sources-1.10-R10.49.41.zip | `009387b981f4711674d3419c3c944b0395b8b9d445f22828a22ac9a15ef43454` |
| Autograde-Python-Parent-Versions-1.10-R10.49.41.md | `712cd13cbb6ec2f52737513a5da13901da1710f0c248d7bebe8310414124c283` |

- [수업과 성적 검증](evidence/python-mac-faculty-110/check.json) · 새 ZIP에서 실행한 기본 수업과 분반 수업, Swift 화면 처리, 중복 실행 거절, 정상 종료와 실행기 연결 종료, 임시 폴더 정리, 변조된 복사본 거절을 확인했습니다. 오프라인 시연의 동시 제출 숫자는 이전 R10.49.40의 Ubuntu 결과입니다. 여섯 장면의 40명 수치는 개발용 Mac의 별도 시험입니다.
- [배포 대상과 구성품 검토](evidence/python-mac-faculty-110/delivery.json) · 628개 항목에 고지 원문 349개를 연결했습니다. [추가 확인 목록](evidence/python-mac-faculty-110/missing-1366.png) 중 고지 원문이 없는 11건에는 외부 패키지 네 종류의 배포 위치 10개와 자체 서버 한 건이 포함됩니다. 독립 버전이 불명확한 15개 위치는 [상위 제품 및 출처](evidence/python-mac-faculty-110/parents.md)까지 확인했습니다. 추가 검토 대상 243건과 일부 항목이 겹칩니다.
- [로컬 서명 시험](evidence/python-mac-faculty-110/signing.json) · 개발용 Mac 한 대에서 기존 Docker 채점기로 시험했습니다. [실제 배포 서명과 공증](python-bicycle-signing.md), 고지와 재배포 조건 확인, 다른 Mac의 최초 설치와 학교 현장 시험이 남았습니다. macOS에서 차단하면 보호 설정을 그대로 두고 준비된 장비를 사용하세요.

### 개발자의 재검사

저장소 루트에서 [Mac 시연 앱 검사](python-bicycle-mac.md#개발자-재검사)를 따르세요. 아래 검사는 검토된 1.10 원본에서만 실행합니다. 화면을 띄우지 않고 시작 버튼과 같은 Swift 처리 코드로 로컬 Chrome과 Docker를 실행합니다. 새 결과 폴더를 사용합니다.

```sh
Q="$PWD/.cache/asgi-acceptance/bin/python"
MAC="$(cd ../output/Autograde-Python-Bicycle-Mac-1.10 && pwd -P)"
WORK="$(mktemp -d "$PWD/build/mac-lesson.XXXXXX")"
"$Q" -IB tests/isolated/check_bicycle_launch.py "$WORK/screens" \
  --app "$MAC/Autograde Python.app" --exercise-sections
```
