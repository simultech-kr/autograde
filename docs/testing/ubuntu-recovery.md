# Ubuntu 기관 평가판의 설치와 채점 복구 시험

2026년 12월 29일 · Python 설치판 `08ca712571a0` · 합성 수업 · 내부 검증

[기관에서 받는 방법](../operations/ubuntu-handoff.md) · [교수자용 복구 절차](../operations/recovery-progress.md) · [기존 서버 갱신과 복귀](../operations/retry-update.md)

## 검증한 범위

| 환경 | 수행한 일 | 기록 |
| --- | --- | --- |
| Ubuntu 24.04 ARM64 가상 서버 · 신규 설치 | 표준판으로 채점 이미지를 등록하고 Google 연동판에서 재사용했습니다. 각 판에서 학생 40명이 두 번 제출하고 시험 서버를 중지·재시작했습니다. 같은 장비의 새 설치에 백업을 복원했습니다. | [표준판 결과](assets/seat120/reports/standard/RESULT.html) · [Google 연동판 결과](assets/seat120/reports/google/RESULT.html) |
| Ubuntu 24.04 ARM64 가상 서버 · 갱신 | 각 판의 별도 가상 서버에서 `d833beb51633`을 같은 판의 `08ca712571a0`으로 갱신했습니다. 중단된 40건을 일괄 복구한 뒤 직전 프로그램으로 복귀했습니다. | [표준판](assets/seat120/standard.json) · [Google 연동판](assets/seat120/google.json) |
| Ubuntu 24.04 x86-64 에뮬레이션 | 운영체제 패키지를 준비한 다음 네트워크와 Docker 소켓을 차단했습니다. 두 설치 ZIP에서 Python 환경, 채점 복구 모듈, Next.js 빌드·기동과 포털 경로를 확인했습니다. | [설치·기동 결과](assets/seat120/amd64.json) |
| macOS 배포 담당자 시험 | CPU와 로그인 판의 네 조합을 각각 포장했습니다. 설치 ZIP과 검사기를 대조하고 한글·공백 경로에서 설치 자료 준비까지 실행했습니다. | [전달 파일](assets/seat120/handoff.json) · [서명 시험](assets/seat120/signature.json) |

**추가로 필요한 검증**은 Intel·AMD 실물 장비의 전체 채점과 복원, 실제 Google 로그인과 Classroom 승인, 학교망의 부하와 좌석 교대, 별도 장비 복구입니다. 이번 시험에서는 합성 계정을 사용했습니다. IDE 경로는 통신을 재현했으며 실제 학생 PC에서 IDE를 조작하지 않았습니다. 기관 인수와 정식 출시 승인에는 별도 기록이 필요합니다.

## 교수자가 확인할 결과

- **신규 설치**에서 웹 20명과 IDE 통신 경로 20명에게 제출과 재제출을 받았습니다. 각 판에서 결과 80건을 공개하고 복원한 원본 80건을 대조했습니다. 복원 후 추가 제출에서 최신 60점과 이전 최고 100점을 구분하고 최종 백업 81건을 확인했습니다.
- **갱신 시험**은 기본 디스크에서 별도로 부팅한 가상 서버 두 대에서 순서대로 진행했습니다. 각 판에서 첫 제출 40건의 채점을 마친 뒤 갱신했습니다. 시험 프로세스 전용 Docker 소켓 별칭만 일시 중단해 재제출 40건을 실패시켰습니다. 실제 엔진이나 운영 서버는 조작하지 않았습니다.
- 교수자 HTTPS 양식에서 잘못된 시점의 선택과 중복 요청이 차단되는지 확인했습니다. 복구 후 원래 접수번호 40개를 대조했습니다. 학생 20명은 점수가 올랐고 20명은 내려갔습니다. 다른 학생의 자료를 열려는 40건은 모두 거절됐습니다. 복귀 후 제출 원본 80건과 복구 이력 40건을 유지했습니다.
- 두 판 모두 외부 통신을 차단한 ARM64 가상 서버를 사용했습니다. 시험 중 측정한 시간은 해당 장비의 결과로만 해석합니다.

## 설치 담당자 화면과 파일 관리

[PC 안내 화면](assets/seat120/standard-1366.png) · [휴대폰 안내 화면](assets/seat120/google-390.png) · [검사기 선택 화면 검증](assets/seat120/guide.json) · [결과 화면 검증](assets/seat120/field-ui.json)

- 설치판 한 종류를 받는 화면에서 장비 확인, 원본 대조, 모의 수업, 결과 확인, 설치 준비 순서로 이동합니다. 네 조합을 두 색상 테마와 다섯 화면 너비에서 확인했습니다. 검증 목록과 CPU별 검사기를 함께 관리하는 화면은 96개 조건과 인쇄 8건을 확인했습니다.
- 일회용 시험 키로 서명, 공개키 지문, 파일명, 크기를 유지한 내용 변조 등을 검사했습니다. 브라우저 12건과 명령줄 6건에서 정상·잘못된 조합을 구분했습니다. 실제 배포자 키는 사용하지 않았습니다. 시험 서명과 키는 보관하지 않았습니다.
- [회귀시험 1,324건](assets/seat120/regression.json)에는 원본과 전달 경로의 충돌, 디스크 쓰기 실패, 다른 버전의 기록 혼용, 사용 중인 파일 정리 보류와 재시도가 포함됩니다.
- [표준판](assets/seat120/standard-cleanup.json)과 [연동판](assets/seat120/google-cleanup.json)의 시험용 설치 복제본을 종료와 증거 대조 후 각각 정리했습니다. [새 설치 시험](assets/seat120/field-cleanup.json)도 결과를 재검증한 뒤 임시 복제본을 정리했습니다. [시험 저장 공간 기록](assets/seat120/storage.json)에서 논리 파일 크기와 디스크 여유 공간 변화를 구분합니다.

## 기록만 대조

프로젝트 루트에서 일반 사용자로 실행합니다. 새 가상 서버, 복사본이나 전달용 ZIP을 생성하지 않습니다. `media`에는 기존 배포 원본과 갱신 원본을 함께 둡니다. 이 기록은 재현 확인용입니다. 배포자 신원 확인은 [별도 절차](../operations/ubuntu-handoff.md#전달-파일-확인)를 따릅니다.

```sh
set -eu
media="$(cd ../output && pwd -P)"
records="$PWD/docs/testing/assets/seat120"
release=08ca712571a0
delivery="$media/Autograde-Ubuntu-Check-$release"
catalog="$media/Autograde-Ubuntu-Verify-$release"
vm=tests/isolated/classroom_vm
(cd "$records" && shasum -a 256 -c SHA256SUMS)
(cd "$media" && shasum -a 256 -c "$records/media.sha256")
python3.12 -ISB scripts/build_ubuntu_handoff.py catalog --media "$media" --catalog "$catalog" --check
python3.12 -ISB scripts/build_retry_field.py --media "$media" --verify "$delivery"
python3.12 -ISB "$vm/check_field_trial.py" --release "$release" \
  --media "$media" --delivery "$delivery" --verify "$records/reports"
python3.12 -ISB tests/isolated/check_field_amd64.py --release "$release" \
  --media "$media" --delivery "$delivery" --verify "$records/amd64.json"
for edition in standard google; do
  python3.12 -ISB "$vm/check_ubuntu_login_update.py" --retry \
    --media "$media" --edition "$edition" --verify "$records/$edition.json"
done
```

갱신 시험의 입력에는 기존 `Autograde-Ubuntu-Check-58b007f9d7f6/Autograde-Check.pyz` 원본이 포함됩니다. 보관한 원본 지문은 일치합니다. 현재 소스에서 해당 옛 검사기를 다시 생성하면 시험 실행 코드 두 파일이 달라 지문이 달라집니다. 원본을 유지하세요. 이번 `08ca712571a0`과 직전 `d833beb51633`의 CPU별 검사기 네 개는 각각 재생성한 결과가 보관본과 일치했습니다.

## 새 시험이 필요한 경우

[격리 시험 장비 준비](ubuntu-field-check.md#개발팀이-다시-시험할-때)를 따릅니다. 위 변수와 함께 `arm`, `x64`에 각 CPU용 Node.js 26.15.1 원본 TAR의 절대 경로를 지정합니다. `trial`은 배포 원본 폴더 밖의 비공개 시험 폴더입니다. 각 명령의 출력 경로는 새 이름이어야 합니다. 화면 시험에는 Playwright와 Chrome이 필요합니다.

```sh
python3.12 -IB tests/isolated/check_ubuntu_handoff.py \
  --media "$media" --kit "$catalog" --output "$trial/dispatch"
python3.12 -IB tests/isolated/check_field_guide.py --release "$release" \
  --media "$media" --kit "$delivery" --output "$trial/guide"
python3.12 -ISB "$vm/check_ubuntu_login_update.py" --retry --edition both \
  --media "$media" --node "$arm" --output "$trial/update"
python3.12 -ISB "$vm/check_field_trial.py" --release "$release" \
  --media "$media" --delivery "$delivery" --node "$arm" --output "$trial/fresh"
python3.12 -ISB tests/isolated/check_field_amd64.py --release "$release" \
  --media "$media" --delivery "$delivery" --node "$x64" --output "$trial/amd64.json"
python3.12 -IB tests/isolated/check_field_results.py --release "$release" \
  --media "$media" --delivery "$delivery" --reports "$trial/fresh/trial/reports" --output "$trial/screens"
```

갱신·신규 설치 시험은 한 번에 하나씩 실행합니다. 새 설치 시험에서 [정리가 잠시 보류된 경우](assets/seat120/field-pending.json)에는 실행기가 사용 여부, 원래 폴더의 식별값, 네 개의 시험 기록과 두 판의 결과를 다시 대조합니다. 정리를 마치면 첫 기록을 보존하고 [별도 완료 기록](assets/seat120/field-cleanup.json)을 남깁니다. 보류 상태가 계속되거나 완료 기록이 없으면 다음 시험을 멈추고 [자동 정리 기준](../operations/build-storage.md#ubuntu-설치판을-전달할-때)을 확인합니다.
