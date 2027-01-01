# Autograde 사용 안내

## 어디서 시작할까요?

**기관 담당자는 서버에 설치한 판을 먼저 확인하세요.** 아래 경로는 기관 평가용입니다.

| 설치 상태 | 다음 단계 |
| --- | --- |
| Ubuntu 24.04 실습실에서 직접 시험 | [학생 PC 설치 · 새 시험 서버 준비 · 제출과 좌석 교대](operations/ubuntu-school-lab.md) |
| 새 장비용 `School-Lab` 통합 ZIP을 받음 | [학교별 수령부터 두 좌석 인수까지](operations/service-school-lab.md) · [시험 기록과 화면](testing/service-school-lab.md) |
| 수령 전용 `School-Intake` 도구를 받음 | [학교별 수령과 설치 준비](operations/service-school.md#학교의-수령-절차) · [파일 지문 확인](testing/service-school.md#수령할-파일) |
| 기관별 발급을 관리하는 공급사 | [발급·교체·취소·복원](operations/service-school.md#한-학교에-발급하기) · [발급 대장 예시](testing/assets/grade229/registry/report.png) |
| 내부에서 직접 설치를 연습 | [첫 설치 도구와 설치 순서](operations/direct-install.md) · [Mac 설치 및 Ubuntu 파일 확인](testing/direct-install.md) |
| 기존 학교판 `3d1ca87cd4ba`에서 갱신할 예정 | [설치판별 파일 선택과 복귀 절차](operations/attachment-update.md) · [전환 전후 비교 화면](testing/assets/grade226/review/review.png) |
| `81c570880dc0`으로 갱신 완료 | [갱신 후 실습실 점검](operations/service-lab.md) · [화면과 검증 기록](testing/service-lab.md) |
| 학교판을 유지하거나 직전 학교판으로 복귀 | [기존 학교판의 실습실 점검](operations/deadlines-lab.md) |

**연습 ZIP이 끊겼다면** [학생 재시도 안내](operations/attachment-delivery.md#학생)와 [운영 화면에서 확인할 항목](operations/attachment-delivery.md#교수자와-운영-담당자)을 참고하세요. [시험 결과와 화면](testing/attachment-delivery.md)에서 두 설치판의 동시 다운로드와 복원 기록을 확인할 수 있습니다.

| 사용자 | 지금 할 일 | 도움이 필요할 때 |
| --- | --- | --- |
| 학생 | [수강하고 첫 과제 제출하기](operations/first-portal-class.md#학생) | [재제출 점수 읽기](operations/graded-return.md) · [공용 PC에서 로그아웃을 잊은 경우](operations/student-seat-turnover.md) |
| 교수자 | [수강생과 첫 과제 등록하기](operations/first-portal-class.md#교수자) | [수업 서버 상태 읽기](operations/lesson-monitor.md) · [미제출 확인](operations/course-deadlines.md) · [학생 한 명의 마감 연장](operations/individual-deadlines.md) · [보고서 저장과 코드 접수](operations/python-lab-reports.md#교수자가-확인할-내용) · [성적표 공개와 복원](operations/course-gradebook.md) · [복원 전후 정산 대조](guide/restore-check.html) |
| 실습실 담당자 | [신규 설치 후 두 좌석 확인](operations/service-school-lab.md#서버와-두-좌석의-현장-확인) · [갱신 후 두 좌석 확인](operations/service-lab.md#3-서버와-좌석-점검) · [교대 시험하기](operations/seat-handover.md) | [교대 점검표](guide/seat-handover.html) · [모의 수업 점수 대조](guide/class-scores.html) · [이전 자리의 IDE 연결 끊기](operations/student-ide-connection.md) |
| 기관 전산 담당자 | [학교별 자료 수령과 첫 수업](operations/service-school-lab.md) · [기존 서버 갱신과 복귀](operations/attachment-update.md) | [포털이 열리지 않을 때](operations/portal-health.md) · [받은 판별 안내](#설치-도구와-검증-기록) |
| 공급사 담당자 | [학교별 발급](operations/service-school.md#한-학교에-발급하기) · [교체 이력과 취소](operations/service-school.md#대장과-복원) | [수령·좌석·수업 시험](testing/service-school-lab.md) · [구성 명세와 고지 검증](testing/service-school.md#확인한-동작) · [출하 판단](operations/commercial-readiness.md#현재-출하-판단) |
| Git 파일럿 운영자 | [Python 포털과 Next.js 실행하기](operations/pilot-full-stack-launcher.md) | [기능별 상세 문서](#기능별-상세-문서) |
| 개발·검증 담당자 | [학생별 마감판 갱신과 기록 대조](testing/deadlines-update.md#재설치-없이-대조하기) · [Ubuntu 두 판의 갱신과 신규 설치](testing/deadlines-ubuntu.md#시험-기록-대조) · [수업 준비 점검판 대조](testing/readiness-delivery.md#기록과-배포-파일-대조) | [40명 모의 수업과 복원](testing/history-class.md) · [AMD64 설치 상태](testing/history-x86.md) · [포털 중단과 복구](testing/ubuntu-portal-components.md) · [디스크 사용량](operations/build-storage.md) · [구버전 사본 복원](operations/build-storage.md#구버전-시험-사본을-정리했을-때) |

## 설치 도구와 검증 기록

**수업 마감 전 대기 시간을 검토할 때** · [점검표와 실습실 시험 절차](operations/classroom-wait.md)에서 접수와 점수 확인 목표를 비교합니다. [모의 수업과 전송 복구 시험](testing/classroom-wait.md)은 `e27cbae6b282`로 잰 시간과 `1f6b3a7eeeec`의 연습 ZIP 수신 개선을 구분합니다.

**이전 검토판 `e27cbae6b282`의 검증 이력** · [당시 갱신 절차](operations/interruptions-update.md)와 [Mac 모의 수업과 Ubuntu 입력 대조](testing/interruptions-update.md)를 보존합니다. `81c570880dc0` 갱신에는 [새 유지보수 ZIP](operations/attachment-update.md)을 사용하세요.

**학생이 제출한 뒤 채점을 기다릴 때** · [점검기 2판과 교수자 복구 절차](operations/operations-check.md)에서 Docker 연결·이미지 조회 문제를 구별하고 원래 접수로 복구합니다. [설치판별 시험 결과](testing/operations-check.md)를 확인하세요.

**채점이 중단된 수업 찾기** · [서버·실습실 운영과 수업별 복구](operations/operations-interruptions.md)에서 하루가 지난 답안까지 확인합니다. [검토판 시험 기록](testing/operations-interruptions.md)과 [개발 사본 복원](operations/build-storage.md#구버전-설치-작업-파일과-검증용-사본)을 참고하세요.

**제출 후 점수가 나오지 않는 경우** · [제출 ID 확인과 채점 중단 점검](operations/grading-check.md)에서 대기·중단·복구 보류를 구분합니다. [점검기 검증 범위](testing/grading-check.md)를 확인하세요.

**기존 수업을 유지하며 갱신하는 담당자** · [과제·보고서 보호판 시험 절차](operations/classwork-update.md)에서 현재 설치판과 필요한 파일을 확인하세요. [Mac 시험 결과](testing/classwork-update.md) · [Ubuntu 현장 점검 순서](operations/classwork-ubuntu.md) · [기종별 검증 범위](testing/classwork-ubuntu.md) · [교수자 확인 사항](operations/classwork-protection.md)

**공급사 담당자** · [설치 파일 고지 검토](operations/supplier-review.md)에서 기종별 원문, 내장 사본과 문의 초안을 확인하세요. [근거와 확인 범위](testing/supplier-review.md)에서 기존 학교 설치본과 새 포털 후보판을 구분합니다.

**새 포털 검토판 `7e38d1d20d87`** · [개인 마감이 남은 과제 보관과 보고서 백업](operations/classwork-protection.md)에서 교수자 확인 절차와 운영 경고의 의미를 안내합니다. [시험 결과와 설치 파일 대조](testing/classwork-protection.md)를 확인하세요. 기존 학교 수령본을 그대로 사용 중이면 아래 `3d1ca87cd4ba` 절차가 적용됩니다.

**학생별 마감판 `3d1ca87cd4ba`** · 교내망에서 수업을 준비한다면 [학교 설치와 두 좌석 확인](operations/deadlines-lab.md)에서 시작하세요. `School-Lab` ZIP으로 사전 점검표를 저장하고 같은 수령 요청에서 이어갈 수 있습니다. [수령·교실 연결·수업 시험](testing/deadlines-lab.md)을 확인하세요.

설치 후에는 [서버 패키지와 배포본 대조](operations/school-installed.md)에서 학교 점검 결과를 열어 보세요. 기존 `review.json`과 `installed.cdx.json`을 그대로 사용할 수 있습니다. [지원 기종과 시험 기록](testing/school-installed.md)에서 확인 범위를 안내합니다.

학교별 `shipment`와 수령 전용 `School-Intake` ZIP을 받은 경우 [발급 상태 확인과 신규 설치](operations/deadlines-school.md)에서 시작하세요. [수령·채점·백업 기록](testing/deadlines-school.md)을 확인할 수 있습니다.

공통 설치 자료로 진행하거나 기존 수업을 갱신할 때는 [수업 서버 설치 도우미](operations/deadlines-desk.md)에서 작업을 선택하세요. [도우미 검증 기록](testing/deadlines-desk.md) · [Ubuntu 기동 및 수업 시험](testing/deadlines-ubuntu.md). 기존 수업을 갱신할 때 새 서버가 DB를 이전하면 구판으로 열 수 없습니다.

**직전 판 `3405e7cc80d5`의 학교별 설치 자료를 받았다면** ZIP 이름에 따라 [School-Lab 통합 도구](operations/school-lab.md) 또는 [School-Intake 수령 도구](operations/school-intake.md)로 시작하세요. 수령을 마쳤다면 기존 요청 폴더를 유지하고 [서버와 좌석 연결](operations/school-lab.md#3-서버와-좌석-연결)부터 진행할 수 있습니다.

<details>
<summary>이전 수령 도구, 구성 대조와 복원 시험 보기</summary>

**기관 전산 담당자**

- [설치 전 취소·교체 확인](../scripts/school_ledger/README.md) · [학교별 설치 자료 수령과 채점기 준비](operations/school-dispatch.md) · [기관 설치부터 첫 수업까지](operations/opening-desk.md) · [오프라인 자료 수령](operations/offline-order.md) · [오프라인 설치](operations/portal-offline.md) · [Ubuntu 모의 수업 결과](testing/portal-offline.md#ubuntu-arm64-신규-설치와-모의-수업) · [설치본 지문 확인](operations/history-desk.md#설치한-판이-불분명할-때) · [설치 패키지 대조](operations/installed-pack.md) · [Ubuntu 기종별 검증 범위](testing/ubuntu-inventory.md) · [설치 전후 명세와 고지 확인](operations/offline-disclosure.md)
- [포털이 열리지 않을 때](operations/portal-health.md) · [점검 이력과 복구 확인](operations/institution-operations.md#완료된-점검-비교와-장애-접수) · [신규 설치 중단 점검](operations/history-desk.md#어떤-작업을-선택할까요) · [교수자와 현장 검수](operations/opening-desk.md#3-시험-분반에서-함께-검수합니다) · [이전 2판 기록](operations/inspection-desk.md#수업-검수와-인수-기록) · [갱신과 복귀](testing/operations-install.md#설치판-선택) · [기관 도입 전 확인할 항목](operations/commercial-readiness.md)

**공급사 담당자**

- [발급 대장과 설치 전 확인](operations/dispatch-ledger.md) · [기관별 발급과 서명](operations/school-dispatch.md#공급사에서-준비하기) · [공통 설치 자료 준비](operations/history-desk.md#공급사-전달-준비)
- [취소·교체 및 복원 시험](testing/dispatch-ledger.md) · [발급과 수령 시험](testing/school-dispatch.md) · [기관 설치와 수업 준비 검증](testing/opening-desk.md#기록-대조) · [이전 2판 검증](testing/inspection-desk.md#기록-대조) · [기존 인수 도구 확인](testing/history-desk.md#파일과-기록-대조) · [설치 후 실제 명세 검증](testing/installed-pack.md) · [설치 ZIP과 기종별 고지·구성 명세 대조](testing/history-supply.md) · [세 버전의 설치본 지문 찾기](operations/portal-desk.md#지원-요약에-판-이름-미등록이-보일-때)

</details>

**운영 이력·보고서 검토판 `3405e7cc80d5`**은 [Mac 설치판 선택과 갱신](testing/operations-install.md), [배포 파일 대조](testing/operations-install.md#기록과-배포-파일-대조)부터 확인하세요. 표준판과 Google 연동판 모두 직전 판에서 갱신·복귀를 시험했습니다. [Ubuntu 24.04 ARM64 가상 서버](testing/history-ubuntu.md)에서도 신규 설치와 갱신, 중단 후 복구를 확인했습니다. Ubuntu AMD64는 [기관 전달 자료 검증](testing/history-desk.md)을 마쳤고, [설치 시험](testing/history-x86.md)은 이전 판 설치와 설치 후 HTTPS 확인에서 각각 중단됐습니다.

**수업 준비 점검판 `e0d6c0c18db4`**은 [해당 판 전용 도우미](operations/portal-desk.md)를 사용하세요. 이 판에서는 제출 기록 조회 문제, 저장 공간 부족과 채점 지연을 수업 개요에서 확인할 수 있습니다. [교수자 화면 시험](testing/course-submission-readiness.md)과 [Mac 및 Ubuntu ARM64 설치 기록](testing/readiness-delivery.md)을 확인할 수 있습니다. `abc69d6ee0b9`에서 전환할 때는 [수업 준비 점검판 갱신과 복귀](operations/readiness-update.md)를 따르세요.

**이전 기관 검토판 `abc69d6ee0b9`**을 받으셨다면 [해당 판의 인수와 현장 점검](operations/gradebook-delivery.md)을 이용하세요. 기존 설치판은 [버전 확인](operations/institution-operations.md#설치판-확인과-지원-요청) 후 해당 판의 안내를 선택하세요. Git으로 실행 중인 서버에는 기관 설치판을 덮어쓰지 마세요.

[제품 구성](#제품-구성과-실습-환경) · [과제와 평가](#과제와-평가) · [IDE 확장과 수업 운영](#ide-확장과-수업-운영-예제) · [배포와 업데이트](#배포와-업데이트)

<details>
<summary>기존 설치판의 도입·갱신 문서와 분야별 바로가기</summary>

**기관용 Python 서버** · [설치·갱신 자료 인수](operations/assisted-delivery.md) · [Mac 신규 설치](operations/portal-accounts-install.md) · [갱신 오류와 복구](operations/assisted-update.md) · [Mac 갱신](operations/portal-connection-update.md) · [Ubuntu 갱신과 복귀](operations/ubuntu-connection-update.md) · [신규 설치 검증](testing/portal-accounts-install.md#기록만-대조) · [Mac 갱신 검증](testing/portal-connection-update.md#기록과-배포-파일-대조) · [Ubuntu 갱신 검증](testing/ubuntu-connection-update.md#기록과-배포-파일-대조) · [출하 전 남은 확인](operations/commercial-readiness.md)

**성적표** · [엑셀 준비·학생 공개](operations/course-gradebook.md) · [이전 공개본 복원](operations/course-gradebook.md#이전-공개본으로-되돌리기) · [기관 검토판 설치·갱신](operations/gradebook-install.md) · [설치·복원 검증](testing/gradebook-install.md)

**개발·검증** · [중간 산출물 자동 정리와 대기 상태 확인](operations/build-storage.md) · [Ubuntu AMD64 웹 사전 빌드 점검](operations/first-class-prebuilt.md) · [설치 파일 대조](operations/first-class-web-audit.md) · [서버 복원 시험](testing/first-class-prebuilt-x86.md)

**첫 도입** · [Ubuntu 서버와 웹 도구 함께 받기](operations/first-class-web-intake.md) · [Ubuntu 서버 단독 인수](operations/first-class-intake.md) · [설치 전 웹 빌드 점검](operations/first-class-build-check.md) · [Mac 설치와 모의 수업](operations/first-class-install.md) · [교수자용 모의 수업 자료 ZIP](testing/assets/seat152/Autograde-First-Class.zip) · [기존판의 관리자 등록 재개](operations/first-start.md)

**IDE 0.5.46 검토판** · [공용 좌석 현장 점검표](guide/seat-handover.html) · [두 자리 점검 절차](operations/seat-handover.md) · [학생 교대 중 채점 복구 시험](testing/mac-interruption.md) · [학생용 버튼 안내와 설치 전 검사](operations/installed-interruption.md) · [웹 제출 복구와 Mac 공용 좌석 검증](testing/installed-interruption.md)

**개발판 포털** · [공용 PC에 포털을 열어 두고 왔다면](operations/student-seat-turnover.md) · [이전 자리의 IDE 연결 끊기](operations/student-ide-connection.md) · [채점 중단·재로그인과 복구](operations/graded-interruption.md) · [복구 시험](testing/graded-interruption.md) · [웹과 IDE의 재제출 점수 읽기](operations/graded-return.md) · [실제 채점과 화면 대조](testing/graded-return.md) · [과제별 화면 이동](testing/assignment-navigation.md) · [화면 검사 후 임시 파일 정리](operations/build-storage.md#포털-화면을-반복해서-검사할-때)

## Python 수업 평가판 선택

기존 장비에서는 [설치판과 버전을 먼저 확인하세요](operations/institution-operations.md#설치판-확인과-지원-요청). Git에서 직접 실행하는 파일럿과 아래 기관 설치판은 설치 방식이 다릅니다.

| 현재 설치 | 다음 단계 |
| --- | --- |
| 학생 Google 로그인과 교수자 Classroom을 함께 사용할 때 · 개발판 | [설정과 조회 종료](operations/google-classroom.md#조회를-마치거나-google-계정을-바꿀-때) · [교수자 화면과 기관 점검표](testing/google-classroom-session.md) |
| 수업을 시작하고 미제출 학생을 확인할 때 · 개발판 | [서버 상태에서 해당 과제의 채점 결과까지](operations/lesson-monitor.md) · [25명 분반 시험과 화면](testing/lesson-monitor.md) |
| **첫 수업 통합 검토판** · `7b9bba1fb0d4` | [설치 대상 선택과 관리자 등록](operations/first-class-install.md) · [모의 학생 두 명의 결과 확인](operations/first-class-install.md#교수자와-학생) · [Mac 설치 시험](testing/first-class-install.md) |
| **Ubuntu 신규·교체 서버** · `7b9bba1fb0d4` | [수령과 설치 확인](operations/first-class-intake.md) · [관리자 등록](operations/first-class-ubuntu.md) · [백업과 비상 복구](operations/first-class-recovery.md) · [인수 시험 기록](testing/first-class-intake.md) · [AMD64 직접 빌드 중단](testing/first-class-x86.md) · [사전 빌드 복원 시험](testing/first-class-prebuilt-x86.md) |
| **이전판을 수령한 Ubuntu 서버** · `2dd0e0b5835f` | [공용 좌석용 설치 안내](operations/ubuntu-seat-intake.md) · [설치 전 점검](testing/assets/seat151/readiness.html) · [자료 수령](testing/assets/seat151/receive.html) · [인수 점검표](testing/assets/seat151/handover.html) · [검증 기록](testing/ubuntu-seat-intake.md) |
| **기존 기관 시험 서버** · `f4ae05bfd427` | [Mac 갱신·복귀](operations/portal-seat-update.md) · [Ubuntu 24.04 점검표](operations/ubuntu-seat-update.md) · [기존 반과 재제출 보존](testing/portal-seat-update.md) · [Ubuntu 중단 복구 시험](testing/ubuntu-seat-update.md) |
| **공용 실습실 포털 설치 검토판** · `2dd0e0b5835f` | [설치본 확인과 학생 교대 점검](operations/portal-seat-check.md) · [표준판·Google 연동판 시험 결과](testing/installed-shared-seat.md) |
| **공용 PC에서 학생 포털과 수업 화면을 함께 사용할 때** · 저장소 실행판 | [탭 전환과 로그아웃](operations/python-student-seat.md#여러-탭을-사용하는-수업) · [점수·자료 노출 재현과 교대 시험](testing/student-shared-seat.md) |
| **Mac 공용 IDE 0.5.45** · 마지막 창 종료와 작업 복원 | [좌석 교대와 장애 대응](operations/mac-shared-close.md) · [학생 안내](guide/mac-shared-close.html) · [설치 시험](testing/mac-shared-close.md) |
| **수업 전 제출 경로 점검** · 일반 VS Code 확장 0.5.45와 포털 `f4ae05bfd427` | [관리자와 실습실 PC에서 확인](operations/submission-route.md) · [오류 화면 예시](testing/assets/seat145/light-1366.png) · [최초 제출과 재제출 시험](testing/submission-route.md) |
| 일반 VS Code에서 교수자가 저장·제출을 요청하거나 학생이 같은 답안을 다시 열 때 | [학생용 한 장 안내](guide/teacher-submit.html) · [교수자 확인과 설치](operations/teacher-submit.md) · [0.5.44와 두 설치판의 결과](testing/teacher-submit.md) |
| 일반 VS Code에서 제출했는데 접수번호가 보이지 않을 때 | [학생용 한 장 안내](guide/vscode-receipt.html) · [교수자 확인과 설치](operations/vscode-recovery.md) · [0.5.43과 포털 두 판의 시험 결과](testing/vscode-recovery.md) |
| 저장소에서 실행 중인 서버에 정기 점검 시각을 공지할 때 | [점검 공지와 IDE 접수 확인](operations/maintenance-notice.md) · [브라우저 검증](testing/maintenance-notice.md) |
| Ubuntu `f199b2ad85c3`에서 매일 점검 시간에 백업할 때 | [기관 저장소와 예약 설정](operations/ubuntu-vault.md) · [상태 화면 예시](testing/assets/seat141/screens/vault-1366.png) · [복원과 재제출 검증](testing/ubuntu-vault.md) |
| **Ubuntu 24.04 새 시험 서버와 수업 현황판 `f199b2ad85c3`** | [기관 인수 절차](operations/ubuntu-board.md) · [장비 점검](testing/assets/seat138/readiness.html) · [수령과 서명 확인](testing/assets/seat138/receive.html) · [현장 점검표](testing/assets/seat138/handover.html) |
| Ubuntu `f199b2ad85c3`의 원본 장비 장애에 대비할 때 | [사전 보관과 비상 복구](operations/ubuntu-emergency-recovery.md) · [담당자 점검표](testing/assets/seat140/recovery.html) · [원본 데이터 사본 없이 복구 시험](testing/ubuntu-emergency-recovery.md) |
| Ubuntu `f199b2ad85c3`에서 기존 수업을 새 서버로 옮길 때 | [교체와 복원 절차](operations/ubuntu-board-restore.md) · [오프라인 점검표](testing/assets/seat139/restore.html) · [성적·자료·재제출 검증](testing/ubuntu-board-restore.md) |
| 포털 `f199b2ad85c3`에서 재제출 뒤 공개 인원이 줄었을 때 | [시간순으로 집계 읽기](guide/board-capacity.html) · [40명 동시 제출 시험 결과](testing/board-capacity.md) |
| Mac IDE 0.5.42와 포털 `119301c96a60`의 제출과 좌석 교대 확인 | [7단계 현장 점검표](guide/mac-course-board.html) · [IDE·학생 포털·현황판 대조 결과](testing/mac-course-board.md) |
| 포털 검토판 `119301c96a60`에서 수업을 진행할 때 | [교수자 현황판과 두 좌석 점검](operations/course-board.md) · [일반판·Google 연동판 시험](testing/course-board.md) |
| Ubuntu `ac34029ae9c2` 통합 수령 폴더가 있는 기관 | [수령 화면](testing/assets/seat134/receive.html) · [서명 확인과 설치](operations/guided-delivery.md) · [장비 준비](operations/ubuntu-course-readiness.md) · [시험 근거](testing/guided-delivery.md) |
| Ubuntu `ac34029ae9c2` 설치가 중단되거나 빌드를 미리 확인할 때 | [중단 원인 확인과 같은 경로 재시도](operations/ubuntu-install-recovery.md) · [실패·재시도 시험](testing/ubuntu-install-recovery.md) |
| `ac34029ae9c2` 단일 ZIP으로 이미 수령한 기관 | [해당 서명과 설치 안내](operations/ubuntu-course-delivery.md) · [CPU별 수업 시험](testing/ubuntu-course-readiness.md) |
| 진행 과제와 미제출 학생, 같은 제목의 과제를 확인하는 포털 검토판 | [수업 개요에서 확인하기](operations/course-deadlines.md) · [두 판의 웹 시험과 IDE 수락 이력](testing/course-deadlines.md) |
| 새 Ubuntu 기관 시험 서버에 Python 수업용 설치 묶음 하나를 받을 때 | [검증·설치·첫 수업 점검](operations/ubuntu-publication-delivery.md) · [CPU별 시험 범위와 기록](testing/ubuntu-publication-delivery.md) |
| Ubuntu 24.04에서 시험지·성적·개인 자료와 Git 강의 코드를 운영하는 새 서버 | [`43753621c90a` 설치 파일 확인과 장비 교체](operations/ubuntu-publication.md) · [두 서버의 실제 수업 시험](testing/ubuntu-publication.md) |
| 관리자·교수자의 첫 분반 배정과 웹 제출을 확인할 새 서버 | [검토판 `6e6e9655ee88`의 설치와 수업 인계](operations/first-course-release.md) · [두 ZIP의 검증 기록](testing/first-course-release.md) |
| `08ca712571a0` · `6e6e9655ee88` 재부팅 시 자동으로 수업 열기 | [설치 계정과 프록시 선택](operations/ubuntu-boot.md) · [로그인 전 접속·재제출과 복구 시험](testing/ubuntu-boot.md) |
| `08ca712571a0` · `6e6e9655ee88` 재부팅 뒤 수업을 재개하기 전 | [전산 담당자용 전후 점검과 인쇄](operations/ubuntu-reboot-check.md) · [검증 결과와 범위](testing/ubuntu-reboot-check.md) |
| 공개한 성적·개인 자료를 바꾸거나 회수했을 때 | [백업 상태에서 확인하기](operations/backup-publications.md) · [이전 두 판 전용 점검기 2판](operations/ubuntu-transfer-review.md) · [검증 범위](testing/ubuntu-transfer-review.md) |
| `08ca712571a0` · `6e6e9655ee88` 수업을 다른 장비로 옮길 때 | [원본 중지부터 비공개 재제출까지](operations/ubuntu-transfer.md) · [설치판별 시험 범위](testing/ubuntu-transfer.md) |
| 새 Ubuntu 24.04 시험 장비 | [오프라인 설치와 첫 관리자 생성](operations/ubuntu-offline-install.md) · [설치 시험 결과](testing/ubuntu-offline-install.md) |
| 이미 `Autograde-Ubuntu-08ca712571a0-…` ZIP을 받은 경우 | [기존 ZIP과 검사기 사용](operations/ubuntu-handoff.md) · [설치·복구 시험 결과](testing/ubuntu-recovery.md) |
| 기존 Ubuntu `d833beb51633`의 재점검 | [검사기 선택과 40명 모의 수업](operations/ubuntu-field-check.md) · [CPU별 검증 범위](testing/ubuntu-field-check.md) |
| 접수 후 채점 대기가 긴 Ubuntu 시험 장비 | [전용 엔진 선택 절차](operations/field-engine.md) · [두 엔진에서 측정한 시간](testing/field-engine.md) |
| 접수 후 채점이 중단된 경우 | [전산 담당자 점검과 교수자 복구](operations/field-queue.md) · [엔진 장애 4건의 검증 결과](testing/field-recovery.md) |
| 신규 Mac 시험 서버 | `Autograde-Portal-Python-08ca712571a0/START.html`에서 판 선택 · [설치판과 시험 범위](testing/recovery-progress.md) |
| `d833beb51633`에서 채점 복구 화면이 필요한 경우 | [Mac·Ubuntu ARM64 갱신과 복귀](operations/retry-update.md) · [교수자용 복구 안내](operations/recovery-progress.md) |
| `08ca712571a0`에서 복구 요청 후 결과 확인 | [중단된 채점과 최근 요청](operations/recovery-progress.md#채점이-끝났는지-확인하기) |
| `98d4db2c0858` | [로그인 개선판으로 갱신·복귀](operations/login-update.md) · [Mac 시험](testing/login-update.md) · [Ubuntu 시험](testing/ubuntu-login-update.md) |
| 갱신 전 수업 인원과 서버 부하 확인 | [전산 담당자·교수자 현장 점검표](operations/ubuntu-login-update.md) |
| `58b007f9d7f6` | [채점 진행 화면 갱신](operations/progress-update.md) · [해당 버전 시험](testing/progress-update.md) |
| 수업 서버 장비 변경 | [동일 버전으로 이전](operations/relocation.md) · `98d4db2c0858` 전용 |

## 첫 수업과 서버 운영 · .62 설치와 .63 갱신 시험

| 하려는 일 | 시작 위치 |
| --- | --- |
| 수업 시작에 학생 로그인이 몰릴 때 | [학생 안내와 서버 운영 화면](operations/login-pressure.md) · [혼잡과 시도 제한을 구분하는 시험](testing/login-pressure.md) |
| 처음 설치하는 전산 담당자 | [신규 설치 ZIP 한 개 확인과 설치](operations/classroom-62.md) · [대상 장비별 시험 기록](testing/classroom-62.md) |
| 수업 전 서버 점검 | [서비스 중지와 HTTPS 오류 구분하기](operations/readiness-62.md) · [점검표와 검증 결과](testing/readiness-62.md) |
| 제출 후 점수가 나오지 않을 때 | [교수자·학생 대응](operations/python-outage-action.md) · [전산 담당자 대기열 점검과 복구 확인](operations/queue-62.md) · [시험 결과](testing/queue-62.md) |
| Python 채점 대기 시간과 디스크 쓰기 비교 | [전용 Ubuntu 시험 서버 설정](operations/engine-62.md) · [40명 시험과 종료 후 확인](testing/engine-62.md) |
| 웹이 열렸다가 닫히거나 복원 직후 접속 불가 | [빈 Ubuntu 시험 장비에서 웹 종료 진단](operations/web-diagnosis-62.md) · [검증 기록](testing/web-diagnosis-62.md) |
| 수업 전 실습실 점검 | [시간 기준 정하기](operations/classroom-timing-62.md) · [Ubuntu 모의 수업](operations/ubuntu-station-62.md) · [Windows·WSL2 좌석 교대](testing/windows-classroom-acceptance.md) |
| 수업을 준비하는 교수자 | [첫 수업 절차](operations/classroom-62.md#4-첫-수업) · [주소를 넣어 학생 안내 만들기](guide/first-class-62.html#teacher) |
| 수업에 참여하는 학생 | [로그인과 첫 제출](operations/first-portal-class.md#학생) |
| 접수한 과제의 채점이 늦어질 때 | [학생·교수자 확인 순서](operations/grading-progress.md) · [두 포털의 HTTPS 시험](testing/grading-progress.md) |
| Mac 실습실에서 과제 도구와 채점 결과를 확인할 때 | [0.5.42 학생·교수자 안내와 전달 파일](operations/mac-progress.md) · [공용 좌석, 장기 대기와 두 서버 시험](testing/mac-progress.md) |
| 개인 PC에 VS Code 확장을 설치할 때 | [0.5.42 설치와 기존 과제 열기](operations/vscode-progress.md) · [재제출 점수와 자동 정리 검증](testing/vscode-progress.md) |
| 기관용 Python 평가판에서 수업을 유지하며 갱신할 때 | [58b007f9d7f6 → 98d4db2c0858 전환과 복귀](operations/progress-update.md) · [중단 시험과 원본 대조](testing/progress-update.md) |
| 지난 과제와 제출 기록을 찾는 학생 · 개발판 | [마감된 과제, 최초 제출과 이전 최고점](operations/student-records.md) · [화면과 시험 결과](testing/student-records.md) |
| 과제명이 같아 제출 대상을 확인하려는 교수자·학생 · 개발판 | [이름이 같은 과제 선택](operations/assignment-choices.md) · [교수자·학생 결과 대조](testing/assignment-choices.md) |
| 제출별로 평가 근거를 남기는 교수자 · 개발판 | [루브릭 작성과 재평가](operations/rubric-workflow.md) · [검사 결과와 코드 검토를 합산한 예](testing/rubric-automatic.md) · [격리 채점과 점수 비교](testing/rubric-oci.md) |
| 비공개 평가를 백업하는 운영자 · 개발판 | [운영 화면의 변경 표시](operations/institution-operations.md#루브릭-이력-확인) · [복원 오류와 조치](testing/rubric-restore.md) · [복원 연습 보고서](testing/assets/restore97/restore.html) |
| Python 수업 서버의 최신 평가판을 확인할 때 | [설치판 선택과 마감 직전 접수 대응](operations/installed-submissions.md) · [기존 수업 복원](operations/installed-submissions.md#교체-서버에-복원할-때) · [Ubuntu 모의 수업 실행](operations/ubuntu-rehearsal.md) · [검증 기록과 한계](testing/ubuntu-operator.md) |
| 비공개 평가를 포함한 Python 수업 서버를 시험하는 전산 담당자 | [설치판 선택과 수업 점검](operations/rubric-installation.md) · [두 설치판의 복원·재제출 시험](testing/installed-rubrics.md) |
| 다음 IDE를 준비하는 실습실 담당자 · 개발판 | [설치본과 점검 도구 선택](testing/ide-candidate-94.md) · [Windows·WSL2 교대와 중단 복원](testing/windows-turnover-94.md) |
| Windows에서 WSL2 수업을 시험하는 담당자 | [0.5.41 한 좌석 설치 안내](guide/windows-seat-0541.html) · [설치 파일과 기관 서버 지정](operations/windows-seat-0541.md) · [좌석 교대 결과와 미확인 항목](testing/windows-seat-0541.md) |
| Mac에서 Python 수업을 시험하는 담당자 | [학생용 시작 화면](guide/mac-seat-0540.html) · [설치와 두 학생 교대](operations/mac-seat-0540.md) · [점수와 서버 복원 결과](testing/mac-seat-0540.md) |
| Mac IDE 0.5.41을 사용하는 담당자 | [수업별 IDE 창 공유 설정](operations/classroom-polling.md) · [Mac 0.5.41과 두 서버의 검증 결과](testing/classroom-polling.md) |
| Ubuntu 실습실에 IDE를 준비하는 담당자 | [0.5.41 설치와 수업 점검](operations/ubuntu-seat-0541.md) · [학생용 ZIP과 서버 연동 시험](testing/ubuntu-seat-0541.md) · [이전 0.5.40](operations/ubuntu-seat-0540.md) |
| 예전 코드를 받거나 수정하려는 학생 · 개발판 | [제출 코드 ZIP 받기와 IDE 복원](operations/student-sources.md) · [화면과 시험 결과](testing/student-sources.md) |
| VS Code에서 전송 후 접수번호가 없을 때 · 내부 미리보기 | [조회와 재전송 구분](operations/ide-receipt-85.md) · [0.5.39 직접 조회와 기존 서버 호환 시험](testing/ide-receipt-86.md) |
| .63 도구를 받았을 때 | [저장소 없이 ZIP 대조](operations/admin-receiving-63.md) · [브라우저·터미널 시험 결과](testing/admin-receiving-63.md) |
| .62 기관 서버에 IDE 접수 조회 추가 | [시험망 전용 .63 갱신·복귀](operations/lookup-update-63.md) · [두 판의 점수·코드 보존 시험](testing/lookup-update-63.md) |
| 서버 갱신·복귀 도중 중단 | [설치 상태 확인과 다음 조치](operations/switch-check-63.md) · [중단 재현과 복구 시험](testing/switch-check-63.md) |
| .63 시험 서버를 교체하거나 반납 | [설치 ZIP 대조](testing/lookup-recovery-63.md#인수-전-zip-네-개-검사) · [원본 대조 복원](operations/lookup-replacement-63.md) · [반납 전 최종 백업](operations/final-backup-63.md) |
| Git으로 서버 운영 | [기존 파일럿 통합 실행기](operations/pilot-full-stack-launcher.md) |

### 기존 설치 갱신과 이전

**.62 자료를 받았다면** [전산 담당자용 검증기](operations/admin-receiving-62.md)로 갱신·교체 자료 여섯 파일을 대조하세요. [오프라인 화면과 검사 결과](testing/admin-receiving-62.md)에서 파일 일치와 발행자 확인을 구분합니다.

기존 R10.49.61 기관 시험 설치를 사용하고 있다면 [갱신과 복귀 절차](operations/receipt-update-62.md)를 확인하세요. 제출 직후 연결이 끊기면 학생 포털이 기존 답안의 접수번호를 조회합니다. [설치 시험과 화면](testing/receipt-update-62.md)에서 실제로 답안이 한 번만 접수됐는지 확인할 수 있습니다. 기존 .62 수업을 새 장비로 옮길 때는 [교체 설치](operations/receipt-replacement-62.md)를 사용하세요.

전산 담당자는 [서버 갱신·장비 교체 시작 화면](testing/server-source-62.md#전산-담당자)에서 필요한 원본과 백업을 구분할 수 있습니다. 개발팀은 [서버 재빌드](operations/server-source-62.md)와 [구성품 검토](operations/receipt-scope-62.md)를 별도로 진행합니다. 아직 서명 전인 내부 시험 자료입니다.

**장비를 반납하기 전**에는 복원 시점까지 중지한 최신 자료를 보관할 수 있는지 확인하세요. 보관할 수 있다면 [교체 설치](operations/receipt-replacement-62.md)에서 백업과 직접 대조합니다. 원본을 먼저 분리해야 한다면 장비를 반납하기 전에 [최종 백업과 기록 발급](operations/final-backup-62.md)을 마치세요. [두 방법의 선택 기준과 시험 결과](testing/final-backup-62.md)에서 필요한 자료와 중단 조건을 확인할 수 있습니다.

## R10.49.61 서버 내부 검증

처음 설치하는 담당자는 [Python 모의 수업 설치와 인수 점검](operations/classroom-61.md)에서 시작하세요. [시작 화면](testing/assets/classroom74/install-1366.png)에서 서버 설치, 수업 준비, 운영·검토를 선택합니다. 학생에게는 [학생 안내](testing/assets/classroom74/student.png)만 전달합니다. [시험한 장비와 남은 확인 사항](testing/classroom-61.md)도 함께 확인하세요.

수업 직전에는 [실습실 PC 2~60대 연결 점검](operations/portal-access.md#실습실-pc)으로 누락된 좌석과 접속 오류를 확인하세요. [40석 결과 예시와 검증 범위](testing/campus-61.md)를 함께 제공합니다.

Ubuntu 24.04 시험 장비를 준비했다면 [기관용 모의 수업 안내](operations/ubuntu-station-61.md)에서 시작하세요. 도구 한 개와 서버 ZIP 한 개로 복원과 20명·40명 동시 제출을 확인합니다. [시험 결과와 재현 방법](testing/ubuntu-station-61.md)에서 확인 범위를 볼 수 있습니다.

| 확인할 사항 | 문서 |
| --- | --- |
| 수업 종료 직전 40명이 제출하면 얼마나 기다리나요? | [대기·채점 시간 그래프](testing/assets/ubuntu-68/index.html) · [시험 조건과 한계](testing/ubuntu-ide-61.md) |
| 실습 코드와 승인한 확장도 복원되나요? | [설치·백업 절차](operations/ide-recovery-61.md) · [기존 설치 갱신과 복귀](operations/ide-update-61.md) |
| 원본 서버를 반납하기 전에 무엇을 남겨야 하나요? | [최종 백업과 독립 기록](operations/final-backup-61.md) · [복사본 대조와 반납 점검표](operations/backup-copy-61.md) |
| 원본을 열 수 없어도 복원되나요? | [Mac 시험](testing/final-backup-61.md) · [Ubuntu 시험과 한계](testing/ubuntu-final-backup-61.md) |
| 기관에 배포해도 되나요? | [출시 전 점검](operations/commercial-readiness.md) · [설치판과 공급 자료 검토](testing/transition-67.md) |

## R10.49.60 내부 평가판

평가 자료를 받았다면 [시작 화면](testing/assets/entry60/class-1366.png)과 같은 `Autograde-Start-R10.49.60.html`을 여세요. [수업 준비·서버 설치·배포 검토](operations/field-release-60.md#처음-여는-파일)에서 시작합니다. Git 서버는 [통합 실행기](operations/pilot-full-stack-launcher.md)를 사용합니다.

[첫 수업 안내 만들기](guide/first-class-60.html) · [교수자·학생 화면](testing/assets/field-portal60/index.html) · [서버 설치와 갱신](operations/field-release-60.md) · [검수 결과와 남은 조건](testing/field-release-60.md)

채점기 포함판은 [장비와 계정 방식에 맞는 한 종류만 조립](operations/field-release-60.md#새-장비에-필요한-파일만-만들기)할 수 있습니다. 개발용 반복 검사에서는 [검증 후 임시 사본 자동 정리](operations/build-storage.md#서버-설치판과-채점기)를 사용하세요.

[공용 IDE 점수 화면과 현장 점검표](testing/assets/ide-seat/index.html) · [설치본별 시험 결과와 재현 방법](testing/ide-seat-turnover.md)

[Ubuntu 24.04 설치·갱신과 40명 동시 제출](testing/ubuntu-field-60.md) · [Mac 설치와 복귀](testing/field-mac-60.md) · [기관 도입 조건](operations/product-roadmap.md)

[개발 중간 산출물 자동 정리](operations/build-storage.md) · [Ubuntu x86-64 설치 자료와 채점기 검증](testing/ubuntu-x86-59.md)

[공용 PC 자리 교대 점검표](testing/assets/shared-seat/index.html) · [학생·조교 안내](operations/python-student-seat.md#학생-안내) · [로그아웃과 계정 교체 시험](testing/shared-turnover.md)

[기관 운영 검토 화면](testing/assets/field-operations.html) · [분반별 마감 시험과 실습 보고서 복원](testing/field-operations.md)

**다음 설치본 반영 대상** · [마감·채점 완료 시 보고서 편집 유지](testing/student-report-continuity.md)

**배포 담당자** · [채점기 포함판 6종의 구성과 고지문](operations/classroom-review-60.md) · [실습실 두 좌석 점검](operations/portal-access.md) · [배포 검토와 회신 접수](operations/source-responses.md)

</details>

<details>
<summary>이전 평가판별 화면과 설치 절차</summary>

[교수자·학생·관리자 화면 비교](testing/assets/refresh59/tour/operations.html) · [점수가 안 보일 때](testing/assets/refresh59/tour/operations.html#scores) · [40명 동시 제출 결과](testing/assets/refresh59/index.html) · [설치 시험](testing/refresh-release.md)

## 첫 수업 준비 · R10.49.59

[수업 화면 10단계](testing/assets/refresh59/tour/START.html) · [역할별 안내문 만들기](guide/first-class-59.html) · [평가판 시작과 설치](operations/classroom-59.md)

| 담당 | 먼저 할 일 |
| --- | --- |
| 교수자 | [담당 분반에서 수업 시작](operations/first-portal-class.md#교수자) → [첫 제출과 재제출](testing/assets/refresh59/tour/START.html#latest-submit) → [공용 PC에서 로그아웃](testing/assets/refresh59/tour/START.html#seat) |
| 학생 | [수강 상태 확인과 첫 제출](operations/first-portal-class.md#학생)에서 명단 확인, 계정 활성화와 실습 수령 코드를 구분합니다. |
| 전산 담당자 | [시험 장비 새 설치와 .58 수업 갱신](operations/classroom-59.md#시험-장비-새-설치) · [Git 서버](operations/pilot-full-stack-launcher.md) · [교수자 탭과 두 좌석 점검](testing/faculty-turnover.md) |
| 배포 담당자 | [설치판별 채점기·좌석 도구 검토](operations/classroom-review-59.md) · [서버 43건의 출처·고지 대조와 회신](operations/server-sources-59.md) · [분야별 검증 결과](testing/assets/provenance59/checked.json) |
| 검토 담당자 | [메뉴 구조](architecture/portal-information-architecture.md) · [설치와 복원 시험](testing/refresh-release.md) · [상용 출시 조건](operations/commercial-readiness.md) |

## 이전 평가판 · R10.49.58

[운영 현황과 수업 준비](operations/classroom-58.md) · [설치 시험](testing/operations-release.md) · [20명·40명 동시 제출](testing/assets/ops-linux58/index.html) · [작업자 중단 후 복구](testing/worker-recovery-58.md)

## 이전 평가판 · R10.49.57

[설치와 갱신](operations/classroom-57.md) · [로그아웃과 좌석 교대](testing/faculty-release.md) · [동시 제출](testing/capacity-57.md) · [배포 검토](operations/server-sources-57.md)

## 이전 평가판 · R10.49.56

[첫 수업 화면 9단계](testing/assets/first-course-portal/index.html) · [역할별 안내문](guide/first-class-56.html) · [설치·복귀](operations/classroom-56.md) · [검증 결과](testing/first-class-release.md)

## 이전 평가판 · R10.49.55

[역할별 첫 수업 안내](guide/first-class-55.html)에서 학교의 포털 주소와 학생 로그인 방식을 선택하세요. 학생에게는 학생 탭에서 저장한 안내를 전달합니다.

| 담당 | 시작할 곳 |
| --- | --- |
| 교수자 | [담당 수업 열기](guide/first-class-55.html#teacher) · [과제 공개와 재제출 확인](operations/first-portal-class.md#교수자) |
| 학생 | [로그인과 분반 선택](guide/first-class-55.html#student) · [과제 제출과 결과 확인](operations/first-portal-class.md#학생) |
| 기관 관리자 | [계정·분반 관리 화면](testing/portal-accounts.html) · [인증·권한 관리](operations/instructor-personal-auth.md) · [실제 화면 시험 기록](testing/faculty-accounts.md) |
| 전산 담당자 | [받은 ZIP 확인](operations/receipt-55.md) · [서버와 Python 채점기 설치](operations/classroom-55.md) · [기존 .54 수업 갱신·복귀](operations/server-55.md) · [Ubuntu 모의 수업](operations/ubuntu-practice-55.md) · [두 좌석 연결 점검](operations/seat-check-55.md) |
| 시험 담당자 | [통합 ZIP의 장비별 검증 범위](testing/classroom-55.md) · [서버 설치판과 갱신·복원 시험](testing/server-accounts-release.md) |
| 포털 개발자 | [역할별 메뉴와 로컬 실행](operations/portal-development.md) · [설치부터 화면 검사까지 한 번에 검증](testing/portal-checkout.md) |
| 배포 담당자 | [구성요소와 회신 검토](operations/server-sources-55.md) · [서명 범위와 전달 폴더 준비](operations/receipt-55.md#발행배포-담당자) · [남은 출시 조건](operations/commercial-readiness.md) |

[상단·수업 메뉴 기준](architecture/portal-information-architecture.md) · [화면별 전후 비교](testing/portal-menu-fit.html)

## 이전 평가판 · R10.49.54

[첫 수업 안내](guide/first-class.html)에서 역할과 분반의 학생 로그인 방식을 선택하세요. 포털 주소를 적용한 뒤 학생 탭에서 **학생 안내 저장**을 누르면 해당 분반에 맞는 학생용 절차만 저장됩니다.

| 담당 | 시작할 곳 |
| --- | --- |
| 교수자 | [첫 과제와 재제출 확인](guide/first-class.html#teacher) · [화면별 절차](operations/first-portal-class.md#교수자) |
| 학생 | [수강 신청과 공식 제출](guide/first-class.html#student) · [학생 화면 안내](operations/first-portal-class.md#학생) |
| 전산 담당자 | [준비할 일](guide/first-class.html#operator) · [Ubuntu에서 파일 하나로 수업·복원 점검](operations/ubuntu-practice.md) · [새 서버 설치와 .53 갱신·복귀](operations/server-54.md) |
| 품질·배포 담당자 | [설치 파일 재현과 시험 근거](testing/server-menu-fit-release.md) · [담당자별 배포 검토](operations/server-sources-54.md) · [상용 운영 전 확인 사항](operations/commercial-readiness.md) |

R10.49.54에는 짧은 화면의 수업 설정, 긴 수업명의 탭 정렬과 학습 자료 뒤로가기 보완이 포함됩니다. [화면 전후 비교](testing/portal-menu-fit.html) · [상단·수업 메뉴 기준](architecture/portal-information-architecture.md) · [회귀 시험](testing/portal-navigation.md)

## R10.49.53 시험판

[.52에서 갱신](operations/server-53.md) · [권한 확인 전후 비교](testing/portal-section-menu.html#access) · [당시 설치본의 검증](testing/server-access-release.md)

**내부 배포 검토**를 진행할 때는 [설치본별 출처 확인](operations/server-sources.md)과 [공급자 회신 기록](operations/source-responses.md)을 이용하세요.

## R10.49.52 시험판

**배포 담당자**는 [설치본별 구성과 재배포 확인 절차](operations/server-components.md)에서 R10.49.52 설치본 6종과 갱신본의 근거를 확인합니다.

**서버 ZIP을 전달받았다면** [압축을 풀기 전 발행자와 파일 확인](operations/server-intake.md)에서 시작합니다. 현재 R10.49.52는 실제 발행자 서명 전의 내부 시험판입니다.

**R10.49.52 신규 시험 서버**는 [기종별 통합 설치본 한 개](operations/server-delivery.md)로 설치와 점검·복원을 진행합니다. [메뉴와 화면 정렬 비교](testing/portal-section-menu.html) · [설치·제출·복원 시험](testing/server-delivery.md)

**이미 .51에서 모의 수업을 진행 중이면** [수업을 유지하며 포털 메뉴 갱신하기](operations/portal-menu-update.md)를 따르세요. [프로그램 복귀 후 재제출과 점수 대조](testing/portal-menu-update.md)도 확인할 수 있습니다.

## 이전 시험판을 사용할 때

**R10.49.51 수업 준비 점검 시험판**을 처음 사용하면 [새 서버 설정과 설치](operations/portal-setup.md)에서 시작하세요. [장비별 설치본 선택](operations/portal-compact.md)과 [모의 수업 시험 결과](testing/portal-setup.md)도 확인할 수 있습니다. 기존 .50 시험 수업이 있으면 [프로그램 갱신과 복귀](operations/portal-operations-update.md)를 따르세요.

[로그인 없이 서버 점검·수업 복원](operations/portal-operations.md) · [수업 시작 점검](testing/operations-backup-safety.md) · [갱신·복귀 시험](testing/portal-operations-update.md) · [백업 상태에 따른 조치](operations/institution-operations.md#백업-상태별-조치)

## R10.49.50 기관 평가를 시작할 때

| 담당 | 할 일 | 확인할 결과 |
| --- | --- | --- |
| 전산 담당자 | [파일 7개와 발행자 확인](operations/portal-institution-50.md) | [정상 확인과 파일 변경 사례](testing/portal-institution-50.md) |
| 서버 운영자 | [설치·갱신·복구](operations/portal-ux-release.md) | [기존 수업과 제출 이력 보존](testing/portal-ux-release.md) |
| 서버 운영자 | [설치 후 파일 점검](operations/portal-inspection-50.md) | [일치](testing/assets/installed50/match.html) · [차이가 있는 경우](testing/assets/installed50/differences.html) |
| 전산 담당자와 교수자 | [20명 모의 수업과 두 좌석 점검](operations/portal-field-50.md) | [회차별 점검표](testing/assets/institution50/visit-1366.png) |
| 납품 담당자 | [구성요소와 미해결 항목](testing/portal-field-50.md) | [자료별 첫 화면](testing/assets/field50/handoff-1366.png) |

기관 평가용 내부 자료입니다. 실습실 측정은 개발팀 시험 환경에서 얻은 값입니다. 실제 발행자 서명과 학교의 현장 승인, 재배포 검토가 남아 있습니다.

</details>

<details>
<summary>이전 평가판 화면과 파일럿 설치 방식</summary>

## 화면과 운영 자료

**포털 화면 비교**에서 [상단 메뉴와 모바일 정렬, 과제 복귀 화면](testing/portal-task-return.html)을 확인할 수 있습니다. [역할별 검증 절차](testing/portal-task-return.md)에는 분반 전환, 과제 삭제, 재제출 후 돌아가는 방법을 정리했습니다.

**판매·납품 검토**는 [R10.49.50 검토 자료 및 확인 범위](testing/portal-field-50.md)에서 시작합니다. 이전 R10.49.49 자료는 [기존 검토 절차](operations/portal-evidence.md)와 [당시 확인한 파일](testing/portal-evidence.md)을 참고하세요. 판별 승인 기록과 검토 결과는 섞지 마세요.

**수업 전 접속 점검**은 [관리자 화면과 실습실 PC에서 확인하는 순서](operations/portal-access.md)를 따르세요. 상태 주소는 정상인데 화면이 뜨지 않거나 로그인되지 않는 경우도 확인할 수 있습니다.

**[첫 수업 열기](operations/first-portal-class.md)**에서 모의 학생 한 명으로 과제 수령, 제출, 피드백과 재제출을 확인할 수 있습니다. 메뉴가 궁금하면 [교수자·학생 화면 비교](testing/portal-navigation.md)와 [전체 메뉴 구조](architecture/portal-information-architecture.md)를 확인하세요.

| 하려는 일 | 안내 |
| --- | --- |
| 학생이 수업에 참여하고 답안 제출하기 | [초대 링크와 계정 선택](operations/first-portal-class.md#학생) · [내 점수와 수정 힌트](operations/student-grading-feedback.md) · [공용 PC 사용 후 정리](operations/student-learning-export.md) |
| 교수자가 수업 준비하기 | [분반과 수강 명단](operations/student-membership.md) · [첫 Python 과제 만들기](operations/isolated-instructor-authoring.md#첫-python-수업-열기) · [학생별 자료 배포](operations/student-material-distribution.md) |
| 제출과 평가 관리하기 | [실습 교실](operations/classroom-live.md) · [재제출 코드 비교](operations/submission-timeline.md) · [학생별 점수와 학기 정산](architecture/semester-assignment-results.md) |
| 관리자가 서비스 점검하기 | [개인 계정과 MFA](operations/instructor-personal-auth.md) · [Google 로그인·Classroom 선택](operations/google-classroom.md) · [채점 상태와 백업·복구](operations/institution-operations.md) |

## 설치 방식 선택

- **R10.49.49 기관 평가판**은 [신규 설치와 .48 수업 갱신](operations/portal-lab-release.md)에서 시작합니다. [교수자 메뉴와 학생 점수 화면](testing/portal-lab-release.html) · [모의 학생 40명과 복원 시험](testing/portal-lab-release.md)
- **기관 전산 담당자**는 [R10.49.49 Ubuntu 실습실 준비](operations/portal-field-49.md)와 [작업자 수에 따른 점수 조회 시간 비교](testing/portal-field-49.md)를 확인하세요. 이전 판은 [.48 장비 점검](operations/portal-lab.md)과 [같은 IP에서 가입할 때 429 해결](operations/portal-shared-ip.md)을 참고하세요.
- **Windows 실습실**은 [설치 상태와 학생 교대 점검](testing/windows-classroom-acceptance.md)에서 시작하세요. [좌석별 결과 화면](testing/assets/windows-field/results-1366.png)에서 보류 원인과 다음 조치를 확인할 수 있습니다.
- **R10.49.48 기관 포털**은 [새 설치 또는 .47 수업을 유지하며 갱신](operations/portal-classroom.md)에서 시작하세요. [과제 목록 화면 비교](testing/portal-navigation.html#catalog)와 [설치·복원 결과](testing/portal-classroom.md)를 함께 확인할 수 있습니다. .46이면 [먼저 .47로 갱신](operations/portal-update.md)해 시험을 마치세요.
- **저장소 소스**를 사용할 때는 [신규 설치](operations/deployment-installers.md)와 [기존 Git 환경에서 포털 갱신](operations/pilot-full-stack-launcher.md)을 구분하세요. 새 메뉴를 확인하려면 Python 서버와 Next.js를 함께 갱신하고 [분반별 화면 연결과 프록시](operations/nextjs-pilot.md)를 확인합니다.
- **R10.49.46 Python 평가판**을 받았다면 [교수자 단일 파일 시연](operations/python-fast-class.md), [신규 설치](operations/python-fast-setup.md), [R10.49.45에서 갱신](operations/python-fast-update.md) 중 필요한 안내를 선택하세요. 화면과 명령은 배포 당시 버전을 기준으로 합니다.
- **실제 수업에 도입하기 전**에는 [기관 인수 기준](operations/product-roadmap.md)과 [출시 준비 현황](operations/commercial-readiness.md)을 확인합니다. 아래 이력에 포함된 로컬 파일럿 설정은 신뢰하는 시험 코드에 한해 사용합니다.

</details>

## 기능별 상세 문서

### 제품 구성과 실습 환경

- [Python 개인 실습 보고서 사용법](operations/python-lab-reports.md)과 [교육용 문서 작성 설계](architecture/collaborative-technical-writing.md)에서 과제별 양식, 실행 근거 연결, Git 이력과 교수자 검토 과정을 확인할 수 있다.

[채택한 설계 결정](../design/adr/0007-institution-practice-and-grading.md) · [기관 제품화 로드맵](operations/product-roadmap.md)

- [GS 1등급 사전상담 준비 자료](certification/gs/README.md). TTA 사전 체크리스트, 제품설명서, 사용자취급설명서와 기관설치형 후보의 시험 결과를 확인할 수 있다.

- [학생 PC에서 연습하고 서버에서 채점하기](operations/local-practice.md). 학생 실행 절차, 수업별 서버 실습 허용 및 공식 채점 검증을 다룬다.

- [실습환경 패키지 관리와 교내 LAN 화면 공유](architecture/lab-runtime-packages-and-screen-sharing.md)에서 과제 지정 Python 환경과 학생 승인형 IDE 창 공유의 범위를 확인할 수 있다. Windows 설치 후 점검은 [네이티브·WSLg 좌석 시험](testing/windows-classroom-acceptance.md)을 따른다.

### 사용성 검토와 인수 시험

- [공통 UX 설계·개발 지침](../design/portal-ux-guidelines.md)과 [기능별 UX 검토 양식](../design/templates/ux-design-review.md)은 포털과 IDE, 실습실에서 사용합니다. [메뉴 정렬 검증 절차](testing/portal-navigation.md#로컬-재현)로 데스크톱과 모바일 화면을 확인할 수 있습니다.
- [공통 UX 적용 결과와 재검증 시나리오](testing/common-ux-review-2026-11-20.md)에서 성적표 공개 미리보기, 결과 갱신, 수강 신청, 과제 일괄 관리의 변경 근거를 확인할 수 있다.
- [교수자·학생이 같은 과제와 점수를 확인하는 인수 시험](testing/role-consistency-2026-11-28.md)에서 두 역할의 기대 결과와 로컬 재현 방법을 확인할 수 있다.
- [학생 관점 사용성 평가](testing/student-usability-2026-11-22.md)에서 첫 로그인부터 과제 수령·피드백 확인까지의 관찰 결과와 개선 우선순위를 확인할 수 있다.

### 배포와 업데이트

- [기관·클라우드 설치 스크립트](operations/deployment-installers.md)는 Ubuntu·macOS·Windows/WSL2 실행기, SSH Ubuntu 배포, HTTPS·내부 DNS 설정, 개인 관리자 초기화와 백업을 다룹니다.

- [IDE 수업 서버 자동 검색](operations/ide-server-discovery.md): 학교 네트워크 설정을 변경하지 않는 mDNS 안내 프로그램, Mac IDE 검색·선택, 기관 설정 보관과 학생 자료 종료 정리.

- [Mac IDE 자동 업데이트](operations/ide-auto-updates.md), [기관용 서명·승인 절차](operations/ide-signed-releases.md): 교수자 승인 버전의 자동 다운로드·다음 실행 적용, 실패 시 이전 버전 복귀, 공용 세션 정리와 최초 채널 아이콘 설치.

- [Autograde 전용 IDE 설계](architecture/autograde-ide.md), [개념연구 준비·실행](operations/autograde-ide-poc.md): SQLite 유지, Code-OSS에 기존 확장 내장, 학습 홈과 AI 통제 경계. 서명된 학생 배포판·Windows/WSL 호환성 검증은 별도 단계.

- [Next.js 단계별 전환 계획](architecture/nextjs-migration-plan.md): Python 인증·채점·SQLite와 IDE API 유지, 교수자 결과 화면 우선, JSON 계약·SES UI 모듈·시험·롤백 기준.
- [Next.js 조회 파일럿 실행](operations/nextjs-pilot.md): 0~2단계 웹 빌드·CSV 수업 제한·20010 프록시·열린 화면 차단·기존 UI 복귀.
- [Next.js 조회 파일럿 검증](testing/nextjs-pilot.md): 합성 데이터와 로컬 HTTP·브라우저 시험, 운영 HTTPS 인수 구분.

### 과제와 평가

- [과제 이어하기·전환·재제출](operations/assignment-workspace-lifecycle.md)은 IDE 재시작과 기존 코드 보존, 과제 전환과 마감, 공용 PC 사용을 다룹니다.

- [강의자 과제 보관·삭제·복원](operations/assignment-archive-delete.md): 보관 후 삭제, 별도 삭제 목록, 학생 이력 보존과 보관 상태 복원.

- [학생용 상세 채점 결과·수정 가이드](operations/student-grading-feedback.md): 실패 단계·미검사 구분, 교수자 테스트별 안내, VS Code/Visual Studio 표시와 기존 공개본 적용 범위.

- [제출 학생 중심 실시간 결과](operations/live-student-results.md): 제출 우선·최근순, 5초 AJAX 갱신, 필터·스크롤 보존, 검증용 과제 집계 제외와 배포 절차.

- [제출 이후 과제 설명 보완](operations/assignment-document-revisions.md): 같은 과제 ID·수락·제출·점수 보존, 설명 버전·교수자 편집·학생 확장 조회, 서버/확장 업데이트와 미실시 시험.

- [교수자 개인 인증·분반 권한](operations/instructor-personal-auth.md): 개인 계정 발급·분반 할당·세션 회수, 웹/제출 조회 인가와 루브릭 등록자 기록. 기본 공유 모드와 학생 인증은 유지.
- [실제 제출물 루브릭 평가](operations/rubric-connected-assessment.md)에서 제출 원본, 공개된 검사별 판정, 교수자 검토와 비공개 이력의 연결 조건을 확인합니다.
- [교수자 웹 루브릭 관리](operations/rubric-web-mvp.md): 선택적 기준 입력·검토·불변 버전 등록/조회, 수업 범위 검증.
- [루브릭 모듈 1차 구현·로컬 시험](operations/rubric-local-mvp.md): 별도 SQLite/CLI 등록·승인·자동/수동 평가·이력과 제한된 SES 미리보기. 실제 제출/학생 결과 공개는 미연결.

### 기능 모듈과 화면 설계

- [루브릭 기반 평가 모듈](architecture/rubric-evaluation-plugin.md)은 교수자 기준 입력과 검증, 평가 방식과 공개 범위를 정의한 설계 문서입니다.
- [SES 소프트웨어 제품군(SPL) 사업화 설계](architecture/software-product-line.md): 공통 자산·제품별 변이점·제품 도출·사용권/권한 분리·고객별 배포·지원 조합·출시 gate.

- [전체 기능 플러그인·SES 조합 설계](architecture/platform-plugin-ses.md): 최소 Host와 필수/선택 provider, 전체 기능 경계, 구성 검증·활성화·권한·이벤트·단계적 이전. 설계이며 운영 전환은 미실시.
- [교수자 성취도 평가 플러그인](architecture/learning-achievement-plugin.md): 학습목표·루브릭·제출 증거, 성취 점수와 증거 충족률, 수동 검토·확정 이력·교수자 화면.

- [교수자 UI/UX 서버 적용](operations/instructor-ux-update.md): 수업 전환·통합 과제 목록·입력 복구·미저장 경고·케이스 편집·검증 자동 조회, 배포 확인과 후속 범위.

- [교수자 UI/UX 단계 0 시안·검사](testing/instructor-ux-wireframe.md): 승인된 상호작용 시안과 당시 반응형·테마·입력·점수 구분 시험 기록. 서버 시험과 구분.

- [교수자 서버 UI/UX 개선 계획](architecture/instructor-ui-ux-improvement-plan.md): 단일 운영 홈·교과목/분반 문맥, 통합 과제 목록, 검증/공개/마감 안내, 학생별 결과 검토, 단계별 구현·인수 기준과 1차 적용 연결.

- [학생 화면 사용성 개선](operations/student-ux-update.md): 마감 임박순·한국 시간·모바일 코드 발급, 복사·만료 안내, 미저장 코드 확인·현재 접수 결과 자동 확인과 적용 절차.
- [학생별 제출 이력·점수 변화·코드 비교](operations/submission-timeline.md): 0.5.4 재제출·통신 재시도 구분, 현재 점수와 이전 최고점, 관리자 이력·비교 화면과 배포 절차.

- [관리자 결과 화면 반응형 지원](operations/instructor-responsive-results.md): 표·카드 자동 전환, 분반 현황·제출 코드, 브라우저 검증과 적용 방법.

- [확장 0.5.2 · 간결한 UI와 다운로드 진단](operations/extension-download-diagnostics.md): 구현 범위, 학생/교수자 확인 방법, DB 업그레이드와 미구현·현장 검증 항목.

- [수락 후 다운로드 장애 진단 설계](architecture/download-troubleshooting.md): 목표 설계와 0.5.2 구현 안내 연결. 단계별 오류·완료 미확인 구분, 공용 PC 보호와 인수 시험.

- [수업 운영 개선·SES 모듈 설계](architecture/management-ses.md): Canvas 제외, 수명주기·보관/복원·보고서·학습 지원·권한·운영 구성.
- [SES 수업별 구성 미리보기](../examples/management/README.md): 실제 데이터 변경 없는 SES → PES 검증 도구와 두 수업 예시. 운영 모듈은 구현 예정.

### IDE 확장과 수업 운영 예제

- [VS Code 확장 소개·학생 사용법](../extensions/vscode/README.md)은 설치부터 수령 코드, 과제 열기, 제출과 결과 확인을 안내합니다.
- [Visual Studio 확장 소개·학생 사용법](../extensions/visualstudio/README.md): Community용 설치, 접수·채점 구분, 제출 범위와 FAQ.
- [확장 소개 페이지 관리·게시 안내](operations/extension-introduction.md): 학생용 소개와 개발 문서의 구분, 패키지 반영·Marketplace 등록 전 확인.

- [교수자 웹 관리 MVP 사용 안내](operations/instructor-web-mvp.md): 설정 활성화 → 수업·학생 등록 → 통합 과제·채점 작성·검증·공개. 운영 배포는 별도.

- [교수자 웹 관리 시험 기록](testing/instructor-web-mvp.md): HTTP·실제 컴파일·25명 동시 제출·마이그레이션과 미실시 환경 구분.

- [학생 전체 초기화 실제 실행 절차](operations/course-student-reset.md): 서버 중지 → 영향 확인 → 자동 백업·come2201 초기화 → CLI 재등록. 과제·다른 수업·파일 보존.

- [수업별 학생 초기화·재등록 설계](architecture/course-student-reset-mvp.md): 초기화 위험 작업·백업·영향 확인·재등록 UX. 웹 기능은 설계 단계, 별도 오프라인 도구 제공.

- [교수자 과제 자료 제출·검증 UX](architecture/instructor-assignment-validation-ux.md): 문제·파일·채점 자료 준비부터 검증 결과 수정과 공개까지 한 화면에 배치한 기준 설계.

- [과제 제출·검증 단계별 UX](architecture/submission-validation-ux.md): 학생 제출 5단계, 접수/채점 구분·오류 복구·공통 화면 계약. 교수자 화면은 별도 통합 작성 설계 참조.

- [수업·학생 등록 웹 MVP 설계](architecture/course-student-web-mvp.md): MVC·공통 디자인, 학기/분반별 수업, 학생 개별/CSV 등록, 비밀번호 초기화·수강 관리와 기존 데이터 보존. 구현 범위는 위 사용 안내 참조.

- [교수자 웹 과제 등록 MVP 계획](architecture/instructor-assignment-web-mvp.md): 예제/직접 과제 등록·검증·공개, 업로드 보안과 운영 인수 기준. 로컬 구현·시험과 실제 HTTPS 운영 승인은 구분.

- [COME2201 2026년 2학기 실습 10개](../examples/come2201-2026f/README.md): 주차별 C++ 설계 패턴 문제, 학생용 ZIP·교수자 채점 ZIP, 일괄 등록·검증·공개.
- [COME2201 실습 검증 기록](testing/come2201-2026f.md): 10개 과제의 실제 채점·수령·재제출 시험, 교수자 UI 개선과 원격 확인 상태.
- [옵저버·데코레이터 실습 문제](../examples/pattern-workshops/README.md): C++17 문제 → 학생 코드 작성 → 실행 검사 → 프롬프트 검토.

- [학생·교수자 화면과 수락 과제](operations/student-instructor-views.md): 학생 웹/교수자 웹 분리, VS Code 0.4.1의 수락 전용 목록과 서버 권한 검사.

- [일반 학생 제출 배포 준비](operations/student-deployment-preparation.md): 격리 staging 모드, readiness, 공개 전 필수 통과 조건. 아직 일반 학생 공개는 No-Go.

- [과제 등록·검증·공개와 마감 연장](operations/course-assignment-management.md): 2026-09-11부터 등록 기본값은 초안. 모범답안·오답 검사, 감사 기록, DB 업데이트 주의사항.

- [제출 기록·코드 복원 MVP](operations/submission-history-mvp.md): 두 확장의 서버 접수 원본 조회·새 폴더 복원·학생별 격리와 직접 시험 절차.

- [C/C++ Hello World 실습](../examples/hello-world/README.md): Linux/WSL2 서버 등록, Windows/VS2022 로컬 시험과 배점.
- [Visual Studio 2022/2026 개발·운영 참고](../extensions/visualstudio/DEVELOPMENT.md): Windows VSIX 빌드·검증과 미검증 항목.
- [Visual Studio 예외 점검](operations/visualstudio-exception-review.md): 인증·네트워크·제출·파일 처리의 수정 사항과 남은 현장 시험.
### 파일럿과 이전 구현 이력

- [독립 웹 파일럿 실행](operations/independent-web-pilot.md)은 학생 웹 20010, IDE API 20000과 `come3105`·`come2201` 예시를 사용하는 환경을 다룹니다.
- [독립 웹 인증 MVP 설계](architecture/independent-web-auth-mvp.md): 구현 구조와 보안·운영 경계.
- `requirements/mvp.md`: local CSV 파일럿의 전제, 기능·안전 요구사항과 성공 기준
- `requirements/student-platform.md`: WSL2, 학생별 주차 repository, Extension 제출,
  device authorization과 결과 제공 목표 요구사항
- `architecture/system.md`: direct-bundle 파일럿 component와 production 격리 목표
- `architecture/student-platform.md`: 웹 인증, Linux/macOS/WSL2 Extension, direct bundle 및
  Git repository 배포, submission/grading/result API 아키텍처
- `operations/security.md`: credential, sandbox, 장애와 backup 기준
- `operations/student-platform-mvp.md`: Git repository/container 기반 production 호환 모드
  참고 절차; local 파일럿에서는 사용하지 않음
- `operations/direct-bundle-mvp.md`: 환경변수·GitHub·Docker 없이 local CSV와 Extension으로
  배포·제출·`pilot-local` 채점·dashboard와 공용 좌석의 로그인별 새 코드·메모리 전용 token을
  시험하는 절차
- [이전 단일 교과목의 과제 수령 시험](operations/web-assignment-claim-pilot.md)은 기존 수업 비밀번호를 사용한 기록입니다. 신규 수업의 본인 확인과 수강 명단은 [학생 가입 안내](operations/student-membership.md)를 따릅니다.
- [operations/trusted-lan-pilot.md](operations/trusted-lan-pilot.md): 동일한 신뢰 LAN의 외부
  시험 PC에서 암호화되지 않은 HTTP로 기능 흐름만 단기 검증하고 즉시 session/code와 firewall
  허용을 폐기하는 명시적 opt-in 절차
- [operations/observer-pattern-pilot.md](operations/observer-pattern-pilot.md): 이전 Java/C++ 비교 예제 보존용. 옵저버
  패턴 과제를 등록하고 행동 기반 rubric, 학생 제출, dashboard와 오류 시나리오까지 검증하는
  교수자용 파일럿 절차
- `operations/go-live-checklist.md`: 합성·신뢰 코드 local 파일럿의 Go/No-Go와 복구 drill

- [테마별 가독성·제출 코드 확인](architecture/theme-and-submission-review.md): 웹 테마 자동 전환,
  Visual Studio 테마 연동, 교수자의 확인 필요 제출과 읽기 전용 코드/이력 열람.
- [VS2022/2026 확장 0.5.0·자동 업데이트](operations/visualstudio-updates.md): 제출 UX·테마 변경,
  Windows VSIX 빌드와 Marketplace 업데이트 배포 절차.
- [제출 접수·채점 확인 분리와 확장 UI 검토](architecture/visualstudio-submission-ux.md):
  구현 범위, 오류 처리, 화면 개선 우선순위와 Windows 현장 시험.
- [학생 채점 결과·교과목·분반 관리자](operations/results-and-course-admin.md):
  두 IDE 결과 요약 화면, 수정 필요 항목, 관리자 접속·분반 등록·집계 의미·인수 시험.

`requirements/mvp.md`와 `operations/independent-web-pilot.md`가 현재 파일럿 기준입니다.
`operations/web-assignment-claim-pilot.md`는 기존 단일 교과목 실행 모드의 참고 문서입니다.
`direct-bundle-mvp.md`의 활성화 코드 흐름은 loopback·호환 시험 기준입니다. `student-platform`
문서는 구현된 제출 vertical slice와 production용 repository/container 목표를 함께 설명합니다.
