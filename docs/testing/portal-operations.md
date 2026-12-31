# R10.49.51 수업 서버 운영 시험

[운영자 안내](../operations/portal-operations.md) · [설치 시험](portal-setup.md) · [접속 장애별 판정](assets/operate51/live/report.json) · [기록 지문](assets/operate51/SHA256SUMS)

2026년 12월 27일 한국 시간에 시험했다. **네 환경 모두 복원 후 새 제출은 60점, 이전 최고점은 100점**으로 표시됐다. 중지된 서버와 HTTPS 전달 문제를 구분했고, 잘못된 백업을 적용하려는 시도는 거부됐다. 계정·수업·점수는 합성 자료만 사용했다.

## 접속 장애를 화면에서 구분할 수 있는가

Mac 표준판에서 실제 Nginx 뒤에 Python 서버와 Next.js를 두고 루프백 HTTPS로 접속했다. [시험 프로그램](../../tests/isolated/check_live_operator.py)이 `status --json`의 결과를 매번 새 파일에 저장했다. 인터넷을 차단한 Chrome에서 설치본에 동봉한 운영 화면으로 각각 열었다.

| 조건 | 서버 내부 | HTTPS | 표시와 조치 |
| --- | --- | --- | --- |
| 시작 전과 종료 후 | 보류 | 보류 | 중지 상태를 표시한다. 이전 점검표의 통과 수는 숨긴다. |
| API 프록시가 웹으로 전달 | 8/8 | 7/8 | [IDE 전용 경로만 실패](assets/operate51/live/wrong-upstream.png). API의 준비 응답이 정상이어도 실제 경로의 전달 대상을 확인한다. |
| 정적 CSS 요청에 404 응답 | 8/8 | 6/8 | [교수자·학생 화면 실패](assets/operate51/live/missing-css.png). Next.js 상태가 정상이면 정적 파일 전달 규칙도 확인한다. |
| 시험용 프록시 규칙 원복 | 8/8 | 8/8 | [경로 16개 통과](assets/operate51/live/restored.png). 이후 실습실 좌석에서 로그인과 제출을 확인한다. |

시험 도중 점검표를 읽은 브라우저에서 외부로 보낸 요청은 0건이다. [화면 동작 시험](assets/operate51/ui/report.json)은 별도로 320~1280px 너비 9종, 밝은 테마와 어두운 테마, 자바스크립트 켜짐과 꺼짐을 조합한 36건이다. 키보드 이동, 잘못된 자료 18종, 상단·왼쪽 메뉴 순서, 버튼 너비·높이 44px 이상과 가로 넘침을 확인했다.

- [큰 화면](assets/operate51/ui/operator-1280.png)에서는 상단 첫 메뉴와 본문 왼쪽을 맞췄다. 작업을 바꿔도 왼쪽 네 항목의 순서는 같다.
- [작은 화면](assets/operate51/ui/operator-320.png)에서는 상단에서 네 작업으로 바로 이동한다. 왼쪽 메뉴는 940px 이하에서 접힌다.
- 운영 도구는 기존 서버 ZIP과 별도로 제공한다. 저장소의 [포털 메뉴 개선](portal-navigation.md)과 [화면 비교](portal-task-return.html)는 이 시험에서 사용한 기존 서버 ZIP의 변경 사항에 포함되지 않는다.

## 수업 복원과 재제출

| 호스트 | 판 | 설치 파일 대조 | 전체 시험 소요 | 기록 |
| --- | --- | ---: | ---: | --- |
| Apple Silicon Mac | 표준 | 13,810개 | 143.3초 | [결과](assets/operate51/mac/standard.json) |
| Apple Silicon Mac | Google | 14,178개 | 154.5초 | [결과](assets/operate51/mac/google.json) |
| Ubuntu 24.04.5 ARM64 VM | 표준 | 13,810개 | 262.8초 | [결과](assets/operate51/ubuntu/standard.json) |
| Ubuntu 24.04.5 ARM64 VM | Google | 14,178개 | 273.7초 | [결과](assets/operate51/ubuntu/google.json) |

소요 시간은 설치·수업·교체·재시험을 포함한 한 차례의 관측값이다. 현장 장애 복구 시간은 측정하지 않았다. [Ubuntu 실행 기록](assets/operate51/ubuntu/vm.txt)과 [입력 파일 목록](assets/operate51/ubuntu/staged.sha256)에 시험 도구와 매체 지문을 기록했다.

1. [모의 수업 검사기](../../tests/isolated/check_setup_first_class.py)로 새 서버를 설치했다. Mac은 브라우저에서 저장한 설정을 사용했다. 관리자 MFA, 새 수업 개설, 가입·수강, 과제 수령, 첫 제출 60점과 재제출 100점을 확인했다.
2. IDE 세션이 남아 있는 상태에서 서버를 정상 중지했다. 백업을 생성하고 최신 자료와 계정, 좌석, 제출, 과제, 파기 이력을 대조했다.
3. 시험 전용 임시 공간에 원본을 따로 보존하고 같은 호스트에 같은 판·설치 ID·절대 경로로 새로 설치했다. 틀린 SHA-256과 다른 스냅숏 ID를 각각 시도한 뒤 대상 데이터가 비어 있고 설정이 그대로임을 확인했다.
4. 정상 복원 직후 서버는 중지 상태였고 수업 1개가 복원됐다. 사용 중이던 IDE 세션이 복원 DB에서 만료됐고 기존 로그인으로는 접속할 수 없었다. 같은 대상에 재복원하는 시도도 거부됐다.
5. 새 백업을 만들고 다시 검증했다. 재시작 후 교수자 MFA, 학생 재로그인, 세 번째 제출을 진행했다. 포털과 API의 점수 이력 60 → 100 → 60, 이전 최고 100점, 성적 CSV·제출 ZIP과 세 버전의 소스를 대조했다.
6. 교체 전후 모두 중지 → 내부 실행·HTTPS 대기 → 전체 경로 통과를 확인했고 두 번 모두 정상 종료했다. 실제 장애 복구 시에는 [운영 절차](../operations/portal-operations.md)에 따라 별도 장비를 사용한다.

## 확인 범위

학생 PC에서 기관 DNS와 방화벽을 통과하는 경로는 시험하지 않았다. 루프백을 사용하므로 관리자 점검의 외부 접속 경고는 유지됐다. Apple Silicon과 Ubuntu ARM64 VM에서 같은 경로로 재설치했으며 물리 장비 간 이전, Ubuntu x86-64 복원과 실제 Google 계정 인증은 추가 검증이 필요하다. Google판은 로컬 설정만 확인했다. [재배포 검토](portal-compact.md) 43건과 기관 현장 확인, 발행자 서명도 남아 있다.

## 재현

[생성 결과](assets/operate51/build.json)와 [재대조 결과](assets/operate51/reproduced.json)의 지문이 같다. 운영 도구 ZIP의 SHA-256은 `7016af99c3c7c5efefae6055fdb13ff9f7e3c18032d58890f0fed976b4377533`이다. 아래의 두 값은 각각 압축을 푼 후의 설치 명령과 운영 명령 파일에 해당한다.

저장소 루트에서 별도 일반 계정, Python 3.12 시험 환경을 사용한다. `/work/kits`에는 원본 장비별 ZIP, `/work/setup`에는 기존 설정 도구가 있어야 한다. 출력 경로는 새로 사용한다. 브라우저 시험은 Chrome과 Playwright, 수업 시험은 [설치 시험](portal-setup.md)과 동일한 로컬 Docker 이미지와 사용 가능한 내부 포트가 필요하다.

```sh
set -eu
spin=bfddaf1cf48656dddb4622051632d7e401b3177caad039b74cd4c33b9166259f
pin=d2885de738e8730b1f02ffc3da02779ac124cda597532b856258c0c8fbd9b7a9
mkdir -p /work/results
python3.12 -ISB scripts/build_server_operations.py --output /work/ops
python3.12 -ISB scripts/build_server_operations.py --output /work/ops --check
python3.12 -IB tests/isolated/check_operator_page.py --folder /work/ops --output /work/results/ui
python3.12 -IB tests/isolated/check_live_operator.py --kits /work/kits --setup /work/setup \
  --operations /work/ops --output /work/results/live
for edition in standard google; do
  python3.12 -IB tests/isolated/check_setup_first_class.py --kits /work/kits \
    --tool /work/setup/Autograde-Setup.pyz --page /work/setup/START.html --sha256 "$spin" \
    --operations /work/ops/Autograde-Operate.pyz --operations-sha256 "$pin" \
    --edition "$edition" --output "/work/results/$edition.json"
done
```

Ubuntu 가상 머신은 위의 두 지문을 설정한 같은 셸에서 실행한다. `/archive/Autograde-Ubuntu-Field-R10.49.46`은 시험용 이미지와 검사 환경에만 사용한다. 실제 서버는 .51 설치본이다. 준비 후 시험 단계에서는 VM 네트워크를 차단한다.

```sh
harness=tests/isolated/classroom_vm/fast_update.py
python3.12 -ISB "$harness" prepare /work/vm
vm=$(bash /work/vm/classroom_vm/prepare.sh /archive/node-v26.15.1-linux-arm64.tar.gz /work/vm)
python3.12 -ISB "$harness" portal51-replace "$vm" /archive /work/kits \
  /work/setup/Autograde-Setup.pyz "$spin" /work/ops/Autograde-Operate.pyz "$pin"
```

[회귀 시험 448건 통과](assets/operate51/regression.txt). 저장소와 배포 ZIP 안내서의 링크 검사도 포함했다. Bash 또는 Zsh에서 실행한다.

```sh
PYTHONPATH=.:src python3.12 -m pytest -q --tb=short \
  tests/unit/test_{server_operations,institution_diagnose,operations_vm_round_trip,operations_vm_replacement,server_setup,server_setup_integrity,deployment_backup,operations_cli,backup_health,backup_tree_completeness,closure_history,restore_identity,restore_cms_publications,restore_rehearsal,restore_students_publications,restore_seats,upgrade_backup}.py \
  tests/integration/test_{operations_http,operations_readiness_http,submission_guidance_restore}.py
```
