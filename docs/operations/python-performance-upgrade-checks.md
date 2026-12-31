# 갱신 뒤에도 학생의 이전 점수와 코드가 남을까요?

표준판과 Google 연동판에서 **같은 판의 R10.49.38을 R10.49.39로 갱신하고 새 백업에서 복원하는 과정**을 각각 두 번 시험했습니다. 모의 학생이 제출한 원본 코드·점수와 피드백, 공개 성적표와 비공개 초안이 모두 유지됐습니다. 시연은 단독으로 진행할 수 있습니다. 갱신 시험에는 분리된 기관 시험 서버가 필요합니다.

## 교수님께 보여 드릴 순서

1. [Python 수업 시연](python-teaching-demo.md)에서 잘못된 식을 한 줄 고친 뒤 재제출합니다. 이번 점수 100점, 이전 최고 60점과 코드 차이를 확인합니다. 이 단계는 브라우저에서 실행합니다.
2. [표준판 예시](evidence/python-performance-update/standard-sample.html) 또는 [Google 연동판 예시](evidence/python-performance-update/google-sample.html)를 엽니다. 서버를 멈춘 시점의 과제 배포 기록 3개, 제출 접수 5건, 자료 객체 0개입니다. 실제 전환에 사용한 같은 백업으로 두 번 임시 복원한 결과입니다. 학생별 정보는 포함하지 않습니다.
3. 서버 기동 후에는 **같은 분반에서 같은 과제를 다시 열어** 제출 코드와 점수를 확인했습니다. 성적표에 반영한 뒤 한 명이 재제출하자 옛 미리보기의 공개 요청이 거절됐습니다. 교수자가 새로 검토한 점수만 공개했습니다. 새 백업에서 다시 기동한 뒤 0점과 미입력, 개인별 피드백과 공개 범위가 보존됐습니다.

복원 연습은 운영 데이터를 덮어쓰지 않습니다. 실제 시험에서는 이 대조에 더해 중지한 합성 수업 데이터를 별도로 보존한 뒤 새 백업을 원래 절대 경로에 복원하고 HTTPS에서 다시 확인했습니다. 대조표 자체로는 이 마지막 단계를 증명할 수 없습니다.

## 전산 담당자용 파일

[설치와 전환 절차](python-classroom-update-1049-39.md) · [전환 전후 대조표 만들기](python-performance-receipt.md) · [시작 화면](evidence/python-performance-update/operator-1366.png) · [모바일 화면](evidence/python-performance-update/operator-375.png)

| 파일 | 용도 | SHA-256 |
|---|---|---|
| Autograde-Python-Maintenance-R10.49.39.zip | 다른 PC로 복사할 전체 묶음 | `4edc202605fb94cc6cea2669ed186c91356778f4b6b3dd454abda1e8bfbefff3` |
| SHA256SUMS | 전체 묶음에서 꺼낸 목록 파일 | `4b9c50f91f663e7ef16f6dfc72b2e099ebd0b61fa179c88c440100bde54a1eca` |
| Autograde-Python-Update-R10.49.39.zip | START.html에 지정할 안쪽 파일 | `02e2495b890bdf703c70992af4e50a30e56632a5b09d8fb7fbcfa53a28fb9c36` |

전체 묶음을 새 폴더에 풀고 `START.html`을 여세요. 기본 설치에 필요한 두 판과 전환 도구는 안쪽 ZIP에 있습니다. 대조표를 남기려면 **전환 전** 바깥 폴더의 `REPORT.md`를 읽으세요. 포함된 정답과 채점 자료는 교수자와 전산 담당자만 보관하세요.

- 같은 판의 .38만 직접 전환합니다. .39에서 다시 실행하면 최신 판정만 합니다. .32~.37은 [.38 전환 절차](python-classroom-update-1049-38.md)부터 진행합니다. Git 파일럿을 실행하는 서버와 다른 판에는 적용하지 않습니다.
- 구판 프로그램의 자동 복귀는 전환이 미완료일 때만 지원합니다. 완료한 갱신을 되돌리거나 실제 운영 서버에서 백업을 덮어쓰지 마세요. 원본 `Autograde-Python-Institution-R10.49.39`는 여전히 신규 설치용입니다.
- 시연 자료의 설치판과 갱신판을 혼동하지 마세요. Mac 시연 앱 1.7은 .38을, [1.8](python-mac-faculty-18.md)은 .39를 포함합니다. 이번 갱신은 Mac 앱 내부의 서버를 변경하지 않습니다.

## 시험 기록

[검증값과 검사 항목](evidence/python-performance-update/check.json) · [표준판 1차](evidence/python-performance-update/standard-trial1.txt) · [표준판 2차](evidence/python-performance-update/standard-trial2.txt) · [Google 연동판 1차](evidence/python-performance-update/google-trial1.txt) · [Google 연동판 2차](evidence/python-performance-update/google-trial2.txt)

| 시험 | 확인한 결과 |
|---|---|
| 설치 전 대조 | 두 판의 원본과 Python 패키지를 대조했습니다. 바뀐 실행 모듈은 5개이며 웹 소스와 Nginx 템플릿은 같습니다. .38 두 건은 갱신 가능, .39 두 건은 최신으로 표시했습니다. 잘못된 입력과 혼합한 판, 오래된 백업 등 46건을 거절했습니다. |
| 백업 검사 | 처음 공개하기 전에 만든 성적표 백업, 최근 백업보다 오래된 사본, 이후 제출 기록이 달라진 사본을 차단했습니다. 실제 설치본에 담긴 두 판의 기본 복원 명령에서도 오래된 공개 기록은 거절됐습니다. |
| 중단 복구 | 파일 이동 사이에 프로세스를 종료하고 외부 도구로 복구했습니다. 새 Next.js CSS 누락 시에도 이전 프로그램과 설치 기록으로 복구됐습니다. 전환 성공 후 동일 명령을 다시 실행해 설치 기록이 바뀌지 않음을 확인했습니다. |
| 교수자·학생 화면 | HTTPS와 Next.js, MFA, 수강생, 과제, 개인 임시본과 제출 원본, 채점 결과, 피드백 확인 기록을 대조했습니다. 다른 세션의 공개 미리보기와 재제출 전의 미리보기는 모두 409로 차단됐습니다. 학생·비로그인 사용자의 교수자 작업, 잘못된 출처와 CSRF도 별도 Nginx 시험에서 거부됐습니다. |
| 전산 담당자 화면 | Chrome에서 32개 환경 조합과 파일 재선택, 이전 검사 응답 지연, 크기·해시 오류를 확인했습니다. 두 판의 두 번째 기동 시험에서 저장한 원본 명령 출력 세 개씩으로 대조표를 만들었습니다. 폭 5종과 인쇄용 CSS를 확인했습니다. 브라우저에서 외부 요청은 없었습니다. |
| 회귀 시험 | 업그레이드 395건, 백업·복원 199건, 설치·성적표 332건, 이전 버전 전환 502건, 이번 갱신 도구·보고서 100건이 통과했습니다. 과거 스키마 27의 모의 패키지는 최신 코드에 의존하지 않도록 이전에 검증한 바이트를 별도 보존하고 기존 해시와 대조합니다. |

Google 연동판에서 SQLite의 읽기 전용 검사가 빈 WAL과 32,768바이트 SHM을 만들고 재검사 시 SHM 기록 시각을 갱신했습니다. 별도 사본에서 같은 동작을 재현해 보조 파일 내용을 대조했습니다. 기존 DB 본문이나 성적표는 바뀌지 않았습니다. 운영 중인 데이터베이스 보조 파일을 직접 지우지 마세요.

모든 갱신·복원 시험은 한 대의 Apple Silicon Mac과 합성 수업, 루프백 HTTPS에서 실행했습니다. 외부 Google 로그인·Classroom, 실제 교내망·실습실 학생 교대, 실서버의 운영 승인, 배포 서명과 재배포 검토는 별도입니다. [Ubuntu 동시 제출 시험](python-ubuntu-field-1049-39.md)은 신규 설치를 사용했습니다.

## 개발팀 재현

Python 3.12와 pytest, Playwright, Chrome, Node 26, Nginx, Docker, .37~.39 기관판 원본, Next.js 의존성을 준비합니다. 저장소 루트에서 Bash를 사용합니다. 기동 시험은 전용 장비에서 순차 실행합니다.

```bash
set -eu
umask 077
Q="$PWD/.cache/asgi-acceptance/bin/python"
export PYTHONPATH="$PWD:$PWD/src"
out=$(cd ../output && pwd -P)
work=$(mktemp -d "$PWD/build/maintenance.XXXXXXXX")
site="$out/Autograde-Python-Institution-R10.49.39"
prev="$out/Autograde-Python-Institution-R10.49.38"
"$Q" -IB scripts/build_performance_maintenance.py --server "$site/server" --output "$work/hand"
zip="$work/hand/Autograde-Python-Update-R10.49.39.zip"
kit="$work/kit"
unzip -q "$zip" -d "$kit"
"$Q" -B tests/isolated/check_performance_start.py "$work/hand/START.html" "$zip" "$work/operator"
"$Q" -IB tests/isolated/check_bicycle_update.py --kit "$kit"
"$Q" -IB tests/isolated/check_semester_default_restore.py "$site"
for edition in standard google; do
  "$Q" -B tests/isolated/check_gradebook_proxy_switch.py --kit "$kit" --previous 38 --edition "$edition"
done
"$Q" -B -m pytest -p no:cacheprovider -q -W error tests/unit/test_performance_{start,receipt,maintenance,update}.py
```

실제 전환은 아래 명령을 사용합니다. `cache`는 판별 wheels와 npm 캐시를 갖춘 전용 경로, `image`는 미리 받은 Python 채점 이미지의 전체 다이제스트 참조입니다. 갱신 중 과거 상태를 복구하는 시험과 실제 복원까지 포함하므로 실서버 경로를 인수로 넘기지 않습니다.

```bash
run_class_upgrade() (
  edition=$1
  export PIP_NO_INDEX=1 PIP_CONFIG_FILE=/dev/null
  export PIP_FIND_LINKS="$cache/$edition/wheels" npm_config_cache="$cache/$edition/npm"
  export npm_config_offline=true npm_config_audit=false npm_config_fund=false
  "$Q" -B -m pytest -p no:cacheprovider -q -s \
    tests/isolated/test_python_dashboard_upgrade.py::test_python_dashboard_forward_release \
    --candidate-archive "$kit/server/$edition.tar.gz" --candidate-sha256 "$2" \
    --isolated-grading-image "$image" --python-editor-browser chrome \
    --upgrade-from-archive "$prev/server/$edition.tar.gz" --upgrade-from-sha256 "$3"
)
run_class_upgrade standard ceb3989d38660d1c12292c756984441da538c5e4cd1956d88f1d8dd83526e9c2 7a59266df7b382fcc8ab3f2aaa212283d19287d41134e0ea68e1e4f7061f2980
run_class_upgrade google 32603aa7cefae8275073ec8536ec934a440b3205563a7e2ca192518c539e4bba 738e9b4c1be1a10bdfa66395988d34dc5278823c114b8bd96dd87b9e7bc2ea36
```

기동 시험은 임시 설치를 지웁니다. 자체 모의 서버에서 보고서를 남길 경우 [결과 보존 순서](python-performance-receipt.md)에 따라 별도로 진행하세요.
