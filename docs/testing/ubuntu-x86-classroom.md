# Ubuntu 수업 점검 도구와 x86-64 시험 기록

**R10.49.54 기관 내부 시험** · [담당자용 안내](../operations/classroom-station.md) · [포털과 서버 원본 검증](server-menu-fit-release.md)

실습실 장비에서 설치 파일만 확인한 경우와 실제로 임시 서버를 열어 모의 수업을 마친 경우를 구분한다. 이 도구는 설치본을 재배포하거나 기관의 운영 상태를 승인하지 않는다. 기존 설치본 6개, 갱신 ZIP, 당시의 점검 기록은 변경하지 않았다.

## 담당자가 확인할 화면

| 화면 | 무엇을 확인했나 | 근거 |
| --- | --- | --- |
| [오프라인 안내](assets/x86-room54/guide-1100.png) · [모바일](assets/x86-room54/guide-390.png) | 상단 네 단계의 위치, 활성 항목, 키보드 이동, CPU 표기, 판과 회차별 명령 및 복사 거부 시 선택. 표준·Google, AMD64·ARM64, 3회차, 두 테마, 11개 폭을 조합한 264개 배치 | [화면 검사](assets/x86-room54/guide-layout.json) |
| [결과표](assets/x86-room54/preview-1100.png) · [모바일](assets/x86-room54/preview-390.png) | 차례대로 받은 점수 60 → 100 → 60에서 최신 점수와 이전 최고점을 구분하고 복원된 수업 수를 표시. 80개 화면과 A4 출력 4종 | [화면 검사](assets/x86-room54/layout.json) |

두 화면에서 외부 HTTP 요청과 가로 넘침이 없었다. 320px에서 CPU 선택을 한 줄로 넓히고 활성 표시와 마우스를 올린 효과를 구분했다. 화면 검사는 브라우저의 복사 권한을 모의하고 36개 명령을 `bash -n`으로 검사했다. 화면 검사용 x86-64 값은 레이아웃을 확인하는 예시다. 실제 서비스 시험은 별도로 실행했다.

## 시험 도구와 원본

- [도구 지문](assets/x86-room54/tools.sha256)과 [빌드 기록](assets/x86-room54/pack.json)으로 파일을 대조한다. `START.html`과 `Autograde-Station-R10.49.54.pyz`가 한 쌍이다. 같은 경로에서 가져온 지문은 발행자 인증을 대신할 수 없다.
- [설치 ZIP 네 개의 검사](assets/x86-room54/media-verified.jsonl)에서 외부 ZIP, 내부 Compact, 설치·운영 도구의 지문을 확인했다. 파일 확인만 수행한 경우 `rehearsal_passed`가 거짓이다.
- [회귀 시험](assets/x86-room54/regression.json)에서는 [관련 Python 시험 파일 45개](assets/x86-room54/tests.txt)에서 2,423건이 통과했다. 병렬 시험마다 임시 폴더를 분리했다. 당시의 .54 검증 명령으로 기존 수락 기록을 다시 생성한 결과도 기존 파일과 같았다.
- Python과 Node.js를 포함한 시험 장비를 마련하는 단계에는 Ubuntu 패키지 저장소를 사용했다. 이후 가상 서버에는 네트워크 어댑터를 연결하지 않았다. 게스트의 루프백과 독립 Docker 엔진만 사용했다. 호스트의 엔진 소켓이나 실제 수업·학생 자료를 주입하지 않았다.
- Ubuntu 24.04 최소 설치에서 `python3.12`만 있고 `python3` 별칭이 없는 경우 사전 검사에 실패했다. 실행 중인 Python 3.12로 venv와 ensurepip를 확인하도록 고쳤다. 시스템 별칭이나 소프트웨어 설정을 변경하지 않았다.

## Ubuntu 24.04 ARM64 가상 서버에서 실행한 시험

| 시험 경로 | 결과 | 근거 |
| --- | --- | --- |
| 표준판 설치·수업·복원 | 정상 종료 2회, 복원된 수업 1개. 최종 60점, 이전 최고 100점 | [도구 결과](assets/x86-room54/ubuntu-arm64-field.json) |
| Google 연동판 설치·수업·복원 | 같은 결과와 로컬 연동 설정 확인. 외부 Google 로그인은 수행하지 않음 | [도구 결과](assets/x86-room54/ubuntu-arm64-field.json) |
| 안내 화면에서 복사하는 표준판 2회차 명령 | 잘못된 CPU 및 잘못된 지문으로는 도구 폴더를 만들지 않았다. 올바른 값으로 새 시험 장비에서 실행해 같은 점수 이력과 복원 결과를 확인했다. | [복사 명령 실행 기록](assets/x86-room54/ubuntu-arm64-guide.json) |

실제 배포용으로 조립한 점검 도구를 빈 Ubuntu 24.04.5 ARM64 VM에서 실행했다. 진단 ZIP의 채점기와 패키지 25개로 QA 환경을 준비했다. 채점 이미지가 없을 때 `grader` 오류를 확인하고 이미지 등록 후 사전 검사를 통과했다. 두 판 모두 설치, 교수자 MFA 로그인, 학생 등록과 수업별 메뉴, HTTPS 접속, 제출 결과와 이전 최고점, 백업·복원, 이전 IDE 세션 만료, 재제출을 검증했다. 종료 뒤 Docker 컨테이너와 시험 서버 임시 경로가 남지 않았다. 결과 JSON을 다시 검증하고 같은 입력에서 만든 HTML이 게스트의 출력과 바이트 단위로 일치하는지 대조했다.


## Ubuntu 24.04 x86-64 가상 서버에서 실행한 시험

Apple Silicon에서 QEMU 8.2.2의 TCG로 Ubuntu 24.04.5와 Linux 6.8.0-163-generic x86-64 커널을 부팅했다. 일반 사용자로 Node.js 26.15.1 x64와 Python 3.12.3을 사용했다. 게스트 안에서 Docker 29.1.3의 CPU가 `linux/amd64`인지 확인했다. ARM64의 휴대용 점검 도구 시험과 구분해, 이 시험은 두 Ubuntu x86-64 배포 ZIP에서 꺼낸 설치·운영 도구와 x86-64용 채점기를 사용했다.

| 실행 범위 | 표준판 | Google 연동판 |
| --- | --- | --- |
| 설치·Next.js 빌드와 HTTPS 기동 | 통과 | 통과 |
| 교수자 MFA, 분반, 과제 수령, 제출과 성적 내보내기 | 통과 | 통과 |
| 같은 경로에 재설치, 백업 복원, 기존 IDE 세션 거부 | 통과 | 통과 |
| 재제출 이력과 이전 최고점 | 60 → 100 → 60점, 이전 최고 100점 | 60 → 100 → 60점, 이전 최고 100점 |
| 서비스 정상 종료 | 2회 | 2회 |
| 시험 도구가 측정한 전체 시나리오 시간 | 41분 9초 | 38분 18초 |

[두 판의 검증된 결과](assets/x86-room54/ubuntu-amd64-emulated.json)에는 시험 입력·콘솔·보고서 지문과 `tcg: true`, `native_hardware: false`를 기록했다. 각 판 종료 후 게스트의 채점 컨테이너가 0개였다. 점검 도구로 결과 디스크와 종료 기록을 다시 대조하고 임시 호스트 이미지 두 개를 제거했다.

두 판 모두 외부 접속 항목은 경고였다. 시험에 사용한 두 주소는 임시 루프백 HTTPS 주소였으며 가상 서버에 외부 네트워크 경로가 없었다. 에뮬레이션 대기 한도는 QA 도구에만 적용했다. 배포한 서버의 실행·채점 시간 제한은 변경하지 않았다. x86-64 실기기의 브라우저, .53에서의 갱신·복귀, 실제 수강생 부하는 별도 시험이 필요하다.

## 재현

신뢰하는 로컬 소스에서 실행한다. `../output`에 .54 서버 폴더와 .46 진단본 전체 ZIP이 있어야 한다. 시험 과정에서 표준판과 Google 연동판 모두가 필요하다. 각 실행에 별도의 비공개 작업 폴더를 사용한다. 운영 서버에서는 실행하지 않는다.

### 오프라인 안내와 결과표

[현장 도구 조립](../operations/classroom-station.md#내부-배포-담당자) 후 Playwright가 설치된 별도 Python과 Chrome을 사용한다.

```sh
umask 077
OUT=$(cd ../output && pwd -P)
mkdir -p "$PWD/build"
TOOL="$OUT/Autograde-Station-R10.49.54/Autograde-Station-R10.49.54.pyz"
PIN=$(shasum -a 256 "$TOOL" | cut -d ' ' -f1)
RUN=$(mktemp -d "$PWD/build/station54.XXXXXXXX")
python3.12 -IB tests/isolated/check_station_guide.py --sha256 "$PIN" --channel chrome --output "$RUN/guide"
python3.12 -IB tests/isolated/check_station_layout.py --channel chrome --output "$RUN/summary"
```

### Ubuntu ARM64에서 휴대용 도구 시험

Apple Silicon, 로컬 Docker Linux 엔진, Swift 개발 도구, 가상화 권한과 APFS가 필요하다. 빈 Ubuntu 이미지만 외부 패키지 저장소에 연결한다. CPU별 Node.js 26.15.1 압축 파일은 [시험 도구](../../tests/isolated/prepare_installed_ubuntu50.py)의 `NODE` 지문과 일치해야 한다. 빌드 기록에 사용한 이미지는 같은 파일의 `BASE`를 참고한다. 미리 내려받은 ARM64 파일의 절대 경로를 `ARM_NODE`에 지정한다.

```sh
VM="$PWD/tests/isolated/classroom_vm"
python3.12 -ISB "$VM/fast_update.py" prepare "$RUN/arm"
BOOT=$(bash "$RUN/arm/classroom_vm/prepare.sh" "$ARM_NODE" "$RUN/arm")
python3.12 -ISB "$VM/check_station.py" --vm "$BOOT" --media "$OUT" --tool "$TOOL" --output "$RUN/both"
python3.12 -ISB "$VM/check_station.py" --vm "$BOOT" --media "$OUT" --tool "$TOOL" --output "$RUN/recipe" --from-guide
```

### x86-64 에뮬레이션

Apple Silicon에서 운영체제와 채점기까지 x86-64로 실행한다. ARM64 Linux Docker 엔진에서 Ubuntu 두 CPU의 패키지를 준비할 수 있어야 한다. `X64_NODE`는 지문이 일치하는 Linux x64용 파일의 절대 경로다. 실제 고객용 성능 수치를 계산하는 데 사용하지 않는다.

```sh
HOST="$PWD/tests/isolated/classroom_vm/x86_host.py"
python3.12 -ISB "$HOST" prepare --work "$RUN/x86"
python3.12 -ISB "$HOST" smoke --work "$RUN/x86" --node "$X64_NODE" --output "$RUN/boot"
python3.12 -ISB "$HOST" run --work "$RUN/x86" --node "$X64_NODE" --media "$OUT" --output "$RUN/class"
python3.12 -ISB "$HOST" verify --output "$RUN/class"
python3.12 -ISB "$HOST" clean --work "$RUN/x86"
```

`run`에 `--edition standard` 또는 `--edition google`을 주면 지정한 판만 시험한다. 가상 머신이 정상적으로 꺼져도 내부 수업이 실패할 수 있어 종료 표시, 파일 지문, 실제 채점기, 판과 CPU, 점수 이력, 복원 결과, 종료 후 컨테이너 수를 검사한다. 원시 로그와 디스크는 외부에 공유하지 않는다. 실패한 경우에도 준비 폴더를 유지한 채 마지막 `clean`을 실행한다. 이 명령은 시험용 표시와 이미지 ID가 일치하는 임시 이미지만 제거한다. 가상화 시험이 끝나면 해당 시험의 디스크와 임시 파일은 따로 정리한다.

## 인수 판단

기관 장비와 교내망에서 좌석별로 접속해 인증서 신뢰, 브라우저와 IDE, 수업 종료 후 좌석 교대를 확인한다. Google 연동판은 실제 OAuth 및 Classroom 권한 검증이 별도로 필요하다. 이 기록으로 실사용자 부하나 복구 시간을 보장하지 않는다. [출시 전 확인](../operations/commercial-readiness.md)의 발행자 서명과 외부 구성요소 검토도 남아 있다.
