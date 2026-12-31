# 실습실 전체 연결 점검 · R10.49.61

**수업 전에 어느 자리에 조치가 필요한지 찾는 내부 평가 도구입니다.** 전산 담당자는 [실습실 사용 절차](../operations/portal-access.md#실습실-pc)를 따르세요. 서버를 변경할 필요가 없습니다. 압축을 푼 뒤 `START.html`을 열고 한 회차에 2~60석을 확인합니다. 기존 두 좌석 A/B 절차는 `PAIR.html`에 있습니다.

| 파일 | 바이트 | SHA-256 |
| --- | ---: | --- |
| Autograde-Seats-R10.49.61.zip | 155,121 | `133489c21984c4d3901ed1857d192baaee0143fa42685c161c6ec22db2c3c29a` |
| Autograde-Seats-R10.49.61.pyz | 71,220 | `a9c34d280db7d7fede586a1db84bc24b8e4a924ad637a23a2aa4dd95f670b180` |

[파일별 지문](assets/campus73/files.json)과 **별도로 전달받은 값**을 대조합니다. 이 내부 평가판은 미서명입니다. ZIP 안의 지문만으로 발행자를 확인할 수 없습니다.

## 40대 중 어디로 가야 할까

![정상 36대, 확인 필요 3대, 미수집 1대가 표시된 40석 점검](assets/campus73/classroom.png)

| 좌석 | 관찰 결과 | 조치 |
| --- | --- | --- |
| 01~36 | 10개 항목 정상 | 단말별 접속 확인 완료. 모의 계정 실습은 별도로 진행합니다. |
| 37·38 | IDE API의 응답 형식 불일치 | 채점 API 주소와 프록시의 `/v1/healthz` 연결 대상을 확인합니다. |
| 39 | 교수자 로그인 양식에 필요한 쿠키 누락 | [좌석 상세 화면](assets/campus73/detail.png)의 안내에 따라 로그인 경로와 쿠키 설정을 확인합니다. 쿠키 값을 전달하지 않습니다. |
| 40 | 결과 파일 미수집 | 실행 여부와 좌석 번호, 파일 선택을 확인합니다. 미수집만으로 연결 장애를 판단할 수 없습니다. |

문제를 수정한 37~39번의 새 파일과 40번 파일, 기존 1~36번 파일을 함께 다시 선택해 40석 모두 정상임을 확인했습니다. 이전 파일과 새 파일을 동시에 선택하면 중복으로 표시되고 기존 정상 결과도 지워집니다. [브라우저 기록](assets/campus73/browser.json)에 오프라인 비교, 인쇄 요약과 창을 다시 열어 회차를 복구한 결과가 있습니다.

## 확인한 범위

- **설치와 복원** · Apple Silicon Mac에서 [표준판](assets/campus73/mac-standard.json)과 [Google 연동판](assets/campus73/mac-google.json)의 [서버 ZIP](assets/compact61/delivery.sha256)을 각각 설치했습니다. 판별로 설치 후 20개, 복원 후 새 회차에서 40개의 독립 프로세스를 순차 실행했습니다. 총 120개 결과에서 각 10개 항목을 확인했습니다. 두 판 모두 모의 학생의 최신 60점과 이전 최고 100점을 복원 뒤 확인했습니다. 시험용 인증서와 로컬 HTTPS 프록시를 사용했습니다.
- **주소 구성** · [Mac](assets/campus73/room-apple.json)은 임시 포트, [Linux ARM64](assets/campus73/room-linux.json)는 외부 네트워크를 끈 컨테이너 안에서 두 호스트의 443 또는 한 호스트의 20010·20000을 사용했습니다. 각 구성에서 A/B 33건과 번호 방식 55건, 총 HTTPS 요청 352건을 확인했습니다. 서버를 종료한 뒤에도 결과가 비교됩니다.
- **화면** · 네트워크를 끈 Chrome에서 실제 로컬 시험 도구가 생성한 파일을 읽었습니다. 최초 39건과 후속 4건을 비교해 명령행 결과와 화면 표시가 일치하는지 확인했습니다. [데스크톱](assets/campus73/classroom.png)과 [모바일 폭의 어두운 테마](assets/campus73/detail.png) 예시는 합성 데이터입니다.
- **데이터와 시간** · 파일에는 도구 버전, 회차·실행 식별값, 좌석 번호·전체 수, 주소 대조용 지문, 점검 시각, 항목별 코드와 판정이 있습니다. 주소 원문·학번·응답 본문·쿠키는 저장하지 않습니다. 명령과 클립보드에는 주소가 남을 수 있습니다. 서로 다른 회차·주소·대수, 중복 번호·실행값, 2시간 초과 또는 2분 넘게 미래인 결과는 거부합니다. 파일은 서명된 출석 증빙이 아닙니다.
- **회귀시험** · [380개 시험](assets/campus73/regression.json) 통과 후 결과 파일과 설치본, 프로그램 및 화면 지문을 대조하는 6개 시험을 추가해 총 386개를 다시 확인했습니다. [기록별 지문](assets/campus73/SHA256SUMS)을 제공합니다.

실제 교내망, Windows 장비, Google 실계정은 이번에 시험하지 않았습니다. 한 대에서 순서대로 실행한 결과는 실물 좌석 수나 동시 접속 성능을 증명하지 않습니다. 기관에서는 전 좌석 점검에 이어 [모의 수업](../operations/first-portal-class.md)과 [동시 제출 시험](../operations/ubuntu-station-61.md)을 진행합니다. 수업 종료 후 두 학생이 자리를 바꿨을 때 이전 학생 정보가 보이지 않는지도 확인합니다.

## 개발 환경에서 재현하기

저장소 루트에서 일반 사용자로 실행합니다. Python 3.12 QA 환경에 pytest, cryptography, Playwright와 로컬 Chrome이 필요합니다. 각 실행은 이전 결과를 덮어쓰지 않도록 새 경로를 사용합니다.

```bash
set -eu
umask 077
work="$(mktemp -d "$PWD/build/seats.XXXXXX")"
tool="Autograde-Seats-R10.49.61.pyz"
pin="a9c34d280db7d7fede586a1db84bc24b8e4a924ad637a23a2aa4dd95f670b180"
python3.12 -ISB scripts/build_site55.py --release 61 --output "$work/kit"
python3.12 -ISB scripts/build_site55.py --release 61 --output "$work/kit" --check
python3.12 -IB tests/isolated/check_site55_client.py --release 61 \
  --tool "$work/kit/$tool" --sha256 "$pin"
python3.12 -IB tests/isolated/check_site61_room.py --kit "$work/kit" --output "$work/browser"
(cd docs/testing/assets/campus73 && shasum -a 256 -c SHA256SUMS)
```

Linux 격리 시험은 위 `check_site55_client.py` 명령에 `--image`와 로컬 `python:3.12-slim-bookworm` 이미지의 전체 ID를 추가합니다. 도구가 이미지를 내려받지 않습니다. Mac에서 설치·복원 시험까지 하려면 [원본 매체와 의존성](ide-recovery-61.md)을 준비하고 `media`에 해당 폴더의 절대 경로를 지정합니다. 합성 계정 전용의 격리된 장비를 사용합니다.

```bash
base="$(mktemp -d /private/tmp/ag-room.XXXXXX)"
for edition in standard google; do
  python3.12 -IB tests/isolated/check_site61_install.py \
    --media "$media" --tool "$work/kit/$tool" --edition "$edition" --output "$base/$edition"
done
```

각 설치·브라우저 시험은 `verified.json`을 재확인하고 해당 시험에서 만든 작업 폴더만 정리합니다. 성공하면 `summary.json`에 `scratch_removed`가 기록됩니다. 실패한 시험의 임시 자료는 원인 확인 때까지 보존합니다. 배포 ZIP과 점검 도구, 현장에서 수집한 원본 및 실수업 자료는 [자동 정리 대상](../operations/build-storage.md)에서 제외합니다.
