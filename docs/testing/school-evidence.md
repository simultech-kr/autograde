# 학교 수령본의 구성 명세와 보충 고지 검증

**학생별 마감판 `3d1ca87cd4ba` · 2026년 12월 31일 · 기관 평가용**

[사용 절차](../operations/school-evidence.md) · [기존 수령 시험](deadlines-school.md) · [출하 기준](../operations/commercial-readiness.md#현재-출하-판단)

## 파일 확인

[최종 HTML 기록](assets/grade214/package.json)의 파일 이름은 `Autograde-School-Evidence-3d1ca87cd4ba.html`입니다. 크기는 4,381,043바이트입니다. SHA-256은 다음과 같습니다.

```text
e22313625968c067f162354a281465838928956eb31f26d768e97c98d089b94b
```

Mac에서는 `shasum -a 256`, Ubuntu에서는 `sha256sum` 뒤에 경로를 지정합니다. HTML 안의 자료는 별도 서명되지 않았으므로 출처를 확인한 뒤 사용합니다. 수령 도구와 별개이며 학교별 발급, 주문, 서버 설치, 채점기 실행을 하지 않습니다.

## 실제로 대조한 자료

| 종류 | 기록과 확인 내용 |
| --- | --- |
| 학교 배포 파일 | [기존 수령본](assets/grade212/school.json)의 포털 안내 6종, 채점기 2종, 채점기 고지 2종을 현재 매체에서 다시 확인했습니다. [수령 화면에서 저장했던 파일](assets/grade212/disclosure-browser.json)과 이번 포털 명세·고지의 지문이 일치합니다. |
| 포털 | 표준판 Python 외부 패키지 12개, Google 연동판 20개와 기종별 npm 68개를 다룹니다. 기존 포털 명세와 고지문을 그대로 수록했습니다. 설치 후 운영 환경을 측정한 결과는 [별도 명세 대조](ubuntu-inventory.md)를 참고하세요. |
| 채점기 | [채점기 검사](../../scripts/school_evidence/grader.py)에서 Linux ARM64와 AMD64의 OCI 계층과 Debian 설치 정보를 대조했습니다. 기종별로 Debian 패키지 105개와 소스 이름·버전 73쌍, 의존 관계 249개를 확인했습니다. CPython과 pip, pip 내장 패키지 18개를 합해 구성 요소는 125개입니다. pip 내장 파일 280개와 별도 소스 기록을 다시 대조했습니다. 원래 고지 124건과 보충 고지 21건을 구분합니다. |
| 이미지 처리 | [제작 자료의 지문](../../scripts/portal_provenance/image_packages/sources.json) 35개를 확인하고 libvips 소스 항목 29개에서 본문 46건, 하위 자료 43건과 참조 문서 5건을 수집했습니다. 중복을 제외한 84개 원문에는 개발 도구와 시험 자료도 있습니다. NetSurf 비교본으로 libnsgif 바이너리 버전을 추정하지 않습니다. proxy-libintl은 운영체제와 C 라이브러리에 따른 조건을 표시합니다. |
| 환경 설정 | [재현 기록](assets/grade214/env/rebuild.json)에서 Next.js 발행 소스와 잠금 목록, ncc 0.38.4, TypeScript 6.0.2로 `@next/env` 16.4.6의 `package/dist/index.js`를 재생성했습니다. 설치 조합 6개의 동일한 배포 파일과 10,025바이트가 일치합니다. `dotenv` 16.3.1과 `dotenv-expand` 10.0.0의 npm 고지 원문을 사용했습니다. 타입 선언과 전체 npm 묶음의 재현은 범위 밖입니다. |

[독립 검사](assets/grade214/schema.json)에서 각 ZIP의 포털·채점기 명세 총 12개를 보관된 CycloneDX 1.6 스키마와 대조했습니다. CPU별 채점기를 공유하므로 서로 다른 문서는 8개입니다. 각 문서의 구성 범위는 `incomplete`입니다. Debian의 Depends와 Pre-Depends를 제외한 의존 관계, 호스트 OS, Docker 엔진, IDE, 설치된 시스템 전체를 포함하지 않습니다.

새로 검토한 소스 31항목의 고지·참고 문서 96건은 원문 86개로 합쳤습니다. 기존 포털 고지 안에서 미확인 항목의 참고 문서로 연결된 원문도 직접 열 수 있게 했습니다. 포털 명세의 직접 고지 미확인 항목은 기종별로 여전히 5개입니다. 소스 원문을 배포 패키지 안에서 발견한 고지로 계산하지 않습니다.

## 사용성 및 오류 시험

- [Chrome 시험](assets/grade214/browser.json)에서 표준판과 Google 연동판을 Apple Silicon, Ubuntu ARM64·AMD64 원본에 대해 확인했습니다. Mac의 오프라인 브라우저에서 그 기종용 파일을 선택했습니다. 해당 PC에서 Ubuntu를 실행하는 시험은 포함하지 않았습니다.
- 화면 너비 320·390·760·761·920·1280px와 밝은·어두운 테마에서 [선택](assets/grade214/screens/select.png), [일치](assets/grade214/screens/matched.png), [검색과 원문 열기](assets/grade214/screens/reader.png), 전체 항목 펼침, 오류 표시 등 240개 배치를 검사했습니다. ZIP 6개의 지문을 독립 검사 결과와 대조했습니다. 외부 요청과 브라우저 오류는 0건입니다.
- 매 조합에서 무관한 파일, 같은 종류 두 번, 크기가 다른 HTML, 같은 크기지만 내용이 다른 HTML·고지·채점기, 다른 기종의 고지 등 7종을 거부했습니다. 총 42건입니다. 별도로 대조가 끝나기 전에 초기화한 6건은 이전 결과가 돌아오지 않았습니다. 같은 화면에서 재선택과 다운로드도 확인했습니다.
- [자동 시험](assets/grade214/suite/summary.json) 16개 모듈 269건이 모두 통과했습니다. 주문 파일을 만들거나 실제 기관의 서명 키를 사용하지 않았습니다.

## 보관본만 다시 확인하기

저장소에서 실행합니다. 현재 개발 장비의 Python 3.12 및 로컬 스키마 검증 환경을 사용합니다. 배포 폴더 밖에서 수행하며 외부 서버나 인터넷 연결이 필요하지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade214"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
build/notices52/schema-venv/bin/python -IB tests/isolated/check_school_evidence.py \
  --media "$media" --schemas build/notices52/schemas \
  --sha256 e22313625968c067f162354a281465838928956eb31f26d768e97c98d089b94b
```

[독립 검사기](../../tests/isolated/check_school_evidence.py)는 수령 화면, ZIP 내부 목록, 원문 연결, 기종별 매체와 기록을 대조합니다. 조립 도구를 호출하지 않으며 명세 12개를 검증합니다. 다른 개발 장비에서는 [스키마 검사 환경](server-components.md)의 Python과 스키마 경로를 사용하세요.

## 변경 후 재검증

원본 매체와 소스 캐시까지 보유한 공급사에서만 아래 검사를 실행합니다. 외부 원문이 바뀌면 자동 승인하지 말고 변경된 파일의 버전과 지문을 다시 검토합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
python3.12 -ISB tests/isolated/check_school_env.py --media "$media"
python3.12 -ISB scripts/build_school_evidence.py --media "$media" --check
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_school_evidence_ui.py --media "$media"
```

첫 명령은 보관한 재현 기록과 고지 원문을 대조합니다. JavaScript를 직접 재현할 때만 Node 26 실행 파일의 절대 경로를 `--node`로 주고 네트워크에서 고정된 원본을 확인하려면 `--fetch`, 같은 자료를 이미 갖고 있으면 `--inputs`와 해당 디렉터리를 추가합니다. 검사만 할 때는 Node가 필요 없습니다.

새 HTML이 필요하면 [생성기](../../scripts/build_school_evidence.py)에 `--check` 대신 `--create`를 사용합니다. 시험판을 만들 때는 매체 밖의 빈 폴더에 위 파일 이름을 지정해 `--output`으로 전달하세요. 기존 파일은 덮어쓰지 않습니다. 기존 시험판을 선택하는 옵션은 독립 검사기에서 `--html`, 브라우저 검사기에서 `--document`입니다. 압축 라이브러리나 화면이 변경되면 새 HTML과 ZIP 지문을 확인하세요. [보존·정리 범위](../operations/build-storage.md#학교-수령본의-구성-검토-자료)를 따릅니다.
