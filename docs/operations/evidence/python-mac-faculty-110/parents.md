# Autograde Python · 내장 구성품 버전 대조

Mac 1.10.0과 기관판 R10.49.41의 내부 검토용 자료입니다. **판매·재배포 미승인** 상태입니다.
배포 위치 15건, 구성품 8종 모두 상위 제품과 이전 근거가 일치했습니다. 독립 버전이 새로 확인된 항목은 0건입니다.
상위 제품 버전과 비교용 원본 버전은 내장 코드의 독립 버전으로 사용하지 마세요. 기존 구성품 목록과 고지 파일은 그대로 유지합니다.

## 배포 위치별 대조

| 검토 번호 | 적용 위치 | 구성품 | 독립 버전 | 상위 제품·버전 | 상위 검토 번호 | 연결 근거 |
|---|---|---|---|---|---|---|
| part-0001 | 기관 두 판 | `BLAKE2 · 참조 구현` | 미확인 | CPython 3.12.7 | part-0002 | 수정한 참조 구현 · component-0001 |
| part-0006 | 기관 두 판 | `HACL*` | 미확인 | CPython 3.12.7 | part-0002 | SHA3 소스 한 파일 일치 · component-0006 |
| part-0007 | 기관 두 판 | `KaRaMeL · HACL* 지원 헤더` | 미확인 | CPython 3.12.7 | part-0002 | 수정한 지원 헤더 · component-0007 |
| part-0008 | 기관 두 판 | `LLVM compiler-rt` | 미확인 | Emscripten 3.1.58 | part-0004 | SDK 내장 함수 비교 · component-0008 |
| part-0010 | 기관 두 판 | `Stackframe` | 미확인 | Pyodide 0.27.7 | part-0009 | TypeScript 이식본 · component-0010 |
| part-0012 | 기관 두 판 | `musl` | 미확인 | Emscripten 3.1.58 | part-0004 | SDK의 수정된 libc · component-0012 |
| part-0104 | 기관 두 판 | `babel-packages` | 미확인 | next 16.4.6 | part-0054 | 재현한 번들 · component-0106 |
| part-0218 | 기관 두 판 | `undici/lib/web/fetch` | 미확인 | undici 8.14.1 | part-0074 | 내장 fetch 구현 · component-0220 |
| part-0291 | Mac 앱 | `babel-packages` | 미확인 | next 16.4.6 | part-0261 | 재현한 번들 · component-0106 |
| part-0417 | Mac 앱 | `BLAKE2 · 참조 구현` | 미확인 | CPython 3.12.7 | part-0418 | 수정한 참조 구현 · component-0001 |
| part-0422 | Mac 앱 | `HACL*` | 미확인 | CPython 3.12.7 | part-0418 | SHA3 소스 한 파일 일치 · component-0006 |
| part-0423 | Mac 앱 | `KaRaMeL · HACL* 지원 헤더` | 미확인 | CPython 3.12.7 | part-0418 | 수정한 지원 헤더 · component-0007 |
| part-0424 | Mac 앱 | `LLVM compiler-rt` | 미확인 | Emscripten 3.1.58 | part-0420 | SDK 내장 함수 비교 · component-0008 |
| part-0426 | Mac 앱 | `Stackframe` | 미확인 | Pyodide 0.27.7 | part-0425 | TypeScript 이식본 · component-0010 |
| part-0428 | Mac 앱 | `musl` | 미확인 | Emscripten 3.1.58 | part-0420 | SDK의 수정된 libc · component-0012 |

## 구성품별 확인 사항

근거 지문은 고지문 또는 패키지 메타데이터의 SHA-256입니다. 실행 파일의 지문과 구분하세요.
아래 대조 결과는 R10.49.32의 검토 기록에서 가져왔습니다. 근거 파일 경로는 그 검토 폴더를 기준으로 합니다.

### BLAKE2 · 참조 구현 · component-0001

WASM에 PyInit__blake2와 BLAKE2b 설명이 있습니다. 기존 소스 대조에서 CPython의 blake2b-ref.c는 libb2 비교 파일보다 7행이 적고 한 행이 바뀌었습니다.

**후속 확인** · 빌드 로그에서 실제 선택한 구현 파일과 적용한 패치를 확인하세요.

근거 파일 `browser/index.json` · 항목 지문 `61c528dbcae262013d1408cd24e7f9e6ab224c34752049f65c2b8eff033d3d2c`

### HACL\* · component-0006

WASM에서 Hacl_Hash_SHA3.c 경로를 찾았습니다. 기존 기록에서 CPython과 HACL*의 이 파일은 SHA-256이 같습니다.

**후속 확인** · 실제 빌드에 사용한 HACL* 커밋과 함께 컴파일한 다른 파일도 확인하세요.

근거 파일 `browser/index.json` · 항목 지문 `998ce04fb8ad9dedb0bc1b44938f8c3dcf1089780fa105ce1c8c30fb5554d78c`

### KaRaMeL · HACL\* 지원 헤더 · component-0007

WASM에서 KaRaMeL 오류 문구를 찾았습니다. 기존 소스 대조에서 CPython의 target.h에는 비교 헤더의 두 구간 총 91행이 빠져 있습니다.

**후속 확인** · 빌드에 포함한 헤더 목록과 KaRaMeL 원본 커밋, 변경 내역을 확인하세요.

근거 파일 `browser/index.json` · 항목 지문 `f2b3ad16a2033c21396032ff826d30b820979c1cec89bd36029edd74f1ad3779`

### LLVM compiler-rt · component-0008

WASM의 내장 함수 경로 14개 모두 SDK, LLVM 18.1.2 비교본과 수정 저장소에서 Git 파일 ID가 같습니다. 고지도 세 저장소와 일치합니다.

**후속 확인** · 링크 기록에서 실제 사용한 객체와 소스 커밋을 확인하세요. 17.0.4는 SDK 설명 파일의 표기입니다.

근거 파일 `browser/index.json` · 항목 지문 `1a8f1058753f1ba890de984e48f0242a3a5c29a6a8f2ed9fd813f36985387e8d`

### Stackframe · component-0010

Pyodide의 pyodide.js에서 StackFrame과 getFunctionName을 확인했습니다. 1.3.4는 TypeScript 이식 전 비교한 패키지 버전입니다.

**후속 확인** · 실제 빌드에 사용한 이식본의 커밋과 추가 변경 내역을 확인하세요.

근거 파일 `browser/index.json` · 항목 지문 `899da9d991cb211a3642b84e82a9ae0b4b4e44546fd207e34d7d4ec2eb40f420`

### musl · component-0012

SDK의 파일 1,628개를 musl 수정 저장소와 대조했습니다. 1,619개는 경로와 Git 파일 ID가 같고 2개는 내용이 다릅니다. 7개는 SDK에만 있습니다. COPYRIGHT는 일치합니다.

**후속 확인** · 비교용 1.2.5와 구분해 실제 링크한 libc의 소스와 SDK 변경 파일의 포함 여부를 확인하세요.

근거 파일 `browser/index.json` · 항목 지문 `f9bc4423732350eb0b3f7ed7e91d530298476f8fec0c6c427a1c04ade22655af`

### babel-packages · component-0106

두 파일이 재현 기록과 일치합니다. 빌드 입력 129개와 고지 원문 27개를 연결했습니다.

**후속 확인** · 번들의 독립 버전은 미확인입니다. 외부 참조 14개와 고지 적용 범위를 확인하세요.

근거 파일 `web/babel/babel-inputs.json` · 항목 지문 `828b12b4e497121b9a04735e1defeeb93dfde3c7531ce7b89b568ed520c86b4e`

### undici/lib/web/fetch · component-0220

네 의존성 ZIP의 undici 8.14.1에 포함된 fetch JavaScript 파일 11개가 모두 일치합니다. 고지문은 비교용 undici-fetch 1.0.0-rc.4의 원문과 같지만 index.js의 지문은 다릅니다.

**후속 확인** · 비교용 버전을 설치 버전으로 사용하지 마세요. 내장 코드의 변경 이력과 고지 적용 범위를 확인하세요.

근거 파일 `web/web/fetch.json` · 항목 지문 `a21d6c8d3fc631198b97e57584697f7f9c37805c71c6cf9a12e4442b40394b88`

## 대조한 원본의 SHA-256

각 폴더의 SHA256SUMS와 전체 파일을 확인한 뒤 원본 기록을 연결했습니다. 현장 설치 상태와 라이선스 적합성은 별도 검토가 필요합니다.

| 원본 | SHA-256 |
|---|---|
| R10.49.41 SHA256SUMS | `40ff5ccd79fcb3f286c61c982c4d548ea27c570747780765c418b8321246ce23` |
| R10.49.41 review.json | `4a117c86c6fab48f8b0fb7f266555c60db53743b2381a54e1fd2c0ee73e4612a` |
| R10.49.32 SHA256SUMS | `2fed9660006d6b55ec001e0a940590e4f6c9ffb8fd85db2b8d983f83dff83f4e` |
| R10.49.32 review.json | `3e36e1b1b249073bd53e2a0b05612e15a7fb30f572eda3282cfc8217c0eb3a53` |
| R10.49.32 browser/index.json | `d1e57d1a0bdde2211bd5088a294b6ee52f95e34eb06f339ff463f99ad506358f` |
| R10.49.32 browser/source-trees.json | `6c3de23a9b116fa781c93408b69d3ab0e5c6eb45062abf87cb33fce638b67c24` |
| R10.49.32 web/babel/babel-inputs.json | `79b9372d80252efca03a5869c200da9a162c831f9db41e6bff013ba72bbfcdfa` |
| R10.49.32 web/web/fetch.json | `101bbdd058c7ce373308e52d5cd5767fa7a571405d5793f2f92ac6ac6e369067` |
