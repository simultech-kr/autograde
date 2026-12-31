# Mac 10.48.0·10.48.1 전체판의 Babel 번들 입력 명세

기관 기술 검토 담당자는 [기존 검토 보고서](python-mac-classroom-runtime.md#검토-보고서-재생성)의 **125번 babel-packages**를 이 자료와 함께 확인한다. 이 자료는 전체판의 Next.js 16.4.6에 들어 있는 두 파일을 재현한 기록에 한정한다. 경량판과 서버용 설치본에는 같은 결과를 적용하지 않는다.

## 확인 범위

| 질문 | 대조 결과 |
| --- | --- |
| 번들 제작에 사용된 패키지는 몇 개인가 | 직접 입력 17개와 전이 입력 112개에서 모듈 291개를 추적했다. 별도로 Next.js 진입점 1개가 있다. |
| 보완본에 이미 같은 패키지가 있는가 | 기존 명세의 패키지 URL과 일치하는 것은 2개다. 이번에 추가로 식별한 127개는 번들에 사용된 입력이다. 설치본의 파일 수와 독립 설치 패키지 수를 늘리지 않는다. |
| 고지 원문은 어떻게 확인했나 | 기존 목록과 원문 SHA-256이 같은 것은 8개다. 추가 19개를 포함해 중복을 제거한 27개 원문을 대조했다. esrecurse는 README의 License 절을 사용했다. 결과 폴더에는 출처와 해시만 들어간다. |
| 외부 참조는 무엇인가 | Node.js 내장 이름 7개와 Next.js 경로 7개를 구분했다. Next.js 경로는 기존 126·128·175·218번 디렉터리의 파일 트리와 연결했다. 예를 들어 semver는 218번이며 최상위 npm 패키지 88번과 다르다. |
| 어떤 검토가 남았나 | 번들 자체의 독립 버전, 외부 참조의 하위 의존성과 실제 실행 여부를 확정하지 않았다. 런타임 모듈 2개와 빌드 전용 후보 6개를 별도 표기했다. 기존 검토 9건과 미승인 상태는 유지된다. |

## 오프라인 생성과 재검증

저장소 루트에서 CPython 3.12로 실행한다. 원래 [입력 대조 도구](../../scripts/check_babel_inputs.py)의 수집 결과인 `babel-inputs.json`과 원문 27개가 있는 폴더를 `INPUTS`에 지정한다. 해시만 수록한 검토용 ZIP으로는 원문 대조를 할 수 없다. `SUPPLEMENT`는 [같은 버전의 구성 명세 보완본](python-mac-trial-install.md)을 푼 디렉터리다.

입력 자료는 두 버전이 공유한다. 설치본, 보완본과 출력은 버전별로 구분한다. 10.48.0 보관본을 다시 확인할 때는 아래 `PATCH`를 `0`으로 바꾸고 기존 자료 폴더를 지정해 `--verify`만 실행한다.

```sh
PATCH=1
APP="$HOME/Applications/AutogradeTrial-1048-$PATCH"
INPUTS="$HOME/review/babel-inputs"
SUPPLEMENT="$HOME/review/Autograde-Python-10.48.$PATCH-Supplement"
OUTPUT="$HOME/review/Babel-10.48.$PATCH"
python3.12 -ISB scripts/mac_babel_addendum.py --installed "$APP" \
  --supplement "$SUPPLEMENT" --inputs "$INPUTS" --output "$OUTPUT"
python3.12 -ISB scripts/mac_babel_addendum.py --installed "$APP" \
  --supplement "$SUPPLEMENT" --inputs "$INPUTS" --verify "$OUTPUT"
```

`--output`은 기존 디렉터리와 입력 폴더 내부의 경로를 거부한다. `--verify`는 세 파일을 다시 계산해 내용 전체를 비교하며 결과를 수정하지 않는다. 원본이 바뀌었으면 교체된 파일과 버전을 확인하고 새 폴더에 다시 생성한다. 두 명령 모두 인터넷 연결이나 앱 실행이 필요 없다.

CycloneDX 1.6 스키마 검사까지 수행하려면 [구성 명세 확인 환경](python-mac-trial-install.md#기관용-구성-명세-확인)의 Python으로 `-ISB` 대신 `-IB`를 쓰고 명령 끝에 `--schemas "$SCHEMAS"`를 추가한다. 검증 결과의 `schema_validated`가 참인지 확인한다.

- **START.html**을 열면 패키지별 입력 구분과 고지 해시 대조 결과를 확인할 수 있다. 로컬 Chrome은 링크한 JSON을 같은 탭에서 열 수 있다.
- **evidence.json**에는 원본 보고서, 번들 재현 결과, 입력 파일, 수정 전후 해시, 고지와 외부 참조의 연결을 기록한다.
- **babel-inputs.cdx.json**은 번들 입력만 기록한 CycloneDX 1.6 명세다. 부분 명세로 표시하고 전체 런타임 의존성 그래프를 추정하지 않는다. `source-archive-sha256`은 원본 npm 압축 파일의 해시다.

## 실습실 SDK 소스 대조

Mac 10.48.1 실습 ZIP에 포함된 WASM의 소스 경로와 Emscripten SDK의 musl, compiler-rt 소스를 대조한다. [대조 도구](../../scripts/mac_trial_sdk_delta.py)는 고정된 공개 Git 트리에서 파일 목록과 원문 해시를 읽는다. 설치 앱과 기존 검토 기록은 바꾸지 않는다.

```sh
LAB="$HOME/Applications/AutogradeTrial-1048-1/.runtime/Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip"
REVIEW="$HOME/SDK-Review-10.48.1"
python3.12 -IB scripts/mac_trial_sdk_delta.py --lab "$LAB" --collect "$REVIEW"
python3.12 -IB scripts/mac_trial_sdk_delta.py --lab "$LAB" --verify "$REVIEW"
```

처음 수집할 때는 새 경로와 외부 네트워크가 필요하다. 재검사에는 수집한 두 JSON 파일과 원본 실습 ZIP을 사용하며 인터넷에 연결하지 않는다.

| SDK 파일 | 대조한 수 | 기준 소스와 동일 | 내용 변경 | SDK에만 존재 |
| --- | ---: | ---: | ---: | ---: |
| musl | 1,628 | 1,438 | 162 | 28 |
| compiler-rt builtins | 199 | 139 | 56 | 4 |

WASM에서 확인한 compiler-rt 경로 14개 중 `absvti2.c`와 `negvti2.c`가 기준 소스와 달랐다. 경로와 기준 트리 사이의 차이가 기록되므로 독립 패키지의 배포 버전이나 실제 실행된 코드를 단정할 수 없다. 고지 원문과 독립 버전의 검토 상태는 그대로 유지한다.
