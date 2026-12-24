# Python 입문 실습 · 캠퍼스 자전거 대여료 계산하기

“40분과 41분을 이용했을 때 요금이 같을까요?” 이 질문으로 정수 나눗셈의 몫과 나머지를 설명합니다. 시연에서는 초과 시간을 잘못 처리한 답안을 제출해 **60점**을 받고, 피드백을 읽고 두 줄을 추가해 **100점**을 받습니다.

학생은 [문제 설명](../../src/autograde/workshops/python_bicycle/starter/README.md)과 [시작 코드](../../src/autograde/workshops/python_bicycle/starter/main.py)를 받습니다. Python 3.12의 기본 문법만 사용합니다.

## 다른 학습 목표로 시연하기

[오프라인 Python 실습실](../../docs/testing/python-release-rehearsal.md#오프라인-python-실습실)에서 서버 없이 코드를 직접 실행해 볼 수 있습니다. 반복문 예제에서 **예제 실행 → 변수 흐름 보기**를 누르면 신호가 끊긴 3초 지점에 연속 기록이 왜 그대로 남았는지 볼 수 있습니다. 조건문, 리스트, 딕셔너리 실습도 같은 파일에서 전환할 수 있습니다.

[Python 기초 실습 4회](lessons/README.md)는 녹음실 예약 판정, 가장 긴 연속 수신 기록, 셔틀 정류장 정리, 사진전 투표 집계로 구성했습니다. 처음에는 **02번 연속 수신 기록**을 권합니다. 두 공개 예제를 맞혔어도 60점인 코드를 읽고, 학생에게 공개되는 힌트만으로 어느 줄을 수정해야 하는지 찾습니다.

교수자 **과제 관리 → 새 과제 등록 → Python 실습 선택**에서 **02 가장 긴 연속 수신 기록**을 펼칩니다. **이 실습으로 초안 만들기**를 누르고 정답 100점과 오답 60점을 검증한 뒤 공개합니다. 시연 탭에서 새 제목을 선택하고 **학생 실습 → 브라우저에서 수령하기**를 누르면 학생용 문제 설명과 `main.py`가 열립니다. [교수자 시연 안내](../../docs/testing/python-release-rehearsal.md#r93-파이썬-실습-선택과-재제출)에서 설치 없이 보는 자료와 실제 채점 절차를 확인하세요.

기존 과제를 가져오는 과정을 보여 주려면 별도의 초안에서 **과제 소개 → 이전 과제 가져오기**를 엽니다. 교수자 자료의 `Python-Lessons-Teacher.zip`을 한 번 풀고 그 안의 `02-signal-all.zip`을 선택합니다. 같은 과제를 두 번 공개할 필요는 없습니다.

교수자 전용 ZIP 생성과 네 문제의 실제 채점은 [전달 전 시험](../../docs/testing/python-release-rehearsal.md#교수자용-추가-실습과-전달-파일-검사)을 따릅니다.

## 교수자 웹에서 시연 준비하기

Python 수업 예제를 사용하려면 서버에 Python 3.12용 격리 채점 환경이 설정되어 있어야 합니다.

1. 시연용 수업에서 **과제 관리 → 새 과제 등록 → Python 실습 선택**으로 이동합니다. **캠퍼스 자전거 대여료 계산하기**를 펼쳐 **예제 초안 만들기**를 누르면 문제와 채점 자료가 들어 있는 초안이 생깁니다.
2. 대상 수업과 수령 시작·제출 마감 시각을 확인합니다. 점수 공개 시점은 **채점 완료 즉시**로 둡니다. 바꾼 내용이 있다면 저장합니다.
3. 등록된 정답·오답 코드와 테스트 5개를 검토합니다. **현재 저장 버전 검증 시작**을 눌러 정답 100점과 오답 0점을 확인합니다.
4. **학생에게 과제 공개**를 선택한 뒤 시연용 학생 계정으로 과제를 받습니다.

## 학생 시연 · 60점에서 100점으로

1. 받은 과제의 `main.py`를 [부분 점수 답안](../../src/autograde/workshops/python_bicycle/instructor/partial.py) 내용으로 바꿔 제출합니다. 파일 이름은 `main.py`로 유지합니다.
2. 60점 결과에서 테스트 3과 4를 펼칩니다. 테스트 3은 공개 입력 `31`과 예상 출력 `500`을 보여 줍니다. 테스트 4는 입력값을 공개하지 않고 40분과 41분을 비교해 보라는 힌트를 줍니다.
3. 40과 41을 각각 입력하면 모두 500원이 나옵니다. 41분을 이용하면 유료 시간은 11분입니다. 몫은 1이고 나머지 1분도 한 구간으로 계산해야 합니다.
4. `blocks = extra_minutes // 10` 아래에 다음 두 줄을 추가합니다. [완성한 코드](../../src/autograde/workshops/python_bicycle/instructor/solution.py)에서 들여쓰기를 확인할 수 있습니다.

   ```python
   if extra_minutes % 10 != 0:
       blocks += 1
   ```

5. 같은 과제에 다시 제출해 100점과 다섯 항목의 통과 여부를 확인합니다.

| 평가 항목 | 학생에게 입력·예상 출력 공개 | 배점 | 첫 제출 |
| --- | --- | ---: | ---: |
| 1. 무료 시간의 끝 | 공개 | 20 | 20 |
| 2. 초과 시간이 10분의 배수 | 공개 | 20 | 20 |
| 3. 무료 시간 직후 첫 1분 | 공개 | 20 | 0 |
| 4. 여러 구간 뒤에 남은 시간 | 비공개 | 20 | 0 |
| 5. 최대 요금 | 비공개 | 20 | 20 |

[채점 기준 파일](../../src/autograde/workshops/python_bicycle/instructor/tests.json)의 `evaluation`은 학생이 보는 평가 요소입니다. `hint`는 해당 항목에서 틀렸을 때 보입니다. 두 필드 모두 비공개 입력과 정답을 적지 마세요. 검증에 쓰는 [0점 오답](../../src/autograde/workshops/python_bicycle/instructor/negative.py)은 무료 시간과 최대 요금을 모두 무시합니다.

## 예제를 수정해서 웹에 등록하기

패키지가 설치된 개발 환경에서 저장소의 `autograde` 폴더를 기준으로 실행합니다. 이 명령은 같은 경로의 파일을 갱신하며 서버의 과제나 제출 기록은 변경하지 않습니다.

```sh
python examples/python-workshop/export.py --export build/python-workshop
```

**학생에게는 `starter.zip`만 제공합니다.** `grading-private.zip`에는 정답과 오답이, `assignment.json`과 채점 ZIP 양쪽에는 비공개 테스트가 들어 있습니다. 출력 폴더는 교수자만 접근할 수 있는 곳에 둡니다.

1. **새 과제 준비 → 직접 만들기 → Python 3.12**를 선택합니다. 제목과 문제 설명에 `assignment.json`의 `title`과 `description` 값을 입력합니다. 서버가 저장된 문제 설명으로 배포용 `README.md`를 만듭니다. 마크다운 원문은 학생 ZIP의 `README.md`에서 그대로 복사할 수 있습니다.
2. 제출 마감을 입력하거나 **시험용 마감 없음**을 선택한 뒤 **통합 과제·채점 작성 시작**을 누릅니다. **학생 배포 자료**에서 `starter.zip`을 선택하고 내용을 확인한 뒤 **자료 등록**을 누릅니다.
3. **교수자 채점 자료**에서 `grading-private.zip`을 선택하고 **채점 템플릿 한 번에 저장**을 누릅니다. ZIP 안의 경로는 `solution/main.py`, `negative/main.py`, `tests.json`으로 유지합니다.
4. 수정한 테스트와 배점을 확인하고 위의 검증·공개 절차를 따릅니다.

## 교수자 전용 시연 키트 만들기

저장소 최상위에서 현재 소스로 빌드하고 검토한 서버 wheel을 지정합니다. 출력 ZIP은 새 이름을 사용하세요.

```sh
python examples/python-workshop/build_kit.py \
  --wheel dist/school_autograde-0.1.0-py3-none-any.whl \
  --output build/Autograde-Python-Instructor-Kit.zip
```

도구는 wheel을 설치하거나 실행하지 않습니다. 수업 자료와 서버 Python 모듈이 현재 소스와 일치하는지 확인한 뒤 ZIP의 SHA-256을 출력합니다. 같은 환경에서 동일한 wheel과 원본 파일을 사용하면 같은 ZIP이 생성됩니다.

압축을 풀고 `START-HERE.txt`를 읽으세요. `class-preview.html`은 서버 없이 열 수 있습니다. 실제 채점은 Python 3.12, Git, Docker Desktop이 있는 Mac에서 `server/scripts/prepare-python-demo.command`로 준비하고 `server/scripts/teach-python.command`로 시작합니다. 앱 선택 창에서 **취소**를 누르면 브라우저만으로 제출과 재제출을 시연할 수 있습니다. **학생에게는 `student/starter.zip`만 전달하세요.** 서버 wheel과 `instructor` 폴더에는 정답과 비공개 테스트가 포함됩니다.

교수자가 직접 실습해 보려면 기존 시연을 종료하고 `server/scripts/author-python.command`를 더블클릭하세요. 새 수업에 합성 수강생 세 명을 준비하고 과제 등록 화면을 엽니다. [교수자 실습 확인표](../../docs/testing/python-instructor-evaluation.md)와 [오류 안내 예시](../../docs/testing/python-feedback.md)는 키트 안의 `server/docs/testing`에도 있습니다.

## Apple Silicon용 오프라인 키트 만들기

제작 PC에 Python 3.12(arm64), uv, Git, Docker Desktop을 준비한다. 기관에서 사용과 재배포를 검토한 파일로 교수자 전용 ZIP을 만든다. 최초로 입력 파일을 받을 때만 인터넷 연결이 필요하다. 아래 명령은 저장소 루트에서 실행한다. 기존 빌드와 겹치면 `out`을 새 디렉터리로 바꾼다.

```sh
set -eu
out="$PWD/build/python-offline"
mkdir -p "$out/inputs/wheels"
image='python@sha256:0f5b26b9518d002b6173fd61daad821fa340635ebfec5bba471013f9ca114579'
uv lock --check
uv build --wheel --out-dir "$out"
uv export --frozen --no-dev --no-emit-project --no-header --no-annotate > "$out/inputs/requirements.txt"
python3.12 -I -m pip --isolated --disable-pip-version-check download \
  --only-binary=:all: --require-hashes --dest "$out/inputs/wheels" -r "$out/inputs/requirements.txt"
docker pull --platform=linux/arm64 "$image"
docker image save --platform=linux/arm64 --output "$out/inputs/image-arm64.tar" "$image"
python3.12 -I -B examples/python-workshop/build_kit.py \
  --wheel "$out/school_autograde-0.1.0-py3-none-any.whl" \
  --offline-macos-arm64 "$out/inputs" --output "$out/Autograde-Python-Offline-macOS-arm64.zip"
```

도구는 `uv.lock`의 파일 이름·크기·SHA-256을 확인한 의존 패키지 9개와 지정된 Linux arm64 이미지 한 개만 넣는다. 원본 이미지의 다른 태그와 파일은 제외한다. 검토한 버전이 바뀌면 `offline_kit.py`의 대상과 시험을 함께 갱신한다. 교수자에게는 완성한 ZIP과 확인용 SHA-256을 전달한다. 원본 tar와 제작 폴더를 전달할 필요는 없다.

시연 Mac에서는 Python 3.12(arm64), Git과 Docker Desktop의 로컬 Linux 엔진이 필요하다. 최초 이미지 등록에는 containerd 저장소가 필요하다. ZIP을 새 폴더에 풀고 `START-HERE.txt`를 읽은 뒤 아래 파일 중 **하나만** 더블클릭한다.

| 실행 파일 | 교수자가 보여 줄 과정 |
| --- | --- |
| `Start.command` | 기본 두 답안을 차례로 제출해 60점에서 100점으로 바뀌는 과정을 확인한다. 직접 공개한 과제는 학생용 파일을 브라우저에서 편집하고 제출한다. |
| `Start-IDE.command` | 별도 배포한 Mac IDE ZIP을 풀고 선택 창에서 Autograde IDE.app을 지정한다. 과제 수령·편집·로컬 실행·공식 제출을 IDE에서 시연한다. 선택을 취소하면 웹 수업이 열린다. |

두 실행 파일 모두 처음 실행할 때 동봉한 패키지와 이미지로 환경을 준비한다. 다음 실행부터 전용 가상환경과 로컬 이미지를 재사용한다. 같은 수업에서 직접 출제하고 학생 IDE로 확인하려면 `Start-IDE.command`로 시작해 시연 탭의 **새 과제 작성**을 선택한다. 빈 수업에서 출제만 하려면 시연 종료 후 `server/scripts/author-python.command`를 연다. 시연을 종료하면 임시 수업과 답안이 삭제된다.

개발자 인수 시험은 Python 3.12와 pytest, Playwright, Chrome이 준비된 Apple Silicon에서 실행한다. 출력의 SHA-256을 배포할 ZIP과 비교한다.

```sh
python3.12 -m pytest -q -s tests/isolated/test_python_offline_kit.py \
  --python-offline-wheel "$out/school_autograde-0.1.0-py3-none-any.whl" \
  --python-offline-payload "$out/inputs" --python-editor-browser chrome
```

## 예제 검증

```sh
python -m pytest -q tests/unit/test_python_workshop.py tests/unit/test_python_teacher_kit.py
```

예제 검증에서는 이 저장소에 포함된 네 가지 코드만 실행합니다. 실제 학생 코드는 수업용 채점 환경에서 실행하세요.
