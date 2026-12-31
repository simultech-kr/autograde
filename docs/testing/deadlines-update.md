# 학생별 마감판으로 기존 수업 서버 갱신

2026년 12월 31일 · 기관 평가용 · [교수자용 화면](../operations/individual-deadlines.md) · [설치본과 기능 시험](individual-deadlines.md) · [출하 전 확인 사항](../operations/commercial-readiness.md)

**대상은 `3405e7cc80d5`에서 `3d1ca87cd4ba`로 갱신하는 Python 기관 설치본입니다.** 표준판은 표준판으로, Google 연동판은 Google 연동판으로 진행합니다. Git 파일럿, 빈 서버의 신규 설치, 두 판 사이의 변환에는 사용할 수 없습니다.

## 전산 담당자가 준비할 것

1. `Autograde-Portal-Maintenance-3d1ca87cd4ba.zip`을 풀고 그 폴더 옆에 `Autograde-Portal-Review-3d1ca87cd4ba`를 둡니다. `candidate/portal/`에서 선택할 설치 파일은 `Autograde-Portal-standard.zip` 또는 `Autograde-Portal-google.zip`입니다. 이 설치 ZIP은 압축을 유지합니다.
2. Mac은 `Mac.html`, Ubuntu는 `START.html`을 열고 현재 판을 선택합니다. 설치 소유자 계정으로 Bash에서 경로, Python 3.12, 기존 채점 이미지, 해당 OS와 CPU의 Python·npm 오프라인 캐시를 확인하세요. 별도 경로로 받은 지문으로 도구와 ZIP을 확인합니다.
3. `upgrade-plan`으로 같은 판의 갱신인지 확인합니다. 제출과 채점이 모두 끝나면 자동 재시작과 서버를 중지합니다. 최신 외부 백업과 복원 연습을 완료하고 백업 파일과 지문을 보관합니다.
4. `upgrade` 실행 후 `upgraded`, `backup_checks=2`, `migration_rehearsal.verified=true`, `data_changed=false`를 확인합니다. 이 시점의 실제 DB는 28입니다. 프로그램 교체 전후 두 번의 백업 대조와 DB 복제본의 이전·재시작 검사가 끝난 상태입니다.
5. 학생 접속을 닫아 둔 상태로 새 서버를 처음 실행해 실제 DB에 29를 적용합니다. 포털·IDE의 제출 이력, 점수, 미공개 성적표, 보고서와 개인 마감을 대조합니다. 새 백업과 복원 연습을 마치고 재시작해 확인한 뒤 시험 접수를 엽니다.

갱신 ZIP SHA-256은 `929ab822bdd1945561f21bf8a1ce63cec1a523d128b2a9bc839d7b69c5739877`입니다. 프로그램 지문은 아래 `--verify`의 `updater_sha256` 결과와도 대조할 수 있습니다. 실물 학교 장비, 발행자 서명과 등록된 Google 계정은 아직 검증 범위 밖입니다.

## 중단했을 때

서버가 멈춰 있고 이전 작업이 끝났음을 확인합니다. 갱신 도구와 같은 판의 설치 ZIP을 사용해 `recover-upgrade`를 실행하고 `upgrade-plan`으로 다시 확인합니다.

| 결과 | 다음 행동 |
| --- | --- |
| `previous-restored` | 전환 확정 전에 중단돼 구판 프로그램을 복원했습니다. 오류 원인부터 확인하고 최신 백업과 설치 상태를 대조합니다. |
| `switch-completed` | 새 프로그램 전환이 확정됐습니다. 첫 기동과 검증 단계부터 확인합니다. |
| `no-pending-upgrade` | 남은 전환 기록이 없습니다. 현재 판과 실제 서비스 기동 상태를 따로 확인합니다. |
| `up-to-date` | 프로그램이 일치합니다. 첫 기동을 하지 않았다면 DB는 여전히 28일 수 있습니다. |
| `UPD-SCHEMA` 또는 상태 불명 | 쓰기를 중지하고 DB, 설치 기록, 전환 기록과 백업을 보존하세요. 명단 재등록이나 DB 수동 편집은 피합니다. |

`installation.json`의 교체가 프로그램 전환의 확정 시점입니다. **스키마 29로 이전한 DB는 구판으로 열 수 없습니다.** 전환 중단 복구는 DB를 되감지 않습니다. 이전 백업을 복원하면 그 이후의 제출이 누락될 수 있으므로 최신 상태를 보존하고 별도 장비에서 데이터 차이를 먼저 확인합니다.

## 실제 시험과 한계

| 항목 | 확인한 결과 |
| --- | --- |
| [표준판](assets/grade209/standard.json) · [Google 연동판](assets/grade209/google.json) | Apple Silicon Mac에서 한 판씩 실제 설치하고 합성 수업을 열었습니다. 각 판에서 두 채점 작업자와 내부·로컬 HTTPS 8개 경로를 첫 실행, 갱신, 재시작 때 확인했습니다. |
| 갱신과 재시작 | 오래된 백업을 거절했습니다. 갱신 직후 두 판 모두 44개 파일과 기존 DB 상태를 유지했고 첫 기동에서 29로 이전했습니다. 재시작 후에도 같은 이전 기록이 유지됐습니다. |
| 학생 2명 | 각 판에서 한 명만 45분 연장하고 두 학생이 재제출했습니다. 첫 접수 2건은 기존 마감, 재접수 2건은 각자의 마감을 보존했습니다. 포털과 IDE API에 개인 사유는 보이지 않았습니다. |
| 점수·자료 | 학생별 최신 점수 60점·100점, 이전 최고점 100점·60점, 앞선 보고서에 연결된 100점, 미공개 성적표와 공개 전환을 대조했습니다. 다른 학생의 자료 접근과 이전 세션을 거절했습니다. Google 연결은 모의 인증 제공자로 확인했습니다. |
| [회귀 시험](assets/grade209/tests.json) | 8개 시험 파일에서 191건 통과, 건너뜀 0건. 임시 설치 폴더·SQLite에서 전환 9지점, 복구 4지점 중단을 시험했습니다. 이 중단 시험에는 런타임 빌드와 백업 증거 등의 대역을 사용했습니다. |
| 오프라인 안내서 | Chrome에서 2개 OS용 안내서 × 2판 × 10개 너비(320~1366픽셀) × 두 테마, 인쇄 4개 조합과 Bash 명령 20개를 확인했습니다. Ubuntu의 실제 갱신은 별도 시험이 필요합니다. |

## 재설치 없이 대조하기

프로젝트 루트에서 실행합니다. `--check`는 두 검토판의 설치 자료와 갱신 도구만 대조합니다. `--verify`는 아래처럼 저장된 기록과 직전 인수 도구까지 대조합니다. 이전 검사기의 두 함수는 당시 보관 ZIP에서 꺼낸 원본 `deploy.py`를 읽어 확인합니다. 현행 설치 파일이나 과거 지문을 덮어쓰지 않습니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade209"
media="$(cd ../output && pwd -P)"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_installed_deadlines.py \
  --media "$media" --verify
```

소스 지문은 이 시험 시점에만 해당합니다. `installed_now=false`는 대조 작업이 서버를 새로 설치하지 않았다는 뜻입니다.

## Mac 합성 수업을 다시 실행할 때

설치·채점 동작이 달라졌을 때 전용 Mac의 일반 계정으로 한 판씩 실행하세요. 시험용 인증서와 임시 수업을 만들고 로컬 채점 이미지를 사용합니다. 실제 운영 서버와 같은 장비에서는 실행하지 마세요. Google 연동판은 `edition=google`로 바꿉니다.

```bash
set -eu
umask 077
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
edition=standard
run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
printf '%s\n' "$run/test"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_installed_deadlines.py \
  --media "$(cd ../output && pwd -P)" --operator "$edition" --output "$run/test" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/$edition"
```

성공 시 `summary.json`과 `verified.json`을 대조하세요. 파일 공유 서비스가 빈 경로를 사용 중이면 `scratch_removed=false`와 `retained_empty_directories=4`가 표시됩니다. [정리 범위와 보존 기준](../operations/build-storage.md#학생별-마감판-갱신-시험)을 확인하세요.
