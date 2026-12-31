# 공용 IDE에서 두 학생이 같은 자리를 쓰는 경우

[Ubuntu 0.5.40 후속 시험](ubuntu-seat-0540.md)은 정상 교대와 강제 종료, 두 계정의 실제 수령과 미제출 코드 복원을 포함합니다.

후속 시험에서는 [Mac 0.5.40과 실제 표준판 서버 설치본](mac-seat-0540.md)을 연결했습니다. 미제출 코드를 저장하고 서버를 교체 설치한 뒤 즉시 복원과 나중에 복원하는 경우를 모두 확인했습니다. 아래는 앞선 시험의 기록입니다.

[점수 화면과 현장 점검표](assets/ide-seat/index.html) · [웹 포털 교대 시험](shared-turnover.md) · [기본 폴더와 저장 정책](../operations/shared-workspace-checkpoints.md) · [기관 배포 절차](../operations/ide-signed-releases.md)

2026년 12월 27일에 합성 수업으로 확인했습니다. **Apple Silicon Mac 내부 시험 통과, 기관 배포 전**입니다. 기존 R10.49.59 자료와 자동 업데이트 채널은 변경하지 않았습니다. 학생 데이터와 운영 서버는 사용하지 않았습니다.

## 교사가 확인할 결과

같은 Mac 계정에서 전용 IDE를 실행하고 학생 A의 실습을 종료한 뒤 학생 B로 다시 시작했습니다. 두 학생이 각자 웹에서 새 수령 코드를 발급받고 Python 과제를 수령했습니다. 통합 터미널에서 zsh를 실행하고 예제를 확인한 뒤 실제 IDE 제출 버튼을 사용했습니다. 네 번의 공식 접수번호가 모두 달랐습니다.

| 학생 | 제출 | 이번 점수 | 이전 제출 중 최고점 | 확인한 화면 |
| --- | ---: | ---: | --- | --- |
| A | 1 | 60 | 공개 기록 없음 | [첫 제출](assets/ide-seat/score-1.png) |
| A | 2 | 100 | 60 | [점수 상승](assets/ide-seat/score-2.png) |
| A | 3 | 60 | 100 | [점수 하락](assets/ide-seat/score-3.png) |
| B | 1 | 100 | 공개 기록 없음 | [자리 교대 후](assets/ide-seat/score-4.png) |

처음 만든 앱과 그 ZIP을 다른 빈 경로에 풀어 연 앱에서 [같은 결과](assets/ide-seat/desktop-results.json)를 얻었습니다. B는 새 시작 파일을 받았습니다. 이전 작업 폴더와 터미널 기록이 보이지 않았고 두 실행 모두 종료 후 관리 폴더가 비었습니다. OS 계정의 별도 파일은 유지됐습니다. 점수 이미지는 ZIP 재시험에서 학번과 접수번호를 제외하고 점수 영역만 캡처했습니다.

## 실행기에서 달라진 동작

- macOS·Linux·WSL2에서는 과제 위치를 고정하고 터미널 홈, 임시 파일, 설정과 캐시 경로를 실행별로 나눕니다. 이전 경로로 기록을 늦게 쓰는 시험은 수정 전 정상 종료와 비정상 종료 두 경우 모두 실패했고 수정 후 두 경우 모두 통과했습니다.
- Mac에서 임시 홈으로 실행할 때 OS 키체인 요청을 기다리며 실습 화면이 열리지 않는 현상을 재현했습니다. 공용 IDE는 확장 비밀 저장소에 메모리를 사용합니다. 기기 주소와 업데이트 선택은 상위 실행기가 유지합니다. 예기치 않은 키체인 창이 뜨면 비밀번호를 입력하지 말고 앱 버전·시각·설치 경로를 운영자에게 알립니다.
- Windows 네이티브에서는 개발 도구 경로를 가져올 때 필요한 변수만 선택합니다. 셸과 Python 기록은 관리 임시 폴더를 사용합니다. 관리 화면의 `next_start` 정책으로 작업 파일을 남기는 경우도 IDE 프로필과 임시 기록은 정상 종료 시 정리해야 합니다. [현장 절차](../../ide/code-oss/windows/INSTALL-NATIVE-WINDOWS.md)를 따릅니다.
- 공용 모드는 동일 OS 사용자의 임의 파일 접근을 차단하는 보안 경계가 아닙니다. 직접 내보낸 사본, 클립보드, 외부 브라우저, OS 자격 증명과 별도 프로그램의 기록은 기관 정책으로 관리해야 합니다. 다음 학생에게 파일·로그인·기록이 보이면 해당 좌석을 즉시 사용 중지합니다.

## 확인 범위

| 대상 | 이번 결과 | 별도 확인 |
| --- | --- | --- |
| [Mac 설치 ZIP](assets/ide-seat/mac_graphical.json) | 새 임시 위치에서 SHA-256과 중첩 코드 서명 검사, 실제 앱 시작, 중복 실행과 이른 종료 차단, 정상 종료 정리 | Finder에서 받은 파일의 최초 실행, 배포 서명과 공증 |
| [Mac IDE와 통합 터미널](assets/ide-seat/desktop-results.json) | 시험 전용 실행 어댑터가 패키지의 실행기와 Electron을 열고 Playwright로 화면 조작. 정상 종료 후 두 학생의 자료·점수 분리 | 학내 사용자 계정, 보안 에이전트, 실제 IDE 아이콘으로 같은 동작 반복 |
| [Mac 중단·복원](assets/ide-seat/seat-rotation.json) | 패키지에 포함된 Node로 학생 2명, 수령 4회, 각 2개 저장 버전의 최신본 복원, 강제 종료와 실행기 중단 복구, 내보낸 사본 유지 | 화면 자동화와 구별해 기록. 실제 정전과 복구 시간 측정 |
| [교수자 관리 확장](assets/ide-seat/policy.json) | 앱 시험용 복제본에서 학생 설치 명령, 비공개 명령 직접 호출, 잘못된 해시, CLI 설치 차단. 내장 경로의 시험 VSIX 설치와 임시 파일 정리 성공 | 실제 승인 목록과 기관별 인터넷 정책 |
| [Ubuntu 24.04.5](assets/ide-seat/ubuntu.json) | 네트워크를 끈 amd64 Docker와 Xvfb에서 비루트로 두 좌석의 X11 창·Bash·기록 분리와 종료 정리를 2회 반복 확인 | 이전 0.5.34 런타임에 0.5.38 확장과 실행기를 넣은 시험 조합. 실제 신규 빌드, 실물 장비와 Wayland 확인 |
| Windows 네이티브·WSL2 | Windows 실행기 교차 컴파일, 설정과 복구 분기 검사 | 실제 Windows 장비, PowerShell 기록, MSVC 설치 유무, WSLg, Windows 재부팅 |

기본 Docker 정책에서는 사용자 네임스페이스를 쓸 수 없어 Ubuntu 시험이 중단되었습니다. 지정된 일회용 시험 컨테이너에서만 검토한 프로필을 사용했습니다. 기관 호스트의 샌드박스 설정은 변경하지 않았습니다. Ubuntu 설치기에서 고정한 진단 파일 해시도 맞췄습니다. 설치와 수업 준비 검사 48건은 macOS와 Linux 컨테이너에서 각각 실행 가능한 항목을 합쳐 모두 통과했습니다.

## 개발자 재현

Apple Silicon Mac의 로그인된 데스크톱에서 진행합니다. Python 3.12 프로젝트 의존성, pytest, Playwright, Node 26.13.0, 로컬에 미리 준비한 Docker 채점 이미지가 필요합니다. 빈 시험 계정을 사용하고 실제 학생 파일이 있는 좌석과 분리합니다. 실행 중 IDE 창은 자동으로 열리고 닫힙니다.

[설치 파일 대조표](assets/ide-seat/mac-archive.json)에서 ZIP과 실행기 5개, 확장 JavaScript 78개의 해시를 확인합니다. 이 시험의 Code-OSS는 1.143.0, 내장 확장은 0.5.38입니다. 기존 설치본과 버전 번호가 같으므로 아래 고정값으로 구분합니다. 다른 빌드에는 해당 빌드를 검토한 담당자가 제공한 값을 사용하세요.

```sh
set -eu
archive="$HOME/Downloads/Autograde IDE.app.zip"
pin=7216f021938cf31a6a7bbfbb6f927d7bdf7d4a33d969be06f73b2d4fcbb2d668
image=docker.io/library/autograde-python-grading@sha256:0f71d81761af1aaa286638db3a820cbd77eadbae958afc0cb9842346fce9a41c
test "$(shasum -a 256 "$archive" | cut -d ' ' -f1)" = "$pin"
work="$(mktemp -d /private/tmp/autograde-review.XXXXXXXX)"
python3.12 -B scripts/ide/check-python-mac-trial.py \
  --archive "$archive" --sha256 "$pin" --image "$image" --output "$work/rotation"
ditto -x -k "$archive" "$work/unpacked"
app="$work/unpacked/Autograde IDE.app"
codesign --verify --deep --strict "$app"
python3.12 -B -m pytest -q -s tests/isolated/test_mac_seat_turnover.py \
  --mac-ide-app "$app" --mac-ide-gui --isolated-grading-image "$image" \
  --basetemp "$work/desktop"
node ide/code-oss/check-extension-policy.mjs "$app"
```

실행 후 `$work` 아래 시험 자료와 확장 점검기가 출력한 전용 복제 경로만 확인해 정리합니다. 공유할 때는 원본 로그나 전체 스크린샷을 제외하고 검토한 점수 영역과 익명 결과만 사용합니다. 개발 서명 시험에서 `deployment_ready=false`는 정상입니다. 서명이나 기관 정책이 실행을 막을 때 보호 설정을 해제하지 마세요.

```sh
node --test ide/code-oss/*.test.mjs
node --test scripts/ide/*.test.mjs
python3.12 -B -m pytest -q tests/unit/test_python_mac_trial.py
```

이번 Mac에서 순서대로 463건 통과·1건 플랫폼 제외, 300건 통과·19건 플랫폼 제외, 25건 통과입니다. Ubuntu의 재현 명령과 시험 전용 프로필 조건은 [컨테이너 실행기](../../scripts/ide/check-linux-workbench-container.py) 상단을 따르고 `--rotation`을 추가합니다.
