# R10.49.63 · 수업 서버 교체와 최종 백업 검증

[기존 서버 갱신](../operations/lookup-update-63.md) · [원본과 대조해 복원](../operations/lookup-replacement-63.md) · [장비 반납 전 최종 백업](../operations/final-backup-63.md) · [검사 기록](assets/lookup88/release.json)

**내부 시험망에서 합성 자료로 확인한 범위입니다.** Apple Silicon Mac 한 대에서 원본을 중지하고 격리한 뒤 같은 경로에 새로 설치했습니다. 별도 실물 장비로 이동하거나 외부 Google 계정과 학교망을 사용하지 않았습니다. ZIP은 미서명이며 학생 배포용으로 사용할 수 없습니다.

| 상황 | 확인한 내용 | 근거 |
| --- | --- | --- |
| 중지한 원본에 접근 가능 | .62에서 .63으로 갱신해 만든 백업을 새 .63 설치에 복원했습니다. 원본 자료와 대조한 뒤 재제출, MFA 로그인, 기존 IDE 세션 무효화, 교수자의 운영 권한 제한을 확인했습니다. | [표준](assets/lookup88/mac-standard.json) · [Google](assets/lookup88/mac-google.json) |
| 원본 장비를 반납할 예정 | 원본과 백업을 대조해 최종 기록을 먼저 만들었습니다. 이후 원본을 읽지 못하게 하고 복사본의 지문과 독립 대장을 대조해 복원 연습과 실제 복원을 마쳤습니다. | [표준](assets/lookup88/detached-standard.json) · [Google](assets/lookup88/detached-google.json) |
| Ubuntu 24.04 ARM64 가상 머신 | 두 판 모두 .62 → .63 → .62 순으로 시험했습니다. 갱신 중단, CSS 누락 복구, 오래된 백업과 잘못된 지문 차단, 정상 종료 4회를 확인했습니다. | [표준](assets/lookup88/arm-standard.json) · [Google](assets/lookup88/arm-google.json) · [재검사](assets/lookup88/arm-verified.json) |
| Ubuntu 24.04 x86-64 가상 머신 | 두 판을 각각 갱신하고 복귀했습니다. 표준판은 첫 갱신이 중단됐고 별도 재시험에서 .62 → .63 → .62 전환을 마쳤습니다. | [6개 구성](assets/lookup88/matrix.json) · [첫 중단](assets/lookup89/vm-incomplete.json) · [표준판 재시험](assets/lookup91/standard.json) · [표준판 재검사](assets/lookup91/verified.json) · [Google 구성](assets/lookup92/google.json) · [재검사](assets/lookup92/verified.json) |

### 제출과 성적

세 차례 제출한 점수는 **60점 → 100점 → 60점**이었습니다. 마지막 제출 뒤에는 최신 점수 60점과 이전 최고점 100점이 구분됐습니다. IDE 방식으로 보낸 두 답안은 각각의 접수번호로 조회됐고, 과거 요청을 다시 조회해도 제출 수와 최신 순서가 유지됐습니다. 없는 요청은 빈 결과로 처리했습니다. Mac에서는 복원 뒤, Ubuntu ARM64에서는 .62로 복귀한 뒤에도 원래 접수번호가 유지됐습니다. IDE 요청은 시험 클라이언트로 재현했습니다. [실제 편집기 시험](ide-receipt-86.md)의 범위는 별도로 확인하세요.

Ubuntu ARM64에서 분반 메뉴, 성적 필터 유지, 학생 화면의 돌아가기와 Next.js 경로 두 개를 HTTP로 확인했습니다. 브라우저 화면 비교와 실물 학생 좌석 시험은 별도입니다. [비정상 기록 140건](assets/lookup88/arm-rejected.json)을 모두 거부했고 가상 디스크 정리 후 원시 결과로 판정을 재검사했습니다.

### Ubuntu x86-64 표준판 재시험

첫 중단을 조사하기 위해 [실행 단계 관찰 코드](../../tests/isolated/classroom_vm/lookup_apply_probe.py)를 시험기에 붙이고 새 가상 머신에서 같은 배포본을 다시 적용했습니다. QEMU TCG, 가상 CPU 2개, Ubuntu 24.04, Node.js 24.18.0 조건에서 [갱신 적용](assets/lookup91/apply.json)에 929초가 걸렸습니다. 이 시간은 에뮬레이션에서 갱신 명령 한 번을 관찰한 값입니다. 실물 장비의 작업 시간은 별도로 측정해야 합니다.

.62에서 60점과 100점을 받은 뒤 .63으로 갱신해 60점으로 재제출했습니다. [접수와 복귀 기록](assets/lookup91/standard.json)에서 서로 다른 IDE 제출 두 건의 접수번호, 이전 요청 재조회, 최신·최고 점수, 제출 원본 세 건과 학기 CSV를 확인했습니다. .62로 프로그램만 되돌린 후 자료·초안·MFA와 백업을 다시 확인했습니다. 이 시험에서는 화면 비교, 강제 중단 복구, 외부 Google 계정과 실제 학생 PC를 검사하지 않았습니다. 첫 오류는 재현되지 않았고 원인은 미확인입니다.

개발팀은 시험에 사용한 입력 원본과 기존 결과를 보관한 장비에서 아래처럼 결과를 다시 검사할 수 있습니다. 입력 보관소와 결과 경로를 실제 위치로 바꾸세요. `--verify`는 새 게스트를 시작하지 않습니다.

```sh
python3.12 -ISB tests/isolated/classroom_vm/lookup_amd64_trace.py \
  --media "$(cd ../output && pwd)" --edition standard \
  --output "$PWD/build/lookup89/trace-standard" --verify
```

[결과 지문](assets/lookup91/SHA256SUMS) · [프로그램 전환 중 중단 시 점검](../operations/switch-check-63.md)

### Ubuntu x86-64 Google 구성

같은 가상 머신 사양에서 Google 구성을 별도로 설치했습니다. [갱신 적용](assets/lookup92/apply.json)에 908초가 걸렸습니다. [결과](assets/lookup92/google.json)에서 .62의 60점과 100점, .63에서 재제출한 60점과 이전 최고 100점, 제출 원본 세 건을 확인했습니다. .62로 프로그램을 되돌린 뒤 MFA, 개인 자료, 작성 중인 초안과 점수도 확인했습니다. 격리된 시험망에서 합성 계정을 사용했습니다. 실제 Google 계정과 학교의 외부 접속은 검증하지 않았습니다.

입력 74개를 다시 대조했습니다. 위 재검사 명령의 `--edition standard`를 `--edition google`로, 출력 폴더 이름 `trace-standard`를 `trace-google`로 바꾸면 [기존 기록](assets/lookup92/verified.json)을 검사할 수 있습니다. [결과 지문](assets/lookup92/SHA256SUMS)

### 원본 반납 전에

최종 기록을 만든 뒤 원본에 새 제출이나 권한 변경이 발생하면 기록을 다시 만들어야 합니다. 원본이 사라진 뒤에는 그 시점의 최신 상태를 검증할 수 없습니다. 복원 결과에서도 `latest_data_compared=false`와 `access_review_required=true`를 유지합니다. **원본 대조 기록 없이 장비를 이미 반납했다면 이 절차를 중단하세요.**

두 판 각각 잘못된 백업 지문, 백업 이후 변경, 기존 기록 재사용, 잘못된 기록 지문, 보관 내역 변경, 잘못된 승인값, 중복 복원 등 7건을 거부했습니다. 사본 검사에서도 기록 손상·대장 불일치·백업 손상과 정상 사본을 구별했습니다. 복원 후 기존 IDE 세션은 다시 인증해야 합니다. 접근 권한과 파기·철회 내역은 담당자가 재검토합니다.

## 인수 전 ZIP 네 개 검사

개발 저장소가 없는 전산 담당자는 [독립 검증기](../operations/admin-receiving-63.md)를 사용하세요. 서버 갱신에는 한 개, 원본과 대조해 복원할 때는 세 개, 장비 반납 전에는 네 개를 선택합니다. 아래 명령은 개발팀의 네 파일 대조용입니다.

기관 전산 담당자가 신뢰할 수 있는 소스 사본에서 검사합니다. 예시는 Ubuntu x86-64 표준판입니다. `media` 아래 세 폴더에 각 폴더 이름과 같은 .63 ZIP을 하나씩 두고, `previous`에는 원본 장비에 맞는 .62 통합 ZIP 또는 그 안의 `server/Autograde-Compact-…zip` 한 개를 지정합니다. 원본이 있다면 복사할 필요가 없습니다.

```sh
set -eu
media="$(cd ../output && pwd -P)"
previous="$media/Autograde-Classroom-R10.49.62/Autograde-Classroom-R10.49.62-standard-ubuntu-amd64.zip"
python3.12 -ISB scripts/check_lookup_handoff.py --media "$media" \
  --previous "$previous" --edition standard --target ubuntu-amd64
```

| .63 ZIP의 폴더명 | 사용할 때 |
| --- | --- |
| `Autograde-Portal-Update-R10.49.63` | .62 갱신 및 .63 설치 파일 재구성 |
| `Autograde-Replacement-R10.49.63` | 같은 OS·CPU·로그인 방식의 교체 장비 준비 |
| `Autograde-Continuity-R10.49.63` | 반납 전에 최종 기록 발급, 사본 대조 및 분리 후 복원 |

`--target`은 `ubuntu-amd64`, `ubuntu-arm64`, `macos-arm64` 중 하나입니다. `--edition`은 `standard` 또는 `google`입니다. 기존 경로와 설치 ID를 유지합니다. 파일 네 개를 읽기 전용으로 대조하며, 파일을 압축 해제하거나 설치 프로그램을 호출하지 않습니다. 종료 코드 0과 `checked=true`, 대상 장비와 로그인 방식, 네 파일의 지문을 확인합니다. 별도 신뢰 경로로 받은 대장과도 대조하세요. 지문이 일치해도 서명, 발행자 신원, 실제 설치나 복원 성공은 확인되지 않습니다.

**검사 결과**는 [원본별 지문과 바이트 수](assets/lookup88/release.json)에 있습니다. Ubuntu 통합 ZIP과 Mac Compact ZIP으로 각각 확인했습니다. [변조·경로 검사](assets/lookup88/handoff-tests.json)는 잘못된 판, 절단, 같은 길이의 변조, 링크와 일반 파일이 아닌 입력을 다룹니다.

## 개발팀 재현 절차

원본 보관소를 갖춘 별도 시험 장비에서만 수행합니다. Apple Silicon Mac, 일반 계정, Python 3.12 시험 환경, Node.js 26.13.0, npm 11.20.0, Git, Nginx, 로컬 Docker와 기존 ARM64 채점 이미지를 사용했습니다. .62를 재현하기 위해 .61 서버, .62 교체 도구와 .62 갱신 ZIP도 필요합니다. [기존 시험 환경](lookup-update-63.md)을 확인하세요. Node.js 25가 먼저 선택되면 임시 설치 사본을 만들기 전에 두 시험 모두 중단합니다.

```sh
set -eu
media="$(cd ../output && pwd -P)"
run="$(mktemp -d /private/tmp/ag63.XXXXXX)"
py="$PWD/.cache/asgi-acceptance/bin/python"
helper="$media/Autograde-Replacement-R10.49.63"
final="$media/Autograde-Continuity-R10.49.63"
"$py" -ISB scripts/build_lookup_replacement.py --media "$media" --output "$helper" --check
"$py" -ISB scripts/build_lookup_continuity.py --media "$media" --output "$final" --check
"$py" -ISB scripts/check_lookup_replacement.py --media "$media" --kit "$helper" --output "$run/kits"
"$py" -IB tests/isolated/check_recovery_checklist.py --release 63 --media "$media" \
  --tool "$final" --output "$run/screen"
for mode in recovery continuity
do
  for edition in standard google
  do
    "$py" -IB "tests/isolated/check_mac_lookup_$mode.py" --media "$media" \
      --replacement "$helper" --edition "$edition" --output "$run/$mode-$edition"
  done
done
```

.62 통합 ZIP과 내부 Compact ZIP 두 형식에 대해 운영체제·CPU 3종과 로그인 방식 2종을 조합했습니다. 12번 모두 .63 설치본과 Setup·Operate 도구가 일치했고 잘못된 입력 등 48건은 중단됐습니다. 한 구성의 검증과 정리 후 다음 구성을 시작했습니다.

[교체 안내](assets/lookup88/page.json)는 8개 화면 조건과 링크 9개를 검사했습니다. [최종 확인표](assets/lookup88/checklist.json)는 Chrome 오프라인에서 너비 320·375·768·1024·1366px, 밝은 테마와 어두운 테마, 키보드 이동, 12개 항목의 선택과 초기화, A4 한 장 출력을 확인했습니다. [데스크톱](assets/lookup88/checklist-1366-light.png) · [모바일](assets/lookup88/checklist-375-dark.png)

별도 Ubuntu ARM64 시험은 [가상 머신 준비](../../tests/isolated/classroom_vm/FIRST_CLASS.md)를 마친 뒤 같은 터미널에서 실행합니다. `node`는 준비된 Linux ARM64용 Node.js 26.15.1 원본 경로입니다. `--verify`는 기존 결과를 읽기만 합니다.

```sh
node="$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
vm=tests/isolated/classroom_vm
"$py" -ISB "$vm/ide_rehearsal.py" "$run/arm" --release 63 --media "$media" --node "$node"
"$py" -ISB "$vm/ide_rehearsal.py" "$run/arm" --release 63 --media "$media" --verify
```

**자동 시험 460건**은 [갱신·판정 209건](assets/lookup88/cases.json), [도구 133건](assets/lookup88/tools.json), [판별·복원 26건](assets/lookup88/continuity.json), [백업 기록 78건](assets/lookup88/backup.json), [인수 검사 14건](assets/lookup88/handoff-tests.json)입니다. 가상 머신의 비정상 기록과 실제 흐름 시험은 이 수에 더하지 않았습니다.

[묶음별 재실행](../operations/build-storage.md#개발팀에서-같은-시험을-반복할-때)으로 동일한 460건을 다시 확인했습니다. [정리 동작 11건](assets/lookup88-batch/retention.json)을 더하면 중복 없는 자동 시험은 471건입니다. [재실행 결과](assets/lookup88-batch/repeat.json)와 [검사 기록의 지문](assets/lookup88-batch/SHA256SUMS)을 함께 보관했습니다.

[시험 소스 지문](assets/lookup88/sources.json) · [기록 대조 목록](assets/lookup88/SHA256SUMS) · [자동 정리 내역](assets/lookup88/storage.json) · [출시 전 조건](../operations/commercial-readiness.md)
