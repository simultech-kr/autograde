# Mac IDE 0.5.40과 Python 수업 서버 인수 시험

[수업별 IDE 창 공유 설정](../operations/classroom-polling.md) · [Mac 0.5.41과 두 서버의 검증 결과](classroom-polling.md)

2026년 12월 28일 · Apple Silicon Mac 한 대 · 기관 내부 시험용

[실습실 준비](../operations/mac-seat-0540.md) · [시작 화면](../guide/mac-seat-0540.html) · [서버 설치판 검증](installed-rubrics.md) · [실행 결과](assets/seat99/seat.json) · [증빙 지문](assets/seat99/SHA256SUMS)

**두 학생이 같은 좌석을 네 번 사용했습니다.** 공식 제출 5건 모두 IDE 점수와 학생 포털 API의 제출 번호, 이번 점수, 이전 최고점이 일치했습니다. 교수자 대시보드가 읽는 데이터에서 학생별 제출 건수와 최신 접수 번호, 점수도 대조했습니다. 이 시험에서 교수자 화면을 브라우저로 직접 조작해 점수를 비교한 것은 아닙니다.

## 제출 결과

| 좌석 사용 순서 | 제출자 | 이번 점수 | 이전 최고점 | 확인한 동작 |
| --- | --- | ---: | ---: | --- |
| 1 | A | [60](assets/seat99/score-1.png) | 없음 | 첫 제출에는 이번 점수만 표시 |
| 1 | A | [100](assets/seat99/score-2.png) | 60 | 개선한 코드로 재제출 |
| 1 | A | [60](assets/seat99/score-3.png) | 100 | 낮아진 점수가 이번 점수로 먼저 표시 |
| 2 | B | [100](assets/seat99/score-4.png) | 없음 | A의 코드, 로그인, 이전 점수 없이 시작 |
| 3 | A | 제출하지 않음 | 100 | 서버 교체 후 작업본을 읽고 그대로 종료 |
| 4 | A | [100](assets/seat99/score-5.png) | 100 | 복원을 미뤘다가 복원한 코드를 그대로 제출 |

[실제 IDE 자동 시험](../../tests/isolated/installed_mac_seat.py)은 표준판 서버 ZIP과 Mac 앱 ZIP을 읽습니다. 합성 수업에 등록한 두 계정으로 학생 포털 API에서 매번 새 수령 코드를 발급했습니다. 실행기가 연 실제 편집기 창을 시험 전용 연결로 조작했습니다. Finder에서 처음 실행할 때 나타나는 macOS 승인 절차는 현장 확인 대상입니다.

1. A가 정답에 식별용 주석을 추가하고 편집기 저장 단축키를 누르지 않은 상태에서 서버 저장을 요청했습니다. 저장을 확인한 뒤 시험용 편집기만 강제 종료했습니다. A의 공식 제출은 3건으로 유지됐습니다.
2. B는 같은 작업 경로에서 새 템플릿을 받았습니다. 두 학생의 터미널 홈을 확인하고 B의 첫 점수를 대조했습니다. 종료 후 원래 사용자 영역의 시험 표식은 그대로 남았습니다.
3. 4건의 제출이 있는 서버를 중지해 백업하고 기존 설치를 옮겼습니다. 같은 절대 경로에 새로 설치한 다음 원래 데이터와 작업 저장 이력을 비교해 복원 연습과 실제 복원을 수행했습니다.
4. A는 다시 수령해 작업 저장본을 새 폴더에 복원했습니다. 원래 템플릿과 미제출 코드가 각각 원본과 바이트 단위로 일치했습니다. 그대로 종료해도 서버 저장 이력과 재요청을 구별하는 기록이 늘지 않았습니다.
5. 다시 수령했을 때는 **현재 폴더 계속 사용**을 선택했습니다. 나중에 도구에서 새 폴더로 복원해 로컬 Python 예제를 실행하고 제출했습니다. 정상 종료 3회, 강제 종료 1회 모두 좌석 전용 경로가 비었습니다.

## 발견한 문제와 변경 사항

- **편집 중에 서버 저장을 눌러도 저장 대기로 남았습니다.** 편집기 저장으로 생긴 변경 신호와 전송 중의 새 편집을 구분했습니다. 묶음을 읽는 시점의 버전을 기록하고, 그 이후 수정이 있으면 완료로 표시하지 않습니다. 복원한 작업본도 실제 내용이 같으면 종료할 때 다시 저장하지 않습니다.
- **복원 선택 안내를 찾기 어려웠습니다.** 이전 빌드에서 다른 알림과 함께 나타나 15초 안에 복원 버튼을 찾지 못했습니다. 이전 작업본이 있으면 해당 세션의 과제별로 한 번 선택 창을 띄웁니다. 닫거나 미뤄도 초기 파일을 보존하며 나중에 도구에서 다시 복원할 수 있습니다.

[확장·Mac·정리 시험](assets/seat99/tests.json) 900건, 163건, 60건과 [전달 폴더 생성 시험](assets/seat99/pack-tests.json) 23건을 합해 **1,146건**을 통과했습니다. 같은 시험의 중간 실행은 합산하지 않았습니다. [실행기 확인](assets/seat99/launch.json)과 [내장 Node 교대 시험](assets/seat99/rotation.json)은 별도입니다. 후자는 자료 받기, 내보낸 파일 보존, 중복 실행 차단과 중단 복구를 확인했습니다.

## 시험한 설치본

| 항목 | 대조 값 |
| --- | --- |
| IDE ZIP | `cb006f10d7347d848b021ce9228995e4b4c1c88b7de676f6d190cbffda8f13e4` · 615,967,484바이트 |
| 앱 CandidateCDHashFull SHA-256 | `80b1aaecb65b99453e330068929ed0f4fd4bf51af9bc0201d0f2acde1dd45bb0` |
| 서버 표준판 ZIP | `c9c68abed79739f68b3ab9efd8af051b71f63133534402e4dff8f8bfccd6c2af` |
| 서버 | `classroom-92f31e5bd40209ec` · SQLite · 채점 작업자 2개 |
| 편집기 | Code-OSS 1.143.0 · Node 26.13.0 · 내장 확장 0.5.40 · 로컬 Python 3.12 |

[빌드](assets/seat99/build.json) · [변경 파일 지문](assets/seat99/sources.json) · [전달 폴더](assets/seat99/delivery.json) · [로컬 점검 3/3](assets/seat99/preflight.json)

전달 폴더의 ZIP을 다시 풀어 동봉한 점검 명령으로 무결성, 실행 환경, Python 입력 21과 출력 42 및 한글을 확인했습니다. [밝은 화면](assets/seat99/light.png)과 [어두운 화면](assets/seat99/dark.png)을 포함해 320~1,440픽셀에서 [시작 안내 16개 조합](assets/seat99/layout.json)을 확인했습니다. 화면 내 이동 64건을 확인했고 외부 요청은 없었습니다.

## 개발팀에서 다시 실행할 때

저장소 루트에서 일반 사용자로 실행합니다. 실제 로그인한 Apple Silicon Mac에 Python 3.12와 시험 의존성, Playwright, Git, Node.js 26.13.0, Nginx 1.31.10과 Docker 엔진을 준비합니다. [설치판 시험 준비](installed-rubrics.md#재현과-자동-정리)에 따라 표준판 오프라인 의존성과 고정된 ARM64 채점 이미지를 먼저 준비합니다. 아래 세 경로를 해당 장비의 실제 경로로 바꿉니다. 시험용 경로와 전달물을 분리합니다.

```sh
set -eu
media=/path/to/Autograde-Portal-Python-d4ee4e6a1a4d
seat=/path/to/Autograde-IDE-Mac-0.5.40-cb006f10
cache=/path/to/airgap/standard
parent=$(mktemp -d /private/tmp/agdesk.XXXXXXXX)
printf '%s\n' "$parent"
python3.12 -IB tests/isolated/check_rubric_installation.py \
  --operator standard --archive "$media/Autograde-Portal-standard.zip" \
  --sha256 c9c68abed79739f68b3ab9efd8af051b71f63133534402e4dff8f8bfccd6c2af \
  --image 'docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6' --offline "$cache" \
  --mac-extension 0.5.40 \
  --mac-ide "$seat/Autograde IDE.app.zip" \
  --mac-sha256 'cb006f10d7347d848b021ce9228995e4b4c1c88b7de676f6d190cbffda8f13e4' \
  --output "$parent/mac"
python3.12 -IB scripts/ide/package_macos_seat.py \
  --archive "$seat/Autograde IDE.app.zip" --summary "$parent/mac/summary.json" \
  --output "$parent/verified-seat"
(cd "$parent/verified-seat" && shasum -a 256 -c SHA256SUMS)
```

[시험 실행기](../../tests/isolated/check_rubric_installation.py)는 성공 기록을 다시 읽고 이번 실행의 임시 설치본을 자동 정리합니다. [전달 폴더 생성기](../../scripts/ide/package_macos_seat.py)는 지문과 시험 결과를 대조한 뒤 새 경로에 학생용 ZIP, 안내, 점검 도구와 파일 지문만 복사합니다. 별도로 만든 `verified-seat`는 전달용으로 남습니다. 실패 시 비공개 시험 경로를 보존하고 출력 경로는 새로 지정합니다. [정리 내역](assets/seat99/storage.json)

## 적용 범위

로컬 HTTPS와 시험 전용 인증서로 확인했습니다. 운영 도메인과 macOS 시스템 신뢰 설정을 바꾸지 않았습니다. 이 시험에서는 Google 선택판, 다른 물리 장비, Windows와 Ubuntu 좌석을 사용하지 않았습니다. Mac 앱은 임시 서명판입니다. 기관 배포 전에는 Developer ID 서명과 공증, 배포 승인, 실제 기관망과 별도 장비에서의 재현이 남아 있습니다.
