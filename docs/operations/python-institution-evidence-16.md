# R10.49.16 기관 검토 자료 2판

배포 파일명은 `Autograde-Python-R10.49.16-review-v2.zip`입니다. 수업 서버와 교수자·학생 ZIP을 교체할 필요가 없습니다. 배포물의 구성과 추가 원문을 나란히 확인하고 검토 작업을 이어가기 위한 자료입니다.

## 파일을 받은 기관

1. 발행 담당자에게 별도로 받은 SHA-256을 대조한 뒤 새 폴더에 모두 풀고 Chrome에서 **START.html**을 엽니다. 수업 서버와 인터넷은 필요 없습니다.
2. **배포 파일 확인**에서 배포하려는 파일을 고릅니다. 자전거 과제의 학생용 ZIP을 확인하거나 교수자 전용 시연 ZIP에서 학생용만 추출할 수 있습니다. [교수자 시연 절차](python-feedback-delivery.md)를 참고하세요.
3. **근거와 남은 작업**에서 설치 환경과 업무를 고릅니다. 이전의 36행 중 1행은 버전 확인을 마쳤고 35행은 점검이 필요합니다. 각 구성요소의 상세 화면에서 원문과 추가 근거를 엽니다. 검색 조건은 현재 탭에서만 유지됩니다.
4. **구성 명세로 돌아가기 → 점검 필요**에서 담당자가 읽은 항목에 표시합니다. 닫기 전에 **기록 저장**으로 내려받은 JSON은 동일한 2판에서 다시 열 수 있습니다. 1판의 기록은 [1판](python-institution-review-16.md)에서 열어 주세요.
5. **전체 점검 목록 저장**은 남은 35행입니다. 추가 대조 화면의 **전체 검토 내역 CSV**는 버전을 확인한 항목까지 담은 36행입니다. 표준판 또는 Google 선택판의 Mac·Ubuntu별 CSV는 공통 브라우저 실습과 채점기를 포함해 각각 31행입니다. 환경 간 같은 파일을 중복 합산하지 않습니다.

| 확인 대상 | SHA-256 |
| --- | --- |
| 기관 검토 2판 ZIP | `0a0358a447b999d13c18084794d662360bda09e602022aafb10f29ab341af828` |
| 2판 SHA256SUMS | `d17f992bce81000edc1dbbbfafbd0d201bdce4865f019af06291a9db1a1d2537` |
| 입력으로 사용한 1판 SHA256SUMS | `5e6c1a59284152586ff763ca9a40f314af80dc81665310c1166b76b699b47faf` |

## 배포 결정 전 필요한 근거

| 업무 | 남은 행 | 검토할 내용 |
| --- | ---: | --- |
| 원문·계약 확인 | 6 | 자체 서버 계약 1건과 client-only 두 곳, server-only, @next/font, unistore의 원문 또는 해당 버전에 적용되는 근거 |
| 제작 이력 확인 | 8 | 브라우저 내장 6건, Babel 번들, undici 내부 fetch의 독립 버전과 제작 근거 |
| 네이티브 구성 확인 | 8 | Mac·Ubuntu별 SWC, libvips, cffi, cryptography의 실제 제공 범위와 소스 및 고지 |
| 보충 원문 검토 | 13 | 배포물 밖에서 확인한 고지의 적용 범위와 저작권 표시 |

- Milo는 [undici가 참조한 소스](https://raw.githubusercontent.com/nodejs/undici/ff9cc5e8556f488c045c884b4de367c5faed8522/deps/milo/parser/Cargo.toml)와 [공개 패키지 0.9.0](https://registry.npmjs.org/@perseveranza-pets%2fmilo-cjs/0.9.0)을 대조했습니다. 두 JavaScript 파일과 WASM 두 개, 고지문이 일치합니다. fetch는 고지문만 일치해 별도 버전을 기입하지 않았습니다.
- string-hash는 저작자 선언과 [명시된 CC0 1.0 참조문](https://creativecommons.org/publicdomain/zero/1.0/legalcode.txt)을 연결했습니다. 배포 범위 검토는 유지합니다. unistore는 [삭제된 과거 LICENSE](https://github.com/developit/unistore/commit/b32e6bb117afa3bd2869ac0b39459a73ddea4978)와 현재 버전의 자료를 구분합니다.
- **SWC 패키지 대조**는 실제 파일에서 읽은 경로와 [Next.js 잠금 파일](https://github.com/vercel/next.js/blob/54b876b6b161b0ecda19562eb264bec637e60d6d/Cargo.lock)에 함께 있는 Rust 패키지 265개를 확인합니다. 패키지에서 고지 자료를 찾은 195개, 저장소 참고 문서만 있는 20개, 추가 원문이 필요한 50개로 나뉩니다. 이 숫자는 상위 SWC 두 행의 하위 근거입니다. 바이너리 경로만으로 전체 의존 관계를 확인할 수 없습니다.
- Python 공급자 기록 41건 중 33건은 필수, 7건은 제외, 1건은 미표기입니다. 상위 wheel 안의 고지와 보충 원문을 분리했습니다. OpenSSL 소스 해시는 공급자 자료와 대조한 것으로 실제 바이너리를 동일하게 빌드했다는 뜻은 아닙니다.

## 개발팀 재현 및 검사

Python 3.12, jsonschema, Playwright와 Chrome이 있는 개발 환경에서 저장소 최상위 경로를 기준으로 실행합니다. `schemas`에는 저장소의 `scripts/check_mac_trial_sbom.py`가 검사하는 CycloneDX 1.6 원본 스키마 세 개가 있어야 합니다. 1판, 두 판의 OS별 의존성 ZIP 4개, 2판의 `evidence` 폴더가 입력입니다. 기존 폴더는 수정하지 않습니다.

```bash
set -eu
umask 077
out="$(cd ../output && pwd -P)"
initial="$out/Autograde-Python-R10.49.16-components"
current="$out/Autograde-Python-R10.49.16-review-v2"
offline="$out/python-offline-1049-3"
kit="$out/Autograde-Python-Classroom-R10.49.16"
schemas="$PWD/build/python-professor-check/notice-review/CycloneDX-1.6"
work="$(mktemp -d "$PWD/build/lineage.XXXXXXXX")"
manifest=d17f992bce81000edc1dbbbfafbd0d201bdce4865f019af06291a9db1a1d2537
for target in "$current" "$current.zip"
do
  python3.12 -ISB scripts/build_institution_lineage.py --review "$initial" \
    --offline "$offline" --sources "$current/evidence" --check "$target"
done
python3.12 -B tests/isolated/check_institution_inventory.py "$current" "$schemas"
python3.12 -B tests/isolated/check_institution_evidence.py --root "$current" \
  --sha256sums "$manifest" --screenshots "$work/links"
python3.12 -B tests/isolated/check_feedback_review.py --root "$current" --screenshots "$work/catalog"
python3.12 -B tests/isolated/check_feedback_audience.py --root "$current" --handoff "$kit" \
  --release R10.49.16 --screenshots "$work/files"
```

재생성할 때는 `--check "$target"`을 `--output "$work/verified.zip"`으로 바꾸어 한 번만 실행합니다. 공개 소스의 해시나 원문이 변경되면 별도 검토하고 새 판을 만드세요. 네트워크를 사용한 자료 수집은 기본 재검사와 분리되어 있습니다. 선택 사항인 `scripts/institution_node_lineage.py --collect-inputs`는 공개 소스와 두 npm 원본을 다시 대조합니다. 고정된 출처가 변경되거나 확인할 수 없는 경우 기존 기록을 덮어쓰지 마세요.

이 점검은 기술 근거를 정리합니다. 실제 기관 계약, 고지 적용, 서명·공증, 저작권과 재배포 승인, 교수자의 독립적인 시연, 실제 실습실과 Google 권한의 검증은 [출시 준비 현황](commercial-readiness.md)에서 별도로 관리합니다.
