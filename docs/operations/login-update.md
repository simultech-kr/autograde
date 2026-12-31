# 기존 수업에 로그인 혼잡 개선판 적용하기

**기관용 Python 수업 평가판 · 같은 장비에서 `98d4db2c0858` → `d833beb51633`**

[학생·교수자 안내](login-pressure.md) · [기관 현장 점검표](ubuntu-login-update.md) · [Mac 시험](../testing/login-update.md) · [Ubuntu 시험](../testing/ubuntu-login-update.md) · [중간 파일 관리](build-storage.md)

기존 답안과 점수를 유지하면서 웹 포털과 채점 서버 프로그램을 함께 갱신합니다. 인증이 밀릴 때 남은 대기 시간을 보여 주고, 학번별 시도 제한과 서버 혼잡을 구분합니다. 복귀하면 종전 프로그램이 다시 실행됩니다. 새로 접수한 과제도 남습니다.

## 어느 절차를 선택하나요

| 현재 상태 | 선택 |
| --- | --- |
| 처음 설치 | `Autograde-Portal-Python-d833beb51633/START.html`에서 설치판을 선택합니다. |
| `98d4db2c0858` 기관 설치 | 같은 판의 새 ZIP과 `Autograde-Portal-Python-d833beb51633-Update/START.html`을 준비합니다. 이 문서의 다음 절차를 사용하세요. |
| 이미 `d833beb51633` | 계획 조회 결과가 `up-to-date`이면 마칩니다. 복귀하려면 이 도구로 갱신한 기록과 보존된 직전 실행 환경이 필요합니다. |
| `58b007f9d7f6` | [직전 단계](progress-update.md)만 별도로 지원합니다. 두 단계 연속 갱신은 검증하지 않았습니다. |
| 전산실에서 장비까지 변경 | [같은 버전 서버 간 이전](relocation.md)을 먼저 따로 검토하세요. 이전 전용 도구가 지원하는 판은 `98d4db2c0858`입니다. |
| `autograde-pilot --config …`로 직접 실행하거나 Git에서 운영 | 여기서 중단합니다. 이 갱신 도구로 기관용 설치로 변환할 수 없습니다. |

별도 시험 장비에서 담당자가 먼저 검증하세요. 외부 학생 접속을 열기 전까지 신청·등록·제출 등 쓰기를 막고, 설치 원본과 설정, 인증서, 키, 백업을 보호하세요. 표준판과 Google 연동판 간 전환은 지원하지 않습니다. Google 기능을 꺼 놓았더라도 원래 설치한 판을 사용합니다.

## 1. 버전 확인

인터넷에 연결하지 않고도 갱신 도구 폴더의 **START.html**에서 순서와 명령을 볼 수 있습니다. 설치 의존성은 별도로 준비해야 합니다. 설치 소유자 계정에서 Bash를 열고 Python 3.12와 SQLite 3.37 이상, Node.js·npm, 채점용 Docker 이미지, Python과 웹 의존성을 확인하세요. 설치 루트에 `installation.json`, `deployment.json`, `source`, `.venv`가 모두 있어야 합니다.

아래 두 경로는 실제 경로로 바꿉니다. Google 연동판은 `edition=google`로 바꾸세요. 설치 루트 밖에 도구, ZIP, 시스템 Python, 임시 위치를 둡니다. 공백이 있는 경로도 따옴표를 유지합니다.

```bash
umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
edition=standard
kit="$media/Autograde-Portal-Python-d833beb51633"
tool="$kit-Update/Autograde-Update-d833beb51633.pyz"
zip="$kit/Autograde-Portal-$edition.zip"
shasum -a 256 "$tool" "$zip"
```

[도구와 판별 ZIP의 지문](../testing/login-update.md#원본-파일)을 별도 신뢰 경로로 받아 대조하세요. 다르면 실행하지 마세요. 같은 창에서 다음 두 함수를 정의합니다.

```bash
classroom_update() {
  python3.12 -ISB "$tool" --root "$root" --installer "$zip" "$@"
}
classroom_server() {
  python3.12 -B "$root/source/scripts/deploy/deploy.py" "$@" --profile "$root/deployment.json"
}
classroom_update upgrade-plan
```

`upgrade-available`, `installed_version=98d4db2c0858`, `requested_version=d833beb51633`과 설치판이 맞아야 합니다. 계획의 `free_bytes`는 현재 남은 용량입니다. 기존 실행 환경과 새 빌드, 백업과 임시 복원본을 동시에 둘 공간을 확인하세요. 명령 하나라도 실패하면 다음 명령을 실행하지 마세요.

## 2. 중지 및 백업

신규 접수를 막은 뒤 대기·실행 중인 채점이 끝날 때까지 기다립니다. 중지 명령 후 `running=false`를 확인하세요.

```bash
classroom_server stop && classroom_server status
```

중지된 현재 판에서 별도 폴더로 백업합니다. 출력된 `archive`와 `sha256`을 아래 질문에 입력해 현재 수업 저장소와 복원 연습 결과를 대조합니다.

```bash
vault=$(mktemp -d "$HOME/autograde-backup.XXXXXXXX") &&
  classroom_server backup --destination "$vault"
```

```bash
read -r -p '백업 파일의 절대 경로  ' archive &&
  read -r -p '기록한 SHA-256  ' digest &&
  "$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore \
    "$archive" --sha256 "$digest" --compare-data-root "$root/data"
```

복원 연습에 성공해야 합니다. 더 최근에 백업하거나 자료가 바뀌면 최신 백업으로 연습부터 다시 진행하세요.

## 3. 갱신 및 확인

```bash
classroom_update upgrade --backup "$archive" --backup-sha256 "$digest"
```

`upgraded`, `installed_version=d833beb51633`, `backup_checks=2`, `data_restored=false`를 확인합니다. 백업은 자료가 보존됐는지 대조하는 데 사용합니다. 서버는 계속 중지된 상태입니다.

**바뀐 버전에서 2단계의 새 백업과 복원 연습을 다시 수행한 후** 기존 프록시를 유지한 채 시험망에서 시작합니다.

```bash
classroom_server start && classroom_server status && classroom_server check
```

1. `internal`과 `https`의 웹·API·포털 항목이 모두 정상인지 확인합니다.
2. 모의 학생으로 기존 과제를 열고 원본을 내려받습니다. 운영 권한이 있는 계정으로 **서버·실습실 운영 → 웹·IDE 요청 처리 → 학생 포털 로그인**에서 성공 건수 증가를 확인합니다.
3. 모의 과제에 다시 제출하고 접수번호, 최신 점수, 이전 최고점과 코드 원본을 확인합니다. 교수자의 최신·최고점 내보내기와 대조합니다. 불일치가 있으면 쓰기를 계속 막고 복귀 여부를 결정합니다.

## 4. 직전 프로그램으로 복귀

동일한 갱신 도구와 **새 판 ZIP**을 계속 사용합니다. 외부 쓰기를 막고 채점을 마친 뒤 서비스를 중지합니다. `classroom_update rollback-plan`에서 `rollback-available`과 `requested_version=98d4db2c0858`을 확인하세요. 다시 2단계에서 **갱신판의 현재 자료로 새 백업과 복원 연습**을 수행합니다. 갱신 전에 만든 백업을 재사용하지 마세요.

```bash
classroom_update rollback --backup "$archive" --backup-sha256 "$digest"
```

`rolled-back`, `installed_version=98d4db2c0858`, `backup_checks=2`, `data_restored=false`를 확인합니다. 복귀한 판에서 새 백업과 복원 연습을 마치고 3단계의 기동과 수업 확인을 반복하세요. 갱신 뒤 제출한 답안도 확인합니다. 복귀 후에는 새 로그인 통계가 사라지며 종전의 인증 혼잡 문제가 다시 발생할 수 있습니다.

## 5. 도중에 중단된 경우

전환 작업과 하위 빌드가 실제로 종료됐는지 먼저 확인하세요. 화면이 잠시 응답하지 않는 동안 중복 실행하지 마세요. 전환 도중 중단 기록이 남아 있고 서버가 멈춘 상태라면 같은 도구로 실행합니다.

```bash
classroom_update recover-upgrade && classroom_update upgrade-plan
```

| 결과 | 의미 |
| --- | --- |
| `previous-restored` | 중단된 작업을 시작하기 전 프로그램을 복구했습니다. |
| `switch-completed` | 이미 확정된 프로그램을 유지했습니다. |
| `no-pending-upgrade` | 미완료 전환 기록이 없습니다. |

설치된 버전을 확인한 뒤 백업과 복원 연습, 기동, 점수 검증을 반복하세요. 복구가 실패하거나 버전을 확인할 수 없으면 중지 상태를 유지합니다. 전환 기록과 설치 설정, 보존된 실행 환경, 수업 데이터와 백업은 직접 지우거나 수정하지 마세요.
