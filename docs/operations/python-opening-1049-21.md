# Autograde · Python 수업 기관 평가판 R10.49.21

기관 전산 담당자용입니다. 운영 서버에서 분리한 시험 장비와 합성 계정으로 설치·복원 절차를 검수하세요. 이 파일에는 서버와 Next.js 소스, 브라우저 연습용 파일, 설치 도구와 갱신 준비 도구가 들어 있습니다. 기관 인증서, 채점용 Docker 이미지, Google 인증 정보와 의존성 캐시는 포함하지 않습니다. 학생에게 이 묶음을 전달하지 마세요.

| 상황 | 시작 위치 |
|---|---|
| 수업을 처음 여는 교수자 | 설치 후 분반 홈의 **수업 시작 준비**에서 명단 등록, 운영 시작, 수강 연결, 과제 공개 순으로 확인합니다. |
| 새 장비 | 아래 1단계에서 설치 파일을 대조한 뒤 2단계에서 한 가지 판을 선택합니다. |
| 기관 설치 프로그램으로 설치한 R10.49.20 | 1단계 이후 3단계의 갱신 계획부터 확인합니다. 현재 판을 유지합니다. |
| 소스 저장소에서 직접 실행하는 서버, 그 외 평가판 | 이 갱신 도구의 적용 대상에서 제외됩니다. 기존 데이터를 유지하고 해당 배포 방식의 설치 기록을 확인하세요. |

## 검증 기록의 범위

`fresh-install.json`에는 각 판의 설치 파일 SHA-256과 합성 학생 20명으로 실행한 신규 설치 시험의 측정값을 담았습니다. 이 수치는 Mac 한 대의 결과입니다. 두 판 모두 개인 포털 계정으로 시험했습니다. Google 계정 승인과 Classroom 명단 동기화는 해당 기관의 테스트 계정으로 별도 점검하세요. 화면 캡처나 로그에 학생 정보, 비밀번호, 복구 코드가 포함되지 않도록 하세요.

## 1. 시험 준비

별도로 전달받은 ZIP의 SHA-256 및 제공자를 먼저 대조하고 새 경로에 풉니다. ZIP 안의 `SHA256SUMS`로 파일 손상이나 누락을 검사합니다. 발행자 신원 확인은 별도로 필요합니다. 이 문서가 있는 폴더에서 설치 소유자 계정으로 Bash를 열고 아래 명령을 한 단계씩 실행하세요. 오류가 나오면 해당 단계에서 멈추세요.

```bash
umask 077
bundle="$(pwd -P)"
if command -v sha256sum >/dev/null; then sha256sum -c SHA256SUMS; else shasum -a 256 -c SHA256SUMS; fi
python3.12 --version
node --version
npm --version
docker version
```

모든 파일이 OK여야 합니다. Python 3.12, 지원되는 Node.js 24.15 이상 24.x 또는 26.x, Linux 컨테이너를 실행할 수 있는 Docker와 해당 판에 맞는 의존성 준비가 필요합니다. 내부 포트 18080·18081·18082는 동시에 한 설치에서만 사용합니다. 수업 중인 장비에서 별도 설치 시험을 돌리지 마세요.

## 2. 처음 설치하는 경우

`standard`는 포털 개인 계정을 사용합니다. `google`에는 Google 연결에 필요한 클라이언트 라이브러리가 포함됩니다. Google 로그인과 Classroom 사용은 별도 기관 설정이 필요합니다. 두 판 중 하나의 `Autograde-Institution-Python.tar.gz`만 새 폴더에 풀고 **Autograde-Institution-Python/START-HERE.md**를 따릅니다. 푼 폴더 안의 **source/docs/operations/isolated-instructor-authoring.md**에 60점에서 100점으로 올리는 덧셈 과제 진행 순서가 있습니다. 기존 서버 갱신 단계는 건너뜁니다.

## 3. R10.49.20 설치 확인

운영 중에 계획만 확인할 수 있습니다. `root`에는 기존 설치의 `deployment.json`이 있는 절대 경로를 지정합니다. 아래 명령은 서버를 중지하거나 수업 데이터를 변경하지 않습니다.

```bash
read -r -p '기존 설치 폴더의 절대 경로  ' root
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
python3.12 -ISB "$bundle/prepare.py" --root "$root"
```

기존 판과 **R10.49.20 · upgrade-available**을 확인합니다. **up-to-date**이면 전환을 반복하지 않습니다. 설치 기록을 인식하지 못하면 현재 서버를 그대로 유지하세요. 표준판과 Google 선택판 사이의 교체 및 역방향 갱신은 지원하지 않습니다. 다음 명령은 설치 폴더 밖의 새 경로에 검증한 대상 판을 풉니다.

```bash
prepared="$bundle/prepared"
python3.12 -ISB "$bundle/prepare.py" --root "$root" --prepare "$prepared"
new="$prepared/Autograde-Institution-Python/source"
tool="$new/scripts/deploy/deploy.py"
```

## 4. 수업이 끝나면 백업 후 갱신

새 접수와 채점 작업이 끝났는지 확인합니다. 기관에서 구성한 서비스 자동 재시작을 멈추고 설정 파일과 인증 키를 별도 보호된 위치에 보관하세요. 기존 답안 두 건과 점수, 최근 피드백 등 비교할 합성 기록을 준비합니다. 아래의 백업 디렉터리는 설치 폴더 밖에 미리 만든 소유자 전용 폴더입니다.

```bash
read -r -p '보호된 백업 디렉터리 절대 경로  ' dest
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running=false`를 확인하고 백업을 만듭니다.

```bash
python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

`result.archive`와 `result.sha256`을 별도로 기록하고 아래에 입력합니다. 백업 후 새 제출이나 설정 변경이 있었다면 다시 중지한 뒤 새 백업을 만듭니다.

```bash
read -r -p '방금 생성한 백업의 절대 경로  ' archive
read -r -p '백업 생성 시 기록한 SHA-256  ' digest
python3.12 -B "$tool" upgrade --profile "$profile" --source-root "$new" \
  --backup "$archive" --backup-sha256 "$digest"
```

`status=upgraded`, `started=false` 및 `schema_verification`의 `verified=true`, `from_schema=28`, `to_schema=28`, `data_changed=false`를 확인하세요. 전환 중 중단된 경우 자동 기동을 멈춘 상태에서 `python3.12 -B "$tool" recover-upgrade --profile "$profile"`로 설치 상태부터 확인합니다. 구판 파일을 새 설치에 덮어쓰지 마세요.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

`internal`과 `https`의 모든 항목이 통과해야 합니다. 교수자 MFA, 수강생 수, 과제별 시작 파일과 비공개 검증 자료, 학생의 최신·이전 점수와 코드, 피드백 확인 시각을 대조합니다. 학생 PC에서 실제로 접속하고 합성 과제를 재제출한 뒤 새 판에서도 백업과 복원 시험을 진행합니다.

## 5. 오래된 백업을 구분하는 방법

복구에 앞서 서버를 중지하고 마지막 상태의 데이터 사본을 별도로 보존하세요. 위 갱신 전 백업과 별개로 **현재 설치에서 새로 만든 백업**과 그때 기록한 해시를 사용합니다. 현재 데이터 폴더를 비교 대상으로 사용하는 예행연습입니다.

```bash
read -r -p '새 버전에서 생성한 최신 백업의 절대 경로  ' latest
read -r -p '그 백업 생성 시 기록한 SHA-256  ' latest_digest
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$latest" \
  --sha256 "$latest_digest" --compare-data-root "$root/data"
```

`offline_checks_passed`와 `checks.submission_history_compared`가 참인지 확인합니다. 예행연습은 실제 데이터를 교체하지 않습니다. `submission_history_mismatch`가 나오면 학생의 공식 접수, 코드 버전, 점수, 재채점 또는 공개 이력이 다릅니다. 마지막 변경 이후 생성된 백업과 원본을 확인하세요. 비교 옵션을 제거해 계속하지 마세요. 원본 소실 시에는 별도 제출·점수·권한 및 파기 이력을 확보하고 기관의 복구 절차를 따르세요. 상세 복원 절차는 압축을 푼 Autograde-Institution-Python 폴더의 **source/docs/operations/institution-operations.md**에 있습니다.
