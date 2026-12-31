# Python 수업 시연 자료 전달과 실습 안내

## R10.23 자료실과 재제출

[자료실](../operations/python-term-delivery.md)에서 시작한다. 2026년 12월 16일 합성 수업에서 다음 과정을 확인했다.

- 오프라인 Chrome에서 320·390·768·1366px, 키보드 탐색과 밝은 테마·어두운 테마를 점검했다. 실습 02를 새 탭으로 열고 예시 오답을 직접 수정했다. 학생용 ZIP 10개를 받은 뒤 수정된 코드, 현재 100점과 이전 최고점 60점을 다시 확인했다. 외부 HTTP 요청은 0건이었다.
- 학생용 ZIP 10개를 각각 풀어 공개 예제 두 개만 들어 있는지 대조했다. Chrome에서 1280·390px로 실행해 시작 코드 0/2, 예제 풀이 2/2, 초기화와 공식 제출 안내를 확인했다. 공개 예제 두 개를 통과한 뒤에도 비공개 채점에서 틀릴 수 있다.
- 자료실의 파일 17개에 대해 검증 목록을 대조했다. 임시 서명 검증에서 수신 대상과 서명 용도가 다른 경우를 거절했다. 발행자 서명은 별도다.
- 비공개 일괄 검증 중 두 회차 중 한 건이 실패한 상태에서 실패한 회차만 다시 검증했다. 스크립트가 꺼진 화면과 모바일, 어두운 화면을 포함했다. 검증 후 자동 공개되지 않았다.
- Apple Silicon Mac 앱에서 10회 복원 후 전체를 검증하고 종합 실습만 공개했다. 브라우저 제출은 80 → 100점, 내장 IDE 제출은 80 → 100 → 80점이었다. 최근 제출과 최고점 기준을 바꿔 성적표와 ZIP에서 각각 세 번째와 두 번째 코드가 나오는지 확인했다. 중단된 좌석과 다음 사용자의 정상 종료 후에도 관리 폴더가 비었는지 확인했다.

[기관 서버 인수 시험](python-institution-install.md#r1023-수령-시작과-설치-전환)과 [교수자 관찰표](python-instructor-evaluation.md#r1023-수업-진행-확인)를 함께 사용한다.

## 이전 시연 기록

**R10.22 시연 후보**는 [교수자용 3분 안내](../operations/python-semester.md#교수자-첫-시연)로 시작한다. [Mac 앱](../operations/instructor-mac.md)에서 직접 실습을 검증하고 모의 학생으로 제출한다. 기관 담당자가 확인할 내용은 [설치와 전환 시험](python-institution-install.md#r1022-기본-실습과-설치-점검)에 있다.

## 교수자에게 전달할 파일

### R10.22 기본 실습과 좌석 교대

2026년 12월 16일 [검증값을 확인한 Apple Silicon용 앱](../operations/python-delivery-signatures.md#r1022-학기-실습-일괄-검증)의 수업 프로세스와 포함된 IDE를 합성 계정으로 실행했다. 임시 홈을 사용했다. 네트워크가 끊긴 강의실, Finder 최초 실행 승인, 실제 교수자의 수업 운영은 별도 확인 사항이다.

| 시연 장면 | 합격 결과 |
| --- | --- |
| 오프라인 교수자 ZIP | Chrome 159에서 인터넷 연결 없이 320·390·1366px, 어두운 테마, 펼친 안내와 학생 ZIP을 확인했다. 반복문 실습 60 → 100점과 일괄 검증 직후 비공개 상태, 회차별 공개 후 상태를 확인했다. |
| 주간 일정과 휴강 | 02·05·10회를 골라 05회부터 일주일 미루고 마감 25분 연장 후 다시 열어 대조했다. |
| 수업 보관함 | 비공개 10개를 복원하고 함께 검증했다. 자동 공개는 0개였다. 종합 실습만 열어 브라우저에서 잘못 가져온 파일을 취소한 뒤 80점에서 100점으로 고쳤다. |
| IDE와 학기 정산 | 내장 IDE 0.5.38에서 수령하고 80 → 100 → 80점으로 재제출했다. 이전 최고점은 없음 → 80 → 100점이었다. 최신 기준 3차와 최고점 기준 2차 제출 원본을 각각 CSV·ZIP과 대조했다. |
| 예외 종료와 교대 | 시험용 프로세스를 중단해 경고와 정리를 확인했다. 새 임시 좌석에서 다시 시작하고 학생이 실습을 끝낸 뒤 작업 공간이 비워졌다. |

[개발자 재현 절차](../operations/python-semester.md#개발자-재현-절차)에서 일정과 일괄 검증을 실행한다. `delivery`는 학생 실습 파일을 담은 R10.20 검토본, `IDE_APP`은 준비된 0.5.38 IDE다. 다음 명령은 이 앱의 복사본과 전용 실습 좌석을 쓴다.

```sh
python3.12 -IB tests/isolated/check_mac_semester_ide.py "$APP" "$delivery/student/Autograde-Python-10-summary.zip" --report "$out/live.json" --screens "$out/ide"
python3.12 -IB tests/isolated/check_mac_instructor_sessions.py "$APP" --seat-interruption --prepared-ide "$IDE_APP" --report "$out/seat.json"
```

오프라인 교사용 ZIP은 사전 검토한 합성 화면만 받는다. `out/installed`는 설치 시험의 일정·검증 완료·공개 후 화면, `out/ide`는 세 번째 채점 결과 화면을 담은 원본 폴더다. 다른 시험에서 얻은 화면은 날짜와 글꼴이 달라 검증에 실패할 수 있다. 실제 수강생이 보이는 이미지를 포함하지 않는다.

```sh
python3.12 -ISB scripts/build_semester_briefing.py --semester --delivery "$delivery" --server "$out/installed" --ide "$out/ide" --output "$out/briefing"
python3.12 -IB tests/isolated/check_semester_briefing.py --semester "$out/briefing/Autograde-Python-Professor-R10.22.zip" --screens "$out/intro"
```

### R10.21 일정과 정산 시연

2026년 12월 16일 Apple Silicon Mac의 임시 수업과 합성 계정으로 시험했다. 실제 사용자의 IDE 설정과 로그인 정보는 사용하지 않았다.

| 단계 | 확인 결과 |
| --- | --- |
| 교수자 전용 ZIP | Chrome 오프라인 상태에서 1366·390·320px로 열고 02회 60점 → 100점, 직전 대비 +40점과 학생 ZIP 해시를 확인했다. |
| 주간 일정 | JavaScript를 켠 경우와 끈 경우 모두 10회 저장, 입력 오류 복구, 날짜 대조를 확인했다. Mac 앱에서 02·05·10회를 골라 05회부터 한 주 미루고 마감을 25분 조정한 뒤 다시 시작했다. 세 개 모두 새 비공개 초안으로 일정까지 복원됐다. |
| 일정 없는 수업 | 실습 10개 저장·복원과 중복 방지, 잘못 선택한 파일 취소, 10회 브라우저 제출 80 → 100점, 정산 파일 대조가 통과했다. |
| IDE 0.5.38 | 앱에 포함된 IDE를 빈 좌석에 준비해 실습 10을 세 번 제출했다. 점수는 80 → 100 → 80, 이전 최고점은 없음 → 80 → 100이었다. 전체 다운로드의 최신 기준 3차와 최고점 기준 2차가 해당 점수와 원본에 일치했다. 개인별 원본 세 개도 일치했다. |
| 좌석 교대 | 시험용 자식 프로세스만 중단한 뒤 교수자 경고, 정리, 새 세션, 학생의 실습 종료와 최종 정리를 확인했다. 자동 검색과 수동 신뢰 목록은 시연 좌석에서 꺼져 있거나 비어 있었다. |

[개발자 재현 절차](../operations/python-semester.md#개발자-재현-절차)에서 만든 `APP`과 `out`, R10.20 검토본의 `delivery`를 사용한다. `out/installed`에는 기관 설치 시험에서 수집한 합성 수업의 원본 화면을 둔다. 화면을 새로 수집하면 날짜와 글꼴에 따라 픽셀과 해시가 달라질 수 있다. 준비한 IDE는 `IDE_APP`으로 지정한다.

```sh
python3.12 -IB tests/isolated/check_mac_semester_ide.py "$APP" "$delivery/student/Autograde-Python-10-summary.zip" --report "$out/live.json" --screens "$out/ide"
python3.12 -IB tests/isolated/check_mac_instructor_sessions.py "$APP" --seat-interruption --prepared-ide "$IDE_APP" --report "$out/seat.json"
python3.12 -IB scripts/build_semester_briefing.py --delivery "$delivery" --server "$out/installed" --ide "$out/ide" --output "$out/briefing"
python3.12 -IB tests/isolated/check_semester_briefing.py "$out/briefing/Autograde-Python-Professor-R10.21.zip" --screens "$out/intro"
```

R10.21 시연 ZIP의 제작기는 당시 검토한 원본 5개만 허용한다. 새 이미지의 검증값은 합성 자료 여부와 화면의 개인 정보 포함 여부를 확인한 뒤 별도 버전으로 관리한다. Mac 교수자 앱의 기본 빌드는 R10.22다. R10.18~21 재조립에는 원래 앱의 `Contents/Resources/Library.py`를 `--legacy-library`로 지정하고 버전을 `--release`로 선택한다.

**R10.20 시연 순서** · [교수자 전용 ZIP](../operations/python-semester.md#교수자-전용-시연-zip)을 풀고 `시연-시작.html`을 연다. 02회 반복문을 선택하고 **교수자 실습 열기**를 누른다. 실패 사례를 열어 수신이 끊겼을 때 누적 길이를 초기화해야 하는 이유를 설명한다. 실제 접수와 정산은 [Mac 앱](../operations/instructor-mac.md)에서 진행한다. [기관용 검토 자료](../operations/python-delivery-review.md#r1020-학기-실습-기관-검토)는 별도로 보관한다.

### R10.20 로컬 수업과 좌석 복구

수업마다 임시 홈과 모의 학생을 새로 만든다. 실제 개인 IDE 창, 학생 계정 및 수강생 DB를 사용하지 않는다. 첫 시험과 재시작 시험에 쓰는 학습공간은 서로 다르다. 재시작 시험에서만 생성한 자식 프로세스의 소유권과 세션 표식을 확인한 뒤 학생 창을 강제로 중단한다. 시험용 브라우저 연결은 새 자식에만 열며 배포용 실행기에는 추가하지 않는다.

아래는 저장소 루트에서 실행한다. `APP`에는 원본 ZIP을 별도 위치에 푼 교수자 앱의 절대 경로를, `INPUT`에는 검토할 원본 14개와 검증 도구를 준비한 폴더를 지정한다. 실습 중인 좌석이 없는 시험용 Apple Silicon Mac에서 실행한다. Python 3.12와 Playwright, Chrome, Git, Swift 컴파일러와 로컬 Docker Desktop 엔진이 필요하다.

```sh
set -eu
umask 077
QA=$(mktemp -d "$PWD/build/rehearsal-XXXXXXXX")
export PYTHONPATH="$PWD/src"
bash tests/isolated/check_mac_instructor_modes.sh --live
python3.12 -IB tests/isolated/check_mac_semester_cancel.py "$APP" "$QA"
python3.12 -IB tests/isolated/check_mac_instructor_sessions.py "$APP" --seat --report "$QA/seat.json"
python3.12 -IB tests/isolated/check_mac_instructor_sessions.py "$APP" --seat-interruption --report "$QA/seat-interruption.json"
python3.12 -B tests/isolated/check_mac_semester_batch.py "$APP" --report "$QA/batch.json"
python3.12 -IB tests/isolated/check_mac_semester_ide.py "$APP" "$INPUT/semester/student/Autograde-Python-10-summary.zip" --report "$QA/live.json"
```

오프라인 재실행 결과는 [학기 실습 빌드 절차](../operations/python-semester.md#개발자-재현-절차)의 세 검사에서 각각 `teacher.json`, `student.json`, `faculty.json`으로 표준 출력을 저장한다. `python3.12 -IB tests/isolated/record_mac_semester.py "$INPUT" "$QA"`로 점검 결과와 원본 배포 목록을 대조한다. 시험 결과를 새로 수집했다고 기존 기관 검토본의 해시를 대체하지 않는다.

### R10.20 시험 결과와 전달본 재현

| 대상 | 2026년 12월 16일 확인한 결과 |
| --- | --- |
| 교수자 시연 화면 | 10개 실습을 골라 새 탭의 제목·예시 코드·회차를 대조했다. 반복문을 60점에서 100점으로 고쳤다. 학생 ZIP 10개, 다른 회차와 교수자 파일, 변경된 바이트를 구분했다. |
| Mac 앱 | 새 홈에서 설치 취소를 시험했다. 학생 IDE를 처음 설치하고 다음 수업에서 검증한 사본을 재사용했다. 과제 10개를 비공개 초안으로 만들고 다시 불러왔다. |
| 학생 IDE | 로컬 수업 주소를 확인한 뒤 종합 실습을 정식 경로로 3회 제출했다. 점수 80 → 100 → 80, 이전 최고점 없음 → 80 → 100이었다. 최고점 기준 2차 100점과 최신 기준 3차 80점의 CSV, 일괄 ZIP과 해당 소스가 일치했다. 개인 원본 세 건도 확인했다. |
| 재시작 | 별도 임시 홈에 검증한 IDE를 복제했다. 강제 종료 → 교수자 중단 안내 → 새 세션 → 학생 창의 종료 버튼 → 교수자 정리 완료를 확인했다. 두 종료 모두 임시 작업 폴더가 비었다. 시험용 두 프로세스만 메모리 저장소와 모의 키체인을 사용했다. 실제 기관의 계정별 키체인 상태나 전원 장애는 이 시험 범위에 들지 않는다. |
| 전달본 | 별도 경로에 재조립한 18개가 바이트 단위로 일치했다. 임시 시험 키와 Chrome, 명령행에서 유효한 15개를 확인하고 잘못된 역할 6건과 변조 1건을 거부했다. |
| 기관 화면 | 697개 파일과 링크 1,745개, 인수 점검 6개와 A4 한 페이지 인쇄를 확인했다. 교수자 시작 화면과 기관 화면을 Chrome 159에서 각각 1366·320px 밝은 화면, 390px 어두운 화면으로 시험했다. 예상 밖의 외부 요청은 없었다. |

재시작 시험을 검증한 IDE 사본으로 반복하려면 `--seat-interruption` 명령에 `--prepared-ide "$IDE_APP"`을 붙인다. `IDE_APP`은 R10.20의 내장 IDE ZIP에서 꺼낸 `Autograde IDE.app`의 절대 경로다. 새 좌석에 설치하는 `--seat` 시험은 별도로 진행한다.

다음은 **보관한 R10.20 원본과 시험 기록**으로 새 경로에 동일한 시연 파일을 만드는 절차다. 의존성 고지 대조용 이전 버전 자료도 필요하다. 원본만 있거나 Git 소스만 있는 환경에서는 기관 검토본을 다시 만들 수 없다. [검증값](../operations/python-delivery-signatures.md#r1020-전달-파일-대조)을 별도로 대조한다.

```sh
set -eu
umask 077
base="$PWD/build/python-class-demo"
trial="$base/semester-institution-r1020"
# 중복 작업 사본을 정리한 장비에서는 보관 ZIP에서 해당 판만 복원합니다.
if [ -f "$base/.retired-trial-R10.20.json" ]; then
  python3.12 -ISB scripts/maintenance/semester_staging.py R10.20 --restore
fi
records="$base/python-handoff-038/checks"
dest=$(mktemp -d "$base/rebuild-XXXXXXXX")
name="Autograde-Class-Mac-Review-R10.20"
python3.12 -IB scripts/build_semester_review.py --release R10.20 \
  --source "$trial/verified-input" \
  --class-review "$base/teaching-r1012/delivery/R10.12/institution/Autograde-Python-Class-Review-R10.12.zip" \
  --ide-catalog "$base/ide-review-094/verified/Autograde-IDE-0.5.34-Review.zip" \
  --results "$records/results.json" --batch "$records/batch.json" --live "$records/live.json" \
  --out "$dest/delivery"
python3.12 -ISB scripts/check_semester_handoff.py "$dest/delivery" --release R10.20
python3.12 -ISB scripts/build_semester_presenter.py "$dest/delivery" --release R10.20
python3.12 -ISB scripts/build_semester_presenter.py "$dest/delivery" --release R10.20 --portable
python3.12 -IB tests/isolated/check_semester_presenter.py "$dest/시연-시작.html" --release R10.20 \
  --sha256 0a9b7f4be91eca0c796eae8dd102ef0fb88b2f6a5f5e3cdc22a413837dad65b6 \
  --portable "$dest/Autograde-Python-Faculty-Only-R10.20.zip" --screens "$dest/presenter"
ditto -x -k "$dest/delivery/institution/$name.zip" "$dest"
python3.12 -IB tests/isolated/check_semester_review.py "$dest/$name/REVIEW.html" \
  --sha256 714af66447fcefcb196076e18dd1aec1c1e2f823689fb125425523e4e44b3e7d \
  --report "$dest/browser.json" --screens "$dest/screens"
python3.12 -IB tests/isolated/check_mac_handoff.py "$dest/delivery" --release R10.20
```

**R10.19 시연용** · [교수자 전용 ZIP](../operations/python-semester.md#교수자-전용-시연-zip)을 풀고 `시연-시작.html`을 연다. 기본 반복문 문제에서 예시 오답과 수정 과정을 보여 준다. 학생에게는 해당 회차의 학생 ZIP만 전달한다. 전산 담당자는 [기관 검토 화면](../operations/python-delivery-review.md#r1019-학기-실습-기관-검토)에서 수령자별 파일을 대조한다.

### R10.19 실습 파일 혼동과 성적 정산

[점수가 내려간 재제출 시연](../operations/python-semester.md#점수가-내려간-재제출-시연)에 사용하는 Apple Silicon Mac용 내부 시험판이다. Python 실습 10회의 학생 파일은 R10.18과 같다. 교수자 앱에는 개인용 서버, 채점 이미지와 IDE가 함께 들어 있다. 새 VSIX는 일반 VS Code를 따로 확인할 때만 필요하다.

**2026년 12월 16일 자동 시험 결과**

| 단계 | 확인한 결과 |
| --- | --- |
| 준비 | IDE 내장 확장 0.5.37과 별도 VSIX의 JavaScript 78개 일치. Mac 앱 무결성, 내장 Node와 Python 실행 점검 3개 통과 |
| 교수자 | 10회 과제를 비공개 초안으로 등록하고 10회차 한 개 검증·공개. 브라우저 모드에서는 수업을 종료하고 다른 기본 주제로 10개 초안 복원까지 확인 |
| 파일 혼동 | IDE 및 브라우저에서 10회차에 6회차 답안을 가져와 두 함수명 확인. 취소하면 기존 코드 유지. 맞는 파일을 선택하면 잘못된 경고 없이 적용 |
| 학생 | 학생용 ZIP에서 오프라인으로 두 답안을 실행해 각각 공개 예제 2개 통과. 두 파일을 다른 이름으로 저장하고 새 학습 공간에서 수령 코드 입력, 시작 코드 및 Python 편집기 열림, 파일 비교 후 저장, 내장 Python 예제 실행 |
| 제출 | IDE에서 공식 제출 80 → 100 → 80점. 이전 최고는 기록 없음 → 80 → 100점. 잘못된 동점 정렬에 대한 수정 힌트와 교수자 화면의 접수번호·점수 자동 갱신 확인 |
| 정산 | 최신 제출은 3차 80점, 공개 최고점은 2차 100점. 두 기준의 CSV와 ZIP 안 성적표, 실제 제출 코드와 접수번호가 일치. 교수자 화면에서 개별 제출 원본 3개 대조 |
| 종료 | IDE 종료 후 세션 폴더와 프로필 삭제. 외부에 저장한 연습 파일은 그대로 유지. 수업 종료 후 시험용 홈 삭제 |

같은 IDE 과정을 R10.18에서도 별도로 확인했다. 해당 버전은 다른 실습 파일 경고 시험에서 제외했다. 이 결과는 로컬 모의 수업에서 얻었다. 앱의 실제 수업 프로세스와 내장 IDE를 사용하고 전용 시험 어댑터가 임시 좌석과 창 조작을 담당한다. Finder에서의 최초 설치, 학교 네트워크의 여러 PC와 실제 수강생이 참여한 결과는 별도 확인 항목이다.

**배포 담당자용 재시험** · macOS의 프로젝트 루트에서 Python 3.12, Playwright, pytest, Chrome, Docker Desktop 로컬 엔진과 검토된 소스가 필요하다. 아래는 로컬 생성물 경로 예시다. Git에는 설치본이 들어 있지 않다. 시험용 Mac에서만 실행한다. 창이 열리며 새 좌석을 만들고, 실사용 수령 코드나 클립보드를 읽지 않는다.

```sh
set -eu
umask 077
base="$PWD/build/python-class-demo"
trial="$base/python-handoff-037"
lab="$base/semester-institution-r1019/delivery/student/Autograde-Python-10-summary.zip"
qa=$(mktemp -d)
qa=$(cd "$qa" && pwd -P)
(cd "$trial/trial" && shasum -a 256 -c SHA256SUMS)
ditto -x -k "$trial/trial/Autograde-Class-Mac-arm64.zip" "$qa/extracted"
app="$qa/extracted/Autograde Class.app"
codesign --verify --deep --strict "$app"
PYTHONPATH="$PWD/src" python3.12 -B tests/isolated/check_mac_semester_batch.py "$app" \
  --report "$qa/browser.json" --screens "$qa/browser"
python3.12 -IB tests/isolated/check_mac_semester_ide.py "$app" "$lab" \
  --report "$qa/ide.json" --screens "$qa/ide"
```

[대조할 해시와 빌드 입력](../operations/python-delivery-signatures.md#r1019-mac-시연-후보)을 확인한다. 배포용 인증서 서명과 Apple 공증을 거치지 않은 로컬 시험판이다.

### R10.19 기관 검토본 검증

2026년 12월 16일 Apple Silicon Mac과 Chrome 159에서 모의 수업 자료로 확인했다.

| 시험 | 결과 |
| --- | --- |
| 교수자 전용 오프라인 ZIP | 시연 시작 화면, 교수자 HTML과 안내, 학생 실습 10개의 총 13개 파일을 대조했다. 압축을 풀고 교수자 화면에서 반복문 오답 60점, 정답 100점과 이전 최고 60점을 확인했다. Mac 안내도 열렸다. |
| 학생 자료 | 시작 화면에서 받은 10개 ZIP이 모두 원본과 동일했다. 다른 회차·교수자 HTML·1바이트 변경 ZIP을 선택하면 경고하고 회차 변경 시 확인 상태를 초기화했다. 학생용 연습 10개의 공개 예제와 초기화, 교수자용 예시 오답·정답의 점수를 재검증했다. |
| 화면 | 1,366px 일반, 320px 일반, 390px 어두운 화면에서 가로 넘침과 외부 요청이 없었다. 기관 검토 ZIP의 내부 목록 697개 항목, 링크 1,745개, 인수 점검표의 A4 한 장 인쇄를 확인했다. |
| 전달 검사 | R10.18과 R10.19 각각 다시 만든 18개 파일의 해시가 모두 일치했다. 일회용 시험 키를 사용해 Chrome과 CLI에서 15개 파일을 확인하고 수령 역할 혼동 6건과 변조 1건을 거부했다. 공식 서명은 발급하지 않았다. |
| 시험 자료 구분 | 검토 ZIP 안의 `verification/`에 원본 14개의 `delivery.json`, 오프라인 연습 `results.json`, 브라우저 수업 `batch.json`, Mac IDE 수업 `live.json`을 따로 두었다. 이전 버전의 좌석 시험 기록을 섞지 않았다. |

제작자가 보관한 원본과 [해시](../operations/python-delivery-signatures.md#r1019-전달본-구분)를 대조하고 새 경로에서 아래 절차를 실행한다. Git에 원본 ZIP과 시험 당시의 기록은 포함되지 않는다. 프로젝트 의존성, Python 3.12, Chrome과 Playwright, OpenSSH가 필요하다.

```sh
set -eu
umask 077
base="$PWD/build/python-class-demo"
trial="$base/semester-institution-r1019"
# 중복 작업 사본을 정리한 장비에서는 보관 ZIP에서 해당 판만 복원합니다.
if [ -f "$base/.retired-trial-R10.19.json" ]; then
  python3.12 -ISB scripts/maintenance/semester_staging.py R10.19 --restore
fi
qa=$(mktemp -d)
qa=$(cd "$qa" && pwd -P)
python3.12 -IB scripts/build_semester_review.py --release R10.19 \
  --source "$trial/source" \
  --class-review "$base/teaching-r1012/delivery/R10.12/institution/Autograde-Python-Class-Review-R10.12.zip" \
  --ide-catalog "$base/ide-review-094/verified/Autograde-IDE-0.5.34-Review.zip" \
  --results "$trial/qa/results.json" --batch "$trial/qa/batch.json" --live "$trial/qa/live.json" \
  --out "$qa/delivery"
python3.12 -ISB scripts/check_semester_handoff.py "$qa/delivery" --release R10.19
python3.12 -ISB scripts/build_semester_presenter.py "$qa/delivery"
python3.12 -ISB scripts/build_semester_presenter.py "$qa/delivery" --portable
python3.12 -IB tests/isolated/check_semester_presenter.py "$qa/시연-시작.html" \
  --sha256 225bbe73d930f38540cc1193d29f4a10826f2c5459ad5e5b4616321eab0e3691 \
  --portable "$qa/Autograde-Python-Faculty-Only-R10.19.zip" --screens "$qa/presenter"
name=Autograde-Class-Mac-Review-R10.19
unzip -q "$qa/delivery/institution/$name.zip" -d "$qa"
python3.12 -IB tests/isolated/check_semester_review.py "$qa/$name/REVIEW.html" \
  --sha256 4052817fc556c97db3f0b5e33820931331c409ccfe7aa63bcdcf9a0287fc1443 \
  --report "$qa/browser.json" --screens "$qa/screens"
python3.12 -IB tests/isolated/check_mac_handoff.py "$qa/delivery" --release R10.19
```

### R10.19 IDE 고지 부록 재현

[추가 검토 화면](../operations/python-delivery-review.md#r1019-ide-고지-추가-검토)은 배포 폴더 바깥에 생성한다. 필요 입력은 R10.19 기관 검토 ZIP, 같은 시연 앱에 내장한 학생 IDE ZIP, 비교용 공개 자료 20개다. 새 경로에서 `--fetch-only`를 실행할 때만 미리 지정한 공개 주소에 접속한다. 원본 캐시에는 공개 저장소의 게시자 정보가 포함될 수 있으므로 전달하지 않는다. 배포물이나 학생 자료를 업로드하지 않는다.

```sh
set -eu
umask 077
base="$PWD/build/python-class-demo"
trial="$base/semester-institution-r1019"
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
python3.12 -ISB scripts/build_semester_notice_board.py --fetch-only --cache "$work/inputs"
python3.12 -ISB scripts/build_semester_notice_board.py --cache "$work/inputs" \
  --review "$trial/delivery/institution/Autograde-Class-Mac-Review-R10.19.zip" \
  --ide "$base/python-handoff-037/mac/Autograde IDE.app.zip" --out "$work/result"
notes="$work/result/Autograde-IDE-Notice-Notes-R10.19"
python3.12 -IB tests/isolated/check_semester_notice_board.py "$notes/REVIEW-NOTES.html" \
  --sha256 7d9643cfc608e40c5d4fe00ab7c48d87a4f8778049b9165e55c06519ff1667ed \
  --screens "$work/screens"
shasum -a 256 "$notes.zip"
```

동일한 검토 기록을 재현하려면 검토 당시 보관한 공개 자료를 `--cache`에 지정하고 다운로드 단계를 생략한다. 새 응답이 기존 근거와 달라 검사가 중단되면 실제 차이를 먼저 확인한다. 부록 ZIP의 SHA-256은 `67eafd4db19d3f710db37f0c7a9cae95f7bb733a0a772dd7c5a4c252d52116ea`다. 전체 결과의 `production_approved`, `license_review_complete`는 모두 거짓이다.

2026년 12월 16일 두 가지 공개 입력 폴더에서 같은 ZIP을 생성했다. Chrome 159에서 1,366px, 320px와 390px 다크 모드로 목록과 상세 화면을 확인했다. 검토 36행, 근거 참조 187개와 연결 파일을 대조했다. 필터 결과 JSON과 인쇄, 외부 요청 및 콘솔 오류 0건을 점검했다. 학생 IDE 코드를 실행하거나 기존 기관 검토 ZIP을 덮어쓰지 않는다.

**후속 소스의 검사 범위** · 다음 IDE 빌드용 구성 명세는 구형 npm 선언의 유형을 `autograde:legacy-license` 속성에 순서대로 기록한다. 형식 표시가 있는 명세에서 누락이나 순서 불일치가 발견되면 검사에 실패한다. 원래의 `NOASSERTION` 및 검토 상태는 유지한다. 로컬 시연의 명시적 `discoveryProfilePath: null`은 자동 검색과 신뢰 서버 목록을 끄며, 기본 실습실 세션은 별도 동작한다. 설치본 재빌드 전 소스 시험 결과이므로 이 내용을 기존 IDE 0.5.37에 적용한 것으로 해석하지 않는다.

### Mac 제출 방식별 시작 점검

Apple Silicon Mac에서 저장소 루트를 기준으로 실행한다. 첫 명령은 모의 환경과 제출 방식 변경을 검사한다. 두 번째는 같은 시험 후 이 Mac에서 두 방식의 준비 상태도 확인한다. 임시 디렉터리에서 Swift 소스와 시험용 빈 자료 목록을 컴파일한다. IDE 설치, 수업 시작, 채점 이미지 변경은 수행하지 않는다.

```sh
bash tests/isolated/check_mac_instructor_modes.sh
bash tests/isolated/check_mac_instructor_modes.sh --live
```

- IDE 모드는 macOS 13.5 이상, 최초 설치 시 사용자 캐시 여유 3 GiB가 필요하다. 설치된 IDE를 재사용하거나 브라우저 모드를 선택하면 캐시 1 GiB를 확인한다. 두 모드 모두 시스템 임시 공간 1 GiB를 확인한다.
- 13.0~13.4에서는 IDE 시작을 막고 브라우저로 안내한다. 모드 변경 전 시작한 점검 결과로 현재 모드의 시작 버튼을 활성화하지 않는다. 수업 시작 직전 확인 중에는 모드를 고정한다.
- 2026년 12월 16일 실제 Mac에서 각 모드의 운영체제·Python·Git·Chrome·Docker·저장 공간이 모두 통과했다. Chrome은 권장 사항이다. macOS 13.0~13.4는 모의 조건으로 확인했고 두 모드 모두 밝은 화면과 어두운 화면으로 렌더링했다. Python CLI에서도 기존 학생 IDE 0.5.37의 버전과 서명을 확인해 `ready`를 받았다.
- R10.18과 R10.19 검토 자료를 다시 만들 때에는 당시 교수자 ZIP 안의 실행 스크립트 해시를 확인한다. 두 버전 모두 기존 설치본을 입력으로 사용했고 버전별 산출물 18개가 이전과 일치했다. 변경한 Swift 소스를 포함하는 설치본은 새 버전으로 빌드하고 별도로 검증한다.

### R10.18 기관 검토본 검증

2026년 12월 16일 Apple Silicon Mac과 Chrome 159에서 모의 데이터로 시험했다.

| 시험 | 확인한 결과 |
| --- | --- |
| 교수자용 HTML과 학생 자료 | 10개 실습의 오답·정답과 이전 최고점 비교, 학생 ZIP마다 공개 사례 2개 실행과 초기화, 서버 공개본과의 내용 일치 |
| Mac 모의 수업 | 비공개 초안 10개 생성 및 새 수업에서 10개 복원, 종합 실습 80점에서 100점으로 재제출, 이전 최고 80점, CSV와 선택된 두 번째 답안 비교 |
| 시연 IDE 연결 | 별도 임시 홈에서 4개 예제의 채점 화면을 다시 열었다. 반복문 수업에서 시연 IDE가 열리는 동안 수업 종료를 보류하고 앱 연결 해제 후 빈 좌석을 확인했다. 실제 학생의 IDE 조작 시험은 남아 있다. |
| 기관 검토 자료 | 두 번 생성한 18개 파일의 해시가 모두 일치했다. 검토 ZIP의 파일 696개를 내부 해시 목록과 대조했다. |
| 오프라인 화면 | 1,366px, 320px, 390px 어두운 테마에서 검색과 필터, 상세 내용, 고지 경로 1,744개, A4 한 장 인쇄, 외부 요청 0건을 확인했다. |
| 역할별 검증 | 일회용 시험 키로 Chrome과 명령행에서 15개를 확인했다. 역할을 잘못 선택한 6건과 학생 ZIP의 1바이트가 바뀐 1건을 모두 거부했다. 실제 배포용 서명은 생성하지 않았다. |

제작자는 검토한 배포 원본, 기존 의존성 고지 자료 두 개, 시험 기록을 별도 보관한다. 아래는 보관한 원본을 이용해 새 경로에서 평가본을 재현하는 예다. 프로젝트 의존성과 Playwright가 설치된 Python 3.12, Chrome, OpenSSH를 사용한다. Git 소스만으로는 원본 ZIP과 당시 시험 기록을 재현할 수 없다. `results.json`과 `seat.json`은 검증한 기관 검토 ZIP의 `verification/`에도 들어 있다.

```sh
set -eu
umask 077
base="$PWD/build/python-class-demo"
trial="$base/python-semester-r1018"
qa=$(mktemp -d)
qa=$(cd "$qa" && pwd -P)
python3.12 -IB scripts/build_semester_review.py \
  --source "$trial/delivery" \
  --class-review "$base/teaching-r1012/delivery/R10.12/institution/Autograde-Python-Class-Review-R10.12.zip" \
  --ide-catalog "$base/ide-review-094/verified/Autograde-IDE-0.5.34-Review.zip" \
  --results "$trial/qa/results.json" --seat "$base/semester-institution-r1018/qa/seat.json" \
  --out "$qa/delivery"
python3.12 -ISB scripts/check_semester_handoff.py "$qa/delivery"
name=Autograde-Class-Mac-Review-R10.18
unzip -q "$qa/delivery/institution/$name.zip" -d "$qa"
python3.12 -IB tests/isolated/check_semester_review.py "$qa/$name/REVIEW.html" \
  --sha256 d7dd5aeae3718df7badadbce04b618e353fa39a66589ad11e831a29f2e326354 \
  --report "$qa/browser.json" --screens "$qa/screens"
python3.12 -IB tests/isolated/check_mac_handoff.py "$qa/delivery" --release R10.18
```

이전 IDE 검토 ZIP은 일부 원문 대조에 사용한다. 앱에 실제로 포함된 IDE는 R10.14, 확장은 0.5.36이다. 설치된 패키지와 고지, 서버 wheel과 격리 채점기를 다시 대조한다. 과거 설치·검증 결과를 이번 승인으로 승계하지 않는다.

**시연 좌석 재시험** · [앱 재현 절차](../operations/python-semester.md#개발자-재현-절차)에서 확인한 `APP`과 빈 시연 전용 좌석에서만 실행한다. 실제 IDE가 열리고 테스트가 끝나면 방금 만든 임시 작업 공간을 정리한다. 이전 결과 파일을 덮어쓰지 않는다.

```sh
python3.12 -IB tests/isolated/check_mac_instructor_sessions.py "$APP" --seat --report "$qa/new-seat.json"
```

### 이전 배포본

**[R10.16 교수자용 Mac 앱](../operations/instructor-mac.md)**에서 실습 시작과 학생용 ZIP 저장, 교수자 개인 Mac에서 [내 과제 이어 쓰기](../operations/instructor-mac.md#직접-만든-문제를-다음-수업에서-이어-쓰기)를 이용한다. [파일 확인](../operations/python-delivery-signatures.md#r1016-교수자용-mac-앱) 후 교수자에게만 전달한다. 자동채점을 시연하지 않는 자리에서는 별도로 제공한 `START.html`을 브라우저에서 열어도 된다.

### R10.16 교수자 앱 검증

R10.15에 이어 Mac 앱의 이전 수업 복원과 장애 처리를 함께 확인한다.

실제 시연에는 [교수자용 Mac 앱 안내](../operations/instructor-mac.md)를 사용한다. 다음은 배포 담당자용 검사다. 교실에서 사용하는 Apple Silicon Mac과 같은 조건의 시험기를 준비한다. Python 3.12에 pytest, Playwright와 프로젝트 의존성이 필요하고, Google Chrome과 Docker Desktop이 설치되어 있어야 한다. 실제 수강생 계정과 수업 자료를 사용하지 않는다.

1. 원본을 만들 때는 저장소에서 `python3.12 -IB scripts/build_instructor_mac.py --teacher "$TEACHER_ZIP" --ide "$IDE_ZIP" --student "$STUDENT_DIR" --output "$NEW_DIR"`를 사용한다. 순서대로 R10.12 교수자 ZIP, R10.14 IDE 앱 ZIP, R10.12 학생용 ZIP 5개가 있는 폴더, 아직 없는 출력 경로를 지정한다. 새 빌드의 해시와 코드 서명은 달라질 수 있다.
2. [검토한 파일과 해시](../operations/python-delivery-signatures.md#r1016-교수자용-mac-앱)를 별도 경로에서 확인한다. 빈 폴더에 ZIP을 풀고 앱 경로를 `APP`으로 지정한다. 학생 실습이나 다른 시연을 진행 중인 컴퓨터에서는 좌석 시험을 하지 않는다.
3. 저장소 최상위에서 아래 검사를 실행한다. 마지막 명령은 **반복문 실습에서 실제 시연용 IDE를 연다**. 창을 열지 않으려면 `--seat`를 빼고 실행한다. `live.json`은 새 파일이어야 한다.

```sh
codesign --verify --deep --strict "$APP"
python3.12 -B -m pytest -q tests/unit/test_instructor_mac_classroom.py tests/unit/test_mac_instructor_guide.py tests/unit/test_mac_assignment_library.py
python3.12 -IB tests/isolated/check_mac_instructor_materials.py "$APP/Contents/Resources"
python3.12 -IB tests/isolated/check_mac_library_sessions.py "$APP" --report library.json
python3.12 -IB tests/isolated/check_mac_instructor_sessions.py "$APP" --report live.json --seat
```

세션 검사는 검토한 CDHash와 일치하는 앱에서만 실행한다. 빌드가 달라지면 별도로 검토한 뒤 시험 기준을 갱신한다. 첫 수업에서는 빈 임시 홈에 IDE를 설치하고 다음 세 수업은 캐시를 재사용한다. 네 수업에서 내장 모의 학생이 공식 제출을 수행한다. 채점기 응답과 이전 최고점, 전체 학생 CSV와 ZIP의 일치, 미제출 상태를 확인해야 교수자 화면이 열린다. 반복문 실습에서는 IDE가 열려 있는 동안 수업 종료가 보류되고 앱 연결을 끊은 뒤 임시 좌석이 정리되는지 확인한다.

보관함 검사는 별도의 빈 임시 홈을 사용한다. 첫 수업에서 새 문제와 시작 코드를 저장하고 브라우저에서 종료한다. 두 번째 수업에서는 새 초안 ID, 비공개 상태, 문제와 코드 일치를 확인한다. 임시 홈 안의 보관 폴더를 이동해 편집 내용 저장을 실패시키고 수업 종료가 보류되는지 본다. 폴더를 되돌린 뒤 앱의 종료 요청으로 다시 저장하고, 세 번째 수업에서 수정한 문구를 확인한다. 검사 출력은 새 파일 `library.json`에 기록한다.

이 검사는 임시 홈에서 서비스와 Chrome을 연결한다. [교수자 운영 확인서](python-instructor-evaluation.md#실제-수업-운영-확인서)에 별도 계정으로 Finder 실행, 학생 ZIP 저장 대화상자, 강의실 Mac에서 직접 제출과 수업 종료를 기록한다.

### 이전 시연 자료

**전용 IDE까지 보여 줄 때**는 [R10.14 Mac 교수자 시연](#r1014-mac-교수자-시연)을 사용한다. 설치가 어려운 자리에서는 같은 패키지의 `START.html`만 열어 모의 학생의 실제 화면 네 장을 설명할 수 있다. 학생에게는 별도 `Autograde-Python-Lab.zip`만 전달한다.

**R10.12 권장 시연**은 교수자용 `Autograde-Python-Class.zip` 하나로 시작한다. Apple Silicon Mac에서 새 폴더에 압축을 풀고 `START.html`을 연다. 학생용 브라우저 연습과 채점 창을 함께 준비하면 아래의 60점 → 100점 → 정산 순서를 한 번에 보여 줄 수 있다. 서버 설치 담당자는 [기관 평가 자료 R10.10](python-institution-install.md#r1010-테스트-표와-설치-패키지-준비)을 사용한다. 두 자료 모두 테스트 표 붙여넣기와 문법 설명을 지원한다. 기존 서버 R10.8에서는 표 입력을 사용할 수 없다.

교수자가 만든 문제를 실제 수업에서 다시 쓰려면 임시 수업을 닫기 전에 **등록 파일·제출물 다운로드 → 등록 자료 전체**를 받는다. 새 서버에서의 [R10.13 과제 이동 시험](python-institution-install.md#r1013-mac에서-만든-과제를-새-분반으로-옮기기)으로 연결한다. 학생에게는 이 교수자용 ZIP을 보내지 않는다.

### 첫 과제 출제와 재제출

`START.html`에서 **첫 과제 출제하기**를 열고 [덧셈 초안으로 시작하기](../operations/python-class-demo.md#덧셈-초안으로-시작하기)를 따라 한다. 교수자에게 “공개 연습은 통과했는데 왜 60점인가요?”라고 묻고, 학생에게 보이는 수정 힌트와 비공개 테스트의 차이를 설명하도록 한다. **학생 미리보기**에서는 실제 비공개 입력과 정답 코드가 보이지 않아야 한다. [교수자 운영 확인서](python-instructor-evaluation.md#실제-수업-운영-확인서)에 도움 없이 할 수 있었는지 기록한다.

### 새 과제에 테스트 표 넣기

새 임시 수업에서 **START.html → 빈 초안에서 직접 작성하기**를 연다. R10.9에서는 **직접 출제해 보기**로 표시된다. [덧셈 과제의 테스트 2개](../operations/python-class-demo.md#표에서-여러-테스트-추가)를 한 번에 넣을 수 있다. 기관 설치본 R10.8에는 표 입력이 없다. 시연 화면을 공유하기 전에 직접 출제 안내와 교수자 페이지를 닫는다.

1. **덧셈 예시 넣기**를 누르고 60점과 40점의 두 행이 모두 비공개로 추가되는지 확인한다. 첫 번째만 학생 공개와 연습 예제로 선택한다.
2. **검증 → 학생 미리보기**에서 시작 코드와 공개 예제만 확인한다. 오답 피드백에는 부호를 확인하라는 안내가 있어야 하며 비공개 입력과 정답 코드는 없어야 한다.
3. 공개 후 시연 창의 과제 선택에서 **부호가 있는 두 정수의 합**을 고른다. 안내서의 오답을 먼저 제출하고, 정답으로 고친 뒤 **이번 제출 100점 · 이전 최고 60점**과 힌트가 사라진 것을 확인한다.

Mac에서 [해시를 확인한 원본](../operations/python-delivery-signatures.md#r1012-교수자와-학생용-수업-자료)으로 자동 재현하려면 Python 3.12 환경에 Playwright와 pytest를 준비한다. Chrome과 Docker를 사용할 수 있어야 한다. 아래 명령은 네 과제를 각각 실행한 후 별도 임시 수업 두 개를 열어 테스트 표 입력과 빠른 출제로 만든 과제의 검증·공개·재제출을 확인한다.

```sh
delivery="$PWD/build/python-class-demo/teaching-r1012/delivery/R10.12"
scratch=$(mktemp -d)
python3.12 -IB tests/isolated/verify_python_teaching_kit.py --table-authoring --quick-start \
  --archive "$delivery/instructor/Autograde-Python-Class.zip" \
  --sha256 0327931ecc0fc81c2e00888dbfcb5c139667905496a0bbdc505df4c71b809990 \
  --student-zip "$delivery/student/Autograde-Python-Lab.zip" \
  --student-lessons "$scratch/lessons" --screenshots "$scratch/screens"
```

### 배포를 시작하거나 중단한 뒤 학생 화면 확인하기

학생 한 명은 링크로 로그인한 상태에서 교수자가 연습 ZIP을 배포하기를 기다린다. 학생이 **과제 새로고침**을 눌러 같은 문제를 유지한 채 ZIP을 받는지 확인한다. 시연판의 독립 포털에서는 과제 로그인 성공 뒤 브라우저 자체 새로고침도 로그인 양식을 다시 보내지 않는다. 배포 중단 후 수령 코드 발급은 계속 가능하고, 이전 실습 파일은 학생 PC에 그대로 남는다.

아래 시험은 모의 학생 40명을 사용하는 독립된 로컬 시험이다. Python 3.12와 프로젝트 시험 의존성, Playwright, Chrome, 로컬 Docker, Nginx와 빌드한 `web/`이 필요하다. `image`에는 로컬에 준비한 채점 이미지의 `저장소@sha256:해시`를 넣고 `lab`에는 학생 ZIP에서 꺼낸 HTML의 절대 경로를 지정한다.

```sh
PYTHONPATH=src AUTOGRADE_PYTHON_LAB_HTML="$lab" python3.12 -B -m pytest -q -s \
  tests/isolated/test_python_quick_start.py tests/isolated/test_python_practice_portal.py \
  --isolated-grading-image "$image" --python-editor-browser chrome --classroom-nginx native \
  --classroom-http-server uvicorn-asgi --classroom-size 40 --classroom-concurrent-login
```

교수자용 등록 자료를 다시 들여와 새 초안을 만든 뒤에도 원래 과제의 100점, 이전 최고 60점과 첫 제출 기록이 유지돼야 한다. 반 전체 시험에서는 다운로드한 40개 ZIP을 같은 과제의 교수자용 화면에서 받은 학생 파일과 대조하고, 배포 중단 후 같은 세션의 40개 다운로드가 모두 거부되는지 확인한다.

### 프로젝터로 문법 점검하기

**인터넷이나 서버가 준비되지 않아도** 별도로 제공하는 `Python-Precheck.html`을 브라우저에 열어 이 탭만 공유할 수 있다. 파일 안의 예시는 수업용으로 작성했다. 로그인, 제출, 점수 저장 기능은 없다. 학생과 교수자 ZIP에 넣지 않은 선택 자료다.

1. **콜론**을 선택하고 “이 코드가 7을 출력하려면 어느 줄을 수정해야 할까요?”라고 묻는다. **힌트 보기 → 수정 예시 보기**를 차례로 연다.
2. **들여쓰기**에서는 반복할 줄을, **괄호**에서는 안쪽 함수와 바깥쪽 함수가 끝나는 위치를 학생에게 짚어 달라고 한다. **제출 파일**에서는 `main.py.txt`와 `main.py`의 차이를 확인한다. 키보드로는 Tab으로 예시 선택에 진입하고 방향키로 이동한다.
3. **실제 채점과 연결하려면** 새 임시 수업의 학생 실습에서 `print(`를 제출한다. 문법 검사 결과가 공개된 뒤 **결과 분석 → 문법 점검 예시 열기**를 누른다. 교수자 포털에서는 **과제 상세 → 테스트별 학습 현황** 또는 **제출·채점 현황 → 실행 전 점검 실패**에서도 열린다. 교수자 로그인과 학생별 조회는 화면 공유를 멈춘 상태에서 한다.
4. 학생의 수정본이 문법 검사를 통과하고 해당 과제의 실행 전 점검 실패자가 더 이상 없으면 새로 조회한 화면에서 링크가 사라진다. 이전 링크를 다시 열어도 설명 화면에 접근할 수 없다. 이미 열린 설명 탭은 고정된 예시이므로 수업이 끝나면 닫는다.

오프라인 파일을 다시 만들려면 저장소 루트에서 아래 명령을 실행한다. 기존 파일은 덮어쓰지 않는다.

```sh
python3.12 -IB scripts/build_python_lesson.py --precheck --output Python-Precheck.html
```

2026년 12월 16일 검증한 파일의 SHA-256은 `37891153a7865273acd60f096bd8424416fa4c100bbe37f61cb556bd72042e9b`이다.

### 시연 중 화면과 계정 관리

공유할 때는 **학생 연습 탭 또는 별도 수업 설명 탭 한 개**를 선택한다. 교수자 시연 창, 전체 화면, 터미널과 다운로드 폴더는 공유하지 않는다. 복사 권한이 없더라도 비밀번호나 수령 코드가 자동으로 드러나지 않는다. 복사 버튼을 먼저 사용하고, 직접 읽어야 할 때만 공유를 중지한 뒤 **공유를 중지했습니다 · 직접 보기**를 누른다.

시연 창을 벗어나거나 인쇄를 요청하면 값을 숨긴다. 복사 창을 연 시점부터 최대 30초 뒤에는 값이 지워진다. 이미 복사한 값은 클립보드에 남을 수 있고, 창을 닫아도 발급된 코드의 서버 유효기간은 바뀌지 않는다. 시연을 마치면 클립보드와 내려받은 파일도 정리한다.

### 오프라인 Python 실습실

**3분 시연**에는 `Autograde-Python-Lab.zip`만 준비한다. 새 폴더에 풀어 안에 있는 `Autograde-Python-Lab.html`을 Chrome으로 연다. 파일을 미리 보는 메일 창이나 LMS 안에서 열면 스크립트 실행이 제한될 수 있다. Python, Docker, IDE 설치와 계정이 필요 없다. 연습 결과는 성적에 들어가지 않는다.

1. **반복문**에서 “신호가 75, 80, 20, 99이면 70 이상인 시간이 총 몇 초인가요? 그중 연속으로 이어진 가장 긴 구간은 몇 초인가요?”라고 묻는다.
2. **예제 실행**을 누른다. 공개 연습 3개 중 2개가 통과한다. 첫 번째 예제의 기대 출력은 2, 실제 출력은 3이다. **변수 흐름 보기**에서 3초의 `current`가 여전히 2인 것을 확인한다. [채점까지 시연](#저장한-답안으로-채점하기)한다면 여기서 **저장**을 눌러 수정 전 파일을 먼저 받아 둔다.
3. 6행 `current += 1` 끝에서 Enter를 누르고 Backspace를 한 번 눌러 `if`와 들여쓰기를 맞춘다. `else:`를 넣고 Enter를 누른 다음 `current = 0`을 입력한다. 최고 기록을 갱신하는 줄은 그대로 둔다.

   ```python
           if signal >= 70:
               current += 1
           else:
               current = 0
           best = max(best, current)
   ```

4. **다시 실행** 후 이번 3/3, 이전 최고 2/3을 확인한다. **변수 흐름 보기**에 3초의 현재 기록은 2 → 0, 4초의 최고 기록은 3 → 2로 표시된다. 이 표는 제공한 반복문 구조와 변수 이름을 유지한 경우 실제 실행 중에 읽은 값으로 만든다. 다른 풀이에서는 표 없이 입출력 결과만 보일 수 있다.
5. **직접 입력**에서 첫 줄에 `3`, 둘째 줄에 `69 70 70`을 넣고 2가 나오는지 확인한다. 자유 입력은 연습 통과 수에 포함하지 않는다. **실행 기록**에서는 최근 10회 중 하나를 다시 열 수 있다.
6. **저장**으로 수정본을 받는다. 연습을 이어가려면 같은 주제에서 **코드 선택 → 저장한 Python 파일 열기 → 편집기에 적용**을 선택한다. **실습 종료 → 전체 초기화**로 네 문제의 편집 내용과 입력, 실행 기록을 지운다. 저장한 파일은 PC에 남으므로 공용 좌석에서는 시연을 모두 마친 뒤 다운로드 폴더도 정리한다.

조건문에서는 같은 좌석 수와 신청 인원, 리스트에서는 재방문, 딕셔너리에서는 같은 작품에 대한 여러 표를 다룬다. 각 문제는 수업용 공개 입력 2개와 설명용 예제 1개로 연습한다. 공식 성적과 비공개 채점, 교수자 제출 이력을 보여 주려면 아래 Mac 시연으로 이어 간다. 두 실습 사이에 코드를 자동으로 전송하지 않는다.

**시연 준비 담당자**는 [생성 및 시험 절차](../../examples/python-workshop/browser/README.md)를 참고한다. 이 파일은 R9.7 교수자 ZIP과 별도인 평가용 자료다. 교수자 전용 자료와 같은 폴더를 통째로 학생에게 보내지 않는다.

### 시연이 끝나기 전에 필요한 자료를 남기는 방법

시연 탭에서 **시연 끝내기**를 한 번 누르면 확인 창이 열린다. 아직 수업은 유지된다. 자료를 더 살펴보려면 **계속 시연**을 누른다.

| 필요한 자료 | 받을 위치 | 저장 후 확인할 내용 |
| --- | --- | --- |
| 미제출 코드 | **이 탭에서 작성한 코드 → 과제명 · main.py 저장** | 파일 이름이 같으므로 과제별로 구분한다. 저장만으로는 제출되지 않는다. |
| 제출 답안과 성적표 | **학기 과제 정산 → 최신 제출 또는 공개 최고점 → 전체 학생 제출물 ZIP** | `grades.csv`, `manifest.json`, 학생별 폴더의 코드가 선택한 점수와 일치한다. |
| 다음 수업에 쓸 과제 원본 | **다시 사용할 과제 원본 → 과제명 · 다운로드 → 등록 자료 전체** | 정답과 비공개 테스트가 들어 있으므로 교수자만 보관한다. |

코드 편집 중에도 **main.py 저장**을 사용할 수 있다. 저장 대화상자를 취소하면 원래 코드가 유지된다. 시연 종료 후 임시 수업의 기록은 복구할 수 없다. 먼저 다운로드 목록에서 필요한 파일을 열어 확인한다. 수업을 마치면서 브라우저 연습 탭도 초기화하고 공용 PC의 다운로드 폴더와 클립보드를 정리한다.

### 저장한 답안으로 채점하기

**교수자**는 `Autograde-Python-Class.zip`을 쓰기 가능한 새 폴더에 모두 풀어 `START.html`을 연다. **학생에게는 `Autograde-Python-Lab.zip` 또는 `student/Autograde-Python-Lab.html`만** 전달한다. 교수자 ZIP에는 정답과 채점용 비공개 데이터가 들어 있다.

실제 채점에는 Apple Silicon Mac, Python 3.12 arm64, Git, Docker Desktop의 로컬 Linux 엔진과 containerd 이미지 저장소가 필요하다. 수업용 패키지와 이미지는 교수자 ZIP에 들어 있다. 시작할 때 매번 새 임시 수업을 만든다. 실제 학번이나 학교 계정을 입력하지 않는다.

1. **반복문**을 선택한다. 학생 창에서 **예제 실행 → 저장**을 눌러 첫 답안 `main.py`를 받는다. 창을 그대로 둔다.
2. Finder에서 **teacher → 02-signal.command**를 두 번 클릭한다. 터미널을 열어 둔다. 모의 학생 990001은 재제출로 만점을 받았고 990002는 수정 전인 상태로 시연 화면이 열린다.
3. **학생 실습 → 브라우저에서 수령하기 → Python 파일 가져오기**에서 첫 파일을 선택한다. 과제 제목과 내용을 검토하고 **편집기에 적용**을 누른다. 아직 접수되지 않았다. 잘못 가져왔으면 편집하거나 제출하기 전에 **가져오기 취소**를 누른다.
4. **답안 제출**을 누른다. **이번 제출 60점**과 수정할 테스트 두 개를 확인한다. 첫 접수번호는 접수 시각 옆에서 볼 수 있다.
5. 학생 창에서 [반복문 두 줄을 고치고](#오프라인-python-실습실) 재실행한 뒤 수정본을 저장한다. 새 파일 이름은 `main (1).py`일 수 있다. 채점 창에서 **답안 수정 · 파일 다시 가져오기 → Python 파일 가져오기 → 편집기에 적용 → 수정 답안 재제출**을 누른다.
6. **공유를 중지한 뒤** 이번 제출 100점과 이전 최고 60점, 새 접수번호를 확인한다. **결과 분석**에서 990002가 놓친 테스트와 분반 제출 이력을 살펴본다. 로그인 요청이 있으면 시연 창에서 임시 비밀번호를 복사해 `instructor` 계정으로 로그인한다.
7. **결과 분석 → 학기 과제 정산**에서 전체 학생 ZIP을 받는다. 990003의 최신 파일이 수정본인지 확인한다. **시연 끝내기**에서 미제출 코드와 교수자용 원본을 보관한 뒤 종료를 확정한다. 내려받은 파일과 클립보드는 직접 정리한다. 전용 Python 환경과 Docker 이미지는 재실행을 위해 남는다.

| 실습 | Finder에서 열 실행 파일 | 학생 실습실 첫 코드 | 같은 답안의 서버 점수 | 수정 후 |
|---|---|---:|---:|---:|
| 반복문 · 신호 | `02-signal.command` | 2/3 | 60점 | 100점 |
| 조건문 · 녹음실 | `01-studio.command` | 2/3 | 80점 | 100점 |
| 리스트 · 셔틀 | `03-route.command` | 2/3 | 60점 | 100점 |
| 딕셔너리 · 투표 | `04-votes.command` | 2/3 | 40점 | 100점 |

학생 실습실은 공개 연습 입력 2개와 설명용 반례 1개를 확인한다. 서버는 과제별로 정한 5개 평가 항목을 각각 20점씩 채점한다. 연습 통과율을 성적으로 환산하지 않는다. 위 점수는 제공한 예제 코드로 재현한 값이다. 다른 풀이에서는 달라질 수 있다.

### R10.14 Mac 교수자 시연

**실행**　Apple Silicon Mac에서 `Autograde-Python-Mac.zip` 전체를 쓰기 가능한 새 폴더에 푼다. 폴더 안의 `START.html`은 인터넷 연결 없이 열 수 있다. Python 3.12 arm64, Git, Chrome, Docker Desktop의 로컬 Linux 엔진과 containerd 이미지 저장소를 준비한다. `Start-Python-Class-Mac.command`를 두 번 클릭하면 반복문 연습, 임시 시연 수업과 전용 IDE가 연결된다. 최초 설치에는 시간이 걸리므로 수업 전에 아래 점검을 먼저 실행하면 좋다.

```sh
cd Autograde-Python-Mac
./Start-Python-Class-Mac.command --check
```

시작 파일은 동봉된 R10.12 교수자 ZIP을 매번 임시 경로에 검증·설치한다. IDE가 없다면 동봉된 IDE ZIP을 검증하고 같은 폴더에 한 번만 설치한다. 설치된 앱의 SHA-256 코드 서명 값과 내부 파일이 일치해야 재사용한다. 기존 앱을 덮어쓰지 않는다. 두 ZIP은 풀거나 삭제하지 않는다. 이 구성의 서명은 로컬 시험용이며 Apple Developer ID 서명과 공증은 남아 있다. 출처를 확인할 수 없거나 macOS가 실행을 막으면 배포 담당자에게 요청한다.

1. 학생 연습 화면에서 **예제 실행 → 저장 → 파일 저장**으로 첫 답안을 받는다. 2/3 통과를 확인한다.
2. 교수자 시연 화면에서 **학생 실습 → 학생 IDE 열기**를 누른다. 제한 모드라면 이번 시연의 빈 작업 폴더만 신뢰한다. 화면 공유를 중지한 뒤 **수령 코드 발급 → 복사**를 누르고 모의 학생 990003의 수령 코드를 학습 홈에 입력한다. 서버 주소는 이번 시연에서만 적용된다.
3. **학습 홈 → 연습한 .py 가져오기**를 누른다. 두 코드와 대상 과제를 비교한 뒤 **main.py에 적용**, ⌘S로 저장한다. 내장 Python으로 첫 공개 예제를 실행한 뒤 공식 제출한다. 예제 출력은 일치해도 서버 테스트 2개가 실패하면 60점이다.
4. 실패 항목의 가이드에 따라 신호가 끊길 때 현재 길이를 초기화한다. 저장한 새 파일을 다시 가져오거나 IDE에서 수정 후 재제출한다. 이번 제출 100점과 이전 최고점 60점을 확인한다. 학기 과제 정산의 CSV·전체 ZIP과 학생별 제출본을 대조한다.
5. **공용 실습 종료**에서 저장을 확인하고 종료한다. 손대지 않은 시작 코드는 이전 작업본을 보호하기 위해 자동으로 올리지 않는다. 저장 미확인 경고가 뜨면 취소하고 작업본을 확인한다. 종료 후 교수자 화면에서 **시연 끝내기**를 누른다. 관리 대상 밖에 저장한 답안과 성적표, 내보낸 ZIP, 클립보드는 직접 정리한다.

설치 점검의 `--check`는 임시 수업을 준비해 실제 채점과 정산을 검사한다. 아래 별도 GUI 시험은 Apple Silicon Mac, Chrome, Python 3.12와 pytest·Playwright, VS Code 1.143.1, 로컬에 준비한 다이제스트 고정 Linux 채점 이미지를 사용한다. **시연 실행기**는 R10.12 교수자용 서버, **두 GUI 시험**은 임시 설치한 R10.13 기관 서버 wheel과 R10.12 학생용 실습실을 사용한다. 운영 수업이나 개인 IDE 프로필을 사용하지 않는다.

```sh
# 저장소 최상위에서 실행한다. base는 로컬 검증 자료가 있는 디렉터리다.
base="$PWD/build/python-class-demo"
out="$base/python-import-r1014"
ide="$out/mac/Autograde IDE.app.zip"
teacher="$base/teaching-r1012/delivery/R10.12/instructor/Autograde-Python-Class.zip"
lab="$base/teaching-r1012/delivery/R10.12/student/Autograde-Python-Lab.zip"
kit="$base/course-transfer/R10.13/Autograde-Institution-Python.tar.gz"
vsix="$out/extension/autograde-vscode-0.5.36.vsix"
image="docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
qa=$(mktemp -d)
python3.12 -IB tests/isolated/verify_vscode_import.py --vsix "$vsix" --image "$image" \
  --student-zip "$lab" --kit "$kit" --report "$qa/VSCode.json"
python3.12 -IB tests/isolated/verify_mac_python_import.py --mac-zip "$ide" --vsix "$vsix" \
  --image "$image" --student-zip "$lab" --kit "$kit" --report "$qa/Mac.json"
python3.12 -IB scripts/build_python_mac_showcase.py --teacher "$teacher" --ide "$ide" --output "$qa/showcase"
(cd "$qa/showcase" && shasum -a 256 -c SHA256SUMS)
```

두 시험은 배포본의 해시를 대조하고 새 보고서 경로만 허용한다. 0.5.36 VSIX를 동일하게 재생성할 때는 Node 26.13.0, 확장 의존성 설치 후 `extensions/vscode`에서 `TZ=UTC SOURCE_DATE_EPOCH=1797379200 npm run package:vsix -- 0.5.36 --no-git-tag-version --no-update-package-json -o "$vsix"`를 쓴다. 결과 경로는 비워 두고 기존 배포본은 보존한다. 새 Mac 앱을 빌드했다면 이전 승인값을 재사용하지 않는다.

### 별도 VS Code 확장 시험

이 절은 **이전 0.5.35 평가판**의 시험 이력이다. 당시 소스에서 Node.js 26.13.0으로 패키지했다. 현재 0.5.36 코드로 버전만 낮추면 당시 승인한 파일과 달라진다. 0.5.36 재현에는 위 절차를 사용한다.

```sh
cd extensions/vscode
npm test
npm run package:vsix -- 0.5.35 --no-git-tag-version --no-update-package-json -o autograde-vscode-0.5.35.vsix
```

**2026년 12월 16일 확인한 범위**는 Apple Silicon Mac, 일반 VS Code 1.143.1의 별도 프로필, 확장 0.5.35와 로컬 Docker 채점기다. 교수자 ZIP의 시연 스크립트와 서버 파일을 소스와 대조하고 임시 반에서 다음 동작을 시험했다. 전용 IDE에 내장된 0.5.34와 교내 네트워크로 연결한 여러 좌석은 이 시험에 포함하지 않았다.

1. 오프라인 실습실에서 반복문 예제를 실행해 2/3과 3/3 답안을 각각 저장한다.
2. **학습 홈**에서 수령 코드를 넣고 폴더 선택을 취소한다. [수령한 과제를 다시 다운로드하기](../operations/student-portal-next.md#수령한-과제를-다시-다운로드하기)에 따라 새 코드 없이 다운로드한다. **내 배포 자료 0개**가 표시된다.
3. 첫 답안을 `main.py`로 공식 제출한다. 학습 홈과 채점 결과의 60점, 수정이 필요한 항목 2개와 끊어진 구간에 대한 피드백을 확인한다.
4. 수정본을 `main (1).py`로 둔다. [사본 확인](../operations/student-portal-next.md#다운로드한-사본-확인)에서 **main.py 열고 확인**을 누른다. 원본과 사본은 그대로 남고 접수는 한 건이다.
5. 수정본을 `main.py`에 반영하고 **사본 제외하고 계속 → 본인 작업물 확인 후 제출**을 누른다. 학습 홈과 상세 결과에서 이번 제출 100점, 이전 최고점 60점을 확인한다. 교수자 제출 원본 두 건은 각 답안과 일치하고 학기 정산의 최신 ZIP에는 수정본이 들어간다. 번호가 붙은 사본은 어느 제출에도 포함되지 않는다.

**자동 재현**에는 Playwright와 pytest가 설치된 Python 3.12 환경, Chrome, 일반 VS Code, 로컬에 준비한 다이제스트 고정 채점 이미지가 필요하다. `image`에는 해당 이미지의 `저장소@sha256:…` 값을 지정한다. 아래 명령은 저장소 루트에서 실행한다. 시험은 새 VS Code 창을 열고 빈 임시 실습 폴더 한 곳을 신뢰한 뒤, 종료 시 프로필과 임시 수업을 지운다. 결과 파일은 새 경로를 사용한다.

```sh
base="$PWD/build/python-class-demo"
release="$base/teaching-r1012/delivery/R10.12"
python3.12 -IB tests/isolated/verify_vscode_python.py \
  --release R10.12 --vsix "$base/teaching-r105/extension/autograde-vscode-0.5.35.vsix" \
  --teacher-zip "$release/instructor/Autograde-Python-Class.zip" \
  --student-zip "$release/student/Autograde-Python-Lab.zip" \
  --image "$image" --report "$(mktemp -d)/VSCode-Python.json"
```

시험용 VSIX의 SHA-256은 `bc0fce74b414ca614882136c919353be9dd6454375524022adbbd90b5fd90ae2`이다. 재빌드하면 같은 버전이라도 해시가 달라질 수 있다. 시험 도구는 이 VSIX와 선택한 버전의 [시연 원본](../operations/python-delivery-signatures.md#r1012-교수자와-학생용-수업-자료)을 대조한다. 이전 버전은 코드도 해당 빌드에 맞추고 `--release R10.7`을 지정한다. 별도 VSIX는 교수자·학생용 ZIP에 포함되지 않는다.

### 직접 출제한 Python 과제 한 개만 배포하기

1. Apple Silicon Mac에서 교수자 시연 ZIP을 모두 풀고 `teacher/02-signal.command`를 연다. 프로젝터에는 학생용 실습 탭만 공유한다.
2. **과제 소개 → 비밀번호 복사 → 새 과제 작성**을 누른다. 로그인 창에서 계정 `instructor`와 복사한 임시 비밀번호를 사용한다. 로그인 후 클립보드를 비운다. 기존 공개 과제로 확인할 때는 **과제 화면 열기**에서 4번으로 이동한다.
3. Python 과제를 작성한다. 문제 설명에는 요구사항, 입력·출력 형식과 예제를 적는다. 시작 코드는 `main.py` 한 파일로 구성한다. 테스트 중 학생이 미리 보아도 되는 항목에만 **공개**와 **제출 전 연습 예제로 제공**을 모두 선택한다. 정답·오답 검증과 학생 미리보기를 마치고 공개한다.
4. 수령 기간 안에 과제 상세의 **학생용 연습 ZIP 받기**를 누른다. ZIP을 풀어 HTML 한 개를 Chrome에서 연다. 학생 화면에 선택한 과제의 시작 코드와 연습 예제만 있는지 확인한다. 네 주제 실습판에 있는 설명용 반례와 예제 답안은 이 파일에 추가되지 않는다.
5. 시험 삼아 한 예제의 출력 끝 줄바꿈을 바꾼 뒤 **예제 실행**을 눌러 피드백을 확인한다. **문제 전체와 출력 규칙 보기**에서 입력·출력 조건과 원문도 볼 수 있다. 저장한 `main.py`를 채점하려면 시연 탭 상단에서 방금 공개한 과제를 선택하고 **학생 실습 → 브라우저에서 수령하기 → Python 파일 가져오기**를 사용한다.
6. 과제 상세에서 **학생 포털에 배포**를 선택한다. 시연 탭에서 **학생 실습 → 학생 웹에서 직접 수령하기**를 펼친다. 학생 비밀번호를 복사하고 **선택한 과제 열기**를 누른다. 학번 990003으로 로그인한 뒤 **연습 ZIP 받기**로 같은 과제를 받는다. Mac 시연 서버의 주소는 이 컴퓨터에서만 열린다.
7. **연습 ZIP 배포 중단**을 선택한 뒤 학생 페이지에서 **과제 새로고침**을 누른다. 연습 ZIP은 사라지고 수령 코드 발급은 유지된다. 이 설정과 실제 학교 수업의 [배포 절차](../operations/instructor-web-mvp.md#python-과제를-학생-포털에서-연습하게-하기)를 구분해 설명한다.
8. **배포에는 학생용 연습 ZIP만 사용한다.** 교수자용 등록 자료 전체에는 정답과 비공개 테스트가 들어 있다. 시연용 수업은 종료할 때 지워지므로 다음에도 사용할 과제는 종료 전에 교수자용으로 따로 저장한다.

배포한 파일은 인터넷 없이 열리므로 마감, 숨김, 보관 후에도 학생 PC에 남아 있다. 학생 포털에서 다시 받으면 최신 설명을 확인할 수 있다. 변경 사유, 작성자와 과거 설명은 연습 ZIP에 포함하지 않는다. 시연 탭에서 과제 설명을 수정하면 학생 편집기의 설명을 다시 불러온다. 지정한 연습 예제와 편집 중인 코드는 유지된다. 교내 운영 서버에서는 [설치 파일과 점검 절차](../../examples/python-workshop/browser/README.md#과제별-연습-zip-설치와-확인)를 참고한다.

### R9.7 브라우저에서 직접 수정하고 채점하기

학생에게 배포할 자료를 고르는 과정을 먼저 보여주려면 [교수자 1분 시연](../operations/python-delivery-signatures.md#교수자-1분-시연)을 사용한다. 연습용 서명으로 원본과 한 바이트가 바뀐 실습 파일을 구분할 수 있다.

교수자에게는 **`Autograde-Python-Workshop-R9.7.zip`**을 전달한다. 새 폴더에 모두 풀고 `START.html`을 연다. 학생에게는 **`public/Signal-Practice.html` 한 파일만** 전달한다. 교수자 자료에는 정답과 비공개 테스트가 들어 있다.

**설치 없이 5분간 살펴보기.** 학생용 신호 기록 연습에서 정답을 예상한 뒤 연속 수신 시간을 확인한다. 학생 화면 공유를 중단하고 **제출별 코드와 피드백 보기**를 연다. 0점, 60점, 100점에서 각각 무엇이 달라졌는지 살펴본다. 이 제출 화면은 합성 수업을 기록한 자료다.

**직접 코드를 고쳐 채점하기.** Apple Silicon Mac에 Git과 Python 3.12 arm64, Docker Desktop의 로컬 Linux 엔진 및 containerd 이미지 저장소를 준비한다. `private/Autograde-Python-Offline-macOS-arm64.zip`을 새 폴더에 따로 풀고 `Start.command`를 연다. 터미널은 열어 둔다. 학교 서버 접속이나 학생 IDE 설치가 필요 없다.

1. **학생 실습 → 첫 답안 제출**을 누른다. 60점이 공개되면 31분에 0원으로 계산된 이유를 확인한다.
2. **직접 수정해 채점하기**를 눌러 방금 제출한 `main.py`를 연다. `blocks = extra_minutes // 10`을 `blocks = (extra_minutes + 9) // 10`으로 바꾼다. 수정본을 제출하기 전에는 직전 점수라는 안내가 나온다.
3. **수정 답안 재제출**을 누른다. 이번 100점과 이전 최고 60점, 통과한 테스트 5개를 확인한다. **결과 분석**에서 여전히 테스트 3에서 실패한 990002의 코드를 확인한다.
4. 같은 수업의 탭을 닫았다면 터미널에서 `R`과 Enter를 누른다. **브라우저 실습 이어가기**로 마지막 접수본을 확인한다. 제출 전 수정은 탭을 닫으면 사라진다.
5. **시연 끝내기**로 임시 수업을 삭제한다. 내려받은 자료와 클립보드에 남은 내용은 별도로 정리한다.

학생용 시작 코드에서 처음부터 풀려면 첫 답안을 제출하기 전에 **직접 작성해 채점하기**를 선택한다. 편집기로 전환하면 이 과제의 다른 탭에서도 준비된 답안 제출을 막는다. 빠른 시연을 유지하려면 편집기로 전환하지 않고 준비된 두 답안을 사용한다. 오류 위치가 표시되면 해당 행으로 이동할 수 있다. 편집을 시작하면 이전 코드에 대한 이동 버튼을 숨긴다.

| 2026년 12월 16일 확인한 자료 | SHA-256 |
| --- | --- |
| 교수자용 ZIP | `070ca8de62ac06cdf4b47f89664cc134fd8cb3f43348fd85ffbc3b1347134597` |
| 내부 Mac 실습 ZIP | `94aab4b74cab22ca1b12eb0d7d2d82ac7d1e6c2f1d48d55fd10699893f2da42f` |
| 학생용 HTML | `f4e82ca506db0c26bac2935a05a196f2348ec1c2595d12b9bb70895a64264029` |

R9.7은 교수자 시연 묶음의 버전이다. Mac 실습은 R9.6 서버를 사용한다. [60명 성능 비교](python-https-acceptance.md#r96-python-동시-제출-비교)는 별도 시험이며, 이전 Ubuntu 평가 기록과 IDE 버전은 변경되지 않았다. 외부 배포 서명과 기관의 실제 수업 인수 시험은 별도다.

**재생성과 검증.** 아래 예시는 Bash에서 실행한다. `PRESENTER`와 `EVALUATION`에는 아래 R9.5 원본 ZIP 두 개를, `LIVE`와 `REPORT`에는 검증한 Mac ZIP과 `Autograde-Python-Performance-R9.6.html`을 지정한다. `QA`는 Playwright가 설치된 Python 3.12다. 출력은 새 경로를 사용한다.

```bash
files=(--presenter "$PRESENTER" --evaluation "$EVALUATION" --live-mac "$LIVE" --performance-report "$REPORT")
zip=Autograde-Python-Workshop-R9.7.zip
python3.12 -IB examples/python-workshop/build_faculty_workshop.py "${files[@]}" --output "$zip"
"$QA" -IB tests/isolated/verify_python_workshop.py "${files[@]}" --archive "$zip" \
  --sha256 070ca8de62ac06cdf4b47f89664cc134fd8cb3f43348fd85ffbc3b1347134597
```

### R9.5 교수자 수업 시연과 학생용 연습

교수자에게는 **`Autograde-Python-Workshop-R9.5.zip` 한 개**를 전달한다. 기존 교수자 실습 파일과 운영 시험 보고서, 학생용 연습이 함께 들어 있다. 새 폴더에 모두 풀고 `START.html`을 연다. 시연을 위해 서버 계정이나 IDE를 설치할 필요가 없다. 수업 중에는 아래 첫 번째 탭만 프로젝터에 표시한다.

| 시간 | 열 화면 | 해 볼 일 |
| --- | --- | --- |
| 0~2분 | 학생용 연습 열기 | 신호 75, 80, 20, 99에서 3초와 2초를 차례로 선택한다. 연속 시간과 최고 기록을 대조한 뒤 IDE와 같은 예제 1과 2에서 70과 69의 차이를 확인한다. |
| 2~5분 | 학생 화면 공유를 멈춘 뒤 교수자 시연 열기 | 0점, 60점, 100점 제출을 비교한다. 마지막 답안의 8~9행에서 무엇을 고쳤는지 확인한다. |
| 추가 실습 | Mac 실습 시작 안내 | Apple Silicon Mac에서만 진행한다. `private` 안의 오프라인 실습 ZIP을 새 폴더에 풀고 `Start.command`로 출제와 격리 채점을 실행한다. 아래에 순서가 있다. |
| 운영 상담 | 기관 설치 시험, Ubuntu 40명, Mac 60명 | 합성 수업으로 측정한 접수·채점 시간, 재제출, 갱신과 복귀 기록을 확인한다. |

**학생에게는 `public/Signal-Practice.html` 한 파일만 전달한다.** 이 파일에는 공개 예제와 `main.py` 시작 코드가 들어 있다. 브라우저에서 네트워크 연결 없이 실행하며 답을 전송하거나 저장하지 않는다. 연습을 마치고 점수를 받으려면 학생 포털에서 과제를 수령하고 IDE로 공식 제출한다. 전체 ZIP과 `private` 폴더는 정답과 비공개 테스트를 포함한다.

| 파일 | SHA-256 |
| --- | --- |
| 교수자 수업 시연 ZIP | `18b536d463858acaab7e94b52f59180f58d47b54c4339286f4b270a1bdee8f02` |
| 학생용 연습 HTML | `f4e82ca506db0c26bac2935a05a196f2348ec1c2595d12b9bb70895a64264029` |

교수자 자료가 없는 환경에서도 저장소에서 학생용 파일만 만들 수 있다. 아래 명령은 기존 파일을 덮어쓰지 않는다.

```sh
python3.12 -IB examples/python-workshop/build_faculty_workshop.py --student-only --output Signal-Practice.html
```

개발자는 저장소 루트에서 `PRESENTER`에 아래 원본 교수자 ZIP 경로, `EVALUATION`에 [기관 평가판 ZIP](python-institution-install.md#r95-기관-평가판으로-동시-제출-확인) 경로를 지정한다. 두 원본의 검사값을 확인한 뒤 새 경로에서 실행한다. 두 번째 명령에는 Playwright와 Chrome이 필요하다. 다섯 화면 너비, 시작 화면 링크 6개, 새 탭 분리, 학생용 파일만 복사한 뒤 키보드로 문제 풀기, 시작 코드 다운로드를 확인한다.

```sh
python3.12 -IB examples/python-workshop/build_faculty_workshop.py \
  --presenter "$PRESENTER" --evaluation "$EVALUATION" --output Autograde-Python-Workshop-R9.5.zip
python3.12 -IB tests/isolated/verify_python_workshop.py \
  --presenter "$PRESENTER" --evaluation "$EVALUATION" --archive Autograde-Python-Workshop-R9.5.zip \
  --sha256 18b536d463858acaab7e94b52f59180f58d47b54c4339286f4b270a1bdee8f02
```

### R9.5 제출별 코드와 피드백

**교수자와 3분간 살펴볼 때**는 `Autograde-Python-Feedback-R9.5.html`을 브라우저에서 연다. 교수자용 ZIP을 받았다면 새 폴더에 풀고 `START-HERE.html` → **02 교수자 시연 열기**를 누른다. 합성 학생의 실제 채점 결과를 담은 파일이다. 인터넷이나 설치가 필요 없으며 코드를 실행하거나 전송하지 않는다. **마지막 제출과 교수자 ZIP에는 정답이 들어 있으므로 학생에게 전달하지 않는다.**

| 교수자 조작 | 학생에게 설명할 내용 |
| --- | --- |
| 1차 제출에서 `main.py:1:8` 클릭 | 첫 줄에서 콜론을 빠뜨렸다. 실행 전 문법 검사에서 중단돼 테스트 5개는 미검사로 남았다. |
| 2차 제출에서 **3초**와 **2초** 선택 | 매초 70 이상이면 성공이다. `75 80 20 99` 중 성공은 세 번이지만 20에서 끊기므로 가장 긴 연속 성공은 2초다. 60점 답안의 테스트 4와 5를 확인한다. |
| 3차 제출에서 8~9행과 테스트 4, 5 확인 | 현재 길이를 0으로 되돌려도 최고 기록은 유지한다. 이번 점수는 100점, 이전 최고점은 60점이다. 2차를 다시 누르면 당시의 코드와 힌트가 돌아온다. |

**직접 제출하고 채점할 때**는 Apple Silicon Mac에 Git, Python 3.12 arm64, Docker Desktop과 로컬 Linux 엔진을 준비한다. 안쪽 `Autograde-Python-Offline-macOS-arm64.zip`을 새 폴더에 풀고 `Start.command`를 실행한다. 학생 IDE를 함께 시연할 때는 아래 R9.2b의 별도 앱과 시작 절차를 따른다.

1. **과제 관리 → 새 과제 등록 → Python 실습 선택 → 02 가장 긴 연속 수신 기록 → 이 실습으로 초안 만들기**에서 검증하고 공개한다. 파일로 등록하는 경우 `Python-Lessons-Teacher.zip` 안의 `02-signal-all.zip`을 사용한다. 같은 과제를 두 번 등록할 필요는 없다.
2. 시연용 학생 화면에서 새 과제를 선택한다. 문법 오류를 만들려면 첫 줄에 `if True`, 둘째 줄에 네 칸 들여 쓴 `print(1)`을 넣고 제출한다. 채점 완료 후 `02-signal-all.zip` 안의 `negative.zip`, `solution.zip`에서 각각 `main.py` 내용을 복사해 순서대로 제출한다.
3. 교수자 결과에서 **코드·이력 보기**를 연다. Next.js 화면에서는 **이력·코드 확인**이다. **제출 이력·코드 비교**에서 시각을 확인하고 **#2 제출**을 눌러 당시 원본과 학생에게 공개된 항목을 대조한다. 특정 테스트에서 들어오면 해당 항목으로 이동한다. 점수만 공개한 과제, 대기 중인 제출, 원본을 확인할 수 없는 기록에는 다른 시도의 힌트를 표시하지 않는다.

| 2026년 12월 16일 교수자 자료 | SHA-256 |
| --- | --- |
| `Autograde-Python-Feedback-R9.5.html` | `38cd750501806eab7f9e210725ac6c4211c57d4f43ae44004ae9211c1d0c3efe` |
| `Autograde-Python-Presenter-0.5.34-R9.5.zip` | `63973c4a92025136348b14072f15df260693a9d524edb0282d52fe508f18c213` |
| 안쪽 실습 ZIP | `3efe417a6d4f19d2e08fc04e48b433b7b914de309228b448d44fca3f40fa9519` |

**재현 시험**. 저장소 루트에서 Chrome과 Playwright가 준비된 시험 환경을 사용한다. `IMAGE`는 승인한 격리 채점 이미지와 다이제스트, `PRESENTER`는 위 교수자 ZIP의 경로다. 시험을 위해 만든 빈 임시 경로만 `--basetemp`로 지정한다. 생성기는 지정된 합성 결과와 예제 코드의 검사값을 대조한다. 실제 학생의 제출 파일은 사용하지 않는다.

```sh
qa_dir=$(mktemp -d)
python -m pytest -q tests/isolated/test_python_lesson_bank.py \
  --basetemp "$qa_dir/run" --python-editor-browser chrome --isolated-grading-image "$IMAGE"
python3.12 -IB examples/python-workshop/build_feedback_walkthrough.py \
  --record "$qa_dir"/run/test_signal_syntax_error_parti[0-9]/lesson-results.json \
  --output "$qa_dir/Autograde-Python-Feedback-R9.5.html"
python -m pytest -q tests/isolated/test_python_offline_kit.py -k presenter \
  --python-presenter "$PRESENTER" \
  --python-presenter-sha256 63973c4a92025136348b14072f15df260693a9d524edb0282d52fe508f18c213
```

기관용 포털은 [R9.5 설치 및 복귀 시험](python-institution-install.md#r95-제출별-피드백-보존)을 참조한다.

### R9.3 파이썬 실습 선택과 재제출

**설치 없이 3분 소개**. `Autograde-Python-Lesson-R9.3.html` 하나를 브라우저에서 연다. 네 장면은 합성 수강생 한 명의 실제 채점 기록으로 만들었다. 화면 속 링크는 캡처다. 장면 버튼이나 방향키로 이동한다. 수업 중에는 3번째 장면에서 잠시 멈추고 “80, 20, 90, 90 중 70 이상인 값은 세 개인데 가장 길게 이어진 시간은 몇 초인가요?”라고 묻는다. 마지막 장면에서 학생이 고친 두 항목을 확인한다.

**직접 채점**. 교수자 전용 `Autograde-Python-Presenter-0.5.34-R9.3.zip`을 새 폴더에 풀고 `START-HERE.html`을 연다. 비공개 채점 자료와 정답이 들어 있으니 학생에게 공유하지 않는다. 이 ZIP에는 위 4장면 파일과 별도로 R9.2의 마감 직전 접수·채점 5장면이 들어 있다.

1. Apple Silicon Mac에 Git, Python 3.12 arm64, Docker Desktop의 로컬 Linux 엔진과 containerd 이미지 저장소를 준비한다. 안쪽 `Autograde-Python-Offline-macOS-arm64.zip`을 새 폴더에 풀고 `Start.command`를 실행한다. 학생 IDE를 함께 사용하면 아래 R9.2b와 같은 앱 및 점검 도구를 사용해 `Start-IDE.command`를 선택한다. 두 실행기는 동시에 실행하지 않는다.
2. **과제 관리 → 새 과제 등록 → Python 실습 선택**에서 **02 가장 긴 연속 수신 기록**을 펼친다. 예제 입력에서 처음 세 값이 70 이상이라서 출력이 3이다. **이 실습으로 초안 만들기**를 누른다. 별도 파일 업로드가 필요 없다. 정답 100점과 오답 60점을 검증한 뒤 공개한다.
3. [교수자 실습 순서](python-instructor-evaluation.md#새-실습을-선택해-수업을-진행하기)대로 새 과제를 수령한다. 브라우저의 학생 역할은 시연용이다. 실제 수업의 학생은 IDE에서 진행한다. 제출 예시는 `Python-Lessons-Teacher.zip`의 안내를 참고한다.
4. 첫 제출은 `if True` 뒤에 콜론이 없는 문법 오류로 0점이다. 교수자 화면의 **실행 전 점검 실패 1명 보기**에서 해당 학생의 코드와 이력을 확인한다. 60점 답안으로 재제출하면 이 조건의 학생은 0명이고 테스트 4와 5가 실패한다. 마지막 답안에서는 두 항목 모두 통과한다. 학생의 이번 점수는 100점, 이전 최고점은 60점이다.

**2026년 12월 16일 확인 범위**. Apple Silicon Mac, Chrome과 Docker에서 내장 실습 등록·공개, 합성 학생의 수령·다운로드와 3회 제출, 교수자 명단 변화를 확인했다. 학생 제출에는 IDE가 사용하는 API를 사용했다. 직접 과제를 작성하는 브라우저 시험도 통과했다. 4장면 HTML은 오프라인 Chrome에서 320, 390, 820, 1380px 폭으로 확인했다. [기관 설치와 프로그램 복귀](python-institution-install.md#r93-실습-초안-복귀-시험)는 별도 시험이다.

| 전달 또는 조립 항목 | SHA-256 |
| --- | --- |
| 4장면 HTML | `121dde5069dad3f8347a01173315e2f1aa5163dc719da94f31616a3e32827531` |
| 교수자 ZIP | `908bb9b270c7e20cb890ad483677bccfc28ebb2e34cc924955a90fefa197033c` |
| 안쪽 오프라인 ZIP | `5adc60b5b21ad4fa353649d1c3e997715e647372e273dfe9a6f3d1a43c95cc78` |
| 조립 원본 SHA256SUMS | `49178bc22e71323699714e70aec086c8d45992ad96d91775ba217b85f5e1b668` |

**재검증**. `IMAGE`에 시험용 채점 이미지 주소와 고정 다이제스트를 지정한 뒤 아래 명령을 실행한다. `tests/isolated/test_python_lesson_bank.py`가 임시 시험 폴더에 만든 `selection.png`, `precheck.png`, `partial.png`, `fixed.png`만 검토한다. 캡처가 달라지면 실제 학생 정보나 비공개 입력이 섞이지 않았는지 검토한 뒤 새 검사값을 기록한다.

```sh
python -m pytest -q tests/isolated/test_python_lesson_bank.py \
  --python-editor-browser chrome --isolated-grading-image "$IMAGE"
python3.12 -IB examples/python-workshop/build_receipt_walkthrough.py --lesson \
  --screenshots "$CAPTURES" --manifest-sha256 83e42bcefea5626c9597b90aa456962a854206f7c6f3e1e768a8c6dc16491775 \
  --output Autograde-Python-Lesson-R9.3.html
```

### R9.2b 학생 IDE를 함께 시연할 때

**2026년 12월 16일 내부 시연용**. Apple Silicon Mac에서 시연한다. 5장면 소개는 아래 R9.2 HTML을 그대로 사용한다. Python을 직접 채점할 때는 교수자용 `Autograde-Python-Presenter-0.5.34-R9.2b.zip`을 연다. 화면에 표시되는 수업 판본은 R9.2다. 2b는 같은 수업에 새 Mac IDE와 점검 도구를 연결한 파일명이다. 이전 Mac ZIP에는 빌드 계정의 경로가 남아 있으므로 전달하지 않는다. 교수자 ZIP에는 비공개 채점 자료가 있다.

1. 교수자 ZIP을 새 폴더에 풀고 `START-HERE.html`을 연다. **웹 시연만 진행할 때**는 IDE를 설치할 필요가 없다. 안쪽 실습 ZIP을 별도 폴더에 모두 풀고 Git, Python 3.12 arm64와 Docker Desktop을 준비한다.
2. **학생 IDE를 보여 줄 때**는 아래 검사값에 맞는 `Autograde IDE.app.zip`을 따로 풀고 교수자 ZIP 안의 `Autograde-Mac-Check-0.5.34.zip`도 푼다. `mac-check` 폴더와 앱을 나란히 둔다. 기존 점검 도구와 섞지 않는다. 앱은 로컬 임시 서명판이다. macOS가 차단하면 중단하고 서명된 기관용 앱을 요청한다.
3. `mac-check/check-macos-classroom.command`를 실행한다. 기본 3/3은 앱 무결성, 학생 IDE, 내장 Python을 뜻한다. 시험 서버 연결은 별도 점검이다. 실습 ZIP의 `Start-IDE.command`를 더블클릭해 새 앱을 선택한다. 웹만 시연할 때는 `Start.command`를 실행한다. 학생에게 공유하는 화면에는 교수자 도구와 수령 코드를 노출하지 않는다. [Ubuntu 설치와 좌석 교대](python-ubuntu-trial-r92.md)는 별도 절차다.

| 파일 | SHA-256 |
| --- | --- |
| R9.2b 교수자 ZIP | `e397ab4c1ba5db262fbbc2443abe7990303a49b5844691c223ea2e8078744b53` |
| Mac arm64 앱 ZIP | `56ecd9c76a2c8d15bf1ba856c8bd41fb84a412e4fa35558c4739671c92341054` |
| 교수자 ZIP 안의 Mac 점검 ZIP | `fdd1666e8c3068afa6a108bb5703731d8fc8cbcc98a8ee45a96de446f0ea36c5` |
| 조립용 목록 | `401445cd177c7e167f2fd7c6752b4fbb9d2ebef93210a4b37a2d2a5776649c40` |

**교수자 ZIP 검증**. R9.2b 파일에서 모든 항목의 SHA-256, 첫 안내 화면에 표시한 앱 검사값, 안쪽 진단 도구의 서명 검사값을 대조했다. Apple Silicon Mac에서 Chrome과 Docker Desktop으로 오프라인 시작·반복 실행, 교수자 시연 화면, 과제 가져오기와 실제 채점 피드백 시험 3개가 통과했다. 재조립할 때는 아래 R9.1 명령을 사용하되 R9.2 조립 원본에서 앱 ZIP과 점검 ZIP을 위 표에 맞게 교체하고 조립 목록과 결과 해시도 표의 값으로 바꾼다.

**검증한 범위**. 설치본을 ZIP에서 새로 풀어 서명과 실제 창 열기, 임시 서버 주소, 중복 실행과 실습 중 종료 요청 거절, 정상 종료 후 정리를 확인했다. 별도 내장 Node 시험에서 두 합성 학생이 각각 두 버전을 저장하고 최신 버전을 복원했다. 강제 종료 후 정리와 내보낸 파일 보존을 확인했다. 별도 앱 시험에서는 일반 확장과 CLI의 VSIX 설치, 잘못된 검사값이 거절됐고 내장 확장의 검증된 시험 설치가 성공했다. 학교 계정과 기관망은 사용하지 않았다.

**빌드 시 확인**. `ide/code-oss/package-macos.mjs`에서 준비한 앱 복사본만 수정한다. 공통 패키지 목록에서 node-gyp 중간 파일 194개를 제외했다. Mac 앱에서 소스 주소 주석 4개를 지우고 로컬에서 링크한 네이티브 파일 14개의 디버그 심벌을 제거해 임시 서명했다. ZIP의 전체 파일에서 빌드 계정 홈 경로를 검색한 결과는 이전 144개, 새 파일 0개였다. 이 결과를 모든 개인정보 검사나 Apple 공증으로 해석하지 않는다. 새로 빌드하면 앱과 점검 도구의 검사값을 함께 갱신하고 [구성요소 대조](../operations/python-license-review.md)도 다시 진행한다.

### R9.2 마감 직전의 재제출

**설치 없이 소개할 때**는 `Autograde-Python-Receipt-R9.2.html`을 브라우저에서 연다. 학생의 재제출 접수, 교수자가 확인한 대기 상태, 마감 후에도 유지된 접수, 이번 100점과 이전 최고 60점, 별도 40명 동시 제출 순서로 진행한다. 화살표 키로 넘기거나 PC와 모바일 화면을 바꿔 본다. 합성 수업에서 캡처한 화면으로 구성했으며 실제 서버로 자료를 보내지 않는다.

**실제로 Python을 채점해 볼 때**는 교수자에게만 `Autograde-Python-Presenter-0.5.34-R9.2.zip`을 전달한다. Apple Silicon Mac에 Python 3.12 arm64, Git과 Docker Desktop을 준비한다. 압축을 풀어 `START-HERE.html`을 열고 안쪽 `Autograde-Python-Offline-macOS-arm64.zip`도 별도 폴더에 모두 풀어 `Start.command`를 실행한다. 정답과 비공개 테스트를 포함하므로 이 ZIP을 수강생에게 전달하지 않는다.

1. **990003 학생으로 실습하기 → 첫 답안 제출**에서 접수 시각과 번호를 확인한다. 60점이 공개되면 무료 30분을 초과한 1분의 요금을 확인한다.
2. **수정 답안 재제출**을 누른다. 이번 점수가 확정되기 전에 앞선 60점이 이번 결과로 표시되는지 살펴본다. 새 결과가 100점, 이전 최고점이 60점인지 확인한다.
3. 아래 R9.1의 테스트 3 비교와 정산까지 진행한다. 시연을 종료하면 임시 수업이 삭제된다. 이 Mac 실습에는 별도 IDE나 기관용 Next.js 서버가 필요하지 않다. Next.js 화면은 위 HTML에서 볼 수 있다.

| 2026년 12월 16일 확인한 시험 파일 | SHA-256 |
| --- | --- |
| 5장면 HTML | `cf060625c3fe27eaa2112304fc8570af65fd219d026b4930cd8bd74148a56539` |
| 교수자 ZIP | `e0f986bd10f13c49bec19017911f0973f24a4c4e544de9bcbe1a4a90e274bd80` |
| 안쪽 Mac 실습 ZIP | `02ee5c620e615419cf50c903f1f55ba176a287d849cbcb265cb759b7b3e564b2` |
| 교수자 ZIP 조립용 목록 | `838048e62423810bcb8987a15449b722fe9143446f429f40831dd2069d83c738` |

**다시 만들기**. [합성 수업 캡처 절차](python-https-acceptance.md#r92-채점-대기와-결과-공개)를 실행한 뒤 40명 결과와 화면 9개를 검토한다. `shots`는 검토한 시험 폴더를 가리킨다. 각 파일명 앞에는 SHA-256과 공백 두 칸을 기록한다. 검토했던 목록의 SHA-256을 `PIN`에 넣는다. 위 판본의 값은 `d98bfcfed19c93d98172052edd5436ea58d2a0d57775acd0987bbac374a34deb`이다. 새 화면은 새로 검토한다.

```sh
(cd "$shots" && shasum -a 256 faculty-class.png faculty-queued-*.png \
  student-after-deadline-*.png student-published-*.png student-queued-*.png | LC_ALL=C sort -k2) > reviewed-screens.txt
shasum -a 256 reviewed-screens.txt
python3.12 -IB examples/python-workshop/build_receipt_walkthrough.py \
  --screenshots "$shots" --manifest-sha256 "$PIN" --output Autograde-Python-Receipt-R9.2.html
```

교수자 ZIP은 아래 R9.1 재구성 명령에서 경로의 판본을 R9.2로 바꾸고 위 조립용 목록과 교수자 ZIP의 검사값을 각각 사용한다. 같은 버전의 IDE ZIP과 8단계 자료를 사용하며 서버 wheel은 [R9.2 설치본](python-institution-install.md#r92-접수와-채점-진행-확인)과 같다.

### R9.1 재제출 비교 실습

R9.1 교수자용 파일은 **`Autograde-Python-Presenter-0.5.34-R9.1.zip`**이다. 전체를 풀고 `Autograde-Python-0.5.34/START-HERE.html`을 연다. 수업에서 학생에게는 연습 또는 수업 설명 탭만 공유한다. 정답과 비공개 테스트를 포함한 ZIP은 교수자만 사용한다.

1. **설치 없이** 시연할 때는 아래 8단계 안내를 따른다. 시연 화면은 검토한 R9.0 기록을 그대로 사용한다.
2. **실제 채점**은 Apple Silicon Mac, Python 3.12 arm64, Git과 Docker Desktop에서 시험했다. 안쪽 `Autograde-Python-Offline-macOS-arm64.zip`을 새 폴더에 모두 풀고 `Start.command`를 실행한다. IDE 없이도 이 수업의 브라우저에서 제출할 수 있다.
3. 990003 학생으로 첫 답안 60점과 수정 답안 100점을 확인한다. **수업 결과 분석하기 → 테스트별 학습 현황 → 테스트 3 → 실패 → 통과 2명**에서 990001과 990003을 확인한다. 현황으로 돌아와 실패한 1명의 답안에서 31분을 처리하는 코드를 찾는다. [담당 교수자와 진행하는 실습](python-instructor-evaluation.md#재제출-뒤에도-설명이-필요한-항목-찾기)을 참고한다.
4. 교수자가 직접 만든 과제는 시연 종료 전에 등록 자료 전체 ZIP을 받아 둔다. 시연을 종료하면 임시 수업과 제출 이력이 사라진다.

| 검증 대상 | SHA-256 |
| --- | --- |
| 교수자 ZIP | `dbaa5b3ee3b2ca0abb3a5c71ccc161fbbe47ae40f40683d691e70d76f1166124` |
| 안쪽 Mac 실습 ZIP | `7f285318aefff3fd3df579cfcd6689b1f6dfdb56b852810c0058d355c5f31c9f` |
| 기관용과 동일한 서버 wheel | `f4e6ca9b8c522109d0aeaa7e82007267dba07a71cd8e26954c9628db2d46488a` |
| 조립용 원본 목록 | `3ecba6b517b0a977a6b2f5f5a5410791be252525d3ff93fae677e2e20c0882da` |

2026년 12월 16일 최종 ZIP의 파일과 링크를 대조했다. Chrome에서 오프라인 연습과 8단계 시연, 수업 탭 다시 열기, 두 학생의 수정 결과와 나머지 한 명의 실제 코드, 추가 문제 가져오기와 피드백, 재제출과 기대 점수 수정, 종료를 확인했다. 실습 ZIP에 기관용 Next.js 포털과 IDE 앱은 포함되지 않는다.

재구성할 때는 R9.0 기관 평가판의 검증된 8단계 HTML과 같은 IDE 설치본, 진단 도구, 연습·수업 설명·예제와 원본 이미지 세 장을 사용한다. 아래 `dir`은 검토한 입력 파일과 SHA256SUMS만 준비한 새 작업 폴더다. Mac 키트는 해당 서버 원본에 포함된 wheel을 사용한다. 새 버전이나 안내서를 변경한 경우 입력 검사값을 다시 검토한다.

```sh
python3.12 -IB examples/python-workshop/build_presenter.py --release "$dir/0.5.34" \
  --manifest-sha256 3ecba6b517b0a977a6b2f5f5a5410791be252525d3ff93fae677e2e20c0882da \
  --output "$dir/Autograde-Python-Presenter-0.5.34-R9.1.zip"
python3.12 -m pytest -q tests/isolated/test_python_offline_kit.py \
  --python-presenter "$dir/Autograde-Python-Presenter-0.5.34-R9.1.zip" \
  --python-presenter-sha256 dbaa5b3ee3b2ca0abb3a5c71ccc161fbbe47ae40f40683d691e70d76f1166124 \
  --python-editor-browser chrome --python-offline-wheel "$dir"/0.5.34/teacher/*.whl \
  --python-offline-payload "$PAYLOAD"
```

### R9.0 설치 없이 진행하는 5분 시연

**첫 상담에는 `Autograde-Python-Classroom.html` 하나만 전달한다.** 파일을 내려받아 Chrome으로 연다. 네트워크와 계정 없이 진행할 수 있다. 1~6단계는 모의 수업이고 7~8단계는 실제 설치 시험에서 얻은 합성 데이터다. 실제 Python 코드를 채점하려면 위 [R9.1 교수자용 Mac 키트](#r91-재제출-비교-실습)를 사용한다.

| 시간 | 화면 | 교수자가 직접 해 볼 일 |
| --- | --- | --- |
| 0~1분 | 01 오답 검증 | 두 정수의 합에서 양수 테스트만 맞은 답안의 배점을 확인한다. 기대 점수 0을 60으로 바꾸고 **다시 검증**을 누른다. 이 값은 과제의 예제 검증에만 쓰인다. |
| 1~2분 | 02 제출 전 연습 · 03 과제 수령 | 캠퍼스 자전거 대여료 문제에서 30분과 31분의 출력을 예상하고 답을 펼친다. 수업 공지에서 학생이 문제를 찾는 과정을 살펴본다. |
| 2~4분 | 04 제출과 정산 · 05 오답 피드백 · 06 수업 설명 | 오답 제출 후 교수자와 학생 화면을 비교한다. 재제출과 학기 정산에서 이번 점수와 최고점을 구분한다. 학생과 함께 볼 힌트를 선택한다. |
| 4~5분 | 07 갱신과 복귀 · 08 동시 제출 | 확인 목록을 펼친다. Ubuntu 40명과 Mac 60명을 따로 선택해 접수 시간과 결과 대기 시간을 확인한다. |

좁은 화면에서는 상단의 단계 선택을 사용한다. 시연을 다시 시작하려면 파일을 새로 고친다. 첫 화면에서 입력한 값을 서버에 저장하지 않는다. 2026년 12월 16일 Chrome 오프라인 시험에서 화면 폭 320·390·1280px, 밝은 테마와 어두운 테마, 키보드 조작과 잘못된 기대 점수 수정을 확인했다.

검증한 HTML의 SHA-256은 `782e6b21e1b013018ab0ff92fdbb11d52d4f09f873e2749b9bdfee1d2434becd`이다. 아래 예시의 `dir`에는 [R9.0 기관 평가판](python-institution-install.md#r90-기관-평가판)을 풀고 `0.5.34` 하위 폴더에는 교수자용 ZIP의 `Python-Demo.html`, `Python-Lesson.html`, `Python-Practice.html`, `Python-Preview.html`을 둔다. 새 시험 기록은 검토한 후 도구에서 원본 검사값을 갱신한다.

```sh
dir="$PWD/build/python-class-demo/institution-r9.0/verified"
python3.12 -IB scripts/build_python_walkthrough.py --release R9.0 \
  --lessons "$dir/0.5.34" --evaluation "$dir" --output "$dir/Autograde-Python-Classroom.html"
AUTOGRADE_WALKTHROUGH_DIR="$PWD/build/python-class-demo" \
  python3.12 -m pytest -q tests/isolated/test_python_faculty_tour.py --python-editor-browser chrome
```

### R9.0 첫 제출 전 연습과 기대 점수 수정

[직접 채점하는 시연](python-instructor-evaluation.md#교수자가-먼저-진행하는-5분-수업)에는 `Autograde-Python-Presenter-0.5.34-R9.0-Teaching.zip` 한 개를 사용한다. 압축을 모두 풀고 `START-HERE.html`을 연다. **연습 예제 열기 → 교수자 시연 열기 → 수업 설명 열기** 순서로 진행한다. 학생과 공유할 때는 연습이나 설명 탭만 선택한다. 이 ZIP은 정답과 비공개 테스트가 들어 있는 교수자 전용이다.

| 전달 또는 검증 대상 | SHA-256 |
| --- | --- |
| 교수자 ZIP | `c03477c940dc5a13b40cb963a48f476838856caac5d7c3981b8a59adfc546de3` |
| `Python-Practice.html` | `d71ea6c8e9638f0336d8dbda841b5a9912a1f7bbeec4a2988433b7bf13354bbc` |
| `Autograde-Python-Offline-macOS-arm64.zip` | `23cbace8f3d688157a7f60e1f79de91297889cd3023bc27719db19977b6101fb` |
| 조립용 원본 목록 | `48729eee10e1c1e89efec005c111d032af99942aca9a5dd680ffaac86c146aa5` |

2026년 12월 16일에 압축을 푼 13개 파일을 내부 목록과 대조했다. 네트워크를 끈 Chrome 컨텍스트에서 안내 페이지의 링크와 320·375·780·1350px 배치를 확인했다. 세 개의 연습 예제에서 답을 펼치고 버튼과 방향키로 예제를 바꾸면 출력이 가려졌다. 여섯 탭은 검토한 R8.9 모의 수업과 시험 기록을 그대로 사용한다. R9.0은 새 연습 화면과 실제 Mac 채점 키트를 짝으로 검증한다.

실제 채점은 Apple Silicon Mac과 Python 3.12 arm64, Git, Docker Desktop으로 시험했다. 안쪽 오프라인 ZIP을 별도 폴더에 모두 풀고 `Start.command`로 실행한다. 첫 제출 후 시연 탭을 다시 열어 같은 수업에 복귀했고, 추가 과제 ZIP에서 `02-signal-all.zip`을 가져와 첫 제출의 피드백과 재제출 점수를 대조했다. 이 키트에는 기관용 Next.js 포털과 학생 IDE를 포함하지 않는다.

같은 시연 ZIP의 `signed-sum-all.zip`으로 안내서 3단계를 시험했다. 오답 기대 점수 0점과 실제 60점의 차이를 확인하고 입력란에서 60점으로 고쳤다. 다시 검증해 학생 화면을 확인하고 공개한 뒤 첫 제출 전 예제에서 입력 `2 3`과 출력 `5`가 보였다. 비공개 입력과 제목은 포함되지 않았다. 기관 설치 파일과 점검 도구, 연습 HTML, 오프라인 ZIP, 교수자 ZIP을 별도 폴더에 다시 만들어 원본과 바이트 단위로 대조했다.

**재구성**할 때는 기존 R8.9 원본을 새 작업 폴더에 복사한 후 서버 wheel과 오프라인 ZIP을 함께 교체한다. 아래 첫 명령이 만든 연습 파일까지 원본 목록에 넣고 변경한 파일을 검토한다. 같은 소스로 다시 만들 때에만 위 원본 목록 검사값을 사용한다.

```sh
python3.12 -IB scripts/build_python_lesson.py --practice --output "$dir/0.5.34/Python-Practice.html"
python3.12 -IB examples/python-workshop/build_presenter.py --release "$dir/0.5.34" \
  --manifest-sha256 "$MANIFEST_SHA256" --output "$dir/Autograde-Python-Presenter-0.5.34-R9.0-Teaching.zip"
```

### R8.9 수업 공지부터 학기 정산까지

[교수자와 진행하는 5분 시연](python-instructor-evaluation.md#교수자용-운영-시연-상세-순서)은 `Autograde-Python-Classroom.html`만 열어도 된다. 로그인과 채점은 화면에서 연습한다. 실제 코드를 입력해 점수를 받을 때는 아래 교수자 ZIP을 새 폴더에 풀고 `START-HERE.html`을 연다. 그 안에 있는 `Autograde-Python-Offline-macOS-arm64.zip`을 별도 폴더에 풀고 Docker Desktop을 시작한 뒤 `Start.command`를 실행한다. Apple Silicon Mac, Python 3.12 arm64와 Git이 필요하다. 강의 중에는 개인 계정이 보이지 않는 `Python-Lesson.html`만 공유한다. 학생에게 배포할 파일은 오프라인 키트 안의 `student/starter.zip`이다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Python-Classroom.html` | `a82b26b271b9ade3ca4f2b3354e034eedbeb7550eab4075ffba4afbf5731d739` |
| `Autograde-Python-Presenter-0.5.34-R8.9-Classroom.zip` | `11b0fedf339328387091f770ba43ae5cb9e9725721471f014d28287df3d7be2c` |
| `Autograde-Python-Offline-macOS-arm64.zip` | `ec9602d0522134ef1dc27b91e2184304291eb7ff50e28f0cfeadd50f0185af90` |
| `SHA256SUMS` 원본 목록 | `da097b955f832748db025063853c3997fd9b238673eecb260baae0d7e0d2e716` |

**과제 공유**에서 공지, 분반 확인, 응답 유실, 마감과 IDE 연결을 연습한다. **서버 갱신**과 **동시 제출**은 [R8.9의 실제 설치 시험](python-institution-install.md#r89-과제-공유와-수업-시작)에서 얻은 기록이다. 기관 평가 ZIP은 운영자에게만 전달한다. 학생 IDE 0.5.34 설치 파일은 별도다.

재구성할 때는 `$dir`에 R8.9 기관 평가 ZIP의 세 HTML과 기존 `Python-Lesson.html`을, `$dir/0.5.34`에 검토한 0.5.34의 수업 화면·오답 피드백·수업 설명, IDE와 점검 ZIP·사진·교수자 자료를 둔다. 구버전의 시연 화면과 실채점 ZIP은 섞지 않는다. 아래 첫 명령으로 만든 파일을 원본 목록에 추가하고 목록의 SHA-256을 확인한 후 두 번째 명령을 실행한다.

```sh
python3.12 -IB scripts/build_python_walkthrough.py --release R8.9 \
  --lessons "$dir/0.5.34" --evaluation "$dir" \
  --output "$dir/0.5.34/Autograde-Python-Classroom.html"
python3.12 -IB examples/python-workshop/build_presenter.py --release "$dir/0.5.34" \
  --manifest-sha256 "$MANIFEST_SHA" --output "$dir/Autograde-Python-Presenter-0.5.34-R8.9-Classroom.zip"
```

최종 ZIP을 새 경로에 풀고 `START-HERE.html`의 링크와 내부 파일의 검사값을 대조했다. Chrome에서 네트워크를 끈 상태로 320px·390px·1280px의 여섯 탭을 확인했다. 과제 공지를 처음 여는 클릭이 유실되던 문제는 화면이 표시되고 크기가 안정된 다음 조작을 허용해 수정했다. 교수자 ZIP에 있는 연속 수신 기록 실습을 실제로 불러와 첫 제출 60점의 힌트와 재제출 100점·이전 최고 60점을 확인했다. 같은 입력으로 서버 설치 파일, 점검 도구 두 개, 기관 평가 ZIP, 시연 HTML, 교수자 ZIP을 다시 빌드해 각 원본과 바이트 단위로 대조했다.

### 이전 R8.6 시연 자료

교수자 대상 시연은 **`Autograde-Python-Classroom.html`을 브라우저로 열면 된다**. 서버, 로그인, 인터넷 연결 없이 진행할 수 있다. 학생에게 화면을 공유할 때는 별도 `Python-Lesson.html`만 연다. 실제 채점을 진행할 교수자에게는 시연 자료 ZIP을 전달하고, 학생용 IDE에서의 로컬 실행도 보여 주려면 앱 ZIP을 함께 전달한다. SHA-256 검사값은 별도 경로로 보낸다.

| 파일 | 사용 방법 |
| --- | --- |
| `Autograde-Python-Presenter-0.5.34-R8.6-Classroom.zip` | 새 폴더에 풀고 **START-HERE.html**을 연다. 아래 세 가지 웹 시연, 교수자 오프라인 키트, Mac 진단 도구, 추가 문제와 합성 학생 화면이 들어 있다. |
| `Python-Lesson.html` | 공개 예제와 단계별 힌트를 수업 화면에 띄운다. |
| `Autograde-Python-Classroom.html` | 수업 진행, 오답 피드백, 수업 설명, 서버 갱신, 동시 제출의 다섯 탭을 제공한다. 두 번째 탭은 R8.1의 합성 예시다. 마지막 두 탭에는 R8.6의 설치 및 동시 제출 시험 기록이 담겼다. |
| `Python-Demo.html` | 학생 IDE의 9단계 시연을 따라간다. |
| `Autograde IDE.app.zip` | 학생용 IDE와 로컬 실행을 보여 줄 때 푼다. 앱 옆에 진단 도구 폴더를 놓고 먼저 3/3을 확인한다. |

교수자 자료에는 정답과 비공개 테스트가 있다. 학생에게 직접 전달할 파일은 오프라인 키트 안의 `student/starter.zip`이다. Apple Silicon Mac에서 실제 채점을 진행하려면 Python 3.12 arm64, Git, 로컬 Docker Desktop Linux 엔진과 containerd 이미지 저장소를 준비한다. macOS가 앱을 차단하면 배포 담당자에게 문의한다. 현재 시연판은 임시 서명 상태다.

## 3분 수업 설명과 실제 채점

1. **평가 요소 3**의 입력 `31`을 보여 주고 30분 무료 후 1분이 추가되면 얼마를 내야 하는지 묻는다. **힌트 보기**에서 10분 단위 계산을 확인하고 **예상 출력 보기**를 열어 `500`과 비교한다.
2. **평가 요소 4**로 옮겨 40분과 41분을 비교한다. 10분 단위 요금이 한 번 더 붙는 이유를 학생이 설명하도록 한다. 이 항목에는 비공개 입력·출력을 담지 않았다.
3. 실제 채점을 보여 줄 때는 동봉한 `Autograde-Python-Offline-macOS-arm64.zip`을 별도 폴더에 풀어 `Start.command`를 연다. [Mac 수업 시연](../operations/python-class-demo.md)에 따라 오답과 수정 답안을 제출한다. 교수자 화면에서 **테스트별 학습 현황 → 수업 설명 화면 열기**로 이동한다. 화면 공유는 이 탭 하나로 제한한다. 발표 전 과제명·평가 요소·힌트에 학생 정보나 정답이 없는지 읽어 본다.

실제 채점이 끝나면 시연 종료 전에 성적과 제출물을 내려받는다. 합성 수업은 임시로 생성된다. [교수자 평가 기록지](python-instructor-evaluation.md)에 수행 여부를 기록한다.

| R8.6 전달 자료 | SHA-256 |
| --- | --- |
| 교수자용 Classroom ZIP | `37c7c4797924f2776877caecaa5ea2a5b72494a36cff1f655f033f36cb6ae905` |
| `Autograde-Python-Classroom.html` | `5411b9a0fd0e17794b5c3a3f0315bf3a1c8ab501037032d3fe02d88143ca3c4f` |
| `Python-Lesson.html` | `bfe1c32278960b3a532ca9be97992ce48802ab1966c04d6b356195c454bc798f` |
| 별도 Mac IDE 0.5.34 | `75ac3a6066080412336e065740c8f595bb271db1cd46d605ec457031f3350d43` |

## 과제 공개 직전 시연

1. 추가 실습에서 `02-signal-all.zip`을 가져오고 날짜를 지정해 검증한다. 정답 100점과 검증용 오답 60점을 확인한다.
2. **학생 화면 미리보기**에서 README의 공개 예제 2개와 main.py의 미완성 코드를 확인한다. 결과 영역의 테스트 4에서 연속 구간이 끊어졌을 때 무엇을 고칠지 살펴본다. 비공개 입력, 정답, 테스트 제목이 노출되지 않아야 한다.
3. 작성 탭에서 공개하고 다운로드 화면에서 **학생 배포본 ZIP 받기**를 누른다. 학생에게 전달할 파일과 정답이 들어 있는 교수자용 원본을 구별한다. 공개 전 미리보기 링크는 여기서 만료된다.
4. 시연 탭에서 학생으로 수령해 부분 점수 답안과 수정 답안을 차례로 제출한다. 최신 100점과 이전 최고점 60점이 함께 보이는지 확인한다.

## 배포 담당자의 준비

모든 명령은 저장소 루트에서 실행한다. 버전마다 새 배포 폴더를 만든다. 배포 파일과 같은 디렉터리의 검사값은 전송 오류를 확인하는 데 쓴다. 실행 전에는 담당자가 별도로 제공한 원본 검사값을 대조한다. 기존 평가 기록은 덮어쓰지 않는다.

- [Mac IDE](../operations/autograde-macos-app.md)와 VSIX, [Ubuntu 실습 패키지](../../scripts/ide/linux-python-demo.md), [교수자용 기본 키트와 오프라인 키트](../operations/python-class-demo.md)를 준비한다.
- QA 전용 Mac에는 Python 3.12 가상환경과 프로젝트 의존성, Playwright와 Chrome, 로컬 Docker 엔진을 준비한다. 실습이나 수업을 진행 중인 좌석에서는 실행하지 않는다.
- `IMAGE`에는 준비된 채점 이미지의 저장소 이름과 다이제스트를 넣는다. `UBUNTU_IMAGE`에는 [Ubuntu X11 시험 이미지](../../scripts/ide/check-linux-workbench.Dockerfile)의 로컬 이미지 ID를 넣는다. 두 도구 모두 시험 중 이미지를 다운로드하지 않는다.
- `QA_PYTHON`은 Playwright와 프로젝트 런타임 의존성이 설치된 로컬 Python의 절대 경로다. 세 시험에는 같은 채점 이미지를 사용한다. 아래의 `*_SHA` 값은 검토한 파일과 대조한 뒤 지정한다.

```sh
set -eu
r=build/python-class-demo/0.5.34
mkdir -p "$r/qa"

python3.12 -I scripts/ide/check-python-teacher-trial.py \
  --kit "$r/teacher/Autograde-Python-Instructor-Kit.zip" --sha256 "$TEACHER_SHA" \
  --image "$IMAGE" --qa-python "$QA_PYTHON" --output "$r/qa/teacher-trial.json"

"$QA_PYTHON" -I scripts/ide/check-python-mac-trial.py \
  --archive "$r/Autograde IDE.app.zip" --sha256 "$MAC_SHA" \
  --image "$IMAGE" --output "$r/qa/mac-trial"

"$QA_PYTHON" -I scripts/ide/check-python-linux-trial.py \
  --kit "$r/linux-0.5.34" --sha256 "$LINUX_SUMS_SHA" \
  --ubuntu-image "$UBUNTU_IMAGE" --image "$IMAGE" --output "$r/qa/linux-trial.json"
```

`LINUX_SUMS_SHA`는 **Linux 폴더 안의 SHA256SUMS 파일 자체**의 SHA-256이다. Docker 기본 정책이 비특권 Chromium 실행을 거절하는 시험 장비에서는 [시험 전용 프로필 구성](../../scripts/ide/check-linux-workbench-container.py)을 검토한 뒤 마지막 명령에 `--qa-namespace-profile`과 검증한 파일 경로를 추가한다. 이 옵션은 지정한 일회성 컨테이너에만 적용된다. 시스템의 Docker 설정, 인증서와 학교 네트워크는 변경하지 않는다.

| 시험 | 검증 범위 |
| --- | --- |
| 교수자 기본 키트 | 패키지 안의 wheel을 새 환경에 설치한다. 빈 수업 로그인, 브라우저의 60점 → 100점 재제출, 이전 최고점, 성적과 코드 정산, 백업 복원, 폐쇄 수업 복원 차단을 확인한다. |
| Mac ZIP | 실제 압축 해제본에서 서명 무결성과 메타데이터, 수업 연결, 폴더 신뢰 버튼, 중복 시작 및 실행 중 종료 거부, 정상 종료를 확인한다. 내장 클라이언트로 학생 두 명의 작업 저장·복원과 비정상 종료 뒤 정리를 별도로 확인한다. |
| Ubuntu 패키지 | 외부망이 없는 Ubuntu 24.04 amd64 컨테이너의 일반 계정에서 실제 설치 스크립트를 실행한다. 가상 X11의 편집기 실행·종료·아이콘 등록, 임시 HTTPS 포털·API 상태 응답과 내장 Python을 확인한다. 같은 설치에 다시 점검 명령을 실행한다. 이후 설치된 확장의 클라이언트와 호스트의 임시 수업을 표준 입출력으로 연결해 수령·자료 재사용·공식 제출·재제출·CSV와 ZIP 원본을 대조한다. |

실행 도구는 합성 학생을 사용한다. 장애가 생기면 해당 시험이 어떤 단계에서 멈췄는지 확인한다. 임시 키나 수령 코드를 결과 파일에 적지 않는다. Ubuntu의 실제 PC와 Wayland, Windows 네이티브와 WSL2, 기관 HTTPS와 별도 채점 서버 환경은 별도로 인수 시험한다.

### R8.3 Ubuntu 좌석 점검 도구

**신규 설치 시에는 IDE 0.5.34 압축 파일과 R8.3의 설치기·점검 도구를 한 폴더로 전달한다.** 이미 설치한 좌석은 아래 [점검 전용 ZIP](#이미-설치된-ubuntu-좌석의-점검-전용-zip)을 사용한다. 이전 시연판의 IDE 버전이 같아도 동봉된 도구와 검사 결과는 당시 기준이다. 기존 폴더와 시험 기록은 그대로 두고 [Ubuntu 시연판 제작 절차](../operations/autograde-linux-app.md#python-수업-전용-0534-시연판)로 새 폴더를 준비한다.

- [패키지 제작 도구](../../scripts/ide/package-linux-python-demo.py)의 `prepare_companions`는 검증된 IDE 압축 파일 하나만 있는 새 폴더에 설치기, 두 점검 스크립트, 안내서와 검사값을 만든다. 설치기가 두 스크립트의 해시를 고정하므로 점검 파일 하나만 교체하면 검사가 실패한다.
- 새 폴더의 `SHA256SUMS` 자체에 대한 SHA-256을 별도로 대조한 뒤 위의 `LINUX_SUMS_SHA`에 사용한다. `check-python-linux-trial.py`에는 새 폴더의 경로와 아직 없는 결과 파일 경로를 지정한다. 결과의 `classroomSha256`은 이 목록의 검사값이고 `archiveSha256`은 IDE 압축 파일의 검사값이다.
- 2026년 12월 15일 Ubuntu 24.04.5 x86-64 가상 X11에서 신규 설치와 재점검 모두 임시 HTTPS 연결 및 내장 Python 3/3을 확인했다. [설치본 주소 대조](../operations/autograde-linux-app.md#기관의-접속-주소와-설치본-대조)에서 두 주소가 모두 다르면 요청 0건과 `settings_mismatch`를 확인했다. `/readyz`가 정상인 상태에서 `/v1/healthz`에도 같은 준비 응답을 보내면 `invalid_response`로 2/3이 됐다. 두 실패 시험 모두 종료 코드는 2였다.
- 이 시험의 기록은 `build/python-class-demo/seat-r8.3/qa/linux-trial.json`에 있다. 설치된 확장으로 합성 수업에 공식 제출 후 재제출해 60점 → 100점과 이전 최고 60점을 확인했다. 학기 정산 CSV와 ZIP 안의 성적표 및 해당 제출 원본을 대조했다. 연결 점검은 컨테이너 내부 루프백에서 수행했고 수업 요청은 시험 호스트의 합성 서버로 전달했다. 실제 기관망과 물리 좌석은 별도로 확인한다.

#### 이미 설치된 Ubuntu 좌석의 점검 전용 ZIP

`install-python-demo.sh`로 0.5.34를 설치한 Ubuntu x86-64 좌석에는 `Autograde-Ubuntu-Check-0.5.34.zip`만 전달한다. 담당자가 별도로 보낸 SHA-256과 대조한 뒤 새 폴더에 풀고 실습용 일반 계정으로 실행한다. Git 저장소나 IDE 압축 파일은 필요 없다.

```bash
cd ubuntu-check
sha256sum -c SHA256SUMS
read -r -p '학생 포털 HTTPS 주소 > ' portal
read -r -p '채점 API HTTPS 주소 > ' api
bash ./check-ubuntu.sh --verify-settings --portal-url "$portal" --api-url "$api"
```

이 도구는 설치 기록과 구성 파일·내장 Node의 검사값을 대조하고 설치본의 Python으로 실습 예제를 실행한다. 두 주소는 항상 설치본의 기본값과 대조하며 일치하지 않는 서비스에는 접속하지 않는다. 세 항목 모두 정상이면 3/3을 표시하고 종료 코드 0을 반환한다. 설치·재설치, IDE 기동, 학생 세션 정리를 수행하지 않는다. `--verify-only`는 점검 모듈의 검사값만 확인한다.

배포 담당자는 저장소 최상위에서 아래 명령으로 ZIP과 `.sha256`을 만든다. 출력은 새 경로여야 한다. [제작 도구](../../scripts/ide/package-ubuntu-classroom-check.py)가 설치기의 점검 모듈 검사값을 확인한다. [실행기](../../scripts/ide/ubuntu-classroom-entry.sh)의 핀은 검토한 0.5.34 압축 파일과 그 안의 Node 및 두 매니페스트에만 적용된다.

```sh
python3.12 -IB scripts/ide/package-ubuntu-classroom-check.py \
  --output build/Autograde-Ubuntu-Check-0.5.34.zip
```

Ubuntu 24.04.5 x86-64 컨테이너에서 이 배포본의 실행 파일과 확장, 임시 HTTPS 서버를 사용해 3/3과 주소 불일치, 잘못 연결한 API, 변조된 Node 및 점검 모듈 거부를 확인했다. 점검 전후 설치 폴더의 파일 내용과 수정 시각은 같았다.

## 교수자 시연 도중에 복귀하고 과제 다시 쓰기

교수자용 서버나 시연 화면을 변경했을 때는 아래 시험도 실행한다. 저장소 루트에서 `WHEEL`은 이번 서버 wheel의 경로, `OFFLINE_PAYLOAD`는 승인한 의존 패키지와 이미지가 있는 Mac용 준비 폴더로 지정한다.

```sh
PYTHONPATH="$PWD/src" "$QA_PYTHON" -m pytest -q \
  tests/isolated/test_python_teacher_browser.py tests/isolated/test_python_demo_console.py \
  --isolated-grading-image="$IMAGE" --python-editor-browser=chrome
"$QA_PYTHON" -B -m pytest -q -s tests/isolated/test_python_offline_kit.py \
  --python-offline-wheel "$WHEEL" --python-offline-payload "$OFFLINE_PAYLOAD" \
  --python-editor-browser chrome
shasum -a 256 "$r/teacher/Autograde-Python-Offline-macOS-arm64.zip"
```

마지막 두 명령에서 `Verified new user kit` 뒤의 값과 실제 배포할 ZIP의 SHA-256이 같아야 한다. 새 Mac의 설치 환경을 흉내 내기 위해 별도 임시 폴더와 브라우저 프로필을 사용한다. 운영 계정이나 학생 자료를 사용하지 않는다.

| 상황 | 통과 기준 |
| --- | --- |
| 최초 조회 실패 또는 제출 직후 응답 유실 | 이전 점수를 숨기고 상태만 다시 확인한다. 실제로 접수한 답안은 1회만 표시된다. |
| 직접 공개한 Python 과제 | 브라우저에서 학생용 시작 파일을 받고 문법 오류 → 부분점수 → 만점으로 수정한다. 재접속 시 재수령 없이 최근 웹 제출본이 열리며 비공개 테스트 입출력은 보이지 않는다. |
| IDE에서 더 최근에 제출한 경우 | 최신 점수와 이전 최고점이 즉시 구분되고 오래된 편집창의 제출 버튼과 이전 힌트를 숨기거나 비활성화한다. |
| 첫 제출 후 시연 탭 닫기 | 시작 파일을 다시 실행하지 않는다. 터미널의 R과 Enter로 학생 실습 단계와 첫 점수 60점을 복원한다. 재제출 후 100점과 이전 최고 60점이 보인다. |
| 다음 주 실습 준비 | 375px 화면에서 복사 링크를 열면 해당 항목이 펼쳐지고 초점이 이동한다. 원본과 별개로 검증해 공개하며 원본의 두 번의 제출을 유지한다. |
| 보충 문제를 뺀 학기 정산 | **정산 범위**에서 보충 문제를 제외하고 **기준 적용 · 조회**를 누른다. **최신 제출**과 **공개 최고점** 각각에 대해 화면과 CSV의 반영 기준이 같고 ZIP에 선택한 과제의 제출본만 들어 있다. |
| 같은 Mac에서 재실행 | 설치 파일과 서버 wheel의 내용이 같으면 기존 가상환경을 사용한다. 설치가 손상되면 새 폴더에 풀어 준비하는 방법을 안내한다. |

정산은 별도 합성 분반으로도 검사한다. 선택한 범위에서 전체, 페이지, 학생별 CSV와 ZIP을 대조하고 점수에 대응하는 코드가 맞는지 확인한다. 새 접수가 있으면 기존 링크가 최신 자료를 조용히 내려주지 않고 재확인을 요청해야 한다.

```sh
PYTHONPATH="$PWD/src" "$QA_PYTHON" -m pytest -q \
  tests/integration/test_instructor_semester_web.py \
  tests/unit/test_semester_results.py tests/unit/test_semester_downloads.py
```

## 교수자용 추가 실습과 전달 파일 검사

실습 ZIP은 [기초 실습 4회](../../examples/python-workshop/lessons/README.md)의 소스를 사용한다. 아래에서 `r`은 버전 번호가 이름인 새 시연판 디렉터리이며 `teacher` 폴더를 포함해야 한다. `IMAGE`는 로컬에 준비한 격리 채점 이미지의 고정 참조다. 새 자료를 만든 뒤 **배포 파일 목록을 확정하기 전에** 검증한다.

```sh
export PYTHONPATH="$PWD/src"
"$QA_PYTHON" examples/python-workshop/lessons/build.py --output "$r/lessons"
"$QA_PYTHON" examples/python-workshop/lessons/check.py "$r/lessons" --image "$IMAGE"
cp -n "$r/lessons/Python-Lessons-Teacher.zip" "$r/teacher/"
cmp "$r/lessons/Python-Lessons-Teacher.zip" "$r/teacher/Python-Lessons-Teacher.zip"
```

Chrome에서 네 과제를 각각 가져와 공개하고 모의 학생으로 수령한다. 첫 제출은 순서대로 80·60·60·40점이며 수정 후 각 100점이다. 공개 예제 두 개를 통과한 코드도 경계 조건 때문에 오답일 수 있다. 공식 제출 결과의 힌트는 학생에게 공개된 설명과 일치해야 한다. 채점 입력이나 정답 전용 데이터가 노출되면 배포를 중지한다.

아래의 꾸러미 생성 절차를 마치고 `PRESENTER`를 실제 전달할 ZIP 경로로, `PRESENTER_SHA`를 전달 전 별도로 확인한 SHA-256으로 지정한다. 이 검사는 Apple Silicon Mac의 임시 폴더에 동봉된 프로그램을 실제로 설치하고 실행한다. 검토한 ZIP만 사용한다.

```sh
"$QA_PYTHON" -B -m pytest -q -s tests/isolated/test_python_offline_kit.py \
  -k presenter_transfer --python-presenter "$PRESENTER" --python-presenter-sha256 "$PRESENTER_SHA"
```

두 ZIP을 모두 해당 전달본에서 읽는다. 새로 설치한 시연 수업에 02번 과제를 등록하고 브라우저에서 직접 편집해 60점 → 100점, 이전 최고 60점, 비공개 데이터 미표시, 시연 종료까지 확인한다.

## R8.6 교수자용 전달 시험

새 폴더 `$r`의 이름은 `0.5.34`로 지정한다. 검증한 앱 ZIP과 Mac 점검 ZIP, R8.1 합성 예시 `Python-Preview.html`, 아래의 합성 화면 3개를 준비한다. `teacher/`에는 추가 실습 두 ZIP과 R8.6 설치본의 `source/release/` 아래 wheel 한 개를 둔다. `PAYLOAD`는 [오프라인 준비 자료](../../examples/python-workshop/README.md#apple-silicon용-오프라인-키트-만들기)의 경로다. `EVIDENCE`는 [R8.6 기관 평가 ZIP](python-institution-install.md)을 별도로 검증하고 풀어 놓은 폴더다. 아래 명령은 검토된 합성 자료를 이용해 같은 시연을 재현한다. 새로운 측정 결과를 담을 때는 담당자가 새 HTML 내용과 검사값을 검토한다.

```sh
set -eu
python3.12 -IB examples/python-workshop/build_walkthrough.py --screenshots "$r/qa/mac" --output "$r/Python-Demo.html"
python3.12 -IB scripts/build_python_lesson.py --output "$r/Python-Lesson.html"
cp -n "$r/Python-Lesson.html" "$EVIDENCE/"
python3.12 -IB scripts/build_python_walkthrough.py --lessons "$r" --evaluation "$EVIDENCE" \
  --release R8.6 --output "$r/Autograde-Python-Classroom.html"
python3.12 -IB examples/python-workshop/build_kit.py --wheel "$r"/teacher/*.whl \
  --offline-macos-arm64 "$PAYLOAD" --output "$r/teacher/Autograde-Python-Offline-macOS-arm64.zip"
(
  cd "$r"
  set -C
  shasum -a 256 "Autograde IDE.app.zip" Autograde-Mac-Check-0.5.34.zip Python-Demo.html \
    Python-Lesson.html Autograde-Python-Classroom.html teacher/*.zip teacher/*.whl qa/mac/*.png > SHA256SUMS
  shasum -a 256 -c SHA256SUMS
  shasum -a 256 SHA256SUMS
)
```

구성 파일과 위 목록을 검토하고 승인한 검사 목록의 해시를 `MANIFEST_SHA`로 전달한다. 수신 장비에서는 담당자가 별도 제공한 ZIP 검사값 `PRESENTER_SHA`를 사용한다.

```sh
bundle="$r/Autograde-Python-Presenter-0.5.34-R8.6-Classroom.zip"
python3.12 -IB examples/python-workshop/build_presenter.py --release "$r" \
  --manifest-sha256 "$MANIFEST_SHA" --output "$bundle"
shasum -a 256 "$bundle"
"$QA_PYTHON" -m pytest -q tests/isolated/test_python_offline_kit.py -k presenter \
  --python-presenter "$bundle" --python-presenter-sha256 "$PRESENTER_SHA"
```

두 건 모두 통과해야 한다. 첫 시험은 인터넷 연결을 끊은 브라우저에서 파일 검사값, 첫 화면 링크, 수업 설명과 동시 제출 탭을 확인한다. 둘째 시험은 Apple Silicon Mac에서 실제 꾸러미를 풀어 추가 과제 `02-signal-all.zip`을 가져오고 60점에서 100점으로 재제출한 뒤 종료한다. 기관 서버의 시험은 [별도 설치 절차](python-institution-install.md)를 따른다.

## 이전 R8.1 시연 화면과 교수자 꾸러미 생성 기록

[실제 Mac 화면 시험](python-https-acceptance.md#mac-ide-0533-실습-화면-검증)의 합성 수업에서 생성한 `example-mismatch.png`, `example-match.png`, `example-grades.png`만 `qa/mac`에 놓는다. 실제 학생 화면을 쓰지 않는다. [교수자가 직접 작성한 추가 과제](../operations/instructor-web-mvp.md#다른-분반학기에-과제-다시-쓰기)의 등록 자료 전체 ZIP을 `teacher/signed-sum-all.zip`에 둔다. 시연용 추가 과제는 공개 예제 `2 3`과 음수 처리 테스트가 있는 두 정수의 합 문제다.

```sh
python3.12 -I examples/python-workshop/build_walkthrough.py \
  --screenshots "$r/qa/mac" --output "$r/Python-Demo.html"
```

메인 검사 파일을 만들기 전에 세 가지 시험이 모두 통과했는지 확인한다. 아래 예시에서 미리 만든 원본은 새 후보 폴더에 있어야 한다. 기존 검사 파일은 보존한다.

```sh
(
  cd "$r"
  set -C
  shasum -a 256 'Autograde IDE.app.zip' autograde-vscode-0.5.34.vsix \
    linux-0.5.34/Autograde-IDE-0.5.34-linux-x64.tar.gz linux-0.5.34/SHA256SUMS \
    teacher/Autograde-Python-Instructor-Kit.zip teacher/Autograde-Python-Offline-macOS-arm64.zip \
    teacher/signed-sum-all.zip teacher/Python-Lessons-Teacher.zip Autograde-Mac-Check-0.5.34.zip Python-Demo.html \
    qa/mac/example-mismatch.png qa/mac/example-match.png qa/mac/example-grades.png \
    qa/teacher-trial.json qa/linux-trial.json qa/mac-trial/mac_graphical.json \
    qa/mac-trial/seat-rotation.json qa/mac-trial/live-seat34.log qa/mac-trial/verify-mac-archive34.log \
    > SHA256SUMS
  shasum -a 256 -c SHA256SUMS
  shasum -a 256 SHA256SUMS
)
```

배포 담당자가 위 검사 목록을 확인하고 그 SHA-256을 `MANIFEST_SHA`에 지정한다.

```sh
python3.12 -I examples/python-workshop/build_presenter.py \
  --release "$r" --manifest-sha256 "$MANIFEST_SHA" \
  --output "$r/Autograde-Python-Presenter-0.5.34-R8.1.zip"
"$QA_PYTHON" -I scripts/ide/stage-python-trial.py \
  --release "$r" --manifest-sha256 "$MANIFEST_SHA" --output "$r/evaluation"
```

첫 명령은 교수자 꾸러미와 별도 IDE의 검사값을 출력한다. 두 번째 명령은 Mac·Ubuntu·교수자용 파일과 시험 일자, 채점 이미지, 설치 기록을 대조한다. 통과하면 검증 기록과 평가 프로필을 새 디렉터리에 생성한다. `receipt_sha256`을 보관하고 [기관 설치형 평가 검증](../architecture/institution-product.md#python-0534-시연본의-평가-기록-만들기)과 [라이선스 검토](../operations/python-license-review.md)를 수행한다.

`valid: true`는 파일과 검사 기록이 일치한다는 뜻이다. `deployment_ready`와 `evidence_verified`는 계속 `false`다. 현재 평가본은 Git 기준 커밋 외의 로컬 변경도 포함한다. 기관에 납품할 때는 실제 출시 커밋, 서명, 재배포 조건, 별도 장비의 복원 및 기관 실습실 시험 근거를 추가로 확인한다.
