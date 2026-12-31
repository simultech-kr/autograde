# 전용 채점 엔진 검증 · R10.49.62

[기관 운영 절차](../operations/engine-62.md) · [설치 담당자 화면](assets/grader83/light.png) · [휴대폰 화면](assets/grader83/dark.png) · [디스크 정리 내역](../operations/build-storage.md)

**내부 평가판입니다.** 목표는 학생 제출물과 점수를 일반 디스크에 보존하면서 Python 채점기의 반복적인 디스크 쓰기와 결과 대기 시간을 줄이는 것입니다. 실제 학교 장비의 수용 인원이나 공급을 승인하는 시험은 아닙니다.

채점 도중 엔진을 정지하거나 정지한 상태에서 제출하는 두 가지 시험은 [접수 추적과 교수자 복구 검증](queue-62.md)에 별도로 기록합니다.

## 40명 동시 제출

**결과가 보일 때까지 걸린 시간의 P95는 최초 제출에서 48.27초에서 7.74초로, 재제출에서 48.01초에서 7.70초로 줄었습니다.** 각 조건에서 두 회차의 P95 중앙값을 비교했습니다. 한 회차의 P95는 40명 중 38번째로 빠른 학생이 제출을 누른 뒤 해당 점수를 처음 확인한 시간입니다.

[허용 시간을 바꿔 비교하기](assets/grader83/comparison.html) · [한 장으로 보기](assets/grader83/comparison.png) · [네 회차의 수치와 조건](assets/engine83-arm/summary.json)

| 시험 순서 | 첫 제출 P95 / 최장 | 재제출 P95 / 최장 | 가상 디스크 쓰기 |
| --- | ---: | ---: | ---: |
| [① 디스크](assets/engine83-arm/01-disk.json) | 48.303 / 48.524초 | 48.421 / 48.599초 | 2.826 GB |
| [② 임시 저장소](assets/engine83-arm/02-ram.json) | 6.952 / 7.355초 | 7.209 / 7.390초 | 1.619 GB |
| [③ 임시 저장소](assets/engine83-arm/03-ram.json) | 8.533 / 8.833초 | 8.185 / 8.670초 | 1.617 GB |
| [④ 디스크](assets/engine83-arm/04-disk.json) | 48.234 / 48.441초 | 47.608 / 48.936초 | 2.824 GB |

예시 기준은 P95 45초, 최장 60초입니다. 디스크에서는 P95를 네 번 모두 넘겼고, 임시 저장소에서는 두 기준을 모두 충족했습니다. 가장 느린 임시 저장소 결과는 8.833초였습니다. 고객 인수 시에는 [기관이 합의한 기준](../operations/classroom-timing-62.md)을 따릅니다.

- **점수와 격리** · 4회에 걸쳐 학생 화면의 결과 320건, 이전 최고점 160건, 복원 후 최신 결과 160건을 확인했습니다. 웹 429 응답 및 혼잡 재시도는 없었습니다. 답안마다 5개 테스트를 독립적인 컨테이너에서 실행해 첫 제출·재제출에 1,600개를 사용했습니다. 매 회차 사전 검사 40개와 후속 검사 4개는 별도입니다.
- **시간과 쓰기 작업** · 접수부터 채점 시작까지의 대기 시간 P95의 중앙값은 첫 제출 36.003초에서 3.014초, 재제출 35.880초에서 2.969초로 줄었습니다. 컨테이너 생성부터 삭제까지의 개별 테스트 P95는 1.337~1.352초와 0.189~0.190초였습니다. 설치와 준비를 포함한 회차당 가상 디스크 쓰기 평균은 약 42.7% 감소했습니다. 이 값은 파일 보관 용량이나 물리 SSD 수명 측정치와 다릅니다.
- **범위** · Ubuntu 24.04 ARM64 가상 머신 한 대에서 CPU 8개, 메모리 8 GiB, 작업자 8개로 측정했습니다. Google 연동판의 모의 분반이며 실제 Google 로그인은 사용하지 않았습니다. Windows나 x86-64 장비 또는 실물 학교 서버에 그대로 적용할 수 없습니다.
- **비교 방식** · 매 회차 새 엔진을 실행했습니다. 디스크는 같은 소켓과 설정으로 직접 연결했고, 임시 저장소에서는 전용 운영 도구로 연결했습니다. 두 조건 모두 SQLite와 읽기 전용 입력은 일반 디스크에 유지했습니다. 같은 가상 머신의 두 조건에 각각 두 번뿐인 비교이며 별도 장비나 장기 부하 시험은 남아 있습니다. 이 비교는 systemd를 사용하지 않아 서비스 시험과 구분합니다.
- **중단과 재시험** · 처음 시도한 디스크 회차는 채점을 마친 뒤 하위 마운트가 남아 해제에 실패했습니다. 이 회차는 표에 포함하지 않았습니다. 빈 엔진으로 재현하고 시험 전용 경로 안의 하위 마운트부터 일반 해제하도록 시험기를 수정했습니다. 위 네 회차에서 임시 영역은 직접 해제됐습니다. 기본 Docker 소켓 연결은 0건입니다. [게스트 시험 기록](assets/engine83-arm/vm.json) · [정리 내역](assets/engine83-arm/storage.json)

## 전용 도구

[구성 파일별 SHA-256](assets/grader83/issued.json)과 [원본 생성기](../../scripts/build_engine83.py)를 확인합니다. 합계 54,102바이트에는 실행 도구, 서비스와 설정 파일, 오프라인 화면, 운영 안내, 지문 목록만 포함됩니다. 원래 릴리스의 통합 ZIP 안에서 승인한 채점기만 꺼내고 점검 후 임시 사본을 정리합니다. 별도 이미지 다운로드가 필요하지 않습니다.

[회귀시험 1,120건](assets/grader83/regression.json)에는 전용 엔진 관련 222건과 기존 설치·작업자·운영 도구 및 Windows 관련 검사도 포함됩니다. [절차와 정리 기록](../operations/build-storage.md#최근-실습실-회귀시험) · [검증 자료 지문](assets/grader83/SHA256SUMS) · [검사기와 관련 소스 지문](assets/grader83/sources.json)

- 실행 도구 SHA-256은 `89c9d55fd72bb43017c3a278aa3bab45941cc315010fd3ba26f4878dd86f2540`입니다.
- 이 세트의 `SHA256SUMS` 지문은 `3cfd6fffc03d3587fbbc12fae46f8ca131a2325f3cf1cd7f9e85fe6efdd3b55a`입니다. 지문 대조와 배포자 서명 확인은 별도 단계입니다.
- [서비스 설정](../../scripts/grading/engine83/autograde-grader.service)은 관리자가 별도 시험 장비에서 등록합니다. 기본 Docker 소켓이나 일반 저장소 설정을 덮어쓰지 않습니다. [운영 명령](../../scripts/engine83.py)은 전용 소켓·그룹·설정·엔진·이미지 확인 후 하위 프로세스에만 연결을 전달합니다. 사용자 컨텍스트는 저장하지 않습니다.
- [도구 회귀시험](../../tests/unit/test_engine83.py)과 [설치 원본 오류 시험](../../tests/unit/test_engine83_media.py)에서 다른 CPU·지문, 바뀐 엔진·소켓, 이미 사용 중인 서버, 권한 부족, 경로 변경, 이미지 불일치, 등록 실패를 구분합니다. 네 가지 Ubuntu 원본의 지문이 내장돼 있지만 실제 엔진 시험 대상은 ARM64입니다.

## 서비스 시작과 종료

Ubuntu 24.04 ARM64 가상 머신의 PID 1은 systemd 255입니다. Docker 29.1.3과 Node.js 26.15.1을 설치한 게스트에서 관리자는 `autograde-grader.service`를 기동하고 일반 운영 계정은 전용 소켓으로 명령을 실행했습니다. 설치판은 학번 로그인 표준판입니다. 호스트 네트워크와 공유 폴더를 연결하지 않았습니다.

| 확인한 조건 | 관찰 결과 |
| --- | --- |
| 기본 소켓 경로에 시험 소켓이 있음 | 시작을 거부했습니다. 기존 소켓을 보존했고 연결은 없었습니다. |
| 첫 기동과 두 번째 기동 | 매번 빈 저장소에서 시작했습니다. `needs_grader → installed → ready → passed → present`를 확인했습니다. |
| 저장 위치 | 서비스가 쓰는 마운트 공간의 1,536 MiB tmpfs, 모드 0700, nodev·nosuid, 내장 containerd 하위 경로를 확인했습니다. |
| 운영 계정 | UID 1000, 전용 그룹, 소켓 0660입니다. 일반 docker 그룹의 멤버가 아닙니다. 선택된 Node.js 경로를 유지하고 시스템 Docker를 사용했습니다. |
| 정지 | 두 번 모두 도구가 `unavailable`을 반환했습니다. 전용 실행 경로를 제거했고 남은 컨테이너와 마운트는 0개였습니다. |

[가상 머신 결과](assets/engine-unit83-arm/summary.json) · [기동 순서](assets/engine-unit83-arm/console.json) · [검증기 시험](assets/engine-unit83-arm/tests.json) · [임시 디스크 정리](assets/engine-unit83-arm/storage.json)

`status`는 현재 엔진과 이미지의 식별 정보를 확인합니다. 호스트에서 임의로 시작한 데몬의 실제 메모리 마운트를 증명하지는 않습니다. 전용 유닛의 시작 후 검사와 서비스 기록을 함께 확인하세요. 소켓 권한을 가진 운영자는 호스트 관리자 수준의 작업을 할 수 있습니다. [권한과 운영 조건](../operations/engine-62.md#서비스-등록)을 먼저 검토합니다.

## 포털과 채점기를 함께 재시작

**시험용 학생이 재시작 뒤 다시 제출했을 때 최신 점수는 60점이고 이전 최고점은 100점이었습니다.** 별도 표준판 Ubuntu ARM64 가상 머신을 한 번 설치했습니다. 두 차례의 서비스 가동 모두 전용 엔진의 채점 컨테이너가 종료된 이벤트를 확인했습니다.

| 순서 | 실제 확인한 내용 |
| --- | --- |
| 1. 과제 수령과 제출 | MFA, HTTPS 접속, 수령과 제출을 확인했습니다. 첫 점수는 60점, 다음 점수는 100점이고 이전 최고점은 60점입니다. |
| 2. 서비스 정지 | 포털과 전용 엔진을 차례로 중지했습니다. 운영 도구는 `unavailable`을 반환했습니다. |
| 3. 빈 엔진에서 복구 | `needs_grader`를 확인하고 원본 설치 ZIP에서 채점기만 다시 등록했습니다. 중지한 포털의 SQLite와 존재하는 WAL 파일의 위치, 파일 식별자와 SHA-256이 엔진 재기동 전후 일치했습니다. |
| 4. 기존 계정으로 재제출 | 최근 순으로 100점과 60점을 조회했습니다. 세 번째 답안은 60점이었고 이전 최고점은 100점이었습니다. 세 제출본의 코드 지문도 대조했습니다. |
| 5. 로그아웃과 종료 | 로그아웃을 확인하고 포털과 엔진을 다시 정지했습니다. 잔류 마운트와 컨테이너는 0개였습니다. |

이 검사는 게스트 내부의 HTTPS 요청과 응답을 대조합니다. 실제 IDE 창이나 브라우저 조작, 전원 차단 또는 별도 장비로의 데이터 복원은 포함하지 않습니다. [확인 결과](assets/engine-portal83-arm/summary.json) · [서비스 순서](assets/engine-portal83-arm/console.json) · [시험기](../../tests/isolated/classroom_vm/practice/engine_portal83.py)

## 오프라인 운영 화면

설치 안내는 장비 확인부터 종료·복구까지 같은 상단 메뉴를 사용합니다. 기관 담당자가 자바스크립트를 끄면 모든 단계를 한 문서에서 읽을 수 있습니다. 다섯 가지 화면 폭(320~1,366px), 두 테마, 다섯 단계의 50개 조합과 비교 화면 10개 조합을 Chrome에서 확인했습니다. 뒤로 가기와 키보드 이동, 비교 기준 1·30·45·60초, 출력 시 전체 절차와 비교표 한 장을 점검했습니다. 외부 요청과 브라우저 오류는 없었습니다. [화면 검증 기록](assets/grader83/browser.json)

## 현장 적용 전 확인

1. 별도 실물 장비에서 기관의 실제 저장장치, 메모리, 수업 인원과 합의한 기준으로 다시 측정합니다. 준비 단계의 메모리 사용, 시험 중 여유, 스왑과 장애 기록을 확인합니다. 기본 설정의 작업자 수를 임의로 올리지 않습니다.
2. 포털을 중지한 뒤 엔진을 종료합니다. 장비를 재부팅하고 원본 ZIP으로 다시 준비해 점수·제출 이력, 백업과 복원 절차를 확인합니다. 전원 차단, 메모리 부족 중 접수와 대기열 복구는 별도 시험이 필요합니다.
3. 학교 네트워크의 HTTPS 경로와 실제 IDE 좌석, Google 계정 사용 시 외부 로그인, 관리자 권한과 백업 접근, 서명과 재배포 조건을 별도 승인합니다. 미충족 조건이 있으면 기존 검증 구성을 유지합니다.

## 기록 다시 확인하기

저장소 루트에서 Python 3.12로 실행합니다. 아래 재검사에는 가상 머신이나 Docker 실행이 필요하지 않습니다.

```sh
vm=tests/isolated/classroom_vm/practice
assets="$PWD/docs/testing/assets"
python3.12 -ISB "$vm/engine_unit83.py" "$assets/engine-unit83-arm" --replay
python3.12 -ISB "$vm/engine_portal83.py" "$assets/engine-portal83-arm" --replay
python3.12 -ISB "$vm/engine83.py" "$assets/engine83-arm" --summarize
python3.12 -ISB "$vm/engine_report83.py" "$assets/engine83-arm" "$assets/engine-unit83-arm" "$assets/grader83/comparison.html" --check
```

배포 담당자는 아래 명령으로 기존 폴더와 원본 생성을 대조합니다. 새로 만들 때만 `--check`를 뺍니다. 생성기는 이미 있는 폴더를 덮어쓰지 않습니다. 오프라인 UI 검사는 Chrome 및 Playwright가 설치된 개발 환경에서 수행합니다.

```sh
media="$(cd ../output && pwd -P)"
python3.12 -ISB scripts/build_engine83.py --output "$media" --check
run="$(mktemp -d "$PWD/build/engine-ui.XXXXXXXX")"
python3.12 -IB tests/isolated/check_engine83_page.py --media "$media" --output "$run/check" --compare
```

## 가상 머신으로 다시 시험하기

[가상 머신 준비](../../tests/isolated/classroom_vm/FIRST_CLASS.md)를 마친 Apple Silicon Mac의 일반 계정에서만 진행합니다. Ubuntu용 Node.js 원본과 기존 오프라인 평가 자료를 준비합니다. 게스트 준비에는 내려받기가 필요할 수 있습니다. 시험은 외부 네트워크와 공유 폴더 없이 진행합니다. 시간 비교 중 다른 부하 시험을 함께 실행하지 않습니다.

```sh
set -e
umask 077
vm=tests/isolated/classroom_vm/practice
media="$(cd ../output && pwd -P)"
engine="$media/Autograde-Engine-R10.49.62/Autograde-Engine-R10.49.62.pyz"
node="$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
mkdir -p -m 0700 "$PWD/build/engine-unit83-arm"
unit="$(mktemp -d "$PWD/build/engine-unit83-arm/test.XXXXXXXX")"
rmdir "$unit"
python3.12 -ISB "$vm/engine_unit83.py" "$unit" --node "$node" --media "$media" --engine "$engine"
python3.12 -ISB "$vm/engine_unit83.py" "$unit" --verify
```

포털까지 시험하려면 앞에서 사용한 경로와 표준판 QA 입력을 준비합니다. 별도 시험 장비를 만들며 기존 장비를 재사용하지 않습니다.

```sh
mkdir -p -m 0700 "$PWD/build/engine-portal83-arm"
portal="$(mktemp -d "$PWD/build/engine-portal83-arm/test.XXXXXXXX")"
rmdir "$portal"
python3.12 -ISB "$vm/engine_portal83.py" "$portal" --node "$node" --media "$media" --engine "$engine"
python3.12 -ISB "$vm/engine_portal83.py" "$portal" --verify
```

별도 성능 시험은 위의 네 경로를 설정한 터미널에서 실행합니다. 새 폴더를 사용하세요. 모든 회차가 통과한 뒤에만 보존한 자료와 원본을 대조하고 시험용 디스크를 정리합니다. 실패하면 결과와 로그를 보존합니다.

```sh
run="$(mktemp -d "$PWD/build/engine-compare.XXXXXXXX")"
checker="$media/Autograde-Station-R10.49.62/arm64"
python3.12 -ISB "$vm/engine83.py" "$run/test" --node "$node" --media "$media" --checker "$checker" --product "$engine"
python3.12 -ISB "$vm/engine83.py" "$run/test/guest" --verify --media "$media" --checker "$checker" --product "$engine"
```
