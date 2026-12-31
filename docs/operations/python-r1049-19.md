# Python 수업 서버 R10.49.19 · 기관 평가용

교수자는 세 학생이 함께 틀린 테스트를 찾아 두 명에게 힌트를 공개하고, 재제출한 학생의 코드와 점수 변화를 확인합니다. 학생은 브라우저에서 두 입력을 바꿔 보며 연습합니다. **연습 실행은 성적을 바꾸지 않습니다.** 공식 제출 후 서버 채점 결과가 나옵니다.

전산 담당자는 1단계에서 판을 한 번 선택합니다. 2단계는 실제 수업과 분리한 장비에서 합성 계정으로 진행하세요. 5단계는 교수자와 함께 하는 검수입니다. 정답과 채점 자료가 들어 있는 기관용 ZIP은 학생에게 전달하지 마세요.

| 현재 상황 | 진행 순서 |
| --- | --- |
| 처음 설치 | 1 → 2 → 3 신규 설치 → 5 수업 검수 → 6 백업·복원 시험 |
| 같은 서버의 R10.49.18 | 1 → 별도 장비에서 2 → 기존 서버에서 4 → 5 → 6 |
| R10.49.17 이하 | 각 버전의 안내에 따라 같은 판으로 한 단계씩 R10.49.18까지 갱신합니다. 매번 첫 기동과 새 백업을 확인합니다. |
| 다른 서버로 이전 | 기존 서버와 같은 버전과 판으로 3단계의 이전 절차를 진행합니다. 프로그램 갱신은 이전 검수 후 따로 진행합니다. |

**R10.49.18 → R10.49.19은 SQLite 스키마 28을 유지합니다. 전환 완료 후 이전 버전으로 복귀할 수 없습니다.** 전환 중 표준판과 Google 선택판 사이를 바꿀 수 없습니다. 같은 판과 장비용 R10.49.18의 원본 오프라인 ZIP은 계속 사용합니다. 전용 캐시는 새 경로에 활성화하세요.

### 이 판에서 달라진 점

* 설치기가 웹 의존성을 설치한 직후 Next.js 16.4.6에 포함된 semver 7.3.2를 7.8.6으로 교체합니다. 빌드 전후, 재설치 확인과 기동 시 원본과 설치 기록을 대조합니다. 담당자가 설치된 웹 폴더에서 직접 `npm ci`를 실행하면 교체본이 사라집니다.
* `inventory/설치판/장비.zip`에서 이 변경에 대한 원본과 수정본의 소프트웨어 구성 명세와 라이선스 원문을 확인할 수 있습니다. 명세는 교체 대상에 한정됩니다.
* 격리 채점기가 준비되지 않으면 이미지 누락, 실행 엔진 상태, 플랫폼 불일치 등을 구분해 안내합니다. 채점기 검사가 실패한 상태에서는 학생 실습을 시작하지 마세요.

## 1. 원본과 장비 확인

기관 ZIP과 별도 점검기 각각의 SHA-256을 신뢰할 수 있는 별도 경로로 받은 값과 대조합니다. 전용 일반 사용자 계정으로 기존 설치 밖의 새 비공개 폴더에 ZIP을 풉니다. 다음과 같이 배치합니다. `server`는 예시 폴더 이름입니다.

```text
수령 폴더/
├── Autograde-Python-Institution-R10.49.19.zip
├── Autograde-Ubuntu.pyz
├── Autograde-Classroom-Check.pyz
├── Feedback-Check.pyz
├── offline/
│   ├── standard/
│   └── google/
└── server/
    ├── README.md
    ├── OFFLINE.md
    ├── prepare.py
    ├── prepare_offline_classroom.py
    ├── standard/
    ├── google/
    ├── amd64/
    └── arm64/
```

이 문서가 있는 `server`에서 새 Bash를 열고 아래 명령을 한 단계씩 실행하세요. 실패하면 해당 단계에서 멈추세요. 터미널을 다시 열면 이 단계부터 경로와 판을 지정하고 오프라인 환경도 다시 활성화합니다.

```bash
umask 077
server="$(pwd -P)"
received="$(dirname "$server")"
(cd "$server" && if command -v sha256sum >/dev/null; then sha256sum -c SHA256SUMS; else shasum -a 256 -c SHA256SUMS; fi)
```

모든 파일이 일치해야 합니다. 포털 계정과 수강 허용 명단을 쓰면 `standard`, Google 로그인이나 Classroom을 선택할 수 있어야 하면 `google`을 입력합니다. Google 선택판에는 실제 기관 OAuth 설정과 계정 검수가 별도로 필요합니다. 기존 설치 갱신 시 현재 사용 중인 판을 입력하세요.

```bash
read -r -p "설치판 입력 (standard 또는 google)  " edition
case "$edition" in
  standard|google) printf '선택한 판  %s\n' "$edition" ;;
  *) unset edition; printf '판을 다시 선택하세요.\n' >&2 ;;
esac
```

Python 3.12와 venv, SQLite 3.37 이상, Node.js 26.15.1과 npm, Git, OpenSSL, Nginx와 로컬 Linux Docker를 준비하세요. Node.js 26.15.1은 이번 Mac 시험에 사용한 버전입니다. 외부 저장소에 접근하지 않는 환경은 **[오프라인 의존성 활성화](OFFLINE.md)**를 같은 셸에서 먼저 진행하세요.

## 2. 빈 시험 장비에서 모의 수업 실행

동봉된 `Autograde-Classroom-Check.pyz`는 장비별 채점 작업자 수를 비교하는 선택 도구입니다. 아래 표준 모의 수업과 공통 피드백 시험은 이 도구 없이 진행합니다.

임시 서버가 내부 포트 18080~18082를 사용합니다. 운영 장비에서는 실행하지 마세요. 두 판은 한 번에 한 판씩 시험합니다. 사전 검증인 `--verify-only`는 서버 설치나 채점을 실행하지 않습니다.

**Ubuntu 24.04 x86-64**에서는 원본 기관 ZIP과 `Autograde-Ubuntu.pyz`를 같은 수령 폴더에 둡니다. 컨테이너 밖의 일반 사용자로 실행하세요.

```bash
python3.12 -ISB "$received/Autograde-Ubuntu.pyz" --edition "${edition:?1단계에서 판을 선택하세요}" --verify-only
python3.12 -ISB "$received/Autograde-Ubuntu.pyz" --edition "$edition"
```

장비 점검을 통과한 뒤 아래 명령을 실행합니다. 채점기가 없고 기관에서 첫 등록을 허용한 경우에만 끝에 `--install-grader`를 추가하세요. 첫 등록에는 Docker의 containerd 이미지 저장소가 필요합니다.

```bash
python3.12 -ISB "$received/Autograde-Ubuntu.pyz" --edition "${edition:?1단계에서 판을 선택하세요}" --run
```

**Apple Silicon Mac arm64**에서는 압축을 푼 폴더의 `arm64/GRADER.md`에 따라 채점기를 준비한 뒤 실행합니다.

```bash
(cd "$server/${edition:?1단계에서 판을 선택하세요}" && python3.12 -ISB Web-Class.pyz --verify-only)
(cd "$server/${edition:?1단계에서 판을 선택하세요}" && python3.12 -ISB Web-Class.pyz --run)
```

실행 종료 시 출력된 새 결과 폴더의 `classroom-20.html`과 `classroom-20.json`을 함께 보관하세요. 설치 ZIP에 동봉된 같은 이름의 파일은 제작 시점의 기록입니다. 모의 학생 20명, 공식 제출 40건, 점수 조회 40건, 최신 제출본 복원 20건을 확인합니다. 재제출 후에도 첫 답안의 개인 피드백과 확인 시각이 남아야 합니다.

### 공통 피드백 시험

모의 수업 종료를 확인한 뒤 같은 셸에서 실행합니다. `--root`는 `standard`와 `google` 폴더가 있는 압축 해제 경로입니다. 결과 파일은 새 이름을 사용합니다.

```bash
python3.12 -ISB "$received/Feedback-Check.pyz" --root "$server" --edition "${edition:?1단계에서 판을 선택하세요}" --verify-only
checks="$(mktemp -d "$HOME/ag-feedback.XXXXXXXX")"
python3.12 -ISB "$received/Feedback-Check.pyz" --root "$server" --edition "$edition" --run \
  --report "$checks/feedback-$edition.json"
```

`mode=run`과 `passed=true`를 모두 확인하세요. 모의 학생 20명에게 공통 피드백을 한 번 공개합니다. 본인 확인 20건, 다른 학생의 조회와 대리 확인 거부 각각 20건, 중복 공개 거부와 기존 점수 유지를 확인합니다. 이어서 20명 전원 재제출, 점수 상승, 코드 비교와 학생의 교수자 화면 접근 차단까지 확인합니다. 실패한 경우 `failed_stage`와 `guidance`를 확인하세요.

두 시험은 한 서버에서 실행합니다. 실제 학생 20명이 서로 다른 PC에서 동시 접속하는 시험은 교내에서 별도로 진행해야 합니다. 실습실에서는 합성 학생이 서로 다른 계정으로 로그인해 제출·재제출하고, 로그아웃 뒤 다른 학생이 같은 좌석에서 이전 계정의 답안이나 피드백을 열 수 없는지 확인하세요.

## 3. 신규 설치 또는 교내 서버 이전

모의 수업 서버는 시험 후 종료됩니다. 계속 사용할 분반은 별도로 설치합니다. 1단계에서 선택한 판을 유지합니다. 이미 `installation` 폴더가 있으면 기존 파일을 보존하고 별도 경로를 사용하세요.

```bash
(cd "$server" && mkdir -m 700 installation &&
  tar -xzf "${edition:?1단계에서 판을 선택하세요}/Autograde-Institution-Python.tar.gz" -C installation)
```

**신규 설치**는 [배포본의 START-HERE.md](installation/Autograde-Institution-Python/START-HERE.md) 1~6단계를 따르세요. 기관 ID, 설치 절대 경로, 허용 대역, 웹·IDE API 주소와 인증서를 설정한 뒤 설치, 관리자 MFA 등록, HTTPS 확인, 분반 생성을 진행합니다. [설치 절차](installation/Autograde-Institution-Python/source/docs/operations/deployment-installers.md)에 운영체제별 명령이 있습니다. 기존 학교 DNS·방화벽과 Nginx 설정은 전산 담당자가 검토해 반영하세요. 설치가 끝나면 5단계로 이동합니다.

**교내 서버 이전**은 기존 버전과 같은 설치본의 `START-HERE.md` 7단계와 [기관 운영·백업·복원](installation/Autograde-Institution-Python/source/docs/operations/institution-operations.md)을 따릅니다. R10.49.18 서버를 옮길 때는 해당 버전에서 먼저 복원하고 검수하세요.

1. 원본의 접속과 쓰기를 중지하고 최신 백업과 SHA-256, 중지된 `data` 전체 사본을 보호된 경로에 따로 보관합니다.
2. 교체 서버는 같은 판·기관 ID·절대 설치 경로로 준비합니다. 새 주소와 인증서, 허용 대역을 확인하세요. 복원 전에는 관리자 생성과 기동을 보류합니다.
3. 새 설치의 빈 데이터 폴더에 백업을 복원합니다. `--compare-data-root`로 최신 사본과 권한·파기 이력을 대조합니다. 기존 데이터 폴더는 비우지 마세요.
4. 교체 서버에서 관리자 MFA, 수강 권한, 과제와 제출 원본, 점수·확인 기록, 포털 허용 분반을 대조합니다. 원본과 교체 서버를 동시에 운영하지 마세요.

## 4. 같은 서버의 R10.49.18을 R10.49.19으로 갱신

### 가동 중에 전환 계획 확인

기존 서버에서 1단계의 파일 대조와 판 선택을 마쳐야 합니다. 오프라인 갱신에는 새 판과 장비에 맞는 R10.49.19 캐시만 활성화합니다. 이미 설치된 R10.49.18의 캐시를 덮어쓰거나 두 캐시를 합치지 마세요. 같은 셸에서 아래 순서를 진행합니다.

기존 설치 소유자 계정으로 R10.49.19 ZIP을 푼 폴더에서 실행합니다. `root`는 기존 `deployment.json`이 있는 경로로 바꾸세요. 설치 밖의 Python을 사용합니다. 기존 설치에 `install`이나 `init-admin`을 다시 실행하지 마세요.

```bash
umask 077
cd "$server"
root=/srv/autograde/classroom
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
python3.12 -ISB "$server/prepare.py" --root "$root"
```

표시된 판이 1단계에서 선택한 판과 같아야 합니다. `R10.49.18`, `upgrade-available`과 두 릴리스 식별자를 확인합니다. `up-to-date`이면 전환을 반복하지 말고 기동과 백업 상태를 점검하세요. 아래 `prepared`는 아직 없는 새 경로여야 합니다.

```bash
python3.12 -ISB "$server/prepare.py" --root "$root" --prepare "$PWD/prepared"
new="$PWD/prepared/Autograde-Institution-Python/source"
tool="$new/scripts/deploy/deploy.py"
python3.12 -B "$tool" upgrade-plan --profile "$profile" --source-root "$new"
```

`compatibility.reviewed_transition`은 `web-vendor-r10.49.18-r10.49.19`, `migration_required`와 `rollback_supported`는 모두 `false`여야 합니다. 다르면 서비스 중지 전에 판과 설치 원본을 다시 확인합니다.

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

웹 구성 요소를 수동으로 다시 확인하려면 설치한 서버 밖의 검증된 신규 배포본에서 실행합니다. `verified`를 확인하세요. 이 명령은 서버 파일을 변경하지 않습니다.

```bash
python3.12 -ISB "$new/scripts/next_semver_rebuild.py" verify \
  --web "$root/source/web" --candidate "$new/scripts/deploy/web_vendor"
```

## 5. 교수자와 학생이 함께 검수할 항목

서로 다른 브라우저 프로필에 합성 학생 A·B·C를 준비합니다. 4단계에서 갱신한 경우 3단계의 설치 원본을 별도 경로에 풀어 예제와 설치 안내를 확인합니다. 화면을 투사할 때는 학번이 없는 수업 설명 탭만 공유하세요.

1. **과제 준비** 단계에서 자전거 대여료 과제에 **브라우저 실습 허용**을 선택하고 연습 ZIP과 웹 제출이 모두 허용되었는지 확인합니다. 세 학생이 같은 경계 조건을 놓친 답안을 공식 제출합니다. 설치 안내 6단계의 부분 점수 예제 `partial.py`를 사용합니다. 상세 결과를 공개하고 세 학생의 점수를 기록합니다.
2. **대상 확인** — 담당 교수자가 **제출·채점 현황 → 과제 선택 → 전체 상태**에서 학생 검색을 비웁니다. 테스트 3의 실패 인원을 눌러 학생별 코드를 검토한 뒤 **공통 피드백 작성**을 엽니다. 명단은 과제 전체의 최신 제출 기준입니다.
3. **미리보기** — A와 B만 선택하고 “입력 비교에서 40분과 41분의 대여료를 비교하세요. 초과 시간을 10으로 나누고 나머지가 있으면 몇 구간의 요금을 내야 할까요?”를 입력합니다. 분반, 명단과 문구를 대조하고 아직 누구에게도 표시되지 않는지 확인합니다.
4. **공개** — 10분 안에 **2명에게 공개**를 누릅니다. A와 B 각자의 **내 점수 → 교수자 피드백 보기**에서 본인 답안의 의견만 보여야 합니다. 다른 수신자 명단은 보이지 않고 C에게는 의견이 없어야 합니다. 세 학생의 점수는 그대로여야 합니다.
5. **확인 응답** — A만 **확인했어요**를 누릅니다. 교수자 화면에서 A의 확인 시각과 B의 확인 대기를 확인합니다. 학생이 의견을 읽었더라도 확인 버튼을 누르기 전에는 대기로 표시됩니다.
6. **다른 좌석에서 복원** — A가 로그아웃하고 새 브라우저 프로필에서 본인 계정으로 로그인합니다. 과제의 **서버 제출본으로 이어서 실습**에서 버전 1을 열고 **교수자 피드백 보기**를 선택합니다. 앞서 확인한 문구가 나타나야 합니다. 확인 응답이 중복되지 않아야 합니다.
7. **입력 비교** — 입력 A와 B에 각각 숫자 `40`, `41`을 넣고 **비교 실행**을 누릅니다. 첫 답안은 두 값 모두 500을 출력합니다. `blocks = extra_minutes // 10` 다음에 나머지가 있으면 한 구간을 더하도록 코드를 수정합니다. 다시 실행해 500과 1000을 확인합니다. 공개 예제 세 개가 모두 통과해도 공식 점수는 여전히 60점이어야 합니다.
8. **재제출과 좌석 교대** — A가 **제출 전 확인하기**에서 과제와 코드를 확인하고 공식 제출합니다. 이번 100점과 이전 최고 60점을 확인합니다. 제출 기간 중 **복습하러 가기**로 열면 첫 답안의 피드백이 새 답안에 표시되지 않아야 합니다. 이전 의견과 확인 시각은 **공식 제출 이력**의 해당 버전에 남고 새 답안에는 복사되지 않아야 합니다. 같은 프로필에서 학생 포털 두 탭을 열고 로그아웃합니다. 양쪽 종료를 확인한 후 다른 계정으로 이전 학생의 코드와 의견이 보이지 않는지 확인하세요.
9. **피드백 이후 변화** — 교수자가 과제를 선택해 이 화면을 엽니다. 피드백 대상 2명 중 A의 점수 상승과 B의 재제출 대기를 확인합니다. C는 목록에 없어야 합니다. **재제출 대기**를 눌러 B만 보이는지 확인합니다.
10. **코드 비교** — **피드백 대상**을 눌러 A의 두 버전을 엽니다. 60점에서 100점으로 올랐고 테스트 3과 4를 통과했다면 초과 시간이 10으로 나누어떨어지지 않는 경우를 어떻게 처리했는지 확인합니다. 추가 제출이 아직 채점 중이면 완료·공개 전까지 점수 증감이 없어야 합니다. 학생이 교수자의 목록과 다른 학생의 답안을 열 수 없어야 합니다.

한 번에 1~100명을 선택하고 문구는 1,000자 이내로 씁니다. 자세한 절차는 [공통 피드백 대상 선택·확인·수정·철회](installation/Autograde-Institution-Python/source/docs/operations/python-batch-guidance.md)를 참고하세요.

## 6. 검수 후 새 백업과 복원 시험

채점 완료 후 4단계의 중지·상태 확인과 백업을 반복해 **R10.49.19 백업**을 새로 만드세요. 신규 설치는 설치 안내 7단계에 따라 백업하고 `root`를 지정합니다. 중지 상태에서 새 백업을 임시 경로로 복원해 검사합니다.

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
