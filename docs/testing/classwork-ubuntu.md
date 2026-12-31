# Ubuntu 24.04의 프로그램 전환과 복구 검증

[기관 전산 담당자 현장 점검](../operations/classwork-ubuntu.md) · [프로그램 갱신 절차](../operations/classwork-update.md) · [같은 설치본의 Mac 기록](classwork-update.md)

## 시험 결과와 범위

| 환경 | 대상과 결과 |
| --- | --- |
| Ubuntu 24.04 ARM64 가상 서버 | [표준판](assets/grade219/pair/standard/summary.json)과 [Google 연동판](assets/grade219/pair/google/summary.json)에서 각각 설치부터 기존 수업 갱신, 재제출, 이전 판 복귀, 재갱신과 빈 폴더 복원까지 확인했습니다. 두 가상 서버의 부팅 ID가 다릅니다. |
| Ubuntu 24.04 AMD64 에뮬레이션 | [두 판의 입력 대조](assets/grade219/amd64-preflight.json)는 통과했습니다. [표준판 첫 시험](assets/grade219/amd64-attempt.json)에서 기존 프로그램의 설치, 내부 및 HTTPS 접속, 관리자 메뉴 동작을 확인했습니다. 갱신 전 모의 채점이 중단됐습니다. Google 연동판은 실행하지 않았습니다. |
| 실물 장비·기관망 | 실제 서버의 CPU와 메모리, 좌석에서 기관 DNS·방화벽·인증서와 IDE, Google 계정 승인 및 외부 Classroom 접속은 별도 확인이 필요합니다. |

Apple Silicon에서 Ubuntu 24.04 ARM64 가상 서버를 만들었습니다. 준비 단계에서 Ubuntu 패키지를 내려받았습니다. 실제 수업 시험에는 루프백만 사용했습니다. Python 3.12, Node.js 26.15.1, Nginx, Docker Linux ARM64 채점기를 사용했습니다. 서버나 계정 정보가 없는 기본 가상 디스크에서 각 판의 전용 사본을 만들고 한 판씩 확인했습니다. 운영 데이터나 학교 계정은 읽지 않았습니다.

### ARM64에서 확인한 수업

| 단계 | 각 설치판의 결과 |
| --- | --- |
| 설치 | 기관 배포본 `3d1ca87cd4ba`에서 관리자 MFA와 분반 권한, 학생 두 명의 등록과 제출을 확인했습니다. 학생별 마감 변경 1회, 제출 2건, 보고서 2개 버전으로 시작했습니다. |
| 갱신 중단 | 더 새 백업이 있을 때 이전 백업을 거부했습니다. 기존 소스 폴더를 보관 위치로 옮긴 직후 시험 프로세스를 강제 종료했습니다. `UPD-RECOVER` 표시 후 `recover-upgrade`로 기존 소스와 Python 환경을 복구했습니다. 설정과 수업 데이터 지문, 복원 연습, 재기동과 HTTPS를 확인했습니다. |
| 보호판 갱신 | `7e38d1d20d87`로 갱신했습니다. 보호판 점검기에서 다른 설치판을 지정하면 거부했으며 올바른 판에서는 내부·HTTPS 각각 8개 경로가 통과했습니다. 갱신 전 학생 세션은 다시 인증해야 했습니다. |
| 보고서와 과제 | 제출 2건을 유지한 상태로 두 번째 학생의 보고서만 저장해 총 3개 버전이 됐습니다. 운영 화면에서 경고가 나타났고, 이전 백업은 비교와 복귀 양쪽에서 거부했습니다. 이전 보관 화면을 연 후 같은 학생의 마감을 다시 변경했을 때 보관은 HTTP 409로 거부됐고 재제출은 성공했습니다. |
| 복귀 중단 | 제출 4건, 보고서 버전 3개, 개인 마감 변경 2회인 상태에서 이번에는 복귀 과정의 소스 이동 직후 프로세스를 종료했습니다. 보호판의 원래 실행 환경으로 돌아갔고 현장 도구가 보호판을 인식했습니다. 두 번의 중단 모두 복구를 다시 실행하면 미완료 작업이 없었습니다. |
| 직전 판 복귀 | 기존 수업 기록을 그대로 유지하고 구판으로 복귀했습니다. 보호판 점검기가 이전 버전을 구별했습니다. 학생별 최신 점수는 60점과 100점, 이전 최고점은 100점과 60점입니다. 최신·최고 코드, 개인 마감, 보고서 이력과 성적표를 대조했습니다. |
| 재갱신과 새 설치 복원 | 다시 보호판으로 갱신하고 현재 판에서 새 백업을 만들었습니다. 기존 설치를 별도로 둔 뒤 빈 경로에 설치했습니다. 복원 전 기동과 지문이 다른 백업을 거부했습니다. 접수·결과·공개 각 4건의 누락·추가·변경이 없는지 비교한 후 복원했고 HTTPS, 타인 자료 접근 거절, 선택 동의 철회와 보고서 기록을 다시 확인했습니다. |

각 판에서 서버를 일곱 번 기동해 내부와 HTTPS를 확인했습니다. 세 차례 프로그램 교체 전후에 각각 44개, 47개, 49개 설정·수업 파일의 지문을 대조했습니다. 스키마 29를 유지합니다. 중단 시험은 실제 전환 도구 내부의 파일 이동 직후 시험용 프로세스만 종료했습니다. 장비 전원이나 파일 시스템 장애를 직접 재현하지 않았습니다. 경고와 거부를 확인하려고 의도적으로 오류를 일으킨 단계는 정상 흐름과 구분해 기록합니다.

### 현장 점검 화면

[넓은 화면](assets/grade219/screens/light.png) · [좁은 화면](assets/grade219/screens/dark.png) · [Chrome 결과](assets/grade219/guide.json)

각 판에서 나온 7개 결과를 브라우저에 입력했습니다. 중단 직후 구판 복구, 다른 설치판 선택, 갱신한 서버의 실제 접속, 복귀 중단 후 보호판 복구, 이전 판 복귀, 새 설치 복원 후 실제 접속, 서버 중지 후 파일 확인을 구분했습니다. HTTPS API 경로 하나가 실패한 경우만 별도의 합성 응답을 사용했습니다. 파일만 확인한 결과로는 수업 검수를 완료할 수 없습니다.

표준판 20개, Google 연동판 21개 확인란을 자동화해 저장·불러오기, 이전 판 진행 기록 거부, 최종 확인 시간 만료를 확인했습니다. 저장 기록을 불러와도 이번 시험에는 자동 체크되지 않습니다. 브라우저 시험은 항목을 직접 확인하는 기관 담당자의 서명이나 수업 개시 승인을 대신하지 않습니다. 두 테마, 8가지 너비, 두 설치판과 두 점검 범위의 조합 64개를 확인했습니다.

[회귀시험](assets/grade219/regression.json)은 487건 통과, 건너뜀 0건입니다. 이 시험에는 채점 중단 시 접수 보존과 복구, 설치본 선택 15건, 이전 세대 도구를 포함합니다. AMD64 호환성 검사에 합성한 결과는 실제 설치 횟수에 포함하지 않습니다.

## 기록 대조

보관한 시험 기록을 먼저 확인합니다. 첫 명령 묶음은 배포 자료나 가상 서버 없이 실행됩니다. 저장소 루트에서 실행하세요.

```bash
set -eu
V="$PWD/tests/isolated/classroom_vm"
U="$PWD/docs/testing/assets/grade219"
(cd "$U" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$U/source.sha256"
python3.12 -ISB "$V/check_classwork_ubuntu.py" --verify --output "$U/pair"
```

이어서 보존한 설치 원본과 갱신·점검 도구도 대조할 수 있습니다. `--verify-preflight`는 두 설치판의 시험 입력과 실행 준비 기록을 대조하며, 가상 서버를 기동하거나 설치 통과로 처리하지 않습니다.

```bash
M="$(cd ../output && pwd -P)"
(cd "$M" && shasum -a 256 -c "$U/media.sha256")
python3.12 -ISB tests/isolated/check_classwork_update.py --media "$M" --verify
python3.12 -ISB scripts/build_classwork_site.py --output "$M/Autograde-Portal-Site-Check-7e38d1d20d87" --check
python3.12 -ISB "$V/check_classwork_ubuntu.py" --verify --output "$U/pair" --media "$M"
python3.12 -ISB "$V/check_classwork_x86.py" --media "$M" --verify-preflight "$U/amd64-preflight.json"
```

실제 설치를 다시 실행하지 않고 Chrome 검사를 반복하려면 다음 명령을 사용합니다. Playwright가 설치된 QA 환경과 로컬 Chrome이 필요합니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_classwork_ubuntu_guide.py \
  --media "$M" --output "$U/pair"
```

## ARM64 시험 재현

Apple Silicon 시험 장비에서 전용 프로필, 기존 Linux 채점기, Docker, Swift 컴파일러와 Node.js 보관 파일을 사용합니다. 다른 가상 서버 시험과 겹치지 않게 하세요. `--output`은 저장해 둔 증거 경로와 분리합니다.

```bash
set -eu
umask 077
M="$(cd ../output && pwd -P)"
run="$(mktemp -d "$PWD/build/classwork-arm.XXXXXXXX")"
python3.12 -ISB tests/isolated/classroom_vm/check_classwork_ubuntu.py \
  --media "$M" --output "$run/pair" --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
```

기본 이미지 준비 직후 출력되는 `--resume` 지문을 보관합니다. 중단된 작업의 프로세스가 끝난 것을 확인한 후 동일한 경로와 입력으로 재개하려면 `--node`와 파일 경로를 `--resume`과 그 지문으로 바꿉니다. [디스크 정리](../operations/build-storage.md#보호판-ubuntu-시험) 기준을 따릅니다.
## AMD64 진행 상태

### 표준판의 첫 시험에서 중단된 지점

- 기존 `3d1ca87cd4ba` 설치와 패키지 대조, 내부와 HTTPS 접속, 관리자 설정 전환 뒤 Next.js 결과 메뉴 확인까지 진행했습니다. 새 `7e38d1d20d87`로 교체하기 전입니다.
- 확인한 구간은 `seat_lesson.py`의 `before`와 `_submissions`, 시험용 `demo_python_class.py`의 `submit`과 `submit_bundle` 호출입니다. 해당 도구는 HTTP 202로 접수번호를 받은 뒤 상태를 조회합니다. **채점 중단** 분기의 두 오류가 같은 줄에서 예외를 일으킵니다. 이 기록만으로 `worker_interrupted`와 `sandbox_execution_failed`를 구분할 수 없습니다. 커널이 기록한 `oom_kill`은 0입니다. 시간 초과나 메모리 부족으로 단정하지 않습니다.
- 진행 조회 도구는 이 시험판에 고정된 점검기 지문과 위의 예외 경로가 모두 일치해야 `submission.infra_failed`를 표시합니다. 분반명이나 계정 정보, 로그 원문은 포함하지 않습니다. 준비 기록과 중단된 기록은 `--verify`에서 완료로 인정되지 않았습니다.
- 원인을 나눌 수 있는 추가 증거 없이 같은 시험을 반복하지 않았습니다. 다음 실물 AMD64 시험에서는 모의 접수번호에 해당하는 작업자 이벤트와 격리 실행 결과를 확인한 뒤 [접수 상태별 복구 절차](python-recovery.md#상태별-조치)를 따르세요. 중단된 시험은 재현을 위해 입력 파일과 로그를 보관합니다. 운영 중인 학교 서버의 서비스·백업·학생 제출물에는 변경이 없습니다.

### 상태 조회

표준판의 설치부터 새 설치 복원까지 성공한 뒤 Google 연동판을 진행합니다. 실행한 Mac에서 다음 명령으로 [두 판의 준비 기록](assets/grade219/amd64-preflight.json)과 별도로 실행기 및 Docker의 로그 연결, 확인된 단계, 실패 수를 봅니다. 출력은 정해진 단계명과 진단 코드만 포함합니다. 실습 데이터·명령 인수·로그 원문은 표시하지 않습니다.

```bash
M="$(cd ../output && pwd -P)"
V="$PWD/tests/isolated/classroom_vm"
python3.12 -ISB "$V/classwork_progress.py" --media "$M" --json
```

| 결과 | 다음 조치 |
| --- | --- |
| `writing` | 두 프로세스가 같은 시험 로그를 사용합니다. 단계는 마지막으로 확인한 사건입니다. 로그가 한동안 갱신되지 않아도 중복 실행하지 않습니다. |
| `waiting` | 아직 시작하지 않은 시험입니다. 표준판 상태부터 확인합니다. |
| 실패 또는 상태 미확인 | 원래 프로세스 종료 여부, 실패 코드와 가장 최근 단계를 확인하고 전용 작업 폴더를 유지합니다. 같은 증상이라도 실물 서버의 문제로 단정하지 않습니다. |
| `both_verified`가 참 | 두 판의 종료와 기록을 대조했습니다. 아래 `--verify` 명령으로 미디어와 다시 대조합니다. |

출력에 `observed`가 붙은 단계는 실패 과정에서 해당 단계의 출력이 있었다는 뜻입니다. 그 단계의 성공이나 실패 원인을 확정할 수 없습니다. 설치 전 단계에서 실패했다면 운영 데이터 복구 명령을 실행할 이유가 없습니다.

```bash
python3.12 -ISB "$V/check_classwork_x86.py" --media "$M" \
  --verify --output "$PWD/build/grade219/x86"
```

검증 전용 실행기는 Ubuntu 24.04와 Node.js 24.18.0, QEMU TCG 단일 스레드와 가상 CPU 두 개로 고정했습니다. 준비 또는 진행 기록만 있으면 설치 검증이 실패해야 합니다. 다른 시험의 기록을 같은 경로로 옮기면 안 됩니다. 첫 실패의 원인을 검토하고 재시험이 필요할 때도 동일한 입력과 경로만 허용합니다. 두 번 실패하면 가상 서버를 더 만들지 말고 실물 AMD64 서버의 모의 분반에서 [점검 순서](../operations/classwork-ubuntu.md)를 수행하세요.

```bash
python3.12 -ISB "$V/check_classwork_x86.py" --media "$M" \
  --work "$PWD/build/fresh80-amd/builder3" \
  --node "$PWD/build/field82/node-v24.18.0-linux-x64.tar.gz" --preflight
```

실제 에뮬레이션이 처음 필요할 때만 마지막 `--preflight`를 `--run --output "$PWD/build/grade219/x86"`으로 바꿉니다. 실물 서버에 이 시험 전용 실행기를 설치하지 마세요.

## 현재 소스와 대조

[설치판 선택과 보관](../operations/build-storage.md#현재-개발-내용과-포털-설치본-비교)에서 두 보관본의 역할과 명령 종료값을 확인하세요. [이번 대조 결과](assets/grade219/portal-inputs.json)는 검토판 입력 506개가 일치하고 복귀용 보존판과는 추가 1개, 변경 15개 차이가 있음을 보여 줍니다. 점검 도구 [시험 15건](assets/grade219/selection.json)에서 설치·제작 입력 각각의 추가·변경·삭제, 복귀판만 일치하는 경우, 보관본 누락·변경·링크, 점검 중 파일 변경과 결과 출력을 확인했습니다.
