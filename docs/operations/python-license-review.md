# Python 수업용 IDE의 라이선스 검토 자료 만들기

## IDE 0.5.34 통합 대조

**2026년 12월 16일 · 검토용**. Mac 재빌드와 Ubuntu 학생용 설치본의 구성요소 2,443개를 설치 위치별로 조회할 수 있다. 검토 ZIP 전체를 같은 폴더에 풀고 `index.html`을 연다. 인터넷 연결은 필요 없다. 학생용 ZIP에는 검토 자료를 넣지 않는다.

1. 플랫폼을 선택한 뒤 **선언 확인**부터 확인한다. 각 플랫폼에서 13곳은 선언이 없거나 `NOASSERTION`, `UNLICENSED`다. **상위 선언과 다름** 2곳은 상위 고지의 적용 여부를 개별 판단한다.
2. **커밋 확인** 11곳은 원문 후보를 확보했다. 그중 `@vscode/l10n` 5곳과 Dev Tunnels 2곳은 npm 메타데이터에 `gitHead`가 없다. 나머지 4곳은 같은 버전의 뒤이은 커밋에서 고지를 찾았다. **파일 대조 상세**에서 버전·파일 차이와 근거를 확인한다.
3. **파일 차이** 2곳은 `@vscode/fs-copyfile`의 빌드 산출물이다. **하위 경로 확인** 1곳은 아래의 MSAL 사례다. 한 위치에 여러 표시가 있을 수 있다.
4. 배포 대상별 적용 조건과 최종 고지문을 검토한다. 자체 제품 4건의 표시와 확장에 포함한 의존성 검토도 필요하다. `license_review_complete`와 `deployment_ready`는 모두 `false`다.

| 확인 항목 | Mac arm64 | Ubuntu x64 |
| --- | ---: | ---: |
| SBOM 구성요소 | 1,221 | 1,222 |
| 설치본에서 직접 연결한 고지 | 1,067 | 1,067 |
| Git 매니페스트와 대조한 내장 구성요소 | 91 | 91 |
| 보완 근거가 있는 외부 패키지 위치 | 59 | 60 |
| 자체 식별자·프로필·확장 | 4 | 4 |
| 추가 범위에서 원본과 비교한 설치 파일 | 1,309 | 1,314 |
| 원본 일치 또는 지정된 변환 재현 | 1,307 | 1,302 |
| 별도 확인할 빌드 산출물 | 2 | 12 |

설치본 고지와 보완 자료를 합해 원문 파일 경로 461개를 연결했다. 구성요소 수와 별도로 플랫폼마다 상위 70개 위치에 속한 하위 매니페스트 459개와 직접 연결되지 않은 문서 10개를 조회할 수 있다. 하위 매니페스트 중 84개는 모듈 형식 표시, 375개는 진입점·타입 지정이다.

`@azure/msal-common@16.11.1`의 `browser/package.json`에 있는 예전 `module` 경로에는 파일이 없다. 두 설치본 내장 Node 26.13.0의 `import.meta.resolve`와 `createRequire().resolve`는 루트의 `exports`를 따라 각각 실제 파일 `dist-browser/index-browser.mjs`, `lib/index-browser.cjs`로 연결됐다. 이 시험은 경로와 파일 존재만 확인한다. 라이브러리 동작이나 별도 번들러의 해석은 검증 범위에 포함하지 않았다.

### 통합 검토 ZIP 만들기

기존 설치본, 재빌드한 Mac ZIP과 검토 JSON의 준비 조건은 아래 재생성 절을 따른다. 처음에만 `--fetch`를 추가해 고정된 npm 원본과 `scripts/ide/upstream-notices-0.5.34.json`에 지정된 파일을 내려받는다. 이후 새 출력 폴더를 지정해 오프라인에서 재생성한다.

```sh
base=build/python-class-demo
out="$base/ide-review-094/inspection"
python3.12 -IB scripts/ide/verify_npm_origins.py \
  --source .cache/code-oss-node26-validation --ide-dir "$base/0.5.34" \
  --mac-rebuild "$base/mac-proof-93" --cache "$base/ide-review-0534/archive" \
  --output "$out" --full-catalog
(cd "$out" && shasum -a 256 -c SHA256SUMS && shasum -a 256 Autograde-IDE-0.5.34-Review.zip)
```

같은 입력으로 두 번 생성한 ZIP의 SHA-256은 `7291554d30df5f373111fd4bab5f577669dfec0337ca38395a9490943a2767cd`였다. 검토 ZIP의 해시를 학생 IDE 설치 파일 검증에 사용하지 않는다.

## R9.2b 설치 파일과 원본 대조

아래는 통합 대조 전 측정 기록이다. 당시 후보가 없던 플랫폼별 15곳을 위에서 자체 4곳과 외부 11곳으로 나누어 추적했다. 아래 해시는 당시 생성한 검토 ZIP에만 해당한다.

[교수자 시연용 Mac 재빌드](../testing/python-release-rehearsal.md#r92b-학생-ide를-함께-시연할-때)와 [Ubuntu 24.04 학생용 키트](../testing/python-ubuntu-trial-r92.md)의 IDE 0.5.34를 대조했다. 아래 명령은 기존 Git 커밋과 설치본을 읽는다. 결과를 열 때는 검토 ZIP 전체를 풀고 `index.html`을 실행한다. 설치본과 검토 항목을 선택해 검색한다. **앞서 대조한 내장 구성요소의 상위 고지 보기**에서 기존 91개 원본도 확인할 수 있다.

| 2026년 12월 16일 확인 | Mac arm64 재빌드 | Linux x64 |
| --- | ---: | ---: |
| 직접 연결 고지 없음 | 154 | 155 |
| 내장 매니페스트 Git 대조 | 91 | 91 |
| 이번 추가 검토 | 63 | 64 |
| 추가 검토 중 고지 후보가 있는 위치 | 48 | 49 |
| 추가 검토 중 고지 후보가 없는 위치 | 15 | 15 |
| 추가 범위에서 대조한 설치 파일 | 1,067 | 1,072 |
| 원본과 바이트 일치 | 1,065 | 1,060 |
| 원본에 없는 빌드 산출물 | 2 | 12 |
| 같은 경로에서 내용이 달랐던 파일 | 0 | 0 |

**검토자가 확인할 항목**

- 고지 후보가 없는 15건에는 자체 식별자와 확장·프로필 4건이 포함된다. 나머지 11곳은 `@vscode/l10n` 5곳, `@microsoft/dev-tunnels-ssh`, `@microsoft/dev-tunnels-ssh-tcp`, `boolbase`, `format`, `load-yaml-file`, `tr46`이다. 배포 조건과 고지문을 버전별로 확인한다.
- **상위 선언과 다름**으로 찾은 `node-maintainer`와 `beep-boop`는 상위 패키지의 고지를 그대로 적용하지 않는다. 플랫폼별로 README의 고지 구간 9개를 찾았다. 상위·관련 패키지와 Code-OSS의 `cglicenses.json`에서 가져온 문구는 원문 후보로만 본다. `prependLicenseText`는 추가 문구다.
- **원본에 없는 파일**은 두 곳에 설치된 `@vscode/fs-copyfile`의 네이티브 빌드 산출물이다. Mac에서는 실행 모듈 두 개, Linux에서는 Makefile과 중간 파일 12개다. 설치 파일을 기준으로 비교하므로 원본에서 설치 시 제외한 파일은 세지 않는다. MSAL의 플랫폼별 복사본은 복사 스크립트와 해당 경로의 해시까지 맞을 때만 일치로 센다.
- 자체 제품 식별자와 변환된 매니페스트는 별도 근거로 남긴다. `report.json`의 `evidence`, `files`와 `builtin.json`을 확인한다. 실행 코드 전체를 검증한 것으로 해석하지 않는다. 직접 연결 건수와 승인 상태는 변경하지 않았다.

### 검토 자료 재생성

기존 `0.5.34` 폴더에는 원본 Linux TAR와 VSIX가 필요하다. `mac-proof-93`에는 재빌드한 Mac ZIP과 두 설치본의 `ide-notice-review.json`을 둔다. `check-classroom-ides.py`가 생성한 이 JSON의 SHA-256은 `b800171310d82ee9fa9751662b15b802561b648227f475d240769ed2cc601caa`다. 기존 Mac ZIP과 해당 검토 JSON을 함께 대조하려면 `--mac-rebuild`를 생략한다. 두 판본의 ZIP과 검토 JSON은 섞을 수 없다.

```sh
base=build/python-class-demo
python3.12 -IB scripts/ide/verify_npm_origins.py \
  --source .cache/code-oss-node26-validation --ide-dir "$base/0.5.34" \
  --mac-rebuild "$base/mac-proof-93" --cache "$base/ide-review-0534/archive" \
  --output "$base/ide-review-0534/recheck" --fetch
(cd "$base/ide-review-0534/recheck" && shasum -a 256 -c SHA256SUMS)
```

기본값은 오프라인이다. 최초 실행 시 `--fetch`로 npm 원본 40개와 커밋에 고정된 고지문 4개 중 캐시에 없는 파일만 받는다. 잠금 파일 19개에 기록된 패키지 무결성 값과 별도 SHA-256을 모두 확인한다. 원본의 설치 스크립트는 실행하지 않는다. 다음 실행에서는 `--fetch`를 빼고 새 출력 폴더를 지정한다. 같은 설치본으로 두 번 생성한 `Autograde-IDE-0.5.34-Review.zip`의 SHA-256은 `8ea4aa2626d34314791db16ae0a73d238c517bf3b8c526b7d5c2d1852820fe1f`였다.

## IDE 0.5.34 내장 확장의 출처 대조

Mac과 Linux 설치본을 보유한 검토자는 다음 명령으로 상위 프로젝트 고지를 확인할 수 있다. 검증 대상 Git 커밋은 `2d0b7506a36c1d6db9a466440131a8e01eab2289`이다. `--output`에는 존재하지 않는 새 폴더를 지정한다.

```sh
python3.12 -IB scripts/ide/verify_builtin_origins.py \
  --source .cache/code-oss-node26-validation --ide-dir build/python-class-demo/0.5.34 \
  --output build/python-class-demo/ide-origin-r91
```

결과의 `index.html`은 오프라인 검토용, `report.json`은 매니페스트와 대조 경로 확인용이다. 2026년 12월 16일에 Mac·Linux·Git에서 내장 확장 88개와 언어 서버 3개의 package.json이 바이트 단위로 일치했다. 상위 LICENSE.txt와 ThirdPartyNotices.txt는 줄바꿈을 통일해 일치 여부를 확인했다. 각 파일의 SHA-256은 `SHA256SUMS`에 있다.

패키지 자체 고지가 연결되지 않은 경로는 Mac 154곳, Linux 155곳이다. 이 중 공통 91곳에 대해 검토할 상위 고지 후보가 생겼다. 나머지 Mac 63곳, Linux 64곳은 이번 대조 범위 밖이다. 코드 전체의 동일성, 상위 고지의 적용 여부, 재배포 권한은 별도 검토한다.

## 배포본 구성 목록

교수자용 키트와 기관 설치판을 함께 검사할 때는 [Python 수업 배포본 검토](python-delivery-review.md)를 사용한다. 아래 IDE 검토 JSON과 실물 설치본에서 검증한 고지 파일을 검색 가능한 오프라인 자료로 묶는다.

기관 배포 담당자는 같은 패키지가 여러 곳에 설치된 경우에도 해당 경로의 선언과 고지 파일을 각각 확인해야 합니다. [검토 자료 생성 도구](../../scripts/ide/python-license-review.py)는 macOS arm64 ZIP과 Ubuntu x64 TAR를 읽고 **검토용 JSON 한 개**를 만듭니다. 배포 승인과 검토 완료 상태는 모두 `false`입니다. 기존 평가 기록과 설치 파일은 변경하지 않습니다.

## 새 수업용 설치본 두 개를 비교할 때

같은 버전의 확장을 사용하는 설치본에도 서로 다른 편집기 구성요소가 들어갈 수 있습니다. [이전 패키지에 동봉된 @vscode/copilot-api 0.5.2 약관 제1항](https://unpkg.com/@vscode/copilot-api@0.5.2/LICENSE)에는 Code-OSS 사용에 개발 목적 제한이 있습니다. 새 수업용 빌드는 이 모듈, GitHub Copilot SDK와 플랫폼 실행 파일, Anthropic SDK를 설치 대상에서 제외합니다. 이 변경만으로 전체 제품의 재배포 권한이 확인되지는 않습니다.

Mac, Windows, WSL, Linux 패키지 빌더는 [수업용 편집기 설정](../../ide/code-oss/classroom-runtime.mjs)을 복사한 파일에 적용합니다. 로컬 및 서버 에이전트 등록과 내장 SDK 자동 로드를 중단합니다. 편집기 초기 화면이 요구하는 `defaultChatAgent` 표시 설정은 남겨 둡니다. 외부 브라우저나 임의의 별도 프로그램을 통제하지 않습니다.

교수자 시연 전에 배포 담당자가 제공한 서로 독립된 세 파일의 검증값을 확인하고 아래 명령을 실행합니다. VSIX와 두 IDE에 내장된 확장, Python 파일, 고지문, 구성 목록, 에이전트 관련 경로를 대조합니다. 실행기의 개발 모드, 편집기 화면과 구문 강조 파일, 설치 정책도 확인합니다. 새 압축 파일에 이전 설치 시험 결과를 붙이지 않습니다.

```sh
bundle=build/python-class-demo/0.5.34
review="$(mktemp -d "$PWD/build/python-class-demo/notice-XXXXXX")"
python3.12 -I -B scripts/ide/check-classroom-ides.py \
  --mac "$bundle/Autograde IDE.app.zip" --mac-sha256 "${MAC_SHA256:?}" \
  --linux "$bundle/linux-0.5.34/Autograde-IDE-0.5.34-linux-x64.tar.gz" --linux-sha256 "${LINUX_SHA256:?}" \
  --vsix build/python-class-demo/0.5.34/autograde-vscode-0.5.34.vsix --vsix-sha256 "${VSIX_SHA256:?}" \
  --output "$review/ide-notice-review.json"
```

보고서는 새 경로에만 만듭니다. 두 운영체제의 화면 실행, 제출, 좌석 정리 시험은 별도로 수행합니다. 실제 운영 채널은 [기관별 검토와 승인 절차](ide-signed-releases.md#21-채널에-맞는-승인-문서-준비)를 사용합니다.

## 기존 시연본의 평가 기록을 대조할 때

[Python 시연본 평가 절차](../architecture/institution-product.md#python-0534-시연본의-평가-기록-만들기)에 사용한 원본 폴더, 해당 버전의 저장소, 프로젝트 의존성을 설치한 Python 3.12 환경이 필요합니다. 배포 담당자로부터 `Python-Class-Verification.json`의 SHA-256을 별도 경로로 받아 `RECEIPT_SHA256`에 저장합니다. 같은 폴더의 파일에서 직접 계산한 값으로는 발행자를 확인할 수 없습니다.

저장소 루트에서 실행합니다. 아래 `trial`은 원본 폴더에 맞게 바꾸세요. 결과 파일은 원본 폴더 밖에 새로 생성합니다.

```bash
trial=/srv/autograde-evaluation/python-0.5.34
review="$(pwd -P)/build/notice-review"
mkdir -p "$review"
python -I -B scripts/ide/python-license-review.py \
  --source "$trial" \
  --receipt-sha256 "${RECEIPT_SHA256:?별도 수신한 검증값을 설정하세요}" \
  --output "$review/ide-0.5.34.json"
```

성공 시 터미널에 결과 파일의 SHA-256과 플랫폼별 우선 확인 건수가 표시됩니다. 같은 입력과 같은 버전의 도구로 다른 파일명에 다시 생성하면 결과 파일의 해시가 같습니다. 이미 존재하는 경로, 상위 경로 참조(`..`), 심볼릭 링크, 원본 폴더 안으로의 출력을 거부합니다. 경로에 링크가 있다면 `pwd -P`로 확인한 실제 디렉터리를 사용하세요. 출력 파일을 원자적으로 생성할 수 있는 하드 링크 지원 파일시스템이 필요합니다.

## 결과 확인

- 도구는 기존 평가 도구의 읽기 전용 검사를 먼저 실행합니다. 영수증·설치 파일·VSIX·고지 파일의 검증값, IDE와 내장 확장 버전, 묶음 구성과 시험 기록을 확인합니다. 실행 파일을 시작하거나 압축을 디스크에 풀지 않습니다.
- 각 IDE에서 이름과 버전이 있는 `package.json`의 실제 내용과 소프트웨어 구성 목록(SBOM)의 설치 경로·이름·버전·SHA-256·라이선스 선언을 대조합니다. 설치본과 기록이 서로 다르면 결과를 발행하지 않습니다.
- `platforms` 안에서 `macos-native`와 `linux-native`를 각각 확인합니다. `priority`의 `NOASSERTION`과 `UNLICENSED` 목록에 있는 참조 ID를 `components`의 `ref`와 연결합니다. 이름과 버전이 같아도 설치 경로가 다르면 별개의 항목입니다.
- 각 항목의 `notice_paths`는 해당 패키지의 선언 파일과 같은 폴더에 있는 고지 파일 후보입니다. Python·Node.js·Electron·Code-OSS는 배포 규격에서 정한 파일을 연결합니다. 경로별 해시는 `notice_sha256`에서 찾을 수 있습니다. 빈 목록과 `unmatched_notice_paths`에 있는 파일은 출처를 추가로 확인합니다.
- `manifest_files_without_name_or_version`은 이름 또는 버전이 빠진 선언 파일입니다. 일부는 모듈의 하위 경로를 지정합니다. 별도 패키지 여부는 원본을 보고 판단합니다.

### 선언과 확인 근거를 구별하기

`manual_review`에는 다음 조사 목록이 있습니다. 한 항목이 여러 목록에 나올 수 있습니다. 각 목록의 참조 ID로 `components[].ref`를 찾아 해당 설치 경로의 원문과 해시를 확인하세요.

| 필드 | 확인할 사항 |
| --- | --- |
| `missing_declarations` | SBOM에 라이선스 선언이 하나도 없는 구성요소입니다. `NOASSERTION`이 명시된 행은 기존 `priority`에서 확인합니다. |
| `legacy_license_types` | 패키지의 구형 복수형 필드 `licenses[].type`을 발견한 설치 경로입니다. 실제 값은 구성요소의 `legacy_license_types`에서 봅니다. 원래 `declarations`와 병기하며 대체하지 않습니다. |
| `nonstandard_or_deferred` | 파일 참조, 설명 문구, 복합식과 일부 비표준 표기입니다. 복합식은 각 조건과 선택 관계를 확인합니다. |
| `declaration_values` | SBOM의 전체 선언 문자열을 중복 없이 모았습니다. 분류 기준이 놓칠 수 있는 단일 표기도 검토하세요. 이 분류는 SPDX 유효성 검사나 허용 목록 판정에 사용하지 않습니다. |
| `without_notice_paths` | 같은 폴더 또는 지정된 런타임 경로에 연결한 고지 후보가 없는 항목입니다. 상위 프로젝트 고지, 소스 머리말, README 등을 추가로 대조하세요. |

패키지 선언이 `SEE LICENSE`, `SEE LICENSE IN NOTICE.txt`, `../LICENSE` 등인 경우 `referenced_notice_paths`는 설치본 안에서 경로가 일치하는 고지 후보만 보여 줍니다. 외부 URL이나 검토 PC의 파일을 열지 않습니다. 경로가 같아도 해당 고지가 그 패키지에 적용되는지는 직접 판단해야 합니다.

플랫폼별 `supplemental_notice_sha256`은 기존 SBOM에 없던 `PRODUCT_EXTENSION_LICENSE.md` 등 밑줄로 구분된 추가 고지 후보의 경로와 해시입니다. 설치본에서 별도로 읽어 계산하며 원래 `notice_sha256`과 고지 개수는 유지합니다. 검토서에 본문이나 구형 필드의 URL을 복사하지 않습니다.

아래 명령으로 우선 확인 대상과 선언 누락·파일 참조·복합식 등을 함께 살펴봅니다.

```bash
python -I - "$review/ide-0.5.34.json" <<'PY'
import json, sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
for target, info in report["platforms"].items():
    rows = {row["ref"]: row for row in info["components"]}
    groups = info["manual_review"]
    refs = set(groups["missing_declarations"] + groups["nonstandard_or_deferred"])
    refs.update(*info["priority"].values())
    extra = info["supplemental_notice_sha256"]
    hashes = {**info["notice_sha256"], **extra}
    for ref in sorted(refs):
        item = rows[ref]
        print(target, item["name"], item["version"], ref)
        print("   SBOM", item["declarations"], "licenses[].type", item.get("legacy_license_types", []))
        for name in sorted(set(item["notice_paths"] + item.get("referenced_notice_paths", []))):
            print("   ", name, hashes[name])
    for name, digest in extra.items():
        print(target, "추가 고지 후보", name, digest)
PY
```

## 0.5.34 수업용 편집기 대조

교수자·Mac·Ubuntu [설치 시험](../testing/python-release-rehearsal.md)의 검증 기록 `07b27c15865c7e44c7c4360221fd188518e8edddc2a50f27bd7e85751c83b511`을 사용한 상세 검토 파일의 SHA-256은 `16190d935f5a477b584d0b8ceb8c6b985f10c234eaa57c554e52abbc0cf666f8`이다. 아래의 압축본 대조 보고서와 구분해 보관한다.

2026년 12월 15일, 공개 연습 예제 비교를 포함한 최종 ZIP·TAR와 VSIX를 두 차례 대조했다. 보고서의 SHA-256은 두 번 모두 `188ac2a58fa7ac3304a1ad6de7b29365c34aa46fc3d9aa9ba912d09db9329962`였다. Mac의 구성요소 1,221건과 고지 파일 1,231개, Ubuntu의 구성요소 1,222건과 고지 파일 1,232개를 확인했다. 플랫폼별로 `NOASSERTION` 8건과 `UNLICENSED` 3건의 검토가 남아 있다. 보고서의 검토 완료 및 배포 승인 값은 모두 false다.

## 0.5.33 수업용 편집기 대조

2026년 12월 15일 Mac arm64 ZIP과 Ubuntu x64 TAR 검사를 두 번 실행했다. 두 보고서의 SHA-256은 `4fcdd0e388f9746cc54ba51e1a70503f5a89588ef27151e805cd7e07f57ba635`로 같았다. Mac은 구성요소 1,221건과 고지 파일 1,231개, Ubuntu는 구성요소 1,222건과 고지 파일 1,232개를 확인했다. 양쪽 모두 `NOASSERTION` 8건과 `UNLICENSED` 3건이 남아 있다. 검토 완료 및 배포 승인 값은 모두 false다.

## 0.5.32 시연본 확인 예시

아래는 영수증 SHA-256이 `1bb94cea9c0b5db09f117db1c13d2f629a337dd98b1becf6dcbe57ec6eb491e9`인 시연본의 기록입니다. 빌드가 달라지면 새로 검사하세요.

| 설치본 | 구성요소 | SBOM 고지 파일 | NOASSERTION | UNLICENSED | 선언 누락 | 직접 연결된 고지 없음 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| macOS arm64 | 1,233 | 1,242 | 8 | 3 | 2 | 158 |
| Ubuntu x64 | 1,234 | 1,243 | 8 | 3 | 2 | 159 |

두 플랫폼 모두 구형 선언 29건과 복합식·참조 등 10건을 발견했습니다. 다음은 원문을 확인하는 경로입니다. Mac에서는 `editor/app` 앞에 `Contents/Resources/`를 붙입니다.

- `NOASSERTION` 8건 중 `format`, `buildcheck`, `cpu-features`, `ssh2`는 구형 필드에 `MIT`가 있습니다. `format`은 패키지의 `Readme.md`도 대조하세요. `khroma` 두 건은 각 확장 경로의 `license` 파일을 따로 확인합니다.
- 나머지 2건은 `editor/app/extensions/microsoft-authentication/packageMocks/keytar/index.js`의 소스 머리말과 `editor/app/node_modules/github-from-package/example`의 예제 파일 및 상위 프로젝트 고지를 확인합니다. 패키지 이름만으로 원 프로젝트의 선언을 적용하지 않습니다.
- 선언이 빈 두 항목은 `autograde-ide`와 `code-oss`입니다. Code-OSS에는 `editor/app/LICENSE.txt`와 `editor/app/ThirdPartyNotices.txt`가 있습니다. 자체 제품 및 확장의 권리 확인은 별도로 기록합니다.
- `editor/app/node_modules/@vscode/copilot-api`의 선언은 `SEE LICENSE`이고 하위 `scripts`는 `../LICENSE`입니다. 두 경로 모두 같은 `LICENSE`를 가리킵니다. 제1조의 Code-OSS 사용 범위와 같은 폴더에 별도 수록된 `COPILOT_CHAT_EXTENSION_LICENSE.md`도 검토하세요. 추가 고지 후보는 플랫폼별 1건입니다.

우선 확인 대상 외의 패키지, 네이티브 파일과 종속 항목도 검토합니다. 확인한 출처, 재배포 근거와 조건, 담당자, 검토일, 조치 결과는 검토용 JSON의 해시와 연계해 별도 기록으로 보관하세요. 검토 자료 생성 후에도 `license_review_complete`와 `deployment_ready`는 모두 `false`입니다.
