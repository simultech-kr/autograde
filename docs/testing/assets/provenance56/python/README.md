# R10.49.56 Python 배포 파일 검토

[일곱 항목 대조 결과](report.json) · [Apple Silicon 시험 장비의 libffi 표시](mac-sample.json)

표준판과 Google 연동판의 Mac ARM64, Ubuntu AMD64·ARM64를 대상으로 서버 전용 ZIP 6개와 채점기 포함 ZIP 6개를 확인했다. 이 자료는 담당자가 원문과 실제 전달물을 대조하기 위한 내부 검토 근거다. 공급자 회신, 고지 분류 확정이나 재배포 허가를 대신하지 않는다.

## 결과 읽기

| 검토 ID | 추가로 확인한 내용 | 남은 확인 |
| --- | --- | --- |
| component-0235 | Mac의 cffi 공유 모듈에서 libffi 참조 18개의 대상이 모두 시스템 `/usr/lib/libffi.dylib`였다. 연결 시 기록된 dylib 버전은 40.0, 호환 버전은 1.0이다. 시험 Mac의 시스템 라이브러리도 이 값과 일치했다. | 실제 설치 Mac마다 아래 점검을 별도 수행한다. dylib 버전으로 libffi의 상류 프로젝트 버전을 확정할 수 없다. |
| component-0236, file-68e… | Ubuntu의 cffi 공유 모듈 2종 모두 빌드 설정의 별칭을 포함해 libffi API 6개의 정의를 확인했다. ELF 원본 이름 표시는 참조 소스와 AMD64 6개, ARM64 5개가 일치했다. | [공개 빌드 정의](https://github.com/python-cffi/cffi/blob/fd33e7700f0ebafe6f30bd5053f13327221b77a2/.github/workflows/ci.yaml)가 지정한 3.4.6은 대조용이다. 실제 공급자가 사용한 버전, 패치, 추가 구성은 빌드 기록이 필요하다. |
| component-0239, component-0240, file-87e… | cryptography 공유 모듈 세 종류에서 OpenSSL 버전 API 세 개의 내부 정의를 확인했다. 직접 의존성에 libssl·libcrypto가 없고 공급자 명세는 `no-shared`다. Rust 명세와 Cargo.lock 40개 항목을 대조했다. | 공급자가 필수로 표시한 패키지 중 Mac 19개, Ubuntu 각 18개의 이름을 정의된 심벌에서 확인했다. 형식 참조와 최적화의 영향을 받으므로 이름의 유무로 소스 포함·제외를 확정하지 않는다. |
| component-0252 | [pyasn1-modules 0.4.2](https://pypi.org/project/pyasn1-modules/0.4.2/)의 소스와 wheel의 고지 원문이 동일했다. [SPDX BSD-2-Clause](https://spdx.org/licenses/BSD-2-Clause.html) 표준 본문과 비교할 때 저작권 머리말과 목록 표기를 분리하고 공백을 통일했다. 두 조건과 면책 문구가 일치했다. | 원문의 권리자 표시와 최종 고지 제공 위치를 배포 담당자가 검토한다. |

각 wheel의 RECORD와 소스 배포본을 별도로 비교했다. 모듈·메타데이터·고지 원문 기준으로 cffi 26개, cryptography 115개, pyasn1-modules 134개 파일이 각각 일치했다. 이 수량에 네이티브 바이너리의 소스 일치 여부는 포함되지 않는다.

## 고지 원문 위치

서버 전용 ZIP은 `NOTICES.txt`, 통합판은 `server/NOTICES.txt`를 연다. 각 설치판의 Compact ZIP 내부에도 같은 고지가 있다. 예를 들어 Google 연동판의 pyasn1-modules 고지 원문은 Mac·Ubuntu AMD64의 1736행과 Ubuntu ARM64의 1711행에서 시작한다.

`report.json`의 `cases[].evidence.delivery_notices`에서 설치판별 파일명, SHA-256과 첫 줄 번호를 확인할 수 있다. 첫 줄은 1부터 센다. 바로 앞줄의 `notices/<지문>.txt`를 `license_files`의 지문과 대조한다. 이 자료는 납품 이후의 고지 제공이나 설치처의 자체 변형까지 확인하지 않는다.

## 재현 절차

저장소 루트, Python 3.12, macOS 또는 Ubuntu를 기준으로 한다. `../output` 아래에 같은 판의 Sources 원본 목록, 서버 전용판 6개와 통합판 6개가 필요하다. 기존 파일을 덮어쓰지 않도록 새 임시 폴더를 준비한다.

```bash
set -eu
umask 077
tool=scripts/portal_provenance/python_packages.py
evidence=docs/testing/assets/provenance56/python
media="$(cd ../output && pwd -P)"
run="$(mktemp -d)"
run="$(cd "$run" && pwd -P)"
python3.12 -ISB "$tool" --inputs
python3.12 -ISB "$tool" --fetch "$run/sources" > "$run/downloads.json"
python3.12 -ISB "$tool" --media "$media" --cache "$run/sources" > "$run/report.json"
cmp "$evidence/report.json" "$run/report.json"
```

`--fetch`에서만 외부 통신을 사용한다. 사전에 지정한 PyPI 배포 원본, SPDX 기준 문서, cffi 빌드 정의와 libffi 참조 소스를 받아 SHA-256을 확인한다. 망 분리 환경에서는 여섯 파일을 다른 장비에서 받은 뒤 `--cache`에 해당 경로를 넣는다. 소스 빌드나 배포 wheel 실행은 하지 않는다.

Mac에서 개발자 명령줄 도구를 사용할 수 있다면 다음 명령으로 현재 장비만 별도 확인한다. 결과에 사용자 이름이나 장비 식별자를 저장하지 않는다.

```bash
python3.12 -ISB "$tool" --probe-mac
```

pytest가 설치된 시험 환경에서 아래 명령으로 공개 자료와 실물 ZIP 대조를 포함한 회귀 시험을 다시 실행한다. 배포 자료 경로가 없으면 실물 대조 시험은 생략되므로 완료 건수와 생략 건수를 함께 확인한다.

```bash
PYTHONPATH="$PWD:$PWD/src" AUTOGRADE_SOURCE_TEST_KITS="$media" \
  AUTOGRADE_PROVENANCE_PYTHON="$run/sources" \
  python3.12 -B -m pytest -q tests/unit/test_provenance_python.py
```

2026년 12월 27일 Apple Silicon Mac에서 새로 받은 근거 6개로 재생성한 보고서가 기존 보고서와 바이트 단위로 일치했고 회귀 시험 23개를 통과했다.
