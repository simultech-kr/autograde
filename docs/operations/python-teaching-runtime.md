# R10.49.7 교수자·학생용 Python 실습의 구성과 고지 검토

기관 검토 자료의 `START.html`을 Chrome에서 엽니다. 인터넷이나 별도 설치 없이 **고지 14건과 구성 목록 저장 (ZIP)**을 선택합니다. 내려받는 파일에는 원문 텍스트 14개와 `inventory.json`이 들어 있습니다. 과제 코드, 해답, 사용자 명단과 제출물은 넣지 않습니다. 원문 한 건만 필요하면 제목을 펼치고 저장합니다.

## 검사한 범위

| 시험판 ZIP | 직접 대조한 자료 |
| --- | --- |
| `Autograde-Python-Practice-Addition.zip` | 학생용 덧셈 실습 HTML 한 개와 고지 14건 |
| `Autograde-Python-Teaching-R10.49.7-Instructor-Only.zip` | 동일한 덧셈 HTML, 과제 편집기, 자전거 예제에 포함된 실행 자료와 고지 14건 |
| `Autograde-Python-Institution-R10.49.7.zip` | 표준판과 Google 선택판의 기본 템플릿 고지 9건 및 서버 원본·설치용 wheel에 따로 둔 추가 고지 5건 |

학생용 화면에서는 **사용 안내**, 교수자 편집기에서는 **모의 채점 열기**, 자전거 시연에서는 페이지 아래의 **실행 환경과 오픈소스 고지**에서 원문을 확인합니다. 교수자용 ZIP은 해답을 포함하므로 학생에게 전달하지 않습니다.

실행 자료는 Pyodide 0.27.7과 CPython 3.12.7에 해당합니다. `components`는 브라우저에서 쓰는 실행 코드 2개와 자료 3개입니다. `upstream.files`는 앞의 실행 코드에 포함된 npm 원본 JS 두 개를 분리하여, 같은 자료 3개와 함께 대조한 결과입니다. 두 목록의 항목을 더해 구성 요소 수로 쓰지 않습니다. 원본은 저장소에 기록한 검증값을 사용했으며 인터넷에서 다시 받지 않았습니다.

`source_references`의 Stackframe, musl, LLVM compiler-rt는 비교 대상으로 삼은 소스를 기록한 것입니다. 실제 이식·수정본의 독립 버전까지 확인되지 않았습니다. 공급자 확인, 각 고지의 적용 범위와 재배포 검토, 기관 인수는 별도입니다. 검토 대상은 위 세 ZIP 안의 브라우저 실습 자료에 한정합니다. 운영 서버, 채점기, 나중에 생성한 과제, 서버의 다른 패키지는 포함하지 않습니다.

## 담당자 재현 절차

검토하는 Mac 또는 Linux에서 신뢰하는 저장소의 루트로 이동합니다. 원본 세 ZIP이 있는 폴더와 새 검토 폴더의 절대 경로를 지정하세요. 기존 폴더에 덮어쓰지 않습니다. 아래 예시는 세 ZIP을 저장소 옆 `output/python-institution-1049-7`에 둔 경우입니다.

```sh
out="$(cd ../output && pwd)"
source_dir="$out/python-institution-1049-7"
review="$out/python-review-teaching-1049-7"
python3.12 -ISB scripts/inspect_teaching_runtime.py --release R10.49.7 --handoff "$source_dir" --output "$review"
python3.12 -ISB scripts/inspect_teaching_runtime.py --release R10.49.7 --handoff "$source_dir" --check "$review"
```

검토 폴더를 이미 받았다면 `--check` 명령만 실행합니다. 원본 크기와 SHA-256을 먼저 확인하고 실제 내용을 메모리에서 읽어 검토 결과 전체를 새로 계산합니다. 이 과정에서는 배포 ZIP의 JS·WASM을 실행하지 않습니다. 받은 검토 폴더 안에 파일을 추가하면 일치 검사에서 거부하므로 내려받은 파일은 다른 곳에 저장합니다.

브라우저 검사는 별도로 Playwright와 Chrome을 설치한 검증 장비에서 실행하세요. 이때만 원본 확인을 통과한 HTML의 실제 버튼과 다운로드를 시험합니다.

```sh
python3.12 -IB tests/isolated/check_teaching_notices.py --release R10.49.7 --handoff "$source_dir" --review "$review"
```


시연 화면과 실습을 함께 점검하려면 다음 명령을 사용합니다. Chrome이 네트워크를 끈 상태에서 모의 학생 ZIP을 저장하고 교사용 편집기와 학생 실습을 별도 탭에서 실행합니다. 두 번째 탭을 열어도 첫 답안이 남아 있는지 확인합니다.

```sh
python3.12 -IB tests/isolated/check_opening_release.py --release R10.49.7 --handoff "$source_dir"
```

R10.49.6 자료를 확인할 때는 원본 및 검토 폴더와 모든 명령의 `--release`를 해당 판으로 변경하세요. R10.49.5에서는 고지 검사만 지원합니다. 소스 트리의 대조 방법과 확인 범위는 [실습 파일의 소스 출처](python-runtime-sources.md)를 참조하세요.
