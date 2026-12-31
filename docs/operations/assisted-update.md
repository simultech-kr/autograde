# 수업 서버 갱신 오류를 확인하고 복구하기

`6927bcf50145`에서 성적표 복원 검토판으로 올릴 때는 [새 갱신 도구와 절차](gradebook-install.md)를 사용하세요. 이 문서의 도구는 그 이전 전환용입니다.

[설치·갱신 자료 인수](assisted-delivery.md) · [시험 결과와 적용 범위](../testing/assisted-update.md) · [Mac 신규 설치](portal-accounts-install.md) · [학생의 IDE 연결 관리](student-ide-connection.md)

**전산 담당자용 진단판**은 같은 장비의 기관 검토판 `7b9bba1fb0d4`를 `6927bcf50145`로 갱신하고 직전 프로그램으로 복귀할 때 사용합니다. 표준판과 Google 연동판을 각각 지원합니다. 현재 Git에서 `autograde-pilot`을 실행하는 서버, 신규 설치, 서버 이전, 판 변경에는 적용할 수 없습니다. 기관 운영 승인 전에는 시험 장비에서 진행하세요.

## 받은 파일 확인

표준판과 Google판의 설치 ZIP은 따로 제공됩니다. 진단판 ZIP은 도구와 두 안내서, 지문 목록만 포함합니다. 기관에서 별도 경로로 전달받은 지문과 먼저 대조하세요. 파일이 일치해도 공급자의 서명이나 기관의 승인 여부는 별도로 확인해야 합니다.

| 파일 | 확인할 SHA-256 |
| --- | --- |
| `Autograde-Portal-Maintenance-6927bcf50145.zip` | `3d13f5f5296203a2c9639abbc023fbb6d78dcfb7f67007c8156b55b385dd94e4` |
| 압축을 푼 폴더의 `Autograde-Update-6927bcf50145.pyz` | `b8c7c8bd83d185aafa778936f33f05877a4ebc94eb19d4ed370c84b26f455638` |

1. 설치 소유자 계정의 새 비공개 경로에 압축을 풉니다. `Autograde-Portal-Maintenance-6927bcf50145`와 `Autograde-Portal-Review-6927bcf50145`를 같은 상위 폴더에 둡니다. 기존 `Autograde-Portal-Update-…`에도 이름이 같은 PYZ가 있으니 각 폴더를 그대로 보존하세요.
2. 진단판 폴더에서 Ubuntu 24.04는 `sha256sum -c SHA256SUMS`, Mac은 `shasum -a 256 -c SHA256SUMS`로 세 파일을 확인합니다. Ubuntu는 **START.html**, Apple Silicon Mac은 **Mac.html**을 엽니다.
3. 처음 설치한 판을 선택하고 1~2단계에서 설치 ZIP 지문, 실행 환경, 오프라인 캐시와 `upgrade-plan`을 확인합니다. 설치 후 Google 로그인을 껐어도 설치판은 같습니다. 같은 Bash 창을 유지하세요.
4. 3단계에서 제출 접수와 채점을 마치고 서버와 자동 재시작을 중지합니다. 새 백업의 지문을 대조하고 별도 위치에서 복원 연습을 마친 뒤 4단계로 진행합니다. 5~6단계에서 Nginx, 로그인, 제출·채점과 IDE 연결 해제 상태를 확인합니다.
5. 직전 프로그램으로 복귀할 때도 현재 판의 새 백업과 복원 연습이 필요합니다. 이전 백업으로 데이터를 덮으면 갱신 후 접수한 답안이 유실될 수 있습니다.

![Ubuntu에서 설치판을 선택하고 순서대로 진행하는 화면](../testing/assets/seat172/desktop.png)

## 실패 시 판단 순서

**다음 명령을 멈추세요.** 서버 자동 재시작을 보류하고 기존 프로그램, 백업, 작업 기록을 유지합니다. 안내서에서 **오류 코드와 복구 순서**를 열고 `state`를 먼저 확인합니다.

| `state` | 의미와 다음 조치 |
| --- | --- |
| `previous_restored` | 시작 시점의 프로그램으로 복구됐다는 결과를 받았습니다. 서비스는 중지 상태입니다. 설치판과 백업을 대조하고 다시 열기 전에 검증하세요. |
| `recovery_required` | 중단 기록이 남았습니다. 작업과 빌드가 완전히 끝난 뒤 같은 도구와 같은 새 설치 ZIP으로 안내서의 **전환 중단 복구**를 따릅니다. 복구가 실패하면 중지합니다. |
| `unknown` 또는 응답 없음 | 현재 프로그램을 확정할 수 없습니다. 작업이 끝난 뒤 `classroom_update upgrade-plan`으로 현재 판부터 확인합니다. 중단 기록이 확인되면 위 복구 절차로 이동합니다. |

새 터미널에서는 안내서의 1단계와 2단계의 함수 정의까지만 다시 실행해 경로와 명령을 복원하세요. 중단으로 `source`가 보이지 않아도 직접 생성하지 마세요. `recover-upgrade`와 직전 버전으로 돌아가는 `rollback`은 서로 다른 작업입니다.

| 코드 예시 | 운영자가 확인할 사항 |
| --- | --- |
| `UPD-BACKUP-STALE` | 백업 이후 쓰기가 없었는지 확인합니다. 현재 판을 확인한 뒤 새 백업과 복원 연습을 진행합니다. 이전 백업도 유지합니다. |
| `UPD-WEB-SIGNAL` | npm 실패와 함께 보고된 Next.js 작업자 신호입니다. 동일한 CPU, Node.js와 캐시를 확인하세요. 신호 하나로 원인을 단정하지 않습니다. |
| `UPD-RECEIPT` | 종료 결과가 없거나 불완전합니다. 바로 재실행하지 않습니다. |
| `UPD-UNKNOWN` | 원인을 분류할 정보가 부족합니다. 백업을 지정했다면 실제 경로와 읽기 권한도 확인하세요. |

전체 16개 코드와 조치는 두 안내서에 있습니다. 예를 들어 주소 끝에 `#UPD-BACKUP-STALE`을 붙이면 해당 항목이 열립니다.

## 갱신은 끝났지만 서비스 점검이 실패할 때

안내서에서 `classroom_server`를 정의한 설치 소유자 셸에서 진행합니다. 전환 결과가 `upgraded` 또는 `rolled-back`이고 기동까지 시도한 경우만 해당합니다. `recovery_required`가 표시되면 먼저 위 복구 절차를 따르세요.

1. 학생 접속을 계속 보류합니다. `classroom_server status`로 실행 상태를 확인합니다. 실행 중인 서비스를 다시 시작하거나 같은 갱신을 반복하지 마세요.
2. 서버가 실행 중이고 시험망 프록시가 준비되면 `classroom_server check`를 실행합니다. 결과의 `internal`과 `https`에서 거짓인 항목 이름만 기록합니다. 이 점검은 학생 계정과 제출을 만들지 않습니다.
3. 아래 순서로 원인을 확인합니다. 수정한 뒤 같은 검사를 다시 하고 두 그룹이 모두 통과해야 모의 수업을 진행합니다. 재검사만 통과했다면 최초 장애를 별도로 기록하세요.

| 실패한 항목 | 우선 확인할 곳 |
| --- | --- |
| `internal.api`, `internal.web` | 각각 18080, 18081에서 동작하는 API와 웹 프로세스, 각 `/readyz` 응답 |
| `internal.next` | Next.js 18082의 `/app/healthz`와 실행 상태 |
| `api_route` | IDE API의 `/v1/healthz`. 내부만 통과하면 프록시의 `/v1/` 전달 경로 |
| `instructor_portal`, `student_portal` | `/app`·`/app/student` 및 정적 파일. `portal_asset_errors`가 있으면 해당 페이지의 오류 구분 |
| `instructor_login`, `student_bootstrap` | `/instructor/login`과 `/student/api/bootstrap`의 주소·응답·세션 설정. 쿠키 값은 공유하지 않음 |
| `internal`은 모두 통과하고 `https`만 실패 | 설치 프로필의 공개 주소, 해당 주소의 인증서와 Nginx 전달 경로 |

점검 결과를 받지 못했거나 실패 항목을 특정할 수 없으면 원인 미확인으로 기록합니다. 디스크 여유나 프로세스 기동만으로 수업 준비 완료로 판단하지 마세요.

## 지원을 요청할 때

위 지문과 일치하는 진단판의 `classroom_update`가 출력한 **`ok=false`이고 표에 있는 코드가 들어 있는 JSON 한 줄**만 전달하세요. 정상 응답, 다른 도구의 출력, 터미널 화면이나 원본 로그에는 경로나 학생 정보가 있을 수 있습니다. 비밀번호, 키, 쿠키, 명령줄, 백업 파일은 전달하지 마세요. 진단판은 외부로 자동 전송하거나 실패한 전환을 자동으로 재시도하지 않습니다.

[오류 코드 화면](../testing/assets/seat172/diagnosis.png) · [모바일 보기](../testing/assets/seat172/mobile.png) · [표준판 거절 응답 예시](../testing/assets/seat172/standard-support.json)
