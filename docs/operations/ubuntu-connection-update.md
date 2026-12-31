# Ubuntu 24.04에서 수업 서버 갱신과 복귀

**진단판을 받은 경우** · [오류 코드와 복구 절차](assisted-update.md)를 따르세요. 이 페이지의 기존 도구와 파일명이 같아도 지문이 다릅니다. 두 안내서의 명령을 섞지 마세요.

[설치판을 선택하고 단계별 명령 보기](../guide/ubuntu-update-6927bcf50145.html) · [시험 결과](../testing/ubuntu-connection-update.md)

교내 시험 서버의 설치 담당자가 사용합니다. 현재 서버가 기관 설치판 `7b9bba1fb0d4`이고 같은 장비에서 `6927bcf50145`로 전환할 때만 적용합니다. **Git으로 운영 중인 파일럿, 설치 폴더가 다른 서버, 표준판과 Google 연동판 사이의 전환은 대상에서 제외합니다.** [검증 범위](../testing/ubuntu-connection-update.md)와 [기관 인수 전 확인 사항](commercial-readiness.md)을 먼저 확인하세요.

**AMD64 도입 시 주의** · 에뮬레이션 첫 시험에서 갱신이 중단된 원인은 확인되지 않았습니다. 같은 설치 파일로 두 판의 재시험은 통과했습니다. [실패 기록과 후속 시험](../testing/ubuntu-connection-update.md#amd64-재시험-경위)을 검토하고 기관의 실제 장비에서 복원 연습과 갱신을 모두 완료한 뒤 도입을 결정하세요.

## 갱신 전 확인

오프라인 화면에서 1~2단계를 완료했다면 아래 명령을 반복할 필요가 없습니다. 직접 진행하는 경우 설치 소유자 계정의 Bash에서 실행합니다. 아래 세 경로를 실제 절대 경로로 변경하세요. 설치 계정 전용 캐시 사본을 사용하세요. `media`에는 `Autograde-Portal-Update-6927bcf50145`와 `Autograde-Portal-Review-6927bcf50145` 폴더를, `cache`에는 승인한 Python wheel과 npm 캐시를 둡니다. `edition`은 기존 설치판에 따라 `standard` 또는 `google`을 입력합니다. 현재 Google 로그인 사용 여부와는 별개입니다.

```bash
umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
cache="$HOME/autograde-cache"
edition=standard
tool="$media/Autograde-Portal-Update-6927bcf50145/Autograde-Update-6927bcf50145.pyz"
zip="$media/Autograde-Portal-Review-6927bcf50145/candidate/portal/Autograde-Portal-$edition.zip"
sha256sum "$tool" "$zip"
test -s "$root/deployment.json" && test -s "$root/installation.json" &&
  test -d "$cache/wheels" && test -d "$cache/npm/_cacache" &&
  printf '%s\n' '설치 기록과 캐시 경로 확인 완료'
dpkg --print-architecture
python3.12 -ISB -c 'import ensurepip, sqlite3, venv, sys
print(sys.version, sqlite3.sqlite_version, ensurepip.version())'
node --version && npm --version && git --version
docker version && docker image ls --digests
df -h "$root" "$HOME" "${TMPDIR:-/tmp}"
```

두 지문을 [검토판의 지문 표](portal-connection-update.md#전산-담당자-절차) 및 별도 전달받은 값과 대조하세요. 설치 경로와 캐시 확인, Python 3.12, SQLite 3.37 이상, CPU에 맞는 Node.js와 채점 이미지, 백업·새 빌드·복원 연습을 함께 보관할 여유 공간이 필요합니다. 검증한 도구 버전은 [시험 기록](../testing/ubuntu-connection-update.md)에 있습니다. 같은 장비에서 빌드에 실패하면 작업을 멈추고 패키지와 로그를 확인하세요.

## 수업 중단과 전환

다음 명령은 해당 Bash 창에서만 설치용 캐시를 선택합니다. 이 창을 유지하세요.

```bash
export PIP_CONFIG_FILE=/dev/null PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export PIP_FIND_LINKS="$(python3.12 -ISB -c 'from pathlib import Path
import sys
print(Path(sys.argv[1]).as_uri())' "$cache/wheels")"
export PIP_NO_CACHE_DIR=1
export npm_config_cache="$cache/npm" npm_config_offline=true
export npm_config_userconfig=/dev/null NEXT_TELEMETRY_DISABLED=1
classroom_update() {
  python3.12 -ISB "$tool" --root "$root" --installer "$zip" "$@"
}
classroom_server() {
  python3.12 -B "$root/source/scripts/deploy/deploy.py" "$@" --profile "$root/deployment.json"
}
classroom_update upgrade-plan
```

Ubuntu에서는 [Ubuntu 전용 오프라인 안내](../guide/ubuntu-update-6927bcf50145.html)를 브라우저로 열어 백업·복원 연습과 갱신 명령을 확인하세요. 위 명령을 실행했다면 안내 3단계부터 이어서 진행합니다. 도구 폴더의 `START.html`은 Mac용입니다. 명령은 각 단계의 결과를 확인한 뒤 하나씩 실행합니다.

1. `upgrade-available`, 현재 버전 `7b9bba1fb0d4`, 요청 버전 `6927bcf50145`와 설치판이 일치해야 합니다. `up-to-date`이면 다시 전환하지 않습니다.
2. 학생에게 저장과 IDE 종료를 안내하고 신규 제출을 막습니다. 채점 대기가 끝나면 서비스 관리자의 자동 재시작을 일시 중지하고 해당 인스턴스를 중지합니다. 직접 실행 중인 경우에만 `classroom_server stop`을 사용합니다. `classroom_server status`에서 `running=false`를 확인합니다.
3. **중지와 백업**에서 서버 설치 경로 외부에 새 백업을 만들고 복원 연습을 완료합니다. 백업 뒤 데이터가 변경되면 백업부터 다시 시작합니다. 운영 설정과 인증서·키도 별도로 보존하세요.
4. **갱신**에서 확인 후 명령을 실행합니다. `upgraded`와 `backup_checks=2`가 표시되면 제출 접수, 개인별 자료와 보고서 버전 수를 대조합니다. 이 시점에도 서버는 중지 상태여야 합니다. 새 판에서 백업과 복원 연습을 반복합니다.
5. 현재 Nginx 설정을 유지하고 제한된 시험망에서 이전에 사용하던 방식 한 가지로만 기동합니다. `classroom_server check`의 `internal`과 `https`, 실제 사용 주소의 웹·IDE 연결을 확인합니다.

## 다시 수업을 열기 전

| 담당 | 모의 수업에서 확인할 항목 |
| --- | --- |
| 교수자 | 100점 답안을 60점으로 재제출한 학생에게 최신 60점과 이전 최고 100점이 보이고 두 제출본을 받을 수 있습니다. 반대 순서로 제출한 학생도 확인합니다. |
| 학생 | 개인 자료와 보고서가 본인 것인지 확인합니다. 웹에서 시험용 IDE 연결을 해제하면 해당 IDE에서 조회·토큰 갱신이 중지되고 새 수령 절차가 필요합니다. |
| 전산 담당자 | 이전 세션이 재사용되지 않고 다른 학생의 자료가 보이지 않는지 확인합니다. Google 연동판에서는 별도 시험 계정으로 로그인과 Classroom 연결 종료를 각각 점검합니다. |

실패하면 학생 접수를 닫은 상태로 유지합니다. `rollback-plan` 확인 후 **갱신 이후 제출까지 포함한 새 백업**과 복원 연습을 거쳐 [직전 판 복귀](portal-connection-update.md#복귀와-중단-복구)를 진행합니다. 직전 판에는 웹에서 IDE 연결을 끊는 기능이 없어 공용 좌석 재개 전 별도 조치가 필요합니다.

전환이 중단되면 프로그램과 자동 재시작이 모두 멈췄는지 확인합니다. `source` 폴더가 사라져도 직접 만들지 마세요. 기존 도구와 새 ZIP을 유지하고 아래 명령을 실행합니다.

```bash
classroom_update recover-upgrade && classroom_update upgrade-plan
```

`previous-restored`면 직전 프로그램, `switch-completed`면 전환 대상이 유지됩니다. 처리할 작업이 없다는 응답만으로 수업을 재개하지 마세요. 설치 기록, 설정, 접수 건수와 점수를 확인하세요. 시험 자동 정리는 서버의 복귀용 파일, 수업 DB, 백업에 적용하지 않습니다.
