# R10.39~R10.41 브라우저용 Python 실행 자료와 고지 대조

전산 담당자는 `runtime-review/START.html`을 Chrome에서 연다. 화면별로 어떤 실행 자료와 고지가 들어 있는지 확인할 수 있다. 인터넷 연결, Python 설치, 학생 계정은 필요 없다. **고지 14건과 구성 목록 한 번에 저장 (ZIP)**을 눌러 검토 담당자에게 전달할 파일을 받는다. ZIP에는 고지 원문 14개와 구성 목록 JSON만 들어 있다. 개별 원문은 제목을 펼쳐 저장한다.

**검사 대상**은 [R10.39~R10.41 자료실](python-portal-delivery.md)의 교수자 ZIP·학생 ZIP·Apple Silicon Mac 기관 ZIP이다. 이 대조를 통과해도 공급자 서명, 구성 요소별 고지 적용 범위와 소스 제공 조건 검토, 기관 인수는 별도로 진행한다. 서버의 다른 구성 요소와 채점기, 실습실 PC, 교수가 새로 편집한 과제, Ubuntu용 설치본은 검사 범위 밖이다. [서버 설치본과 웹 패키지 검토](python-package-review.md)도 함께 진행한다.

## 서버에 9건, 학생용 자료에 14건이 보이는 이유

| 확인한 파일 | 포함한 고지 | 대조 결과 |
| --- | --- | --- |
| 서버 설치본 속 기본 실습 템플릿 | 기본 9건 | 내부 설치 검토 목록과 실습 HTML, 원문 텍스트의 내용 일치 |
| R10.41 시험 분반에서 새로 내려받은 공개 연습 ZIP | 기본 9건과 추가 5건 | 학생용 실습과 실행 구성 5개 및 고지 배열 일치 |
| 학생용 자전거 실습 ZIP | 기본 9건과 추가 5건 | 교수자 ZIP에 들어 있는 학생용 ZIP과 일치 |
| 교수자 자전거 시연 안의 실습 | 기본 9건과 추가 5건 | 내장 HTML과 학생용 실습 HTML이 바이트 단위로 일치 |
| 교수자 과제 편집기 | 기본 9건과 추가 5건 | 학생용 실습의 실행 코드·자료와 고지 배열 일치 |

기관 설치본의 기본 실습 템플릿과 학생에게 따로 전달하는 자전거 과제는 ZIP의 이름이 같다. 포함된 문제와 고지 범위가 다르므로 파일을 교환하지 않는다. 학생에게는 자료실의 `student/Autograde-Python-Lab.zip`만 전달한다.

추가 5건은 bzip2, HACL*, KaRaMeL, CPython의 `_blake2`, BLAKE2다. 서버는 편집기용 `studio_notices.json`을 별도로 포함한다. 설치본의 서버 원본과 Python wheel의 해당 파일이 동일하고 그 내용이 추가 고지 5건과 일치하는지 대조했다. 원본 출처와 함께 수록한 텍스트의 조합은 [고지 생성 코드](../../examples/python-workshop/semester/browser_notices.py)에 기록돼 있다.

실행 자료는 Pyodide 0.27.7과 CPython 3.12.7을 기준으로 검사한다. `worker`와 `bridge`의 UTF-8 바이트, WebAssembly 파일과 표준 라이브러리 ZIP, 패키지 목록 JSON의 디코딩한 바이트를 비교한다. 패키지 목록에 등장하는 모든 항목이 배포 ZIP에 포함된다는 의미는 아니다. 원본 npm 아카이브의 출처와 SHA-512는 [빌드에 사용하는 고정값](../../examples/python-workshop/browser/runtime.py)이다. 이번 검사에서 외부 원본을 다시 내려받지는 않는다.

## 수업 포털에서 새로 받은 실습 ZIP 확인하기

R10.41에서 새로 생성한 연습 ZIP은 기본 템플릿의 9건에 추가 고지 5건을 합친다. R10.39와 R10.40의 과거 다운로드는 그대로 남는다. 수업에서 새 파일을 배포할 때는 시험 분반에서 다시 받고 아래와 같이 검증한다. `practice.zip`은 확인할 공개 연습 파일의 경로로 바꾼다.

```sh
python3.12 -ISB scripts/inspect_portal_runtime.py --handoff handoff --course-zip practice.zip
```

R10.41 기관 자료실과 대조한 뒤 `runtime_match`가 참이고 `components`가 5, `notices`가 14인지 확인한다. 보고서에는 학생의 답안이나 문제 본문이 들어가지 않는다. 출제 내용과 채점 기준은 교수자가 별도로 확인한다.

## 공급자 재현과 수신 확인

신뢰하는 저장소의 루트에서 macOS 또는 Linux의 Python 3.12로 실행한다. `handoff`에는 수정하지 않은 R10.39~R10.41 자료실을 둔다. 출력은 자료실 바깥의 **새 폴더**를 지정한다. 별도 패키지 설치와 네트워크 연결은 필요 없다.

```sh
python3.12 -ISB scripts/inspect_portal_runtime.py --handoff handoff --output runtime-review
python3.12 -ISB scripts/inspect_portal_runtime.py --handoff handoff --check runtime-review
```

첫 명령은 [전달 자료 검증기](../../scripts/build_portal_delivery.py)로 역할별 ZIP의 크기와 SHA-256, 미리보기와 전체 폴더 구성을 확인한다. 검증한 바이트만 메모리에서 읽는다. 자료실의 프로그램을 실행하거나 ZIP 속 경로를 디스크에 풀지 않는다. 교재, 정답, 학번이나 개별 점수는 결과에 복사하지 않는다.

두 번째 명령은 신뢰하는 소스와 자료실로 결과를 다시 계산해 검토 폴더 전체와 대조한다. 파일이 빠졌거나 추가·수정된 경우, 심볼릭 링크를 사용한 경우에는 중단한다. 다운로드한 파일은 별도 폴더에 보관한다. 검증 오류가 나면 수신본을 보존하고 최초 전달본으로 새 경로에서 다시 검사한다.

| R10.41 결과 파일 | SHA-256 |
| --- | --- |
| `START.html` | `ae215631796f15c9cd7b40d02ce268f2d5d0761ffdcfaaa495eb6510e3ebdfe4` |
| `inventory.json` | `8140a0c9a3c5b7b58b718a8dd8db820a4b2f4908f568b67082b2a6b4ca8b99cf` |
| `SHA256SUMS` | `8b2e84ccf01aa0ba6d8a6b8ca6ebb445b9a67034906545248d981f4c23998577` |

`inventory.json`의 `notices_sha256`은 화면에 들어 있는 14건의 원본 배열을 기준으로 한다. 각 원소는 `title`, `url`, `text` 세 필드를 가지며 원래 순서를 유지한다. 각 원소의 키를 정렬하고 공백 없이 직렬화한 UTF-8 데이터의 SHA-256은 `40ce3caf1d297a8a29604deb964316e51974e7854255a734b8f90f01e1f951ff`다. 이 값은 원문 대신 상대 경로와 해시를 담은 보고서의 `notices` 목록을 직접 해시한 값과 다르다.

이전 R10.39는 오프라인 Chrome 159에서 화면 폭 320·375·768·1366px로 모든 상세 항목을 열었다. 1366px에서 고지 14건과 구성 목록, 일괄 ZIP까지 16건의 다운로드를 원본과 대조했다.
