# R10.49.53 설치본별 출처와 공급자 자료 확인

[현재 판 .54 검토](server-sources-54.md) · [기관 시험판 설치 안내](server-53.md) · [공급자 회신 기록](source-responses.md) · [검증 결과와 화면](../testing/server-sources.md)

대상은 R10.49.53 표준판과 Google 연동판의 설치 ZIP 6개, 갱신 ZIP 1개입니다. 출처 확인과 권리 검토를 맡은 담당자만 사용합니다. **현재 43건 모두 담당자 검토가 남아 있습니다.** 설치 시험에 성공해도 외부 인계는 보류합니다. 새 소스나 다른 버전에는 그 버전의 출처 자료와 검토 기록을 새로 준비하세요.

## 검토 화면 사용

1. 배포 담당자가 별도 경로로 확인한 검토 ZIP 지문을 대조합니다. 원본은 보존하고 별도 폴더에 풀어 `START.html`을 엽니다. 로컬 브라우저에서 오프라인으로 사용할 수 있습니다.
2. 상단 **배포 파일**에서 서버의 판과 기종을 골라 지문과 구성 명세를 확인합니다. **이 파일의 검토 항목 보기**를 누르면 해당 파일에 관한 항목만 표시됩니다. 갱신본에는 기존 설치본의 외부 패키지가 들어 있지 않습니다. 갱신본 8건과 유지할 설치본을 각각 확인합니다.
3. **검토 항목**에서 이름·버전·지문으로 찾거나 **새 근거 10건**을 선택합니다. 같은 이름도 개별 파일과 다른 패키지 안에 포함된 코드는 각각 엽니다. 남은 확인 사항, 새 대조 결과, 기존 근거와 고지문 순으로 살펴봅니다. 기존 문의 초안은 발송 기록이 없습니다. 범위가 넓으면 **초기화**로 전체 목록을 엽니다.
4. **외부 패키지**에서 해당 파일의 지문과 게시 주체를 대조합니다. 탭을 이동해도 선택한 설치본은 유지되고, 검색어와 확인 범위는 탭별로 복원됩니다. 새로고침하면 선택이 초기화됩니다.
5. 회신 원문은 분리된 비공개 폴더에서 [서명 및 검증](source-responses.md)합니다. 서명으로 확인한 검토 결과를 볼 때는 별도로 출력한 보고서의 `START.html`을 엽니다. 회신이 포함되지 않은 원본 키트는 바뀌지 않습니다.

### 판정 범위

| 화면 표시 | 확인한 내용 | 추가로 확인할 사항 |
| --- | --- | --- |
| 레지스트리 서명 | [npm 서명 형식](https://docs.npmjs.com/about-registry-signatures/)에 따라 이름, 버전, 실제 압축 파일의 무결성 값을 확인 | 기한이 지난 키 11건은 당시 키와의 일치만 기록합니다. 현재 신뢰와 서명 시점은 별도로 확인합니다. |
| 빌드 증명 | 대상 npm 파일의 지문, 서명 주체, 저장소, 작업 흐름과 커밋이 검토 목록과 일치 | 패키지에 내장된 코드의 원본 버전과 각각의 고지 범위를 확인합니다. |
| PyPI 파일 대조·게시 증명 | wheel의 이름·크기·해시를 대조하고, [게시 증명](https://docs.pypi.org/attestations/consuming-attestations/)이 있으면 사전에 지정한 게시 주체와 파일을 확인 | 게시 사실과 빌드 과정의 재현성은 따로 검토합니다. |
| 추가 증명 없음 | 해당 자료를 수집할 때 별도의 빌드 또는 게시 증명을 확보하지 못함 | 기존 비교 자료와 공급자 회신이 충분한지 검토합니다. |
| 검토 기록 있음 | 지정한 담당자가 동일한 항목, 대상 버전, 문서 지문에 검토 상태를 서명함 | 담당자 권한, 회신의 적용 범위, 제품 소유권, 고지와 배포 조건, 발행자 승인 및 기관 인수를 확인합니다. |

## 수령 담당자용 오프라인 검사

승인된 도구 소스와 Python 3.12 환경을 준비합니다. 서버 운영 가상환경과 분리합니다. 아래 설치는 검토 도구를 준비할 때만 필요합니다. 망 분리 환경은 승인된 패키지 저장소에서 의존성을 미리 준비하세요.

```sh
python3.12 -m venv .venv-sources
.venv-sources/bin/python -m pip install -r scripts/portal_followup/requirements.txt
.venv-sources/bin/python -m pip check
```

저장소 루트에서 실행합니다. 예시는 한 단계 위의 `output`에 검토 ZIP, `Autograde-Server-R10.49.53`과 `Autograde-Portal-Update-R10.49.53` 폴더가 함께 있는 경우입니다. `pin`은 [내부 시험 기록](../testing/server-sources.md)과 일치합니다. 실제 전달 시 같은 폴더에서 가져온 지문만으로 발행자를 확인할 수 없습니다.

```sh
media="$(cd ../output && pwd -P)"
kit="$media/Autograde-Sources-R10.49.53"
pin=6f87ab4a372186216731276d877621f4fbcb4e5fb31af0480e79b63594142fa4
py="$PWD/.venv-sources/bin/python"
tool="$PWD/scripts/build_portal_sources.py"

"$py" -IB "$tool" audit --media "$media" \
  --kit "$kit/Autograde-Sources-R10.49.53.zip" --sha256 "$pin" --unpacked "$kit"
```

압축을 풀기 전에는 `--unpacked "$kit"`을 생략합니다. 이 검사는 수집용 캐시와 Node.js가 없어도 가능합니다. ZIP 전체 지문을 먼저 확인한 후 메모리에서 고정한 자료 목록, 화면과 파일들을 대조합니다. 설치 ZIP 안의 실제 파일로 서명·출처 증명을 다시 확인하고 갱신 ZIP의 지문도 대조합니다. 선택한 해제 폴더 안에 예상 밖의 파일이나 링크가 있으면 중단합니다. 키트 ZIP과 별도 해제 폴더를 지정할 수도 있습니다.

정상 출력은 `checked=true`, `deliveries=7`, `records=738`입니다. 해제 폴더를 지정한 경우 `unpacked_checked=true`도 확인합니다. 승인 관련 값은 거짓으로 유지합니다. 지문이나 서명 오류가 나면 배포를 보류하고 원래 버전의 독립된 지문과 원본을 다시 확인하세요. 검사 통과를 위해 검토 목록이나 키를 변경하지 마세요.

## 개발사에서 자료를 다시 만들 때

기존 `Autograde-Review-R10.49.53`의 원본 ZIP도 필요합니다. 새 자료 수집에만 인터넷을 사용하며, 검증한 Node.js 26.13.0과 npm의 `sigstore@4.1.1`이 필요합니다. 내려받는 자료는 지정된 npm·PyPI·공개 소스 저장소의 패키지 배포 정보, 증명 및 원문입니다. [PyPI Integrity API](https://docs.pypi.org/api/integrity/)의 게시 증명을 포함합니다. 운영 DB, 계정, 회신과 자체 소스 코드는 업로드하지 않습니다.

```sh
umask 077
work="$(mktemp -d)"
cache="$work/snapshots"
"$py" -IB "$tool" fetch --media "$media" --cache "$cache" \
  --node "$(command -v node)" --sigstore "$(npm root -g)/npm/node_modules/sigstore"
"$py" -IB "$tool" build --media "$media" --cache "$cache" --output "$work/review"
"$py" -IB "$tool" build --media "$media" --cache "$cache" --output "$work/review" --check
```

수집과 생성은 새 경로를 사용합니다. 검토한 원문이 바뀌면 수집을 중단합니다. 기존 수집 원본과 검증 도구를 함께 보관하면 이후 오프라인에서 생성·대조할 수 있습니다. `audit`은 배포 자료 자체와 7개 파일을 확인합니다. ARM64 바이너리 및 내장 코드에 대한 상세 분석을 원천 자료에서 재실행하려면 `build --check`를 사용합니다.
