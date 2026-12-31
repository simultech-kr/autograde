# 수업을 유지하며 채점 진행 화면 갱신하기

**기관용 Python 서버 내부 평가판 · 58b007f9d7f6 → 98d4db2c0858**

이미 `98d4db2c0858`을 사용 중이고 로그인 혼잡을 개선하려면 [로그인 개선판 갱신 안내](login-update.md)를 사용하세요. 두 도구의 대상 버전과 ZIP이 다릅니다.

담당자는 같은 장비에서 서버와 Next.js 포털을 함께 바꿀 수 있습니다. 학생의 접수 시각, 답안과 점수를 유지합니다. 문제가 생기면 프로그램만 직전 버전으로 돌릴 수 있습니다. 갱신 뒤에 받은 답안도 남습니다.

## 먼저 설치 방식을 확인하세요

**장비를 교체할 때**는 [같은 설치판으로 수업 서버를 옮기는 절차](relocation.md)를 확인하세요. 버전 갱신과 장비 교체는 각 단계의 백업을 따로 확보하고 순서대로 진행합니다.

| 현재 상태 | 다음 행동 |
| --- | --- |
| 기존 설치의 `deployment.json`, `installation.json`, `source`, `.venv`가 한 폴더에 있음 | 1단계에서 지원되는 버전과 판을 확인하세요. |
| 이미 `98d4db2c0858` 사용 중 | `up-to-date`를 확인하고 멈추세요. 이번 도구로 전환한 기록과 직전 설치본이 있는 경우에만 복귀할 수 있습니다. |
| Git 작업 폴더에서 `autograde-pilot --config …` 실행 중 | 여기서 멈추세요. 기존 배포 절차를 유지하세요. 이 도구는 파일럿 데이터를 기관용 설치로 변환하지 않습니다. |
| 신규 설치 | 새 설치판 폴더에서 **START.html**을 열고 한 판을 선택합니다. 아래 갱신 절차를 건너뜁니다. |

Apple Silicon Mac에서 표준판과 Google 연동판을 각각 시험했습니다. 장비 이전, 판 전환, Google 계정 로그인, IDE 업데이트는 이 절차의 범위 밖입니다. Ubuntu 및 실제 기관 장비에서는 별도 시험이 필요합니다. 외부 서비스에 연결된 운영 장비에는 적용하지 마세요.

## 1. 도구와 설치판 확인

설치 소유자가 새 Bash를 열고 기존 설치 밖에서 실행합니다. 기존 시스템 Python 3.12와 SQLite 3.37 이상, Node.js, npm, Python 패키지와 웹 의존성, 채점 이미지와 Docker가 필요합니다. 첫 두 경로를 실제 위치로 바꾸세요. Google 연동판은 `edition=google`로 바꿉니다. 플러그인을 꺼 둬도 설치판 종류는 바뀌지 않습니다.

```bash
umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
edition=standard
kit="$media/Autograde-Portal-Python-98d4db2c0858"
tool="$kit-Update/Autograde-Update-98d4db2c0858.pyz"
zip="$kit/Autograde-Portal-$edition.zip"
shasum -a 256 "$tool" "$zip"
```

별도로 수령한 지문과 다음 두 파일의 값을 대조합니다. 다르면 실행하지 마세요. 체크섬만으로 발행자를 인증할 수 없습니다.

| 파일 | SHA-256 |
| --- | --- |
| 갱신 도구 | `b70eb666cfea9c9ee5da92ab626c4b5eda841932f9e8d9c4f2f764e8728f4283` |
| 표준판 ZIP | `2c33fa342780ee21a0d323768e593723ffb7ca241b009ab6b4a1e56a03c84c3a` |
| Google 연동판 ZIP | `e701703e5cda3dd10e4b469e1f8500a2958c1fcf913c8794fe2369139cf3377c` |

같은 셸에 다음 함수를 정의합니다. 설치 루트와 도구, ZIP은 링크를 거치지 않는 실제 경로를 사용하세요.

```bash
classroom_update() {
  python3.12 -ISB "$tool" --root "$root" --installer "$zip" "$@"
}
classroom_server() {
  python3.12 -B "$root/source/scripts/deploy/deploy.py" "$@" --profile "$root/deployment.json"
}
classroom_update upgrade-plan
```

`upgrade-available`일 때만 다음으로 진행합니다. `installed_version`은 `58b007f9d7f6`, `requested_version`은 `98d4db2c0858`이어야 합니다. `edition`과 여유 공간도 확인하세요. 새 프로그램과 직전 실행 환경, 백업 및 복원 연습 공간이 함께 필요합니다. 계획 조회에서는 백업을 검사하지 않습니다.

## 2. 수업 중지와 백업

접수를 중지하고 대기·실행 중인 채점이 모두 끝났는지 확인하세요. 외부에서 쓰기 요청이 들어오지 않게 한 뒤 아래 명령을 한 줄씩 실행합니다. 오류가 발생하면 다음 명령을 실행하지 마세요.

```bash
classroom_server stop
classroom_server status
```

`running=false`이면 기존 설치 밖에 새 보호 폴더를 만들어 백업합니다. 기존 설치 원본, 기관 설정, 인증서와 키는 별도 안전한 위치에 보관하세요.

```bash
vault=$(mktemp -d "$HOME/autograde-backup.XXXXXXXX")
classroom_server backup --destination "$vault"
```

백업 응답의 `result.archive`와 `result.sha256`을 별도 대장에 기록합니다. 두 값을 아래 입력창에 순서대로 넣어 복원 연습을 합니다. 백업 파일에서 새로 계산한 지문으로 대장 값을 대체하지 마세요.

```bash
read -r -p '백업 파일의 절대 경로  ' archive
read -r -p '기록한 SHA-256  ' digest
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore \
  "$archive" --sha256 "$digest" --compare-data-root "$root/data"
```

검사가 통과해야 합니다. 이후 수업 자료나 설정이 바뀌거나 다른 백업을 만들었다면 새 백업으로 이 단계를 반복하세요.

## 3. 적용과 확인

```bash
classroom_update upgrade --backup "$archive" --backup-sha256 "$digest"
```

`upgraded`, `installed_version=98d4db2c0858`, `backup_checks=2`, `data_restored=false`를 확인합니다. 갱신 전후에 같은 백업을 대조합니다. 서비스는 중지 상태를 유지합니다.

**서버를 켜기 전에** 2단계의 새 보호 폴더 생성부터 백업과 복원 연습까지 새 버전에서 다시 실행합니다. 통과하면 시험망에서 기존 프록시를 유지하고 기동합니다.

```bash
classroom_server start
classroom_server status
classroom_server check
```

- `internal`과 `https` 검사가 전부 성공해야 합니다. 실패하면 접수를 다시 열지 마세요.
- 모의 학생으로 기존 답안과 점수를 조회합니다. 새 답안을 제출하면 새 접수번호가 먼저 표시되는지 확인합니다.
- 학생은 최신 점수와 이전 최고점을, 교수자는 제출 원본과 최신·최고점 기준 내보내기를 대조합니다. 모의 과제에서만 재제출하세요.

## 4. 복귀가 필요할 때

수업을 중지하고 `classroom_update rollback-plan`을 실행합니다. `rollback-available`과 직전 버전을 확인하세요. **현재 버전에서 복귀 직전에** 2단계의 백업과 복원 연습을 다시 수행해 `archive`와 `digest`를 갱신합니다. 같은 갱신 도구와 같은 새 버전 ZIP을 사용합니다.

```bash
classroom_update rollback --backup "$archive" --backup-sha256 "$digest"
```

`rolled-back`, `installed_version=58b007f9d7f6`, `backup_checks=2`, `data_restored=false`를 확인합니다. 복귀 후에도 새 백업과 복원 연습을 거쳐 3단계의 기동 및 점수 확인을 반복합니다. 갱신 이후 받은 제출물까지 확인하세요.

## 5. 작업이 중단된 경우

| 현상 | 조치 |
| --- | --- |
| 설치판·원본 불일치 | 해당 장비에 설치했던 판과 ZIP 지문을 다시 확인합니다. 설치 기록을 편집하지 마세요. |
| 백업 불일치 | 서비스가 중지됐는지 확인합니다. 새 백업과 복원 연습을 마치고 계획을 다시 확인합니다. |
| 빌드 실패 후 기존 버전 복구 안내 | 계획을 다시 조회해 설치 버전을 확인합니다. 의존성, 실행 도구와 여유 공간을 점검합니다. |
| 중단 기록이 남아 있음 | 기존 전환과 하위 빌드 작업까지 완전히 멈췄는지 확인합니다. 같은 도구로 `classroom_update recover-upgrade`를 실행하고 `upgrade-plan`을 다시 확인합니다. |
| 복구 실패 또는 현재 버전 불명 | 서비스 중지 상태를 유지하고 전환 기록과 백업을 보존합니다. 수동으로 설치 폴더나 DB를 바꾸지 마세요. |

`previous-restored`는 전환 시작 시점의 프로그램을 복구했다는 뜻입니다. `switch-completed`는 이미 확정한 변경을 유지합니다. 두 경우 모두 새 백업과 복원 연습, 점수 대조를 마친 후에만 수업을 재개하세요. `releases`의 직전 실행 환경과 운영 백업은 임시 빌드 정리 대상에서 제외합니다.
