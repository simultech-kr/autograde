# 기관 평가판 R10.49.60 사용과 검수

**내부 시험용입니다.** 전산 담당자는 합성 계정과 별도 시험 장비를 사용하세요. 설치 파일에는 비공개 평가 자료가 들어 있습니다. 학생에게는 [첫 수업 안내](../guide/first-class-60.html)에서 **학생 안내 저장**으로 만든 파일만 전달하세요.

## 처음 여는 파일

전산 담당자가 받은 평가 자료의 최상위 폴더에서 **`Autograde-Start-R10.49.60.html`**을 열어 주세요. HTML 한 개를 복사하면 하위 안내와 설치 파일을 열 수 없습니다. 같은 버전의 원본 폴더 10개를 함께 보관합니다. 시작 화면은 인터넷 연결 없이 열립니다.

| 상단 메뉴 | 지금 할 일 | 화면 예시 |
| --- | --- | --- |
| 수업 준비 | 교수자는 분반과 명단, 학생은 신청과 제출 순서를 확인합니다. 모의 답안 3건에서 이번 점수와 이전 최고점을 비교합니다. | [PC](../testing/assets/entry60/class-1366.png) · [휴대폰](../testing/assets/entry60/class-375.png) |
| 서버 설치 | 새 장비, .59에서 갱신, 두 좌석 점검 중 하나를 선택합니다. 학교에서 Git으로 운영 중이면 [통합 실행기](pilot-full-stack-launcher.md)를 사용합니다. | [PC](../testing/assets/entry60/install-1366.png) · [휴대폰](../testing/assets/entry60/install-375.png) |
| 배포 검토 | 서버와 [채점기 포함판](classroom-review-60.md)의 출처와 고지문을 대조하고 검토 기록을 별도 파일로 저장합니다. | [PC](../testing/assets/entry60/review-1366.png) · [휴대폰](../testing/assets/entry60/review-375.png) |

안내에서 돌아오려면 브라우저의 **뒤로 가기**를 누르세요. 이전에 선택한 상단 메뉴가 다시 열립니다. 회차 코드와 JSON을 사용하는 [실습실 두 좌석 점검](portal-access.md#실습실-pc)은 담당자 PC에서 시작합니다.

**개발 소스와 설치판의 차이** · [마감 시 미저장 보고서 유지](../testing/student-report-continuity.md)는 이번 설치판 제작 후 추가했습니다. .60으로 실습할 때에는 마감 전에 보고서 저장을 확인하고, 마감 직전에는 필터가 있는 과제 목록을 피해 **내 점수**에서 보고서를 여세요.

개발사 배포 담당자는 별도로 보관된 [설치판별 구성 탐색 도구](dependencies-60.md)로 패키지 의존 관계와 검토 대상을 확인할 수 있습니다. 이 자료는 위의 원본 10개 폴더와 분리해 관리하며, 학생과 기관에는 전달하지 않습니다.

## 어떤 자료를 열어야 하나요?

| 담당 | 먼저 할 일 | 확인할 결과 |
| --- | --- | --- |
| 교수자 | [첫 수업 안내](../guide/first-class-60.html)에서 교수자 탭을 열어 분반과 명단을 확인합니다. | 과제 관리와 제출 결과를 오가도 수업 메뉴 위치가 유지됩니다. |
| 학생 지원 | [시험 화면](../testing/assets/field-portal60/index.html)에서 보고서 편집과 자리 교대 과정을 확인합니다. | 저장 중인 내용이 있으면 경고가 나옵니다. 이전 탭에서 다음 학생 자료를 불러오지 않습니다. |
| 서버 운영 | [실습실 점검 화면](../testing/assets/field-operations.html)에서 채점 대기와 백업 상태를 확인합니다. | 최신 접수·채점·공개 기록과 복원할 수 있는 범위를 판단할 수 있습니다. |
| 배포 담당 | [저장 공간과 검사 명령](build-storage.md#서버-설치판과-채점기)을 확인합니다. | 설치 자료를 다시 검증하고 성공한 실행의 임시 사본을 정리합니다. |

### 수업 전 확인 순서

1. 교수자 계정으로 로그인해 수업과 분반을 바꿔 봅니다. 좁은 화면에서는 상단 **수업 메뉴**를 펼칩니다.
2. 학생 A로 과제를 수령하고 보고서를 편집합니다. 저장을 마치고 다시 열어 작성 내용과 연결한 코드를 확인합니다.
3. 같은 학생으로 세 번 제출합니다. 시험에서는 60점, 100점, 60점 순서였습니다. 학생 화면에는 최신 60점과 이전 최고 100점이 구분되어야 합니다. 교수자는 동일한 집계 기준으로 성적표와 제출 원본을 대조합니다.
4. 같은 PC에서 A의 포털을 두 탭에 열고 한 탭에서 로그아웃합니다. 학생 B로 로그인하고 이전 탭을 다시 확인합니다. 다른 계정의 과제나 점수가 나타나면 수업을 중단하고 해당 기기와 탭을 확인합니다.
5. 운영자는 백업 후 새로 접수된 제출과 보고서 수정을 확인합니다. 분리된 시험 경로에서 복원을 연습하고 이전 사본과 최신 작업의 차이를 대조합니다.

## 새 장비에 필요한 파일만 만들기

개발 PC의 저장소와 같은 상위 폴더에 있는 `output`이 발행 원본 보관소입니다. 웹 호스팅 경로에 이 폴더 전체를 올리지 마세요. 아래 이름은 이번 빌드의 로컬 파일명입니다.

| 목적 | 발행 원본의 시작 위치 |
| --- | --- |
| 서버만 설치 | `Autograde-Server-R10.49.60/START.html` |
| 별도 좌석에서 연결 점검 | `Autograde-Seats-R10.49.60/START.html` |
| .59 서버 갱신 또는 복귀 연습 | `Autograde-Portal-Update-R10.49.60/Autograde-Portal-Update-R10.49.60.zip` 내부의 `START.html` |
| 서버 및 갱신 ZIP 검수 | `Autograde-Intake-R10.49.60/VERIFY.html` |
| 채점기 포함판까지 검수 | `Autograde-Receipt-R10.49.60/VERIFY.html` |
| 구성품별 검토 근거 | `Autograde-Provenance-R10.49.60/START.html` |
| 서버와 채점기, 고지문을 함께 검토 | `Autograde-Classroom-Review-R10.49.60/START.html` |

전산 담당자는 장비에 맞는 `macos-arm64`, `ubuntu-amd64`, `ubuntu-arm64` 중 하나와 수업에 맞는 `standard` 또는 `google`을 선택합니다. 학생이 개인 Google 계정을 쓰더라도 기관에서 연동 설정을 마치고 계정 매칭을 검증하기 전까지는 모의 수업에 표준판을 사용합니다.

**채점기 포함판은 필요할 때 한 종류만 조립합니다.** 저장소 루트에서 Python 3.12를 사용합니다. `../output`에는 해당 판의 Server, Seats, Guide와 고정된 채점기 원본 `Autograde-Practice-R10.49.55`가 필요합니다. Git 소스만 받은 PC는 개발용 원본 보관소도 준비해야 합니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
dest="$media/field-60-standard-amd64-$(date +%Y%m%d-%H%M%S)"
python3.12 -ISB scripts/build_classroom55.py --release 60 \
  --media "$media" --edition standard --target ubuntu-amd64 --output "$dest"
python3.12 -ISB scripts/build_classroom55.py --release 60 \
  --media "$media" --edition standard --target ubuntu-amd64 --output "$dest" --check
printf '%s\n' "$dest/START.html"
```

두 번째 명령의 `checked`와 `verified`가 모두 참이면 출력 폴더의 `START.html`을 엽니다. 이 방법은 선택한 설치본을 보존합니다. 설치 ZIP이 필요 없는 반복 검사에서는 [저장 없이 대조하는 방법](build-storage.md#서버-설치판과-채점기)을 사용합니다. 기관에 전달할 때는 서명 및 독립된 경로에서 확인한 발행자 지문도 필요합니다. 이번 평가판은 서명과 외부 전달 승인이 없습니다.

## .59 서버 갱신과 복귀 연습

1. 동일한 계정 방식의 .59 기관 평가판과 당시 사용한 운영 도구를 보관합니다. Git 파일럿이나 다른 버전에 이 갱신본을 적용하지 마세요.
2. 새 접수를 멈추고 진행 중인 채점이 끝났는지 확인합니다. 기존 서버를 백업하고 분리한 경로에서 복원을 확인합니다.
3. 갱신 ZIP의 시작 화면에서 현재 버전·설치 위치·백업을 대조합니다. 준비 결과와 계획 지문을 확인한 다음 화면에서 만든 적용 명령을 실행합니다. 검사가 중단되면 해당 실행의 진단 기록과 원본을 보존합니다.
4. 서비스 재시작 후 이전 탭을 모두 닫고 다시 로그인합니다. 개인 초안, 제출 코드, 학생 전용 자료, 과목 권한을 점검한 뒤 재제출합니다.
5. 복귀할 때는 갱신 후의 새 제출도 백업하고 복귀 절차로 프로그램을 .59로 되돌립니다. 오래된 DB를 덮어쓰면 이후의 제출이 사라집니다. 이전 판의 운영 도구와 원본으로 상태를 확인합니다.

## 현재 판단과 남은 검수

[Mac 검수 결과](../testing/field-mac-60.md)와 [Ubuntu 가상 장비 결과](../testing/ubuntu-field-60.md)에서 양쪽 판의 설치·복원·갱신·복귀 범위를 확인할 수 있습니다. Ubuntu 모의 수업에서 동시에 40명이 제출했을 때 일부 학생은 점수 응답을 받기까지 1분 이상 기다렸습니다. **접수번호가 생겼다면 다시 제출하지 말고**, 교수자가 공개 시점과 운영 화면의 대기 건수·작업자 상태를 먼저 확인하세요. [서버와 채점기 검증 기록](../testing/field-release-60.md)에서 추가 시험 범위를 확인하세요.

기관망의 인증서와 외부 연결, 실제 Google 인증 및 Classroom 연동, 기관의 실물 Ubuntu 장비와 다중 좌석 검수는 남아 있습니다. 외부 전달 전에는 변경사항을 확정한 소스에서 다시 빌드하고 출처·고지 검토 43건과 기관별 승인 및 서명을 마쳐야 합니다. [출시 점검표](commercial-readiness.md)를 함께 확인하세요.

## 내부 검토용 복사본 만들기

발행 원본과 같은 리비전의 저장소에서 실행합니다. 첫 명령은 폴더 10개와 시작 화면, 두 번째 명령은 설치 파일 6종과 갱신본, 서버 모듈과 검토 근거를 대조합니다. 세 번째 명령은 필요한 경우에만 실행하세요. 내부 검토용 폴더 하나를 더 만들려면 약 752MiB의 공간이 필요합니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
python3.12 -ISB scripts/build_evaluation_start.py --release 60 --media "$media" --check
python3.12 -ISB scripts/check_institution_release.py --release 60 --media "$media"
copy="$(dirname "$media")/autograde-test-60-$(date +%Y%m%d-%H%M%S)"
python3.12 -ISB scripts/check_institution_release.py --release 60 --media "$media" --internal-copy "$copy"
python3.12 -ISB scripts/check_institution_release.py --release 60 --media "$copy"
```

원본과 복사본의 `internal_media_verified`가 참이고 `start_sha256`이 같은지 확인하세요. [실제 복사본 재검사](../testing/assets/entry60/internal-copy.json)에서는 필요한 2,430개 파일만 남겨 다시 검사했고 [화면 검사](../testing/assets/entry60/browser.json)에서는 키보드 이동과 뒤로 가기, 갱신 ZIP 다운로드를 확인했습니다. 복사본은 내부 검토용입니다. 설치판 6종에는 서버만 들어 있으며 채점기 포함판은 위의 선택 조립 절차를 따릅니다.

Git만 받은 경우에는 발행 원본을 별도로 준비해야 합니다. 요청한 버전의 시작 파일만 빠져 있고 열 개 원본 폴더가 모두 있으면 첫 명령에서 `--check`를 빼고 실행합니다. 기존 파일을 덮어쓰지 않습니다. 검증 실패 시 다른 판의 ZIP으로 빈자리를 채우지 말고 해당 판의 원본을 복원하세요.
