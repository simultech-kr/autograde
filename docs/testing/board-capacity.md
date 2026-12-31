# 40명이 동시에 제출할 때의 수업 현황판

[시간을 옮겨 보며 제출과 결과 공개 이해하기](../guide/board-capacity.html) · [현황판 사용법](../operations/course-board.md) · [자동 정리 기준](../operations/build-storage.md#동시-제출-시험)

**포털 검토판 `f199b2ad85c3`에서 일반판과 Google 연동판 모두 통과했습니다.** 각 판에서 40명이 두 번씩 제출했고, 같은 요청을 16번 더 보냈습니다. 공식 접수는 80건, 최종 제출 인원은 40명입니다. 교내망에서 학생 PC 40대가 동시에 사용할 수 있는지는 현장에서 추가로 확인해야 합니다.

## 교수자가 본 화면

| 확인 시점 | 제출 | 재제출 | 채점·공개 대기 | 최신 결과 공개 | 처리 오류 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 전원 수령 직후 | 0 | 0 | 0 | 0 | 0 |
| [첫 접수 직후](assets/seat137/standard/first.png) | 40 | 0 | 40 | 0 | 0 |
| 첫 결과 전원 공개 | 40 | 0 | 0 | 40 | 0 |
| [다시 접수한 직후](assets/seat137/standard/second.png) | 40 | 40 | 40 | 0 | 0 |
| [새 점수 전원 공개](assets/seat137/standard/published.png) | 40 | 40 | 0 | 40 | 0 |

**재제출 직후 공개 인원이 줄어드는 것은 정상입니다.** 전체 제출 인원에는 재제출한 학생도 포함됩니다. 학생별로 가장 최근에 낸 답안이 채점 중이면 대기에 집계됩니다. 첫 제출의 최고점이 새 점수를 대신하지 않습니다.

![재제출 결과를 기다리는 40명](assets/seat137/standard/second.png)

![새 점수가 모두 공개된 뒤](assets/seat137/standard/published.png)

[Google 연동판 첫 접수](assets/seat137/google/first.png) · [재제출](assets/seat137/google/second.png) · [결과 공개](assets/seat137/google/published.png)

## 측정 결과

각 칸은 초 단위 **95백분위 / 최댓값**입니다. 학생 40명의 경우 빠른 순서로 38번째 값과 가장 오래 걸린 값입니다. 두 차수의 동시 제출은 각각 40명이 같은 시점에 전송을 시작했습니다.

| 설치판 · 차수 | 전송 시작부터 접수 응답 | 서버 접수부터 점수 공개 | 전송 시작부터 학생 API에서 점수 확인 |
| --- | ---: | ---: | ---: |
| 일반판 첫 제출 | 0.423 / 0.519 | 7.977 / 8.001 | 10.283 / 11.380 |
| 일반판 재제출 | 0.423 / 0.484 | 8.062 / 8.146 | 10.562 / 10.775 |
| Google 연동판 첫 제출 | 0.535 / 0.628 | 7.961 / 8.029 | 10.423 / 10.949 |
| Google 연동판 재제출 | 0.477 / 0.519 | 8.426 / 8.486 | 11.383 / 11.775 |

- 계정 등록과 활성화는 측정 전에 순차적으로 완료했습니다. 동시 로그인부터 수령·시작 파일 확인까지 일반판은 4.258 / 4.509초, Google 연동판은 4.250 / 4.507초였습니다.
- 접수 응답은 첫 HTTP 202까지입니다. 점수 확인에는 의도한 재전송과 결과 조회 대기가 포함됩니다. 학생 포털 API와 대조한 시간은 제외했습니다. 각 구간의 백분위수는 독립적으로 계산했습니다.
- 교수자는 자동 확인을 멈추고 약 1초마다 **지금 확인**을 눌렀습니다. 클릭부터 화면·DB 대조까지 일반판은 31회에 0.112 / 0.119초, Google 연동판은 32회에 0.084 / 0.117초였습니다. 기본 자동 확인 간격은 10초입니다.
- 한 대의 Apple Silicon Mac에서 새 SQLite DB, Nginx와 로컬 HTTPS, 설치 ZIP에 들어 있는 서버와 Next.js, Docker 채점 작업자 4개, 교수자용 Chrome을 사용했습니다. 시험 과제는 부호가 있는 두 정수를 더하는 짧은 Python 프로그램입니다. 회귀시험과 같은 호스트를 사용했습니다. 학교 네트워크, 장시간 부하, 대형 답안과 다른 언어에는 별도 측정이 필요합니다.

[일반판 측정 원본](assets/seat137/standard/summary.json) · [Google 연동판 측정 원본](assets/seat137/google/summary.json)

## 정확성과 복구

1. 개인 교수자에게 분반 권한을 부여하고 명단을 등록했습니다. 합성 학생별로 새 계정을 활성화하고 학생 포털과 IDE API에서 수령 및 시작 파일을 확인했습니다. Google 연동판도 자체 계정으로 시험했습니다.
2. 첫 제출 전원 공개 후 재제출했습니다. 각 판에서 20명은 100점 → 0점, 나머지 20명은 60점 → 100점이었습니다. 두 API에서 접수 ID, 코드 지문, 최신 점수, 이전 최고점과 이전 접수 ID를 비교했습니다. 차수마다 8건을 같은 요청 키로 다시 전송해 같은 접수 ID와 지문이 반환되는지 확인했습니다. 결과 확인 후 기존 로그인 토큰과 쿠키를 다시 사용할 수 없는지도 확인했습니다.
3. 갱신 도중에는 교수자 화면 집계가 요청 전후 DB에서 확인한 범위에 드는지 검사했습니다. 재제출 중에는 첫 차수가 모두 공개됐으므로 최신 공개 인원과 재제출 인원의 합으로 두 차수의 누적 공개 건수를 계산했습니다. 각 차수가 끝날 때 학생별 접수와 최종 수치를 다시 맞췄습니다.
4. [Chrome 중단·복구 시험](assets/seat137/interruption/summary.json)에서 수동 갱신 중 창을 떠났다가 복귀하거나 인터넷 연결이 끊겼다가 복구되면 이전 집계임을 알립니다. 사용자가 멈춘 자동 확인을 유지합니다. **지금 확인**은 한 번만 갱신하며 **자동 확인 다시 시작**으로 자동 갱신을 재개합니다.
5. [회귀시험 790건](assets/seat137/regression/summary.json), [현황판 16개 화면 구성](assets/seat137/browser/summary.json), [읽기 안내 20개 구성](assets/seat137/reading/summary.json), [정리와 기록 검사 96건](assets/seat137/safety/summary.json)을 통과했습니다. [실제 Mac IDE 좌석 교대 시험](mac-course-board.md)은 이전 포털 판에서 수행했습니다. 새 판은 IDE의 HTTPS 요청을 재현한 시험입니다.

## 누적 이력이 많을 때

[SQLite 대조 기록](assets/seat137/query/summary.json)은 같은 학생 40명에게 과거 과제 10,000건과 현재 과제의 이전 시도 1,000건을 더한 뒤 비교한 결과입니다. 학생과 과제를 모두 지정해 가장 최근의 접수만 조회하고, 두 번째 접수가 있는지만 확인해 재제출 여부를 계산합니다. 같은 시각의 접수는 나중에 기록한 행이 우선입니다. 기존 인덱스와 DB 구조를 유지합니다.

| 이력 추가 후 조회 | 이전 검토판 119301c96a60 | 이번 검토판 f199b2ad85c3 |
| --- | ---: | ---: |
| 한 과제 현황 | 166,800 | 9,100 |
| 진행 과제 목록 | 166,800 | 9,100 |
| 분반 전체 진행 포함 | 329,300 | 17,200 |

같은 SQLite 3.45.3에서 100개 명령마다 진행 콜백으로 집계한 근삿값입니다. 이전과 새 조회의 반환값은 동일했습니다. 한 과제의 명령 수 감소율 약 94.5%를 HTTP 응답 시간 개선율로 해석할 수는 없습니다.

## 기록만 대조

저장소 루트에서 실행합니다. 아래 첫 명령은 설치판·화면·시험 결과·정리 기록을 대조합니다. Node.js, Docker, 브라우저를 실행하거나 설치 ZIP을 디스크에 풀지 않습니다. 다음 명령은 검토 당시 소스와 기록 파일의 변화를 확인합니다.

```sh
python3.12 -ISB tests/isolated/check_board_classroom.py --verify ../output
shasum -a 256 -c docs/testing/assets/seat137/source.sha256
(cd docs/testing/assets/seat137 && shasum -a 256 -c SHA256SUMS)
```

기준 파일은 `../output/Autograde-Portal-Review-f199b2ad85c3/candidate/portal/`에 있습니다. 식별자는 패키지 생성에 사용한 소스 스냅숏의 앞 12자리입니다. 검토용 설치판을 운영 서버에 반영하지 않았습니다.

## 변경 후 재시험

Chrome과 Playwright, pytest, 서버 의존성이 설치된 Python 3.12 환경을 활성화하세요. [현황판 시험 준비](course-board.md#변경-후-다시-시험하기)에 따라 npm 오프라인 캐시, Next.js용 Node.js, Nginx, OpenSSL, 로컬 Docker와 채점 이미지를 준비합니다. 위 두 ZIP을 그대로 재시험할 경우 아래 명령을 사용합니다. 소스가 바뀐 경우에는 새 검토판과 독립적으로 확인한 새 지문을 사용하세요.

```sh
set -eu
umask 077
trial=$(mktemp -d "$PWD/build/board-check.XXXXXXXX")
portal=../output/Autograde-Portal-Review-f199b2ad85c3/candidate/portal
python -IB tests/isolated/check_board_classroom.py \
  --archive "$portal/Autograde-Portal-standard.zip" \
  --sha256 7551e60a73a53a5b70c99dd9ccce078c7850c0a6c5a3f09f10142f0fb19f14d6 \
  --output "$trial/standard"
python -IB tests/isolated/check_board_classroom.py \
  --archive "$portal/Autograde-Portal-google.zip" \
  --sha256 bcd7cbd01de593489d4cc554acd591a633d96006f40b4c7417b075df1431ea10 \
  --output "$trial/google"
```

개별 화면과 SQL만 확인하려면 다음 세 명령 중 필요한 것만 새 작업 폴더에서 실행합니다. SQL 비교에는 이전 일반판 ZIP도 필요합니다.

```sh
set -eu
umask 077
trial=$(mktemp -d "$PWD/build/board-review.XXXXXXXX")
python -IB tests/isolated/check_board_interruption.py --media ../output --output "$trial/interruption"
python -IB tests/isolated/check_board_reading.py --media ../output --output "$trial/reading"
python -IB tests/isolated/check_board_query_cost.py --media ../output --output "$trial/query"
```
