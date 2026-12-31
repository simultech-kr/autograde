# Mac IDE 0.5.42와 두 기관용 서버의 제출 시험

[학생과 전산 담당자 안내](../operations/mac-progress.md) · [시험 파일 목록](assets/seat110/SHA256SUMS) · [기관용 Python 서버의 갱신과 복귀](progress-update.md)

2026년 12월 29일 한국 시간 · Apple Silicon Mac 한 대 · 로컬 HTTPS 합성 수업 · 내부 평가용

## 복원을 미뤘다가 다시 열 때

첫 후보의 자동화 시험에서 복원을 미뤘다가 학습 홈의 도구를 펼친 직후 복원 버튼을 찾지 못했습니다. 상태가 바뀔 때 학습 홈을 다시 그리면서 두 도구가 초기화될 수 있었습니다. 이번 판은 과제 도구와 교수자 요청 메뉴의 펼침 여부만 메모리에 유지합니다. 화면을 숨기거나 계정·서버·과제 등 작업 범위가 달라지면 초기화합니다. 이전 화면의 입력은 받지 않습니다.

수정 직후 시험에서도 복원 안내를 닫자마자 메뉴를 열었을 때 버튼을 찾지 못한 경우가 있었습니다. 클릭이 처리된 시점은 확인할 수 없었습니다. 최종 시험에서는 복원 안내를 닫고 같은 화면에서 저장 버튼이 1.5초 이상 활성 상태를 유지한 뒤 도구를 **한 번** 펼치고 **서버 연결 확인**을 실행했습니다. 새로 그려진 학습 홈에 복원 버튼이 계속 보이고 교수자 요청 메뉴는 닫혀 있는 것을 확인한 뒤 저장본을 다른 폴더로 복원했습니다. 도구를 다시 펼치는 동작은 시험에 없습니다. 화면이 전환되는 도중 누른 첫 클릭까지 보장하는 시험은 아닙니다.

## 같은 접수의 진행 상태

[표준판 98d4db2c0858](assets/seat110/disabled/summary.json) 설치에서 별도의 합성 수업을 만들었습니다. 설치된 Python 패키지와 Next.js 빌드를 사용했고 두 번째 답안의 채점 작업자가 시작하기 직전에만 시험용 대기를 넣었습니다. 실제 시간과 실제 격리 채점 결과를 사용했습니다. 이 시험은 혼잡한 서버의 처리량이나 대기 시간 예측용이 아닙니다.

| 관찰 시점 | IDE에서 확인한 안내 |
| --- | --- |
| 두 번째 답안이 채점 순서를 기다릴 때 | ![약 3초 간격으로 이 접수번호의 결과를 자동 확인합니다](assets/seat110/disabled/progress/waiting.png) |
| 같은 상태가 1분 넘게 유지될 때 | ![1분 이상 같은 상태입니다. 약 15초 간격으로 이 접수번호의 결과를 자동 확인합니다](assets/seat110/disabled/progress/slow.png) |

[상태 조회 간격 기록](assets/seat110/disabled/progress/observed.json)에서 약 3초의 간격을 20번 확인했습니다. 이후 두 간격은 각각 15.018초와 15.019초였습니다. 시험 장치는 두 번째 15초 간격을 기록한 뒤 대기 중이던 채점 작업을 진행했습니다.

이때 **이번 제출 점수**는 미확정이고 **이전 최고점**은 60점이었습니다. 작업이 완료되면 이번 점수만 100점으로 바뀌었습니다. 두 번째 접수번호가 그대로 유지됐고 교수자 쪽 공식 제출은 총 두 건이었습니다. 열람을 반복해도 제출이 추가되지 않았습니다.

## 같은 좌석에서 두 학생이 번갈아 제출할 때

두 시험은 독립된 SQLite와 합성 계정을 사용했습니다. 각 설치에서 4회 실행, 3회 정상 종료, 1회 강제 중단 후 매번 좌석 폴더가 비었습니다. 열려 있던 편집기의 미저장 변경을 서버에 보관한 뒤 새 설치 경로로 복원했고, 두 가지 복원 경로에서 보관한 내용과 복원한 파일의 바이트가 일치했습니다. 열람만 한 회차에 저장본이 중복 생성되지 않았습니다.

| 순서 | 제출자 | 이번 점수 | 이전 최고점 | 확인 항목 |
| --- | --- | ---: | ---: | --- |
| 1 | A | [60](assets/seat110/disabled/score-1.png) | 없음 | 첫 제출 |
| 2 | A | [100](assets/seat110/disabled/score-2.png) | 60 | 수정 후 향상 |
| 3 | A | [60](assets/seat110/disabled/score-3.png) | 100 | 낮아진 최신 점수 표시 |
| 4 | B | [100](assets/seat110/disabled/score-4.png) | 없음 | 이전 사용자의 최고점과 작업 폴더가 보이지 않음 |
| 5 | A | [100](assets/seat110/disabled/score-5.png) | 100 | 교체 서버에서 저장본을 복원하고 재제출 |

IDE 화면은 실제 앱의 내장 편집기를 합성 프로필에서 자동 조작해 확인했습니다. 학생 포털 API의 접수번호·현재 점수·이전 최고점을 대조하고, 교수자 대시보드의 원본 데이터에서 제출 건수와 최신 결과를 확인했습니다. [이전 서버 시험](assets/seat110/legacy/summary.json)도 같은 순서로 통과했습니다. [두 포털의 브라우저 화면과 마감 경계 시험](grading-progress.md)은 별도 검증입니다.

두 서버에서 각각 교수자 요청 조회가 12번 성공했습니다. 창 공유 설정을 응답에 포함하지 않는 이전 서버에서는 창 공유 요청을 6번 조회했습니다. 같은 연결에서 공유 기능을 끈 상태를 확인한 뒤에는 조회를 반복하지 않았습니다. 창 공유 중단을 명시하는 새 표준판에서 창 공유 요청 조회는 0번이었습니다. [설정과 요청 방식](../operations/classroom-polling.md)을 참고하세요.

## 학습 홈 사용성 점검

[모의 웹뷰 96가지 배치](assets/seat110/layout/summary.json)에서 답안 전송 중, 접수 불확실, 채점 중단, 결과 공개 등을 확인했습니다. 밝은 테마와 어두운 테마에서 너비 320·390·420·421·768·1024px로 검사했습니다. 주요 버튼 겹침이나 페이지 가로 넘침은 없었고 접수 확인 버튼의 최소 대비는 4.974 대 1이었습니다. [전송 중](assets/seat110/layout/sending-light.png) · [접수 확인이 필요한 밝은 화면](assets/seat110/layout/uncertain-light.png) · [어두운 화면](assets/seat110/layout/uncertain-dark.png)

VSIX에 들어 있는 코드를 별도로 읽어 [두 메뉴를 여닫는 16가지 동작](assets/seat110/layout/tool-menu.json)을 검증했습니다. 320·390·768·1280px에서 메뉴를 하나씩 펼치거나 닫고 해당 상태로 다시 그렸을 때 복원 버튼 표시가 일치했습니다. 두 검사 모두 Chrome을 오프라인으로 실행하고 VS Code의 메시지 전달을 모의했습니다. 실제 앱에서 서버 연결을 확인한 결과는 위의 두 설치 시험에 기록했습니다.

## 설치 없이 확인

`output`에 Mac 전달 폴더와 일반 VS Code용 폴더가 모두 있는 개발 환경에서 저장소 루트를 기준으로 실행합니다. 외부 연결이나 앱 실행, 압축 해제와 설치가 필요 없습니다.

```sh
python3 -ISB scripts/ide/check_macos_progress.py --media ../output
(cd docs/testing/assets/seat110 && shasum -a 256 -c SHA256SUMS)
```

- Mac ZIP SHA-256은 `49a917e77c37e6f472d1b1a026b38f3033ee193527491e3e334fb43e250effdf`입니다. [빌드 기록](assets/seat110/mac-build.json)과 [전달 기록](assets/seat110/handoff.json)에서 다시 확인할 수 있습니다.
- VSIX SHA-256은 `3caecae7837dbb7debc5f076b0b8fa58a0e299b9d21115fb0fbca2fd5e148b79`입니다. [확장 시험 922건](assets/seat110/vsix.json) 후 만든 VSIX와 내장 확장에서 실행 코드 80개, 의존 파일 140개와 리소스 25개가 일치했습니다. 개발 의존성과 빌드 명령을 제외한 확장 설정도 대조했습니다.
- [Python 회귀시험 287건](assets/seat110/full-regression.json), [시험 경로 보존과 정리 검사 61건](assets/seat110/storage-tests.json), [플랫폼 점검 도구 시험 101건](assets/seat110/diagnostics.json)이 통과했습니다. 기존 0.5.40·0.5.41 전달 절차도 확인했습니다.
- [Mac 앱 실행](assets/seat110/qa/mac_graphical.json), [번들 Node 기반 두 학생 교대](assets/seat110/qa/seat-rotation.json), [공유 사본 정리](assets/seat110/shared/summary.json), [전체 정리 내역](assets/seat110/storage.json)은 별도로 보관합니다. 학생에게는 시험 기록과 서버 ZIP을 배포하지 않습니다.

## 개발팀에서 다시 시험할 때

기관 실습용 학생 PC에는 아래 명령이 필요 없습니다. 개발팀은 [설치 시험 준비](installed-rubrics.md)와 동일한 Apple Silicon 전용 시험 계정, Playwright와 pytest가 있는 Python 3.12, Node.js 26, 로컬 Nginx, 사전 준비한 Docker 이미지와 오프라인 의존성을 사용합니다. 운영 서비스가 실행 중인 장비에서 실행하지 마세요.

`OFFLINE`에는 `wheels`와 `npm/_cacache`가 있는 표준판 의존성 경로를, `IMAGE`에는 아래에 기록된 시험 이미지 지문을 사용합니다. `MEDIA`에 보관한 서버 ZIP 두 개와 Mac ZIP이 필요합니다.

```sh
set -eu
umask 077
MEDIA="$(cd ../output && pwd)"
: "${OFFLINE:?표준판 오프라인 의존성 경로를 지정하세요}"
IMAGE="docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
WORK="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
echo "$WORK"
MAC="$MEDIA/Autograde-IDE-Mac-0.5.42-49a917e7/Autograde IDE.app.zip"
python3 -IB tests/isolated/check_mac_pair.py \
  --mac-ide "$MAC" --mac-sha256 49a917e77c37e6f472d1b1a026b38f3033ee193527491e3e334fb43e250effdf \
  --legacy "$MEDIA/Autograde-Portal-Python-d4ee4e6a1a4d/Autograde-Portal-standard.zip" \
  --disabled "$MEDIA/Autograde-Portal-Python-98d4db2c0858/Autograde-Portal-standard.zip" \
  --image "$IMAGE" --offline "$OFFLINE" --output "$WORK/test"
```

`shared`, `legacy`, `disabled` 세 곳의 `summary.json`에 각각 `scratch_removed: true`가 있고 두 서버의 `tools_after_refresh`가 참이어야 합니다. 별도의 학생 전달 폴더가 필요할 때만 같은 셸에서 이어서 실행합니다.

```sh
python3 -IB scripts/ide/package_macos_seat.py \
  --archive "$MAC" --pair "$WORK/test" --output "$WORK/handoff"
(cd "$WORK/handoff" && shasum -a 256 -c SHA256SUMS)
```

기존 결과에 덮어쓰지 않습니다. 실패하면 해당 시도의 임시 자료를 보존합니다. 성공 후 전용 빌드 폴더에만 적용되는 정리 조건은 [저장 공간 관리](../operations/build-storage.md#mac-앱과-두-서버를-함께-확인할-때)를 따릅니다.

위 절차와 별개로 Chrome이 설치된 Mac에서 다음 두 명령으로 학습 홈을 확인할 수 있습니다. 첫 번째는 설치된 개발 의존성과 현재 TypeScript 소스, 두 번째는 지문이 일치하는 VSIX를 사용합니다. 네트워크 요청과 다운로드를 차단하고 합성 학습 데이터만 표시합니다.

```sh
python3 -IB tests/isolated/check_receipt85_home.py --output "$WORK/layout"
python3 -IB tests/isolated/check_home_tools.py \
  --vsix "$MEDIA/Autograde-VSCode-0.5.42-3caecae7/autograde-vscode-0.5.42-local-preview.vsix" \
  --output "$WORK/tools"
```

## 배포 전 별도로 확인할 사항

Mac ZIP은 임시 서명이며 Apple Developer ID 서명과 공증, 다른 장비에 내려받은 뒤 Finder에서 설치하는 절차가 남았습니다. 일반 VS Code용 VSIX는 [개인용 프로필에서 별도 시험](vscode-progress.md)했습니다. 미서명 상태이고 Marketplace 게시 전입니다. 이번 시험에는 Google 인증과 교내 네트워크, 실제 수강생, Windows·Linux용 0.5.42 설치본이 포함되지 않습니다.
