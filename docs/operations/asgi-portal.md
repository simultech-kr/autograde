# Python 수업용 웹·IDE 서버 선택과 복구

40명이 한 교실에서 학생 포털을 함께 여는 상황을 기준으로 점검하는 절차다. 새 시험 설치에서 진행한다. 수업 중인 설치의 데이터와 포트는 그대로 둔다.

| 상황 | 선택 |
|---|---|
| 개인 노트북에서 합성 수업 시연 | 준비된 [Python 시연 절차](python-class-demo.md)를 사용한다. 기존 내장 서버가 기본이다. |
| HTTPS 뒤에서 컨테이너로 채점하는 기관 시험 | `uvicorn-asgi`를 명시하고 `--isolated`로 실행한다. 웹과 IDE API가 같은 선택을 따른다. |
| 기존 파일럿에 호스트 실행 과제가 남아 있음 | [과제와 기록 이전 절차](isolated-instructor-authoring.md)를 먼저 확인한다. 같은 DB에 서버 두 개를 연결하지 않는다. |

## 1. 별도 시험 설치 준비

**기관 설치기**에서는 [프로필 설정](deployment-installers.md#python-수업용-asgi-서버-선택)에 따라 `http_server`를 `uvicorn-asgi`로 지정한다. `plan` → 새 경로에 설치 → `status` 순으로 선택을 확인한다. 생성된 `deployment.json`과 `pilot.csv`의 서버 선택이 다르면 중지된다. 두 파일을 한 세트로 관리한다. 설치기를 사용했다면 아래 소스 실행 단계를 건너뛴다.

**소스에서 시험**하려면 저장소 루트에 별도 가상환경을 만든다. Python 3.12와 Node.js 26.x 또는 24.15.0 이상인 24.x를 사용한다.

```sh
python3.12 -m venv .venv-portal-test
. .venv-portal-test/bin/activate
python -m pip install -e '.[server]'
python -m pip check
python -c 'import uvicorn, h11; print(uvicorn.__version__, h11.__version__)'
```

이 버전은 Uvicorn 0.54.0과 h11 0.16.0 조합을 검사한다. 의존성이 누락되거나 일치하지 않으면 시작을 거부한다. 기본 서버로 자동 전환하지 않는다.

전용 DB·자료 경로와 테스트 계정을 가진 시험용 CSV에 다음 항목을 맞춘다. 아래는 변경할 항목만 발췌한 것이다. 웹과 API의 외부 HTTPS 주소는 각각 `web_public_base_url`, `public_base_url`에 실제 인증서와 일치하게 지정한다.

```csv
listen,127.0.0.1
external_access_mode,disabled
http_server,uvicorn-asgi
grading_runtime,docker
instructor_assignment_web_enabled,true
instructor_assignment_languages,python
instructor_runner_image,registry.school.example/autograde/python@sha256:<승인한 64자리 다이제스트>
```

[Python 채점 이미지](isolated-instructor-authoring.md)를 로컬 컨테이너 런타임에서 먼저 확인한다. Podman은 `grading_runtime,podman`으로 선택할 수 있다. Python 전용 이미지에는 C/C++ 출제를 켜지 않는다.

```sh
CONFIG=/srv/autograde-test/pilot.csv
python scripts/run_portal.py --config "$CONFIG" --isolated --build
```

처음에는 웹 의존성을 설치하고 빌드한 뒤 두 서버를 시작한다. 이미 빌드한 설치를 재시작할 때는 중지 상태에서 아래 두 줄을 차례로 실행한다. 실행 중인 포트는 사전 점검에 실패한다.

```sh
python scripts/run_portal.py --config "$CONFIG" --isolated --check
python scripts/run_portal.py --config "$CONFIG" --isolated
```

## 2. 같은 교실에서 로그인 화면이 안 열릴 때

실습실 PC가 한 공인 IP를 공유하면 HTML·스크립트·홈 조회가 한꺼번에 몰린다. **새 Next.js 경로 설정과 요청 한도 영역을 함께 적용한다.** 기존 설정을 백업하고 [포털 전체 예제](../../config/nginx-autograde-portal.conf.example)와 비교한다. 다음 네 줄은 Nginx `http` 안에서 각 한 번만 선언한다. 기존에 `portal_web`이 있으면 새 영역 세 개만 추가한다.

```nginx
limit_req_zone $binary_remote_addr zone=portal_web:10m rate=10r/s;
limit_req_zone $binary_remote_addr zone=portal_pages:2m rate=20r/s;
limit_req_zone $binary_remote_addr zone=portal_assets:2m rate=120r/s;
limit_conn_zone $binary_remote_addr zone=portal_asset_connections:2m;
```

[Next.js 경로 include](../../config/nginx-autograde-next.locations.conf.example)는 웹용 `server` 안에서만 사용한다. Git 경로를 직접 참조하는 서버에서는 변경을 내려받은 뒤 재시작 전에 영역 선언을 확인한다. 기존 도메인·인증서·파일 업로드 경로·IDE 인증 한도는 유지한다. 내부 기본 포트는 API 18080, 웹 18081, Next.js 18082다. 운영 네트워크에서 이 포트들을 직접 열 필요가 없다.

교수자가 긴 한글 문제나 Python 파일을 직접 편집한다면 [교수자 웹 설정](isolated-instructor-authoring.md)도 확인한다. 초안과 `python-code/(starter|grading)` 요청의 256 KiB 한도는 전체 포털 예제에 있다. Next.js include만 교체한 경우 이 두 경로를 별도로 반영한다.

### 분반 링크의 수령 코드 발급

같은 IP에서 60명이 거의 동시에 로그인하고 코드를 발급하면 웹 요청이 120건 이상 몰린다. 기본 웹 요청 한도만 사용하면 뒤에 도착한 발급 요청이 429로 거절될 수 있다. [포털 전체 예제](../../config/nginx-autograde-portal.conf.example)의 다음 두 항목을 함께 확인한다.

1. `http`에 `limit_req_zone $binary_remote_addr zone=portal_course:2m rate=10r/s;`가 정확히 한 번 있어야 한다. Next.js 수업 API가 이미 이 영역을 쓰고 있으면 같은 것을 재사용한다.
2. 웹 서버에 `location ~ ^/courses/[a-z0-9_-]+/claims$` 블록을 반영한다. 이 경로만 `portal_course burst=160 nodelay`로 처리한다. 기존 인증·도메인·인증서·로그인 제한을 유지한다. 실제 Python 웹 주소를 사용하며 API 서버나 Next.js 포트로 보내지 않는다. 상위 `^~ /courses/`가 있으면 해당 정규식이 선택되는지 확인한다.

Next.js를 사용하는 기관은 프런트엔드도 다시 빌드한다. 학생 로그인 중 입력이 잠기고 3초가 지나면 대기 안내가 표시된다. 응답을 놓쳤다면 **로그인 상태 확인**을 먼저 누른다. 이 버튼은 세션을 조회하고 비밀번호는 전송하지 않는다. 첫 화면에서 로그인 상태 조회가 멈춘 경우 지원 브라우저에서는 8~9초 후 같은 조회를 한 번 다시 시작한다. 전체 제한은 20초다. 조회가 끝내 실패하면 학생 정보를 가린 화면에서 **다시 확인**을 누른다.

기관이 관리하는 설정을 백업하고 변경 사항을 비교한 다음 검사를 통과한 경우에만 다시 불러온다.

```sh
sudo nginx -t && sudo nginx -s reload
```

## 3. 수업 전 확인

1. 시작 출력에서 `http_server`가 `uvicorn-asgi`인지 확인한다. `deployment_ready`는 계속 `false`다. 기관 인수는 별도로 진행한다.
2. 실습실 PC에서 웹 주소의 `/readyz`·`/app/healthz`, API 주소의 `/readyz`와 `/v1/healthz`를 확인한다. 마지막 응답의 `service`는 `autograde-ide-api`여야 한다. 학생용 새 브라우저 창에서 `/app/student`를 열고 로그인 양식이 실제로 표시되는지 확인한다.
3. 관리자로 `/instructor/operations`를 열어 **웹·IDE 요청 처리**와 채점 작업자 상태를 확인한다. 현황을 새로고침해 두 시점의 수치 차이를 비교한다.
4. 합성 계정으로 수령·제출·재제출한다. 각 접수증과 점수를 대조한 다음 정산 CSV와 전체 제출물 ZIP에서 누락·중복을 확인한다. [HTTPS 수업 시험](../testing/python-https-acceptance.md)으로 브라우저와 채점 부하를 따로 재현할 수 있다.

| 증상 | 먼저 확인할 내용 |
|---|---|
| HTML은 뜨지만 로그인 양식이 비어 있음 | 브라우저에서 `/app/_next/static/` 응답을 확인한다. 429는 정적 파일 영역과 연결 한도, 404는 배포한 웹 빌드와 경로를 확인한다. |
| 홈·수령 화면이 늦거나 503 발생 | 웹과 API의 처리 중·대기·접수 거절을 따로 본다. 각 서버의 기본 구성은 동시 처리 32건과 대기 최대 32건이다. 일반 요청은 3초까지 기다린다. 대기열이 가득 차면 바로 거절한다. Nginx에서 거절한 요청은 여기에 잡히지 않는다. |
| 웹 제출 응답이 끊김 | Git 개발본에서는 **웹·IDE 요청 처리 → 웹 답안 요청**에서 대기 시간 초과, 대기열 포화, 애플리케이션 503을 구분한다. 웹 제출·접수 조회·제출본 복원은 같은 대기열에서 최대 5초 기다린다. [접수 확인과 대응 절차](../testing/receipt-pressure.md)를 참고한다. |
| 처리 완료가 늘지만 점수가 안 보임 | 완료 수에는 오류 응답과 실시간 연결 종료도 포함된다. 2초 이상 통계에서는 실시간 연결을 제외한다. 제출 접수증과 채점 대기열을 별도로 확인한다. |
| 다운로드나 저장 중 연결이 끊김 | 읽기 시간 초과와 프록시 제한을 확인한다. 저장 상태 또는 기존 접수증부터 조회한다. 학생 포털은 일부 조회만 제한적으로 재시도한다. |

## 4. 중지와 복귀

마지막 접수증과 결과를 확인하고 실행기에 한 번만 종료를 요청한다. ASGI는 웹과 API의 새 요청을 멈추고 채점 작업자가 추가 항목을 가져오지 않도록 한다. 진행 중인 요청과 작업에는 종료 유예 시간이 있다. 강제 종료 시 완료를 보장할 수 없다. 프로세스가 완전히 종료될 때까지 기다린다. 재시작 후 미처리 접수증과 채점 대기열을 다시 확인한다.

프록시 검사가 실패하면 기존 영역 선언과 경로 include를 함께 복구하고 검사를 다시 한다. 서버를 복귀할 때는 이전에 확인한 설치·설정·웹 빌드를 한 세트로 사용한다. 같은 격리 채점 환경에서 HTTP 서버만 복귀할 때는 `builtin-pilot`을 선택했던 설치를 사용하고 `--isolated`를 유지한다. 새 제출이 들어온 뒤 과거 DB를 덮어쓰면 접수 기록을 잃을 수 있다. 기존 DB를 보존하고 별도 복사본에서 호환성과 제출 내역을 확인한다.
