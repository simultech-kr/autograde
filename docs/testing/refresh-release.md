# R10.49.59 · 학생의 점수 조회와 수업 운영 검수

[역할별 메뉴 비교](assets/refresh59/tour/operations.html) · [모의 수업 40명 결과](assets/refresh59/index.html) · [설치와 복귀](../operations/classroom-59.md) · [출시 전 확인](../operations/commercial-readiness.md)

**기관 내부 모의 수업에서 사용할 수 있습니다.** 2026년 12월 27일에 제작한 미서명 평가판입니다. 운영 중인 학교 서버에는 적용하지 않았습니다. 아래 시험은 합성 수업과 계정만 사용했습니다.

## 먼저 확인할 화면

| 담당 | 같은 분반에서 해 볼 일 | 통과 기준 |
| --- | --- | --- |
| 교수자 | [과제 관리와 제출·채점 현황](assets/refresh59/tour/operations.html#faculty)을 여러 번 오갑니다. 과제와 한 학생의 제출 이력을 차례로 선택합니다. | 상단의 분반 선택과 포털 이동, 왼쪽 업무 메뉴는 같은 위치에 있습니다. 선택 표시는 바뀌며 학생·과제별 선택지는 본문에 표시됩니다. |
| 학생 | [실습 과제 → 학습 자료 → 내 점수](assets/refresh59/tour/operations.html#student)를 오갑니다. 자료를 열고 돌아온 뒤 점수가 낮아지는 답안을 다시 제출합니다. | 같은 수업의 탭 순서와 높이가 유지됩니다. [채점 전후 비교](assets/refresh59/tour/operations.html#scores)에서 이전 최고점은 유지되고 이번 제출의 점수만 미확정에서 확정으로 바뀝니다. |
| 기관 관리자 | [운영 화면](assets/refresh59/tour/operations.html#operations)에서 대기·실행 지연과 결과 공개 대기를 각각 선택합니다. | 작업자 확인이 필요한 경우와 교수자의 공개 설정을 확인할 경우를 구분할 수 있습니다. 운영 현황은 서버 전체 기준입니다. |
| 전산 담당자 | [갱신 인계서](assets/refresh59/update-ui/handoff-1366.png)에 따라 수업을 열고 이전 프로그램으로 복귀합니다. | 제출 이력·학생별 자료·비공개 답안과 MFA가 보존됩니다. 프로그램 복귀 시 갱신 전에 백업한 DB로 덮어쓰지 않습니다. |

[첫 수업 10단계](assets/refresh59/tour/START.html)에서는 프로그램 설치 없이 화면을 비교합니다. 학생에게는 [학생 안내문](../guide/first-class-59.html#student)만 따로 저장해 전달합니다.

## 포털 화면과 사용자 권한

기준 커밋 `2eae2a1`에 아직 커밋하지 않은 변경이 포함돼 있습니다. [독립 작업 사본의 검사 기록](assets/refresh59/portal.json)은 검사 당시의 파일 목록과 내용에만 적용됩니다. 이후 추가한 도입 문서와 시험 자료의 확인은 별도로 진행합니다.

- 별도 작업 사본에 의존성을 설치하고 Python 서버 823건, Next.js 웹 547건을 실행했습니다. 타입 검사와 Next.js 빌드, 실제 Chrome의 8개 시험 묶음도 통과했습니다. 전체 Python 시험 중 수집만 한 항목은 통과 수에 포함하지 않았습니다.
- [메뉴 위치](assets/refresh59/portal/portal_navigation.json)는 320~1920px의 8개 너비에서 교수자 6화면, 학생 3화면을 비교했습니다. 동일한 권한에서 수업 메뉴 12개의 항목과 순서, 상단 분반 선택과 공통 동작 영역, 학생 탭 위치가 일치했습니다. [보관 전후](assets/refresh59/portal/portal_navigation_archived.json)와 [응답 대기 중](assets/refresh59/portal/portal_menu_loading.json)에도 배치를 확인했습니다. 역할이나 권한이 다르면 메뉴가 달라질 수 있습니다.
- [긴 수업명과 창 크기 변경](assets/refresh59/portal/portal_menu_fit.json)은 15개 너비에서 확인했습니다. 학생 탭의 높이 차이와 교수자의 선택 메뉴 잘림은 모두 0건입니다. [관리자 전환](assets/refresh59/portal/portal_admin_navigation.json), [목록 제어](assets/refresh59/portal/catalog_controls.json), [학생의 복귀 위치](assets/refresh59/portal/student_navigation_return.json)도 확인했습니다.
- [학생의 3회 제출](assets/refresh59/portal/student_attempts_next.json)에서 6점 → 10점 → 6점으로 바뀌었습니다. 마지막 점수는 6점이고 이전 최고점은 10점입니다. [명단 연결·채점 대기·공개 처리](score-refresh.md)는 변경 전 개발 소스와의 별도 비교입니다.

## 설치와 복귀

| 대상 | 확인한 내용 | 범위 |
| --- | --- | --- |
| [Apple Silicon Mac](refresh-mac-59.md) | 표준판과 Google 연동판 모두 신규 설치·복원 및 .58 → .59 → .58, 교체 중 프로세스 중단과 CSS 누락 복구 | 임시 HTTPS, 실제 Chrome과 Docker 채점. 최신 60점과 이전 최고 100점이 성적표 및 제출물과 일치 |
| [Ubuntu 24.04 ARM64](refresh-linux-59.md) | 두 판의 신규 설치, 백업 복원, 갱신·복귀, 40명씩 제출과 재제출. 누락·혼합·변조한 검사 기록 222건 거부 | 가상 장비 3대. 실제 서버와 컨테이너 채점, 학생 요청은 HTTPS 모의 클라이언트로 측정 |
| [통합판과 실습실 인수](classroom-59.md) | 통합 ZIP 6종의 구성을 대조했습니다. Mac 두 설치판 모두 기존 채점기 이미지를 재사용해 설치·백업 복원과 60 → 100 → 60점의 재제출을 확인했습니다. | [수령·좌석 기록](assets/classroom59/release.json)은 내부 모의 수업 결과입니다. 실험망의 두 좌석을 학교의 실제 공용 PC와 구분합니다. |
| [Ubuntu x86-64 서버 ZIP](assets/refresh59/delivery-checked.json) | 두 판의 파일 구성과 SHA-256, Python 배포 파일을 대조했습니다. | 물리 x86-64 서버에서 설치부터 복귀까지의 시험은 남아 있습니다. |

## 동시 제출

[시간별 대기열](assets/refresh59/index.html)에서 설치판과 제출 회차를 선택한 뒤 막대를 움직입니다. 키보드의 방향키로 시점을 바꿀 수 있습니다. Home과 End는 첫 번째와 마지막 관측 시점으로 이동합니다. 스크립트를 사용할 수 없어도 네 회차의 요약표를 볼 수 있습니다.

**최장 지연은 채점 시작 전 대기에서 발생했습니다.** 40명이 동시에 제출했고 작업자는 4개였습니다. 표준판 재제출에서 접수부터 채점 시작까지의 95백분위는 107.914초였습니다. 학생이 제출을 요청한 뒤 점수가 포함된 응답을 받기까지 최장 123.170초가 걸렸습니다.

| 두 회차 합계 | 공개까지 1분 이상 | 공개 후 점수 응답 95백분위 | 공개 후 최장 | 점수 조회 횟수 |
| --- | ---: | ---: | ---: | ---: |
| [표준판 80건](assets/refresh-linux59/capacity40/standard.json) | 40건 | 0.984초 | 3.021초 | 2,208회 |
| [Google 연동판 80건](assets/refresh-linux59/capacity40/google.json) | 19건 | 0.977초 | 3.039초 | 1,501회 |

시험은 설치판마다 한 번 수행했고 다른 가상 장비와 같은 Mac의 자원을 공유했습니다. 각 판의 속도 차이를 인증 방식의 효과로 해석할 수 없습니다. 응답 시간에 실제 학생 브라우저의 렌더링은 포함되지 않습니다. 도입 기관은 대표 과제로 수업 마감 직전을 재현한 뒤 분반별 제출 시각과 동시 채점 한도를 정하세요.

## 제작 환경에서 검사

저장소 루트에서 Python 3.12로 실행합니다. 원본은 시작 HTML과 해당 판의 11개 폴더가 있는 디렉터리입니다.

```bash
media="$(cd ../output && pwd -P)"
python3.12 -ISB scripts/check_institution_release.py --media "$media" --release 59
```

같은 소스와 이전 판의 제작 재료까지 보유한 개발 환경에서 다음을 추가로 실행합니다. 전체 재조립에는 이전 원본이 필요합니다. 내부 사본만 받은 경우 위의 첫 명령을 사용하세요.

```bash
python3.12 -ISB scripts/check_institution_release.py --media "$media" --release 59 --compare-source --rebuild
python3.12 -ISB tests/isolated/refresh_report.py --check
```

- [통합 대조](assets/refresh59/verified.json)에서 서버 설치본 6개, 갱신 ZIP 1개, 소스 입력 437개, Python 배포 파일 안의 279개 항목을 검사했습니다. 서버·갱신·수령·검토·안내문 5개 폴더를 재조립해 [원본](assets/refresh59/issued.json)과 [재조립본](assets/refresh59/reproduced.json)이 일치했습니다. [직전 판에서 바뀐 파일](assets/refresh59/source-change-review.json)도 따로 기록했습니다.
- [내부 사본 시험](assets/refresh59/internal-copy.json)은 한글과 공백이 있는 새 경로에서 2,388개 파일, 1,797,814,730바이트를 복사하고 [독립 검사](assets/refresh59/isolated-copy.json)를 진행했습니다. [누락·절단·다른 페이지 대체](assets/refresh59/negative.json)와 재료가 부족한 재조립을 각각 거부했습니다.
- [시작 화면](assets/refresh59/start/report.json)은 메뉴 3개, 13개 너비, 2개 테마에서 총 78조합과 뒤로 가기 27건을 확인했습니다. [시연 ZIP](assets/refresh59/preview/report.json)과 [저장소 시연](assets/refresh59/preview/linked.json)은 예시 화면 55개와 상단 메뉴 이동을 검사했습니다. [안내문](assets/refresh59/handbook/report.json)은 96개 화면과 24개 내보내기, 잘못된 초대 주소 30개를 확인했습니다. [운영 인계](assets/refresh59/update-ui/guide.json)와 [대기열 차트](assets/refresh59/chart/report.json)도 오프라인에서 검사했습니다.
- 배포 관련 회귀 시험에서 1,242건이 통과했습니다. 캐시가 필요한 검사 4건은 별도 환경에서 실행한 출처·후속 관리 시험 483건에 포함해 모두 통과했습니다. 마지막 메뉴·대기열 확인 104건에는 앞서 실행한 시험이 일부 포함되므로 통과 건수를 합산하지 않았습니다.
- [재현 절차](assets/refresh59/tests.txt) · [도입 안내 링크 24회 점검](assets/refresh59/entry-links.json) · [기록 지문](assets/refresh59/SHA256SUMS) · [공급자와 구성 요소 검토](../operations/server-sources-59.md)

## 외부 제공 전 남은 확인

실제 학교망의 프록시, Google OAuth·Classroom 권한, 실물 좌석 교대, 기관 과제로 재현한 최대 부하, 별도 장비 복구가 남았습니다. 서버 구성 요소 43건에 대한 검토와 통합판·IDE의 별도 권리 확인도 필요합니다. 납품용은 변경을 확정한 별도 후보를 다시 제작하고 동일 파일로 검수한 뒤 발행자가 승인하고 서명해야 합니다.
