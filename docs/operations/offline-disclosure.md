# 오프라인 설치 전후의 구성 확인

**학교 전산 담당자 · 기관 평가판 `3405e7cc80d5`**

[설치 자료 수령](offline-order.md) → [신규 설치](portal-offline.md) → [설치 상태 점검](installed-pack.md) → **설치 구성 확인**

학교에서 받은 `components.html`에는 신청한 설치판과 서버 기종 한 가지의 자료만 있습니다. 설치 ZIP은 같은 판에서 기종과 관계없이 같습니다. 기종을 구분하려면 **오프라인 설치 패키지와 설치 전 명세**도 대조하세요.

![Google 연동판의 Ubuntu ARM64용 화면. 예시의 설치 후 명세는 합성 자료입니다.](../testing/assets/grade199/page.png)

## 설치 전에 보관할 자료

1. 공급사에서 받은 `components.html`은 `order` 폴더 **밖에** 둡니다. 이 화면은 서명된 주문을 확인한 뒤 공급사가 별도로 만듭니다. **주문의 두 서명은 이 HTML에는 적용되지 않습니다.** 담당자에게 다른 승인 경로로 받은 SHA-256과 파일 지문이 같을 때만 엽니다.
2. 파일이 있는 폴더에서 Mac은 `shasum -a 256 components.html`, Ubuntu는 `sha256sum components.html`을 실행합니다. 값이 다르면 원본을 다시 받습니다.
3. Chrome에서 화면 상단의 **설치판·서버 기종**을 확인합니다. **설치 파일과 검토 자료의 SHA-256**을 펼쳐 실제로 받은 파일과 대조합니다. 다른 판이 표시되면 공급사에 정확한 기종용 자료를 요청하세요.
4. 아래 세 파일을 받아 기관 내부에 보관합니다. 브라우저에 연결된 서버는 필요 없습니다.

| 보관할 자료 | 내용 |
| --- | --- |
| 고지 원문과 출처 TXT | 해당 조합의 패키지별 출처와 원문 모음. 저장소에서 찾은 참고 자료와 패키지에 들어 있던 고지를 구분합니다. |
| 설치 전 구성 명세 JSON | 설치 입력 기준 CycloneDX 1.6입니다. 설치 후 명세 안의 `autograde:input-bom-sha256`과 연결됩니다. |
| 검토 항목과 파일 지문 JSON | 신청한 판·기종, ZIP·오프라인 파일·안내 화면 지문, 별도 고지 확인 항목 및 이미지 처리 라이브러리 버전과 출처가 있습니다. |

## 설치 후 명세 비교

1. [설치한 서버의 패키지 확인](installed-pack.md) 절차로 설치된 파일을 먼저 점검합니다. `review.json`은 그 도구의 `START.html`에서 엽니다.
2. 점검 결과가 정상이면 [실제 설치 명세 내보내기](installed-pack.md#4-실제-설치-명세-내보내기)로 `installed.cdx.json`을 만듭니다. 종료 코드 0과 파일 생성 시각을 확인하세요.
3. `components.html`에서 **설치 명세 선택**을 누르고 방금 생성한 `installed.cdx.json` 원본을 엽니다. 파일 내용은 브라우저에서 처리하며 다른 파일을 선택하면 직전 결과를 지웁니다.

| 화면에 표시되는 상태 | 다음 작업 |
| --- | --- |
| 설치 명세가 일치합니다 | 대조한 수와 선택 패키지 차이를 확인합니다. 화면과 설치 전·후 명세를 함께 보관합니다. |
| 이 설치 자료와 일치하지 않습니다 | 설치판·기종·입력 명세가 다른지 먼저 확인합니다. 설치 전 파일을 선택했다면 **설치 명세를 만드는 방법**을 펼칩니다. 패키지 차이는 설치 점검 도구의 기본 검사에서 확인하세요. |
| 명세를 읽을 수 없습니다 | 빈 파일, 편집한 JSON, 다른 형식, 512 KiB 초과 파일인지 확인하고 새로 내보냅니다. |

**개수가 다른 경우** · 설치 전 웹 패키지 68개에는 선택 항목 `@img/sharp-wasm32`와 `@emnapi/runtime`이 있습니다. 이 두 항목은 장비에 따라 빠질 수 있습니다. 예를 들어 표준판에 Python 의존성 12개, 웹 66개, 서버 프로그램 1개가 있으면 **79개 대조**로 표시합니다. 설치 도구 pip는 별도입니다.

**확인 범위** · 설치판과 기종, 서버 ZIP과 설치 전 명세의 지문, 패키지명·버전·설치 경로·메타데이터 지문, npm 등록 무결성 값과 내장 semver 교체 기록을 대조합니다. 이 화면은 서버에 접속하지 않습니다. 오래된 정상 보고서도 같은 구성으로 인식할 수 있으므로 설치나 변경 직후 새 명세를 만드세요. 원본 설치 파일의 전체 검사는 `Installed-Pack.pyz`에서 수행합니다.

## 출처와 고지 검토

- **고지 확인이 필요한 패키지**에서 5개 항목을 각각 펼치면 보충 자료와 추가로 확인할 범위가 나옵니다. `client-only` 0.0.1과 Next.js에 내장된 `client-only`·`server-only`에 적용할 고지 전문은 미확인입니다. [React 공개 문의](https://github.com/react/react/issues/38869)와 [Next.js 토론](https://github.com/vercel/next.js/discussions/99484)은 문의 경위를 확인하는 참고 자료입니다. 이들 논의에서 저작권자를 추정해 고지문을 추가하지 않았습니다.
- **이미지 처리 라이브러리 29개**에서 이름 일부를 입력해 버전과 발행자가 명시한 내용을 찾습니다. `libnsgif`는 대조한 패키지의 버전 목록에 없어 **미확인**으로 표시합니다. JSON에는 기종별 패키지와 바이너리의 지문, 버전 목록 및 고지의 출처도 포함합니다.
- 이 문서로 운영체제, 전체 내장 코드, 런타임, 채점 이미지, 학생 IDE 또는 재배포 권리를 확인할 수 없습니다. [출하 판단](commercial-readiness.md#현재-출하-판단)과 [검증 범위](../testing/offline-disclosure.md)를 확인하세요.

## 공급사에서 해당 주문의 자료 생성

공급사 검토 장비에서 [구성 자료와 개발본을 대조](../testing/history-supply.md#다시-설치하지-않고-확인하기)한 뒤 [오프라인 자료 수령 절차의 공급사 단계](offline-order.md#공급사에서-준비할-때)를 마친 주문에만 사용합니다. 발급용 개인키가 필요하지 않습니다. 아래 예시는 표준판과 Ubuntu ARM64 조합입니다. 저장소 루트의 Bash에서 실행하고, 주문의 절대 경로, 새 HTML의 전체 절대 경로와 별도 확인한 공개키 지문을 입력하세요.

```bash
(
  set -eu
  umask 077
  media="$(cd ../output && pwd -P)"
  read -r -p '주문 폴더 전체 경로 > ' delivery
  read -r -p '새 components.html 전체 경로 > ' page
  read -r -p '공급사 공개키 지문 > ' publisher
  args=(--media "$media" --delivery "$delivery" --output "$page"
        --expect standard --target ubuntu-arm64 --fingerprint "$publisher")
  python3.12 -ISB scripts/build_offline_disclosure.py prepare "${args[@]}"
  python3.12 -ISB scripts/build_offline_disclosure.py check "${args[@]}"
)
```

- `--expect` 값은 `standard`와 `google`, `--target` 값은 `macos-arm64`, `ubuntu-arm64`, `ubuntu-amd64` 중에서 선택합니다.
- `prepare`는 원본과 주문 폴더 밖의 **새 HTML 파일 한 개**만 만듭니다. `check`는 같은 주문과 원본으로 화면을 메모리에서 다시 만들어 대조합니다. 이미 있는 파일을 점검할 때는 두 번째 명령만 사용합니다. 불일치하거나 명령이 실패하면 기존 파일이 있어도 전달을 중단하세요.
- 두 결과의 `ok`와 `order_signatures_verified`가 `true`이고 `html_sha256`이 같은지 확인합니다. `document_signed=false`입니다. 검토용 화면을 전달할 때는 지문을 별도 승인 경로로 안내해야 합니다. **운영 출하와 재배포 승인은 보류 상태입니다.**
