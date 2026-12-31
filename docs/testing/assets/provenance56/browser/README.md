# R10.49.56 브라우저 실습 구성요소 6건

[배포 원본 대조 결과](report.json) · [입력 자료 12개와 지문](../../../../../scripts/portal_provenance/browser_packages/inputs.json) · [검증 프로그램](../../../../../scripts/portal_provenance/browser_packages.py)

**적용 범위는 기관 내부 평가판의 서버 전용 설치 ZIP 6개와 프로그램 갱신 ZIP 1개입니다.** 설치판과 갱신판에 포함된 두 서버 원본을 대조하고 표준판과 Google 연동판에서 실습 ZIP과 서버 wheel이 같은지 확인했습니다. 실습 HTML의 워커와 내장 리소스에서 추출한 파일 5개가 [Pyodide 0.27.7 공식 릴리스](https://github.com/pyodide/pyodide/releases/tag/0.27.7)와 npm의 파일에 일치합니다. 고지 6건은 실제 실습 HTML 또는 보충 고지가 있는 서버 wheel에서 읽어 검토 목록의 지문과 비교했습니다.

## 확인한 사실과 미확인 범위

| 항목 | 대조 결과 | 추가 확인 |
| --- | --- | --- |
| 0001 · BLAKE2 | 배포된 Python 표준 라이브러리의 설정이 같은 릴리스의 정적 라이브러리·교차 빌드 환경과 같습니다. 설정에 나온 객체 3개를 정적 라이브러리에서 확인했습니다. [CPython 3.12.7](https://www.python.org/downloads/release/python-3127/) 참조 파일 2개의 고지 머리말이 서버의 보충 고지에 포함됩니다. | 컴파일 시 어떤 구현을 선택했는지 빌드 기록으로 확인해야 합니다. |
| 0006 · HACL* | CPython의 공급본 갱신 스크립트가 지목한 리비전과 비교해 4개 파일 중 3개가 바이트 단위로 일치합니다. 설정에서 지목한 객체 3개가 정적 라이브러리에 있습니다. | 다른 파일 1건과 별도 라이브러리의 링크 기록이 필요합니다. |
| 0007 · KaRaMeL | 빌드 명세가 지정한 헤더 6개 중 2개는 공급본과 같고 3개는 다릅니다. 나머지 파일 1개는 CPython이 자체 생성하는 대상입니다. | 독립 원본 리비전과 최종 포함 목록을 확인해야 합니다. |
| 0008 · LLVM compiler-rt | [Emscripten SDK 릴리스 목록](https://raw.githubusercontent.com/emscripten-core/emsdk/3.1.58/emscripten-releases-tags.json)에서 의존성 명세를 찾아 실제 WASM의 Clang 리비전과 대조했습니다. WASM에 나온 14개 경로에 각각 대응하는 SDK 원본 지문을 기록했습니다. | Clang의 리비전만으로 compiler-rt의 개별 객체 버전을 확정할 수 없습니다. |
| 0010 · Stackframe | Pyodide의 실제 배포 파일과 일치하는 npm 원본에서 두 TypeScript 파일의 소스 맵 내용을 Git 원본과 대조했습니다. 그중 stackframe.ts는 이식 커밋 b46e4a57의 파일과 같습니다. | 독립 배포판의 버전 표기와 빌드 기록을 확인해야 합니다. |
| 0012 · musl | SDK가 사용한 소스 트리 1,628개 파일을 비교용 포크와 대조했습니다. 파일 1,619개와 COPYRIGHT 원문이 일치합니다. 변경 2개와 SDK 고유 7개는 보고서에 경로·지문을 기록했습니다. | 실제 링크한 libc에 어느 파일이 들어갔는지 확인해야 합니다. |

소스 대조에는 공개된 CPython 패치 10개와 SDK 패치 7개의 대상 경로를 포함했습니다. 경로의 일치는 컴파일·링크 이력을 대신할 수 없습니다. 독립된 버전 6건과 재배포 권한은 미확인 상태입니다. 이 자료로 원본 검토 상태나 발행 승인을 변경하지 않습니다.

## 재현

저장소 루트에서 Python 3.12로 실행합니다. 같은 판의 원본 서버 설치·갱신 ZIP 및 출처 검토 폴더를 `../output/`에 둡니다. 처음 실행할 때만 curl과 외부 접속이 필요합니다. 원문을 불러오는 입력 URL·크기·지문은 고정되어 있습니다. 원본을 실행하거나 개인 환경 설정을 가져오지 않습니다.

```bash
python3.12 -ISB scripts/portal_provenance/browser_packages.py --media ../output \
  --cache build/provenance56/browser \
  --output docs/testing/assets/provenance56/browser/report.json --fetch --check
```

이후에는 `--fetch`를 빼면 네트워크 없이 같은 검사를 실행합니다. 새 보고서가 필요하면 `--check`를 빼고 다른 빈 파일 경로를 지정합니다. 기존 보고서를 덮어쓰지 않습니다. 원본 자료가 들어 있는 환경에서 다음 시험을 실행합니다.

```bash
PYTHONPATH="$PWD:$PWD/src" python3.12 -B -m pytest -q tests/unit/test_provenance_browser.py
```

2026년 12월 27일 처음부터 다시 다운로드한 공개 원본과 기존 캐시 모두 같은 지문의 보고서를 재현했습니다. 단위 및 실물 대조 시험 17건을 통과했습니다. 시험 원본이 없는 작업 사본에서는 마지막 실물 대조가 생략됩니다.
