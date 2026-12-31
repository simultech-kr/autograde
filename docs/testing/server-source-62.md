# R10.49.62 서버를 다시 빌드하고 전산 담당자에게 전달하기

**미서명 내부 시험본입니다.** 기존 .61 기관 시험 설치를 갱신하거나 같은 조건의 .62 수업 서버를 복원할 때 사용합니다. 운영 서버, 실제 학생 자료, Git 파일럿에는 적용하지 마세요.

[갱신 안내](../operations/receipt-update-62.md) · [장비 교체](../operations/receipt-replacement-62.md) · [개발팀 재빌드](../operations/server-source-62.md) · [구성품 검토](../operations/receipt-scope-62.md) · [검증 기록 지문](assets/source77/SHA256SUMS)

## 전산 담당자

자료를 열기 전 [별도 검증기로 여섯 파일을 대조](../operations/admin-receiving-62.md)하세요. 같은 폴더의 체크섬만으로는 발행자를 확인할 수 없습니다.

폴더의 **START.html**을 브라우저에서 여세요. 인터넷 연결 없이 파일을 확인하고 절차를 읽을 수 있습니다. 이 화면에서 설치를 자동 실행하지 않습니다.

| 하려는 일 | 시작 위치 | 먼저 확인할 사항 |
| --- | --- | --- |
| 기존 서버를 .61에서 .62로 갱신 | 서버 갱신 → 갱신 절차 보기 | 기존 판과 설치 원본을 확인하고 접수를 닫은 뒤 백업을 대조합니다. |
| 기존 .62 수업을 다른 장비로 옮기기 | 장비 교체 → 교체·복원 절차 보기 | .61 원본 ZIP과 .62 갱신 ZIP으로 .62 빈 서버를 만듭니다. 같은 판·운영체제·CPU·설치 ID·절대 경로가 필요합니다. |
| 처음 수업을 개설하기 | [신규 설치 ZIP과 별도 검증기](../operations/classroom-62.md) | 갱신·교체용 폴더에서 나와 신규 설치 ZIP을 사용합니다. 빈 장비에 .62를 바로 설치합니다. |

**장비 교체 시** 기본 절차는 .62 최종 백업과 중지한 원본 서버의 최신 `data` 전체 사본을 직접 대조합니다. 원본을 분리해야 한다면 먼저 [최종 백업 도구](final-backup-62.md)로 기록을 발급하고 독립 대장을 보존하세요. 이 선택 도구는 아래 여섯 파일과 별도로 관리합니다. 원본이 유실된 상태에서 백업만으로 복원하는 절차는 지원하지 않습니다. 복원과 재제출 확인 전에는 원본을 지우지 마세요.

**파일 취급**　담당자용 사본은 시작 화면, 안내문 두 개, 갱신 ZIP과 교체 도구 ZIP, `SHA256SUMS`까지 6개입니다. 개발자용 Git 번들은 제외했습니다. **갱신 ZIP에 서버와 웹 소스, 실습 정답과 비공개 채점 자료가 포함됩니다.** 담당자만 접근할 수 있는 위치에 보관하세요. 외부 배포, 학생 공유, 공개 웹 경로 등록은 금지합니다. 동봉한 체크섬은 복사 오류 확인용입니다. 별도 신뢰 경로로 받은 지문을 먼저 대조하세요.

[데스크톱 전체 화면](assets/source77/desktop-light.png) · [모바일 너비와 어두운 테마](assets/source77/mobile-dark.png)

![기존 장비의 서버 갱신과 교체 장비의 수업 복원을 구분하는 전산 담당자 화면](assets/source77/desktop-light.png)

## 검증 결과

| 확인한 내용 | 결과 | 기록 |
| --- | --- | --- |
| 개발 소스 복원 | 실행 입력 444개와 빌드·안내·설정 13개를 별도 Git 저장소에 고정. 원래 개발 저장소의 이력은 제외 | [보관본](assets/source77/package.json) |
| 독립 재빌드 | Apple Silicon Mac에서 외부 통신을 차단한 뒤 안내서의 명령 세 묶음을 실행. 461개 지문 및 원격 저장소가 없는 상태 확인 | [실행 결과](assets/source77/standalone.json) |
| 웹 빌드 | 같은 Git 번들에서 별도 디렉터리에 설치. TypeScript 검사, 테스트 573개와 Next.js 프로덕션 빌드 통과 | [웹 시험](assets/source77/web.json) |
| 발급 자료 대조 | 기존 갱신·교체 ZIP 2개의 바이트 일치, 기종·판별 설치 파일 6종 재구성과 검토표 대조 | [통합 검사](assets/source77/institution.json) |
| 전달 화면 | 오프라인 Chrome에서 320~1366px 7개 너비와 밝은·어두운 테마 총 14조합 통과. 키보드 이동, 안내문 열기와 복귀, 두 ZIP 다운로드 후 원본 대조. 외부 요청과 페이지 오류 0건 | [브라우저 시험](assets/source77/browser.json) |
| 검사 도구와 운영 안내 | 9개 모듈, 144개 통과. 원본 누락·변조, 사본 덮어쓰기, 다른 소스, 안내 변경 등 오류 조건 포함 | [회귀 시험](assets/source77/tests.json) |

모바일 너비와 터치는 Chrome에서 모의 시험했습니다. Apple Silicon Mac과 Ubuntu ARM64의 [설치·전환·복귀 시험 범위](ubuntu-receipt-62.md)를 별도로 확인하세요. 파일 재구성 성공만으로 각 기종의 설치나 실행을 확인할 수 없습니다.

### 재빌드 결과를 해석하는 방법

발급 당시에는 개발 저장소의 커밋 위에 수정 파일이 있었습니다. 개발팀은 당시 입력만 별도 Git 번들로 보관했습니다. 그 번들에는 복원용 커밋 한 개가 있습니다. 이 커밋은 개발 저장소에 푸시한 이력을 뜻하지 않습니다.

- 개발팀 전용 ZIP은 `Autograde-Internal-Source-R10.49.62.zip`입니다. SHA-256은 `4b00d2fa26143d30d11759a1533e426f66b3521dc5770f0a0576e03414a3f585`입니다.
- Git 번들의 커밋은 `298bee63dbabb56274c655640ac24627b0513f96`입니다. 번들 SHA-256은 `7076222e6684016054e6ebf99447db977fcbe76f2b871df2cc5a5a25079e5508`입니다.
- **새 Git 작업 폴더에서 다시 빌드한 서버**는 표준판 458개, Google 연동판 459개 파일이 원본과 바이트 단위로 일치했습니다. 두 판 모두 빌드 커밋·수정 여부가 기록되는 `RELEASE.json`과 이에 따른 `SHA256SUMS`만 달랐습니다. 새로 빌드한 서버로 발급본을 교체하면 기존 도구가 원본 지문을 확인할 수 없습니다.
- **발급 당시 자료로 재조립한 두 ZIP**은 원래 발급 파일과 지문이 일치했습니다. 재빌드는 검증용이며 운영 절차에서는 해당 원본 ZIP을 사용합니다. 웹 빌드는 정상 생성까지 확인했고 Next.js의 개별 빌드 ID까지 고정하지 않았습니다.

## 개발팀의 재검사

저장소 루트에서 일반 계정으로 실행합니다. [구성품 대조용 원본 목록](../operations/receipt-scope-62.md#원본으로-재검사)을 준비하면 다음 명령으로 원본, 교체용 조합, 검토표와 전달 화면을 읽기 전용으로 확인할 수 있습니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
python3.12 -IB scripts/check_institution_release.py --release 62 --media "$media"
```

`--compare-source`는 개발 작업 폴더의 입력 457개를 대조합니다. `--rebuild`는 사내 Git 번들의 두 서버를 빌드하고 발급 ZIP을 재조립합니다. 다음 자료가 추가로 필요합니다.

- [사내 재빌드 도구](../operations/server-source-62.md)에 명시된 Git, uv와 빌드용 wheel. 통합 검사에서는 `.cache/python-institution-build` 아래의 wheel을 사용합니다.
- 원본 폴더의 `Autograde-Internal-Source-R10.49.62` 안에 같은 이름의 ZIP. `Autograde-Replacement-R10.49.62`에는 ZIP과 원본 `Autograde-Replacement.pyz`, `README.md`, `START.html`, `SHA256SUMS`가 모두 있어야 합니다.
- .50 원본 `Autograde-Portal-Evidence-R10.49.50`, `Autograde-Portal-Inspect-R10.49.50`, `Autograde-Ubuntu-Field-R10.49.50`과 `Autograde-Python-R10.49.18/operations/offline`의 Mac용 두 판. 대조용 수정판과 .50 원본을 각각 유지합니다.

```bash
parent="$(cd .. && pwd -P)"
handout="$parent/Autograde-Admin-R10.49.62"
python3.12 -IB scripts/check_institution_release.py --release 62 --media "$media" \
  --compare-source --rebuild --internal-copy "$handout"
(cd "$handout" && shasum -a 256 -c SHA256SUMS)
```

`--internal-copy`는 원본 폴더 밖에 새 폴더만 만듭니다. 이미 사본이 있다면 해당 옵션을 생략하거나 아직 없는 새 경로를 지정하세요. Ubuntu에서는 `sha256sum -c SHA256SUMS`로 대조할 수 있습니다. 검사 실패 시 원본이나 지문을 현재 파일에 맞춰 덮어쓰지 마세요.

### 개별 시험

아래 명령은 해당 시험만 반복할 때 사용합니다. `build` 폴더가 있어야 하며 출력 경로는 매번 새 이름을 지정하세요. 브라우저 검사는 Chrome과 Playwright를 설치한 Python 환경이 필요합니다.

```bash
python3.12 -IB tests/isolated/check_source_start.py --folder "$handout" \
  --output "$PWD/build/admin-check.json" --screenshots "$PWD/build/admin-screens"
```

사내 보관 ZIP을 다시 제작할 때는 고정된 입력 목록과 .62 갱신 원본을 사용합니다. 기존 ZIP과 별개의 시험 폴더에 만듭니다.

```bash
python3.12 -ISB scripts/build_receipt_source.py --media "$media" \
  --build-tools "$PWD/.cache/python-institution-build" --output "$PWD/build/source-check"
```

웹 시험은 Apple Silicon Mac에서 진행했습니다. `kit`은 사내 보관 ZIP을 검증한 뒤 풀어 둔 실제 폴더입니다. Node.js 26.13.0, npm 11.20.0, 검증 가능한 npm 캐시 68건이 필요합니다. 캐시에서 잠금 파일과 일치하는 항목만 임시 폴더에 복사합니다.

```bash
kit=/srv/qa/source62
python3.12 -ISB tests/isolated/check_source_web.py \
  --bundle "$kit/Autograde-Server-Source-R10.49.62.bundle" \
  --node "$PWD/.cache/node-v26.13.0-darwin-arm64/bin/node" \
  --cache "$HOME/.npm" --output "$PWD/build/web-check"
```

[정리 기록](assets/source77/storage.json)에 재실행까지 합쳐 약 1.13GB의 임시 파일을 정리했습니다. 누적 파일 크기이며 실제 디스크 여유 공간 증가량과 다릅니다. 원본, 최종 결과와 실패 진단 기록을 보존했습니다.

## 출시 전 확인

[기존 검토 항목과 대조한 43건](assets/scope77/review.md) 중 8건이 갱신 서버에 들어갑니다. 이전 판의 승인 결과를 승계하지 않았습니다. 재배포 조건, 갱신·교체 도구와 채점기·IDE의 별도 검토, 최종 발행 서명과 독립된 수령 확인이 필요합니다. 학교망과 실물 좌석, 실제 Google 로그인, 다른 장비로의 복원은 이 시험 범위에서 제외했습니다.
