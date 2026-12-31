# 40명 동시 제출과 수업 서버 복원 검증

**2026년 12월 30일 · 운영 이력판 `3405e7cc80d5` · Apple Silicon Mac 한 대**

표준판과 Google 연동판 모두 **제출 80건, 공개 총점 40명분, 보고서 6개 버전**을 같은 장비의 새 설치에 복원했습니다. 설치판마다 합성 학생 40명이 웹 20명과 IDE API 20명으로 나뉘어 Python 과제를 두 번 제출했습니다. 첫 회차에 같은 요청 8건을 다시 보냈고, 중복 접수는 없었습니다.

## 제출부터 점수 확인까지

| 설치판 | 회차 | 접수 p95 | 접수 최장 | 점수 확인 p95 | 점수 확인 최장 |
| --- | --- | ---: | ---: | ---: | ---: |
| [표준판](./assets/grade191/class/standard.json) | 첫 제출 | 0.561초 | 0.679초 | 34.664초 | 36.895초 |
| 표준판 | 재제출 | 0.371초 | 0.446초 | 31.696초 | 34.346초 |
| [Google 연동판](./assets/grade191/class/google.json) | 첫 제출 | 0.544초 | 0.673초 | 52.870초 | 53.224초 |
| Google 연동판 | 재제출 | 0.410초 | 0.457초 | 33.799초 | 34.916초 |

제출 요청을 시작한 시점부터 측정했습니다. p95는 회차별 40건 중 38번째로 짧은 시간입니다. 점수 확인에는 학생의 결과 조회 간격도 포함됩니다. 접수번호가 보이면 다시 제출할 필요 없이 결과를 기다리세요.

두 판 모두 재제출 40건의 채점이 남아 있을 때 관리자 화면에 Python 예제 점검을 시작하지 못했다는 경고가 표시됐습니다. 대기열이 빈 뒤 다시 점검해 정답 100점과 오답 0점을 확인했습니다. 관리자 화면과 TXT에서 통과 → 실행 자원 사용 중 → 통과 순서를 확인했고, 담당 교수자의 관리자 이력 접근은 거부됐습니다.

## 복원 후 무엇을 대조했나요?

1. 서버를 중지하고 백업 지문을 확인했습니다. 빈 설치에서 잘못된 지문으로 복원을 시도하면 중단됐습니다. 복원 연습으로 원본과 대조한 뒤 실제 복원했습니다.
2. 이전 웹 세션 40개, IDE 세션 20개와 교수자 세션이 거부됐습니다. 학생이 다시 로그인해 자신의 총점, 최신 점수와 이전 최고점을 확인했습니다. 두 제출본을 모두 내려받아 원본 80건과 비교했고 다른 학생의 코드 요청 40건은 거부됐습니다.
3. 교수자의 최신·최고점 기준 CSV와 ZIP을 각각 대조했습니다. 코드 제출 40명 중 보고서 저장 2명과 미저장 38명을 구분하고 작성자별 세 버전의 코드와 점수 연결을 확인했습니다. 복원된 서버를 다시 백업해 접수 80건과 보고서 버전 6개를 확인했습니다.

## 교수자용 오프라인 정산 대조 시험

[도구 열기](../guide/restore-check.html) · [교수자 사용 순서](../operations/history-desk.md#서버-교체-전후에-정산-내용을-대조하려면)

복원 시험의 ZIP은 작업 종료 후 정리했습니다. 별도의 두 시험을 오프라인 Chrome에서 진행했습니다.

- [합성 학생 40명](./assets/grade191/guide.json)으로 점수 CSV가 같아도 제출 코드가 바뀐 경우, 다른 분반, 같은 ZIP 재사용, 시간 역전과 정상 일치를 구분했습니다. 손상된 파일·점수표, 정산 기준 중복, 목록 누락도 확인했습니다. 밝은 테마와 어두운 테마에서 320~1366px의 6가지 너비와 3가지 상태를 조합해 36개 화면, 입력 중 취소, 새로고침과 인쇄 레이아웃을 검사했습니다.
- [임시 SQLite 수업 2명](./assets/grade191/exports.json)으로 서버의 제출물 내보내기 코드가 생성한 ZIP 14개를 읽었습니다. 공개 전후의 차이와 공개 완료 학생의 정상 일치를 구분했습니다. 미채점·미제출은 내용이 일치해도 경고를 확인했습니다. 두 시험에서 외부 요청과 브라우저 영구 저장은 관찰되지 않았습니다.

화면 변경 후에는 저장소 루트에서 아래 명령으로 대조하세요. 새 HTML을 만들려면 첫 명령에서 `--check`를 빼고 사용하지 않은 출력 경로를 지정합니다.

```bash
set -eu
page="$PWD/docs/guide/restore-check.html"
python3.12 -ISB scripts/build_restore_check.py --check --output "$page"
for test in guide exports; do
  .cache/asgi-acceptance/bin/python -IB "tests/isolated/check_restore_check_$test.py" --page "$page"
done
```

**검증 범위** · 로컬 HTTPS와 Docker 채점 작업자 2개를 사용해 설치판별로 한 번씩 측정했습니다. Google 인증은 모의 제공자를 사용했습니다. 교내망 실물 좌석과 다른 장비로의 복원, 기관 Google 계정은 현장 검증이 필요합니다. 측정 시간은 서비스 보장 수치로 사용할 수 없습니다.

## 기록만 확인

저장소 루트에서 실행합니다. [현재 입력과 설치 ZIP 대조](./assets/grade191/current.json) · [기존 결과 재사용](./assets/grade191/class/reuse.json) · [자동 시험 480건](./assets/grade191/tests.json) · [파일별 SHA-256](./assets/grade191/SHA256SUMS)

```bash
set -eu
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_history_class.py \
  --media "$(cd ../output && pwd -P)" \
  --records "$PWD/docs/testing/assets/grade191/class" --current
```

`passed=true`, `current_checked=true`, `installed_now=false`를 확인하세요. 보관한 판과 기록만 비교하려면 `--current`를 생략합니다. 두 명령 모두 서버를 시작하지 않습니다.

## 새 시험이 필요할 때

[전용 Mac의 설치 캐시와 채점 이미지](portal-connection-update.md#합성-수업-재시험)를 준비합니다. 다른 설치나 가상 서버 시험과 겹치지 않게 `edition=standard`, `edition=google` 순서로 한 판씩 실행하세요. 최초 실행에만 판별로 `run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"`를 실행하고 경로를 기록합니다. 다시 확인할 때는 같은 경로를 지정하세요.

```bash
set -eu
umask 077
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_history_class.py \
  --media "$(cd ../output && pwd -P)" --operator "${edition:?}" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "${run:?}/test"
```

완료한 시험은 같은 입력과 경로로 결과를 재사용합니다. 이번 시험에서는 임시 작업 파일을 정리하고 Docker가 사용 중인 빈 디렉터리만 판별로 4개씩 남겼습니다. 실패하거나 중단되면 원래 시험 경로를 보존하세요.
