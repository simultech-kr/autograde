# Ubuntu 24.04 설치판 모의 수업 검증

2026년 12월 29일 한국 시간 · [전산 담당자 절차](../operations/ubuntu-field-check.md) · [갱신·복귀 별도 시험](ubuntu-login-update.md)

## 현장에 전달할 파일

검사기 폴더 `Autograde-Ubuntu-Check-d833beb51633`에 `START.html`, 아래 두 검사기와 `SHA256SUMS`를 제공합니다. 설치 ZIP은 같은 버전의 `Autograde-Portal-Python-d833beb51633` 폴더에서 선택합니다. 지문은 파일 비교에 사용합니다. 배포 전에는 기관이 신뢰하는 별도 경로로 발행자와 지문을 확인해야 합니다.

| 원본 | SHA-256 |
| --- | --- |
| Autograde-Check-ubuntu-amd64.pyz | `81eb32c8520ed3ccbf8a565c6f07d290ef0dec62c8fe86f94afebe92ead0b1a9` |
| Autograde-Check-ubuntu-arm64.pyz | `eb9284716e8251c1196a54094ea4084afcfa5cb4431ddefb8df96de6bb05c052` |
| Autograde-Portal-standard.zip | `4b3ec0e6cf3aa4a34f8faaa216f11e53e1b0837419215363e7c3002aed200e66` |
| Autograde-Portal-google.zip | `285d56598852ed42044f7e3f44eecae08fed4c2fb241ef2385d492c8638bfb02` |

[안내 화면](assets/seat116/guide/guide-1366.png) · [좁은 화면](assets/seat116/guide/guide-390.png) · [화면 검사 기록](assets/seat116/guide/summary.json) · [회귀시험](assets/seat116/regression.json) · [파일 지문](assets/seat116/SHA256SUMS)

두 아키텍처의 검사기에서 두 설치판을 모두 읽어 설치 파일과 오프라인 의존성을 확인했습니다. Chrome에서 네트워크와 JavaScript를 끄고 장비, 설치판과 채점 이미지 상태의 8개 조합을 확인했습니다. 밝은 색과 어두운 색, 320~1,366px의 6개 너비에서 96건, 인쇄 모드 8건을 대조했습니다. 키보드로 선택을 바꾸면 명령과 SHA-256도 바뀝니다.

## ARM64에서 실제로 실행한 모의 수업

[표준판 결과](assets/seat116/arm64/standard/RESULT.html) · [Google 연동판 결과](assets/seat116/arm64/google/RESULT.html) · [가상 서버 확인 기록](assets/seat116/arm64/host.json)

Apple Silicon Mac 한 대에서 가상 CPU 8개와 메모리 8 GiB를 설정했습니다. Ubuntu 24.04 ARM64 기본 이미지를 준비한 다음 호스트 폴더와 외부 네트워크를 연결하지 않고 Python 3.12.3, Node.js 26.15.1, Docker와 채점 작업자 2개로 실행했습니다. 서버에 학생 명단을 보내지 않고 합성 학생을 생성했습니다. 실제 편집기 화면은 실행하지 않았습니다.

1. 빈 Docker에서 `--check`를 실행했습니다. 필요한 이미지가 없다는 진단과 기존 저장소가 빈 상태로 유지되는 것을 확인했습니다. 표준판에서 등록을 명시적으로 선택했습니다. 첫 시험의 임시 설치와 채점 컨테이너가 정리된 다음 Google 연동판에서 등록된 이미지를 점검하고 그대로 사용했습니다.
2. 판별로 설치 ZIP에서 서버와 Next.js 포털을 준비했습니다. 웹과 IDE 통신 경로에 각각 20명씩 배정해 두 번 제출했습니다. 재전송 8건의 중복 접수 방지, 마감 후 접수번호 조회와 교수자의 최신·최고점 내보내기를 대조했습니다.
3. 재제출 채점 중 시험 서버의 감독 프로세스를 중단했습니다. 재기동 후 80건이 모두 공개되고 결과를 조회할 수 있는지 확인했습니다. 백업을 같은 장비의 새 설치에 복원했습니다. 이전 학생 웹 세션 40개, IDE 토큰 20개와 교수자 세션은 다시 사용할 수 없었습니다. 답안 원본 80건을 대조하고 타인 원본 요청 40건의 거부를 확인했습니다.
4. 복원 뒤 추가 제출 한 건에서 최신 60점과 이전 최고 100점을 구분하고 백업 81건을 확인했습니다. 호스트에서 두 판의 결과 파일 6개를 재구성해 가상 서버가 출력한 지문과 비교했습니다.

| 판별 실측 항목 | 표준판 | Google 연동판 |
| --- | ---: | ---: |
| 중단 직후 미공개 / 재기동 직전 미공개 | 40 / 38건 | 40 / 39건 |
| 재기동 후 결과 공개 / 제출 원본 대조 | 80 / 80건 | 80 / 80건 |
| 첫 제출 접수 95백분위 | 3.308초 | 3.179초 |
| 재제출 접수 95백분위 | 2.652초 | 2.443초 |
| 첫 제출의 접수 → 채점 시작 95백분위 | 64.842초 | 65.958초 |
| 첫 제출의 접수 → 결과 공개 95백분위 | 68.573초 | 69.561초 |
| 첫 제출의 접수 → 결과 공개 최장 | 72.065초 | 72.760초 |
| 복원 후 최종 백업 | 81건 | 81건 |

첫 제출 40건의 접수부터 결과 공개까지는 **채점 시작을 기다리는 시간**이 가장 길었습니다. 같은 장비에서 서로 다른 시험이 진행된 구간도 있으므로 이 값으로 실제 운영 인원이나 설치판별 속도 차이를 판단하지 않습니다. 수업에서는 학생에게 접수번호를 먼저 확인하도록 안내하고, 채점 지연이 반복되면 [작업자 수와 자원](../operations/python-grading-slots.md)을 점검하세요.

[표준판 PC 화면](assets/seat116/screens/standard-1366.png) · [Google 연동판 휴대폰 화면](assets/seat116/screens/google-390.png) · [두 화면의 24가지 조합 대조](assets/seat116/screens/summary.json)

## Intel·AMD x86-64 확인 범위

[Ubuntu x86-64 빌드·포털 검사 기록](assets/seat116/amd64.json)

Apple Silicon Mac의 Docker에서 Ubuntu 24.04 x86-64 환경을 에뮬레이션했습니다. 빈 Ubuntu 환경에 운영체제 패키지를 설치한 뒤 외부 네트워크가 끊긴 별도 일반 사용자 컨테이너에서 각 판을 실행했습니다. 작업 폴더와 Docker 소켓은 마운트하지 않았습니다.

- 각 판의 검사기 구성과 원본 ZIP을 확인했습니다. Docker 소켓이 없을 때 장비 점검이 중단되는 것을 대조했습니다.
- 설치본에서 배포 설정과 루브릭 옵션을 읽고, 설치기가 제공한 함수로 Python 가상환경과 Next.js를 빌드했습니다. Python 의존성, Google 패키지의 판별 포함 여부, 웹 패키지 66개와 SWC·Sharp 네이티브 모듈 로딩을 확인했습니다.
- 실제 Next.js를 내부 주소에서 시작해 `/app/healthz`, `/app`, `/app/student`와 첫 화면의 CSS 및 JavaScript 응답을 확인하고 종료했습니다. Docker가 필요한 전체 설치·채점·중단 복구, 외부 Nginx와 로그인한 상태의 화면은 이 x86-64 시험에 포함되지 않았습니다.
- 최초 준비 시 링크 경로로 들어온 Node 압축 파일을 거부했습니다. 재시도 과정에서 개발용 시험이 구형 설정 검증 함수를 사용하고 `deployment.json`을 생성하지 않은 문제를 확인했습니다. 설치기와 같은 설정 로더와 배포 설정 저장 절차를 적용해 처음부터 재시험했습니다. 설치판 파일은 그대로 유지했습니다.

## 기록만 대조

개발 저장소에서 Python 3.12 일반 사용자 계정으로 실행합니다. 두 검사기와 설치판 원본, 저장한 증거를 다시 확인합니다. 이 명령은 인터넷, Docker와 새 설치가 필요 없습니다.

```bash
set -eu
media=../output
delivery="$media/Autograde-Ubuntu-Check-d833beb51633"
records=docs/testing/assets/seat116
(cd "$records" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB scripts/build_field_check.py --media "$media" --verify "$delivery"
python3.12 -ISB tests/isolated/classroom_vm/check_field_trial.py \
  --media "$media" --delivery "$delivery" --verify "$records/arm64"
python3.12 -ISB tests/isolated/check_field_amd64.py \
  --media "$media" --delivery "$delivery" --verify "$records/amd64.json"
```

## 개발팀이 다시 시험할 때

아래 명령은 공급사 재현용입니다. [기관 현장 절차](../operations/ubuntu-field-check.md)에는 소스 저장소와 별도 빌드 환경이 필요하지 않습니다. 먼저 저장된 결과와 매체를 대조하세요.

- ARM64 모의 수업에는 Apple Silicon Mac, Apple 가상화 기능, Swift 도구, Docker가 필요합니다. 기본 시스템 준비에만 Ubuntu 패키지 미러를 사용합니다.
- x86-64 포털 시험에는 로컬 Docker에서 고정한 Ubuntu 24.04 이미지를 `linux/amd64`로 실행할 수 있어야 합니다. 빈 OS 준비에만 패키지 미러를 사용합니다. 시험 파일을 전달할 때는 통신을 끄고 별도 일반 사용자와 전용 쓰기 영역을 사용합니다.
- 각 Node 경로는 승인된 원본 파일의 절대 경로로 바꾸세요. 링크를 거치거나 다른 파일이 지정되면 시험을 중단합니다. 화면 검사에는 Playwright와 Chrome을 갖춘 Python 환경이 필요합니다.

```bash
set -eu
umask 077
media=../output
delivery="$media/Autograde-Ubuntu-Check-d833beb51633"
arm=/path/to/node-v26.15.1-linux-arm64.tar.gz
x64=/path/to/node-v26.15.1-linux-x64.tar.gz
mkdir -p build
trial=$(mktemp -d "$PWD/build/field-check.XXXXXXXX")
python3.12 -ISB tests/isolated/classroom_vm/check_field_trial.py --media "$media" \
  --delivery "$delivery" --node "$arm" --output "$trial/arm64"
python3.12 -ISB tests/isolated/check_field_amd64.py --media "$media" \
  --delivery "$delivery" --node "$x64" --output "$trial/amd64.json"
python3.12 -IB tests/isolated/check_field_guide.py --media "$media" \
  --kit "$delivery" --output "$trial/guide"
python3.12 -IB tests/isolated/check_field_results.py --media "$media" \
  --delivery "$delivery" --reports "$trial/arm64/trial/reports" --output "$trial/screens"
```

## 보존과 자동 정리

- [가상 서버 종료 후 확인](assets/seat116/arm64-cleanup.json) · [기본 이미지 정리 결과](assets/seat116/base-cleanup.json) · [검사기 파일 지문](assets/seat116/delivery.sha256)
- 이번 시험에서 기본 이미지와 가상 서버 복제본, 입력 TAR를 합한 논리 크기 **34,692,182,986바이트**를 정리했습니다. 복제본 안에서 각 설치판이 정리한 임시 자료는 이 수치에 다시 더하지 않았습니다. 가상화 서비스가 열어 둔 준비 파일 10,656바이트는 보존했습니다. 실제 여유 공간은 공유 블록과 디스크 사용 상황에 따라 달라집니다.
- x86-64 빌드용 컨테이너와 시험용 OS 이미지, 성공 실행의 임시 입력 TAR 두 개(합계 460,544,000바이트)는 보관하지 않습니다. 원본 Ubuntu 이미지, 배포용 ZIP, Node.js 원본과 설치판 검사를 통과한 검사기는 유지했습니다.
- [회귀시험 311건](assets/seat116/regression.json)에서 다른 판이나 CPU용 파일을 섞는 경우, 기존 폴더·링크 경로, 명시하지 않은 이미지 등록, 손상된 기록과 불완전한 대조를 포함해 확인했습니다. 회귀시험 전용 임시 폴더도 정리했습니다. 재빌드한 두 검사기는 검사에 사용한 파일과 바이트 단위로 일치했습니다.

기관 담당자와 함께 실물 장비, 실습실 최대 인원, 교내 DNS·TLS, 좌석 교대, 별도 서버 복구와 실제 Google 권한을 확인해야 합니다. 시험 통과로 상용 서명, 외부 서비스 승인 또는 인증이 완료되지는 않습니다.
