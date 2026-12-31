# 기관 인수와 Ubuntu 진단판 시험

[설치 담당자용 절차](../operations/assisted-delivery.md) · [Mac 진단판 수업](assisted-update.md) · [이전 Ubuntu 시험](ubuntu-connection-update.md) · [시험 파일 정리](../operations/build-storage.md)

## 기록과 배포 파일 대조

저장소 루트에서 실행하세요. 이 검사는 게스트를 시작하지 않고 작업 사본과 설치본을 만들지 않습니다. 인수 도구만 있으면 [기관 담당자 확인 순서](../operations/assisted-delivery.md)를 사용하세요.

```bash
set -eu
media=$(cd ../output && pwd -P)
desk="$media/Autograde-Portal-Intake-6927bcf50145"
proof="$PWD/docs/testing/assets/seat173"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/build_assisted_delivery.py verify --media "$media" --desk "$desk"
vm=tests/isolated/classroom_vm/check_assisted_ubuntu.py
python3.12 -ISB "$vm" --media "$media" --cpu arm64 --output "$proof/pair" --verify
python3.12 -ISB "$vm" --media "$media" --cpu amd64 --output "$proof/x86" --verify
```

매체가 없으면 `proof`를 지정하고 두 기록 목록인 `SHA256SUMS`와 `source.sha256`만 대조할 수 있습니다. 파일이 바뀌면 해당 기록을 검증 완료로 쓰지 마세요. 개발본의 [성적표 복원 시험](gradebook-recovery.md)과 이 기관 검토판의 소스는 구분합니다.

## 인수 절차

표준판과 Google 연동판 각각에서 처음 설치와 같은 서버 갱신 준비를 실행했습니다. 임시 승인자 키로 서명한 같은 목록을 사용했고 개인키는 서명 직후 지웠습니다. 실제 발행자 키를 입력하거나 서명된 주문을 보관하지 않았습니다.

| 환경 | 동작과 결과 | 기록 |
| --- | --- | --- |
| Apple Silicon Mac | 안내서에 표시된 명령 실행, 네 조합 준비 완료 | [시험 기록](assets/seat173/intake-macos.json) |
| Ubuntu 24.04 ARM64 | 오프라인 컨테이너에서 동일한 네 조합 준비 완료 | [시험 기록](assets/seat173/intake-arm64.json) |
| Ubuntu 24.04 AMD64 | Apple Silicon의 AMD64 컨테이너에서 동일한 네 조합 준비 완료 | [시험 기록](assets/seat173/intake-amd64.json) |
| Chrome | 화면·테마·작업·설치판 64개 조합, 키보드 탐색, 선택 항목 인쇄, 외부 요청 0건. JavaScript 없이 동작 | [시험 기록](assets/seat173/intake-guide.json) · [휴대폰](assets/seat173/intake-390.png) · [PC](assets/seat173/intake-1366.png) |
| 자동 시험 | 전달·진단·복원·기존 설치판·정리 기능 1,676건 통과. AMD64 기록 수정 후 관련 146건, 진단 추가 후 153건 통과. 중복 시험 포함, 건너뜀 0건 | [처음 시험](assets/seat173/verified-tests.json) · [기록 재검사](assets/seat173/receipt-tests.json) · [진단 시험](assets/seat173/diagnostic-tests.json) |

세 환경에서 틀린 발행자 지문과 기존 출력 경로는 거절됐고 전달 파일은 유지됐습니다. 처음 설치 준비는 표준판 499개, Google 연동판 500개를 확인했습니다. 갱신 준비는 각각 설치 ZIP 한 개와 진단판 파일 네 개를 확인했습니다. 이 시험에서는 수업 서버를 시작하지 않았습니다. 시험 후 작업 파일을 정리했습니다.

## Ubuntu 갱신과 복구

별도 가상 서버에서 `7b9bba1fb0d4` 수업을 진단판 도구로 `6927bcf50145`까지 갱신했습니다. 재제출 후 직전 판 복귀와 전환 중단 복구까지 검증했습니다. [기존 시험](ubuntu-connection-update.md)의 서버 ZIP은 유지하고 게스트 시험 코드와 진단 도구만 교체했습니다.

| Ubuntu 24.04 | 표준판 | Google 연동판 | 결과 재사용 |
| --- | --- | --- | --- |
| ARM64 가상화 | [수업·전환](assets/seat173/pair/standard/summary.json) | [수업·전환](assets/seat173/pair/google/summary.json) | [재부팅 없이 대조](assets/seat173/pair-reuse.json) |
| AMD64 에뮬레이션 | [수업·전환](assets/seat173/x86/standard/summary.json) | [수업·전환](assets/seat173/x86/google/summary.json) | [재부팅 없이 대조](assets/seat173/x86-reuse.json) |

- HTTPS, Nginx, Next.js와 실제 채점 작업자 2개를 사용했습니다. 합성 학생 2명이 재제출한 뒤 각 학생의 최신 점수는 60점·100점, 이전 최고점은 100점·60점입니다. 결과 조회, 파일 권한, 동의 철회, 보고서·PDF, 점수 내보내기를 점검했습니다.
- 갱신과 복귀 모두 최신 백업이 아니면 `UPD-BACKUP-STALE`로 중단합니다. 설치 소스를 옮긴 직후 전환 프로세스를 중단했습니다. 조회용 `upgrade-plan`이 기록을 수정하지 않고 `UPD-RECOVER`와 `recovery_required`를 반환한 뒤 실제 복구를 실행했습니다.
- ARM64 시험은 [준비 디스크와 두 사본](assets/seat173/pair/result.json)의 논리 파일 합계 52,125,708,863바이트를 정리했습니다. AMD64는 표준판과 Google 연동판의 성공 사본 2개, Google 연동판의 과거 실패 사본 2개까지 호스트 작업 파일 총 954,515,194바이트를 정리했습니다. 희소 파일과 공유 블록이 있어 실제 디스크 여유 공간의 증가량과 다릅니다.

### AMD64 한글 기록 재검사

표준판에서 갱신·직전 판 복귀와 중단 복구를 완료하고 임시 사본을 정리한 직후, 검증기가 한글 진단문을 유니코드 이스케이프 문자열로 재직렬화해 UTF-8로 쓴 원본 기록과 다르게 판단했습니다. 저장한 두 파일은 그대로 유지하고 진단판의 호스트 비교기만 기록 작성기와 같은 표기를 사용하도록 수정했습니다. 표준판의 재부팅 없이 두 파일을 그대로 재검증한 뒤 Google판을 시작했습니다. 게스트 보고서의 표기와 해시 검사는 변경하지 않았습니다. 다른 표기의 복사본, 진단문·해시 변경, 정리 상태 불일치가 여전히 거부되는지 시험했습니다.

### Google 연동판의 서비스 확인 보류 이력

[AMD64 첫 실행](assets/seat173/initial-amd64-google.json)에서 갱신 후 데이터·설정·설치 파일과 Google 모듈을 대조한 다음 `deploy.py check`가 정상 종료하지 않았습니다. 해당 시험은 실패로 보존했습니다. 게스트 내부의 여유 공간은 13,079MiB였습니다. 실패 분류에는 어느 HTTP 항목이 실패했는지 남아 있지 않아 원인은 미확인입니다. [설치 담당자 점검 순서](../operations/assisted-update.md#갱신은-끝났지만-서비스-점검이-실패할-때)를 보강했습니다. 내부·HTTPS 검사와 로그인, 정적 자산, API 경로에 대한 개발용 단위 시험 20건은 별도로 통과했습니다.

[두 번째 실행](assets/seat173/second-amd64-google.json)에서 동일한 입력으로 다시 설치하던 중 이전 판의 `install` 단계에서 중단됐습니다. 어느 하위 작업이 실패했는지는 확인하지 못했습니다. 두 차례 모두 입력 지문·실패 단계·종료 상태와 여유 공간 등을 기록하고 원본 로그는 남기지 않았습니다. 마지막 시험에서는 Google 연동판 AMD64 시험 클라이언트의 실패 분기에만 명령 이름, 종료 코드와 정해 둔 오류 항목을 기록하도록 추가했습니다. 원본 응답은 전송하지 않으며 검사 횟수·제한 시간·서버 입력과 통과 기준을 변경하지 않았습니다. 실제 입력 지문은 각 결과에서 대조합니다. 이전 실패 사본을 정리할 때만 정확히 이 진단 추가 전후 두 지문을 호환합니다.

표준판 기록을 재사용했고 Google 연동판은 세 번째에 갱신·복귀·중단 후 복구까지 통과했습니다. 재실행은 원인 해결을 증명하지 않습니다. 물리 Ubuntu AMD64 장비에서 처음부터 여러 차례 성공하고 실제 기관 환경에서 재현 여부를 확인하기 전에는 운영 배포를 보류합니다.

## 변경 후 재시험

새 인수 안내서만 검사하려면 Chrome과 Playwright가 있는 개발용 Mac에서 이 명령을 실행합니다. 추가 캡처를 저장하지 않습니다.

```bash
set -eu
media=$(cd ../output && pwd -P)
desk="$media/Autograde-Portal-Intake-6927bcf50145"
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_assisted_intake_guide.py \
  --media "$media" --desk "$desk"
```

인수 명령이 바뀌면 같은 셸에서 아래 단계를 추가합니다. Ubuntu 시험에는 Docker와 검증된 기본 이미지가 필요합니다. 빈 컨테이너에서 Python·OpenSSH를 준비할 때만 패키지 네트워크를 사용합니다. 실제 인수에는 네트워크와 호스트 디렉터리를 연결하지 않습니다.

```bash
for arch in macos arm64 amd64; do
  python3.12 -ISB tests/isolated/check_assisted_handoff.py \
    --arch "$arch" --media "$media" --desk "$desk" || exit 1
done
```

게스트나 갱신·복구 코드가 바뀌었을 때는 시험용 Mac에서 승인한 오프라인 입력과 해당 버전의 도구를 사용합니다. [이전 시험의 준비 조건](ubuntu-connection-update.md#변경-후-재시험)을 확인한 뒤 한 번에 한 환경만 시작합니다. 출력은 보관한 증거 경로와 분리합니다.

```bash
set -eu
umask 077
run=$(mktemp -d "$PWD/build/seat-assisted.XXXXXXXX")
printf '%s\n' "$run"
media=$(cd ../output && pwd -P)
vm=tests/isolated/classroom_vm/check_assisted_ubuntu.py
python3.12 -ISB "$vm" --media "$media" --cpu arm64 --output "$run/pair" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
python3.12 -ISB "$vm" --media "$media" --cpu amd64 --output "$run/x86" \
  --node "$PWD/build/field82/node-v24.18.0-linux-x64.tar.gz" \
  --work "$PWD/build/fresh80-amd/builder3"
```

중단 시 같은 시험이 실행 중인지 먼저 확인합니다. ARM64 준비가 끝난 경우 표시된 `Prepared · --resume` 지문과 처음 사용한 경로를 보존하세요. 같은 ARM64 명령에서 `--node`와 파일 경로를 `--resume`과 그 지문으로 바꿉니다. AMD64는 처음 사용한 명령과 경로를 그대로 씁니다. 성공한 판은 재사용합니다. 진단 자료는 삭제하거나 다른 시험과 섞지 않습니다.

## 운영 전 확인

실제 기관의 승인된 서명과 인수, 물리 Ubuntu 장비의 장애·전원 차단, 학교망·인증서·Google 계정 및 학생 IDE의 교대 시험은 별도입니다. Google 연동 동작에는 모의 제공자를 썼습니다. Ubuntu 진단판 갱신 시험은 모든 장비에서의 최초 설치 안정성 또는 [이전 AMD64 재시험 경위](ubuntu-connection-update.md#amd64-재시험-경위)의 원인 해소를 보장하지 않습니다.
