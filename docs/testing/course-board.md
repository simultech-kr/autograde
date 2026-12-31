# 수업 현황판과 교수자 인수 시험

**내부 검토판 `119301c96a60`** · [교수자 사용 안내](../operations/course-board.md) · [발표 화면](assets/seat135/browser-pages/presentation.png) · [작은 화면](assets/seat135/browser-pages/board-375.png)

이 번호는 별도 검토용 소스 번들의 커밋 앞 12자입니다. 일반판과 Google 연동판의 웹·서버 시험 결과입니다. 기존 Ubuntu 설치판 `ac34029ae9c2`의 서명·인수 기록과 구분하세요. 운영 배포를 승인하는 자료로 사용할 수 없습니다.

## 검증 결과

| 확인한 경로 | 결과와 범위 |
| --- | --- |
| [일반판](assets/seat135/standard/summary.json) · [Google 연동판](assets/seat135/google/summary.json) | ZIP별 서버·휠 대조, 별도 Next.js 빌드, 로컬 HTTPS와 Nginx, 빈 DB에서 관리자 MFA, 개인 교수자 배정과 모의 수강생 등록, 명단 불일치 복구, 과제 공개와 Python 실습. 각 8단계 통과. 두 판 모두 자체 계정 사용 |
| [개인 교수자 현황판](assets/seat135/standard/board-1366.png) | 학생 웹에서 제출 전 → 첫 제출 → 재제출 순으로 전체 제출은 0 → 1 → 1명, 재제출은 0 → 0 → 1명. IDE 수락은 0명. Docker에서 기본 Python 과제를 채점해 [60점](assets/seat135/standard/hint-375.png) → [100점, 이전 최고 60점](assets/seat135/standard/result-1366.png) 확인 |
| [브라우저와 IDE API](assets/seat135/browser/summary.json) | 별도 모의 분반 2명. 한 명이 학생 포털에서 수령 코드를 발급하고 IDE용 API로 연결·다운로드·제출. 시험용 텍스트 채점기에서 100 → 60 → 0점. 결과가 낮아져도 이전 최고로 대체되지 않음. 전체 제출 1명, 재제출 1명, 미제출 1명 |
| 화면과 실패 대응 | Chrome 320~1440px 8개 폭에 밝은·어두운 테마 적용. 첫 자동 갱신 전후 카드 위치 차이 1px 미만. 일시 정지·직접 확인·재개·발표 종료, 같은 제목과 긴 제목, HTML 텍스트, 5개 밖의 과제, 마감된 선택 과제, HTTP 503·불가능한 인원·오프라인 복구·세션 종료 확인 |
| [회귀시험](assets/seat135/regression/summary.json) | 56개 모듈, 서로 다른 790건 통과. 실패·오류·건너뜀 0건. 초기 선별 시험은 합산하지 않음 |

현황판은 교수자가 접근할 수 있는 활성 분반의 집계만 반환합니다. 주기 요청에는 학번·점수·개인별 접수 ID가 없습니다. 선택 과제 범위를 바꾸거나 세션·분반 정보가 바뀌면 기존 결과를 새 화면에 적용하지 않습니다. 자동 확인으로 로그인 시간이 연장되지 않는지, 권한 회수나 보관이 조회 도중 발생해도 재확인하는지 HTTP 시험에 포함했습니다.

## 기록만 대조

개발 저장소 루트에서 실행합니다. Python 3.12와 별도로 보관한 검토판 폴더가 필요합니다. ZIP을 풀거나 웹을 빌드하지 않습니다.

```sh
set -eu
proof=docs/testing/assets/seat135
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_course_board_records.py \
  --package ../output/Autograde-Portal-Review-119301c96a60
```

- 후보판 전체 지문은 `f32142dd16f5adda85e3ce437fedf7d8bb0d3752b1331ef3a7a95e7844e743b8`입니다. `candidate/portal/START.html`에서 판별 파일을 확인합니다. `candidate/source`는 제작팀이 보관합니다.
- `source.sha256`은 현황판 구현과 시험 입력의 변경을 감지합니다. 과거 기록을 새 소스로 다시 서명하지 않습니다. 작업 시작 시 [이전 검사](course-deadlines.md)의 가상 서버 검사 코드 세 파일(`check_publication_install.py`, `check_publication_lesson.py`, `test_publication_lesson.py`)이 이미 당시 지문과 달랐습니다. 과거 ZIP과 시험 결과 자체는 일치했습니다. 이번 시험에 그 가상 서버 결과를 합산하지 않았습니다.

## 변경 후 다시 시험하기

개인정보를 넣지 않은 전용 QA 계정에서 진행합니다. 화면이나 집계만 바꾸는 경우 아래 첫 두 시험을 사용합니다. 이전 실행의 정리 상태와 원본 지문을 먼저 확인합니다.

```sh
set -eu
qa="$PWD/.cache/asgi-acceptance/bin/python"
run=$(mktemp -d "$PWD/build/board.XXXXXXXX")
"$qa" -IB tests/isolated/check_live_course_board.py --media ../output --output "$run/browser"
"$qa" -IB tests/isolated/check_course_board_regression.py --media ../output --output "$run/tests"
```

설치 파일도 바뀌었다면 [후보판 제작 절차](first-course-release.md#다시-빌드하기)로 새 폴더를 준비합니다. 다음은 보관한 두 판을 다시 시험하는 예입니다. 새 판은 그 판의 폴더와 별도로 확인한 지문을 사용하세요. 시험용 Mac에 Node.js 24.15 이상 24.x 또는 26.x, 오프라인 npm 캐시, Nginx, OpenSSL, Chrome, Python 3.12 QA 환경, 로컬 Docker의 지정 Python 채점 이미지가 필요합니다. 이번 시험은 Node.js 26.13.0과 시험용 Nginx 1.31.10을 사용했습니다.

```sh
set -eu
qa="$PWD/.cache/asgi-acceptance/bin/python"
kit="$(cd ../output/Autograde-Portal-Review-119301c96a60/candidate/portal && pwd -P)"
run=$(mktemp -d "$PWD/build/board-kit.XXXXXXXX")
"$qa" -IB tests/isolated/check_first_course_board.py \
  --archive "$kit/Autograde-Portal-standard.zip" \
  --sha256 4cf4cc62d4844d0bfe2c1ff61224f38839a96284fd3b74e93c9d08e2ea6f726f \
  --output "$run/standard"
"$qa" -IB tests/isolated/check_first_course_board.py \
  --archive "$kit/Autograde-Portal-google.zip" \
  --sha256 b81fc9145a406eb562d7976e1f9dea265e5c79a634e0d56ad853f1ad40673857 \
  --output "$run/google"
```

각 실행은 시험 통과 후 검증 기록을 저장하고 그 실행의 임시 사본을 정리합니다. `scratch_removed=true`가 정상입니다. macOS에서는 Docker가 이미 사라진 시험 경로를 잡고 있으면 `scratch_removed=false`, `retained_empty_directories=2`로 기록하고 작업 루트와 빈 build 폴더를 둡니다. `busy_scratch`이거나 실패하면 다음 실행을 중지하고 자료를 보존합니다. 실패한 시험의 폴더를 자동으로 찾아 지우지 않습니다.

이번에 Nginx 경로를 수정한 후 기존 임시 빌드로 8단계를 통과하고 새 설치로 다시 확인했습니다. 화면 위치 계측과 모의 오류 응답을 수정했던 브라우저 시험도 재검증했습니다. 그 뒤 [후속 정리 기록](assets/seat135/cleanup/summary.json)처럼 소유자·점유·파일 목록·표준판 입력 456개와 두 판 결과를 대조하여 이 작업의 임시 파일 13,234개(논리 크기 492,745,435바이트)를 정리했습니다. 정리량은 파일 크기 합계입니다. 초기 시도와 본시험의 Docker 점유 경로 세 쌍은 빈 상태로 남겼습니다. 원래 실행의 정리 기록은 변경하지 않았습니다.

## 기관 인수 전에 남은 시험

- 좌석 A와 B의 실물 IDE를 실행해 수령·다운로드·공식 제출과 재제출, 다른 학생의 결과 접근 제한, 로그아웃·종료·재실행 후 이전 파일 삭제를 확인합니다. 웹 시험과 IDE API 시험은 서로 다른 분반에서 했습니다.
- 실제 기관망의 TLS·프록시, 강의실 부하와 장시간 장애, 백업 복원과 전환·복귀, Google 로그인 및 기관 설정을 확인합니다.
- 공급사 서명과 기관 인수 승인을 별도로 완료합니다. 이전 Ubuntu 수령 도구에 이 ZIP을 교체하여 넣지 마세요.
