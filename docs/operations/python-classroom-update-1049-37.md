# Autograde Python 수업 서버 R10.49.37 설치와 업데이트

전산 담당자가 **기관용 시험 서버**를 준비하고 교수자와 함께 모의 수업을 확인하는 절차입니다. `Autograde-Python-Update-R10.49.37.zip`에는 두 판의 서버, 웹 화면, 관리 도구와 비공개 채점 자료가 들어 있습니다. 교수자와 전산 담당자만 보관하고 학생에게는 수강 안내 링크를 전달하세요. 운영 배포 승인 전에는 분리한 장비와 합성 학생 계정으로 시험하세요.

| 현재 상태 | 진행 방법 |
|---|---|
| 처음 설치 | **준비 → A. 새 서버 설치 → C. 수업 확인** |
| 기관 설치본 R10.49.32, .33, .34, .35 또는 .36 | **준비 → B. 기존 서버 업데이트 → C. 수업 확인**. 중간 버전을 거치지 않고 같은 판의 .37으로 전환합니다. |
| 이미 R10.49.37 | B1에서 `up-to-date`와 판을 확인하고 B4의 프록시 설정과 C를 확인하세요. |
| R10.49.31 이하 | 해당 버전용 갱신 도구로 같은 판의 .32까지 먼저 전환하고 기동·백업을 확인하세요. |
| Git 파일럿, 클라우드, 수정한 배포본, 다른 판으로 변경 | 이 도구로 전환할 수 없습니다. 기존 설치와 데이터를 보존하고 별도 장비에서 A를 진행하세요. |

업데이트는 **표준판 → 표준판** 또는 **Google 선택판 → Google 선택판**으로 진행합니다. 완료 후 자동으로 이전 버전으로 돌아가는 기능은 없습니다. 업데이트 전 중단 시간과 복원 담당자를 정하세요.

## 먼저 확인할 사항

- 이 갱신판은 학기 정산의 미확정 이전 제출 안내, 수강생 엑셀 다운로드, 기존 공개 성적 교체 전 검토를 지원합니다. 성적표 공개 권한이나 학생의 점수는 자동으로 바꾸지 않습니다.
- 현재 성적표와 제출 이력 보존을 확인할 때는 이 ZIP의 `restore-checked.py`를 사용합니다. 설치된 .37의 기본 복원 명령만으로는 성적표 최초 공개 전 백업에 점수가 빠진 경우를 모두 확인할 수 없습니다. 도구가 실행될 때마다 두 판에 공통인 서버 코드를 표준판 원본에서 임시로 읽고 공개 내역 검사 모듈을 대조합니다. Google판도 ZIP 전체를 유지하세요. 설치된 파일은 수정하지 않습니다.
- 현재의 데이터 사본이 없으면 백업이 지금 공개된 성적과 같은지 검증할 수 없습니다. 이 도구는 대조를 생략할 수 없습니다. 원본이 유실된 재난 복구는 기관의 별도 복구 절차에 따르세요.

## 준비

1. 기관이 별도 경로로 받은 SHA-256과 ZIP을 대조하세요. Ubuntu는 `sha256sum Autograde-Python-Update-R10.49.37.zip`, macOS는 `shasum -a 256 Autograde-Python-Update-R10.49.37.zip`을 사용합니다. 내부 목록만으로는 발행자를 확인할 수 없습니다.
2. 기존 설치 경로 밖의 새 폴더에 ZIP 전체를 풀고 `maintain.py`와 `SHA256SUMS`가 있는 폴더로 이동합니다. 설치 소유자 계정으로 Bash를 열고 가상환경은 비활성화하세요. 아래 명령은 같은 터미널에서 실행합니다. **오류가 나면 다음 단계로 넘어가지 마세요.**
3. 아래 첫 검사에서 전부 `OK`인지 확인하세요. 도구를 실행할 때 `sudo`를 붙이지 마세요. 시스템 프록시 관리는 담당자가 별도로 수행합니다.

```bash
umask 077
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
```

```bash
python3.12 -IB -c 'import sys, sqlite3, ensurepip, venv; print(sys.version, sqlite3.sqlite_version, ensurepip.version())'
node --version
npm --version
git --version
nginx -v
docker info --format '{{.OSType}}'
```

Ubuntu 24.04 기준으로 Python 3.12, SQLite 3.37 이상, venv·pip, Node.js 24.15.0 이상 24.x 또는 26.x 정식 버전, npm, Git, Nginx와 Linux Docker 엔진이 필요합니다. Docker 출력은 `linux`여야 합니다. Python 채점 이미지와 고정 다이제스트, TLS 인증서와 기관 인증 정보는 별도입니다. 업데이트도 Python 환경과 Next.js를 다시 빌드합니다. 설치 계정에서 잠금 파일에 맞는 pip·npm 패키지를 받을 수 있는지 미리 확인하세요.

## A. 새 서버 설치

새 장비에서는 표준판을 권장합니다. Google 연동을 시험한다면 아래 첫 줄만 `kit=server/google.tar.gz`로 바꾸세요. 두 압축 파일은 같은 하위 경로를 사용하므로 한 판만 풉니다.

```bash
kit=server/standard.tar.gz
(
  set -eu
  mkdir new-install
  tar -xzf "$kit" -C new-install
  cd new-install/Autograde-Institution-Python
  if command -v sha256sum >/dev/null; then
    sha256sum -c SHA256SUMS
  else
    shasum -a 256 -c SHA256SUMS
  fi
)
```

모두 `OK`이면 **`new-install/Autograde-Institution-Python/START-HERE.md`의 1~5단계**를 순서대로 진행합니다. 설치 명령과 OS별 안내는 그 폴더에 있습니다.

1. 개인 설정 파일에 아직 없는 설치 경로, 웹과 API의 HTTPS 주소, 인증서, 접근 대역, 채점 이미지의 `@sha256:…` 전체를 입력하세요. `http_server`는 `uvicorn-asgi`, `instructor_assignment_languages`는 `python`으로 유지합니다. Google 선택판에서 연동을 쓸 때만 `google_client_enabled`를 켜고 기관용 클라이언트를 준비합니다.
2. `plan`에서 대상 경로와 두 주소를 확인하고 `preflight`에서 `digest_verified=true`를 확인합니다. `install`과 첫 관리자 생성 `init-admin`은 새 설치에서 한 번만 실행합니다.
3. 서버를 시작하고 HTTPS를 연결합니다. 기존 프록시가 있으면 생성된 설정을 검토해 병합하세요. 같은 포트에서 `proxy-start`를 반복하지 마세요. 관리자 MFA를 등록하고 복구 코드를 별도 보관합니다. 시험 분반을 만들고 개인 교수자 계정을 연결합니다.
4. `START-HERE.md` 6단계에서 모의 학생을 초대한 뒤 아래 C로 이동합니다. 새 설치에 B의 업데이트 명령을 실행할 필요가 없습니다.

## B. 기존 서버 업데이트

### B1. 대상과 변경 범위 확인

설치 폴더는 `deployment.json`, `installation.json`, `source/`, `.venv/`, `data/`가 있는 곳입니다. 실제 절대 경로를 입력하세요. 심볼릭 링크를 피하고 설치 경로, 도구를 푼 폴더, 임시 폴더와 백업 저장소를 분리하세요. 배포판 내부의 `deploy.py`로 직접 전환하지 마세요. **이번 ZIP의 외부 `maintain.py`**가 버전과 판을 검증합니다.

```bash
read -r -p '기존 설치 폴더의 절대 경로  ' root
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
df -h "$root" "${TMPDIR:-/tmp}"
du -sh "$root"
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`ok=true`와 다음 `result` 항목을 확인합니다. `current_release`, `target_release`, 판과 시작 버전을 기록하세요. 이전 프로그램 보관, 새 빌드와 백업 복원 시험을 위한 여유 공간이 필요합니다.

| 항목 | 전환 전 기대값 |
|---|---|
| `status`, `edition` | `upgrade-available`, 기존 `standard` 또는 `google` |
| `installed_version` → `requested_version` | R10.49.32~36 중 현재 버전 → R10.49.37 |
| `compatibility.reviewed_transition` | 시작 버전에 따라 `semester-r10.49.32-r10.49.37`, `semester-r10.49.33-r10.49.37`, `semester-r10.49.34-r10.49.37`, `semester-r10.49.35-r10.49.37`, `semester-r10.49.36-r10.49.37` 중 하나 |
| `compatibility.migration_required`, `rollback_supported` | 둘 다 `false` |

**SQLite 변경 범위**는 다음과 같습니다. 플랫폼 스키마 번호는 28을 유지합니다. .32에서 올라오면 첫 기동 시 Python 실습 임시본용 `python_practice_drafts` 테이블과 과제 삭제 시 임시본을 지우는 `erase_deleted_python_practice` 트리거가 생성됩니다. .33~36에서는 이미 저장한 임시본도 보존 여부를 확인하세요. 운영자가 SQL을 직접 실행할 필요는 없습니다.

### B2. 접수 중지와 백업

1. 모의 학생의 수강 상태, 기존 제출번호와 코드, 최근 점수·이전 최고점, 피드백 확인 상태를 기록합니다. .33 이상이면 임시본 저장 시각도 확인하세요. 공개 성적표의 버전, 학생별 시험·출석 점수와 공개한 열, 보류 중인 초안을 확인합니다. 기록은 접근 제한된 위치에 보관합니다. 학생에게 편집 중인 내용을 개인 저장소에 `main.py`로 저장하고 로그아웃하도록 안내합니다.
2. 외부 접속을 정비 화면이나 기관 접근 제어로 제한합니다. **과제의 웹 제출 허용 설정은 유지하세요.** 껐다 켜면 기존 임시본을 열지 못할 수 있습니다. 대기 중인 채점과 과제 검증 완료를 확인하고 외부 쓰기 작업과 자동 재시작을 중지합니다.
3. 현재 판의 설치 원본과 해시를 확보합니다. 배포 프로필, Nginx 설정, 인증서·개인키, Google 클라이언트 파일 등 기관 설정은 수업 백업과 별도로 보호해 보관합니다.

```bash
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running=false`를 확인하세요. 이 명령은 Nginx를 중지하지 않습니다. 설치 폴더 밖의 암호화된 저장소에 **아직 없는 새 폴더**를 지정하세요.

```bash
read -r -p '새 백업 폴더의 절대 경로  ' dest
mkdir -m 700 "$dest" &&
  python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

`result.archive`, `result.sha256`, `result.snapshot_id`를 기록합니다. 백업에는 수강 정보·코드와 인증 키가 포함됩니다. 이어서 파기 이력을 내보내고 백업으로 임시 복원을 연습하세요. **방금 만든 수업 백업 파일과 그 해시**를 입력합니다. 설치 ZIP의 해시를 사용하면 검사가 실패합니다.

```bash
"$root/.venv/bin/python" -IB -m autograde.operations_cli export-closure-history \
  --config "$root/pilot.csv" --output "$dest/closure-history.json"
read -r -p '수업 백업 파일의 절대 경로  ' archive
read -r -p '수업 백업의 SHA-256  ' digest
"$root/.venv/bin/python" -IB restore-checked.py rehearse-restore "$archive" \
  --sha256 "$digest" --compare-data-root "$root/data"
```

`offline_checks_passed=true`, `checks.submission_history_compared=true`, `restored=false`를 확인하세요. 임시 복원 연습은 실제 설치를 바꾸지 않습니다. 파기 이력과 검증값은 서버 밖에 별도 보관하고 수업 보관·삭제 때마다 갱신하세요. 백업 이후 자료가 바뀌었다면 중지 상태를 확인하고 새 폴더에서 백업부터 다시 진행합니다.

### B3. 서버와 웹 전환

```bash
python3.12 -ISB maintain.py --root "$root" upgrade \
  --backup "$archive" --backup-sha256 "$digest"
```

빌드가 끝날 때까지 같은 작업을 다시 실행하지 마세요. `status=upgraded`, `inspected_version`이 시작 버전, `installed_version=R10.49.37`, `portal_assets_verified=true`, `started=false`인지 확인합니다. `schema_verification`의 전후 스키마는 28이며 `data_changed=false`는 **기동 전 전환 단계**의 결과입니다.

```bash
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`up-to-date`와 `R10.49.37`을 모두 확인합니다. `deployment.json`과 `pilot.csv`를 다시 만들거나 `install`, `init-admin`을 실행하지 마세요.

### B4. 기존 Nginx 설정 병합

전환 도구는 기관 DNS·방화벽과 사용 중인 프록시 설정을 변경하지 않습니다. **기존 프록시에서 엑셀 다운로드에 일반 경로가 적용될 수 있습니다.** 작은 파일이 다운로드되더라도 학기 정산 전용 설정을 확인합니다. .32와 .33부터 사용한 프록시에는 교수자 요청 한도 분리 설정이 빠졌을 수 있습니다. .34 이상에도 이전 설정이나 기관 수정본이 남을 수 있습니다. B3 완료 후 또는 B1에서 이미 .37임을 확인한 뒤 ZIP을 푼 폴더에서 다음 읽기 전용 검사를 실행하세요.

```bash
python3.12 -ISB proxy-review.py --root "$root"
```

| 결과 | 다음 작업 |
|---|---|
| `separate-ready` | 설치 폴더의 생성 설정이 .37의 분리 설정과 일치합니다. **파일 대조 결과**입니다. 실행 중인 Nginx가 이 파일을 읽었는지, 공유 프록시가 별도 설정을 쓰는지는 담당자가 확인하세요. |
| `review-needed` | 이전 생성본과 일치합니다. `changes`의 `gradebook-xlsx`는 학기 정산 엑셀 경로, `faculty-rate-limit`는 교수자 요청 한도입니다. 원하면 아래 명령으로 비교용 후보 파일을 만듭니다. |
| `custom-config` | 기관 수정본입니다. 후보 생성 없이 운영자가 실제 적용 설정과 새 예시를 직접 대조하세요. |

`review-needed`일 때만 설치 경로 밖에 **존재하지 않는 새 파일명**을 지정합니다. 후보에는 기관 설정이 포함되므로 접근을 제한하세요. 후보 생성은 현재 설정을 수정하거나 Nginx를 재시작하지 않습니다.

```bash
python3.12 -ISB proxy-review.py --root "$root" --candidate "$HOME/nginx-37-candidate.conf"
```

수정이 필요하면 담당자가 사용 중인 설정 사본을 보관한 뒤 `$root/source/config/nginx-autograde-portal.conf.example`에서 누락된 부분만 병합합니다. 설치 전용 Nginx는 `$root/config/nginx.conf`, 공유 프록시는 기관이 관리하는 실제 설정을 확인하세요. 기관의 주소·포트·인증서·허용 대역·접근 로그 정책을 유지합니다. **예시나 후보 파일을 검토 없이 기존 설정 위에 복사하지 마세요.**

기존 `semester-results/` 다운로드 정규식의 `(?:grades\.csv|submissions\.zip|check\.html)` 부분을 `(?:grades\.csv|submissions\.zip|check\.html|gradebook\.xlsx)`로 바꿉니다. 기존 학기 정산 경로의 `proxy_read_timeout 120s`, `proxy_buffering off`, `access_log off`와 오류 로그 정책을 유지하세요. 학생 로그인이나 공개 파일 경로에는 적용하지 않습니다.

교수자 요청 한도 분리가 없는 경우에만 아래 1~2단계를 적용합니다. 3단계는 모든 설치에서 확인합니다.

1. `http {}` 안에 다음 선언을 한 번만 둡니다. `portal_web` 등 기존 영역은 유지합니다.

   ```nginx
   limit_req_zone $binary_remote_addr zone=portal_faculty:2m rate=10r/s;
   ```

2. 웹 서버 블록에서 예시의 `portal_faculty`가 있는 13개 위치만 아래 지시문으로 교체합니다. 교수자 실시간 이벤트, 성적·명단, 과제 ZIP과 채점 템플릿, 시험지, 자료 단건·일괄, 학기·개별 과제 가져오기, 콘텐츠, 확장, Python 코드, 문서·보고서 경로입니다. 각 본문 크기 제한과 `proxy_request_buffering off`를 유지합니다. 학생 로그인과 API의 한도를 일괄 변경하지 마세요.

   ```nginx
   limit_req zone=portal_faculty burst=20 nodelay;
   ```

3. 웹 서버 블록의 Next.js include와 `/app`, `/app/`, `/app/_next/static/`, `/student/api/` 경로를 확인합니다. `location ^~ /instructor/api/v1/`이 있으면 실시간 이벤트 정규식보다 우선합니다. 이 경우 해당 include의 `proxy_http_version 1.1`, `proxy_buffering off`, `proxy_cache off`와 기존 요청 한도를 유지하세요. API 전용 서버에는 웹 include를 추가하지 않습니다.

**변경한 경우에만** 실제 사용 중인 인스턴스를 검사하고 성공 후 다시 읽힙니다. 아래 둘 중 해당하는 절차 하나만 선택하세요.

- 기관 공유 Nginx가 Ubuntu의 기본 서비스인 경우 담당자가 `sudo nginx -t && sudo systemctl reload nginx`를 실행합니다. 별도 설정 경로나 관리 도구를 쓰면 그 절차를 따릅니다.
- 이 설치의 `proxy-start`로 이미 실행한 **독립 Nginx**인 경우 전용 설정과 PID 경로를 확인하고 아래를 사용합니다.

```bash
sudo nginx -p "$root/" -c "$root/config/nginx.conf" -t &&
  sudo nginx -p "$root/" -c "$root/config/nginx.conf" -s reload
```

검사나 재적용이 실패하면 접수를 열지 말고 변경 전 프록시 설정을 복구해 다시 검사하세요. 같은 포트에 다른 Nginx를 시작하지 마세요.

### B5. 서비스 기동

Google 연동이 켜진 설치는 `python3.12 -B "$app" check-google --profile "$profile"`에서 `google_client_ready=true`를 확인합니다. 이 명령은 로컬 파일만 검사합니다. 점검 장비의 접근을 허용한 상태에서 설치 소유자로 실행합니다.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

`running=true`이고 `internal`과 `https`의 각 항목이 모두 `true`인지 확인하세요. `production_ready=false`는 별도의 기관 인수가 남아 있다는 표시입니다.

## C. 수업 확인과 재개

1. 별도 브라우저 프로필에서 교수자와 모의 학생으로 로그인합니다. 기존 분반·과제·제출 이력·점수·피드백을 B2 기록과 비교합니다. Google 연동을 켰다면 허용한 로그인과 Classroom 기능만 시험 계정으로 확인합니다.
2. 시험 분반에서 **학생 명단 관리**로 합성 학번의 CSV 미리보기를 확인합니다. **계정 방식 확인 필요**인 학생은 명단과 가입 방식을 대조하세요. 교수자용 파일 업로드와 실시간 교실 화면도 확인합니다.
3. **새 과제 등록 → Python 실습 선택 → 자전거 요금 조건 바꾸기**에서 무료 시간 25분, 추가 단위 15분, 단위 요금 700원, 최대 4,200원을 사용합니다. 수령 기간과 **채점 완료 즉시 점수와 피드백 공개**를 확인하세요. 화면 공유를 끄고 생성된 정답·오답을 검증합니다. 이 조건으로 생성한 과제는 정답 100점, 오답 60점입니다. 시험 분반에서 **브라우저 + IDE**를 선택해 연습 ZIP과 웹 공식 제출을 허용합니다.
4. 학생이 생성된 오답을 **브라우저에서 실습**에 입력하면 예제 2/3을 통과합니다. **서버 임시본 → 서버에 임시 저장** 후 로그아웃하고 다른 브라우저에서 같은 학생으로 **임시본 불러오기**를 확인합니다. 제출 횟수는 그대로여야 합니다. 서버 임시본은 학생별·과제별 `main.py` 한 벌입니다. 저장하지 않은 편집 내용은 현재 탭에만 남습니다.
5. 첫 공식 제출의 접수번호와 60점을 확인합니다. `extra_minutes // 15`를 `(extra_minutes + 14) // 15`로 수정한 뒤 예제 3/3을 확인하고 재제출합니다. **이번 점수 100점 · 이전 최고 60점**과 교수자의 두 제출 코드 비교를 확인합니다. 응답이 늦으면 같은 탭에서 대기 후 **접수번호만 조회**로 먼저 확인하세요.
6. 관리자는 **서버·실습실 운영**에서 준비 상태와 **채점 작업 사본 점검**을 확인합니다. 표시된 용량은 처리 중·실패·과거 작업도 포함합니다. 점검은 파일을 삭제하지 않습니다. 작업 경로를 수동으로 비우지 마세요.
7. **과제·평가 → 학생별 결과·학기 정산 → 분반 전체 정산**에서 최신 제출과 공개 최고점을 비교하세요. **이전 제출 미확정**을 확인하고 **수강생 엑셀 저장**으로 받은 파일에서 학번의 앞자리 0과 미입력, 0점이 유지되는지 확인합니다. .37은 공개 결과의 접수증·시간·제출 크기 등이 불일치하면 이전 최고점에서 제외할 수 있습니다. 차이가 있으면 원기록을 확인하고 임의로 점수를 다시 공개하지 마세요.
8. 학생 화면에서 B2의 시험·출석 항목과 공개되지 않은 열의 비노출을 대조합니다. 갱신 전에 열어 둔 교수자 성적표 화면은 새로 열어 검토합니다. 미리보기 후 명단이 달라지면 공개가 보류됩니다. **학생 공개 내용 다시 확인**을 눌러 최신 명단을 검토합니다. 이미 공개된 성적표에 새 엑셀을 공개하면 전체가 교체됩니다. 실제 수업 성적표에는 연습 파일을 공개하지 마세요.
9. 공용 PC에서 로그아웃하고 내려받은 답안과 휴지통을 정리합니다. 기존 서버는 B2를 새 백업 폴더로 반복해 **.37 기동 이후의 백업과 복원 연습**을 완료하고 B5로 다시 시작하세요. 신규 설치는 `START-HERE.md` 7단계를 따릅니다. 확인이 끝난 뒤 자동 재시작과 접수를 재개합니다.

## 공개 이력과 대조한 복원

업데이트에 성공했다면 아래 복원 명령은 실행하지 않습니다. 복구가 꼭 필요한 경우에만 서비스를 중지하고, 백업 당시의 원래 절대 경로가 비어 있는지 확인합니다. 대상 폴더 자체가 없어야 하며 서버는 현재 수업의 일관된 보존 사본을 별도 위치에 가지고 있어야 합니다. 기존 데이터를 지우거나 비교 대상으로 빈 폴더를 사용하지 마세요. B2에서 확인한 백업과 별도 보관한 검사값을 사용합니다.

```bash
read -r -p '보존한 최신 data 사본의 절대 경로  ' reference
"$root/.venv/bin/python" -IB restore-checked.py rehearse-restore "$archive" \
  --sha256 "$digest" --compare-data-root "$reference"
```

검사 성공과 백업 번호를 확인한 후에만 복원합니다. 복원 단계에서도 보존 사본과 대조합니다. 성공하면 원래 절대 경로에 백업의 수업 데이터가 생성되며 기존 세션은 만료됩니다. 완료 후 B5와 C를 수행합니다.

```bash
"$root/.venv/bin/python" -IB restore-checked.py restore "$archive" \
  --sha256 "$digest" --compare-data-root "$reference" --target "$root/data"
```

## 중단·실패 시 판단

| 상황 | 먼저 할 일 |
|---|---|
| 대상 판·원본 해시·프로필이 맞지 않음 | 배포 경로와 버전을 확인하고 중단합니다. 매니페스트, 설치 기록, 해시나 DB를 직접 수정하지 마세요. |
| `student_publication_mismatch` | 성적표 최초 공개, 변경·철회, 학생별 값, 피드백 또는 자료의 공개 이력이 다릅니다. 최신 공개·변경 이후의 백업을 확보하고 재검사하세요. |
| 백업 불일치, `submission_history_mismatch`, `practice_draft_mismatch` | 최신 제출·채점·임시본 저장 또는 삭제 이후의 백업인지 확인합니다. 쓰기 중지를 확인하고 새 백업과 복원 연습을 진행하세요. |
| 빌드 실패, 응답 끊김 | 기존 작업이 끝났는지 확인하고 B1의 `upgrade-plan`부터 다시 실행합니다. 결과가 보이지 않아도 전환이 완료됐을 수 있습니다. |
| 내부 검사 실패 | `logs/portal.log`, `logs/web.log`, `logs/supervisor.log`와 내부 포트 점유, 채점 이미지·Docker 상태를 확인합니다. |
| HTTPS만 실패, 413·429·503, 화면이 열려도 조작이 안 됨 | B4에서 실제 선택되는 경로와 업로드 한도·요청 제한을 확인합니다. `portal_asset_errors`와 정적 파일 응답, DNS·인증서·접근 대역도 확인하세요. |

**미완료 전환 기록이 있다는 안내가 나온 경우에만** 서버와 갱신 프로세스가 모두 멈췄는지 확인하고 ZIP을 푼 외부 폴더에서 실행합니다. 설치본의 `source/`가 비어 있어도 이 도구를 사용합니다.

```bash
python3.12 -ISB maintain.py --root "$root" recover-upgrade
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`previous-restored`는 이전 프로그램 복구, `switch-completed`는 전환 완료, `no-pending-upgrade`는 처리할 중단 기록이 없다는 뜻입니다. 어떤 경우도 서비스를 자동으로 시작하지 않습니다. 실제 판과 버전, 데이터와 프록시 상태를 다시 확인하세요.

**완료된 전환은 `recover-upgrade`로 되돌릴 수 없습니다.** 새 버전 기동 후 문제가 생기면 접수와 쓰기를 차단하고 현재 자료를 보존하세요. 실제 복원은 원본 백업과 일치하는 판·버전의 별도 장비에 같은 경로로 새로 설치한 뒤 관리자 생성과 첫 기동 전에 검증합니다. 최신 제출·임시본·수강 권한과 파기 이력을 대조할 수 없으면 복원을 중단하세요. 과거 백업으로 최신 파기 이력을 덮어쓰지 마세요. 지원 요청에는 버전·판, 실패 단계와 요청 ID만 적고 학생 정보·인증 코드·쿠키·토큰과 개인키는 제외합니다.
