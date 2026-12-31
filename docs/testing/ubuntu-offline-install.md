# Ubuntu 오프라인 설치 검증

**08ca712571a0 · Python 수업 · 기관 내부 평가용**

[기관 설치 안내](../operations/ubuntu-offline-install.md) · [설치 화면](assets/seat121/standard-1366.png) · [모바일 안내](assets/seat121/google-390.png) · [원본 지문](assets/seat121/media.sha256) · [증거 파일 지문](assets/seat121/SHA256SUMS)

## 판정

| 범위 | 확인한 동작 | 남은 검증 |
| --- | --- | --- |
| [Ubuntu 24.04 ARM64 가상 서버](assets/seat121/arm64.json) | 표준판과 Google 연동판 각각에서 이미지 등록, 설정 준비·점검, 설치, 같은 설치 반복, 설정 불일치 차단, 관리자 생성, 재시작과 종료를 확인했습니다. 내부 8개 경로와 Nginx를 통한 HTTPS 8개 경로가 모두 통과했습니다. | 학교망과 실제 기관 인증서, 실제 Google 로그인·Classroom, 실습실 좌석 교대 |
| [Ubuntu 24.04 AMD64 에뮬레이션](assets/seat121/amd64.json) | 운영체제 패키지 준비 후 외부 네트워크와 Docker 소켓을 제거했습니다. 두 판 모두 Python·Next.js를 빌드하고 같은 크기로 바뀐 설치 ZIP·검사기를 거부했습니다. | 실물 Intel·AMD 서버에서 설치, 전체 채점, 재시작과 다른 장비에서의 복원 |
| [네 조합의 전달 파일](assets/seat121/handoff.json) | CPU와 로그인 방식 조합마다 설치판 하나, 검사기 하나, 설치 도구와 안내, 검사 목록을 대조했습니다. 한글·공백 경로에서 실제 설정을 준비했습니다. 밝은·어두운 테마 각각 320·390·768·1024·1366px, 키보드와 인쇄를 확인했습니다. | 실제 납품판 고정과 기관 수령 확인 |
| [서명 처리](assets/seat121/signature.json) | 임시 키를 사용해 브라우저 12건, 명령행 6건을 검사했습니다. 서명 누락·지문 불일치·다른 서명·이름 또는 내용 변경을 차단했습니다. | 승인된 배포자 키로 목록 서명과 별도 신뢰 경로 확인 |
| [회귀시험](assets/seat121/regression.json) | 설치·배포·채점 복구·임시 자료 관리 관련 1,456건 통과 | 같은 장비에서 기관별 인수 조건 확인 |

설치 시험은 서버의 준비와 운영 명령을 확인했습니다. Google 인증 설정은 합성 자료를 사용했으며 실계정으로 로그인하지 않았습니다. [40명 모의 제출과 채점 복구](ubuntu-recovery.md)는 같은 판의 별도 시험입니다. [교수자 메뉴의 최신 수정](portal-checkout.md#분반이-없는-교수자와-오래된-링크)은 개발 소스에 반영했고, 기존 배포 ZIP에는 포함하지 않았습니다.

## 기록만 대조

프로젝트 루트에서 아래 명령을 실행하면 저장한 시험 기록, 설치 도구의 소스, 두 CPU용 검사기와 전달 목록을 대조합니다. 가상 서버를 띄우거나 ZIP을 새로 저장하지 않습니다. 재현하려는 원본은 별도로 보관한 같은 판의 `output` 자료가 필요합니다.

```sh
media="$(cd ../output && pwd -P)"
records="$PWD/docs/testing/assets/seat121"
installer="$media/Autograde-Ubuntu-Setup-08ca712571a0/Autograde-Install.pyz"
delivery="$media/Autograde-Ubuntu-Check-08ca712571a0"
catalog="$media/Autograde-Ubuntu-Install-08ca712571a0"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
(cd "$media" && shasum -a 256 -c "$records/media.sha256")
python3.12 -ISB scripts/build_ubuntu_install.py --verify "$installer"
python3.12 -ISB scripts/build_ubuntu_handoff.py catalog --offline-install \
  --media "$media" --catalog "$catalog" --check
python3.12 -ISB tests/isolated/classroom_vm/check_offline_install.py \
  --media "$media" --installer "$installer" --verify "$records/arm64.json"
python3.12 -ISB tests/isolated/check_offline_amd64.py \
  --media "$media" --delivery "$delivery" --installer "$installer" --verify "$records/amd64.json"
```

`Autograde-Install.pyz`는 45,557바이트입니다. 파일이 없으면 `python3.12 -ISB scripts/build_ubuntu_install.py --output "$installer"`로 기존 파일이 없는 전용 경로에 만들고 보관한 지문과 대조하세요. 전달 목록도 원본과 현재 소스에서 재생성할 수 있습니다. 파일명과 판이 일치해도 지문이 달라지면 원인을 먼저 확인하세요.

## 새 시험이 필요한 경우

운영 서버와 분리된 QA 장비에서만 진행합니다. 새 출력 경로에 쓰고 이전 판정은 보존합니다. 전달 시험에는 Playwright와 Chrome이 필요합니다. ARM64 시험은 Apple Silicon 가상화 환경, AMD64 시험은 Linux AMD64 에뮬레이션을 지원하는 전용 Docker 엔진과 지정한 Ubuntu 이미지를 사용합니다. 장비 준비와 OS 패키지 설치에는 통신이 필요할 수 있습니다.

```sh
umask 077
trial=$(mktemp -d "$PWD/build/ubuntu-install.XXXXXXXX")
python3.12 -IB tests/isolated/check_ubuntu_handoff.py --offline-install \
  --media "$media" --kit "$catalog" --output "$trial/handoff"
python3.12 -ISB tests/isolated/classroom_vm/check_offline_install.py \
  --media "$media" --installer "$installer" --node "$ARM_NODE" --output "$trial/arm"
python3.12 -ISB tests/isolated/check_offline_amd64.py \
  --media "$media" --delivery "$delivery" --installer "$installer" \
  --node "$XNODE" --output "$trial/amd64.json"
```

`ARM_NODE`와 `XNODE`에는 각각 시험이 지정한 Linux ARM64·x64용 Node.js 원본 압축 파일의 절대 경로를 설정합니다. ARM64 재실행 기록은 `arm/update.json`에 남습니다. 시험용 호스트 도구가 없는 개발 장비는 위의 기록 대조만 사용할 수 있습니다.

## 용량 관리

- [가상 서버 실행 기록](assets/seat121/arm64-cleanup.json)과 [정리 시 측정값](assets/seat121/storage.json)을 남겼습니다. 가상 디스크의 표시 크기는 공유 블록과 희소 파일 때문에 실제 회수량과 다릅니다. 정리 전후 호스트의 여유 공간은 약 10.7GB 증가했습니다.
- 네 조합의 ZIP은 합쳐서 약 660MB입니다. 배포 목록은 메모리에서 지문을 계산합니다. 인수시험은 한 번에 한 조합만 만들고 판정과 보관 기록을 대조한 뒤 그 시험의 사본을 정리합니다.
- 설치 폴더, 설정, 원본, 운영 Docker 이미지와 아직 사용 중인 파일은 유지합니다. [중간 산출물 관리](../operations/build-storage.md)에서 중단 시 절차를 확인하세요.
