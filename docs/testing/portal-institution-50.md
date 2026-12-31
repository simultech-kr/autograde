# 기관 평가 자료 수령과 두 좌석 점검 시험

[기관 담당자용 절차](../operations/portal-institution-50.md) · [검증 도구에 동봉한 설명](../../scripts/institution_receiving/README.md) · [실습실 측정 원본](portal-field-50.md)

2026년 12월 27일 한국 시간 기준. 기존 기관 평가 폴더에서 **ZIP 5개, START.html, SHA256SUMS 총 624,740,819바이트**를 읽었다. 파일을 변경하지 않고 [독립 목록](../../scripts/institution_receiving/delivery.json)에 크기, SHA-256, 8MiB 단위 지문 79개를 기록했다. 도구 ZIP은 115,148바이트이며 개발팀의 사내 원본과 따로 전달한다.

## 수령

| 실행 | 확인 결과 |
| --- | --- |
| [macOS와 OpenSSH](assets/institution50/terminal.json) | 격리된 임시 키로 목록 서명, 발행자용 준비, 수령자의 원본 검사와 새 사본 만들기를 수행했다. 저장된 7개를 다시 읽어 비교했다. |
| [Ubuntu 24.04 ARM64](assets/institution50/linux.json) | 일반 사용자로 Python 3.12.3과 OpenSSH를 사용했다. 서명 확인, 7개 사본의 내용·권한 대조, 기존 경로 거부, 실습실 ZIP 끝 바이트 변경 시 출력 취소를 확인했다. |
| [오프라인 Chrome](assets/institution50/browser.json) | 320~1366px의 10개 너비에서 제어 영역을 확인했다. 정상 동작, 키보드 이동, 잘못된 지문, 누락, 같은 크기의 내용 변경, 읽는 중 초기화를 시험했다. 한 번의 파일 읽기는 최대 8MiB였다. |
| [회차별 점검표](assets/institution50/visit.json) | 표준판·Google 연동판과 작업자 4·8개 조합을 검사했다. 기존 실습실 화면과 13개 항목의 순서, 제목, 안내 및 조치 방법을 대조했다. |

**실제 발행자에게 서명을 요청하거나 발급하지 않았다.** 두 터미널과 브라우저 시험은 폐기한 시험 키를 사용했다. 시험 서명·키·발행 자료·가상 인수 확인서는 배포본에 없다. 준비한 도구와 원본을 비교한 결과가 학교의 승인이나 배포자의 신원을 증명하지 않는다.

- [정상 확인 예시](assets/institution50/pass.png)와 [변경 파일 감지](assets/institution50/changed.png)는 시험용 지문을 가린 화면이다. 서명자가 다르면 브라우저가 자료를 읽기 전에 중단한다. 내용 검사는 선택한 파일에 한정된다.
- 터미널은 전체 목록 대신 단일 파일의 서명, 이전 판, 연습 용도, 끝에 개행이 추가된 다른 목록의 서명을 모두 거부했다. 사본 만들기 중 입력 변경, 추가 파일, 링크, 저장 실패와 기존 출력 경로는 [회귀 검사](../../tests/unit/test_institution_receiving.py)에서도 확인했다.
- Ubuntu 시험은 Mac 호스트에서 별도 컨테이너로 수행했다. 준비 단계에서 공식 APT 저장소에 연결해 Ubuntu의 서명 확인을 거쳐 패키지를 설치했다. 자료를 읽는 컨테이너는 네트워크, 호스트 볼륨, 추가 권한 없이 임시 메모리 디스크만 썼다. 실제 기관 PC·Ubuntu x86-64·Windows에서 이 도구의 수령을 검증한 기록은 없다.

## 실습실 점검

[데스크톱에서 문제 표시](assets/institution50/visit-1366.png) · [어두운 화면](assets/institution50/visit-375.png) · [320px](assets/institution50/visit-320.png)

개발팀 측정 원본 4건과 시각만 변경한 예시를 제외했다. 브라우저의 입력·저장·복구 시험에는 **합성 데이터**를 사용했다. 화면의 선택과 측정값은 학교 담당자의 실제 관찰 기록이 아니다. 예시와 동일한 시작 시각 또는 첫 제출·재제출의 접수, 채점, 조회 지표 12개가 모두 일치하면 새 측정을 요청한다. 이렇게 알려진 예시를 걸러도 다른 합성 기록을 모두 구별할 수는 없다.

- 최장 점수 조회 30.000초는 점검 가능하고 30.001초는 재측정으로 안내한다. 원본 파일이 달라지면 같은 판과 작업자 수의 점검표도 불러오지 않는다.
- 미확인, 문제 발견, 확인 완료 상태로 저장하고 다시 열었다. 장비 확인은 이어서 작업할 때 다시 요구한다. 시간 순서가 맞지 않거나 점검표 내용이 변경된 경우, 이전 형식, 중복 키, 뒤늦게 도착한 파일 읽기 결과를 거부한다.
- 두 화면 모두 시험 중 외부 요청과 스크립트 오류가 없었다. 쿠키, 로컬·세션 저장소에 값이 남지 않았다. 다운로드한 점검표와 인쇄물은 기기에 남을 수 있다.
- 연결 지문은 잘못 연결된 파일과 저장 중 손상을 찾는 데 쓴다. 점검표는 전자서명되지 않으며 작성자, 장비, 고의로 다시 작성된 기록의 진위를 보장하지 않는다.

## 개발팀 재현

[회귀 검사 598건](assets/institution50/regression.json)은 이전 438건을 포함한다. 검증 범위는 [모듈 목록](assets/institution50/regression.json)과 [원본별 지문](assets/institution50/SHA256SUMS)에서 확인한다. 검증 도구의 새 출력과 시험 대상 ZIP이 바이트 단위로 일치하는지 대조했다.

저장소의 Python 3.12 가상환경, Node.js 26, 로컬 Chrome 및 Playwright, OpenSSH가 필요하다. 먼저 [도구 만들기](../operations/portal-institution-50.md)를 실행한다. 아래는 저장소 루트에서 Bash로 실행한다.

```bash
set -eu
umask 077
files="$(cd ../output && pwd -P)"
original="$files/Autograde-Institution-R10.49.50"
tools="$files/Autograde-Institution-Verify-R10.49.50"
room="$files/Autograde-Ubuntu-Field-R10.49.50"
trial="$(mktemp -d "$PWD/build/institution-test.XXXXXXXX")"
python3.12 -ISB scripts/build_institution_receiving.py prepare --folder "$original" --output "$tools" --check
python3.12 -ISB tests/isolated/check_institution_receiving.py --folder "$original" \
  --tools "$tools" --evidence "$trial/receipt"
python3.12 tests/isolated/check_institution_visit.py --tools "$tools" --desk "$room" \
  --evidence "$trial/visit"
PYTHONPATH="$PWD:$PWD/src" python3.12 -m pytest -q tests/unit/test_institution_receiving.py
```

Ubuntu 가상 시험을 함께 수행할 경우에만 [수령 시험](../../tests/isolated/check_institution_receiving.py)에 `--linux "$PWD/tests/isolated/check_institution_linux.sh"`를 추가한다. [격리 실행 스크립트](../../tests/isolated/check_institution_linux.sh)가 지정한 Ubuntu ARM64 이미지와 로컬 Docker 소켓이 필요하다. 각 시험은 새 폴더에 결과를 쓴다. 실제 기관 키나 운영 자료를 사용하지 않는다.
