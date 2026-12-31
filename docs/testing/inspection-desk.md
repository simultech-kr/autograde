# 기관 설치 도우미 2판 검증

**2026년 12월 30일 · 기관 평가용 · 서버 3405e7cc80d5**

[전산 담당자 안내](../operations/inspection-desk.md) · [배포 파일과 지문](assets/grade201/desk.json) · [검사 요약](assets/grade201/records.json)

## 결론

같은 서버 판의 설치 파일, 실제 설치 패키지, 내부·HTTPS 경로가 모두 일치해야 수업 점검표가 열립니다. 현장 검수 준비와 오류 구분에 사용할 수 있습니다. 이번 확인은 Apple Silicon 시험 장비와 합성 자료로 수행했습니다. 기관의 인수·운영 승인, 제품 서명, 실제 계정과 실습실 네트워크 검증이 남았습니다.

| 확인한 범위 | 결과와 한계 |
| --- | --- |
| [Mac 통합 시험](assets/grade201/mac.json) | 표준판과 Google 연동판에 실제 배포 패키지를 설치하고 Next.js 16.4.6을 한 번 빌드해 두 판을 순차 점검했습니다. Nginx 1.31.10과 로컬 HTTPS를 사용했습니다. 설치 상태 기록과 로그인 전 API는 시험용입니다. Google·학교 계정은 사용하지 않았습니다. |
| 설치 및 명세 | 두 판에서 파일 확인, 설치판을 바꿨을 때 거부, 내부·HTTPS 정상을 확인했습니다. 표준판에서 패키지 차이, CSS 누락, API 경로 오류와 복구를 추가로 시험했습니다. 두 명세의 SHA-256이 [이전에 검증한 CycloneDX 1.6 명세](assets/grade194/mac.json)와 일치했습니다. |
| [브라우저 시험](assets/grade201/browser.json) | 오프라인 Chrome에서 설치판 2개와 OS 선택 2개를 조합했습니다. 너비 320~1280px 7종과 밝은·어두운 테마에서 280개 레이아웃을 검사했습니다. 잘못된 결과 44건 거부, 파일 열기·인쇄 각각 4건, 접속 장애 8건과 구성 차이 4건을 확인했습니다. 외부 요청은 없었습니다. 화면용 보고서는 합성 자료입니다. |
| [화면과 배포 명령 연결](assets/grade201/bridge.json) | 두 설치판에서 화면이 생성한 확인 번호로 실제 `Inspect.pyz`를 실행했습니다. 빈 폴더의 실패 보고서를 열면 수업 검수가 잠겼고, 새 점검에서는 이전 보고서가 거부됐습니다. |
| [자동 검사](assets/grade201/tests.json) | 6개 모듈 243건 통과, 건너뜀 0건. 경로 응답, 파일 변경, 시간 초과, 출력 폴더 보존, 구판과 혼용 차단, Mac 및 Ubuntu용 지문 확인 명령을 검사했습니다. |
| Ubuntu | [기존 검증 범위](ubuntu-inventory.md)를 유지합니다. 이번 회차에서는 Ubuntu 서버에 2판 명령을 설치해 실행하지 않았습니다. Ubuntu AMD64 실물 설치·부팅·수업 검증이 필요합니다. |

![합성 시험에서 학생 포털 CSS만 내부와 HTTPS가 달라 수업 검수가 중단된 화면](assets/grade201/review.png)

## 판단 기준

- `site/Inspect.pyz`는 설치 폴더를 공유 잠금으로 확인합니다. 설치 파일과 패키지 대조를 통과한 경우에만 사용자가 요청한 접속 점검을 수행합니다. 설치 자료와 환경이 도중에 바뀌면 결과를 폐기합니다.
- 접속 경로 8개는 채점 API 준비 상태, IDE 경로, 웹 서비스, 교수자 로그인, 학생 로그인 준비, Next.js 상태, 교수자 포털, 학생 포털입니다. 마지막 세 항목은 내부에서 먼저 확인하고 HTTPS와 대조한 후 내부를 다시 확인합니다. 포털에 필요한 JS·CSS는 설치본과 비교합니다. 일반 API 요청은 각 경로에서 한 번씩 확인합니다.
- 기본 파일 점검과 최종 재확인은 각각 최대 180초, 접속 단계는 최대 90초입니다. 접속 점검 시 등록된 HTTPS 주소에 도달할 수 있어야 합니다. 서로 다른 서버나 구판의 결과를 섞지 않도록 명령에 확인 번호를 넣습니다. 보고서 시각은 15분 이전 또는 1분 넘게 미래이면 거부합니다.
- 종료 코드 0은 선택한 범위의 성공입니다. `scope=local`은 접속 미확인입니다. 1은 진단 결과가 있는 실패, 2는 실행 조건·경로·저장 오류입니다. `production_approved`는 항상 거짓입니다.
- 구판의 준비 도구와 복구 도구를 동일하게 유지했습니다. 원본 폴더와 ZIP을 읽어 확인하고 별도 이름 `-r2`로 생성했습니다. 도구 파일 9개 중 시작 화면 두 개, 현장 프로그램과 지문 목록이 바뀌었습니다. 서명과 주문을 생성하지 않았습니다.

## 기록 대조

저장소 루트에서 수행합니다. 서버를 기동하지 않습니다. 아래 `media`에는 저장소 옆에 보관한 기존 평가판과 2판이 필요합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade201"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_inspection_records.py --media "$media"
```

[오프라인 화면 재시험](assets/grade201/replay.json)은 Mac의 Python 3.12 시험 환경, Chrome과 Playwright를 사용합니다. 저장한 설치 결과를 대조한 뒤 합성 화면과 오류 보고서 전달을 시험합니다. 임시 폴더는 시험이 끝나면 정리됩니다.

```bash
media="$(cd ../output && pwd -P)"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_inspection_records.py --media "$media" --browser
```

## 점검 프로그램을 변경한 경우

[시험판 확인](assets/grade201/trial.json)은 원본 배포본을 보존하고 새 임시 폴더에 도우미를 빌드합니다. 화면과 명령이 통과한 뒤 배포판을 다시 검사하고 시험 사본만 정리합니다. 중단되면 터미널에 표시된 경로를 확인합니다. 기존 기록과 달라졌다면 새로 검증한 판과 시험 기록을 구분해 보관합니다.

```bash
media="$(cd ../output && pwd -P)"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_inspection_records.py --media "$media" --trial
```

서버 점검 로직이 바뀌었을 때만 준비된 Apple Silicon 시험 장비에서 위 명령의 `--trial`을 `--trial-mac`으로 바꿔 실행합니다. [기존 패키지 시험 환경](installed-pack.md)과 [포털 시험 환경](portal-health.md)이 필요합니다. 루프백 18080·18081·18082가 비어 있고 다른 설치 시험이 없는지 확인합니다. 기존 서비스는 중지하지 않습니다.

이번 배포본의 [임시 작업 사본 정리 기록](assets/grade201/cleanup.json)과 [구판 시연 자료 보관 기준](../operations/build-storage.md#구판-실습용-ide-사본)을 참고하세요. 원본과 실패·중단된 검증 자료는 유지합니다.
