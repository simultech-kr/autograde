# 기관판 R10.49.37 갱신과 성적 보존 확인

[교수자 시연 순서](python-semester-gradebook.md) · [전산 담당자용 갱신 및 복구 명령](python-classroom-update-1049-37.md) · [버전별 검증 기록](evidence/python-semester-update/check.json)

## 어떤 파일을 사용할지 결정하기

- 기관 설치본 R10.49.32~.36은 같은 판의 .37로 갱신할 수 있습니다. Git 파일럿, Mac 시연 앱, 사용자가 수정한 설치본에는 적용하지 마세요. 전환이 끝난 뒤 이전 버전으로 내리는 기능은 없습니다.
- `Autograde-Python-Update-R10.49.37.zip`의 SHA-256은 `c8ba05fd745dbc5755fc2599083a07a94e8fbb807908052e1ab700af86eb1025`입니다. ZIP과 다른 신뢰할 수 있는 경로로 받은 값과 먼저 대조합니다. 학생에게 ZIP을 제공하지 마세요.
- ZIP에는 [배포 전 검토](python-bicycle-delivery-review.md)에 사용한 두 설치본과 추가 운영 도구가 들어 있습니다. 설치본 자체는 그대로입니다. 기본 복원 명령은 최초 공개 전의 백업에서 성적 누락을 감지하지 못할 수 있습니다. 두 판 모두 ZIP 안의 `restore-checked.py`와 최신 보존 사본을 사용합니다.
- 업데이트는 기관의 프록시를 자동 변경하지 않습니다. 엑셀 파일이 한 번 내려받아졌더라도 실제 Nginx 적용 여부는 운영자가 확인합니다.

## 교수자가 확인할 세 가지

| 질문 | 모의 수업에서 확인한 결과 |
|---|---|
| 재제출 전후의 점수와 근거가 남는가? | 한 학생의 60점과 재제출 100점, 두 버전의 코드, 피드백과 읽음 상태를 대조했습니다. 이후 세 번째 학생이 다시 제출하자 분반 엑셀의 100·100·60점이 100·100·100점으로 바뀌었습니다. |
| 중간고사·출석을 공개한 학생이 같은 내용을 보는가? | 비공개 메모를 포함한 세 학생의 성적표를 먼저 올렸습니다. 전환과 복원 뒤 학생마다 선택한 두 열만 보이고, 0점과 미입력이 구별되며 교수자 메모는 교수자에게만 보였습니다. |
| 점수가 빠진 오래된 백업을 잘못 사용하면 어떻게 되는가? | 최초 공개 전의 백업을 사용하면 새 명령의 임시 복원과 실제 복원이 모두 `student_publication_mismatch`로 중단됩니다. 원본 사본은 그대로이고 대상 폴더도 생성되지 않았습니다. 최신 백업에서는 87점이 복원됐습니다. |

## 검증 범위

| 대상 | 확인한 내용 |
|---|---|
| 표준판·Google 연동판의 .32~.37 | 갱신 계획 10개, 최신 상태 2개, 변경된 원본·다른 판·잘못된 요청 등 거부 110건. 전환하지 않고 확인한 계획 검사입니다. |
| 실제 갱신 | 표준판 .32와 .36, Google 연동판 .35를 .37로 전환했습니다. 로컬 HTTPS, 실제 Next.js 빌드, MFA, 모의 수업과 격리 채점기, 백업 복원 후 재접속을 확인했습니다. |
| 장애 | 프로그램 교체 도중 프로세스를 끊은 뒤 중단 기록으로 복구했습니다. 웹 빌드에서 CSS 파일을 제거한 경우 기동 검사 실패 후 이전 코드와 설치 기록이 복구됐습니다. 정상 전환을 반복해도 중복 전환하지 않았습니다. |
| 자료 복구 | 기존 서버의 표준 복원 경로와, 공개 내역을 양방향으로 대조하는 갱신 ZIP의 별도 명령을 구분했습니다. 이전 성적표가 없는 경우, 공개 버전과 값 차이, 비공개 초안, 도구 파일이 변경된 경우를 검사했습니다. |
| Nginx | .36 일반 경로에서 작은 엑셀이 내려왔습니다. .37 후보에서는 전용 정산 경로를 사용했고 기존 CSV도 열렸습니다. 미인증 요청과 학생 권한은 401, 결과가 바뀐 뒤 예전 링크는 409였습니다. 새로 계산한 최고점은 6점에서 9점으로 바뀌었습니다. |

기준 환경은 macOS ARM64, Python 3.12, Node.js 26, Chrome, Nginx, Docker의 Linux ARM64 채점기입니다. Google 연동판에서는 로컬 설정 보존만 검사했습니다. 외부 OAuth 및 Classroom 실인증, 기관망과 실습실 물리 장비, 나머지 7개 버전 조합의 실제 전환, 보존 원본이 없는 재난 복구는 이 결과로 확인할 수 없습니다.

## 개발팀 재현

복구와 갱신 관련 검사 1,371건을 네 묶음으로 실행했습니다. 이 중 `test_semester_update.py`는 실제 배포 ZIP을 생성해 공개 전 백업 차단과 최신 백업 복원을 명령줄에서 검사합니다. 이전 버전 시험은 스키마 27 당시의 코드와 검사값을 그대로 재현합니다.

모의 계정만 쓰는 전용 Mac에서 실행합니다. 원본 `../output` 아래에 .32 교실 ZIP과 .33~37 기관판 폴더가 필요합니다. `Q`는 pytest, Playwright, Google 연동 의존성을 포함하는 Python 3.12 실행 파일입니다. 이전 버전의 Next.js 의존성 원본을 확보한 뒤 진행합니다.

```bash
set -eu
umask 077
Q="$PWD/.cache/asgi-acceptance/bin/python"
work=$(mktemp -d "$PWD/build/upgrade-check.XXXXXX")
kit="$work/extracted"
mkdir "$kit" "$work/before"
"$Q" -IB scripts/build_classroom_update.py --target 37 \
  --server ../output/Autograde-Python-Institution-R10.49.37/server --output "$work/update.zip"
shasum -a 256 "$work/update.zip"
```

작업 루트에서 Bash를 사용합니다. 모의 백업 검사에는 임시 데이터를 생성할 수 있는 일반 사용자 권한이 필요합니다.

```bash
export PYTHONPATH="$PWD/src:$PWD"
run_semester_checks() {
  "$Q" -B -m pytest -q -p no:cacheprovider -W error "$@"
}
run_semester_checks tests/unit/test_upgrade_batch_guidance.py
run_semester_checks tests/unit/test_upgrade_{compatibility,release,recipe_guard,schema,student_feedback,student_seat}.py
run_semester_checks tests/unit/test_{restore_*,deployment_backup,upgrade_backup}.py
run_semester_checks tests/unit/test_{gradebook_proxy_review,bicycle_proxy_review,build_bicycle_update,classroom_bicycle_policy,classroom_maintenance,course_gradebook,gradebook_excel,semester_gradebook_excel,semester_results,semester_update,nginx_portal_example}.py \
  tests/integration/test_{gradebook_lifecycle,instructor_gradebook,student_gradebook_http,instructor_semester_web,instructor_semester_checks,semester_assignment_detail}.py
```

위의 별도 ZIP 지문과 대조한 후 진행합니다.

```bash
unzip -q "$work/update.zip" -d "$kit"
(cd "$kit" && shasum -a 256 -c SHA256SUMS)
"$Q" -IB tests/isolated/check_bicycle_update.py --kit "$kit"
PYTHONPATH="$PWD/src:$PWD" "$Q" -B tests/isolated/check_gradebook_proxy_switch.py --kit "$kit"
```

[경로 검사](../../tests/isolated/check_bicycle_update.py)는 실물 서버 배포본과 버전별 Next.js 빌드를 사용합니다. 전체 설치를 대신하는 시험이므로 실제 기동은 다음 단계에서 따로 확인합니다. [프록시 검사](../../tests/isolated/check_gradebook_proxy_switch.py)는 임시 인증서와 루프백 포트로 전용 Nginx 프로세스를 시작하고 종료합니다.

[전체 기동 시험](../../tests/isolated/test_python_dashboard_upgrade.py)은 서버 포트와 Docker를 점유합니다. 사용자 설치가 없는 시험 장비에서 한 번에 한 판씩 진행합니다. 각 판의 오프라인 wheel과 npm 캐시를 별도로 준비하고 승인한 채점 이미지를 미리 적재하세요. 아래 예시는 `cache`가 각 판의 시험용 복사본을 담은 상위 폴더이고 `image`가 로컬에 준비된 전체 이미지 다이제스트 참조인 경우입니다.

```bash
unzip -q ../output/Autograde-Python-Classroom-R10.49.32/Autograde-Python-Update-R10.49.32.zip 'server/*' -d "$work/before"
check_classroom_transition() (
  edition=$1
  export PYTHONPATH="$PWD/src:$PWD" PIP_NO_INDEX=1 PIP_CONFIG_FILE=/dev/null
  export PIP_FIND_LINKS="$cache/$edition/wheels" npm_config_cache="$cache/$edition/npm"
  export npm_config_offline=true npm_config_audit=false npm_config_fund=false
  "$Q" -B -m pytest -p no:cacheprovider -q -s \
    tests/isolated/test_python_dashboard_upgrade.py::test_python_dashboard_forward_release \
    --candidate-archive "$kit/server/$edition.tar.gz" --candidate-sha256 "$2" \
    --isolated-grading-image "$image" --python-editor-browser chrome \
    --upgrade-from-archive "$3" --upgrade-from-sha256 "$4"
)
check_classroom_transition standard 90d2eaee62b5d16bfa2c718f9be7925098ce629c8b743e6ef0668ab7f16e5052 \
  "$work/before/server/standard.tar.gz" 40285f928d02b6c24572b6e6d729290734903171d36cf5c8759a3e4a9326a2ab
check_classroom_transition standard 90d2eaee62b5d16bfa2c718f9be7925098ce629c8b743e6ef0668ab7f16e5052 \
  "$(cd ../output && pwd -P)/Autograde-Python-Institution-R10.49.36/server/standard.tar.gz" \
  66ca31be089478b4b0a36db47f71b83ae8431fcd62f36918d2d779edc5a39ebf
check_classroom_transition google 4467c4bfaa496bfadb0a7807e5fc04bc0751131f573bafc4a9f983c06e51475d \
  "$(cd ../output && pwd -P)/Autograde-Python-Institution-R10.49.35/server/google.tar.gz" \
  bd0b44da68e82333d9cce7ae0f4e30cfdfa4688dcf149941773008c87b99048e
```
