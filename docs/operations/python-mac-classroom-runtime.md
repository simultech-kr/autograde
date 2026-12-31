# Python 수업 시연용 Mac 경량 설치본 10.49.2

**교수자에게는 `Autograde-Python-Professor-10.49.2-arm64.zip` 한 개만 전달하세요.** [교수자용 통합 ZIP](python-mac-1049-2.md) 안에 설치 없는 체험과 경량 설치 ZIP이 함께 들어 있습니다. 전체판은 전산 담당자가 원본을 대조할 때 사용합니다. 시연에는 모의 학생만 사용하세요. 통합 ZIP에는 풀이가 들어 있어 학생에게는 수업의 학생용 파일만 배포합니다.

## 첫 시연 순서

1. 압축을 풀고 맨 위의 `START.html`을 Chrome에서 여세요. **Python 코드 실행해 보기**에서 자전거 요금 계산 코드를 수정하고 공개 예제 3개를 확인합니다. 화면에 나오는 제출 이력과 성적표는 미리 기록한 예시입니다.
2. 직접 제출·채점하려면 **수업 앱 설치와 실행**에서 안내하는 `Autograde-Python-Classroom-Setup-10.49.2-arm64.zip`을 Finder로 풉니다. Apple Silicon Mac, macOS 15 이상, Chrome, 실행 중인 Docker Desktop과 2 GiB 이상의 여유 공간이 필요합니다. Python과 Node.js는 앱에 들어 있습니다.
3. [Finder 설치 순서](python-mac-trial-install.md#교수자용-finder-설치)에 따라 **Autograde Python Setup**을 엽니다. 로컬 Docker 채점 이미지 등록이 필요하면 권한이 있는 담당자가 진행합니다. 정답 100점·오답 0점 확인 후 **수업 시작**을 누르세요. macOS가 설치를 차단하면 보안 설정을 유지하고 1단계 체험을 이용하세요.
4. 교수자가 직접 새 문제를 낼 때는 [카페 02 주문 수량 검증](python-first-class.md#파일-없이-바로-출제하기)으로 시작하세요. 모의 학생이 9잔을 거절한 조건식을 고쳐 60점에서 100점으로 올립니다. 최신 점수와 최고점의 차이는 [자전거 문제를 세 번 제출한 뒤 정산](python-mac-1049-2.md#종료-전에-보관할-자료)하면 확인할 수 있습니다.

**종료 전에** 성적표와 선택한 답안은 **세 파일 한 번에 저장**으로, 다음 수업에 쓸 과제와 채점 자료는 **학기 수업 보관**으로 각각 받습니다. **종료하고 삭제**를 누르면 임시 수업과 제출 기록이 사라집니다.

## 이미 설치한 Mac에서 다시 시작하기

- Finder에서 `⌘⇧G`를 누르고 `~/Applications/AutogradeTrial-1049-2`를 열어 **Autograde Python**을 실행합니다. 10.49.2 경량판과 전체판은 기본 설치 경로가 같습니다. 하나만 설치하세요. 기존 폴더를 발견하면 설치기가 중단되므로 **설치 폴더 보기**로 앱을 확인합니다.
- 10.49.0과 10.48 계열은 별도 폴더에 유지됩니다. 이전 앱에서 필요한 자료를 저장하고 시연을 종료한 뒤 새 앱을 실행하세요. 과제와 채점 자료는 새 수업에서 복원할 수 있습니다. 이전 수업의 학생 성적과 답안은 자동으로 옮겨지지 않습니다.
- 최초 설치에는 Docker가 필요합니다. 설치 후 Docker에 연결하지 못하면 앱에서 오프라인 실습을 선택할 수 있습니다. 공식 제출과 채점은 로컬 채점기 연결을 복구한 뒤 진행합니다.

## 담당자가 확인할 파일과 시험 범위

전달받은 파일의 출처와 SHA-256을 별도 경로로 대조하세요. [교수자용 통합 ZIP](python-mac-1049-2.md#내부-평가본-재조립)은 190,488,183바이트입니다. 통합 ZIP 안의 경량 설치 ZIP과 내부 점검용 파일은 [설치 파일별 검증값](python-mac-trial-install.md#담당자용-터미널-설치)으로 각각 확인합니다.

| 10.49.2 비교 항목 | 경량판 | 전체판 |
| --- | ---: | ---: |
| Finder 설치 ZIP | 175,231,878바이트 | 208,086,921바이트 |
| 터미널 설치 PYZ | 176,008,850바이트 | 211,095,715바이트 |
| 웹 의존성 파일 | 969개 | 9,674개 |
| 웹 의존성 파일 용량 | 126,180,318바이트 | 259,816,888바이트 |

경량판은 전체판에서 실행할 때 필요한 웹 의존성을 추려 Finder 설치 ZIP을 약 33 MB 줄였습니다. 전용 Python·Node.js, Nginx, 포털, Linux ARM64 채점 이미지와 고지 자료가 포함됩니다. 표의 파일 용량에 Docker와 Chrome의 설치 공간은 포함되지 않습니다.

macOS 27.2.1에서 두 설치기를 각각 임시 경로에 설치해 구버전 보존, 파일 손상 거부, 실제 채점과 정산을 확인했습니다. 웹 경로 7개, 404 응답, 정적 파일 33개를 대조했습니다. [시험 범위와 한계](python-mac-1049-2.md#시험-결과와-한계)를 확인하세요. **내부 평가용**이며 배포자 서명·공증과 학교 현장 검증은 남아 있습니다.

### 고지와 구성 명세의 범위

Mac 앱 메뉴의 **오픈소스 고지 보기…**에서 **SBOM 저장**을 선택하세요. 두 판이 제공하는 고지와 소프트웨어 구성 명세(SBOM)는 모두 **전체판 원본 기준**입니다. 설치된 경량판의 실제 웹 파일과 해시는 설치 폴더의 `notices/classroom-runtime.json`에 별도로 기록됩니다.

| 10.49.2 자료 | 검토가 남은 항목 |
| --- | --- |
| 앱에 동봉한 구성 명세 | 428개 구성요소 중 버전 미확인 14건과 고지 검토 5건, 합계 19건 |
| 담당자가 별도 보완 자료를 대조한 결과 | 10건의 버전을 추가 확인해 버전 미확인 4건과 고지 검토 5건, 합계 9건 |

`classroom-runtime.json`의 `open_review`에 적힌 4건과 5건은 **보완 자료 대조 후** 남은 수치입니다. 내부 시험 기록 `evidence/Verification-10.49.2.json`의 `original`과 `supplement`에서 두 단계의 결과를 확인할 수 있습니다. 같은 코드가 다른 번들에 들어 있을 수 있으므로 웹 파일을 줄였다는 이유로 고지 검토 항목을 제외하지 않습니다.

보완 자료는 교수자용 통합 ZIP과 분리했습니다. 전산 담당자는 [담당자용 검토 ZIP](python-mac-1049-2.md#전산-담당자용-대조)인 `Autograde-Python-Review-10.49.2.zip`을 풀고 `START.html`을 여세요.

## 전산 담당자용 대조 명령

저장소 루트에서 **경량판을 설치한 계정**으로 실행합니다. 설치 위치를 별도로 정했다면 실제 폴더로 바꾸세요. 경량판 파일 목록과 웹 의존성 디렉터리만 읽으며 수업 자료나 학생 기록은 읽지 않습니다.

```sh
python3.12 -ISB scripts/build_mac_classroom_runtime.py \
  --check-installed "$HOME/Applications/AutogradeTrial-1049-2"
```

결과에서 `release`가 `10.49.2`, `dependencies_verified`가 `969`인지 확인합니다. 실패하면 먼저 전체판을 선택했는지 확인하세요. 경량판 파일이 달라졌다면 임의로 npm을 실행하지 말고 담당자가 원본을 대조합니다. 앱 서명, 포털 응답과 실제 채점은 별도 점검 대상입니다.

## 내부 제작과 재현

Python 3.12와 Apple Silicon Mac의 Swift 도구가 필요합니다. [전체판 PYZ 검증값](python-mac-trial-install.md#담당자용-터미널-설치)을 확인한 후 저장소 루트에서 다음 명령을 실행합니다. `full`은 담당자가 보관한 `Autograde-Python-Trial-10.49.2-arm64.pyz`의 절대 경로입니다. 교수자용 통합 ZIP으로 이 작업을 진행할 수 없습니다.

```sh
(
  set -eu
  printf '검토한 10.49.2 전체 PYZ 절대 경로 > '
  IFS= read -r full
  work=$(mktemp -d "$HOME/AutogradeReview.XXXXXXXX")
  runtime="$work/Autograde-Python-Classroom-10.49.2-arm64.pyz"
  python3.12 -ISB scripts/build_mac_classroom_runtime.py --original "$full" --output "$runtime"
  python3.12 -ISB scripts/build_mac_classroom_runtime.py --original "$full" --verify "$runtime"
  python3.12 -IB scripts/build_mac_trial_setup.py --installer "$runtime" \
    --sha256 367a807937955a43fbd6edf621b4e65c104a7e238ae64a7ada17a6dfafb0fc53 \
    --classroom-source "$full" --output "$work/Autograde-Python-Classroom-Setup-10.49.2-arm64.zip"
  printf '새 설치본 폴더 %s\n' "$work"
)
```

새로 만든 Finder ZIP은 해시를 따로 기록하고 설치·채점·정산을 다시 확인합니다. 전체판과 경량판을 비교할 때는 담당자가 [터미널 설치](python-mac-trial-install.md#담당자용-터미널-설치)의 `--output`으로 두 설치 경로를 분리합니다. 기본 경로에 먼저 설치한 앱은 그대로 둡니다.

---

## 이전판 재현 기록

이하 내용은 **이전판 검증 기록을 대조할 때만** 사용합니다. 현행 제작 도구는 10.49.2만 새로 생성합니다. 10.46.1, 10.47.0, 10.48.0, 10.48.1, 10.49.0은 같은 버전의 전체 PYZ와 경량 PYZ를 짝지어 `--original`과 `--verify`로 대조할 수 있습니다. 이전판 제작·재설치 명령을 재현하려면 해당 버전 당시의 소스와 원본을 별도 시험 경로에서 사용하세요.

### 10.48.0 실측 기록

2026년 12월 22일 macOS 27.2.1 한 대에서 확인한 기록입니다. 당시 설치 ZIP은 `Autograde-Python-Classroom-Setup-10.48.0-arm64.zip`이고, 기관 검토 보고서는 `Review-10.48.0/START.html`과 `evidence.json`입니다.

| 확인 항목 | 10.48.0 전체 설치본 | 10.48.0 경량 설치본 |
| --- | ---: | ---: |
| Finder 설치 ZIP | 207,901,886바이트 | 175,046,864바이트 |
| 웹 의존성 파일 | 9,674개 | 969개 |
| 웹 의존성 원본 크기 | 259,816,888바이트 | 126,180,318바이트 |
| 시험 Mac에서 설치 폴더 사용량 | 약 580MiB | 약 428MiB |

디스크 사용량은 파일 시스템에 따라 달라진다. 설치본에는 여전히 전용 Python·Node, Nginx, 포털, Docker용 채점 이미지와 전체 고지가 들어 있다. 설치 ZIP과 개인 과제 백업은 별도로 관리한다.

| 검토한 파일 | SHA-256 |
| --- | --- |
| 원본 PYZ | `7a6787589e3fd00ba7904b9bbe60a6abb8ac1696c29c3744ff85095d31c8253e` |
| 경량 PYZ | `822212d640a6c30feb036f3584afc5c98ce479681178611491fc4cae3261ee55` |
| 경량 Finder 설치 ZIP | `8c242f254dd822f0a68512630c2a2fe339b6db1e388128a19c95913217c64a04` |

#### 10.48.0 검증 범위와 남은 일

Next.js 16.4.6의 서버 및 경로별 파일 추적 목록 12개에서 의존성 729개를 확인했다. 내장 Node 26.15.0에서 `next start`가 추가로 찾은 116개 파일, 네이티브 모듈·WebAssembly·메타데이터·실행에 필요한 지원 파일도 보존한다. 원본 프로그램 코드, 실습 ZIP, 고지 파일을 변경하지 않는다. 기존 고지와 SBOM은 **전체 원본 기준**이다. 경량 설치본의 `notices/classroom-runtime.json`은 선택된 웹 의존성 파일과 해시를 별도로 기록한다.

1. 원본과 경량본을 상위 패키지 폴더나 전역 모듈이 없는 독립 경로에서 실행했다. 두 실행의 요청별 난수만 정규화하고 정상 경로 7개와 404 응답, 정적 파일 32개를 대조했다. 별도 세 번째 실행으로 시작 파일 116개를 다시 확인했다.
2. 실채점기에서 정답과 오답을 각각 5개 시험으로 확인했다. 자전거 실습의 최신 60점과 최고 100점을 각각 CSV·ZIP·제출 코드와 대조했다. 카페 실습 세 과제 모두 60점에서 100점으로 고치고 학기 백업과 복원을 확인했다. 반복 재제출 뒤에도 새로 대조한 답안에 맞는 파일만 인정했다. 오프라인 실습 4개의 내보내기, 다시 열기, 가져오기, 정리, 변조 거부도 확인했다.
3. 원본의 `next/dist/compiled` 아래 `babel-packages`, `client-only`, `server-only`, `unistore`, `@next/font/dist/fontkit` 경로는 경량본에서 빠진다. 최상위 `client-only`는 추적 목록에 있어 유지한다. 다른 번들 내부에 같은 코드가 포함될 수 있으므로 고지 검토 5건과 버전 미확인 4건은 그대로 둔다.

Babel은 원본의 17개 직접 입력과 고정된 도구를 사용해 두 파일을 재현했다. Stackframe은 이식 전 1.3.4와 이식 코드의 구현을 대조했다. musl과 LLVM compiler-rt는 도구 체인과 패치 기록을 보강했다. 이 자료는 독립 배포 버전을 확정하지 않는다. 각 항목의 요청처와 필요한 증빙은 검토 보고서에서 확인한다. 원본·보완본과 다른 신규 빌드는 입력, 추적 목록, 해시와 고지 범위를 다시 검토한다.

#### 10.48.0 설치 파일 대조

저장소 루트에서 아래 명령으로 설치된 경량본의 웹 의존성 파일 내용과 누락·추가·링크를 확인한다. 수업과 학생 자료를 읽지 않는다. 전체 앱 서명, 운영 승인 및 포털 응답은 별도 점검한다.

```sh
python3.12 -ISB scripts/build_mac_classroom_runtime.py \
  --check-installed "$HOME/Applications/AutogradeTrial-1048-0"
```

정상이면 `dependencies_verified`에 969가 표시된다. 실패하면 시연을 중단하고 전체판과 경량판을 구별했는지 확인한다. 새 시험 폴더에 검토한 설치본을 준비하고 다시 검사한다. 누락된 모듈을 npm으로 임의 설치하지 않는다.

### 10.48.1 당시의 제작과 재현

기존 전체 PYZ를 사용한다. 고정한 입력과 경량 결과의 SHA-256을 모두 검사한다. 재빌드한 전체판, 임의로 잘라낸 설치본, 다른 압축 도구의 결과는 검사에서 거부될 수 있다. 차이가 나면 먼저 입력과 압축 환경을 확인한다. 이 명령은 기존 설치를 수정하지 않는다. Finder 설치기 제작에는 Apple Silicon Mac의 Swift 도구가 필요하다.

```sh
read -r -p '검토한 전체 PYZ 절대 경로 > ' full
work=$(mktemp -d "$HOME/AutogradeReview.XXXXXXXX")
runtime="$work/Autograde-Python-Classroom-10.48.1-arm64.pyz"
python3.12 -ISB scripts/build_mac_classroom_runtime.py --original "$full" --output "$runtime"
python3.12 -ISB scripts/build_mac_classroom_runtime.py --original "$full" --verify "$runtime"
python3.12 -IB scripts/build_mac_trial_setup.py --installer "$runtime" \
  --sha256 e45ff6d214c6af33d719aa18117388c2f6b01faf6b5fb6d86db927ef07c512c5 \
  --classroom-source "$full" --output "$work/Autograde-Python-Classroom-Setup-10.48.1-arm64.zip"
```

설치기 ZIP을 새로 만들면 별도 해시를 기록한다. 기존 전체판과 나란히 점검하려면 전용 경량 폴더로 설치한다. 아래 명령은 전체판과 로컬 채점 이미지가 준비된 시험 Mac에서 실행한다.

```sh
original="$HOME/Applications/AutogradeTrial-1048-1"
compact="$work/Compact"
python3.12 -ISB "$runtime" --install --output "$compact"
python3.12 -ISB scripts/build_mac_classroom_runtime.py --check-installed "$compact"
python3.12 -IB tests/isolated/check_mac_runtime_parity.py \
  --original "$original" --compact "$compact" --evidence "$work/parity.json"
```

### 검토 보고서 재생성

다음은 **10.48.1의 이전 보고서** 재현 절차입니다. 10.49.2 시연의 검토 자료는 [전산 담당자용 대조](python-mac-1049-2.md#전산-담당자용-대조)를 따르세요.

[전체판용 구성 명세 보완본](python-mac-trial-install.md#10481-구성-명세-보완본)을 먼저 검증한다. 원본 설치본의 파일과 해당 보완본을 읽어 별도 보고서를 만든다. 일부 모듈이 제외된 경량 폴더는 원본 대조에 사용할 수 없다.

```sh
read -r -p '10.48.1 보완본을 푼 폴더 > ' supplement
python3.12 -IB scripts/mac_lineage_report.py --installed "$original" \
  --supplement "$supplement" --output "$work/Review-10.48.1"
```

직접 소스까지 다시 확인할 경우에만 인터넷과 Node.js 26이 있는 별도 개발 장비에서 아래 두 명령을 실행한다. 첫 명령은 고정된 빌드 입력을 받아 검토한 컴파일러로 Babel 번들을 재현한다. 두 번째 명령은 실습 ZIP과 출처별 파일을 대조한다. 일반 설치와 오프라인 보고서 생성에는 필요하지 않다.

```sh
python3.12 -IB scripts/collect_mac_babel_lineage.py
python3.12 -IB scripts/mac_lab_lineage.py \
  "$original/.runtime/Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip" --verify-upstream
```
