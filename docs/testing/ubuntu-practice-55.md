# Ubuntu 모의 수업 도구 검증 · R10.49.55

[사용 절차](../operations/ubuntu-practice-55.md) · [서버 ZIP 시험](server-accounts-release.md) · [격리된 장비에서 재현](../../tests/isolated/classroom_vm/practice/PRACTICE55.md) · [상용화 준비 현황](../operations/commercial-readiness.md)

R10.49.55의 설치·운영 프로그램과 채점기, 검사용 Python 패키지 25개를 CPU와 설치판별로 한 파일에 담았다. 시험은 전용 Ubuntu 24.04 장비에서만 수행한다. 원격 기관에 배포하거나 운영 수업을 승인하는 절차는 포함하지 않는다.

## 운영자가 보는 화면

[모의 수업 화면](assets/practice55/browser/guide-1100.png) · [좁은 화면](assets/practice55/browser/guide-390.png) · [오류 코드 검색](assets/practice55/browser/help-320.png) · [결과 대조](assets/practice55/browser/verified-report.png)

- **탐색**은 파일 확인, 장비 점검, 모의 수업, 결과 확인의 네 단계로 고정했다. 설치판·CPU·회차를 바꿔도 단계의 위치와 순서는 같다. 대상이 달라지면 이전 파일 대조 결과를 지우고 채점 이미지 등록을 다시 선택하게 한다.
- **오류 안내**에서는 고정된 코드 35개를 검색할 수 있다. 폼 입력값과 서버의 원본 오류 메시지는 표시하지 않는다. 좁은 화면의 키보드 이동, 닫기와 초점 복귀를 확인했다.
- [Chrome 검증](assets/practice55/browser/guide-layout.json)은 가로 320~1366px의 14개 너비와 두 테마에서 1,680개 화면 조합을 점검했다. 메뉴 위치 변경, 잘린 문구, 가로 넘침, 외부 요청과 콘솔 오류가 없었다. 잘못된 파일 3개와 변형한 결과 50개는 거부했다. 명령 48개는 셸 구문을 확인했고 클립보드의 허용과 거절은 모의 처리했다.
- [결과표](assets/practice55/results/layout.json)는 10개 너비와 두 테마에서 80개 화면을 확인했다. [밝은 화면](assets/practice55/results/preview-1100.png)과 [어두운 화면](assets/practice55/results/preview-390.png)을 제공한다. 인쇄 미리보기는 네 유형 모두 A4 한 장이었다. x86-64 화면 예시는 레이아웃 검사용이다.

## 시험 기록을 구분하는 방법

| 검사 | 판독 범위 |
| --- | --- |
| [파일 대조](assets/practice55/media.jsonl) | 네 파일 모두 설치판과 서버 ZIP의 지문이 일치한다. 서비스는 실행하지 않는다. |
| [ARM64 가상 장비](assets/practice55/arm64.json) | 모의 수업 두 판의 결과, 채점 이미지 등록 여부, 권한 검사, 복원과 재제출 기록을 확인한다. |
| [Ubuntu x86-64 에뮬레이션](assets/practice55/amd64.json) | Ubuntu 24.04 게스트에서 표준판·Google 연동판의 실제 단일 파일을 실행했다. 수업, 백업·복원과 재제출을 통과했다. |
| 기관 장비 | 실제 학교망, 기관 계정, 실습실 좌석 교대, Google OAuth 및 Classroom 권한, 부하, 복구 시간은 현장 인수 항목이다. |

두 가상 장비에서 채점기 등록 전에 두 판을 점검했다. 각각 표준판이 이미지를 등록했고 Google 연동판은 같은 이미지를 재사용했다. 네 실행 모두 복원 뒤 포털과 API에서 제출 이력 **60 → 100 → 60점**, 이전 최고 **100점**을 확인했다. 각 실행에서 기동과 정상 종료를 두 번씩 확인했다.

| 모의 수업 내부 측정 시간 | 표준판 | Google 연동판 |
| --- | ---: | ---: |
| ARM64 가상 장비 | 268.1초 | 272.6초 |
| x86-64 소프트웨어 에뮬레이션 | 2,336.4초 | 2,426.8초 |

이 시간에는 가상화·에뮬레이션 비용이 포함된다. 실제 강의실 처리 속도나 동시 접속 보장 수치로 사용하지 않는다. 네 실행의 결과표를 다시 생성해 원래 지문과 대조했고 같은 기록을 Chrome에서 CPU·설치판별로 불러와 확인했다. [화면 검사 기록](assets/practice55/browser/guide-layout.json)의 `amd64_emulated_single_file_trials`가 실제 x86-64 모의 수업 기록이다. `amd64_contract_examples`는 형식 확인용 예시 두 건이다.

장비 검사에서 이미지가 없으면 `ok=true`여도 `code=needs_grader`, `ready=false`이다. 첫 판에만 이미지 등록을 허용하고 다음 판은 설치된 이미지를 사용한다. 완료된 실행만 `rehearsal.json`과 `RESULT.html`을 새 폴더에 함께 남긴다. 결과의 수치·자료형·필드 집합, 두 번의 기동과 정상 종료, 복원 전 IDE 연결 차단, 관리자 이력 복원과 일반 교수자의 이력 접근 거부(403)를 검사한다. 소요 시간은 양수만 허용하고 화면에서 기준 지문을 대조할 때만 0으로 정규화한다. 기록 대조는 발행자나 시험 장비의 신원을 인증하지 않는다.

이전 [R10.49.54의 x86-64 중단 기록](assets/portal55/prior-54-amd64-failure.json)은 복원용 새 설치부터 재제출까지를 `restore`로 합쳐서 표시했다. [같은 표준판의 재진단](assets/practice55/prior-54-diagnostic.json)에서는 기존 대기 시간을 유지하고 Ubuntu 24.04 x86-64 가상 장비에서 단계별 진행을 기록했다. 점검·설치·검사·첫 로그인·제출·동일 경로 교체·재제출을 거쳐 시험 프로세스가 종료값 0을 반환했다. 결과가 R10.49.54의 기준에 일치했고 가상 장비도 정상 종료됐다. **이전 중단은 재현되지 않았으며 원인은 미확정이다.** 이 진단에서는 인수 기록을 발급하지 않았다. R10.49.55의 x86-64 모의 수업 통과 여부는 별도 시험으로 판정한다.

[R10.49.55 시험 실행기](../../scripts/station55_trial.py)는 복원 과정의 단계를 구분해 오류를 보고한다. 설치 프로그램의 2,100초 제한과 종료 여유를 반영해 설치 명령의 외부 대기 시간을 750초에서 2,160초로 변경했다. 채점 제한, 웹 응답 시간, 의도적인 재설치 거부 시험의 대기 시간은 동일하다.

## 조립과 검증 재현

배포 담당자가 저장소 루트에서 실행한다. `../output`에 검토한 `Autograde-Server-R10.49.55`와 `Autograde-Ubuntu-Field-R10.49.46`이 있어야 한다. .46 자료 중 채점기와 검사용 의존성만 가져온다. [조립 기록](assets/practice55/built.json), [재조립 대조](assets/practice55/compared.json)와 [시험 파일별 지문](assets/practice55/SHA256SUMS)을 구분한다.

```bash
set -eu
umask 077
MEDIA="$(cd ../output && pwd -P)"
KIT="$MEDIA/Autograde-Practice-R10.49.55"
if [ ! -e "$KIT" ]; then
  python3.12 -ISB scripts/build_station55.py --media "$MEDIA" --output "$KIT"
fi
python3.12 -ISB scripts/build_station55.py --media "$MEDIA" --output "$KIT" --check
```

내부 검토본의 배포용 `SHA256SUMS` 지문은 `29b78546ddafab80ad46b57c29cf041111e58d4e46cf6dae9d13e426815801b3`이다. [운영자 명령](../operations/ubuntu-practice-55.md)은 선택한 파일 한 개만 확인한다. 네 판을 함께 받을 때는 전체 목록도 확인해야 한다.

[회귀 시험](assets/practice55/tests.txt)은 Python 3.12 기반 검증 환경에서 진행했다. Playwright와 Chrome이 설치된 환경에서는 아래와 같이 검증된 두 CPU의 기록을 안내 화면에 연동한다. 새 장비에서 시험한 경우 해당 CPU 인자에 그 시험의 `verified.json`을 지정한다.

```bash
RUN="$(mktemp -d)"
python3.12 -IB tests/isolated/check_station55_guide.py --guide "$KIT/START.html" \
  --arm-verified docs/testing/assets/practice55/arm64.json \
  --amd-verified docs/testing/assets/practice55/amd64.json --output "$RUN/browser"
python3.12 -IB tests/isolated/check_station_layout.py --channel chrome --release 55 --output "$RUN/results"
```
