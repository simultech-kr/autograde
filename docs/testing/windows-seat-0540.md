# Windows 실습실 시험판 검증

이 문서는 0.5.40 시험 기록입니다. [0.5.41 전달본과 두 서버의 확인 절차](windows-seat-0541.md)를 별도로 제공합니다.

[실습실 설치 담당자 안내](../operations/windows-seat-0540.md) · [시작 화면](../guide/windows-seat-0540.html) · [현장 교대 절차](windows-turnover-94.md)

**기관 내부 평가용입니다.** 이 ZIP에는 Windows에서 WSL2로 실행할 편집기와 내장 Python, 바로가기 설치기, 실습실 점검 도구가 들어 있습니다. Windows 네이티브 편집기와 배포용 서명은 포함하지 않았습니다.

## 설치 전 확인할 결과

| 점검 | 결과 | 기록 |
| --- | --- | --- |
| 설치 파일 | Ubuntu 0.5.40의 편집기·런타임 등 69,034개 항목과 고지 파일 1,232개를 대조했습니다. WSL2용 실행기와 소프트웨어 목록을 갱신했습니다. | [패키지](assets/seat101/package.json) · [전달 ZIP](assets/seat101/delivery.json) |
| 기관 주소와 내장 Python | 기본 주소와 합성 기관 설정을 따로 제작했습니다. 두 경우 모두 Python 3.12.12에서 한글, 표준 입력, 옆 파일 가져오기, 예제 실행, 새 실행 상태 확인을 통과했습니다. 일반 Linux에서 WSL 환경 검사는 `wsl_missing`으로 중단됐습니다. | [합성 기관](assets/seat101/school.json) |
| Windows 바로가기와 Linux 설치본 | 기본·기관용 두 실행기에 각각 5가지 설치본을 대조했습니다. 설치 시점과 시작 시점마다 올바른 조합 2건을 허용하고 다른 기관·이전 버전 등 8건을 거부했습니다. | [C#과 Node.js 대조](assets/seat101/launcher.json) |
| 두 학생의 교대 | 실제 편집기와 Bash를 열었습니다. 정상 종료와 첫 편집기 강제 종료 후 각각 두 사람의 임시 작업 공간이 정리됐고 외부 파일은 남았습니다. 중복 실행, 이전 연결과 뒤늦게 도착한 이전 기록 쓰기를 차단했습니다. | [ZIP에서 꺼낸 파일로 재시험](assets/seat101/replay.json) · [Ubuntu 전용 회귀시험](assets/seat101/ubuntu.json) |
| 시작 안내와 결과 화면 | 320~1,440픽셀에서 시작 안내의 두 테마 16개 배치와 링크 112건, 키보드와 인쇄를 확인했습니다. 점검 결과 화면은 합성 Windows 6석과 WSL2 120석을 구분했고 잘못된 입력 15건을 거절했습니다. 외부 요청은 0건입니다. | [안내](assets/seat101/guide.json) · [결과](assets/seat101/field.json) · [이전 형식](assets/seat101/legacy.json) |

[밝은 시작 화면](assets/seat101/light.png) · [어두운 시작 화면](assets/seat101/dark.png) · [넓은 결과 화면](assets/seat101/results-1366.png) · [좁은 결과 화면](assets/seat101/results-375.png)

## 확인 범위와 남은 시험

- Mac에서 Docker의 Ubuntu 24.04.5 x86-64와 X11을 사용했습니다. WSL 전용 실행 코드에 시험용 디스플레이 정보를 주입했습니다. 실제 Windows의 WSLg, NTFS 권한, 바로가기 설치, 장비 재부팅은 검증하지 않았습니다. 학생 전환은 내장 확장의 인증 이후 로컬 연결을 사용했습니다. 격리 이미지에는 시스템 인증서 디렉터리가 없었고 외부 연결도 껐습니다. 운영 포털 로그인과 채점 서버 통신은 이 결과로 판단할 수 없습니다.
- 최종 ZIP을 풀어 재시험하는 중 Bash 명령의 결과 대기가 한 번 만료됐습니다. 입력과 Enter 사이에 다른 창으로 포커스가 이동할 수 있어 한 번의 화면 처리에서 유일한 터미널로 명령을 전달하도록 바꿨습니다. 원인을 확정하지는 못했습니다. 실제 셸의 PID, 작업 경로, 임시 폴더, 이전 환경변수 유입 여부와 프로세스 종료를 그대로 검사했습니다. ZIP에서 꺼낸 편집기와 새로 제작한 편집기에서 정상·강제 종료를 모두 재확인했습니다.
- [회귀시험](assets/seat101/tests.json)에서 Python 112개, Node.js 439개가 통과했습니다. Windows PowerShell 전용 2개는 실행하지 못했습니다. [Mac PowerShell 7.7.1의 빠른 빌드 인자 전달 시험](assets/seat101/wrapper.json)은 공백이 든 경로와 하위 프로세스의 종료값 17을 확인했습니다. C#은 Mac의 Roslyn과 Linux의 Mono로 확인했습니다.
- 현장에서는 Windows PowerShell 5.1에서 바로가기를 설치하고 [교대 시험](windows-turnover-94.md#한-좌석에서-수행할-순서)을 합성 학생으로 반복하세요. 강제 종료 전의 서버 저장본이 같은 학생에게 돌아오는지, 다른 학생에게 남지 않는지, 재제출 후 최신 점수와 이전 최고점이 맞는지 확인합니다. 실패한 좌석은 배정하지 않습니다.

## 재현과 자동 정리

아래 제작 절차는 시험 당시의 **0.5.40 소스와 점검 도구**를 기준으로 합니다. 현재 0.5.41용 소스와 섞으면 입력 대조가 실패할 수 있습니다. 이미 만든 0.5.40을 설치할 때는 보관한 전달 ZIP과 이 문서의 지문을 사용하세요. [Mac 0.5.41 변경 사항](classroom-polling.md)은 이 전달본에 포함되지 않습니다.

[Ubuntu 검증 환경](ubuntu-seat-0540.md#개발팀-재현-절차)과 동일한 Docker 이미지, 검토한 사용자 네임스페이스 시험용 프로필, 기존 Ubuntu 전달 ZIP, Node.js 26.13.0과 Python 3.12가 필요합니다. 아래의 파일 경로는 보유한 원본 위치로 바꾸세요. 원본 ZIP이 들어 있는 폴더 밖에서 새 출력 디렉터리를 사용합니다.

```sh
set -eu
umask 077
image=sha256:1e131a4aeec7cf326ef23cae17e3d2a8e05df6cd440e1bea807fca3c92a506b9
profile=/path/to/x11-qa.json
ubuntu=/path/to/Autograde-Ubuntu-0.5.40-faa37c8a.zip
parent=$(mktemp -d /private/tmp/wsl.XXXXXXXX)
python3.12 -IB scripts/ide/prepare_windows_seat.py \
  --ubuntu-zip "$ubuntu" --ubuntu-image "$image" \
  --qa-namespace-profile "$profile" --output "$parent/run"
(cd "$parent/run/delivery" && shasum -a 256 -c SHA256SUMS)
```

전달할 파일은 `delivery` 안에 있습니다. [최종 점검](assets/seat101/workflow.json)을 기록한 뒤 이번 실행의 임시 패키지만 지웁니다. 기존 설치본을 입력받아 지우는 옵션은 없습니다. 오류나 중단 후에는 새 경로를 사용하고 이전 작업 폴더와 로그는 원인을 확인할 때까지 보존합니다. 생성 중 파일 추가나 변경이 발견돼도 정리를 중단합니다. [정리량 기록](assets/seat101/storage.json)은 여러 시험에 걸친 누적 파일 길이입니다.

기본 시험판의 ZIP은 `Autograde-Windows-Lab-0.5.40-6f05e833.zip`이며 SHA-256은 `d103c9251d7211d3ddab2fe598f668bf1637d48468a6ae69c47f13c34efc98ca`입니다. [검증 자료의 체크섬](assets/seat101/SHA256SUMS)은 설치본 지문과 별개입니다. 기관 주소가 달라지면 [기관 전용 빌드](../operations/windows-seat-0540.md)를 사용합니다.
