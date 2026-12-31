# 설치 패키지 대조 검증

**2026년 12월 30일 · Python 기관 설치판 `3405e7cc80d5` · 공급사 검증용**

[전산 담당자 실행 절차](../operations/installed-pack.md) · [설치 전 구성 명세](history-supply.md) · [출하 판단](../operations/commercial-readiness.md)

[최종 ZIP](assets/grade194/package.json)은 `Autograde-Installed-Pack-3405e7cc80d5.zip`이며 크기는 165,568바이트입니다. SHA-256은 `4db9be270fa870e0a550c52b9e36e7137b388c06983deed8bbd65ae0e4832431`입니다. 원본 설치 ZIP, 갱신 파일과 기관 전달 폴더를 변경하지 않았습니다.

## 실제로 확인한 범위

| 항목 | 표준판 | Google 연동판 |
| --- | ---: | ---: |
| Python 외부 의존성 | 12 | 20 |
| Autograde 서버 | 1 | 1 |
| 웹 패키지 | 66 | 66 |
| 설치 도구 pip | 1 | 1 |
| **설치 명세 항목 합계** | **80** | **88** |
| 허용된 미설치 항목 | 32 | 32 |
| 고지 전문을 패키지에서 직접 확인하지 못한 항목 | 5 | 5 |

- [Apple Silicon 시험](assets/grade194/mac.json)에서 두 공식 ZIP의 소스와 서버 wheel을 대조하고 오프라인 의존성으로 각각 Python 환경을 설치했습니다. 공통 웹 입력은 한 번만 `npm ci`, semver 교체, Next.js 빌드를 거쳐 두 판에서 검증했습니다. 설치 상태와 설정 파일만 시험용으로 만들었습니다. 서버 기동·DB·실제 Google 인증은 수행하지 않았습니다.
- 설치판별 대조 전후에 파일 상태가 유지됐습니다. `client-only`의 이름·버전·목록은 그대로 두고 코드만 변경했을 때 해당 항목의 차이를 발견하고 명세 출력을 중단했습니다. 원본을 복구하면 다시 통과했습니다. 두 실제 출력 명세 모두 보관한 CycloneDX 1.6 JSON 스키마로 검사하고 실제 이름·버전·수량과 대조했습니다.
- [브라우저 시험](assets/grade194/browser.json)은 [실행 결과](assets/grade194/sample.json)와 여섯 가지 기종별 모의 결과를 사용했습니다. Chrome 10개 너비, 두 테마에 걸친 160개 화면에서 필터·검색·키보드·페이지 이동·인쇄를 확인했습니다. 잘못된 기록 26건, 파일 오류 4건과 지연 읽기 2건을 처리했습니다. 외부 요청은 0건이고 브라우저 저장소는 비어 있었습니다.
- [Ubuntu 24.04 컨테이너](assets/grade194/linux.json)에서는 AMD64 도움말과 두 판의 기종 선택, 잘못된 경로·설치 상태 5건의 기본 점검 및 명세 발급 거부를 확인했습니다. ARM64 최소 이미지에서는 Python 표준 라이브러리가 빠져 한국어 안내와 종료 코드 2를 확인했습니다. 호스트 폴더와 네트워크를 연결하지 않았고 두 컨테이너를 제거했습니다. 이 시험은 설치 전체를 확인하지 않았습니다. [후속 Ubuntu 시험](ubuntu-inventory.md)에서 ARM64의 설치 직후와 수업 종료 후를 대조했습니다. [AMD64 설치 중단](history-x86.md)은 별도 문제로 남아 있습니다.
- [자동 시험 250건](assets/grade194/tests.json)에서 누락·다른 기종·목록 외 항목, 파일과 Python RECORD 동시 변경, 경로·파일 연결, 점검 중 설치 교체, 출력 폴더 보존도 확인했습니다. 생략은 0건입니다.

## 대조 기준

[여섯 가지 의존성 묶음](../operations/portal-disclosure.md#재현과-보관)의 원본과 [현재 판 입력](history-supply.md)을 사용합니다. 표준판과 Google 연동판의 Mac ARM64, Ubuntu ARM64와 AMD64를 각각 처리합니다. [생성 코드](../../scripts/installed_pack/sources.py)는 98종의 고유 원본 압축 파일에서 설치 대상 파일의 내용과 상대 경로로 [기준 지문](../../scripts/installed_pack/baseline.json)을 만듭니다. 이 수와 웹 잠금 목록 경로 98개는 집계 기준이 다릅니다.

1. 배포판 지문, 소스, 앱 패키지, Next.js 빌드·정적 파일, 내장 semver 교체를 현장 점검과 같은 방식으로 먼저 대조합니다. 설치 계정의 공유 잠금을 획득하고 설치 전환 중이면 멈춥니다. 검증된 원본만 기준으로 읽습니다.
2. Python은 CPython 3.12 가상환경의 배포 메타데이터와 RECORD, 배포용 wheel의 원본 내용을 비교합니다. pip는 설치 도구로 기록하며 별도의 공급사 원본 지문을 부여하지 않습니다. 자동 생성된 바이트코드와 설치 관리 파일, 가상환경 실행 파일 및 사이트 패키지 폴더 밖의 스크립트는 원본 내용 대조에서 제외합니다.
3. 웹은 잠금 경로별로 이름·버전·파일 모음을 검사합니다. 다른 기종 항목 30개와 선택 가능한 `@emnapi/runtime`, `@img/sharp-wasm32`가 없어도 통과합니다. 해당 기종의 네이티브 의존성은 확인합니다. 실제 설치된 대체 패키지도 검사합니다. npm 실행 링크와 캐시는 제외하며 중첩 패키지는 각각의 잠금 경로로 비교합니다. Next.js 내부 semver 파일 3개는 설치판의 7.8.6 교체본으로 대조합니다.
4. 두 번째로 관찰한 결과와 설치 상태가 같을 때만 결과를 내보냅니다. 보고서의 기준 버전과 설치판·기종·고지 분류는 [화면용 목록](../../scripts/installed_pack/catalogue.json)과 대조합니다. 메타데이터 지문은 설치 프로그램 전체의 지문으로 사용하지 않습니다.

명세는 관찰한 Python·웹 구성에 한정한 부분 목록입니다. 모든 내장 종속성, 호스트, 채점 컨테이너와 IDE를 포함하지 않습니다. 직접 고지 미확인 5종의 범위와 관련 서명·배포 조건은 공급사에서 추가 확인해야 합니다.

## 저장 기록과 도구 대조

저장소 루트에서 진행합니다. 이미 검증한 패키지를 다시 설치하지 않습니다. 출력은 [이 기록](assets/grade194/verification.json)과 비교하세요. 아래 첫 검사는 `recomputed`가 `false`입니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade194"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_installed_pack_records.py --media "$media"
```

원본 의존성 묶음이나 비교 방식을 변경했다면 여섯 원본을 다시 대조합니다. 기종별 원본, 설치 ZIP과 별도 기록이 필요합니다. 다음 명령은 [구성 명세](history-supply.md)의 범위와 파일 일치도 확인합니다.

```bash
python3.12 -ISB tests/isolated/check_installed_pack_records.py --media ../output --recompute
```

## 도구를 변경했을 때

공급사 작업 환경에서 새 도구를 만들 때만 `--check`를 빼고 이름이 같은 기존 ZIP이 없는 출력 위치를 지정하세요. 이미 만든 ZIP을 덮어쓰지 않습니다. 화면만 바뀐 경우에는 브라우저 시험까지 실행합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Installed-Pack-3405e7cc80d5"
qa="$PWD/.cache/asgi-acceptance/bin/python"
python3.12 -ISB scripts/build_installed_pack.py --media "$media" --output "$kit" --check
"$qa" -IB tests/isolated/check_installed_pack_browser.py --page "$kit/START.html" \
  --sample "$PWD/docs/testing/assets/grade194/sample.json"
```

실행 도구를 변경했다면 같은 셸에서 오프라인 의존성·Node·Nginx·스키마 검증 환경이 준비된 Apple Silicon Mac으로 다시 확인합니다. Ubuntu 시험은 준비된 두 로컬 이미지가 있어야 합니다.

```bash
set -eu
work="$(mktemp -d)"
work="$(cd "$work" && pwd -P)"
"$qa" -IB tests/isolated/check_installed_pack_mac.py \
  --media "$media" --folder "$kit" --sample "$work/sample.json"
"$qa" -IB tests/isolated/check_installed_pack_browser.py \
  --page "$kit/START.html" --sample "$work/sample.json"
python3.12 -ISB tests/isolated/check_installed_pack_linux.py --media "$media" --folder "$kit"
```

시험용 패키지 사본은 임시 폴더에서 검증 후 정리됩니다. `$work/sample.json`은 검토용으로 남습니다. 이번 시험에서 최초 브라우저 원본과 실행 도구의 최종 대조 중 안내 화면 변경이 감지돼 중단됐습니다. 두 파일을 확정하고 전체 시험을 다시 실행했습니다. [교체한 시험용 압축 파일과 임시 파일](assets/grade194/intermediate.json) 5개의 논리 크기는 286,384바이트입니다. [추가 정리 대상 Python 캐시](assets/grade194/bytecode.json)는 0개입니다.
