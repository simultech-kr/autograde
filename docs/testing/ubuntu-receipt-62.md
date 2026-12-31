# R10.49.62 수업 운영 시험과 서버 교체

[40명 동시 제출 그래프](assets/ubuntu76/index.html) · [기존 서버 갱신](../operations/receipt-update-62.md) · [교체 설치 절차](../operations/receipt-replacement-62.md) · [검증 목록](assets/ubuntu76/SHA256SUMS)

**내부 시험용입니다.** Ubuntu 24.04 ARM64 가상 머신에서 표준판과 Google 연동판을 각각 갱신하고 이전 판으로 복귀했습니다. 두 판 모두 최신 답안을 보존했습니다. Apple Silicon Mac에서는 원본 설치를 분리하고 같은 절대 경로에 새로 설치해 .62 백업을 복원했습니다. 실물 장비 간 이전과 학교망 부하 시험은 남아 있습니다.

아래 Mac 교체 시험은 원본 전체를 직접 대조했습니다. 반납 전에 별도 기록을 발급하고 원본을 분리한 경우는 [최종 백업 복원 시험](final-backup-62.md)을 확인하세요.

## 수업 중 점수가 늦게 나올 때

포털이나 점수 화면이 통째로 열리지 않으면 [서버 점검표](../operations/readiness-62.md)에서 내부 서비스와 HTTPS를 먼저 구분하세요. 두 경로가 열려도 채점 작업자가 준비됐는지는 별도 확인이 필요합니다.

학생이 접수번호를 받았다면 답안을 다시 보낼 필요가 없습니다. 교수자는 채점 대기 건수를 먼저 확인하세요. 제출 직후 응답을 받지 못했다면 [접수번호 확인과 진단](receipt-pressure.md#수업-중-대응)을 따릅니다.

각 판에서 모의 학생 40명이 Python 실습을 내려받아 동시에 웹으로 제출하고, 채점 결과를 확인한 뒤 다시 제출했습니다. 로컬 HTTPS, Nginx, Next.js와 Docker 채점 작업자 4개를 사용했습니다. 표의 단위는 초이고 p95는 각 회차에서 시간을 짧은 순서로 정렬한 38번째 값입니다.

| 설치판 | 회차 | 제출 요청 → 접수 응답 | 접수 → 채점 시작 | 채점 실행 | 제출 요청 → 점수 확인 |
| --- | --- | ---: | ---: | ---: | ---: |
| [표준판](assets/ubuntu76/capacity40-standard.json) | 최초 | 2.647 | 49.956 | 6.607 | 58.685 |
| 표준판 | 재제출 | 2.723 | 46.126 | 5.445 | 54.758 |
| [Google 연동판](assets/ubuntu76/capacity40-google.json) | 최초 | 2.549 | 45.479 | 5.628 | 53.593 |
| Google 연동판 | 재제출 | 2.645 | 47.685 | 5.782 | 55.685 |

각 구간의 p95가 같은 학생에게서 나왔다는 보장이 없어 서로 더할 수 없습니다. 이 환경에서는 채점 시작까지의 대기가 가장 길었습니다. 점수 공개 후 해당 점수가 든 첫 HTTPS 응답까지 걸린 시간은 판별 80건 기준 p95가 각각 0.951초와 0.983초였습니다. 브라우저가 결과를 그리는 시간은 측정하지 않았습니다.

- 두 판을 합쳐 공식 접수 160건과 결과 160건을 대조했습니다. 동일한 요청을 32번 더 보냈을 때 추가 접수는 없었습니다. 혼잡·요청 제한으로 인한 재시도는 0건이었습니다.
- 판마다 재제출 후 20명은 점수가 오르고 20명은 내려갔습니다. 40명 모두 이전 점수와 최신 답안 복원을 확인했습니다. 다른 학생의 답안과 오래된 복원 요청은 거절됐습니다.
- [입력과 결과 검증](assets/ubuntu76/capacity40-verified.json)에서 원본 설치 파일과 게시된 갱신본의 지문을 다시 계산했습니다. [불완전하거나 잘못된 기록 66건](assets/ubuntu76/capacity40-negative.json)은 통과하지 못했습니다.

서로 다른 시험이 같은 호스트에서 돌아갔습니다. 실제 수업 정원과 속도는 기관 장비에서 다시 측정하세요. 이 결과로 두 판의 성능 우열을 판단할 수 없습니다.

## Ubuntu ARM64 갱신과 복귀

| 확인한 작업 | 결과 |
| --- | --- |
| .61 → .62 갱신 | [표준판](assets/ubuntu76/update-standard.json) 247.4초, [Google 연동판](assets/ubuntu76/update-google.json) 259.0초. 아래 복구까지 포함한 전체 시험 시간입니다. |
| 전환 중 프로세스 중단, CSS 누락 | 복구 후 재기동했습니다. 잘못된 지문과 이전 권한 상태를 담은 백업은 거부했습니다. |
| .62에서 재제출 후 .61로 복귀 | 3개 답안의 소스와 최신 60점, 이전 최고 100점, 학기 CSV, 학생별 자료와 다운로드 이력을 대조했습니다. |
| 백업 재검사 | 실습 저장본 2개와 공개 확장 1개의 이력을 대조했습니다. [검증 결과](assets/ubuntu76/update-verified.json)와 [거부 사례 118건](assets/ubuntu76/update-negative.json)을 보존했습니다. |

갱신 시험은 .61 설치본에서 시작합니다. 부하 시험은 별도 환경에서 .61의 고정된 의존성과 .62 갱신 ZIP의 서버 프로그램을 사용합니다. 두 시험 모두 .62 단독 설치 ZIP을 전제하지 않습니다. [Mac에서 응답 유실을 재현한 시험](receipt-update-62.md)과 범위가 다릅니다.

## Ubuntu x86-64 갱신과 복귀

Ubuntu 24.04.5 x86-64의 **표준판과 Google 연동판**에서 .61 설치, .62 갱신, 재제출과 .61 복귀를 통과했습니다. Apple Silicon에서 QEMU로 실행한 가상 머신입니다. 실제 x86 장비, [신규 설치 ZIP](classroom-62.md)으로 시작하는 경로, 브라우저, 전환 도중 장애 복구와 실계정 Google 인증은 이 시험에 포함되지 않습니다.

| 판 | 가상 머신의 시험 구간 | 호스트에서 다시 확인한 결과 |
| --- | --- | --- |
| 표준판 | [2,547.4초](assets/amd79/standard.json) | [입력과 실행 기록 확인](assets/amd79/standard-verified.json) |
| Google 연동판 | [2,768.3초](assets/amd79/google.json) | [입력과 실행 기록 확인](assets/amd79/google-verified.json) |

- HTTPS로 접수된 소스 세 건과 60점 → 100점 → 60점, 최신·최고점 기준의 CSV와 ZIP, 이전 최고점 100점을 확인했습니다. 프로그램만 되돌리고 답안과 점수는 유지했습니다.
- 관리자와 교수자 MFA, 학생별 PDF와 다운로드 이력, 작성 중인 답안, IDE 저장본 두 개와 확장 한 개를 확인했습니다. 잘못된 지문과 과거 백업을 거부했고 두 판의 백업 판독 결과 여섯 건을 대조했습니다.
- [첫 .61 설치 시도](assets/verify78/x86-initial.json)는 갱신 전에 중단됐습니다. 최초 실패의 원인은 확정되지 않았습니다. 진단을 보강하고 별도 작업 폴더에서 재시험했습니다. [검사 코드 시험 390건](assets/verify78/x86-tests.json)은 가상 머신을 기동하지 않습니다.
- [정리 내역](assets/amd79/storage.json)에는 표준판과 Google 연동판의 임시 입력, 재시험으로 대체한 첫 실패 사본까지 포함합니다. 파일 960,641,024바이트와 전용 이미지 4개를 정리하고 원시 보고 디스크 두 개를 보존했습니다. 이미지 크기는 파일 합계에 넣지 않았습니다. [두 판의 기록 지문](assets/amd79/SHA256SUMS)
- 호스트 경과 시간은 표준판 2,971.5초, Google 연동판 3,329.9초입니다. Google 연동판만 빌드 환경 준비 시간을 포함합니다. 이 수치로 두 판의 속도를 비교하거나 실물 서버의 소요 시간을 추정하지 마세요.

Apple Silicon의 내부 시험 환경에서는 원본과 전용 Node.js 파일을 먼저 대조하고 한 번에 한 판씩 진행합니다. 아래는 빈 새 작업 경로를 사용한 표준판 예시입니다. 첫 명령은 새 빌드 환경과 가상 머신을 사용하고, 두 번째 명령은 남은 증거와 원본을 읽어 대조합니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
run="$PWD/build/amd64-class-check"
mkdir -m 700 "$run"
python3.12 -ISB tests/isolated/classroom_vm/receipt_amd64.py \
  --media "$media" --edition standard --output "$run/standard" \
  --fresh-builder --work "$run/standard-builder" \
  --node "$PWD/build/python-professor-check/post18/ubuntu/node-v26.15.1-linux-x64.tar.gz"
python3.12 -ISB tests/isolated/classroom_vm/receipt_amd64.py \
  --media "$media" --edition standard --output "$run/standard" --verify
```

Google 연동판에서는 위 두 명령의 `--edition`에 `google`을 지정하고, `--output`과 `--work`에도 각각 새 경로를 사용합니다. `--verify`는 해당 실행의 `--output`을 다시 사용합니다.

## 서버를 교체해야 할 때

[교체 도구 ZIP](assets/ubuntu76/package.json)은 5,396,210바이트입니다. .61의 서버 ZIP 또는 그 안의 Compact ZIP과 .62 갱신 ZIP에서 같은 판의 설치·운영 도구와 Compact ZIP을 만듭니다. 두 입력 형식 × 두 설치판 × 세 대상의 [12가지 조합](assets/ubuntu76/matrix.json)을 확인했고, 기존 출력 덮어쓰기와 파일 변조, 입력 불일치 등 48건을 거부했습니다. 대상을 바꿔 복원하는 기능은 없습니다.

| 대상 | 설치 파일 생성·검증 | 서비스 실행과 복원 |
| --- | --- | --- |
| Apple Silicon Mac | 두 판 통과 | [표준판](assets/ubuntu76/mac-standard.json) 166.6초, [Google 연동판](assets/ubuntu76/mac-google.json) 175.8초. 한 Mac에서 각각 교체 설치 후 복원 |
| Ubuntu ARM64 | 두 판 통과 | 가상 머신의 갱신·복귀와 동시 제출, [신규 설치와 원본 분리 후 복원](classroom-62.md#ubuntu-arm64에서-원본을-분리한-복원) 확인. 물리 장비 간 이전은 미확인 |
| Ubuntu x86-64 | 두 판 갱신·복귀 통과 | 가상 머신에서 두 판 모두 .61 → .62 → .61 확인. [표준판 신규 설치 및 복원 후 재제출](classroom-62.md#ubuntu-x86-64-신규-설치)은 Node.js 24.18.0 조합의 별도 가상 머신 시험에서 통과 |

Mac 시험에서는 .62 갱신 후 백업과 중지한 원본 데이터, 별도 기록한 백업 번호·지문을 대조했습니다. 복원 후 관리자 MFA, 교수자 권한 분리, 제출 이력, PDF 다운로드, 실습 저장본과 확장 이력을 다시 열었습니다. 이전 IDE 세션은 무효화됐습니다. .61 백업과 도구 혼용, 잘못된 지문과 확인 문구, 중복 복원은 차단됐습니다. **원본 자료를 모두 잃었을 때 백업 하나만으로 복원하는 절차는 지원하지 않습니다.**

설치 담당자의 [데스크톱 화면](assets/ubuntu76/replace-1366.png)과 [휴대폰 화면](assets/ubuntu76/replace-375.png)을 참고하세요. 오프라인 Chrome에서 [시작 화면 14가지 조건](assets/ubuntu76/ui.json)과 [성능 보고서 18가지 조건](assets/ubuntu76/report.json)을 확인했습니다. 밝은 테마와 어두운 테마 모두 외부 요청과 가로 넘침이 없었습니다.

## 검증 환경에서 재현하기

아래는 **개발팀의 재현 시험**입니다. 설치 담당자는 [교체 절차](../operations/receipt-replacement-62.md)만 따르세요. 이전 개발용 매체를 수집할 필요가 없습니다.

일반 계정으로 이 시험과 일치하는 Autograde 소스 루트에서 실행합니다. `media`는 원본 보관 폴더의 실제 절대 경로입니다. 운영 설치 경로나 학생 자료를 사용하지 마세요.

| 시험 | 필요한 입력 |
| --- | --- |
| 교체 파일 재조립과 대조 | .61 여섯 서버 ZIP, .62 갱신 ZIP, `helper` 폴더의 .62 교체 ZIP 및 풀어 둔 네 파일. 개발 도구 재빌드에 .50 Portal-Evidence ZIP, Portal-Inspect의 PYZ, Ubuntu-Field ZIP과 .18 Python의 `operations/offline` 아래 두 판의 Mac ZIP도 사용합니다. |
| Mac 교체 설치 | 두 판의 Mac용 .61 서버 ZIP, .62 갱신 ZIP과 검증된 `Autograde-Replacement.pyz`를 사용합니다. `--helper`가 이번 시험에 필요한 설치 파일만 생성하고 통과 후 정리합니다. |
| Ubuntu ARM64 가상 머신 | 두 판의 .61 ARM64 서버 ZIP과 .62 갱신 ZIP, .46 Ubuntu-Field ZIP을 사용합니다. [기본 디스크 준비](../../tests/isolated/classroom_vm/prepare.sh)에 명시된 Ubuntu ARM64 이미지를 Docker에 미리 등록하고 APT 저장소에 접속할 수 있어야 합니다. 기동한 시험 VM의 수업 요청은 내부에서만 처리합니다. |

```bash
set -eu
umask 077
: "${media:?원본 보관 경로 필요}"
helper="$media/Autograde-Replacement-R10.49.62"
out="$(mktemp -d /private/tmp/ag62.XXXXXX)"
python3.12 -ISB scripts/build_receipt_replacement.py --check --media "$media" --output "$helper"
python3.12 -ISB scripts/check_receipt_replacement.py --media "$media" --kit "$helper" --output "$out/rebuild"
```

Mac 서비스 시험은 로컬 Nginx와 Node.js, Docker, 등록된 Python 채점 이미지, Playwright와 Chrome을 사용합니다. `python3.12`는 필요한 패키지를 설치한 시험용 가상환경에서 실행합니다. macOS 소켓 경로 제한 때문에 위와 같이 짧은 위치를 사용합니다.

```bash
for edition in standard google; do
  python3.12 -IB tests/isolated/check_mac_receipt_recovery.py \
    --media "$media" --edition "$edition" --helper "$helper" --output "$out/$edition"
done
```

Ubuntu 시험은 Apple Silicon의 가상화 환경과 Swift, Docker가 필요합니다. `node_archive`에는 검증된 `node-v26.15.1-linux-arm64.tar.gz` 파일의 절대 경로를 지정합니다. 기존 결과만 확인하려면 `out`을 기존 시험의 상위 폴더로 지정한 뒤 아래의 `vm=…` 줄과 `--verify` 명령만 실행합니다. HTML과 브라우저 검사 결과는 새 경로에만 쓸 수 있습니다.

```bash
vm=tests/isolated/classroom_vm/ide_rehearsal.py
python3.12 -ISB "$vm" "$out/ubuntu" --release 62 --media "$media" --node "$node_archive"
python3.12 -ISB "$vm" "$out/ubuntu" --release 62 --media "$media" --verify
python3.12 -ISB tests/isolated/ubuntu_ide_report.py "$out/ubuntu/capacity40" \
  --release 62 --output "$out/ubuntu/index.html"
python3.12 -IB tests/isolated/check_ubuntu_ide_report.py "$out/ubuntu" \
  --release 62 --output "$out/ubuntu/report.json"
```

두 회차를 순차 실행합니다. 성공한 회차의 복제 디스크를 먼저 정리하고 [두 시험의 입력과 결과](assets/ubuntu76/pairs.json)를 다시 대조한 뒤에만 전용 기본 디스크를 정리합니다. 실패하거나 내용이 달라진 경우에는 작업 폴더를 보존합니다. [정리 기능 시험](assets/ubuntu76/storage-tests.json)에서 파일 교체와 중단 시 보존 여부도 확인했습니다.

[이번 시험의 정리 기록](assets/ubuntu76/storage.json) 기준으로 재실행과 최종 회귀 시험을 포함해 정리한 임시 파일의 누적 논리 크기는 71.10GB입니다. 기본 디스크 정리 직전과 직후의 여유 공간 차이는 +6.64GB였습니다. 두 수치는 측정 범위가 다릅니다. 복제본과 원본이 저장 공간을 공유하고 다른 시험이 동시에 실행될 수 있습니다.

보존한 결과만 확인하려면 소스 루트에서 아래 명령을 실행하세요. 배포 원본이 있으면 `AUTOGRADE_SOURCE_TEST_KITS`를 `media` 경로로 지정해 두 입력 목록도 다시 계산합니다.

```bash
(cd docs/testing/assets/ubuntu76 && shasum -a 256 -c SHA256SUMS)
python3.12 -m pytest -q tests/unit/test_ubuntu_receipt_release.py
```

[소스 재빌드](assets/ubuntu76/rebuild.json)와 [최종 회귀 시험 619건](assets/ubuntu76/full.json)은 시험 당시 작업본 기준입니다. 16개 시험 모듈에서 누락, 건너뛰기, 실패 없이 통과했습니다. 이 결과는 실계정 Google 인증, 교내망과 실물 좌석, 상용 배포 승인을 포함하지 않습니다. [출시 점검표](../operations/commercial-readiness.md)에서 구성품 검토와 발행자 서명, 독립 수령 확인을 별도로 진행합니다.
