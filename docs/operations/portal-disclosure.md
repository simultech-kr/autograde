# 설치판과 기종별 구성 요소 검토

**공급사 내부용 · `e0d6c0c18db4` · 2026년 12월 30일**

[전달 준비](portal-desk.md#공급사-전달-준비) · [출하 판단](commercial-readiness.md) · [검토 파일 대조 결과](../testing/assets/grade184/components.json)

## 설치 파일 대조

**운영 이력판 `3405e7cc80d5`를 준비하고 있다면 [최신 설치 파일 대조](../testing/history-supply.md)를 사용하세요.** 이 화면은 이전 판 `e0d6c0c18db4`의 기록을 확인할 때 사용합니다.

공급사에서 설치 파일을 모은 뒤 `../output/Autograde-File-Match-e0d6c0c18db4.html`을 연다. 첫 사용 전과 파일 변경 후에는 [원본과 화면을 다시 검사](../testing/portal-file-match.md#검토한-판과-다시-대조)한다. 파일은 브라우저에서만 읽는다.

1. **설치 대상**에서 기관이 선택한 판과 포털 서버 기종을 지정한다. 같은 판의 설치 ZIP은 세 기종이 공유하고, 의존성 묶음과 명세는 기종마다 다르다.
2. **고지 검토본과 구성 명세 받기**에서 같은 두 항목을 선택해 TXT와 JSON을 받는다. ZIP은 `../output/Autograde-Portal-Review-e0d6c0c18db4/candidate/portal/`에 있다. 대조 화면으로 돌아와 세 파일을 선택한다.
3. **불일치**가 보이면 안내한 파일만 교체한다. 다른 판이나 기종으로 전환하면 세 파일을 다시 고른다. 파일 이름을 바꿔도 내용이 다르면 통과하지 않는다.
4. **파일 3개 일치**를 확인한 뒤 **대조 기록 저장**으로 내부 검토용 JSON을 받는다. 원본과 기록을 함께 보관한다. 이 기록은 선택한 조합의 지문을 담는다. 기관별 서명 발행과 고지 확인은 별도 절차다. 기관에 제공하는 네 파일에는 추가하지 않는다.

### 내장 코드까지 확인할 때

Next.js 16.4.6 내부의 `client-only`와 `server-only`는 각각 npm 0.0.1 원본과 파일 3개가 일치했다. 둘 다 패키지에 MIT 선언은 있으나 해당 폴더에 고지 전문은 없다. `client-only`는 `styled-jsx` 5.1.6을 통해 별도 설치 입력에도 존재한다. `server-only`는 내장 사본만 발견돼 아래의 **직접 고지가 없는 설치 입력 5개**에는 포함하지 않는다. [대조 기록 예시](../testing/assets/grade187/standard-arm64.json)의 `marker_evidence`에서 확인할 수 있다.

[Next.js 설명](https://nextjs.org/docs/app/getting-started/server-and-client-components#preventing-environment-poisoning)에 따르면 두 이름의 import를 프레임워크 내부에서 처리한다. 위 검사는 배포 파일의 내용만 확인한다. [React 공개 문의](https://github.com/facebook/react/issues/38869)는 `client-only`의 저작권 표시를 묻는 자료다. 이를 고지 전문이나 승인 근거로 사용하지 않는다.

**원문 문의 초안 받기**는 두 패키지의 원문과 내장 사본에 적용되는 범위를 묻는 영문 파일을 저장한다. 자동 발송하지 않는다. 답변을 받으면 발행 주체, 대상 버전과 지문, 원문, 내장 사본의 적용 범위를 각각 기록하고 재검토한다.

## 한 기관의 자료를 확인하려면

**한 파일로 검토하기** · 공급사 장비에서 `../output/Autograde-Notice-Review-e0d6c0c18db4.html`을 연다. 설치판과 서버 기종을 고르기 전에는 다운로드가 비활성화된다. 학생 정보나 인증 정보는 입력하지 않는다.

- **고지 검토본 받기**로 UTF-8 TXT를 저장한다. 설치 ZIP 지문과 적용할 기종을 첫머리에서 대조한다. 패키지 지문, 직접 고지, 패키지 내부 참고 파일, 별도 확보한 소스와 저장소 원문을 구분한다. 같은 원문은 문서 끝에 한 번만 수록한다.
- **명세 받기**로 같은 조합의 CycloneDX 1.6 JSON을 저장한다. 아래 구성 목록에서 받는 명세와 바이트 단위로 같다. 보충 원문은 직접 고지로 올리거나 명세에 끼워 넣지 않는다.
- **영문 원문 요청서 받기**는 `client-only` 0.0.1의 지문과 Next.js 내장 사본에 관한 질문을 담은 파일을 저장한다. 자동 발송하지 않는다. 발행자가 응답하면 해당 버전·적용 범위·출처를 확인한 뒤 검토 기록에 남긴다.

| 직접 고지 없는 항목 | 별도로 대조한 자료 | 추가로 확인할 범위 |
| --- | --- | --- |
| `client-only` 0.0.1 | 보관한 npm 패키지의 지문과 선언 | 해당 버전의 저작권 표시·고지 전문과 내장 사본 |
| `@next/env` 16.4.6, 기종별 `@next/swc` 16.4.6 | 발행 시점 Next.js 저장소 고지 | 각 패키지와 바이너리의 개별 의존성 |
| 기종별 `@img/sharp-libvips` 1.3.4 | 해당 발행 커밋의 구성 요소 고지. Mac과 Ubuntu AMD64에서는 추가 보관한 원문과 참조 문서도 확인 가능 | 개별 라이브러리, 수정 이력과 소스 제공 범위 |
| `saxes` 6.0.0 | npm 발행 커밋의 LICENSE와 AUTHORS | 설치 시 사용한 개발 의존성의 실제 제공 범위 |

[검토본 생성 기록](../testing/assets/grade185/notices.json) · [오프라인 다운로드 검증](../testing/assets/grade185/notices-browser.json) · [전체 검증 범위](../testing/portal-support-review.md)

## 원본을 검색하려면

1. 개발 장비에서 아래 대조 명령을 실행한다. `verified`가 `true`인지 확인한 뒤 `../output/Autograde-Components-e0d6c0c18db4/index.html`을 로컬 브라우저에서 연다. 폴더 전체를 함께 보관해야 원문 링크가 열린다.
2. **설치판**에서 표준판 또는 Google 연동판을 고른다. **서버 환경**에는 수업 서버의 기종을 지정한다. macOS Apple Silicon과 Ubuntu 24.04의 ARM64·AMD64 중 하나를 선택한다. 학생 PC의 기종은 이 선택에 영향을 주지 않는다.
3. **직접 고지 없음**을 먼저 확인한다. 각 항목을 펼치면 버전, 패키지 지문과 포함된 문서를 볼 수 있다. **전체**로 돌아가 이름·버전·라이선스·고지 경로를 검색한다. **서버와 실습 파일에 포함된 원문**에서 실습 자료와 교체 부품의 출처를 별도로 검토한다.
4. **원본 파일의 SHA-256과 검토 범위**에서 설치 ZIP과 의존성 묶음을 대조한다. **명세 받기**로 선택한 조합의 CycloneDX 1.6 JSON을 저장한다. **전체 구성 목록 JSON**에는 다른 설치판과 기종도 들어 있다. 내부 검토 기록과 기관 전달 자료를 구분한다.

```bash
python3.12 -ISB scripts/export_portal_components.py --media ../output --check
```

## 출하 전에 확인할 사항

| 대상 | 확인한 내용 | 남은 일 |
| --- | --- | --- |
| Python과 웹 | 표준판 Python 12개, Google 연동판 20개. 웹은 각 기종에서 개발 의존성을 포함한 68개 | 실제 납품 환경에서 설치된 항목과 일치하는지 확인 |
| 직접 고지 | 각 조합에서 `@img/sharp-libvips-기종`, `@next/env`, `@next/swc-기종`, `client-only`, `saxes` 5개에 직접 고지 파일이 없음 | 같은 버전과 대상 기종의 출처·고지·재배포 조건 검토. 보조 문서만 있는 항목도 포함 |
| 웹 교체 파일 | Next.js 16.4.6에 내장된 semver 7.3.2와 설치 시 교체하는 7.8.6의 자료를 구분 | 설치 후 교체 파일 지문과 고지 확인 |
| 범위 | 여섯 조합에서 중복을 제외한 원본 패키지 98개와 고지 등 원문 179개. 실습 HTML의 9개와 서버 wheel의 실습 보충 5개 포함 | OS, 런타임, 채점 이미지, IDE와 패키지에 내장된 다른 구성품을 별도 확인 |

명세는 설치 **입력 파일**을 대상으로 한다. JSON 스키마 통과만으로 설치 성공, 고지의 충분성이나 제공 권한을 판단할 수 없다. 특히 [AMD64 갱신 후 점검](../testing/readiness-delivery.md#amd64-설치-중단과-재시험)이 실패했다. 공급사 서명과 기관 인수, 재배포 승인이 남아 있다. 현재 개발 소스나 다른 버전에 이 명세를 적용하지 않는다.

## 재현과 보관

[생성기](../../scripts/export_portal_components.py)는 현재 설치 ZIP 두 개의 잠금 목록과 보관한 [의존성 원본](../../scripts/portal_components/dependency_sources.py)을 대조한다. Mac은 `Autograde-Python-R10.49.18/operations/offline`, Ubuntu는 `Autograde-Ubuntu-Field-R10.49.50`의 원본 ZIP을 사용한다. 이전 검토 결과는 승계하지 않는다. Python은 이름·버전·SHA-256, 웹은 대상 기종·이름·버전·잠금 목록의 무결성 값을 확인한다. 시험 전용 wheel 5개와 다른 플랫폼용 선택 패키지는 제외한다.

새 검토 폴더가 없을 때만 위 명령에서 `--check`를 빼고 한 번 생성한다. 이미 있을 때는 항상 `--check`로 메모리에서 비교한다. 검증 실패 시 원래 설치 파일과 기존 검토 자료를 보존하고 출하를 보류한다. 다른 결과를 확인해야 한다면 별도 임시 폴더 아래에 `--output`으로 같은 이름의 새 폴더를 지정한다. 파일을 고지 원문 폴더에 추가하거나 기존 명세를 손으로 덮어쓰지 않는다.

[오프라인 Chrome 점검](../testing/assets/grade184/components-browser.json)에서 여섯 명세와 전체 JSON 다운로드, 원문 179개를 대조했다. 여섯 가로 폭과 밝은·어두운 테마로 총 72개 레이아웃을 검사했다. [스키마 검증](../testing/assets/grade184/schema.json)은 여섯 명세의 지문과 사용한 스키마 지문을 기록한다. Chrome과 Playwright가 설치된 검증 환경에서는 아래 명령으로 화면만 다시 확인할 수 있다.

```bash
python3.12 -IB tests/isolated/check_component_view.py ../output/Autograde-Components-e0d6c0c18db4
```

추가로 [검토본 생성기](../../scripts/export_portal_notices.py)가 기존 구성 자료를 다시 계산해 대조한다. 보관한 `Autograde-Python-R10.49.17-review-v2/sources/Autograde-Npm-Origins.zip`과 `Autograde-Sources-R10.49.61/arm-node` 아래의 발행 근거를 읽는다. 같은 파일명이나 버전만으로 연결하지 않는다. 명칭·버전·선언·기종·SHA-256과 npm 무결성 값까지 확인한다. 과거의 서명 검토나 배포 승인을 새 설치판에 적용하지 않는다.

```bash
python3.12 -ISB scripts/export_portal_notices.py --media ../output --check
```

한 파일 검토본이 없을 때만 `--check`를 뺀다. 원본 검색용 폴더를 먼저 검증해야 한다. 생성 뒤 HTML 한 파일만으로도 인터넷 연결 없이 선택·검토·저장할 수 있다.

저장소 루트에서 [시험한 소스](../testing/assets/grade184/source.sha256)와 [시험 기록](../testing/assets/grade184/SHA256SUMS)을 대조할 수 있다. 소스가 달라졌다면 [254건의 시험 목록](../testing/assets/grade184/verified-tests.json)에서 변경과 관련된 시험을 다시 실행한다.

```bash
shasum -a 256 -c docs/testing/assets/grade184/source.sha256
(cd docs/testing/assets/grade184 && shasum -a 256 -c SHA256SUMS)
```
