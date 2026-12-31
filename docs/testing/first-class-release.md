# 첫 수업과 갱신 시험 · R10.49.56

현재 R10.49.57은 [공용 PC에서 수업을 마치는 과정까지 포함한 검증 기록](faculty-release.md)을 참조하세요. 아래는 이전 .56의 결과입니다.

[운영자 시작 안내](../operations/classroom-56.md) · [수업 화면 9단계](assets/first-course-portal/index.html) · [수업 흐름 상세 기록](first-class-flow.md) · [교수자·학생·전산 담당자 안내](../guide/first-class-56.html)

**판정은 기관 내부 모의 수업 가능입니다.** 2026년 12월 27일 표준판과 Google 연동판을 합성 계정으로 확인했습니다. 아래의 Google 연동판 결과는 프로그램 설치, 로컬 설정, 기본 수업 흐름에 한정합니다. 외부 Google 계정, 학교 프록시와 물리 좌석을 사용하지 않았습니다.

## 수업에서 보이는 변화

![수업 화면 비교와 고정 상단 메뉴](assets/portal56/preview/course-1366.png)

| 확인할 부분 | 기대 결과 | 실제 기록 |
| --- | --- | --- |
| 교수자가 수업 개요에서 과제·실습 교실·결과를 오감 | 상단의 분반 선택, 돌아가기와 수업 메뉴의 위치와 순서가 유지됩니다. 1100px 이하에서는 수업 메뉴를 위에서 펼칩니다. | [원본 화면 비교](assets/first-course-portal/geometry.json) · [설치본 10개 화면 폭](assets/portal56/acceptance.json) |
| 명단 반영 전 학생이 초대 링크로 접속 | 정정 후 같은 화면에서 다시 확인합니다. 교수자는 발급 대기와 입력 대기를 구분합니다. 초대 링크와 개인 코드를 분리합니다. | [명단 대기](assets/first-course-portal/roster-wait-375.png) · [활성화](assets/first-course-portal/activation-ready-375.png) · [표준판](assets/portal56/mac-install/standard.json) |
| 한 명이 같은 과제를 두 번 제출 | 수업 개요의 접수 집계는 **0 → 1 → 1**입니다. 한 학생의 과제별 최신 공식 제출을 세고 기존 제출은 이력에서 확인합니다. 수령 안내는 접수 후 최근 결과로 바뀝니다. | [Google 연동판](assets/portal56/mac-install/google.json) · [이력 예시](assets/first-course-portal/result-1366.png) |
| 60점 → 100점 이후 갱신 또는 복원하고 60점으로 재제출 | 학생 포털과 API에서 최신 **60점**, 이전 최고 **100점**, 제출 이력 3건을 확인합니다. 교수자 결과 링크는 같은 과제를 엽니다. | [표준판 갱신](assets/portal56/mac-update/standard.json) · [Google 연동판 갱신](assets/portal56/mac-update/google.json) |
| 담당 분반만 부여한 교수자가 관리자 화면에 접근 | 관리자 계정·기관 플러그인 접근을 거절합니다. 정상 로그인과 MFA, 분반 배정 기록, 다운로드한 CSV와 제출 ZIP도 확인합니다. | [Mac 대조 결과](assets/portal56/acceptance.json) · [기존 계정 예시](portal-accounts.html) |

화면 안내의 수업 예시는 [개발 소스로 촬영](first-class-flow.md)했습니다. 로그인·권한 예시는 이전 .55의 모의 계정 화면 8개를 재사용했습니다. 실제 .56 설치·갱신 시험 기록은 아래에 따로 보관합니다.

## 장비와 설치 방식

| 장비 | 시험 범위 | 확인하지 않은 범위 |
| --- | --- | --- |
| Apple Silicon Mac | 두 판의 [신규 설치와 갱신 4회](assets/portal56/acceptance.json), HTTPS·Next.js·Chrome·Docker 채점. 채점기 포함 ZIP으로 [표준판](assets/classroom56/mac-standard.json)과 [Google 연동판](assets/classroom56/mac-google.json)도 다시 설치하고 복원 | 학교 인증서, 외부망, 처음부터 비어 있는 Mac의 채점 이미지 등록. 통합 시험에서 기존 일치 이미지를 재사용했습니다. |
| Ubuntu 24.04.5 ARM64 격리 VM | 두 판에서 [신규 설치와 동일 경로 복원](assets/portal56/ubuntu-install/verified.json), [.55 → .56 → .55](assets/portal56/ubuntu-update/verified.json), Docker 채점, 제출·코드·권한·성적 유지 | Ubuntu 브라우저 화면과 학교 프록시. 격리망 외부 상태는 합격으로 계산하지 않았습니다. |
| Ubuntu 24.04 AMD64 에뮬레이션 | [두 판의 패키지·설치와 포털 기능 확인](assets/portal56/compact-linux/amd64.json), [수령 검사](assets/receipt56/ubuntu-amd64.json) | 실제 x86-64 장비에서의 설치·채점·복구 전 과정과 성능 |
| 실습실 점검 도구 | Mac 한 대의 첫 기동과 복원 후 단계에서 두 판에 각각 10개 항목씩 총 40건 통과. [통합판과 서버 전용판 대조](assets/site56/comparison.json) · [재현 절차](assets/site56/tests.txt) | 서로 다른 두 자리에서 로그인·로그아웃·학생 교대, Windows 실기기 |

복원 시 이미 사용한 IDE 세션의 폐기, 잘못된 지문과 중복 복원 거절을 확인했습니다. 갱신 도중 중단과 CSS 누락을 각각 재현하고 이전 버전 복귀 후 원래 수업 개요와 새 제출 이력을 대조했습니다. Ubuntu 결과 판정기는 [신규 설치 변형 35건](assets/portal56/ubuntu-install/negative.json)과 [갱신 변형 43건](assets/portal56/ubuntu-update/negative.json)을 거절했습니다. 이 78건은 판정기 검증 사례입니다. [VM 재현 방법](../../tests/isolated/classroom_vm/FIRST_CLASS.md)

## 설치와 안내 화면

- **오프라인 화면 체험** · [3개 메뉴와 화면 32개](assets/portal56/walkthrough.json)를 단독 ZIP으로 분리했습니다. Chrome에서 320~1366px 11개 폭과 두 테마로 키보드 이동, 뒤로 가기, 9단계 이미지 전환과 12회 역할별 안내 저장을 확인했습니다. 메뉴 좌표 변화와 오류는 0건입니다. [휴대폰 예시](assets/portal56/preview/course-375.png) · [시험 기록](assets/portal56/preview/report.json)
- **교수자 안내** · [역할별 한 장 안내](assets/portal56/handbook/report.json)에서 96개 화면, 저장 24회, 잘못된 주소 거절 30건을 시험했습니다. **통합판**은 16개 화면 폭에서 선택 화면 128건, 설정 96건, 역할별 화면 192건을 살폈고, 8개 다운로드 지문과 저장본 18개를 대조했습니다. [역할 분리 결과](assets/classroom56/flow/flow.json) · [학생용 저장본](assets/classroom56/flow/student-390.png)
- **설치 안내** · [6개 키트의 1,344개 화면 조건](assets/classroom56/layout/guide-layout.json)에서 가로 넘침, 잘린 글자와 메뉴 이동이 없었습니다. [갱신과 인계서](assets/portal56/update-ui/guide.json)에서는 복사 성공·거부와 체크리스트 초기화를 확인했습니다. 브라우저의 명령 복사는 모의 시험이며 서버 명령 실행은 설치 시험에서 별도로 확인했습니다.
- **배포 자료** · [통합판 구성 확인](assets/classroom56/checked.json)과 [파일 변형·장비 불일치 등 58건](assets/classroom56/media.json)을 점검했습니다. 서버용 6개와 갱신용 1개는 [원본](assets/portal56/issued.json)과 [재구성본](assets/portal56/reproduced.json)에서 일치했습니다. [브라우저](assets/receipt56/browser/summary.json)와 [Mac 수령 도구](assets/receipt56/mac.json)에서 통합판까지 합쳐 설치·갱신 13종을 대조했습니다. 임시 서명 키를 썼습니다.

## 다시 확인하기

Python 3.12와 시험용 Playwright 환경, Chrome이 준비된 작업 사본에서 실행합니다. `../output`에는 같은 .56 원본 배포 자료가 있어야 합니다. `--check`는 파일을 다시 쓰지 않습니다. 화면과 결과는 새 임시 폴더에 저장합니다.

```bash
out="$(cd ../output && pwd -P)"
run="$(mktemp -d)"
tour="$out/Autograde-Walkthrough-R10.49.56"
python3.12 -ISB scripts/build_portal_walkthrough.py --release 56 --output "$tour" --check
python3.12 -IB tests/isolated/check_start_walkthrough.py --input "$tour" --output "$run/tour"
python3.12 -ISB scripts/build_portal_trial.py --release 56 --check "$out"
python3.12 -ISB scripts/build_classroom55.py --release 56 --with-update --media "$out" \
  --output "$out/Autograde-Classroom-R10.49.56" --check
python3.12 -ISB tests/isolated/check_start_acceptance.py \
  --evidence "$PWD/docs/testing/assets/portal56" --server "$out/Autograde-Server-R10.49.56" \
  --update "$out/Autograde-Portal-Update-R10.49.56" --output "$run/acceptance.json"
cmp "$run/acceptance.json" docs/testing/assets/portal56/acceptance.json
```

화면 ZIP만 새로 만들려면 저장소 루트에서 `python3.12 -ISB scripts/build_portal_walkthrough.py --release 56 --output "$PWD/build/preview-56"`을 실행합니다. 출력 폴더는 비어 있거나 새 경로여야 합니다. [입력 파일 35개와 지문](../../scripts/walkthrough56.sha256)에 지정한 자료만 읽습니다. 임의의 로컬 캡처 폴더를 검색하지 않습니다.

**검증 자료 지문** · [포털](assets/portal56/SHA256SUMS) · [통합 설치](assets/classroom56/SHA256SUMS) · [현장 도구](assets/site56/SHA256SUMS) · [수령 도구](assets/receipt56/SHA256SUMS). 관련 회귀 시험은 [포털·통합 설치와 체험판](assets/portal56/tests.txt), [수령](assets/receipt56/tests.txt), [좌석](assets/site56/tests.txt)에 나누어 기록했습니다. 시험 범위가 겹치는 묶음은 합산하지 않습니다.

## 후속 시험

[Ubuntu AMD64 채점기와 수업 복원](ubuntu-practice-56.md)에서는 두 Ubuntu 설치판에 공통으로 포함된 .56 Python 서버 패키지를 Mac에서, 채점기만 Linux AMD64 에뮬레이션으로 실행했다. 다섯 번째 제출에서 최신 60점과 이전 최고 100점이 각각 올바른 제출번호에 연결됐다. 전체 Ubuntu 설치 시험과 물리 장비 인수는 별도다.

[교수자 로그인과 좌석 교대](faculty-turnover.md)는 .56 이후 작업 소스에 대한 검사다. 기존 설치·갱신 ZIP에 반영된 것으로 계산하지 않는다.

## 출하 전 남은 일

1. [패키지 96개](assets/portal56/dependencies.json)는 .55와 파일 내용이 일치합니다. [배포 검토 43건](assets/portal56/review.json)은 출처 24건, 버전 8건, 누락 6건, 추가 5건입니다. [서버와 채점기 대조표](assets/classroom56/components.json), [원본 검토 자료](assets/portal56/source-audit.json)와 함께 해결해야 합니다. [43개 항목의 기술 대조 결과](provenance-56.md)를 추가했습니다. 전체 구성 명세와 재배포 권리 검토가 끝나지 않았습니다.
2. 실제 발행자 키로 승인된 파일을 서명하고, 기관 담당자가 별도 경로로 받은 공개키 지문으로 대조해야 합니다.
3. 실제 기관 프록시와 인증서, Google 로그인과 Classroom을 선택한 기관의 실계정, x86-64 실습실 좌석 두 대의 교대·복구 시험을 남겨 두었습니다. [출시 점검표](../operations/commercial-readiness.md)에 인수 결과를 기록합니다.
