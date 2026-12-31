# Ubuntu 24.04 공용 실습실 서버 갱신 점검표

[x86-64 갱신과 복구 시험](../testing/ubuntu-seat-x86.md) · [새 서버에 설치하는 경우](ubuntu-seat-intake.md)

**같은 시험 서버에서 `f4ae05bfd427`을 `2dd0e0b5835f`로 갱신한 뒤, 이전 프로그램으로 돌아가도 새 제출물이 남는지 확인합니다.** 운영망과 분리한 장비와 모의 수업을 사용하세요. 기존 기관 설치판의 표준판과 Google 연동판은 각각 같은 판으로만 전환합니다. Git 작업 폴더와 `autograde-pilot`으로 실행하는 서버는 대상에서 제외합니다.

[공통 전환 순서와 완료 기준](portal-seat-update.md#전산-담당자-절차) · [원본 파일 지문](../testing/assets/seat149/media.sha256) · [좌석 교대 점검표](portal-seat-check.md#수업-전-5분-점검) · [Ubuntu ARM64 검증 기록](../testing/ubuntu-seat-update.md)

## 1. 오프라인 준비

설치 소유자의 일반 계정으로 설치 폴더 밖에서 Bash를 엽니다. 동봉한 `Autograde-Portal-Update-2dd0e0b5835f/START.html`의 1단계는 Mac을 기준으로 작성했습니다. Ubuntu에서는 아래 경로와 의존성을 준비하고 같은 창에서 2단계부터 공통 명령을 사용하세요.

- `root`는 `deployment.json`과 `installation.json`이 있는 실제 절대 경로입니다. 설치 폴더 밖에 원본, 시스템 Python, 임시 경로, 백업 공간을 둡니다. 설치한 판에 맞춰 `edition`을 `standard` 또는 `google`로 지정하세요.
- **오프라인 빌드에 필요한 의존성을 먼저 준비하세요.** 장비의 CPU와 Python에 맞는 wheel 파일, 웹 의존성 잠금 파일에 맞는 npm 캐시, 승인된 채점 이미지가 필요합니다. 아래 `cache`는 설치 계정 전용 작업 사본입니다. `wheels/`와 `npm/_cacache/`를 포함해야 합니다.

```bash
umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
cache="$HOME/autograde-cache-work"
edition=standard
tool="$media/Autograde-Portal-Update-2dd0e0b5835f/Autograde-Update-2dd0e0b5835f.pyz"
zip="$media/Autograde-Portal-Review-2dd0e0b5835f/candidate/portal/Autograde-Portal-$edition.zip"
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

`설치 기록과 캐시 경로 확인 완료`가 표시되는지 확인합니다. 별도 경로로 승인받은 두 지문, Python 3.12와 SQLite 3.37 이상, Node.js 24.15 이상인 24 계열 또는 26 계열 정식판, 로컬 Docker와 지정 이미지가 모두 맞아야 합니다. 캐시 경로 확인은 패키지 누락까지 검사하지 않습니다. 시험 서버에서 먼저 전체 갱신을 완료하세요. 기존 실행 환경을 보존하면서 새 빌드, 백업과 복원 연습을 진행할 여유 공간도 확인합니다.

```bash
export PIP_CONFIG_FILE=/dev/null PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export PIP_FIND_LINKS="$(python3.12 -ISB -c 'from pathlib import Path
import sys
print(Path(sys.argv[1]).as_uri())' "$cache/wheels")"
export PIP_NO_CACHE_DIR=1
export npm_config_cache="$cache/npm" npm_config_offline=true
export npm_config_userconfig=/dev/null NEXT_TELEMETRY_DISABLED=1
```

## 2. 중지부터 수업 확인까지

| 순서 | Ubuntu에서 확인할 사항 |
| --- | --- |
| 계획 | `START.html`의 **2. 변경 없이 계획 확인**에서 두 Bash 함수를 정의하고 `classroom_update upgrade-plan`의 현재 버전, 요청 버전, 판과 `upgrade-available`을 대조합니다. |
| 중지 | 신규 접수를 막고 제출·채점 완료 후 학생이 로그아웃하고 모든 탭과 IDE를 닫습니다. 수동 실행은 안내서 3단계로 중지합니다. systemd 등에서 관리 중이면 전산 담당자가 해당 인스턴스의 재시작을 막고 중지합니다. 두 방식 모두 `classroom_server status`에서 `running=false`를 확인해야 합니다. |
| 백업과 전환 | 안내서 **3. 서비스 중지와 새 백업**부터 **4. 프로그램 갱신**까지 진행합니다. 갱신 후에도 중지 상태에서 새 백업을 만들고 복원 연습을 반복하세요. `releases`, 설치 기록, 전환 기록과 백업을 보존합니다. |
| 프록시와 기동 | 5단계에서 기존 Nginx의 세션·조회·로그아웃 제한을 검토합니다. 6단계에서 수동 실행 또는 기관이 이 버전에 승인한 서비스 관리자 한 가지만 사용합니다. 두 방식으로 중복 기동하지 마세요. `classroom_server check`의 `internal`과 `https`가 모두 통과해야 합니다. |
| 수업 확인 | 모의 학생 A가 100점 답안을 60점으로 재제출합니다. 최신 60점과 이전 최고 100점, 서로 다른 두 접수번호를 확인합니다. 같은 자리에서 B가 로그인했을 때 이전 탭에 A의 자료가 보이면 좌석 사용을 중단합니다. |

## 3. 복귀와 중단 대응

[복귀와 중단 복구](portal-seat-update.md#복귀와-중단-복구)에 따라 같은 도구와 **새 판 ZIP**을 유지합니다. 복귀 시에도 접수를 막고 위와 같은 방식으로 중지하세요. `rollback-plan` 확인 후 **재제출을 포함한 최신 백업**으로 복원 연습을 마치고 복귀합니다. 복귀 후에도 두 접수번호와 점수를 대조합니다. 직전 판에서는 공용 좌석을 다시 열지 마세요.

패키지 누락이나 전환 중단 시 자동 재시작을 보류하고 원본과 작업 기록을 유지하세요. **전환 중단으로 설치 폴더에 `source`가 보이지 않아도 폴더를 새로 만들지 마세요.** 자동 재시작과 갱신 작업이 모두 멈췄는지 확인합니다. 기존 Bash 창에서 아래 명령을 사용합니다. 새 창이라면 1단계 변수와 2단계 함수 정의를 다시 입력한 뒤 복구부터 진행합니다.

```bash
classroom_update recover-upgrade && classroom_update upgrade-plan
```

| 복구 응답 | 확인할 사항 |
| --- | --- |
| `previous-restored` | 전환 직전 버전이 돌아왔습니다. 설치 경로, 버전, 설정과 접수 건수를 대조하세요. |
| `switch-completed` | 이미 확정된 전환을 유지했습니다. 전환 목적지의 버전과 같은지 확인합니다. |
| `no-pending-upgrade` | 남은 전환 기록이 없습니다. 현재 설치판과 기동 전 점검을 확인하세요. |
| 오류 또는 기대한 버전과 다름 | 서비스를 계속 중지하고 백업, 설치·전환 기록을 보존한 뒤 담당자에게 문의하세요. |

복구 후에도 기동 전에 새 백업과 복원 연습을 마치세요. 점검 결과표에는 CPU, 판, 전환 전후 버전, 접수 건수, 결과와 실패 단계만 남깁니다. 실제 장비의 재부팅, 기관 프록시, Google 로그인과 Classroom 연결은 해당 환경에서 별도로 확인하세요.
