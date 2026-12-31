# Ubuntu ARM64에서 R10.49.55 계정 기능 검증

합성 수업으로 일반판과 Google판을 차례로 점검한다. 첫 VM은 .55 신규 설치와 같은 경로 복원을, 두 번째 VM은 .54 → .55 업데이트와 .54 프로그램 복귀를 수행한다. VM에는 외부 네트워크, 호스트 폴더, 호스트 Docker 소켓을 연결하지 않는다. Google판도 로컬 설정만 확인한다. 실제 Google 로그인과 브라우저 레이아웃은 이 시험에 포함되지 않는다.

## 준비

Apple Silicon Mac에서 일반 계정으로 실행한다. APFS 작업 폴더, Swift 개발 도구, Python 3.12, 로컬 Linux ARM64 Docker 엔진이 필요하다. VM 한 대는 CPU 8개, 메모리 8 GiB, 가상 디스크 16 GiB를 사용한다. 기본 이미지 준비 단계에서는 Ubuntu 패키지를 내려받는다.

- 로컬 Docker에 [준비 스크립트](prepare.sh)의 고정 Ubuntu ARM64 이미지가 있어야 한다.
- `NODE`는 준비 스크립트의 SHA-256과 일치하는 `node-v26.15.1-linux-arm64.tar.gz`이다.
- `OUT`은 원본 ZIP이 든 배포 폴더들의 상위 경로다. `Autograde-Ubuntu-Field-R10.49.46`은 채점기와 검증 도구에만 쓴다. 서버는 `Autograde-Server-R10.49.54`와 `Autograde-Server-R10.49.55`의 일반판 및 Google판 Ubuntu ARM64 ZIP을 사용한다. 변경 도구는 `Autograde-Portal-Update-R10.49.55`의 ZIP을 사용한다. 모든 파일은 저장소에 기록된 해시와 대조한다.

## 실행

저장소 루트에서 `NODE`와 `OUT`을 실제 파일과 폴더의 절대 경로로 지정한다. `D`에는 새 폴더를 사용한다. 기존 시험 폴더와 심볼릭 링크를 사용하지 않는다. [검증기](accounts_verify.py)의 `INPUTS`는 검증 코드까지 포함한 설치 53개, 업데이트 57개 파일의 목록을 고정한다. 같은 리비전의 파일을 LF 줄바꿈 그대로 사용한다.

```sh
set -eu
umask 077
VM="$PWD/tests/isolated/classroom_vm"
D="$PWD/build/account55/ubuntu-vm"
mkdir -p "$PWD/build/account55"
mkdir "$D"
python3.12 -ISB "$VM/practice/prepare.py" arm64 "$D/base" --node "$NODE"
for mode in install update; do
  python3.12 -ISB "$VM/accounts.py" "$mode" "$D/base" "$D/$mode" --media "$OUT"
  python3.12 -ISB "$VM/accounts.py" "$mode" "$D/base" "$D/$mode" --media "$OUT" --verify
done
```

## 결과 판독

- `install/guest.log`와 `update/guest.log`에서 `START standard`, `CLEAN standard`, `START google`, `CLEAN google` 순서와 종료 결과를 확인한다. 오류 시 실패한 모드만 새 출력 경로로 재실행한다.
- 각 폴더의 `standard.json`, `google.json`에서 관리자 이력 복원과 시간대, 담당 교수의 이력 접근 거부(403), 60 → 100 → 60점과 이전 최고점 100을 확인한다. 업데이트에서는 중단 복구, 이전 키트 거부, 복귀 전후의 운영 도구 상태와 로그인 쿠키 범위도 확인한다.
- 두 판의 원본 결과와 로그 검증을 모두 통과해야 `verified.json`이 생성된다. `--verify`는 VM을 실행하지 않고 현재 입력, `staged.sha256`, `guest.log`, `report.raw`와 결과 파일을 다시 대조한다. 검증 후에는 각 VM의 복제 디스크 및 입력 묶음을 자동 정리한다. 별도 보관이 필요하지 않으면 두 시험이 끝난 뒤 이번에 생성한 전용 `$D/base`만 정리할 수 있다.
