# 설치 파일 대조 시험 · R10.49.50

[전산 담당자 사용법](../operations/portal-inspection-50.md) · [정상 예시](assets/installed50/match.html) · [오류 예시](assets/installed50/differences.html) · [도구 지문](assets/installed50/inspect.sha256)

## 무엇을 확인했는가

기관 설치판 표준·Google 두 종류의 서버 파일과 웹 의존성을 배포 원본에서 다시 계산한 SHA-256과 대조했다. [비교 기준 생성 코드](../../scripts/installed_portal/baseline.py)는 설치된 패키지가 스스로 기록한 목록에 의존하지 않는다. 보관한 운영자 ZIP, 원본 검토 ZIP과 오프라인 의존성 파일을 먼저 고정값과 비교한다. 웹은 잠금 파일의 SHA-512도 확인한다. 항목별 기준을 합친 JSON의 SHA-256은 `995bb0fc4a4ac8d560b844ef9d9a67586326cfef3be136cad846da24d3f5809d`이다.

[환경별 측정 요약](assets/installed50/summary.json)에서 판별 검사 시각과 결과 지문을 확인할 수 있다. 모두 설치 후 서비스를 시작하기 전의 결과다.

| 환경 | 판 | 구성요소 | 대조 파일 | 검토 항목 중 구성요소 일치 | 다른 판·환경 |
| --- | --- | ---: | ---: | ---: | ---: |
| [Mac Apple Silicon](assets/installed50/mac.json) | 표준 | 81 | 13,808 | 27 | 10 |
| 같은 Mac | Google | 89 | 14,176 | 28 | 9 |
| [Ubuntu 24.04 ARM64](assets/installed50/arm64.json) | 표준 | 81 | 13,808 | 28 | 9 |
| 같은 환경 | Google | 89 | 14,176 | 29 | 8 |
| [Ubuntu 24.04 x86-64 에뮬레이션](assets/installed50/amd64.json) | 표준 | 81 | 13,808 | 27 | 10 |
| 같은 환경 | Google | 89 | 14,176 | 28 | 9 |

6개 조합에서 파일 차이와 목록 외 항목이 각각 0건이었다. [공급자 및 권리 검토 목록 50건](portal-field-50.md)의 나머지 13건은 공통으로 다음 세 가지에 해당했다.

- 브라우저 실습 6건은 상위 `Autograde-Python-Lab.zip`과 설치 소스가 일치했다. 내부 라이브러리의 개별 버전을 확정하지 않았다.
- 선택 패키지 `@emnapi/runtime`, `@img/sharp-wasm32`는 설치 폴더가 없었다. 두 패키지는 설치된 경우에만 총 24개 기준 파일을 검사한다. 폴더가 있는데 일부 파일만 빠지면 실패다.
- 시험용 패키지 5건은 운영 의존성 기준에서 제외했다. 예상하지 못한 패키지가 검사 범위에 실제로 존재하면 목록 외 항목으로 처리한다.

검토 목록에 든 웹 내장 코드는 해당 파일의 기준 지문을 포함하는 구성요소 전체가 일치해야 한다. Next.js에 포함된 `semver`는 원본 7.3.2와 설치 단계의 교체 자료를 구분했다. 설치된 `index.js`, `package.json`, `LICENSE`는 7.8.6 교체 기준과 비교했다. [원본 검토](portal-field-50.md)의 미해결 50건은 그대로 남는다. 해당 판에 설치하지 않은 패키지도 매체에 들어갈 수 있다.

## 변경과 실수 재현

실제 Mac 표준판 점검 후, 별도 임시 폴더에 기준 경로만 복사해 시험했다. 원래 설치본과 사용자 폴더는 바꾸지 않았다.

| 조건 | 확인한 결과 |
| --- | --- |
| Next.js 내장 코드와 cffi 네이티브 파일에서 크기를 유지하고 각각 한 바이트 변경 | 두 건 모두 내용 다름 |
| 내장 semver 고지 파일 제거, 서버 진입 코드 길이 변경, 웹 패키지 파일을 외부 링크로 교체 | 누락, 크기 다름, 경로 확인 필요 각각 한 건 |
| 새 웹 폴더 아래 파일 추가, Python 자동 로드용 .pth 추가 | 두 영역에서 한 건씩. 추가 파일명과 내용은 HTML과 JSON 양쪽에서 검출되지 않음 |
| 표준판을 Google 연동판으로 검사 | 차이가 있는 결과를 발행하고 종료 코드 1 |
| 기존 폴더에 다시 쓰기, 설치 경로 안에 보고서 쓰기 | 종료 코드 2. 기존 보고서 바이트 보존, 새 폴더 미생성 |

[오류 사례](assets/installed50/differences.html)는 파일 차이 5건, 목록 밖 2건, 검토 항목과 연결된 구성요소 차이 4건을 보여준다. 검토 항목 수는 파일 수와 다르다.

![검토 목록과 차이가 있는 항목을 먼저 표시한 예](assets/installed50/review-fail-1366.png)

## 화면과 자동 시험

[Chrome 시험 결과](assets/installed50/chrome.json)에서 정상 및 오류 보고서 모두 외부 요청 0건, 브라우저 오류 0건을 확인했다. 320~1366px 11개 너비에서 상단 메뉴 정렬, 너비 초과, 구성요소 표시와 검토 내역 펼침을 확인했다. [320px 결과](assets/installed50/fail-320.png)와 [375px 어두운 테마](assets/installed50/items-375.png)를 볼 수 있다. 검색·분류·상태 필터, 초기화, 키보드 이동도 확인했다.

로컬 파일을 여는 Chrome에서 인접한 JSON 다운로드가 시작되지 않는 현상을 재현했다. 화면에 동일한 JSON을 담도록 바꾼 뒤 JavaScript를 켰을 때와 껐을 때 모두 저장된 내용이 원본과 일치했다. JavaScript를 끄면 필터는 숨기고 전체 항목을 표시한다.

검사 도구와 관련 배포 회귀 시험은 693건 통과했다. [경로·파일 검사 시험](../../tests/unit/test_installed_portal_scan.py)은 검사 중 교체, 링크, 읽기 거부, 누락과 추가, 두 번째 확인 중 변화를 포함한다. [도구 시험](../../tests/unit/test_installed_portal_tool.py)은 잘못된 옵션, 원본 확인, 6개 조합, 부분 결과 발행 방지, 정적 HTML 내보내기를 포함한다. ZIP은 같은 입력으로 다시 만들어 실험에 사용한 바이트와 대조했다.

## 재현 순서

1. 신뢰할 수 있는 소스와 원본 보관 폴더가 필요하다. 이 폴더에는 R10.49.50의 운영자·검토·오프라인 배포 매체와 고정된 Mac 의존성 묶음이 있어야 한다. 소스 루트에서 아래 명령으로 독립 실행 도구를 만든다. 경로는 예시다.
2. [Mac 준비](../../tests/isolated/prepare_installed_mac50.py)로 두 판 각각 처음 설치와 다시 설치를 확인한다. [Mac 오류 시험](../../tests/isolated/check_installed_portal.py)은 시험용 설치 경로만 사용한다.
3. [Ubuntu 준비 및 대조](../../tests/isolated/prepare_installed_ubuntu50.py)의 `prepare`, `run`, `clean` 순으로 진행한다. CPU마다 상태 파일과 결과 경로를 분리한다. Ubuntu 기본 환경에서만 서명된 APT 패키지를 받는다. 설치 파일을 넣은 이후 네트워크를 끄고 호스트 마운트와 Docker 소켓 없이 설치 함수로 가상환경과 웹을 빌드한다. 읽기 전용 루트에서 실행하고 임시 영역에만 결과를 쓴다.
4. [Chrome 시험](../../tests/isolated/check_installed_portal_ui.py)에 Mac의 `google`과 `fault` 결과 폴더를 전달한다. [요약 검사](../../tests/isolated/summarize_installed_portal.py)로 6건의 JSON과 HTML, 기준 목록과 브라우저 결과를 대조한다.

```sh
python3.12 -ISB scripts/build_installed_portal.py --media /archive/releases --output /work/inspect
python3.12 -ISB scripts/build_installed_portal.py --media /archive/releases --output /work/inspect --check
```

## 별도 확인할 내용

Ubuntu의 두 환경은 Mac의 Docker에서 실행했다. x86-64는 에뮬레이션이다. Ubuntu 서버의 전체 설치 사전 검사, 실제 기동, 학교 장비와 교내망 성능, Windows 좌석 교대, 실제 Google 권한 부여·철회는 이 시험으로 확인하지 않았다.

검사기는 `source`와 가상환경의 `site-packages` 중 지정된 경로를 대상으로 한다. 설치기가 생성하는 pip 기록, Python 캐시, 실행기, 웹의 `.bin`과 `.next` 등은 이 대조에서 제외한다. 파일 접근 권한 정책, OS, DB, 채점 이미지와 사용자 업로드도 별개다. [설치·갱신 시험](portal-ux-release.md)과 [실습실 수업 시험](portal-field-50.md), [출시 전 확인 항목](../operations/commercial-readiness.md)을 함께 확인한다.
