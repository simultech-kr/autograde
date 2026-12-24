# Next.js 교수자 조회 파일럿 실행

Python 포털과 Next.js를 한 터미널에서 함께 실행하려면 `./scripts/run-portal.sh --config pilot/portal.https.local`을 사용합니다. 최초 빌드·사전 검사·종료 방법은 [통합 실행기 안내](pilot-full-stack-launcher.md)를 참고합니다. 기존 HTTPS의 `/app` Nginx 연결과 아래 기능 활성화 절차는 별도로 적용합니다.

새 교수자 화면은 `/app`에서 수업 선택과 제출·채점 현황 조회만 제공합니다. 과제 등록·수정·삭제, 학생 관리, 제출 코드·루브릭 상세는 기존 교수자 화면으로 연결합니다. 학생 웹 20010과 IDE API 20000의 기존 주소와 제출 데이터는 바꾸지 않습니다.

기능은 기본적으로 꺼져 있습니다. 기존 서버 설치를 갱신하고 시험할 수업을 지정한 뒤 내부 Next.js 프로세스와 프록시를 연결합니다. 이 절차는 일반 학생 코드 실행의 보안 승인을 대신하지 않습니다.

## 메뉴 연결 적용 · 2026-11-19

학생 시작 버튼과 교수자 메뉴의 학생 포털은 `/app/student`로 연결한다. 교수자 결과 메뉴는
허용된 수업에서 `/app?course_key=...`로 연결하며, 기존 `/courses/{course}/instructor/submissions`
주소도 같은 화면으로 이동한다. 과제 선택·검색·페이지의 알려진 조회 조건만 전달하며 담당 수업 인증은 유지한다.
Next.js 장애 시 새 결과 화면의 `화면 이용에 문제가 있나요?`에서 기존 화면을 열거나
기존 제출 현황 주소에 `?legacy=1`을 붙인다. 기능 비활성화 시 기본 메뉴는 기존 화면을 사용한다.

기존 CSV가 비활성화 상태라면 서버에서 다음 명령으로 필요한 변경을 검토하고 적용한다.
이 명령은 두 Next 설정만 바꾸며 원본 CSV를 같은 폴더에 백업한다. 수업 권한·인증 방식·DB·포트·Nginx는 바꾸지 않는다.
명시한 목록이 새 화면을 허용할 전체 목록이며 `course_key`는 실제 서버 키여야 한다.

```sh
.venv/bin/python scripts/configure_portal_ui.py --config pilot/portal.https.local --courses come2201 come3105
.venv/bin/python scripts/configure_portal_ui.py --config pilot/portal.https.local --courses come2201 come3105 --apply
./scripts/run-portal.sh --config pilot/portal.https.local --build
```

이미 실행 중인 통합 실행기는 먼저 정상 종료한 뒤 다시 실행한다. 백업 경로는 적용 결과의 `backup` 필드에 표시된다.
활성화 후 교수자 로그인 → 수업 → `제출·채점 현황`에서 새 화면과 실제 자료 조회까지 확인한다.
학생은 포털 안내 → `학생 포털 시작` → 로그인 → 내 수업에서 과제·자료·점수를 확인한다.

## 0 Git 업데이트와 적용 전 확인

**R8.5 기관 설치본**은 [설치 안내서 9단계](../../scripts/deploy/INSTITUTION-PYTHON.md#9-같은-서버에서-프로그램-갱신하기)와 [공용 IP 실습실 설정](#r85-공용-ip-실습실의-요청-제한)을 따릅니다. 아래 Git·수동 빌드 절차는 저장소에서 직접 운영하는 파일럿의 절차입니다.

갱신 전에 Nginx가 저장소나 교체되는 `source` 폴더의 예제를 직접 include하는지 확인하세요. 직접 참조한다면 현재 파일을 보관하고, 담당자가 검토한 사본을 별도의 고정 경로에서 참조하도록 먼저 분리합니다. 다음에 다른 서비스 때문에 Nginx 설정을 다시 읽을 때 검토 전 변경까지 적용되는 일을 방지합니다.

서버 적용은 운영자가 직접 수행합니다. **`git pull`만으로 새 화면이 공개되지는 않습니다.** Python 갱신·재시작, Node 빌드·실행, 20010 Nginx 경로 추가, CSV 활성화가 필요합니다. 학생 API 20000과 기존 `/instructor`의 경로는 변경하지 않습니다.

현재 운영 중인 저장소 루트에서 브랜치와 로컬 변경을 확인하고, 복귀에 사용할 현재 커밋을 기록합니다.

```sh
git status --short
git branch --show-current
git rev-parse --short HEAD
```

브랜치가 `main`이고 보존해야 할 로컬 변경이 없을 때만 갱신합니다. 다른 브랜치나 충돌이 있으면 강제 초기화하지 말고 먼저 변경 내용을 확인합니다.

```sh
git pull --ff-only origin main
git rev-parse --short HEAD
```

현재 CSV와 Nginx 설정, Python 실행 명령·서비스 이름을 확인하고 보호된 위치에 설정 복사본을 남깁니다. 실제 roster, 데이터 디렉터리, 인증 키를 Git에 넣거나 예제 파일로 교체하지 않습니다. Python 재시작은 진행 중인 실습이 없는 시간에 수행합니다.

이 안내는 이미 교수자 웹을 사용하는 **신뢰된 파일럿 환경**의 조회 화면 추가입니다. `grading_runtime`이 `docker` 또는 `podman`인 경우 기존 서버와 동일하게 `--isolated`를 전달하고 격리 실행 조건을 유지합니다. 격리 환경에서 시작 오류가 나면 먼저 해당 오류를 해결합니다. 새 화면을 띄우려고 `grading_runtime`을 `pilot-local`로 낮추거나 기존 격리를 해제하지 않습니다.

## 1 서버 코드와 웹 빌드

저장소 루트에서 기존 Python 가상환경에 변경된 코드를 설치합니다. 새 데이터 폴더를 만들거나 기존 DB를 초기화하지 않습니다.

```sh
.venv/bin/python -m pip install -e '.[dev]'
```

Node.js 26.x 또는 24.15.0 이상인 24.x와 npm을 준비하고 별도 터미널에서 실행합니다. 기본 버전은 `web/.nvmrc`, 지원 범위와 의존성은 [웹 프로젝트](../../web/package.json)와 lockfile을 따릅니다. 운영 서버에서 `npm update`로 임의 갱신하지 않습니다.

```sh
cd web
npm ci
npm run typecheck
npm test
npm run build
npm start
```

웹 프로세스는 내부 `127.0.0.1:18082`에서만 실행합니다. 외부 방화벽에 18082를 추가하지 않습니다. 개발 서버 대신 production build를 시험합니다. 운영 서비스 등록에는 [별도 계정 실행 예제](../../config/environments/autograde-next.service.example)를 참고하고 설치 위치와 Node 실행 경로를 실제 환경에 맞춥니다. Node 계정에는 Python 데이터·서명 키·교수자 자격 파일 접근 권한을 주지 않습니다.

서비스 예제의 `/opt/autograde/web`, `/usr/bin/node`, `autograde-web` 계정은 실제 서버에 맞춰야 합니다. `ProtectHome=true`이므로 홈 디렉터리의 checkout이나 nvm 실행 파일을 그대로 지정하면 시작이 거절될 수 있습니다. 보호 옵션을 무작정 해제하지 말고 전용 설치 위치와 지원되는 Node 실행 경로를 준비합니다. 서비스 계정이 웹 빌드·의존성은 읽을 수 있고 Python의 데이터·키는 읽을 수 없는지 실제 파일 권한을 확인합니다.

## 2 기존 CSV에 시험 수업 지정

현재 사용 중인 포털 CSV의 기존 값과 데이터 경로를 유지합니다. 다음 항목을 추가하거나 같은 키의 기존 행을 수정합니다. 키를 중복으로 추가하면 시작이 거절됩니다. 처음에는 새 API를 꺼 둔 채 한 수업만 지정하고, 4단계에서 활성화합니다.

```csv
instructor_assignment_web_enabled,true
instructor_next_results_enabled,false
instructor_next_course_keys,come2201
```

`instructor_next_course_keys`는 표시 코드가 아니라 서버의 실제 `course_key`입니다. 분반이 `come2201-2026-2-01`로 등록되어 있으면 그 키를 사용합니다. 첫 수업 검증 후 `come2201;come3105`처럼 세미콜론으로 추가할 수 있으며 공백·와일드카드는 넣지 않습니다. 교수자는 이 목록과 자신의 담당 수업 권한에 모두 포함되는 수업만 볼 수 있습니다. 새 사용자나 비밀번호를 따로 생성하지 않습니다.

HTTPS 프록시 구성에서는 기존 설정이 다음 형태인지 확인합니다. 예제 값을 그대로 덮어쓰기보다 실제 CSV와 비교합니다.

```csv
public_base_url,https://ai.cbchoi.info:20000
listen,127.0.0.1
port,18080
web_public_base_url,https://ai.cbchoi.info:20010
web_port,18081
```

Python 코드 갱신 후 기존 프로세스를 정상 종료하고 같은 CSV로 다시 시작합니다. 서비스로 관리 중이면 기존 서비스를 재시작하고 두 번째 프로세스를 중복 실행하지 않습니다. 직접 실행할 때는 다음 명령의 경로를 실제 운영 CSV로 바꿉니다.

```sh
.venv/bin/autograde-pilot --config pilot/portal.https.local.csv
```

새 수업은 교수자 포털에서 [수강 명단 등록](student-membership.md)을 진행합니다. Next.js를 켜기 위해 명단을 다시 등록하거나 학생 비밀번호를 바꿀 필요는 없습니다.

## 3 Nginx에 새 화면만 연결

[포털 예제](../../config/nginx-autograde-portal.conf.example)의 **20010 웹 server 블록 안**에만 Next.js 경로 설정을 포함합니다. 아래는 담당자가 검토한 사본을 보관한 경우의 예시입니다. 실제 운영 경로로 바꾸세요. 20000 API 블록에는 추가하지 않습니다.

기존 예제의 `grade.example.edu`와 인증서 경로는 자리표시자입니다. **실제 `ai.cbchoi.info`의 Nginx 파일 전체를 이 예제로 덮어쓰지 않습니다.** 도메인과 인증서를 유지합니다. include를 바꾸기 전에 [실행기 안내의 Nginx 영역 설정](pilot-full-stack-launcher.md)을 따라 `http`에 `portal_web`, `portal_pages`, `portal_assets`, `portal_asset_connections`가 한 번씩 정의되어 있는지 확인합니다. 기존 설치의 `portal_web` 하나만 있으면 새 include의 구문 검사가 실패합니다.

```nginx
include /etc/nginx/autograde/nginx-next.locations.conf;
```

[Next.js 경로 설정](../../config/nginx-autograde-next.locations.conf.example)은 `/app`과 하위 경로를 Next.js로, `/instructor/api/v1/`과 `/student/api/`를 Python 웹 서버로 전달합니다. Node에는 인증 헤더·쿠키를 전달하지 않습니다. 기존 `/courses/`, `/instructor` 및 교수자 ZIP 업로드 경로는 그대로 둡니다.

새 경로는 학생 검색어가 요청 주소에 포함되므로 access log뿐 아니라 요청 주소를 포함할 수 있는 Nginx 원문 error log도 기록하지 않습니다. 장애 관측에는 상태 확인과 Python의 안전한 요청 ID·오류 분류를 사용합니다. 원문 프록시 오류가 필요하면 검색어·쿠키·인증 정보가 제거되는 별도 수집 구성을 검토한 뒤 적용합니다.

### R8.5 공용 IP 실습실의 요청 제한

같은 학교망의 여러 학생이 한 IP로 접속하면 로그인 직후 과제 수령, 자료 조회와 IDE 요청이 집중됩니다. R8.5는 이 요청들을 분리하고 로그인은 IP별 제한과 서버 이름별 제한을 함께 적용합니다. **Next.js include는 R8.4와 같습니다.** 웹을 다시 빌드하거나 include만 교체해도 다음 설정은 적용되지 않습니다.

기관 설치의 `upgrade-plan`에서 `reviewed_transition`이 `classroom-proxy-r8.4-r8.5`이면 `proxy_policy`는 `manual-review-required`입니다. **갱신과 복귀 모두 기존 설정 파일을 덮어쓰거나 Nginx를 다시 시작하지 않습니다.** 담당자가 운영 중인 설정과 include를 먼저 보관하고 다음 순서로 검토하세요.

1. **기관 설치본**은 검증한 R8.5 평가 ZIP과 그 안의 설치 tar.gz를 기존 설치 폴더 밖에 각각 풉니다. 설치 장비에서 ZIP을 푼 폴더로 이동해 아래 Bash 명령을 실행합니다. **Git 파일럿**은 [포털 예제](../../config/nginx-autograde-portal.conf.example)와 현재 설정을 직접 비교하고 2번부터 진행하세요.

```bash
read -r -p '새 배포본의 Autograde-Institution-Python 폴더 절대 경로 > ' kit
read -r -p '기존 설치 폴더 절대 경로 > ' root
python3.12 -IB export_classroom_proxy.py \
  --source "$kit/source" --profile "$root/deployment.json" \
  --output "$HOME/Autograde-proxy-review-R8.5"
```

검토 도구는 설치·원본 경로 밖의 **새 폴더**에 `nginx.conf`와 `nginx-next.locations.conf`만 생성합니다. 심볼릭 링크를 피하고 기존 출력 폴더를 재사용하지 마세요. 생성된 include는 실제 설치 경로의 `config/nginx-next.locations.conf`를 가리킵니다. 검토 폴더에서 곧바로 실행하면 두 검토 파일의 조합을 검사할 수 없습니다.

2. 운영 중인 `http` 블록에 다음 네 영역을 한 번씩 정의합니다. 해당 영역의 `limit_req`와 이를 사용하는 `location`을 한 묶음으로 비교합니다. 표의 값은 R8.5 예제의 요청 제한이며 학생 정원과 무관합니다.

| 요청 영역 | 키와 초당 요청 수 | 적용 범위와 순간 요청 처리 |
| --- | --- | --- |
| `portal_signin` | `$server_name`, 8회 | 웹 `location = /student/api/login`에서 `burst=64 delay=4`. 기존 `portal_web burst=100 nodelay`도 함께 둡니다. |
| `portal_course` | `$binary_remote_addr`, 10회 | 웹 `location ^~ /student/api/course/` 아래 수업 요청에 `burst=160 nodelay`를 적용합니다. 최신 예제에서는 [분반 링크의 수령 코드 발급](asgi-portal.md#분반-링크의-수령-코드-발급)에도 이 영역을 사용합니다. |
| `portal_api_reads` | `$binary_remote_addr`, 30회 | IDE의 수락 과제 목록·카탈로그, 시작 파일, 제출 상태·결과 조회에 `burst=200 nodelay`를 적용합니다. |
| `portal_api_uploads` | `$binary_remote_addr`, 20회 | IDE의 과제별 `submissions`와 `learning-checkpoints` 업로드에 `burst=100 nodelay`와 `proxy_request_buffering off`를 적용합니다. |

웹의 로그인과 수업 경로는 각각 정확 일치와 더 긴 접두어로 일반 `/student/api/`보다 먼저 선택되며 모두 `127.0.0.1:18081`로 전달됩니다. IDE의 조회·업로드 정규식이 별도의 `^~ /v1/`에 가려지지 않는지 확인하세요. IDE 요청은 `127.0.0.1:18080`에서 처리합니다. 기기 인증과 수령 코드 교환은 기존 `portal_api` 제한을 유지합니다. 학교의 도메인·인증서·허용 대역, 원본 Origin과 쿠키, 접근 로그 제한, 업로드 크기와 기존 연결 제한을 보존하세요.

3. **담당자가 검토한 최종 설정**을 검사하고 성공한 경우에만 다시 불러옵니다. 학교 공용 Nginx는 기관의 승인 절차와 서비스 관리 방식을 따릅니다. 아래 두 가지 중 사용 중인 프록시에 해당하는 명령만 선택하세요.

**시스템 기본 설정을 사용하는 경우**

```sh
sudo nginx -t && sudo nginx -s reload
```

**기관 설치에서 시작한 전용 프록시인 경우**에는 위에서 입력한 `root`가 실제 설치 경로인지 확인합니다.

```sh
: "${root:?기존 설치 폴더 절대 경로를 먼저 지정하세요}"
sudo nginx -t -p "$root/" -c "$root/config/nginx.conf" &&
  sudo nginx -p "$root/" -c "$root/config/nginx.conf" -s reload
```

4. [동시 수업 시험 절차](../testing/python-institution-install.md#r85-동시-수업-시험과-프록시-검토)는 전용 장비 안에서 동작합니다. 적용 확인은 실제 실습실에서 모의 계정으로 로그인 → 과제 수령 → IDE 다운로드 → 제출·재제출 → 최신 점수·이전 최고점 조회까지 진행하세요. HTTP 429가 반복되면 로그인과 수업 경로, IDE 조회와 업로드 중 어느 단계인지 구분하고 해당 영역과 실제 적용 경로부터 확인합니다. 인증 제한을 일괄 해제하지 마세요.

문제가 생기면 보관한 프록시 설정과 include를 함께 복구하고 같은 방식으로 검사한 뒤 다시 불러옵니다. 프로그램만 이전 버전으로 복귀하면 프록시 설정은 그대로 남습니다.

## 4 한 수업을 활성화하고 교수자가 확인

외부 HTTPS에서 새 화면과 내부 Node 상태가 연결되고, 기존 웹·학생 API도 정상인지 확인합니다. 상태 확인은 5단계의 내부 주소와 다음 외부 주소를 각각 사용합니다. `/app`이 404이면 새 프록시 경로, 502·503이면 Node 상태를 먼저 점검하며 TLS 검증을 끄지 않습니다.

```sh
curl --fail https://ai.cbchoi.info:20010/app/healthz
curl --fail https://ai.cbchoi.info:20010/readyz
curl --fail https://ai.cbchoi.info:20000/readyz
curl --fail https://ai.cbchoi.info:20000/v1/healthz
```

실제 학교 도메인과 포트를 사용하세요. 웹과 IDE API 모두 `/readyz`에 응답할 수 있습니다. IDE 쪽 `/v1/healthz` 응답에서 `service`가 `autograde-ide-api`인지 확인하면 웹으로 잘못 전달되는 상황을 구분할 수 있습니다.

정상 연결 후 CSV에서 다음 항목만 변경합니다. 다음 신규 API 요청부터 반영되므로 다시 시작할 필요는 없습니다.

```csv
instructor_next_results_enabled,true
```

1. `https://ai.cbchoi.info:20010/app`에 접속하고 교수자 인증 안내를 따릅니다.
2. 개인 교수자 계정 또는 기존 공유 교수자 인증을 사용합니다. 인증 진입은 Python이 처리합니다.
3. 담당 수업과 실습 과제를 선택합니다. 제출·미제출, 채점 대기·완료·확인 필요 상태로 필터링합니다.
4. 이번 제출 점수와 이전 최고점을 따로 확인합니다. 채점 대기·실패를 0점으로 표시하지 않습니다.
5. 제출 상세 링크로 기존 코드·이력 화면을 엽니다. 관리 변경도 기존 화면에서 수행합니다.

인증되지 않은 브라우저에는 점수·학생 목록이 보여서는 안 됩니다. 인증 없이 새 API를 호출하면 401, 인증 후 비활성화·수업 제외 시에는 `next_ui_disabled` 오류가 나야 합니다. 기본 기능을 여는 것과 인증을 없애는 것은 다릅니다. 담당 교수자만 새 주소를 이용하도록 안내합니다.

목록을 읽는 동안 제출·채점으로 순서가 바뀌면 새 결과 알림이 표시됩니다. 알림을 반영하면 1페이지부터 최신 목록으로 돌아갑니다. 서로 다른 시점의 페이지를 자동으로 섞지 않습니다. 목록의 제출 건수는 학생 수와 다를 수 있으며 수업 전체/과제별 범위를 표시합니다.

Basic 인증에는 명확한 로그아웃·계정 전환 제약이 있습니다. 새 화면은 비밀번호를 저장하거나 쿠키 삭제만으로 로그아웃에 성공했다고 표시하지 않습니다. 공용 교수자 PC에서는 사용 후 브라우저 인증 정보를 정리하고 창을 종료합니다. 인증 실패·권한 회수·기능 해제 때에는 기존 결과를 비우고 주기 조회를 중지합니다.

## 5 상태 확인과 즉시 복귀

```sh
curl --fail http://127.0.0.1:18082/app/healthz
curl --fail http://127.0.0.1:18081/readyz
curl --fail http://127.0.0.1:18080/readyz
```

Next 상태 응답은 화면 프로세스만 확인합니다. Python 웹·학생 API 상태를 각각 확인해야 합니다. Node 중단 시 Nginx의 독립된 503 안내에서 기존 교수자 화면으로 이동할 수 있습니다.

문제가 있으면 CSV를 다음처럼 저장합니다.

```csv
instructor_next_results_enabled,false
```

재시작 없이 다음 신규 API 요청부터 차단됩니다. 화면 링크만 숨기지 않습니다. 파일이 없거나 잘못 저장된 경우에도 신규 API는 닫히며 기존 서버 설정을 실시간으로 바꾸지는 않습니다. 이미 처리 중인 요청은 취소하지 않습니다. 이후 기존 `/instructor`를 사용하고 필요하면 Next include·프로세스를 중지합니다. **DB를 백업 시점으로 되돌리거나 접수된 학생 제출을 다시 보내지 않습니다.**

## 로컬 검증과 공개 조건

자동 시험과 실제 HTTPS 프록시 인수 결과를 구분합니다. [검증 기록](../testing/nextjs-pilot.md)을 확인하고 다음을 운영 환경에서 통과한 뒤 시험 수업에 공개합니다.

- 새 프로필 Chrome·Edge·Safari의 인증 진입 → 복귀 → 수업·결과 조회.
- 담당하지 않는 수업 접근 차단과 수업 제외·기능 해제 시 열린 탭의 차단.
- 현재 0점/이전 최고점, 새 제출 대기, 페이지 전환 중 새 제출, 구 화면 집계 동등성.
- 실제 실습실 NAT, HTTPS 프록시, Node 장애 복귀와 두 IDE 제출 회귀.

전체 CRUD·학생 인증 화면·루브릭 편집의 Next.js 전환은 이번 단계에 포함하지 않습니다.
