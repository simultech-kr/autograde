# Ubuntu 재부팅과 현장 인수 점검

[전산 담당자용 절차](../operations/ubuntu-reboot-check.md) · [검사 대상과 파일 지문](assets/seat124/SHA256SUMS) · [재부팅 직후 자동 시작](ubuntu-boot.md)

## 확인 결과

[서버 시험 기록](assets/seat124/server/summary.json) · [PC 화면](assets/seat124/screen/review-1366.png) · [휴대폰 너비](assets/seat124/screen/review-390.png) · [브라우저 검사](assets/seat124/screen/summary.json)

`6e6e9655ee88` 표준판을 Ubuntu 24.04 ARM64 가상 서버에 설치했습니다. 로그인하지 않은 상태에서 포털과 API가 열리고, 합성 학생의 첫 답안 60점과 재제출 100점, 이전 최고점 60점, 제출 ID와 내려받은 두 파일의 지문이 일치했습니다. 호출은 실제 HTTPS API를 사용했습니다. IDE 화면과 물리 좌석에서 직접 제출하는 시험은 포함하지 않습니다.

1. 같은 부팅의 기록으로 검사하면 `after`를 거절하고 이전 상태를 유지했습니다. 재부팅 시 가상 시계가 약 56초 늦어 자동 시작 서비스가 기록 시각을 기다렸습니다. 이때 포트가 열리지 않았고 이후 설치 계정 로그인 전에 포털과 API 응답을 받았습니다.
2. 현재 배포용 서버 점검기와 PC 점검기를 가상 서버 안에서 부팅 전후 각각 실행했습니다. 서버 경로 16개와 익명 HTTPS 검사 10개가 정상입니다. 하루짜리 시험 인증서는 의도대로 만료 임박 경고와 종료 코드 2를 반환했습니다. 기관에서는 만료 알림을 해결한 뒤 다시 확인하세요.
3. 전용 서비스의 Next.js 장애 후 복구와 정상 종료, 독립 실행한 프록시 유지와 수동 운영 복귀를 확인했습니다. 전용 서비스가 기존 프록시의 설정이나 프로세스 번호를 변경하지 않았습니다.
4. ZIP에 든 화면을 별도 Chrome 세션에서 열어 320·390·768·1366px 너비로 확인했습니다. 비공개 상태 파일, 다른 점검 번호, 잘못된 시각이나 누락된 경로 등 18가지 오류를 거부했습니다. 교체 후 다시 선택, 새로고침 시 초기화, A4 인쇄 1쪽, 외부 요청 0건을 확인했습니다.
5. [회귀시험 997건](assets/seat124/regression.json)은 단위 시험 995건과 로컬 HTTPS 통합시험 2건입니다. 첫 시도는 macOS 문서 폴더의 상위 디렉터리 열기 제한으로 중단됐습니다. 시험 전용 임시 경로에서 다시 실행해 모두 통과했습니다. 운영체제의 권한·보호 설정은 바꾸지 않았습니다.

### Intel·AMD 서버용 실행 경로

[Ubuntu x86-64 부팅 기록](assets/seat124/x86/summary.json)과 [두 번의 종료 증빙](assets/seat124/x86/console.json)은 ARM64 호스트의 QEMU 소프트웨어 에뮬레이션에서 얻었습니다. 실제 Ubuntu x86-64 커널과 systemd 255, Docker 29.1.3, Node.js 24.18.0을 사용했습니다. 검토한 표준판 ZIP과 AMD64 채점 이미지를 사용해 새로 설치했습니다. 설치 명령 재실행과 관리자 초기화, 전용 프록시 등록, 두 부팅 각각의 내부 8개·HTTPS 8개, 첫 제출 60점, 로그인 전 자동 기동, 재제출 100점과 이전 최고점, 정상 종료가 통과했습니다.

이 시험은 시스템 D-Bus가 없는 최소 설치에서 자동 시작 도구와 제출 과정을 확인합니다. 새 전후 기록 CLI와 좌석 점검기를 설치판에 함께 연결한 시험은 ARM64에서 수행했습니다. x86-64의 새 CLI는 단위 시험으로 검증했습니다. TCG에서 측정한 시간으로 실제 Intel·AMD 하드웨어의 부하나 복구 시간을 예측하지 마세요.

## 보관량과 자동 정리

두 차례의 ARM64 시험은 각각 전용 디스크 한 개로 두 번 부팅하고 이전 판의 디스크가 정리된 뒤 다음 시험을 시작했습니다. [정리 직전 파일 할당량](assets/seat124/intermediate.json)은 각각 약 5.38GiB와 7.38GiB입니다. 준비용 디스크를 따로 복제하지 않았습니다. 이 합계는 동시 최대 사용량이나 디스크 여유 공간 증가량이 아닙니다. x86-64 시험은 호스트에 가상 디스크를 복제하지 않고 기존 빌더로 격리한 임시 컨테이너에서 실행했습니다. 검증을 마친 임시 입력 222,987,424바이트도 정리했습니다. 원본 ZIP·실패 원인 로그·검사 요약은 남기고 재검증이 끝난 시험용 디스크와 중복 빌드만 정리했습니다. 별도 [이전 시험의 중복 ZIP 2개](assets/seat124/storage.json)도 각 원본과 해당 모의 수업의 성공 기록을 대조했습니다.

## 어디까지 확인할 수 있나요?

- 서버에서 실행하는 `reboot_check.py`는 설치 계정의 `portal_boot.py check`를 실행합니다. 같은 장비·설치판·설정·사용자, 달라진 부팅 ID와 증가한 검사 시각, 서비스와 Docker, 내부 8개·서버 발신 HTTPS 8개를 전후에 확인합니다. 서비스 점검 도중 서버 시계가 뒤로 움직여 이전 기록보다 늦은 시각을 남길 수 없으면 결과를 발행하지 않습니다.
- 점검 PC용 `Autograde-Portal-Check.pyz`는 익명 HTTPS 검사입니다. 상태 4개, 교수자·학생 화면, 로그인·학생 세션 준비, JavaScript와 CSS를 확인합니다. [두 HTTPS 포트를 사용하는 통합시험](../../tests/integration/test_reboot_seat_check.py)에서 현재 익명 로그인 쿠키를 허용하고 예전 세션 쿠키를 거부합니다. 이 묶음은 구버전 로그인 정책을 사용한 과거 재현용 ZIP과 구분합니다.
- 결과 비교 화면은 두 서버 기록만 대조합니다. 담당자가 별도 좌석, 로그인 전 자동 시작, 기존 답안, 재제출과 이전 최고점을 직접 확인합니다. 실제 다른 좌석을 통한 접속이나 자동 시작 여부를 두 JSON만으로 판정할 수 없습니다.
- 부팅 식별자와 머신 지문은 복제된 VM 또는 임의로 편집한 기록에 대한 보안 증명이 아닙니다. 현장 상태 파일은 해당 서버에만 둡니다. 개발팀의 가상 서버 증빙에는 합성 장비의 일회성 부팅 식별자가 포함됩니다.
- 사용한 가상 서버는 루프백 전용입니다. 게스트의 시각은 호스트와 다를 수 있으며 부팅 사이의 시간차는 실제 소요 시간으로 해석할 수 없습니다. 실제 기관 DNS, 별도 학생 PC, 물리 서버 성능, 갑작스러운 전원 손실, 다른 장비에서의 복원, 실계정 Google 로그인·Classroom 및 배포자 서명은 현장에서 별도로 확인합니다.

## 기록만 대조

원본을 보관한 개발 PC에서 프로젝트 루트 기준으로 실행하세요. 운영 서비스에 접속하거나 VM을 만들지 않습니다. 새로 설치하지 않고 원본과 지문, 확인된 두 부팅의 순서·점수·종료, 화면과 정리 내역만 검사합니다.

```bash
media=$(cd ../output && pwd -P)
records="$PWD/docs/testing/assets/seat124"
kit="$media/Autograde-Ubuntu-Reboot-Check.zip"
vm=tests/isolated/classroom_vm
(cd "$records" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$records/source.sha256"
(cd "$media" && shasum -a 256 -c "$records/media.sha256")
python3.12 -ISB scripts/build_reboot_check.py --media "$media" --verify "$kit"
python3.12 -ISB "$vm/check_reboot_field.py" --media "$media" --verify "$records/server"
python3.12 -ISB "$vm/check_amd_boot.py" --media "$media" --output "$records/x86" --verify
python3.12 -ISB tests/isolated/check_reboot_screen.py --media "$media" --kit "$kit" \
  --receipt "$records/server" --verify "$records/screen"
```

## 변경 후 재시험

먼저 보관한 [이전 자동 시작 기록](ubuntu-boot.md#기록만-대조)을 대조합니다. 새 시험은 개인 개발 계정으로 실행합니다. 운영 서버에서 실행하지 마세요. 승인된 Ubuntu 기동 파일, 표준판·Google 연동판의 원본 ZIP 네 개와 현행 PC 진단기 코드를 재확인합니다. 새 ZIP은 기존 파일과 다른 위치에서 만듭니다.

```bash
umask 077
trial=$(mktemp -d "$PWD/build/reboot.XXXXXXXX")
new="$trial/Autograde-Ubuntu-Reboot-Check.zip"
python3.12 -ISB scripts/build_reboot_check.py --media "$media" --output "$new"
python3.12 -ISB scripts/build_reboot_check.py --media "$media" --verify "$new"
```

화면만 수정한 경우 다음 명령에서 `receipt="$records/server"`를 사용합니다. 서버 점검기 또는 좌석 진단기를 바꿨다면 새 부팅 기록부터 만듭니다. ARM64 재시험에는 Apple Silicon, 가상화 권한, 로컬 Docker, Swift와 검증한 Linux ARM64 Node.js 26.15.1 tar.gz 원본이 필요합니다. 준비 단계에서는 Ubuntu 패키지 저장소를 사용합니다. 서버 설치와 수업은 가상 서버 안에서 오프라인으로 진행합니다.

```bash
receipt="$trial/server"
python3.12 -ISB "$vm/check_reboot_field.py" --media "$media" --node "$ARM_NODE" --output "$trial/arm"
python3.12 -ISB "$vm/check_reboot_field.py" --media "$media" --verify "$trial/arm" --archive "$receipt"
```

브라우저 시험은 Playwright와 Chrome이 설치된 QA 환경에서 실행합니다. 새 브라우저 프로필을 사용하고 외부 연결을 차단합니다.

```bash
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_reboot_screen.py --media "$media" \
  --kit "$new" --receipt "$receipt" --output "$trial/screen"
```

`summary.json`에서 `passed`와 `scratch_removed`가 모두 참인지 확인하세요. 중단된 실행이나 사용 중인 경로는 보존합니다. 새 결과를 확정한 뒤 이번 시험에서 만든 중복 ZIP만 정리합니다. 원본 설치판과 기존 교실의 데이터는 건드리지 않습니다.


### x86-64 재시험이 필요한 경우

보관한 빌더와 두 원본 확인 기록의 로컬 파일 식별자까지 고정된 개발 장비 전용입니다. 새 개발 장비나 실물 서버에서는 기존 빌더의 식별자를 옮기지 마세요. 해당 서버에서 [현장 점검](../operations/ubuntu-reboot-check.md)을 실행합니다. 재현 명령은 VM 네트워크를 사용하지 않고 기존 이미지를 삭제하지 않습니다. 명령의 `trial`은 이번 시험을 위해 만든 새 폴더입니다.

```bash
python3.12 -ISB "$vm/check_amd_boot.py" --media "$media" \
  --work "$PWD/build/fresh80-amd/builder3" \
  --node "$PWD/build/field82/node-v24.18.0-linux-x64.tar.gz" --output "$trial/amd"
python3.12 -ISB "$vm/check_amd_boot.py" --media "$media" --verify \
  --output "$trial/amd" --archive "$trial/x86"
```
