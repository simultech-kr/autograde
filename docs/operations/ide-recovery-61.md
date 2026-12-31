# 모의 수업 서버 설치와 복원 · R10.49.61

채점 이미지가 없는 새 장비에는 [서버와 Python 채점기가 함께 든 설치본](classroom-61.md)을 사용하세요. 그 설치본은 최상위에서 이미지 검사를 마치고 `server/`에서 설정을 진행합니다. 아래 서버 전용 자료와 섞어 풀지 마세요.

빈 Ubuntu 24.04 장비에서 임시 설치로 먼저 연습하려면 [설치·복원과 동시 제출 점검](ubuntu-station-61.md)을 사용하세요. 확인이 끝난 임시 설치는 자동으로 정리됩니다.

설치나 복원 뒤 서버가 준비되면 [학생 PC에서 좌석별 접속 확인](portal-access.md#실습실-pc)을 진행하세요. 서버 설치 파일은 전산 담당자가 보관하고 각 PC에는 점검용 프로그램만 복사합니다.

기관 전산 담당자가 합성 계정으로 시험하는 절차입니다. **운영 중인 학교 서버와 실제 학생 자료는 사용하지 마세요.** [갱신 ZIP](ide-update-61.md)은 기존 .60 장비용입니다. 새 장비에는 이 문서의 통합 설치 ZIP 한 개가 필요합니다.

장비 반납을 계획한다면 [최종 백업과 기록 발급](final-backup-61.md)을 먼저 진행합니다. 다른 저장장치에 옮겼다면 [복사본 대조와 반납 전 점검표](backup-copy-61.md)를 사용합니다. 원본은 새 설치에서 복원을 검증할 때까지 중지 상태로 보존합니다.

## 설치 파일 선택

1. `Autograde-Server-R10.49.61/START.html`을 열어 장비를 선택합니다. Apple Silicon Mac은 `macos-arm64`, Ubuntu 24.04 x86-64는 `ubuntu-amd64`, Ubuntu 24.04 ARM64는 `ubuntu-arm64`입니다.
2. 포털 계정만 사용하면 **표준판**, Google 인증 모듈까지 시험하면 **Google 연동판**을 선택합니다. 복원은 원래 판과 장비 종류를 유지하세요.
3. 이미 담당자가 선택한 ZIP 한 개를 받았다면 바로 [판별 SHA-256 목록](../testing/assets/compact61/delivery.sha256)과 별도로 전달받은 값을 확인하세요. 시험본은 미서명 상태입니다. 파일 일치 확인만으로 발행자를 검증할 수 없습니다.
4. 개인 작업 폴더에 바깥 ZIP만 풉니다. 안쪽 `Autograde-Compact-….zip`은 그대로 둡니다. **정답과 비공개 테스트가 들어 있으므로 학생에게 보내지 마세요.** 설치 도구와 설정 파일도 전산 담당자만 접근하도록 합니다.

## 처음 설치할 때

Python 3.12와 venv, Node.js 24.15 이상 24.x 또는 26.x, npm, Git, Nginx, Linux 컨테이너를 구동할 로컬 Docker와 승인된 채점 이미지가 필요합니다. Ubuntu에서는 `python3.12-venv`와 ARM64의 `libatomic1`도 확인합니다. 설치 전용 일반 계정으로 진행합니다.

바깥 ZIP에서 꺼낸 `START.html`은 설치 설정 화면입니다. 기관과 접속 주소, 인증서와 채점기 정보를 확인해 `classroom.json`을 같은 폴더에 저장합니다. 설치 위치는 새 경로여야 합니다. 아래 명령은 압축을 푼 폴더에서 실행합니다.

```sh
python3.12 -ISB Autograde-Setup.pyz check
python3.12 -ISB Autograde-Setup.pyz install
python3.12 -ISB Autograde-Setup.pyz inspect
```

- 첫 수업을 만들 때는 동봉된 `README.md`의 **관리자 만들기와 서비스 시작**을 따릅니다. MFA 등록과 HTTPS 기동 후 `python3.12 -ISB Autograde-Operate.pyz status`로 점검합니다. `ready`가 나오면 실습실 좌석에서도 확인하세요.
- 기존 수업을 복원하려면 **관리자 생성과 서비스 기동 전에 멈춥니다.** 원본 설치와 같은 기관 ID와 절대 경로, 원본 `classroom.json`과 원본 서버 ZIP을 사용합니다. 인증서와 외부 인증 설정은 별도로 준비합니다. 복원할 설치본의 `data`가 비어 있어야 합니다.
- `OPERATE.html`에서 **문제 예시 보기**를 누르면 오프라인으로 경로별 진단을 연습할 수 있습니다. 중지한 장비의 `status`는 종료 코드 1과 `stopped`를 반환합니다.

## 백업과 복원 연습

원본에서 접수와 채점을 마치고 `OPERATE.md`의 순서대로 서비스와 쓰기 작업을 모두 중지합니다. 원본 설치 폴더 밖에 설치 계정 소유의 보호 폴더를 준비합니다. 예시 경로는 실제 경로로 바꾸세요.

```sh
vault=/srv/autograde-backups
# 처음 준비할 때만 실행
mkdir -m 700 "$vault"
python3.12 -ISB Autograde-Operate.pyz backup --destination "$vault"
```

출력된 파일명·백업 ID와 SHA-256을 파일과 분리해 보관합니다. 중지한 원본의 **최신 data 전체**를 보호된 별도 위치에 복사합니다. 최신 사본이 없으면 이 절차를 중단하세요. 과거 백업을 풀어 최신 자료로 지정하면 이후의 권한 변경·파기를 대조할 수 없습니다.

원본 장비를 반납하기 전에는 선택적으로 [최종 백업 기록](final-backup-61.md)도 발급할 수 있습니다. 중지된 원본에서 대조를 마친 뒤 추가 변경이 없고 별도 대장으로 확인할 수 있는 경우에만 원본 유실 시 수동 대조 절차를 사용할 수 있습니다. 이 보조 도구는 기존 설치 ZIP에 포함되지 않습니다.

```sh
archive=/srv/autograde-backups/실제백업파일명.tar.gz
digest=별도보관한64자리SHA256
latest=/srv/offline-copy/data
python3.12 -ISB Autograde-Operate.pyz rehearse \
  --archive "$archive" --sha256 "$digest" --compare-data-root "$latest"
```

신청·배정 상태, 공식 접수·채점·공개 건수, IDE 저장본과 확장 등록·배포 수를 확인합니다. 실제 복원은 새 장비에서 연습을 통과하고 백업 ID를 재확인한 경우에만 실행합니다.

```sh
sid=복원연습에서확인한백업ID
python3.12 -ISB Autograde-Operate.pyz restore \
  --archive "$archive" --sha256 "$digest" --compare-data-root "$latest" --confirm "$sid"
```

| 결과 | 담당자 조치 |
| --- | --- |
| `roster_changed` | 새 가입, 신청, 배정과 자격 변경을 확인하고 마지막 변경 이후 백업으로 다시 연습합니다. |
| `roster_unavailable` | 쓰기 작업이 모두 멈췄는지, 최신 DB 전체와 임시 공간이 준비됐는지 확인합니다. DB 부속 파일을 직접 지우지 마세요. |
| `ide_incomplete`, IDE·공식 제출 이력 차이 | 원본 판과 도구 버전, Git 저장소, VSIX 원본과 마지막 저장·승인 시간을 확인합니다. |
| `result_changed` 또는 복원 중단 | 서비스 시작을 보류하고 두 설치본과 백업, 점검 기록을 보존합니다. 같은 대상에 다시 덮어쓰지 마세요. |
| 복원 완료 | 중지 상태에서 새 백업과 연습을 마친 뒤 격리망에서 기동합니다. 이전 세션 만료, 관리자 MFA와 학생 재로그인, 자료·답안·점수·저장본과 재제출을 확인합니다. |

## .60에서 갱신했고 새 설치본이 없는 경우

**기존 내부 ZIP을 보관한 기관**은 새 서버 설치 ZIP 전체를 다시 받을 필요가 없습니다. 기존 .60 내부 ZIP, .61 갱신 ZIP과 .61 수령 도구가 모두 있어야 합니다. 계정 방식과 CPU가 달라졌거나 내부 ZIP이 없으면 해당 장비의 전체 설치본을 준비하세요.

1. 전산 담당자에게서 별도로 확인한 값으로 수령 도구 ZIP을 대조합니다. [내부 시험에 사용한 지문](../testing/assets/transition-67/intake.json)과 외부 발행자의 신원 확인은 별도 절차입니다. 기관 인수 시에는 `VERIFY.html`에서 **기존 서버 갱신**을 선택하고 배포 목록의 서명과 발행자 지문을 확인합니다. 현재 시험본에는 정식 서명이 없습니다.
2. 수령 도구 폴더에서 다음과 같이 실행합니다. 예시는 Mac 표준판입니다. 이전 안쪽 ZIP의 원래 이름을 유지하고 출력은 아직 없는 실제 절대 경로를 사용합니다.

```sh
python3.12 -ISB Autograde-Rebuild.pyz \
  --previous /srv/kits/60/Autograde-Compact-standard-macos-arm64.zip \
  --update /srv/kits/updates/Autograde-Portal-Update-R10.49.61.zip \
  --output /srv/kits/61
```

3. 이전 판과 새 판의 내부 파일 이름은 같습니다. **판별로 폴더를 분리합니다.** 결과에 `ok: true`가 표시되고 [새 내부 ZIP 지문](../testing/assets/compact61/SHA256SUMS)이 일치하는지 확인합니다. 이 명령은 설치된 서버를 수정하지 않습니다.
4. 원본 장비를 중지하고 [갱신 절차](ide-update-61.md#갱신과-복귀-순서)를 따릅니다. 갱신 전 `classroom.py prepare` 백업은 이전 판을 보존할 때 사용합니다. **.61 복원에는 갱신 뒤 생성한 .61 백업이 필요합니다.** 설치나 수강 정보가 변경됐다면 다시 백업하세요.

```sh
# 갱신 ZIP을 푼 폴더에서 실행하며 vault는 아직 없는 위치로 지정
python3.12 -ISB classroom.py backup --root /srv/autograde --vault /srv/vault/after-61
```

5. 복원할 때는 출력의 `backup_sha256`을 사용합니다. `plan_sha256`은 작업 계획 지문입니다. 수령 도구의 `Autograde-Server-Setup-R10.49.61.zip`과 `Autograde-Server-Operations-R10.49.61.zip`을 서로 다른 폴더에 풉니다. 각 명령에서 기존 `classroom.json`과 재구성한 ZIP 폴더를 `--profile`, `--kits`로 전달할 수 있습니다.
6. 새 장비에서 [처음 설치할 때](#처음-설치할-때)의 `inspect`까지 진행한 후 위의 [복원 연습](#백업과-복원-연습)과 복원 단계를 따릅니다. 복원 후 `Autograde-Operate.pyz backup`은 미리 준비한 전용 폴더를 `--destination`으로 받습니다.

[실제 시험 순서와 결과](../testing/transition-67.md)에서 갱신 전 백업 거부, 복원 후 로그인과 재제출 시험을 확인할 수 있습니다.

## 개발 PC에서 한 종류만 만들기

원본 의존성 매체(.50·.18)와 .61 갱신 ZIP이 있는 개발 PC에서만 가능합니다. 저장소 루트에서 일반 사용자로 실행합니다. 출력은 원본 밖의 새 폴더로 지정합니다.

```sh
mkdir -p build
python3.12 -IB scripts/rebuild_ide_server.py \
  --media ../output --edition standard --target ubuntu-amd64 \
  --output build/rebuilt-61-ubuntu
```

- 정상 실행은 지정한 ZIP 한 개와 `verified.json`, `summary.json`을 남깁니다. 파일을 실제로 사용할 때 선택하세요.
- 재현 시험에는 새 출력 경로를 지정하고 **`--verify-only`**를 덧붙입니다. 원본 지문과 일치하고 검증 기록을 저장한 뒤 ZIP까지 정리합니다. `summary.json`의 `scratch_removed=true`, `zip_retained=false`를 확인합니다.
- 도중에 실패하면 해당 실행의 작업 폴더를 남깁니다. 원인을 확인하고 새 경로에서 다시 시도합니다. [정리 범위](build-storage.md)와 [시험 근거](../testing/ide-recovery-61.md)를 참고하세요.
