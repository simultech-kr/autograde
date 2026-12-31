# 교수자 공용 PC와 수업 인계 시험 · R10.49.57

[기관 평가판 사용 안내](../operations/classroom-57.md) · [10단계 시연](assets/portal57/tour/START.html) · [공용 PC 점검](faculty-turnover.md) · [출시 기준](../operations/commercial-readiness.md)

**2026년 12월 27일 내부 판정** · 모의 계정으로 첫 수업, 갱신·복원, 재제출과 교수자 로그아웃을 확인했습니다. 학교 프록시, 실제 사용자 전환과 현장 장비의 인수 시험이 남아 있습니다. 이 기록은 내부 평가용입니다.

## 화면에서 확인한 것

![공용 PC에서 수업 마치기 안내](assets/portal57/preview/seat-1366.png)

| 시험한 상황 | 확인 결과 |
| --- | --- |
| 개인 계정 로그인 후 분반에서 작업 전환 | [설치본의 메뉴 기록](assets/portal57/mac-install/standard.json)에서 교수자 6개 화면의 36개 배치와 학생 60개 배치를 확인했습니다. 결과·실습 교실에서 느린 응답과 권한 거부를 포함한 24회 전환 중 제목과 본문의 최대 이동은 0px입니다. 학생의 긴 표시 이름은 시험용 값입니다. |
| 수업 중 실습 교실과 결과 탭 열기 | 결과 자동 조회와 교실 연결이 로그인 시간을 연장하지 않았습니다. 실제로 약 60초간 기다린 뒤 남은 시간을 확인했습니다. 잘못된 연장 요청은 403이고 올바른 연장 후 유휴 제한은 다시 1,800초입니다. 30분 연속 대기는 별도 현장 확인 대상입니다. |
| 결과·실습 교실·수강생·계정 탭에서 통신 지연과 단절 | [네 탭 시험](assets/portal57/mac-update/google.json)에서 복귀 시 확인 전까지 기존 수업 내용과 제목이 가려졌습니다. 연결이 복구되면 같은 세션만 재개했습니다. Python 화면과 Next.js 양쪽에서 로그아웃하고 같은 계정으로 다시 로그인해도 기존 탭을 사용할 수 없었습니다. |
| 수강 상태와 재제출 | 같은 학생·과제의 첫 제출과 재제출에서 수업 개요의 집계는 0 → 1 → 1입니다. 60점 → 100점 후 복원 또는 갱신하고 다시 60점으로 제출했습니다. [학생 화면과 API](assets/portal57/acceptance.json)에서 최근 60점, 이전 최고 100점, 제출 이력 3건을 확인했습니다. |
| 담당 교수자와 관리자 | 분반 교수자에게 관리자 전용 이력은 403입니다. 관리자 MFA·권한 이력·수업 자료·제출 원본과 내보내기를 복원·복귀 후 대조했습니다. [Mac 시험 절차](assets/portal57/mac-install/tests.txt) |

## 설치판과 장비별 차이

| 장비 | 시험 범위 | 남은 범위 |
| --- | --- | --- |
| Apple Silicon Mac, 로컬 Nginx TLS·Docker·Chrome | 서버 전용 [표준](assets/portal57/mac-install/standard.json)·[Google](assets/portal57/mac-install/google.json) 신규 설치와 복원, [표준](assets/portal57/mac-update/standard.json)·[Google](assets/portal57/mac-update/google.json) .56 → .57 → .56 왕복. 두 판에서 갱신 중단과 CSS 누락의 복구도 확인했습니다. | 실제 기관 인증서, 학교 프록시, 운영 장비와 계정 |
| Mac의 채점기 포함 통합 설치본 | [표준판](assets/classroom57/mac-standard.json)과 [Google 연동판](assets/classroom57/mac-google.json)에서 새 설치, 복원, 재제출, 두 화면 로그아웃과 종료를 시험했습니다. [서버 전용판과 비교](assets/site57/comparison.json)하고 시험용 설치 경로와 열린 포트가 정리됐는지 확인했습니다. | 실습실 여러 장비에서의 동시 제출과 실제 사용자 교대 |
| Ubuntu 24.04 ARM64 가상 장비 | 두 판의 [신규 설치·복원](assets/portal57/ubuntu-install/verified.json)과 [갱신·복귀](assets/portal57/ubuntu-update/verified.json)를 끝까지 실행했습니다. [설치](assets/portal57/ubuntu-install/negative.json)·[갱신](assets/portal57/ubuntu-update/negative.json) 시험 결과를 바꾼 120개 사례를 거절했습니다. | 이 가상 장비에서 브라우저·물리 좌석을 사용하지 않았습니다. |
| Linux ARM64 컨테이너와 AMD64 에뮬레이션 | [ARM64](assets/portal57/ubuntu-compact/arm64.json)와 [AMD64](assets/portal57/ubuntu-compact/amd64.json) 두 판에서 설치·화면 빌드·세션 및 권한을 확인했습니다. Mac 서버와 [AMD64 채점기](assets/portal57/ubuntu-amd64/grading.json)로 복원 전후 모의 제출 다섯 건을 채점했습니다. | x86-64 전용 장비의 설치부터 복원·갱신까지는 미검증입니다. 전체 가상 장비용 [설치](assets/portal57/ubuntu-amd64/install.json)·[갱신](assets/portal57/ubuntu-amd64/update.json) 기록은 입력 자료만 확인합니다. |
| 실습실 두 좌석 점검 도구 | [모의 주소와 연결 점검](assets/site57/journey.json), [Mac](assets/site57/client-mac.json)·[Linux](assets/site57/client-linux.json) 클라이언트를 확인했습니다. | 학교망의 서로 다른 두 PC에서 교대 후 남은 파일·인증 정보, 외부 인증 공급자 로그아웃을 확인해야 합니다. |

Google 연동판은 로컬 설정으로 시험했습니다. 외부 Google 계정으로 로그인하거나 Classroom API로 수업 자료를 전송하지 않았습니다. Linux의 세부 절차는 [Ubuntu 시험 기록](../../tests/isolated/classroom_vm/FACULTY_SEAT.md)에 있습니다.

## 시작 화면과 인수 자료

- [도입 안내](assets/portal57/start/report.json)는 320~1600px의 13개 화면 폭과 두 테마에서 3개 메뉴, 총 78개 배치를 검사했습니다. 24개 경로를 키보드로 열고 뒤로 돌아왔습니다. 메뉴 이동과 외부 요청은 0건입니다. [PC](assets/portal57/start/class-1366.png) · [모바일](assets/portal57/start/class-375.png)
- [시연 ZIP](assets/portal57/preview/report.json)과 [저장소에서 여는 시연](assets/portal57/preview/repository.json)은 같은 화면 40개를 사용합니다. 수업 예시 24개는 [기존 첫 수업 화면](first-class-flow.md), 계정 예시 8개는 .55에서 가져왔습니다. 새로 촬영한 8개는 [로그아웃과 만료](assets/faculty-idle/report.json), [통신 장애와 이전 탭](assets/faculty-turnover/checks.json)을 다룹니다. 앞 단계에 나오는 구판의 포털 메뉴와 실제 .57 개인 계정의 **계정·포털** 메뉴는 다릅니다.
- [역할별 안내문](assets/portal57/handbook/report.json)은 96개 배치, 저장 24회, 잘못된 주소 30개를 시험했습니다. [갱신 안내](assets/portal57/update-ui/guide.json)는 복사 버튼 14개와 권한 거절, 한 장 인계서를 확인했습니다.
- [발행본](assets/portal57/issued.json)과 [재구성본](assets/portal57/reproduced.json)은 7개 파일의 검증 결과와 안내·수령·검토 자료의 지문이 일치했습니다. [시작 화면 검사](assets/portal57/start-verified.json)는 11개 원본 폴더에서 누락·혼입과 연결 경로를 대조합니다. 실제 서명과 배포 승인에는 사용할 수 없습니다.
- [배포 파일 최종 대조](assets/classroom57/release.json)에서 통합판 6개, 서버 전용 6개, 갱신본 한 개를 확인했습니다. [수령 검사](assets/receipt57/tests.txt)는 테스트용 서명으로 [Mac](assets/receipt57/mac.json)과 [Chrome](assets/receipt57/browser/summary.json)에서 각각 13개, [Linux ARM64](assets/receipt57/ubuntu-arm64.json)와 [AMD64](assets/receipt57/ubuntu-amd64.json)에서 각각 5개를 대조했습니다. 실제 발행자의 서명은 없습니다.
- [서버 전용 검토 자료 43건](provenance-57.md)은 모두 보류 중입니다. [통합 설치본의 구성 확인](assets/classroom57/components.json)과 [두 좌석 도구 시험](assets/site57/tests.txt)은 추가로 수행했으며 배포 허가 범위는 별도로 판단합니다.

## 같은 결과를 확인하려면

설치 파일이 없어도 저장소에서 [시연 첫 화면](assets/portal57/tour/START.html)을 열 수 있습니다. 다음 명령을 저장소 루트에서 실행하면 검토한 그림만 들어간 휴대용 시연 ZIP을 새 경로에 생성합니다. macOS와 Ubuntu의 Python 3.12 표준 라이브러리를 사용합니다.

```bash
out="$(mktemp -d)/Autograde-Walkthrough-R10.49.57"
python3.12 -ISB scripts/build_portal_walkthrough.py --release 57 --output "$out"
python3.12 -ISB scripts/build_portal_walkthrough.py --release 57 --output "$out" --check
printf '%s\n' "$out/START.html"
```

전체 자료가 준비된 제작 환경에서는 다음을 실행합니다. 최초에만 시작 HTML을 생성하고 이후에는 원본을 읽기만 합니다. 다른 판의 폴더를 복사하거나 지문을 임의로 갱신하지 마세요.

```bash
set -eu
media="$(cd ../output && pwd -P)"
if [ ! -e "$media/Autograde-Start-R10.49.57.html" ]; then
  python3.12 -ISB scripts/build_evaluation_start.py --media "$media"
fi
python3.12 -ISB scripts/build_evaluation_start.py --media "$media" --check
python3.12 -ISB scripts/classroom55/verify.py --media "$media" --release 57
```

[실행한 시험과 결과](assets/portal57/tests.txt) · [원본·출처 대조 명령](assets/provenance57/tests.txt) · [이전 .56 결과](first-class-release.md)

사용한 시험 범위가 겹치므로 시험 건수를 합산하지 않았습니다. 실제 학교망에서는 별도 시험 분반으로 [공용 PC 체크리스트](faculty-turnover.md)를 수행합니다. 기술 대조를 통과해도 고객 인수, 판매, 재배포에 필요한 승인을 별도로 확보해야 합니다.
