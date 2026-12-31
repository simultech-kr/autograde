# 40명 동시 제출과 성적 대조

**기관 검토판 `abc69d6ee0b9` · 2026년 12월 30일 · Apple Silicon Mac 한 대**

[모의 수업 점수 대조 열기](../guide/class-scores.html) · [현장 시험 순서](../operations/gradebook-delivery.md#4-실습실-검수) · [기관 도입 조건](../operations/commercial-readiness.md)

## 제출 후 얼마나 기다렸나요?

각 판을 별도로 설치하고 웹 20명과 IDE API 20명이 함께 Python 과제를 제출했습니다. 40명 모두 결과를 확인한 뒤 동시에 다시 제출했습니다. 로컬 HTTPS에서 Nginx, Next.js, ASGI, SQLite와 Docker 채점 작업자 2개를 사용했습니다. 아래 시간은 초 단위입니다.

| 설치판 | 회차 | 접수 p95 | 접수 최장 | 결과 확인 p95 | 결과 확인 최장 |
| --- | --- | ---: | ---: | ---: | ---: |
| [표준](assets/grade177/standard.json) | 첫 제출 | 0.449 | 0.498 | 31.800 | 34.741 |
| 표준 | 재제출 | 0.444 | 0.477 | 46.688 | 48.994 |
| [Google 연동](assets/grade177/google.json) | 첫 제출 | 0.697 | 0.808 | 34.912 | 36.047 |
| Google 연동 | 재제출 | 0.384 | 0.527 | 43.946 | 52.362 |

각 회차 40건을 시간순으로 정렬한 38번째 값이 p95입니다. 접수는 요청 시작부터 첫 접수 응답까지, 결과 확인은 같은 출발점에서 학생 클라이언트가 공개 점수를 읽을 때까지입니다. 결과 확인 시간에는 재시도와 조회 간격도 포함됩니다. **접수번호가 나오면 같은 답안을 다시 보내지 말고 채점 결과를 기다리세요.** 수업에서 허용할 대기 시간은 사용할 과제와 장비로 정하세요.

- 각 판에서 접수·채점·공개가 각각 80건이었습니다. 첫 제출 중 같은 요청을 다시 보낸 8건은 원래 번호로 돌아왔습니다. 40명 모두 두 번 제출한 것으로 집계됐습니다. 백업에서도 접수 80건을 확인했습니다.
- 자전거 요금 Python 예제의 두 답안을 바꿔 절반은 60→100점, 나머지는 100→60점으로 만들었습니다. 학생별 최신 결과, 이전 최고점, 교수자 현황과 최신·최고 기준의 CSV 및 ZIP 속 코드가 일치했습니다. 최신 기준 엑셀을 재등록하고 총점만 공개해 40명의 개인별 값도 대조했습니다.
- 각 판에서 두 회차를 한 번씩 측정했습니다. 두 판의 속도 차이를 비교하거나 40대 실물 PC의 성능을 보증하는 자료로 사용하지 마세요. 계정은 합성이며 실제 Google 로그인, 외부망, 좌석 교대, 다수 분반의 동시 사용과 이번 백업에서 다른 장비로 복원하는 시험은 포함하지 않았습니다.
- [현장용 점수 대조 화면](assets/grade177/browser.json)은 별도로 시험했습니다. Chrome에서 360·1366px, 두 테마, 20·40·60명 연습 명단과 실제 정산 코드가 생성한 CSV를 확인했습니다. 오류 19건, 뒤늦은 파일 읽기, 인쇄 시 좌석 정보 제외, 초기화, 외부 요청 0건을 확인했습니다. 이 중 20·60명은 화면 시험 인원입니다.

## 기록만 확인

서버와 가상 머신을 새로 만들지 않습니다. 먼저 [기관 설치 파일과 이전 검증 기록](gradebook-delivery.md#기록과-배포-파일-대조)을 대조합니다. 저장소 루트에서 다음을 실행하세요.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade177"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
.venv/bin/python -B -m pytest -q -p no:cacheprovider tests/unit/test_gradebook_class_records.py
```

[회귀 시험](assets/grade177/verified-tests.json) · [구버전 정리](../operations/build-storage.md#구버전-시험-사본을-정리했을-때)

안내 화면을 변경했을 때는 `.cache/asgi-acceptance/bin/python -IB tests/isolated/check_class_scores_page.py`만 실행해도 됩니다. 로컬 Chrome과 Playwright를 사용합니다. 스크린샷이나 정산표 원본은 보관하지 않습니다.

## 동시 제출을 다시 측정할 때

[전용 Mac의 설치 캐시와 채점 이미지](portal-connection-update.md#합성-수업-재시험)가 필요합니다. 시험 장비 한 대에서 한 판씩 진행하세요. 이전 결과가 유효하면 새 설치를 만들지 않습니다. 운영 서버를 지정하는 인자는 없습니다. 아래 명령은 표준판이며 Google 연동판은 `edition=google`로 바꿉니다.

```bash
set -eu
umask 077
edition=standard
media="$(cd ../output && pwd -P)"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
echo "$run"
"$PWD/.cache/asgi-acceptance/bin/python" -IB tests/isolated/check_gradebook_class.py \
  --operator "$edition" --media "$media" --output "$run/test" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/$edition"
cat "$run/test/summary.json"
```

시험이 통과하면 `verified.json`을 먼저 기록한 뒤 시험 설치, 합성 제출물과 이번 시험에서 만든 임시 백업을 자동 정리합니다. `summary.json`의 `scratch_removed=false`와 `retained_empty_directories=4`는 Docker가 사용 중인 빈 경로를 보존했다는 뜻입니다. 이번 두 시험에서는 잔여 작업 파일이 각각 0개였습니다. 실패하거나 중단되면 기존 경로를 보존하고 원인을 확인한 뒤 재시험합니다. 실행 중인 시험을 복제하지 마세요.
