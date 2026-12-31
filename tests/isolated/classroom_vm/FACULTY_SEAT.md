# Ubuntu 24.04 설치판의 교수자 로그인과 수업 복원 · R10.49.57

[표준판과 Google 연동판의 설치 기록](../../../docs/testing/assets/portal57/ubuntu-install/verified.json) · [갱신과 복귀 기록](../../../docs/testing/assets/portal57/ubuntu-update/verified.json) · [이전 버전 재현](FIRST_CLASS.md)

## 무엇을 확인하는가

| 시험 | 실제로 실행한 범위 | 여기서 알 수 없는 것 |
| --- | --- | --- |
| Ubuntu ARM64 가상 장비 두 대 | 표준판·Google 연동판의 설치, 백업과 같은 경로에 복원, .56 → .57 → .56, Nginx HTTPS, Next.js, 실제 Docker 채점, MFA와 분반 권한 | 실제 학교 인증서, 외부 네트워크, 실습실 좌석과 브라우저 배치 |
| [Ubuntu ARM64](../../../docs/testing/assets/portal57/ubuntu-compact/arm64.json)와 [AMD64 에뮬레이션](../../../docs/testing/assets/portal57/ubuntu-compact/amd64.json) | 두 판 모두 오프라인 설치·빌드, 서버 모듈과 웹 구성, 가상 시계를 이용한 만료와 권한 회수 | 설치된 서비스의 실제 기동과 채점은 이 검사에서 제외 |
| [Ubuntu AMD64용 채점기](../../../docs/testing/assets/portal57/ubuntu-amd64/grading.json) | 두 통합 ZIP에 포함된 동일한 Python 서버 패키지를 Mac에서 기동하고 Linux AMD64 에뮬레이션으로 5개 제출을 채점 | Ubuntu AMD64 한 대에서 전체 서버를 설치하고 채점하는 시험, 물리 x86-64 성능 |
| 전체 AMD64 가상 장비용 [설치](../../../docs/testing/assets/portal57/ubuntu-amd64/install.json)와 [갱신](../../../docs/testing/assets/portal57/ubuntu-amd64/update.json) 준비 | 각각 57개·61개 입력의 지문과 명령 확인 | 이 단계에서는 가상 장비를 부팅하지 않는다. |

합성 계정·과제만 사용한다. Google 연동판은 설치 구성과 자체 계정의 동작을 확인한다. 실제 Google 인증과 외부 배포 승인은 별도다.

## 2026년 12월 27일 자체 시험 결과

Ubuntu 24.04.5 LTS ARM64 두 대에서 모드별 시험을 병행했다. 아래 시간은 한 판의 전체 시험에 걸린 값이다. 최초 설치 소요 시간이나 성능 기준으로 쓰지 않는다. 두 모드 모두 서비스·가상 장비가 정상 종료했고 원본 결과 디스크와 판별 기록을 다시 대조했다.

| 모드 | 표준판 | Google 연동판 | 판정기가 거절한 변형 기록 |
| --- | --- | --- | --- |
| 설치·복원 | [385.2초](../../../docs/testing/assets/portal57/ubuntu-install/standard.json) | [370.6초](../../../docs/testing/assets/portal57/ubuntu-install/google.json) | 56건 |
| 갱신·복귀 | [301.6초](../../../docs/testing/assets/portal57/ubuntu-update/standard.json) | [301.1초](../../../docs/testing/assets/portal57/ubuntu-update/google.json) | 64건 |

외부 네트워크가 분리된 장비라 관리자 화면의 외부 접속 항목은 경고였다. 나머지 준비 상태와 내부·HTTPS 경로를 확인했다. AMD64 채점기 혼합 시험은 임시 데이터베이스를 새로 만들어 한 번 더 실행했고 두 결과 파일의 바이트가 일치했다.

### 사용자에게 영향을 주는 판정 기준

- 교수자 대시보드 두 곳은 현재 경로에 연결된 JavaScript 파일에서 직접 로그아웃, 남은 시간과 세션 상태 조회를 사용해야 한다. 학생 화면에 교수자 세션 조회와 로그아웃 버튼이 섞이면 실패다.
- 로그인한 교수자의 상태를 1분 넘게 기다린 뒤 다시 조회한다. 백그라운드 조회로 접속 시간이 늘어나지 않아야 한다. 화면 비교용 값으로 연장 요청을 보내면 403, 올바른 요청 후에는 남은 시간이 1,800초로 돌아와야 한다. 로그아웃한 세션 재사용은 401이다.
- 별도 설치 검사에서 가상 시계로 만료 1초 전과 만료 순간을 대조한다. 다른 세션의 요청 검증값을 보내면 403, 유휴 시간 만료 또는 분반 권한 회수 직후 다시 조회하면 401이어야 한다.
- 새로 설치한 경우 같은 경로에 복원하고, 갱신한 경우 설치 중단과 CSS 누락에서 복구한다. 60점, 100점, 60점으로 재제출한 후 최신 60점과 이전 최고 100점을 분리하고 세 답안을 대조한다. 같은 과제의 접수는 한 명으로 계산한다.
- .56으로 프로그램만 되돌릴 때는 .57의 화면 보호 코드가 사라지고 제출·점수·MFA 설정이 유지되어야 한다. 이전 버전으로 돌아간 상태에서는 .57의 보호 기능을 기대하지 않는다.

## ARM64 시험 재현

Apple Silicon Mac 일반 계정에서 Python 3.12, Apple 개발 도구, 로컬 Linux Docker, APFS 시험 경로를 준비한다. [이미지 준비](prepare.sh)에 명시된 Ubuntu 기본 이미지와 Linux ARM64 Node.js 26.15.1 원본이 필요하다. 가상 장비당 CPU 8개, 메모리 8 GiB, 가상 디스크 16 GiB를 사용한다. 기본 이미지를 준비할 때 Ubuntu 패키지 저장소에 연결한다. 시험 중 장비에는 루프백만 제공한다.

저장소 루트에서 `OUT`을 원본 배포 자료의 상위 폴더, `NODE`를 Linux ARM64 Node.js 압축 파일의 절대 경로로 지정한다. `OUT`에는 Ubuntu용 .56과 .57 서버 두 판, .57 갱신 ZIP, 검사 의존성과 채점기를 가져올 .46 Ubuntu Field ZIP이 필요하다. 배포 자료의 디렉터리 구조와 파일 이름을 유지한다.

```sh
set -eu
umask 077
: "${OUT:?배포 자료 폴더를 지정하세요}"
: "${NODE:?node-v26.15.1-linux-arm64.tar.gz 경로를 지정하세요}"
vm="$PWD/tests/isolated/classroom_vm"
mkdir -p build
d="$(mktemp -d "$PWD/build/ubuntu-seat57.XXXXXX")"
printf '%s\n' "$d"
python3.12 -ISB "$vm/practice/prepare.py" arm64 "$d/base" --node "$NODE"
for mode in install update; do
  python3.12 -ISB "$vm/first_class.py" "$mode" "$d/base" "$d/$mode" --release 57 --media "$OUT"
  python3.12 -ISB "$vm/first_class.py" "$mode" "$d/base" "$d/$mode" --release 57 --media "$OUT" --verify
  python3.12 -ISB "$vm/first_class_negative.py" "$mode" "$d/$mode" --release 57 --output "$d/$mode/negative.json"
done
```

명령은 두 작업을 차례로 수행한다. 성공하면 전용 장비 복제본과 입력 묶음을 정리한다. 검증 후 시험용 기본 장비가 더 필요하지 않으면 방금 만든 `$d/base`만 정리한다. 중단되면 먼저 `guest.log`에서 멈춘 단계를 확인하고 원인을 해결한 후 새 실행 폴더를 사용한다. 실제 고객에게 시연할 때는 `standard.json`, `google.json`, `verified.json`, `negative.json`만 사용한다. 가상 디스크와 원시 로그에는 인증 정보가 남을 수 있다.

[신규 설치 변형](../../../docs/testing/assets/portal57/ubuntu-install/negative.json)과 [갱신 변형](../../../docs/testing/assets/portal57/ubuntu-update/negative.json) 검사는 복사한 기록에 잘못된 세션 만료·로그아웃·권한·성적·종료 결과를 넣어 판정기가 거절하는지 확인한다. 시험에 실패했다고 새 결과에 맞춰 지문을 변경하지 않는다. 앞선 .55 및 .56 시험의 도구 사본은 두 버전의 원래 입력 지문과 대조하며 실제 설치 ZIP의 코드는 바꾸지 않는다.

## 별도 CPU별 시험

아래 명령은 저장소 루트에서 위의 `OUT`, `NODE`, `vm`, `d` 값을 사용한다. `KITS`에는 [검증한 Compact ZIP 6개의 지문](../../../docs/testing/assets/compact57/SHA256SUMS)과 원본 ZIP을 둔다. `X64_NODE`에 Linux x64 Node.js 26.15.1 원본의 경로를 지정한다.

```sh
: "${KITS:?R10.49.57 Compact 디렉터리를 지정하세요}"
: "${X64_NODE:?node-v26.15.1-linux-x64.tar.gz 경로를 지정하세요}"
python3.12 -ISB tests/isolated/check_compact_ubuntu.py --architecture arm64 \
  --kits "$KITS" --node "$NODE" --output "$d/arm64.json"
python3.12 -ISB tests/isolated/check_compact_ubuntu.py --architecture amd64 \
  --kits "$KITS" --node "$X64_NODE" --output "$d/amd64.json"
for mode in install update; do
  python3.12 -ISB "$vm/account_x86.py" "$mode" --release 57 --media "$OUT" --check-inputs
done
```

AMD64 채점기 시험에는 두 판의 .57 통합 ZIP과 Linux AMD64 실행을 지원하는 로컬 Docker 엔진, containerd 이미지 저장소, Git과 uv가 필요하다. 별도 가상환경에 검사 라이브러리만 설치한다. 프로그램은 ZIP에서 꺼낸 서버 패키지로 실행하고 채점용 임시 이미지 이름은 종료 시 해제한다.

```sh
uv venv --python "$(command -v python3.12)" "$d/qa"
uv pip install --python "$d/qa/bin/python" pyjevsim==2.1.1 python-multipart==0.0.31 \
  cryptography==50.0.2 openpyxl==3.1.5 defusedxml==0.7.1
"$d/qa/bin/python" -IB "$vm/amd64_grading56.py" --release 57 --media "$OUT" --output "$d/grading.json"
cmp "$d/grading.json" docs/testing/assets/portal57/ubuntu-amd64/grading.json
```

전체 x86-64 가상 장비를 별도로 가동하려면 [실행 절차](../../../docs/testing/ubuntu-practice-56.md#미실시-범위와-다음-시험)의 설치·갱신과 재검증 명령 양쪽에 `--release 57`을 지정하고 .56·.57 서버 ZIP, .57 갱신 ZIP을 사용한다.

## 회귀 시험

아래 검사는 위 실기동과 별도로 285건이 통과했다. Python 3.12 시험용 가상환경, .55~.57의 원본 자료, 과거 설치판의 지문과 수령 도구를 사용한다. 두 판의 결과를 바꾸거나 운영 서버에서 실행하지 않는다.

```sh
export AUTOGRADE_SOURCE_TEST_KITS="$OUT"
export PYTHONPATH="$PWD:$PWD/src"
python -B -m pytest -q --tb=short \
  tests/unit/test_operations_vm_fit.py tests/unit/test_portal_intake_ubuntu.py \
  tests/unit/test_operations_vm_replacement.py tests/unit/test_classroom55_full.py \
  tests/unit/test_amd64_grading56.py tests/unit/test_account_x86.py tests/unit/test_ubuntu_seat_release.py
```
