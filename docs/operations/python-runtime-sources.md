# Python 실습 파일의 소스 출처 보완 검토

## 기관 담당자의 판단 기준

R10.49.7 교수자·학생·기관 ZIP을 [실행 환경과 고지 검토](python-teaching-runtime.md)와 같은 원본으로 점검했다. 세 ZIP에서 확인한 Pyodide 0.27.7 실행 자료 다섯 개와 Stackframe, musl, LLVM compiler-rt의 고지 원문 세 건을 공개 자료와 대조했다. 서버 설치판의 템플릿과 사용자용 실습 화면에 있는 고지 전체의 범위는 기존 검토 문서를 참조한다.

**compiler-rt 검토 시 숫자 17.0.4에 주의한다.** Emscripten 3.1.58의 [설명 파일](https://raw.githubusercontent.com/emscripten-core/emscripten/3.1.58/system/lib/compiler-rt/readme.txt)은 17.0.4를 가리킨다. 기존 기록에 있는 17.0.4는 이 파일에서 읽은 값이다. [LLVM 18.1.2로 변경한 이력](https://github.com/emscripten-core/emscripten/pull/21663)과 수록 소스를 추가 대조했다. SDK의 내장 함수 디렉터리 Git 트리 ID는 이 변경 직후와 같다. [Emscripten용 LLVM 수정 커밋](https://github.com/emscripten-core/llvm-project/commit/f0ef0878177f160bab02a1e8b2355e748a56a094)의 바로 앞 커밋은 [LLVM 18.1.2 원본](https://github.com/llvm/llvm-project/releases/tag/llvmorg-18.1.2)이다.

| SDK의 소스 범위 | 대조한 파일 수 | 기준 소스와 같은 파일 | 수정 저장소와 같은 파일 |
| --- | ---: | ---: | ---: |
| compiler-rt의 `lib/builtins` | 199 | 198 | 199 |
| musl | 1,628 | 1,438 | 1,619 |

비교 단위는 같은 상대 경로의 Git 파일 ID다. SDK에 복사되지 않은 원본 파일은 분모에서 제외한다. compiler-rt는 내장 함수 디렉터리에 한정하며 별도로 대조한 최상위 고지 파일도 분모에 포함하지 않는다.

- **LLVM compiler-rt**의 기준 소스와 달랐던 한 파일은 `fp_compare_impl.inc`다. WASM에 남은 내장 함수 경로 14건은 모두 기준 소스와 수정 저장소 양쪽에서 SDK와 일치했다. 여기서 대조한 것은 경로에 해당하는 소스다. WASM 안에서 원문을 복원한 결과로 해석하지 않는다.
- **musl**은 [SDK의 VERSION](https://raw.githubusercontent.com/emscripten-core/emscripten/3.1.58/system/lib/libc/musl/VERSION)과 [1.2.5 적용 기록](https://github.com/emscripten-core/emscripten/pull/21598)을 확인했다. [수정 저장소의 3.1.57 시점](https://github.com/emscripten-core/musl/commit/21b82592770f6441cc1c4b2c4ddb1c18a0f6c14b)과 비교하면 `src/linux/statx.c`, `src/thread/pthread_join.c` 두 파일의 ID가 다르고 SDK에만 일곱 파일이 있다. 이 9건은 `source-review.json`의 `musl.fork`에 구분했다. [SDK의 소스 복사 도구](https://github.com/emscripten-core/emscripten/blob/a41843e0860e52c948c1fce20307933c6631c800/system/lib/update_musl.py)와 [추가 반영 기록](https://github.com/emscripten-core/emscripten/pull/21771)도 함께 검토한다.
- **Stackframe**은 [Pyodide 0.27.7](https://github.com/pyodide/pyodide/releases/tag/0.27.7)의 npm 소스 맵에서 [TypeScript 이식본](https://github.com/pyodide/pyodide/blob/8250fdc3dc7bfd587fd8f4cc267e173095c58445/src/js/vendor/stackframe/stackframe.ts)을 확인했다. 이식 직전 잠금 파일의 1.3.4, npm 패키지의 Git 커밋과 [해당 원문](https://github.com/stacktracejs/stackframe/blob/e07cfd43e89b0565f41856e9285d154aee6c0be3/stackframe.js), 고지를 대조했다. 모듈 포장과 타입 선언 등 기존 대조 도구가 정한 차이를 제외한 구현 토큰 891개가 일치했다.

## 실행 방법

신뢰하는 저장소의 루트에서 Python 3.12와 `/usr/bin/curl`을 갖춘 Mac 또는 Linux를 사용한다. 원본 ZIP 세 개를 같은 폴더에 준비한다. 검토 결과는 별도 폴더를 지정한다.

```sh
out="$(cd ../output && pwd)"
source_dir="$out/python-institution-1049-7"
review="$out/python-review-sources-1049-7"
```

**이미 결과를 받은 담당자**는 아래 명령 한 개만 실행한다. 인터넷 접속이 필요 없다. 배포 ZIP과 소스 목록을 고정 SHA-256과 대조하고 두 JSON과 계산 결과를 비교한다. 온라인에서 확인한 npm 원본과 Git 서버를 이 단계에서 다시 조회하지 않는다.

```sh
python3.12 -ISB scripts/verify_pyodide_sources.py --release R10.49.7 \
  --handoff "$source_dir" --verify "$review"
```

**직접 수집할 담당자**는 기존 폴더가 없는 경로에서 다음 명령을 먼저 실행한 뒤 위의 오프라인 검사를 진행한다. 고정된 GitHub, npm, Chromium 원본 URL만 조회한다. 다운로드한 코드와 빌드 스크립트는 실행하지 않는다. HTTP 오류나 트리 누락은 수집 실패로 처리한다. 결과 폴더에는 파일 경로별 Git ID와 대조 결과를 보관한다. 원본 ZIP과 다운로드한 소스 파일은 복사하지 않는다.

```sh
python3.12 -ISB scripts/verify_pyodide_sources.py --release R10.49.7 \
  --handoff "$source_dir" --collect "$review"
```

**앞서 수집한 소스 트리를 재사용할 때**는 아래 명령으로 새 검토 폴더를 만들 수 있다. 위의 온라인 수집과 둘 중 하나만 실행한다. 도구는 이전 목록의 SHA-256을 확인하고 새 배포판의 ZIP 세 개와 실행 파일을 다시 검사한다. 이전 검토 결과를 새 배포판에 그대로 적용하지 않는다.

```sh
python3.12 -ISB scripts/verify_pyodide_sources.py --release R10.49.7 \
  --handoff "$source_dir" --reuse-trees "$out/python-review-sources-1049-6/source-trees.json" "$review"
```

R10.49.7에서는 위의 방법으로 확인했다. `source-review.json`의 SHA-256은 `24f3138cab739e701d04257d0558728a7836b3a32580be681966d503f6da609f`이다. `source-trees.json`은 아래 R10.49.6과 동일하다.

두 번 독립 수집한 뒤 대조한 R10.49.6 파일의 SHA-256은 다음과 같다.

| 파일 | SHA-256 |
| --- | --- |
| `source-review.json` | `105b64eed44aff290bed5ca431ee5a7fb9e6d633ff4bc0e9813d9c79461ea95e` |
| `source-trees.json` | `6c3de23a9b116fa781c93408b69d3ab0e5c6eb45062abf87cb33fce638b67c24` |

## 아직 필요한 증거

실제 WASM을 빌드할 때 사용한 전체 소스, 패치, 도구의 버전과 옵션을 확인하려면 공급자의 빌드 기록이나 동일 결과를 재현한 빌드가 필요하다. 각 소스의 독립 바이너리 버전, 발행자 인증, 라이선스 검토 완료와 제품 배포 승인은 이 도구에서 모두 미확인으로 유지한다.
