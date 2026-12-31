# Ubuntu AMD64 설치 시험 상태 확인

**운영 이력판 3405e7cc80d5 · 현장 배포 보류**

Ubuntu AMD64에서 [기관 인수 자료](history-desk.md)를 확인했습니다. 설치부터 수업, 갱신, 복구까지 통과했다는 기록은 아직 없습니다. [ARM64 가상 서버의 완료 기록](history-ubuntu.md)은 따로 관리합니다.

## 진행 상태 확인

개발용 Mac의 저장소 루트에서 실행합니다. 이 명령은 가상 서버를 시작하거나 파일을 삭제하지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
python3.12 -ISB tests/isolated/classroom_vm/history_progress.py --media "$media"
```

| 표시 | 다음 작업 |
| --- | --- |
| 실행기와 Docker가 같은 로그에 연결됨 | 원래 작업을 기다립니다. 로그가 한동안 갱신되지 않아도 새 작업을 시작하지 마세요. 이 표시는 시험 성공이나 진행 속도를 보장하지 않습니다. |
| 아직 시작하지 않음 | 표준판이 끝나야 Google 연동판이 시작됩니다. 두 판을 병렬로 실행하지 마세요. |
| 실패 기록 또는 실행 상태 미확인 | 마지막 단계와 오류 분류, 원래 터미널의 종료 여부를 확인하고 같은 폴더를 보존하세요. |
| 정리 대기 | 원래 프로세스가 끝났는지 확인하세요. 재검증한 경로에서 기존 명령을 재개하면 완료 기록이 있는 판의 정리부터 진행합니다. |
| 두 판 대조 완료 | 아래 `--verify` 명령으로 두 판을 함께 대조합니다. |

기계 판독에는 `--json`을 추가합니다. 상태를 읽을 수 있어도 `both_verified`가 `false`이면 설치 완료로 처리하지 마세요. 로그의 경로·명령·계정·자유 서술 오류는 상태 출력에 싣지 않습니다.

## 첫 시험에서 확인한 사실

2026년 12월 30일 Apple Silicon에서 QEMU 단일 스레드, 가상 CPU 2개, Ubuntu 24.04 AMD64, Node.js 24.18.0으로 실행했습니다. [입력 대조](assets/grade192/preflight.json)를 통과한 뒤 표준판의 직전 버전 `e0d6c0c18db4` 설치 중 종료 코드 1, `npm failed`, `SIGSEGV`가 기록됐습니다. [설치 단계와 지문](assets/grade192/first-failure.json) · [판별 상태](assets/grade192/attempt1.json)

- 새 판으로 전환하기 전이었습니다. 이 기록으로 실물 Ubuntu 서버에서 같은 증상이 발생한다고 판단할 수 없습니다. 신규 설치 중단에 갱신 복구 명령을 적용하지 마세요.
- 당시 출력만으로는 `npm ci`와 `npm run build` 중 어느 단계에서 중단됐는지 알 수 없습니다. [진단을 추가한 시험](assets/grade192/diagnostic-preflight.json)은 두 판의 원본 ZIP, 갱신 도구, 채점기, 수업과 통과 조건을 유지합니다. 시험용 클라이언트는 실패할 때 확인한 웹 빌드 출력의 종류만 기록합니다. 가상 서버는 종료 시 커널 신호와 메모리 부족 관련 계수를 집계합니다.
- `observed.next_compile`은 빌드 출력이 관찰됐다는 뜻입니다. `kernel.web_signal_11`은 웹 프로세스에 신호가 발생했다는 뜻입니다. 각 표시만으로 원인을 단정하지 마세요. 첫 실패와 다른 버전인 [구판의 시험](readiness-delivery.md#amd64-설치-중단과-재시험)은 별도로 보존합니다.

## 두 번째 시험과 현재 조치

[두 번째 실행](assets/grade192/second-failure.json)에서 표준판의 직전 판 설치와 Python 패키지 일치 확인까지 통과했습니다. 이후 설치 점검이 종료 코드 2를 반환했습니다. HTTPS 경유 교수자 `/app`과 학생 `/app/student`가 모두 실패했습니다. 이 점검은 응답 본문과 화면 구성 파일도 검사하므로 HTTP 상태 코드만으로 원인을 판단할 수 없습니다.

[두 시도의 상태 요약](assets/grade192/attempt2.json)에 웹 프로세스 신호 11이 두 번, 메모리 부족 종료 계수는 0으로 기록됐습니다. 커널 집계는 시험 전체에 해당합니다. 특정 요청에서 신호가 발생했는지는 알 수 없습니다. 첫 시도와 둘째 시도에서 바뀐 입력은 가상 서버 초기화와 시험용 클라이언트의 진단 두 가지입니다. 두 차례 모두 새 판으로 전환되기 전에 종료됐고 Google 연동판은 시작하지 않았습니다.

**이 경로의 세 번째 시험은 중지합니다.** 두 시도 모두 전원 종료와 입력 지문을 확인했습니다. 상태 확인 명령은 양쪽 실패 기록을 다시 대조합니다. 다음 절차는 전용 실물 장비에서 수행합니다.

## 실물 AMD64에서 점검할 순서

1. 실제 수업과 분리된 Ubuntu 24.04 AMD64 장비를 사용합니다. 기관이 보유한 시험용 설치 자료와 [전용 도우미](../operations/history-desk.md)로 버전과 설치판을 확인합니다. 실사용 DB와 서명키를 시험 데이터에 넣지 마세요.
2. 갱신 시험에서는 [직전 판](../operations/portal-desk.md) 표준판의 설치와 접속부터 확인합니다. 설치 성공 후 해당 판의 현장 점검을 수행합니다. 두 포털을 확인하기 전에는 갱신하지 않습니다.
3. 설치한 서버 안에서 [포털 연결 진단](../operations/portal-health.md)을 실행해 내부·HTTPS·내부 재확인 세 단계의 결과를 남깁니다. 이 도구는 두 버전 모두 지원하며 [실물 AMD64에서의 동작은 아직 검증 전](portal-health.md)입니다. 도구를 실행할 수 없다면 아래 세 요청으로 Next.js의 직접 응답부터 확인합니다. 기본 내부 포트를 사용한 예입니다. 학교 주소로 직접 시험할 때도 인증서 검증을 유지합니다.

```bash
for route in /app/healthz /app /app/student
do
  curl --max-time 15 -sS -o /dev/null -w "$route  %{http_code}\n" "http://127.0.0.1:18082$route"
done
```

4. 내부 요청이 실패하면 먼저 Next.js 실행 상태와 해당 시각의 종료 기록을 확인합니다. 내부 요청이 정상이고 HTTPS에서만 실패하면 Nginx의 `/app` 경로와 정적 자산 전달, 인증서, 포털 점검 결과를 함께 확인합니다. HTTP 200만으로 통과 처리하지 않습니다.
5. 두 화면이 정상인 경우에만 합성 수업을 준비하고 [갱신과 복귀](operations-install.md#설치판-선택), [신규 설치 후 현장 점검](../operations/history-desk.md#수업-재개-전-확인)을 확인합니다. Google 연동판도 별도로 실시합니다. 설치판과 기종, 단계, 경로별 성공 여부, 종료 코드만 남깁니다.

## 시험 경로와 완료 판정

이 경로는 이전 시도의 검증과 성공 후 임시 사본 정리에 쓰입니다. 별도 폴더를 만들어 다시 실행하거나 기존 경로를 비우지 않습니다. 한 판의 실패 기록이 두 건이면 추가 실행이 차단됩니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
tool="$PWD/tests/isolated/classroom_vm/check_history_x86.py"
out="$PWD/build/grade192/x86"
python3.12 -ISB "$tool" --media "$media" --output "$out" --verify
```

위 명령은 완료 기록만 읽습니다. 시험을 시작하기 전에는 전용 Mac에서 준비물만 확인할 수 있습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
tool="$PWD/tests/isolated/classroom_vm/check_history_x86.py"
work="$PWD/build/fresh80-amd/builder3"
node="$PWD/build/field82/node-v24.18.0-linux-x64.tar.gz"
python3.12 -ISB "$tool" --media "$media" --work "$work" --node "$node" --preflight
```

현재 `build/grade192/x86`에는 두 차례의 실패 기록이 있습니다. `--verify`는 온전한 완료 기록이 없으므로 실패해야 합니다. `--preflight`는 원본과 환경만 확인하며 새 시험은 시작하지 않습니다. 실패 흔적을 지워 횟수 제한을 초기화하지 마세요.
