# 마감 전 접수와 장기 대기 시험

[수업 중 확인 절차](../operations/grading-progress.md) · [시험 기록과 입력 지문](assets/seat108/review.json) · [보관 파일 목록](assets/seat108/SHA256SUMS)

2026년 12월 29일 한국 시간 · 개발 작업본 · 합성 수업 · 배포 승인 전

## 화면과 결과

| 누가 확인했는가 | 관찰한 결과 |
| --- | --- |
| 담당 교수자 | [대기 2분 12초](assets/seat108/faculty-delayed-1280.png) 시점에는 최근 2분간 완료가 0건이어서 운영자 점검을 안내했습니다. 운영 메뉴 권한이 없는 계정에는 해당 링크가 표시되지 않았습니다. |
| 휴대폰 너비의 교수자 화면 | [작업자 대기](assets/seat108/faculty-delayed-360.png)에서 [채점 실행](assets/seat108/faculty-running-360.png)으로 바뀌자 원래 접수 후 2분 17초가 지났어도 이번 실행은 1초로 표시되고 작업자 대기 안내는 사라졌습니다. |
| 학생 | [버전 2 대기](assets/seat108/student-delayed-360.png)에서 마감 전 접수번호와 이전 최고 60점을 확인했습니다. [채점 후](assets/seat108/student-published-360.png) 이번 100점, 이전 최고 60점, 직전 대비 +40점으로 표시됐습니다. |
| VS Code 확장 모듈 | HTTPS로 답안을 1회 전송해 동일 접수의 상태를 28회 조회했습니다. 한 번만 상세 결과를 읽었고 100점, 이전 최고 60점과 해당 제출번호를 확인했습니다. 약 15초 이상 간격은 6회였습니다. |

**시험 조건**은 Mac의 로컬 Nginx, Uvicorn ASGI, SQLite, Next.js 16.4.6 운영용 빌드, 작업자 두 개와 격리된 Python 채점 이미지입니다. 일회용 인증서와 합성 수업을 사용했습니다. 브라우저 외부 요청은 차단하고 확장은 시험 서버의 인증서를 검증했습니다. 교수자 개인 계정, 관리자의 MFA 등록과 역할 분리, 두 포털의 접속도 확인했습니다.

첫 답안이 60점을 받은 뒤 정답을 마감 전에 재제출했습니다. 실제 채점 작업자의 시작 지점을 제어해 대기 상태를 120초 넘게 유지했습니다. 서버와 브라우저의 시계는 변경하지 않았습니다. 접수부터 공개까지 일반 시간 흐름으로 관찰했습니다. Chrome에서 1,280px와 360px 화면의 가로 넘침, 읽던 행 보존, 최신 목록 반영과 마감 후 점수를 확인했습니다. 학생의 조회 화면은 추가 쓰기 요청을 보내지 않았습니다. 접수 후 API와 웹 요청의 거절·시간 초과는 모두 0건이었습니다.

자동 조회가 만드는 부하는 별도 모의 시계 시험에서 비교했습니다. 동일 상태가 120초간 유지되는 40명에 대해 시각 0과 120초를 포함하면 고정 3초 간격의 계산값은 1,640회입니다. 변경한 확장의 측정값은 1,000회로 약 39% 적었습니다. 실습실에서 학생 40명이 실제로 제출한 결과나 채점 실행 속도 측정으로 해석할 수 없습니다.

## 회귀시험

| 범위 | 결과 |
| --- | ---: |
| Python 단위·통합 18개 모듈 | 521건 통과 |
| 웹 전체와 TypeScript 검사 | 592건 통과 |
| 확장 전체와 TypeScript 컴파일 | 919건 통과 |
| 두 포털·컴파일한 확장 모듈의 장기 대기 HTTPS 통합 | 1건 통과 |

- 교수자 조회는 기존 권한 검사 뒤 `results.activity`가 있을 때만 목록과 `progress_only=1`에 `activity=1`을 함께 요청합니다. 별도 폴링을 만들지 않습니다. 기존 요청의 응답은 그대로 유지합니다. 중간에 구버전으로 돌아가면 이전 검색 조건으로 조회를 이어갑니다.
- 같은 SQLite 읽기 시점에 같은 분반·활성 수강생·과제 범위를 적용합니다. 이전 제출을 포함한 처리 단계별 건수와 최장 시간, 120초 이상 건수와 시각 미확인 건수, 보관 미확인 건수, 최근 120초의 채점 완료 건수만 추가합니다. 다른 과제의 활동, 수강 해제, 중단 후 재처리, 공개 시각과 채점 시각 차이, 잘못된 시계를 시험했습니다. 시간 경과만으로 조회 중인 페이지를 무효화하지 않습니다.
- 최초 실험에서 새로운 요청 매개변수가 HTTP 검사에서 거부되어 목록이 표시되지 않았습니다. 허용 목록과 결과 API의 값 검사를 함께 수정했습니다. 별도 시험 빌드에 빠졌던 웹 공통 자원과 확장 잠금 파일도 원본과 대조해 다시 시험했습니다.
- 확장 회귀에는 같은 답안 확인, 다른 과제나 파일의 결과 거부, 네트워크 재시도, 권한 상실, 10분 후 자동 확인 중단이 포함됩니다. 웹은 조회 중인 버전 유지, 사용자가 선택한 최신 버전 전환, 미공개 결과, 느린 요청 중복 방지를 검사했습니다.

## 다시 시험하는 방법

이 시험은 실습실 운영 서버가 아닌 전용 개발용 Mac에서 실행합니다. 원본 저장소와 웹·확장의 잠금 파일에 맞는 개발 의존성, Python 3.12의 테스트 환경, Node.js 26, Chrome과 Playwright, 일반 계정으로 실행할 수 있는 Nginx, Docker와 미리 승인한 Python 채점 이미지가 필요합니다. 시험 이미지 참조는 [기록](assets/seat108/review.json)의 `image` 항목입니다. 다른 장비에서 이 이미지를 자동으로 내려받지 않습니다.

아래 명령은 저장소 루트 기준입니다. 웹은 별도 폴더에서 빌드하므로 기존 웹의 실행 파일을 교체하지 않습니다. 시험 경로와 결과를 구분해 보관합니다.

```sh
set -eu
umask 077
mkdir -p build
trial=$(mktemp -d "$PWD/build/grading-progress.XXXXXXXX")
mkdir -p "$trial/web/tests" "$trial/src/autograde"
cp -R web/src "$trial/web/"
cp web/package.json web/package-lock.json web/next.config.ts web/tsconfig.json "$trial/web/"
cp web/tests/fixtures.ts "$trial/web/tests/"
cp src/autograde/instructor_seat.js src/autograde/web_tokens.css "$trial/src/autograde/"
ln -s "$PWD/web/node_modules" "$trial/web/node_modules"
(cd "$trial/web" && NEXT_TELEMETRY_DISABLED=1 npm run build)
(cd extensions/vscode && node node_modules/typescript/bin/tsc -p tsconfig.json --outDir "$trial/ext" --sourceMap false)
image=$(python3.12 -c 'import json; print(json.load(open("docs/testing/assets/seat108/review.json"))["image"])')
docker image inspect "$image" >/dev/null
PYTHONPATH="$PWD/src" AUTOGRADE_CASE_REVIEW_PREVIEW="$trial/shots" python3.12 -B -m pytest -q -s -p no:cacheprovider \
  tests/isolated/test_python_live_receipt.py --classroom-nginx native --classroom-http-server uvicorn-asgi \
  --classroom-next "$trial/web" --classroom-workers 2 --isolated-grading-image "$image" \
  --python-editor-browser chrome --classroom-long-wait --classroom-extension-out "$trial/ext" \
  --junitxml="$trial/report.xml"
```

실행 로그에서 `IDE over HTTPS`, 단일 전송과 결과 조회, 두 점수, 두 포털 대조 성공, `1 passed`를 모두 확인합니다. 단계가 바뀌는 시각에 따라 자동 조회 횟수는 달라질 수 있습니다. 실패한 시험은 원인 확인을 위해 보존합니다. [중간 파일 관리](../operations/build-storage.md) 기준을 적용합니다.

검증을 마치고 이번 시험에서 만든 Next.js 복제본과 컴파일 사본, 시험용 DB·로그 등 임시 파일 437,068,604바이트를 정리했습니다. [정리 기록](assets/seat108/storage.json)의 여유 공간 변화는 같은 시각의 다른 작업에도 영향을 받습니다. 원본 소스와 기존 설치 ZIP은 그대로 유지했습니다.

보관 기록만 확인할 때는 빌드나 가상 머신 없이 다음 명령을 사용합니다.

```sh
(cd docs/testing/assets/seat108 && shasum -a 256 -c SHA256SUMS)
```

## 적용 범위

실제 계정이나 학교 서버를 사용하지 않았습니다. 확장의 전송 모듈과 조회 모듈을 컴파일해 실제 API로 시험했습니다. 발급된 합성 세션과 답안 압축 파일은 시험 도구가 전달했습니다. 설치된 IDE의 창 조작, 실물 Windows·WSL2와 Ubuntu 좌석, 기관망과 서명된 배포본은 별도 시험이 필요합니다. 이전 `58b007f9d7f6` 설치 ZIP은 그대로 유지합니다.
