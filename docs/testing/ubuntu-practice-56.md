# Ubuntu x86-64 배포본의 채점과 수업 복원 검증 · R10.49.56

[기관 설치 절차](../operations/classroom-56.md) · [설치판별 시험 범위](first-class-release.md) · [시험 자료 지문](assets/ubuntu-practice56/SHA256SUMS)

**2026년 12월 27일 내부 시험**에서 표준판과 Google 연동판의 Ubuntu x86-64 통합 ZIP을 각각 읽어 Python 서버 패키지와 채점기 이미지가 같은지 확인했다. 공통 서버 패키지는 Apple Silicon Mac의 Python 3.12에서, 공통 채점기는 Docker의 Linux AMD64 에뮬레이션에서 실행했다. 로컬 HTTP로 모의 수업을 열고 실제로 다섯 번 제출해 아래 결과를 얻었다.

| 제출 순서 | 수강생 | 이번 점수 | 이전 최고 | 확인한 동작 |
| --- | --- | ---: | ---: | --- |
| 1 | A | 60 | 없음 | 부분 정답과 수정 힌트 |
| 2 | A | 100 | 60 | 재제출에 새 접수번호 발급 |
| 3 | B | 60 | 없음 | A의 결과와 분리해 저장 |
| 백업·복원 후 4 | B | 100 | 60 | 복원 이전 세션을 거부하고 새 수령 코드로 제출 |
| 백업·복원 후 5 | B | 60 | 100 | 낮아진 이번 점수와 이전 최고점의 제출번호를 개별 대조 |

[서버와 이미지의 대조 결과 및 실채점 기록](assets/ubuntu-practice56/trial.json)에는 실제 학생 정보, 코드, 접수번호, 비밀번호와 기기 정보를 저장하지 않는다. `before_restore` 세 건은 순서대로 A·A·B, `after_restore` 두 건은 B의 제출이다. 채점기 콜백에서 매번 별도 접수번호와 원본 지문을 확인하고, 이전 최고점이 해당 학생의 직전 고득점 제출번호를 가리키는지 확인했다.

- 교수자는 예제 정답 100점과 오답 0점을 확인한 뒤 과제를 공개했다. 학생 B에게 A의 결과 접근을 거부했다. 학기 정산 CSV와 일괄 ZIP의 점수표 및 두 학생의 답안을 대조했고, 세 번째 학생은 미제출로 남았다.
- 백업에는 과제 1개, 제출 3건, 강의자료 1개가 포함됐다. 같은 경로에 복원하고 교수자 2단계 인증, 강의자료 재조회, 재제출을 확인했다. 수업을 보관한 뒤 파기 이전 자료가 되살아나는 복원을 거부했다.
- 출시 판단에서 **공통 구성요소의 모의 수업**으로만 집계한다. Google 인증, 브라우저, 기관 네트워크, 물리 x86-64 장비, Ubuntu에서 전체 설치·채점·복원을 이번 혼합 환경 시험에 포함하지 않았다. 두 설치판의 모든 기능을 별도로 시험했다는 의미도 아니다.

## Mac에서 공통 채점기 시험 재현

[시험 코드](../../tests/isolated/classroom_vm/amd64_grading56.py)는 지문을 확인한 [합성 수업](../../scripts/demo_python_class.py)에 복원 후 다섯 번째 제출을 추가한다. Docker Desktop의 로컬 Linux ARM64 엔진, containerd 이미지 저장소, Linux AMD64 실행 지원과 Git이 필요하다. 별도 Docker 엔진이나 플랫폼을 가리키는 환경변수가 설정돼 있으면 거절한다. 일반 계정으로 저장소 루트에서 실행한다.

```bash
set -eu
umask 077
mkdir -p build
run="$(mktemp -d "$PWD/build/amd64-qa.XXXXXXXX")"
tool="$PWD/tests/isolated/classroom_vm"
uv venv --python "$(command -v python3.12)" "$run/qa"
uv pip install --python "$run/qa/bin/python" pyjevsim==2.1.1 python-multipart==0.0.31 \
  cryptography==50.0.2 openpyxl==3.1.5 defusedxml==0.7.1
"$run/qa/bin/python" -IB "$tool/amd64_grading56.py" --media ../output --output "$run/trial.json"
cmp "$run/trial.json" docs/testing/assets/ubuntu-practice56/trial.json
```

검사용 라이브러리 설치는 사전 준비다. 캐시가 준비됐다면 `uv venv`와 `uv pip install`에 각각 `--offline`을 추가할 수 있다. 서버 패키지는 `../output/Autograde-Classroom-R10.49.56`의 두 원본 ZIP에서 꺼낸다. 운영 설치기는 사용하는 CPU와 다른 채점기의 설치를 거부한다. 이 시험은 운영 서버에 배포하지 않고 전용 Docker 시험 환경에서 임시 이름으로 같은 채점기 이미지를 불러온다. 원본의 이미지 본문, 설정, 매니페스트와 레이어는 유지하고 불러오기 목록의 이름만 바꾼다. 종료할 때 해당 임시 태그의 지문을 다시 확인한 뒤 그 태그만 제거한다.

## 전체 Ubuntu 시험 전 입력 확인

[시험 실행기](../../tests/isolated/classroom_vm/account_x86.py)에 `--release 56`을 지정한다. 생략하면 기존 .55 시험을 유지한다. 아래 두 명령은 각각 신규 설치용과 갱신용 원본 파일, 검증 코드 및 게스트 실행 순서를 확인한다. 가상 장비는 기동하지 않는다.

```bash
python3.12 -ISB tests/isolated/classroom_vm/account_x86.py install --release 56 --media ../output --check-inputs
python3.12 -ISB tests/isolated/classroom_vm/account_x86.py update --release 56 --media ../output --check-inputs
```

[신규 설치용 55개](assets/ubuntu-practice56/install.json)와 [갱신용 59개](assets/ubuntu-practice56/update.json)가 일치했다. 두 기록의 `guest_started=false`는 입력만 대조했음을 표시한다. [회귀 시험 230건](assets/ubuntu-practice56/tests.txt)은 .55·.56의 검증 코드, 잘못된 점수와 권한, 중복 집계, 기록 혼용과 Docker 임시 태그 정리 등을 점검한다. 변형한 합성 기록은 단위 시험에만 사용한다.

## 미실시 범위와 다음 시험

Ubuntu 전체 환경의 추가 시험은 아래와 같이 **별도 장비에서** 진행할 수 있다. [기존 .55 장비 준비](../../tests/isolated/classroom_vm/practice/PRACTICE55.md)에 따라 Apple Silicon Mac과 로컬 Linux Docker, Ubuntu 24.04 이미지, Node.js 26.15.1 Linux x64 원본을 준비한다. `../output`에는 .46 Ubuntu Field ZIP의 채점기 및 검사 의존성, .55와 .56의 두 판별 Server ZIP, .56 Portal-Update ZIP이 필요하다. 시험용 경로, 운영 데이터와 가상 장비 디스크를 분리한다. 준비 중 Ubuntu 패키지 서버 연결이 필요하며 실제 시험 장비에는 외부 네트워크를 연결하지 않는다.

```bash
set -eu
umask 077
: "${X64_NODE:?Linux x64 Node.js 26.15.1 tar.gz 절대 경로를 지정하세요}"
vm="$PWD/tests/isolated/classroom_vm"
mkdir -p build
run="$(mktemp -d "$PWD/build/amd64-vm.XXXXXXXX")"
printf '%s\n' "$run"
python3.12 -ISB "$vm/practice/prepare.py" amd64 "$run/base"
for mode in install update; do
  python3.12 -ISB "$vm/account_x86.py" "$mode" "$run/base" "$run/$mode" \
    --release 56 --media ../output --node "$X64_NODE"
  python3.12 -ISB "$vm/account_x86.py" "$mode" "$run/base" "$run/$mode" \
    --release 56 --media ../output --verify
done
python3.12 -ISB "$vm/x86_host.py" clean --work "$run/base"
```

실패하면 전용 실행 경로를 보존하고 해당 회차의 `guest.log`에서 중단 단계를 확인한다. 가상 장비가 완전히 종료된 뒤 마지막 정리 명령을 같은 실행 경로로 사용한다. 성공한 기록은 모드별 `verified.json`, `standard.json`, `google.json`에서 확인한다. QEMU 시험에 통과해도 실제 학교 좌석과 Google 계정, 학내 인증서, 서버 장애 복구 시간과 부하를 별도로 확인해야 한다.
