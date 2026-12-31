# R10.49.51 신규 시험 서버 설치 검증

[후속 복원 시험](portal-operations.md)에서는 이 문서의 최초 설치·복원 연습에 이어 새 설치본에 실제로 자료를 복원하고, 이전 IDE 세션의 폐기와 새 제출까지 확인한다.

[설치 절차](../operations/portal-setup.md) · [배포 도구 원본](../../scripts/build_server_setup.py) · [원본 ZIP 6개 지문](assets/compact51/SHA256SUMS) · [검증 자료의 SHA-256](assets/first51/SHA256SUMS)

별도 시험 장비에서 **설정 저장 → 사전 검사 → 신규 설치 → 설치 대조 → 모의 수업 → 백업 복원 연습 → 재시작 후 재제출**을 확인했다. 운영 서버와 실제 학생 자료는 사용하지 않았다. 이 검증은 이미 확정한 두 서버 패키지를 대상으로 한다. 이후 작업 트리의 [메뉴 정렬 변경](portal-navigation.md)은 로컬에서 별도 검증했다.

## 설치와 첫 수업

| 환경 | 판 | 설치 대조 | 처음부터 마지막 종료까지 | 확인 기록 |
| --- | --- | ---: | ---: | --- |
| Apple Silicon Mac | 표준 | 13,810개 파일 | 71.7초 | [Mac 표준판](assets/first51/mac/standard.json) |
| Apple Silicon Mac | Google | 14,178개 파일 | 86.0초 | [Mac 연동판](assets/first51/mac/google.json) |
| Ubuntu 24.04.5 ARM64 VM | 표준 | 13,810개 파일 | 119.1초 | [Ubuntu 표준판](assets/first51/ubuntu/standard.json) |
| Ubuntu 24.04.5 ARM64 VM | Google | 14,178개 파일 | 115.8초 | [Ubuntu 연동판](assets/first51/ubuntu/google.json) |

시간에는 준비된 이미지로 실행한 검증이 포함되며 장비 준비와 VM 부팅은 제외했다. 장비 성능의 보증값으로 사용하지 않는다.

- Mac에서는 오프라인 Chrome에서 저장한 `classroom.json`을 그대로 사용했다. Ubuntu에서는 같은 입력 구조를 사용해 VM 안에서 파일을 생성했다. [게스트에 전달한 파일 목록](assets/first51/ubuntu/staged.sha256)과 [부팅 및 종료 기록](assets/first51/ubuntu/vm.txt)으로 설치 도구와 원본 ZIP을 대조했다.
- 사전 검사 시 대상 경로가 생성되지 않았다. 설치 직후 서버는 꺼져 있었다. 같은 폴더에 새로 설치하려는 요청과 임시 시험본에서 `.next/BUILD_ID`를 수정한 뒤의 대조가 모두 거부됐다. 원래 값을 돌려놓고 모의 수업을 시작했다.
- 실제 Nginx, Next.js, Python, SQLite와 로컬 Linux Docker 채점기를 사용했다. 서비스 시작과 재시작 후 내부 8개, HTTPS 8개 확인 항목이 각각 통과했다. 관리자 MFA, 분반 권한, 과제 수령, 과제 미리보기와 채점, 목록 필터 유지, CSV와 제출물 ZIP을 확인했다. 점수는 **60 → 100 → 재시작 후 60**이었다. 최신 60점과 이전 최고 100점이 포털과 API에 함께 반영됐다.
- 서버 중지 후 백업을 만들고 원본을 변경하지 않는 복원 연습을 수행했다. 별도 장비의 실제 복구나 장애 전환 시험은 이 결과에 포함하지 않는다.
- 로컬 시험에서 외부 접속 점검은 **경고**였다. 두 HTTPS 주소는 루프백이고 자체 시험 인증서를 사용했다. Google 연동판은 가상 클라이언트 파일과 `check-google`만 검사했다. 실제 OAuth 로그인, Classroom 권한, 교내망, 기관 인증서와 기존 프록시, Ubuntu x86-64 장비에서의 전체 시험은 남아 있다.

## 설치 화면과 오류 처리

[설치 화면](assets/first51/ui/setup-1280.png)과 [모바일에서 주소가 중복된 경우](assets/first51/ui/error-320.png)를 비교할 수 있다. [Chrome 검사 결과](assets/first51/ui/report.json)의 36가지 조합은 가로 320~1280px의 9개 너비, 두 색상 테마, JavaScript 사용·해제다. 스크립트를 끄면 설정 저장을 비활성화하고 안내문을 제공한다. 키보드 이동, 메뉴 동기화, 잘못된 입력 28건과 첫 오류 포커스, 입력 보존, 설정 6종 저장과 서버 검증기 통과를 확인했다. 외부 요청은 없었다. 설정 지문은 서버 ZIP 지문과 다르다. 두 Ubuntu CPU는 같은 설정을 사용하며 설치 시 실제 CPU에 맞는 파일을 선택한다.

[설치 경계 테스트](../../tests/unit/test_server_setup.py)와 [설치 상태·웹 빌드·중단 테스트](../../tests/unit/test_server_setup_integrity.py)는 인증서 불일치, 원격 Docker, ZIP 변조, 출력 경로 충돌, 비밀 입력 오류, 실패한 설치 상태와 제한 시간 후 하위 프로세스 정리를 포함한다. [설치와 배포 회귀 시험](assets/first51/regression.txt)은 941건이 통과했다. PowerShell이 없는 환경이어서 Windows·WSL 관련 16건은 건너뛰었다.

## 다시 확인하는 방법

저장소 루트에서 Python 3.12로 실행한다. 아래 예시의 `/work`는 전용 시험 폴더이며 `/work/kits`에는 [준비된 원본 6종](portal-compact.md)을 둔다. `/work/results`는 먼저 만들고 개별 출력 파일과 도구 폴더는 새 경로로 지정한다. 브라우저 시험에는 Playwright와 Chrome이 필요하다.

```sh
python3.12 -ISB scripts/build_server_setup.py --output /work/setup
python3.12 -ISB scripts/build_server_setup.py --output /work/setup --check
python3.12 -IB tests/isolated/check_setup_page.py --folder /work/setup --output /work/results/ui
(cd docs/testing/assets/first51 && shasum -a 256 -c SHA256SUMS)
```

[최초 생성](assets/first51/build.json)과 [재생성](assets/first51/reproduced.json)의 파일별 지문은 동일하다. 도구 파일 `Autograde-Setup.pyz`의 지문은 아래 명령의 `pin`을 사용한다. 압축한 설정 도구 ZIP의 지문과 구분한다. 발행자 서명과 [재배포 검토](portal-compact.md)는 완료되지 않았다.

### Mac

합성 시험의 고정 이미지가 로컬 Docker에 준비되어 있어야 한다. 일반 계정에서 내부 포트를 비운 뒤 두 판을 차례로 확인한다. CLI와 브라우저의 실행 환경은 [모의 수업 검사기](../../tests/isolated/check_setup_first_class.py)를 참조한다.

```sh
pin=bfddaf1cf48656dddb4622051632d7e401b3177caad039b74cd4c33b9166259f
for edition in standard google; do
  python3.12 -IB tests/isolated/check_setup_first_class.py \
    --kits /work/kits --page /work/setup/START.html --tool /work/setup/Autograde-Setup.pyz \
    --sha256 "$pin" --edition "$edition" --output "/work/results/$edition.json" || break
done
```

### Ubuntu ARM64 가상 머신

Apple Silicon 시험 호스트에 있는 `/archive/Autograde-Ubuntu-Field-R10.49.46`에서 고정한 시험용 이미지와 검사 환경을 가져온다. 실제 설치에 쓰는 패키지는 .51의 각 ZIP 안에서 준비한다. VM 준비에는 별도 Ubuntu 이미지와 도구가 필요하다. 시험 단계는 네트워크 없이 실행한다.

```sh
pin=bfddaf1cf48656dddb4622051632d7e401b3177caad039b74cd4c33b9166259f
harness=tests/isolated/classroom_vm/fast_update.py
python3.12 -ISB "$harness" prepare /work/vm
vm=$(bash /work/vm/classroom_vm/prepare.sh /archive/node-v26.15.1-linux-arm64.tar.gz /work/vm)
python3.12 -ISB "$harness" portal51-setup "$vm" /archive /work/kits /work/setup/Autograde-Setup.pyz "$pin"
```

### 회귀 시험

저장소 루트에서 프로젝트의 시험용 가상환경을 활성화한다. 이전 시험 자료를 보관한 경로를 `/archive`로 가정한다. Bash 또는 Zsh에서 실행한다.

```sh
PYTHONPATH=.:src AUTOGRADE_SOURCE_TEST_KITS=/archive python3.12 -m pytest -q --tb=short \
  tests/unit/test_server_setup*.py \
  tests/unit/test_operations_vm_round_trip.py \
  tests/unit/test_portal_{compact,evidence_board,evidence_cases,evidence_medium,arm_evidence,browser_evidence,wheel_evidence,inventory,npm_missing,ops_guide,ops_update,ux_handoff,ux_update,ux_receiving,ux_guide,ux_release,receiving}.py \
  tests/unit/test_installed_portal_{scan,tool}.py \
  tests/unit/test_{institution_receiving,web_vendor_release,prepare_offline_classroom}.py \
  tests/unit/test_deployment_{config,launchers,preparation,runner,web_environment}.py
```
