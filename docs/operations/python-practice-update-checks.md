# Python 기관 평가판 R10.49.40에서 R10.49.41로 갱신하기

**기존 서버의 설치본이 R10.49.40일 때만** 사용합니다. 표준판은 표준판으로, Google 연동판은 Google 연동판으로 갱신합니다. R10.49.39는 먼저 [전용 갱신 절차](python-transfer-update-checks.md)에 따라 .40에서 수업과 백업을 확인하세요. Git으로 실행한 파일럿, 설치 소스를 직접 수정한 서버와 신규 설치에는 적용하지 않습니다.

이번 갱신에는 **수업 개요의 학생 본인 확인**과 **Python 실습 창의 선택형 자동 저장**이 포함됩니다. 기존 과제, 점수, 서버 임시본과 Nginx 설정은 유지합니다. SQLite 스키마는 28로 같습니다.

## 기관 담당자 작업 순서

1. 별도 경로로 받은 ZIP의 SHA-256과 파일을 대조합니다. Ubuntu에서는 `sha256sum`, Mac에서는 `shasum -a 256`을 사용합니다. 설치 폴더 밖의 빈 폴더에 압축을 푸세요.
2. [ZIP 안의 갱신 절차](../../scripts/practice_update_guide.md)로 파일 검사와 `upgrade-plan`을 진행합니다. 설치판, 현재 버전과 대상 버전이 일치하지 않으면 중지합니다. `proxy-review.py`는 설치 폴더의 생성 설정만 읽습니다. 실제 프록시에서도 학생의 임시본 저장 요청을 확인하세요.
3. 새로 받는 과제 제출을 중지하고 채점이 끝난 뒤 서비스를 내립니다. 별도 저장소에 백업하고 복원 연습까지 통과한 뒤 갱신합니다. 수업 보관 기능은 학생 정보를 파기하므로 사용하지 않습니다.
4. 갱신이 중단되어 전환 기록이 남았다면 서버와 갱신 프로세스가 모두 멈춘 것을 확인하고 **같은 ZIP에 동봉된** `recover-upgrade`를 실행합니다. 전환을 완료한 뒤에는 자동 하향할 수 없습니다. 새 제출이 생긴 서버에 이전 백업을 덮어쓰지 않습니다.
5. 접근을 제한한 상태로 재기동하고 [수강 확인과 자동 저장 시연](python-first-class-drafts.md)을 모의 분반에서 진행합니다. 실제 학생의 과제나 정보를 시연에 쓰지 마세요.

| 파일 | SHA-256 |
| --- | --- |
| Autograde-Python-Update-R10.49.41.zip | `50fc12179f7b2eb7ce0a53c88f9abcfb3184dcb12a8f3e80ed6617135bd7d9e2` |

## 시험 범위

[두 판의 원본·대상 SHA-256과 시험 기록](evidence/python-practice-update/upgrade.json)은 Mac ARM64 한 대에서 합성 계정으로 측정한 결과입니다. ZIP 안의 서버와 갱신 도구를 설치본과 대조하고 Chrome, 로컬 HTTPS, Nginx, Next.js, SQLite, Docker 채점 환경에서 각 판을 별도로 검증했습니다.

| 확인한 상황 | 표준판 | Google 연동판 |
| --- | --- | --- |
| 갱신 중 프로세스 종료, 외부 복구 명령 두 번 실행 | 통과 | 통과 |
| Next.js CSS 누락 시 이전 실행 환경과 설치 기록 복구 | 통과 | 통과 |
| 갱신 시 DB와 설정 유지, 같은 버전 재적용 시 변경 없음 | 통과 | 통과 |
| MFA 로그인, 원본 수업 선택, 임시본 내용과 버전 대조 | 통과 | 통과 |
| 제출물·점수표·개별 피드백 대조, 0점과 미제출 빈칸 구분 | 통과 | 통과 |
| 추가 채점과 공개 이후 기존 백업 거절, 새 백업에서 복원 | 통과 | 통과 |

Google 연동판에서는 모의 클라이언트 설정이 없을 때 차단하고 기존 로컬 설정을 유지하는지 확인했습니다. 실제 Google 계정 인증, 기관의 운영 DB와 학교 프록시, Ubuntu의 전체 교체 과정은 이 시험 범위에 포함되지 않습니다.

## 개발 환경에서 재현하기

시험 장비의 Python 3.12, pytest, Chrome과 Playwright, Node.js 26, Nginx, Docker를 준비합니다. `cache`에는 표준판과 Google 연동판의 검증된 오프라인 패키지를, `image`에는 로컬 Docker에 준비된 Python 채점 이미지의 전체 다이제스트 참조를 지정합니다. TCP 18080~18082와 UDP 18082는 시험 중 비어 있어야 합니다. 포트를 사용하는 서비스가 있으면 별도 시험 장비로 옮기세요.

저장소 루트에서 Bash로 실행합니다. `previous`와 `candidate`는 각각 .40과 .41 폴더의 실제 절대 경로이며 그 안에 `server` 폴더가 있어야 합니다. [갱신 도구](../../scripts/build_practice_update.py)를 생성한 다음 새 폴더에 풀고 [실제 갱신 시험](../../tests/isolated/test_python_dashboard_upgrade.py)을 한 판씩 실행합니다. 이 절차는 임시 설치를 사용합니다.

```bash
set -eu
umask 077
Q="$PWD/.cache/asgi-acceptance/bin/python"
export PYTHONPATH="$PWD:$PWD/src"
work=$(mktemp -d "$PWD/build/practice-upgrade.XXXXXXXX")
export AUTOGRADE_TEST_AUTOSAVE_PREVIOUS="$previous/server"
export AUTOGRADE_TEST_AUTOSAVE_SERVER="$candidate/server"
zip="$work/Autograde-Python-Update-R10.49.41.zip"
"$Q" -IB scripts/build_practice_update.py --server "$candidate/server" --output "$zip"
unzip -q "$zip" -d "$work/kit"
"$Q" -B -m pytest -p no:cacheprovider -q -rs -W error tests/unit/test_practice_update.py
run_class_upgrade() (
  edition=$1
  export PIP_NO_INDEX=1 PIP_CONFIG_FILE=/dev/null
  export PIP_FIND_LINKS="$cache/$edition/wheels" npm_config_cache="$cache/$edition/npm"
  export npm_config_offline=true npm_config_audit=false npm_config_fund=false
  "$Q" -B -m pytest -p no:cacheprovider -q -s \
    tests/isolated/test_python_dashboard_upgrade.py::test_python_dashboard_forward_release \
    --candidate-archive "$work/kit/server/$edition.tar.gz" --candidate-sha256 "$2" \
    --isolated-grading-image "$image" --python-editor-browser chrome \
    --upgrade-from-archive "$previous/server/$edition.tar.gz" --upgrade-from-sha256 "$3"
)
run_class_upgrade standard a0891d7c70b3b85a37158f2669fb0ec3394767e60473f670b08ffc9e6f8dc741 8efc0e02fbcc7f8d2e6ec9d1af6ab379ec689264e88e726f82e41d36be6ff8a8
run_class_upgrade google 2305542b007fe8364c4b3e7f84928964204ac44833d0916096bd7c5b32f11e68 4ad6b8227f8d76885852866edc0f2bdce85e190f781d2b0e92c8ce8c0b1e636b
```
