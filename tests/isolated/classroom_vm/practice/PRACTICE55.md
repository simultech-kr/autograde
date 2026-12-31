# R10.49.55 단일 파일 시험의 재현 절차

[전산 담당자용 모의 수업](../../../../docs/operations/ubuntu-practice-55.md) · [시험 결과](../../../../docs/testing/ubuntu-practice-55.md) · [기존 .54 재현](README.md)

배포 담당자가 Apple Silicon Mac에서 실행한다. 일반 계정, APFS, Swift 개발 도구와 가상화 권한, Python 3.12, 로컬 Linux Docker, 기종별 Ubuntu 24.04 준비 이미지가 필요하다. 기종별 Linux Node.js 26.15.1 원본 경로를 `ARM_NODE`와 `X64_NODE`로 지정한다. 같은 시험 장비에서 x86 에뮬레이션은 한 번에 한 개만 실행한다.

**시험 범위**는 선택한 실행 파일을 통한 합성 수업이다. 준비 과정은 Ubuntu 패키지 저장소를 사용한다. 준비가 끝나면 외부 네트워크, 호스트 폴더와 Docker 소켓을 연결하지 않고 게스트 내부의 Docker를 사용한다. 실계정이나 학교 프록시 환경에 관한 증거를 만들지 않는다.

## 기종별 설치·복원

저장소 루트에서 아래 공통 변수를 설정한다. `PIN`은 독립적으로 확인한 `SHA256SUMS`의 지문이어야 한다. 처음 아홉 파일 모두를 검토했을 때의 내부 대조 값을 예시로 표시한다.

```bash
set -eu
umask 077
VM="$PWD/tests/isolated/classroom_vm"
P="$VM/practice"
OUT="$(cd ../output && pwd -P)"
MEDIA="$OUT/Autograde-Practice-R10.49.55"
PIN=29b78546ddafab80ad46b57c29cf041111e58d4e46cf6dae9d13e426815801b3
mkdir -p "$PWD/build"
RUN="$(mktemp -d "$PWD/build/practice55.XXXXXXXX")"
printf '%s\n' "$RUN"
```

ARM64에서는 빈 기본 이미지 사본을 만들어 두 판을 차례로 실행한다.

```bash
python3.12 -ISB "$P/prepare.py" arm64 "$RUN/arm" --node "$ARM_NODE"
python3.12 -ISB "$P/run55.py" arm64 "$RUN/arm" "$RUN/arm-full" \
  --media "$MEDIA" --sha256 "$PIN" --full
python3.12 -ISB "$P/run55.py" arm64 "$RUN/arm" "$RUN/arm-full" \
  --media "$MEDIA" --sha256 "$PIN" --full --verify
```

x86-64에서는 QEMU TCG로 하드웨어만 에뮬레이션한다. 검증 대상은 같은 실행 파일이며, 에뮬레이션 전용 대기 시간 환경변수를 넣지 않는다. 처음 한 판만 시험하려면 실행과 대조 양쪽에 같은 `--edition standard`를 추가한다. `--full`을 생략하면 이미지가 없는 장비의 사전 검사로 끝난다.

```bash
python3.12 -ISB "$P/prepare.py" amd64 "$RUN/x86"
python3.12 -ISB "$P/run55.py" amd64 "$RUN/x86" "$RUN/x86-full" \
  --media "$MEDIA" --sha256 "$PIN" --node "$X64_NODE" --full
python3.12 -ISB "$P/run55.py" amd64 "$RUN/x86" "$RUN/x86-full" \
  --media "$MEDIA" --sha256 "$PIN" --full --verify
```

## 판독과 재시험

- 두 설치판 모두 새 장비에서는 `needs_grader`가 표시되어야 한다. 전체 시험에서는 첫 번째 판만 이미지 등록을 허용한다. 두 번째 판은 같은 이미지를 재사용한다.
- `--verify`는 설치나 부팅 없이 대상 파일과 시험 스크립트, 게스트 출력 순서, 결과 디스크의 지문·빈 공간, 기종별 판정과 HTML을 다시 대조한다. 실패하거나 도중에 종료되면 새 실행 폴더를 지정한다. 실패 결과를 다른 판에 합산하지 않는다.
- 결과에는 게스트 로그 전체를 첨부하지 않는다. 재검증이 필요할 경우 사내 제한 저장소에 `staged.sha256`, `guest.log`, `report.raw`, `verified.json`을 함께 보관한다. 학생 번호, 토큰이나 경로가 들어 있는 외부 자료는 입력하지 않는다.
- `diagnose.py`와 `diagnostic.sh`는 이전 .54 표준판의 중단 구간을 조사할 때만 사용한다. 사전에 정한 단계, 파일명, 행 번호와 오류 유형만 수집하며 합격 증빙으로 사용하지 않는다.
- 원래 Server ZIP의 신규 설치와 .54 → .55 → .54 갱신·복귀는 별도 시험이다. ARM64는 [계정 기능 시험](../ACCOUNTS.md), x86-64는 [account_x86.py](../account_x86.py)로 확인한다. 후자의 에뮬레이터 전용 대기 시간은 단일 파일 모의 수업에 적용되지 않는다.

x86 시험을 모두 마친 뒤 전용 빌더를 정리한다. 이때 사용한 작업 경로를 그대로 지정한다.

```bash
python3.12 -ISB "$VM/x86_host.py" clean --work "$RUN/x86"
```
