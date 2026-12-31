# 기존 공용 실습실 서버 갱신

[기동 전후 확인표](portal-seat-check.md) · [갱신과 복귀 시험 기록](../testing/portal-seat-update.md) · [학생 자리 교대](python-student-seat.md#여러-탭을-사용하는-수업)

**현재 서버가 `f4ae05bfd427` 기관 설치 검토판일 때만 사용합니다.** 같은 장비에서 `2dd0e0b5835f`로 프로그램을 교체합니다. 기존 수업과 제출물은 원래 경로에서 유지합니다. 표준판은 표준판으로, Google 연동판은 동일한 연동판으로 갱신합니다. 현재 Google 로그인을 꺼 두었어도 설치할 때 선택한 판을 기준으로 합니다.

| 담당자의 상황 | 진행 방법 |
| --- | --- |
| 처음 설치 | [신규 설치 절차](portal-seat-check.md#설치-전)를 사용합니다. |
| 기존 Mac 기관 서버 갱신 | 아래 절차에 따라 별도의 시험망과 합성 수업에서 먼저 확인합니다. |
| 기존 Ubuntu 24.04 기관 서버 갱신 | [Ubuntu 의존성·서비스 중지·중단 복구](ubuntu-seat-update.md)를 먼저 확인합니다. [가상 서버의 검증 범위](../testing/ubuntu-seat-update.md)는 ARM64입니다. |
| `autograde-pilot` 또는 Git 작업 폴더로 실행 | 이 도구를 실행하지 마세요. 설치 프로그램이 만든 `deployment.json`과 `installation.json`이 있는 기관용 서버만 지원합니다. |
| 다른 장비로 이전하거나 데이터 파일을 잃음 | 이 도구로 데이터가 복원되지 않습니다. 같은 설치판의 백업 및 [기관 운영 절차](institution-operations.md)를 확인합니다. |
| 판을 모르거나 이전 작업이 중단됨 | 먼저 설치 기록과 보관 자료를 유지합니다. 중단 기록이 있으면 해당 전환에 사용한 도구와 원본 ZIP을 확보합니다. |

## 전산 담당자 절차

전달받은 `Autograde-Portal-Update-2dd0e0b5835f/START.html`을 브라우저에서 엽니다. 인터넷 연결 없이 사용할 수 있습니다. [데스크톱](../testing/assets/seat149/light-1366.png)과 [휴대전화](../testing/assets/seat149/dark-390.png)에서도 읽을 수 있습니다. 안내서의 **설치판 선택**에서 기존 판을 고르면 파일 이름, 검증값과 명령이 바뀝니다.

1. **원본 대조** — 갱신 도구와 `Autograde-Portal-Review-2dd0e0b5835f/candidate/portal`의 해당 ZIP을 별도 경로로 받은 검증값과 대조합니다. 승인되지 않은 원본을 실행하지 마세요. 설치 소유자의 일반 계정에서 진행합니다.
2. **계획 확인** — `upgrade-plan`의 `installed_version`, `requested_version`, `edition`을 확인합니다. `upgrade-available`일 때만 다음 단계로 진행합니다. `up-to-date`이면 이미 적용됐습니다. 기존 실행 환경과 새 빌드, 백업, 복원 연습에 필요한 여유 공간도 점검합니다.
3. **수업 중지** — 담당 교수가 제출을 마감하고 채점 대기열이 비었는지 확인합니다. 학생은 작업을 저장하고 로그아웃 후 모든 수업 창을 닫습니다. 기존에 열린 탭에는 새 보호 기능이 적용되지 않습니다. 추가 쓰기를 막고 서비스를 중지합니다.
4. **새 백업** — 설치 폴더 밖의 비공개 경로에 백업하고 파일 경로와 SHA-256을 별도로 기록합니다. `rehearse-restore`로 현재 수업과 대조하세요. 중간에 자료를 바꿨거나 백업을 다시 만들었다면 최신 파일과 지문으로 다시 확인합니다.
5. **갱신** — `upgrade` 후 `upgraded`, `installed_version=2dd0e0b5835f`, `backup_checks=2`, `data_restored=false`를 대조합니다. 서비스는 중지 상태로 남습니다. `preservation.submission_receipts`와 `report_revisions`를 수업 대장과 비교합니다. `material_objects`는 공통 콘텐츠, `individual_material_files`는 학생별 배포 파일, `exam_paper_files`는 시험지 파일 수입니다. 파일 수에는 백업된 이전 버전이 포함될 수 있습니다.
6. **프록시 확인** — 기존 Nginx와 학교 네트워크는 자동 변경하지 않습니다. 새 설치의 `source/config/nginx-autograde-portal.conf.example`과 현재 설정을 대조합니다. 학생 상태 확인, 수업 화면 조회와 로그아웃 한도를 구분해야 [같은 IP의 60석 시험](../testing/installed-shared-seat.md#같은-네트워크의-60석)과 같은 정책이 적용됩니다. 기관별 주소와 인증서·접근 제어를 유지하고 시험용 구성에서 먼저 `nginx -t`를 확인합니다.
7. **기동·교대 시험** — 새 판에서 백업과 복원 연습을 다시 마치고 서비스를 시작합니다. 내부와 HTTPS 확인이 모두 성공해야 합니다. [수업 전 점검표](portal-seat-check.md#수업-전-5분-점검)에 따라 최초 답안, 재제출, 보고서의 이전 제출 연결, 개인 자료와 점수, 다른 학생의 접근 차단을 확인합니다.

## 복귀와 중단 복구

| 상태 | 대응 |
| --- | --- |
| 새 화면이 동작하지 않음 | 접수를 막고 서비스를 중지합니다. 같은 도구와 **새 버전 ZIP**으로 `rollback-plan`을 확인하고 현재 버전에서 백업·복원 연습을 새로 수행합니다. `rollback` 후 `rolled-back`과 직전 설치 버전을 확인합니다. |
| 도중에 전원 또는 프로세스 중단 | 이전 작업이 종료됐는지 확인합니다. 서비스 중지 상태에서 같은 도구의 `recover-upgrade`와 `upgrade-plan`으로 실제 버전을 대조합니다. DB와 잠금 파일, `releases`, 전환 기록은 직접 변경하지 마세요. |
| 복귀 후 | 갱신 후의 제출물도 그대로 있어야 합니다. 새 백업과 복원 연습을 확인합니다. 직전 버전은 새 좌석 보호 기능을 제공하지 않으므로 공용 좌석 운영을 재개하지 마세요. |

갱신 도구의 SHA-256은 `271beab84897cd3258f6d650374d7ebb79a1925389599943cf4cb6347b01a73f`입니다. [시험한 파일 전체 목록](../testing/assets/seat149/media.sha256)은 개발 장비에서 대조용으로 사용합니다. 이 검토판의 시험 기록은 기관별 배포 승인이나 배포 서명을 대신하지 않습니다.
