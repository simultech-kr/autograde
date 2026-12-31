# 채점 중단 시 접수와 결과 대조 · R10.49.62

[전산 담당자 사용법](../operations/queue-62.md) · [교수자·학생 안내](../operations/python-outage-action.md) · [보고서 예시](assets/queue84-page/light.png) · [정리 기준](../operations/build-storage.md)

**판정 범위는 Ubuntu 24.04 ARM64 표준판의 격리 시험입니다.** 실제 고객 장비와 실습실 좌석, Google 로그인, 외부 프록시, 그래픽 IDE를 통과한 것으로 해석하지 않습니다. 과거 릴리스와 운영 서버는 변경하지 않았습니다.

접수번호가 학생에게 전달되기 전에 응답이 끊기는 경우는 별도 [VS Code 시험](ide-receipt-85.md)에서 다룹니다. 이 문서의 채점 작업 중단과 구분합니다.

## 장애 두 종류와 교수자 승인

학생 한 명의 합성 수업을 만들고 먼저 60점, 100점으로 두 번 제출합니다. 이후 같은 과제에 답안을 새로 제출하며 두 가지 장애를 순서대로 만듭니다. 고의 중단은 네트워크 장치가 없는 일회용 Ubuntu 가상 머신 안에서만 허용합니다. 호스트의 서비스와 Docker 설정은 사용하지 않습니다.

| 관찰 시점 | 엔진이 꺼진 상태에서 업로드 | 실제 채점 컨테이너 실행 중 엔진 정지 |
| --- | --- | --- |
| 접수 | HTTP 202 | HTTP 202, 컨테이너 동작 확인 후 중단 |
| 실패 직후 | `infra_failed`, `sandbox_execution_failed` | 동일 |
| 학생 조회 | 이번 점수 미확정, 이전 최고 100 | 이번 점수 미확정, 이전 최고 100 |
| 결과 확인 | 결과 API 404, 성적 행 없음 | 동일 |
| 엔진·이미지 복귀 | 교수자 확인 전까지 중단 상태 유지 | 동일 |
| 담당 교수자가 한 번 복구 요청 | 기존 접수로 이번 60, 이전 최고 100 | 기존 접수로 이번 60, 이전 최고 100 |

실제 포털과 승인 화면의 HTTP 요청, 채점 엔진과 DB를 함께 대조했습니다. **공식 접수 4건, 중단 2건, 복구 2건**입니다. 교수자 승인 후에도 접수 시각과 접수증, 제출물 지문, 접수 건수가 유지됐습니다. 결과 API 404는 이 시험에서 아직 결과가 없는 원접수에 대해 확인한 응답입니다. 화면에 404가 보이면 무조건 중단이라고 해석하지 않습니다.

[첫 시험의 관측값](assets/engine-fault84-arm/summary.json) · [이벤트 순서](assets/engine-fault84-arm/console.json) · [작업 디스크 정리](assets/engine-fault84-arm/storage.json)

## 두 번째 설치에서 운영 도구로 추적

새로 설치한 시험 서버에서 일반 운영 계정으로 점검 도구를 실행했습니다. 각 장애 직후 별도로 관찰을 시작했습니다. 1회차의 대기열이 비었다는 결과를 다음 장애의 복구 성공으로 사용하지 않습니다.

| 관찰 | 엔진 정지 후 접수 | 실행 중 엔진 정지 |
| --- | --- | --- |
| 첫 관찰 | `engine offline` | `engine offline` |
| 엔진과 이미지 확인 후 | `interrupted ready` | `interrupted ready` |
| 교수자 확인 요청 후 | `resolved ready` | `resolved ready` |
| 최종 건수 | 추적 1, 완료 1, 공개 1, 미완료 0 | 추적 1, 완료 1, 공개 1, 미완료 0 |

두 번 다 종료 코드 0이었고 기타 오류·대기·중단 잔여 건은 없었습니다. 점검은 기관 전체 범위에서 실시했습니다. 이 관찰은 장애 때마다 복구 대상을 한 건씩 확인한 결과입니다. 40명 동시 부하는 [전용 엔진 성능 시험](engine-62.md)에서 별도로 다뤘습니다.

[점검 도구를 포함한 결과](assets/engine-fault84-arm/queue/summary.json) · [관찰 순서](assets/engine-fault84-arm/queue/console.json) · [두 번째 정리 기록](assets/engine-fault84-arm/queue/storage.json)

## 잘못된 성공 판정 방지

- 설치에 사용한 원본과 웹 빌드, 설치 정보, 실행 스크립트, 감독 프로세스가 보고한 포털·웹 PID를 확인합니다. 설정이나 실행 대상이 달라지면 집계 결과를 폐기합니다. 서비스 시작·종료, 이미지 등록, 접수·복구·성적 공개를 호출하지 않습니다.
- 한 관찰에서는 읽기 전용 SQLite 트랜잭션 한 개를 사용합니다. 스키마 28과 필요한 테이블·인덱스, DB 및 보조 파일의 경로와 소유자를 확인합니다. 기록 중인 트랜잭션을 기다리며 장기간 연결을 점유하지 않습니다. 파일 교체, 심볼릭 링크, 다중 하드 링크, 열 수 없는 DB에 대해 실패를 반환합니다.
- 포착한 접수의 학생, 과제, 수업, 접수증, 시각, 원본 지문과 크기 및 채점 기준의 일치 여부를 비교합니다. 관찰한 중단이 다음 상태로 넘어가려면 같은 접수·중단 시점의 교수자 재시도 기록이 필요합니다. 담당자 필드가 비어 있거나 기록의 수업·실패 코드가 바뀌면 중단합니다. 재시도 권한은 서버가 판단합니다.
- 채점 완료는 결과 행과 학생·제출 지문·배점, 생성 시각과 공개 상태가 서로 맞는 경우만 셉니다. 새 답안이 먼저 끝나거나 기존 결과가 사라져도 원접수의 성공으로 대체하지 않습니다. 같은 접수에 두 번 중단된 경우, 같은 시각에 새 접수가 있는 경우, 수동 공개 후 상태 전환도 시험합니다.
- 수업을 지정하지 않으면 기관 전체를 점검합니다. 최근 24시간의 일반 오류는 대기열 복구와 구분합니다. 대조할 수 없는 원접수는 정상 대기열로 간주하지 않습니다. 한 관찰의 후보와 누적 추적 대상을 각각 1,000건, 한 접수의 관찰된 중단을 64회로 제한합니다. SQLite 진행 콜백의 2초 제한은 전체 명령의 제한 시간이 아닙니다.

**남은 한계**는 관찰 사이에 이미 처리된 건, 포털 재기동을 넘는 추적, 제출물 파일 자체의 누락입니다. DB 지문 일치는 파일 내용에 대한 재검사가 아닙니다. 학생 화면이 사라진 접수증을 건너뛰거나 IDE가 전송 응답을 잃는 상황에서는 이번 결과를 이전 결과로 추정하면 안 됩니다. 이 별도 점검 도구는 해당 클라이언트 코드를 바꾸지 않습니다. 담당자가 원접수와 백업을 먼저 대조해야 합니다.

## 보고서와 저장 비용

[화면 시험](assets/queue84-page/summary.json)은 합성 데이터와 Chromium으로 진행했습니다. 밝은 화면과 어두운 화면, 320~1,366px 8개 너비, 18개 상태의 288개 조합에서 가로 넘침과 잘림을 확인했습니다. 휴대폰 터치 조건 두 건과 A4 단면 네 건도 검사했습니다. [휴대폰 화면](assets/queue84-page/dark.png)처럼 보고서에 학생·수업 식별자와 점수는 표시하지 않습니다. 외부 요청 없이 열립니다. 실제 보조기기 인증은 별도입니다.

**최종 통합 회귀시험 1,367건**이 통과했습니다. Python 1,253건과 Node.js 114건이며 대기열·교수자 복구·시험 검증기 247건을 포함합니다. 검증한 묶음마다 작업 사본을 정리했습니다. 최종 회귀시험은 3,322,006,167바이트, 두 격리 시험은 합쳐서 35,172,189,841바이트를 정리했습니다. 수치는 해당 작업에서 정리한 일반 파일의 논리 크기이며 디스크 여유의 실측 변화는 [정리 내역](../operations/build-storage.md)에서 구분합니다.

[도구 대조 결과](assets/queue84/program.json) · [통합 회귀시험](assets/queue84/regression.json) · [저장 공간 기록](assets/queue84/storage.json) · [이 단계의 입력 지문](assets/queue84/sources.json) · [증빙 지문](assets/queue84/SHA256SUMS)

## 개발 장비에서 재검증

저장소 루트에서 Python 3.12로 실행합니다. `media`는 보관된 원본 배포 폴더입니다. 표준판 교체 도구의 원본 ZIP, 기존 전용 엔진 도구와 독립 확인한 기준 지문이 필요합니다. 이미 발행한 프로그램은 `--check`로만 비교합니다.

```sh
media="$(cd ../output && pwd -P)"
queue="$media/Autograde-Queue-R10.49.62.pyz"
vm=tests/isolated/classroom_vm/practice
records=docs/testing/assets/engine-fault84-arm
python3.12 -ISB scripts/build_queue84.py --media "$media" --output "$queue" --check
python3.12 -ISB "$vm/engine_fault84.py" "$records" --replay
python3.12 -ISB "$vm/engine_fault84_queue.py" "$records/queue" --replay
```

신규 빌드는 `--output`을 빈 전용 폴더 안의 동일 파일명으로 지정하고 `--check`를 생략합니다. [묶음별 회귀시험](ubuntu-station-62.md#회귀시험과-자동-정리)으로 재조립 결과와 누락·변경 시 보존 동작을 검사합니다. Chromium·Playwright를 준비한 개발 환경에서는 아래 명령으로 보고서 검사를 재현할 수 있습니다.

```sh
run="$(mktemp -d "$PWD/build/queue-check.XXXXXXXX")"
python3.12 -IB tests/isolated/check_queue84_page.py --output "$run/page"
```

### 격리 환경에서 다시 재현할 때

Apple Silicon 호스트의 [전용 엔진 시험 전제](engine-62.md)를 갖춘 다음에만 실행합니다. 이전 `--replay` 명령의 변수를 유지합니다. 새 가상 머신과 원본 설치 키트를 만들 디스크 여유를 먼저 확인하세요. 실행 중인 장비에서 엔진을 중지하는 시험이 아닙니다.

```sh
engine="$media/Autograde-Engine-R10.49.62/Autograde-Engine-R10.49.62.pyz"
node="$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
area="$PWD/build/engine-fault84-arm"
mkdir -p -m 0700 "$area"
trial="$(mktemp -d "$area/queue.XXXXXXXX")" && rmdir "$trial" &&
python3.12 -ISB "$vm/engine_fault84_queue.py" "$trial" \
  --node "$node" --media "$media" --engine "$engine" --queue "$queue" &&
python3.12 -ISB "$vm/engine_fault84_queue.py" "$trial" --verify
```

한 회차가 끝나면 원본과 증빙을 다시 읽고 검증된 임시 디스크와 복사본을 정리합니다. 중단되면 전용 작업 경로와 로그를 보존합니다.
