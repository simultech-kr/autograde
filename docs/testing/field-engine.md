# Ubuntu 전용 채점 엔진으로 40명 수업 비교

2026년 12월 29일 한국 시간 · Python 기관 평가판 `d833beb51633` · [전산 담당자용 안내](../operations/field-engine.md) · [기본 엔진 시험](ubuntu-field-check.md)

**학생이 접수 후 결과를 보기까지 걸린 시간이 줄었습니다.** 첫 제출을 서버가 접수한 시점부터 점수를 공개한 시점까지 40건 중 38번째 시간은 표준판에서 68.573초에서 14.150초로, Google 연동판에서 69.561초에서 14.623초로 줄었습니다. 각 수치는 합성 수업 한 회의 측정값입니다.

[표준판 두 시험 비교](assets/seat117/screens/standard.html) · [Google 연동판 두 시험 비교](assets/seat117/screens/google.html) · [PC 화면](assets/seat117/screens/standard-1366.png) · [휴대폰 화면](assets/seat117/screens/google-390.png)

## 어느 구간이 달라졌나요

| 40건의 95백분위, 초 | 표준 기본 | 표준 전용 | Google 기본 | Google 전용 |
| --- | ---: | ---: | ---: | ---: |
| 첫 제출 요청 → 접수 응답 | 3.308 | 2.950 | 3.179 | 2.712 |
| 재제출 요청 → 접수 응답 | 2.652 | 2.281 | 2.443 | 2.281 |
| 첫 접수 → 채점 시작 | 64.842 | 13.356 | 65.958 | 13.784 |
| 첫 채점 시작 → 채점 완료 | 4.078 | 0.808 | 3.979 | 0.831 |
| 첫 채점 완료 → 결과 공개 | 0.026 | 0.040 | 0.011 | 0.020 |
| **첫 접수 → 결과 공개** | **68.573** | **14.150** | **69.561** | **14.623** |

첫 접수부터 결과 공개까지 가장 오래 걸린 건은 표준판에서 72.065초에서 14.712초로, Google 연동판에서 72.760초에서 15.107초로 줄었습니다. 가장 크게 달라진 구간은 채점 시작 전 대기입니다. **채점 완료 후 공개 구간은 두 판 모두 소폭 늘었습니다.** 표준판에서는 이 구간의 최장 시간이 0.028초에서 0.560초로 늘어 반복 시험에서 관찰할 항목으로 남겼습니다. 각 구간의 38번째 측정 대상은 다를 수 있습니다.

- 같은 Apple Silicon Mac에서 Ubuntu 24.04 ARM64 가상 서버를 별도로 준비했습니다. 두 구성 모두 CPU 8개, 메모리 8 GiB, Docker 29.1.3, Python 3.12, Node.js 26.15.1, 동일한 ZIP과 Python 채점 이미지, 제출 작업자 2개를 사용했습니다. 전용 시험은 설치된 CSV와 포털의 실제 기동 기록에서도 작업자 수와 동시 채점 한도 2개를 확인했습니다. 설치판 기본 작업자 설정은 4개입니다.
- 기본 시험은 가상 디스크를 사용하는 로컬 Docker, 전용 시험은 systemd 255가 관리하는 별도 소켓과 용량 상한 1,536 MiB의 전용 tmpfs를 사용했습니다. 전용 시험에서는 컨테이너 계층과 이미지 저장소만 임시 영역에 두고 제출물과 SQLite는 일반 디스크에 두었습니다. 교내망과 호스트 공유 폴더는 연결하지 않았습니다.
- 각 구성에서 표준판과 Google 연동판을 차례로 실행했습니다. 두 구성은 기동 방식과 엔진 설정, 실행 시점이 다릅니다. 이 비교만으로 특정 저장장치의 효과나 기관 서버의 동시 수용 인원을 결정할 수 없습니다. 실제 Google 인증, IDE 화면과 실물 x86-64 장비는 이 비교 범위 밖입니다.

## 장애가 나도 답안을 복구했나요

[표준판 복원 결과](assets/seat117/arm64/standard/RESULT.html) · [Google 연동판 복원 결과](assets/seat117/arm64/google/RESULT.html) · [가상 서버와 서비스 기록](assets/seat117/arm64/host.json)

1. 기본 Docker 소켓을 모의로 열고 서비스 기동이 거부되는지 확인했습니다. 해당 소켓에 연결하거나 덮어쓰지 않았습니다. 모의 소켓을 닫은 다음 전용 서비스를 등록된 설정으로 실행했습니다.
2. 일반 운영 계정으로 전용 엔진에서 이미지 부재를 확인하고 해당 CPU용 검사기에 든 승인 이미지의 지문을 대조해 등록했습니다. 읽기 전용 입력, 네트워크가 없는 Python 실행과 전용 소켓 연결을 확인했습니다.
3. 판별로 웹과 IDE 통신 경로에 모의 학생을 각각 20명씩 배정했습니다. 학생별 두 번 제출, 재전송 8건의 중복 방지, 마감 후 접수 이력과 최신·최고점 내보내기를 대조했습니다.
4. 재제출 중 **포털 감독 프로세스**를 중단했습니다. 중단 직후 미공개 건은 표준판 38건, Google 연동판 37건이었으며 재기동 직전에는 각각 35건이었습니다. 재기동 후 두 판에서 각 80건이 모두 공개됐습니다. 이 과정에서 채점 엔진을 유지했으므로 전원 차단이나 엔진 강제 종료 시험은 별도로 필요합니다.
5. 같은 장비의 새 설치에 백업을 복원하고 판별로 답안 원본 80건을 확인했습니다. 이전 웹 세션 40개, IDE 토큰 20개, 교수자 세션과 타인 답안 요청 40건을 거부했습니다. 추가 제출 후 최신 60점과 이전 최고 100점을 구분하고 81건을 다시 백업했습니다.
6. 두 시험 종료 후 잔여 채점 컨테이너가 0개인지, 엔진 정지 후 전용 런타임과 임시 마운트가 사라졌는지 확인했습니다. 각 판의 결과 파일 3개를 가상 서버 밖에서 재구성해 저장한 지문과 대조했습니다.

## 저장한 기록 재검증

저장소 루트에서 일반 계정으로 실행합니다. 배포 폴더의 엔진과 비교 도구, 설치 ZIP, 검사기와 보관한 결과를 대조합니다. 이 단계에서는 Docker와 가상 서버를 시작하지 않습니다. 검사기와 엔진 도구는 기관이 신뢰하는 별도 경로로 받은 지문과 먼저 대조하세요.

```bash
set -eu
media=../output
engine_dir="$media/Autograde-Engine-d833beb51633"
engine="$engine_dir/Autograde-Engine-d833beb51633.pyz"
checker="$media/Autograde-Ubuntu-Check-d833beb51633/Autograde-Check-ubuntu-arm64.pyz"
records=docs/testing/assets/seat117
(cd "$records" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB scripts/build_field_engine.py --output "$media" --check
python3.12 -ISB tests/isolated/classroom_vm/practice/field_engine.py \
  --media "$media" --verify "$records/arm64"
for edition in standard google; do
  python3.12 -ISB "$engine" verify --checker "$checker" \
    --archive "$media/Autograde-Portal-Python-d833beb51633/Autograde-Portal-$edition.zip" \
    --output "$records/arm64/$edition"
done
```

기관에서 두 결과를 새로 비교할 때는 [비교 도구 사용법](../operations/field-engine.md#이전-결과가-있을-때만-비교하기)을 따릅니다. 같은 판과 CPU, 검사기 지문, 작업자 수 2개, 40명, 80건과 복원 결과가 맞아야 합니다. 도구는 시험 장비의 동일성이나 발행자 신원을 보증하지 않습니다.

## 개발팀 재현 절차

신규 실행에는 Apple Silicon Mac, 가상화 기능과 Swift, 로컬 Docker의 지정된 Ubuntu 이미지, 원본 Linux ARM64 Node.js 압축 파일이 필요합니다. 준비할 때만 Ubuntu 패키지 미러에 접속합니다. ARM64 모의 수업은 운영 서버가 없는 일회용 가상 서버에서만 실행됩니다. 화면 검사는 Chrome과 Playwright가 있는 Python 환경에서 진행합니다.

```bash
set -eu
umask 077
media=../output
node=/path/to/node-v26.15.1-linux-arm64.tar.gz
mkdir -p build
trial=$(mktemp -d "$PWD/build/field-engine.XXXXXXXX")
python3.12 -ISB tests/isolated/classroom_vm/practice/field_engine.py \
  --media "$media" --node "$node" --output "$trial/ubuntu"
python3.12 -IB tests/isolated/check_field_engine_page.py --output "$trial/guide"
python3.12 -IB tests/isolated/check_field_engine_results.py \
  --engine-parent "$media" --baseline docs/testing/assets/seat116/arm64 \
  --reports "$trial/ubuntu/reports" --output "$trial/screens"
```

## 배포 파일과 정리

- [배포 파일 지문](assets/seat117/delivery.json) · [회귀시험 611건](assets/seat117/regression.json) · [정리 기록](assets/seat117/cleanup.json) · [기록별 지문](assets/seat117/SHA256SUMS)
- [전산 담당자 화면](assets/seat117/ui/trial-1366.png) · [휴대폰 안내](assets/seat117/ui/prepare-390.png) · [안내 화면 시험](assets/seat117/ui/summary.json) · [비교·결과 화면 시험](assets/seat117/screens/summary.json)
- 오프라인 Chrome에서 안내 단계 100가지와 결과 및 비교 화면 48가지를 확인했습니다. 320~1,366px, 밝은 테마와 어두운 테마, 키보드, JavaScript 사용 여부와 인쇄를 검사했습니다. 두 판의 결과와 비교표는 각각 A4 한 장으로 출력됐습니다. 외부 요청은 0건이었습니다.
- 전용 도구와 비교 도구, 안내 및 설정을 합쳐 149,543바이트입니다. 기존 ZIP과 검사기의 원본은 그대로 사용합니다. 결과 폴더마다 `summary.json`, `verified.json`, `RESULT.html`을 함께 보관합니다.
- 성공 기록과 원본, 종료 상태와 파일 식별값을 대조한 후 시험 디스크와 입력 TAR 등 17,433,187,815바이트를 정리했습니다. 이때 관측한 디스크 여유 증가량은 7,735,422,976바이트입니다. 결과 전달용 1,048,576바이트 파일은 보관한 기록으로 바이트 단위 재구성이 가능함을 확인하고 별도로 정리했습니다. 가상화 서비스가 열어 둔 준비 경로와 자료는 유지합니다. 채점 서비스의 임시 메모리 영역과 게스트 내부 파일 크기는 이 수치에 더하지 않았습니다.
