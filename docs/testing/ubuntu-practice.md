# 단일 파일 Ubuntu 시험 도구 · R10.49.54

[실습실 사용 순서](../operations/ubuntu-practice.md) · [가상 장비 재현 절차](../../tests/isolated/classroom_vm/practice/README.md) · [증빙 SHA-256](assets/practice54/SHA256SUMS)

## 확인 범위

2026년 12월 27일 현재 **개발사 내부 시험용**이다. 네 가지 실행 파일 모두 같은 .54 서버 설치본과 점검 도구를 사용한다. 기존 설치 ZIP 6개와 갱신 ZIP은 바꾸지 않았다. 운영 서버, 학교 네트워크와 실제 학생 계정은 사용하지 않았다.

| 시험 | 결과 |
| --- | --- |
| Apple Silicon Mac에서 실행 파일 검사 | 네 파일 모두 [내부 구성 대조](assets/practice54/media.jsonl)를 통과했다. 이 단계에서는 수업 서비스를 시작하지 않았다. |
| Ubuntu 24.04 ARM64 가상 서버 | [사전 검사·설치·채점·복원](assets/practice54/arm64.json)에서 표준판과 Google 연동판을 확인했다. |
| Ubuntu 24.04 x86-64 에뮬레이션 | [두 판의 사전 검사](assets/practice54/amd64.json)에서 이미지 미등록을 감지했다. 이어서 단일 파일로 진행한 [전체 시험](assets/portal55/prior-54-amd64-failure.json)은 표준판의 재설치·복원 구간에서 중단됐다. Google 연동판은 사전 검사까지만 실행했다. [같은 서버 ZIP의 이전 시험](ubuntu-x86-classroom.md)은 별도 실행 절차를 사용했다. |
| 웹 안내 | [Chrome의 오프라인 화면](assets/practice54/browser/guide-layout.json)에서 너비 14종, 테마 2종, 판·기종·회차 12조합과 5가지 화면 상태를 확인했다. 총 1,680개 조합에서 가로 넘침, 메뉴 위치 이동과 콘솔 오류가 없었다. 명령 48개의 Bash 구문, 복사 성공과 권한 거부 후 선택 상태도 확인했다. |

### x86-64 전체 시험이 중단된 지점

표준판이 첫 수업과 백업 비교를 마치고 같은 경로에 재설치를 시작한 뒤 `restore`로 중단됐다. 이 오류는 교체 설치, 복원, 재시작, 재제출과 후속 검증을 한꺼번에 나타낸다. 어느 작업이 실패했는지, 시간 제한 때문인지는 확인되지 않았다. [시험 기록 검사기](../../tests/isolated/classroom_vm/practice/run.py)는 오류가 난 판과 단계만 출력한다. 게스트 메시지나 개인 경로를 복사하지 않으며 성공 기록을 발급하지 않는다. 해당 기종의 인수 시에는 전용 Ubuntu 장비에서 재시험해야 한다.

### 복사할 용량

이전에는 서버 ZIP 한 개, 점검 도구 한 개와 .46 진단 ZIP 전체가 필요했다. 이제 시험 서버에 해당 판의 .pyz 한 개만 복사한다. 이전 판의 앱은 포함하지 않는다. 아래 수치는 [실제 파일의 바이트 수](assets/practice54/comparison.json)다. 별도 운영체제와 Docker 등 장비 기본 도구는 합산에서 제외했다.

| 대상 | 기존 세 파일 | 단일 파일 | 절감 |
| --- | ---: | ---: | ---: |
| 표준판 x86-64 | 694,074,945 | 174,054,796 | 74.92% |
| Google 연동판 x86-64 | 695,139,938 | 175,119,777 | 74.81% |
| 표준판 ARM64 | 691,790,960 | 171,408,513 | 75.22% |
| Google 연동판 ARM64 | 692,855,684 | 172,473,225 | 75.11% |

### 장비 안에서 확인한 내용

패키지 설치용 빈 Ubuntu 이미지를 준비할 때 OS 저장소를 사용했다. 시험 단계에는 외부 네트워크 어댑터와 호스트의 Docker 소켓을 넣지 않았다. 두 CPU의 빈 Linux Docker에서 각각 두 실행 파일을 확인했다. 네 경우 모두 `needs_grader`, `ready=false`와 이미지 0개를 확인했다. 사전 검사에는 설치 권한을 주지 않았다.

ARM64에서는 첫 번째 표준판에만 `--install-grader`를 붙여 채점 이미지를 등록했다. 두 번째 Google 연동판은 기존 채점 이미지를 사용했다. 두 경우 모두 교수자 MFA, 합성 학생의 과제 수령·제출, 채점·결과 내보내기, 백업 후 재설치와 복원, 이전 IDE 세션 거부, 재제출을 확인했다. 웹과 API에서 **60 → 100 → 60점**을 확인했다. 이전 최고점은 100점이었다. 시험별로 정상 종료 2회, 남은 컨테이너 0개와 시험 임시 경로 정리도 확인했다.

실행 장비로 보낸 입력 파일의 지문과 종료 로그, 결과 디스크의 바이트와 제출 이력을 비교했다. 게스트가 만든 결과 HTML과 검증한 JSON에서 다시 만든 HTML도 일치했다. 원시 디스크·로그는 공개 증빙에 포함하지 않았다.

모의 수업에서 만든 [표준판 결과표](assets/practice54/examples/standard/RESULT.html)와 [Google 연동판 결과표](assets/practice54/examples/google/RESULT.html)는 합성 시험의 예시다. 두 시험에 걸린 시간은 각각 265.5초와 280.8초였다. 가상 장비에서 관측한 시간으로 실습실의 성능을 예측하지 않는다.

### 화면으로 확인하기

[큰 화면](assets/practice54/browser/guide-1100.png) · [어두운 테마 390px](assets/practice54/browser/guide-390.png) · [실행 파일 대조](assets/practice54/browser/verified-file.png) · [수업 결과 대조](assets/practice54/browser/verified-report.png)

[브라우저 파일 검사](assets/practice54/browser/file-checks.json)에서는 실제 프로그램 4개, 이번 ARM64 두 수업 결과와 x86-64 형식 예시 2개를 구분했다. 잘못된 프로그램 3개와 점수, 중복 필드, 잘못된 자료형, 복원 상태, 다른 CPU, 비정상 크기·인코딩 등 잘못된 결과 20건을 거부했다. 이 화면은 판·기종과 일치하는 표준 기록인지 확인한다. 원본 생성 시각과 담당자의 서명을 확인하지 않으며 실행 장비와 회차를 증명할 수 없다.

## 조립과 재검사

개발사에서만 원본 자료를 보관한다. `Autograde-Server-R10.49.54`, `Autograde-Station-R10.49.54`, `Autograde-Ubuntu-Field-R10.49.46` 폴더를 같은 상위 경로에 놓는다. [빌드 도구](../../scripts/build_station_one.py)는 원본의 고정된 지문으로 검증한 파일만 선택한다. 설치·채점 프로그램을 실행하지 않는다.

```bash
umask 077
MEDIA="$(cd ../output && pwd -P)"
KIT="$MEDIA/Autograde-Practice-R10.49.54"
python3.12 -ISB scripts/build_station_one.py --media "$MEDIA" --output "$KIT"
python3.12 -ISB scripts/build_station_one.py --media "$MEDIA" --output "$KIT" --check
```

처음 만드는 경우에만 첫 번째 명령을 실행한다. 이미 있는 폴더는 마지막 명령으로 검사한다. [초기 조립 결과](assets/practice54/built.json)와 [재생성 검사](assets/practice54/compared.json)에 파일별 지문이 있다. `SHA256SUMS` 파일의 SHA-256은 `93670ef3987547d06811a8198d1bc419c66abe64bf68a7f2c84488977a9e90a2`이다. 이 값은 내부 시험본 대조용이다. 기관에 전달하려면 독립적인 발행자 확인이 필요하다.

[회귀 검사](assets/practice54/checks.json)는 시험 14개 파일에서 360건이 통과했다. 도구·CPU·설치판 혼합, 누락한 파일, 검사 중 교체, 출력 경로 충돌, 원격 Docker 주소, 사용자 동의 없이 이미지 설치, 오류 메시지에 비공개 값 노출, 잘못된 점수·복원 결과를 검사했다. 예시는 저장소 루트에서 pytest와 Playwright가 있는 Python 환경을 사용한다.

```bash
export PYTHONPATH="$PWD:$PWD/src" AUTOGRADE_SOURCE_TEST_KITS="$MEDIA"
python3.12 -B -m pytest -p no:cacheprovider -q --tb=short \
  tests/unit/test_{station_media,station_one_builder,station_one_entry,station_one_guide,station_one_results,station_guide,station_package,practice_vm,portal_classroom_station,portal_trial,fit_acceptance,fit_update,installed_fit,operations_vm_fit}.py
RUN="$(mktemp -d)"
python3.12 -IB tests/isolated/check_station_one_guide.py --guide "$KIT/START.html" --output "$RUN/ui"
python3.12 -IB tests/isolated/check_station_one_files.py --guide "$KIT/START.html" \
  --arm-verified docs/testing/assets/practice54/arm64.json --output "$RUN/files"
```

## 남은 확인

- [ARM64 구성](assets/practice54/components-arm64.json)과 [x86-64 구성](assets/practice54/components-amd64.json)은 채점기 1개와 wheel 25개씩을 포함한다. 중복 지문을 제거한 wheel 27개 중 22개가 [.54 서버 출처 자료](server-sources-54.md)와 일치한다. `iniconfig`, `packaging`, `pluggy`, `Pygments`, `pytest` 5개와 동봉 채점 이미지는 내부 시험용으로 따로 관리한다. 서버 검토 기록을 이 자료의 사용·재배포 승인으로 확대하지 않는다.
- 전용 x86-64 장비에서 새 한 파일 절차로 실제 모의 수업과 복원을 확인하고, 기관별로 좌석 교대, 외부 도메인과 인증서, 실계정 연동과 수업 규모의 부하를 검증해야 한다. Google 연동판 시험은 합성 설정으로 수행했다.
- 실제 고객 인계는 발행자 서명, 배포 권리 검토와 기관 인수 기록이 필요하다. [상용화 준비 현황](../operations/commercial-readiness.md)
