# Ubuntu 24.04 설치판 검증 · R10.49.58

[동시 제출 결과 화면](assets/ops-linux58/index.html) · [전체 기록 지문](assets/ops-linux58/SHA256SUMS) · [설치와 복원](assets/ops-linux58/install/verified.json) · [갱신과 복귀](assets/ops-linux58/update/verified.json) · [이전 버전](../../tests/isolated/classroom_vm/FACULTY_SEAT.md)

2026년 12월 27일 Ubuntu 24.04.5 LTS ARM64 두 대에서 표준판과 Google 연동판을 설치하고, Nginx HTTPS 경로로 관리자·교수자·학생의 권한과 과제 점수를 확인했다. 설치와 갱신은 서로 다른 가상 장비에서 실행했다. 합성 계정과 과제를 사용했다.

## 사용자별 확인 결과

| 확인한 동작 | 통과 기준과 관찰값 |
| --- | --- |
| 관리자 운영 현황 조회 | `GET /instructor/operations/status`는 관리자 200, 일반 교수자 403, 익명·로그아웃 후 401이었다. 거절 응답에 기기·세션·수업 상태가 포함되지 않았다. |
| 공용 실습실의 로그인 유지 | 상태를 읽어도 쿠키를 다시 발급하지 않았고 응답에는 `no-store`가 있었다. 60초 후 다시 읽자 남은 시간이 60초 이상 줄었고 수업 준비 점검 시각은 그대로였다. 위조 방지 토큰 검증에 실패하면 403, 정상적으로 연장하면 1,800초를 반환했다. |
| 학생의 메뉴와 점수 | 학생 결과 페이지에서 학생 메뉴와 수업 메뉴가 분리되고 내 수업·내 계정으로 이동하는 링크가 있음을 확인했다. 설치 검사에서 실습 과제 → 학습 자료 → 내 점수 순서와 현재 위치도 확인했다. |
| 복원·갱신 후 재제출 | 갱신 직후 최신 100점·이전 최고 60점을 확인했다. 60점으로 다시 제출한 뒤 최신 60점·이전 최고 100점으로 구분했다. 같은 학생의 세 제출은 접수 인원 한 명으로 계산했다. |
| 프로그램 복귀 | 설치 도중의 중단과 CSS 파일 누락에서 복구했다. .57로 되돌린 뒤 새 운영 현황 경로는 404, 기존 수업 메뉴는 이전 동작으로 돌아왔다. 세 답안·점수·자료·초안·MFA 설정은 유지됐다. |

다음 시간은 각 판의 전체 시험에 걸린 시간이다. 최초 설치 시간이나 수업 중 응답 시간을 뜻하지 않는다. 오류 기록 시험에서는 원본 사본에 권한·점수·로그아웃·종료 상태 등의 오류를 넣고 판정기가 거부하는지 확인했다.

| Ubuntu ARM64 실기동 | 표준판 | Google 연동판 | 거부한 오류 기록 |
| --- | --- | --- | --- |
| .58 설치 → 백업 → 같은 경로에 복원 | [392.4초](assets/ops-linux58/install/standard.json) | [373.0초](assets/ops-linux58/install/google.json) | [78건](assets/ops-linux58/install/negative.json) |
| .57 → .58 갱신 → .57 복귀 | [308.1초](assets/ops-linux58/update/standard.json) | [309.2초](assets/ops-linux58/update/google.json) | [86건](assets/ops-linux58/update/negative.json) |

최초 설치 검증에서 실행 중이던 호스트 검사기가 파일 수를 과소 집계해 판정을 중단했다. 새 모듈 두 개가 소스에 한 번, 설치 패키지에 한 번씩 추가되어 .57보다 네 개 늘어난 사실을 ZIP 목록과 별도 설치 결과에서 대조했다. 예상 개수를 바로잡아 완료된 장비의 원본 결과 디스크와 로그를 다시 검증했다. .57 설치와 갱신에서도 일부 결과를 제거한 사본으로 재생성해 원본과 일치함을 확인했다.

## 두 차례 동시 제출과 점수 확인

[설치판·인원별 대기열과 소요 시간 비교](assets/ops-linux58/index.html) · [20명 기록](assets/ops-linux58/capacity/verified.json) · [40명 기록](assets/ops-linux58/capacity40/verified.json) · [비교 화면 확인](assets/ops-linux58/screen/report.json)

이전 .57 시험은 Mac에서 서버를 실행했다. 이번 .58 시험은 Ubuntu 가상 장비 안에서 서버를 실행했다. 서버와 채점 환경이 달라 측정값의 차이를 버전 변경의 효과로 해석할 수 없다. 아래는 같은 .58 배포판의 수업 규모별 실측치다.

20명이 동시에 제출한 회차에서 가장 늦은 점수 확인은 **30.712초**, 40명은 **78.393초**였다. 40명 시험에서 제출 접수 응답의 p95는 최대 3.371초였고, 서버가 접수한 뒤 작업자가 채점을 시작하기까지의 대기 p95는 최대 54.887초였다. 수업 시간에 즉시 피드백이 필요하다면 같은 과제와 장비에서 작업자 수를 달리해 대기 시간을 다시 측정하는 것이 좋다.

| 판과 인원 · 회차 | 접수 p95 | 공개 p95 | 확인 p95 | 최장 확인 | 최대 대기 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [표준판 · 20명 · 첫 제출](assets/ops-linux58/capacity/standard.json) | 1.545 | 28.145 | 30.587 | 30.712 | 16건 |
| [표준판 · 20명 · 재제출](assets/ops-linux58/capacity/standard.json) | 1.735 | 27.068 | 28.771 | 29.865 | 16건 |
| [Google 연동판 · 20명 · 첫 제출](assets/ops-linux58/capacity/google.json) | 1.295 | 24.811 | 26.335 | 26.561 | 16건 |
| [Google 연동판 · 20명 · 재제출](assets/ops-linux58/capacity/google.json) | 1.513 | 24.255 | 26.558 | 26.710 | 16건 |
| [표준판 · 40명 · 첫 제출](assets/ops-linux58/capacity40/standard.json) | 3.371 | 53.823 | 57.422 | 58.615 | 36건 |
| [표준판 · 40명 · 재제출](assets/ops-linux58/capacity40/standard.json) | 2.927 | 57.038 | 59.979 | 61.160 | 36건 |
| [Google 연동판 · 40명 · 첫 제출](assets/ops-linux58/capacity40/google.json) | 3.067 | 60.646 | 78.120 | 78.393 | 36건 |
| [Google 연동판 · 40명 · 재제출](assets/ops-linux58/capacity40/google.json) | 2.807 | 57.043 | 59.845 | 61.113 | 36건 |

단위는 초다. 접수는 학생 요청부터 HTTP 202 응답까지, 공개는 서버 접수 시각부터 결과 공개 시각까지, 확인은 학생 요청부터 해당 접수 번호와 점수가 학생 포털 응답에 함께 나타날 때까지다. p95는 빠른 순서로 정렬한 20명 중 19번째, 40명 중 38번째 값이다. 구간별 값은 서로 더하지 않는다. 최대 대기는 0.25초 간격으로 관측한 접수·대기 건수다.

**40명 첫 제출의 점수 확인 지연**

Google 연동판의 공개 p95는 60.646초, 확인 p95는 78.120초였다. [포털 점수 조회 주기](../../web/src/features/student/scoreboard.ts)와 [모의 학생의 조회 주기](../../tests/isolated/portal_active_results.py)는 접수 후 첫 1분 동안 채점 중이면 1초, 그 외에는 3초마다 확인한다. 1분이 지나면 15초마다 확인한다. 공개 시점과 다음 조회 사이에 추가 대기가 생길 수 있다. 두 p95가 같은 학생을 가리키는 것은 아니므로 그 차이 전체를 조회 주기의 영향으로 볼 수 없다.

### 무결성과 측정 조건

1. 인원수별로 새 가상 장비를 준비하고 두 판을 차례로 설치했다. 각 판의 Server ZIP, 내장 Compact ZIP, 서버와 시험 클라이언트가 사용하는 wheel 지문을 대조했다. [장비 확인 코드](../../tests/isolated/check_fast_classroom_upgrade.py)는 Ubuntu 24.04·aarch64 환경과 로컬 Docker 이미지의 `linux/arm64` 일치를 요구한다. [채점기 고정값](../../scripts/faculty_live.py)은 `457e0286fc13…`이다.
2. 관리자 MFA 인증 후 준비용 학생 한 명이 먼저 두 번 제출했다. 준비용 학생은 측정 인원과 집계에서 제외했다. 측정 대상은 모두 개별 학번으로 로그인해 과제 파일을 받았다. 각 회차에 20명 또는 40명이 동시에 제출 요청을 보냈다. 채점기 네 개가 처리했다.
3. 표준판과 Google 연동판 각각 20명과 40명씩 두 번 제출해 총 **240건을 접수하고 240건을 공개**했다. 다섯 명 중 한 명의 요청을 회차마다 다시 보내 총 48건이 같은 접수로 처리되는지 확인했다. 별도 중복 제출은 없었다. 학생의 요청 제한과 혼잡으로 인한 재시도는 0건이었다.
4. 인원수별로 절반은 60점에서 100점, 절반은 100점에서 60점으로 바뀌었다. 최신 점수와 이전 최고점을 대조했다. 교수자의 최신·최고 기준 CSV와 ZIP에서 학번별 점수, 접수 내역, 원본 코드를 확인했다. 학생별 최근 코드 복원, 피드백 유지, 다른 학생의 자료 접근 거부, 로그아웃도 검증했다.
5. 변형한 [20명 기록 46건](assets/ops-linux58/capacity/negative.json)과 [40명 기록 46건](assets/ops-linux58/capacity40/negative.json)은 모두 거부했다. 실제 학생용 브라우저 렌더링이나 물리 좌석은 부하 측정에 포함하지 않았다. [큰 화면](assets/ops-linux58/screen/standard-40-1366.png)과 [휴대전화 너비](assets/ops-linux58/screen/standard-40-375.png)는 **시험 보고서**를 오프라인 Chrome에서 확인한 화면이다.

## 어디까지 검증했는가

- **ARM64 가상 장비**에서 Python 3.12.3, Node.js 26.15.1, Next.js, Nginx, SQLite, Docker 채점기를 실행했다. 내부·HTTPS 경로와 백업·작업자 상태를 확인했다. 장비에 루프백만 허용해 외부 접속 항목은 경고였다. 웹 응답과 설치된 화면 구성 파일을 검사했다. 브라우저 화면의 정렬과 클릭은 이 시험의 범위 밖이다.
- **별도 Ubuntu 24.04 컨테이너**에서 [ARM64](assets/ops-linux58/compact/arm64.json)와 [AMD64 에뮬레이션](assets/ops-linux58/compact/amd64.json) 각각 두 판의 Compact ZIP을 오프라인 설치했다. 표준판 13,822개, Google 연동판 14,190개 파일과 설치된 모듈을 대조했다. 합성 데이터로 권한과 여섯 개 운영 지표를 검사했다. 이 시험에서는 서버 수신 포트를 열지 않았다. 각 조합을 두 번 설치했고, 새로 빌드한 웹 실행 파일의 지문을 제외한 모든 검사값이 일치했다.
- **[Linux AMD64 채점기](assets/ops-linux58/amd64/grading.json)**는 두 통합 ZIP에 포함된 동일한 서버 패키지와 채점기 이미지를 확인한 뒤 Mac에서 서버를, Docker 에뮬레이션에서 채점기를 실행했다. 백업 전 3건과 복원 후 2건을 채점하고 이전 세션 거부와 임시 이미지 이름 정리를 확인했다. 새 임시 데이터베이스로 반복했을 때 결과 JSON이 바이트 단위로 일치했다.
- **AMD64 전체 가상 장비**의 [설치 59개](assets/ops-linux58/amd64/install.json)·[갱신 63개](assets/ops-linux58/amd64/update.json) 입력과 실행 명령을 검증했다. AMD64 전체 장비 부팅, 물리 x86-64 실습실, 외부 Google 계정 로그인, 기관 인증서와 외부 접속은 별도 검증이 필요하다.

## ARM64 재현 방법

Apple Silicon Mac 일반 계정에서 Python 3.12, Apple 개발 도구, 로컬 Linux Docker와 APFS 작업 경로를 준비한다. [기본 이미지 준비 스크립트](../../tests/isolated/classroom_vm/prepare.sh)의 Ubuntu 이미지와 Linux ARM64 Node.js 26.15.1 원본이 필요하다. 가상 장비 한 대당 CPU 8개, 메모리 8 GiB, 가상 디스크 16 GiB를 사용한다. 기본 이미지를 준비할 때 Ubuntu 패키지 저장소에 접속한다. 실제 설치와 갱신 중에는 외부 네트워크가 분리된다.

저장소 루트에서 `OUT`을 원본 배포 자료의 상위 폴더로, `NODE`를 Linux ARM64 Node.js 압축 파일로 지정한다. 경로는 모두 절대 경로를 사용한다. `OUT`에 .57·.58 Ubuntu ARM64 Server 두 판, .58 Portal-Update ZIP, 검사 의존성과 채점기를 담은 .46 Ubuntu Field ZIP을 원래 폴더 구조대로 둔다.

```sh
set -eu
umask 077
: "${OUT:?배포 자료 폴더를 지정하세요}"
: "${NODE:?node-v26.15.1-linux-arm64.tar.gz 경로를 지정하세요}"
vm="$PWD/tests/isolated/classroom_vm"
mkdir -p build
d="$(mktemp -d "$PWD/build/ubuntu-board58.XXXXXX")"
printf '%s\n' "$d"
python3.12 -ISB "$vm/practice/prepare.py" arm64 "$d/base" --node "$NODE"
for mode in install update; do
  python3.12 -ISB "$vm/first_class.py" "$mode" "$d/base" "$d/$mode" --release 58 --media "$OUT"
  python3.12 -ISB "$vm/first_class.py" "$mode" "$d/base" "$d/$mode" --release 58 --media "$OUT" --verify
  python3.12 -ISB "$vm/first_class_negative.py" "$mode" "$d/$mode" --release 58 --output "$d/$mode/negative.json"
done
```

정상 완료하면 복제 디스크와 입력 묶음은 자동 정리된다. 아래 20명·40명 시험을 마치고 원본 이미지가 더 필요하지 않으면 방금 만든 `$d/base`만 정리한다. 다른 사람에게 제공하는 자료는 지문 목록에 명시된 보고서와 공개 결과 파일로 한정한다. 가상 디스크·원시 로그에는 인증 정보가 남을 수 있다.

### 실행은 끝났는데 결과 생성이 중단된 경우

가상 장비가 종료되고 `guest.log`에 두 판의 완료와 마지막 `STOP`이 기록되어 있는지 확인한다. 아래는 설치 모드 예시다. 갱신은 `mode=update`로 바꾼다.

```sh
mode=install
python3.12 -ISB "$vm/first_class.py" "$mode" "$d/base" "$d/$mode" --release 58 --media "$OUT" --recover-reports
python3.12 -ISB "$vm/first_class.py" "$mode" "$d/base" "$d/$mode" --release 58 --media "$OUT" --verify
```

복구는 배포 원본·입력 목록·원시 디스크·로그·남아 있는 결과를 모두 다시 검증하고 빠진 JSON만 생성한다. 기존 결과가 다르면 덮어쓰지 않고 중단한다. 가상 장비 실행이 끝나지 않은 경우 원인을 먼저 확인하고 새 시험 폴더로 시작한다. 복구 명령은 복제 디스크를 삭제하지 않는다.

### 20명·40명 제출 시험과 비교 페이지

앞서 만든 `vm`, `d`, `OUT`을 그대로 사용한다. 첫째 장비가 완전히 종료된 뒤 둘째 장비가 시작된다. 실제 수업 중인 서버에서는 실행하지 않는다.

```sh
for mode in capacity capacity40; do
  python3.12 -ISB "$vm/first_class.py" "$mode" "$d/base" "$d/$mode" --release 58 --media "$OUT"
  python3.12 -ISB "$vm/first_class.py" "$mode" "$d/base" "$d/$mode" --release 58 --media "$OUT" --verify
  python3.12 -ISB "$vm/first_class_negative.py" "$mode" "$d/$mode" --release 58 --output "$d/$mode/negative.json"
done
python3.12 -ISB tests/isolated/capacity_report.py --ubuntu58 --output "$d/index.html" \
  "$d/capacity/standard.json" "$d/capacity/google.json" "$d/capacity40/standard.json" "$d/capacity40/google.json"
```

`--ubuntu58`은 두 판과 두 인원수의 Ubuntu용 결과가 모두 필요하다. .57 Mac 기록을 섞거나 일부 결과가 빠지면 거부한다. 40명 시험은 대기열 관측값을 모두 보존하면서 전용 디스크의 크기 제한을 지키도록 JSON 공백을 줄였다. Chrome과 Playwright를 사용할 수 있는 시험용 Python 환경에서는 다음 명령으로 9가지 화면 폭·두 테마·네 메뉴 조합 72개를 확인할 수 있다. 키보드 이동, 뒤로 가기, 새로고침, 인쇄, JavaScript 없이 읽기와 메뉴 위치도 확인한다.

```sh
python -IB tests/isolated/check_capacity_page.py --ubuntu58 --folder "$d" --output "$d/screen"
```

## CPU별 추가 시험

`KITS`에 [Compact ZIP 6개와 지문](assets/compact58/SHA256SUMS)을, `X64_NODE`에 Linux x64 Node.js 26.15.1 원본의 절대 경로를 지정한다. 위의 `OUT`, `NODE`, `vm`, `d`를 그대로 사용한다. AMD64 입력 검사에는 Server ZIP의 해당 아키텍처 자료도 필요하다.

```sh
: "${KITS:?R10.49.58 Compact 디렉터리를 지정하세요}"
: "${X64_NODE:?node-v26.15.1-linux-x64.tar.gz 경로를 지정하세요}"
python3.12 -ISB tests/isolated/check_compact_ubuntu.py --architecture arm64 \
  --kits "$KITS" --node "$NODE" --output "$d/arm64.json"
python3.12 -ISB tests/isolated/check_compact_ubuntu.py --architecture amd64 \
  --kits "$KITS" --node "$X64_NODE" --output "$d/amd64.json"
for mode in install update; do
  python3.12 -ISB "$vm/account_x86.py" "$mode" --release 58 --media "$OUT" --check-inputs
done
```

채점기 검사는 .58 통합 Classroom AMD64 ZIP 두 판과 Linux AMD64 실행을 지원하는 로컬 Docker, containerd 이미지 저장소, Git과 uv가 필요하다.

```sh
uv venv --python "$(command -v python3.12)" "$d/qa"
uv pip install --python "$d/qa/bin/python" pyjevsim==2.1.1 python-multipart==0.0.31 \
  cryptography==50.0.2 openpyxl==3.1.5 defusedxml==0.7.1
"$d/qa/bin/python" -IB "$vm/amd64_grading56.py" --release 58 --media "$OUT" --output "$d/grading.json"
cmp "$d/grading.json" docs/testing/assets/ops-linux58/amd64/grading.json
```

## 회귀 검사

Python 3.12 시험용 가상환경에서 .55~.58의 배포 자료와 기존 검사 도구를 사용해 415건이 통과했다. 첫 줄로 공개 파일의 지문만 별도로 검사할 수 있다.

```sh
(cd docs/testing/assets/ops-linux58 && shasum -a 256 -c SHA256SUMS)
export AUTOGRADE_SOURCE_TEST_KITS="$OUT"
export PYTHONPATH="$PWD:$PWD/src"
python -B -m pytest -q --tb=short \
  tests/unit/test_operations_vm_fit.py tests/unit/test_portal_intake_ubuntu.py \
  tests/unit/test_operations_vm_replacement.py tests/unit/test_classroom55_full.py \
  tests/unit/test_amd64_grading56.py tests/unit/test_account_x86.py \
  tests/unit/test_ubuntu_seat_release.py tests/unit/test_ubuntu_board_release.py \
  tests/isolated/test_capacity_release.py
```
