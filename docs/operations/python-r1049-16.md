# Python 수업 서버 R10.49.16 · 기관 평가용

교수자가 **제출·채점 현황 → 과제 선택 → 피드백 이후 변화**에서 학생별 피드백 확인 응답과 재제출을 구분합니다. 최근에 의견을 남긴 답안과 그 뒤의 최신 제출을 연결해, 공개된 점수의 변화와 실패한 테스트를 보고 수정된 코드까지 확인할 수 있습니다.

전산 담당자는 1~4단계에서 설치 환경에 맞는 절차를 따릅니다. 담당 교수자와 함께 5단계를 검수하고 6단계에서 백업을 확인하세요. **실제 수업과 분리한 장비와 합성 계정으로 먼저 점검하고, 정답과 채점 자료가 포함된 기관용 ZIP은 학생에게 전달하지 마세요.**

| 현재 상태 | 진행 순서 |
| --- | --- |
| 새 서버 | 파일 확인 → 모의 수업 → 배포본 안의 신규 설치 안내 → 교수자 검수 |
| 같은 서버에서 R10.49.15 사용 중 | 같은 판의 R10.49.16으로 한 단계 갱신 → 기존 기록 대조 → 교수자 검수 → 새 백업과 복원 시험 |
| R10.49.14 이하 | 각 버전의 안내에 따라 같은 판으로 한 단계씩 R10.49.15까지 갱신합니다. 매번 첫 기동과 새 백업을 확인합니다. |
| 교내 다른 서버로 이전 | 기존 서버와 같은 버전·판으로 복원하고 대조합니다. 프로그램 갱신은 별도 작업으로 진행합니다. |

**R10.49.15 → R10.49.16은 SQLite 스키마 28을 유지합니다. 전환 완료 후 이전 버전으로 복귀할 수 없습니다.** 표준판과 Google 선택판 사이의 변경도 지원하지 않습니다.

## 1. 원본과 장비 확인

원본 `Autograde-Python-Institution-R10.49.16.zip`의 SHA-256을 신뢰할 수 있는 별도 경로로 받은 값과 대조합니다. 설치 경로 밖의 새 비공개 폴더에 압축을 풀고 이 문서가 있는 폴더에서 Ubuntu는 `sha256sum -c SHA256SUMS`, macOS는 `shasum -a 256 -c SHA256SUMS`를 실행하세요. 하나라도 불일치하면 사용을 중단합니다.

- **표준판**은 `edition=standard`로 지정합니다. 포털 개인 계정과 수강 허용 명단을 사용합니다.
- **Google 선택판**은 `edition=google`로 지정합니다. Google 로그인과 Classroom 연결을 각각 켤 수 있습니다. 기관 인증 파일과 실제 Google 계정 연결은 별도로 점검합니다.

Python 3.12와 venv, SQLite 3.37 이상, Node.js 24.15.0 이상인 24.x 또는 26.x 정식판, npm, Git, OpenSSL, Nginx와 로컬 Linux Docker를 준비합니다. 외부 저장소 접근이 제한된 환경에서는 ZIP의 `OFFLINE.md`를 먼저 확인하세요. 아래 명령은 일반 사용자로 Bash에서 한 단계씩 실행합니다. 오류가 발생하면 다음 단계로 넘어가지 마세요.

## 2. 빈 시험 장비에서 모의 수업 실행

내부 포트 18080~18082를 사용하는 임시 서버가 실행됩니다. 운영 중인 장비에서는 실행하지 마세요. 두 판을 시험할 때는 한 번에 한 판만 실행합니다. 아래 예시는 표준판입니다.

**Ubuntu 24.04 x86-64**에서는 동일 버전의 별도 점검기 `Autograde-Ubuntu.pyz`의 출처와 SHA-256을 확인하고 원본 ZIP과 같은 폴더에 놓습니다. 그 폴더에서 컨테이너 밖의 일반 사용자로 실행하세요.

```bash
edition=standard
python3.12 -ISB Autograde-Ubuntu.pyz --edition "$edition" --verify-only
python3.12 -ISB Autograde-Ubuntu.pyz --edition "$edition"
```

장비 점검이 끝나면 아래 명령을 실행합니다. 채점기가 없고 기관에서 첫 등록을 허용한 경우에만 끝에 `--install-grader`를 추가하세요. 첫 등록에는 Docker의 containerd 이미지 저장소가 필요합니다.

```bash
python3.12 -ISB Autograde-Ubuntu.pyz --edition "$edition" --run
```

**Apple Silicon Mac arm64**에서는 ZIP을 푼 폴더의 `arm64/GRADER.md`에 따라 채점기를 준비하고 이 문서가 있는 폴더에서 실행합니다.

```bash
edition=standard
(cd "$edition" && python3.12 -ISB Web-Class.pyz --verify-only)
(cd "$edition" && python3.12 -ISB Web-Class.pyz --run)
```

이번 실행에서 생성한 `classroom-20.html`과 `classroom-20.json`을 함께 보관하세요. 기대값은 모의 학생 20명, 공식 제출 40건, 점수 조회 40건, 최신 제출본 복원 20건입니다. 재제출 후에도 첫 답안에 **개인 피드백과 확인 시각**이 남는지 대조합니다.

### 공통 피드백 시험

먼저 모의 수업이 종료됐는지 확인하세요. 별도 제공하는 `Feedback-Check.pyz`의 출처와 SHA-256을 대조하고 ZIP을 푼 이 폴더에 복사합니다. 선택한 판과 같은 채점기를 준비하고 같은 폴더에서 실행하세요.

```bash
python3.12 -ISB Feedback-Check.pyz --edition "$edition" --verify-only
python3.12 -ISB Feedback-Check.pyz --edition "$edition" --run
```

한 테스트를 틀린 모의 학생 20명에게 한 번에 공개합니다. 본인 확인 20건, 타인의 제출 조회 및 대신 확인 거부 각각 20건, 중복 공개 거부와 학생별 점수 유지가 모두 충족되어야 합니다. 학생 20명 전원이 다시 제출해 점수가 상승하고, 피드백 대상 20명의 확인 기록과 코드 비교를 확인해야 합니다. 학생이 교수자의 변화 화면을 열 수 없는지도 점검합니다. 두 시험 모두 한 대에서 실행합니다. 실습실의 실제 좌석과 네트워크, Google 계정 연동은 따로 확인하세요.

### 실습실 좌석과 교내 네트워크 확인

담당자가 별도 파일 `Autograde-Field-R10.49.16.zip`을 풀고 안내에 따라 시험 분반에서 검수합니다. 이 도구의 예제는 소수 계산 과제입니다. 각 좌석에서 30점 → 100점 → 30점 순서로 제출해 마지막 점수가 이전 최고점과 구분되는지 확인하세요. 5단계의 자전거 대여료 과제는 교수자 시연용으로 따로 진행합니다. 실제 학번이나 운영 수업 자료는 사용하지 마세요.

## 3. 신규 설치 또는 교내 서버 이전

모의 수업 서버는 시험 후 종료됩니다. 계속 사용할 시험 분반은 따로 설치합니다. 아래 명령으로 선택한 판의 설치 안내와 원본 파일을 꺼냅니다. 링크는 ZIP을 풀고 이 명령을 실행한 위치에서 열립니다.

```bash
umask 077
edition=standard
mkdir installation
tar -xzf "$edition/Autograde-Institution-Python.tar.gz" -C installation
```

**신규 설치**는 [배포본의 START-HERE.md](installation/Autograde-Institution-Python/START-HERE.md) 1~6단계를 따르세요. 기관 ID, 설치 절대 경로, 허용 대역, 웹·IDE API 주소와 인증서를 설정한 뒤 설치, 관리자 MFA 등록, HTTPS 확인, 분반 생성을 진행합니다. 운영체제별 명령은 [설치 절차](installation/Autograde-Institution-Python/source/docs/operations/deployment-installers.md)에 있습니다. 기존 학교 DNS·방화벽과 Nginx 설정은 전산 담당자가 검토해 반영하세요.

**교내 서버 이전**은 기존 버전과 동일한 설치본의 `START-HERE.md` 7~8단계를 따릅니다. R10.49.15를 옮길 때는 R10.49.15 설치본으로 먼저 복원하세요.

1. 원본의 접속과 쓰기를 중지하고 최신 백업과 SHA-256, 중지된 `data` 전체 사본을 보호된 경로에 따로 보관합니다.
2. 교체 서버는 같은 판·기관 ID·절대 설치 경로로 준비합니다. 새 주소와 인증서, 허용 대역을 확인하세요. 복원 전에는 관리자 생성과 기동을 보류합니다.
3. 새 설치의 빈 데이터 폴더에 백업을 복원합니다. `--compare-data-root`로 최신 사본과 권한·파기 이력을 대조합니다. 기존 데이터 폴더는 비우지 마세요.
4. 교체 서버에서 관리자 MFA, 수강 권한, 과제와 제출 원본, 점수·확인 기록, 포털 허용 분반을 대조합니다. 원본과 교체 서버를 동시에 운영하지 마세요.

## 4. 같은 서버의 R10.49.15를 R10.49.16으로 갱신

### 가동 중에 전환 계획 확인

기존 설치 소유자 계정으로 R10.49.16 ZIP을 푼 폴더에서 실행합니다. `root`는 기존 `deployment.json`이 있는 경로로 바꾸세요. 설치 밖의 Python을 사용합니다. 기존 설치에 `install`이나 `init-admin`을 다시 실행하지 마세요.

```bash
umask 077
root=/srv/autograde/classroom
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
python3.12 -ISB prepare.py --root "$root"
```

표시된 판, `R10.49.15`, `upgrade-available`과 두 릴리스 식별자를 확인합니다. `up-to-date`이면 전환을 반복하지 말고 기동과 백업 상태를 점검하세요. 아래 `prepared`는 아직 없는 새 경로여야 합니다.

```bash
python3.12 -ISB prepare.py --root "$root" --prepare "$PWD/prepared"
new="$PWD/prepared/Autograde-Institution-Python/source"
tool="$new/scripts/deploy/deploy.py"
python3.12 -B "$tool" upgrade-plan --profile "$profile" --source-root "$new"
```

`compatibility.reviewed_transition`은 `followup-r10.49.15-r10.49.16`, `migration_required`와 `rollback_supported`는 모두 `false`여야 합니다. 다르면 서비스 중지 전에 판과 설치 원본을 다시 확인합니다.

### 접속 제한과 백업

학생 접속을 제한하고 제출·채점이 끝난 뒤 예약 작업과 자동 재시작을 중지합니다. 분반·과제별 제출 건수, 모의 학생의 제출 차수와 코드, 최신 점수·이전 최고점, 개인 피드백과 확인 시각을 기록하세요. 실제 학생 정보가 담긴 화면을 시험 보고서에 첨부하지 마세요.

```bash
dest=/var/backups/autograde
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running`이 `false`인지 확인합니다. `dest`는 설치 밖에 미리 만든 소유자 전용 경로로 바꿉니다. 설치 원본, 설정과 인증 키도 보호된 곳에 보관합니다.

```bash
python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

### 전환과 첫 기동

방금 받은 `result.archive`와 `result.sha256`을 따로 보관하고 입력하세요. 백업 뒤 쓰기 작업이 있었다면 다시 중지하고 새 백업을 만듭니다.

```bash
read -r -p "수업 백업 절대 경로  " archive
read -r -p "수업 백업 SHA-256  " digest
python3.12 -B "$tool" upgrade --profile "$profile" --source-root "$new" \
  --backup "$archive" --backup-sha256 "$digest"
```

`status=upgraded`, `started=false`를 확인합니다. `schema_verification`에서 `verified=true`, `from_schema=28`, `to_schema=28`, `data_changed=false`를 모두 확인한 뒤 기동합니다.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

`internal`과 `https`의 각 항목이 모두 통과해야 합니다. 교수자 MFA로 다시 로그인해 전환 전 기록을 대조합니다. 예를 들어 60점에서 100점으로 개선한 모의 학생의 최신 점수 100점, 이전 최고점 60점, 각 제출 코드와 기존 피드백 확인 시각을 확인합니다.

## 5. 교수자와 학생이 함께 검수할 항목

서로 다른 브라우저 프로필에 합성 학생 A·B·C를 준비합니다. 화면을 투사할 때는 학번이 없는 수업 설명 탭만 공유하세요.

1. **과제 준비** — 자전거 대여료 과제에 세 학생이 같은 경계 조건을 놓친 답안을 제출합니다. 설치 안내 6단계의 부분 점수 예제 `partial.py`를 사용합니다. 상세 결과를 공개하고 세 학생의 점수를 기록합니다.
2. **대상 확인** — 담당 교수자가 **제출·채점 현황 → 과제 선택 → 전체 상태**에서 학생 검색을 비웁니다. 테스트 3의 실패 인원을 눌러 학생별 코드를 검토한 뒤 **공통 피드백 작성**을 엽니다. 명단은 과제 전체의 최신 제출 기준입니다.
3. **미리보기** — A와 B만 선택하고 “30분, 31분, 40분, 41분의 요금을 표로 비교하세요.”를 입력합니다. 분반, 명단과 문구를 대조하고 아직 누구에게도 표시되지 않는지 확인합니다.
4. **공개** — 10분 안에 **2명에게 공개**를 누릅니다. A와 B 각자의 **내 점수 → 교수자 피드백 보기**에서 본인 답안의 의견만 보여야 합니다. 다른 수신자 명단은 보이지 않고 C에게는 의견이 없어야 합니다. 세 학생의 점수는 그대로여야 합니다.
5. **확인 응답** — A만 **확인했어요**를 누릅니다. 교수자 화면에서 A의 확인 시각과 B의 확인 대기를 확인합니다. 학생이 의견을 읽었더라도 확인 버튼을 누르기 전에는 대기로 표시됩니다.
6. **재제출과 좌석 교대** — A가 수정해 재제출합니다. 이전 의견과 확인 시각은 **공식 제출 이력**의 해당 버전에 남고 새 답안에는 복사되지 않아야 합니다. 같은 프로필에서 학생 포털 두 탭을 열고 로그아웃합니다. 양쪽 종료를 확인한 후 다른 계정으로 이전 학생의 코드와 의견이 보이지 않는지 확인하세요.
7. **피드백 이후 변화** — 교수자가 과제를 선택해 이 화면을 엽니다. 피드백 대상 2명 중 A의 점수 상승과 B의 재제출 대기를 확인합니다. C는 목록에 없어야 합니다. **재제출 대기**를 눌러 B만 보이는지 확인합니다.
8. **코드 비교** — **피드백 대상**을 눌러 A의 두 버전을 엽니다. 60점에서 100점으로 올랐고 테스트 3과 4를 통과했다면 초과 시간이 10으로 나누어떨어지지 않는 경우를 어떻게 처리했는지 확인합니다. 추가 제출이 아직 채점 중이면 완료·공개 전까지 점수 증감이 없어야 합니다. 학생이 교수자의 목록과 다른 학생의 답안을 열 수 없어야 합니다.

한 번에 1~100명을 선택하고 문구는 1,000자 이내로 씁니다. 자세한 절차는 [공통 피드백 대상 선택·확인·수정·철회](installation/Autograde-Institution-Python/source/docs/operations/python-batch-guidance.md)를 참고하세요.

## 6. 검수 후 새 백업과 복원 시험

채점 완료 후 4단계의 중지·상태 확인과 백업을 반복해 **R10.49.16 백업**을 새로 만드세요. 신규 설치는 설치 안내 7단계에 따라 백업하고 `root`를 지정합니다. 중지 상태에서 새 백업을 임시 경로로 복원해 검사합니다.

```bash
read -r -p "새 백업 절대 경로  " archive
read -r -p "새 백업 SHA-256  " digest
"$root/.venv/bin/python" -I -m autograde.operations_cli rehearse-restore \
  "$archive" --sha256 "$digest" --compare-data-root "$root/data"
```

`offline_checks_passed=true`를 확인합니다. 이 명령은 임시 사본을 검사하고 종료합니다. 다른 장비에서의 실제 복원은 3단계를 따릅니다. 기동 후 `check`, 교내 학생 PC의 로그인·제출·점수 조회와 확인 기록까지 대조한 다음 접속과 예약 작업을 재개하세요.

## 문제가 생겼을 때

| 증상 | 대응 |
| --- | --- |
| 판·버전 불일치 또는 백업 검증 실패 | 설치와 백업을 보존합니다. 같은 판의 직전 버전과 중지 후 생성한 최신 백업 및 해시를 확인합니다. |
| 전환 중단 후 `run/upgrade.json`이 남음 | 자동 재시작을 멈추고 서버 중지 상태에서 준비한 새 도구로 `python3.12 -B "$tool" recover-upgrade --profile "$profile"`을 실행합니다. 전환 기록을 직접 삭제하지 마세요. 이 명령은 중단된 전환만 정리합니다. |
| 공통 작성 메뉴가 없거나 선택 인원이 적음 | 운영 분반의 교수자·관리자 권한, 과제·상세 결과 공개, 전체 상태와 검색 조건을 확인합니다. 기존 의견이 있거나 철회된 제출은 제외됩니다. |
| 미리보기 이후 재제출·기존 의견 변경·시간 만료 | 선택한 학생 중 한 명만 바뀌어도 전체 공개를 중단합니다. 작성 문구를 보존하고 명단을 다시 확인한 뒤 미리보기부터 진행하세요. |
| 공개 뒤 연결이 끊김 | 재시도 전에 개별 제출 이력에서 공개 여부를 확인하세요. 수정과 철회는 해당 학생의 답안에서 진행합니다. |
| 복원·기동 실패 또는 점수와 확인 기록 불일치 | 학생 접속을 제한한 상태로 설치 원본·백업·로그를 보존하세요. 비밀번호, 인증 키, 수령 코드와 학생 정보를 제외한 오류 기록을 전산 담당자와 검토하세요. |
