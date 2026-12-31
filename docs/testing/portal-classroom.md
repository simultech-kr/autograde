# R10.49.48 기관 포털 시험 기록

[추가 시험 기록](portal-lab.md)에서 Ubuntu 모의 수업과 x86-64 복원, 동일 IP 40명 가입·로그인과 제출, 서버 중단 복구 결과를 확인할 수 있습니다.

**판정 · 모의 수업 평가 가능, 판매·실수업 전환 보류.** 2026년 12월 27일 한국시간 기준으로 두 설치판을 각각 시험했다. 모든 계정과 과제는 합성 데이터다. 운영 서버·학교 DNS·학생 계정은 변경하지 않았다.

[전산 담당자 안내](../operations/portal-classroom.md) · [과제 관리 화면 비교](portal-navigation.html#catalog) · [시작 화면](assets/portal-classroom/operator-1366.png) · [전달 파일 지문](assets/portal-classroom/operator-sha256.txt)

## 사용자에게 달라진 점

| 동작 | 확인한 결과 |
| --- | --- |
| 수업 메뉴에서 과제와 결과, 실습 교실을 오간다 | 상단은 포털·계정·분반 전환, 왼쪽은 수업 업무에 쓴다. 같은 권한과 설정에서 순서를 고정했다. 1100px 이하는 수업 메뉴를 상단 아래에 접고, 학생은 같은 자리에 실습 과제·학습 자료·내 점수를 둔다. [9개 화면과 8개 너비](assets/portal-classroom/navigation.json) |
| 검색 후 과제를 여러 개 선택한다 | 제목과 선택 상자의 기준선 차이, 전체 선택 위치 변화, 가로 넘침이 모두 0px였다. 누를 수 있는 영역은 44×44px 이상이다. 375px 화면에서는 첫 과제 제목이 위에서 603px 지점에 보였다. [측정값](assets/portal-classroom/geometry.json) · [모바일](assets/portal-classroom/catalog-375.png) |
| 같은 이름의 과제를 구분하고 검토를 취소한다 | 마감과 상태를 확인하고 필요할 때만 구분값을 표시한다. 검색·필터, 검토·취소, 상세에서 목록 복귀를 자바스크립트 사용 여부에 따라 각각 시험했다. 실제 일괄 변경은 이 브라우저 점검에서 차단했다. [선택 후 화면](assets/portal-classroom/selected-1366.png) |
| 재제출 결과를 확인한다 | 점수와 문항별 분석이 같은 공개 기준을 사용한다. 최신 접수의 채점 기록이 불완전하거나 공개 시점·제출 근거가 맞지 않으면 더 오래된 회차로 대체하지 않는다. [학생 결과](assets/portal-classroom/score-100.png) · [교수자 비교](assets/portal-classroom/comparison.png) |
| 수업 직전 접속 문제를 찾는다 | 표준판에서 첫 백업 전 경고를 확인했다. 상태 주소 4개가 모두 200이어도 교수자 `/app`만 404이면 포털 카드에 오류가 나타났다. 키보드로 조치 안내에 이동하고 경로를 복구한 뒤 7개 카드 모두 정상, 격리 채점은 100점과 0점을 확인했다. [장애 화면](assets/portal-classroom/app-404-mobile.png) · [복구](assets/portal-classroom/ready.png) · [설치판 기록](assets/portal-classroom/installed.json) |

## 실제로 실행한 범위

| 환경과 시나리오 | 표준판 | Google 연동판 |
| --- | --- | --- |
| macOS ARM64, HTTPS·Chrome·Next.js·Docker로 교수자 등록과 공개, 학생 수령 및 제출, 60→100점, 이전 최고 60점, 오답 힌트 2개, 교수자 비교 +40점, 미제출자 2명 CSV 빈칸 | [통과](assets/portal-classroom/lesson-standard.json) | [통과](assets/portal-classroom/lesson-google.json) |
| macOS ARM64, .47에서 같은 판 .48로 갱신, 저장 위치 전환 중 프로세스 종료 및 CSS 누락을 각각 주입하고 복구 | [통과](assets/portal-classroom/mac-update-standard.json) | [통과](assets/portal-classroom/mac-update-google.json) |
| Ubuntu 24.04.5 ARM64 가상머신, 새 설치·MFA·강좌 개설·채점·백업·복원, 복원 후 재제출 60점과 이전 최고 100점 | [통과](assets/portal-classroom/ubuntu-install-standard.json) | [통과](assets/portal-classroom/ubuntu-install-google.json) |
| 별도 Ubuntu 가상머신, .47에서 .48로 갱신하고 재기동, 60→100→60점과 제출 원본 3개 검증 | [통과](assets/portal-classroom/ubuntu-update-standard.json) | [통과](assets/portal-classroom/ubuntu-update-google.json) |

- 갱신 시 두 환경 모두 SQLite 스키마 28을 유지했다. 교수자 권한, 임시 답안, 학생별 PDF와 수령 이력, Git 자료 버전, 학기 CSV를 대조했다. 잘못된 검증값과 오래된 계정 백업은 거부했다. Ubuntu에서는 전환 중 강제 종료와 CSS 누락 시험을 반복하지 않았다.
- [시작 화면](assets/portal-classroom/landing.json)은 로컬 파일에서 외부 요청 없이 키보드 이동, 4개 너비, 갱신·점검 ZIP 저장과 검증 목록 열기를 확인했다. [설치 준비 시험](assets/portal-classroom/zip-check.json)은 두 판의 내려받기와 기존 폴더 보호, 3개 운영체제별 계획을 확인했다. Windows WSL2는 계획 생성까지만 수행했다.
- [갱신 안내](assets/portal-classroom/update-guide.json)와 [교수자 인계 확인서](assets/portal-classroom/handoff.json)는 두 판의 모의 기록을 사용했다. 오프라인 안내와 인쇄 시험은 서버를 기동한 위 표의 시험과 구분한다.
- [관련 Python 시험](assets/portal-classroom/tests.json) 113개 파일에서 총 **2,263건**이 7개 그룹에서 통과했다. 모의 수업 ZIP과 발행한 두 버전의 자료를 제공했다. 저장소 전체나 실제 기관 부하를 시험한 숫자는 아니다.

## 재현 중 확인한 제약

1. Mac 첫 갱신 연습에서 잘못된 백업을 거부하는 단계에 시험용 원본 목록 파일을 찾지 못해 전환 전에 멈췄다. 원인은 확인되지 않았다. 전용 임시 폴더에서 두 판을 다시 시험해 통과했다. 실제 운영 중 같은 오류가 발생하면 접수를 닫고 원본과 백업을 먼저 확인한다.
2. 별도의 예전 형식 채점 파일 시험 두 건은 macOS의 `Documents` 아래에 임시 자료를 놓자 상위 디렉터리를 열 때 `EPERM`으로 중단됐다. 경로 검증을 유지한 채 보호 폴더 밖의 전용 임시 디렉터리에서 전체 관련 시험을 다시 수행했다. 서비스 계정에서 접근할 수 있는 설치 경로를 사용한다.
3. 초기 검증에서 시계가 서로 달랐던 모의 성적 자료와 다른 양식의 입력까지 전송하던 학기 시험을 고쳤다. 실제 공개 기준을 따르도록 문항 분석 쿼리도 보완했다. 최종 배포 파일과 모든 수치는 수정 후의 결과다.

## 발행물 재현

전달용 `Autograde-Portal-R10.49.48-Operator.zip`의 SHA-256은 `fd97d4e7f2dd617889585a7089e9a28f49c371173a8f731c33804ce22adcf869`이다. 압축을 푼 한 폴더에 [검증 목록](assets/portal-classroom/operator-sha256.txt)의 파일 7개와 목록 자체가 있다. 아래 절차는 이 8개 파일을 재현한다.

[설치 지문](assets/portal-classroom/release.json)과 [내부 보관본 기록](assets/portal-classroom/bundle.json)을 대조한다. `portal.bundle`은 설치 입력 428개와 제작 입력 17개를 별도 Git 이력 한 건으로 묶은 파일이다. 원격 저장소의 커밋과 관계가 없다. 독립된 두 폴더에서 만든 표준판·Google 연동판 설치 ZIP, 설치 안내와 발행 기록이 바이트 단위로 일치했다. 이전 .46 → .47 갱신 ZIP도 그대로 재현했다.

개발사 내부 보관 폴더 `SOURCE`의 `README.md`에 따라 새 폴더에 설치 ZIP을 복원한다. 다음은 개발 저장소 루트에서 실행한다. `INSTALL`은 두 ZIP과 START.html, release.json이 있는 복원 폴더다. `CHECK`는 별도로 검증한 실습실 점검 ZIP이다. `WORK`는 새로 준비한 빈 디렉터리다. 모두 절대 경로로 지정한다.

```bash
set -eu
umask 077
python3.12 -ISB scripts/portal_source_bundle.py --inspect > "$WORK/inputs.json"
cmp "$WORK/inputs.json" "$SOURCE/inventory.json"
python3.12 -ISB scripts/build_portal_update.py --target R10.49.48 \
  --portal "$INSTALL" --output "$WORK/Autograde-Portal-Update-R10.49.48.zip"
python3.12 -ISB scripts/assemble_portal_delivery.py --install "$INSTALL" \
  --update "$WORK/Autograde-Portal-Update-R10.49.48.zip" --check "$CHECK" \
  --output "$WORK/Autograde-Portal-R10.49.48"
python3.12 -B tests/isolated/check_portal_handoff.py \
  --delivery "$WORK/Autograde-Portal-R10.49.48" --output "$WORK/screens"
```

마지막 명령에는 Playwright와 Chrome이 필요하다. 두 문서의 명령을 차례로 실행해 전달 폴더의 8개 파일과 내용이 일치하는지 확인했다. 운영자 폴더에 소스 번들, 모의 시험 기록, 계정 자료를 추가하지 않는다. 검증 목록은 발행자 서명이 아니다.

## 기관 인수 전 확인할 항목

- 학교의 실제 Ubuntu x86-64 서버와 Windows 실습실 좌석에서 로그인·동시 제출·종료·다음 사용자 교대와 자료 정리를 확인한다. 실제 학내망의 DNS·인증서·프록시·외부 접속도 각 좌석에서 확인한다.
- Google 연동판은 의존성과 설정을 확인했다. 실제 기관 시험 계정으로 로그인 동의, 학번 매칭, Classroom 연결과 권한 취소를 확인한다.
- 교수자가 단독으로 모의 수업을 진행하고 전산 담당자가 별도 장비에서 복원한다. 기관별 보존·파기 정책, 배포 서명, 지원 조건과 인수 책임자의 승인을 기록한다. [출시 점검표](../operations/commercial-readiness.md)와 [제품화 로드맵](../operations/product-roadmap.md)을 참고한다.
