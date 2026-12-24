# Python 수업용 Mac 경량 설치본 10.48.0

**현재 시연은 [10.48.1 전체판](python-mac-trial-install.md)을 사용한다.** 아래 표와 배포 검증 기록은 10.48.0 기준이며 [내부 제작 명령](#내부-제작과-재현)은 10.48.1에 맞췄다.

Apple Silicon Mac에서 교수자가 직접 출제하고 모의 학생으로 제출하는 내부 평가용이다. 기존 Mac 앱과 같은 수업 서버 R10.48을 사용한다. 이 문서의 검증 기록은 2026년 12월 22일 macOS 27.2.1 한 대에서 얻었다. 기관 배포 전에는 배포자 서명과 공증, 구성요소 검토, 해당 학교의 실제 기기와 네트워크 점검이 필요하다.

10.46.1과 10.47.0의 전체판·경량판은 같은 버전끼리만 `--verify`로 확인할 수 있다. 두 버전을 섞으면 검증이 중단된다. 현재 제작 도구는 10.48.1만 새로 생성하며 10.48.0도 기존 전체판과 경량판의 짝을 대조할 수 있다. 구버전을 사용 중이면 기존 앱에서 수업 자료를 따로 보관하고 시연을 종료한 후 새 앱을 연다.

## 시연할 때

- **이미 10.48.0이 설치된 Mac**에서는 그 앱으로 [수업 시연](python-first-class.md)을 진행하면 된다. 두 설치본의 기본 설치 폴더가 같아 Finder 설치기가 기존 앱을 발견하면 중단한다. 기존 설치와 수업 자료를 삭제할 필요가 없다.
- **새 Mac에 시험 설치**할 때는 `Autograde-Python-Classroom-Setup-10.48.0-arm64.zip`의 출처와 아래 해시를 대조한다. Chrome과 Docker Desktop을 준비하고 [Finder 설치 순서](python-mac-trial-install.md#교수자용-finder-설치)를 따른다. macOS에서 차단하면 보안 설정을 바꾸지 말고 설치 없이 미리보기 HTML을 사용한다.
- **기관 담당자**에게는 `Review-10.48.0` 폴더의 `START.html`과 `evidence.json`을 함께 전달한다. 전체 원본의 검토 대상 9건과 출처를 표시한다. 외부 링크를 선택할 때만 인터넷 연결이 필요하다. 학생 계정이나 실제 답안이 필요하지 않다.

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

## 검증 범위와 남은 일

Next.js 16.4.6의 서버 및 경로별 파일 추적 목록 12개에서 의존성 729개를 확인했다. 내장 Node 26.15.0에서 `next start`가 추가로 찾은 116개 파일, 네이티브 모듈·WebAssembly·메타데이터·실행에 필요한 지원 파일도 보존한다. 원본 프로그램 코드, 실습 ZIP, 고지 파일을 변경하지 않는다. 기존 고지와 SBOM은 **전체 원본 기준**이다. 경량 설치본의 `notices/classroom-runtime.json`은 선택된 웹 의존성 파일과 해시를 별도로 기록한다.

1. 원본과 경량본을 상위 패키지 폴더나 전역 모듈이 없는 독립 경로에서 실행했다. 두 실행의 요청별 난수만 정규화하고 정상 경로 7개와 404 응답, 정적 파일 32개를 대조했다. 별도 세 번째 실행으로 시작 파일 116개를 다시 확인했다.
2. 실채점기에서 정답과 오답을 각각 5개 시험으로 확인했다. 자전거 실습의 최신 60점과 최고 100점을 각각 CSV·ZIP·제출 코드와 대조했다. 카페 실습 세 과제 모두 60점에서 100점으로 고치고 학기 백업과 복원을 확인했다. 반복 재제출 뒤에도 새로 대조한 답안에 맞는 파일만 인정했다. 오프라인 실습 4개의 내보내기, 다시 열기, 가져오기, 정리, 변조 거부도 확인했다.
3. 원본의 `next/dist/compiled` 아래 `babel-packages`, `client-only`, `server-only`, `unistore`, `@next/font/dist/fontkit` 경로는 경량본에서 빠진다. 최상위 `client-only`는 추적 목록에 있어 유지한다. 다른 번들 내부에 같은 코드가 포함될 수 있으므로 고지 검토 5건과 버전 미확인 4건은 그대로 둔다.

Babel은 원본의 17개 직접 입력과 고정된 도구를 사용해 두 파일을 재현했다. Stackframe은 이식 전 1.3.4와 이식 코드의 구현을 대조했다. musl과 LLVM compiler-rt는 도구 체인과 패치 기록을 보강했다. 이 자료는 독립 배포 버전을 확정하지 않는다. 각 항목의 요청처와 필요한 증빙은 검토 보고서에서 확인한다. 원본·보완본과 다른 신규 빌드는 입력, 추적 목록, 해시와 고지 범위를 다시 검토한다.

## 전산 담당자용 대조 명령

저장소 루트에서 아래 명령으로 설치된 경량본의 웹 의존성 파일 내용과 누락·추가·링크를 확인한다. 수업과 학생 자료를 읽지 않는다. 전체 앱 서명, 운영 승인 및 포털 응답은 별도 점검한다.

```sh
python3.12 -ISB scripts/build_mac_classroom_runtime.py \
  --check-installed "$HOME/Applications/AutogradeTrial-1048-0"
```

정상이면 `dependencies_verified`에 969가 표시된다. 실패하면 시연을 중단하고 전체판과 경량판을 구별했는지 확인한다. 새 시험 폴더에 검토한 설치본을 준비하고 다시 검사한다. 누락된 모듈을 npm으로 임의 설치하지 않는다.

## 내부 제작과 재현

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
