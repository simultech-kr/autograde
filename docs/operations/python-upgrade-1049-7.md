# Python 기관용 서버 R10.49.6에서 R10.49.7로 갱신하기

**같은 판만 전환합니다.** 표준판은 표준판으로, Google 선택판은 Google 선택판으로 갱신합니다. 기존 기관용 Python 서버 설치와 같은 계정으로 실행하세요. 수업 DB와 학생의 제출 기록을 유지하고 이전 실행 환경을 설치 폴더 안에 보관합니다.

| 설치 상태 | 처리 |
| --- | --- |
| R10.49.6 원본 | 아래 절차로 준비 상태 확인 후 갱신 |
| R10.49.7 원본 | 같은 판·같은 내용이면 `up-to-date`로 종료 |
| R10.49.3 또는 R10.49.3-u1 | 직접 전환 중단. 이전 버전에서 예약 과제의 연습 ZIP과 복원된 과제의 허용 이력 판정이 달라, 복귀 시 자료가 일찍 공개될 수 있습니다. 기존 서버를 유지하세요. |
| R10.49.5, 서로 다른 판, 임의 수정한 설치본 | 이 절차의 검증 범위에 포함되지 않습니다. 원본 해시 또는 버전 표기를 변경해 진행하지 마세요. |

## 1. 설치본 밖에서 준비

기관용 서버 ZIP과 별도로 **Autograde-Python-Upgrade-10.49.6-to-10.49.7.zip**을 받습니다. 기관 담당자가 따로 전달한 SHA-256과 대조한 뒤 두 파일을 각각 설치 폴더 밖의 새 디렉터리에 풉니다. 전환 ZIP에는 전환 도구와 이 절차만 들어 있습니다. Git 저장소는 필요하지 않습니다. 기존 설치 폴더 또는 새 서버 원본에 전환 도구를 덮어쓰지 마세요. 기존 설치본에 포함된 도구는 이 전환을 지원하지 않습니다.

Ubuntu Bash에서 전환 ZIP을 푼 폴더로 이동해 `sha256sum -c SHA256SUMS`를 실행하고 모든 파일이 OK인지 확인하세요. 아래 `kit`은 기관용 서버 ZIP을 푼 경로입니다. 신규 서버와 백업, 기존 실행 환경을 함께 보관할 용량을 확보하세요. Python 3.12, Node.js, npm, Docker, Nginx와 채점 이미지가 준비된 설치 계정을 사용합니다. 오프라인 환경에서는 준비한 판의 pip·npm 캐시를 미리 활성화하세요. 아래 작업은 같은 셸에서 순서대로 실행합니다.

```bash
umask 077
tool="$PWD/scripts/deploy/deploy.py"
root=/srv/autograde
profile="$root/deployment.json"
kit=/srv/releases/R10.49.7
edition=standard  # Google 선택판이면 google
archive="$kit/$edition/Autograde-Institution-Python.tar.gz"
case "$edition" in
  standard) pin=4f80330480e14568c632050441ebae36ef069cfb6f53728d9bafa2a5c56469aa ;;
  google)   pin=f7e198657825df7956c55feaab1cadc4b076f1a384a73a0f911eea24b177a931 ;;
esac
stage=$(mktemp -d "$HOME/autograde-10497.XXXXXXXX")
candidate="$stage/Autograde-Institution-Python/source"
printf '%s  %s\n' "$pin" "$archive" | sha256sum -c - &&
  tar -xzf "$archive" -C "$stage" &&
  python3.12 -B "$tool" upgrade-plan --profile "$profile" --source-root "$candidate"
```

결과에서 `upgrade-available`, `compatibility.edition`, `reviewed_transition=python-live-room-r10.49.6-r10.49.7`, `migration_required=false`를 확인하세요. `current_release`와 `target_release`를 기록하세요. 계획 단계에서는 서비스를 중지하지 않습니다. 결과가 다르거나 명령이 실패하면 다음 단계로 넘어가지 마세요.

## 2. 접속 중지와 백업

시험과 채점이 끝난 뒤 점검 시간을 공지하고 신규 접속과 자동 재기동을 중지하세요. 아래 함수는 전환할 때마다 별도의 백업을 생성하고 설치 데이터와 비교합니다. 백업과 인증 정보는 접근을 제한한 저장소에 보관하세요.

```bash
service_cmd() {
  python3.12 -B "$root/source/scripts/deploy/deploy.py" "$@" --profile "$profile"
}
fresh_backup() {
  backup_dir=$(mktemp -d "$HOME/autograde-backup.XXXXXXXX") || return 1
  service_cmd backup --destination "$backup_dir" || return 1
  read -r -p "방금 표시된 archive 절대 경로 > " backup
  read -r -p "방금 표시된 sha256 > " digest
  "$root/.venv/bin/python" -I -m autograde.operations_cli rehearse-restore "$backup" \
      --sha256 "$digest" --compare-data-root "$root/data"
}
service_cmd stop && service_cmd status && fresh_backup
```

`running=false`, 백업의 `completed`, 복원 연습의 `offline_checks_passed=true`를 확인하세요. 백업 후 학생 제출이나 설정 변경이 있으면 새로 백업하세요. 설치 파일의 SHA-256과 수업 백업의 SHA-256은 각각 별도로 보관합니다.

## 3. 프로그램 교체와 확인

```bash
python3.12 -B "$tool" upgrade --profile "$profile" --source-root "$candidate" \
  --backup "$backup" --backup-sha256 "$digest"
```

`upgraded`, 계획과 같은 `target_release`, `portal_assets_verified=true`, `data_restored=false`를 확인하세요. 설치 폴더 안의 이전 실행 환경과 보관된 프로그램은 복귀에 필요합니다.

```bash
service_cmd start && service_cmd check
```

내부와 HTTPS 점검을 모두 통과하면 교수자 MFA 로그인, 수강생, 예약 공개 시각, 최신 점수·이전 최고점 및 제출물 다운로드를 대조하세요. 합성 과제에서 수령과 재제출을 확인하고 새 버전 백업까지 마친 뒤 수업과 자동 재기동을 재개하세요. 이 전환으로 Google 로그인이나 Classroom 연동이 자동 활성화되지는 않습니다.

## 4. 이전 프로그램으로 복귀

갱신 이후 접수한 제출도 남겨야 하므로 **현재 버전에서 다시 백업**합니다. `rollback-plan`은 서비스가 중지된 상태에서 직전 설치본의 무결성을 확인합니다. 이전 버전으로 `upgrade`를 실행하는 방식은 거부됩니다.

```bash
service_cmd stop &&
  python3.12 -B "$tool" rollback-plan --profile "$profile"
```

`rollback-available`이며 대상이 1단계의 `current_release`와 같은지 확인하세요. 계획의 `backup_verified=false`는 정상입니다. 실제 복귀 명령에서 최신 백업과 해시를 검사합니다.

```bash
fresh_backup &&
  python3.12 -B "$tool" rollback --profile "$profile" \
    --backup "$backup" --backup-sha256 "$digest"
```

`rolled-back`과 `data_restored=false`를 확인한 뒤 3단계의 시작·점검을 반복하세요. R10.49.6에서 신규 과제를 공개한 후에는 브라우저 연습과 제출 허용 상태를 각각 확인하세요.

- `backup_mismatch`가 나오면 설치된 버전과 백업 시점을 대조하고 서비스가 중지된 상태에서 새 백업을 만드세요.
- 전원 중단 등으로 전환이 멈췄다면 서버와 자동 재기동을 중지하세요. 새 터미널에서는 1단계의 전환 도구 폴더에서 `root`, `profile`, `tool`을 다시 지정한 후 `python3.12 -B "$tool" recover-upgrade --profile "$profile"`을 실행하세요.
- `previous-restored`는 직전 프로그램 복구, `switch-completed`는 전환 완료, `no-pending-upgrade`는 처리할 중단 기록이 없다는 뜻입니다. 1단계의 `upgrade-plan`으로 현재 버전을 확인한 후 3단계의 시작·점검을 반복하세요. 복구가 실패하거나 버전을 확인할 수 없으면 중지 상태를 유지하고 운영 담당자에게 문의하세요. 잠금 파일이나 중단 기록을 직접 삭제하지 마세요.

## 5. 전환 도구 제작과 별도 시험 장비에서 재현하기

개발용 저장소 루트에서 다음 명령으로 전환 ZIP을 만듭니다. 출력되는 ZIP의 SHA-256은 설치 담당자에게 별도로 전달합니다. 이 파일은 설치와 학생 데이터 없이 재현할 수 있습니다.

```bash
python3.12 -ISB scripts/build_python_upgrade_tool.py --output Autograde-Python-Upgrade-10.49.6-to-10.49.7.zip
```


운영 서버와 분리된 장비에서 [갱신·복귀 통합 시험](../../tests/isolated/test_python_live_upgrade.py)을 실행합니다. 시험은 전환 ZIP을 새로 만들어 별도 폴더에 풀고 그 안의 도구로 갱신과 복귀를 실행합니다. 두 판은 내부 포트 18080–18082를 함께 사용하므로 순서대로 실행하세요. 위 1단계에서 정한 `edition`, `archive`, `pin`과 해당 판의 오프라인 캐시를 사용합니다. 시험 환경에는 Python 3.12 테스트 의존성, Node.js·npm, Nginx와 로컬 Docker의 Python 채점 이미지가 필요합니다. `image`는 해당 장비에 적재한 이미지의 다이제스트가 포함된 전체 참조입니다.

```bash
previous="/srv/releases/R10.49.6/$edition/Autograde-Institution-Python.tar.gz"
case "$edition" in
  standard) previous_pin=a92ea98e88a330a6e540671e2eff72c0ff0fbfdd9a35eb99a6a0f72a0c2de959 ;;
  google)   previous_pin=0536cd5d4b207d00bc8a643dccab9d0f3f5db03cee27b8322176cdc007116450 ;;
esac
read -r -p "로컬 채점 이미지 참조 (이름@sha256:…) > " image
PYTHONPATH="$PWD/src" python3.12 -B -m pytest -q -s \
  tests/isolated/test_python_live_upgrade.py --rehearse-institution-install \
  --upgrade-from-archive "$previous" --upgrade-from-sha256 "$previous_pin" \
  --candidate-archive "$archive" --candidate-sha256 "$pin" \
  --isolated-grading-image "$image"
```

`1 passed`를 확인하세요. 시험은 임시 폴더와 루프백 HTTPS에서 합성 계정을 사용합니다. 두 판 모두 기관 계정으로 로그인합니다. Google 선택판의 실제 Google OAuth 승인과 Classroom API는 별도로 검증해야 합니다. Ubuntu 운영 승인은 해당 기관의 Ubuntu 환경에서 이 시험과 교내 PC 접속 시험을 마친 후에 판단하세요.
