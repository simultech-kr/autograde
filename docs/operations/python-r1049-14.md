# Python 수업 서버 R10.49.14 · 기관 평가용

이번 버전은 공용 실습실에서 학생이 다른 탭을 열어 둔 채 로그아웃하거나, 로그아웃 중 연결이 끊기는 상황을 다룹니다. 이미 받은 답안·점수·교수자 피드백은 유지합니다. 학생이 종료 전에 제출하지 않은 코드는 복구되지 않을 수 있습니다.

전산 담당자가 실제 수업과 분리된 장비에서 모의 분반으로 평가합니다. 이 ZIP은 학생에게 배포하지 마세요.

| 현재 상태 | 진행 방법 |
| --- | --- |
| 새 장비 | 아래에서 모의 수업을 마친 뒤 시험 분반을 설치합니다. |
| R10.49.13 | 기존과 같은 판으로만 갱신합니다. 스키마 28을 유지하며 **이전 버전으로 되돌릴 수 없습니다.** |
| R10.49.12 | 먼저 같은 판의 R10.49.13으로 전환하고, 설치와 수업 백업을 검증합니다. |
| R10.49.11 | R10.49.12로 전환해 데이터 이전과 백업을 검증한 뒤 각 버전을 순서대로 적용합니다. |

## 파일과 장비 준비

`standard`는 포털 계정을 쓰는 표준판입니다. `google`은 기관이 Google 로그인과 Classroom을 각각 켤 수 있는 선택판입니다. 기관 인증 파일은 별도로 준비합니다.

원본 `Autograde-Python-Institution-R10.49.14.zip`의 SHA-256을 신뢰할 수 있는 별도 경로로 받은 값과 대조하세요. 설치 폴더 밖의 새 비공개 폴더에 압축을 풀고 이 문서가 있는 곳에서 Ubuntu는 `sha256sum -c SHA256SUMS`, macOS는 `shasum -a 256 -c SHA256SUMS`를 실행합니다. 하나라도 실패하면 중단하세요.

일반 사용자로 Python 3.12와 venv, SQLite 3.37 이상, Node.js 24.15.0 이상인 24.x 또는 26.x 정식판, npm, Git, OpenSSL, Nginx와 로컬 Linux Docker를 준비합니다. 외부 패키지 저장소에 연결할 수 없으면 `OFFLINE.md`를 확인하세요. 아래 명령은 Bash에서 한 단계씩 실행하고 오류가 나면 멈춥니다.

## 새 장비에서 모의 학생 20명으로 점검하기

내부 포트 18080~18082를 비워 두세요. Google 선택판은 아래에서 `edition=google`을 사용합니다.

**Ubuntu 24.04 x86-64**에서는 별도로 받은 같은 버전의 `Autograde-Ubuntu.pyz`도 출처와 SHA-256을 확인하세요. 원본 ZIP과 점검기를 같은 폴더에 두고 그곳에서 컨테이너 밖의 일반 사용자로 실행합니다.

```bash
edition=standard
python3.12 -ISB Autograde-Ubuntu.pyz --edition "$edition" --verify-only
python3.12 -ISB Autograde-Ubuntu.pyz --edition "$edition"
```

**장비 점검 통과** 후 아래 명령을 실행합니다. 채점기가 없는 장비에서 기관이 첫 등록을 허용한 경우에만 끝에 `--install-grader`를 추가하세요. 첫 등록에는 Docker의 containerd 이미지 저장소가 필요합니다.

```bash
python3.12 -ISB Autograde-Ubuntu.pyz --edition "$edition" --run
```

**Apple Silicon Mac arm64**에서는 압축을 푼 폴더의 `arm64/GRADER.md`를 따라 로컬 채점기를 준비합니다. 이 문서가 있는 폴더에서 `--verify-only`로 설치본과 검사기가 일치하는지 확인한 뒤 `--run`으로 모의 수업을 실행하세요.

```bash
edition=standard
(cd "$edition" && python3.12 -ISB Web-Class.pyz --verify-only)
(cd "$edition" && python3.12 -ISB Web-Class.pyz --run)
```

**모의 수업 통과** 후 이번 실행에서 출력한 경로의 `classroom-20.html`과 `classroom-20.json`을 함께 보관합니다. 공식 제출 40건, 점수 조회 40건, 최신 제출본 복원 20건과 재제출 후 첫 답안에 남은 피드백 및 확인 시각을 대조하세요. 두 판에 동봉한 예시는 Apple Silicon Mac에서 얻은 결과입니다. **Ubuntu 실장비와 실제 Google 계정 연동은 아직 검증하지 않았습니다.** 교내망과 실제 좌석에서도 별도로 시험하세요.

모의 수업은 임시 서버에서 끝납니다. 시험 분반을 계속 사용하려면 선택한 판의 `Autograde-Institution-Python.tar.gz`를 빈 폴더에 풀고 `Autograde-Institution-Python/START-HERE.md`에 따라 새 서버 설치, HTTPS, 관리자 MFA와 분반 등록을 마친 뒤 아래의 자리 교대와 피드백 확인 절차를 진행하세요.

## R10.49.13에서 갱신하기

### 1. 가동 중에 같은 판의 프로그램 준비

설치 소유자 계정으로 이 문서가 있는 폴더에서 진행합니다. `root`를 기존 `deployment.json`이 있는 실제 설치 경로로 바꾸고 설치 밖의 Python을 사용하세요. 기존 설치에 `install`이나 `init-admin`을 다시 실행하지 마세요.

```bash
umask 077
root=/srv/autograde/classroom
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
python3.12 -ISB prepare.py --root "$root"
```

`R10.49.13`와 `upgrade-available`이 나오면 판과 두 릴리스 식별자를 기록합니다. `up-to-date`이면 다시 전환하지 말고 기동과 백업 상태를 확인하세요. 아래 `prepared`는 도구가 새로 만드는 경로입니다. 이 단계까지는 서비스와 수업 데이터를 변경하지 않습니다.

```bash
python3.12 -ISB prepare.py --root "$root" --prepare "$PWD/prepared"
new="$PWD/prepared/Autograde-Institution-Python/source"
tool="$new/scripts/deploy/deploy.py"
```

### 2. 중지와 백업

학생 접속을 제한하고 제출·채점 완료 후 예약 작업과 자동 재시작을 중지하세요. 분반, 제출 수, 점수와 피드백 확인 시각을 기록합니다. `dest`는 설치 밖에 미리 만든 소유자 전용 백업 폴더로 바꿉니다.

```bash
dest=/var/backups/autograde
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running`이 `false`일 때만 백업합니다. 이전 프로그램 원본과 설정, 키도 안전하게 보관하세요.

```bash
python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

### 3. 전환과 첫 기동

방금 만든 수업 백업의 `result.archive`와 `result.sha256`을 별도로 보관하고 아래에 입력합니다. 백업 이후 쓰기 작업이 있었다면 중지 상태부터 확인하고 다시 백업하세요.

```bash
read -r -p "수업 백업 절대 경로  " archive
read -r -p "수업 백업 SHA-256  " digest
python3.12 -B "$tool" upgrade --profile "$profile" --source-root "$new" \
  --backup "$archive" --backup-sha256 "$digest"
```

`status`가 `upgraded`이고 `started`가 `false`인지 확인합니다. `schema_verification`에서 `verified`는 `true`, `from_schema`와 `to_schema`는 모두 28, `data_changed`는 `false`여야 합니다. 일치하면 아래 명령으로 시작합니다. `check`의 `internal`과 `https`가 모두 통과해야 합니다. 교수자 MFA로 로그인해 전환 전 기록과 대조하세요.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

## 공용 PC 두 탭에서 로그아웃 확인하기

학생 포털의 로그인과 시간 제한은 그대로 유지합니다. 일반 Chrome 창의 탭을 닫는 것만으로는 로그아웃되지 않습니다. 두 탭의 알림은 같은 Chrome 프로필의 같은 로그인에서만 동작합니다.

1. 브라우저 실습을 허용한 시험 분반에서 모의 학생 A로 로그인합니다. 과제를 열어 예제 코드를 한 줄 수정한 뒤 실습 편집기를 닫습니다. 첫 번째 탭을 닫지 마세요.
2. 같은 Chrome 프로필의 두 번째 탭에서 학생 포털을 열어 **로그아웃**을 누릅니다. 다른 탭에 확인이 필요한 답안이 있다는 안내에서 **계속 작업하기**를 선택합니다. 첫 번째 탭에서 원래의 수정 사항을 확인합니다.
3. 두 번째 탭에서 다시 로그아웃하고 **다른 탭의 작업도 지우고 로그아웃**을 선택합니다. 첫 탭에는 종료 안내만, 두 번째 탭에는 로그인 입력란이 보여야 합니다. 교수자 화면에 새 제출이 발생하지 않았는지 확인하세요.
4. 통신 오류로 종료를 확인하지 못한 경우 자리를 넘기지 마세요. 연결을 복구하고 **로그아웃 다시 시도**를 누릅니다. 다른 탭에서 새로 로그인했다면 이전 탭의 재시도는 새 계정을 로그아웃시키지 않습니다.
5. 모의 학생 B로 로그인합니다. 이전 학생의 코드·점수·피드백이 보이지 않아야 합니다. B도 로그아웃합니다. 내려받은 파일과 휴지통, 클립보드, IDE, Google 계정은 별도로 점검하세요.

별도 좌석 시작 도구를 사용한다면 PC에 설치된 Chrome의 전용 창을 모두 종료하고 **정리 완료**까지 확인합니다. 서버 업그레이드만으로 학생 PC에 시작 도구가 설치되지는 않습니다.

## 교수자와 학생 화면에서 피드백 확인하기

1. 모의 학생 A의 공개된 최신 제출에 교수자가 **제출·채점 현황 → 피드백 작성**으로 의견을 남깁니다. **피드백 확인 대기** 필터에는 최신 제출의 피드백에 아직 확인 응답이 없는 학생이 표시됩니다. 이미 읽은 학생도 포함될 수 있습니다.
2. A가 **지금 확인할 실습 → 새 피드백이 있는 과제 → 교수자 피드백 보기**에서 제출 버전과 의견을 확인합니다. 학생 B에게 A의 의견이 보이지 않아야 합니다.
3. A가 **확인했어요**를 누르면 교수자 화면에서 **피드백 · 학생 확인**과 확인 시각을 대조합니다. 점수는 그대로여야 합니다. 재제출 뒤에는 첫 답안의 의견과 확인 시각이 새 답안으로 옮겨가지 않았는지 확인합니다.

## 새 백업과 복원 시험

신규 설치는 `START-HERE.md`의 중지와 백업 절차를 따르고 `root`에 설치 폴더의 절대 경로를 지정합니다. 갱신한 서버는 채점 완료 후 2단계의 중지와 상태 확인을 반복하고 `running`이 `false`이면 같은 백업 명령으로 **R10.49.14 백업을 새로 만듭니다**. 새 파일과 해시를 별도로 보관하고 중지 상태에서 임시 복원 시험을 진행하세요.

```bash
read -r -p "새 백업 절대 경로  " new_archive
read -r -p "새 백업 SHA-256  " new_digest
"$root/.venv/bin/python" -I -m autograde.operations_cli rehearse-restore \
  "$new_archive" --sha256 "$new_digest" --compare-data-root "$root/data"
```

복원 시험에 성공한 뒤에만 서버를 다시 시작하고 `check`와 교내 좌석 접속을 확인한 후 예약 작업과 학생 접속을 재개하세요.

전환 중 `run/upgrade.json`이 남았다면 중지 상태에서 설치 밖에 준비한 새 도구로 `python3.12 -B "$tool" recover-upgrade --profile "$profile"`을 실행합니다. 이 명령은 중단된 전환을 정리합니다. 완료한 전환은 취소할 수 없습니다. 복구나 대조에 실패하면 접속을 차단하고 원본, 로그와 백업을 보존하세요.
