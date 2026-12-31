# 단일 파일 모의 수업 도구의 Ubuntu 가상 장비 시험

R10.49.55는 [현재 판의 재현 절차](PRACTICE55.md)를 따른다.

개발사의 R10.49.54 수업 점검 도구를 시험한다. 실제 수업용 서버, 학생 데이터, 계정이나 기관 인증서는 사용하지 않는다. 실습실 담당자는 이 가상 장비를 만들 필요 없이 [운영 안내](../../../../docs/operations/classroom-station.md)를 따른다.

## 범위와 준비

- Apple Silicon Mac, 로컬 Linux Docker 엔진, APFS 작업 폴더, Swift 개발 도구와 가상화 권한이 필요하다. 일반 계정으로 저장소 루트에서 실행한다.
- [기존 Ubuntu 준비 절차](../../../../docs/testing/ubuntu-x86-classroom.md)의 Ubuntu 24.04 기본 이미지와 Linux용 Node.js 26.15.1 `.tar.gz`를 준비한다. 해당 CPU에 맞는 파일의 실제 절대 경로를 `ARM_NODE` 또는 `X64_NODE`로 지정한다. 각 도구가 원본 지문을 대조한다.
- `prepare.py`는 빈 Ubuntu 이미지에 운영체제 패키지를 설치할 때 인터넷을 사용한다. 실제 시험에는 16 GiB 가상 디스크와 외부 네트워크 어댑터가 없는 게스트를 사용한다. 게스트 내부의 별도 Docker 엔진에서만 채점기를 실행한다.
- `MEDIA`는 [조립 도구](../../../../scripts/build_station_one.py)가 만든 폴더다. `SUMS_SHA`에는 독립적으로 확인한 `SHA256SUMS`의 SHA-256을 설정한다. 빌드 기록의 `checksums_sha256`에 해당한다. 같은 매체에서 계산한 값만으로 발행자를 확인할 수 없다. 입력 디스크에는 선택한 판의 `.pyz`, 시험 스크립트와 지문 목록만 기록한다.

```bash
umask 077
VM="$PWD/tests/isolated/classroom_vm/practice"
MEDIA="$(cd ../output/Autograde-Practice-R10.49.54 && pwd -P)"
mkdir -p "$PWD/build"
RUN="$(mktemp -d "$PWD/build/practice54.XXXXXXXX")"
printf '%s\n' "$RUN"
: "${SUMS_SHA:?검토한 배포 목록 지문이 필요합니다}"
```

## ARM64 설치·복원 시험

```bash
python3.12 -ISB "$VM/prepare.py" arm64 "$RUN/arm" --node "$ARM_NODE"
python3.12 -ISB "$VM/run.py" arm64 "$RUN/arm" "$RUN/arm-full" \
  --media "$MEDIA" --sha256 "$SUMS_SHA" --full
```

먼저 두 판에서 채점 이미지가 없음을 확인한다. `--full`은 첫 번째 판에만 이미지 설치를 허용하고, 두 번째 판은 같은 게스트의 등록된 이미지를 재사용한다. 판마다 학생의 60 → 100 → 60점 이력, 이전 최고점, 백업·복원, 재제출과 서비스 종료를 확인한다. 결과표는 게스트의 원본과 호스트에서 다시 그린 화면이 바이트 단위로 일치해야 한다.

## x86-64 사전 점검

```bash
python3.12 -ISB "$VM/prepare.py" amd64 "$RUN/x86"
python3.12 -ISB "$VM/run.py" amd64 "$RUN/x86" "$RUN/x86-check" \
  --media "$MEDIA" --sha256 "$SUMS_SHA" --node "$X64_NODE"
```

x86-64는 QEMU TCG를 사용한다. 위 명령은 CPU별 패키지와 점검 환경을 준비한 뒤 두 판의 사전 점검이 빈 채점기 저장소를 인식하는지 확인한다. 두 판 모두 `needs_grader`이며 `ready`와 `rehearsal_passed`가 거짓이어야 한다. 설치·수업 시험은 별도 새 폴더에서 `--full`을 추가해 실행할 수 있다. 에뮬레이션에 맞춰 제품의 제한 시간을 늘리지 않는다. 어떤 CPU에서든 `--edition standard` 또는 `--edition google`을 붙이면 한 판만 시험한다.

## 결과 대조와 정리

```bash
python3.12 -ISB "$VM/run.py" arm64 "$RUN/arm" "$RUN/arm-full" \
  --media "$MEDIA" --sha256 "$SUMS_SHA" --full --verify
python3.12 -ISB "$VM/run.py" amd64 "$RUN/x86" "$RUN/x86-check" \
  --media "$MEDIA" --sha256 "$SUMS_SHA" --verify
```

재검사는 `--node`를 생략하고 원래 판과 모드를 지정한다. VM을 부팅하지 않고 `staged.sha256`, `guest.log`, `report.raw`, `verified.json`을 대조한다. 원본 디스크와 로그를 함께 변경한 경우까지 발행자 신원을 보증하지 않는다. 원본 로그와 결과 디스크는 비공개로 보관한다. 결과는 합성 데이터의 내부 시험으로 한정하며 실제 학교 서버, 브라우저 좌석, Google 실계정과 배포 승인 상태를 판정하지 않는다.

가상 장비 실행이 끝나면 아래 명령으로 이번 시험의 x86 빌더 이미지를 정리한다. 실패하더라도 준비 폴더를 먼저 제거하지 않는다.

```bash
python3.12 -ISB "$VM/../x86_host.py" clean --work "$RUN/x86"
```

성공한 시험은 입력 디스크와 개별 ARM 복제본을 제거한다. 모든 시험이 끝난 뒤 해당 실행의 비공개 작업 폴더를 확인하고 필요한 증빙을 남긴 다음, 남은 시험 전용 디스크와 파일만 정리한다.
