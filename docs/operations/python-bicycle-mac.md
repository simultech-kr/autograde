# 교수자와 시작하는 Python 수업 · Mac 시연 앱

**처음에는 Mac 1.10에서 ‘수업 흐름 보기’를 열어 수강 확인부터 자동 저장과 코드 비교까지 여섯 장면을 보여 주세요.** 이어서 **빠른 시연 열기**를 선택하면 교수님이 직접 코드 한 줄을 고칠 수 있습니다. Chrome에서 재채점하고 학생별 성적 공개 전후와 20명 동시 제출 기록을 비교합니다. 로그인과 Docker가 필요 없습니다. [시연 순서와 실제 검증 범위](python-mac-faculty-110.md)를 확인하세요.

**다른 분반에 같은 과제를 내는 과정을 보여 주려면 ‘분반 점검 → 분반 수업 시작’을 누르세요.** 점검에서는 과제를 복사해 공개하고 코드 자동 저장, 새로고침 뒤 복원, 60점과 100점의 채점까지 실행합니다. **합성 계정을 사용합니다.** [과제 가져오기와 재제출](python-cross-course-import.md)에서 기존 과제의 일정과 수강생이 복사되지 않는지 확인합니다. 기본 수업과 별도로 열리고 30분 후 종료됩니다.

**공식 제출을 보여 줄 때는 ‘수업 점검 → 수업 시작’을 선택하세요.** 이 Mac에 임시 수업을 열어 [시험·출석 점수와 실습 점수를 한 성적표로 공개](python-semester-gradebook.md)합니다. 같은 수업의 [학생 A 화면](evidence/python-semester-publication/student-a.png)과 [학생 B 화면](evidence/python-semester-publication/student-b.png)을 비교하세요. 실습 점수가 오르면 교수자가 검토하고 다시 반영할 때까지 기존 공개본을 유지합니다.

교수님께 **“31분을 빌렸을 때 왜 0원이 나오는지 확인해 볼까요?”**라고 제안하세요. 학생의 첫 풀이, 피드백, 수정한 한 줄, 두 번의 점수를 한 과제로 보여 줄 수 있습니다. 교수자와 학생 두 명의 모의 계정만 사용합니다.

기본 예제는 30분 무료입니다. [설치 없이 보는 교수자 시연](evidence/python-first-tariff/index.html)은 **25분 무료로 바꾼 과제**를 사용합니다. 같은 문제를 보여 드리려면 아래의 **교수자가 요금 조건을 직접 바꾸는 시연**을 선택하세요. [새 분반을 열고 수강생을 등록하는 절차](python-first-tariff.md)와 [1.5와 기관 평가본의 검사 기록](evidence/python-graded-copies/check.json)도 확인할 수 있습니다.

## 실제 제출을 위한 수업 시작 전

1. 준비한 Mac에서 `Autograde-Python-Bicycle-Mac-1.10` 폴더의 **Autograde Python.app**을 엽니다. 이 폴더의 ZIP은 같은 앱의 내부 시험용 사본입니다. 학생에게 제공하는 자료에는 정답과 채점기가 포함된 앱을 넣지 마세요.
2. **수업 점검**을 누릅니다. Chrome과 Docker Desktop은 응용 프로그램 폴더에 있어야 합니다. Docker Desktop에서 이 Mac의 Linux ARM64 엔진을 실행합니다. Python, Node.js, Nginx와 별도 터미널은 필요하지 않습니다.
3. **채점기 준비 필요**가 표시되면 **채점기 준비 → 채점기 추가**로 동봉한 이미지를 등록하고 다시 점검합니다. 설치 시 containerd 이미지 저장소가 필요합니다. 기존 같은 이름의 이미지가 다른 경우 중단합니다. 설치한 채점기는 유지됩니다.
4. **수업 점검 통과**에서 60점과 100점을 확인합니다. 이때 만든 임시 수업은 이미 정리되었습니다. **수업 시작**을 눌러 빈 수업을 열고 Chrome에서 **교수자**를 선택합니다. 창을 찾기 어렵다면 앱의 **수업 전환 창 보기**를 누릅니다.

[1.10 시작 화면](evidence/python-mac-faculty-110/idle-light.png) · [어두운 화면](evidence/python-mac-faculty-110/idle-dark.png)

이전 1.1 화면 · [첫 화면](evidence/python-bicycle-mac/start.png) · [채점기 준비](evidence/python-bicycle-mac/missing.png) · [점검 통과](evidence/python-bicycle-mac/passed.png) · [수업 중](evidence/python-bicycle-mac/running.png)

위 그림은 실제 SwiftUI 뷰에 각 상태를 지정해 렌더링했습니다. [앱 1.1 검증 기록](evidence/python-bicycle-mac/check.json)에 실제 앱에서 확인한 버튼 동작과 자동 검사 범위를 구분했습니다. [앱 1.2 검사](evidence/python-tariff/check.json)는 새 ZIP과 모의 수업 두 개의 결과입니다.

## 점검이 중단되면

앱은 채점기 등록 시점과 수업을 열기 직전에 [기본 과제의 정답과 오답을 실제로 채점](evidence/python-bicycle-mac/files.png)합니다. 각 5개 항목의 결과와 100점·0점이 모두 일치해야 수업으로 넘어갑니다. 이 검사는 모의 학생의 점수에 영향을 주지 않습니다.

| 표시 | 원인과 다음 단계 |
|---|---|
| MISSING | 이 Mac에 해당 채점기가 없습니다. **채점기 준비 → 채점기 추가**가 끝난 뒤 **수업 점검**을 누릅니다. |
| [WORKSPACE](evidence/python-bicycle-mac/workspace.png) | 채점기가 답안 폴더를 읽을 수 없습니다. 채점기를 지우지 말고 전산 담당자와 Docker의 임시 폴더 접근 정책을 확인합니다. 복구되면 **다시 점검**을 누릅니다. 수업 중에는 **학생용 코드 연습**으로 전환할 수 있습니다. |
| BUSY | 같은 앱에서 이미 수업이나 점검이 진행 중입니다. 기존 수업으로 돌아가거나 점검이 끝난 뒤 다시 시도합니다. |
| REMOTE / DOCKER | Docker Desktop이 실행 중이며 현재 연결이 이 Mac에 있는지 확인합니다. |
| VERIFY | 앱 내용이 바뀌었거나 누락됐습니다. 검증한 원본 ZIP을 새 폴더에 풀어 사용합니다. |

전산 담당자는 허용 범위를 확인한 뒤 관리 정책에 맞춰 처리합니다. 홈 전체를 공유하거나 macOS의 보호 설정을 해제하지 않습니다. 접근 제한이 유지되는 환경에서는 오프라인 실습을 이용합니다.

## 시연 순서

| 역할 | 조작 | 함께 확인할 내용 |
|---|---|---|
| 교수자 | 새 과제 등록에서 자전거 대여료 예제를 만들고 검증한 뒤 브라우저 연습과 웹 공식 제출을 켜고 공개합니다. | 과제 ZIP을 직접 만들지 않아도 문제·배점·테스트를 검토할 수 있습니다. |
| 학생 A | 전환 창에서 60점 예시를 복사합니다. 실습 편집기에 넣고 서버에 임시 저장한 뒤 A 창만 닫습니다. | 코드 저장만으로는 제출되지 않습니다. |
| 학생 B | 같은 실습을 엽니다. | A의 임시본이 보이지 않습니다. B는 제출하지 않습니다. |
| 학생 A | A를 다시 열어 서버 임시본을 불러옵니다. 공개 예제를 실행하고 첫 풀이를 제출합니다. | 공개 예제 2/3, 공식 점수 60/100입니다. 31분은 무료 30분에서 1분이 지났으므로 500원입니다. |
| 학생 A | `extra_minutes // 10`을 `(extra_minutes + 9) // 10`으로 고친 뒤 다시 실행하고 제출합니다. | 공개 예제 3/3과 공식 점수 100/100을 확인합니다. |
| 교수자 | 제출·미제출 명단에서 A의 두 제출을 비교합니다. | 이번 100점, 이전 최고 60점, 누적 2회와 B의 미제출을 확인합니다. |
| 교수자 | [모의 시험·출석 성적표](python-semester-gradebook.md)를 먼저 공개한 뒤 분반 전체 정산에서 **성적표에 반영**을 누릅니다. | 초안에서 시험·출석과 실습 점수를 비교하고 교수자 메모가 비공개인지 확인합니다. |
| 학생 A와 B | 교수자가 미리보기 후 공개하면 각 창에서 **내 점수 → 시험·출석 성적**을 엽니다. | A의 실습 합계는 100점이고 B의 중간고사는 0점, 실습 합계는 미입력입니다. |

[화면별 진행 방법](python-bicycle-portal.md)과 [교수자 관찰표](../testing/python-instructor-evaluation.md)를 함께 사용하세요. 이미 열어 둔 학생 창에 과제가 없다면 새로고침합니다.

## 교수자가 요금 조건을 직접 바꾸는 시연

기본 시연과 별개로 빈 수업에서 시작합니다. 준비된 예제를 외우지 않아도 진행할 수 있도록 교수자에게 **“무료 시간이 25분이면 26분과 55분에 각각 얼마를 청구할까요?”**라고 물어보세요.

이 Mac에서 바로 시연하려면 `Autograde-Python-Tariff-25/index.html`을 여세요. **학생 실습 열기**는 로그인 없이 연습할 수 있는 별도 탭을 엽니다. 이 탭은 서버로 코드를 전송하지 않습니다. 점수 이력을 보여 줄 때는 시연 앱에서 공개한 과제의 학생 A 창을 사용하세요. 첫 풀이와 수정 예시는 안내 하단의 **교수자만 보기**에 있습니다.

1. **교수자 → 새 과제 등록 → 자전거 요금 조건 바꾸기**를 엽니다. 무료 시간 25, 추가 단위 15, 단위 요금 700, 최대 요금 4200을 입력합니다. 최대 요금은 단위 요금의 4~12배까지 정할 수 있습니다. 25분은 0원, 55분은 1,400원, 26분은 700원으로 표시됩니다.
2. **이 조건으로 초안 만들기**를 누릅니다. 응답이 오지 않으면 같은 화면에서 **저장 상태 다시 확인 → 저장된 초안 새 탭에서 열기**를 누릅니다. 입력을 전송한 후 바꾼 값은 처음 저장한 초안에 반영되지 않습니다.
3. 화면 공유를 멈추고 초안의 채점 영역에서 정답·오답 코드를 확인합니다. 생성 후에는 일반 편집 가능한 과제입니다. 조건 자체를 다시 바꾸려면 새 초안을 만드세요. 본문만 편집해도 코드나 테스트가 다시 생성되지는 않습니다.
4. 검증 후 **학생용 미리보기**에서 입력·출력과 시작 코드를 확인합니다. **브라우저 + IDE**를 선택하고 연습과 웹 공식 제출을 모두 허용합니다. 기본 시연의 30분용 파일을 여기에 사용하지 마세요.
5. 학생 A가 새 오답으로 공개 연습 2개를 통과하고 공식 제출하면 60점입니다. `1 // 15`의 결과가 왜 0인지 설명한 뒤 `extra_minutes // 15`를 `(extra_minutes + 14) // 15`로 고칩니다. 공개 연습 3개를 모두 통과하고 재제출한 뒤 교수자 명단에서 100점과 이전 최고 60점, 학생 B의 미제출을 확인합니다.

[요금 설정 화면](evidence/python-tariff/tariff-1280.png) · [좁은 화면](evidence/python-tariff/tariff-375.png) · [제출 결과](evidence/python-tariff/scores.png) · [실행 기록](evidence/python-tariff/check.json)

### 다음 수업에 보관할 파일

수업 종료 전에 **수업 자료 → 받은 파일 → 교수자**에서 필요한 파일만 별도 폴더에 복사합니다. 종료하면 임시 폴더는 정리됩니다. 새 실습 파일은 시작 코드가 준비된 후에 입력과 실행이 가능합니다. 이전에 배포한 HTML은 학생용 ZIP을 새로 받아 교체하세요.

| 용도 | 과제 상세 화면에서 선택할 항목 | 포함 내용 |
|---|---|---|
| 브라우저에서 혼자 연습 | 학생용 연습 ZIP 받기 | 압축을 풀고 HTML을 열면 공개 예제 세 개를 실행합니다. 공식 제출과 별개입니다. |
| IDE에서 시작 | 등록 파일·제출물 다운로드 → 학생 배포본 ZIP 받기 | `README.md`와 `main.py` |
| 교수자만 보관 | 등록 파일·제출물 다운로드 → 등록 자료 전체 | 정답·오답·비공개 테스트가 들어 있습니다. 학생에게 제공하지 마세요. |

다른 수업에서는 **새 과제 등록 → 이전 과제 가져오기**를 열고 등록 자료 전체 ZIP을 선택합니다. **저장 전 확인**에서 제목과 점수를 확인하고 새 마감을 정한 뒤 **비공개 초안으로 가져오기**를 누릅니다. 검증과 공개는 다시 진행합니다. 기존 학생 및 제출 기록은 가져오지 않습니다.

## Docker가 없는 자리

- **수업 흐름 보기**는 계정이 필요 없는 교수자용 화면 기록입니다. 방향키로 넘기고 그림을 눌러 확대합니다. 화면 기록의 기본 문제와 분반 수업은 30분 무료, 아래 빠른 시연은 25분 무료입니다.

- **빠른 시연 열기**는 교수자 전용입니다. [26분 예시](python-teaching-demo.md)에서 오답 안내와 수정 후 점수를 확인할 수 있습니다. 실습 점수는 모의 성적표에 전송되지 않습니다.
- **수업 화면 10단계**에서 출제부터 코드 비교까지 실제 포털 캡처를 확대해 볼 수 있습니다. 다른 기기에는 준비된 `Autograde-Python-Portal-Tour.html`로도 설명할 수 있습니다.
- **학생용 코드 연습**은 학생용 시작 코드를 엽니다. 아래 함수만 채워 실행하고, 31분 예제에서 잘못된 결과를 고쳐 보세요. 40분과 41분도 직접 입력해 경계값을 확인합니다. 공개 예제 결과만 나오며 공식 제출이나 성적 저장은 하지 않습니다.

```python
def rental_fee(minutes):
    extra_minutes = max(0, minutes - 30)
    blocks = extra_minutes // 10
    return min(blocks * 500, 3000)
```

## 종료와 보관

앱에서 **수업 종료 → 종료 및 정리**를 누릅니다. **계속 수업하기**는 취소 동작입니다. 전환 창을 닫거나 45분이 지나도 수업은 끝납니다. 모의 수업의 임시 DB, 임시 인증서와 실습 파일은 종료 시 정리합니다. 빠른 시연과 학생용 코드 연습은 일반 Chrome 탭에서 열립니다. 탭을 직접 닫고 받은 파일과 클립보드도 정리하세요. 강제 종료나 정전 후에는 정리를 보장하지 않습니다. 실명·실제 학번·운영 자료는 사용하지 마세요.

## 적용 범위와 남은 확인

- Apple Silicon과 macOS 15 이상을 대상으로 만듭니다. 현재 시험 기기는 macOS 27.2.1 한 대입니다. 최소 지원 버전, 별도 학교 장비, 이미지가 없는 Mac에서 첫 설치와 실제 교수자 관찰은 미확인입니다.
- 이 Mac의 Docker Desktop에서는 기존 검증 이미지를 재사용했습니다. 같은 Mac의 빈 Ubuntu ARM64 가상 머신 두 대에서 동봉한 이미지를 처음 등록하고 파일 공유 차단·복구를 확인했습니다. 이 수업은 로컬 HTTPS 포털과 SQLite를 쓰며 운영 서버의 데이터와 연결하지 않습니다.
- 내부 시험용 임시 서명을 사용합니다. 외부 제공 전 배포 서명과 공증, 구성품 재배포 조건 검토 및 현장 검증이 필요합니다. macOS가 실행을 막으면 보안 설정을 바꾸지 말고 전산 담당자에게 문의하세요.

## 개발자 재검사

이 저장소의 루트에서 실행합니다. 빌드 장비에는 Apple 개발 도구, Python 3.12 빌드 환경, 고정한 uv·Playwright, `.cache/python-institution-build`, `.cache/mac-trial-native-15`, `.cache/node-v26.13.0-darwin-arm64`와 R10.49.19 표준 Mac 오프라인 패키지, 아래 네 원본이 필요합니다. 새 출력 폴더만 허용합니다. 이 과정은 교수자의 시연 절차에 포함되지 않습니다.

```sh
set -eu
OUT=$(cd ../output && pwd -P)
Q="$PWD/.cache/asgi-acceptance/bin/python"
DEST="$OUT/Autograde-Python-Bicycle-Mac-NEW"
LAB="$OUT/Autograde-Python-Class-Mac-Ready/.live/Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip"
STUDENT="$OUT/Autograde-Student-Bicycle-6eaa5c454d.zip"
if [ ! -f "$STUDENT" ]; then
  "$Q" -IB scripts/python_bicycle_handout.py --course --template "$LAB" --output "$STUDENT"
fi
"$Q" -IB scripts/build_bicycle_mac.py \
  --output "$DEST" \
  --lab "$LAB" \
  --student "$STUDENT" \
  --grader "$OUT/python-institution-1049-1/mac/Autograde-Python-Grader-linux-arm64.pyz" \
  --faculty "$OUT/Autograde-Python-Faculty-R10.49.40/Autograde-Python-Teaching-Demo.zip"
(cd "$DEST" && shasum -a 256 -c SHA256SUMS)
APP="$DEST/Autograde Python.app"
"$APP/Contents/MacOS/AutogradePython" --verify
HASH=$("$Q" -IB -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$DEST/CHECK.json")
"$Q" -IB tests/isolated/check_bicycle_mac_app.py "$DEST/Autograde-Python-Mac-Preview.zip" "$HASH"
"$Q" -IB tests/isolated/check_bicycle_mac_sections.py "$DEST/Autograde-Python-Mac-Preview.zip" "$HASH"
"$Q" -IB tests/isolated/check_bicycle_mac_offline.py "$APP/Contents/Resources"
env -i HOME="$HOME" TMPDIR="$TMPDIR" PATH=/usr/bin:/bin:/usr/sbin:/sbin LANG=en_US.UTF-8 \
  "$APP/Contents/Resources/Engine/Python/bin/python3" -IBS \
  tests/isolated/check_bicycle_mac_tariff.py "$DEST-tariff"
```

빌드 중 복사본을 다른 경로에서 풀고 실제 채점과 파일 대조를 진행합니다. 반복 점검은 앱의 **수업 점검** 또는 실행 파일의 `--check`로 시작합니다. 종료 검사는 같은 사용자 임시 폴더에서 이번 실행 중 새로 생긴 수업·브라우저 폴더를 확인하므로 다른 시연이나 Playwright 시험과 동시에 실행하지 마세요. 검증값은 신뢰하는 빌드의 변경 내역을 확인하는 데 사용합니다.

두 모의 수업이 모두 통과하면 `$DEST-tariff/presentation/index.html`에서 안내와 검증한 파일을 열 수 있습니다. 교수자용 답안과 학생 배포 파일을 분리하며, 최상위 폴더는 교수자 전용입니다. 학생용은 `presentation/student`만 사용하세요.

### 기관 신규 설치 평가본과 비교

Mac 1.10과 같은 R10.49.41 서버 소스에서 실행합니다. 오프라인 빠른 시연의 20명 동시 제출 기록에는 이전에 측정한 R10.49.40 자료를 사용합니다.

별도 새 출력 경로와 검토한 서버 의존성 휠 폴더를 지정합니다. `--wheelhouse`를 생략하면 두 판의 오프라인 설치 점검을 건너뜁니다. 코드를 대조하는 마지막 명령은 Mac 앱의 서버 패키지 전체와 웹 소스, 주요 빌드 설정, 실습 파일을 각각 비교합니다.

```sh
SERVER="$OUT/Autograde-Python-Institution-R10.49.41-NEW"
"$Q" -IB scripts/build_bicycle_institution.py --version R10.49.41 --lab "$LAB" --output "$SERVER" \
  --wheelhouse "$PWD/build/python-professor-check/teach61/transfer/airgap/google/wheels"
(cd "$SERVER" && shasum -a 256 -c SHA256SUMS)
"$Q" -IB tests/isolated/check_bicycle_pair.py "$APP" "$SERVER"
```

### 빈 채점 엔진에서 복구 시험하기

전산 담당자의 시험 장비에서만 진행합니다. [가상 머신 준비 스크립트](../../tests/isolated/bicycle_vm/prepare.sh)는 Apple Silicon과 Apple 개발 도구, 기존 로컬 ARM64 Docker 엔진, 지정한 Ubuntu 24.04 ARM64 이미지가 필요합니다. 기본 엔진에서 이미지와 컨테이너를 일괄 정리하지 않습니다. 임시 빌드 컨테이너가 Ubuntu 패키지를 설치할 때 인터넷을 사용합니다. 부팅한 시험용 VM은 네트워크 어댑터 없이 동작하고 해당 시험 폴더의 `shared` 하나만 읽기 전용으로 공유합니다. 게스트의 가상 디스크는 4 GiB, 메모리는 5 GiB입니다.

첫 번째 터미널에서 저장소 루트를 기준으로 실행합니다. 일반 설치와 접근 차단 시험에는 각각 새 VM을 사용합니다. 출력된 임시 경로를 확인하고 `READY LOCAL VM`이 표시되면 두 번째 터미널을 사용합니다.

```sh
sandbox=$(/bin/bash tests/isolated/bicycle_vm/prepare.sh) &&
  (cd "$sandbox/vm" && ./boot)
```

두 번째 터미널에서 시험 환경의 실제 경로를 지정합니다. 아래 SHA-256은 검증한 앱 1.1 ZIP에만 해당합니다. 동일한 소스로 다시 빌드하면 ZIP과 임시 서명이 달라지므로 해당 빌드에서 독립적으로 기록한 검증값을 사용합니다.

```sh
sandbox=/private/tmp/ag74.XXXXXX
archive=../output/Autograde-Python-Bicycle-Mac-1.1/Autograde-Python-Mac-Preview.zip
hash=16e8e6582c55edf7864862e29e9901ee56266ed091c91ac13ca1b393b890bd79
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_bicycle_mac_first_install.py \
    "$archive" "$hash" "$sandbox"
```

- **접근 차단 후 복구**는 등록 중 임시 폴더를 차단합니다. 이미지가 한 개 등록된 뒤에도 준비 완료와 수업 시작이 거절되어야 합니다. 접근이 허용된 폴더로 바꾸면 재설치 없이 출제부터 재제출까지 통과해야 합니다.
- **최초 등록 성공**은 다른 빈 VM을 새로 준비하고 마지막 명령에 `--shared-first`를 추가합니다. 첫 등록이 성공한 뒤 접근을 잃은 상황에서 시작을 거부하고 다시 허용하면 복구하는지 확인합니다.
- 두 시험 모두 재등록 후 이미지가 하나이고 컨테이너가 0개인지 확인합니다. 별도 홈과 전용 Docker 연결을 사용하기 위해 앱에 내장한 Python과 실행 제어기를 직접 호출합니다. 실제 Docker Desktop 설치 버튼은 별도 Mac에서 확인합니다.
- 검사 종료 후 첫 터미널에서 Control+C로 이 시험용 VM을 종료합니다. 해당 경로에 `docker.sock`이 없고 두 임시 폴더가 비었는지 확인한 뒤 이 시험에서 만든 폴더만 정리합니다. 시험 환경에는 앱 사본과 가상 디스크가 들어 있습니다.
