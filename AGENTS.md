# Autograde 작업 공간 관리

- 새 학교용 `81c570880dc0` 통합 ZIP은 [수령·실습실·복원 기록 대조](docs/testing/service-school-lab.md#기록-대조)부터 진행합니다. 단순 확인에 새 주문·설치·채점은 필요 없습니다. [시험 파일 관리](docs/operations/build-storage.md#새-학교-통합-설치-시험)에 따라 검증 기록과 매체를 유지하고 마운트 경로를 강제 삭제하지 마세요.

- 기관 코드와 발급 번호가 있는 학교의 `81c570880dc0` 수령은 [학교별 발급 기록 대조](docs/testing/service-school.md#기록-대조)부터 진행합니다. 실제 기관의 대장·서명·설치본을 시험에 사용하지 마세요. [구판 시연 사본 53개](docs/operations/build-storage.md#학교별-수령과-구판-시연-사본)의 복원 기록과 보관 원본은 유지합니다.

- 새 학교의 `81c570880dc0` 설치는 [최초 설치 자료 대조](docs/testing/direct-install.md#기록-대조)를 먼저 실행합니다. 수령 도구만 점검할 때 설치 패키지 6개와 시험 주문을 다시 만들지 마세요. [구판 실습 ZIP 보관·복원](docs/operations/build-storage.md#새-학교-최초-설치와-구판-작업-사본)의 원본과 확인 기록을 유지하세요.

- 갱신한 `81c570880dc0`의 실습실 점검은 [시험 기록 대조](docs/testing/service-lab.md#기록-대조)부터 진행합니다. 기존 학교판 수령 자료는 그대로 두고 현장 점검 도구를 구분합니다. 구판 설치 검사기의 회귀시험은 보관한 입력을 쓰는 `tests/isolated/check_service_lab_suite.py`를 사용합니다. [이전 작업 파일과 빈 경로](docs/operations/build-storage.md#학교-서버-갱신-후-실습실-점검)를 확인하세요.

- 학교판에서 `81c570880dc0`으로 전환할 때는 [갱신 기록 대조](docs/testing/attachment-update.md#기록-대조)로 두 설치판의 검증 결과부터 확인합니다. 화면만 확인할 때는 보관된 이미지를 사용합니다. [구버전 작업 파일](docs/operations/build-storage.md#학교판-갱신과-구버전-개발-사본)은 ZIP 및 복원 기록으로 검증하고 필요할 때만 개별 복원하세요.

- [연습 ZIP 전송과 복원 기록](docs/testing/attachment-delivery.md#기록-대조)을 먼저 대조합니다. `current_portal.py`의 검토판은 `81c570880dc0`입니다. `verify_attachment_records.py`는 이전 221~224 기록의 검사기 원본과 설치 입력을 사용합니다. [보존 자료](docs/operations/build-storage.md#웹-첨부파일-전송-시험)를 확인하고 화면만 볼 때는 수업과 빌드를 다시 실행하지 마세요.

- [마감 부하와 연습 ZIP 시험 기록](docs/testing/classroom-wait.md#기록-대조)의 비교표 수업과 기존 갱신 시험은 `e27cbae6b282`, 최초 웹 수신 복구 검토판은 `1f6b3a7eeeec`입니다. [미확정 중단 자료](docs/operations/build-storage.md#마감-부하와-웹-설치본-확인)를 보존합니다.

- [학교판 직접 갱신과 빌드 연습 기록](docs/testing/interruptions-update.md#기록-대조)을 먼저 확인합니다. `check_interruptions_update.py`와 `check_build_rehearsal.py`의 `--verify`는 기존 시험 기록을 대조합니다. [보존 범위](docs/operations/build-storage.md#학교판-직접-갱신과-빌드-연습)에 따라 직전 학교판과 최신 검토판을 유지합니다. Ubuntu 입력 확인과 Mac 실행 결과를 구분합니다.

- [채점 중단 점검기 2판](docs/testing/operations-check.md#기록-대조)은 `python3.12 -ISB scripts/maintenance/operations_records.py`로 여섯 설치판과 두 합성 수업 기록을 먼저 확인합니다. [정리 내역](docs/operations/build-storage.md#채점-중단-점검기-2판과-합성-시험)을 확인하세요. [이전 AMD64 시험](docs/testing/operations-check.md#이전-amd64-시험의-중단)은 두 번 중단됐습니다. 더 실행하거나 다른 경로로 반복하지 마세요.

- [현재 포털과 두 설치 ZIP](docs/operations/build-storage.md#현재-개발-내용과-포털-설치본-비교)은 `python3.12 -ISB scripts/maintenance/current_portal.py`로 먼저 대조하세요. [구버전 개발 사본](docs/operations/build-storage.md#구버전-설치-작업-파일과-검증용-사본)은 필요할 때만 복원합니다. [AMD64 재시험](docs/testing/operations-interruptions.md#이전-설치판의-amd64-관찰)은 `grading_progress.py`로 먼저 조회하세요. 기존 실패와 진행 중인 작업을 유지하고 새 시험 폴더를 만들지 마세요.

- [채점 중단 점검기의 보관 기록 대조](docs/testing/grading-check.md#기록-대조)를 먼저 진행하세요. 점검기 ZIP과 원본 4개로 확인할 수 있습니다. [정리 범위](docs/operations/build-storage.md#채점-중단-점검기)를 지키고 학교의 채점 작업 폴더는 정리하지 마세요.

- [보호판의 Ubuntu 기록 대조](docs/testing/classwork-ubuntu.md#기록-대조)는 보관 자료부터 확인합니다. ARM64의 두 가상 서버 디스크는 정리됐습니다. AMD64는 [진행 상태](docs/testing/classwork-ubuntu.md#amd64-진행-상태)와 기존 `build/grade219/x86` 경로만 사용하세요. 기록과 실패한 시험은 [보관 범위](docs/operations/build-storage.md#보호판-ubuntu-시험)에 따릅니다.

- [보호판 갱신 기록 대조](docs/testing/classwork-update.md#기록-대조)는 `check_classwork_update.py --verify`부터 실행합니다. `3d1ca87cd4ba`와 `7e38d1d20d87`의 두 설치판, 별도 유지보수 ZIP과 [보존할 캐시](docs/operations/build-storage.md#과제와-보고서-보호판-갱신-시험)를 유지하세요. 프로그램 복귀에 사용하는 설치본과 학교용 수령 자료는 개발 중간 파일에 포함하지 않습니다.

- [고지 검토 자료](docs/testing/supplier-review.md#기록-대조)는 `check_supplier_review.py`로 보관한 HTML부터 대조하세요. 새 후보판의 설치 입력이 다르면 승인이나 기존 구성 명세를 이월하지 않습니다. [제작 자료](docs/operations/build-storage.md#설치-파일-고지-검토)는 보존하고 공급사 자료를 학교 수령 폴더에 섞지 마세요.

- [새 포털 검토판과 학생별 마감 학교판 대조](docs/testing/classwork-protection.md#기록-대조)를 먼저 진행합니다. `7e38d1d20d87`은 포털 시험용입니다. `3d1ca87cd4ba`의 이전 검증 기록은 `tests/isolated/check_archived_deadlines.py`로 당시 원본과 대조하세요. [보관 범위](docs/operations/build-storage.md#포털-검토판의-중간-파일)를 확인하고 학교 수령본 파일을 섞지 마세요.

- [학생별 마감판 설치 점검](docs/testing/school-installed.md#기록-대조)은 보관 ZIP과 여섯 환경의 결과부터 확인합니다. 구판 점검은 보관 원본 전용 검사기를 사용하세요. 이전 Mac 시험용 10.41.2·10.41.3의 중간 PYZ는 설치 ZIP 안에서 확인하고 [복원 절차](docs/operations/build-storage.md#학교-설치-점검과-구판-mac-작업-파일)가 필요할 때만 개별 복원하세요.

- [학교 수령본의 구성 명세와 고지](docs/testing/school-evidence.md#보관본만-다시-확인하기)는 먼저 보관된 HTML과 기종별 원본으로 검사하세요. 서명된 학교 자료에 검토용 HTML이나 ZIP을 추가하지 않습니다. 소스 캐시와 검증 환경은 [보존 범위](docs/operations/build-storage.md#학교-수령본의-구성-검토-자료)에 따라 유지합니다.

- [학생별 마감판의 실습실 인수 점검](docs/testing/deadlines-lab.md#기록-대조)은 기록을 먼저 대조합니다. 첫 시험 ZIP과 최종 ZIP은 안내 화면과 지문 목록만 다릅니다. 수령·서버·좌석 실행 파일이 변경되면 해당 시험을 다시 수행하세요. 모의 좌석은 실물 인수로 기록하지 않습니다. [정리한 자료](docs/operations/build-storage.md#학생별-마감판의-실습실-점검-자료)를 참고하세요.

- [학생별 마감판의 학교별 발급과 수령](docs/testing/deadlines-school.md#기록-대조)은 보관 기록과 최종 ZIP을 먼저 대조합니다. 새 발급은 `scripts/deadlines_ledger.py`로 관리하고 실제 주문·기관 대장·개인키를 시험에 사용하지 마세요. 학교별 발급과 기존 수업 갱신을 구분하세요. [Mac 수업 시험 자료](docs/operations/build-storage.md#학생별-마감판-학교-수령-시험)는 검증 후 정리했습니다.

- [학생별 마감판 설치 도우미 검증](docs/testing/deadlines-desk.md#기록-대조)은 보관본과 `--check`로 먼저 진행합니다. 중간 도구를 남기지 않으려면 `--from-installers`를 사용하세요. 직전 학교판 기록은 `python3.12 -ISB tests/isolated/check_archived_school.py --media ../output`으로 대조합니다. 시험 사본을 정리할 때는 [정리 내역](docs/operations/build-storage.md#학생별-마감판-도우미와-구판-시험-캐시)을 확인하세요.

- [학생별 마감판 Ubuntu 시험](docs/testing/deadlines-ubuntu.md#시험-기록-대조)은 먼저 `--verify`로 두 판의 보관 기록을 확인합니다. 안내 문구만 수정할 때는 기존 결과로 Chrome 시험을 진행합니다. 갱신 전 중단을 시험할 때는 설치된 `server/deployment.json`을 사용합니다. 기본 이미지나 실패 사본을 확인 없이 삭제하지 마세요.

- [학생별 마감판의 갱신 시험](docs/testing/deadlines-update.md#재설치-없이-대조하기)은 `--verify`로 보관한 두 검토판과 결과를 먼저 대조합니다. 이 명령은 구판 검사기에 당시 배포한 원본을 공급합니다. `3405e7cc80d5`와 `3d1ca87cd4ba`를 구별하고 스키마 29를 구판으로 열지 마세요. 실제 Mac 시험은 한 판씩 실행합니다.

- [학생별 마감 검토판](docs/testing/individual-deadlines.md#설치-파일과-현재-입력-대조) `3d1ca87cd4ba`는 스키마 29입니다. 이전 실습실 인수판 `3405e7cc80d5`의 스키마 28과 구분하고, 이전 판의 소스 지문은 해당 보관본에서 확인합니다. [구판 시험용 사본](docs/operations/build-storage.md#학생별-마감-검토판과-구판-시험용-사본)은 정리했습니다.

- [실습실 인수 점검](docs/testing/school-lab.md#기록-대조)은 직전 판 전용입니다. 학생별 마감이 추가된 소스에서는 위의 `check_archived_school.py`로 보관 ZIP과 검증 기록을 먼저 대조합니다. 최종 안내 화면만 달라졌고 실행 파일이 일치하면 화면 시험으로 확인합니다. 모의 좌석 두 개를 실물 인수 기록에 포함하지 마세요.

- [Ubuntu AMD64 포털 구성 요소 시험](docs/testing/ubuntu-portal-components.md#기록-대조)은 `--verify`로 먼저 확인합니다. 이 결과는 실물 서버 설치나 채점 기록에 합산하지 않습니다. 기존 갱신 시험의 두 실패 기록은 유지하세요.

- [Mac 수업 시연 앱 사본](docs/operations/build-storage.md#mac-수업-시연-앱-사본) R10.15~R10.18은 복원 시험 후 정리했습니다. 과거 시험을 다시 진행할 때만 해당 판을 풀고, 검증 후 그 판만 정리하세요.

- [학교 설치 전 확인과 재실행](docs/testing/school-intake.md#기록-대조)은 보관한 ZIP과 여섯 조합의 시험 기록부터 대조하세요. 안내 화면만 바뀌면 브라우저 검사만 수행하고 대장과 주문을 만들지 않습니다. Ubuntu 결과는 수령 환경의 검증입니다. 운영 계정과 서명 키를 사용하지 마세요.

- [학교별 발급 대장과 상태 확인](docs/testing/dispatch-ledger.md#기록-대조)은 기록과 보관 ZIP을 먼저 대조합니다. 실제 대장이나 키, 주문 자료를 시험에 사용하지 않습니다. R9.0~R9.2의 [교수자 검증 사본](docs/operations/build-storage.md#구판-교수자-검증-사본)은 정리됐습니다. 전체 구판 자료를 재현할 때만 한 판씩 복원하고 대조 후 다시 정리하세요.

- [학교별 인수 시험](docs/testing/school-dispatch.md#기록-대조)은 보관한 수령 도구·채점기와 기록부터 대조합니다. 여섯 조합의 준비 시험과 Apple Silicon 표준판의 제출·재제출은 통과했습니다. 안내만 바뀌면 새 설치나 VM을 실행하지 않습니다. 시험에 실제 공급사 키나 기관 주문을 쓰지 마세요.

- [기관 설치와 첫 수업](docs/testing/opening-desk.md#기록-대조)은 기존 시험 기록·서버 원본과 대조하고 화면 확인에는 `--browser`를 사용하세요. 표준판·Google 연동판 제출 시험과 표준판 정상 진단 시험은 완료했습니다. 화면만 변경한 경우 다시 설치하지 마세요.

- [기관 설치 도우미 2판](docs/testing/inspection-desk.md#기록-대조)은 보관한 ZIP과 시험 기록으로 먼저 확인합니다. 화면만 바뀌면 서버 기동 없이 브라우저 시험을 실행하세요. 이전 판과 이번 판의 지문을 섞지 마세요.
- [구판 실습용 IDE 사본](docs/operations/build-storage.md#구판-실습용-ide-사본) 네 개는 정리했습니다. 이전 시연의 전체 파일이 필요할 때만 해당 사본을 한 개 복원하고 사용 후 원본과 대조해 다시 정리합니다.

- [Ubuntu 설치 전후 검증](docs/testing/ubuntu-inventory.md#기록-대조)은 저장된 두 판의 결과와 원본부터 확인하세요. 화면만 변경했으면 오프라인 브라우저 검사만 실행합니다. ARM64 시험 디스크는 정리됐습니다. AMD64 패키지 빌드 결과로 서버 설치 성공을 판단하지 마세요.
- [R8.6·R8.9 Mac IDE 검토 사본](docs/operations/build-storage.md#기관-검토용-mac-ide-작업-사본)은 원본에서 대조합니다. 이전 판을 재현하는 작업이 해당 사본을 요구할 때만 한 개씩 복원하고 검증 후 정리하세요.

- 기관의 [설치 전후 구성 확인](docs/testing/offline-disclosure.md#기록과-원본-대조)은 `--verify`로 시작하세요. 화면 변경은 기존 패키지 지문을 사용해 `--browser`로 검증합니다. 실제 공급사 키와 기관 주문을 시험에 사용하지 않습니다.

- 서명이 포함된 [오프라인 신규 설치 자료 검증](docs/testing/offline-order.md#기록과-도구-대조)은 저장된 두 목록과 6개 시험 결과부터 대조합니다. 설치 시험을 반복하지 마세요. 새 수령 시험은 임시 서명으로 한 조합씩 진행하고 실제 기관 주문은 생성하지 않습니다.

- Ubuntu ARM64 새 설치 검증은 [오프라인 설치 기록 대조](docs/testing/portal-offline.md#기록-확인)를 먼저 실행하세요. `build/grade197/pair`의 두 판은 검증과 디스크 정리를 마쳤습니다. 화면만 바뀌면 [Chrome 시험](docs/testing/portal-offline.md#안내-화면-시험)만 필요합니다.
- R10.19·R10.20의 [조립용 Mac ZIP 사본](docs/operations/build-storage.md#구판-mac-시연-zip의-작업-사본)은 정리됐습니다. 시험을 재현할 때 해당 판만 복원하고, 성공 후 해당 사본만 정리하세요.

- 운영 이력판 오프라인 설치 도구는 [기존 기록 확인](docs/testing/portal-offline.md#기록-확인)부터 진행하세요. 한 번에 한 조합만 만들고, 화면만 바뀌면 [안내 화면 시험](docs/testing/portal-offline.md#안내-화면-시험)만 진행합니다.

- 구판 Mac 설치 시험의 중간 PYZ와 오프라인 ZIP, 진단 TAR은 [보관 원본으로 확인](docs/operations/build-storage.md#남겨-둔-원본-확인)하세요. 원래 지문 목록은 유지하고, 필요한 한 건만 복원하세요.

- 운영 이력판의 설치 패키지는 [저장 기록과 도구 대조](docs/testing/installed-pack.md#저장-기록과-도구-대조)를 먼저 하세요. 공급사 의존성 원본까지 확인할 때는 `--recompute`를 추가합니다. 화면만 변경한 경우 [오프라인 화면 시험](docs/testing/installed-pack.md#도구를-변경했을-때)을 사용하세요. 설치본 대조를 위해 서버나 VM을 다시 띄울 필요가 없습니다.

- 포털 연결 진단은 [저장 기록과 설치 ZIP 대조](docs/testing/portal-health.md#파일과-기록-대조)를 먼저 합니다. [정리한 구판 사본](docs/operations/build-storage.md#구판-설치-작업-사본과-진단-중간-파일)은 원본에서 대조할 수 있습니다. 브라우저 안내만 변경했다면 오프라인 시험만 실행하세요.

- 운영 이력판 Ubuntu AMD64는 [진행 상태 확인](docs/testing/history-x86.md#진행-상태-확인)부터 하세요. `build/grade192/x86`만 사용합니다. 표준판은 직전 버전 설치와 설치 후 HTTPS 확인에서 각각 한 번씩 중단됐습니다. 두 실패 사본을 보존합니다. 세 번째 가상 서버나 별도 출력 경로를 만들지 말고 [실물 AMD64 점검](docs/testing/history-x86.md#실물-amd64에서-점검할-순서)을 따르세요.
- 운영 이력판의 공급사 자료는 [기록 및 원본 검사](docs/testing/history-supply.md#다시-설치하지-않고-확인하기)를 먼저 합니다. 화면만 바뀌었다면 오프라인 Chrome 시험을 사용하세요. 기관 주문을 생성하지 않습니다.

- 운영 이력판의 40명 수업 및 복원 검증은 [기록만 확인](docs/testing/history-class.md#기록만-확인)부터 합니다. 안내 화면만 달라지면 [오프라인 정산 대조 시험](docs/testing/history-class.md#교수자용-오프라인-정산-대조-시험)만 합니다. 완료된 설치 경로를 재사용하고 여러 판을 동시에 실행하지 마세요.
- 검증 성공 후 Mac에서 [변경 전 Python 캐시 정리](docs/operations/build-storage.md#변경-전-python-캐시-정리)를 실행합니다. 실패·중단된 시험 폴더와 점유 해제를 기다리는 사본은 별도로 관리합니다.

- 운영 이력판 `3405e7cc80d5`은 [저장된 기록과 현재 개발본 대조](docs/testing/history-ubuntu.md#다시-설치하지-않고-확인하기)부터 합니다. 현재 입력까지 비교할 때는 `--media`와 `--current`를 함께 지정합니다. Ubuntu ARM64 검증은 [완료한 작업 경로를 재사용](docs/testing/history-ubuntu.md#변경-후-재시험)하세요. AMD64는 이 판의 설치 검증을 마치지 않았습니다. [정리한 구판 사본](docs/operations/build-storage.md#구판의-웹-빌드와-시험-사본-정리)과 실패한 시험은 구분합니다.

- 운영 이력판 `3405e7cc80d5`의 인수·현장·중단 점검과 통합 도우미는 [저장한 기록과 파일 대조](docs/testing/history-desk.md#파일과-기록-대조)를 먼저 합니다. 화면만 달라지면 [오프라인 화면 확인](docs/testing/history-desk.md#변경-후-검사)을 사용합니다. 이전 판의 도구와 섞지 않습니다.

- 운영 이력·보고서 검토판 `3405e7cc80d5`는 [보관한 원본 대조](docs/testing/operations-install.md#기록과-배포-파일-대조)부터 합니다. 현재 개발 입력 비교는 `--current`를 추가합니다. 변경 없는 설치를 반복하지 말고, 안내서만 바뀌면 [화면 재검사](docs/testing/operations-install.md#변경-후-재시험)를 사용하세요. 두 버전의 ZIP 이름이 같으므로 상위 폴더를 구분합니다.

- 구버전 시험을 다시 실행하기 전에 [사본 정리 내역과 복원 방법](docs/operations/build-storage.md#구버전-시험-사본을-정리했을-때)을 확인합니다. 기존 설치 ZIP과 보존한 의존성에서 필요한 사본만 복원하고 현재판과 섞지 않습니다.

- 수업 준비 점검판 `e0d6c0c18db4`는 [두 판의 기록과 설치 파일 대조](docs/testing/course-submission-readiness.md#기록과-배포-파일-대조)부터 하세요. 갱신과 복귀도 [기록 대조](docs/testing/course-submission-readiness.md#갱신과-복귀-검증)를 먼저 하고 화면만 바뀐 경우에는 Chrome 검사를 사용합니다.

- 수업 준비 점검판의 [AMD64 이전 설치 실패와 재시험](docs/testing/readiness-delivery.md#amd64-설치-중단과-재시험)은 `build/grade180/x86` 한 경로와 `check_readiness_serial.py`를 사용합니다. 두 번째 시험도 갱신 후 준비 상태 확인에서 중단됐습니다. 두 실패 경로와 기록은 보존합니다. 새 폴더에서 세 번째 시험을 시작하지 말고 재시험 문서의 단계별 기록을 확인하세요.

- 수업 준비 점검판의 동시 제출은 [40명 재제출과 관리자 점검 기록](docs/testing/readiness-class.md#기록과-배포-파일-대조)을 먼저 대조하세요. 실제 수업 시험과 가상 머신을 동시에 실행하지 않습니다.

- 현장 점검에는 [현장 도구 2판](docs/testing/field-review.md#기록과-배포-파일-대조)을 사용합니다. 1판은 당시 검증용으로 보존합니다. 도구 화면이 바뀌었을 때 가상 서버를 다시 설치하지 않습니다. [기존 백업 보관소 시험의 정리 대기](docs/operations/build-storage.md#백업-보관소-시험의-정리-대기)는 진행 중인 작업을 중복 실행하지 마세요.

- 수업 준비 점검판의 인수와 현장 점검은 [저장한 기록과 인수 도구 대조](docs/testing/readiness-delivery.md#기록과-배포-파일-대조)부터 합니다. 안내서만 바뀌면 설치 시험과 가상 서버를 생략합니다. 재시험 시 동일한 출력 경로를 사용합니다.

- 기관판 `abc69d6ee0b9`의 인수와 현장 점검은 [저장 기록으로 먼저 검증](docs/testing/gradebook-delivery.md#기록과-배포-파일-대조)하세요. [현재 파일과 자동 정리](docs/operations/build-storage.md#지금-얼마나-남았는지-확인하려면)에서 대기 중인 작업을 확인합니다. Mac 점검은 같은 출력 경로와 입력으로 실행해야 결과를 재사용하고 재시험 통과 후 기존 사본도 자동으로 정리합니다. 진행 중인 시험을 복제하지 마세요.

- 성적표 복원 기관 검토판 `abc69d6ee0b9`는 [네 가지 설치 기록과 배포 파일 대조](docs/testing/gradebook-install.md#기록과-배포-파일-대조)부터 합니다. 안내서만 바뀌면 오프라인 Chrome 검사만 실행합니다. 설치 시험은 한 번에 한 판씩 실행합니다. 파일이 남은 실패 경로나 다른 작업의 폴더를 일괄 삭제하지 마세요.

- 기관 인수와 진단판의 Ubuntu 시험은 [저장 기록과 배포 매체 재검증](docs/testing/assisted-delivery.md#기록과-배포-파일-대조)부터 합니다. 안내서만 변경할 때는 [캡처 없는 검사](docs/testing/assisted-delivery.md#변경-후-재시험)를 사용합니다. 실행 중인 시험을 복제하지 말고 같은 경로의 결과와 정리 상태를 확인하세요.

- 빌드 가능 여부만 시험할 때는 [포털 패키지 자동 정리](docs/testing/gradebook-recovery.md#패키지-검사와-자동-정리)를 사용합니다. 검증 후 임시 ZIP과 Git 번들을 정리하고 작은 기록 두 개만 남깁니다. 같은 입력과 경로를 재사용하세요. 기관 전달용 원본과 백업, 학생 작업 폴더는 정리 대상에서 제외합니다.

- 기관 갱신 진단판은 [저장된 결과와 전달 ZIP 대조](docs/testing/assisted-update.md#기록과-배포-파일-대조)부터 합니다. 안내만 바뀌면 [캡처 없는 검사](docs/testing/assisted-update.md#안내서만-검사)를 사용합니다. 같은 파일 이름을 쓰는 이전 도구와 혼합하지 않습니다.

- Ubuntu 수업 서버의 학생 연결 관리 갱신 시험은 [기록과 배포 파일 대조](docs/testing/ubuntu-connection-update.md#기록과-배포-파일-대조)부터 진행합니다. 안내만 바뀌면 [오프라인 화면](docs/testing/ubuntu-connection-update.md#오프라인-안내-화면)만 검사합니다. 중단된 시험은 [같은 출력 경로에서 재개](docs/operations/build-storage.md#수업-갱신-시험의-임시-디스크)합니다. 가상 서버는 한 번에 한 대만 실행합니다.

- 기관 설치판 `7b9bba1fb0d4` → `6927bcf50145` 갱신은 [기록과 배포 파일 대조](docs/testing/portal-connection-update.md#기록과-배포-파일-대조)부터 진행합니다. 문구만 바뀌면 [오프라인 안내 검사](docs/testing/portal-connection-update.md#안내서만-검사)를 사용합니다. 실제 설치 시험은 한 번에 한 판만 실행하고 요약과 작업 파일 정리 상태를 확인한 뒤 다음 판을 실행합니다. 실서버, 보존할 이전 실행 환경, 백업과 사용 중인 Docker 공유 폴더는 정리하지 않습니다.

- 학생 로그인·IDE 연결을 포함한 기관 검토판 `6927bcf50145`는 [기록만 대조](docs/testing/portal-accounts-install.md#기록만-대조) 후 [전달받은 파일](docs/testing/portal-accounts-install.md#전달받은-파일도-대조)을 검사합니다. 실제 설치가 필요할 때만 전용 Mac에서 한 번에 한 판을 시험하고, 시험 후 파일이 없는지 확인합니다. 구판 설치 폴더·서버와 사용 중인 공유 디렉터리를 변경하지 않습니다.

- Google 로그인·교수자 접속·학생 웹 교대를 확인할 때는 [교수자와 학생의 인증 시험](docs/testing/google-classroom-session.md#기록만-확인)부터 합니다. 이 시험은 앞선 학생 웹 교대 시험도 포함합니다. 실제 수업과 기관 OAuth 클라이언트를 사용하지 않습니다. 같은 시험 경로에서 실패 후 재시도하고 성공 후에는 이전 실패 사본까지 정리됐는지 확인합니다.

- 학생 웹 교대와 IDE 권한을 함께 확인할 때는 [IDE 통합 교대 기록](docs/testing/student-seat-turnover.md#기록만-확인)을 먼저 확인합니다. 해당 통합 시험에 아래 IDE 연결 해제가 포함됩니다. 한 번만 실행하세요.

- 학생 포털의 IDE 연결 해제는 [기록만 확인](docs/testing/student-ide-connection.md#기록만-확인)부터 합니다. 실제 계정 대신 별도 합성 수업에서 시험하고, 실패 후에는 같은 전용 경로로 재시도합니다. 성공했다면 `summary.json`의 `scratch_removed`와 이전 실패 사본의 정리까지 확인합니다.

- 서버·웹 도구 ZIP 두 개를 함께 받는 첫 수업판은 [기록만 대조](docs/testing/first-class-web-intake.md#기록만-대조)합니다. 변경 후 서명 시험이 필요하면 한 번에 한 판씩 전용 임시 경로에서만 실행합니다. 공급사의 실제 서명키와 발행된 주문을 시험에 사용하지 않습니다.

- 이전 모의 수업 `build/seat107`의 두 가상 디스크는 [정리만 재개](docs/operations/build-storage.md#이전-모의-수업의-대기-시간이-끝났을-때)할 수 있습니다. 현재 대기 작업이 끝나기 전에는 추가 실행하지 않습니다.

- 사전 빌드로 진행하는 Ubuntu AMD64 첫 수업은 [기록만 대조](docs/testing/first-class-prebuilt-x86.md#기록만-대조)부터 진행합니다. 원본·교체 시험과 설치 파일 대조용 컨테이너는 한 번에 하나씩 실행합니다. 이미 통과한 시험에 정리 대기 기록이 있으면 같은 경로에서 [정리만 재개](docs/testing/first-class-prebuilt-x86.md#정리만-재개)합니다. 시험 디스크와 원본 로그는 문서에 복사하지 않습니다.

- AMD64 웹 사전 빌드는 [기록만 대조](docs/testing/first-class-prebuilt.md#기록만-대조)한 뒤 필요한 판만 한 번에 하나씩 시험합니다. 최종 평가용 도구 4개 파일은 원본 설치판과 구분해 보존합니다. 운영 설치나 복원 완료 증빙으로 사용하지 않습니다.

- 공용 Mac 앱의 채점 복구는 [저장 기록과 파일 확인](docs/testing/mac-interruption.md#기록만-확인)을 먼저 합니다. [변경 후 시험](docs/testing/mac-interruption.md#변경-후-시험)에서 점검표만 바뀌었으면 브라우저 검사만 합니다. 중단된 시험은 기존 프로세스가 끝난 뒤 같은 전용 경로와 검증한 앱 사본으로 재시도하세요.

- IDE 0.5.46은 [설치 파일과 기록 대조](docs/testing/installed-interruption.md#기록만-대조)를 먼저 합니다. 일반 VS Code와 Mac 공용 앱의 [설치 시험](docs/testing/installed-interruption.md#다시-시험하기)은 한 번에 하나씩 진행하세요. VSIX 빌드와 일반 VS Code 시험은 같은 경로에서 재시도하면 일치하는 실패 사본을 성공 후 자동 정리합니다. 원본 앱과 전달본을 복제하거나 사용 중인 빈 채점 폴더를 지우지 마세요.

- 채점 중단과 재로그인은 [이전 기록 대조](docs/testing/graded-interruption.md#기록만-대조)를 먼저 합니다. 다시 시험할 때는 [중단·재제출 통합 명령](docs/testing/graded-interruption.md#다시-실행) 한 번으로 진행합니다. 기존 수업 서버나 Docker 서비스를 중단하지 마세요. 이전 실패 사본의 정리까지 확인하고 모의 계정과 개인별 기록은 보존하지 않습니다.

- 웹·IDE 재제출과 채점 결과는 [이전 기록 대조](docs/testing/graded-return.md#기록만-대조)부터 합니다. 새 채점 시험에 40명 검사가 필요하면 [통합 명령](docs/testing/graded-return.md#다시-실행) 한 번으로 두 수업을 순서대로 시험하세요. 작업 사본의 정리가 끝났는지 확인하고 모의 계정·접수번호·답안·원본 로그를 보존 기록에 옮기지 않습니다.

- 수업 개요와 실시간 제출 변경은 [기록 대조](docs/testing/lesson-monitor.md#기록만-대조) 후 [수업 통합 검사](docs/testing/lesson-monitor.md#변경-후-다시-시험)를 사용합니다. 간편 검사와 빌드가 중복되므로 두 명령을 함께 실행하지 않습니다. 재시도는 같은 전용 경로에서 진행하고 요약의 `scratch_removed`와 남은 파일을 확인합니다.

- 포털 메뉴와 화면 변경은 [현재 포털의 기록 대조](docs/testing/assignment-navigation.md#이전-설치판의-기록-대조) 후 [간편 검사](docs/operations/build-storage.md#포털-화면을-반복해서-검사할-때)를 사용합니다. 같은 시험을 재시도할 때는 같은 전용 경로를 지정합니다. 통과 후 `scratch_removed`와 대기 파일 유무를 확인합니다. 화면 갤러리를 보관하거나 서버 검사를 포함할 때는 기존 전체 검사를 사용합니다.

- [빌드 점검 기록 대조](docs/testing/first-class-build-check.md#기록만-대조)부터 시작합니다. 비교 빌드는 전용 시험 폴더 한 곳에서 한 건씩 진행합니다. 중단 후에는 같은 경로를 써서 일치하는 기록을 재사용합니다. 점유 중인 파일은 [현재 시험용 디스크 확인](docs/operations/build-storage.md#현재-시험용-디스크-확인) 후 기존 대기 작업에 맡깁니다. 실행 중인 정리 작업을 중복 시작하지 않습니다.

- Ubuntu 첫 수업판 AMD64는 [기존 기록 대조](docs/testing/first-class-x86.md#기록만-대조) 후 필요한 범위만 다시 실행합니다. 검증 통과 후 `waiting.json` 또는 `pending-*.json`이 있으면 [정리만 재개](docs/testing/first-class-x86.md#정리만-재개)하세요. 성공한 사본을 지우려고 새 VM을 만들지 않습니다. 전송 전 실패한 합성 표준판의 중복 입력은 [기록만 복원 대조](docs/testing/first-class-x86.md#실패-진단과-중복-사본)합니다. `guests-failures`와 해당 원본 매체는 함께 보존합니다. 진단 VM과 전체 설치 VM은 동시에 실행하지 않습니다.

- 첫 수업판 인수 도구는 [기록 대조](docs/testing/first-class-intake.md#기록만-대조) 후 필요한 시험만 실행합니다. 이미 배포한 후보의 소스 확인은 `scripts/check_portal_snapshot.py`로 당시 Git 번들을 대조합니다. 새 빌드는 현재 소스의 `--inspect` 결과를 다시 검토합니다. 두 결과로 서로의 승인을 대체하지 않습니다.

- Ubuntu 첫 수업판은 [기록만 대조](docs/testing/first-class-ubuntu.md#기록만-대조)부터 시작합니다. 운영 매체는 원본 대조를 우선하고, ZIP을 풀어보려면 한 개씩 자동 정리하는 시험을 사용합니다. VM 결과가 있고 이전 사본이 사용 중이면 [정리만 재개](docs/operations/build-storage.md#첫-수업-ubuntu-시험)하세요. Mac에서 전용 pytest 절대 경로가 필요하면 보호된 Documents 밖의 비공개 임시 폴더를 사용합니다.

- 첫 수업 통합판 `7b9bba1fb0d4`는 [기록만 대조](docs/testing/first-class-install.md#기록만-대조)를 먼저 합니다. 안내 화면을 바꿨을 때는 브라우저 시험만 다시 실행하세요. 실제 채점은 한 판씩 진행하고 정리 결과를 확인합니다. 이전 판 소스는 검증 중 임시 복사본에서만 복원합니다.

- [첫 관리자와 모의 수업 검증 기록](docs/testing/first-start.md#기록만-대조)을 먼저 대조하세요. 설치판이나 기능이 바뀐 경우 필요한 단계만 다시 확인합니다. 수령·자리 교대 시험에서 `waiting.json` 또는 `pending-*.json`이 남으면 [기존 경로로 정리 재개](docs/operations/build-storage.md#시험에-통과했는데-폴더가-남았을-때)부터 합니다. 같은 자료를 새 폴더에 복제하지 않습니다.

- Ubuntu x86-64의 `f4ae05bfd427` → `2dd0e0b5835f` 전환은 [기록만 먼저 대조](docs/testing/ubuntu-seat-x86.md#기록만-대조)하세요. 전용 가상 서버 두 대를 순서대로 사용하고 기존 경로의 완료 기록을 재사용합니다. 실물 장비와 외부 Google 인증은 별도 시험입니다.

- Ubuntu 공용 좌석 검토판 `2dd0e0b5835f`는 [기록 대조](docs/testing/ubuntu-seat-intake.md#기록만-대조)부터 진행하세요. `build_seat_intake.py --check`는 원본과 안내서만 대조하며 인수용 ZIP은 생성하지 않습니다. 회귀시험 실패 후에는 같은 수령 시험 경로와 매체로 재시도하세요. 성공 기록과 사본의 변경·점유 여부를 확인한 뒤 [시험용 사본만 정리](docs/operations/build-storage.md#ubuntu-수령-시험)합니다.

- Ubuntu 24.04 ARM64의 `f4ae05bfd427` → `2dd0e0b5835f` 교체는 [두 판의 검증 기록](docs/testing/ubuntu-seat-update.md#기록만-대조)을 먼저 대조하세요. 같은 경로로 재실행하면 성공 기록과 정리를 검사하고 새 VM을 만들지 않습니다. `disks_removed`와 `scratch_removed`를 따로 보고하고 점유 중인 준비 파일은 보존하세요.

- `f4ae05bfd427`에서 `2dd0e0b5835f`로 갱신할 때는 [기존 기록 대조](docs/testing/portal-seat-update.md#기록만-대조)를 먼저 합니다. 안내서만 바뀌면 [오프라인 화면 검사](docs/testing/portal-seat-update.md#안내서만-검사)를 사용하세요. 실제 장비의 복귀용 실행 환경과 백업은 정리하지 않습니다. 설치 시험은 각 판의 종료·대조·임시 파일 정리를 확인한 뒤 다음 판을 시작합니다.

- 공용 실습실 포털 `2dd0e0b5835f`는 [설치 없이 기록 대조](docs/testing/installed-shared-seat.md#기록만-대조)부터 합니다. 교대 시험은 같은 입력으로 실패한 경로만 [전용 표식으로 재시도](docs/operations/build-storage.md#학생-포털과-수업-화면의-교대-시험)합니다. 이전 검증본은 당시의 소스 지문을 유지합니다. 설치 시험은 두 판을 순서대로 진행하고 점유된 빈 채점 경로는 유지합니다.

- 학생 포털과 수업 화면의 자리 교대는 [빌드 없이 기록 대조](docs/testing/student-shared-seat.md#빌드-없이-기록-대조)부터 합니다. 안내서만 수정할 때는 새 빌드가 필요 없습니다. 이전 포털의 `platform_http.py`는 이번 로그인 확인 경로가 추가되기 전 파일입니다. 각 판의 증빙을 유지하세요. 재시험 때에는 전용 사본만 점유 해제·통과·파일 대조 후 자동 정리합니다.

- Mac 공용 IDE 0.5.45는 [기록과 파일 대조](docs/testing/mac-shared-close.md#기록과-파일-대조)부터 진행합니다. 안내서만 바뀌면 오프라인 브라우저 검사만 실행하세요. 설치 시험은 두 판이 동일한 검증 사본을 순서대로 사용합니다. 교체 전후의 빈 채점 경로가 열려 있으면 그대로 두고, 검증한 전용 임시 파일만 정리합니다.

- 포털 `f4ae05bfd427`와 일반 VS Code 0.5.45는 [기록과 파일 대조](docs/testing/submission-route.md#기록과-파일-대조)부터 수행합니다. 안내서만 바뀌면 점검 ZIP의 브라우저 시험만 사용하세요. 실행 중인 서비스, 원래 IDE 프로필, 실패 후 조사 중인 사본을 보존하고 설치 시험은 한 판씩 진행합니다.

- 일반 VS Code 0.5.44와 포털 `9de84a281e7f`는 [기록만 대조](docs/testing/teacher-submit.md#기록만-대조)부터 합니다. 안내서 변경은 오프라인 브라우저에서만 재시험하세요. 설치 시험은 한 번에 한 판씩 진행하며 성공 기록과 원본을 확인한 전용 사본만 자동 정리합니다. 작업 중이거나 원인 확인이 필요한 자료와 학생 폴더를 보존하세요.

- 일반 VS Code용 0.5.43과 포털 검토판 `4d5bfa436284`은 [기록만 대조](docs/testing/vscode-recovery.md#기록만-대조)부터 합니다. VSIX 재빌드는 전용 빌드 폴더에서만 진행하고 기존 내장 확장 0.5.42를 유지합니다. 두 판의 접수 시험은 한 번에 한 판씩 진행합니다. 사용 중인 채점 경로와 학생의 원본 파일은 보존하세요.

- 점검 공지 변경 시 [기록만 대조](docs/testing/maintenance-notice.md#기록만-대조)부터 합니다. 화면 재시험에는 `tests/isolated/check_portal_maintenance.py`의 별도 출력 경로를 사용하세요. 웹 설치 원본과 IDE 작업 공간을 유지하고, 검증 후 `trial/summary.json`의 `scratch_removed`를 확인하세요.

- Ubuntu 정기 백업과 점검 화면은 [기록만 대조](docs/testing/ubuntu-vault.md#기록만-대조)부터 합니다. 화면 변경에는 해당 Chrome 시험만 실행합니다. 서비스 변경에는 별도 시험 장치와 두 판의 예약 실행·교체·채점 증빙을 사용합니다. 성공과 점유 해제를 확인한 전용 가상 디스크만 정리하세요. 운영 기관 보관소, 독립 대장, 중단 원인 확인 중인 사본은 자동 정리 대상에서 제외합니다.

- Ubuntu 비상 복구 검토판 `f199b2ad85c3`은 [보관 기록 대조](docs/testing/ubuntu-emergency-recovery.md#기록만-대조)부터 합니다. 원본 장애 시험의 교체 서버에는 원본 데이터 폴더를 전달하지 않습니다. 안내서·점검표 변경은 각 브라우저 시험으로 검증하고 이미 검증된 서버를 재설치하지 않습니다. 두 판의 개별 검증과 점유 확인을 마친 시험 전용 사본만 정리합니다.

- Ubuntu 수업 서버 교체 시험은 [원본·교체 장비 기록 대조](docs/testing/ubuntu-board-restore.md#기록만-대조)부터 합니다. 점검표 변경은 실제 보관 기록으로 브라우저만 재시험합니다. 가상 장비의 디스크와 전송 파일은 두 장비의 검증과 점유 확인을 마친 해당 판의 전용 사본만 정리합니다. 실패한 시험과 기관의 실데이터는 건드리지 않습니다.

- Ubuntu 수업 현황판 `f199b2ad85c3`은 [기존 설치·수령 기록 대조](docs/testing/ubuntu-board.md#기록만-대조)부터 합니다. 안내 화면만 변경했다면 해당 브라우저 시험만 진행합니다. x86-64 두 판을 다시 시험할 때는 `check_board_pair.py`에 같은 전용 폴더를 지정합니다. 검증과 정리가 끝난 판은 재설치하지 않으며 실패했거나 사용 중인 경로는 보존합니다.

- 수업 현황판 `f199b2ad85c3`과 40명 동시 제출은 [설치 없이 기록 대조](docs/testing/board-capacity.md#기록만-대조)를 먼저 합니다. 안내 화면이나 SQL만 바뀌면 해당 시험만 실행합니다. 새 설치본은 한 판의 임시 파일 정리를 확인하고 다음 판을 시작합니다. 실패·점유 중인 작업은 보존합니다.

- 포털 `119301c96a60`과 Mac IDE 0.5.42는 [압축 해제 없는 대조](docs/testing/mac-course-board.md#기록만-대조)부터 합니다. 점검표만 바뀌면 브라우저만 검사합니다. 새로 시험할 때는 `check_board_mac_pair.py`로 앱을 한 번 풀고 일반판과 Google 연동판을 차례로 확인합니다. 각 판이 사용 중인 빈 경로는 건드리지 않습니다.

- [수업 현황판 검토판과 두 ZIP 대조](docs/testing/course-board.md#기록만-대조)를 먼저 합니다. 같은 파일을 재검토할 때는 재설치하지 않습니다. 변경 시 새 작업 경로에서 브라우저와 회귀시험을 실행합니다. 설치판 검사는 Nginx 등 로컬 시험 도구와 이미지를 먼저 확인하고 한 번에 한 판씩 실행합니다. 검증된 사본만 정리하며 점유 중인 빈 경로는 보존합니다.

- Ubuntu 통합 수령과 설치 파일 검사는 [기록만 대조](docs/testing/guided-delivery.md#기록만-대조)부터 합니다. 재시험은 변경 범위에 맞춰 한 판씩 검증한 후 전용 임시 사본의 정리 기록까지 확인하세요. 이전 단일 ZIP의 서명과 새 수령 도구를 섞지 않습니다.

- Ubuntu 신규 설치 실패와 재시도는 [기록 대조](docs/testing/ubuntu-install-recovery.md#기록만-대조)부터 합니다. 새 시험은 `check_install_assist.py`에서 호스트 폴더 공유 없이 준비합니다. 도구 지문과 원본을 확인하고 검증된 임시 디스크, 빌더와 시험 사본만 정리합니다. 실행 중이거나 사용 중인 파일, 설치 경로와 실패 직후의 재시도 기록은 유지합니다.

- Ubuntu 설치 전 점검기와 x86-64 수업 시험은 [검증 기록 대조](docs/testing/ubuntu-course-readiness.md#기록만-대조)를 먼저 실행합니다. 화면만 변경하면 전용 폴더에서 오프라인 브라우저 시험을 합니다. 가상 서버는 서버·설치 경로가 바뀔 때에만 한 판씩 검사합니다. 앞선 실행의 종료와 임시 파일 정리까지 대조하고 다음 판을 실행합니다. 사용 중인 입력, 운영 데이터와 기존 실패 자료는 보존합니다.

- Ubuntu 수업 서버 `ac34029ae9c2`는 [두 판의 전달 목록과 시험 결과 대조](docs/testing/ubuntu-course-delivery.md#기록만-대조)부터 합니다. 공급사 명령에 `--release ac34029ae9c2`를 지정하고 선택 화면만 바뀌면 VM을 돌리지 않습니다. 이전 설치판의 지문은 보존합니다. 검증한 회귀시험의 첫 정리가 보류되면 같은 실행에서만 원래 경로·파일과 점유 해제를 확인하고 후속 결과를 별도로 남깁니다.

- 진행 과제와 IDE 수락 이력은 [두 포털 ZIP 및 Ubuntu 수업 기록 대조](docs/testing/course-deadlines.md#기록만-대조)부터 합니다. 화면만 변경하면 합성 Chrome 검사를 실행하고 기존 VM을 다시 만들지 않습니다. 서버 변경은 새 판의 ZIP을 한 번에 한 개씩 검사합니다. 시험 전용 폴더의 점유가 풀리지 않으면 보존하고 후속 정리는 원래의 검증 기록과 구분합니다.

- Ubuntu 기관 설치 묶음 `43753621c90a`은 [전달 목록과 기록만 대조](docs/testing/ubuntu-publication-delivery.md#기록만-대조)부터 합니다. 같은 파일이면 VM이나 시험 서명을 다시 만들지 않습니다. 새 회귀시험은 `scripts/maintenance/publication_regression.py`로 한 번에 한 작업만 수행하고 정리 성공을 확인합니다. 네 종류의 ZIP은 동시에 보관하지 않습니다.

- `43753621c90a` 시험지·Git 강의 자료·백업 경고·서버 교체 검증은 [기록만 대조](docs/testing/ubuntu-publication.md#기록만-대조)부터 진행합니다. 동일한 운영 ZIP과 가상 장비 기록이 있으면 설치를 반복하지 않습니다. 안내 화면 변경은 ZIP의 도구 지문을 양쪽 실행 기록과 대조하고 오프라인 브라우저 시험만 새로 합니다. 시험 이름에 긴 원문을 넣지 말고 공통 pytest 설정을 유지합니다.

- 성적·개인 자료를 포함한 Ubuntu 장비 교체와 새 백업 표시의 시험은 [설치하지 않고 결과 대조](docs/testing/ubuntu-transfer-review.md#기록만-대조)부터 합니다. 기존 시험 결과와 배포판이 일치하면 다시 풀지 않습니다. 새 시험은 지정한 전용 폴더에서만 실행하며 성공한 서버와 패키지 검증의 임시 사본만 자동 정리합니다. 이전 검사기 두 판의 기록을 섞지 않습니다.

- Ubuntu 장비 교체 검증은 [새로 설치하지 않고 기록 대조](docs/testing/ubuntu-transfer.md#기록만-대조)부터 실행합니다. 재시험은 현재 판 가상 서버 한 쌍만 준비해 순서대로 부팅하고, 두 장비의 종료와 이전 후 재제출·새 백업, 입력 지문과 전용 디스크 정리를 확인합니다. 학생 데이터와 기관에서 받은 백업은 사용하지 않습니다.

- Ubuntu 재부팅 전후 확인은 [저장된 기록과 배포본 검사](docs/testing/ubuntu-reboot-check.md#기록만-대조)를 먼저 합니다. 화면만 바꾸는 경우 저장한 합성 기록과 새 ZIP을 브라우저에서 검사합니다. 새 부팅이 필요할 때만 시험 전용 디스크 하나로 두 번 부팅하고, 성공 기록과 정리를 대조합니다. 사용 중인 디스크·이전 실패 자료·운영 경로는 보존합니다.

- Ubuntu 부팅 시험은 [기록 대조](docs/testing/ubuntu-boot.md#기록만-대조)를 먼저 실행합니다. 새 시험은 `--node`로 한 판씩 실행해 검증 후 전용 디스크를 정리합니다. 운영 서버의 부팅 설정, Docker, 프록시나 시각은 변경하지 않습니다.

- 첫 수업 검토판은 [보관한 두 ZIP과 검사 기록](docs/testing/first-course-release.md#기록만-대조)을 먼저 확인한다. 수정이 있을 때만 새 작업 폴더에서 한 번에 한 판씩 시험한다. 검증된 후보판과 입력 지문을 남기고 임시 Git 사본·웹 빌드와 중복 후보판은 사용 여부를 확인한 후 정리한다.

- Ubuntu 오프라인 설치판은 [기록 대조](docs/testing/ubuntu-offline-install.md#기록만-대조)부터 한다. `--offline-install` 목록을 기존 전달 목록과 분리하고, 실제 인수 시험이 필요한 경우에만 해당 CPU용 ZIP을 한 개씩 생성한다. 검증한 원본, 기관 설정, 설치 폴더와 운영 이미지는 정리 대상에서 제외한다.

- 서버·실습실 운영 화면은 [기록 대조](docs/testing/operations-support.md#기록만-대조) 후, 변경에 맞춰 [전용 시험과 자동 정리](docs/operations/build-storage.md#운영-화면과-설치판-대조)를 사용한다. 화면만 바뀌면 설치용 임시 저장소나 VM을 만들지 않는다.

작업 중 생성한 대용량 파일은 결과 확인이 끝날 때까지 전용 임시 경로에 둔다. 구현과 시험을 마치면 사용자 요청에 따라 이번 작업의 중간 산출물을 자동으로 정리한다. 빌드와 시험이 실패했거나 진행 중이면 재개에 필요한 파일을 보존한다.

- 새 빌드나 복원 시험은 다른 작업과 겹치지 않는 경로에서 한다. 최종본의 위치, 체크섬과 필요한 검증 기록을 확인하고 나서 재생성 가능한 임시 사본, 전용 가상 디스크, 시험을 위해 만든 복제본만 지운다.
- Ubuntu `08ca712571a0`은 [저장한 기록 대조](docs/testing/ubuntu-recovery.md#기록만-대조)부터 한다. 전달용 ZIP 네 개를 보관하지 않는다. 목록에서 지문을 확인하고 필요한 조합만 생성한다. 사용 중인 복사본은 보존하고 정리가 확인된 뒤 다음 조합을 시험한다.
- Python 평가판 `08ca712571a0`은 [보관한 기록 대조](docs/testing/recovery-progress.md#보관한-기록-대조)부터 한다. 표준판과 Google 연동판의 서버 패키지는 동일하다. 채점 복구의 재검증에는 두 ZIP의 지문을 확인하고 해당 패키지를 한 번만 임시 설치한다. 갱신과 복귀는 한 번에 한 판만 시험한다.
- Python 평가판 `d833beb51633`의 로그인 시험은 [보관 기록과 원본 지문](docs/testing/login-pressure.md#기존-기록-대조)을 먼저 대조한다. 로그인만 다시 확인할 때는 `login_pressure.py --candidate`로 ZIP에서 해당 패키지만 읽어 한 판씩 시험한다. 성공 기록과 임시 파일 정리 결과를 확인한다.
- 같은 판의 Ubuntu 수업 검사기는 [기록만 대조](docs/testing/ubuntu-field-check.md#기록만-대조)부터 한다. 새 시험은 두 CPU용 검사기를 다시 만들지 않고 검증된 원본을 사용한다. ARM64 모의 수업과 x86-64 웹 빌드·기동 범위를 구분하고 원본 대조와 임시 파일 정리를 확인한다.
- 전용 엔진은 [저장한 기록 재검증](docs/testing/field-engine.md#저장한-기록-재검증)을 먼저 한다. 비교 화면만 필요할 때는 가상 서버를 시작하지 않는다. 전용 시험 디스크와 입력 TAR는 두 시험의 증거와 종료를 확인한 다음 파일 식별값과 사용 여부를 대조한 후 정리한다.
- `98d4db2c0858`에서 `d833beb51633`으로 갱신·복귀하는 시험은 [저장한 자료만 대조](docs/testing/login-update.md#기존-기록-대조)할 수 있다. 재실행할 때는 한 번에 한 판만 설치하고 다음 설치 전에 이전 시험의 성공과 임시 폴더 정리를 확인한다.
- Ubuntu에서 같은 갱신과 채점 중 로그인 시험은 [기록만 대조](docs/testing/ubuntu-login-update.md#기록만-대조)부터 한다. 재현 시 `--edition both`로 비어 있는 기본 디스크를 한 번 준비한다. 각 판의 가상 서버 종료와 검증, 복제 디스크 정리를 확인한다. 가상화 서비스가 쓰는 파일은 보존한다.
- Python 수업 서버 교체 시험은 [기존 기록 대조](docs/testing/relocation.md#기존-기록-대조)를 먼저 한다. 원본과 교체 장비의 시험 디스크에 있는 합성 인증 자료를 전달하지 않는다. 새 시험은 한 판씩 순서대로 진행한다.
- 대용량 설치본을 만드는 실습실 회귀시험은 [묶음별 자동 정리](docs/testing/ubuntu-station-62.md#회귀시험과-자동-정리)를 사용한다. 각 묶음의 성공과 원본을 대조한 뒤 다음 묶음을 시작한다. 앞선 묶음만 통과한 경우 전체 성공으로 기록하지 않는다.
- .63 서버의 갱신·복원을 다시 검증할 때는 [다섯 묶음으로 실행](docs/operations/build-storage.md#개발팀에서-같은-시험을-반복할-때)한다. 기존 기록과 원본만 대조할 때는 같은 명령에 `--verify`를 지정해 대용량 임시 사본을 만들지 않는다.
- Python 서버 동시 제출과 복구 결과가 있으면 [설치 없이 복원 기록부터 대조](docs/testing/restore-class.md#기록만-대조)한다. 실제 시험은 판별로 한 번씩 실행하고 전용 출력에 `summary.json`과 `scratch_removed: true`가 있는지 확인한다.
- `58b007f9d7f6`과 `98d4db2c0858` 사이의 갱신·복귀를 확인할 때는 [저장한 결과만 다시 확인](docs/testing/progress-update.md#저장한-결과만-다시-확인)한다. 설치 시험이 필요한 경우 한 판씩 실행하고 원본 ZIP과 복귀용 프로그램을 보존한다.
- `58b007f9d7f6`의 Ubuntu 24.04 ARM64 결과가 있으면 [보관 기록만 대조](docs/testing/ubuntu-operator.md#기록만-대조)한다. 전체 시험은 한 대씩 진행하고 VM 종료, 두 판의 성공 기록과 원본 지문을 모두 확인한 뒤 전용 디스크를 정리한다.
- Mac IDE 임시 빌드는 [자동 정리 절차](docs/operations/build-storage.md)의 `build/ide-trials/<작업명>`을 사용한다. 실패하거나 사용 중인 경우에는 보존한다.
- Mac IDE 0.5.42와 VSIX가 있으면 [압축 해제 없는 검증](docs/testing/mac-progress.md#설치-없이-확인)부터 한다. 다시 시험할 경우 `check_mac_pair.py`로 앱을 한 번만 풀고 두 서버를 순서대로 시험한다. 실패 시 전용 폴더를 보존한다.
- 일반 VS Code 0.5.42 시험 결과가 있으면 [설치 없이 확인](docs/testing/vscode-progress.md#설치-없이-확인)한다. 새 설치 시험은 전용 프로필을 쓰고, 가상 머신이 사용 중인 빈 채점 경로는 그대로 둔다.
- Ubuntu 학생용 ZIP이 있으면 [호스트에 다시 풀지 않고 시험](docs/testing/ubuntu-seat-0541.md#최종-zip으로-재시험)한다. 설치 파일을 시험 가상 머신에 직접 마운트하지 않는다.
- Windows·WSL2 평가판의 ZIP과 두 서버 시험 결과가 있으면 [읽기 전용 대조](docs/testing/windows-seat-0541.md#보관한-zip과-결과만-대조)를 먼저 사용한다. 좌석을 재시험할 때도 원본 ZIP을 직접 읽어 호스트에 편집기 사본을 만들지 않는다.
- Ubuntu 0.5.40 검증 사본이 가상 머신에 열려 있으면 [검증된 사본만 재확인](docs/operations/build-storage.md#가상-머신이-ubuntu-사본을-열고-있을-때)한다. 기존 대기 작업이 끝난 경우에만 다시 실행하고, 원본 ZIP이나 가상 머신을 변경하지 않는다.
- Git 작업 파일, 수정된 파일, 학생·수업 데이터, 원본 배포 파일, 복구·빌드 재개 기준본과 사용자가 보관한 파일은 정리 대상에서 제외한다. 작업 폴더 전체 초기화나 Docker 전체 정리를 사용하지 않는다.
- 정리한 파일의 용량과 실제 디스크 여유량은 구분해 보고한다. 기존 작업에서 남은 자료는 파일명이 같거나 오래됐다는 이유만으로 삭제하지 않는다.
