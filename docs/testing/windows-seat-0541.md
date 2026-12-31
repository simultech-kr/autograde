# Windows 실습실 평가판 0.5.41 검증

[설치와 기관 설정](../operations/windows-seat-0541.md) · [담당자 안내 화면](../guide/windows-seat-0541.html) · [기록의 체크섬](assets/seat104/SHA256SUMS)

**내부 평가용입니다.** Windows x64의 WSL2와 WSLg를 대상으로 만든 묶음입니다. 시험은 Apple Silicon Mac의 설치형 서버와 격리된 Ubuntu 24.04.5 x86-64 X11 환경에서 진행했습니다. Windows 실물 좌석과 WSLg에서 인수한 기록은 아직 없습니다. 네이티브 Windows IDE 본체는 포함하지 않았습니다.

## 보관한 ZIP과 결과만 대조

기존 전달 ZIP이 있으면 다시 만들 필요가 없습니다. 저장소 루트에서 ZIP의 위치를 지정합니다. 이 명령은 Python 표준 라이브러리로 전달 파일, 두 서버의 시험 결과와 화면 10장을 읽어 대조합니다. Docker·브라우저·임시 서버·추가 설치 공간이 필요하지 않습니다. 현재 운영 서버에 요청을 보내지 않습니다.

```sh
set -eu
archive=/path/to/Autograde-Windows-Lab-0.5.41-7eb5a8e7.zip
evidence=docs/testing/assets/seat104
(cd "$evidence" && shasum -a 256 -c SHA256SUMS)
python3.12 -IB scripts/ide/verify_windows_portal.py --archive "$archive" \
  --current "$evidence/current" --legacy "$evidence/legacy"
```

- ZIP SHA-256은 `6052783eb1dc375352689d6a39c48266ab5f7a64a53fe2f7e77ab2c49b260cbd`입니다. [검사기](../../scripts/ide/verify_windows_portal.py)가 기대하는 값과 [결과](assets/seat104/portal.json)를 함께 확인합니다. `passed`가 참이어도 `production_approved`, `windows_tested`와 `wslg_tested`는 거짓입니다.
- 서버를 바꿔 끼우거나 이전 버전의 설치본, 변경된 점수 화면, 정리를 마치지 못한 기록을 섞으면 대조에 실패합니다. 같은 기기로 재시험해도 창 크기나 실행 속도에 따라 화면 지문과 조회 횟수는 달라질 수 있습니다. 각 회차의 지문과 그 회차의 점수·조회 기록을 대조합니다.

## 학생과 교수자에게 보인 결과

[새 표준판](assets/seat104/current/summary.json)과 [이전 표준판](assets/seat104/legacy/summary.json)에서 같은 ZIP을 사용했습니다. 모의 학생이 웹에서 받은 코드를 IDE에 입력하고, 과제를 새로 받고, 내장 Python으로 실행하고, 서버에 제출했습니다. 두 서버에서 각각 접수 번호 5개를 구분하고 IDE의 결과, 학생 포털 API와 교수자 대시보드의 최신 제출 기록을 비교했습니다.

| 순서 | 학생의 작업 | 이번 점수 | 이전 최고 | 화면 |
| --- | --- | ---: | ---: | --- |
| 1 | A가 일부 구현을 제출 | 60 | 없음 | [첫 제출](assets/seat104/current/score-1.png) |
| 2 | A가 수정 후 재제출 | 100 | 60 | [수정](assets/seat104/current/score-2.png) |
| 3 | A가 다시 부분 구현을 제출 | 60 | 100 | [최신과 최고 구분](assets/seat104/current/score-3.png) |
| 4 | 편집기 강제 종료 후 B가 새로 수령 | 100 | 없음 | [학생 교대](assets/seat104/current/score-4.png) |
| 5 | 새 서버 설치와 백업 복원 후 A가 마지막 작업본을 새 폴더로 복원해 제출 | 100 | 100 | [저장본 복원](assets/seat104/current/score-5.png) |

A는 세 번째 제출 뒤 다른 작업을 편집기에서 저장하지 않은 상태로 서버에 저장했습니다. 복원할 때는 그 작업본의 버전과 파일 내용을 확인했습니다. 세 번의 IDE 종료 후 모두 작업 공간이 비었습니다. [독립 실행 시험](assets/seat104/delivery.json)에서도 정상·강제 종료, 터미널 사용, 동시 실행 거부, 늦은 기록 쓰기 거부, 실습 공간 밖 파일의 보존을 확인했습니다.

## 창 공유와 실제 장비 확인 범위

실제 [실행기](../../ide/code-oss/wsl-launcher.mjs)가 일반 Ubuntu 커널에서 `wsl_missing`을 반환하는 것을 확인했습니다. [시험 프로그램](../../tests/isolated/linux_desktop.cjs)은 임시 X11 디스플레이 정보를 실행기 호출에만 넘깁니다. 설치본의 커널 검사, 사용자 네임스페이스 샌드박스, 학생 인증과 서버 저장 코드를 바꾸지 않습니다.

[창 공유 지원 조건](../../ide/code-oss/extension-install-policy.mjs)에 따라 일반 Linux 커널에서 WSL2 실행기를 시험하면 공유 기능을 사용할 수 없습니다. 첫 호환성 시험은 이 환경에서 이전 서버의 창 공유 조회를 기다려 시간 초과됐습니다. Git 저장본에 미제출 코드가 남은 것을 확인하고 시험을 고쳤습니다. 창 공유 메뉴가 없고 두 서버 모두 창 공유 조회가 0건이어야 합니다. 교수자 요청은 첫 연결부터 17초가 지난 뒤에도 성공해야 하며, B의 연결과 A의 복원 전후에도 각각 확인합니다.

이 결과만으로 실제 창 전송과 동의를 확인할 수 없습니다. [Ubuntu Desktop의 비교 시험](ubuntu-seat-0541.md#수업별-창-공유-설정)은 공유 가능한 실행기에서 이전 서버의 비활성 응답을 작업 범위별 한 번씩 확인합니다. Windows 현장에서는 PowerShell 5.1과 .NET Framework, 바로가기·경로 인수, 파일 권한, WSL2 네트워크와 인증서, WSLg 화면·동의·중단, [좌석 교대](windows-turnover-94.md)를 각각 점검하세요.

이번 시험에서 새 서버의 교수자 요청 조회는 12건, 이전 서버에서는 11건이 성공했습니다. 첫 연결에서 각각 25.258초와 25.152초 동안 조회가 이어졌습니다. 실제 교내 LAN에서의 접속이나 학생 화면 전송은 진행하지 않았습니다.

같은 시험 프로그램으로 [Ubuntu Desktop 전용 0.5.41](assets/seat104/ubuntu.json)도 다시 확인했습니다. 학생 두 명, 제출 5건, 세 번의 종료와 서버 교체 후 저장본 복원까지 통과했습니다.

## 설치와 운영 점검

| 검증한 동작 | 기록 |
| --- | --- |
| 기존 Ubuntu 평가판에서 69,034개 항목과 고지 파일 1,232개를 대조했습니다. 내장 Python 3.12.12의 표준 입력·상대 모듈·한글·다음 실행 초기화를 확인했습니다. | [기본 구성](assets/seat104/package.json) · [합성 기관 설정](assets/seat104/school.json) |
| 두 실행기 각각에 다섯 종류의 설치본을 대조했습니다. 설치와 시작 단계마다 올바른 조합 2건을 허용하고 기관·버전 등이 다른 8건을 거부했습니다. Roslyn으로 컴파일했고 macOS PowerShell 7.7.1과 Linux Mono를 사용했습니다. | [실행기 대조](assets/seat104/launcher.json) |
| 설치 안내의 밝은·어두운 테마에서 320~1,440픽셀의 16개 배치와 링크 112건, A4 인쇄 4쪽을 확인했습니다. | [검사](assets/seat104/guide.json) · [넓은 화면](assets/seat104/light.png) · [좁은 화면](assets/seat104/dark.png) |
| 합성 Windows 6석과 WSL2 120석으로 점검표 수집을 확인했습니다. 별도 6석 회차에서 통과 3석, 문제 2석, 누락 1석을 구분해 배정을 보류했습니다. 잘못된 파일 15개와 구버전 조합 3개를 거절했습니다. | [점검표 검사](assets/seat104/field.json) · [넓은 화면](assets/seat104/results-1366.png) · [좁은 화면](assets/seat104/results-375.png) |
| Python 330건, Node.js 439건 통과. Mac에서 Windows PowerShell 전용 2건은 건너뛰었습니다. | [자동 시험 목록](assets/seat104/tests.json) |

격리 이미지의 오프라인 점검에서 `/etc/ssl/certs`를 열 수 없다는 경고가 나왔습니다. HTTPS 통합 시험은 해당 실행 전용 인증서를 쓰고 외부 네트워크를 열지 않습니다. 현장에서는 실제 기관 주소와 WSL2 인증서 저장소를 반드시 확인합니다. 시작 화면의 **좌석 점검**에서 포털과 채점 API를 각각 확인할 수 있습니다.

## 두 서버에서 좌석 교대 재시험

저장소 루트에서 일반 계정으로 실행합니다. [표준판과 오프라인 의존성 준비](installed-rubrics.md#재현과-자동-정리)와 [Ubuntu X11 시험 환경](ubuntu-seat-0541.md#최종-zip으로-재시험)을 먼저 갖추세요. 경로는 보유한 자료에 맞춰 바꿉니다. 아래 명령은 임시 서버를 차례대로 설치합니다. 첫 시험이 실패하면 두 번째 시험을 시작하지 않습니다.

```sh
set -eu
umask 077
archive=/path/to/Autograde-Windows-Lab-0.5.41-7eb5a8e7.zip
media=/path/to/Autograde-Portal-Python-3ef20a9bd729
old=/path/to/Autograde-Portal-Python-d4ee4e6a1a4d
cache=/path/to/airgap/standard
profile=/path/to/x11-qa.json
font=/path/to/NotoSansCJKkr-Regular.otf
guest=sha256:1e131a4aeec7cf326ef23cae17e3d2a8e05df6cd440e1bea807fca3c92a506b9
image='docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6'
parent=$(mktemp -d /private/tmp/agwsl.XXXXXXXX)
printf '%s\n' "$parent"
check_wsl_portal() {
  python3.12 -IB tests/isolated/check_rubric_installation.py \
    --operator standard --archive "$1/Autograde-Portal-standard.zip" --sha256 "$2" \
    --offline "$cache" --image "$image" --ubuntu-image "$guest" \
    --wsl-zip "$archive" --linux-sha256 6052783eb1dc375352689d6a39c48266ab5f7a64a53fe2f7e77ab2c49b260cbd \
    --linux-extension 0.5.41 --linux-polling "$3" --qa-namespace-profile "$profile" \
    --linux-test-font "$font" --output "$parent/$3"
}
check_wsl_portal "$media" 081778b0ff230fe40bc63cee947bb6fdc1bd84d4f6a083efb1188d2f18c09e3f disabled
check_wsl_portal "$old" c9c68abed79739f68b3ab9efd8af051b71f63133534402e4dff8f8bfccd6c2af legacy
python3.12 -IB scripts/ide/verify_windows_portal.py --archive "$archive" \
  --current "$parent/disabled" --legacy "$parent/legacy"
```

## 제작과 자동 정리

평가판을 새로 만들 때만 사용합니다. [Ubuntu 0.5.41 전달 ZIP](ubuntu-seat-0541.md), Node.js 26.13.0, Python 3.12와 위의 X11 이미지·시험 전용 프로필이 필요합니다. [제작 도구](../../scripts/ide/prepare_windows_seat.py)는 기존 폴더에 덮어쓰지 않습니다.

```sh
set -eu
umask 077
profile=/path/to/x11-qa.json
ubuntu=/path/to/Autograde-Ubuntu-0.5.41-663f9fe8.zip
guest=sha256:1e131a4aeec7cf326ef23cae17e3d2a8e05df6cd440e1bea807fca3c92a506b9
parent=$(mktemp -d /private/tmp/wsleval.XXXXXXXX)
python3.12 -IB scripts/ide/prepare_windows_seat.py \
  --ubuntu-zip "$ubuntu" --ubuntu-image "$guest" \
  --qa-namespace-profile "$profile" --output "$parent/run"
(cd "$parent/run/delivery" && shasum -a 256 -c SHA256SUMS)
```

[재제작 결과](assets/seat104/workflow.json)에서 첫 묶음과 최종 ZIP 지문이 같았습니다. 제작 도구는 원본과 완성본을 다시 확인한 후 자체 임시 패키지만 정리합니다. 설치형 시험도 성공한 회차의 임시 서버를 정리하고 점수 화면과 요약을 보존합니다. 중단된 시험은 진단할 수 있게 남깁니다. [용량 기록](assets/seat104/storage.json)은 실제로 정리한 파일의 논리 크기 합계입니다. 사용 중인 파일과 미측정 컨테이너 저장소는 합산하지 않았습니다.
