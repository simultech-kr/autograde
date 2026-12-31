# Ubuntu 첫 수업판 인수 도구 검증

[기관 담당자 안내](../operations/first-class-intake.md) · [임시 웹 빌드 확인](first-class-build-check.md) · [장비와 파일 선택](assets/seat155/installation.png) · [휴대폰 화면](assets/seat155/mobile.png) · [현장 점검표](assets/seat155/acceptance.png) · [서버 설치·복원 시험](first-class-ubuntu.md)

2026년 12월 29일, 검토판 `7b9bba1fb0d4`을 대상으로 공급사 원본과 기관에 전달할 독립 도구를 시험했습니다. **실제로 납품할 ZIP에는 서명하지 않았습니다.** 발행자 키가 준비된 후 기관이 받은 매체로 별도 인수 시험이 필요합니다.

## 어떤 파일을 확인했나

| 대상 | 결과 |
| --- | --- |
| [독립 도구 폴더](assets/seat155/kit.json) | 총 364,469바이트입니다. 준비·수령·설치 대조와 복구에 필요한 열두 파일 및 지문 목록을 포함합니다. 채점기와 서버 ZIP을 복제하지 않습니다. |
| [최종 점검기와 복구 준비](assets/seat155/recovery-prerequisites.json) | 설치 계정에 장비 식별 파일을 읽을 권한이 없으면 차단했습니다. 시험 VM에서 접근 권한을 복원한 뒤 최소 구성은 시스템 버스 항목만 차단했고 D-Bus가 있는 서버는 17개 항목을 모두 통과했습니다. 두 VM에서 식별값과 그 지문이 결과에 없는지도 검사했습니다. |
| [시스템 버스 단독 진단의 최초 기록](assets/seat155/system-bus.json) | Ubuntu 24.04 AMD64 가상 서버 두 대에서 서버 식별 항목 추가 전의 점검기를 실행했습니다. D-Bus가 없는 서버는 16개 중 해당 항목만 차단했고, 서비스가 준비된 서버는 모두 통과했습니다. |
| 서버 ZIP 구성 | 표준판·Google 연동판 각각 AMD64와 ARM64로 생성했습니다. 네 조합을 메모리에서 한 번에 하나씩 조립해 배포 목록과 대조했습니다. ZIP 안의 24개 파일을 각각 읽어 설치 확인 도구의 지문과 대조했습니다. |
| 설치 프로그램 | 각 서버 원본 목록 480개와 배포용 Python 패키지 308개를 대조했습니다. 설치 확인은 운영 DB, 학생 파일, 로그인 정보, 기관 설정을 내보내지 않습니다. 웹 빌드·사용 중인 채점기·교내망 연결은 현장에서 별도 확인합니다. |
| [서명 수령 시험](assets/seat155/signed-intake.json) | 관련 회귀 시험 308건을 통과했습니다. 작은 합성 매체에 임시 키로 서명해 실제 명령을 실행했습니다. 서명 누락, 엉뚱한 발행자·CPU, 변경된 ZIP·설치 모듈, 경로 바꿔치기, 중복 옵션과 기존 출력 경로를 거부했습니다. |
| [브라우저 시험](assets/seat155/intake-final.json) | Chrome 159의 375px·1366px와 밝은·어두운 테마, 4개 설치 조합에서 총 16회 왕복했습니다. CPU·판 선택 유지, 가로 넘침, 복사 권한이 없는 경우, 인쇄 상태와 입력 변경 시 초기화를 확인했습니다. |
| 점검표 오입력 | 합성 설치 기록의 지문·설치판·CPU·시간·필드 오류, 다른 단계의 기록과 큰 파일 등 14건을 거부했습니다. 비교가 실패하면 체크와 점검표 인쇄가 잠깁니다. 파일은 브라우저에서 읽고 네트워크로 전송하지 않습니다. |
| [Git 번들 대조](assets/seat155/snapshot.json) | 관련 시험 49건을 통과했습니다. 보관된 배포 소스의 설치 입력 477개·빌드 입력 19개를 파일별로 확인했습니다. Git의 임시 저장소에서 검사하며 보관한 프로그램은 실행하지 않습니다. |

**기록의 한계** · `installed.json`은 수령 도구가 출력한 서명 없는 점검 결과입니다. 화면은 기관 담당자가 입력한 발행자 지문과 보고서의 판·배포 목록·설치 지문을 비교합니다. 이 파일만으로 서버의 무결성이나 수업 운영 자격을 증명할 수 없습니다. 담당자가 장비에서 직접 원본 서명과 설치 코드를 확인하고 시험 결과를 기록해야 합니다.

## 기록만 대조

저장소 루트에서 실행합니다. 새 배포 파일을 만들지 않습니다.

```bash
set -eu
proof=docs/testing/assets/seat155
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_current_portal_records.py
```

## 원본 매체가 있을 때

이 명령은 현재 작업 중인 저장소를 배포판으로 간주하지 않습니다. 보관한 원본 Git 커밋의 모든 파일을 다시 확인합니다. 저장소의 `README.md`는 이 판을 만든 뒤 새로 작성한 인수 절차를 가리킵니다.

```bash
set -eu
media=$(cd ../output && pwd -P)
r=7b9bba1fb0d4
python3.12 -ISB scripts/check_portal_snapshot.py --candidate "$media/Autograde-Portal-Review-$r/candidate"
python3.12 -ISB scripts/build_first_class_intake.py --media "$media" --verify "$media/Autograde-Ubuntu-Intake-$r"
```

## 수령 안내나 점검표를 변경한 경우

안내 도구를 새로 만들려면 [공급사 준비 절차](../operations/first-class-intake.md#공급사에서-안내-도구-준비)를 따릅니다. 검증팀은 해당 폴더와 같은 판의 설치 원본이 있는 작업 PC에서 아래 명령을 실행합니다. Chrome 및 Python Playwright가 필요합니다. 실물 장비 설치와 외부 인증은 실행하지 않습니다.

```bash
set -eu
umask 077
media=$(cd ../output && pwd -P)
run=$(mktemp -d "$PWD/build/first-desk.XXXXXXXX")
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_first_class_it.py --media "$media" --output "$run/inspection"
```

`summary.json`의 `passed`와 `scratch_removed`를 확인합니다. 새 점검표 생성이나 검증에는 승인된 서명 키를 사용할 필요가 없습니다.

## 복구 준비 점검기 재시험

전용 설치 계정으로 `systemctl show`를 호출할 수 있어야 서비스가 정지한 시점을 확인하고 안전하게 복구할 수 있습니다. 새 점검기는 이 조건을 설치 전에 확인합니다. 시스템 버스에 연결할 수 없거나 응답이 모호하면 수령 준비를 중단합니다. 이 시험에는 설치 ZIP이나 서명이 필요하지 않습니다.

개발용 Apple Silicon Mac의 검증된 [x86 시험 환경](ubuntu-course-readiness.md#변경한-범위만-다시-시험)에서만 실행합니다. 아래 두 경로는 이 작업 PC의 기존 입력입니다. 빌더와 Node 지문을 확인하며, 시험용 베이스 이미지 한 개에만 Ubuntu 저장소의 `dbus`를 설치합니다. 시험 VM은 한 번에 한 대만 켜고 `lo`만 사용합니다. 실행 중인 다른 VM 시험이 끝난 뒤 진행하세요.

```bash
set -eu
umask 077
media=$(cd ../output && pwd -P)
python3.12 -ISB tests/isolated/classroom_vm/check_first_class_bus.py \
  --media "$media" --output "$PWD/build/first-class-bus" \
  --work "$PWD/build/fresh80-amd/builder3" --node "$PWD/build/field82/node-v24.18.0-linux-x64.tar.gz"
```

최초 시스템 버스 시험의 임시 파일 114,760,406바이트와 서버 식별 정보 점검을 추가한 재시험의 임시 파일 114,780,886바이트를 자동 정리했습니다. `summary.json`에 `scratch_removed=true`와 `blocked`, `pass`가 각각 한 번씩 있어야 합니다. 같은 경로로 실행하면 성공 기록을 재검사하며 VM을 다시 만들지 않습니다. 재시험이 필요한 경우 실패 경로를 그대로 사용하세요. [설치·복구 전체 시험](first-class-x86.md)과 이 진단 결과는 별도입니다.
