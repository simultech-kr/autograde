# 40명이 재제출할 때의 수업 준비 점검

**수업 준비 점검판 `e0d6c0c18db4` · 2026년 12월 30일 · Apple Silicon Mac 한 대**

[담당 교수자의 확인 순서](../operations/lesson-monitor.md) · [현장 점검 도구 2판](field-review.md) · [모의 수업 점수 대조](../guide/class-scores.html)

## 수업 중에 어떤 결과가 나왔나요?

표준판과 Google 연동판을 차례로 설치했습니다. 설치판마다 합성 수강생 40명 중 20명은 웹으로, 20명은 IDE API로 같은 Python 과제에 두 번씩 제출했습니다. **두 판 모두 80건씩 접수·채점·공개됐습니다.** 각 판에서 같은 요청 8건을 다시 보냈을 때 제출 건수는 늘지 않았습니다.

| 설치판 | 회차 | 접수 p95 | 접수 최장 | 점수 확인 p95 | 점수 확인 최장 |
| --- | --- | ---: | ---: | ---: | ---: |
| [표준판](assets/grade181/class/standard.json) | 첫 제출 | 0.452초 | 0.486초 | 33.829초 | 34.317초 |
| 표준판 | 재제출 | 0.369초 | 0.417초 | 37.456초 | 39.928초 |
| [Google 연동판](assets/grade181/class/google.json) | 첫 제출 | 0.671초 | 0.741초 | 33.990초 | 34.676초 |
| Google 연동판 | 재제출 | 0.400초 | 0.468초 | 32.004초 | 35.022초 |

각 시간은 제출 요청을 시작한 시점부터 잽니다. p95는 회차별 40건의 시간을 짧은 순서로 정렬한 뒤 38번째 값입니다. 학생이 공개 결과를 확인할 때까지의 시간에는 조회 간격과 재시도도 포함됩니다. 이미 접수번호가 나왔다면 결과가 늦어도 같은 답을 다시 보낼 필요가 없습니다.

### 관리자 점검과 학생 제출이 겹친 경우

1. 수업 시작 전에 개인 관리자 계정으로 다중 인증과 준비 상태 점검을 진행했습니다. 두 판 모두 Python 예제의 정답 100점과 오답 0점을 확인했습니다.
2. 두 번째 회차 40건이 모두 들어온 직후 관리자 점검을 요청했습니다. 두 판 모두 첫 상태 조회에서 검사 진행 중이었고, 그 직후 미채점 건이 40건이었습니다. 점검이 채점 실행 자원을 확보하지 못하자 **Python 예제를 실행하지 못했다는 경고**와 다시 점검할 시점이 표시됐습니다.
3. 담당 교수자의 수업 개요에는 시험 인증서 만료 예고에 따른 확인 필요 상태가 표시됐습니다. 관리자 세부 정보는 노출되지 않았습니다. 학생 채점 종료 후 시험 실행기가 재요청 간격을 지켜 점검을 다시 실행했습니다. 두 판 모두 정답 100점과 오답 0점을 받았습니다.

실제 수업에서는 대기열이 비면 관리자가 직접 **서버·실습실 운영 → 준비 상태 점검 → Python 3.12 예제 채점 포함**으로 다시 확인하세요. 학생별 접수 여부는 실습 교실에서 대조합니다.

### 점수와 데이터

학생 절반은 60→100점, 나머지는 100→60점이 되도록 답안을 바꿨습니다. 개인별 최신 점수, 이전 최고점, 교수자 정산의 최신·최고 기준 CSV와 ZIP에 포함된 코드를 대조했습니다. 엑셀을 다시 올리고 총점만 선택해 공개한 뒤 각 학생이 자신의 값만 보는지 확인했습니다. 백업 파일의 지문을 대조하고 `verify-backup`으로 각 판의 접수 80건을 확인했습니다. 이 시험에서 80건을 복원하지는 않았습니다.

**검증 범위** · 로컬 HTTPS, Nginx, Next.js, ASGI, SQLite와 Docker 작업자 2개를 사용했습니다. 한 장비에서 각 조합을 한 번씩 측정했습니다. 교내망의 40개 실물 좌석, 실제 Google 동의와 연동, 여러 분반 동시 이용, 다른 장비에서의 복구, 처리 시간 보증은 포함하지 않습니다. 시험 후 작업 파일 약 1.28GiB를 정리하고 사용 중인 빈 폴더를 판마다 4개씩 남겼습니다. [재실행](assets/grade181/class/reuse.json) 때 재설치 없이 기존 검증 기록이 그대로 유지됐습니다.

## 기록과 배포 파일 대조

[관련 자동 시험](assets/grade181/class-tests.json) · [신규 설치와 갱신](readiness-delivery.md)

검증한 개발 장비에서 실행합니다. 명령은 설치판과 이미 저장한 집계 기록을 읽습니다. 서버, 컨테이너와 가상 머신을 실행하지 않습니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade181"
(cd "$proof" && shasum -a 256 -c class.sha256)
shasum -a 256 -c "$proof/class-source.sha256"
media="$(cd ../output && pwd -P)"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_readiness_class.py \
  --media "$media" --records "$proof/class"
```

실제 시험은 Mac에 [이전 시험과 같은 전용 환경](gradebook-class.md#동시-제출을-다시-측정할-때)을 준비하고 설치·VM 작업이 없는 상태에서 실행합니다. `edition`을 `standard`, `google` 순서로 지정합니다. 판별로 처음 한 번만 `run=$(mktemp -d /private/tmp/aglab.XXXXXXXX)`을 실행하고 그 경로를 기록합니다. 같은 시험을 대조할 때는 원래 `run` 경로를 지정하세요.

```bash
set -eu
umask 077
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_readiness_class.py \
  --media "$(cd ../output && pwd -P)" --operator "${edition:?}" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "${run:?}/test"
```
