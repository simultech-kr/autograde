# 수업 서버를 다른 장비로 옮기기

**기관 전산 담당자용 · Ubuntu 24.04 · Python 수업 평가판 98d4db2c0858**

같은 장비에서 포털만 바꾸려면 [로그인 개선판 갱신 안내](login-update.md)를 사용하세요. 이 문서의 이전 도구는 변경된 버전의 데이터를 받지 않습니다.

수업을 열기 전에 원본과 교체 서버에서 접수·채점·공개 내역을 각각 대조합니다. 두 장비에서 같은 이전 확인값이 나와야 다음 단계로 넘어갑니다. 이 도구는 백업을 검사하고 임시 복원 연습을 합니다. 실제 복원과 서비스 시작은 담당자가 따로 실행합니다.

## 1. 전환 조건 확인

**원본과 대상**에서 설치판 종류, 버전, 기관 ID, 절대 설치 경로, 루브릭 설정, 채점 이미지가 같아야 합니다. 두 장비를 동시에 수업에 연결하지 마세요. 원본이 현재 서비스에 사용되는 장비라면 중단 시간과 복귀 책임자를 먼저 정합니다. 대상을 별도 시험망에 두고 실제 수업 자료는 기관이 승인한 절차로만 취급하세요.

평가판의 표준 ZIP 지문은 `2c33fa342780ee21a0d323768e593723ffb7ca241b009ab6b4a1e56a03c84c3a`입니다. Google 연동판 ZIP 지문은 `e701703e5cda3dd10e4b469e1f8500a2958c1fcf913c8794fe2369139cf3377c`입니다. ZIP과 점검 도구의 지문을 발행자에게 별도로 받은 값과 먼저 대조하세요. 같은 폴더의 지문 파일만으로 발행자를 증명할 수 없습니다.

**두 장비에서 각각** 설치 소유자가 새 Bash를 열고 점검 도구 폴더에서 실행합니다. 신뢰할 수 있는 설치본의 명령을 사용합니다. 루트 권한, 공유 계정, 심볼릭 링크를 사용하지 마세요. 예시의 설치 경로를 실제 절대 경로로 바꿉니다. 두 장비의 홈 경로가 다르면 특히 주의하세요.

```bash
set -eu
umask 077
sha256sum -c SHA256SUMS
tool="$PWD/relocation.py"
python3.12 -ISB "$tool" --help
root="$HOME/autograde-server"
cli="$root/source/scripts/deploy/deploy.py"
profile="$root/deployment.json"
```

## 2. 원본 중지와 백업

**원본에서만** 신규 접수를 닫고 채점 대기가 해소됐는지 확인합니다. 서비스 자동 시작과 예약 작업을 일시 중지합니다. 데이터베이스에 쓰는 작업을 모두 멈춘 뒤 같은 터미널에서 진행하세요.

```bash
python3.12 -B "$cli" stop --profile "$profile"
python3.12 -B "$cli" status --profile "$profile"
```

`result.running=false`를 확인합니다. 설치 폴더 밖에 백업과 최신 사본, 복원 연습을 담을 여유 공간이 필요합니다. 아래 명령은 소유자 전용 폴더를 새로 만듭니다.

```bash
vault=$(mktemp -d "$HOME/autograde-transfer.XXXXXXXX")
printf '백업 폴더 %s\n' "$vault"
python3.12 -B "$cli" backup --profile "$profile" --destination "$vault"
```

백업의 `result.archive`, `result.sha256`, `result.snapshot_id`를 별도 대장에 기록합니다. 다음 명령에는 이 백업의 SHA-256을 입력하세요. 설치 ZIP의 지문은 여기서 사용하지 않습니다.

```bash
read -r -p '생성된 백업의 절대 경로 > ' archive
read -r -p '백업 생성 시 기록한 SHA-256 > ' digest
python3.12 -ISB "$tool" source --root "$root" --archive "$archive" --sha256 "$digest"
```

`ok=true`, `phase=source`를 확인합니다. `source_check` 64자리와 `counts`의 접수(receipts), 채점(results), 공개(published) 건수를 대장에 기록합니다. 공개가 보류된 수업에서는 각 값이 다를 수 있습니다.

## 3. 최신 사본 별도 확보

**계속 중지된 원본에서** 숨김 파일과 빈 디렉터리를 포함해 현재 data 전체를 복사합니다. 백업을 풀어 사본을 만들면 백업 이후의 변경을 확인할 수 없습니다.

```bash
test ! -e "$vault/latest"
cp -a -- "$root/data" "$vault/latest"
test -f "$vault/latest/state.sqlite3"
```

백업 한 개와 latest 폴더를 보호된 경로로 교체 장비에 전송합니다. 이 두 자료에는 학생 답안과 인증 정보가 포함될 수 있습니다. 지문과 이전 확인값은 별도 경로로 전달합니다. 교체 장비에서 두 자료는 설치 경로 밖에 서로 분리해 두고 설치 소유자만 접근하게 합니다. 백업의 상위 폴더와 임시 디렉터리는 검증 작업에 쓰기 권한이 필요합니다.

**원본에 새 쓰기가 발생하면** 작업을 멈추고 2단계부터 새로 진행하세요. 파기나 권한 회수 이력이 바뀐 경우에도 이전 백업을 사용하지 않습니다.

## 4. 교체 장비 준비

**교체 장비에서만** 1단계 변수를 준비한 터미널을 사용합니다. ZIP은 미리 지문을 확인한 같은 판이어야 합니다. 설치 경로와 준비 경로는 모두 새 경로여야 합니다. 아래 명령의 준비 경로를 기존 폴더에 맞춰 재사용하지 마세요.

```bash
read -r -p '설치 ZIP의 절대 경로 > ' zip
new="$HOME/autograde-replacement"
python3.12 -ISB "$zip" --prepare "$new"
cd "$new/Autograde-Institution-Python"
```

이 위치의 `START-HERE.md` 1~2단계를 따라 의존성, 채점 이미지와 교체 장비의 도메인·TLS 인증서, 설치 경로, 루브릭 설정을 준비합니다. **설치 전에** 계획의 `installation_id`와 `install_dir`를 원본과 대조하고 셸의 root 값도 다시 확인하세요. 예시의 기관 ID는 classroom입니다. 아래에서는 설치 전 계획과 설치 후 설정을 구분합니다. 계획 파일명이 다르면 plan 변수를 바꾸세요.

```bash
cd "$new/Autograde-Institution-Python/source"
plan="$new/Autograde-Institution-Python/classroom.local"
bash scripts/deploy/ubuntu.sh preflight --profile "$plan"
bash scripts/deploy/ubuntu.sh install --profile "$plan" --for-restore
profile="$root/deployment.json"
cli="$root/source/scripts/deploy/deploy.py"
python3.12 -B "$cli" status --profile "$profile"
```

`result.restore_pending=true`와 `result.running=false`를 확인합니다. 관리자 계정을 새로 만들거나 설정 파일을 고치지 마세요. 기존 설치를 비우거나 잠금 파일을 지우는 방식으로 재시도하지 않습니다.

## 5. 복원 직전 대조

**교체 장비에서** 원본에서 전송한 두 자료와 대장에 적은 두 값을 준비합니다. latest 경로 바로 아래에 state.sqlite3가 있어야 합니다.

```bash
read -r -p '전송받은 백업의 절대 경로 > ' archive
read -r -p '원본 백업 대장의 SHA-256 > ' digest
read -r -p 'latest 디렉터리의 절대 경로 > ' latest
read -r -p '원본의 source_check > ' confirmation
python3.12 -ISB "$tool" target --root "$root" --archive "$archive" \
  --sha256 "$digest" --reference "$latest" --source-check "$confirmation"
```

**진행 조건**은 `ok=true`, `phase=target`, `restore_pending=true`, `restored=false`입니다. 설치판(edition), 이전 확인값과 세 건수가 각각 원본과 같아야 합니다. 점검만 마친 상태라 서비스는 아직 꺼져 있습니다. 불일치하거나 검사 후 파일이 바뀌면 여기서 멈춥니다.

## 6. 복원과 수업 재개 판단

**전환 승인을 받은 담당자만** 교체 장비에서 실행합니다. 설치본의 실제 복원 명령은 원본의 source_check를 별도로 받지 않습니다. 직전 검사를 생략하지 마세요.

```bash
python3.12 -B "$cli" restore --profile "$profile" --archive "$archive" \
  --sha256 "$digest" --compare-data-root "$latest"
```

`result.snapshot_id`가 대장과 일치하고 `result.restored=true`, `result.started=false`인지 확인합니다.

**Google을 켠 경우에만** 설치 안내서 3단계의 서버 시작 항목을 따릅니다. 계획의 `google_setup.redirect_uri`를 기관이 등록한 주소와 대조하세요. 대상에서 설치 소유자 전용 파일 `$root/google-oauth.local.json`을 권한 0600으로 별도 준비합니다. 아래 명령에서 `result.google_client_ready=true`를 확인하세요. 이 검사는 로컬 설정만 확인합니다.

```bash
python3.12 -B "$cli" check-google --profile "$profile"
```

**두 설치판 모두** 준비가 끝나면 시험망에서 시작합니다.

```bash
python3.12 -B "$cli" start --profile "$profile"
python3.12 -B "$cli" status --profile "$profile"
```

전용 프록시가 꺼져 있다면 기관 관리자와 함께 설치 안내서 4단계에서 HTTPS를 준비합니다. 기존 Nginx 설정과 학교 DNS를 자동 변경하지 마세요.

```bash
python3.12 -B "$cli" check --profile "$profile"
```

**전산 담당자**는 internal과 https의 모든 항목, 이전 세션 차단, 관리자 MFA 재로그인, 수업별 결과 화면과 교체 장비의 공개 주소를 확인합니다. Google 기능을 사용하면 승인된 시험 계정으로 별도 점검하세요.

**교수자와 시험 학생**은 마감된 과제의 접수번호, 원본 다운로드, 최신·최고 점수, 교수자 정산 CSV·ZIP을 대조합니다. 재제출은 별도 합성 과제만 사용합니다.

**전환 직전** 교체 서버에서 2단계를 반복합니다. 쓰기를 중지하고 새 폴더에 첫 백업을 만들어 source 검증을 마칩니다. 다시 이 단계의 start, status, check 순서로 확인한 뒤 한 서버만 개방합니다. 기관 보관 기준에 따라 이전 작업용 사본을 폐기하고 대장에는 점검 결과만 남깁니다.

**복귀가 필요하면** 새 제출을 받기 전에 대상을 중지하고 원본의 최신 상태와 권한을 확인한 뒤 한쪽만 재개하세요. 교체 후 이미 접수했다면 양쪽 쓰기를 멈추고 별도 백업을 확보합니다. 새 접수와 파기 이력 대조가 끝날 때까지 예전 서버를 열지 마세요.

## 7. 점검이 중단되면

**layout · stage · release** — 절대 경로, 파일 소유자, 빈 복원 대기 설치, 기관 ID와 설치판을 확인하세요. 지원 버전이 다르면 해당 버전의 복원 안내를 따릅니다.

**stopped · changed** — 자동 재시작과 백그라운드 작업을 확인합니다. SQLite의 WAL·저널 파일을 수동으로 삭제하지 마세요.

**archive · backup · copy** — 백업을 만들 때 기록한 SHA-256, 원본 확인값과 최신 사본의 출처를 다시 확인합니다. 파일을 임의로 고치거나 수신 측에서 지문을 새로 만들어 대체하지 마세요.

**history · unavailable** — 저장 공간, 권한과 설치본의 복원 연습 결과를 확인하세요. 기본 설정에서 루브릭을 사용하지 않고 양쪽에 평가 저장소가 없으면 루브릭 비교 항목이 생기지 않습니다. 기존 기록이나 활성 설정이 있으면 대조가 필요합니다. 지원 요청에는 단계, 오류 코드, 설치판과 시각만 전달하세요.
