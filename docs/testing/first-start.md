# 첫 관리자 등록과 모의 수업 검증

[전산 담당자 안내](../operations/first-start.md) · [교수자 자료 ZIP](assets/seat152/Autograde-First-Class.zip) · [모의 수업 안내 화면](assets/seat152/START.html) · [임시 사본 정리](../operations/build-storage.md#시험에-통과했는데-폴더가-남았을-때)

## 확인한 범위

2026년 12월 29일 Apple Silicon Mac에서 합성 계정으로 확인했습니다. 기관 검토판 `2dd0e0b5835f`는 기존 파일과 서명을 그대로 사용합니다. 새 교수자 포털 메뉴와 `setup-status`는 개발 소스에서 시험했습니다. 기존 설치판에 새 메뉴가 생기지는 않습니다. 기존 설치판을 받았다면 별도 첫 시작 도구와 교수자 자료를 사용하세요.

| 확인 대상 | 결과 |
| --- | --- |
| [일반판](assets/seat152/standard.json) · [Google 연동판](assets/seat152/google.json) | 한 판씩 오프라인 설치했습니다. 다른 판을 지정하거나 연결 경로를 주면 중단했습니다. 계정 DB를 만들기 전, 빈 DB 생성 후, 첫 등록 완료, 서버 가동, 종료 뒤 순서로 `create → resume → ready → service-active → ready`를 확인했습니다. |
| 첫 수업 | 두 판 모두 로컬 HTTPS, 개인 관리자 MFA, 교수자 분반 권한, 모의 회원 두 명과 덧셈 예제를 사용했습니다. IDE API로 수락하고 내려받은 시작 코드를 대조했습니다. Linux Docker 채점에서 정답 100점, 재제출 60점이 나왔고 학생 화면에서 최신 점수가 이전 최고점보다 앞에 나타났습니다. 두 번째 계정에는 해당 접수와 점수가 없었습니다. |
| [교수자 포털과 오프라인 안내](assets/seat152/lesson.json) | Chrome 159에서 320·375·768·1024·1366px, 밝은색·어두운색으로 총 20개 화면을 확인했습니다. 포털 4개, 오프라인 3개 다운로드와 응답 헤더를 확인했습니다. 외부 요청은 없었습니다. |
| [HTTP 통합과 첫 등록](assets/seat152/http.json) | HTTP 7건과 설치 CLI 24건 통과. 실제 로그인과 MFA 전후, 조교·미배정·권한 회수·학생 접근 거부, 명단 검토와 반영, 개인 PDF 묶음과 성적표 공개를 확인했습니다. 수강 계정별로 자기 PDF와 허용한 두 열만 나타났습니다. 이 HTTP 시험의 채점 이미지 가용성 확인은 대체했습니다. |
| [설치 회귀](assets/seat152/installer.json) · [실행기](assets/seat152/platform.json) | 각각 571건, 27건 통과. Windows 전달 인자는 Mac의 PowerShell과 시험용 WSL 명령으로 확인했습니다. |
| [임시 파일과 계정 보호](assets/seat152/final-storage.json) | 최종 263건 통과. 처음 실패한 사본과 통과한 사본이 각각 열려 있던 상황을 다뤘습니다. 점유가 지속되거나 파일·매체·검증 기록이 변경되면 보존합니다. |

각 시험 묶음에는 중복 항목이 있어 합산하지 않습니다. Ubuntu 실물 장비, 실제 Windows와 학생 IDE, 외부 Google 로그인·Classroom, 기관망, 새 배포판의 서명과 운영 승인은 별도입니다. [기존 Ubuntu 인수 결과](ubuntu-seat-intake.md)와 [x86-64 갱신 시험](ubuntu-seat-x86.md)은 각 문서에서 확인하세요.

## 화면

| | 넓은 화면 | 휴대폰 |
| --- | --- | --- |
| 교수자 홈 | [자료 받기와 확인 순서](assets/seat152/portal-1366.png) | [375px](assets/seat152/portal-375.png) |
| 압축 해제 후 | [START.html](assets/seat152/offline-1366.png) | [375px](assets/seat152/offline-375.png) |

## 기록만 대조

저장소 루트에서 실행합니다. 앞선 수령 시험에서 사용한 파일은 [변경분](assets/seat152/previous.diff)을 임시 폴더 안에서만 역으로 적용하고 당시 지문을 확인합니다. 실제 서버를 설치하거나 기동하지 않습니다.

```bash
set -eu
proof=docs/testing/assets/seat152
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB tests/isolated/check_current_portal_records.py
```

기존 배포 자료를 보유한 검증 장비에서는 다음 명령으로 별도 첫 시작 폴더를 대조합니다. 최초 생성할 때만 `--check`를 빼세요. 같은 폴더를 다시 지정하면 내용을 대조합니다. 다른 내용이 있으면 덮어쓰지 않습니다.

```bash
python3.12 -ISB scripts/build_first_start.py --media ../output --check
```

`Autograde-First-Start-2dd0e0b5835f/SHA256SUMS`의 SHA-256은 `2b5737eb82b3808fe3f31bcbb799cf016f32dd16e563a02ddb9fba4d4d84c804`입니다. 담당자에게 독립 경로로 전달하세요. 도구는 검토한 수령 도구의 설치 파일 검증 코드, 두 설치판에 공통인 설정 생성기와 현재의 첫 관리자 판정 코드를 포함합니다. 설치된 서버의 Python 코드를 직접 실행하지 않습니다.

## 변경 후 재시험

화면만 바뀌면 첫 번째 묶음만 실행합니다. 프로젝트의 시험용 Python 환경, Chrome, Playwright가 필요합니다. 두 번째 묶음은 격리된 Apple Silicon 검증 장비에서 설치판 또는 점검 코드가 바뀐 경우만 사용하세요.

```bash
set -eu
umask 077
PY="$PWD/.cache/asgi-acceptance/bin/python"
PYTHONPATH=src:tests/unit:tests/integration PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$PY" -B -m pytest -p no:cacheprovider -q \
  tests/integration/test_instructor_trial_kit.py tests/unit/test_first_admin_deploy.py
trial=$(mktemp -d "$PWD/build/lesson.XXXXXXXX")
"$PY" -IB tests/isolated/check_first_class_kit.py --output "$trial/views"
```

아래 시험은 사전 준비한 wheel과 npm 캐시, Mac용 Node와 Nginx, 로컬 Docker의 고정된 Python 채점 이미지를 사용합니다. 서버는 로컬에서만 접속합니다. 각 판이 정리된 후에만 다음 판을 진행하세요.

```bash
set -eu
umask 077
PY="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
for edition in standard google; do
  tmp=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
  "$PY" -IB tests/isolated/check_first_start.py --media ../output --operator "$edition" \
    --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "$tmp/test"
  cat "$tmp/test/summary.json"
done
```

## 정리 결과

두 설치 시험에서 일반판 682,254,501바이트, Google 연동판 689,635,715바이트의 일반 파일을 정리했습니다. Mac 파일 공유가 잡고 있는 빈 폴더는 각 4개입니다. 논리 파일 크기로 집계했으며 파일시스템의 실제 여유 공간 변화와는 다를 수 있습니다.

[설치 키트 등 541건의 검사](assets/seat152/extra.json) 직후에는 macOS 검색 인덱서가 시험 사본을 열고 있었습니다. 이 사본은 새 정리 표식 도입 전에 생성됐습니다. 해당 실행 경로와 점유, 원래 성공 기록 두 개와 파일 정보를 별도로 대조한 후 [임시 일반 파일 72,384,729바이트를 정리](assets/seat152/retired.json)했습니다. 새 표식을 사용하는 자동 재개는 위 회귀시험에서 합성 사본으로 검증했습니다.
