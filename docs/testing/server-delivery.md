# R10.49.52 통합 설치본과 포털 메뉴 검증

[기관용 설치 안내](../operations/server-delivery.md) · [설치본별 SHA-256](assets/compact52/delivery.sha256) · [화면 비교](portal-section-menu.html) · [시험 기록 지문](assets/compact52/records.sha256)

2026년 12월 27일 한국 시간에 모의 수업으로 검증했다. **신규 설치본에 상단 메뉴와 수업 메뉴 정렬 수정이 포함된다.** .51에 사용한 서버·설치·운영 도구와 판별 지문을 분리했다. 실제 기관 서버와 학생 계정은 사용하지 않았다.

## 사용자가 확인할 변화

- 교수자 화면을 바꿔도 상단에 공통 업무와 분반 선택이 남는다. 왼쪽에는 담당 수업 중 하나 이상에서 이용 가능한 업무를 같은 순서로 표시한다. 현재 분반에서 이용할 수 없는 업무에는 **다른 수업** 안내를 표시한다. 권한을 추가로 부여하지 않는다.
- 기존 구성이 보관 분반에서 안내 문구를 다음 줄로 넘겨 아래 행이 16px 밀렸다. 안내 영역을 28px로 확보해 44px 높이의 행을 유지한다. [운영·보관 분반 전환 시험](portal-navigation.md)은 로컬 소스의 두 분반 비교다. 설치본에서는 한 개의 복원된 시험 분반으로 화면 간 이동을 검증했다.
- 전산 담당자는 [한 번의 다운로드](assets/compact52/download/choose.png)로 설치와 점검·복원에 필요한 명령 파일을 모두 받는다. [기종·판이 고정된 화면](assets/compact52/combined/setting-1280.png)에서 설정을 저장한다. 다른 창의 운영 도구를 확인하고 돌아와도 원래 화면의 값이 유지된다.

## 설치 후 실제 수업

| 환경 | 시험 | 표준판 | Google 연동판 |
| --- | --- | --- | --- |
| Apple Silicon Mac | 설치, MFA, 과제 수령·제출, 교체·복원, 재제출, Chrome 화면 | [157.9초](assets/compact52/mac/standard.json) | [164.1초](assets/compact52/mac/google.json) |
| Ubuntu 24.04.5 ARM64 VM | 외부망 없이 설치, MFA, 수령·제출, 교체·복원, 재제출, HTTP 응답 대조 | [278.3초](assets/compact52/ubuntu/standard.json) | [269.5초](assets/compact52/ubuntu/google.json) |
| Apple Silicon Mac | 바깥 ZIP을 직접 풀어 동봉된 설정 화면과 두 도구로 같은 절차 반복 | [135.4초](assets/compact52/mac/unpacked.json) | 별도 반복 없음 |

시간은 시험 한 회 전체의 관측값이다. 네 조합에서 실행한 서버와 명령 파일은 각 통합본 안에 든 파일과 SHA-256이 같다. 마지막 Mac 시험은 설정 페이지 지문과 소요 시간을 제외한 기록이 첫 Mac 표준판과 일치했다. [Ubuntu 실행 기록](assets/compact52/ubuntu/vm.txt)과 [입력 파일 지문](assets/compact52/ubuntu/staged.sha256)도 보관했다.

1. [수업 시험](../../tests/isolated/check_setup_first_class.py)에서 포털, IDE API와 Nginx를 루프백 HTTPS로 실행했다. 교수자 MFA와 수강 등록, 과제 수령, 첫 제출 60점과 재제출 100점을 확인했다.
2. 중지 → 백업 → 최신 자료와 다섯 이력 대조 → 같은 판과 경로로 새로 설치 → 복원을 진행했다. 잘못된 백업 지문, 다른 스냅숏 확인값과 같은 대상 재복원을 거부했다. 사용 중이던 IDE 세션의 만료와 새 백업 생성을 확인했다.
3. 다시 로그인해 세 번째 답안을 제출했다. 웹과 API에서 최신 **60점**, 이전 최고 **100점**, 제출 이력 **60 → 100 → 60**, 성적 CSV와 세 버전 소스를 확인했다.
4. [설치된 화면 검사기](../../tests/isolated/check_installed_menu.py)는 Mac에서 복원된 Python 수업 개요·과제 관리와 Next.js 제출·채점 현황을 오갔다. 1366, 1101, 1100, 768, 375, 320px 각각에서 메뉴 15개의 좌표와 키보드 조작을 비교했다. 학생 실습 과제·학습 자료·내 점수에서는 공통 메뉴와 탭 좌표를 비교했다. 두 판 각각 36건이 통과했고 교수자 메뉴 좌표 지문이 같았다.
5. 별도의 [접속 문제 시험](assets/compact52/live/report.json)에서 IDE 요청을 웹으로 전달하면 [15/16](assets/compact52/live/wrong-upstream.png), 공개 CSS 요청만 거부하면 [14/16](assets/compact52/live/missing-css.png), 규칙을 원복하면 16/16이 됐다. 실습실 PC에서 접속할 수 있는지는 확인하지 않았다.

## 여섯 배포 파일

| 구분 | 방법과 확인 범위 |
| --- | --- |
| [Mac](assets/compact52/mac.json) | 두 판 설치와 재실행, 동일한 크기의 웹 잠금 파일 변경 검출 |
| Ubuntu [x86-64](assets/compact52/amd64.json) · [ARM64](assets/compact52/arm64.json) | 각각 표준·Google판을 별도 컨테이너에서 설치했다. 운영체제 준비 이후 네트워크와 Docker 소켓 없이 pip, 네이티브 모듈, 설치 파일과 Next.js가 생성한 메뉴 CSS를 확인했다. x86-64는 에뮬레이션이다. |
| [기본 서버 대조](assets/compact52/audit.json) | 표준판 13,810개와 Google판 14,178개 파일, 검토 자료 354개 경로를 대조했다. 설치된 서버 소스·패키지의 수치로 OS 파일과 학생 데이터를 포함하지 않는다. |
| [통합본 선택](assets/compact52/download/report.json) | 밝은·어두운 테마, 스크립트 사용·해제와 너비 9종을 조합한 36건. 브라우저 다운로드, 같은 크기의 다른 파일 거부, 판 변경 후 이전 결과 초기화를 확인했다. |
| [통합본 내부](assets/compact52/combined/report.json) | 6종에서 320·1280px 검증. CLI 지문, 서버 ZIP, 고지문, 계정 방식과 운영체제 고정, 설정 보존과 검증기 통과, 외부 요청 0건을 확인했다. |
| 개별 도구 | [선택](assets/compact52/picker/report.json) · [설치 안내](assets/compact52/guide/report.json) · [설정 저장](assets/compact52/settings/report.json) · [운영 점검표](assets/compact52/operations/report.json). 다른 판의 점검표를 거부한다. |

[동봉 소스로 재생성](assets/compact52/rebuild.json)에서 소스 429개 중 배포용 안내서 2개를 제외한 427개가 작업 트리와 일치했다. .51에서 바뀐 소스 6개와 안내서 2개를 확인했다. 배포용 실습 ZIP과 최초 제작 메타데이터를 재사용하고 wheel과 의존성 목록을 다시 생성했다. 서버 압축 파일은 바이트가 같았고 내부 문서 링크 31개와 34개가 모두 유효했다. [서버](assets/compact52/reproduced.json) · [설치](assets/compact52/setup-reproduced.json) · [운영](assets/compact52/operations-reproduced.json) · [통합 배포](assets/compact52/delivery-checked.json) 재생성도 각각 원본에 일치했다.

## 재현

저장소 루트에서 Python 3.12 시험 환경을 사용한다. `/archive`에 기존 .51과 이번 .52의 Compact 매체를 보관한 경우의 예다. [기본 매체 제작](portal-compact.md)에 쓰는 도구의 `--release 52`는 두 판의 고정된 서버 원본을 요구한다. 설정과 운영 도구는 통합 제작기 안에서도 생성된다.

```sh
set -eu
prev=/archive/Autograde-Compact-R10.49.51
kits=/archive/Autograde-Compact-R10.49.52
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
python3.12 -ISB tests/isolated/reproduce_menu_release.py --previous "$prev" --kits "$kits" --checkout
python3.12 -ISB scripts/build_server_delivery.py --kits "$kits" --output "$work/server"
python3.12 -ISB scripts/build_server_delivery.py --kits "$kits" --output "$work/server" --check > "$work/check.json"
python3.12 -IB tests/isolated/check_compact_picker.py --kits "$work/server" --combined --output "$work/catalog"
python3.12 -IB tests/isolated/check_server_delivery.py --folder "$work/server" --receipt "$work/check.json" --output "$work/ui"
```

[Mac 모의 수업](portal-operations.md)에서 사용한 Chrome과 Playwright, Nginx, Docker, Node.js, 채점 이미지를 준비한다. 원본 ZIP을 받은 경우에는 별도 경로로 받은 지문을 먼저 확인한다.

```sh
spin=a3c4a1896bc4ddabb83bb23ae479fd6462b4dfb742b1f4e22f00a1573ef89aae
opin=e7feb4e9302131edf674aa241774d31d9212037dbc4c07613d5cd5ff94fc7e30
unzip -q "$work/server/Autograde-Server-R10.49.52-standard-macos-arm64.zip" -d "$work/unpacked"
python3.12 -IB tests/isolated/check_setup_first_class.py --release 52 --edition standard \
  --kits "$work/unpacked" --page "$work/unpacked/START.html" \
  --tool "$work/unpacked/Autograde-Setup.pyz" --sha256 "$spin" \
  --operations "$work/unpacked/Autograde-Operate.pyz" --operations-sha256 "$opin" \
  --output "$work/standard.json"
```

Ubuntu ARM64는 [이전 VM 준비 절차](portal-operations.md)를 사용한다. 아래에서 `$vm`은 준비한 임시 게스트의 경로다. 표준·Google 두 판을 차례로 시험한다.

```sh
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal52-replace \
  "$vm" /archive "$kits" "$work/unpacked/Autograde-Setup.pyz" "$spin" \
  "$work/unpacked/Autograde-Operate.pyz" "$opin"
```

[회귀 시험 결과](assets/compact52/regression.txt)는 Bash 또는 Zsh에서 다음 명령으로 확인한다.

```sh
PYTHONPATH=.:src python3.12 -m pytest -q --tb=short \
  tests/unit/test_{server_operations,institution_diagnose,operations_vm_round_trip,operations_vm_replacement,server_setup,server_setup_integrity,deployment_backup,operations_cli,backup_health,backup_tree_completeness,closure_history,restore_identity,restore_cms_publications,restore_rehearsal,restore_students_publications,restore_seats,upgrade_backup}.py \
  tests/integration/test_{operations_http,operations_readiness_http,submission_guidance_restore}.py \
  tests/unit/test_{server_delivery,menu_release,portal_compact,python_institution_kit,python_institution_toolchain}.py
```

## 남은 출시 조건

[기존 .51 서버에서의 갱신·복귀](portal-menu-update.md)는 별도 도구로 시험했다. Ubuntu x86-64 실장비 수업, 독립 물리 장비로의 복구, 기관 DNS·방화벽과 학생 좌석 실측은 남아 있다. Google판은 로컬 클라이언트 설정만 시험했다. 실제 외부 인증, 저작물 재배포 검토 43건, 발행자 서명과 현장 승인을 완료하지 않았다. 내부 시험판에는 비공개 채점 자료가 있으므로 공개 배포하지 않는다.
