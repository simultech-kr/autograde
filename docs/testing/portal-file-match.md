# 설치 파일과 기종별 문서 대조 시험

**2026년 12월 30일 · 공급사 내부 검토판 `e0d6c0c18db4`**

[사용 절차](../operations/portal-disclosure.md#설치-파일-대조) · [원본 검증과 6가지 조합](assets/grade187/check.json) · [브라우저 결과](assets/grade187/browser.json) · [점검 기록 예시](assets/grade187/standard-arm64.json)

## 결과와 한계

- 표준판과 Google 연동판의 설치 ZIP 2개를 macOS Apple Silicon, Ubuntu 24.04 AMD64 및 ARM64의 의존성 원본 6개와 연결했다. 같은 판에 속해도 기종별 고지와 명세 지문은 서로 달랐다.
- Mac의 오프라인 Chrome에서 실제 [고지 검토 화면](portal-support-review.md)으로 TXT와 CycloneDX JSON 12개를 내려받았다. 각 조합에서 다른 판의 ZIP, 같은 판의 다른 기종 TXT와 JSON을 각각 넣어 18회 모두 저장이 차단되는지 확인했다. 6개 폭과 밝은·어두운 테마로 총 72개 화면 조합을 검사했다. 기종 변경·파일 교체 직전의 늦은 응답, 빈 파일, 이름만 바뀐 파일, 같은 길이로 내용이 바뀐 파일과 읽기 실패를 구분했다.
- [자동 시험](assets/grade187/tests.json) 110건이 통과했다. 내장 사본은 [마커 검사](../../scripts/portal_components/embedded_markers.py)로 별도 확인했다. npm 원본의 세 파일을 각각 읽어 빈 파일까지 대조했다. Next.js의 두 빌드 경로와 기존 복사 규칙, 잠금 파일, 패키지 지문도 확인했다.
- 6개 조합의 다운로드 기록을 Python으로 다시 만들었다. 표준판 Ubuntu ARM64는 실제 CLI 출력과 브라우저 JSON이 일치했고, 승인 값만 바꾼 기록은 종료 코드 2로 거부했다. 기록을 받지 못한 경우 세 파일로 같은 내용을 다시 만들 수 있다.
- 이 시험은 검토판 **설치 입력**만 확인한다. 사용자가 선택한 서버와 실제 서버의 기종이 같은지, 파일이 누가 만든 것인지, 검토자의 신원과 검토 시각은 확인하지 않는다. 현재 개발 소스와 설치판의 동일성, 설치 성공, 전체 SBOM, 서명 및 재배포 승인은 [별도 검토](../operations/commercial-readiness.md)한다. 새 버전에 해당 지문과 판단을 승계하지 않는다.

## 검토한 판과 다시 대조

Mac 또는 Linux의 저장소 루트에서 실행한다. 기존 공급사 목록과 기종별 구성 자료, 고지 검토 화면을 모두 원본으로 재검증한다. 네트워크나 배포 키는 사용하지 않는다.

```bash
set -eu
(cd docs/testing/assets/grade187 && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c docs/testing/assets/grade187/source.sha256
python3.12 -ISB scripts/match_portal_files.py --media ../output --check | cmp - docs/testing/assets/grade187/check.json
```

[기종별 검토에 필요한 원본](../operations/portal-disclosure.md#재현과-보관) 외에 `build/sources53/npm-origins/`의 `server-only.tgz`, `taskfile.js`, `pnpm-lock.yaml`을 보존한다. 누락됐다면 [입력 목록](../../scripts/portal_followup/npm_origins.py)의 `INPUTS`에 명시한 소스와 고정 SHA-256을 대조하여 원본을 복원한다. 해당 판에서 대조 화면 파일만 없을 경우 `--check` 대신 `--create`로 한 번 만들고 위 검사를 다시 실행한다. 검토 기록이 다르면 기존 원본을 보존하고 출하를 중단한다.

### 받은 파일을 다시 확인하려면

예시는 표준판 Ubuntu ARM64이다. 내려받은 세 문서가 다른 위치에 있다면 `DOCS`를 그 디렉터리로 바꾼다. 파일 이름에 번호가 붙었다면 실제 경로를 지정한다. `--record`를 생략하면 파일 세 개를 읽어 기록을 표준 출력에 쓴다. 문서를 편집기로 열고 다시 저장하면 줄바꿈 등 바이트 차이도 검출된다.

```bash
DOCS="$HOME/Downloads"
python3.12 -ISB scripts/match_portal_files.py --media ../output --match \
  --edition standard --target ubuntu-arm64 \
  --installer ../output/Autograde-Portal-Review-e0d6c0c18db4/candidate/portal/Autograde-Portal-standard.zip \
  --report "$DOCS/standard-ubuntu-arm64.txt" \
  --bom "$DOCS/standard-ubuntu-arm64.cdx.json" \
  --record "$DOCS/Autograde-match-e0d6c0c18db4-standard-ubuntu-arm64.json"
```

종료 코드 0과 `files_match=true`는 선택한 조합과 원본 바이트가 일치한다는 뜻이다. 실패하면 파일 종류, 선택한 판·기종, 원본의 보존 상태를 확인한다. 화면은 승인 자료를 만들거나 실제 발행을 자동으로 통제하지 않는다.

## 화면 변경 후 시험

저장소에서 Playwright와 Chrome이 준비된 Python으로 실행한다. 성공 여부에 관계없이 다운로드는 시험 중에만 임시 디렉터리에 저장한다. 가상 서버를 새로 설치할 필요가 없다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_portal_file_match.py --media ../output
```
