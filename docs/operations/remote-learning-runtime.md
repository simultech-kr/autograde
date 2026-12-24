# 원격 C/C++/Python 실습 운영

Autograde IDE 0.5.25부터 기존 수업과 새 수업 모두 학생 PC에서 실습하며 공식 제출은 서버에서 채점한다. 수업 시간에 원격 Linux 환경을 함께 제공하려면 아래 워커를 준비하고 교수자 포털에서 해당 수업의 **실습 환경 → 원격 실습 허용 → 실습 설정 저장**을 선택한다. 설정은 SQLite에 수업별로 보관된다. [학생 PC의 기본 실행과 공식 제출](local-practice.md)

## 제공 범위

- 학생이 수락한 과제의 코드만 서버 작업 저장본으로 만든 뒤 개인 실행공간에 전달한다.
- 컴파일할 C 또는 C++ 소스와 표준입력을 선택하며 컴파일·실행 출력과 종료 코드를 구분한다.
- Python은 실행할 `.py` 파일 1개를 선택한다. 같은 저장본의 프로젝트 모듈과 표준 라이브러리를 불러올 수 있으며,
  별도 컴파일 단계 없이 문법 오류·예외·프로그램 출력을 표시한다. pip 설치·추가 외부 패키지·대화형 터미널은 제공하지 않는다.
- 소스는 읽기 전용이고 실행 중 생성한 파일은 임시 영역에만 기록한다. 이 임시 산출물을 서버 작업본으로 저장하지 않는다.
- 실행·자동 저장은 공식 제출이나 점수를 만들지 않는다. 공식 제출은 기존 제출 버튼을 사용한다.
- 종료는 현재 코드의 서버 저장과 원격 공간 삭제를 확인한다. 코드·인증의 로컬 정리는 공용 IDE 실행기가 담당한다.
- 다른 학생의 공간·저장본 접근을 거절하며, 작업 저장소와 공식 채점 자료는 분리한다.

Mac 학생 PC에는 컴파일러·Python·Docker가 필요하지 않다. 실행 서버에는 Linux Docker와 승인된 이미지가
필요하다. Mac 개발 시험에서는 Docker의 Linux VM을 실행 서버로 사용할 수 있다. Windows 전용 API나
macOS 네이티브 프로그램의 빌드 환경은 이번 Linux 제공자의 지원 범위가 아니다.

## 서버 준비

저장소에서 기존 Python 설치를 갱신하고 실행 이미지를 만든다. Docker 설치는 기관 운영자가 담당한다.
실습 기능을 사용하지 않는 서버에는 Docker를 설치하거나 CSV 키를 추가할 필요가 없다.

```sh
.venv/bin/python -m pip install -e .
docker build -t autograde-learning-cpp:local runtime/learning-cpp
docker image inspect autograde-learning-cpp:local --format '{{.Id}}'
```

마지막 명령의 `sha256:` 값을 기록한다. 실행 관리자는 정확한 로컬 이미지 ID만 허용하며 태그로
이미지를 자동 다운로드하거나 로컬 컴파일러로 대체하지 않는다. 이미지 갱신은 새 이미지 검증 후
실습이 없는 시점에 관리자를 재시작하여 적용한다.
`runtime/learning-cpp` 디렉터리와 위 이미지 태그는 기존 이름을 유지하지만 현재 이미지에는 Python도 포함된다.
0.5.17의 C/C++ 전용 이미지를 사용 중이라면 새 이미지를 빌드하고 그 ID로 worker를 갱신해야 한다.

아래는 같은 운영자 계정으로 기능 시험을 하는 예다. 첫 실행에 전용 디렉터리를 만든다.

```sh
mkdir -m 700 /tmp/autograde-learning-pilot
.venv/bin/python -m autograde.learning_runtime_worker \
  --socket /tmp/autograde-learning-pilot/worker.sock \
  --root /tmp/autograde-learning-pilot/worker \
  --image sha256:빌드한_이미지_ID \
  --lease-seconds 1800
```

`sha256:빌드한_이미지_ID`는 위에서 확인한 실제 전체 값으로 바꾼다. 이 터미널을 유지하고,
현재 사용하는 pilot CSV에 다음 한 행을 넣은 뒤 기존 API·웹 서버를 재시작한다.

```csv
learning_runtime_socket,/tmp/autograde-learning-pilot/worker.sock
```

환경변수는 추가하지 않는다. Unix 소켓 경로는 절대 경로이며 100바이트 이하여야 한다.
원격 실습 API는 기존 `/v1/assignments/.../learning-runtime` 경로를 사용하므로 기존 HTTPS
20000번 API 프록시에 연결된다. 교수자·학생 포털은 기존 20010번 웹 프록시를 사용한다.
worker 소켓이나 Docker 관리 포트를 Nginx 또는 외부 네트워크에 공개하지 않는다.
API의 worker 응답 대기는 요청당 최대 75초이며 worker 소켓은 90초 제한을 사용한다.
Nginx의 해당 API 경로에는 `proxy_read_timeout 120s;` 이상을 권장한다. 소스 전달·실행 후 정리
시간을 포함하기 위한 값이며, 권한 회수 때 별도로 보내는 취소 요청까지 항상 완료된다는 보장은 아니다.
IDE 실행 요청은 90초 제한이므로 응답 시간이 초과되면 결과를 성공이나 삭제 완료로 해석하지 말고
상태를 다시 확인한다.

## 기관 설치의 권한과 수명

같은 계정으로 실행한 시험은 프로세스 분리이며 API와 worker 사이의 OS 계정 권한 분리는 아니다.
기관 설치에서는 API 계정에 Docker 권한을 부여하지 않고 worker만 Docker를 사용하게 구성한다.
공통 IPC 그룹을 만들고 운영자가 짧은 실행 디렉터리를 준비한 뒤 worker에
`--socket-group 그룹명`을 추가한다. 이 옵션은 소켓을 지정 그룹의 `0660`으로 만들며,
부모 디렉터리는 두 계정이 접근할 수 있도록 기관이 소유권·그룹·탐색 권한을 설정해야 한다.
worker 자료 디렉터리는 worker 소유 `0700`으로 유지한다. API에는 원본 실행 폴더 접근권한이 필요하지 않다.

서비스 관리자로 worker를 지속 실행하고 재시작 정책을 설정한다. worker는 종료 시 공간을 정리하고,
재시작 시 자신의 표식이 있는 고아 컨테이너를 제거한 뒤 이전 공간을 만료 처리한다. Docker 연결 또는
정리를 확인하지 못하면 정상 시작·삭제 완료로 표시하지 않는다. 살아 있는 worker가 같은 root를
다시 사용하려 하면 잠금으로 거절한다. 소켓 파일을 임의로 삭제하여 우회하지 않는다.

기본 한도는 동시 실행 4개, 활성 공간 64개, 공간 임대 30분이다. 준비·실행 때 임대가 갱신되며
단순 화면 조회는 갱신하지 않는다. 유휴 공간은 만료 후 정리되고 다음 준비에서 서버 코드로 다시 만든다.
강제 종료·통신 단절 시 즉시 원격 삭제를 보장하지 않으며 임대·재시작 정리로 회수한다.

| 제한 | 현재 값 |
| --- | --- |
| 서버로 전달하는 소스 | 최대 2 MiB, 256개 파일 |
| 한 번에 컴파일하는 소스 | 같은 언어의 1~32개 파일 |
| Python 진입 파일 | `.py` 1개. 저장본 안의 다른 프로젝트 모듈 사용 가능 |
| 표준입력 | UTF-8 64 KiB 이하, NUL 제외 |
| 컴파일 / 프로그램 실행 | 12초 / 5초 |
| 각 단계 출력 | stdout·stderr 합계 원본 64 KiB |
| Linux 실행 | 비특권 UID, 네트워크 없음, 권한 제거, 읽기 전용 시스템·소스 |
| 자원 | CPU 1, 메모리 512 MiB, 프로세스 64개, 임시 공간 128 MiB |

일반 컨테이너의 커널 공유 경계를 가진다. VM 수준의 격리나 학생 PC 전체의 AI 접속 제한을
제공한다고 표시하지 않는다. 커널·장치·권한 상승 실습에는 별도 검증한 제공자가 필요하다.

## Python 3.12 지정 과제 등록

서버 운영자는 CLI로 과제 릴리스에 `--environment-package python-3.12`를 지정할 수 있다. 학생이 수령하면 IDE는 학생 PC에 포함된 Python 3.12 환경으로 연습을 실행한다. 원격 실습을 허용한 수업에서는 서버 실행 언어도 Python으로 고정된다. 실행 워커는 승인된 불변 이미지에서 일반 학생과 같은 실행기로 Python 3.12를 확인한 후 공간을 준비한다. 확인에 실패하면 교수자가 워커·이미지를 점검한다. 이미 배포한 과제의 환경을 바꾸려면 새 릴리스로 등록한다. 실습 패키지를 지정하지 않은 과제도 수업에서 허용한 경우에만 원격 C/C++/Python 선택을 제공한다.

다음은 저장소 루트에서 합성 예제를 등록·검증·공개하는 절차다. 로컬 시험 설정인 `pilot/course.csv`와 공개 가능한 데이터에 적용한다.

```sh
.venv/bin/autograde-platform --pilot-config pilot/course.csv assignment bundle-add python-double \
  --assignment-id python-double-v1 --release-id v1 --title 'Python 입력값 두 배' \
  --environment-package python-3.12 --starter examples/direct-bundle/starter \
  --assessment examples/direct-bundle/assessment --data examples/direct-bundle/data --max-score 10
solution_dir="$(mktemp -d)"
printf '%s\n' 'print(int(input()) * 2)' > "$solution_dir/main.py"
.venv/bin/autograde-platform --pilot-config pilot/course.csv assignment bundle-check python-double-v1 \
  --solution "$solution_dir" --negative-solution examples/direct-bundle/starter --negative-score 2
.venv/bin/autograde-platform --pilot-config pilot/course.csv assignment bundle-ready python-double-v1
```

`environment_package`는 실습 환경을 지정한다. 위 합성 예제의 호스트 채점기는 신뢰된 파일럿 시험용이다. CLI로 운영 수업에 등록할 때는 승인한 전용 채점기를 준비해 `bundle-add`에 `--grading-runtime docker --runner-image <저장소@sha256:다이제스트>`를 지정하고, 동일한 backend로 정답·오답을 검증해 공개한다. [교수자 웹](python-class-demo.md)에서 Python 3.12를 선택하면 환경 패키지를 자동으로 지정한다. 웹에서 등록한 표준입출력 과제는 원격 연습을 켜지 않아도 [격리 채점](isolated-instructor-authoring.md)으로 검증·공개할 수 있다.

## 학생과 교수자의 절차

1. 학생은 [회원가입·명단 연결](student-membership.md) 후 본인 교과목에서 과제 수령 코드를 발급하고 IDE에 입력한다.
2. 내려받은 과제 또는 본인의 기존 과제 폴더를 연결하고 학습 홈의 **원격 C/C++/Python 실습**을 연다.
3. **환경 준비 · 현재 코드 저장**을 누른다. 소스 목록과 서버 작업 저장 버전이 나타나야 한다.
4. C/C++은 언어·컴파일할 파일·표준입력을 선택하고 **현재 코드 저장 후 빌드·실행**을 누른다.
   Python은 언어와 진입 파일 1개를 선택하고 **현재 코드 저장 후 실행**을 누른다.
5. C/C++ 컴파일 오류 또는 Python 문법 오류·예외, 프로그램 출력·종료 코드를 확인한다.
   실행 중 수정했으면 이전 코드 결과라는 안내를 확인하고 다시 실행한다.
6. 성적을 받으려면 기존 공식 제출을 진행한다. 종료할 때 **저장 후 원격 공간 종료** 또는 IDE의 **공용 실습 종료**를 사용한다.
7. 다음 실행에는 새 인증으로 서버 작업 저장본을 복원한다. 종료 확인 전 편집·내보내기가 필요한지 확인한다.

저장 제한 때문에 연속 변경 저장이 거절되면 10초 후 재시도한다. 저장 실패·인증 만료·정리 실패에는
성공 표시를 하지 않는다. IDE 종료를 강행하면 로컬 파일은 삭제되며 미전송 편집을 복구할 수 없다.

교수자 포털 `/instructor`에서 수업을 선택한 뒤 **실습 환경**으로 이동한다.
직접 경로는 `/courses/come2201/instructor/environments`다. 미설정·연결 실패·연결됨, 학생별
공간 상태·저장본 식별자·만료 시각을 확인한다. 현재 화면은 조회 기능이며 임의 도구 설치나
학생 프로그램 원격 실행을 제공하지 않는다. 새로고침하여 상태를 확인한다.

학생의 `/courses/come2201/portal`에는 본인의 수락 과제, 원격 공간, 최근 제출·이전 최고점,
배포 자료와 IDE 연결 안내를 표시한다. 역할별 전체 정보구조는 [포털 운영](role-portals.md)에 정리한다.

## 자체 시험

```sh
.venv/bin/python scripts/check_learning_runtime.py \
  --image sha256:빌드한_이미지_ID
```

합성 학생·과제와 임시 SQLite로 실제 HTTP 인증·저장, Linux C/C++ 컴파일·실행과 Python 실행을 시험한다.
운영 DB·학생·성적을 사용하지 않는다. 결과는 `build/learning-runtime-report.json`에 남긴다.
worker가 없으면 host 실행으로 대체하지 않고 실패한다. 같은 스크립트의 `--serve`는 로컬
IDE/브라우저 시험용 API 18180·웹 18181을 열며 만들어진 시험 계정만 사용한다.

소스 변경 후 IDE에는 새 확장 또는 재빌드한 앱을 배포해야 한다. 서버의 `git pull`만으로 이미
설치한 Mac 앱이 바뀌지 않는다. [Mac 앱 제작·정리 안내](autograde-macos-app.md)를 따른다.
검증 범위·검사 결과·재현 명령은 [원격 실습·역할 포털 검증 기록](../testing/remote-learning-runtime.md)에 정리한다.


### 지정 과제를 Mac IDE 확장 클라이언트로 확인

로컬 Docker에서 실습 이미지를 준비한 뒤 저장소 루트의 터미널 A에서 합성 서버를 연다. 이 서버는 루프백에만 바인딩한다.

```sh
learning_image="$(docker image inspect autograde-learning-cpp:local --format '{{.Id}}')"
.venv/bin/python scripts/check_learning_runtime.py --image "$learning_image" --serve --environment-package python-3.12
```

터미널 B에서 배포용 확장과 같은 TypeScript 소스를 컴파일해 시험한다. 개발 PC에 저장소가 지원하는 Node.js와 npm이 필요하다.

```sh
npm ci --prefix extensions/vscode
npm run compile --prefix extensions/vscode
node scripts/check_learning_runtime_client.cjs --environment-package python-3.12 \
  --report build/python312-package-client-report.json
```

워커의 프로필·파일 격리만 독립적으로 재시험할 때는 pytest가 설치된 가상환경에서 다음 명령을 사용한다.

```sh
.venv/bin/python -m pytest -q tests/isolated/test_python_environment_package.py \
  --learning-runtime-image "$(docker image inspect autograde-learning-cpp:local --format '{{.Id}}')"
```

IDE 클라이언트 검사 7개가 통과하면 합성 학생 수령, starter 해시 확인·다운로드, 과제 지정 Python 선택, 학생별 공간 준비, 셀프 테스트 출력 `(3, 12) 42`, 저장 후 종료, 실습으로 인한 공식 제출 0건을 확인한 것이다. 결과는 지정한 JSON에 기록된다. Mac IDE 창에서도 확인하려면 새 실습 폴더를 열고 임시 서버 주소를 `http://127.0.0.1:18180`으로 지정한다. 터미널 A에 표시된 합성 학생으로 `http://127.0.0.1:18181/courses/come2201`에서 과제 코드를 발급받아 IDE에 입력한다. **원격 실습 → 환경 준비**에서 Python만 보이는지 확인하고 `main.py`를 선택해 표준입력에 `21`을 넣는다. 제공된 원본 예제 출력은 `Python: 42`다. **저장 후 원격 공간 종료**를 누르면 서버 저장과 삭제 확인 상태가 표시된다. 시험이 끝나면 터미널 A에서 Ctrl+C로 합성 서버를 종료한다.
