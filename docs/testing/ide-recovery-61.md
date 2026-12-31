# R10.49.61 설치본과 모의 수업 복원 검증

[설치·복원 절차](../operations/ide-recovery-61.md) · [시험 기록의 SHA-256](assets/recovery-66/SHA256SUMS) · [배포 파일 지문](assets/compact61/delivery.sha256) · [기존 설치 갱신 시험](ide-update-61.md)

## 확인한 결과

Apple Silicon Mac 한 대에서 표준판과 Google 연동판을 차례로 시험했습니다. 루프백 HTTPS와 임시 인증서, Next.js, Chrome, 로컬 Docker의 Python 채점기를 사용했습니다. 모의 수업 외에는 접근하지 않았습니다.

| 대조 항목 | [표준판](assets/recovery-66/mac-standard.json) | [Google 연동판](assets/recovery-66/mac-google.json) |
| --- | ---: | ---: |
| 대조한 구성 요소 / 파일 | 81 / 13,836 | 89 / 14,204 |
| 원본 격리 후 같은 경로에 신규 설치·복원·다시 백업 | 통과 | 통과 |
| 복원 연습과 실제 복원 시 공식 접수 / 채점 / 공개 | 2 / 2 / 2 | 2 / 2 / 2 |
| 학생 저장본 / 승인된 확장 | 2 / 1 | 2 / 1 |
| 복원 후 재제출까지 점수 순서 | 60 → 100 → 60 | 60 → 100 → 60 |
| 학생의 최신 점수 / 이전 최고점 | 60 / 100 | 60 / 100 |
| 설치부터 종료까지 이 장비에서 걸린 시간 | 139.3초 | 139.2초 |

1. 첫 시험에서 ZIP 내부 파일 목록의 원본 지문을 설치 후 정렬해서 저장한 JSON과 비교해 정상 설치를 거부했습니다. [두 지문을 구분하고](../../scripts/portal_update/ide_release.py) 기존 실패 위치의 중지 상태부터 재확인했습니다. [소스에서 재현한 갱신 ZIP](assets/recovery-66/source.json)과 [기존 매체에서 재현한 갱신 ZIP](assets/recovery-66/update.json)의 지문은 같습니다.
2. 모의 학생을 등록하고 자료를 배포해 공식 채점 두 건을 기록했습니다. 중지 상태에서 설치한 서버의 저장 기능으로 IDE 코드 두 버전과 승인된 VSIX 한 개를 만들었습니다. 지문 오류, 잘못된 확인 ID와 두 번째 복원은 거부됐습니다.
3. 새 설치에서 복원 후 다시 백업하고 연습했습니다. 기동 전후의 IDE 자료, MFA 로그인, 이전 IDE 세션 무효화, 기본 교수자의 운영 화면 접근 거부, 학생 자료와 점수를 확인했습니다. 포털과 API의 세 번째 결과는 복원 후 제출한 점수입니다.
4. [단위 시험 484건](assets/recovery-66/toolkit.json)과 [추가 시험 54건](assets/recovery-66/recovery.json)이 통과했습니다. 신청·배정 변경, DB 교체와 미반영 로그, 불완전한 IDE 기록, 공식 이력 차이, 잘못된 설치판·경로, 게시 직전 경합과 정리 실패 방지를 포함합니다.
5. [오프라인 설치·운영 화면](assets/recovery-66/browser.json)을 Chrome에서 360·768·1366px로 확인했습니다. 각 폭에서 6개 선택 조합의 파일명과 지문을 대조하고, 예시 점검표의 경로별 판정을 열고 비웠습니다. 가로 넘침과 외부 요청이 없었습니다.

## 저장 공간

[통합 설치판 6개](assets/recovery-66/servers.json)를 [각각 다시 조립해 대조](assets/recovery-66/rebuild.json)하고, [Ubuntu x86-64 한 개를 보관하는 경우](assets/recovery-66/one.json)도 시험했습니다. 재현 시험에서만 쓰는 ZIP은 `--verify-only`로 검사했습니다. 실패한 초판의 폴더는 수정판과 검증 기록을 확인한 다음 정리했습니다.

[저장 공간 기록](assets/recovery-66/storage.json)의 정리량은 여러 실행에서 생긴 파일의 누적 크기입니다. 자동 정리 4,292,679,336바이트와 재검증 뒤 정리 2,351,133,768바이트를 합해 약 6.19GiB입니다. 최종 단계 전후 디스크 여유량은 약 2.24GiB 증가했습니다. 설치 ZIP 6종과 선택 화면, 지문 목록은 총 690,043,353바이트입니다.

## 재현 방법

일반 계정의 Python 3.12와 시험 의존성, Git, Nginx, Node.js 26과 npm, Playwright와 Chrome, 로컬 Docker와 승인된 ARM64 채점 이미지가 필요합니다. Mac 복원 시험은 전용 경로에서 한 번에 하나씩 실행합니다. 실패하면 다음 시험으로 넘어가지 않습니다.

```sh
set -eu
umask 077
media=$(cd ../output && pwd -P)
run=$(mktemp -d /private/tmp/ag-restore.XXXXXXXX)
for edition in standard google; do
  python3.12 -IB tests/isolated/check_mac_ide_recovery.py \
    --media "$media" --edition "$edition" --output "$run/$edition"
done
```

각 폴더의 `verified.json`은 검증 통과 기록이며 `summary.json`은 전용 작업 폴더가 정리된 뒤 생성됩니다. 실패한 폴더에는 임시 키와 합성 계정이 포함될 수 있어 외부에 공유하지 않습니다.

개발 PC에서 원본 의존성 매체까지 보유했다면 다음과 같이 하나씩 검사할 수 있습니다. 검사가 끝날 때마다 해당 ZIP을 정리합니다.

```sh
set -eu
mkdir -p build
run=$(mktemp -d "$PWD/build/reproduce-61.XXXXXXXX")
for edition in standard google; do
  for target in macos-arm64 ubuntu-amd64 ubuntu-arm64; do
    python3.12 -IB scripts/rebuild_ide_server.py --media ../output \
      --edition "$edition" --target "$target" --verify-only \
      --output "$run/$edition-$target"
  done
done
```

## 검증 범위

[Ubuntu ARM64 가상 장비와 x86-64 컨테이너의 복원 시험](ubuntu-ide-61.md)과 [.60에서 갱신한 설치본의 후속 복원 시험](transition-67.md)을 별도로 진행했습니다. 기관의 물리 장비 이전, 전원 장애, 최신 사본 유실, 외부 Google 로그인과 Classroom 연동, 실습실 IDE에 VSIX 설치는 시험하지 않았습니다. [출시 검토](../operations/commercial-readiness.md)에 따라 기관 실수업·외부 재배포와 판매는 보류합니다.
