# Autograde

Autograde는 프로그래밍 수업에서 과제를 배포하고 학생의 코드를 채점하는 기관 설치형 플랫폼입니다. 학생은 브라우저나 IDE에서 답안을 제출하고, 교수자는 채점 결과와 재제출 때 달라진 코드를 확인합니다.

**[첫 수업 시작하기](docs/operations/first-portal-class.md)** · [수업 개요 화면 보기](docs/operations/course-deadlines.md) · [학교 서버와 실습실 준비](docs/operations/deadlines-lab.md) · [설치판 확인과 지원 요청](docs/operations/institution-operations.md#설치판-확인과-지원-요청) · [전체 문서](docs/README.md)

처음 도입하는 기관은 시험 분반을 만들고 교수자 홈의 **모의 수업 준비 → 모두 받기**에서 [두 학생의 명단·개인 자료·성적표](docs/testing/assets/seat152/Autograde-First-Class.zip)를 받으세요. [덧셈 과제와 재제출](docs/operations/first-class-install.md#교수자와-학생)을 연습하고 학생별로 공개된 점수를 확인하세요.

개발판에서는 개인 마감이 남은 과제를 보관하기 전에 영향을 확인합니다. 학생이 실습 보고서만 수정했을 때도 운영 화면에서 백업에 반영됐는지 확인할 수 있습니다. [마감 연장과 백업 점검](docs/operations/classwork-protection.md)에서 새 동작과 기존 설치판의 차이를 확인하세요.

| 사용자 | 시작할 곳 | 먼저 확인할 내용 |
| --- | --- | --- |
| 학생 | [수업 참여와 제출](docs/operations/first-portal-class.md#학생) | 학교에서 받은 초대 링크를 열고 **내 수업 → 분반 → 실습 과제**에서 제출 방식을 확인합니다. |
| 교수자 | [시험 분반에서 첫 과제 공개](docs/operations/first-portal-class.md#교수자) | **담당 수업**에서 명단을 등록하고 모의 학생의 첫 제출과 재제출을 비교합니다. |
| 전산 담당자 | [설치 선택과 수업 전 점검](docs/operations/first-portal-class.md#전산-담당자) | 신규 설치, Git 서버 갱신, 평가판 갱신 중 해당 절차를 선택합니다. |
| 개발자 | [포털 개발 환경](docs/operations/portal-development.md) · [새 작업 환경에서 한 번에 검증](docs/testing/portal-checkout.md) | Python과 Next.js를 새로 설치하고 교수자·학생 메뉴와 재제출 결과를 Chrome에서 확인합니다. |

## 도입 검토와 시험 설치

받은 **파일명과 버전**을 먼저 확인하세요. 검토판에서는 합성 계정을 사용합니다. 기관 발행에는 발행자 서명, 실수업에는 [별도 운영 승인](docs/operations/commercial-readiness.md)이 필요합니다.

| 받은 파일 | 전산 담당자 절차 |
| --- | --- |
| `School-Lab` 또는 `School-Intake` · `3d1ca87cd4ba` | [학교별 발급과 수령](docs/operations/deadlines-school.md) 후 [설치와 두 좌석 점검](docs/operations/deadlines-lab.md)을 진행합니다. 설치한 서버에서 [패키지와 배포본](docs/operations/school-installed.md)을 대조합니다. |
| 공통 설치 도구 · `3d1ca87cd4ba` | [설치 도우미](docs/operations/deadlines-desk.md)에서 신규 설치 또는 기존 수업 갱신을 고릅니다. |
| 첫 수업 검토판 `7b9bba1fb0d4` · 서버와 웹 도구 ZIP | [서버와 웹 도구 함께 받기](docs/operations/first-class-web-intake.md)에서 두 ZIP을 확인한 후 [AMD64 사전 빌드 설치](docs/operations/first-class-prebuilt.md#3-내부-설치-시험의-판정-기준)로 이어집니다. |
| 첫 수업 검토판 `7b9bba1fb0d4` · 서버 ZIP 한 개 | [서버 단독 인수](docs/operations/first-class-intake.md)에서 CPU와 로그인 방식을 선택하고 [Ubuntu 설치와 관리자 등록](docs/operations/first-class-ubuntu.md)을 진행합니다. |

설치 후 교수자와 함께 재제출 점수와 공용 PC의 학생 교대를 확인합니다. 원본이 정상일 때 [백업과 파기 기록](docs/operations/first-class-recovery.md)을 별도로 보관하고 교체 서버에서 복원 연습을 합니다.

[기관 인수 시험](docs/testing/first-class-intake.md) · [Ubuntu ARM64 설치와 복원](docs/testing/first-class-ubuntu.md) · [AMD64 사전 빌드와 복원](docs/testing/first-class-prebuilt-x86.md) · [설치된 웹 파일 대조](docs/operations/first-class-web-audit.md) · [Mac 설치 시험](docs/testing/first-class-install.md)

| 다른 설치 상황 | 안내 |
| --- | --- |
| `2dd0e0b5835f`를 받은 기관 | [기존 두 ZIP 수령 방식](docs/operations/ubuntu-seat-intake.md)과 [첫 관리자 보조 도구](docs/operations/first-start.md)를 사용하세요. |
| `ac34029ae9c2`를 받은 기관 | [해당 판의 수령 도구와 설치 대조](docs/operations/guided-delivery.md)를 사용하세요. |
| 설치 ZIP으로 운영 중인 기관 | [보유한 버전의 설치·갱신·복원 절차](docs/README.md)를 사용하세요. 기존 서버에 새 시험판을 덮어쓰지 마세요. |
| Git으로 운영 중인 서버 | [운영 환경 백업](docs/operations/institution-operations.md) 후 [통합 실행기](docs/operations/pilot-full-stack-launcher.md)와 [Nginx 연결](docs/operations/nextjs-pilot.md)을 확인하세요. [학생 접수 확인과 40명 동시 제출 시험](docs/testing/receipt-pressure.md)에서 웹 지연과 채점 대기를 구별할 수 있습니다. |

<details>
<summary>이전 평가판의 설치 및 복귀 안내</summary>

**Ubuntu 오프라인 설치판 `08ca712571a0`** · [해당 판의 설치 절차](docs/operations/ubuntu-offline-install.md) · [화면 예시](docs/testing/assets/seat121/standard-1366.png) · [CPU별 시험 범위](docs/testing/ubuntu-offline-install.md)

R10.49.61 서버를 반납하거나 교체할 때는 [.61 최종 백업과 원본 유실 시 복원](docs/operations/final-backup-61.md)을 확인하세요. 원본에서 마지막 쓰기를 멈춘 상태로 먼저 기록을 발급해야 합니다.

**R10.49.61 서버를 검토하는 기관**은 [새 설치와 복원](docs/operations/ide-recovery-61.md), [.60에서 갱신과 복귀](docs/operations/ide-update-61.md), [Ubuntu 시험 기록](docs/testing/ubuntu-ide-61.md)과 [40명 동시 제출 그래프](docs/testing/assets/ubuntu-68/index.html)를 확인하세요. 서명 전 내부 검증용이며, 실수업에는 [출시 전 점검](docs/operations/commercial-readiness.md)이 남아 있습니다.

[.60 역할별 안내문 만들기](docs/guide/first-class-60.html) · [.60 포털 화면 보기](docs/testing/assets/field-portal60/index.html)

**R10.49.60은 합성 계정으로 시험하는 미서명 내부 평가판입니다.** 평가 자료에서 `Autograde-Start-R10.49.60.html`을 열면 수업 준비, 서버 설치, 배포 검토로 이동할 수 있습니다. Git 서버에는 설치용 갱신 ZIP을 사용하지 마세요.

| 하려는 작업 | 안내 |
| --- | --- |
| 처음 도입하거나 .59에서 갱신 | [평가판 설치와 복귀](docs/operations/field-release-60.md) · [채점기 포함판 검토](docs/operations/classroom-review-60.md) |
| 기존 Git 서버에 변경 반영 | [통합 실행기](docs/operations/pilot-full-stack-launcher.md) · [Nginx와 Next.js](docs/operations/nextjs-pilot.md) |
| 학생이 점수를 볼 수 없는 경우 | [접수와 공개 상태 확인](docs/operations/institution-operations.md#학생이-점수가-보이지-않는다고-할-때) · [재제출 결과 비교](docs/testing/field-portal-60.md) |
| 기관 환경에서 도입 여부 판단 | [시험 결과와 한계](docs/testing/field-release-60.md) · [출시 전 점검](docs/operations/commercial-readiness.md) |

[마감 때 보고서 편집 유지](docs/testing/student-report-continuity.md)는 .61 서버에 포함됩니다. Git으로 설치했다면 변경된 소스에서 웹을 다시 빌드하세요.

- **R10.49.59** · [시험 설치와 수업 갱신](docs/operations/classroom-59.md) · [첫 수업 10단계](docs/testing/assets/refresh59/tour/START.html) · [학생 안내문 만들기](docs/guide/first-class-59.html#student) · [검증 결과](docs/testing/refresh-release.md)
- **기존 R10.49.58을 유지하는 기관** · [.58 설치·복귀](docs/operations/classroom-58.md) · [검증 결과](docs/testing/operations-release.md) · [작업자 중단과 복구](docs/testing/worker-recovery-58.md)
- **기존 R10.49.57을 유지하는 기관** · [.57 설치·복귀](docs/operations/classroom-57.md) · [검증 결과](docs/testing/faculty-release.md)
- **기존 R10.49.56을 유지하는 기관** · [.56 설치·복귀](docs/operations/classroom-56.md) · [검증 결과](docs/testing/first-class-release.md)
- **기존 R10.49.55를 유지하는 기관** · [발행자 서명과 ZIP 확인](docs/operations/receipt-55.md) · [서버와 채점기 함께 설치](docs/operations/classroom-55.md) · [설치 및 시험 결과](docs/testing/classroom-55.md)

- **R10.49.55 기관 내부 평가판** · [새 서버 설치와 .54 수업 갱신](docs/operations/server-55.md) · [Ubuntu 모의 수업](docs/operations/ubuntu-practice-55.md) · [두 좌석 연결 점검](docs/operations/seat-check-55.md) · [개인 로그인과 계정·분반 관리](docs/operations/instructor-personal-auth.md) · [관리 화면 둘러보기](docs/testing/portal-accounts.html) · [설치·복귀 시험과 남은 조건](docs/testing/server-accounts-release.md)

- **R10.49.54 기관 평가판** · [교수자·학생 첫 수업 안내](docs/guide/first-class.html) · [상단·수업 메뉴 비교](docs/testing/portal-menu-fit.html) · [새 서버 설치와 .53 갱신](docs/operations/server-54.md) · [Ubuntu에서 모의 수업](docs/operations/ubuntu-practice.md) · [설치·복귀 시험](docs/testing/server-menu-fit-release.md) · [배포 전 출처 검토](docs/operations/server-sources-54.md). 합성 수업용이며 외부 배포 승인 전입니다. [.52에서 .53으로 갱신](docs/operations/server-53.md)과 [.46 이전 시험 절차](docs/operations/python-fast-setup.md)도 보존합니다.

</details>

- **설치 없이 살펴보기** · [Python 수업 시연](docs/operations/python-fast-class.md)에서 공개 예제를 실행하고 미리 채점한 두 제출본을 비교합니다. 오프라인 파일로 성적을 등록할 수 없습니다.
- **현재 소스로 설치하기** · [기관 설치형·클라우드 설치형](docs/operations/deployment-installers.md) 모두 기관마다 독립된 서버와 SQLite DB를 사용합니다. [Google 로그인과 Google Classroom](docs/operations/google-classroom.md)은 기관별로 각각 선택합니다. [SES 구성 모델](design/ses/institution-plugins.ses.json)에 네 가지 조합이 있습니다.

실제 학생의 제출을 받기 전에는 [기관 운영·복구 절차](docs/operations/institution-operations.md)와 [출시 전 검증 기록](docs/operations/commercial-readiness.md)을 확인하세요. `pilot-local`은 신뢰하는 시험 코드에만 사용합니다. [기존 시연 자료](#이전-시연-자료)는 보유한 파일과 버전이 맞을 때 참고하세요.

## 실습 환경과 운영 범위

학생은 공식 제출 후 [오류 위치와 수정 힌트](docs/testing/python-feedback.md)를 확인합니다. 교수자는 과제 상세에서 학생들이 많이 틀린 테스트를 확인하고 [학생별 결과·학기 정산](docs/architecture/semester-assignment-results.md)에서 학생별 또는 분반 전체의 점수와 제출물을 내려받습니다.

Autograde IDE는 Python 3.12를 내장하고, C17·C++17은 좌석의 컴파일러로 실행합니다. 교수자는 수업별로 원격 Linux 실습을 추가로 허용할 수 있습니다. Windows 네이티브와 WSL2는 각각 별도의 실습 환경입니다. [학생 PC 실습과 공식 제출](docs/operations/local-practice.md)

Ubuntu Desktop용 **Autograde IDE 0.5.26**을 제공합니다. 운영자가 Linux x64 배포본을 설치하고 앱 메뉴에 등록하면 학생은 **Autograde IDE** 아이콘으로 실습을 시작합니다. Python은 내장되어 있고, 로컬 C/C++ 실습에는 좌석의 GCC/G++ 또는 Clang을 사용합니다. [Ubuntu 설치 및 실습석 점검](docs/operations/autograde-linux-app.md)

[설계 결정 — 설치·실습·채점·데이터 보관](design/adr/0007-institution-practice-and-grading.md) · [제품화 로드맵과 기관 인수 기준](docs/operations/product-roadmap.md)

VS2022/VS2026용 [별도 Visual Studio 확장](extensions/visualstudio/README.md)의 소스와 빌드 절차를
제공합니다. C# 컴파일·서버 통신은 검증했으며 Windows VSIX 패키징·설치 시험은 남아 있습니다.
Windows 원격 채점 작업자는 후속 구현입니다.

VS Code 0.4.0 / Visual Studio 0.2.0 소스에는 [제출 기록·이전 코드 복원](docs/operations/submission-history-mvp.md)이
추가되었습니다. 서버 접수본을 학생별로 조회하고 현재 작업을 덮어쓰지 않는 새 폴더에 복원합니다.

기관 배포 담당자를 위한 [IDE 서명·기관 승인·배치 업데이트·복귀 절차](docs/operations/ide-signed-releases.md)를 제공합니다.
Mac·Windows·Linux·WSL 빌드에 기관 기본 주소와 구성/라이선스 inventory를 넣을 수 있습니다.
실제 OS 서명·공증과 기관 인수를 완료했다는 의미는 아닙니다.

기관 출시 준비를 위한 [전체 백업·복원, 사전 진단, 실습실 기기 운영](docs/operations/institution-operations.md),
[교수자 개인 로그인·관리자 MFA·계정 관리](docs/operations/instructor-personal-auth.md),
[웹 과제 작성과 격리 채점](docs/operations/isolated-instructor-authoring.md)을 제공합니다.
관리자는 `/instructor/operations`에서 채점 대기·백업·저장 공간·등록 기기를 확인합니다.
SQLite와 기존 파일럿 실행은 유지하며, 일반 학생 코드의 운영 채점에는 승인된 격리 실행을 사용합니다.
[반영 범위·적용 순서·남은 출시 인수 항목](docs/operations/commercial-readiness.md)을 먼저 확인하세요.

## 현재 권장 실행 흐름

웹 시작 화면 `/`에서 **교수자 포털**(`/instructor`) 또는 **학생 포털**을 선택합니다. Next.js를 연결한 학생 포털의 주소는 `/app/student`입니다.
교수자는 담당 수업 카드에서 과제·학생·실습 교실·평가·자료로 이동하고, 학생은 교과목 인증 후
내 수업에서 과제 수령·본인 제출 현황·개인 자료를 확인합니다. 최신 제출 점수와 이전 공개 최고점은
구분하여 표시합니다. [포털 운영 안내](docs/operations/role-portals.md),
[정보구조·고도화 설계](docs/architecture/role-portals.md)를 참고하세요.

포털 계정을 쓰는 학생은 회원가입 화면에서 **학번·본인 비밀번호**로 가입한 뒤 수업 목록에서 수강할 수업을 선택합니다.
교수자가 **명단·본인 확인**에서 등록한 학번과 일치하고 학생 본인 확인이 끝나면 수업에 연결됩니다. 로그인 후 **내 수업**에서 분반을 엽니다. 명단 CSV에는 비밀번호를 넣지 않습니다.
[회원가입·명단 연결 안내](docs/operations/student-membership.md)를 확인하세요.
교과목 정보는 SQLite에 저장하며 **수업 설정 → 삭제 범위 확인**에서 보관을 거치지 않고 영구 삭제할 수 있습니다.
[교과목 등록·수정·영구 삭제](docs/operations/course-permanent-deletion.md)를 참고하세요.

### 학생 실습과 자료 배포

**Autograde IDE**는 Code-OSS에 VS Code 확장을 내장합니다. 지원 범위와 AI 사용 제한은 [IDE 설계](docs/architecture/autograde-ide.md)와 [개발용 준비·실행·검증](docs/operations/autograde-ide-poc.md)을 확인하세요.

Mac IDE **0.5.18**은 선택형 **원격 Linux C/C++/Python 실습**을 제공합니다. 학생 PC에 컴파일러·Python·
Docker를 설치하지 않고 현재 코드를 서버에 저장한 뒤 실행하고, 실습 종료 시 원격 공간을
정리합니다. 기관 서버에는 별도 실행 관리자와 승인 이미지 설정이 필요하며 SQLite와 공식 채점은
유지합니다. Python은 진입 파일 1개와 프로젝트 모듈·표준 라이브러리를 지원하며 추가 패키지 설치는 제공하지 않습니다.
Java·디버거는 후속입니다. 운영 서버에 자동 적용되지 않으므로
[원격 실습 설치·사용·검증 안내](docs/operations/remote-learning-runtime.md)를 확인하세요.

교수자 웹의 **학생별 자료 배포**에서 `학번.pdf` 또는 `학번.zip`을 개별·일괄 등록할 수 있습니다.
학생은 수업에 연결된 계정으로 로그인하여 자신에게 배정된 파일만 받습니다.
성적과 무관한 학생별 자료는 공개 후에도 안내·기간·파일·배정 대상을 바로 수정할 수 있으며, 교체 전 파일과 요청 이력은 보존합니다. 여러 변경을 검토한 뒤 한 번에 공개하려면 **수정본 만들기**도 사용할 수 있습니다.
[자료 준비·배포·수령·서버 반영 절차](docs/operations/student-material-distribution.md)를 확인하세요.

[Git 기반 콘텐츠 관리·학생 로컬 동기화](docs/architecture/git-content-cms.md)의 1차 구현은
교수자 웹 **학습자료 → 강의자료**에서 자료를 즉시 공개하고, VS Code/Autograde IDE 0.5.9의
`강의자료 업데이트`로 변경된 파일만 캐시에 받은 뒤 별도 폴더에 저장합니다. 기존 개인 PDF/ZIP
배포와 답안 파일은 그대로 유지합니다. 예약·자동 수신·Next.js 콘텐츠 관리는 후속입니다.

교수자 **실습 교실**은 학생 카드·상세 팝업으로 IDE 연결, 최근 활동, 공식 제출·채점 상태를
실시간 조회합니다. 학생별 **IDE 요청**에서 공지·과제 열기·자료 동기화·환경 점검·저장 제출을
요청하고 학생 확인 및 처리 결과를 볼 수 있습니다. 학생 수락 전 실행하지 않으며,
기존 CMS와 Next.js 및 VS Code/Autograde IDE **0.5.11**에서 사용할 수 있습니다.
[실습 교실 사용·서버 적용·상태 해석](docs/operations/classroom-live.md)을 확인하세요.

VS Code/Autograde IDE **0.5.12**의 **내 학습내용 내보내기**에서 작성 중인 코드·이전 제출본·
강의자료를 골라 폴더나 ZIP으로 보관할 수 있습니다. 공용 실습 모드에서는 설치 환경의 정리 정책을 확인하세요. 작업 공간 밖에 내보낸 파일은 별도로 정리해야 합니다.
[내보내기·공용 좌석 실행·종료 절차](docs/operations/student-learning-export.md)를 확인하세요.

### 교수자 포털과 과제 관리

교수자 결과 화면은 선택적으로 **Next.js `/app`**에서 이용할 수 있습니다. 교과목·분반 선택,
제출 현황과 이번 점수·이전 최고점 조회를 제공하며 과제·학생 변경은 기존 관리 화면을 유지합니다.
기본 비활성화 상태이고 `git pull` 외에 별도 웹 빌드와 서버 설정이 필요합니다.
[관리자 파일럿 Git 업데이트·활성화·복귀 안내](docs/operations/nextjs-pilot.md)를 따릅니다.

학생 웹·교수자 관리 화면을 구분하고, VS Code **0.4.1**부터 `내가 수락한 실습`에는 현재 수령
코드로 수락한 과제만 표시합니다. [화면별 범위와 업데이트 안내](docs/operations/student-instructor-views.md).

일반 학생 제출을 위한 [배포 준비 1차](docs/operations/student-deployment-preparation.md)를 추가했습니다.
명시적인 `--isolated` 모드로 HTTPS·OCI staging을 실행하고 `/readyz`로 DB·저장소·작업자 상태를 확인합니다.
기존 파일럿 기본값은 유지하며 **실제 격리·성적 무결성·인증 검증 전 일반 학생 공개는 아직 No-Go**입니다.

과제 등록은 이제 **초안 → 모범답안·오답 검증 → 명시적 공개** 순서입니다.
기존 과제의 제출 ID를 유지하는 마감 연장도 제공합니다.
[업데이트·교수자 명령 안내](docs/operations/course-assignment-management.md)를 먼저 확인하세요.

이미 제출된 과제도 **설명 수정·이력**에서 안내문을 보완할 수 있습니다.
같은 과제 ID와 기존 점수를 유지하고, 학생에게는 별도 최신 설명을 제공합니다.
[설명 버전·서버/확장 업데이트 안내](docs/operations/assignment-document-revisions.md).

### 포털 계정과 IDE를 사용하는 파일럿

예시 설정에서는 웹 포털에 `20010`, IDE API에 `20000` 포트를 사용합니다. 기관에서 별도 주소를 제공하면 해당 주소를 따르세요. 학생은 회원가입, 분반 신청, 본인 확인과 명단 대조를 완료하고 과제 수령 코드를 발급받아 IDE에 입력합니다.
[독립 웹 파일럿 실행 안내](docs/operations/independent-web-pilot.md)에 설치, 명단·과제 등록,
두 포트 동시 실행과 외부 HTTPS 설정을 정리했습니다. VS Code 확장은 0.3.0 이상을 사용합니다.
아래 기존 단일 교과목 실행 절차와 활성화 로그인은 호환 모드 참고용입니다.

교수자 웹을 사용하는 신규 설치는 빈 수업 목록에서 시작합니다. 관리자가 수업과 분반을 만들고 교수자에게 배정합니다.
포털 계정을 쓰는 일반 수업에서는 담당 교수자가 학번 열만 있는 수강 허용 명단을 등록합니다. [학생 가입 및 본인 확인](docs/operations/student-membership.md) 절차를 참고하세요.
[Hello World 과제](examples/hello-world/README.md)로 Linux/WSL2 제출·채점과
Windows/VS2022·VS2026의 로컬 빌드를 시험할 수 있습니다. Windows 원격 채점은 후속 구현입니다.

운영자가 관리하는 CSV에서 서버 주소, 데이터 경로, 접속 방식과 채점 작업자 수를 설정합니다. 교과목·학생 계정·수강 연결은 SQLite에서 관리합니다.

학생은 8~128자 개인 비밀번호를 설정합니다. 수강 신청 후 교수자가 발급한 일회용 활성화 코드로
본인 확인을 마치고 수강 허용 명단에 학번이 있어야 수업에 접근할 수 있습니다.
과제 수령 코드는 10분 동안 한 번만 사용할 수 있습니다. URL이나 로그에 비밀번호와 코드를 남기지 마세요.

VS Code에는 서비스 주소만 유지하고 access/refresh token은 Extension Host 메모리에만 둡니다.
따라서 창 종료, `Developer: Reload Window`, WSL 재연결 뒤에는 새 수령 코드로 다시 연결해야
합니다. 시작 코드와 제출물은 파일 묶음으로 전달하므로 학생별 Git 저장소를 만들 필요가 없습니다.

> **로컬 시험 범위**
>
> `pilot-local`은 시험 코드를 서버 호스트에서 직접 실행합니다. 신뢰할 수 있는 모의 제출물에만 사용하세요. 실제 학생 코드, 비공개 테스트, 공식 성적 또는 외부 공개 서비스에는 사용할 수 없습니다. 기관용 시험 서버는 [격리 채점 설정](docs/operations/isolated-instructor-authoring.md)을 따르세요.

## 파일럿 범위

- local pilot config CSV 한 파일로 모든 운영 명령의 설정을 고정
- SQLite 교과목·회원 계정, 비밀번호 없는 수강 명단 CSV와 자동 수강 연결
- 교과목 삭제 범위 확인·키 입력 후 영구 삭제, 재시작 시 삭제 교과목 재생성 방지
- 학번 단건 추가 또는 UTF-8 CSV 명단 미리보기와 적용, 수강 중지·재활성화
- 교과목별·학생별 집계 조회와 회원 비밀번호 복구 코드 발급
- GitHub 없는 starter bundle 다운로드와 direct submission
- 비밀 없는 과제 접속 링크, 비밀번호 확인과 10분·1회용 과제 수령 코드
- 공용 좌석을 위한 메모리 전용 Extension token과 최신 로그인 1-session 정책
- Linux/macOS native 및 Windows WSL2 VS Code Extension
- VS Code 시작부터 약 30초마다 갱신되는 서버 도달 가능 상태 표시
- SQLite 제출 원장, 비동기 채점 worker, 결과 조회
- 교수자용 roster × assignment read-only dashboard
- 20명 이상을 가정한 동시 제출 regression test
- 기본 loopback HTTP, 외부 HTTPS reverse proxy와 명시적 이중 opt-in의 신뢰 LAN HTTP 시험

다음은 파일럿 실행 범위가 아닙니다.

- Docker/Podman, image registry, Kubernetes 또는 microVM 배포
- 실제 학생의 신뢰할 수 없는 코드 실행과 confidential hidden test
- 격리 없는 production 인터넷 운영, 공용·개방 LAN, 다중 서버와 고가용성
- GitHub repository 생성·권한 조정·PR 기반 제출
- LMS 성적 반영과 이의 신청 workflow

기존 Git exact-SHA 수집과 PyJevSim 주기 실행 코드는 호환 경로로 남아 있지만 direct-bundle
파일럿에서는 사용하지 않습니다. PyJevSim은 향후 instructor repository를 주기적으로
수집할 때만 사용합니다.

## 설치

Python 3.10 이상이 필요합니다. Extension을 직접 빌드할 때는 Node.js 22 이상,
Next.js 포털은 [웹 프로젝트의 버전 조건](web/package.json)에 따라 Node.js 26.x 또는 24.15.0 이상인 24.x를 사용합니다.
아래 CSV 기반 로컬 기능 시험에는 Docker가 필요하지 않습니다. 기관용 격리 채점은 [별도 설치 절차](docs/operations/deployment-installers.md)를 따릅니다.

```bash
cd autograde
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

## CSV 기반 파일럿 시작

환경변수 대신 운영자가 만든 config CSV를 모든 명령에 명시합니다. Repository에는
[`pilot/course.csv`](pilot/course.csv)와 20명
[`pilot/roster.csv`](pilot/roster.csv)가 바로 실행 가능한 예제로 포함됩니다. 이 파일의 학번과
비밀번호는 로컬 자동 시험만을 위한 합성 값이므로 외부 파일럿이나 실제 학생에게 사용하지
않습니다. 실제 roster는 repository 밖 또는 ignore된 local path에 두고 교수자만 읽을 수 있게
보호합니다. 상대
`data_root`는 config 파일 디렉터리의 전용 하위 경로여야 하므로 `.data`는
`pilot/.data`가 됩니다. 전체 절차는
[local CSV 파일럿 실행 가이드](docs/operations/direct-bundle-mvp.md)에 있습니다.
[C/C++ Hello World](examples/hello-world/README.md)로 시작하고, 설계 패턴 실습은
[C++ 옵저버 과제](examples/observer-cpp/README.md)를 사용합니다.
같은 신뢰 LAN의 다른 컴퓨터에서 HTTP로 짧게 기능을 시험할 때만
[신뢰 LAN 외부 접속 파일럿](docs/operations/trusted-lan-pilot.md)의 별도 config와 위험 수락
절차를 따릅니다.
개인 계정으로 과제를 수령하는 외부 HTTPS 흐름은
[웹 과제 수령 파일럿 가이드](docs/operations/web-assignment-claim-pilot.md)를 따릅니다.

```csv
key,value
course_key,cse101-pilot
data_root,.data
public_base_url,http://127.0.0.1:18080
listen,127.0.0.1
port,18080
grading_runtime,pilot-local
bundle_worker_count,4
```

Roster는 별도 파일입니다.

```csv
student_key,active,password
s001,true,042731
s002,false,
```

`password`는 active 학생마다 서로 다른 ASCII 숫자 6자리여야 하고, inactive 행은 비워야
합니다. 비밀번호 원문이 들어 있는 roster 전체를 학생에게 배포하지 말고, 신원을 확인한 개별
채널로 각 학생에게 자신의 비밀번호 하나만 전달합니다. POSIX에서는 파일 소유자가 현재
교수자이고 mode가 정확히 `0600`이어야 import할 수 있습니다.

명령 구조는 다음과 같습니다. 옵션의 최종 형태는 설치된 CLI의 `--help`를 기준으로 합니다.

```bash
.venv/bin/autograde-platform --pilot-config pilot/course.csv init
chmod 600 pilot/roster.csv
.venv/bin/autograde-platform --pilot-config pilot/course.csv student import pilot/roster.csv

.venv/bin/autograde-platform --pilot-config pilot/course.csv assignment bundle-add lab01 \
  --release-id lab01-v1 \
  --title 'Lab 01' \
  --starter examples/direct-bundle/starter \
  --assessment examples/direct-bundle/assessment \
  --data examples/direct-bundle/data \
  --max-score 10

mkdir -p pilot/activation-codes
chmod 700 pilot/activation-codes
.venv/bin/autograde-platform --pilot-config pilot/course.csv auth issue s001 \
  --output pilot/activation-codes/s001-login-01.txt
.venv/bin/autograde-platform --pilot-config pilot/course.csv serve
```

같은 roster를 다시 import하면 동일한 비밀번호는 변경하지 않습니다. 기존 DB와 CSV의 비밀번호가
다르면 기본적으로 안전하게 실패하며, 의도적으로 전체 변경을 검토한 경우에만 import 명령에
`--replace-passwords`를 추가합니다. 개별 분실 대응은 `student password-set STUDENT_KEY`를
사용합니다.

0.5.42 내부 시험은 [개인 PC용 VS Code 확장](docs/operations/vscode-progress.md)과 [공용 실습실 Mac IDE](docs/operations/mac-progress.md) 중 좌석에 맞는 절차를 따르세요. 일반 VS Code는 확장을 제거해도 작업 파일이 남습니다.

기존 외부 HTTPS 파일럿의 학생 절차는 다음과 같습니다.

1. 브라우저에서 과제 접속 링크를 열고 HTTPS domain·교과목·과제를 확인
2. 개인 계정으로 로그인한 뒤 수강 중인 분반에서 과제를 선택하고 10분·1회용 수령 코드 발급
3. 전용 수업 폴더를 VS Code workspace로 열고 신뢰
4. 설정의 서비스 origin이 교수자가 안내한 값과 같은지 확인
5. 하단의 **Autograde 서버: 연결됨** 표시를 확인
6. 왼쪽 **Autograde** 아이콘에서 **수령 코드 입력 및 다운로드**를 눌러 코드 입력
7. 현재 창에 생성된 과제 하위 폴더에서 문제 해결
8. 과제 행에서 **제출** 후 **채점 결과 보기**
9. 자리를 떠나기 전에 **로그아웃** 실행

수령과 다운로드에는 Command Palette가 필요하지 않습니다. 사이드바 버튼이 보이지 않거나
키보드로 실행해야 할 때만 `Autograde: Enter Assignment Claim Code and Download` 명령을
대체 경로로 사용합니다. 기존 `Autograde: Sign In`은 호환 login 경로입니다.
과제 행 오른쪽의 다운로드 아이콘과 **Assignments** 제목 표시줄의 **과제 파일 다운로드**
버튼도 같은 동작을 실행합니다.

Bundle 과제는 현재 수업 workspace 바로 아래에 내려받고 새 창을 열거나 workspace를
reload하지 않으므로 메모리 로그인 상태가 유지됩니다. 안전한 최상위 README가 있으면 editor
preview로 열고, 없으면 파일 탐색기에서 과제 폴더를 표시합니다.

서비스 주소는 다음 학생에게도 남을 수 있지만 credential은 남기지 않습니다. 명시적
로그아웃 없이 VS Code가 종료되면 메모리 token은 사라지지만 server session은 절대 수명
만료 또는 다음 로그인으로 교체될 때까지 남을 수 있습니다. 다운로드한 source/workspace와
브라우저·OS 사용자 profile은 별도 잔여물입니다. 공용 좌석에서는 로그아웃 후 학교의
workspace 삭제 및 browser/profile 정리 정책도 함께 수행합니다. 기본 Loopback HTTP는
신뢰된 동일 장비 파일럿 전용입니다. LAN 시험은 주소만 바꾸는 방식이 아니라 server의
`external_access_mode=insecure-http`와 Extension의
`autograde.allowInsecureHttpPilot=true`를 모두 켜고 로그인 때마다 별도 위험 확인을 거칩니다.
암호화가 생기는 것은 아니므로 합성·사전 검토 데이터에만 사용합니다.

기본 loopback profile의 Dashboard는 config의 `public_base_url` 뒤에 `/instructor`를 붙인
주소에서 확인합니다. 사용자 이름은 `instructor`, 암호는 config의 `data_root`에 생성된
`platform-instructor-token` 파일 내용입니다. `insecure-http` LAN profile에서는 Basic
credential을 평문으로 받지 않도록 dashboard endpoint가 비활성화되며 교수자 CLI로만 결과를
확인합니다.

## 검증

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q tests/integration/test_bundle_platform_25_load.py
.venv/bin/python -m pytest -q tests/integration/test_assignment_claim_25_load.py

cd extensions/vscode
npm test
npm audit --omit=dev
shasum -a 256 -c SHA256SUMS
```

자동 시험의 fake grader와 `pilot-local`은 파일럿 기능을 검증하기 위한 것입니다. 이 시험의
성공은 임의 코드에 대한 host 격리, network 격리 또는 production 안전성을 증명하지 않습니다.
실제 파일럿 진입 판정은 [파일럿 Go/No-Go 체크리스트](docs/operations/go-live-checklist.md)를
따릅니다.

## 배포 단계 계획

실제 수업으로 확장할 때 채점기를 API 서버와 분리하고, disposable Linux Docker/Podman
worker 또는 microVM에서 실행합니다. 최소한 non-root user, read-only root filesystem,
network 차단, capability 제거, CPU/memory/process/time/output 상한, immutable runner digest,
job별 workspace 폐기를 적용합니다. Confidential test가 필요하면 학생 process가 assessment와
정답 데이터를 읽을 수 없는 별도 child sandbox가 필요합니다.

GitHub repository 호환 모드를 선택하는 경우에만 read-only GitHub App, exact-SHA fetch와
PyJevSim 주기 collection을 구성합니다. 이는 학생 인증과 별도 credential 영역입니다.

상세 설계는 [MVP 요구사항](docs/requirements/mvp.md),
[학생 플랫폼 요구사항](docs/requirements/student-platform.md),
[학생 플랫폼 아키텍처](docs/architecture/student-platform.md),
[보안 기준](docs/operations/security.md)에서 확인할 수 있습니다.

## 이전 시연 자료

각 시연본은 별도의 예제와 설치 조건을 사용합니다. 파일명에 표시된 버전의 안내를 따르세요. 정답과 비공개 테스트가 포함된 교수자 자료는 학생에게 전달하지 마세요.

<details>
<summary>R10.49.44 평가판과 Mac 앱 1.13</summary>

R10.49.44 평가판은 [Python 수업 시연과 실습실 확인 안내](docs/operations/python-classroom-1049-44.md)를 따라 진행하세요. 교수자용 HTML 한 장에서 69점을 70점으로 바꾸고 반복문의 실행 과정을 확인할 수 있습니다. 출제부터 재제출까지의 실제 모의 수업 화면과 20명 동시 제출 시험 결과도 담았습니다.

| 목적 | 시작할 자료 |
|---|---|
| 설치 없이 교수자에게 설명 | `Autograde-Python-Faculty-R10.49.44.html` |
| 새 답안을 실제로 채점 | [Mac 앱 1.13과 로컬 Docker](docs/operations/python-mac-classroom-113.md) |
| 빈 시험 서버에 수업 만들기 | `Autograde-Python-Setup-R10.49.44`의 `START.html` |
| Ubuntu 24.04에서 20명 동시 제출 점검 | `Autograde-Ubuntu-Field-R10.49.44`의 `START.html` |

교수자용 자료에는 풀이가 포함됩니다. 학생에게는 포털 수강 링크만 공유하세요. 기관 평가판은 별도 설치 파일로 제공합니다.

</details>

<details>
<summary>Mac 1.9 시연과 R10.49.40 설치 자료</summary>

**Mac에서 실제 분반 수업을 시연하려면** [Mac 앱 1.9 실행 안내](docs/operations/python-mac-faculty-19.md)를 여세요. 01분반 과제를 02분반에 복사하고, 학생이 60점에서 100점으로 수정한 코드까지 한 수업에서 확인할 수 있습니다.

**오프라인으로 설명하려면 [Python 수업 데모](docs/operations/python-teaching-demo.md)를 사용하세요.** 교수자 전용 ZIP을 풀고 Chrome에서 `START.html`을 열면 됩니다. 실제 학생 정보와 로그인 없이 세 장면을 확인할 수 있습니다.

| 보여 줄 장면 | 시연할 내용 |
|---|---|
| ① 코드 실습 | 틀린 입력을 확인하고 Python 한 줄을 고쳐 60점에서 100점으로 올립니다. |
| ② 성적 공개 | 실습 점수 공개 전후를 비교합니다. 시험 0점과 실습 미제출을 구분합니다. |
| ③ 동시 제출 | 모의 학생 20명의 첫 제출과 재제출에서 접수까지와 점수 확인까지 걸린 시간을 비교합니다. |

**직접 서버에서 진행할 때**는 [Mac 앱 1.9](docs/operations/python-mac-faculty-19.md)에서 과제를 내고 [성적표에 시험·출석과 실습 점수 함께 공개하기](docs/operations/python-semester-gradebook.md)를 따릅니다. 학생에게는 과제 페이지에서 생성한 학생용 자료만 전달하세요.

**전산 담당자는** [Ubuntu 24.04 모의 수업과 두 좌석 점검](docs/operations/python-ubuntu-field-1049-40.md)으로 별도 장비와 실습실을 확인하세요. [R10.49.39에서 .40으로 갱신](docs/operations/python-transfer-update-checks.md)은 같은 판의 기관 평가본에만 적용됩니다. Git 파일럿·클라우드·수정본은 대상에서 제외합니다.

</details>

<details>
<summary>R10.49.20~.27 시연과 실습실 시험</summary>

## Python 수업 시연

**R10.49.27을 사용한다면** [교수자용 5분 시연](docs/operations/python-first-class.md)에 따라 `Autograde-Python-Faculty-R10.49.27.zip`을 모두 풀고 Chrome에서 `START.html`을 엽니다. 자전거 요금 과제를 한 줄 고쳐 점수 변화를 살펴보고, 배점을 바꾼 뒤 과제 설명에 남은 오류도 찾아보세요. 이 ZIP에는 정답이 있습니다. 학생에게는 **배포 전 파일 확인**을 통과한 학생용 ZIP만 전달하세요.

**R10.49.27 실습실을 시험할 때** [Ubuntu 24.04에서 20명 모의 수업 진행하기](docs/operations/python-ubuntu-field-1049-27.md)를 따라 별도 시험 PC에서 40건의 제출과 결과 조회를 확인하세요. 이미 기관용 R10.49.25나 R10.49.26을 설치했다면 [기존 서버 갱신 절차](docs/operations/python-classroom-update-1049-27.md)를 확인하세요.

**빈 서버에서 첫 분반을 열려면** [첫 Python 수업 열기](docs/operations/isolated-instructor-authoring.md#첫-python-수업-열기)에 따라 교수자 배정, 수강 명단 등록, 학생 초대 후 덧셈 과제의 60점 답안을 100점으로 수정하는 과정을 시험하세요.

**교수자가 직접 출제하고 채점하려면** 준비한 Apple Silicon Mac에서 Docker Desktop을 켜고 `Python 수업 시작.command`를 여세요. [실시간 시연 안내](docs/operations/python-live-class.md)에 과제 제작, 비공개 검증, 학생 제출, 과제별 점수와 피드백 확인 순서가 있습니다. 임시 수업에는 모의 학생 3명만 사용합니다.

**이전 시연본을 보유한 경우** `Autograde-Python-Demo.zip` 전체를 풀고 Chrome에서 맨 위의 `START.html`을 엽니다. [이전 시연본 안내](docs/operations/python-demo.md)를 따라 31분의 요금 계산을 고치고 학생의 세 차례 제출 기록과 이전 최고점을 확인하세요. 공개 예제는 브라우저에서 직접 실행하며, 점수는 별도 모의 수업에서 서버가 채점한 기록을 보여 줍니다. 새 과제를 만들 때는 [교수자 과제 작성 안내](docs/operations/isolated-instructor-authoring.md)를 확인하세요.

**기존 R10.49.20 묶음**을 사용하는 경우 [해당 버전의 안내](docs/operations/python-r1049-20.md)를 따르세요. 별도 시험 서버와 설치 절차는 아래 표에 있습니다.

**학생 배포**에서 `Autograde-Bicycle.zip` 또는 `Autograde-Cafe.zip` 하나만 전달하세요. 상위 묶음에는 정답과 비공개 평가 자료가 있습니다.

| 하려는 일 | R10.49.20에서 시작할 곳 |
| --- | --- |
| 실제 제출과 서버 채점 확인 | [Mac에서 직접 채점하기](docs/operations/python-r1049-20.md#이-mac에서-직접-채점하기) 또는 [수업 서버에서 사용하기](docs/operations/python-r1049-20.md#수업-서버에서-사용하기)에서 모의 학생의 60점 → 100점 → 60점과 이전 최고점을 확인합니다. |
| 설치와 좌석 점검 | [Ubuntu 24.04 서버 준비](docs/operations/python-ubuntu-lab-handoff-20.md), [Windows 학생 파일 점검](docs/operations/python-student-windows-4920.md) 후 시작 화면의 ‘실습실 점검’을 엽니다. |
| 학기 과제 정산 | [학기 정산 안내](docs/architecture/semester-assignment-results.md)에서 학생별 점수 CSV와 제출물 ZIP을 확인합니다. |
| 도입 검토 | [배포본과 현장 검수 기록](docs/operations/python-field-1049-20.md), [판매 전 검수 현황](docs/operations/commercial-readiness.md)에서 시험한 범위와 기관에서 확인할 사항을 구분합니다. |

</details>

<details>
<summary>R10.49.16 교수자용 시연과 이전 배포 파일</summary>

**처음 시연한다면** [교수자용 3분 수업 체험](docs/operations/python-feedback-workshop.md)부터 시작하세요. Chrome에서 `Autograde-Python-Feedback-Workshop-R10.49.16.html`을 열면 학생 세 명의 같은 오답을 확인하고 두 명에게만 힌트를 보낼 수 있습니다. 학생 A 화면에서 40분과 41분의 자전거 요금을 비교하고, 한 줄을 고쳐 60점에서 100점으로 오른 이유를 설명합니다. Python은 브라우저에서 실행되고 모의 기록은 탭을 닫으면 사라집니다.

**실제 서버 채점까지 시연한다면** [Mac에서 5분 수업 진행하기](docs/operations/python-feedback-rehearsal.md)를 사용하세요. 최신 소스로 만든 시연에서는 학생이 첫 제출본을 불러와 교수자 힌트를 읽고, 두 입력의 결과를 비교하며 코드를 수정합니다. 교수자는 공식 재제출 뒤 점수와 변경된 줄을 확인합니다. 이 편집기 변경은 기존 R10.49.16 설치 파일에는 포함되지 않았습니다.

**학생에게는 `Autograde-Student-Bicycle.zip`만 전달하세요.** 교수자용 파일에는 정답과 비공개 테스트가 들어 있습니다. [수령 대상과 배포 파일 확인](docs/operations/python-feedback-receipt.md)에서 `VERIFY.html`을 열고 **학생**을 선택해 ZIP을 확인하세요.

| 하려는 일 | R10.49.16에서 시작할 곳 |
| --- | --- |
| 내 과제로 시연하기 | [교수자용 시연 ZIP과 과제 만들기](docs/operations/python-feedback-delivery.md)에서 교수자 전용 ZIP을 풀고 `START.html`을 여세요. |
| 실제 제출과 서버 채점 확인하기 | [Mac 임시 수업](docs/operations/python-feedback-rehearsal.md) 또는 [기관 시험 분반](docs/operations/python-r1049-16.md#5-교수자와-학생이-함께-검수할-항목)에서 피드백 확인과 재제출을 구분하고 학생별 변경 코드를 대조합니다. |
| 실습실 설치와 교내망 검수 | [시험 서버 설치·갱신·복구](docs/operations/python-r1049-16.md)와 [좌석 점검](docs/operations/python-r1049-16.md#실습실-좌석과-교내-네트워크-확인)을 진행합니다. |
| 학기를 마무리하기 | [학기 과제 정산](docs/architecture/semester-assignment-results.md)에서 학생별 점수 CSV와 제출물 ZIP을 받습니다. |
| 도입 검토하기 | [기관 구성 명세 2판](docs/operations/python-institution-evidence-16.md)과 [판매 전 검수 현황](docs/operations/commercial-readiness.md)에서 검증 범위와 남은 작업을 확인합니다. |

</details>

<details>
<summary>이전 시연 파일과 R10.49.7~R10.49.15 설치 안내</summary>

**[학생용 파일 확인과 기관별 구성 명세](docs/operations/python-institution-review-15.md)**에서 R10.49.15 검토 절차를 확인하세요. 별도 검토 묶음의 `check-files.html`을 열면 교수자 시연 ZIP에서 검증된 학생용 연습 ZIP만 따로 저장할 수 있습니다.

**[R10.49.15 교수자 시연](docs/operations/python-feedback-delivery.md)**에서 시작하세요. 교수자 전용 ZIP의 `START.html`을 Chrome으로 열면 인터넷 없이 Python 코드를 실행하고, 한 줄 수정 전후의 60점과 100점을 비교할 수 있습니다. 같은 문제를 틀린 학생 중 두 명에게만 힌트를 주고 확인 기록을 살펴보려면 [Mac에서 모의 수업 실행](docs/operations/python-feedback-rehearsal.md) 또는 [기관용 서버 설치와 검수](docs/operations/python-r1049-15.md)를 따르세요. 학생에게는 학생용 연습 ZIP만 전달합니다.

**교수자에게 직접 시연할 때**는 [Python 수업 리허설](docs/operations/python-rehearsal.md)을 사용하세요. `Autograde-Python-Rehearsal-Instructor-Only.zip`을 풀고 Chrome에서 `START.html`을 열면, 수정한 코드를 실제로 실행해 채점하고 이전 제출과 비교합니다. 기본 과제 12개, 소수 정밀도 예제와 직접 만든 과제 ZIP을 지원합니다. 정답과 비공개 자료가 들어 있으니 학생에게 전달하지 마세요.

**R10.49.11 기관 평가판**의 최상위 `START.html`에서는 [교수자 시연과 학생 자료 배포](docs/operations/python-handoff-1049-11.md)를 진행합니다. 동봉된 `Autograde-Python-Instructor-Only.zip`의 성적 비교는 미리 채점한 기록을 보여 줍니다. 학생에게는 **student 폴더의 ZIP만** 전달합니다.

[과제 직접 출제하기](docs/operations/python-authoring-check.md) · [수업 중 제출 장애 대응](docs/operations/python-outage-action.md) · [전산 담당자 설치 안내](docs/operations/python-r1049-11.md) · [배포 파일 검증과 재구성](docs/operations/python-evaluation-release.md) · [기관용 구성 명세와 고지 검토](docs/operations/python-institution-review.md)

**5분 시연 ZIP**을 받았다면 압축을 모두 풀고 Chrome으로 `START.html`을 여세요. **Python 실습 열기**에서 직접 코드를 고친 뒤 **점수와 제출본 비교하기**에서 최신 제출과 최고점에 해당하는 모의 기록을 비교합니다. [시연과 서버 점검 안내](docs/operations/commercial-readiness.md#python-수업-시연과-제출물-다운로드-사전-점검)에서 설치 파일을 구분할 수 있습니다.

**[3분 실습](docs/operations/python-web-resume.md#3분-시연) 단일 파일**을 받았다면 `Autograde-Python-Resume.html`을 Chrome에서 열고 **코드 실습 → 예제 실행**을 누릅니다. 자전거 대여료 계산에서 31분 요금을 고치면 공개 예제 통과 수가 2/3에서 3/3으로 바뀝니다. 이 파일의 코드 실행은 브라우저에서 이뤄지고, 점수 화면은 모의 학생의 채점 기록입니다.

### 직접 채점하고 수업 운영하기

| 하려는 일 | 준비할 파일과 첫 단계 |
| --- | --- |
| Mac에서 실제 제출·재로그인·최신 답안 복원 | [Mac 교수자 실습 10.49.8](docs/operations/python-mac-1049-8.md)에서 `Autograde-Python-Professor-10.49.8-arm64.zip`을 풀고 **START.html → Mac에서 직접 채점**을 누릅니다. 자전거 문제로 60 → 100 → 60점과 복원한 코드, 정산 파일을 대조하세요. |
| 앞서 받은 10.49.7로 덧셈 수업 진행 | [Mac 교수자 시연 10.49.7](docs/operations/python-mac-1049-7.md)에서 준비 사항을 확인하세요. `Autograde-Python-Professor-10.49.7-arm64.zip`을 풀고 최상위 `START.html`을 엽니다. 실제 제출에는 Apple Silicon Mac과 Docker Desktop이 필요합니다. |
| 분반에 과제를 예약하고 학생에게 전달 | [기관 시험판 R10.49.7](docs/operations/python-r1049-7.md#시험-분반에서-직접-운영하기)에서 교수자와 모의 학생이 서로 다른 브라우저 프로필로 로그인합니다. 교수자는 연습 ZIP과 웹 공식 제출을 모두 허용합니다. |
| 다른 PC에서 마지막 제출본으로 다시 실습 | [웹 제출본 복원 시험](docs/operations/python-web-resume.md#실제-학생-포털에서-확인)은 **별도 신규 설치 시험본**에서 진행합니다. 이전 10.49.7 버전의 Mac 앱과 기관 시험판에는 이 기능이 없습니다. 제출 전 수정한 코드는 자리를 옮기기 전에 `main.py`로 저장하세요. |
| 수업을 마치고 점수와 답안 대조 | [학기 과제 정산](docs/architecture/semester-assignment-results.md)에서 같은 기준으로 전체 학생 점수 CSV와 제출물 ZIP을 받습니다. 임시 수업을 종료하기 전에 확인하세요. |

Mac 시연에서 **제공된 덧셈 과제는 70점 → 100점**, [교수자가 직접 만든 덧셈 과제](docs/operations/python-mac-1049-7.md#현장에서의-확인)는 **60점 → 100점**입니다. 모의 계정만 사용하세요. 교수자용 ZIP에는 정답과 비공개 테스트가 있습니다. 학생에게는 [학생용 연습 파일](docs/operations/python-r1049-7.md#파일-선택)만 전달하세요.

### 전산 담당자용 R10.49.7 준비

- **신규 설치**는 [Ubuntu 24.04 x86-64 시험](docs/operations/python-ubuntu-1049-7.md)과 [기관 설치 절차](docs/operations/python-r1049-7.md#전산-담당자용-신규-설치-점검)를 따릅니다. [서버 갱신과 복귀](docs/operations/python-upgrade-1049-7.md)는 기존 기관 시험판 R10.49.6에서 같은 판의 R10.49.7로 전환할 때만 사용합니다.
- **실습실 준비**는 [좌석과 학교망 점검](docs/operations/python-field-1049-7.md)에서 `Autograde-Field-R10.49.7.zip`을 풀고 `START.html`을 엽니다. [Mac 시연 파일 대조](docs/operations/python-mac-1049-8.md#시험본-식별)와 [판매 전 확인 사항](docs/operations/commercial-readiness.md)도 확인하세요.

</details>

<details>
<summary>추가 시연 방법과 이전 버전 자료</summary>

[카페 주문 수량 검증](docs/operations/python-first-class.md#파일-없이-바로-출제하기)에서는 9잔을 거절한 답안을 고쳐 60점에서 100점으로 올립니다. [여러 과제의 로그인 연장과 초안 복구](docs/operations/isolated-instructor-authoring.md#여러-과제를-풀다가-로그인을-연장할-때)는 같은 탭에서 진행합니다. 이전 Mac 앱은 [10.49.2 통합 시연](docs/operations/python-mac-1049-2.md)과 [설치 절차](docs/operations/python-mac-trial-install.md)를 참고하세요.

| 하고 싶은 일 | 시작하는 곳 |
| --- | --- |
| 이 Mac에서 학생·교수자 포털로 직접 시연하기 | [Mac 수업 시연 앱](docs/operations/python-live-portal-mac.md)에서 직접 문제를 출제하고 모의 학생으로 제출한 뒤 최신 답안과 최고점을 대조합니다. 준비된 Mac과 로컬 Docker가 필요합니다. |
| 시연 직전 포털이 열리지 않을 때 | [실행 문제 복구와 오프라인 실습](docs/operations/python-live-portal-mac.md#포털이-시작되지-않을-때)에서 네 가지 예제로 수업을 진행하고 준비가 끝나면 포털을 다시 시작합니다. |
| 미공개 초안을 다음 시연에 이어서 사용하기 | [미공개 초안 보관](docs/operations/python-live-portal-mac.md#아직-공개하지-않은-초안-보관하기)에서 교수자용 ZIP을 저장하고 다음 실행에서 비공개 초안으로 가져옵니다. |
| 학기 과제와 주별 일정을 한 번에 옮기기 | [학기 수업 보관](docs/operations/python-live-portal-mac.md#학기-수업-보관)에서 교수자용 ZIP 하나를 만들고 다음 모의 수업에 비공개 초안으로 복원합니다. 성적과 학생 답안은 따로 정산합니다. |
| 교수자가 직접 수업을 운영해 보기 | [직접 해 보기](docs/operations/python-live-portal-mac.md#진행자가-확인할-순서)에서 초안 복원, 학생 공개, 재제출과 학기 정산을 점검합니다. 진행자는 도움이 필요했던 단계를 따로 기록할 수 있습니다. |
| 설치 없이 Python 실행해 보기 | [한 파일로 바로 실습하기](docs/operations/python-faculty-portal.md#한-파일로-바로-실습하기)에서 자전거 요금 계산 코드를 수정하고 저장한 파일을 다시 엽니다. |
| 교수자와 5분 동안 수업 체험하기 | [교수자 통합본](docs/operations/python-faculty-portal.md) `Autograde-Python-Classroom-R10.39.zip`을 풀고 Chrome에서 `START-HERE.html`을 엽니다. 계정 없이 모의 채점, 재제출, 학기 정산을 차례로 체험할 수 있습니다. |
| 내 문제를 만들어 5분 동안 실습하기 | [과제 편집과 모의 채점](docs/operations/python-faculty-portal.md#내-과제로-모의-채점하기)에서 정답·오답·시작 코드를 실행합니다. [학생에게는 공개 연습 ZIP만 전달합니다.](docs/operations/python-portal-delivery.md) |
| 작성 중간에 멈췄다가 이어서 출제하기 | [작업본 저장과 복원](docs/operations/python-faculty-portal.md#작업본-저장과-복원)에서 암호를 설정하고 저장된 파일을 확인합니다. |
| 제출부터 학기 정산까지 확인하기 | [설치한 포털에서](docs/testing/python-browser-practice.md) 모의 학생이 60점 답안을 고쳐 100점을 받은 뒤 교수자가 세 학생의 제출물을 한 번에 확인합니다. |
| 성적표와 제출 코드가 맞는지 확인하기 | [학기 정산 파일 대조](docs/operations/python-semester-check.md)에서 최신 제출과 공개 최고점을 바꿔 보고 두 기준을 섞었을 때의 경고를 확인합니다. |
| 기관 서버에서 시험 설치하기 | 설치할 서버에 맞춰 [Apple Silicon Mac R10.41](docs/operations/python-mac-draft-install.md), [Ubuntu x86-64 R10.35](docs/operations/python-ubuntu-amd64.md), [Ubuntu ARM64 R10.35](docs/operations/python-ubuntu-evaluation.md)를 선택합니다. [실제 시험 결과와 남은 인수 항목](docs/operations/commercial-readiness.md)을 확인합니다. |
| 설치 없이 학생 PC 점검하기 | [실습실 점검](docs/operations/python-field.md)에서 내 PC로 먼저 실행하고 좌석별 결과, 학교망 연결과 모의 수업 기록을 확인합니다. |
| 전산 담당자가 설치 파일 확인하기 | [Mac R10.41·Ubuntu R10.35 설치본 대조](docs/operations/python-package-review.md)와 [Python 실행 자료 및 고지 검토](docs/operations/python-runtime-inventory.md)를 진행합니다. |

교수자용 ZIP에는 정답과 비공개 테스트가 있습니다. 화면을 공유할 때는 학생용 파일을 열고 모의 학생만 사용합니다. 브라우저 연습은 성적에 반영되지 않습니다.

이전 버전의 자료는 [R10.26 버스 실습](docs/operations/python-course-room.md), [교수자용 과제 작성](docs/operations/python-classroom.md#과제-작성과-등록), [Mac IDE 제출·학기 정산 검증](docs/testing/python-course-room.md)에서 확인할 수 있습니다.

**[Python 기초 실습 10회와 5분 시연](docs/operations/python-semester.md)** · 학생용 연습 파일, 교수자용 채점 자료, 분반별 비공개 초안 등록과 반복문 재제출을 안내합니다. Mac 시연 앱에서는 브라우저와 학생 IDE 중 하나를 선택합니다.

**[Mac에서 Python 수업 시연하기](docs/operations/instructor-mac.md)** · 교수자 앱에서 반복문 예제를 실행하고, 모의 학생의 60점 → 100점 재제출과 [전체 학생 점수·제출물 정산](docs/architecture/semester-assignment-results.md)을 확인합니다. 학생에게는 **학생용 ZIP 저장**으로 만든 실습 파일만 전달합니다.

전산 담당자와 함께 검토할 때는 [교수자·학생용 파일 구분과 기관 검토 절차](docs/operations/python-delivery-review.md#r1016-교수자-앱과-학생-실습-파일)를 따릅니다. 교수자 앱에는 정답이 들어 있으므로 학생에게는 `student/`에서 해당 주제의 ZIP만 전달합니다.

**[설치 없이 Python 수업 시연하기](docs/testing/python-release-rehearsal.md#오프라인-python-실습실)** · [학생 정보 없이 문법 설명하기](docs/testing/python-release-rehearsal.md#프로젝터로-문법-점검하기) · [Mac에서 채점과 학기 정산까지 시연하기](docs/testing/python-release-rehearsal.md#저장한-답안으로-채점하기) · [자전거 대여료 실습판](docs/operations/python-class-demo.md) · [Python 수업용 기관 구성 예시](config/products/institution.python.example.json)

교수자 웹의 **새 과제 작성 → 덧셈 초안 만들기**에서 [첫 Python 과제](docs/operations/python-class-demo.md#덧셈-초안으로-시작하기)를 준비할 수 있습니다. 공개 연습 60점과 비공개 테스트 40점, 시작 코드, 정답과 오답이 하나의 비공개 초안에 들어갑니다. [직접 작성](docs/operations/isolated-instructor-authoring.md#python-한-파일-과제-직접-작성)도 가능합니다. 교수자가 검증한 뒤 공개합니다. Python 웹 채점에는 승인된 격리 채점 이미지가 필요합니다.

</details>
