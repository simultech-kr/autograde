# Python 수업용 서버를 새로 설치하고 수업을 끝까지 시험하기

## R10.48 채점 중단 복구와 수업 연속성

[시연 자료와 검증 기록](../operations/python-r1048.md) 및 [복구 지침](python-recovery.md)을 먼저 읽는다. R10.48의 서버와 점검기를 함께 준비한다. 이전 버전용 해시나 점검기를 혼합하면 중단한다. 전환 시험은 R10.47에서 시작한다. 채점 설정이 달라진 과제는 이전 버전으로 자동 복귀하지 않는다.

```sh
python -m pytest -q tests/isolated/test_python_budget_recovery.py \
  --isolated-grading-image "$GRADING_IMAGE" --python-editor-browser chrome
```

`GRADING_IMAGE`는 시험 기기에 준비한 Python 3.12 격리 채점 이미지의 다이제스트 포함 참조다. Chrome과 Docker를 사용한다. 첫 채점 컨테이너를 실제 실행한 뒤 시간의 경과만 모의한다. 두 학생의 미완료 건을 각각 원래 접수로 복구하고, 최신 100점·이전 최고 60점과 최신 60점·이전 최고 100점이 맞는지 확인한다. 아래 버전별 명령은 해당 설치본에만 사용한다.

기관 납품 전에 설치 담당자와 수업 운영자가 함께 수행하는 절차다. 시험에는 별도의 임시 서버만 사용한다. 기존 학교 서버의 버전 전환은 [설치 안내서 9단계](../../scripts/deploy/INSTITUTION-PYTHON.md)를 따른다. 빠른 교수자 시연은 [Mac 수업 시연 절차](../operations/python-class-demo.md)를 따른다.

## R10.47 로그인 연장과 항목별 채점

패키지 저장소에 접속할 수 없는 실습실은 [Python과 Next.js 의존성 준비·대조](../operations/python-offline-classroom.md)를 먼저 수행한다.

2026년 12월 17일 서버 원본 `2faf7b91b626e0e998918b09a47a8465c6dddc54`에서 제작한 기관 설치본을 시험했다. SHA-256은 `40173da9e1d9fa5b4f6327c9431aeb7dff69e3a7f1911bb1321bad63f4b44b9d`, 점검기 SHA-256은 `8e1eab205075eefe8cea8ab7f3e54f979a6476b45a46c10b69eb0f82e59b8af6`이다. 합성 계정과 새 임시 디렉터리를 사용했다.

- **설치와 복귀** · 새 설치 34개, R10.46 → R10.47 → R10.46 전환과 복귀 41개 검사에 통과했다. 세부 기록에서 `grade_continuity_transition`, `grade_continuity_upgrade`, `grade_continuity_rollback`을 확인한다. 이미 채점한 학생 이력은 소급 변경하지 않는다.
- **점수와 피드백** · 긴 한국어 설명을 가진 2점짜리 항목 50개에서 20개 실패와 30개 통과를 유지하고 총점 60점과 항목 합계를 대조한다. 결과 본문 한도를 넘길 때 설명 길이를 줄인다. 이전 검증의 항목이 누락된 교수자 초안은 다시 검증한다.
- **두 과제 사이 이동** · 같은 학생이 한 탭에서 두 답안을 작성하고 비밀번호로 로그인을 연장한다. 제출 확인란은 초기화되고 선택한 과제만 100점으로 접수된다. 교수자가 웹 제출을 중지할 때 초안은 복사용으로 남고 로그아웃 후에는 사라진다. Chrome의 빠른 시험은 페이지 이동 전에 시계를 설치한다. 페이지를 연 뒤 시계를 교체하면 갱신 전 타이머가 남아 다른 세션으로 오인할 수 있다. 서버 시각과 인증 검사는 그대로 둔다.
- **실습실** · 동일한 실습실 점검 도구로 로컬 HTTPS 경로 9개와 인증서 갱신 전후를 시험했다. Chrome에서 Python 실행 3회, 320·375·768·1366px의 오프라인 수합 화면을 확인했다. 120석 일괄 입력은 합성 자료 시험이다. [학생 웹 동시 접수](../operations/python-capacity-study.md#r1047-학생-웹-20명-재시험)는 별도 서버에서 측정했다.

## R10.46 출제 검증과 제출 마감

### 교수자에게 전달하는 수업 점검표

[Ubuntu x86-64 평가용 묶음](../operations/python-ubuntu-amd64.md)에서 3단계 명령은 모의 수업 실행 결과를 같은 폴더의 `result.html`로 정리한다. 실행 오류가 있거나 기록이 누락되면 명령이 실패로 끝난다. 원래 오류 메시지와 파일 경로는 HTML에 복사하지 않는다. 시험 서버에서 수업 점검을 다시 실행할 때는 새 결과 폴더를 사용한다.

2026년 12월 17일 기준으로 시험한 범위는 다음과 같다.

- Mac의 R10.46 모의 웹 수업 기록으로 결과표를 만들었다. 작업자 8개에서 20명의 첫 제출과 재제출, 공식 점수 조회 40건을 확인했다. 대기 시간의 95번째 백분위수는 각각 12.467초와 12.437초였다. Ubuntu용 도구는 이 Mac 기록을 통과로 표시하지 않는다.
- 설치 도구를 찾을 수 없게 하고 실제 시험 명령을 실행했다. 종료 코드는 실패로 유지되고 고정된 복구 안내가 나왔다. Chrome 오프라인에서 320·375·768·1260px, 명령 복사, 로컬 링크와 결과표 A4 한 장 출력을 확인했다.
- Ubuntu 24.04.5 x86-64 에뮬레이션에서 설치 파일을 검사하고 새 안내서의 경로를 확인했다. 별도 Linux amd64 채점 컨테이너에서 R10.46 서버의 5개 테스트로 정답과 오답을 구분했다. 실제 학교 서버에서 작업자 4개로 실행하는 20명 시험과 실습실 좌석 점검은 남아 있다.

### 설치와 채점 시험

2026년 12월 17일 Apple Silicon Mac의 임시 서버에서 R10.46 새 설치 검사 34개와 R10.45 → R10.46 → R10.45 갱신·복귀 검사 38개를 통과했다. 이전 R10.44 설치본은 먼저 R10.45로 갱신한다. 데이터 형식과 Nginx 정책에는 변경이 없다.

| 시험 | 확인한 결과 |
| --- | --- |
| 교수자가 Python 덧셈 문제를 직접 등록 | 양수 예제 한 개로는 절댓값을 출력하는 오답도 60점 만점을 받았다. **테스트 추가**로 음수 합계 테스트 40점을 비공개로 넣고 검증하자 정답 100점과 오답 60점이 구분됐다. 학생 자료에 비공개 입력은 없었다. |
| HTTPS 학생 포털에서 제출 직전 마감 | UTC로 설정한 Chrome에서 한국 시간 마감이 표시됐다. 320px 어두운 테마와 1280px 밝은 테마에서 확인했다. 마감 후 **진행 가능** 필터 위에서 코드를 읽을 수 있었고 서버에 접수 기록은 없었다. 로그아웃 후에는 초안이 사라졌다. |
| React에서 서버 응답 순서와 마감 시각 변경 | 로그인 연장 중 마감된 경우 같은 학생만 코드를 복사할 수 있었다. 마지막 시계 갱신 직후 마감된 제출은 전송하지 않았다. 마감 전에 보낸 요청의 응답이 늦으면 접수번호를 한 번만 받았다. |

실제 Chrome 시나리오는 저장소 루트에서 실행한다. 운영 빌드한 `web`, 로컬 Nginx, Playwright와 Chrome, 로컬 Docker 채점 이미지가 필요하다. `lab`에 설치본의 `source/release/Autograde-Python-Lab.zip` 경로를, `image`에 해당 플랫폼 채점 이미지의 다이제스트 포함 이름을 지정한다. 아래 시험은 임시 수업만 사용하며 실제 마감까지 약 1분 기다린다.

```sh
evidence=$(mktemp -d)
unzip -p "$lab" Autograde-Python-Lab.html > "$evidence/lab.html"
AUTOGRADE_PYTHON_LAB_HTML="$evidence/lab.html" AUTOGRADE_HANDOFF_PREVIEW="$evidence" \
PYTHONPATH=src python3.12 -B -m pytest -q tests/isolated/test_python_teacher_browser.py \
  tests/isolated/test_python_practice_portal.py::test_python_editor_deadline \
  --python-editor-browser chrome --isolated-grading-image "$image" \
  --classroom-nginx native --classroom-http-server uvicorn-asgi --basetemp "$evidence/browser"
```

| 확인할 설치 파일 | SHA-256 |
| --- | --- |
| R10.45 원본 | `ebcc4b589892d9e22fe143de4276569285f0f707ce64d79430a1242c95f68f18` |
| R10.46 서버 | `198ab0589c2bfd43667c58a26913cb1152a579711158d77852f122acaa61a67f` |
| 설치 점검기 | `49b1fba755580bc94c7b22aeb4d4787c207409ccbb1e5af91c63178ab512af4d` |

## R10.45 다시 연 학생 점수 화면

2026년 12월 17일 Apple Silicon Mac의 임시 서버에서 R10.45 새 설치 34개와 R10.44 → R10.45 → R10.44 갱신·복귀 38개 검사를 통과했다. 강의 데이터와 학생 제출 이력, CSS 오류, 백업, 손상된 설치본 처리도 검사했다. 서버 wheel과 저장 형식은 두 버전이 동일하다. Next.js의 학생 화면과 점수판만 변경했다. 웹에 배포하려면 운영 절차에 따라 Next.js를 다시 빌드하고 재시작한다.

| 합성 학생이 과제 점수 링크를 열고 채점 중 새로고침 | 이전 화면 | 수정 화면 |
| --- | ---: | ---: |
| Chrome 1280px 밝은 테마 | 15.413초 | 3.331초 |
| Chrome 375px 어두운 테마 | 15.486초 | 3.337초 |

서버에서 점수를 공개한 직후부터 브라우저 시험이 변경된 숫자를 확인할 때까지 한 차례씩 측정했다. 두 화면에서 최신 결과가 미확정일 때 이전 최고점 10점을 표시했고, 결과 공개 후에는 이번 6점과 이전 최고점 10점을 별도로 표시했다. 합성 SQLite 수업의 실제 인증과 수령, 접수, 공개를 거쳤다. 채점 판정만 시험용으로 지정했으며 이 시간에 코드 실행과 큐 대기는 포함하지 않는다. 실제 Python 제출부터 조회까지는 [모의 수업 시험](../operations/python-capacity-study.md)에서 따로 측정한다.

설치본의 웹으로 재현하려면 별도 시험 폴더에서 Next.js 운영 빌드를 실행한다. 저장소에서 Chrome과 Playwright가 설치된 Python으로 `PYTHONPATH=src python3.12 -B tests/isolated/check_student_attempts_next.py --next-port 18185`를 실행한다. 포트는 실제 로컬 Next.js에 맞추고 이전 버전을 검사할 때만 `--legacy-refresh`를 덧붙인다. 학생 계정이나 운영 DB는 필요하지 않다.

설치 갱신은 아래 R10.44 절차에서 이전 원본으로 R10.44를 선택하고 두 서버 해시를 다음 표대로 변경한다. 점검기 해시는 동일하다.

| 항목 | SHA-256 |
| --- | --- |
| 이전 R10.44 | `627c2162d0c4ec26aba13c3398670f5ad294c2f6a1617a0a421965dc9c8a9e15` |
| 이번 R10.45 | `ebcc4b589892d9e22fe143de4276569285f0f707ce64d79430a1242c95f68f18` |
| 점검기 | `49b1fba755580bc94c7b22aeb4d4787c207409ccbb1e5af91c63178ab512af4d` |
| Ubuntu 24.04 x86-64 평가용 ZIP | `172ff232cb1a81c1327e9306a3d833f75e902aa8347b29389c20cd39c12aed9a` |

## R10.44 새 학기 주간 일정

2026년 12월 17일 한국 시각에 Apple Silicon Mac에서 새 설치 34개, R10.43 → R10.44 → R10.43 갱신·복귀 43개 검사를 통과했다. Python 3.12.7과 Linux ARM64 격리 채점기를 사용했다. 사용한 서버 원본 커밋은 `3928399da61785edc83e09664be034abc8e4db88`이다. 데이터베이스 변환과 기존 R10.43 프록시 설정 변경은 필요하지 않았다.

- **교수자 시연** · 실제 서버 wheel에서 가져오기 화면을 열어 비공개 초안 세 개를 만들었다. 3월 11일을 휴강으로 두고 3월 4일, 18일, 25일에 배치했다. 02번 과제만 12시 20분으로 마감을 조정하고 저장 결과를 확인했다. 이후 그 초안의 수령 시작을 지워 즉시 수령할 수 있게 하고 검증과 공개를 마쳤다. 학생이 받은 시작 코드가 원본과 일치했고 두 번의 제출에서 60점, 100점과 이전 최고 60점을 확인했다.
- **기관 설치본** · 목록의 첫째와 셋째 과제만 골라 한국 시간 오전 8시 5분으로 설정했다. 같은 요청을 다시 보내도 초안이 두 개로 유지됐다. 같은 요청 키로 마감을 1분 바꾼 경우 저장을 거부했다. 복귀 후 기존 초안의 수령·마감 시각과 ZIP 여덟 개의 해시를 대조하고 학생의 비공개 자료 접근 거부를 확인했다.
- **점검기 진단** · 초기 시험에서 이전 버전의 과제 파일 연속 다운로드 후 교수자 편집기 저장이 HTTP 429로 거절됐다. 점검기는 해당 상황을 백업 실패로 표시했다. 다운로드 간격을 두고 저장 시 429가 반복될 때만 같은 요청 키로 한 차례 추가 재시도한다. 실패하면 실제 중단된 과제 작성 단계를 알려 준다. 서버의 요청 제한은 유지했다.

### 웹으로 20명 동시 제출

같은 Mac에 채점 작업자 4개를 둔 모의 수업에서 `--web-class-size 20 --phases`로 별도 시험했다. 실습 ZIP 다운로드 20회, 웹 공식 제출 40회, 결과 조회 40건, 이전 점수 확인 20건과 로그아웃 20건을 대조했다. 10명은 점수가 올랐고 10명은 내려갔다. 최신·최고점 기준 정산을 모두 확인했다. 요청 제한 또는 서버 혼잡에 따른 학생 웹 자동 재시도는 0회였다.

| 구간별 95백분위 | 첫 제출 | 재제출 |
| --- | ---: | ---: |
| 제출 요청부터 접수까지 | 0.35초 | 0.18초 |
| 접수부터 채점 시작까지 | 10.43초 | 10.47초 |
| 준비와 채점 | 2.67초 | 2.70초 |
| 제출 요청부터 학생 포털 API에서 점수 확인까지 | 15.41초 | 15.21초 |

한 번의 모의 수업에서 20명 중 19명 이상이 해당 시간 안에 도달했다. 구간별 수치는 합산하지 않는다. 대기열에서 보내는 시간이 가장 길었다. 학교 장비에 맞는 작업자 수는 [작업자 수 비교 시험](../operations/python-capacity-study.md)으로 정한다. 화면 렌더링과 학교 네트워크는 측정하지 않았고 이 결과를 Ubuntu의 처리 성능으로 사용하지 않는다.

### 갱신 시험 재현

전용 시험 장비에서 R10.44의 서버 파일과 점검기가 있는 폴더로 이동한다. R10.43의 원본 설치 압축 파일과 현재 장비에 맞는 승인된 채점기 이미지가 필요하다. 두 버전의 설치본이나 데이터 경로를 섞지 않는다.

```bash
(
  set -eu
  umask 077
  read -r -p '설치한 채점기의 runner_image 전체 값 > ' image
  read -r -p 'R10.43 서버 tar.gz 원본 경로 > ' prior
  if command -v sha256sum >/dev/null; then sum=(sha256sum); else sum=(shasum -a 256); fi
  echo '49b1fba755580bc94c7b22aeb4d4787c207409ccbb1e5af91c63178ab512af4d  check-python-institution.pyz' |
    "${sum[@]}" -c -
  out=$(mktemp -d ./rehearsal.XXXXXXXX)
  echo "$out/upgrade.json"
  python3.12 -IB check-python-institution.pyz --image "$image" \
    --kit Autograde-Institution-Python.tar.gz \
    --sha256 627c2162d0c4ec26aba13c3398670f5ad294c2f6a1617a0a421965dc9c8a9e15 \
    --previous "$prior" --previous-sha256 7b4df106188675f00febc85ba8ab34800949a71d54528e8981d462f888edc606 \
    --report "$out/upgrade.json"
)
```

`passed`와 `runs[].checks`의 `term_schedule_fresh`, `term_schedule_transition`, `term_schedule_upgrade`, `term_schedule_rollback`이 모두 참이어야 한다. 실제 학교 장비의 인증서와 접속 경로, 동시 제출과 교수자 검수는 별도 시험한다.

## R10.43 학기 ZIP 가져오기

1. **교수자**는 [Mac에서 준비한 Python 수업을 기관 포털로 옮기기](../operations/isolated-instructor-authoring.md#mac에서-준비한-python-수업을-기관-포털로-옮기기)에 따라 모의 수업에서 카페 3개 과제를 가져온다. 새로고침이나 재시도로 초안이 늘어나지 않는지 확인한다. 이전 일정과 학생 기록은 이관하지 않는다.
2. **공개와 채점**은 02번만 진행한다. 마감을 새로 정하고 검증 후 공개한다. 학생이 받은 시작 코드가 원본과 같고, 오답과 정답을 차례로 제출했을 때 최신 100점과 이전 최고 60점이 표시되어야 한다. 공개하지 않은 나머지 초안과 비공개 채점 파일은 학생이 열 수 없어야 한다.
3. **기관 담당자**는 R10.43 점검 도구와 R10.42 원본을 조합한다. 신규 설치의 `term_fresh`, 갱신과 복귀의 `term_transition`, `term_upgrade`, `term_rollback` 결과가 모두 참인지 확인한다. 점검 도구는 64 KiB가 넘는 시험 ZIP에서 01·03번만 선택한다. 저장 확인 화면과 중복 방지, 학생 접근 거부, 복귀 후 기존 초안 두 개와 원본 ZIP 여덟 개의 일치를 확인한다.
4. **프록시** 시험은 임시 서버의 설정 사본으로만 진행한다. 운영 서버는 [기관용 설치 안내서 9단계](../../scripts/deploy/INSTITUTION-PYTHON.md#9-같은-서버에서-프로그램-갱신하기)에 따라 담당자가 교수자 전용 업로드 경로를 검토한 뒤 적용한다. R10.42로 되돌린 경우 가져오기와 저장 확인 경로는 닫히고 초안은 과제 관리에서 계속 열려야 한다.

Apple Silicon Mac에서 Python 3.12.7과 Linux ARM64 채점 이미지를 사용했다. 동일한 서버 묶음을 두 번 빌드해 바이트 일치를 확인했다. 임시 HTTPS 서버에서 신규 설치 33개 항목과 R10.42에서 갱신·복귀 41개 항목을 통과했다. 별도 Chrome 시험에서는 배포용 휠을 불러와 초안 3개와 검증·공개 1개, 60점에서 100점으로 재제출한 결과를 확인했다. 이 기록은 모의 학생을 사용한 로컬 검증이다.

### R10.43 설치 시험 재현

내부 평가본은 커밋 `7bbf0d52e4fe8f3d1e8f0a7d52ec3f198598332f`에서 만들었다. 교수자 안내서 ZIP을 풀고 `START.html`을 연다. 과제 관리에서는 폴더 안의 `Cafe-3-Instructor-Only.zip`을 선택한다. 학생에게는 공개한 과제 링크만 전달한다.

| 내부 평가본 | SHA-256 |
| --- | --- |
| 교수자 안내서와 과제 묶음 | `6a8d4f6bd60179ab0abce0f25166fedac1499b99b406999a1140f094c29ee909` |
| 교수자 업로드용 카페 세 과제 | `67ff1bb568a2c21c6a184be09d2138adbdcf4e9d1542cdfafd1602b95ef8fe10` |
| R10.43 서버 묶음 | `7b4df106188675f00febc85ba8ab34800949a71d54528e8981d462f888edc606` |
| R10.43 전용 설치 시험 도구 | `5caa91175218dc62a62c7e260a1813b1519e9baccf12955258eeb21f3a9ffe1d` |

전산 담당자는 운영 중인 학교 서버와 분리된 Ubuntu 또는 macOS 장비에서 일반 사용자로 실행한다. Python 3.12와 venv, Node.js, npm, Git, Nginx, OpenSSL, Linux Docker와 장비 아키텍처에 맞는 채점 이미지를 준비한다. 루프백 포트 18080~18082를 비운다. 설치본과 점검 도구를 같은 폴더에 두고 별도로 전달받은 SHA-256과 대조한다.

```bash
(
  set -eu
  umask 077
  read -r -p '로컬에 준비한 채점 이미지 이름@sha256:다이제스트 > ' image
  read -r -p 'R10.42 서버 묶음의 절대 경로 (신규 설치만 시험하려면 Enter) > ' prior
  runner=check-python-institution.pyz
  if command -v sha256sum >/dev/null; then sum=(sha256sum); else sum=(shasum -a 256); fi
  echo "5caa91175218dc62a62c7e260a1813b1519e9baccf12955258eeb21f3a9ffe1d  $runner" |
    "${sum[@]}" -c -
  out=$(mktemp -d ./rehearsal.XXXXXXXX)
  set -- --kit Autograde-Institution-Python.tar.gz --image "$image" \
    --sha256 7b4df106188675f00febc85ba8ab34800949a71d54528e8981d462f888edc606
  if [ -n "$prior" ]; then
    set -- "$@" --previous "$prior" \
      --previous-sha256 1d089cfe8f484e0608f8362d008e795b9a0929de846954757d7a1ca9943eb2f5
  fi
  echo "$out/result.json"
  python3.12 -IB "$runner" "$@" --report "$out/result.json"
)
```

`passed=true`이면 요청한 범위의 모의 수업을 통과한 것이다. 서명, 재배포 조건 검토, 실제 학교 수업과 교수자 인수 확인은 별도로 진행한다.

## R10.42 카페 실습과 기관 서버 복귀

**교수자 시연**은 [Mac 시연 앱 10.41.14](../operations/python-first-class.md)에서 바로 시작할 수 있다. **전산 담당자**는 Apple Silicon Mac 시험 장비에서 `Autograde-Portal-R10.42-macos-arm64.zip`을 풀고 `START.html`을 연다. 자료실의 기존 교수자용 R10.39 ZIP에는 자전거 실습이 들어 있다. 카페 문제는 R10.42 서버의 **과제 관리 → 새 과제 등록 → 캠퍼스 카페 실습 3회 → 02 초안 만들기**에서 연다. 정답, 오답, 비공개 채점 자료를 학생에게 전달하지 않는다.

### 전환 전후에 확인할 내용

1. **시작 전** · 기관용 R10.41에서 분반, 수령 예약 시각과 대표 학생의 최신 제출·최고점 제출을 기록한다. [기관용 설치 절차](../../scripts/deploy/INSTITUTION-PYTHON.md) 9장에 따라 R10.42 도구의 `upgrade-plan`에서 `cafe-review-r10.41-r10.42`를 확인한다. 파일럿 서버와 개인 시연 앱에는 이 절차를 적용하지 않는다.
2. **새 버전** · 채점을 마치고 서버를 정상 종료한 뒤 새 백업을 만든다. 서버와 학생 포털을 함께 갱신한다. MFA로 로그인해 작성한 카페 02 초안의 비공개 검증 결과와 제출별 평가 항목을 비교한다. 학생 계정에서는 교수자 자료에 접근할 수 없어야 한다.
3. **복귀 시험** · 다시 정상 종료하고 별도 백업을 만든다. R10.42의 `rollback-plan`을 확인하고 R10.41로 돌아간다. 기존 초안과 검증 자료가 열려야 한다. R10.41에는 카페 신규 출제 버튼과 평가 항목 비교가 없다. 코드 비교에서 `main.py`를 직접 선택한다.

2026년 12월 17일 한국 시각 기준으로 임시 서버에서 신규 설치 32개, 갱신·복귀 44개 검사를 통과했다. 비공개 실습 두 개의 일정, 카페 02 초안의 5개 평가 항목과 검증 점수 60점, 학생용·정답·오답·채점 ZIP의 해시를 대조했다. 최신 60점·최고 100점 각각의 정산 CSV와 제출 코드도 확인했다. 별도의 설치 손상 시험에서 원본 파일 변경 6건, 누락 3건과 설치 패키지 불일치 2건을 감지했다. 복구 후 점검 결과는 처음과 동일했다.

### 60명 수업에서 걸린 시간

학교 장비에서 작업자 수를 바꿔 대기 시간과 채점 시간을 따로 비교하려면 [Python 동시 제출 시험](../operations/python-capacity-study.md)을 사용한다. 아래는 기존 설치 ZIP의 점검기로 수행한 기본 설정의 기록이다.

같은 Mac에서 웹과 IDE API를 따로 시험했다. 각 시험에서 합성 학생 60명이 채점 작업자 4명에 첫 제출과 재제출 총 120건을 보냈다. 아래 수치는 제출 순서별 95백분위다. 웹 화면에서 점수를 조회할 수 있게 되는 시점은 채점 완료 이후다.

| 시험 경로 | 첫 접수 / 재접수 | 접수 후 결과 공개까지 | 제출 후 웹에서 조회 가능할 때까지 |
| --- | --- | --- | --- |
| 학생 웹 | 1.39초 / 0.85초 | 37.51초 / 38.15초 | 40.45초 / 39.90초 |
| IDE API | 0.63초 / 0.67초 | 38.68초 / 38.13초 | 측정하지 않음 |

각 경로에서 상승 30명·하락 30명의 이전 점수, 결과 120건, 최신·최고점 정산 두 건, 로그아웃 60건을 확인했다. 동일 요청을 의도적으로 24회 재전송했고 자동 재시도는 없었다. 웹 시험에서는 실습 ZIP 다운로드 60건과 다른 학생의 결과 접근 거부도 확인했다. 물리 PC 60대의 접속 환경, 학교 네트워크 지연과 실제 교수자의 인수 여부는 별도 시험 대상이다.

### 별도 장비에서 재현하기

서버 묶음은 `995cc69cacead234348d84fe08b4808d35fbae85`에서 두 번 만들었다. 서버 묶음과 전산 담당자용 ZIP 모두 재제작한 파일과 바이트 단위로 일치했다. 다음 값은 내부 평가본을 구별하기 위한 것이다. 서명과 공증, 구성요소별 재배포 검토와 기관 승인 절차는 남아 있다.

| 대조 대상 | SHA-256 |
| --- | --- |
| 기관용 Mac ZIP | `7f7834007511166d65908e2055dd70ae8773f278aae8e4b8035374b07a69ad0c` |
| R10.42 서버 묶음 | `1d089cfe8f484e0608f8362d008e795b9a0929de846954757d7a1ca9943eb2f5` |
| 이전 R10.41 서버 묶음 | `b366d72ac9eeeec0a0398a2a471b9802202832b58af788bf35089c7497932844` |
| `check-python-institution.pyz` 설치 시험 | `355900840508c1e595c6e9578390aaf3c2a83589b08670bc29c4e0194acb002b` |
| `Autograde-Inspect.pyz` 설치 상태 점검 | `6e07fb042fe98d928fbfcfde069c5dacf00647777e7c4dbebd141804a3e8194b` |

일반 사용자로 압축을 푼 폴더에서 실행한다. Python 3.12, Node.js, Nginx, Linux Docker와 설치 안내서에 지정된 채점 이미지를 준비하고 로컬 18080~18082 포트를 비운다. 시험에 사용한 Python은 3.12.7이며 Linux ARM64 이미지의 SHA-256은 `457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6`이다. `PREVIOUS`는 따로 보관한 기관용 R10.41의 `Autograde-Institution-Python.tar.gz` 경로이고 `IMAGE`는 로컬에 준비한 채점 이미지의 `저장소@sha256:다이제스트`다.

```sh
set -eu
umask 077
: "${PREVIOUS:?기관용 R10.41 서버 묶음}" "${IMAGE:?격리 채점 이미지}"
echo "355900840508c1e595c6e9578390aaf3c2a83589b08670bc29c4e0194acb002b  check-python-institution.pyz" | shasum -a 256 -c -
out=$(mktemp -d)
echo "$out"
set -- --kit Autograde-Institution-Python.tar.gz --image "$IMAGE" \
  --sha256 1d089cfe8f484e0608f8362d008e795b9a0929de846954757d7a1ca9943eb2f5
python3.12 -IB check-python-institution.pyz "$@" --previous "$PREVIOUS" \
  --previous-sha256 b366d72ac9eeeec0a0398a2a471b9802202832b58af788bf35089c7497932844 \
  --report "$out/upgrade.json"
python3.12 -IB check-python-institution.pyz "$@" --web-class-size 60 --report "$out/web-class-60.json"
python3.12 -IB check-python-institution.pyz "$@" --class-size 60 --report "$out/ide-class-60.json"
```

세 결과의 `passed`와 각 `runs[].checks` 항목을 확인한다. `web_capacity`와 `capacity`에서 수업별 접수 시간과 결과 지연을 구분한다. 오프라인 자료실은 Chrome 너비 320·375·768·1366픽셀에서 확인했다. 역할별 다운로드 3건과 같은 크기로 변조한 세 파일의 거부를 확인했다. 기관용 ZIP의 안내 링크 498개를 검사했다.

## R10.23 수령 시작과 설치 전환

[교수자 자료실](../operations/python-term-delivery.md)에서 전산 담당자용 설치 점검 ZIP을 받아 별도 시험 서버에서 실행한다. [파일과 검증값](../operations/python-delivery-signatures.md#r1023-교수자-자료실)을 대조한다. 시험용 ZIP의 `START.html`에서 설치 상태와 비교 표본을 살펴본다. 기존 설치본을 확인하는 점검기는 별도 검증한 복사본을 사용한다.

- 2026년 12월 16일 로컬 HTTPS, Nginx, Next.js, 격리 채점 환경에서 최초 설치와 재설치를 확인했다. 02회는 현재 수령, 10회는 미래 수령으로 설정했다. 비공개 검증이 끝난 뒤 각 회차를 따로 공개했다. 02회는 60점에서 100점으로 재제출했다. 아직 열리지 않은 10회는 학생이 수령할 수 없고 진행률, 실습실 목록과 성적 내보내기에도 포함되지 않았다.
- R10.22 → R10.23 → R10.22 전환과 복귀에서 MFA와 두 주 간격의 08·10회 비공개 초안을 유지했다. 10회의 검증 결과가 남았다. 재제출 후 최근 60점과 최고 100점에 해당하는 코드를 포털, CSV와 원본 ZIP에서 비교했다. 오래된 백업을 거부했고 CSS가 빠진 전환은 복구했다. 다른 버전으로의 직접 전환은 별도 확인 대상이다.
- 모의 학생 40명과 작업자 4개로 두 차례 제출 80건, 중복 재요청 16건을 시험했다. 20명은 점수가 오르고 20명은 내려갔다. 이전 최고점과 로그아웃을 각각 40명 모두 확인했다. 접수 p95는 첫 제출 0.477초, 재제출 0.415초였다. 결과 확인 p95는 각각 25.494초와 25.833초였다. 같은 Mac의 루프백 측정치이므로 기관 장비에서 다시 측정한다.
- 설치 점검은 원본 322개와 구성요소 112개를 대조했다. 원본 3개와 패키지 2개를 바꾼 표본을 구별했고 복구 후 처음 보고서와 바이트 단위로 일치했다. 독립 점검기를 만들 때 `scripts/build_installation_review.py --opening`을 사용한다.

### 시험 설치본 다시 만들기

서버 원본 커밋은 `9c0f42a728e61a482218f58b37a1839aeb36dc19`이다. 별도로 준비한 이 커밋의 깨끗한 저장소에서만 아래 빌드를 실행한다. Python 3.12와 uv 0.10.9, 기존 실습실 ZIP 원본 `LAB`이 필요하다. 첫 명령으로 빌드 도구를 미리 준비해 두면 조립 단계에서는 패키지 인덱스에 접속하지 않는다. `TOOLS`는 빌드 도구만 담는 별도 경로, `KIT`은 아직 없는 설치본의 절대 경로다. 서로 다른 경로에서 두 번 빌드해 같은 SHA-256을 확인했다.

```sh
set -eu
umask 077
: "${TOOLS:?빌드 도구 폴더}" "${LAB:?브라우저 실습실 ZIP}" "${KIT:?새 설치본 경로}"
test "$(git rev-parse HEAD)" = 9c0f42a728e61a482218f58b37a1839aeb36dc19
test -z "$(git status --porcelain)"
python3.12 -m pip download --no-deps --only-binary=:all: --dest "$TOOLS" setuptools==84.2.1
python3.12 -IB scripts/build_python_institution.py --trial --build-tools "$TOOLS" \
  --python-lab "$LAB" --output "$KIT"
echo "f7edc8796c2a6e48c7d2157b5abbe3e0cd86b288dd45f557399a795d6a604c99  $KIT" | shasum -a 256 -c -
```

### 수령 시각과 버전 복귀 시험

시험 도구가 있는 저장소로 돌아온다. Chrome과 Playwright, 프로젝트 시험 의존성, Node.js, Nginx와 Docker가 필요하다. 18080~18082 포트를 비우고 임시 분반으로만 실행한다. `KIT22`는 이전 시험본이고 `GRADER_IMAGE`는 고정 다이제스트의 로컬 채점 이미지다.

```sh
set -eu
umask 077
: "${KIT:?R10.23}" "${KIT22:?R10.22}" "${GRADER_IMAGE:?격리 채점 이미지}"
export PYTHONPATH="$PWD/src" TZ=UTC NODE_ENV=production
out=$(mktemp -d)
set -- --rehearse-institution-install --candidate-archive "$KIT" \
  --candidate-sha256 f7edc8796c2a6e48c7d2157b5abbe3e0cd86b288dd45f557399a795d6a604c99 \
  --isolated-grading-image "$GRADER_IMAGE"
AUTOGRADE_CHECK_BATCH=1 AUTOGRADE_CHECK_OPENING=1 AUTOGRADE_SEMESTER_SCREENS="$out/installed" \
  python3.12 -B -m pytest -qs tests/isolated/test_institution_semester.py "$@" --python-editor-browser chrome
python3.12 -B -m pytest -qs tests/isolated/test_installation_inventory.py "$@"
python3.12 -B -m pytest -qs tests/isolated/test_python_institution_install.py "$@" --institution-class-size 40
python3.12 -B -m pytest -qs tests/isolated/test_institution_semester_upgrade.py "$@" \
  --upgrade-from-archive "$KIT22" --upgrade-from-sha256 23f6801483cf242c9c9b06d29d9c11912bea3129174ee2d6ca828fb84c4fec70
```

## R10.22 기본 실습과 설치 점검

2026년 12월 16일 Apple Silicon Mac에서 독립된 임시 설치본과 합성 수업만 사용했다. [기관 시험본과 설치 점검기의 검증값](../operations/python-delivery-signatures.md#r1022-학기-실습-일괄-검증)을 별도 채널로 확인하고, 일반 계정으로 시험한다.

- **새 설치**에서 `NODE_ENV=production`으로 의존성과 빌드 도구를 설치하고 Next.js를 빌드했다. 반복 설치와 Nginx를 통한 루프백 HTTPS, 포털·IDE API 경로, 만료 임박 인증서 경고, 작업자, 백업 및 복원 검사를 통과했다.
- **수업 준비**에서 교수자가 02·10회를 일괄 검증하고 진행 상태가 자동으로 바뀌는 것을 확인했다. 검증 후 과제별로 공개했다. 지금 수령할 수 있는 02회만 학생이 제출해 60점에서 100점으로 올랐다. 10회는 조기 수령이 거절되고 학기 정산과 ZIP에서도 빠졌다.
- **기존 서버 전환**은 R10.13 → R10.22 → R10.13을 시험했다. 갱신과 복귀 뒤 MFA, 성적 비공개 처리, 제출 원본과 최신 60점·최고 100점을 포털, CSV, ZIP에서 대조했다. 오래된 백업은 거절됐고 CSS가 사라진 전환은 복구됐다. 이전 버전 복귀 시 수령 전 실습의 성적 노출 범위가 바뀔 수 있다. [설치 및 복귀 조건](../../scripts/deploy/INSTITUTION-PYTHON.md)을 먼저 확인한다.
- **기존 학기 일정**은 R10.21 → R10.22 → R10.21로 시험했다. 첫 버전에서 휴강을 반영한 08·10회 비공개 초안을 만들었다. 갱신 후 10회만 검증했다. 복귀 후 두 회차의 수령 시각과 마감, 08회의 검증 전 상태와 10회의 검증 통과 상태가 유지됐다.
- **오프라인 설치 대조**는 변조 전, 변경·누락을 재현한 뒤, 원본 복구 뒤 세 번 수행했다. 설치본과 복구본의 보고서가 바이트 단위로 같았다. 점검기에 학생 정보, 시험 로그 또는 DB를 제공할 필요가 없다. 서버 동작 점검과 라이선스 검토는 별도로 진행한다.
- **동시 제출**은 별도 임시 서버에서 모의 학생 40명과 작업자 4개로 확인했다. 80건의 제출 결과를 모두 포털에서 확인하고 40명의 이전 점수를 대조했다. 중복 요청 16건은 새 제출로 기록되지 않았다. 상승 20명과 하락 20명을 포함해 최신·최고점 두 기준의 내보내기와 40명의 로그아웃을 확인했다.

| 처리 구간별 95백분위수 | 첫 제출 | 재제출 |
| --- | ---: | ---: |
| 접수 | 0.451초 | 0.372초 |
| 결과 확인 | 25.655초 | 25.808초 |

같은 호스트의 루프백 HTTPS에서 얻은 한 번의 결과다. 학교 서버 사양, 네트워크와 실제 과제의 실행 시간에 따라 달라진다.

### 설치 보고서 열기

전산 담당자는 `Autograde-Installation-Review-R10.22.zip`을 풀고 `START.html`을 연다. 첫 보고서는 설치 직후, 두 번째는 원본 세 개와 패키지 두 개의 차이를 보여준다. 동일한 서버를 복구한 뒤에는 첫 보고서와 일치했다. Chrome 159의 오프라인 환경에서 320~1240px 다섯 너비, 키보드, 어두운 테마, JavaScript 비활성화와 인쇄를 점검했다. ZIP 안의 `Autograde-Inspect.pyz`는 별도로 제공한 `Autograde-Inspect-R10.22.pyz`와 내용이 같다.

### 시험 재현

시험용 Python 3.12 환경, 프로젝트 시험 의존성, Chrome과 Playwright, Node.js, Nginx 및 Docker가 필요하다. 장비의 18080~18082 포트를 비우고 아래 시험을 한 번에 하나씩 실행한다. `KIT`은 검증한 R10.22 원본, `GRADER_IMAGE`는 시험용 Python 채점 이미지의 다이제스트 포함 참조다.

```sh
set -eu
umask 077
: "${KIT:?시험본 경로}" "${GRADER_IMAGE:?격리 채점 이미지}"
export PYTHONPATH="$PWD/src" TZ=UTC NODE_ENV=production
out=$(mktemp -d)
pin=23f6801483cf242c9c9b06d29d9c11912bea3129174ee2d6ca828fb84c4fec70
set -- --rehearse-institution-install --candidate-archive "$KIT" --candidate-sha256 "$pin" --isolated-grading-image "$GRADER_IMAGE"
AUTOGRADE_CHECK_BATCH=1 AUTOGRADE_SEMESTER_SCREENS="$out/installed" \
  python3.12 -B -m pytest -qs tests/isolated/test_institution_semester.py "$@" --python-editor-browser chrome
python3.12 -B -m pytest -qs tests/isolated/test_installation_inventory.py "$@"
python3.12 -B -m pytest -qs tests/isolated/test_python_institution_install.py "$@" --institution-class-size 40
```

별도 전환 시험은 원본 두 개가 필요하다. `KIT13` 또는 `KIT21` 경로에 해당 버전을 준비한 뒤 위와 같은 셸에서 필요한 명령을 실행한다. 시험 중 이전 버전에 합성 자료를 만들고 갱신·복귀한다.

```sh
python3.12 -B -m pytest -qs tests/isolated/test_python_institution_install.py "$@" \
  --upgrade-from-archive "$KIT13" --upgrade-from-sha256 c21febcc5dbbd87cbb91e1ecd18b6566cec6d2510090c4429114eec64d792493
python3.12 -B -m pytest -qs tests/isolated/test_institution_semester_upgrade.py "$@" \
  --upgrade-from-archive "$KIT21" --upgrade-from-sha256 e774c79a396a8ed73ac2ccb1738920e8e626e6f8a7b38aa7d65dbb10b64d77c5
```

이미 설치한 R10.22를 읽기 전용으로 대조할 때는 다른 장비에서 따로 검증한 점검기를 사용한다. `ROOT`는 설치 경로이며 결과는 설치 폴더 밖 새 경로에 쓴다. 원본과 달라진 구성요소가 있으면 운영 전 담당자가 변경 내역과 복원 필요성을 검토한다.

```sh
: "${INSPECTOR:?검증한 점검기}" "${ROOT:?기관 설치 폴더}"
echo "055765eddf4a018a333935c69ad1800c1c7f5fda344482dfbbf9dba200dca07f  $INSPECTOR" | shasum -a 256 -c -
python3.12 -ISB "$INSPECTOR" --kit "$KIT" --root "$ROOT" --output "$out/inspection"
```

점검 결과는 `index.html`, `inventory.json`, `components.cdx.json`, `SHA256SUMS`로 나온다. 점검기 자체는 `python3.12 -ISB scripts/build_installation_review.py --semester --output "$out/Autograde-Inspect-R10.22.pyz"`로 생성한다. 검토한 R10.22 시험본 하나만 허용한다.

시험 보고서까지 포함한 ZIP을 다시 만들 때는 검토한 합성 시험의 원본 폴더 `REPORTS`를 사용한다. 제작기는 원본 설치본과 세 보고서의 검증값을 확인한다. 임의의 수업에서 생성한 파일은 받지 않는다.

```sh
bundle="$out/Autograde-Installation-Review-R10.22.zip"
python3.12 -ISB scripts/build_installation_review.py --semester --kit "$KIT" --reports "$REPORTS" --output "$bundle"
python3.12 -IB tests/isolated/verify_installation_review.py --archive "$bundle" --screenshots "$out/review-screens"
```

## R10.21 학기 일정과 40명 동시 제출

2026년 12월 16일 Apple Silicon Mac에서 독립된 두 개의 임시 설치로 확인했다. 기관용 시험본에는 Python 실습 목록, 문제와 공개 예제 및 서버 wheel이 들어 있다. 설치 시 서버가 제공하는 실습 자료와 소스가 서로 일치하는지 검사한다. [시험본의 검증값](../operations/python-delivery-signatures.md#r1021-교수자-시연과-기관-시험판)과 [교수자 진행 순서](../operations/python-semester.md#주간-일정-만들기)를 함께 본다.

- 새 설치와 반복 설치 후 Next.js 빌드, Nginx의 로컬 HTTPS 경로, 포털 및 IDE API, 작업자, 백업과 복원 검사를 실행했다. 외부 접속 검사는 루프백 주소를 대상으로 했다.
- 교수자 웹에서 02·10회를 7일 간격으로 예약하고 검증해 공개했다. 학생은 02회만 수령하고 60점에서 100점으로 개선했다. 10회는 직접 수령도 거절됐다. 최신·최고점 기준 모두 CSV와 ZIP에서 10회가 제외됐고 02회 점수와 원본이 일치했다.
- 별도 시험에서 모의 학생 40명이 각 2회 제출했다. 작업자 4개로 80회 채점했다. 중복 요청 16회가 추가 접수로 이어지지 않았다. 상승 20명과 하락 20명의 이전 점수, 80건의 포털 결과와 40명 로그아웃, 두 정산 기준을 확인했다. 이 수치는 해당 시험 기기의 결과이며 기관 환경의 성능 보장값은 아니다.

| 처리 구간별 95백분위수 | 첫 제출 | 재제출 |
| --- | ---: | ---: |
| 제출 요청에서 접수 응답까지 | 0.425초 | 0.555초 |
| 서버 접수에서 점수 공개까지 | 26.120초 | 26.022초 |

### 설치 시험 재현

실제 수업 데이터가 없는 시험 장비를 사용한다. Python 3.12 프로젝트 시험 의존성, Playwright와 Chrome, Node.js, Nginx, Docker를 준비한다. 18080~18082가 비어 있는지 확인한다. `KIT`은 시험본의 절대 경로, `GRADER_IMAGE`는 로컬 Python 채점 이미지의 다이제스트 포함 참조다. 두 시험은 순서대로 실행한다.

```sh
set -eu
umask 077
: "${KIT:?기관 시험본 경로가 필요합니다}" "${GRADER_IMAGE:?격리 채점 이미지가 필요합니다}"
export PYTHONPATH="$PWD/src" TZ=UTC
out=$(mktemp -d)
pin=e774c79a396a8ed73ac2ccb1738920e8e626e6f8a7b38aa7d65dbb10b64d77c5
set -- --rehearse-institution-install --candidate-archive "$KIT" --candidate-sha256 "$pin" --isolated-grading-image "$GRADER_IMAGE"
AUTOGRADE_SEMESTER_SCREENS="$out/installed" python3.12 -B -m pytest -qs tests/isolated/test_institution_semester.py "$@" --python-editor-browser chrome
python3.12 -B -m pytest -qs tests/isolated/test_python_institution_install.py "$@" --institution-class-size 40
```

새 시험본을 만들 때는 저장소에서 `python3.12 -IB scripts/build_python_institution.py --trial --python-lab "$STUDENT_DIR/Autograde-Python-Lab.zip" --output "$out/Autograde-Institution-Python.tar.gz"`를 실행한다. 새 빌드의 검증값은 별도로 기록하고 원본과 구분한다. 기관에 배포하기 전에 실제 Ubuntu 장비, 학교망, 수업 담당자와 인수 시험을 수행한다.

## R10.13 Mac에서 만든 과제를 새 분반으로 옮기기

[교수자 시연판](python-release-rehearsal.md#교수자에게-전달할-파일)에서 만든 문제를 [새 분반으로 가져온다](../operations/python-class-demo.md#시연에서-만든-과제를-다음-수업으로-옮기기). Mac 교수자 ZIP은 R10.12 그대로 사용한다. 새 기관 시험판에는 저장 전 ZIP 확인과 다운로드 화면의 재사용 안내가 추가됐다.

| 교수자가 확인할 것 | 합성 수업의 판정 기준 |
| --- | --- |
| 파일을 잘못 골랐을 때 | 선택만 해서는 파일이 전송되지 않는다. 잘못된 ZIP을 확인해도 새 마감은 남아 있어야 한다. 올바른 파일을 다시 선택하면 같은 화면에서 확인할 수 있다. |
| 이전 수업에서 넘어온 자료 | 덧셈 과제 100점, 공개 연습 1개, 비공개 1개, 오답 기대 60점. 설명·코드·배점과 결과 공개 방식은 유지한다. |
| 새 수업의 시작 상태 | 새 마감의 비공개 초안 1개. 기존 학생·제출·점수·검증 결과를 옮기지 않는다. 새로 코드를 승인하고 검증을 통과한 뒤 공개한다. |
| 학생에게 전달된 내용 | 연습 ZIP은 배포 동의 전 다운로드가 거부된다. 배포 후에도 공개 예제와 시작 코드만 포함한다. 채점 결과에는 힌트가 있고 비공개 입력과 정답 코드는 없다. |
| 학기 과제 정산 | 60점 → 100점 → 60점 순으로 제출한다. 최신 제출은 세 번째 60점, 공개 최고점은 두 번째 100점이다. CSV와 ZIP의 제출 ID, 소스 해시, 실제 코드가 같은 접수본에 속해야 한다. |

### 설치 담당자 재현 순서

별도 시험 Mac에서 Python 3.12, pytest, Playwright, Chrome, Node.js, Nginx, Docker와 승인한 채점 이미지를 준비한다. 저장소 루트에서 시험용 환경을 활성화하고 실행한다. `image`에는 로컬에 준비한 채점 이미지의 다이제스트 포함 참조를 지정한다. **진행 중인 수업이나 설치 검사기와 동시에 실행하지 않는다.** 공개 포트가 달라도 127.0.0.1의 18080·18081·18082를 사용한다. 설치 테스트는 임시 데이터로 진행한다.

```sh
set -eu
umask 077
work=$(mktemp -d)
delivery="$PWD/build/python-class-demo/teaching-r1012/delivery/R10.12"
kit="$PWD/build/python-class-demo/course-transfer/R10.13/Autograde-Institution-Python.tar.gz"
pin=c21febcc5dbbd87cbb91e1ecd18b6566cec6d2510090c4429114eec64d792493
: "${image:?채점 이미지의 다이제스트 포함 참조를 지정하세요}"
python3.12 -IB tests/isolated/python_transfer_source.py --delivery "$delivery" \
  --output "$work/teacher.zip" > "$work/source.json"
digest=$(python3.12 -IB -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$work/source.json")
AUTOGRADE_TRANSFER_ZIP="$work/teacher.zip" AUTOGRADE_TRANSFER_SHA256="$digest" \
AUTOGRADE_TRANSFER_SCREENS="$work/screens" \
python3.12 -B -m pytest -qs tests/isolated/test_institution_table_browser.py \
  --rehearse-institution-install --candidate-archive "$kit" --candidate-sha256 "$pin" \
  --isolated-grading-image "$image" --python-editor-browser chrome
```

이 시험은 실제 교수자의 임의 ZIP에 대해 코드 실행을 승인하지 않는다. 생성 직후의 파일 검사값을 대조하고, 별도로 내장한 덧셈 문제와 코드·채점 조건이 맞아야 진행한다. 매 실행마다 이전 수업의 초안 ID가 달라진다. `teacher.zip`은 정답을 포함하므로 학생에게 배포하지 않는다. `screens`에는 모의 수업 화면만 남긴다. 기관 설치 파일은 위 검사값과 일치하는 시험판만 사용한다. 다른 빌드는 별도 검토한다.

업그레이드 경로는 기관 설치본 **R10.11 ↔ R10.13**이다. [설치 안내서 9단계](../../scripts/deploy/INSTITUTION-PYTHON.md)에서 전환 이름 `assignment-transfer-r10.11-r10.13`을 확인한다. 과제 가져오기와 서버 복구를 구분한다. 학생 제출 이력까지 기존 서버에서 이동하려면 [복구 절차](python-recovery.md)를 따른다.

### 2026년 12월 16일 시험 기록

위 설치본으로 Apple Silicon Mac에서 Python 3.12.7, Chrome 159, Nginx, Next.js와 Linux arm64 채점 컨테이너를 사용했다. 설치 검사기에서 신규 설치 27개 항목과 업그레이드·복귀 30개 항목이 통과했다. 별도 Chrome 시험에서는 표 작성과 ZIP 가져오기를 서로 다른 모의 분반에서 실행했다. 두 분반 모두 세 번 제출한 코드와 점수를 대조했다. 과제를 옮긴 분반에서는 교수자 화면의 분반 전체 버튼으로도 두 기준의 ZIP을 받아 확인했다.

시험 폴더 `build/python-class-demo/course-transfer/R10.13/`에서 `Python-Class.html`은 교수자 설명 자료이고 `switch.json`은 설치 검사 기록이다. 설명 자료는 테스트 당시의 화면을 전환하며 원격 요청을 보내지 않는다. 화면에 보이는 모의 학생 한 명으로 실제 분반의 처리량을 판단하지 않는다. 기관별 실습실 검수와 공급자 서명을 마치기 전까지는 평가용으로 사용한다.

## R10.11 교체 서버에서 수업 이어가기

**교수자에게 보여줄 내용**은 학생의 두 번째 답안이 100점일 때 서버를 교체하고 다음 답안이 60점을 받아도 최고점과 최신 제출이 각각 올바른 원본을 가리키는지다. [교수자 시연](python-release-rehearsal.md#교수자에게-전달할-파일)은 기존 R10.9로 시작한다. 서버 교체 결과를 보여줄 때는 `Autograde-Python-Recovery-R10.11.zip`을 풀고 **START.html → 최신 자료와 대조**를 연다. 보고서는 인터넷 연결 없이 열고 한 장에 인쇄할 수 있다. 학생에게 이 ZIP을 배포하지 않는다.

### 무엇을 복원했는가

- 독립된 Ubuntu 24.04.5 ARM64 가상 서버 두 대를 같은 Mac에서 사용했다. 원본 서버의 서비스와 임시 설치본을 정리한 후 별도 시스템 ID와 새 인증서가 있는 서버에 동일 버전으로 설치했다. 두 장비의 설치 절대 경로는 제출 영수증에 맞춰 동일하게 유지했다.
- 과제에 두 개의 채점 항목을 60점·40점으로 설정했다. 새 서버에서 교수자 MFA로 다시 로그인한 뒤 저장된 초안과 학생 미리보기, 정답·오답·테스트 파일을 대조했다. 별도 Git 강의자료는 학생 대상, 배포 커밋, 실제 코드 바이트까지 확인했다.
- 기존 IDE 연결이 거부되는지 확인하고, 만료에 따른 거부와 구분하기 위해 복원한 DB에서 해당 세션과 토큰 폐기 상태를 대조했다. 학생이 새로 로그인해 60점 → 100점의 제출 이력을 조회하고 다시 60점을 받았다. 학기 정산 CSV와 제출물 ZIP의 최신 답안은 세 번째, 최고점 답안은 두 번째와 일치했다.
- 잘못된 백업 검사값과 두 번째 복원 요청은 두 방식 모두 거부했다. 원본 장비에서 자신의 전달 파일을 열거나 별도로 확인한 전달 파일 검사값이 다른 경우에는 시험 서버를 시작하지 않았다.

| 대조 자료 | 모의 시험 결과 | 원본 준비 / 교체 시험 | 한계 |
| --- | --- | --- | --- |
| [최신 데이터 사본](../../scripts/recovery_trial/recovery-latest.json) | 14개 통과 | 47.42초 / 38.93초 | 합성 좌석 인증 정보 교체 전 백업과 별도 사본에서 강의자료를 회수하기 전의 백업은 거부했다. |
| [백업과 최신 파기 대장](../../scripts/recovery_trial/recovery-ledger.json) | 13개 통과 | 55.74초 / 32.98초 | 담당자 확인 누락과 잘못된 식별자 거부 후 합성 확인으로 진행했다. 권한과 공개 이력은 기관의 별도 최신 기록이 필요하다. |

표의 시간에는 서버 설치, HTTPS 접속과 프로그램 확인, 수업 처리, 중지와 정리가 포함된다. 가상 서버 생성, 의존성 준비, 장비 간 전송과 사람의 확인은 제외했다. 기관 복구 시간 보장에는 사용할 수 없다.

### 전산 담당자의 시험 순서

1. [배포 파일 확인](../operations/python-delivery-signatures.md#r1011-복원-시험)을 마친 뒤 **서로 다른 시험용 Ubuntu 24.04 장비 두 대**에 각각 압축을 푼다. 양쪽에서 일반 사용자로 실행한다. 운영 서버와 학생 계정은 사용하지 않는다.
2. 두 장비의 Bash에서 `umask 077`과 `sha256sum -c SHA256SUMS`를 실행해 모두 통과했는지 확인한다. 각각 `python3.12 -IB Autograde-Recovery.pyz prepare --install-grader`로 Python·npm 패키지를 준비하고 로컬 채점 이미지를 확인한다. 전용 환경과 내부 포트 18080~18082 등 요구 사항은 동봉한 안내서를 따른다.
3. 원본에서 `python3.12 -IB Autograde-Recovery.pyz source --output ./source-latest`를 실행한다. **원본 시험 종료**가 표시되면 `source-latest/classroom-private.tar.gz`만 교체 서버의 시험 ZIP을 푼 폴더로 안전하게 전송한다. 출력된 SHA-256은 별도 경로로 확인한다. 이 파일에는 합성 수업의 MFA 정보까지 들어 있으므로 보고서·공유 드라이브·채팅에 첨부하지 않는다.
4. 교체 서버에서 아래 명령을 실행한다. 원본 장비가 표시한 검사값을 입력한다.

```bash
(
  set -e
  chmod 600 ./classroom-private.tar.gz
  read -r -p '원본 서버에서 확인한 SHA-256 > ' pin
  python3.12 -IB Autograde-Recovery.pyz recover --transfer ./classroom-private.tar.gz --sha256 "$pin" --output ./check-latest
)
```

5. `check-latest/recovery.html`과 `recovery.json`을 확인한다. 양쪽의 비공개 전달 사본은 모두 파기한다. 시험을 중단했다면 임시 서비스의 중지 여부와 보존된 전용 폴더 안내를 먼저 확인한다. 전용 VM을 폐기할 때는 로컬 채점 이미지와 준비 캐시도 함께 정리한다.
6. 파기 대장 방식은 원본에서 `source --mode ledger --output ./source-ledger`로 새 시험을 만든 뒤 3~5단계를 반복한다. 새 검사값과 새 출력 폴더를 사용한다. 최신 사본에서 차단된 복원을 우회하는 용도로 사용하지 않는다.

**기관의 실제 수업 복원**은 설치본의 [8단계](../../scripts/deploy/INSTITUTION-PYTHON.md#8-다른-서버에서-수업-이어가기)에서 진행한다. 모의 시험 도구에는 기존 서버 경로나 학교 백업을 입력하는 기능이 없다. 설치 후 파일 변경을 대조하려면 [R10.11 설치본 검사](../operations/python-delivery-review.md#r1011-교체-서버-설치본-대조)를 사용한다.

### 버전 전환과 재제출 시험

2026년 12월 16일 Mac과 Ubuntu 가상 서버의 각 환경에서 신규 설치 27개와 R10.10 → R10.11 → R10.10 갱신·복귀 30개 검사를 통과했다. 같은 저장 형식을 사용하며 전환 식별자는 `restore-publications-r10.10-r10.11`이다. 이전 버전으로 복귀하면 추가 공개 이력 검사가 사라진다.

별도 수업 시험에서 환경별로 모의 학생 40명, 채점 작업자 4개, 제출 80건, 중복 요청 16건을 사용했다. 각 환경에서 20명은 점수가 올랐고 20명은 떨어졌다. 결과 80개, 이전 점수 40개, 두 기준의 정산과 로그아웃 40건을 확인했다. 28개 점검이 통과했다.

| 환경 | 접수 p95, 첫 제출 / 재제출 | 공개 p95, 첫 제출 / 재제출 |
| --- | --- | --- |
| Mac ARM64 | 0.536초 / 0.392초 | 28.274초 / 26.815초 |
| Ubuntu 24.04.5 ARM64 VM | 0.468초 / 0.609초 | 17.755초 / 18.433초 |

이 시험은 장비 내부의 HTTPS 연결과 로컬 Docker를 사용했다. 실제 학교 네트워크, x86-64 장비와 40대의 독립 IDE에서는 별도 측정이 필요하다.

## R10.10 테스트 표와 설치 패키지 준비

교수자에게는 [Mac 시연판 R10.9](python-release-rehearsal.md#교수자에게-전달할-파일)를 제공한다. 전산 담당자는 [기관용 두 ZIP과 서명 확인 절차](../operations/python-delivery-signatures.md#r1010-기관-설치-시험)를 사용한다. 두 배포본의 Python 패키지에서 `autograde/` 아래 199개 파일의 경로와 내용이 일치했다. 패키지 파일 자체의 검사값은 다르다. R10.8 설치본에서는 테스트 표를 직접 붙여넣을 수 없다.

### 교수자가 확인할 수업 흐름

1. `Autograde-Institution-Evaluation-R10.10.zip`을 풀고 **Python-Readiness.html**을 연다. 설치 담당자는 **README.md**에 따라 시험용 서버를 준비한다. 아래 모의 수업 명령으로 만든 임시 수업은 시험 종료와 함께 정리되므로 직접 출제할 때는 별도 시험 수업을 사용한다.
2. 교수자 화면에서 [두 정수 덧셈 테스트 표](../operations/python-class-demo.md#표에서-여러-테스트-추가)를 붙여넣는다. 배점 60점과 40점, 공개 범위를 확인한다. 학생 미리보기와 연습 파일에서 비공개 테스트의 입력과 정답이 보이지 않는지 확인한 뒤 공개한다.
3. 합성 학생으로 첫 답안, 수정 답안, 다시 틀린 답안을 제출한다. 각 결과에서 60점 → 100점 → 60점으로 점수가 바뀌고 통과 시 실패 안내가 사라지는지 확인한다.
4. 학기 정산에서 최신과 최고 기준으로 각각 CSV와 ZIP을 받는다. 최신 60점에는 세 번째 답안, 최고 100점에는 두 번째 답안이 있어야 한다. 점수뿐 아니라 내려받은 코드와 원본을 비교한다.

### 수업 전에 설치 파일 준비하기

Ubuntu의 첫 설치 중 TypeScript를 받다가 npm 연결이 끊겼다. 저장소에 접속할 수 있을 때 미리 받아 두면 수업 직전의 다운로드 실패를 줄일 수 있다. 평가 ZIP을 푼 폴더에서 **같은 장비의 일반 사용자**로 실행한다. Python 3.12, Node.js와 npm, 로컬 Docker 및 채점 이미지 등 장비 요구 사항은 동봉한 README에서 먼저 확인한다.

```bash
python3.12 -IB Autograde-Prepare.py prepare --cache "$HOME/ag-r1010-cache"
python3.12 -IB Autograde-Prepare.py verify --cache "$HOME/ag-r1010-cache"
python3.12 -IB Autograde-Prepare.py classroom --cache "$HOME/ag-r1010-cache" --class-size 40 --output ./trial-local
```

- `prepare`는 새 전용 경로에 pip와 npm 패키지를 준비하고 로컬 설치도 확인한다. `verify`는 저장소에 접속하지 않고 잠금 파일과 해시를 검증한다. 이 설정은 시스템 전체의 네트워크를 차단하지 않는다.
- `classroom`은 준비 상태를 다시 확인한 뒤 20~60명의 모의 수업을 실행한다. 로컬 Docker에 채점 이미지가 없는 경우에만 마지막 명령에 `--install-grader`를 추가한다. 결과는 `trial-local/class.html`에서 읽는다. 다시 실행할 때는 새 결과 폴더를 지정한다.
- 패키지가 빠지면 수업을 시작하기 전에 멈춘다. 기관 미러 또는 저장소 연결을 확인하고 같은 캐시로 `prepare`와 `verify`를 반복한다. 계속 실패하면 새 전용 경로를 사용한다. 캐시는 다른 장비에 복사하거나 학생에게 배포하지 않는다.

### 기관용 평가판 시험 결과

| 시험 환경 | 접수 응답 p95, 첫 제출 / 재제출 | 결과 공개 p95, 첫 제출 / 재제출 |
| --- | --- | --- |
| Mac ARM64 | 0.410초 / 0.503초 | 26.057초 / 26.301초 |
| Ubuntu 24.04.5 ARM64 가상 서버 | 0.492초 / 0.554초 | 17.969초 / 18.304초 |

한 장비에서 두 환경을 각각 시험했다. 각 환경에서 채점 작업자 4개, 모의 학생 40명, 제출 80건과 중복 요청 16건으로 확인했다. 첫 제출과 재제출의 결과 80건, 이전 점수 40건, 정산 파일 두 종류, 로그아웃 40건을 확인했다. p95는 각 구간에서 응답 시간의 95번째 백분위다. 별도 시험에서 패키지 저장소에 연결할 수 없도록 설정하고 각 환경에서 20명이 두 번씩 제출했다. 두 환경 모두 28개 점검을 통과했다. 실제 학교 네트워크와 좌석 PC에서의 지연은 별도로 측정한다.

신규 설치 27개, R10.8에서 갱신 후 복귀 32개 검사를 각각 통과했다. R10.10에서 표로 만든 비공개 초안의 파일과 학생 미리보기가 복귀 후 유지됐다. R10.4는 R10.8을 거쳐야 한다. 운영 서버를 전환하기 전에는 별도 장비에서 백업 복원을 확인하고 [설치본 대조](../operations/python-delivery-review.md#r1010-설치본-대조)를 진행한다.

## R10.8 문법 점검과 정산

**수업 담당 교수자**는 [Mac 시연 ZIP](python-release-rehearsal.md#교수자에게-전달할-파일)에서 시작한다. **설치 담당자**는 [기관 전용 ZIP 두 개](../operations/python-delivery-signatures.md#r108-기관-설치-시험)를 확인한 뒤 `Autograde-Institution-Evaluation-R10.8.zip`을 풀고 **Python-Readiness.html**을 연다. 이 페이지에서 설치·복귀 결과와 운영체제별 수업 시험을 읽고 콜론 예시를 열어 볼 수 있다. 학생에게는 학생용 연습 ZIP만 전달한다.

### 강의실에서 확인할 순서

1. 전용 시험 분반에 **캠퍼스 자전거 대여료 계산하기**를 공개한다. 모의 학생으로 과제를 수령하고 `main.py`에서 조건문 끝의 콜론을 빠뜨린 채 공식 제출한다.
2. 0점이 공개되면 교수자 과제 상세 또는 제출·채점 현황에서 **문법 점검 예시 열기**를 선택한다. 프로젝터에는 새 탭만 공유한다. 학생 코드와 명단이 없는 화면에서 예시를 고른 뒤 힌트와 수정 예시를 차례로 연다.
3. 콜론을 복구한 정답을 제출한다. 학생의 최신 점수 100점과 이전 최고 0점을 대조한다. 다른 학생에게도 같은 오류가 있으면 링크는 유지된다. 마지막 오류가 해결된 뒤 결과를 새로 열면 링크가 사라지고 기존 주소도 열리지 않는다. 이미 띄운 설명 탭은 직접 닫는다.
4. **학기 과제 정산**에서 같은 과제와 기준으로 성적표와 전체 학생 제출물을 받는다. CSV와 ZIP의 제출 ID, 점수, 제출 코드를 대조한다. [설치본 대조](../operations/python-delivery-review.md#r108-설치본-대조)는 전산 담당자와 진행한다.

### 설치 담당자의 재현 절차

평가 ZIP에 있는 **README.md**의 순서대로 설치 파일을 확인하고 전용 장비에서 모의 수업을 실행한다. 갱신·복귀 시험은 아래 R10.4 원본이 추가로 필요하다. `upgrade-plan`은 두 방향에서 모두 `python-precheck-r10.4-r10.8`을 표시해야 한다. 연습 ZIP은 두 버전에서 유지된다. R10.4로 복귀한 후에는 문법 설명 화면을 사용할 수 없다.

| R10.8 원본 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Python.tar.gz` | `0b817534bff5c518949477f023ecf6ca88109e6e23fbdd98c49ccf7128785d44` |
| `Autograde-Check.pyz` | `25ce647e74a5a3d579915ba494620dc7d2cd7bb06e00d6ab5b16353c1fc4488a` |
| `Autograde-Classroom.pyz` | `880552109ad67ccd3790f568b8d0189e7a190282b0ee84740c19c2bfeee5e302` |
| 포함된 학생 실습 ZIP | `cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6` |

R10.7 시연판과 R10.8 기관 설치본의 서버 wheel을 풀어 비교했다. 실행 파일과 리소스는 일치하고 배포 설명과 파일 목록인 `METADATA`, `RECORD`만 다르다. 각 배포본의 고유 해시를 확인한다.

### 2026년 12월 16일 모의 수업 결과

Apple Silicon Mac과 이 장비에서 실행한 Ubuntu 24.04.5 ARM64 가상 서버에서 각각 신규 설치 26개, 갱신·복귀 31개, 동시 수업 27개 항목을 통과했다. 두 환경은 연산 자원을 공유했으며 실제 교내망을 거치지 않았다. 각 환경에서 작업자 4개로 모의 학생 40명의 첫 제출과 재제출을 처리했다. 40명씩 두 번 시험한 결과로 해석한다.

| 환경 | 첫 제출 접수 P95 | 재제출 접수 P95 | 첫 접수부터 점수 공개 P95 | 재접수부터 점수 공개 P95 |
| --- | ---: | ---: | ---: | ---: |
| macOS · Python 3.12.7 | 0.503초 | 0.521초 | 26.616초 | 27.513초 |
| Ubuntu · Python 3.12.3 | 0.690초 | 0.697초 | 20.244초 | 20.400초 |

P95는 시간순으로 정렬한 측정값의 95% 지점이다. 접수는 제출 요청 시작부터 서버 응답까지 측정했고, 공개는 서버가 기록한 접수 시각부터 점수 공개까지 측정했다. 두 구간은 겹칠 수 있다. 교수자에게는 “접수증은 먼저 나오고 점수는 채점 후 갱신됩니다”라고 안내한다.

각 환경에서 20명은 60점에서 100점으로, 20명은 100점에서 60점으로 변경됐다. 학생별 결과 80건과 이전 최고점 40건을 확인하고 최신 제출·공개 최고점 기준별로 성적표와 전체 ZIP 원본을 대조했다. 의도적으로 재전송한 요청 16건은 기존 접수번호를 반환했다. 자동 재시도는 없었고 40명 모두 로그아웃 후 접근이 거절됐다. 문법 예시 확인용 분반은 수업 시간 측정에서 제외했다.

## R10.4 학생 포털 연습 파일

아래는 연습 ZIP 배포를 도입한 R10.4의 시험 기록이다. R10.8의 갱신·복귀 시험에는 이 버전의 설치 원본을 사용한다. 교수자용 ZIP과 전산 담당자용 ZIP에는 정답이 들어 있어 학생에게 전달하면 안 된다.

설치 담당자는 [기관용 파일 2개를 확인](../operations/python-delivery-signatures.md#r104-기관-설치-시험)한 뒤 `Autograde-Institution-Evaluation-R10.4.zip`을 풀고 **Python-Readiness.html**을 연다. 상단에서 Ubuntu와 Mac 40명 결과를 전환할 수 있다. 같은 폴더의 **README.md**에 수업 시연과 재현 절차가 있다.

1. [설치 안내서](../../scripts/deploy/INSTITUTION-PYTHON.md)에 따라 전용 시험 서버를 준비한다. 프로그램의 `source/release/Autograde-Python-Lab.zip`은 자동으로 설치된다. 학생 데이터 폴더에 HTML을 복사하지 않는다.
2. [교수자 배포 절차](../operations/instructor-web-mvp.md#python-과제를-학생-포털에서-연습하게-하기)대로 공개 연습 예제가 있는 과제를 선택한다. **학생 포털에 배포** 전까지 학생에게는 연습 파일이 제공되지 않는다. 허용 후 모의 학생으로 내려받고 중단 후에는 새로 받지 못하는지 확인한다. 저장한 파일은 회수되지 않는다.
3. IDE에서 공식 제출하고 [학기 과제 정산](../architecture/semester-assignment-results.md)으로 성적표와 같은 기준의 제출물을 받는다. 연습 ZIP을 받은 것만으로 점수나 수령 기록이 생기지 않는다.
4. [설치본 대조](../operations/python-delivery-review.md#r104-실습-환경-포함-설치본-대조)에서 프로그램과 연습 파일을 함께 검토한다. 파일이 누락되면 임의의 ZIP을 복사하지 말고 원본 설치본과 검사값을 다시 확인한다.

| 내부 평가용 파일 | SHA-256 |
| --- | --- |
| R10.4 `Autograde-Institution-Python.tar.gz` | `bcf704bf59d4403dbd4478fd38ea4d1ca5a557db9ac965cb21ca7e29b3e4e1b4` |
| R10.4 `Autograde-Check.pyz` | `1c584880afa483f437a6795e79388b531be7c65372987acbcdf3d97b06b5e1ca` |
| R10.4 `Autograde-Classroom.pyz` | `93bca3fa29784bbba2dc8532671942076b9604edaf09d7e72299d8ab1d0d0eaa` |
| 포함된 실습 ZIP | `cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6` |

2026년 12월 16일 Apple Silicon Mac의 임시 HTTPS 서버, Python 3.12.7, Linux ARM64 Docker 채점기에서 신규 설치 25개와 R9.8 → R10.4 → R9.8 전환 29개 항목이 통과했다. 학생의 다운로드 파일과 교수자가 미리 본 파일을 대조했고 허용 전·중단 후의 다운로드와 잘못된 요청을 차단했다. 허용 상태에서 구버전으로 돌아가도 제출물과 점수는 유지되며 구버전에는 배포 기능이 없다. 이 동작은 배포 중단과 다르므로 새 버전을 다시 적용할 때는 허용 상태를 확인한다.

시험 장비에서만 아래 명령을 실행한다. `OLD`는 아래 표의 R9.8 원본 절대 경로, `IMAGE`는 같은 컴퓨터에서 확인한 격리 채점 이미지의 전체 다이제스트 참조다. 모의 수업에는 CPU에 맞는 `Autograde-Python-Grader-linux-arm64.pyz` 또는 `Autograde-Python-Grader-linux-amd64.pyz`를 실행기와 같은 폴더에 둔다. 매회 새 보고서 경로를 사용한다.

```sh
python3.12 -IB Autograde-Check.pyz \
  --kit Autograde-Institution-Python.tar.gz --sha256 bcf704bf59d4403dbd4478fd38ea4d1ca5a557db9ac965cb21ca7e29b3e4e1b4 \
  --previous "$OLD" --previous-sha256 52c7f942840ec99a52ddd26fde82bc618a91c32fa8842ab4799bddcbec6c19fc \
  --image "$IMAGE" --report r104-switch.json
python3.12 -IB Autograde-Classroom.pyz --verify-only
python3.12 -IB Autograde-Classroom.pyz --class-size 40 --output my-class
```

**40명 수업 시험 결과**는 `my-class/class.html`에서 확인한다. 2026년 12월 16일 Ubuntu 24.04.5 LTS ARM64 가상 머신에서도 신규 설치 25개와 버전 전환 29개 항목이 통과했다. 두 환경에서 각각 채점 작업자 4개를 사용해 모의 학생 40명이 두 번씩 제출했다. 아래는 환경별로 한 차례씩 측정한 95번째 백분위 시간이다. 접수와 결과 공개의 시작 시점은 각각 제출 요청과 서버 접수다.

| 환경 | 첫 접수 응답 | 재접수 응답 | 첫 결과 공개 | 재제출 결과 공개 |
| --- | ---: | ---: | ---: | ---: |
| Mac ARM64 | 0.373초 | 0.399초 | 25.483초 | 25.326초 |
| Ubuntu ARM64 가상 머신 | 0.514초 | 0.598초 | 18.508초 | 17.994초 |

장비별로 학생 포털에서 결과 80건을 대조했다. 20명의 점수가 올랐고 20명은 내려갔다. 40명 모두 이전 최고점과 로그아웃을 확인했고 최신 제출과 최고점 기준으로 성적표와 전체 제출물 ZIP을 각각 검증했다. 같은 요청을 의도적으로 16회 더 보내도 공식 제출은 80건만 기록됐다. 자동 재시도는 없었다. 같은 물리 장비에서 각각 실행한 결과로 실제 수용 인원이나 운영체제별 성능 우위를 보장하지 않는다.

개발용 복제본은 `python3.12 -IB scripts/build_python_institution.py --trial --python-lab /path/to/Autograde-Python-Lab.zip --output new/Autograde-Institution-Python.tar.gz`로 만든다. `--python-lab`을 생략하면 준비된 브라우저 실행 환경 캐시에서 다시 만든다. 같은 소스와 도구로 두 경로의 출력이 바이트 단위로 일치했다. 새 파일의 해시가 다르면 위 시험 성적을 인용하지 않는다.

## R9.8 분반별 결과 화면 연결

설치 직후 전산 담당자는 [오프라인 설치본 대조](../operations/python-delivery-review.md#r98-실제-설치본-대조)에서 패키지와 제품 소스를 확인하고 해당 서버의 구성 목록을 저장할 수 있다.

기관 설치 담당자는 [설치 안내서 5단계](../../scripts/deploy/INSTITUTION-PYTHON.md#5-관리자-인증과-분반-연결)에 따라 개인 관리자 계정의 2단계 인증을 마친다. **수업 설정 → 교수자 결과 화면**에서 수업명과 학기, 분반을 확인하고 **이 분반 연결**을 누른다. **제출·채점 현황**에서 해당 수업이 선택되어 있는지 확인한다. 권한과 성적 공개 설정은 유지된다.

| 평가 파일 | SHA-256 |
| --- | --- |
| R9.8 `Autograde-Institution-Python.tar.gz` | `52c7f942840ec99a52ddd26fde82bc618a91c32fa8842ab4799bddcbec6c19fc` |
| R9.8 `Autograde-Check.pyz` | `aa86bfba571edccb1aea05ec0239d77bd6c51e85fd91014e95421c5634cecb2b` |

2026년 12월 16일 Apple Silicon Mac의 임시 HTTPS 환경에서 위 두 파일로 신규 설치 24개와 R9.6 → R9.8 → R9.6 갱신·복귀 28개 항목을 통과했다. R9.7은 교수자 시연 자료만 갱신했다. 기관 서버 갱신 계획의 전환 식별자는 `results-scope-r9.6-r9.8`이며 데이터 이관이나 프록시 경로 수정이 필요하지 않다. 전환 전에는 최신 백업과 복원 점검이 필요하다.

1. **연결 전**에 같은 교과목의 다른 분반을 열어 현재 설정을 확인한다. 연결할 분반은 운영 중이어야 한다. 담당 계정의 권한은 **교수자 계정 관리**에서 따로 지정한다.
2. **연결 후**에는 해당 분반의 새 결과 화면과 기본 화면이 모두 열리는지 확인한다. 연결을 해제한 뒤 기존 탭에서 다시 조회하면 이 분반의 새 화면 API 접근은 중단된다. 다른 분반의 연결은 유지된다.
3. **저장 실패 시**에는 분반 설정을 다시 연다. 설정 파일이나 분반 정보가 바뀌면 이전 탭에서는 덮어쓸 수 없다. 백업을 만들 수 없다면 서버의 쓰기 권한과 저장 공간을 점검한다. 설정 파일을 수동으로 되돌리기 전에 다른 분반에서 이후 변경한 내용이 있는지 확인한다.
4. **복귀 후**에는 R9.6에서 같은 분반의 결과가 열리는지 확인한다. 이 버전의 설정 변경은 설치 안내서의 터미널 절차를 이용한다.

시험 결과 JSON에서 신규 설치는 `web_results_scope`, 갱신·복귀는 `scope_transition`과 `scope_revert`가 모두 참인지 확인한다. 별도의 Chrome 점검에서는 320·390·820·1220·1360px에서 운영 전, 연결 전, 연결 후 화면의 가로 넘침과 확인란을 검사했다. 합성 계정과 로컬 네트워크만 사용했다.

## R9.6 기관 평가판의 채점 규칙 확인

R9.6의 [60명 동시 제출 결과와 재현 절차](python-https-acceptance.md#r96-python-동시-제출-비교)에서 접수와 채점 시간을 확인한다. 아래 값은 시험한 두 파일에만 해당한다. 기관의 정식 배포 서명을 대신하지 않는다.

| 평가용 파일 | SHA-256 |
| --- | --- |
| R9.6 `Autograde-Institution-Python.tar.gz` | `3960c8b748e68e2ce7b8109e6fca9387bcca057996e04f165c40ebc10b3700d8` |
| R9.6 `Autograde-Check.pyz` | `e7731f792f4b2df5fd31acd27dfd728db3d03fc32ea249d9a6f42dc7b8c1d935` |

2026년 12월 16일 Apple Silicon Mac에서 위 두 파일로 신규 설치 **23개**와 R9.5 → R9.6 → R9.5 갱신·복귀 **29개** 검사를 통과했다. 합성 계정의 점수는 60 → 100 → 60 → 60점이었다. 복귀 후 원본 4건, 최신 60점과 최고 100점을 포털, CSV, 제출물 ZIP에서 대조했다. 중간에 새 채점 규칙을 임시로 적용했을 때는 프로그램 교체 전에 복귀가 거절됐다. 이 검사는 실습 중인 학교 서버를 변경하지 않는다.

**갱신 전**에는 원본 R9.5와 R9.6의 검사값을 확인하고 R9.6 설치 도구에서 `upgrade-plan`을 실행한다. 전환 식별자가 `python-first-case-r9.5-r9.6`인지 확인한다. 서버와 채점 작업을 멈추고 최신 백업과 복원 검사를 마친 후 설치 안내서 9단계에 따라 진행한다. 이 경로에서는 SQLite 스키마와 Nginx 설정을 유지한다. R9.6에서는 R9.5 과제의 기존 제출과 새 답안을 함께 확인할 수 있다.

**복귀 전**에는 갱신 이후의 제출까지 포함한 최신 백업을 다시 만든다. R9.6에서 새로 검증한 과제나 해당 규칙을 참조한 제출이 있으면 R9.5에서 채점하지 못할 수 있다. 보관된 과제도 검사한다. 시험 중에는 이전 과제의 재제출과 정산부터 확인하고 복귀 가능 여부를 판단한 다음 새 과제를 등록한다.

| 전환이 중단된 이유 | 담당자 조치 |
| --- | --- |
| `incompatible_grading_recipe` | 새 규칙이 필요하다. R9.6을 유지하고 호환되는 배포본을 준비한다. 제출이나 과제를 지워서 전환을 강행하지 않는다. |
| `grading_recipe_unverified` | 서버와 작업자 종료, SQLite 상태, 채점 파일의 경로와 무결성을 확인한다. DB 보조 파일을 직접 삭제하지 않는다. |
| `backup_mismatch` | 마지막 제출 이후의 코드와 점수가 포함된 새 백업을 만들고 해시와 복원 결과를 재확인한다. |

임시 시험 호스트에서 아래 명령으로 신규 설치 및 갱신·복귀를 함께 검사한다. `OLD`에는 원본 R9.5 파일의 절대 경로, `IMAGE`에는 준비한 로컬 채점기 이름과 다이제스트를 넣는다. 출력 파일은 새 경로를 지정한다.

```sh
python3.12 -IB Autograde-Check.pyz \
  --kit Autograde-Institution-Python.tar.gz --sha256 3960c8b748e68e2ce7b8109e6fca9387bcca057996e04f165c40ebc10b3700d8 \
  --previous "$OLD" --previous-sha256 f3ecc5c45898ac5c4c5d27186bcb2d833fb9315e21c034c04b5eb253c3c20ab1 \
  --image "$IMAGE" --report my-switch-r96.json
```

## R9.5 기관 평가판으로 동시 제출 확인

설치 담당자는 `Autograde-Institution-Evaluation-R9.5.zip`의 SHA-256이 `cca53d6a9a7056b45c247068dafb02f94c55db8d8f44a11bf08837f79a6ebc6f`와 일치하는지 확인한다. 새 폴더에 모두 풀고 `Python-Readiness.html`에서 두 장비의 시험 결과를 확인한다. 실제 시험 명령은 동봉한 `README.md`를 따른다. 학생에게는 이 ZIP을 전달하지 않는다. 교수자에게는 별도 [5분 시연 자료](python-release-rehearsal.md#r95-교수자-수업-시연과-학생용-연습)를 제공한다.

2026년 12월 16일 두 시험 환경에서 각각 신규 설치 23개, R9.3 → R9.5 → R9.3 갱신 및 복귀 27개 항목을 통과했다. 이어서 각 환경의 작업자 4개로 합성 학생 한 명당 2회 제출했다. 아래 시간은 초 단위 P95다. 접수는 전송 시작부터 접수 응답, 공개는 서버가 접수한 시각부터 채점 결과가 공개된 시각까지다. 두 구간이 겹칠 수 있어 서로 더하지 않는다.

| 환경 | 학생 | 제출 | 중복 요청 | 첫 접수 | 재접수 | 첫 결과 공개 | 재제출 결과 공개 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Apple Silicon Mac | 60 | 120 | 24 | 0.489 | 0.468 | 55.173 | 55.972 |
| Ubuntu 24.04.5 ARM64 가상 서버 | 40 | 80 | 16 | 0.436 | 0.562 | 25.321 | 25.558 |
| 같은 Ubuntu를 재부팅하고 최종 ZIP에서 재시험 | 40 | 80 | 16 | 0.505 | 0.479 | 27.662 | 25.844 |

각 시험에서 학생 절반은 점수가 올랐고 나머지 절반은 내려갔다. 학생 포털 결과, 이전 최고점, 최신과 최고점 기준 각각의 정산 CSV와 제출물 ZIP, 로그아웃을 확인했다. 세 시험 모두 자동 재시도는 0건이었다. 수강 인원과 운영체제가 달라 환경별 성능 순위나 실제 교내망의 응답 시간을 이 기록으로 보장할 수 없다.

Ubuntu에서 Docker 그룹을 적용하기 전에 로그인한 세션은 채점 이미지 설치를 시작하지 못했다. 일반 사용자로 다시 로그인한 뒤 `id -nG`와 `docker info`를 확인한다. 최종 ZIP은 재부팅 후 새 세션에서 `sha256sum -c SHA256SUMS`, `python3.12 -ISB Autograde-Classroom.pyz --verify-only`, `python3.12 -ISB Autograde-Classroom.pyz --install-grader` 순서로 시험했다. 이미 일치하는 채점기가 있으면 재사용한다.

평가 자료를 다시 만들 때는 아래 7개 배포 파일과 네 번의 실제 시험에서 받은 `mac-switch.json`, `ubuntu-switch.json`, `mac-class.json`, `ubuntu-class.json`을 한 폴더에 둔다. 각각 설치·갱신과 동시 접수 결과다. 검사값, 시나리오, 측정 항목, 환경을 대조한다. 시험 시각과 측정값이 달라지면 새 ZIP의 해시도 달라진다.

- 설치본, 설치 점검 도구와 공개 접속 점검 도구
- ARM64, AMD64 채점기
- `Autograde-Classroom.pyz`와 `export_classroom_proxy.py`

```sh
python3.12 -IB scripts/build_python_evaluation.py --release R9.5 \
  --source "$TRIAL_FILES" --output Autograde-Institution-Evaluation-R9.5.zip
```

## R9.5 제출별 피드백 보존

2026년 12월 16일 Apple Silicon Mac에서 합성 학생과 임시 HTTPS 서버로 신규 설치 23개, R9.3 → R9.5 → R9.3 갱신·복귀 27개 항목을 모두 확인했다. Python 3.12.7, Linux arm64 격리 채점기, SQLite, Nginx와 Next.js를 사용했다. R9.4는 Ubuntu 학생용 설치판이므로 직전 기관용 서버는 R9.3이다.

1. MFA로 로그인한 교수자가 제출 원본, 점수, 학생에게 공개한 피드백을 함께 조회한다. 60점과 100점의 원본과 해당 시도의 힌트를 대조한다. 학생 세션이 같은 검토 주소에 접근하면 교수자 인증으로 이동해야 한다.
2. 갱신 전에 제출한 기록도 확인한다. R9.5에서는 해당 제출에 공개된 정보만 읽고 새 데이터베이스 필드를 요구하지 않는다. R9.3으로 되돌린 뒤 원본과 이력, 학기 정산 결과를 대조한다. 이전 버전에서는 새 피드백 패널이 보이지 않는다.
3. `receipt_feedback`은 두 시험에서, `feedback_transition`과 `feedback_revert`는 갱신 시험에서 확인한다. 이 결과는 `synthetic=true`, `production_approved=false`인 평가용이다. 학교망과 실제 실습실 인수는 별도다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Python.tar.gz` | `f3ecc5c45898ac5c4c5d27186bcb2d833fb9315e21c034c04b5eb253c3c20ab1` |
| `Autograde-Check.pyz` | `caf965b2402919bca30b9c02e7040987b171da699e2e93791b18660536e79173` |
| 서버 wheel | `fc54a423a105731b15a9e0a9cdd3ce7e44023c7ff3687febdcc65cfb69bd6105` |

아래 준비 절차에 따라 `IMAGE`에 다이제스트를 포함한 승인 채점 이미지를, `OLD`에 R9.3 원본 파일 경로를 지정한다. 시험 도구의 SHA-256을 먼저 대조한다. 결과 파일은 새 경로여야 한다.

```sh
python3.12 -IB Autograde-Check.pyz \
  --kit Autograde-Institution-Python.tar.gz --sha256 f3ecc5c45898ac5c4c5d27186bcb2d833fb9315e21c034c04b5eb253c3c20ab1 \
  --previous "$OLD" --previous-sha256 e9b3219b61f182dab474737c3485ac6ec6810d37fb2bef51fbc5e40202f98917 \
  --image "$IMAGE" --report my-switch-r95.json
```

## R9.3 실습 초안 복귀 시험

2026년 12월 16일 Apple Silicon Mac의 임시 수업에서 신규 설치 22개와 R9.2 → R9.3 → R9.2 갱신·복귀 26개 점검 항목을 모두 통과했다. 이번 검사는 Python 3.12.7과 Linux arm64 채점 이미지, 로컬 HTTPS, Nginx, Next.js를 사용했다. 설치 패키지는 `--trial`로 만들었다. 기관망과 해당 학교의 실습실 PC는 이 시험의 범위에 포함되지 않는다.

1. 처음에는 검토 이력이 없는 두 서버 사이의 갱신 계획을 거부했다. 변경한 서버 모듈 6개와 실습 자료 1개를 대조하고 저장 형식 선언, 잠금 파일, 프록시 설정이 동일함을 확인했다. 검토한 두 서버의 해시 조합만 전환 대상으로 등록했다.
2. 교수자 로그인 후 실습 선택의 두 번째 문제로 비공개 초안을 만들었다. 같은 요청을 다시 보냈을 때 최초 초안이 열렸다. 학생용, 정답, 오답, 채점 ZIP 4개를 HTTPS로 내려받아 내부 파일과 테스트 5개를 확인했다.
3. 실제 갱신 후 만든 초안을 R9.2에 복귀한 뒤 다시 열었다. 이전 화면에는 새 실습 선택 메뉴가 없고, 초안의 네 ZIP은 복귀 전과 각각 바이트 단위로 같았다. 학생 재제출 전후의 최신 점수와 정산 원본도 확인했다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Python.tar.gz` | `e9b3219b61f182dab474737c3485ac6ec6810d37fb2bef51fbc5e40202f98917` |
| `Autograde-Check.pyz` | `7cd497f9d30f6c5b207cf6751ece3ff570b9cdff42d295da7806746f76e699df` |
| 서버 wheel | `bfa89d234818a05d2549e0b4f2114fcce54f888ab1b5026c7d0d59fb619f4351` |

아래의 준비 절차대로 채점 이미지를 준비한 뒤 `OLD`에 별도로 보관한 R9.2 설치본 경로를 지정한다. 결과 파일은 새 경로여야 한다.

```sh
python3.12 -IB Autograde-Check.pyz \
  --kit Autograde-Institution-Python.tar.gz --sha256 e9b3219b61f182dab474737c3485ac6ec6810d37fb2bef51fbc5e40202f98917 \
  --previous "$OLD" --previous-sha256 d1f933a4bcbb9527280fdd2be4f2bfeaa6287dd43567feaa9db2c7dae8031516 \
  --image "$IMAGE" --report my-switch-r93.json
```

## R9.2 접수와 채점 진행 확인

2026년 12월 16일 Apple Silicon Mac의 일회용 설치 환경에서 신규 설치 21개와 R9.1 → R9.2 → R9.1 갱신·복귀 24개 항목을 통과했다. 학생 계정이 교수자용 집계를 조회할 수 없는지, 접수 직후와 공개 후의 집계가 답안과 일치하는지, 두 포털에서 해당 웹 파일을 제공하는지 확인했다. 복귀 뒤에는 새 집계 요청이 거절됐고 최신 점수·직전 대비 변화·정산 원본을 대조했다. [브라우저 및 동시 제출 시험](python-https-acceptance.md#r92-채점-대기와-결과-공개)은 소스에서 실행한 별도 검증이다.

| 시험 파일 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Python.tar.gz` | `d1f933a4bcbb9527280fdd2be4f2bfeaa6287dd43567feaa9db2c7dae8031516` |
| `Autograde-Check.pyz` | `93f47f3ec04f444ac28a952d97c86130862cf5e9971affd00d666a39192a19af` |
| 서버 wheel | `5355e72618a9b07de081020b922985acbe57954523d591b59dc7772523acaec1` |

별도로 보관한 R9.1 설치 원본을 `OLD`로 지정해 다음 명령으로 검증한다. 시험 장비와 채점 이미지는 아래 준비 절차를 따른다. 기관이 인수한 운영판과 구분하기 위해 이 파일은 `--trial`로 만들었다.

```sh
python3.12 -IB Autograde-Check.pyz \
  --kit Autograde-Institution-Python.tar.gz --sha256 d1f933a4bcbb9527280fdd2be4f2bfeaa6287dd43567feaa9db2c7dae8031516 \
  --previous "$OLD" --previous-sha256 0130d6d80c64f502e3577e0d989e639fd5225a56d834c4cd433d5d5950070cac \
  --image "$IMAGE" --report my-switch.json
```

## R9.1 재제출 비교와 이전 버전 복귀

2026년 12월 16일 Apple Silicon Mac의 일회용 설치 환경에서 Python 3.12.7, Next.js, Nginx, SQLite와 Linux arm64 채점기로 검증했다. 같은 서버 wheel을 [교수자용 실습 ZIP](python-release-rehearsal.md#r91-재제출-비교-실습)과 기관 설치본에 넣었다. 이 절의 기록은 Mac에서 얻었다. Ubuntu와 실제 교내 환경은 별도 인수 대상이다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Python.tar.gz` | `0130d6d80c64f502e3577e0d989e639fd5225a56d834c4cd433d5d5950070cac` |
| `Autograde-Check.pyz` | `9f4d6a91284ebae1c3350950fab9190aeb137477c30d74654c4046fce6ffc1ae` |
| 서버 wheel | `f4e6ca9b8c522109d0aeaa7e82007267dba07a71cd8e26954c9628db2d46488a` |
| 이전 R9.0 설치 원본 | `7358d5d6f60fdbc63ad89b087dca02f2c0d27bac06da0c9101726aeb1dde3819` |

신규 설치 20개, 갱신·복귀 22개 항목을 확인했다. 합성 학생 한 명이 60점에서 100점으로 수정한 후, 배포본을 전환해 **실패 → 통과**에서 같은 학생의 최신 코드를 확인했다. 60점 답안을 다시 제출하자 **통과 → 실패**에 표시됐다. 학생 세션은 두 필터에서 모두 거절됐다. R9.0으로 복귀한 뒤 새 비교 필터는 거부됐고 기존 실패 명단과 코드는 유지됐다. 같은 과제에 다시 제출해 60 → 100 → 60 → 60점의 네 원본, 최신 60점과 이전 최고 100점, CSV와 ZIP을 대조했다.

설치 담당자는 두 파일을 새 폴더에 두고 아래처럼 실행한다. `OLD`는 별도 보관한 R9.0 원본 경로, `IMAGE`는 해당 시험 장비에 준비된 승인 채점 이미지 전체 이름이다. [갱신 전 확인할 사항](../../scripts/deploy/INSTITUTION-PYTHON.md#9-같은-서버에서-프로그램-갱신하기)을 읽고 운영 장비와 분리해 실행한다.

```sh
python3.12 -IB Autograde-Check.pyz \
  --kit Autograde-Institution-Python.tar.gz --sha256 0130d6d80c64f502e3577e0d989e639fd5225a56d834c4cd433d5d5950070cac \
  --previous "$OLD" --previous-sha256 7358d5d6f60fdbc63ad89b087dca02f2c0d27bac06da0c9101726aeb1dde3819 \
  --image "$IMAGE" --report my-switch.json
```

## R9.0 기관 평가판

2026년 12월 16일에 Apple Silicon Mac과 같은 기기 안의 Ubuntu 24.04.5 arm64 가상 서버에서 시험했다. 두 환경 모두 채점 작업자는 4개다. 가상 서버에는 CPU 6개와 메모리 8GiB를 할당했다. **모의 학생의 일괄 제출**을 측정했다. 시험 시간이 일부 겹치며 두 환경의 학생 수도 다르다. 아래 수치를 합산하거나 운영체제 성능 비교, 학교망 지연시간 또는 동시 접속 보장 인원으로 사용하지 않는다.

| 시험 환경 | 모의 학생 | 제출 건수 | 접수 p95 첫 제출 / 재제출 | 접수 후 결과 공개 p95 첫 제출 / 재제출 |
| --- | ---: | ---: | ---: | ---: |
| Ubuntu 가상 서버 | 40명 | 80건 | 0.644초 / 0.492초 | 25.664초 / 25.806초 |
| Mac | 60명 | 120건 | 0.627초 / 0.576초 | 59.463초 / 56.403초 |

학생마다 두 번 제출했다. 절반은 점수가 올랐고 나머지 절반은 내려갔다. 학생 포털에서 모든 결과와 이전 최고점을 대조하고, 최신 제출 기준과 공개 최고점 기준으로 두 정산 파일을 각각 확인했다. 같은 요청을 의도적으로 다시 보낸 횟수는 Ubuntu 16회, Mac 24회다. 두 환경 모두 오류에 따른 자동 재시도는 0회였다.

두 환경에서 각각 신규 설치 19개, 갱신·복귀 20개 항목을 확인했다. **R8.9 → R9.0 → R8.9** 전환 후에도 같은 학생의 60 → 100 → 60 → 60점 이력이 남았다. R9.0에서 생성한 검증 실패 기록을 복귀 후에도 교수자가 확인하고 오답 기대 점수를 수정해 검증했다. 미공개 과제는 학생에게 보이지 않았다. 검토한 전환 이름은 `instructor-practice-r8.9-r9.0`이다. 다른 설치 원본을 이 전환으로 승인하지 않는다.

| 시험 파일 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Evaluation-R9.0.zip` | `ed4d0f61340fc7b9fa9b13c3a9d862630dc2fd7cffb11f6b3a11637a6369b10c` |
| `Autograde-Institution-Python.tar.gz` | `7358d5d6f60fdbc63ad89b087dca02f2c0d27bac06da0c9101726aeb1dde3819` |
| `Autograde-Check.pyz` | `0f17e431086ce84b80f5fe106d715c50368c27e657937fe1bb45cd55f125c985` |
| `Autograde-Classroom.pyz` | `d1d73499a008ba925ef328f24bf7f04bc329bff256660288fd9f6d824f527bd4` |
| 이전 R8.9 설치 원본 | `a2f85e408a99ef2407f06d20f35be5bc62a090d7e106b0223c9df16bc707cd6f` |

압축을 풀고 `Python-Readiness.html`을 연다. [기관 담당자 안내](../../scripts/python_evaluation_r90.md)에 따라 설치 파일 확인, 합성 수업, 갱신과 복귀 순으로 진행한다. 최종 ZIP을 Ubuntu에서 다시 풀어 내부 목록과 대조하고 Linux arm64 이미지의 Python 격리 실행을 확인했다. amd64 설치와 교내 단말 실습은 별도로 진행한다.

**재구성 절차**는 아래와 같다. 1절의 설치 파일, 2종 채점기, 공개 경로 점검기, `export_classroom_proxy.py`를 새 폴더에 준비한다. `dir`은 이 폴더의 절대 경로다. 두 점검 도구를 만든 다음 위 안내대로 실제 시험한 `mac-switch.json`, `ubuntu-switch.json`, `mac-class.json`, `ubuntu-class.json`을 모아 마지막 명령을 실행한다. 새 시험은 시각과 측정값이 달라지므로 새 ZIP의 검사값을 기록한다.

```sh
python3.12 -IB scripts/build_python_acceptance.py --output "$dir/Autograde-Check.pyz"
python3.12 -IB scripts/build_classroom_trial.py --output "$dir/Autograde-Classroom.pyz"
# 두 환경에서 시험한 뒤 원본 JSON 4개를 모은 후 실행
python3.12 -IB scripts/build_python_evaluation.py --release R9.0 \
  --source "$dir" --output "$dir/Autograde-Institution-Evaluation-R9.0.zip"
```

### 갱신 검증 전의 Mac 40명 시험

2026년 12월 16일에 Apple Silicon Mac 한 대에 시험용 기관 서버를 새로 설치했다. Python 3.12.7, Linux arm64 채점 이미지와 작업자 4개를 사용했다. 위탁 운영이나 교내망 시험 결과로 사용하지 않는다. 이번 측정에는 설치본 갱신과 이전 버전 복귀가 포함되지 않는다. [교수자 실습판](python-release-rehearsal.md#r90-첫-제출-전-연습과-기대-점수-수정)의 서버 wheel과 이 설치 파일의 wheel이 바이트 단위로 일치한다.

| 합성 수업 40명 | 접수 p95 | 접수부터 결과 공개까지 p95 | 접수부터 결과 공개까지 최장 |
| --- | ---: | ---: | ---: |
| 첫 제출 | 0.356초 | 38.117초 | 38.832초 |
| 재제출 | 0.347초 | 38.188초 | 38.914초 |

기관 설치 점검 19개가 통과했다. 학생 포털 결과 80건과 재제출한 학생 40명의 이전 최고점을 확인했다. 20명은 점수가 올랐고 20명은 떨어졌다. 의도적으로 같은 요청을 16회 다시 보냈고 오류에 따른 자동 재시도는 없었다. 최신 제출과 공개 최고점으로 받은 두 정산 파일, 로그아웃 40건도 대조했다. 실습실 PC의 IDE 표시 대기 시간은 포함하지 않는다.

| 내부 시험용 원본 | SHA-256 |
| --- | --- |
| 기관 설치 파일 | `7e80137349070a6468c8a204471fa5028d1063054867d7af67cdcfc6f6c32f57` |
| 설치 점검 도구 | `62f6f359d734bc0428c591541ad4f77188d6c167bef6a030585678f95aa117e7` |
| 채점 이미지 | `457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6` |
| 서버 wheel | `220dc8e82b45eaa771aec42db7b9e6d3788f48d3a56859ea5c68f607f6451aa5` |

다음 절차의 신규 설치 시험에 `--class-size 40`을 추가하면 같은 규모로 시험할 수 있다. 이 파일은 개발 작업 공간에서 `--trial`로 만들었다. 별도의 출시 후보를 만들 때는 확정한 커밋으로 재빌드하고 새 파일 검사값을 사용한다.

## 1. 전달할 파일 만들기

검토한 저장소의 최상위에서 Git, Python 3.12, uv를 사용한다. uv의 빌드 의존성과 잠금 파일 캐시를 미리 준비한다. `--trial`은 아직 커밋하지 않은 변경을 시험하는 경우에만 쓴다. 기본 빌드는 작업 트리에 변경이 있으면 중단된다. 출력 파일은 새 경로여야 한다.

```sh
python3.12 -I -B scripts/build_python_institution.py --trial \
  --output build/Autograde-Institution-Python.tar.gz
```

- 마지막 JSON의 `sha256`을 기록한다. 운영자에게는 압축 파일과 검증값을 서로 확인할 수 있도록 전달한다. `trial`, `modified`, `source_commit`과 `production_approved`를 함께 확인한다. 해시가 일치해도 기관의 운영 승인은 별도로 받는다.
- 빌더가 저장소에서 설치에 필요한 파일을 선별하고 서버 wheel과 잠금 의존성 목록을 만든다. 예제에 기관의 내부 주소나 저장 위치를 써 두면 빌드가 중단된다. 고객별 설정은 압축을 푼 뒤 예제를 **복사**해서 작성한다. 배포 기본값을 변경할 때는 검토 후 `PROFILE_HASHES`와 테스트를 함께 갱신한다.
- 새 폴더에서 압축을 풀어 맨 위의 [START-HERE.md 원본](../../scripts/deploy/INSTITUTION-PYTHON.md)을 따라간다. 실행에 필요한 Python과 npm 패키지 저장소 또는 미러, 채점 이미지, TLS 인증서, IDE는 별도 준비한다. 정답과 비공개 테스트가 들어 있어 설치본은 담당자에게만 전달한다.

## 설치 담당자용 단일 점검 도구

R8.2부터는 설치본과 함께 `Autograde-Check.pyz`를 전달할 수 있다. **전용 시험 장비에서만 실행한다.** 프로그램은 임시 폴더에 서버와 가상환경을 만들고 합성 수업을 생성한다. 학교 서버의 주소·계정·데이터베이스·인증서를 입력하지 않는다. 실제 실습실 좌석에서 같은 과정을 별도로 확인한다.

배포 담당자는 동일한 소스에서 다음 명령으로 도구를 만들고, 출력된 도구와 설치본의 SHA-256을 각각 별도 경로로 전달한다. 점검 도구에는 시험 코드와 `uv.lock`에서 추린 해시 고정 시험 의존성 목록이 포함된다. 고객 파일, 개인 키, 실제 수업 자료를 넣지 않는다.

```sh
python3.12 -IB scripts/build_python_acceptance.py --output build/Autograde-Check.pyz
```

장비 담당자는 Ubuntu 24.04 또는 macOS의 일반 계정에서 Python 3.12와 venv, Git, Nginx, OpenSSL, Node.js 26 또는 24.15 이상인 24.x, npm과 로컬 Docker를 준비한다. 코드 저장소 복제는 필요 없다. 설치용 Python·npm 패키지 저장소에 접근할 수 있어야 한다. Docker에 해당 장비 아키텍처용 채점 이미지를 미리 준비한다. 18080~18082번 포트를 사용 중이면 다른 시험 장비를 선택한다.

`QA_SHA256`은 점검 파일의 검사값, `NEW_SHA256`은 설치 파일의 검사값, `IMAGE`는 승인된 전체 이미지 이름과 다이제스트다. 운영용 계정이나 학생용 실습실 공용 계정에서 실행하지 않는다.

```bash
set -euo pipefail
umask 077
: "${QA_SHA256:?점검 도구 검사값 필요}" "${NEW_SHA256:?설치 파일 검사값 필요}" "${IMAGE:?승인한 이미지 참조 필요}"
printf '%s  %s\n' "$QA_SHA256" Autograde-Check.pyz | shasum -a 256 -c -
python3.12 -IB Autograde-Check.pyz \
  --kit Autograde-Institution-Python.tar.gz --sha256 "$NEW_SHA256" \
  --image "$IMAGE" --report fresh.json
```

Ubuntu에서 `shasum` 명령이 없으면 `sha256sum -c -`를 사용한다. 새 설치와 갱신·복귀를 연속으로 점검할 때는 이전 버전의 원본 설치 파일과 검사값을 추가한다. 새 서버에서의 검사가 실패하면 갱신 시험은 진행하지 않는다.

```bash
python3.12 -IB Autograde-Check.pyz \
  --kit Autograde-Institution-Python.tar.gz --sha256 "$NEW_SHA256" \
  --image "$IMAGE" --report switch.json \
  --previous "$OLD_KIT" --previous-sha256 "$OLD_SHA256"
```

| 확인할 항목 | 판정 방법 |
| --- | --- |
| 실행 결과 | 종료 코드 0과 JSON의 `passed: true`를 모두 확인한다. 빈 파일과 중단된 시험은 통과로 처리하지 않는다. 기존 파일은 덮어쓰지 않으므로 재시험할 때 새 경로를 사용한다. |
| 시험 범위 | `runs`에서 `fresh`는 신규 설치, `upgrade`는 기존 수업의 갱신과 복귀다. `checks`에서 실제 실행한 항목을 대조한다. 시험 장비의 OS·아키텍처와 설치본·점검 도구·채점 이미지 검사값을 함께 보관한다. |
| 실패 안내 | `failed_stage`와 `guidance`를 확인한다. `ports`는 장비 중복 사용, `image`는 엔진·이미지, `dependencies`는 패키지 준비, `evidence`는 시험 증거 부족을 뜻한다. 원본 터미널 출력이나 인증 자료는 지원 문의에 첨부하지 않는다. |
| 승인 범위 | `synthetic`은 합성 수업 사용 여부다. `production_approved`는 항상 false다. 이 결과는 학교 운영 승인이나 실제 교내망·동시 접속 시험을 대신하지 않는다. |

### R8.9 과제 공유와 수업 시작

2026년 12월 16일 동일한 설치 파일을 Apple Silicon Mac과 이 Mac에 새로 만든 Ubuntu 24.04.5 ARM64 가상 서버에 각각 설치했다. [설치 담당자용 안내](../../scripts/python_evaluation_r89.md)대로 별도 시험 장비에서 실행한다. 설치 파일에 교수자용 정답이 들어 있다. 운영 중인 수업이나 학생 계정을 시험에 사용하지 않는다.

| 시험용 파일 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Evaluation-R8.9.zip` | `a714ad1f49ecaa3e1ffc3d51b31dc8473cc9d334cacc1ee752be451b66cfb840` |
| `Autograde-Institution-Python.tar.gz` | `a2f85e408a99ef2407f06d20f35be5bc62a090d7e106b0223c9df16bc707cd6f` |
| 이전 R8.6 설치 파일 | `8d27430a5eaf98416ad4219c837396c84ded58f8cb3a852930252c2a15d950bb` |
| `Autograde-Check.pyz` | `62f6f359d734bc0428c591541ad4f77188d6c167bef6a030585678f95aa117e7` |
| `Autograde-Classroom.pyz` | `f074f198e7b82503b4fd251141ae18e8b7d5b959758eca10204f14d2a789dc2a` |

두 장비 모두 신규 설치 18개, 갱신·복귀 19개, 동시 수업 19개 검사를 통과했다. 새 설치에서 학생이 분반의 수령 코드를 IDE 세션으로 교환하고 열어 본 파일을 과제 원본과 대조했다. R8.6에서 두 번, 갱신 후 한 번, 복귀 후 한 번 제출했다. 최신 60점과 이전 최고 100점, 원본 코드와 내보낸 파일이 일치했고 복귀 후에도 교수자 수업 설명 화면을 열 수 있었다. 두 버전의 웹 자산은 로그인 복구 안내 포함 여부로 구분했다.

| 환경 | 제출·재제출 건수 | 접수 응답 p95, 첫 제출 / 재제출 | 접수 후 결과 공개 p95, 첫 제출 / 재제출 | 점수 상승 / 하락 |
| --- | ---: | ---: | ---: | ---: |
| Ubuntu 24.04.5 · 40명 | 80 | 0.641초 / 0.477초 | 25.153초 / 25.049초 | 20명 / 20명 |
| Mac · 60명 | 120 | 0.760초 / 0.515초 | 56.738초 / 56.984초 | 30명 / 30명 |

장비별 채점 작업자는 4개다. 각 시험에서 학생 포털 점수·이전 최고점·로그아웃과 최신 및 최고점 기준의 학기 CSV·ZIP을 확인했다. 의도적으로 반복한 요청은 Ubuntu에서 16건, Mac에서 24건으로 중복 제출이 생기지 않았다. 자동 재시도는 양쪽 모두 0회였다. 별도의 수업을 각각 한 번씩 실행한 결과다. 교실 전송 시간과 학생 IDE의 다음 결과 조회는 측정 범위에서 빠진다. 두 환경의 인원을 합산해 동시 수용 인원으로 사용하지 않는다.

**갱신 시 운영자 확인**. 저장 형식과 의존성 목록은 그대로 유지되며 설치 도구는 검토한 두 서버의 실제 코드와 설정을 대조한다. `classroom-start-r8.6-r8.9`와 `manual-review-required`가 함께 표시돼야 한다. 기존 프록시는 유지되므로 [9단계](../../scripts/deploy/INSTITUTION-PYTHON.md#9-같은-서버에서-프로그램-갱신하기)에 따라 별도로 검토한다. 새 과제 공지 링크는 갱신 후 발송한다. 복귀 시 기존 방식으로 수업 포털에서 직접 과제를 고르도록 안내한다.

**평가판 다시 만들기**. 1절에서 새 설치 파일을 만든다. 같은 소스로 `scripts/build_python_acceptance.py`를 실행하고 검사 도구와 설치 파일의 검토된 검사값을 대조한 뒤 `scripts/build_classroom_trial.py`로 수업 도구를 만든다. 공개 주소 점검 도구와 두 CPU용 채점 도구는 R8.6에서 사용한 파일을 재사용할 수 있다. 프록시 내보내기 도구는 이 버전의 `scripts/deploy/export_classroom_proxy.py`를 복사한다. 두 장비에서 새로 시험한 `mac-switch.json`, `ubuntu-switch.json`, `mac-class.json`, `ubuntu-class.json`을 모은 뒤 아래 명령을 실행한다. 출력 파일은 새 경로여야 한다.

```sh
python3.12 -IB scripts/build_python_evaluation.py --release R8.9 \
  --source "$dir" --output "$dir/Autograde-Institution-Evaluation-R8.9.zip"
```

출력 ZIP에서 15개 파일과 `SHA256SUMS`를 확인한다. 처음에는 `Python-Readiness.html`을 열고 상단에서 양쪽 동시 수업 기록으로 이동한다. 이번 ZIP은 두 장비에서 검사값과 CPU별 파일 선택을 다시 확인했다. Ubuntu에서 새 환경에 설치한 채점 이미지를 재사용해 Python 실행까지 확인했다. AMD64용 채점 파일도 동봉했으며 네이티브 AMD64 실행, 실제 학교 네트워크·좌석, 서명·배포 승인 절차는 남아 있다.

### R8.6 수업 설명 화면 설치와 복귀

R8.6 기관 평가 ZIP을 새 폴더에 풀고 [설치 담당자 절차](../../scripts/python_evaluation_r86.md)를 따른다. 처음에는 전용 시험 장비에서 검증한다. 위 명령에는 아래 검사값과 R8.5 원본을 넣고 새 보고서 경로를 지정한다. R8.5의 `Autograde-Classroom.pyz`는 이전 설치본에 고정되어 있으므로 R8.6 ZIP에 있는 도구를 사용한다. 실제 설치에는 검증한 새 tar.gz 안의 `START-HERE.md`를 따른다.

| 파일과 시험 범위 | SHA-256 |
| --- | --- |
| `Autograde-Institution-Evaluation-R8.6.zip` | `7d4893cc5746dfba4ca61e053eb7d4b104ea77f0c81a9b9459624e025c815c3a` |
| R8.6 `Autograde-Institution-Python.tar.gz` | `8d27430a5eaf98416ad4219c837396c84ded58f8cb3a852930252c2a15d950bb` |
| R8.5 원본 설치 파일 | `4b9b87bd366aea076d24b5e0af2bdee6327405f1faa8b04bd612e68185c193e8` |
| `Autograde-Check.pyz` | `087153190829ad52f46a63b1977d1f2a2a770c789a9640bb6b1073a58830afb9` |
| `Autograde-Classroom.pyz` | `48fdffd723103b44cab18201f504946ebb4ccc9c3cb3c62c3daac394bcb4ceea` |
| Mac 시험 기록 `mac-switch.json` | `f8d0da68301df97b4d4555a8242ae7b5f8bd219080d9617e353f8b5252b450b9` |
| Ubuntu 시험 기록 `ubuntu-switch.json` | `85bfc19029ca6726447be8f460c47218fdec95c749d96c35f83eccfa619c2621` |

2026년 12월 15일 Mac arm64의 Python 3.12.7과 Ubuntu 24.04.5 ARM64 가상 서버의 Python 3.12.3에서 각각 신규 설치 17개, R8.5 → R8.6 → R8.5 전환 19개, 동시 수업 18개 항목이 통과했다. 새로 설치한 HTTPS 서버에서 인증된 교수자가 평가 요소 3의 공개 연습 입력과 출력(31, 500)을 확인했다. 이어서 비공개인 4번의 입출력과 학생 식별 정보가 보이지 않는지 확인했다. 학생 세션의 설명 탭 요청은 401, 설치 복귀 후 해당 탭의 교수자 요청은 404였다. 기존 버전으로 돌아가서도 제출 이력을 확인하고 한 번 더 제출했다.

| 시험 환경 | 제출 건수 | 첫 접수 / 재접수 P95 | 첫 채점 / 재채점 P95 | 점수 상승 / 하락 | 자동 재시도 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ubuntu 가상 서버 40명 | 80건 | 1.417 / 1.544초 | 34.838 / 37.343초 | 20 / 20명 | 0회 |
| Mac 60명 | 120건 | 2.447 / 1.914초 | 86.432 / 95.560초 | 30 / 30명 | 0회 |

접수 구간은 답안 전송부터 접수 응답, 채점 구간은 서버 접수부터 결과 공개까지다. 구간이 겹칠 수 있어 합산하지 않는다. 각 수업은 작업자 4개로 실행했다. 같은 물리 장비에서 두 환경의 실행 시간이 일부 겹쳤다. 학생별 이전 최고점과 로그아웃을 모두 확인했고 최신·최고 기준의 제출 ZIP과 CSV를 대조했다. 의도적으로 반복 전송한 요청 16건과 24건은 접수 건수에 중복 반영되지 않았다. 시험은 합성 수업으로 진행했으며 `production_approved`는 false다. 실제 교내망, x86-64 수업과 좌석 검증이 별도로 필요하다.

#### R8.6 평가판 재구성

검증한 설치본, 공개 경로 점검 도구, 두 CPU용 채점 도구와 `export_classroom_proxy.py`를 새 폴더 `$dir`에 준비한다. 아래 두 명령으로 시험 도구를 빌드한 후 [전환·수업 시험](../../scripts/python_evaluation_r86.md)을 장비별로 수행한다. 각 장비의 원본 보고서 두 개를 `mac-switch.json`, `mac-class.json`, `ubuntu-switch.json`, `ubuntu-class.json`으로 모은다.

```sh
python3.12 -IB scripts/build_python_acceptance.py --output "$dir/Autograde-Check.pyz"
python3.12 -IB scripts/build_classroom_trial.py --output "$dir/Autograde-Classroom.pyz"
```

아래 명령은 설치본과 점검 도구의 해시, 이전 버전, 수업 인원과 환경, 모든 필수 항목을 대조해 보고서를 다시 렌더링한다. 실제 시험 시간이 바뀌면 새 보고서와 ZIP의 검사값도 달라진다. [교수자용 화면을 구성](python-release-rehearsal.md#r86-교수자용-전달-시험)할 때는 검토된 보고서만 사용한다.

```sh
python3.12 -IB scripts/build_python_evaluation.py --release R8.6 \
  --source "$dir" --output "$dir/Autograde-Institution-Evaluation-R8.6.zip"
```

### R8.5 동시 수업 시험과 프록시 검토

R8.5에서는 **모의 학생이 한 IP에서 동시에 수업에 참여하는 상황**과 **기존 수업을 유지하면서 설치본을 갱신·복귀하는 상황**을 나누어 시험한다. [기관 평가판 안내](../../scripts/python_evaluation_r85.md)와 아래 절차는 재현용이다. 판정에는 해당 장비에서 새로 생성한 기록을 사용한다.

#### 1. 동시 수업을 재현하는 방법

위의 전용 시험 장비를 준비한다. Python 3.12의 `venv`와 `ensurepip`, 결과 폴더를 만들 권한을 확인한다. 컴퓨터와 CPU 종류가 같은 로컬 Linux Docker 엔진을 Unix 소켓으로 사용한다. 첫 이미지 등록에는 containerd 이미지 저장소가 필요하다. 합본에 ARM64·AMD64용 Python 3.12 채점 이미지가 들어 있다. 서버 설치에는 pip·npm 저장소 또는 기관 미러에 대한 접속이 필요하다.

별도 경로로 받은 ZIP의 SHA-256을 대조하고 새 폴더에 푼다. 합본은 비공개 채점 자료를 포함하므로 설치 담당자가 보관한다. 교수자 시연에는 아래 HTML만 골라 사용한다.

| 구분 | 시험 조건 | 시연용 문서와 원본 기록 |
| --- | --- | --- |
| 기본 모의 수업 | Ubuntu 24.04 ARM64 가상 서버, 모의 학생 40명 | `ubuntu-class.html`, `ubuntu-class.json` |
| 동시 접수와 결과 대기 | Apple Silicon Mac, 모의 학생 60명 | `mac-class.html`, `mac-class.json` |
| 신규 설치, 복원 점검, R8.4 → R8.5 → R8.4 전환 | 두 환경에서 각각 별도로 실행 | `Python-Readiness.html`, `ubuntu-switch.json`, `mac-switch.json` |

각 장비에서 합본을 푼 폴더로 이동해 Bash로 실행한다. `--verify-only`는 설치 파일·점검 도구·현재 CPU용 채점 파일을 확인하며 Docker를 사용하지 않는다. 다음 명령의 `--install-grader`는 일치하는 로컬 이미지를 재사용하고 없으면 등록한다.

```bash
(
  set -euo pipefail
  umask 077
  if command -v sha256sum >/dev/null; then sha256sum -c SHA256SUMS; else shasum -a 256 -c SHA256SUMS; fi
  python3.12 -ISB Autograde-Classroom.pyz --verify-only
  case "$(uname -s)-$(uname -m)" in
    Linux-aarch64) count=40; out=ubuntu-trial ;;
    Darwin-arm64) count=60; out=mac-trial ;;
    *) echo '합본의 재현 대상 장비와 CPU 종류를 확인하세요.' >&2; exit 1 ;;
  esac
  python3.12 -ISB Autograde-Classroom.pyz --install-grader --class-size "$count" --output "$out"
)
```

`--class-size`는 20~60 사이 정수이며 기본값은 40이다. `--output`은 기존 폴더 아래에 만들 새 폴더다. 재시험할 때는 새 경로를 지정하거나 생략해 `Autograde-Trial-…` 폴더를 자동 생성한다. 임시 설치는 종료 시 정리되고 등록한 채점 이미지와 결과 폴더는 남는다.

#### 2. 학생·교수자 흐름과 판정

시험은 HTTPS로 학생 포털과 IDE API를 호출한다. 채점 작업자는 4개다. 사전 확인용 1명은 동시 수업 집계에서 제외하며, 교수자 정산과 서버 기록을 대조할 때는 그 학생의 두 제출본도 확인한다.

| 단계 | 확인할 내용 |
| --- | --- |
| 명단과 수령 | 교수자 화면의 CSV 양식을 사용해 합성 학생을 등록한다. 학생들이 동시에 로그인하고 과제를 수락해 내려받은 시작 코드가 교수자 미리보기와 일치해야 한다. |
| 첫 제출과 재제출 | 학생별 원본이 다른 답안을 두 차례 제출한다. 한 그룹은 60 → 100점, 다른 그룹은 100 → 60점이다. 홀수 인원에서는 상승 그룹이 한 명 더 많다. 하락 그룹은 최신 60점과 이전 최고 100점이 함께 표시돼야 한다. |
| 중복 요청 | 각 차례에 첫 학생부터 5명 간격으로 같은 제출 키와 파일을 다시 전송한다. 원래 접수 번호를 돌려줘야 하며 두 차례 정식 제출 건수는 지정 인원의 두 배여야 한다. |
| 대조와 종료 | 학생 포털의 점수·코드 버전·이전 최고점, 교수자의 최신·최고 기준 CSV와 ZIP 원본을 대조한다. 다른 학생의 결과 조회 거부와 모든 모의 학생의 웹·IDE 로그아웃을 확인한다. |

종료 코드 0, 새 `class.html` 생성, `class.json`의 `passed`와 `runs[0].checks.capacity`가 모두 `true`인지 확인한다. `runs[0].capacity`에서 아래 수치를 읽는다.

- `setup_seconds`는 로그인 시작부터 과제 수령·다운로드까지의 시간이다. `first_receipt_seconds`와 `final_receipt_seconds`는 첫 제출과 재제출 전송부터 각각 접수 응답(HTTP 202)까지 걸린 시간이다.
- `first_result_seconds`와 `final_result_seconds`는 서버가 접수한 시각부터 점수를 공개한 시각까지의 시간이다. 학생 화면의 새로고침 지연은 포함하지 않는다. 각 구간의 P95와 최대 시간을 함께 비교한다.
- `replays`는 의도적으로 보낸 중복 요청 수다. `retries`는 웹·API의 429 응답, 업로드 지연, 결과·목록 조회의 자동 재시도 횟수를 구분한다. 재시도가 있으면 접수·공개 시간과 함께 원인을 검토한다.

중단되면 `failed_stage`와 `guidance`를 기록한다. `capacity_enroll`, `capacity_login`, `capacity_first`, `capacity_final`, `capacity_export`, `capacity_logout`은 각각 명단, 로그인·수령, 첫 제출, 재제출, 정산, 로그아웃 단계다. `capacity_evidence`가 나오거나 빈 기록만 남으면 측정값으로 사용하지 않는다. 설치 파일 검사나 Docker 준비 중에는 결과 폴더가 아직 없을 수 있다.

**시험 범위**는 단일 장비 안의 루프백 HTTPS와 합성 계정이다. 인원 범위는 시험 입력값이며 수용 인원이나 응답 시간 보장에 사용하지 않는다. 서로 다른 장비와 인원으로 측정한 시간을 CPU 성능 비교에 쓰지 않는다. 네이티브 AMD64 전체 수업, 실제 교내망과 실습실 좌석의 브라우저·IDE 조작, 장비 간 이관은 별도 시험 대상이다.

#### 3. 전환 시험과 프록시의 적용 범위

저장소의 개발 환경에서는 일반 사용자로 아래 명령을 실행해 실습실용 프록시만 먼저 확인할 수 있다. PATH에 Nginx와 OpenSSL이 필요하다. 임시 HTTPS 포트와 모의 서버를 사용하므로 실제 수강생 인증이나 채점은 위 절차에서 검사한다.

```sh
python3.12 -m pytest -q tests/isolated/test_shared_lab_proxy.py --classroom-nginx native
```

같은 IP에서 동시에 보낸 60명의 로그인 요청이 일부 즉시 처리되고 나머지는 지연 처리되는지 확인한다. 특정 요청 한도를 초과해도 다른 종류의 요청은 전달되어야 한다. 유효하지 않은 경로의 404와 요청 한도 응답 429도 구별한다.

[R8.5 갱신·복귀 모의 시험](../../scripts/python_evaluation_r85.md#갱신복귀-모의-시험)에 따라 같은 장비에서 별도로 보관한 R8.4 원본을 사용한다. `Autograde-Check.pyz`의 `--class-size`는 `--previous` 또는 `--role`과 함께 지정할 수 없다. `my-switch.json`에서 `fresh`와 `upgrade`를 각각 확인한다. `proxy_transition`은 `classroom-proxy-r8.4-r8.5` 전환과 `manual-review-required` 정책을 확인하는 항목이다.

갱신·복귀를 실행해도 설치 폴더의 두 Nginx 파일과 학교가 관리하는 프록시는 자동으로 변경되지 않는다. 새 설치에서 확인한 동시 수업 설정을 기존 설치에 반영하려면 [운영자 검토 절차](../operations/nextjs-pilot.md#r85-공용-ip-실습실의-요청-제한)를 따른다. 적용 후 별도의 모의 학생으로 실제 좌석에서 수령·제출·재제출과 교수자 정산을 확인한다.

#### 4. 배포 담당자의 R8.5 합본 생성

검토한 R8.5 원본 7개(설치 tar.gz, `Autograde-Classroom.pyz`, `Autograde-Check.pyz`, `Autograde-Public-Check.pyz`, CPU별 채점 파일 2개, `export_classroom_proxy.py`)를 새 작업 폴더에 둔다. 각 장비의 신규 시험 폴더에서 `class.json`을 위 표의 장비별 이름으로 복사하고 같은 장비의 `my-switch.json`도 장비별 이름으로 복사한다. 동봉된 예전 기록을 재사용하거나 수치를 편집하지 않는다.

```bash
read -r -p '원본 7개와 새 시험 기록 4개가 있는 폴더 절대 경로 > ' dir
python3.12 -IB scripts/build_python_evaluation.py --release R8.5 \
  --source "$dir" --output "$dir/Autograde-Institution-Evaluation-R8.5.zip"
```

합본 생성기는 원본의 검사값과 장비별 시험 조건을 대조하고 JSON에서 HTML 3개를 생성한다. 결과 ZIP에는 안내서와 `SHA256SUMS`까지 16개 파일이 들어간다. 출력된 ZIP 검사값은 별도 경로로 전달한다.

검토된 시험 기록으로 [교수자 시연](python-instructor-evaluation.md)을 다시 만드는 절차는 다음과 같다. 재시험한 경우에는 결과 시각과 지연 시간이 달라지므로 세 HTML을 검토한 후 `build_python_walkthrough.py`의 해당 버전 검사값을 새로 지정한다. 확인되지 않은 HTML은 넣지 않는다.

```bash
unzip -n "$dir/Autograde-Institution-Evaluation-R8.5.zip" Python-Readiness.html ubuntu-class.html mac-class.html -d "$dir"
python3.12 -IB scripts/build_python_walkthrough.py --release R8.5 \
  --lessons build/python-class-demo/rehearsal-r8.1/0.5.34 --evaluation "$dir" \
  --output "$dir/Autograde-Python-Classroom.html"
```

#### 5. 2026년 12월 15일 합성 시험 결과

4개 채점 작업자가 한 IP를 사용하는 모의 학생의 첫 제출과 재제출을 처리했다. 모든 시간은 초 단위 P95이며 각 열의 순서는 첫 제출과 재제출이다.

| 환경 | 학생 | 정식 제출 | 중복 요청 확인 | 접수 응답 | 접수 후 결과 공개 | 자동 재시도 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ubuntu 24.04.5 ARM64 가상 서버 | 40 | 80 | 16 | 1.102 / 1.010 | 30.891 / 31.913 | 0 |
| Apple Silicon Mac | 60 | 120 | 24 | 2.527 / 2.578 | 97.826 / 91.248 | 0 |
| 같은 Ubuntu 가상 서버에서 추가 시험 | 60 | 120 | 24 | 1.430 / 2.240 | 54.477 / 54.873 | 0 |

기본 배포 기록은 위 두 행이다. Ubuntu 가상 서버는 CPU 5개와 메모리 6 GiB로 설정했고, Mac 시험과 같은 물리 호스트에서 실행 시간이 겹쳤다. 이 자료만으로 장비 성능 순위나 수업 수용 인원을 결정하지 않는다. 기관 인수 시 실물 PC에서 목표 인원·실제 과제와 같은 조건으로 한 번 더 측정한다.

동시 로그인 503이 간헐적으로 발생했던 조건은 Mac에서 따로 반복했다. 같은 모의 학생 60명이 동시에 로그인해 과제를 수령·다운로드하고 로그아웃하는 절차를 22초 간격으로 네 번 수행했다. 네 차례 모두 성공했다. 이 진단은 로그인과 과제 수령에 한정하며 위 표의 제출 건수에 합산하지 않는다.

**최종 전달본 확인**. Ubuntu 가상 서버에 아래 ZIP을 옮겨 새 디렉터리에 풀었다. 15개 파일의 검사값을 대조하고 안내서의 기본 명령으로 다시 시험했다. 모의 학생 40명의 80건을 자동 재시도 없이 채점했다. 서버 접수 후 공개까지 P95는 첫 제출 31.555초, 재제출 31.788초였다. 실행기 사전 점검에 통과한 후 모의 수업을 열었으며 시험 종료 시 채점 컨테이너가 남지 않았다.

| 2026년 12월 15일 전달 파일 | SHA-256 |
| --- | --- |
| `Autograde-Python-Classroom.html` | `e8687b135fce8f1aa9acd85e93b5f53b0e7b32f6307830e2787756c8f634aac3` |
| `Autograde-Institution-Evaluation-R8.5.zip` | `35c85423efd5d2b9dcd9de69aeba81dab0f2fa26bff2dcd59d430ad49c4e446e` |

### R8.4 기관 평가판과 복원 전 권한 검토

**설치 담당자**는 별도 경로로 받은 ZIP의 SHA-256과 대조한 뒤 새 폴더에 압축을 풀고 `SHA256SUMS`를 확인한다. 합본에는 설치 파일, 설치 시험과 공개 HTTPS 진단 도구, Linux 채점 이미지 2종, 시험 결과 JSON 2개, `README.md`, `Python-Readiness.html`, `SHA256SUMS`까지 10개 파일이 들어 있다. 정답과 비공개 테스트가 포함된 합본은 설치 담당자가 보관한다. 학생용 IDE와 이전 R8.3 설치 파일은 별도 준비한다.

#### 1. 합성 수업 시험 재현

위의 전용 시험 장비 조건을 먼저 확인한다. [채점 이미지 준비 안내](../../scripts/grading/RUNTIME.md)에 따라 로컬 Docker의 Linux 엔진이 ARM64이면 `Autograde-Python-Grader-linux-arm64.pyz`, x86-64이면 `Autograde-Python-Grader-linux-amd64.pyz` 한 개를 선택한다. `--verify-only`는 파일만 검사한다. `--install`은 이미지가 없으면 등록하고, 이미 있으면 같은 이미지인지 확인한다. `--check`는 등록된 이미지의 격리 실행을 다시 점검한다. 채점 이미지 등록에는 외부 이미지 저장소가 필요 없지만 웹 서버 설치에는 Python과 npm 패키지 저장소 또는 미러가 필요하다.

아래는 **이번에 검증한 ARM64 두 장비**에서 각각 새 폴더로 압축을 푼 직후 실행하는 Bash 예시다. 두 장비 모두 동일한 설치본과 검사 도구를 사용한다. 점검 도구가 이전 버전과 새 버전을 차례로 설치하므로 학교 운영 서버에서 실행하지 않는다.

```bash
(
  set -euo pipefail
  umask 077
  if command -v sha256sum >/dev/null; then sha256sum -c SHA256SUMS; else shasum -a 256 -c SHA256SUMS; fi
  case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) report=mac-switch.json ;;
    Linux-aarch64) report=ubuntu-switch.json ;;
    *) echo 'ARM64 시험 장비와 실행 환경을 확인하세요.' >&2; exit 1 ;;
  esac
  read -r -p 'R8.3 원본 설치 tar.gz 절대 경로 > ' old
  old_sha=2601d326b0173924ace9ed03a8e742593ff5a13b87e1695d8173447d0ad56593
  new_sha=f832ddf8ee6854db58a5c099c5d4b2c4d18000bd5a2ff27f77152bac07b3011f
  grader=Autograde-Python-Grader-linux-arm64.pyz
  python3.12 -ISB "$grader" --verify-only
  python3.12 -ISB "$grader" --install
  image=$(python3.12 -ISB "$grader" --check --json |
    python3.12 -ISB -c 'import json,sys; print(json.load(sys.stdin)["runner_image"])')
  work=$(mktemp -d)
  printf '이번 시험 기록 %s/%s\n' "$work" "$report"
  python3.12 -IB Autograde-Check.pyz \
    --kit Autograde-Institution-Python.tar.gz --sha256 "$new_sha" \
    --previous "$old" --previous-sha256 "$old_sha" \
    --image "$image" --report "$work/$report"
)
```

명령의 종료 코드 0과 이번 결과의 `passed: true`를 확인한다. 새 기록은 합본의 기존 기록과 분리한다. 위 검사값은 2026년 12월 15일 시험 원본에만 해당한다. 재빌드한 다른 파일에는 해당 파일을 별도로 검증한 값을 사용하고 시험도 다시 수행한다.

| 시험 환경 | 신규 설치 `fresh` | R8.3 → R8.4 → R8.3 갱신·복귀 `upgrade` |
| --- | --- | --- |
| Apple Silicon Mac · Python 3.12.7 | 16/16 통과 · 64.5초 | 17/17 통과 · 114.3초 |
| Ubuntu 24.04.5 LTS ARM64 가상 서버 · Python 3.12.3 | 16/16 통과 · 64.4초 | 17/17 통과 · 109.2초 |

두 JSON의 `runs[].checks`를 합해 **66개 항목**이 통과했다. 두 장비 모두 `linux/arm64` 이미지로 실행했다. 갱신 시 `review_transition`은 `restore-review-r8.3-r8.4` 전환을 확인한다. 시간은 이번 시험 환경에서 측정한 값이다. 합본에는 AMD64 채점 도구도 들어 있지만 네이티브 AMD64 설치, 두 서버 사이의 이관, 실제 교내망과 동시 접속은 이 66개 항목에 포함되지 않는다. 두 기록의 `production_approved`는 모두 `false`다.

#### 2. 숨긴 성적과 권한을 복원 전에 확인하기

신규 설치 시험은 모의 학생의 기말 점수 72점을 공개하고 백업한 뒤, 성적표를 숨기고 다시 백업한다. 아래 두 결과를 모두 확인한다.

- `grade_withdrawn`은 숨기기 전 백업과 중지한 최신 데이터 사본을 대조한다. 복원 시험과 실제 복원 모두 `student_publication_mismatch`로 중단되고 복원 대상이 생성되지 않아야 한다.
- `access_review`는 숨기기 후 백업의 임시 복원 결과를 확인한다. 수동 검토 경로로 복원하면서 권한 검토 확인을 생략하면 `access_review_required`, 이전 백업의 식별자를 쓰면 `access_review_mismatch`로 거부돼야 한다. 마지막에는 최신 데이터 사본과 자동 대조해 복원하고 학생 조회에서 숨긴 점수가 보이지 않는지 확인한다.

실제 교체 서버에서는 [설치 안내서 8단계](../../scripts/deploy/INSTITUTION-PYTHON.md#8-다른-서버에서-수업-이어가기)를 따른다. `rehearse-restore`는 임시 검사만 수행하며 서비스 시작이나 담당자 확인이 필요 없다. 백업 SHA-256과 대조 자료를 먼저 검증한다.

| 대조 자료 | 복원 조건 |
| --- | --- |
| 중지한 최신 데이터 사본 | `--compare-data-root`로 대조한다. 권한·자료 불일치가 있으면 올바른 백업을 확보한다. `--confirm-access-review`를 함께 사용하거나 실패한 검사를 수동으로 우회하지 않는다. |
| 별도 파기 대장 | 같은 백업과 `--closure-history`, `--closure-sha256`으로 시험한다. 교수자 권한·MFA, 수강·비밀번호·동의, 공개를 철회한 성적·학생별 자료와 수신자, 좌석 토큰·정리 정책을 최신 별도 기록과 직접 대조한다. 검토를 마친 후에만 동일 백업의 `result.snapshot_id`를 실제 복원 명령의 `--confirm-access-review`에 지정한다. Windows 실행기에서는 `-ConfirmAccessReview`를 쓴다. |
| 별도 파기 대장을 담당자가 직접 대조하는 운영 CLI 경로 | `autograde-ops rehearse-restore`에 백업과 `--sha256`을 지정한다. 기관의 최신 기록과 파기 이력 및 권한을 모두 대조한 후 `autograde-ops restore`에 `--confirm-external-closure-review`와 `--confirm-access-review`를 모두 지정한다. 이 경로는 설치 실행기의 복원 명령에서는 지원하지 않는다. |

수동 경로의 `access_review_required: true`는 담당자 검토가 필요한 방식임을 뜻한다. `access_review_confirmed: true`는 담당자가 검토한 백업을 지정했다는 표시다. 파기 대장만으로 개인 권한이 자동 검증되지는 않는다. 신뢰할 만한 최신 기록이 없으면 복원을 중단한다.

#### 3. 배포 담당자의 R8.4 합본 생성

**채점기 두 파일을 다시 만들 때**는 빌드 장비에 승인된 `python:3.12-slim-bookworm`의 두 Linux 아키텍처가 모두 있어야 한다. Docker의 멀티플랫폼 저장소에서 두 이미지를 함께 내보낸다. 저장된 이름이 같아도 원본 인덱스·플랫폼별 매니페스트·레이어·재구성한 이미지가 승인값과 다르면 중단한다. 아래 명령은 저장소 루트에서 실행하며 인터넷에서 이미지를 가져오거나 학생 PC를 변경하지 않는다.

```bash
(
  set -euo pipefail
  umask 077
  out=$(mktemp -d)
  printf '채점기 출력 위치 %s\n' "$out"
  base=python:3.12-slim-bookworm
  pin=0f5b26b9518d002b6173fd61daad821fa340635ebfec5bba471013f9ca114579
  test "$(docker image inspect "$base" --format '{{.Id}}')" = "sha256:$pin"
  docker image save -o "$out/base.tar" "$base"
  for arch in arm64 amd64; do
    target="$out/Autograde-Python-Grader-linux-$arch.pyz"
    python3.12 -ISB scripts/grading/build_python_runtime.py \
      --source "$out/base.tar" --arch "$arch" --output "$target"
    python3.12 -ISB "$target" --verify-only
  done
)
```

생성한 파일에서 `inventory.json`과 `notices/`를 확인한다. 두 파일을 아래 합본 빌드에 사용하면 시험 원본과 해시가 같은지 다시 확인한다. 검사 후 빌드용 `base.tar`는 배포하지 않는다. 소스와 고지문 제공 범위는 배포 방식에 맞춰 별도로 검토한다.

검토한 원본 설치 파일과 `Autograde-Check.pyz`, `Autograde-Public-Check.pyz`, 두 CPU용 채점 도구, 위 시험의 `mac-switch.json`과 `ubuntu-switch.json`을 한 폴더에 모은다. 저장소 최상위에서 아직 출력 ZIP이 없는 경로를 사용한다. 다른 버전의 시험 결과나 실제 운영 로그를 섞지 않는다.

```bash
dir=build/python-class-demo/institution-r8.4
python3.12 -IB scripts/build_python_evaluation.py \
  --release R8.4 --source "$dir" \
  --output "$dir/Autograde-Institution-Evaluation-R8.4.zip"
```

완성된 ZIP의 SHA-256을 별도 경로로 전달한다. 교수자용 시연 자료를 만들 때는 이 ZIP에서 `Python-Readiness.html`만 평가 폴더로 꺼낸다. 새 폴더에서 실행하거나 기존 시연 파일과 겹치지 않는지 먼저 확인한다.

```bash
dir=build/python-class-demo/institution-r8.4
unzip -n "$dir/Autograde-Institution-Evaluation-R8.4.zip" Python-Readiness.html -d "$dir"
python3.12 -IB scripts/build_python_walkthrough.py --release R8.4 \
  --lessons build/python-class-demo/rehearsal-r8.1/0.5.34 \
  --evaluation "$dir" --output "$dir/Autograde-Python-Classroom.html"
```

교수자에게는 합성 수업과 오답 피드백, 검증 결과를 담은 `Autograde-Python-Classroom.html` 한 파일을 보여 준다. 운영 주소는 아래 R8.3 공개 HTTPS 점검 절차의 `Autograde-Public-Check.pyz` 명령을 같은 방식으로 사용해 별도로 확인한다.

### R8.3 기관 평가 자료와 HTTPS 점검

R8.3의 [설치 담당자 안내](../../scripts/python_evaluation_r83.md)는 두 도구를 구분한다. 운영 서버에 로그인할 수 없으면 `Autograde-Public-Check.pyz`로 실제 공개 경로를 확인한다. 임시 서버와 합성 수업을 만드는 `Autograde-Check.pyz`는 전용 시험 장비에서만 사용한다.

**1. 배포 담당자가 준비할 원본**

검토한 R8.3 소스의 최상위에서 실행한다. 이미 검증한 세 파일이 있으면 재생성하지 않고 해당 원본을 사용한다. 다음은 커밋 전 평가판의 재현 예시다. 변경된 소스나 다른 커밋에서 생성한 파일은 기존 시험 기록과 묶지 않는다.

```bash
set -euo pipefail
umask 077
dir=build/python-class-demo/institution-r8.3
python3.12 -IB scripts/build_python_institution.py --trial \
  --output "$dir/Autograde-Institution-Python.tar.gz"
python3.12 -IB scripts/build_python_acceptance.py --output "$dir/Autograde-Check.pyz"
python3.12 -IB scripts/build_public_check.py --output "$dir/Autograde-Public-Check.pyz"
```

각 도구와 설치본의 SHA-256을 별도 경로로 전달한다. 위 세 파일을 복사한 후 검사값을 대조한다. 이전 버전은 이번 평가에 사용한 R8.2 설치본이며 SHA-256은 `f1424dea872659ab245419e5a87ee3f5216e181405bbb6082b3473e8cc927191`이다. 이 파일은 R8.3 ZIP에 포함하지 않는다.

**2. 각 시험 장비의 결과 생성**

Apple Silicon Mac과 Ubuntu 24.04.5 ARM64 가상 서버에서 각각 같은 R8.3 설치본과 도구를 사용한다. 앞의 단일 점검 도구 절차에 따라 승인된 채점 이미지를 준비한다. 아래는 시험 장비에서 R8.3 파일을 둔 폴더를 열고 실행하는 명령이다.

```bash
(
  set -euo pipefail
  umask 077
  case "$(uname -s)" in
    Darwin) report=mac-switch.json ;;
    Linux) report=ubuntu-switch.json ;;
    *) exit 1 ;;
  esac
  read -r -p 'R8.3 설치본 SHA-256 > ' new_sha
  read -r -p 'R8.2 원본 tar.gz의 절대 경로 > ' old
  read -r -p '채점 이미지 전체 이름과 @sha256:다이제스트 > ' image
  old_sha=f1424dea872659ab245419e5a87ee3f5216e181405bbb6082b3473e8cc927191
  python3.12 -IB Autograde-Check.pyz \
    --kit Autograde-Institution-Python.tar.gz --sha256 "$new_sha" \
    --previous "$old" --previous-sha256 "$old_sha" \
    --image "$image" --report "$report"
)
```

각 JSON의 `fresh` 14항목과 `upgrade` 17항목을 확인한다. 두 운영체제에서 각각 두 시나리오를 시험한다. 네 시나리오에는 서버 간 이관 시험이 포함되지 않는다.

- `tls_cli`는 R8.3의 설치된 서버 진단 명령에서 HTTPS 네 경로가 모두 200으로 응답하고 두 시간짜리 시험 인증서에 만료 예고가 발생했는지 확인한다. 내부 진단 명령이 `warning`과 종료 코드 2를 반환해야 이 항목이 통과한다. 전체 합성 시험은 종료 코드 0과 `passed: true`여야 한다.
- 신규 설치의 `tls_portal`은 관리자 화면에서도 웹과 API 양쪽의 경고가 확인됐음을 뜻한다. 갱신의 `tls_transition`은 `public-tls-r8.2-r8.3` 전환을 대조한다. R5에서 R8.3으로 직접 갱신할 수 없다.
- 기존 서버를 갱신할 때는 [설치 안내서 9단계](../../scripts/deploy/INSTITUTION-PYTHON.md#9-같은-서버에서-프로그램-갱신하기)에 따라 새 배포본의 `upgrade-plan`, 중지와 백업, `upgrade`, 재시작과 확인 순서로 진행한다. 복귀가 필요하면 중지 후 새 백업을 만들고 `rollback`을 실행한다.

**3. 평가 ZIP 생성**

세 원본이 있는 폴더에 두 장비의 `mac-switch.json`, `ubuntu-switch.json`을 모은 뒤 저장소 최상위에서 실행한다. R8.3의 검사값과 필수 시험 항목이 다르면 빌드를 중단한다. 원본의 출처와 버전을 확인하고 다시 시험한다. R8.2 결과 파일을 바꿔 쓰지 않는다.

```bash
python3.12 -IB scripts/build_python_evaluation.py \
  --release R8.3 --source build/python-class-demo/institution-r8.3 \
  --output build/Autograde-Institution-Evaluation-R8.3.zip
```

다섯 원본과 `README.md`, `Python-Readiness.html`, `SHA256SUMS`가 포함된다. ZIP의 검사값은 별도로 전달한다. 전체 ZIP은 설치 담당자가 보관한다. 교수자에게는 R8.3의 결과 HTML만 전달할 수 있다.

**4. 실습실에서 운영 주소 점검**

ZIP의 SHA-256을 검증하고 새 폴더에 푼 뒤 `SHA256SUMS`를 확인한다. 그 폴더에서 Python 3.12 표준 라이브러리만 사용한다. 로그인과 서버 설정 파일은 필요 없다. 기관이 승인한 포털과 API의 HTTPS 주소를 입력한다. 경로, 학번, 수령 코드 등은 입력하지 않는다.

```bash
read -r -p '학생 포털 HTTPS 주소 > ' portal
read -r -p '채점 API HTTPS 주소 > ' api
python3.12 -IB Autograde-Public-Check.pyz --portal-url "$portal" --api-url "$api" --json
```

`--json`을 빼면 한국어 안내가 나온다. `--help`만 지정하면 네트워크를 사용하지 않는다. 포털의 `/app/healthz`와 `/readyz`, API의 `/readyz`와 `/v1/healthz`를 확인한다. 종료 코드 0은 정상, 1은 인수 오류, 2는 경고 또는 오류다. 공개 경로가 정상이어도 14일 내 만료 예정이면 인증서 갱신을 준비한다. 만료 또는 검증 실패 시 TLS 검증을 유지한 채 인증서 적용 상태와 장비의 신뢰 저장소를 확인한다. 실제 학생의 IDE 접속과 제출은 별도로 점검한다.

**5. 교수자에게 전달할 오프라인 시연**

설치용 ZIP과 교수자용 시연 파일을 분리한다. 교수자에게는 `Autograde-Python-Classroom.html` 하나와 별도 경로의 SHA-256만 보낸다. 첫 두 탭은 R8.1의 합성 수업 예시와 오답 피드백이고, 세 번째 탭은 R8.3의 갱신·복귀 시험 결과다. 세 번째 탭은 운영 서버의 접속 상태를 표시하지 않는다. [5분 시연 순서](python-instructor-evaluation.md#교수자용-운영-시연-상세-순서)를 따른다.

배포 담당자는 저장소 최상위에서 아래 명령을 실행한다. 시연 원본 두 파일은 검토한 `Python-Demo.html`, `Python-Preview.html`이다. 평가 ZIP에서 추출한 `Python-Readiness.html`을 평가 폴더에 둔다. 세 파일 중 하나라도 검토본과 다르면 작업을 중단한다. 새 자료가 필요할 때는 학생 식별 정보와 비공개 채점 자료가 들어 있지 않은지 검토하고 실제 시험 결과와 대조한 후 검증값을 등록한다.

```bash
base="$PWD/build/python-class-demo"
python3.12 -IB scripts/build_python_walkthrough.py --release R8.3 \
  --lessons "$base/rehearsal-r8.1/0.5.34" \
  --evaluation "$base/institution-r8.3" \
  --output "$base/institution-r8.3/Autograde-Python-Classroom.html"
```

pytest, Playwright와 Chrome이 준비된 시험 환경에서 다음 명령으로 완성본을 검증한다. 동일한 파일의 재생성과 버전 혼용 거부, 통신을 끈 상태의 키보드 이동, 40분·41분 계산, 점수 표시와 시험 항목을 확인한다.

```bash
AUTOGRADE_WALKTHROUGH_DIR="$PWD/build/python-class-demo" \
  python3.12 -m pytest -q tests/isolated/test_python_walkthrough.py --python-editor-browser chrome
```

R8.2의 서버 이전 기록이 필요하면 `--release R8.2`와 `--evaluation "$base/institution-r8.2"`를 사용해 별도 경로로 생성한다. R8.2에서 R8.3으로 같은 장비를 갱신하는 시험과 두 장비 사이에서 수업을 이전하는 시험은 각각 구분한다.

### 두 Ubuntu 장비 사이의 복원 시험

두 장비에서 동일한 점검 도구와 설치본의 검사값을 먼저 대조한다. 앞의 명령에 다음 옵션을 사용하면 최신 중지 데이터와 비교하는 복원 시험을 수행한다. 같은 사용자 이름과 동일한 새 절대 경로를 사용한다. 실행하는 장비별로 `REPORT`를 지정한다.

```bash
# 원본 장비에서는 ROLE=source, 교체 장비에서는 ROLE=recover
python3.12 -IB Autograde-Check.pyz \
  --kit Autograde-Institution-Python.tar.gz --sha256 "$NEW_SHA256" \
  --image "$IMAGE" --report "$REPORT" --role "$ROLE" \
  --site "$HOME/trial-01" --handover "$HOME/trial-01-private"
```

원본 장비가 성공하고 서비스가 중지된 뒤에만 `trial-01-private` 폴더를 암호화된 경로로 교체 장비의 같은 위치에 복사한다. 교체 장비에 `trial-01`은 없어야 한다. 전달 폴더에는 **합성 계정의 MFA 비밀값과 수업 데이터**가 있으므로 0700 권한을 유지하고 결과 보고서와 분리한다. 원본 장비와 교체 장비 각각의 결과를 확보한 후 두 시험 장비의 설치·전달 폴더를 파기한다. 이관 모드에서는 장비 교체를 시험하기 위해 이 두 폴더를 자동 삭제하지 않는다.

원본과 복원 보고서의 설치본·이미지 검사값은 동일한 프로그램을 사용했는지 보여 준다. 같은 백업을 사용했는지는 두 보고서만으로 판단할 수 없다. 시험 담당자는 실제 전송한 백업의 송수신 검사값을 별도로 대조한다. 강제 종료나 시간 초과가 발생하면 서비스나 인증 자료가 남을 수 있으므로 일회용 시험 장비를 폐기하고 재시험한다.

### R8.2 기관 평가 자료 구성

배포 담당자는 아래 전용 폴더에 원본 설치본과 점검 도구, Mac 신규 설치 결과 `mac-new.json`, Ubuntu 신규 설치 및 R5 갱신·복귀 결과 `ubuntu-switch.json`, Ubuntu 원본과 복원 결과 `ubuntu-source.json`, `ubuntu-recover.json`을 모은다. 이번 평가에 사용한 Apple Silicon Mac과 Ubuntu 24.04.5 ARM64 조합에서만 보고서를 만든다. 각 시험의 실제 수행과 동일한 백업의 전송은 담당자가 함께 확인한다.

```bash
python3.12 -IB scripts/build_python_evaluation.py \
  --source build/python-class-demo/institution-r8.2 \
  --output build/Autograde-Institution-Evaluation-R8.2.zip
```

빌더는 설치본·도구의 SHA-256과 보고서의 검사값을 대조한다. 미실행 항목이나 실패한 확인, 미등록 필드가 있으면 묶음을 만들지 않는다. ZIP 내부에는 선별한 6개 원본, 교수자에게 보여 줄 `Python-Readiness.html`, [담당자 안내](../../scripts/python_evaluation.md), 개별 파일의 `SHA256SUMS`만 들어간다. 완성된 ZIP의 SHA-256은 별도 경로로 전달한다. 결과 HTML은 서버 연결 없이 열리며 시험 시점의 결과만 표시한다. 실제 운영 승인과는 구분한다.

## 2. 격리된 시험 환경에서 재현하기

macOS 또는 Ubuntu의 전용 시험 호스트에서 [HTTPS 시험 준비](python-https-acceptance.md#1-시험-환경-준비)를 완료한다. Nginx, uv, Node.js 26.x 또는 24.15 이상인 24.x, Docker와 미리 검증한 Python 3.12 채점 이미지가 필요하다. `IMAGE`에는 해당 컴퓨터에 있는 다이제스트 고정 참조를 지정한다. 내부 포트 18080·18081·18082가 사용 중이면 별도 호스트를 준비한다.

```sh
: "${IMAGE:?검증한 채점 이미지 참조를 지정하세요}"
PYTHONPATH=src python3.12 -m pytest -q -s \
  tests/isolated/test_python_institution_install.py \
  --rehearse-institution-install --isolated-grading-image "$IMAGE"
```

시험은 임시 폴더에 설치본을 새로 만들고 검증한다. **첫 출력의 `Trial archive` 해시와 전달할 파일의 해시가 일치해야** 같은 설치본의 시험 결과로 인정한다. 인증서와 계정은 시험마다 새로 발급한다. Nginx는 127.0.0.1의 임시 HTTPS 포트에만 연결한다. 학교 DNS, 시스템 Nginx나 수업 데이터에는 쓰지 않는다.

관리자가 선택하는 예제 채점은 Chrome과 Playwright가 있는 시험 호스트에서 다음과 같이 별도로 확인한다. 이 시험은 운영 지표와 로그인에 합성 데이터를 쓰고 채점은 실제 Docker 이미지로 실행한다. 일반 점검에 예제 실행이 기본으로 켜져 있지 않은지, 선택 후 정답 100점과 오답 0점을 작은 화면과 큰 화면에서 읽을 수 있는지 확인한다.

```sh
PYTHONPATH=src python3.12 -m pytest -q \
  tests/isolated/test_python_readiness_browser.py \
  --python-editor-browser=chrome --isolated-grading-image "$IMAGE"
```

| 시험 | 통과 기준 |
| --- | --- |
| 설치 계획·설치·재실행 | Ubuntu, Windows WSL2, macOS 계획 조회가 설치 폴더를 만들지 않는다. 시험 호스트에 실제 설치한 뒤 다시 실행하면 `already-installed`를 반환한다. |
| 장애 감지와 복구 | HTML이 정상인 상태로 HTTPS의 CSS만 404로 설정한다. `check`가 종료값 2와 두 포털의 `css_http_404`를 반환하고 내부 항목은 모두 정상이어야 한다. |
| IDE API 전달 경로 | 시험용 프록시에서 IDE 트래픽을 웹 서버로 보낸다. `/readyz`가 정상이어도 `check`가 종료값 2와 `https.api_route` 실패, `api_route_guidance`를 반환해야 한다. 설정을 복구하면 내부 8개, HTTPS 8개가 통과한다. |
| 첫 개설 전 채점 점검 | 설치된 가상환경에서 `python-check`를 실행하고, 관리자 MFA 등록 뒤 운영 화면에서도 예제 채점을 요청한다. 수업을 개설하기 전에 자전거 예제 정답 100점과 오답 0점을 확인한다. |
| 개설·권한 | 개인 관리자 계정 생성과 MFA 등록 후 새 수업·합성 학생을 등록한다. 분반 적용 전과 해제 후에는 교수자 API가 열리지 않고 재적용하면 분반이 표시된다. |
| 출제·채점 | Python 자전거 대여료 문제를 공개한다. 학생이 수업 계정으로 로그인하고 코드를 발급받아 IDE API로 수령한다. 첫 제출 60점, 재제출 100점과 이전 최고 60점이 포털 API 결과와 일치해야 한다. |
| 학기 정산 | 교수자가 받은 전체 학생 CSV와 ZIP 내부 CSV가 동일해야 한다. 제출 목록의 점수와 ZIP에 들어 있는 최종 코드도 대조한다. |
| 종료·복원 | 서버를 멈추고 백업 영수증의 SHA-256으로 임시 복원 후 원본과 대조한다. 복원본은 기동하지 않는다. 기존 설치본을 다시 시작해 상태와 종료를 확인한다. |

학생 등록 중 HTTP 400이 나오면 수업용 초기 비밀번호 형식을 확인한다. 시험에서는 0으로 시작할 수 있는 여섯 자리 문자열을 사용한다. 백업 전에는 데이터 폴더 외부에 보호된 일반 디렉터리를 먼저 만든다. 존재하지 않는 폴더와 심볼릭 링크는 백업 시작 전에 거부한다.

### 전달할 파일 그대로 설치·갱신·되돌리기

신규 설치와 갱신을 같은 장비에서 시험할 때는 한 번에 하나씩 실행한다. 시험용 HTTPS 주소는 매번 바뀌지만 서버 내부 포트 18080·18081·18082는 공통이다. 다른 설치 시험이나 운영 서버가 사용 중이면 별도 시험 호스트를 사용한다.

설치할 파일과 교체할 기존 파일의 절대 경로 및 따로 확인한 SHA-256을 사용한다. 새 버전에 문제가 생기면 복귀할 수 있는지 확인하는 시험이다. 운영 URL이나 실제 학생의 수업 기록은 사용하지 않는다.

```sh
PYTHONPATH=src python3.12 -B -m pytest -q -s \
  tests/isolated/test_python_institution_install.py \
  --rehearse-institution-install --isolated-grading-image "$IMAGE" \
  --candidate-archive "$NEW_KIT" --candidate-sha256 "$NEW_SHA256" \
  --upgrade-from-archive "$OLD_KIT" --upgrade-from-sha256 "$OLD_SHA256"
```

- 새 파일의 경로와 해시를 지정하면 Git이나 uv로 시험 중에 재빌드하지 않는다. 두 `--upgrade-from` 옵션을 생략하면 새 서버에 처음 설치하는 절차를 시험한다.
- R8.1 신규 설치에서는 공개 전 교수자 미리보기로 자전거 예제의 0점 답안과 힌트를 확인한다. 공개 후 미리보기 주소는 409를 반환해야 한다. HTTPS로 받은 학생 배포본의 README.md와 main.py를 미리보기 원문과 대조한다.
- R5에서 R8.1로 전환하는 계획의 `reviewed_transition`은 `python-preview-r5-r8.1`이다. 기존 설치의 파일 목록과 두 버전의 서버 패키지 검사값을 대조한다. 다른 변경이 섞인 패키지를 시험하려고 검사값을 임의로 갱신하지 않는다. 새 버전에 비공개 초안을 만들고 오답 미리보기를 연다. 되돌린 뒤 같은 초안의 검증 기록을 읽을 수 있어야 한다.
- 이전 파일로 만든 수업에서 60점과 100점 두 건을 제출한다. 중지하고 백업한 후 프로그램만 갱신한다. 새 버전에서 MFA로 접속해 이전 답안을 대조하고 세 번째 답안을 제출한다.
- 세 번째 답안이 빠진 같은 버전의 백업으로는 되돌리기를 거부해야 한다. 새 백업으로 재시도하되 시험 프로세스 안에서 CSS를 일시적으로 숨긴다. 프로그램이 원래 상태로 복구되고 수업 데이터는 유지되어야 한다.
- 패키지 다운로드와 Docker 접속이 차단된 조건에서 되돌린다. 정상 환경으로 다시 시작해 네 번째 제출을 받고 기존 모든 답안의 해시와 최신 60점·공개 최고 100점을 포털, CSV, ZIP에서 대조한다.
- 별도로 `tests/unit/test_upgrade_release.py`에서 전환 중 프로세스를 강제로 종료해 복구한다. 이 시험은 합성 폴더를 사용한다. 장비 전원 차단이나 디스크 자체의 고장을 시험하는 절차는 별도로 진행한다.

### Git 저장소가 없는 Ubuntu 시험 장비

단일 점검 도구 대신 개발용 시험을 직접 실행하는 경우에도 원본 저장소 전체를 복사할 필요는 없다. 설치기 사전 점검에 쓰는 Git 실행 파일은 필요하다. 시험 책임자는 원본 저장소에서 이관 시험을 포함한 다음 여덟 파일만 묶어 검사값을 별도로 전달한다. 이 시험용 보조 파일은 교수자·학생에게 배포하지 않는다.

```bash
export COPYFILE_DISABLE=1
tar -czf institution-tests.tar.gz \
  tests/isolated/{conftest.py,test_python_institution_install.py,classroom_https.py,recovered_python_class.py,test_python_https_classroom.py,python_class_load.py,institution_handover.py} \
  scripts/demo_python_class.py
shasum -a 256 institution-tests.tar.gz
```

전용 Ubuntu 장비의 일반 계정에서 Python 3.12와 venv, Git, Docker, Nginx, 지원하는 Node.js와 npm, libatomic1을 준비한다. Nginx는 시험 도구가 임시 설정으로 시작한다. 시험용 주소는 모두 127.0.0.1이다. 위에서 지정한 `NEW_KIT`, `NEW_SHA256`, `OLD_KIT`, `OLD_SHA256` 외에 시험 파일의 절대 경로 `QA_ARCHIVE`와 독립적으로 받은 `QA_SHA256`을 사용한다.

```bash
set -euo pipefail
umask 077
printf '%s  %s\n' "$NEW_SHA256" "$NEW_KIT" "$QA_SHA256" "$QA_ARCHIVE" | sha256sum -c -
work=$(mktemp -d)
tar -xzf "$NEW_KIT" -C "$work"
cd "$work/Autograde-Institution-Python"
sha256sum --quiet -c SHA256SUMS
cd source
tar -xzf "$QA_ARCHIVE"
python3.12 -m venv "$work/qa"
"$work/qa/bin/python" -m pip install --only-binary=:all: --require-hashes -r release/server-requirements.txt
"$work/qa/bin/python" -m pip install --only-binary=:all: 'pytest>=8,<9'
"$work/qa/bin/python" -m pip check
```

이 디렉터리에서 앞 절의 명령 중 `python3.12`를 `"$work/qa/bin/python"`으로 바꿔 실행한다. 시험은 원본 설치 파일의 SHA-256을 다시 검증하고 매번 새로운 임시 경로에 설치한다. 시험을 마치면 업무용 서버와 구분해 시험 장비 및 시험용 사본을 정리한다.

**채점 이미지 이름이 없는 경우**에는 이미지 공급자가 별도로 알려 준 파일 해시·플랫폼·저장소 이름·이미지 다이제스트를 먼저 확인한다. 여기서 `IMAGE`는 사전에 승인된 전체 참조이고 `LOCAL_ID`는 방금 `docker load`가 표시한 이미지 ID다. 두 값의 의미가 다를 수 있으므로 로컬 ID를 채점 설정에 복사하지 않는다. 빈 시험 장비에서만 아래와 같이 이름을 연결하고 승인된 참조로 조회한다.

```bash
docker image inspect --format '{{.Os}}/{{.Architecture}} {{json .RepoDigests}}' "$LOCAL_ID"
test "${IMAGE%@*}" != "$IMAGE"
docker image tag "$LOCAL_ID" "${IMAGE%@*}:rehearsal"
docker image inspect --format '{{.Os}}/{{.Architecture}} {{json .RepoDigests}}' "$IMAGE"
```

마지막 조회가 실패하거나 Linux와 지정한 아키텍처가 일치하지 않으면 진행하지 않는다. 승인한 다이제스트로 조회 가능한 원본을 다시 준비한다. 이름을 연결해도 다이제스트가 만들어지거나 바뀌지 않는다.

## 3. Ubuntu 두 대 사이에서 복원과 재제출 검증

운영자용 명령은 설치본의 [8단계](../../scripts/deploy/INSTITUTION-PYTHON.md#8-다른-서버에서-수업-이어가기)를 따른다. 개발자용 자동 시험은 아래와 같다.

1. 서로 다른 두 Ubuntu 24.04 시험 호스트에서 동일한 설치 패키지, 테스트 코드와 채점 이미지를 준비한다. 내부 포트와 독립 디스크를 사용한다. 두 서버 모두 `python3.12`에 이 설치본의 wheel과 의존성, pytest를 설치하고, 쉘의 `IMAGE`에 승인된 이미지 이름과 다이제스트를 지정한다. 설치 패키지와 별도로 받은 SHA-256을 `SHA`, 파일의 절대 경로를 `KIT`에 지정한다. 아래 명령은 저장소 최상위에서 수행한다.
2. 두 서버에 공통으로 사용할 **새 절대 경로**를 고른다. 설치 디렉터리와 전달 폴더가 분리돼야 한다. 전달 폴더에는 합성 계정의 MFA 비밀값이 포함된다. 모의 시험 전용으로만 사용하고 로그·버전 관리·공개 파일 배포에서 제외한다.

```bash
umask 077
site="$HOME/trial-01"
handover="$HOME/trial-01-private"
python3.12 tests/isolated/institution_handover.py source --latest \
  --kit "$KIT" --sha256 "$SHA" --site "$site" --handover "$handover" --image "$IMAGE"
```

3. 첫 호스트가 `stopped`를 보고하면 암호화된 경로로 전달 폴더를 교체 호스트의 전용 계정 아래에 복사한다. 폴더 권한은 0700, 인증 자료는 0600을 유지한다. 두 호스트에서 같은 절대 경로의 `site`를 사용한다. 원본 설치 폴더·가상환경·인증서를 두 번째 호스트에 복사하지 않는다.

```bash
python3.12 tests/isolated/institution_handover.py recover --latest \
  --kit "$KIT" --sha256 "$SHA" --site "$site" --handover "$handover" --image "$IMAGE"
```

4. 수업이 중지된 상태에서 새로 발급한 좌석 토큰과 일치하지 않는 구백업, 잘못된 해시, 이미 복원된 데이터의 재교체가 모두 거부되는지 확인한다. 복원 서버는 새 주소와 TLS 인증서를 쓴다. 기존 교수자가 MFA로 다시 로그인하고 분반·정산 CSV 및 제출물 ZIP을 확인한다. 학생은 새 수령 코드로 세 번째 답안을 제출한다. 최신 60점과 이전 최고 100점, 세 번의 제출번호·원본 해시·다운로드, 웹·IDE 로그아웃이 모두 일치해야 한다.
5. 별도 경로에서 양쪽 명령 모두 `--latest`를 빼고 반복하면 독립 파기 대장만 남은 상황을 재현한다. 전달 후 원본 VM을 끄고 복원한다. 이때 `access_review_required`가 참이어야 한다. R8.4의 합성 이관 시험은 확인 누락과 다른 백업의 식별자를 모두 거부한 뒤 복원 시험에서 얻은 정확한 식별자로 재시도하며 `access_review_confirmed`도 확인한다. 실제 수업에서는 담당자가 최신 기록과 직접 대조한 후에만 식별자를 입력한다. 파기 대장은 그 이후의 인증·권한·동의 변경을 입증하지 못한다.
6. 결과에는 패키지 해시, 릴리스 ID, 시험 방식, 경과 시간과 통과 여부만 남긴다. 시험 종료 후 두 VM과 전달 폴더를 폐기한다. 모의 시험용 `expected.json`은 운영 백업의 외부 검증값 보관 절차를 대신할 수 없다.

## 4. 인수 범위 기록

2026년 12월 15일 Apple Silicon Mac에서 Python 3.12, Node.js 26.13.0, Nginx와 Docker로 위 설치·장애·수업·복원 시험을 통과했다. 같은 Mac에서 별도 디스크로 띄운 Ubuntu 24.04.5 ARM64 VM 두 대에서도 동일한 서버 설치 파일을 시험했다. 각 VM에는 4개 CPU와 메모리 5 GiB를 배정했다. Python 3.12.3, Docker 29.1.3, Nginx 1.24.0을 사용했다. 호스트 폴더는 공유하지 않았고 웹과 IDE API는 VM 내부의 루프백 HTTPS로만 열었다.

| 시험 경로 | 교체 서버에서 확인한 결과 |
| --- | --- |
| 최신 데이터 사본 | 이전 좌석 토큰을 포함한 구백업 거부, 최신 백업 복원, 새 TLS 주소로 접속, 재제출을 포함한 절차 34.85초 |
| 별도 파기 이력 | 원본 VM 정지 확인 후 새 설치와 복원, 별도 권한 검토 안내 확인, 재제출을 포함한 절차 31.47초 |

두 경우 모두 코드 3개와 60 → 100 → 60점 이력을 대조했다. 잘못된 백업 해시와 중복 복원은 거부됐다. 시간은 미리 준비한 패키지 캐시와 이미지가 있는 교체 VM에서 자동 시험을 시작하고 마지막 서비스를 중지할 때까지 측정했다. 인프라 준비, 자료 전송, 운영자의 권한 검토가 빠져 있으므로 기관 복구 시간 보장에는 사용할 수 없다. 각 시험의 수강 인원은 합성 학생 1명이다. [여러 학생과 브라우저 시험](python-https-acceptance.md)과 [다른 분반을 보존하는 복원 시험](python-recovery.md)은 별도 기록이다.

기관 인수 시에는 실물 서버와 학생 PC에서 인증서 신뢰, 교내망, 과제 수령부터 재제출과 좌석 교대까지 확인한다. 백업은 별도 장비에 옮겨 최신 파기 이력을 대조한 뒤 복원한다. Windows WSL2에서의 실제 설치, 서명과 재배포 검토도 기록한다. 비밀번호·MFA 키·수령 코드·학생 코드는 증빙에 포함하지 않는다.
