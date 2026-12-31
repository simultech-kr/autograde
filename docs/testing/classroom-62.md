# 신규 설치 ZIP과 첫 수업 검증 · R10.49.62

실제 수업 전에는 [Ubuntu 모의 수업과 20·40명 점수 확인](ubuntu-station-62.md)과 [Windows·WSL2 분반의 좌석 교대](windows-classroom-acceptance.md)를 각각 진행합니다.

**신규 기관 내부 시험용입니다.** 새 장비에서는 로그인 방식과 CPU를 선택해 통합 ZIP 한 개만 받습니다. 서버를 .61로 설치한 뒤 갱신하는 단계가 없어졌습니다. 기존 시험 서버는 [갱신](../operations/receipt-update-62.md)과 [교체](../operations/receipt-replacement-62.md)를 구분하세요. Git 파일럿과 운영 자료에 적용하지 마세요.

[전산 담당자용 설치 절차](../operations/classroom-62.md) · [교수자용 첫 수업 안내](../guide/first-class-62.html#teacher) · [학생 안내 예시](assets/fresh79/student.png) · [시험 기록 지문](assets/fresh79/SHA256SUMS)

## 확인한 범위

설치·복원 후의 서버 응답은 [수업 전 연속 점검](readiness-62.md)에서 별도로 확인합니다. 이 검사는 학생 PC의 접근 권한을 판정하지 않습니다.

| 확인 대상 | 결과와 근거 | 확인하지 않은 부분 |
| --- | --- | --- |
| 설치 ZIP 6종 | [조합별 목록](assets/fresh79/catalog.json)과 [파일별 SHA-256](assets/fresh79/kits.sha256)을 대조했습니다. 구성 파일은 조합별 19개입니다. | CPU 세 종류 모두에서 서버를 기동했다는 의미는 아닙니다. |
| Ubuntu 24.04 x86-64 표준판 | [보관 ZIP 대조](assets/fresh79/institution.json) 통과. [신규 설치부터 복원 후 재제출까지](#ubuntu-x86-64-신규-설치)는 6차에서 Node.js 24.18.0과 함께 통과했습니다. 앞선 5회는 중단됐습니다. | 실물 장비 시험은 남아 있습니다. [기존 장비 갱신 시험](ubuntu-receipt-62.md#ubuntu-x86-64-갱신과-복귀)은 출발점이 .61입니다. |
| Ubuntu용 ZIP 4종 | [격리 컨테이너 검사](assets/fresh79/linux.json)에서 Python 3.12로 원본, CPU별 채점기와 권한을 확인했습니다. 설치 도구 변조, 다른 CPU의 채점기, 좌석 파일 누락을 하위 실행 전에 거절했습니다. | 이 검사는 Debian ARM64 컨테이너에서 수행했습니다. |
| Ubuntu 24.04 ARM64 가상 머신 | [표준판](assets/fresh79-arm/standard.json)과 [Google 연동판](assets/fresh79-arm/google.json)에서 신규 설치부터 원본 분리 후 복원과 재제출까지 통과했습니다. | 외부망과 분리한 시험입니다. 외부 접속 점검은 경고가 표시됐습니다. 브라우저 조작과 외부 Google 로그인은 제외했습니다. |
| Apple Silicon Mac | [표준판](assets/fresh79/mac-standard.json)과 [Google 연동판](assets/fresh79/mac-google.json)에서 새 설치, 관리자 인증 앱 등록, 모의 수강, 공식 제출과 재제출, 채점, 성적 CSV·제출 ZIP·개인 PDF, 백업과 복원을 통과했습니다. | 같은 Mac 안에서 로컬 HTTPS와 미리 등록한 채점 이미지를 사용했습니다. 실계정 Google 로그인과 다른 장비로의 이동은 남아 있습니다. |
| 실습실 준비 | Mac에서 설치 직후 20석, 복원 후 40석을 순차 모의했습니다. 한 자리당 10개 항목을 검사했습니다. 누락·중복과 번호 재입력도 확인했습니다. | 실물 좌석, 학내망, 동시 사용자 수 검증은 별도입니다. |

두 Mac 시험에서 60점 → 100점 → 복원 후 60점 순으로 제출했습니다. 최신 점수는 **60점**, 이전 최고는 **100점**입니다. 이전 IDE 세션의 접근이 차단됐고 저장본 2개, 등록한 확장 1개와 다운로드 이력이 보존됐습니다. 정답과 비공개 채점 자료는 학생용 안내에 포함되지 않습니다.

## Ubuntu x86-64 신규 설치

**가상 장비에서 여섯 번째 시험이 처음으로 끝까지 통과했습니다.** Apple Silicon에서 QEMU TCG로 Ubuntu 24.04.5 x86-64를 실행하고 같은 통합 ZIP, 외부망과 분리된 가상 머신, 합성 계정을 사용했습니다. 1~5차는 Node.js 26.15.1, 6차는 24.18.0입니다. 현장 승인에는 별도 실물 장비에서의 반복 시험이 필요합니다.

| 시도 | 확인한 내용 | 결과 |
| --- | --- | --- |
| [1 · 4 vCPU](assets/fresh80-amd/first-failure.json) | 새 설치, 과제 수령, 60점 → 100점, 개인 PDF, 백업 | 복원용 재설치 중단. 웹 빌드 완료 파일이 없었고 원래 오류는 확인하지 못했습니다. |
| [2 · 4 vCPU](assets/fresh80-amd/second-failure.json) | 설치 도구가 반환하는 오류를 별도 분류 | 최초 설치의 웹 빌드 실패. 내부 제한 시간 이전에 중단됐습니다. |
| [3 · 1 vCPU](assets/fresh80-amd/third-failure.json) | 첫 수업, 개인 자료, 백업, 원본을 분리한 재설치와 복원·재백업 | 복원 후 서비스 점검에서 중단. 이미 중지된 상태의 종료 응답에 `portal_shutdown`이 없어 시험기의 예외가 앞선 오류를 가렸습니다. |
| [4 · 1 vCPU](assets/fresh80-amd/fourth-failure.json) | 기존 준비 환경을 대조하고 새 가상 머신에 설치. 내부 기동 검사 성공 | 프록시를 열기 전 운영 상태를 확인하다 중단. 다시 조회했을 때 서비스가 정지 상태였습니다. |
| [5 · 2 vCPU](assets/fresh81-amd/failure.json) | 최초 기동과 HTTPS, 60점 → 100점, 학기 정산 두 방식과 개인 PDF, 원본 분리 후 복원·재백업 | 복원 후 기동 직후 첫 내부 상태 점검에서 중단. 재조회 결과 서비스가 중지됐습니다. 재제출까지 도달하지 못했습니다. |
| [6 · 2 vCPU](assets/fresh82-amd/verified.json) | 새 설치와 MFA, 과제 수령·제출, 원본을 분리한 복원과 재백업, 재제출과 정상 종료 | 최초·복원 기동 모두 재시도 없이 성공. 최신 60점, 이전 최고 100점 |

다섯 번째 시험은 `Nehalem-v1` 프로필에서 x86-64-v2 명령 지원과 AVX 비활성을 확인했습니다. 서버 ZIP과 제한 시간은 유지했습니다. 게스트 전체에서 메모리 부족 강제 종료가 0건이고 웹 계열 프로세스를 대상으로 한 신호 11의 생성이 두 건이었습니다. 실제 종료 시각이나 프로세스별 종료 상태와 연결된 기록이 없어, 어느 프로세스가 무엇 때문에 종료됐는지 확정할 수 없습니다.

오류를 가리던 시험기를 수정했습니다. 설치, 기동, 내부 상태, 프록시, 외부 상태와 종료를 구분하고 원래 실패 위치를 보존합니다. 웹 로그의 `Ready in`만으로 포털·채점 API가 계속 실행된다고 판단하지 않습니다. 종료된 프로세스와 종료 원인, 실물 장비에서 같은 현상이 발생하는지는 아직 확인되지 않았습니다. [별도 갱신 시험](ubuntu-receipt-62.md#ubuntu-x86-64-갱신과-복귀)의 성공과도 구분합니다.

[6차 모의 수업 원본 결과](assets/fresh82-amd/standard.json)에서는 60점 → 100점 → 복원 후 60점, 세 제출본과 정산 방식별 CSV·ZIP·검사기, 학생별 PDF·다운로드 이력, 로그아웃을 확인했습니다. 결과 변경 사례 44건을 거부했습니다. 원본에 접근할 수 없는 조건이므로 원본의 최신 데이터와 전체 복원 이력은 직접 대조하지 못했습니다. 웹 브라우저나 실제 Google 인증 시험은 포함하지 않았습니다.

[검사기 회귀시험 113건](assets/fresh82-amd/tests.json)과 [보존한 원시 결과 재대조](assets/fresh82-amd/recheck.md)를 통과했습니다. 이전 실행의 중단 원인을 특정하거나 다른 운영 환경에서도 같은 결과가 나온다고 결론 내릴 수 없습니다.

[검사기 회귀시험 97건](assets/fresh80-amd/tests.json)은 기존에 중단된 실행을 완료로 판정하지 않는지, 재시도 기록과 실패 자료가 보존되는지 확인합니다. [입력 목록](assets/fresh80-amd/staged.sha256) · [검사기 지문](assets/fresh80-amd/verifier.sha256) · [보존량](assets/fresh80-amd/storage.json) · [결과 파일 지문](assets/fresh80-amd/SHA256SUMS)

### 재현과 판정

6차 비교에는 [Node.js 24.18.0 공식 배포 기록](https://nodejs.org/en/blog/release/v24.18.0)의 Linux x64 보관 파일을 사용합니다. 별도 시험 환경에서만 실행합니다. [실제 입력 확인](assets/field82/runtime.json)에서 압축 파일은 57,224,421바이트, 포함된 npm은 11.16.0입니다. 5차의 Node.js 26.15.1과 npm 11.21.3에서 두 프로그램이 함께 바뀌었으므로 Node.js 단독 효과로 해석하지 않습니다.

[비교용 시험 코드](../../tests/isolated/classroom_vm/fresh_node24.py)는 5차와 동일한 CPU 프로필, 제한 시간, 학생 모의 수업 및 복원 절차를 사용합니다. 투입 전 TAR 174,489,600바이트와 그 안의 파일 97개 목록을 각각 5차와 대조했습니다. 기존 프로그램이 설치된 장비에서는 [내부·외부 경로 연속 점검](../operations/readiness-62.md), 별도의 빈 Ubuntu 장비에서는 [웹 서버 종료 진단](../operations/web-diagnosis-62.md)을 사용합니다.

5차는 [검사기 시험 103건](assets/fresh81-amd/tests.json)과 [환경 및 커널 집계](assets/fresh81-amd/profile.json)를 남겼습니다. [새 입력](assets/fresh81-amd/staged.sha256) 97개 중 직전 회차와 달라진 항목은 시험용 `fast_update_trial` 한 개입니다. [코드 지문](assets/fresh81-amd/verifier.sha256)과 [자료 지문](assets/fresh81-amd/SHA256SUMS)을 확인한 뒤 아래처럼 읽기 전용으로 검사합니다. 보존한 실패 회차에 `--verify`를 실행하면 `Incomplete x86 guest trial`로 종료 코드 1을 반환해야 합니다. 같은 결과 경로를 덮어쓰지 마세요.

```sh
media="$(cd ../output && pwd -P)"
vm=tests/isolated/classroom_vm/fresh_x86_profile.py
python3.12 -ISB "$vm" --media "$media" --check-inputs
python3.12 -ISB "$vm" --media "$media" \
  --output "$PWD/build/fresh81-amd/nehalem" --verify
```

다음 인수 시험은 기관의 운영 장비와 분리한 Ubuntu 24.04 x86-64 실물 장비에서 수행합니다. 최초 설치와 원본 분리 복원 각각에서 [수업 전 서버 점검](../operations/readiness-62.md)을 실행합니다. 시작 직후 멈추면 재시작하기 전에 시작·중단 시각과 해당 실행의 종료 상태, 관련 로그의 첫 오류 유형을 대조합니다. 실제 수강 명단과 원본 백업은 시험에 사용하지 않습니다.

개발용 Apple Silicon Mac에서 격리된 Docker 환경과 내부 원본을 준비합니다. 빈 시험 환경을 만들 때만 Ubuntu 패키지를 받습니다. 아래에서 `--check-inputs`는 파일을 검사하고, `--fresh-builder`가 실제 시험을 진행합니다. 두 명령 모두 Python 3.12 일반 계정으로 실행합니다.

```sh
set -eu
umask 077
media="$(cd ../output && pwd -P)"
vm=tests/isolated/classroom_vm/fresh_amd64.py
node="$PWD/build/python-professor-check/post18/ubuntu/node-v26.15.1-linux-x64.tar.gz"
python3.12 -ISB "$vm" --media "$media" --check-inputs
run="$(mktemp -d "$PWD/build/fresh-x86.XXXXXXXX")"
python3.12 -ISB "$vm" --media "$media" --output "$run/standard" \
  --fresh-builder --work "$run/builder" --node "$node"
python3.12 -ISB "$vm" --media "$media" --output "$run/standard" --verify
```

기존 시험의 전용 빌더를 재사용할 때는 `--fresh-builder`를 `--reuse-builder`로 바꾸고 `--work`에 이전 준비 경로, `--output`에 **새 경로**를 지정합니다. 재사용한 빌더는 자동으로 정리하지 않습니다. `--verify`는 완료된 결과와 원본을 다시 읽습니다.

통과하려면 동일한 한 번의 실행에서 최초 기동과 복원 후 기동, 내부·HTTPS 확인, 이전 IDE 세션 거절, 개인 자료 확인과 재제출 후 **최신 60점·이전 최고 100점**을 확인해야 합니다. 복원 기동이 재시도로만 성공했다면 종료 코드 2로 기록하고 자료를 보존합니다.

## Ubuntu ARM64에서 원본을 분리한 복원

실제 ZIP에서 표준판은 채점기를 처음 등록하고 Google 연동판은 같은 이미지를 다시 확인했습니다. 두 설치 모두 계정과 수업을 처음부터 만들었습니다. 기관 로그인 화면의 인증 앱 등록, 내부·HTTPS 각 8개 경로, 분반별 Next.js 연결, 제출 이력, 개인 자료와 성적 내보내기를 확인했습니다. [원본 검증 결과](assets/fresh79-arm/verified.json)와 [입력 파일 지문](assets/fresh79-arm/staged.sha256)은 별도 보관했습니다.

제출 두 건을 받은 뒤 [최종 백업](../operations/final-backup-62.md)을 만들었습니다. 원본에 접근할 수 없는 상태에서 같은 가상 머신의 동일 경로에 다시 설치하고 복원했습니다. 로그인 권한, 개인 PDF와 다운로드 이력, IDE 저장본 두 건과 확장 한 건을 확인했습니다. 기존 IDE 세션은 무효화됐고 재제출 후 최신 60점과 이전 최고 100점이 유지됐습니다. 반납 직전의 원본과 실시간으로 대조할 수 없으므로 실제 운영에서는 담당자가 기록의 최신성, 권한과 파기 이력을 다시 확인해야 합니다.

잘못된 백업 지문, 기록 발급 이후 파일 변경, 기록 재사용, 기록 지문 불일치, 변경된 파기 내역, 잘못된 확인, 중복 복원까지 판별 7개 상황을 거절했습니다. 호스트 검사에서도 [변조된 결과 40개씩](assets/fresh79-arm/negative.json)을 모두 거절했습니다. 표준판 396.0초, Google 연동판 394.2초는 이 시험의 실행 시간입니다.

Apple Silicon의 전용 가상화 환경에서 서버 원본 외에 .62 최종 백업 도구, .46 현장 검사본의 시험 의존성, 고정된 Linux ARM64 Node.js 파일이 필요합니다. 첫 시도에서 빠진 시험 의존성을 추가해 처음부터 다시 실행했습니다. 두 번째 명령은 보관한 원시 결과를 재검사하며 가상 머신을 시작하지 않습니다.

```sh
umask 077
media="$(cd ../output && pwd -P)"
out="$PWD/build/ubuntu-arm64-fresh-check"
python3.12 -ISB tests/isolated/classroom_vm/fresh_arm64.py "$out" --media "$media" --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
python3.12 -ISB tests/isolated/classroom_vm/fresh_arm64.py "$out" --media "$media" --verify
```

[가상 장비용 임시 자료](assets/fresh79-arm/storage.json) 52,861,809,394바이트를 정리하고 재검증에 필요한 원시 기록 4,229,791바이트를 남겼습니다. 가상 디스크에는 빈 구간이 있습니다. 정리 직전·직후 측정한 두 차례의 여유 공간 변화는 각각 +4,407,418,880바이트와 +8,245,628,928바이트였습니다. [가상 장비 증거 목록](assets/fresh79-arm/SHA256SUMS)

실행 이후 호스트 쪽 정리 순서를 보강했습니다. 새 실행에서는 복제본을 지우기 전에 원본 목록을 다시 만들고 거절 조건까지 검사합니다. 최종 기록은 기본 디스크와 준비 파일, 복제본과 입력 파일의 크기를 따로 표시합니다. [호스트 회귀시험 21건](assets/fresh79-check/arm-tests.json)에서 원본 변경, 검사 실패, 입력 파일 교체 시 모의 디스크를 보존하는 경우까지 확인했습니다. 보강 후 기존 가상 머신의 원시 기록으로 `--verify`를 통과하고 [원본 입력 재생성부터 정리까지](assets/fresh79-check/replay.json) 다시 검사했습니다. 이 추가 검사는 실제 실행 로그와 원시 결과를 재생했으며 가상 머신을 다시 부팅하지 않았습니다.

## 받는 사람이 확인하는 화면

[데스크톱](assets/fresh79/select-1366.png) · [휴대폰 너비](assets/fresh79/select-375.png) · [장비 준비](assets/fresh79/prepare.png) · [첫 수업](assets/fresh79/classroom.png)

- [검증 화면 시험](assets/fresh79/receiver.json)에서 오프라인 Chrome으로 장비와 로그인 방식 여섯 조합을 선택했습니다. 실제 기본 ZIP을 8 MiB 단위로 읽고 각 구간을 순서대로 대조했습니다. 파일명·크기·마지막 바이트, 공개키 지문 누락·오류, 다른 서명 목록, 서명 검사를 건너뛰는 전환, 검사 중 선택 변경을 포함한 거절 조건 8개가 통과했습니다.
- **발행자 확인은 미완료입니다.** 일회용 시험 키로 올바른 서명과 오류 처리를 확인했습니다. 서명은 신규 설치용 `scripts/classroom62/delivery.json` 기준입니다. 갱신용 서명과 혼용하지 마세요. 새로고침 시 파일 선택과 결과는 초기화됩니다.
- [시작 화면 시험](assets/fresh79/browser.json)에서 5단계 × 화면 너비 5개 × 밝은·어두운 테마를 확인했습니다. 이전·다음 이동, 조합별 설정 화면 너비 16개, 같은 호스트의 포트 분리와 도메인별 443 설정, .62 운영 상태 수용과 .61 결과 거절, 역할별 안내 27개를 확인했습니다. 두 화면 시험 모두 외부 요청과 브라우저 오류는 0건이었습니다.
- 교수자용 [독립 안내](../guide/first-class-62.html)는 설치 ZIP 없이도 사용합니다. [추가 브라우저 검사](assets/fresh79-check/browser.json)에서 학번·비밀번호와 Google 방식을 선택해 교수자·전산 담당자·학생용 HTML 여섯 개를 다시 열었습니다. 학생용에는 안내 한 개만 있고 입력 폼, 스크립트와 관리자 명령이 없습니다.

## 개발팀에서 한 조합만 만들기

저장소 최상위에서 Python 3.12 일반 계정으로 실행합니다. `../output`은 내부 보관 경로입니다. Git에 배포용 원본은 들어 있지 않습니다. 대상 조합의 .61 서버 원본, .62 갱신·교체 ZIP, .61 좌석 도구와 .55 Python 채점기의 보관 원본을 사용합니다. 빌드 PC에서 서버를 메모리에 조립하며 이전 버전의 설치 프로그램을 실행하지 않습니다.

```sh
umask 077
media="$(cd ../output && pwd -P)"
screen="$(cd .. && pwd -P)/Autograde-Classroom-Check-R10.49.62.html"
kit="$media/Autograde-Classroom-R10.49.62"
python3.12 -IB scripts/build_classroom62.py --media "$media" --catalog
python3.12 -IB scripts/build_classroom62.py --media "$media" --target ubuntu-amd64 --edition standard --output "$kit" --check
python3.12 -IB scripts/build_classroom62.py --receiver "$screen" --check
python3.12 -IB scripts/check_institution_release.py --release 62 --media "$media" --compare-source --check-classroom ubuntu-amd64 standard "$kit" "$screen"
```

`--catalog`는 여섯 조합의 원본이 모두 필요합니다. 설치본을 처음 만들 때만 새 경로에 `--check`를 빼고 실행하세요. 기존 폴더에 덮어쓰지 않습니다. 예를 들어 Google 연동판 Mac을 요청받으면 다음 명령을 사용합니다.

```sh
python3.12 -IB scripts/build_classroom62.py --media "$media" --target macos-arm64 --edition google --output "$media/Autograde-Classroom-R10.49.62-google-macos-arm64"
```

`--check-classroom`은 조합, ZIP의 정확한 바이트와 검증기까지 비교합니다. 이 옵션 없이 갱신·교체만 검사한 결과의 `update_only`는 신규 설치본을 판정하지 않습니다. 신규 설치·갱신·최종 백업까지 함께 확인한 [대조 결과](assets/fresh79/institution.json)에서도 `production_approved`와 `signed`는 거짓입니다.

## 시험 재현과 정리

### 개발 PC에서 회귀시험 한 번에 실행

Python 3.12 시험 가상환경에서 pytest와 프로젝트 시험 의존성을 준비합니다. 이 회차에는 Node.js 26.13.0을 사용했습니다. 위의 `media` 경로에 검사용 원본을 모두 준비하고, 매번 기존 경로와 겹치지 않는 결과 폴더를 지정하세요.

```sh
umask 077
media="$(cd ../output && pwd -P)"
run="$(mktemp -d /private/tmp/ag-regression62.XXXXXXXX)"
python3.12 -IB scripts/build_classroom62.py --media "$media" --catalog --regression "$run/check"
```

[회귀시험 결과](assets/fresh79-check/regression.json)는 15개 모듈 251건 통과입니다. [첫 검사 240건](assets/fresh79/tests.json)에 독립 안내, 보관 증거 대조, 실패 시 작업물 보존 등 11건을 추가했습니다. 중복 실행한 검사는 합산하지 않았습니다. [추가 검사 지문](assets/fresh79-check/SHA256SUMS)

여섯 조합의 목록과 독립 검증 화면을 검사 전후로 비교합니다. 실패·누락·건너뛴 검사나 원본 변경이 있으면 정리하지 않습니다. 성공 기록 `verified.json`을 다시 읽고 전용 임시 파일을 정리한 뒤 `summary.json`에 `scratch_removed: true`를 기록합니다. 마지막 회차에서 정리한 임시 파일은 239,481,024바이트입니다. 실패한 경우 결과 폴더의 `work-*/tests.log`와 `results.xml`을 확인하세요. 같은 경로를 다시 사용하면 기존 자료를 보존하고 중단합니다.

### 브라우저와 설치 확인

Apple Silicon Mac의 격리된 시험 계정에 Python 3.12, Playwright, Chrome, 서버 필수 도구, 로컬 Docker와 미리 확보한 채점·검사 이미지를 준비합니다. 위 변수와 기본 파일을 사용합니다. 각 검사는 새 경로가 필요합니다.

```sh
run="$(mktemp -d /private/tmp/ag-fresh62.XXXXXXXX)"
python3.12 -IB tests/isolated/check_classroom62_receiver.py --media "$media" --folder "$kit" --screen "$screen" --output "$run/receiver"
python3.12 -IB tests/isolated/check_classroom62_flow.py --media "$media" --output "$run/browser"
image="$(docker image inspect python:3.12-slim-bookworm --format '{{.Id}}')"
python3.12 -IB tests/isolated/check_classroom61_linux.py --release 62 --media "$media" --image "$image" --output "$run/linux"
python3.12 -IB tests/isolated/check_classroom62_install.py --media "$media" --edition standard --output "$run/standard"
python3.12 -IB tests/isolated/check_classroom62_install.py --media "$media" --edition google --output "$run/google"
```

[자동 정리 기준](../operations/build-storage.md)에 따라 검증 기록을 다시 읽은 뒤 해당 시험 전용 폴더를 정리합니다. [첫 검사 범위의 기록](assets/fresh79/storage.json)은 자동·후속 정리한 임시 파일 크기 합계 4,312,152,574바이트입니다. 가상 머신과 추가 회귀시험은 제외했습니다. 실제 디스크 여유량의 변화는 측정하지 않았습니다.

기본 ZIP 164,690,124바이트만 보관했습니다. 다른 다섯 조합을 요청 때 생성해 상시 보관량을 813,403,186바이트 줄입니다. 이 차이는 삭제한 용량에 더하지 않습니다.

## 외부 공급 전

미서명 시험용 ZIP입니다. [변경 구성품과 도구의 권리 검토](../operations/receipt-scope-62.md), 확정된 소스로 재빌드한 파일과 발행자 서명 대조, 독립된 담당자의 수령 검사, 실물 장비 간 복원과 학교망 좌석 교대, 실제 외부 인증 시험이 남아 있습니다.
