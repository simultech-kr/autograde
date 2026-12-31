# R10.49.50 포털 설치·갱신 검증

[화면 비교 19장](portal-task-return.html) · [사용자 동선과 측정](portal-task-return.md) · [운영자 설치·수업 재개](../operations/portal-ux-release.md) · [운영자 ZIP 지문](assets/portal50/Autograde-Portal-R10.49.50-Operator.zip.sha256)

2026년 12월 27일 한국 시간에 모의 계정과 SQLite, 실제 Docker 채점기를 사용했다. **두 판 모두 신규 설치와 .49에서의 갱신, 기존 학생 자료의 복원과 재제출을 확인했다.** 기관 운영 환경에는 연결하지 않았다.

## 확인한 결과

| 조건 | 표준판 | Google 연동판 | 범위 |
| --- | --- | --- | --- |
| Ubuntu 24.04.5 LTS arm64 신규 | [115.8초](assets/portal50/ubuntu-new-standard.json) | [128.2초](assets/portal50/ubuntu-new-google.json) | 새 수업 개설, 학생 등록, 제출, 같은 경로에 새로 설치하고 백업 복원, MFA 재로그인 |
| Ubuntu 24.04.5 LTS arm64 갱신 | [141.1초](assets/portal50/ubuntu-update-standard.json) | [133.1초](assets/portal50/ubuntu-update-google.json) | 동일 판 갱신, 복원 대조, 화면 연결과 권한 확인, 재제출 |
| macOS arm64 갱신과 장애 복구 | [150.6초](assets/portal50/macos-update-standard.json) | [154.9초](assets/portal50/macos-update-google.json) | 동일 판 갱신에 프로세스 중단, Next.js CSS 누락과 복구 연습 추가 |

시간은 각 시험 프로그램이 보고한 전체 시나리오 실행 시간이다. 기동 시간, 수업 중단 시간이나 개별 채점 시간으로 해석하지 않는다. Ubuntu는 가상 네트워크 어댑터가 없는 별도 가상 머신에서 Python 3.12.3, Node.js 26.15.1, Docker 29.1.3을 사용했다. 시험 전에 준비한 의존성과 이미지가 필요하다. HTTPS 연결은 각 시험 기기 내부에 한정했다.

- **학생**은 60점과 100점 두 접수를 만든 뒤 복원 또는 갱신 후 60점으로 재제출했다. 여섯 번 모두 최신 점수가 **60**, 이전 최고점이 **100**이었다. 갱신 후에는 제출 소스 세 건과 다시 만든 백업의 접수 세 건을 대조했다.
- **교수자**는 학기 정산 CSV, 개인별 자료와 다운로드 이력, Git 콘텐츠 버전, 학생 임시본을 대조했다. 관리자와 교수자가 MFA로 접속했다. 분반 담당 계정의 계정 관리와 기관 플러그인 접근은 HTTP 403으로 거부됐다.
- **메뉴**는 갱신 뒤 같은 분반의 업무 목록, 제출 상세에서 필터를 유지하는 상위 링크, 소스에서 이력으로 돌아가는 링크와 학생 목록 복귀 코드가 제공되는지 검사했다. 브라우저에서 실제로 뒤로 이동하고 초점과 정렬을 측정한 결과는 [별도 UI 검사](portal-task-return.md)에 있다.
- **전환**에서 기존 프록시 설정과 SQLite 스키마 28을 유지했다. 오래된 계정 백업과 다른 지문을 거절했고 같은 판을 다시 적용해도 재설치하지 않았다. Mac에서는 전환 도중 프로세스 종료와 필수 CSS 누락을 따로 재현했다. Ubuntu의 `interruption_recovery`와 `missing_css_recovery`가 false인 이유는 이 두 시험을 Mac에서만 실행했기 때문이다. 전원 차단, 디스크 고장, 완료 후 버전 강등은 시험하지 않았다.

## 운영자 시작 화면

[데스크톱](assets/portal50/operator-1366.png) · [모바일](assets/portal50/operator-375.png) · [화면별 버튼 위치와 다운로드](assets/portal50/check.json)

Chrome 159에서 운영자 폴더의 파일 8개를 확인했다. 320, 375, 640, 768, 960, 961, 1101, 1366 CSS px에서 키보드 이동과 배치를 점검했다. 두 설치판, 갱신, 접속 점검 ZIP을 대조했고 외부 요청은 0건이었다.

## 같은 파일 재현

개발사 보관본 `Autograde-Portal-Source-R10.49.50`에는 별도 검토본, 입력 목록, 실습 자료, 도구와 재현용 스크립트가 있다. [재현 절차](../../scripts/portal_update/REPRODUCE-UX.md)에 따라 macOS에서 Python 3.12.7과 uv 0.10.9로 별도 작업 경로에 두 설치판을 만들었다. 갱신 도구와 시작 화면까지 다시 묶고 원본 ZIP과 바이트 단위로 대조했다. 기존 접속 점검 ZIP은 지문을 확인하고 그대로 사용했다.

| 확인 대상 | SHA-256 |
| --- | --- |
| 제작 입력 51개를 기록한 `SHA256SUMS` 파일 | `0ebf99e738975266b409792d490b6700174f73648eb881c561f99d46c09d4d8b` |
| .49 → .50 갱신 ZIP | `f6e795cee63a19c1d595705fac12c85cd6d88d383d9450210a18acaa38d3663c` |
| 운영자 ZIP | `2c5eb71ea88b62a63ad5d04d3d1acc092c3e4af8c46e207aacb3b582f1ac17f7` |

[배포 검사](../../tests/unit/test_portal_ux_release.py) 26건과 나머지 배포·복구 검사 98건이 통과했다. 실제 발행 폴더와 제작 입력이 있는 개발용 컴퓨터에서 다음과 같이 실행한다. `output`에는 이전 판과 이번 판의 자료가 모두 필요하다.

```bash
export AUTOGRADE_SOURCE_TEST_KITS="$(cd ../output && pwd -P)"
PYTHONPATH="$PWD:$PWD/src" python3.12 -B -m pytest -q \
  tests/unit/test_portal_{ux_release,ux_update,ux_guide,update,lab_release,source_bundle,classroom_release,delivery}.py \
  tests/unit/test_classroom_fast_upgrade.py
```

통합 시험은 [실제 설치·전환 절차](../../tests/isolated/check_fast_classroom_upgrade.py)의 `--portal50 --guided`와 macOS의 `--interruptions`를 사용했다. [Ubuntu 가상 머신 도구](../../tests/isolated/classroom_vm/fast_update.py)에서 새 설치에는 `portal`, 갱신에는 `portal50-upgrade`를 사용했다. 장애를 주입하는 명령을 운영 서버에서 실행하지 않는다.

## 기관에서 따로 검증할 사항

모든 보고서의 `production_approved`와 `external_google_account_tested`는 false다. 실제 Google OAuth 및 Classroom 접근, 기관망의 공용 IP와 인증서, 현장 장비·동시 접속·좌석 교대, 발행자 서명, 납품 구성요소와 재배포 조건을 별도 확인한다. .49의 부하 시험과 납품 자료는 해당 판에 한정한다.
