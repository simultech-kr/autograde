# Mac R10.41·Ubuntu R10.35 서버 설치본 대조와 웹 패키지 검토

[교수자 시연](python-faculty-portal.md) · [수신자별 파일 선택](python-portal-delivery.md) · [기관 인수 점검](commercial-readiness.md)

교수자 시연과 학생 실습에는 이 파일이 필요하지 않다. 전산 담당자는 **기관용 설치 ZIP 하나**와 **검토 ZIP 하나**를 받는다. 검토 ZIP은 세 종류의 서버에 공통으로 사용한다. 기존 전달 폴더와 설치 ZIP에 파일을 추가하지 않는다.

**Mac R10.41을 설치할 때**는 `Autograde-Portal-R10.41-Review.zip`을 사용한다. 이 검토본은 Ubuntu 24.04용 R10.35 두 종류도 대조한다. 화면 상단에 **Mac R10.41 · Ubuntu R10.35**가 표시되는지 확인한다. 이전 Mac 설치본은 아래 5절에서 해당 버전의 검토 ZIP을 찾는다.

## 1. 설치할 서버 확인

설치할 서버에서 `uname -m`을 실행한다. 자료를 준비하는 PC와 대상 서버의 환경이 다를 수 있다.

| 서버 | 출력 | 대조할 기관용 파일 |
| --- | --- | --- |
| Ubuntu 24.04 x86-64 | `x86_64` | `Autograde-Portal-R10.35-ubuntu-amd64.zip` |
| Ubuntu 24.04 ARM64 | `aarch64` | `Autograde-Portal-R10.35-ubuntu-arm64.zip` |
| Apple Silicon Mac | `arm64` | `Autograde-Portal-R10.41-macos-arm64.zip` |

## 2. 파일 대조

1. 검토 ZIP을 열기 전에 기관이 신뢰하는 별도 경로에서 전달받은 SHA-256과 비교한다. Ubuntu에서는 `sha256sum`, Mac에서는 `shasum -a 256`을 쓴다. 검토본은 134,716바이트, Mac 설치본은 55,721,930바이트다.

   ```text
   5f12536dd2a9b536dd0b9273f20bcc8d58b1c6980d004226bc41fe8febe74936  Autograde-Portal-R10.41-Review.zip
   4d2a8add9272d49600da90908850fa94e1b7e0d648c6de60b2267d7fe0309186  Autograde-Portal-R10.41-macos-arm64.zip
   ```

2. **검토 ZIP만** 새 폴더에 풀고 `START.html`을 Chrome에서 연다. 하위 폴더를 유지해야 원문 링크가 동작한다. 설치 ZIP을 서버로 전송한 경우에는 전송 후의 파일을 검사한다.
3. 설치 서버를 미리 안다면 **ZIP에 맞춰 자동 선택**을 끄고 환경을 고른다. 다른 서버용 정품 ZIP도 거부한다. 자동 선택을 켜면 ZIP의 내용으로 서버 종류를 찾는다. 이때 실제 장비가 그 종류인지 별도로 확인한다.
4. **ZIP 선택**으로 압축 상태의 기관용 파일을 지정한다. 브라우저는 이 파일을 서버에 보내지 않는다. 파일명 변경만으로 판정이 바뀌지 않는다. 크기와 내용이 맞아야 한다.
5. 파일이 일치하면 **대조 기록 저장**으로 JSON을 받는다. 환경을 바꾸거나 다른 파일을 선택하면 기존 일치 판정이 지워진다. 검증에 실패하면 설치를 중지하고 해당 서버의 원본을 다시 받는다.
6. 설치 ZIP을 풀고 그 안의 `START.html`에서 서버 점검을 시작한다. [Apple Silicon Mac](python-mac-draft-install.md)은 신규 설치와 이전 버전 갱신을 구분한다. [Ubuntu x86-64](python-ubuntu-amd64.md)와 [Ubuntu ARM64](python-ubuntu-evaluation.md)는 채점 이미지가 다르다.

저장한 기록의 파일명과 `release` 필드에는 실제 선택한 서버의 버전이 들어간다. Apple Silicon Mac에서는 `Autograde-R10.41-mac-match.json`, Ubuntu x86-64에서는 `Autograde-R10.35-linux-x64-match.json`을 받는다. 배포 파일의 예상 이름, 크기와 SHA-256, 서버 종류, 자동·수동 선택 여부, 서명 대조 기록의 해시, 남은 검토 항목을 포함한다. 사용자 파일명과 경로, 학번, 로그인 정보는 기록하지 않는다. JSON은 브라우저에서 만든 대조 기록이다. 장비 점검, 발행자 인증, 재배포 승인이나 기관 인수의 증빙으로 단독 사용하지 않는다.

## 3. 고지 자료 검토

각 설치본에는 웹 패키지 경로가 66개 있다. 아래는 해당 npm 압축 파일에서 직접 고지 파일을 찾지 못한 5건의 대조 범위다. **웹 패키지 출처**에서 항목을 열어 확인한 근거, 남은 검토와 출처 원문을 확인한다.

| 항목 | 확인한 근거 | 남은 작업 |
| --- | --- | --- |
| `@next/env`와 해당 플랫폼의 SWC | 패키지별 빌드 서명, Next.js와 같은 커밋, 설치 명세와 저장소 고지 | 번들에 포함된 코드와 Rust 구성 요소의 고지 범위 확인 |
| 해당 플랫폼의 sharp-libvips | 빌드 서명, 설치 패키지 README의 고지 본문과 저장소 원문, 구성 버전 28개 | 라이브러리별 고지와 소스 제공 범위 확인 |
| `saxes` | npm 발행 커밋, README, 비공개 설정 한 줄을 제외한 명세, LICENSE와 AUTHORS | 개발 도구 사용 범위와 적용 고지 검토 |
| `client-only` | 서명된 Next.js에 들어 있는 파일 3개와 배포 사본의 바이트 일치 | 발행 원본과 저작권 고지 확인 |

패키지의 빌드 출처와 Autograde 제품 발행자 서명은 별도로 관리한다. 이전 Mac 검토 기록은 재생성한 14개 근거 파일과 대조했다. Ubuntu용은 실제 Linux 패키지와 각각 비교했다. 세 설치 ZIP과 고지 분류는 변경하지 않았다. 이번 R10.41 대조에는 기존의 고정된 원본과 서명 검증 기록을 사용했다. 서명을 온라인에서 다시 검증하지 않았다. 검토 ZIP에는 설치 프로그램, npm 실행 파일, 교수자 과제, 학생 기록이 들어 있지 않다.

Mac R10.35, R10.38, R10.39, R10.40, R10.41의 설치 ZIP에서 웹 패키지 66개 경로의 구성 기록과 해당 고지·근거 파일 212개를 비교했다. 다섯 버전의 구성 기록과 파일별 내용이 모두 일치했다. 새 검토본의 `review.json`은 `autograde.portal-package-review.v2` 형식이다. 플랫폼별 `targets`에 해당 서버의 버전을 기록한다. `targets.mac.web_snapshot`에는 R10.35 기준의 구성 기록과 근거 파일별 해시를 함께 대조한 결과를 담았다. 서버의 그 밖의 코드나 설치 파일 전체가 같다는 의미는 아니다.

## 4. 공급자 측 재현

저장소 루트에서 Python 3.12, curl, 신뢰하는 Node.js 및 Sigstore 4.x를 포함하는 npm이 준비된 별도 빌드 장비를 사용한다. 검증 시 Node.js 26.13.0, npm 11.20.0, Sigstore 4.1.1을 사용했다. `collect`와 서명 대조는 인터넷을 사용한다. 검증되지 않은 파일로 고정된 해시를 교체하지 않는다.

아래는 Bash 기준이다. `originals`에 표의 세 기관용 ZIP을 원래 이름으로 준비한다. 공백이 있는 경로도 따옴표로 감싼다.

```bash
set -eu
umask 077
server="$PWD/originals"
out="$(mktemp -d "$PWD/portal-check.XXXXXX")"
cache="$out/cache"
python3.12 -ISB scripts/build_portal_package_review.py collect --cache "$cache"
sig="$(npm root -g)/npm/node_modules/sigstore"
for host in linux-x64 linux-arm64 mac
do
  node scripts/verify_portal_origins.cjs "$sig" "$cache/$host" "$cache/tuf-$host" \
    --platform "$host" --self-test > "$cache/$host/result.json"
done
```

수집 후에는 같은 캐시에서 네트워크 없이 새 검토본을 만들 수 있다. 원본 ZIP의 고정값과 설치 기록, 서명 대조 기록, npm 원본 SHA-512와 SHA-256, 설치된 명세 및 비교 문서를 재검사한다. 입력이 다르거나 출력 파일이 이미 있으면 중단한다.

```bash
name=Autograde-Portal-R10.41-Review
mac="$server/Autograde-Portal-R10.41-macos-arm64.zip"
arm="$server/Autograde-Portal-R10.35-ubuntu-arm64.zip"
x64="$server/Autograde-Portal-R10.35-ubuntu-amd64.zip"
python3.12 -ISB scripts/build_portal_package_review.py build --resume-practice --cache "$cache" \
  --mac "$mac" --linux-arm64 "$arm" --linux-x64 "$x64" --output "$out/$name.zip"
python3.12 -ISB -m zipfile -e "$out/$name.zip" "$out"
(cd "$out/$name" && shasum -a 256 -c SHA256SUMS)
```

Chrome과 Playwright가 준비된 시험 환경에서만 다음 명령을 추가한다.

```bash
python3.12 -IB tests/isolated/check_portal_package_review.py \
  "$out/$name" "$mac" "$arm" "$x64" "$out/screenshots"
```

R10.41 검토 ZIP을 두 번 빌드해 바이트 단위로 일치함을 확인했다. 모의 검사에서 동일 크기의 변경, 잘린 파일, 선택한 서버와 다른 ZIP을 거부했다. 파일 판정이 끝나기 전에 다른 파일을 골라도 이전 결과가 저장되지 않았다. 화면 폭 320·375·768·1366px에서 네트워크를 끄고 대조 기록 4회 저장과 로컬 링크 55개를 확인했다. Mac R10.40 설치본도 있으면 위 브라우저 검사에 `--other-mac "$server/Autograde-Portal-R10.40-macos-arm64.zip"`을 추가해 잘못된 버전의 거부를 재현할 수 있다. 두 검토본에 각각 상대 버전의 설치 ZIP을 넣으면 거부되는 것도 확인했다.

## 5. 기존 Mac 설치본 대조

설치할 Mac 서버 버전과 같은 버전의 검토 ZIP을 사용한다. R10.36과 R10.37 중간 버전은 [Mac 갱신 안내의 해시](python-mac-draft-install.md)와 비교한다.

| Mac 설치본 | 검토 ZIP 크기 | 빌드 옵션 |
| --- | ---: | --- |
| R10.40 | 134,720바이트 | `--receipt-recovery` |
| R10.39 | 134,718바이트 | `--semester-check` |
| R10.38 | 134,709바이트 | `--faculty-studio` |
| R10.35 | 134,474바이트 | 생략 |

```text
15822331261f40c9c802ffe11a504920957549adf5b678bc4dbf880c45e243a1  Autograde-Portal-R10.40-Review.zip
87b60af4d3d26ea3cc19ca7e45c270586cd3cf1dbb6ad079b1d5436374a6249d  Autograde-Portal-R10.39-Review.zip
8648f2ec4af01f4c3088474bfeb672ae09a4921cd7e7f5755c21486445bc0b34  Autograde-Portal-R10.38-Review.zip
01410c9f62807c43fdfa0dd4a53b0a721d96cdde52199f8fb1e4fe774d3ba53f  Autograde-Portal-R10.35-Review.zip
```

같은 캐시에서 R10.35, R10.38, R10.39 검토 ZIP을 다시 만들어 이전 원본과 일치하는지 확인했다. R10.40 검토 ZIP은 독립적으로 두 번 생성해 내용이 일치했다. 4절의 `name`과 `mac`에 해당 버전을 지정하고 `--resume-practice`를 표의 옵션으로 바꾼다. Ubuntu 두 파일은 그대로 사용한다.
