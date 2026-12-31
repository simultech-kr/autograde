# R10.49.59 기관 설치판 검수 · Mac의 학생 점수와 운영 화면

Apple Silicon Mac에 표준판과 Google판을 각각 설치했다. 한 학생이 같은 Python 과제에 세 번 제출하는 동안 복원과 버전 변경을 거쳐도 최신 점수와 이전 최고점이 구분되는지 확인했다. 브라우저에서 보이는 메뉴와 버튼, 서버의 제출 이력, 교수자가 내보낸 성적표와 제출 원본을 함께 대조했다.

## 학생 화면의 합격 기준

| 확인 시점 | 최신 점수 | 이전 제출 중 최고점 | 확인할 내용 |
|---|---:|---:|---|
| R10.49.58에서 두 번 제출한 뒤 R10.49.59로 갱신 | 100 | 60 | 같은 과제에서 **이 수업 전체 점수 보기**와 **상태 새로고침**이 함께 보인다. |
| R10.49.59 신규 설치 후 백업을 복원하고 세 번째 제출 | 60 | 100 | 선택한 과제에서 새로고침해도 최신 점수와 이전 최고점이 뒤바뀌지 않는다. |
| 갱신한 서버에서 세 번째 제출 후 프로그램만 R10.49.58로 복귀 | 60 | 100 | 이전 화면으로 돌아가고 세 제출의 소스와 점수가 모두 남는다. |

두 설치 경로 모두 제출 순서는 **60 → 100 → 60점**이다. 갱신 시험의 첫 점검은 세 번째 제출 전에 이루어진다. 이 시점에 표시되는 100점은 최신 점수다. 프로그램을 복귀할 때 세 번째 제출이 사라지거나, 그 전에 저장한 성적으로 되돌아가면 실패다.

- **새로고침**은 Next.js 학생 포털의 과제별 점수 화면에서 직접 실행한다. 버튼을 누르면 그 과제의 조회 요청이 HTTP 200으로 끝나고 같은 두 점수가 표시되어야 한다.
- **메뉴**는 과제, 자료, 점수 페이지에서 학생 메뉴와 수업 메뉴의 위치와 크기를 대조한다. 점수 화면에서는 ‘수업 조회’ 영역 안에 두 동작이 같은 줄에 놓여야 한다. 상단 위치 차이는 1 CSS px 이내, 각 동작의 높이는 44 CSS px 이상이며 가로로 넘치지 않아야 한다.
- **화면 폭**은 1366, 1100, 768, 375, 320 CSS px로 바꿔 검사한다. 1100에서는 강제 색상, 320에서는 어두운 테마를 적용한다. 이는 Chrome의 화면 크기 모의 시험이다.

## 교수자와 서버 관리자의 합격 기준

| 작업 | 기대 결과 |
|---|---|
| 수강 신청과 등록 | 신규 설치에서 ‘발급 대기 1명 → 입력 대기 1명 → 이용 가능 1명’을 확인한다. 교수자 수업 화면의 ‘공식 제출’ 단계는 접수 0건 → 1건 → 1건으로 바뀌고 ‘최근 제출 결과 확인’이 같은 과제의 점수를 연다. |
| 운영 화면 | 관리자에게 정상 서비스 4개, 24시간 접수 2건, ‘대기 없음’이 표시된다. 대기 중인 요청이 없으면 대기 시간 안내 문자열도 비어 있다. |
| 상태 갱신 | 자동 갱신과 직접 새로고침이 모두 성공한다. 60초를 넘겨 상태 조회를 반복해도 로그인 시간이 연장되거나 수업 준비 점검 시각이 바뀌지 않는다. |
| 접근 권한 | `/instructor/operations/status`는 로그인 전과 로그아웃 후 401, 강의 담당 교수 403, 서버 관리자 200을 반환한다. 상태 응답은 캐시하지 않으며 쿠키를 새로 발급하지 않는다. |
| 업데이트 장애 | 프로그램 교체 중 프로세스 종료와 Next.js CSS 파일 누락을 각각 재현한다. 이전 프로그램과 기록이 복구되어야 한다. 잘못된 버전의 설치 파일도 거부해야 한다. |
| 데이터 보존 | 복귀 후 MFA 로그인, 세 제출의 코드·점수, 학생이 저장한 초안, 개인 자료와 다운로드 이력, 학기 성적표를 확인한다. |

## 실측 기록

표준판과 Google판의 신규 설치·복원 및 갱신·복귀 네 건이 모두 통과했다. 교체 중 중단과 CSS 누락을 각각 두 번 복구했다. 네 시험 모두 새로고침 뒤 선택한 과제의 점수가 일치했다. 표의 소요 시간에는 설치, 채점, 세션 확인 대기, 브라우저 시험, 복원 또는 복귀가 포함된다.

| 에디션 | R10.49.59 신규 설치와 백업 복원 | R10.49.58 → R10.49.59 갱신 후 R10.49.58 복귀 |
|---|---|---|
| 표준 | [설치 기록](assets/refresh-mac59/mac-install/standard.json) · 245.6초 | [갱신 기록](assets/refresh-mac59/mac-update/standard.json) · 423.2초 |
| Google | [설치 기록](assets/refresh-mac59/mac-install/google.json) · 466.2초 | [갱신 기록](assets/refresh-mac59/mac-update/google.json) · 286.0초 |

네 시험에서 관리자 화면 20개, 학생 메뉴 60개, 과제별 점수의 조회 버튼 영역 20개 배치를 대조했다.

[통합 대조 결과](assets/refresh-mac59/acceptance.json)에는 네 기록과 배포 파일의 SHA-256이 들어 있다. [설치 기록 검증기](../../tests/isolated/check_mac_refresh_receipts.py)는 R10.49.58 Mac 설치판 2개, R10.49.59 설치판 6개, 갱신 ZIP 1개를 읽어 지문을 대조한다. 이 시험에서 설치한 대상은 Mac ARM64 두 에디션이다. Ubuntu 설치판은 이 절차에서 파일 지문만 확인한다.

**시험 범위**는 임시 합성 계정과 수업, 루프백 HTTPS, 로컬 Docker 채점이다. Google판은 로컬 설정까지 확인한다. 외부 Google 계정, 학교 방화벽, 실습실 실물 좌석과 실제 학생 자료는 사용하지 않았다. 준비 점검의 외부 접속 경고는 루프백 전용 환경에서 발생한다. 납품 전 기관망·인증서와 현장 로그인을 따로 확인해야 한다. 이 기록은 배포 서명이나 상용 재배포 승인을 대신할 수 없다.

## 직접 확인하는 방법

### 기록과 ZIP 대조

저장소 최상위 폴더에서 아래 명령을 실행한다. 상위 폴더의 `output`에 두 버전의 서버 원본 폴더와 새 버전의 갱신 원본 폴더를 둔다. R10.49.58은 표준판과 Google판의 Mac ZIP 두 개가 필요하다. 이 단계에서는 배포 파일을 실행하지 않는다.

```sh
set -eu
umask 077
py=python3.12
media="$(cd ../output && pwd -P)"
run="$(mktemp -d)"
run="$(cd "$run" && pwd -P)"
"$py" -ISB tests/isolated/check_mac_refresh_receipts.py \
  --evidence "$PWD/docs/testing/assets/refresh-mac59" \
  --server "$media/Autograde-Server-R10.49.59" \
  --update "$media/Autograde-Portal-Update-R10.49.59" \
  --output "$run/verified.json"
cmp "$run/verified.json" docs/testing/assets/refresh-mac59/acceptance.json
```

`cmp`가 차이 없이 끝나야 한다. 검증기가 누락 항목, 점수 불일치, 잘못된 접근 권한, 이전 판 기록의 재사용을 거부하는지도 확인할 수 있다. 아래 회귀 시험 105건이 통과했다.

```sh
python3.12 -m pytest -q tests/isolated/test_mac_refresh_receipts.py \
  tests/unit/test_operations_release_receipts.py tests/unit/test_seat_acceptance.py
```

### 새 설치와 복귀를 재현

시험 환경은 macOS 27.2.1 ARM64, Python 3.12.7, Playwright 1.66.0, Chrome 159.0.8154.113, Node.js 26.13.0, Nginx 1.31.10, Docker Engine 28.5.2다. 위의 `py`, `media`, `run` 변수가 설정된 터미널에서 일반 사용자로 실행한다. Python 환경에 Playwright를 설치하고 `node`, `nginx`, `docker`를 실행 경로에 둔다. Docker 이미지 확인 결과가 `linux/arm64`여야 한다.

다른 프로세스가 TCP 18080~18082를 사용하면 해당 프로세스를 그대로 두고 다른 시험 시점을 선택한다. 브라우저 전경 전환을 검사하므로 네 시험을 순서대로 실행하고 도중에 Chrome을 조작하지 않는다.

```sh
"$py" -IB -c 'from playwright.sync_api import sync_playwright'
docker image inspect --format '{{.Os}}/{{.Architecture}}' \
  docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6
mkdir "$run/mac-install" "$run/mac-update"
for edition in standard google; do
  for mode in install update; do
    "$py" -IB tests/isolated/check_mac_refresh_release.py "$mode" \
      --media "$media" --edition "$edition" --output "$run/mac-$mode/$edition.json"
  done
done
"$py" -ISB tests/isolated/check_mac_refresh_receipts.py \
  --evidence "$run" --server "$media/Autograde-Server-R10.49.59" \
  --update "$media/Autograde-Portal-Update-R10.49.59" --output "$run/acceptance.json"
cat "$run/acceptance.json"
```

[설치 시험기](../../tests/isolated/check_mac_refresh_release.py)는 시나리오마다 별도의 임시 설치 폴더와 TLS 인증서를 만들며 기존 결과 파일을 덮어쓰지 않는다. 오류가 나면 실패한 에디션과 단계의 오류 유형, 파일명, 행 번호를 확인한다. 실패한 조합만 빈 결과 경로로 다시 실행하고 네 기록을 함께 대조한다. 새 실행의 소요 시간과 결과 파일 지문은 이전 기록과 달라질 수 있다. 비밀번호·쿠키·MFA 코드·학생 화면은 기록에 첨부하지 않는다.
