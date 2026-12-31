# Autograde Python 수업 서버 R10.49.39 설치와 업데이트

전산 담당자와 교수자가 **분리된 기관 시험 서버**에서 합성 학생 두 명으로 수업을 점검하는 절차입니다. `Autograde-Python-Update-R10.49.39.zip`에는 서버 두 판과 관리 도구, 비공개 채점 자료가 있습니다. 전산 담당자와 교수자만 보관하고 학생에게는 수강 안내 링크를 전달하세요. 실제 수강생 데이터는 사용하지 마세요.

| 현재 상태 | 진행 순서 |
|---|---|
| 새 시험 장비 | 준비 → A. 처음 설치 → C. 수업 점검 |
| 기관판 R10.49.38 | 준비 → B. 기존 설치 갱신 → C. 수업 점검 |
| 이미 R10.49.39 | 준비 → B1에서 `up-to-date` 확인 → B4의 프록시 대조 → C. 수업 점검 |
| R10.49.37 이하 | 해당 버전의 갱신 절차에 따라 같은 판의 .38까지 전환하고 기동·백업부터 확인하세요. |
| Git 파일럿, 클라우드, 수정본, 판 변경 | 이 갱신 도구의 대상에서 제외됩니다. 기존 설치와 데이터를 보존하고 별도 장비에서 A를 진행하세요. |

**이번 판의 변경점**

- 학생이 몰릴 때 다른 학생의 제출 파일 처리를 기다리는 시간을 줄였습니다. 파일 준비를 끝낸 시점에 수강 권한·마감과 남은 시도 횟수를 다시 확인합니다. 채점 대기 중에는 새로 제출하지 말고 접수번호로 상태를 확인하세요.
- 채점 작업자가 서로 다른 실행공간을 동시에 준비합니다. Docker에서 답안의 표준 출력은 채점기가 직접 읽습니다. 개별 실행 컨테이너의 `docker logs`에는 결과가 남지 않습니다. 교수자는 학생별 결과와 채점 피드백에서 확인하세요.
- 기존 과제의 채점 규칙을 유지합니다. 갱신 전후 같은 문제로 재제출과 성적표 공개 이력을 확인하세요. 기존 서버의 설정과 학생 데이터는 바꾸지 않습니다.
- 표준판과 Google 연동판은 각각 같은 판으로만 갱신할 수 있습니다. **전환이 완료되면 자동으로 되돌릴 수 없습니다.** 작업 시간과 복구 담당자를 정하고 중지 후 백업과 복원 연습을 마치세요.

## 준비

1. 기관이 별도 경로로 받은 SHA-256과 ZIP을 대조하세요. Ubuntu는 `sha256sum Autograde-Python-Update-R10.49.39.zip`, macOS는 `shasum -a 256 Autograde-Python-Update-R10.49.39.zip`을 사용합니다. ZIP 내부의 목록만으로 배포 출처를 확인할 수는 없습니다.
2. 기존 설치 경로 밖의 새 폴더에 ZIP 전체를 풀고 `maintain.py`와 `SHA256SUMS`가 있는 폴더로 이동합니다. 설치 소유자 계정으로 Bash를 열고 가상환경은 비활성화하세요. 아래 명령은 같은 터미널에서 실행합니다. 시스템 프록시 관리 외의 명령은 일반 사용자로 실행하세요.
3. 아래 검사에서 모든 파일이 `OK`여야 합니다. **오류가 발생하면 다음 단계로 진행하지 마세요.**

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

Ubuntu 24.04 기준으로 Python 3.12, SQLite 3.37 이상, venv·pip, Node.js 24.15.0 이상 24.x 또는 26.x 정식 버전, npm, Git, Nginx와 Linux Docker 엔진이 필요합니다. Docker 출력은 `linux`여야 합니다. Python 채점 이미지와 고정 다이제스트, TLS 인증서와 기관 인증 정보는 별도로 준비합니다. 갱신할 때도 Python 환경과 Next.js를 다시 빌드하므로 설치 계정에서 잠금 파일에 맞는 pip·npm 패키지를 받을 수 있어야 합니다.

## A. 처음 설치

첫 수업에는 표준판을 권장합니다. Google 연동을 시험할 때만 첫 줄을 `kit=server/google.tar.gz`로 바꾸세요. 두 압축 파일의 하위 폴더명이 같으므로 한 판만 풉니다.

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

모두 `OK`이면 **`new-install/Autograde-Institution-Python/START-HERE.md`**를 열고 해당 폴더에서 진행합니다.

1. 1~2단계에서 새 설치 경로, 웹·API의 HTTPS 주소, 인증서, 허용 대역과 채점 이미지의 전체 `@sha256:…`을 설정하세요. `http_server`는 `uvicorn-asgi`, `instructor_assignment_languages`는 `python`으로 유지합니다. Google 연동을 사용할 때만 Google판의 `google_client_enabled`를 켜고 기관용 클라이언트를 준비합니다.
2. `plan`에서 경로와 두 주소, `preflight`에서 `digest_verified=true`를 확인합니다. 3~4단계의 `install`, `init-admin`, 기동과 HTTPS 연결을 진행하세요. 기존 Nginx가 있으면 생성 설정을 검토해 병합하고 같은 포트에서 `proxy-start`를 중복 실행하지 마세요.
3. 5단계에서 관리자 MFA를 등록하고 복구 코드를 별도로 보관합니다. 시험 분반을 만들고 개인 교수자 계정을 연결합니다. 모의 학번 `990001`, `990002`를 등록하고 **수업 운영 시작**을 누릅니다. 6단계의 준비 상태 점검과 모의 학생 초대·수강 확인을 두 학생 모두 마친 뒤 C로 이동합니다.

## B. 기존 설치 갱신

### B1. 판과 전환 계획 확인

설치 폴더는 `deployment.json`, `installation.json`, `source/`, `.venv/`, `data/`가 있는 곳입니다. 심볼릭 링크를 거치지 않는 실제 절대 경로를 입력하세요. 설치 폴더, 갱신 도구, 임시 폴더와 백업 저장소를 분리합니다. **이번 ZIP에서 꺼낸 외부 `maintain.py`**를 사용하세요.

```bash
read -r -p '기존 설치 폴더의 절대 경로  ' root
profile="$root/deployment.json"
app="$root/source/scripts/deploy/deploy.py"
df -h "$root" "${TMPDIR:-/tmp}"
du -sh "$root"
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`ok=true`와 다음 `result` 항목을 확인합니다. 시작 버전·판과 `current_release`, `target_release`를 기록하세요. 이전 프로그램 보관, 새 빌드, 백업과 임시 복원을 위한 여유 공간을 확인합니다.

| 항목 | R10.49.38에서 전환 전 기대값 |
|---|---|
| `status`, `edition` | `upgrade-available`, 현재의 `standard` 또는 `google` |
| `installed_version` → `requested_version` | `R10.49.38` → `R10.49.39` |
| `compatibility.reviewed_transition` | `performance-r10.49.38-r10.49.39` |
| `compatibility.migration_required`, `rollback_supported` | 둘 다 `false` |

SQLite 플랫폼 스키마는 28을 유지합니다. SQL을 직접 실행하지 마세요. 이미 .39이고 `up-to-date`이면 B2~B3을 건너뜁니다. `upgrade-plan`은 백업 검사와 재기동 시험을 대신하지 않습니다.

### B2. 접수 중지와 최신 백업

1. 모의 수강 상태, 제출번호·코드, 이번 점수와 이전 최고점, 피드백, 임시본 저장 시각을 기록합니다. 공개 성적표의 버전·항목·값과 비공개 초안을 확인합니다. 기록은 접근을 제한한 위치에 보관하세요.
2. 학생에게 편집 중인 내용을 `main.py`로 저장하고 로그아웃하도록 안내합니다. 기관 접근 제어로 접수를 제한하고 채점·검증이 끝나면 외부 쓰기 작업과 자동 재시작을 중지합니다. **과제의 웹 제출 허용 설정은 유지하세요.** 껐다 켜면 기존 임시본을 열지 못할 수 있습니다.
3. 현재 판의 설치 원본과 해시, 배포 프로필, Nginx 설정, 인증서·개인키와 Google 클라이언트 파일을 수업 백업과 별도로 보호해 보관하세요.

```bash
python3.12 -B "$app" stop --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
```

`running=false`를 확인합니다. Nginx는 별도로 유지됩니다. 백업에는 수강 정보·코드·인증 키가 포함됩니다. 설치 경로 밖의 암호화된 저장소에 아직 없는 새 폴더를 지정하세요.

```bash
read -r -p '새 백업 폴더의 절대 경로  ' dest
mkdir -m 700 -- "$dest" &&
  python3.12 -B "$app" backup --profile "$profile" --destination "$dest"
```

`result.archive`, `result.sha256`, `result.snapshot_id`를 기록합니다. 파기 이력과 검증값은 서버 외부에 별도로 보관하고 수업 보관·삭제 시마다 갱신하세요. 다음 명령에는 **방금 만든 수업 백업 파일과 그 해시**를 입력합니다.

```bash
"$root/.venv/bin/python" -IB -m autograde.operations_cli export-closure-history \
  --config "$root/pilot.csv" --output "$dest/closure-history.json"
read -r -p '수업 백업 파일의 절대 경로  ' archive
read -r -p '수업 백업의 SHA-256  ' digest
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$archive" \
  --sha256 "$digest" --compare-data-root "$root/data"
```

백업 번호가 일치하고 `offline_checks_passed=true`, `restored=false`, `checks.submission_history_compared=true`여야 합니다. 이 연습은 임시로 복원하며 설치 데이터를 교체하지 않습니다. 백업 이후에 제출, 성적 공개나 설정 변경이 발생하면 중지와 백업부터 다시 진행하세요. **B3에서 .39 내장 명령으로 같은 백업을 다시 확인하세요.**

### B3. 전환과 공개 이력 재검사

```bash
python3.12 -ISB maintain.py --root "$root" upgrade \
  --backup "$archive" --backup-sha256 "$digest"
```

빌드가 끝날 때까지 중복 실행하지 마세요. `status=upgraded`, `inspected_version`이 시작 버전, `installed_version=R10.49.39`, `portal_assets_verified=true`, `started=false`인지 확인합니다. `schema_verification`의 전후 스키마는 28입니다. `data_changed=false`는 서비스 기동 전 전환 단계의 결과입니다.

```bash
python3.12 -ISB maintain.py --root "$root" upgrade-plan
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$archive" \
  --sha256 "$digest" --compare-data-root "$root/data"
```

`up-to-date`와 `R10.49.39`을 확인합니다. B2의 백업 번호, 검사 결과와 함께 `checks.identity_history_compared=true`, `access_review_required=false`를 확인하세요. `student_publication_mismatch`가 나오면 서비스를 열지 말고 최신 공개 내역과 백업 시점을 대조하세요. `deployment.json`과 `pilot.csv`를 다시 만들거나 `install`, `init-admin`을 실행하지 마세요.

### B4. Nginx 경로 대조

갱신 도구는 기관 DNS·방화벽과 실행 중인 프록시 설정을 변경하지 않습니다. 아래 명령은 설치 폴더의 생성 설정을 읽습니다. 실행 중인 Nginx가 어떤 설정을 읽는지는 운영자가 확인하세요.

```bash
python3.12 -ISB proxy-review.py --root "$root"
```

| 결과 | 진행 방법 |
|---|---|
| `separate-ready` | 기본 .38과 .39의 설정은 같습니다. 실행 중인 프록시도 같은 경로를 쓰는지 확인하세요. |
| `review-needed` | `changes`의 `gradebook-xlsx`는 정산 엑셀 다운로드, `faculty-rate-limit`는 교수자 요청 한도입니다. 아래 명령으로 비교용 후보를 받을 수 있습니다. |
| `custom-config` | 기관 수정본입니다. 후보 생성 없이 실제 설정과 예시를 직접 대조하세요. |

`semester_post_route=web-default`이면 성적표 반영은 기본 웹 경로를 사용합니다. `manual-review`이면 해당 POST의 실제 전달 경로를 확인하세요. `profile_edition`은 프로필의 Google 클라이언트 설정을 표시합니다. 패키지 판과 갱신 가능 여부는 B1의 `edition`과 `status`로 판단합니다.

`review-needed`에서만 설치·도구 폴더 밖의 새 파일명을 지정합니다. 후보에 기관 설정이 포함되므로 접근을 제한하세요. 후보 생성은 파일 교체나 서비스 재시작을 하지 않습니다.

```bash
python3.12 -ISB proxy-review.py --root "$root" --candidate "$HOME/nginx-39-candidate.conf"
```

필요한 변경만 `$root/source/config/nginx-autograde-portal.conf.example`과 대조해 병합하세요. 설치 전용 Nginx는 `$root/config/nginx.conf`, 공유 프록시는 기관의 실제 설정을 확인합니다. 기존 파일을 보존하고 주소·포트·인증서·허용 대역·로그 정책을 유지하세요.

- **성적표에 반영**은 웹 서버의 `POST /courses/{분반}/instructor/semester-results/gradebook`에서 처리합니다. 일반 교수자 양식과 같은 Python 웹 경로로 전달합니다. 엑셀 업로드 경로 `/gradebook/import`와 별개입니다.
- **수강생 엑셀 저장**은 `semester-results/` 다운로드 정규식에 `(?:grades\.csv|submissions\.zip|check\.html|gradebook\.xlsx)`를 사용합니다. `proxy_read_timeout 120s`, `proxy_buffering off`, `access_log off`와 오류 로그 정책을 유지하세요.
- 기존 설정에 교수자 요청 한도가 빠졌다면 `http` 안에 `limit_req_zone $binary_remote_addr zone=portal_faculty:2m rate=10r/s;`를 한 번만 선언하고, 예시에서 `portal_faculty`를 사용하는 13개 위치에만 `limit_req zone=portal_faculty burst=20 nodelay;`를 적용하세요. 기존 본문 크기 한도, 버퍼링 설정, 학생 로그인과 API의 요청 한도를 유지합니다.
- 웹 서버에서 Next.js include와 `/app`, `/app/`, `/app/_next/static/`, `/student/api/`를 확인합니다. `location ^~ /instructor/api/v1/`은 실시간 이벤트 정규식보다 우선하므로 include의 `proxy_http_version 1.1`, `proxy_buffering off`, `proxy_cache off`를 유지하세요. API 전용 서버에는 웹 include를 추가하지 않습니다.

**설정을 변경한 경우에만** 실행 중인 인스턴스의 설정을 검사하고 성공 후 다시 읽힙니다. Ubuntu 기본 서비스는 담당자가 `sudo nginx -t && sudo systemctl reload nginx`를 실행합니다. 별도 인스턴스는 기관 절차를 따릅니다. 이 설치의 `proxy-start`로 실행한 독립 Nginx에서만 전용 설정과 PID 위치를 확인하고 아래 명령을 사용하세요.

```bash
sudo nginx -p "$root/" -c "$root/config/nginx.conf" -t &&
  sudo nginx -p "$root/" -c "$root/config/nginx.conf" -s reload
```

검사나 적용에 실패하면 접수를 열지 말고 변경 전 설정을 복구해 다시 검사하세요.

### B5. 서비스 기동

Google 연동이 켜져 있으면 `python3.12 -B "$app" check-google --profile "$profile"`에서 `google_client_ready=true`를 확인합니다. 이 명령은 로컬 파일만 확인합니다. 점검 장비에서만 접속할 수 있는 상태로 서비스를 시작합니다. 이미 기동 중이면 `status`와 `check`만 실행하세요.

```bash
python3.12 -B "$app" start --profile "$profile"
python3.12 -B "$app" status --profile "$profile"
python3.12 -B "$app" check --profile "$profile"
```

`running=true`이고 `internal`과 `https`의 각 항목이 모두 `true`여야 합니다. `production_ready=false`는 별도의 기관 인수가 남아 있다는 표시입니다.

## C. 수업 점검과 재개

교수자, 학생 A와 B, 조교·평가자는 서로 다른 브라우저 프로필을 사용합니다. 이전 탭은 닫고 새로 로그인하세요. 갱신한 서버에서는 B2의 기록을 먼저 대조합니다. Google 연동판은 허용한 로그인과 Classroom 기능을 시험 계정으로 확인하세요.

### 기존 분반 확인

**갱신한 경우** B2에서 기록한 학생의 제출번호, 코드·점수 이력, 피드백과 임시 저장 시각을 대조하세요. 교수자 화면의 초안·공개 버전과 학생 화면의 공개 항목도 확인합니다. 불일치하면 기존 데이터를 보존하고 재개를 보류하세요.

- 갱신 전부터 있던 모의 과제에서 학생이 저장한 코드를 열고 수정하여 재제출합니다. 새 접수번호와 채점 결과를 확인하고, 교수자 화면에서 기존 제출과 비교합니다. 이번 점수가 더 낮아도 이번 점수와 이전 최고점이 각각 보여야 합니다.
- 이미 공개한 성적표의 실습 점수는 재제출만으로 바뀌지 않아야 합니다. 최신 정산을 반영하고 새 공개본을 미리 검토한 뒤 공개하세요.

### 실습과 재제출

1. 시험 분반에서 **새 과제 등록 → Python 실습 선택 → 자전거 요금 조건 바꾸기**를 엽니다. 무료 시간 25분, 추가 단위 15분, 단위 요금 700원, 최대 4,200원으로 초안을 만듭니다. 수령 기간과 **채점 완료 즉시 점수와 피드백 공개**를 확인합니다.
2. 화면 공유를 중지하고 생성된 정답 100점과 오답 60점을 검증합니다. **브라우저 + IDE**를 선택해 연습 ZIP과 웹 공식 제출을 허용하고 공개합니다. 학생 B는 미제출로 둡니다.
3. 학생 A가 오답으로 예제 2/3을 확인하고 **서버 임시본 → 서버에 임시 저장**을 누릅니다. 다시 로그인해 임시본을 복원합니다. 첫 공식 제출 60점과 접수번호를 확인합니다. `extra_minutes // 15`를 `(extra_minutes + 14) // 15`로 바꿔 예제 3/3을 확인하고 재제출합니다. 교수자 창에서 **이번 점수 100점 · 이전 최고 60점**과 두 코드의 차이를 확인합니다.

### 성적표와 열람 권한

1. **모의 분반에서만** 교수자의 **성적표 관리**에서 학번·중간고사·출석·교수자 메모 열이 있는 엑셀을 올립니다. A는 87점과 8점, B는 0점과 10점을 입력합니다. 중간고사와 출석만 골라 미리보기 후 공개합니다. 조교·평가자 계정에서 성적표 메뉴가 보이지 않고 같은 분반의 성적표 주소도 열리지 않아야 합니다.
2. **학생별 결과·학기 정산 → 분반 전체 정산**에서 이번 과제를 선택하고 **공개 최고점 → 기준 적용 · 조회 → 과제별 점수와 합계 → 성적표에 반영**을 누릅니다. 검색과 관계없이 전체 수강생의 비공개 초안이 생깁니다. 학생 창에는 기존 공개본이 유지되어야 합니다.
3. **실습 점수 반영 내역**에서 합산 과제와 배점·채점 기준 차이를 확인합니다. 서로 다른 배점도 원점수로 합산합니다. **선택 항목으로 학생 화면 미리보기 → 현재 공개본과 비교**에서 교수자 메모가 없고 시험·출석이 유지되는지 확인합니다. **선택 항목 학생 공개**는 성적표 전체를 교체합니다.
4. 양쪽 학생 창에서 **내 점수 → 시험·출석 성적**을 엽니다. A는 시험 87점·출석 8점·실습 100점, B는 시험 0점·출석 10점·실습 미입력이어야 합니다. 상대방의 점수와 교수자 메모가 보이면 접수를 열지 마세요.
5. 새 초안을 미리본 뒤 A가 한 번 더 제출합니다. 이전 검토 화면에서 공개를 시도하면 보류되고 기존 공개본이 유지되어야 합니다. **최신 정산에서 다시 반영**으로 검토를 시작합니다. 전체 합계에 새 주차를 넣을 때는 전체를 다시 선택하세요. **합계만**을 골라도 앞서 만든 실습 점수 열은 함께 갱신됩니다.

**마무리**. 관리자가 **서버·실습실 운영**에서 채점 대기와 작업 사본 상태를 확인합니다. 공용 PC를 로그아웃하고 내려받은 파일과 휴지통을 정리하세요. 갱신한 서버는 B2를 새 폴더로 반복해 .39에서 마지막 성적 공개 후의 백업과 복원 연습을 마치고 B5로 기동합니다. 신규 설치는 `START-HERE.md` 7단계를 따릅니다. 모든 확인 후 자동 재시작과 접수를 재개하세요. 수업 보관은 학생 기록을 파기하므로 서버 종료 용도로 사용하지 마세요.

## 복구가 필요한 경우

**정상 전환 후에는 실제 복원을 실행하지 마세요.** 아래는 .39에서 만든 백업과, 중지된 최신 `data`의 보존 사본이 모두 있을 때의 절차입니다. 보존 사본을 먼저 확보하고 기존 데이터를 지우지 마세요. 원본 유실로 최신 사본이 없다면 기관의 재난 복구 절차를 따르세요.

1. 별도 장비의 원래 절대 경로에 백업과 동일한 판·버전·기관 ID로 새로 설치합니다. `install` 직후 관리자 생성과 첫 기동 전에 멈춥니다. 설치기가 만든 빈 `data/`와 초기 설정을 유지하세요.
2. B1처럼 새 장비의 `root`, `profile`, `app`을 설정합니다. B2에서 별도 보관한 백업 번호와 해시를 준비하고 최신 파기 이력을 확인합니다.

```bash
read -r -p '수업 백업 파일의 절대 경로  ' archive
read -r -p '수업 백업의 SHA-256  ' digest
read -r -p '보존한 최신 data 사본의 절대 경로  ' reference
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$archive" \
  --sha256 "$digest" --compare-data-root "$reference"
```

3. B3의 검사 결과와 백업 번호를 대조한 후에만 **새 설치의 복원 명령**을 실행합니다. 이 명령은 설치 ID와 빈 대상 경로를 확인하고 보존 사본과 다시 대조합니다.

```bash
python3.12 -B "$app" restore --profile "$profile" --archive "$archive" \
  --sha256 "$digest" --compare-data-root "$reference"
```

4. `restored=true`, `started=false`와 백업 번호를 확인합니다. 기존 세션은 만료됩니다. 다시 `init-admin`을 실행하지 마세요. B4~B5와 C에서 권한·명단·제출·임시본·공개 내용과 프록시를 대조한 뒤 재개합니다.

## 중단·실패 시 판단

| 상황 | 먼저 할 일 |
|---|---|
| 대상 판·원본 해시·프로필 불일치 | 설치 경로와 버전을 확인합니다. 배포 목록, 설치 기록, 해시나 DB를 직접 수정하지 마세요. |
| `student_publication_mismatch` | 성적표 최초 공개·변경·공개 중지 또는 학생별 자료 등 공개 이력이 다릅니다. 마지막 변경 이후 백업으로 다시 확인하세요. |
| `submission_history_mismatch`, `practice_draft_mismatch` | 최근 제출·채점·임시 저장·삭제 이후의 백업인지 확인합니다. 비교 대상을 빈 폴더로 바꾸지 마세요. |
| 빌드 실패, 응답 끊김 | 갱신 프로세스가 끝났는지 먼저 확인합니다. 끝났다면 B1의 `upgrade-plan`으로 실제 상태부터 확인합니다. |
| 내부 검사 실패 | `logs/portal.log`, `logs/web.log`, `logs/supervisor.log`와 내부 포트, 채점 이미지·Docker 상태를 확인하세요. |
| HTTPS 실패, 413·429·503, 화면 조작 실패 | B4의 실제 적용 경로, 본문 한도, 요청 제한, `portal_asset_errors`와 정적 파일 응답, DNS·인증서·허용 대역을 확인하세요. |

**미완료 전환 기록이 있을 때만** 서버와 갱신 프로세스가 모두 멈췄는지 확인하고 ZIP을 푼 폴더에서 실행합니다. 설치본의 `source/`가 비어 있어도 외부 도구를 사용합니다.

```bash
python3.12 -ISB maintain.py --root "$root" recover-upgrade
python3.12 -ISB maintain.py --root "$root" upgrade-plan
```

`previous-restored`는 이전 프로그램 복구, `switch-completed`는 전환 완료, `no-pending-upgrade`는 처리할 기록이 없다는 뜻입니다. 서비스는 자동으로 시작하지 않습니다. 판·버전, 데이터와 프록시를 다시 확인하세요. 지원 요청에는 판·버전, 실패 단계와 요청 ID만 적고 학생 정보, 비밀번호·인증 코드·쿠키·토큰·개인키는 제외하세요.
