# 기관 설치판 R10.49.58 · Apple Silicon에서 운영 화면과 학생 메뉴 검수

이 검사는 기관에 전달할 ZIP을 새 임시 폴더에 설치한다. 실제 Nginx, Python 서버, Next.js, Chrome, 로컬 Docker 채점기를 연결한다. 합성 수업과 계정만 사용한다. 기존 수업 데이터, 실습실 PC, 외부 Google 계정 및 외부 방화벽은 검사 범위에서 제외했다.

## 무엇을 확인하나

| 사용자 | 재현한 동작 | 합격 기준 |
|---|---|---|
| 서버 관리자 | MFA 로그인 후 `/instructor/operations` 열기 | 채점 현황, 수업 준비, 서버·백업, 실습실 기기 순서가 같고 선택한 영역으로 이동한다. 정상 서비스 4 / 4와 24시간 접수 2건을 표시한다. |
| 서버 관리자 | 페이지를 조작하지 않고 자동 갱신을 기다린 뒤 직접 새로고침 | 두 요청 모두 설치된 서버의 `/instructor/operations/status`에서 HTTP 200을 받는다. 상태 조회만으로 세션 수명이 연장되지 않고 수업 준비 점검 시각도 그대로다. |
| 인증 전 / 강의 담당 교수 / 관리자 / 로그아웃 직후 | 같은 상태 API 호출 | 각각 401, 403, 200, 401이다. 응답을 캐시에 저장하거나 새 쿠키를 발급하지 않는다. 권한이 없는 요청에 수업이나 기기 현황을 보내지 않는다. |
| 학생 | Python 웹에서 과제, 자료, 점수 화면을 차례로 열기 | 학생 메뉴와 선택 수업의 메뉴가 분리되어 보이고, 페이지가 바뀌어도 두 메뉴의 좌표와 크기가 같다. |
| 학생과 교수 | 같은 과제에 60점, 100점, 60점 순으로 제출 | 마지막 화면에 최신 60점과 이전 최고 100점이 구분된다. 성적표, ZIP, 제출 원본, 재제출 이력을 함께 대조한다. |
| 실습실 좌석 교대 모의 시험 | 로그아웃, 뒤로 가기, 탭 전환, 연결 복구 | 이전 사용자의 화면을 다시 노출하지 않고 연결을 다시 확인한다. |

관리자 화면과 Python 학생 화면은 1366, 1100, 768, 375, 320 CSS px에서 확인한다. 1100에서는 강제 색상, 320에서는 어두운 테마를 사용한다. 페이지 가로 넘침과 버튼 모서리 오차는 1px 이내, 링크 높이는 44px 이상이어야 한다. Next.js 학생 포털과 강의자 메뉴는 [별도 브라우저 검사](../../tests/isolated/check_installed_menu.py)를 함께 실행한다.

## 설치와 복구 경계

- **신규 설치**는 각 에디션의 설치 안내 화면에서 설정을 작성하고, 빈 서버에 설치한 뒤 두 번 제출한다. 원래 설치 폴더를 보존하고 같은 경로의 새 설치본에 백업을 복원한다. 세 번째 제출 직후 학생 점수 카드를 검사한다.
- **업데이트**는 기존 R10.49.57 ZIP에서 시작한다. R10.49.58로 변경한 직후 학생 점수 카드를 검사하므로 이때의 최신 점수는 100점, 이전 최고는 60점이다. 세 번째 제출 뒤 공통 이력은 60점, 100점, 60점이다. 프로그램을 .57로 되돌린 뒤에도 데이터는 보존되고 .58 전용 상태 경로는 404를 반환해야 한다.
- 외부 접속 항목의 경고는 루프백 전용 환경에서 발생한다. 실제 납품 전에는 별도로 기관망, 인증서, 실제 사용자 권한과 실습실 기기를 확인해야 한다.

## 원본 결과와 독립 대조

두 에디션에서 각각 신규 설치와 복원, 이전 버전에서 업데이트와 프로그램 복귀를 마쳤다. 중간에 프로세스가 종료되는 경우와 Next.js 스타일 파일이 누락되는 경우도 각각 두 번 복구했다. 네 시나리오를 합쳐 관리자 화면 20개와 학생 화면 60개 배치를 대조했다. 표의 시간은 각 검사 기록에 남은 소요 시간으로, 복원과 브라우저 확인, 60초 이상 대기하는 세션 검사까지 포함한다.

| 에디션 | .58 신규 설치와 백업 복원 | .57에서 .58로 업데이트 후 .57 복귀 |
|---|---|---|
| 표준 | [설치 기록](assets/ops-mac58/mac-install/standard.json) · 324.1초 | [업데이트 기록](assets/ops-mac58/mac-update/standard.json) · 341.1초 |
| Google | [설치 기록](assets/ops-mac58/mac-install/google.json) · 290.9초 | [업데이트 기록](assets/ops-mac58/mac-update/google.json) · 319.0초 |

[통합 대조 결과](assets/ops-mac58/acceptance.json)는 네 기록의 SHA-256과 설치·업데이트 파일의 지문을 담는다. [기록 검증기](../../tests/isolated/check_operations_release_receipts.py)는 이전 Mac 설치판 2개와 현행 6개 플랫폼·에디션 조합, 업데이트 ZIP 1개의 원본을 직접 읽는다. Mac에 설치한 대상은 Apple Silicon 두 에디션이다. Ubuntu 파일은 이 검사에서 지문만 대조한다. 결과 JSON은 서명이나 상용 배포 승인을 뜻하지 않는다.

## 재실행 방법

일반 사용자 계정에서 저장소 최상위 폴더로 이동한다. 점검한 환경은 macOS 27.2.1 ARM64, Python 3.12.7, Playwright 1.66.0과 Google Chrome 159.0.8154.113, Node.js 26.13.0 및 Nginx 1.31.10이다. 시험용 Python 환경에 저장소의 `dev`, `server` 의존성과 Playwright가 설치되어 있어야 한다. `node`, `docker`, `nginx`가 PATH에 있어야 하며 TCP 18080~18082를 다른 서비스가 사용하면 안 된다. 다른 설치 검사를 동시에 실행하지 않는다.

`../output`에 `Autograde-Server-R10.49.57`의 Mac 두 판과 `Autograde-Server-R10.49.58` 및 `Autograde-Portal-Update-R10.49.58` 원본 폴더 전체를 둔다. 로컬 Docker 엔진에는 아래의 ARM64 채점 이미지가 준비되어 있어야 한다.

```sh
set -eu
umask 077
py=python3.12
media="$(cd ../output && pwd -P)"
run="$(mktemp -d)"
run="$(cd "$run" && pwd -P)"
"$py" -IB -c 'from playwright.sync_api import sync_playwright'
docker image inspect --format '{{.Os}}/{{.Architecture}}' \
  docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6

mkdir "$run/mac-install" "$run/mac-update"
for edition in standard google; do
  for mode in install update; do
    "$py" -IB tests/isolated/check_operations_release.py "$mode" \
      --media "$media" --edition "$edition" --output "$run/mac-$mode/$edition.json"
  done
done
"$py" -ISB tests/isolated/check_operations_release_receipts.py \
  --evidence "$run" --server "$media/Autograde-Server-R10.49.58" \
  --update "$media/Autograde-Portal-Update-R10.49.58" --output "$run/acceptance.json"
cat "$run/acceptance.json"
```

검사기는 작업별로 새 폴더와 자체 TLS 인증서를 사용한다. 기존 결과 파일을 덮어쓰지 않는다. 실패하면 오류 종류와 파일·행 번호를 확인한 후 실패한 조합만 새 결과 경로에 다시 실행한다. 비밀번호, 세션 쿠키, MFA 코드, 학생의 화면 이미지를 결과물에 추가하지 않는다.

기록 대조만 다시 하려면 위 명령에서 마지막 검증기의 `--evidence`에 `"$PWD/docs/testing/assets/ops-mac58"`을 넣고 `--output`은 새 파일 경로로 지정한다. 이 단계는 전달 파일을 실행하지 않는다. 저장소에 포함된 검사 기준의 회귀 시험은 다음 명령으로 실행할 수 있다.

```sh
python3.12 -m pytest -q tests/unit/test_operations_release_receipts.py tests/unit/test_seat_acceptance.py
```

이번 검수에서 운영 화면 관련 40건과 이전 버전의 회귀 시험 39건이 모두 통과했다.

## macOS 내장 WebKit으로 안내 화면 점검

[오프라인 화면 모음](assets/operations58/tour/START.html)의 상단 메뉴를 따라 수업 화면, 메뉴·운영, 로그인·권한, 안내문 만들기를 차례로 열고 처음 화면으로 돌아왔다. 안내문 만들기에서는 학번·비밀번호와 Google 계정 안내를 각각 선택하고 교수자, 학생, 전산 담당자, 교수자 순으로 탭을 눌렀다. 각 단계에서 선택 표시와 실제로 보이는 본문이 일치하는지도 확인했다.

[WebKit 측정 결과](assets/ops-mac58/webkit.json)에서 **가로 넘침과 메뉴 위치·크기 변화가 모두 0px**였다. 메뉴 링크의 최소 높이는 46px였다. 320, 375, 768, 1366px 너비에 밝은 테마와 어두운 테마를 각각 적용했다. 32개 화면 배치에서 상단 메뉴로 32회 이동했고 그중 8회는 처음 화면으로 돌아가는 동작이었다. 역할별 탭은 64회 선택했다.

검사 환경은 macOS의 내장 WKWebView 22625.2.8.11.9이다. 화면 모음의 실제 HTML 메뉴를 대상으로 측정했다. 화면 안에 배치한 캡처 이미지의 버튼, 실행 중인 포털, Safari 앱, iPhone·iPad 실기기 동작은 이 검사로 보증할 수 없다. Google 계정 안내는 설명 전환만 점검했다.

[검사 코드](../../tests/isolated/check_operations_webkit.swift)는 검토한 HTML 4개의 지문을 확인한 뒤 별도 임시 폴더로 복사한 HTML과 PNG를 사용한다. HTML이 달라지면 렌더링 전에 중단한다. 개발 도구가 설치된 Mac에서 저장소 최상위 폴더에서 다음과 같이 재실행할 수 있다. Swift 6.4.2에서 같은 검사를 두 번 실행해 일치하는 결과를 얻었다.

```sh
set -eu
umask 077
trial="$(mktemp -d)"
swiftc -swift-version 6 -warnings-as-errors \
  tests/isolated/check_operations_webkit.swift -o "$trial/check-webkit"
"$trial/check-webkit" > "$trial/webkit.json"
cat "$trial/webkit.json"
```
