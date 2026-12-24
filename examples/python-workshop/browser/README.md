# 오프라인 Python 실습실 준비

수업에서는 [교수자 3분 시연 순서](../../../docs/testing/python-release-rehearsal.md#오프라인-python-실습실)를 따른다. 아래 작업은 배포 파일을 만드는 담당자만 수행한다.

## 준비와 전달

저장소 루트에서 Python 3.12로 실행한다. 첫 생성에서는 npm 패키지와 소스별 고지 원문을 내려받는다. npm이나 Node.js를 설치할 필요가 없다. 이후에는 `--download` 없이 저장된 캐시로 다시 만들 수 있다.

```sh
python3 examples/python-workshop/browser/build_lab.py --download --zip
```

`build/python-class-demo/python-browser-r10/`에 HTML과 ZIP이 생성되며 같은 이름의 결과는 교체된다. 생성기는 두 파일의 SHA-256을 표시한다. 다른 경로는 `--out`과 `--cache`로 지정한다.

- **발표 PC**에서 `Autograde-Python-Lab.html`을 Chrome으로 연다. 브라우저가 파일을 차단하면 차단 정책을 우회하지 말고 허용된 실습 PC에서 연다.
- **시연 자료 전달**에는 `Autograde-Python-Lab.zip` 하나를 쓴다. 압축 안에는 HTML 한 개만 있다. 받는 사람은 압축을 먼저 푼다.
- **연습 이어가기**에서는 같은 주제를 선택하고 **코드 선택 → 저장한 Python 파일 열기**를 사용한다. UTF-8로 저장한 최대 24,000자의 `.py` 파일을 고른다. 적용 전에 내용을 확인하고 잘못 가져왔다면 **코드 선택 → 파일 열기 전 코드로 되돌리기**를 사용한다.

### 학생에게 안내할 제출 순서

학생용 ZIP에는 오프라인 연습 HTML 하나만 있다. **예제 실행**과 **저장**은 서버에 답안을 전송하지 않는다. 일반 VS Code에는 확장을 별도로 설치한다. [R10.14 교수자용 Mac 시연판](../../../docs/testing/python-release-rehearsal.md#r1014-mac-교수자-시연)에는 확장이 내장돼 있다.

1. 연습 화면에서 **저장 → 파일 저장**으로 `main.py`를 받는다. 학생 포털에서 같은 과제의 **수령 코드 발급**을 누르고 학습 홈에서 **코드로 연결**해 과제 폴더를 연다.
2. **0.5.34·0.5.35**에서는 내려받은 코드 내용을 과제의 `main.py`에 직접 옮긴다. **0.5.36 시험판**에서는 **연습한 .py 가져오기**로 비교한 뒤 **취소**하거나 **main.py에 적용**한다. [버전별 절차와 사본 확인](../../../docs/operations/local-practice.md#저장한-답안-옮기기)
3. 저장하고 연습 실행을 마친 뒤 **공식 제출 · 서버 채점 → 본인 작업물 확인 후 제출**을 누른다. 새 접수번호를 확인한다.
4. 공용 PC에서는 **실습 종료 → 전체 초기화** 후 학생 포털에서 로그아웃한다. 브라우저 밖에 저장한 본인의 `main.py`와 `main (1).py` 등은 필요한 곳에 보관한 뒤 직접 정리한다.

## 교수자용 Apple Silicon Mac 채점판

[시연 절차](../../../docs/testing/python-release-rehearsal.md#저장한-답안으로-채점하기)를 먼저 읽는다. 이 묶음은 별도 기관 서버 없이 실제 채점을 확인하려는 교수자를 위한 것이다. 학생용 ZIP을 먼저 만든 뒤 동일한 캐시와 수업 자료로 조립한다. `wheel`에는 현재 서버 소스와 일치하는 wheel 파일, `payload`에는 기존 [Mac 시연판 준비 절차](../../../docs/testing/python-release-rehearsal.md)로 준비한 `image-arm64.tar`와 `wheels`가 있는 디렉터리를 지정한다. 생성기는 기존 교수자 ZIP을 덮어쓰지 않는다.

```sh
out=build/python-class-demo/python-browser-r10
python3 -IB examples/python-workshop/browser/build_class.py \
  --wheel "$wheel" --offline-macos-arm64 "$payload" \
  --cache "$out/runtime" --out "$out/teacher"
```

구성은 시작 안내, 학생 연습 HTML, 교수자용 네 실행 파일과 검증된 서버 파일이다. 실습실과 서버의 과제명, 시작 코드와 공개 연습 입출력이 다르면 생성이 중단된다. `teacher` 아래의 각 실행 파일은 전용 수업을 시작한다. 서버에는 사용자가 명시적으로 **답안 제출**을 누른 파일만 보낸다. 업로드 전 미리보기와 적용은 로컬 브라우저에서 처리한다. 시연용 편집기의 파일 한도는 512 KiB다. UTF-8 BOM은 제거되고 줄바꿈은 LF로 통일된다.

검증에는 직접 생성한 교수자 ZIP과 그때 기록한 SHA-256 값을 사용한다. 아래 시험은 임시 폴더에 압축을 풀어 네 실행 파일을 실제로 실행한다. 설치할 때 로컬 Docker를 사용하며 아직 수업 이미지가 없으면 동봉한 이미지를 등록한다. 테스트용 계정, 키와 주소는 외부로 보내지 않는다.

```sh
python3 -IB tests/isolated/verify_python_teaching_kit.py --quick-start --table-authoring \
  --archive "$out/teacher/Autograde-Python-Class.zip" --sha256 "$teacher_sha256" \
  --student-zip "$out/Autograde-Python-Lab.zip" --screenshots "$out/qa/class"

PYTHONPATH=src AUTOGRADE_PYTHON_LAB_HTML="$out/Autograde-Python-Lab.html" \
  python3 -m pytest -q tests/isolated/test_python_lab_handoff.py \
  --python-editor-browser chrome --isolated-grading-image "$image"
```

두 번째 시험은 로컬에서 준비한 수업 이미지의 전체 저장소 이름과 다이제스트를 `image`로 지정한다. 신호 문제의 두 접수번호별 ZIP과 학기 정산 ZIP의 답안이 실제로 내려받은 두 파일과 일치하는지 확인한다.

## 과제별 연습 ZIP 설치와 확인

교수자 시연 ZIP에는 승인된 학생 실습실이 포함된다. 네 실행 파일 모두 실습실을 검사하고 임시 수업에 연결한다. [교수자가 직접 출제하는 순서](../../../docs/testing/python-release-rehearsal.md#직접-출제한-python-과제-한-개만-배포하기)를 따라 새 문제를 배포할 수 있다.

**[기관 설치본 R10.4](../../../docs/testing/python-institution-install.md#r104-학생-포털-연습-파일)**에는 `source/release/Autograde-Python-Lab.zip`이 들어 있다. 설치 과정에서 실행 환경과 ZIP 안의 HTML을 모두 검사한다. 이 파일은 프로그램 버전을 따라 교체되므로 수업 데이터 폴더에 따로 복사하지 않는다. 손상된 설치본은 같은 버전의 검증된 원본으로 복구한다. 학생용 과제 ZIP으로 교체하지 않는다.

**소스에서 직접 실행하는 별도 서버**에서는 이 기능을 선택적으로 설치한다. 서버와 같은 버전에서 빌드한 원본 `Autograde-Python-Lab.html`을 운영자만 쓸 수 있는 **데이터 루트**의 `python-lab/Autograde-Python-Lab.html`로 복사한다. 데이터 루트는 `state.sqlite3`가 있는 디렉터리다. 웹 정적 파일 경로나 업로드 폴더에 두지 않는다. 별도 URL이나 포트가 필요 없다. 파일을 설치하지 않은 서버에는 버튼이 표시되지 않는다. 바이트가 다르거나 링크인 파일은 사용할 수 없다. 학생에게 전달하는 과제별 HTML은 서버 설치 파일로 사용할 수 없다.

소스에서 직접 실행하는 서버의 가상환경에서 아래처럼 설치를 점검한다. 경로는 실제 데이터 루트로 지정한다.

```sh
python -c 'from pathlib import Path; import sys; from autograde.python_lab_browser import PAGE, read_template; read_template(Path(sys.argv[1]) / "python-lab" / PAGE); print("Python lab OK")' /path/to/data
```

- `python_lab_browser.PAGE_SHA256`은 검토한 실습실 전체의 SHA-256이다. 실습실이나 기본 예제를 변경한다면 코드, 실행 제한, 고지와 공개 범위를 검토하고 브라우저 시험을 통과한 파일의 값으로 갱신한 다음 서버 wheel과 시연 ZIP을 다시 만든다. 서버는 런타임을 외부에서 가져오지 않는다.
- 대상은 현재 학생이 수령할 수 있는 웹 출제 Python 3.12 표준 입출력 과제다. 학습용으로 표시한 공개 예제 1~5개와 학생 배포본의 `README.md`, `main.py`가 필요하다. 편집기 한도는 시작 코드 24,000 UTF-16 단위다. 수령 기간이 지나거나 과제가 숨겨진 뒤에는 새 ZIP을 만들 수 없다.
- 교수자 요청은 수업 권한, 최신 설명, 공개 상태와 시작 파일을 확인한다. 응답은 HTML 한 개가 든 첨부용 ZIP이다. 압축은 프로세스당 최대 두 건이며 과목별 ZIP 파일을 서버에 쌓지 않는다. 출력은 CRLF와 LF 차이만 정규화하며 끝 줄바꿈, 공백과 탭 차이를 표시한다.
- [학생 포털에서 과제별로 허용](../../../docs/operations/instructor-web-mvp.md#python-과제를-학생-포털에서-연습하게-하기)한 경우에만 수강생이 직접 받는다. 서버는 `instructor_assignment_events`에 공개본별 허용·중단을 기록하고, 해당 분반의 현재 로그인과 수강 상태, 과제 공개 기간, 최신 설명 및 허용 상태를 압축 전후에 다시 검사한다. 같은 공개 내용의 압축 결과는 프로세스 메모리에서 최대 두 개까지 60초 동안 재사용한다. 수강생 정보, 로그인 권한과 수령 코드는 캐시하지 않는다.
- Next.js는 `POST /student/api/course/{course}/assignments/{assignment}/practice.zip`을, 기본 학생 화면은 `POST /courses/{course}/assignments/{assignment}/practice.zip`을 사용한다. 기존과 같은 출처의 세션과 CSRF가 필요하다. Python 서버와 Next.js를 함께 갱신한다. [동시 수령 시험](../../../docs/testing/python-https-acceptance.md#r103-학생-포털-연습-zip)을 별도로 실행할 수 있다.

```sh
python3 -IB tests/isolated/verify_python_assigned_lab.py --cache "$out/runtime"
PYTHONPATH=src AUTOGRADE_PYTHON_LAB_HTML="$out/Autograde-Python-Lab.html" \
  python3 -m pytest -q tests/isolated/test_python_lesson_export.py \
  --python-editor-browser chrome --isolated-grading-image "$image"
```

교수자 시연 ZIP 검증 명령에 `--student-lessons "$out/lessons"`를 추가하면 기본 네 과제의 교수자 화면에서 하나씩 연습 ZIP을 내려받아 대조한다. R10.9는 `--table-authoring`을 함께 지정해 새 임시 수업에서 [직접 출제와 제출](../../../docs/operations/python-class-demo.md#표에서-여러-테스트-추가)까지 검사한다. 대상 폴더는 새로 생성한다. 내용과 실행 파일이 일치한 과제만 주제별 하위 폴더에 보관한다.

실제 배포 원본 6개를 확인한 뒤 [기관 검토 자료와 수령자별 파일 만들기](../../../docs/operations/python-delivery-review.md#r109-python-수업-배포-검토)를 진행한다. 시연 ZIP을 만드는 단계부터 고정한 브라우저 실행 파일과 고지, 서버용 wheel, 채점기 내부의 Debian 고지를 확인한다. 별도 소스 원문 검토와 서명은 이 단계에 포함하지 않는다.

## 연습 범위와 운영 제한

- 반복문, 조건문, 리스트, 딕셔너리에서 각 3개 예제를 제공한다. 수업의 공개 연습 입력 두 개와 별도로 작성한 반례 한 개다. 기존 비공개 입력과의 중복, 공개 범위, 제목과 시작 코드 변경을 빌드 때 확인한다. 새 버전은 공개할 자료를 검토한 뒤 생성한다.
- 반복문 실습의 **변수 흐름 보기**는 정해진 한 개의 반복문과 변수명이 유지된 경우에만 나온다. 실행 시 읽은 최대 10단계의 정숫값으로 실제 변화와 직전 실행의 차이를 보여 준다. 코드 모양이 달라지면 입출력만 비교한다.
- HTML에는 Python 3.12.7과 Pyodide 0.27.7이 포함된다. 패키지 해시와 동봉 고지 원문은 [runtime.py](runtime.py)에서 고정한다. 교체하려면 Python 버전, 패키지 해시, 사용 구성품과 고지, 격리 및 실행 시험을 다시 확인한다.
- [Web Worker에서 Python 실행](https://pyodide.org/en/0.27.7/usage/webworker.html)과 [브라우저의 iframe 격리 옵션](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/iframe#sandbox)을 참고했다. 실행마다 독립된 프레임과 작업자를 만들고, 한 번의 실행 안에서 각 예제는 별도의 표준 입출력과 전역 변수를 사용한다. 같은 실행의 예제들은 인터프리터와 모듈 상태를 공유한다.
- 한 번에 12초, 입력별 출력 8,192바이트를 허용한다. 외부 서비스 호출과 패키지 설치는 지원하지 않는다. 메모리 사용량이나 모든 브라우저 동작을 통제할 수 없으므로 교실에서 직접 작성하거나 검토한 코드 연습에만 사용한다. 공인 시험, 신뢰할 수 없는 타인의 코드 판정, 성적 산정에는 격리된 채점 서버를 사용한다.
- 이 시연 자료는 R9.7 및 R9.8의 서명 대조 목록과 독립적이다. **사용 안내 → 실행 환경과 오픈소스 고지**에서 포함한 원문을 확인한다. 유상 공급 전에는 제3자 재배포 요건, 공급자 서명, 해당 기관의 컴퓨터·브라우저 정책을 별도로 검토한다.

## 재현 시험

Playwright와 Chrome이 설치된 시험 환경에서 진행한다. 서버나 학생 계정은 사용하지 않는다. 아래 예에서는 같은 Python 환경에 pytest와 Playwright가 설치되어 있다.

```sh
export PYTHONPATH=src
out=build/python-class-demo/python-browser-r10
page="$out/Autograde-Python-Lab.html"
python3 -m pytest -q tests/unit/test_workshop_browser*.py
python3 tests/isolated/verify_python_browser_lab.py --page "$page" --screenshots "$out/qa/final"
python3 tests/isolated/verify_python_browser_lifecycle.py --page "$page"
python3 tests/isolated/verify_python_browser_lab.py --page "$page" --engine firefox
python3 tests/isolated/verify_python_browser_lab.py --page "$page" --engine webkit
```

마지막 두 명령은 Playwright의 해당 엔진이 설치된 경우에 사용한다. WebKit 캡처 과정에서 Playwright가 추가하는 인라인 스타일은 콘텐츠 보안 정책에 의해 거부되므로 화면 저장에는 Chrome을 사용한다. WebKit 시험 결과를 실제 Safari 또는 iPad 실기 시험으로 간주하지 않는다.

첫 시험은 한글·공백 경로의 복사본에서 키보드로 코드 수정, 이전 최고 기록, 변수 비교, 오류 줄 이동, 코드 내려받기와 복원을 검사한다. 두 번째 시험은 직접 입력, 실행 취소와 시간 초과, 주제 전환, 공용 좌석 초기화와 저장소를 점검한다. 뒤로 가기 복원은 브라우저 이벤트로 모의한다.
