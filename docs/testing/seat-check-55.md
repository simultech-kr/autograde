# R10.49.55 실습실 좌석 점검 검증

[현장 사용 절차](../operations/seat-check-55.md) · [기관 설치 시험](server-accounts-release.md) · [합성 수업 도구](ubuntu-practice-55.md) · [시험 기록 지문](assets/site55/SHA256SUMS)

**Mac의 실제 설치본 두 판과 별도 합성 HTTPS 환경으로 시험했다.** 한 Mac에서 첫 기동을 A, 복원 후를 B로 측정했다. 학교망의 서로 다른 물리 PC, Windows에서 실행, 실제 Google 로그인과 Classroom 권한은 확인하지 않았다. 이 도구로 확인하는 범위는 공개 경로의 응답과 화면 파일, 로그인 준비 상태다.

## 설치본과 좌석 도구의 연결

| 대상 | 확인 내용 | 근거 |
| --- | --- | --- |
| Mac 표준판·Google 연동판 | 설치·복원 각 시점에 10개 항목 통과. 이전 IDE 연결 거부, 관리자 이력 접근 제한, 제출 60 → 100 → 60점, 이전 최고 100점, 정상 종료 두 번 확인 | [설치 결과](assets/site55/installation.json) |
| Mac ARM64와 Linux ARM64 컨테이너 | 서로 다른 호스트에 같은 포트, 한 호스트에 두 포트. 각 구성에서 정상 2회와 오류 1회, GET 33건을 확인. 쿠키 재전송 0건. 서버를 종료한 후 오프라인 비교 | [Mac](assets/site55/client-mac.json) · [Linux](assets/site55/client-linux.json) |
| 실제 명령 연동 | Chrome이 만든 Mac 명령 3개를 Bash에서 실행. 로그인 양식 쿠키가 빠진 파일은 경고 표시, 정상 파일로 교체하면 통과. 두 리스너 종료 후 새 브라우저에서 같은 회차 재개 | [실행 기록](assets/site55/journey.json) |
| 오프라인 화면 | 너비 14종, 두 테마, 672개 조합. 메뉴 위치 이동·가로 넘침·잘린 항목명·외부 요청·콘솔 오류 0건. 주소 33종, 조치 안내 27종, 잘못된 결과 29종과 파일 선택 순서 경합 2건 검사 | [Chrome 측정](assets/site55/browser/guide-layout.json) |
| 조립과 회귀 | 최초 조립과 재조립 결과 일치. 서버 원본 모듈 대조, 잘못된 인증서·경로·쿠키, 시간 경계, 다른 회차·대상과 중복 결과, 비공개 정보 출력 및 파일 충돌 검사 | [조립](assets/site55/build.json) · [재검사](assets/site55/rebuild.json) · [552건](assets/site55/tests.txt) |

[준비 화면](assets/site55/browser/prepare-1280.png) · [모바일 명령 복사](assets/site55/browser/seats-390.png) · [두 좌석 비교](assets/site55/browser/compare-1100.png) · [현장 확인](assets/site55/browser/field-1100.png) · [인쇄 화면](assets/site55/browser/print.png)

두 설치 시험은 [기존 표준판](assets/portal55/mac-install/standard.json)과 [Google 연동판](assets/portal55/mac-install/google.json)의 결과에 맞춰 검사했다. 두 판 모두 경과 시간만 달랐다. 설치판별로 메뉴 6개 화면을 6개 너비에서, 계정 관리 화면을 30개 조합에서 확인했다. 좌석 도구에서는 유효기간 30일의 임시 인증서를 사용했다. 원래 관리자 경고 시험은 같은 포트에서 유효기간 2시간인 인증서로 별도 실행했다. CA 신뢰는 시험용 자식 프로세스에 한정했다.

## 결과 해석 시 유의사항

- 공개 경로 중 하나라도 실패하거나 인증서가 14일 이내에 만료되면 전체 정상으로 표시하지 않는다. 웹과 API의 기본 상태가 같아도 `/v1/healthz`에서 IDE용 응답을 확인한다. 각 공개 상태 요청은 최대 3초, 포털 두 화면과 공통 리소스는 합쳐 15초를 사용한다. 두 종류는 병렬로 실행한다.
- Linux 컨테이너에서 `127.0.0.1`과 `localhost`를 **443**에 연결했다. 기본 포트를 생략한 포털 주소와 `:443/`을 붙인 API 주소를 사용했다. 두 번째 구성은 같은 호스트에서 포털 **20010**, 채점 API **20000**을 열었다. Mac은 두 구성 모두 임시 포트를 썼다. 요청마다 대상 경로와 `Host` 헤더를 대조했다. 학교망의 DNS, Nginx, 방화벽과 인증서 신뢰는 현장에서 확인해야 한다.
- 새 회차와 기존 회차에서 호스트와 포트가 모두 같으면 명령 생성을 거부한다. 직접 실행하는 명령도 첫 요청 전에 중단하는 것을 확인했다. 대소문자, 기본 포트 443과 끝 슬래시 차이로 이 규칙을 우회할 수 없다.
- 한 회차에서 A와 B의 실행 식별자가 달라야 한다. 시각과 대상 지문도 대조한다. 서명된 하드웨어 증명 기능은 없다. 두 좌석의 독립성은 담당자가 직접 확인한다.
- 자동 검사는 실제 로그인 성공, 로그인 성공 응답의 두 쿠키 헤더 전달, 과제 채점, 파일 권한, IDE 종료 후 정리, 좌석 교대와 복원 소요 시간을 판정하지 않는다. [현장 확인 절차](../operations/seat-check-55.md)를 병행한다.
- 안내 화면의 Windows 명령은 문자열과 인자를 확인했다. Windows에서 실제 PowerShell 실행, Python 런처와 기관 인증서 저장소 연동은 남아 있다. 클립보드의 허용과 거부는 브라우저 시험에서 모의 처리했다.

## 개발사 재현

저장소 루트에서 Python 3.12, pytest, cryptography, Playwright 및 Chrome이 있는 시험용 환경을 사용한다. Mac 설치 회귀에는 기존 [서버 설치 시험 환경](server-accounts-release.md)과 같은 도구가 필요하다. 입력은 `../output/Autograde-Server-R10.49.55`의 원본 ZIP이다.

```bash
set -eu
umask 077
MEDIA="$(cd ../output && pwd -P)"
KIT="$MEDIA/Autograde-Seats-R10.49.55"
BIN="$KIT/Autograde-Seats-R10.49.55.pyz"
PIN=2bf7d3c89de9a17206fe8bf5b6f9975193eef7f11f08c4bd6092d1ecf8b344f7
RUN="$(cd "$(mktemp -d)" && pwd -P)"
if [ ! -e "$KIT" ]; then
  python3.12 -ISB scripts/build_site55.py --output "$KIT"
fi
python3.12 -ISB scripts/build_site55.py --output "$KIT" --check
python3.12 -IB tests/isolated/check_site55_guide.py --guide "$KIT/START.html" --output "$RUN/browser"
python3.12 -IB tests/isolated/check_site55_journey.py --kit "$KIT"
python3.12 -IB tests/isolated/check_site55_client.py --tool "$BIN" --sha256 "$PIN"
```

Linux 재현은 로컬 Docker 엔진에 준비된 Python 3.12 이미지만 사용한다. 외부 네트워크 연결, 호스트 포트 공개, 호스트 볼륨 없이 컨테이너의 루프백에서만 접속한다. 컨테이너의 일반 계정이 443을 열 수 있어야 한다. 시험 서버와 1회용 인증서, 검증 도구를 컨테이너의 임시 메모리 디스크에서 실행한다.

```bash
IMAGE="$(docker image inspect python:3.12-slim-bookworm --format '{{.ID}}')"
python3.12 -IB tests/isolated/check_site55_client.py --tool "$BIN" --sha256 "$PIN" --image "$IMAGE"
```

Mac에서는 실제 설치를 두 번 시행한다. 각 실행에서 합성 수업을 진행하고 백업을 복원한다. 두 기록을 만든 뒤 2시간 이내에 요약한다. 파일명, 회차와 임시 서버 주소를 제외한 결과만 검토용으로 보관한다.

```bash
for edition in standard google; do
  python3.12 -IB tests/isolated/check_site55_install.py --edition "$edition" \
    --media "$MEDIA" --tool "$BIN" --sha256 "$PIN" --output "$RUN/install-$edition"
done
python3.12 -IB tests/isolated/site55_summary.py --kit "$KIT" --media "$MEDIA" --results "$RUN"
```

[실행 파일 생성](../../scripts/build_site55.py) · [좌석 명령](../../scripts/site55/cli.py) · [결과 대조 규칙](../../scripts/site55/receipt.py) · [실제 설치 검증](../../tests/isolated/check_site55_install.py)
