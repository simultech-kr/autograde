# Ubuntu ARM64에서 첫 수업 설치와 갱신 시험하기

Ubuntu x86-64 표준판은 [별도 에뮬레이션 시험](../../../docs/testing/classroom-62.md#ubuntu-x86-64-신규-설치)을 참조한다. ARM64에서 성공한 설치·복원 검사를 x86-64 결과로 대체하지 않는다.

현장 점검 도구 자체는 [통합 설치와 동시 제출 시험](../../../docs/testing/ubuntu-station-62.md#개발-환경에서-재현하기)의 `practice/station62.py`로 확인한다. 전용 가상 머신에서 발행한 원본을 실행한 뒤 `--verify`로 다시 읽는다. 소스 기반 신규 설치 시험과 결과가 섞이지 않도록 서로 다른 새 경로를 지정한다.

R10.49.62의 [신규 설치와 원본 분리 후 복원](../../../docs/testing/classroom-62.md#ubuntu-arm64에서-원본을-분리한-복원)은 `fresh_arm64.py`로 실행한다. 통합 ZIP으로 빈 장비에 바로 설치한다. 검사 전후의 입력과 원시 기록이 일치하고 판별 오류 사례가 모두 거절돼야 복제 디스크와 입력 묶음을 정리한다. 결과를 다시 확인하고 기본 디스크가 그대로일 때만 전용 준비 폴더도 지운다.

기존 .61 서버의 [두 판 갱신·복귀와 40명 시험](../../../docs/testing/ubuntu-receipt-62.md#검증-환경에서-재현하기)을 순서대로 실행하려면 `ide_rehearsal.py --release 62`를 사용한다. 각 회차를 검증한 뒤 복제 디스크와 입력 묶음을 정리한다. 마지막으로 기본 디스크까지 정리할 때 파일 크기와 디스크 여유 변화를 따로 표시한다. 두 도구 모두 `--verify`는 읽기 전용이다.

R10.49.61은 [설치·갱신·40명 시험을 한 번에 실행하는 방법](../../../docs/testing/ubuntu-ide-61.md#개발-환경에서-재현)을 사용한다. [전용 실행기](ide_rehearsal.py)는 세 시험을 순차적으로 진행하고 검증 뒤 새로 만든 임시 원본까지 정리한다. 아래 절차는 기존 평가판의 재현용이다.

기관용 R10.49.56 서버 ZIP을 빈 Ubuntu 24.04 ARM64 가상 장비에 설치하고, 기존 R10.49.55에서 갱신한 경우와 비교한다. 두 경우 모두 표준판과 Google 연동판에서 모의 학생의 제출과 채점 결과를 확인한다.

| 실행 모드 | 확인할 결과 |
| --- | --- |
| `install` | R10.49.56에 분반과 계정을 만들고 제출한다. 백업을 만든 뒤 같은 경로에 재설치해 복원한다. 계정 권한과 과제, 최신 접수 수, 이전 최고점이 유지되고 이전 IDE 세션이 폐기되어야 한다. |
| `update` | R10.49.55에서 두 번 제출하고 R10.49.56으로 갱신한다. 작업 중단 및 스타일 파일 누락에서 복구하고 학생이 재제출한 뒤 프로그램을 .55로 되돌린다. .56 전용 화면 표시가 사라지고 재제출과 점수 이력이 남아야 한다. |

두 모드 모두 .56 화면에서 과목·분반 표시 위치, **접수 1건**, 과제별 결과로 가는 링크를 인증된 HTTPS 응답에서 확인한다. 같은 과제에 여러 번 제출해도 개요에는 학생별로 한 번만 집계된다. 점수는 60점, 100점, 60점 순이고 최종 이전 최고점은 100점이다. 일반 교수자는 관리자 권한 이력을 열 수 없어야 한다.

### 기록을 해석할 때

내부 주소와 VM 안의 HTTPS 프록시를 통해 각각 8개 경로를 확인한다. 외부 네트워크가 없는 시험이므로 관리자 화면의 외부 접속 점검에는 경고가 표시될 수 있다. 실제 학교에서 같은 경고가 보이면 수업 전에 다른 좌석에서 학생 포털과 채점 API가 열리는지 별도로 확인한다.

### 2026년 12월 27일 실행 결과

Ubuntu 24.04.5 LTS ARM64, Linux 6.8, Python 3.12.3, Node.js 26.15.1, Docker 29.1.3을 사용했다. 두 모드를 서로 다른 VM에서 병행하고, 각 VM 안에서는 두 판을 차례로 실행했다. 시간은 각 판의 검사 프로그램이 잰 값이며 가상 장비 준비 시간을 제외한다.

| 모드 | 표준판 | Google 연동판 | 결과 검증 | 잘못된 기록 거절 |
| --- | --- | --- | --- | --- |
| 신규 설치·복원 | [339.9초](../../../docs/testing/assets/portal56/ubuntu-install/standard.json) | [293.3초](../../../docs/testing/assets/portal56/ubuntu-install/google.json) | [통과](../../../docs/testing/assets/portal56/ubuntu-install/verified.json) | [35건](../../../docs/testing/assets/portal56/ubuntu-install/negative.json) |
| 갱신·복귀 | [241.7초](../../../docs/testing/assets/portal56/ubuntu-update/standard.json) | [241.8초](../../../docs/testing/assets/portal56/ubuntu-update/google.json) | [통과](../../../docs/testing/assets/portal56/ubuntu-update/verified.json) | [43건](../../../docs/testing/assets/portal56/ubuntu-update/negative.json) |

## 준비

Apple Silicon Mac의 일반 계정에서 APFS 작업 공간, Python 3.12, Swift 개발 도구와 로컬 Linux ARM64 Docker 엔진을 준비한다. VM 한 대는 가상 CPU 8개, 메모리 8 GiB, 가상 디스크 16 GiB를 사용한다. 아래 명령은 자원 사용량을 줄이기 위해 한 번에 한 대만 실행한다.

1. [준비 스크립트](prepare.sh)에 고정된 Ubuntu ARM64 기본 이미지와 `node-v26.15.1-linux-arm64.tar.gz`가 있어야 한다. 최초 VM 이미지 준비는 Ubuntu 패키지 저장소에 연결한다. 설치·갱신 시험 중인 VM에는 외부망, 호스트 폴더, 호스트 Docker 소켓을 연결하지 않는다.
2. `OUT` 아래에 `Autograde-Server-R10.49.55`와 `Autograde-Server-R10.49.56`의 표준판 및 Google 연동판 Ubuntu ARM64 ZIP, `Autograde-Portal-Update-R10.49.56`의 갱신 ZIP을 둔다. 원본의 파일명과 디렉터리 구조를 유지한다.
3. `Autograde-Ubuntu-Field-R10.49.46`의 원본 ZIP도 같은 경로에 둔다. 이 파일에서는 오프라인 검사 환경과 채점기만 꺼낸다. 실제 서비스는 위의 기관용 ZIP을 사용한다.

## 실행

저장소 루트에서 `NODE`와 `OUT`을 위 파일과 폴더의 절대 경로로 지정한다. 기존 운영 폴더를 사용하지 않는다. 시험 명령은 새 비공개 폴더를 만든다.

```sh
set -eu
umask 077
: "${NODE:?Linux ARM64 Node 압축 파일의 절대 경로를 지정하세요}"
: "${OUT:?기관 배포 자료의 상위 폴더를 지정하세요}"
VM="$PWD/tests/isolated/classroom_vm"
mkdir -p "$PWD/build"
D="$(mktemp -d "$PWD/build/first-class-arm64.XXXXXX")"
printf '%s\n' "$D"
python3.12 -ISB "$VM/practice/prepare.py" arm64 "$D/base" --node "$NODE"
for mode in install update; do
  python3.12 -ISB "$VM/first_class.py" "$mode" "$D/base" "$D/$mode" --media "$OUT"
  python3.12 -ISB "$VM/first_class.py" "$mode" "$D/base" "$D/$mode" --media "$OUT" --verify
  python3.12 -ISB "$VM/first_class_negative.py" "$mode" "$D/$mode" --output "$D/$mode/negative.json"
done
```

## 결과 판단과 정리

- [준비 도구](first_class.py)는 설치 시 55개, 갱신 시 59개 입력의 해시 목록을 [판정 기준](first_class_verify.py)과 대조한다. 다르면 원본 배포 파일, 검사 소스와 줄바꿈을 확인한다. 새 결과에 맞춰 검증값을 수정하지 않는다.
- `guest.log`에서 표준판과 Google 연동판 각각의 시작과 종료를 확인한다. 모드별 `verified.json`은 결과 디스크, 개별 보고서, 서비스 종료와 VM 정지 기록이 모두 일치해야 생성된다. `--verify`는 다시 부팅하지 않고 현재 입력과 결과 전체를 대조한다.
- [거절 시험](first_class_negative.py)은 원본을 바꾸지 않고 복사본에서 중복 접수 집계, 최고점 손실, 계정 권한 오류, 불완전한 복원이나 종료 등 잘못된 결과도 거절하는지 확인한다.
- 설치·갱신에 실패하면 해당 모드의 로그와 원본을 보존하고 원인을 해결한 뒤 새 경로에서 다시 시험한다. 정상 종료한 각 모드의 복제 디스크와 입력 파일은 자동 정리된다. 두 모드가 끝나면 전용 시험 폴더의 `base`만 별도로 정리할 수 있다.
- 외부 전달 시 검증한 `standard.json`, `google.json`, `verified.json`, `negative.json`만 사용한다. 계정 정보가 포함될 수 있는 원시 로그와 가상 디스크는 공개하지 않는다. 이 시험은 외부 Google 계정 인증, 실제 실습실 장비, 브라우저 배치, 외부 배포 승인을 포함하지 않는다.
