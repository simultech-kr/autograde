# 기관 평가판의 채점 복구 기능 갱신

**신규 설치**는 `Autograde-Portal-Python-08ca712571a0/START.html`에서 시작합니다. **기존 서버**는 아래 표에서 먼저 사용 중인 판을 확인하세요. 설치 ZIP과 백업에는 교수자 전용 자료가 있어 학생에게 배포하지 않습니다.

새 Ubuntu 시험 서버는 [CPU와 로그인 방식별 수령 안내](ubuntu-handoff.md)로 시작합니다. 갱신·복귀는 [Mac](../testing/recovery-progress.md)과 [Ubuntu 24.04 ARM64 가상 서버](../testing/ubuntu-recovery.md)에서 같은 판으로 시험했습니다. Intel·AMD 장비는 해당 장비에서 갱신과 복원 시험을 별도로 마친 후 적용하세요.

| 설치 상태 | 진행 방법 |
| --- | --- |
| 기관 설치판 `d833beb51633` | 같은 판을 유지하며 아래 순서로 `08ca712571a0`으로 갱신합니다. |
| 기관 설치판 `08ca712571a0` | [교수자 안내](recovery-progress.md)를 사용합니다. 아래 도구로 갱신한 이력과 직전 환경이 남아 있다면 복귀할 수 있습니다. |
| 다른 버전 또는 Git·파일럿에서 직접 실행 | 이 도구를 사용하지 않습니다. 서로 다른 갱신 도구를 연달아 실행하는 경로는 검증하지 않았습니다. |

## 준비와 계획 조회

인터넷이 없는 장비에서는 `Autograde-Portal-Python-08ca712571a0-Update/START.html`을 엽니다. 판을 선택하면 해당 ZIP의 파일명과 예상 지문을 확인할 수 있습니다. **교수자 안내**는 수업 중 채점 중단을 다루고 **갱신 중단 복구**는 프로그램 교체 중단을 다룹니다.

Mac 시험 장비에서 기존 설치 소유자 계정으로 Bash를 엽니다. 서버 밖에 Python 3.12, Node.js와 npm, 채점용 이미지와 의존성, 두 판의 원본 및 새 갱신 도구를 준비합니다. 기존 서버의 설치 위치와 매체 경로를 입력합니다. Google 연동판은 `edition=google`로 설정합니다. Google 로그인이 현재 꺼져 있어도 설치한 판을 그대로 사용합니다.

```bash
umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
edition=standard
kit="$media/Autograde-Portal-Python-08ca712571a0"
tool="$kit-Update/Autograde-Update-08ca712571a0.pyz"
zip="$kit/Autograde-Portal-$edition.zip"
shasum -a 256 "$tool" "$zip"
```

[예상 지문](../testing/recovery-progress.md#원본-파일)을 별도의 신뢰 경로로 받아 비교합니다. 다르면 실행하지 않습니다. 같은 창에서 다음 명령을 사용합니다.

```bash
portal_update() {
  python3.12 -ISB "$tool" --root "$root" --installer "$zip" "$@"
}
course_server() {
  python3.12 -B "$root/source/scripts/deploy/deploy.py" "$@" --profile "$root/deployment.json"
}
portal_update upgrade-plan
```

`upgrade-available`, `installed_version=d833beb51633`, `requested_version=08ca712571a0`과 설치판을 대조합니다. 기존 프로그램과 새 빌드, 백업 및 복원 사본을 동시에 저장할 공간이 필요합니다. 모든 단계에서 오류가 나면 다음 명령을 멈춥니다.

## 중지와 백업

시험망에서 신규 접수를 막고 처리 중인 채점과 자료 쓰기가 끝나면 서버를 멈춥니다. `running=false`를 확인합니다.

```bash
course_server stop && course_server status
```

**백업과 복원 연습**은 아래 두 명령 묶음입니다. 매번 새 폴더를 쓰고 출력된 `archive`와 `sha256`을 입력합니다.

```bash
vault=$(mktemp -d "$HOME/autograde-backup.XXXXXXXX") &&
  course_server backup --destination "$vault"
```

```bash
read -r -p '백업 파일의 절대 경로  ' archive &&
  read -r -p '기록한 SHA-256  ' digest &&
  "$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore \
    "$archive" --sha256 "$digest" --compare-data-root "$root/data"
```

복원 연습을 통과한 뒤 수업 자료가 변경되거나 더 최근 백업이 생기면 이 절차를 다시 진행하세요.

## 갱신과 확인

```bash
portal_update upgrade --backup "$archive" --backup-sha256 "$digest"
```

`upgraded`, `installed_version=08ca712571a0`, `backup_checks=2`, `data_restored=false`를 확인합니다. 백업은 대조용이며 현재 수업 자료를 유지합니다. **새로 설치된 판에서 백업과 복원 연습을 다시 수행**한 다음 시험망에서 기동합니다.

```bash
course_server start && course_server status && course_server check
```

- 내부 경로와 HTTPS에서 웹·API·Next.js가 열리는지 확인합니다. 모의 학생으로 기존 점수와 답안을 조회하고 재제출합니다. 교수자의 최신·최고점 내보내기와 원본을 대조합니다.
- 중단 건이 있으면 [원래 접수로 복구](recovery-progress.md)합니다. 중단도 복구 이력도 없는 수업에서는 수업 개요에 복구 링크가 나타나지 않습니다. 실제 수업 서버에서 장애를 유발하지 마세요.
- 시험 기록과 기관 점검 결과를 검토하고 담당자가 승인한 뒤에만 사용 범위를 넓힙니다.

## 복귀와 중단 대응

같은 도구와 **새 버전 ZIP**으로 `portal_update rollback-plan`을 확인합니다. `rollback-available`과 `requested_version=d833beb51633`을 확인한 뒤 [중지와 백업](#중지와-백업)을 현재 자료로 다시 진행합니다. 갱신 전 백업을 지정하지 마세요.

```bash
portal_update rollback --backup "$archive" --backup-sha256 "$digest"
```

`rolled-back`, `installed_version=d833beb51633`, `backup_checks=2`, `data_restored=false`를 확인합니다. 돌아간 판에서도 새 백업과 복원 연습을 거쳐 기동한 뒤 갱신 이후 제출된 답안, 최신 점수와 최고점을 대조합니다. 직전 프로그램에서는 새 복구 진행 화면을 사용할 수 없습니다.

전환 도중 중단됐다면 이전 프로세스와 서버가 종료된 것을 확인한 뒤 다음 명령으로 복구하고 현재 버전을 대조합니다.

```bash
portal_update recover-upgrade && portal_update upgrade-plan
```

버전이 확인되지 않으면 중지 상태를 유지하세요. 전환 기록, 직전 실행 환경과 백업은 자동 청소 대상에서 제외합니다.
