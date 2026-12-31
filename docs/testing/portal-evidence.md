# R10.49.49 배포 자료 검토 기록

[기관 담당자 안내](../operations/portal-evidence.md) · [구성요소 대조 결과](assets/notice49/verification.json) · [브라우저 검증](assets/notice49/browser.json) · [실습실 시험](portal-field-49.md)

**현재 판정은 기관 평가용입니다.** 기존 38건의 근거를 설치 파일과 다시 연결하고 추가 파일 12개를 구분했습니다. 제품 책임자의 계약 검토와 공급자 확인이 남아 있습니다. 해당 항목을 자동으로 승인하거나 공급자에게 문의를 발송한 적은 없습니다.

![이름, 용도, 플랫폼을 구분하는 검토 목록](assets/notice49/board-1280.png)

[320픽셀 목록](assets/notice49/board-320.png) · [ARM64 세부 화면](assets/notice49/arm-375.png) · [Rust 원문 검색](assets/notice49/arm-1280.png) · [검토 기록과 인계](assets/notice49/records.png)

## 무엇을 확인했는가

- **기존 목록**은 구성요소 254건과 고지 원문 189개입니다. 원문 미연결 6건, 독립 버전 미확인 8건, 별도 확인이 필요한 24건을 추적합니다. 이번 검토 도구가 기존 목록과 설치본을 다시 생성하거나 수정하지 않습니다.
- **실습실 매체**는 최종 Ubuntu R10.49.49 ZIP 안의 표준판·Google 연동판과 amd64·arm64 조합 네 가지입니다. macOS ARM64는 기존 표준판·Google 연동판의 의존성 파일 두 개를 .49 설치 명세와 대조했습니다. 각 조합에서 시험 도구를 포함해 표준판 85개, Google 연동판 93개를 확인했습니다. 실제 사용자 장비의 설치 상태는 확인하지 않았습니다.
- **파일 대조**에서 중복 압축 파일을 제외하면 npm 74개, Python wheel 29개입니다. npm 무결성 값과 패키지 이름·버전·경로, 서버용 Python 파일의 허용 지문과 버전, 시험용 wheel 5개의 지문을 확인했습니다. 20개 네이티브 파일과 168개 웹 대조 파일의 지문을 기록했습니다. 같은 파일이 양쪽 검사에 포함될 수 있습니다.
- **추가 범위**는 기존 목록에 같은 압축 파일 지문이 없는 웹 패키지 5개와 ARM64용 Python wheel 2개, 시험용 wheel 5개입니다. 기존 목록에서 선택되지 않은 npm 경로 29개 중 5개를 추가로 관측했으며, 나머지 24개는 이번 파일에 없습니다. 모든 플랫폼에서 필요한 선택 의존성의 검토가 끝났다는 의미는 아닙니다.
- **서버와 교체 코드**는 두 설치판의 자체 wheel이 동일하며 별도 사용 조건이 명시되지 않았음을 확인했습니다. Next.js의 semver 7.3.2 원본과 교체용 7.8.6 코드를 구분했고 ISC 원문은 일치했습니다. 실제 설치된 서버에서 교체가 적용됐는지는 별도 확인합니다.
- **버전 근거**는 CPython, Emscripten, Pyodide, Next.js, undici의 상위 버전과 파일 지문입니다. 해당 정보를 하위 구성요소 8건의 버전 칸에 복사하지 않습니다. Python 네이티브 파일의 문자열과 배포자 명세도 실제 빌드에 들어간 라이브러리의 전체 목록을 증명하지 않습니다.

## 공급자 확인이 필요한 항목

웹 고지 미연결 5건에는 client-only의 독립 설치본과 내장본을 한 요청으로 묶어 총 네 개의 문의 초안을 연결했습니다. 나머지 미연결 1건은 자체 서버의 사용 조건을 제품 담당자가 확인해야 합니다. Babel 입력 패키지 129건에서 연결한 27개 원문은 입력별 참고용입니다.

| SWC 파일에서 찾은 Rust 후보 | 후보 수 | 패키지 원문 | 별도 비교 자료 | 원문 미확인 |
| --- | ---: | ---: | ---: | ---: |
| macOS ARM64 | 256 | 187 | 67 | 2 |
| Ubuntu x86-64 | 262 | 192 | 68 | 2 |
| Ubuntu ARM64 | 259 | 190 | 67 | 2 |

바이너리 경로에서 수집한 후보로 실제 링크한 목록을 확정할 수 없습니다. 각 행의 비교 자료 중 11건은 다른 버전입니다. 세 조합에서 동일하게 남은 두 항목은 `parcel_sourcemap 2.1.1`과 `swc_sourcemap 10.0.2`입니다. 해당 crate의 지문과 소스 리비전을 넣은 문의 초안 두 개를 별도 제공했습니다. x86-64와 ARM64의 libvips 버전 목록이 같아도 실행 파일은 다릅니다. libnsgif는 독립 버전 확인이 필요합니다.

## 자동 검증과 재현

- 배포 검토와 기존 포털 관련 단위·통합 시험 169건이 통과했습니다. 원본 ZIP과 패키지 교체, 잘못된 잠금 경로, 누락·중복된 근거, 링크 파일, 추가 파일, 기준 자료 변조를 포함했습니다.
- Chrome 159에서 320, 375, 768, 860, 1280픽셀 각각 밝은 테마와 어두운 테마로 시험했습니다. 생성 폴더와 ZIP에서 다시 푼 화면을 사용했습니다. 상단 메뉴 순서와 위치, 양쪽 패널 시작 높이, 좁은 화면에서 목록으로 돌아온 뒤 검색어와 포커스, 하위 자료 검색, 문의 초안, CSV와 JSON 저장을 확인했습니다.
- 화면 조합마다 잘못된 버전·지문·승인 값·누락 항목·임의 상태·추가 키 등 여섯 가지 JSON을 거부하고 현재 기록을 유지했습니다. 저장한 JSON은 적용 전 변경 건수와 취소, 복원을 확인했습니다. 시험 중 외부 요청이 없었습니다.
- 같은 원본에서 만든 ZIP 두 개를 바이트 단위로 비교했습니다. 내부 618개 파일 중 `SHA256SUMS`를 제외한 617개 항목을 별도로 대조했습니다. 자동 시험은 문서의 법적 효력, 서명과 실제 기관 승인을 판단하지 않습니다.

검토 파일 `Autograde-Portal-Evidence-R10.49.49.zip`의 SHA-256은 `aa2241ce64cdf943c57fcc96aab3919ba85c41ecbe2a9e3dc5c1303128ed6b99`입니다. 기준 설치 ZIP과 실습실 ZIP은 수정하지 않았습니다.

### 개발사 재현 절차

저장소 옆 `output`에 다음 원본이 있는 패키징 장비에서 실행합니다. 별도 네트워크 접속과 패키지 설치가 필요하지 않습니다. Python 3.12, 브라우저 시험용 Playwright와 Chrome이 준비돼 있어야 합니다.

- `Autograde-Portal-R10.49.49-Operator.zip`과 `Autograde-Python-Review-R10.49.32.zip`
- `Autograde-Ubuntu-Field-R10.49.49/Autograde-Ubuntu-Field-R10.49.49.zip`
- `Autograde-Python-R10.49.18/operations/offline/` 아래 두 판의 macOS ARM64 파일
- `python-offline-1049-3/` 아래 두 판의 macOS ARM64와 Ubuntu amd64 파일. 이들 과거 자료에서는 .49에 일치하는 개별 wheel만 대조합니다.

```bash
set -eu
umask 077
files="$(cd ../output && pwd -P)"
dest="$files/Autograde-Portal-Evidence-R10.49.49"
python3.12 -ISB scripts/build_portal_evidence.py --folder "$files" --output "$dest"
python3.12 -ISB scripts/build_portal_evidence.py --folder "$files" --output "$dest" --check
python3.12 -IB tests/isolated/check_portal_evidence.py "$dest" "$files/evidence-browser-49"
```

생성과 브라우저 시험의 출력 경로는 새 경로를 사용합니다. 이미 만든 검토 자료는 `--check` 명령만 실행하면 됩니다. 실제 학교의 설치 상태, 별도 채점 이미지, 라이선스·계약 검토, 발행자 서명과 승인 절차는 [출시 준비](../operations/commercial-readiness.md)에 남겨 둡니다.
