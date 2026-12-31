# Python 수업 서버 R10.49.38 설치 준비와 갱신 검증

[교수자용 시연 순서](python-semester-gradebook.md) · [전산 담당자용 명령과 복구 순서](python-classroom-update-1049-38.md) · [검증 결과](evidence/python-publication-update/check.json)

## 시연 환경 선택

| 준비한 환경 | 시작할 곳 |
|---|---|
| 교수자 Mac에서 수업을 보여 줄 때 | [Mac 앱 1.7](python-bicycle-mac.md)으로 시작합니다. 서버 갱신 ZIP은 필요하지 않습니다. |
| 기관의 별도 시험 장비 | 준비 화면에서 **처음 설치**를 선택하세요. 기본은 표준판입니다. Google 로그인을 검증할 때만 Google 연동판을 준비합니다. |
| 원본을 유지한 기관 평가판 R10.49.32~.37 | **기존 서버 갱신**에서 현재와 같은 판을 선택합니다. 서비스 쓰기를 멈춘 후에 만든 백업과 복원 연습이 필요합니다. |
| 이미 .38인 기관 평가판 | **최신판 점검**을 선택합니다. 버전과 판을 확인하고 설치 경로의 프록시 구성과 실제 Nginx를 대조합니다. |
| 현재 운영하는 Git 파일럿, 클라우드 설치, 직접 수정한 서버, 판 변경 | **그 외 설치**를 선택합니다. 이 도구로 갱신하지 마세요. 원래 설치와 데이터를 그대로 보존하고 빈 장비에서 시험합니다. |

**내부 평가용입니다.** ZIP에는 정답과 비공개 채점 자료가 들어 있습니다. 교수자와 전산 담당자만 보관하세요. 기관 인수, 배포 서명과 재배포 검토는 별개입니다. [출시 전 확인 사항](commercial-readiness.md)을 참고하세요.

## 설치 담당자가 받는 두 파일

1. 신뢰할 수 있는 배포 경로로 `Autograde-Python-Update-R10.49.38.html`과 같은 이름의 `.zip`을 받습니다. 별도 경로로 전달받은 기준값과 먼저 대조합니다. 같은 폴더의 두 파일만으로 발급자를 확인할 수는 없습니다.
2. Chrome에서 HTML을 열고 **현재 서버**와 **서버 배포판**을 선택합니다. **ZIP 파일 선택**에서 압축을 풀기 전 파일을 지정합니다. 검사는 브라우저 안에서 끝나고 서버에 파일을 보내지 않습니다. 설치 환경은 직접 선택해야 합니다.
3. **파일 일치**가 표시되면 ZIP을 기존 설치 폴더 밖의 빈 경로에 풉니다. 화면의 첫 명령으로 내부 12개 파일을 대조합니다. 불일치하면 새 원본을 받으세요.
4. **처음 설치**는 선택한 판이 반영된 압축 해제 명령을 한 번만 실행합니다. **기존 서버 갱신**은 [README의 B1~B5](python-classroom-update-1049-38.md#b-기존-설치-갱신)를 순서대로 따릅니다. 계획에 표시된 현재 판과 버전이 다르면 중단하세요. 안내 화면 자체는 설치, 업그레이드, Nginx 변경을 수행하지 않습니다.
5. 전환 후 처음 기동하기 전에 .38 내장 복원 명령으로 전환 전 백업과 보존한 데이터 사본의 공개 이력을 대조합니다. 최신 성적표와 다르면 학생 접속을 열지 마세요. 중단된 전환만 복구할 수 있습니다. 이미 완료한 전환을 되돌리는 기능은 없습니다.

| 파일 | SHA-256 |
|---|---|
| HTML | `1950c439aba8dcce0e7a0e4645f1eba8ff3ffb3d08af0ee1733cea1a13e6ea50` |
| ZIP · 20,267,390바이트 | `85edacc1b717345a8c3714cf3be082cf6b1c81b4429f7add2a729f35c66a854c` |

[데스크톱 화면](evidence/python-publication-update/operator-1366.png) · [휴대폰 너비의 어두운 화면](evidence/python-publication-update/operator-375.png)

## 교수자와 확인할 세 가지

- **점수의 근거**를 보여 주세요. 학생이 첫 제출 60점에서 한 줄을 고쳐 100점을 받았습니다. 교수자가 이전 결과, 코드 차이와 피드백 읽음 상태를 다시 확인합니다.
- **공개 전 검토**를 시연하세요. 정산을 반영한 뒤 학생이 다시 제출하면 예전 초안의 공개가 차단됩니다. 기존 공개본은 그대로입니다. 최신 점수로 다시 반영한 뒤 미리보기와 공개를 진행합니다.
- **개별 열람**을 확인하세요. 시험·출석의 0점과 미입력은 구별되어야 합니다. 학생은 자기 점수만 확인하며 교수자 메모는 볼 수 없습니다. 최종 공개 후 새 백업을 만들어 다시 복원 연습을 합니다.

## 시험 범위

| 시험 | 결과 |
|---|---|
| 업데이트 계획 | .32~.37의 표준판·Google 연동판 총 12개 경로, .38 최신 판정 2건, 잘못된 조합과 입력 차단 156건을 확인했습니다. 실물 배포본과 Next.js 빌드 4개로 구성한 임시 설치 기록을 사용했습니다. |
| 실제 로컬 설치와 교체 | .32와 .37의 양쪽 판을 각각 .38로 전환했습니다. HTTPS, Next.js, MFA, Python 채점, 성적표 공개, 백업과 복원을 포함합니다. .33~.36은 이번 전체 기동 시험에 포함하지 않았습니다. |
| 중단 후 복구 | 파일을 교체하는 중 프로세스를 종료한 경우와 새 웹 빌드의 CSS를 누락한 경우에 이전 프로그램과 설치 기록이 복구됐습니다. 완료 후 같은 명령을 다시 실행해 추가 전환이 없는지 확인했습니다. |
| 자료 보존 | 모의 학생 3명의 시험·출석·교수자 메모를 먼저 저장했습니다. 전환 후 실습 정산의 100·100·60점 중 마지막 학생이 재제출했습니다. 이전 초안은 HTTP 409로 차단됐고 새 공개본과 복원본에서 세 학생의 실습 점수가 모두 100점으로 확인됐습니다. |
| Nginx 경로 | 두 판에서 .36과 .37을 각각 대조했습니다. .36에는 성적표 엑셀 경로 추가가 필요했고 .37 기준 예시는 변경이 없었습니다. 별도 루프백 Nginx와 웹 서버 시험에서 학생과 비로그인 요청은 401, 잘못된 출처와 CSRF는 403으로 차단됐습니다. 이 시험에는 Next.js와 실제 기관 API를 연결하지 않았습니다. |
| 설치 안내 | 오프라인 Chrome에서 화면 너비 4종과 설치 상태 4종, 판 2종을 조합했습니다. 파일 크기·해시 불일치, 검사 기능 오류, 재선택과 초기화 중 늦게 도착한 결과를 시험했습니다. 두 판의 첫 설치 명령으로 압축을 풀어 내부 파일 435개와 436개를 각각 대조했습니다. |

Google 연동판의 계획 조회 중 SQLite가 빈 WAL과 32,768바이트 SHM을 만들었습니다. 같은 데이터베이스의 별도 복사본을 읽기 전용으로 열어 생성된 두 파일과 바이트 단위로 비교했습니다. 데이터베이스 본문과 성적표는 유지됐습니다. 운영 중인 데이터베이스의 보조 파일을 직접 지우지 마세요.

모두 한 대의 Apple Silicon Mac에서 합성 계정으로 진행했습니다. 기존 Google 인증 설정이 유지되는지 확인했습니다. 기관의 외부 접속, 실제 Google 로그인·Classroom, 다른 장비와 실습실에서의 검증은 남아 있습니다.

## 개발팀 재현 절차

Autograde 저장소 루트에서 Bash로 실행합니다. `../output`에는 .32 교실 ZIP, .33~.38의 표준판·Google 연동판 원본이 필요합니다. pytest, Playwright와 Google 연동 의존성이 있는 Python 3.12, Node 26, 버전별 Next.js 의존성, Chrome, Nginx를 준비합니다. 아래 명령은 시험 전용 장비에서 사용하세요.

```bash
set -eu
umask 077
Q="$PWD/.cache/asgi-acceptance/bin/python"
export PYTHONPATH="$PWD/src:$PWD"
mkdir -p build
work=$(mktemp -d "$PWD/build/publication.XXXXXX")
kit="$work/kit"
out=$(cd ../output && pwd -P)
"$Q" -IB scripts/build_classroom_update.py --target 38 \
  --server "$out/Autograde-Python-Institution-R10.49.38/server" --output "$work/kit.zip"
"$Q" -IB scripts/build_publication_start.py --archive "$work/kit.zip" --output "$work/start.html"
"$Q" -IB tests/isolated/check_publication_start.py "$work/start.html" "$work/kit.zip" "$work/chrome"
```

먼저 두 파일 지문을 확인합니다. 압축 해제 후 명령을 실행합니다.

```bash
unzip -q "$work/kit.zip" -d "$kit"
(cd "$kit" && shasum -a 256 -c SHA256SUMS)
"$Q" -IB tests/isolated/check_bicycle_update.py --kit "$kit"
for version in 36 37; do
  for edition in standard google; do
    "$Q" -B tests/isolated/check_gradebook_proxy_switch.py --kit "$kit" \
        --previous "$version" --edition "$edition"
  done
done
```

회귀 시험은 이전판 재현을 포함해 네 그룹에서 502건, 395건, 199건, 332건을 각각 확인했습니다.

```bash
check_classroom_group() {
  "$Q" -B -m pytest -p no:cacheprovider --tb=short -q -W error "$@"
}
check_classroom_group tests/unit/test_upgrade_batch_guidance.py
check_classroom_group tests/unit/test_upgrade_{compatibility,release,recipe_guard,schema,student_feedback,student_seat}.py
check_classroom_group tests/unit/test_{restore_*,deployment_backup,upgrade_backup}.py
check_classroom_group tests/unit/test_{gradebook_proxy_review,bicycle_proxy_review,publication_proxy_review,build_bicycle_update,classroom_bicycle_policy,classroom_maintenance,course_gradebook,gradebook_excel,semester_gradebook_excel,semester_gradebook_merge,semester_results,semester_update,publication_update,nginx_portal_example}.py \
  tests/integration/test_{gradebook_lifecycle,instructor_gradebook,student_gradebook_http,instructor_semester_web,instructor_semester_checks,semester_assignment_detail,semester_publication}.py
```

[실제 기동 시험](../../tests/isolated/test_python_dashboard_upgrade.py)은 서버 포트와 Docker를 사용합니다. `cache`에 각 판의 오프라인 wheels와 npm 캐시를 준비한 복사본의 상위 경로를 지정하고 `image`에 미리 적재한 채점 이미지의 전체 다이제스트 참조를 지정하세요. 동시 실행하지 마세요.

```bash
unzip -q "$out/Autograde-Python-Classroom-R10.49.32/Autograde-Python-Update-R10.49.32.zip" \
    'server/*' -d "$work/before"
run_publication_upgrade() (
  edition=$1
  export PIP_NO_INDEX=1 PIP_CONFIG_FILE=/dev/null
  export PIP_FIND_LINKS="$cache/$edition/wheels" npm_config_cache="$cache/$edition/npm"
  export npm_config_offline=true npm_config_audit=false npm_config_fund=false
  "$Q" -B -m pytest -p no:cacheprovider -q -s \
    tests/isolated/test_python_dashboard_upgrade.py::test_python_dashboard_forward_release \
    --candidate-archive "$kit/server/$edition.tar.gz" --candidate-sha256 "$2" \
    --isolated-grading-image "$image" --python-editor-browser chrome \
    --upgrade-from-archive "$3/server/$edition.tar.gz" --upgrade-from-sha256 "$4"
)
standard=7a59266df7b382fcc8ab3f2aaa212283d19287d41134e0ea68e1e4f7061f2980
google=738e9b4c1be1a10bdfa66395988d34dc5278823c114b8bd96dd87b9e7bc2ea36
prev="$out/Autograde-Python-Institution-R10.49.37"
run_publication_upgrade standard "$standard" "$work/before" 40285f928d02b6c24572b6e6d729290734903171d36cf5c8759a3e4a9326a2ab
run_publication_upgrade google "$google" "$work/before" 563e7ab99547f68d9a57d9320a06da6ade25074a849f60af1298ac585d29d5da
run_publication_upgrade standard "$standard" "$prev" 90d2eaee62b5d16bfa2c718f9be7925098ce629c8b743e6ef0668ab7f16e5052
run_publication_upgrade google "$google" "$prev" 4467c4bfaa496bfadb0a7807e5fc04bc0751131f573bafc4a9f983c06e51475d
```
