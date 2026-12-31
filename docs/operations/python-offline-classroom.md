# 기관 서버의 Python·Next.js 오프라인 설치 파일 준비

## 운영 이력판 3405e7cc80d5

[오프라인 설치와 장비 선택](portal-offline.md)에서 표준판 또는 Google 연동판에 맞는 파일을 준비하세요. [Mac·Ubuntu 검증 범위](../testing/portal-offline.md)와 주소·경로를 먼저 확인하세요. 아래 절차는 구판 전용입니다.

## R10.49.7 신규 설치

[과제와 브라우저 실습을 함께 예약하는 수업](python-r1049-7.md)에는 R10.49.7 기관 ZIP에 들어 있는 서버, Next.js, 설치 도구와 `OFFLINE.md`를 사용합니다. R10.49.3에서는 오프라인 의존성 ZIP만 재사용합니다. Ubuntu에서는 [동일한 판의 점검기](python-ubuntu-1049-7.md)로 파일을 대조하고 전용 시험 서버에서 수업을 실행하세요. Mac의 모의 수업 기록을 Ubuntu 실측 결과로 사용할 수 없습니다.

## R10.49.6 신규 설치

[예약 수업과 학생 포털 시연](python-r1049-6.md)에는 **R10.49.6 기관 ZIP 안의 도구와 OFFLINE.md**를 사용합니다. 의존성 ZIP만 R10.49.3을 재사용합니다. [Ubuntu 실장비 점검](python-ubuntu-1049-6.md)은 같은 판의 별도 점검기를 사용합니다. 공개 전에 모의 수업을 실행하면 이전 Mac 결과와 별개로 해당 장비의 새 기록이 생깁니다.

## R10.49.5 신규 설치

[설치 및 시연 안내](python-r1049-5.md)에 따라 기관 설치 ZIP을 풀어 둡니다. 의존성은 R10.49.3 오프라인 자료의 ZIP만 사용합니다. **도구는 반드시 R10.49.5 기관 설치 ZIP의 `prepare_offline_classroom.py`를 사용하세요.** 예전 도구에는 새 서버의 검증값이 없어 설치를 거부합니다.

### 버전별 준비

**교내 전산 담당자용 내부 평가 자료**입니다. 학생에게 배포하는 파일은 없습니다. 패키지 저장소를 열 수 없는 시험 장비에서 교수자용 수업 서버를 준비할 때 사용합니다. 외부 배포와 상용 이용을 위한 구성 요소 검토는 별도로 필요합니다.

1. R10.49.5 또는 이전 [R10.49.3 신규 설치](python-r1049-3.md)나 [R10.49.3-u1 갱신·복귀 시험](python-server-update.md)의 원본을 새 폴더에 풉니다. 이전 두 버전만 아래 명령의 도구 경로를 오프라인 자료 폴더의 `$PWD/prepare_offline_classroom.py`로 바꿉니다. 설치 서버의 운영체제와 CPU를 확인합니다. Python 3.12와 venv, Node.js 24.15 이상인 24.x 또는 26.x, npm은 미리 설치합니다. Ubuntu에서 `node -v` 실행 시 `libatomic.so.1` 누락이 표시되면 장비 관리자에게 `libatomic1`을 요청합니다.
2. 아래 표에서 한 줄만 선택합니다. 설치판마다 같은 폴더의 `Autograde-Institution-Python.tar.gz`와 `Web-Class.pyz`를 사용합니다. 갱신 시험은 선택한 판의 `previous` 폴더까지 그대로 둡니다. 별도로 내장 점검기를 추출하지 마세요.
3. 오프라인 자료 폴더에서 해당 의존성 ZIP을 준비합니다. 기관이 별도로 전달한 원본 검증값을 먼저 대조합니다. 전체 자료를 받았다면 macOS에서 `shasum -a 256 -c SHA256SUMS`, Ubuntu에서 `sha256sum -c SHA256SUMS`를 실행해 손상을 확인합니다.

| 기관 설치판 | Apple Silicon Mac | Ubuntu 24.04 x86-64 | 포함 파일 |
| --- | --- | --- | --- |
| 표준판 | standard/macos-arm64.zip | standard/ubuntu-amd64.zip | Python 17개, npm 68개 |
| Google 선택판 | google/macos-arm64.zip | google/ubuntu-amd64.zip | Python 25개, npm 68개 |

같은 판과 장비에서는 세 버전이 의존성을 공유합니다. 표준판은 과거 R10.47과 같은 패키지를 사용하므로 `dependency_baseline`이 R10.47입니다. 실제 설치 버전과 판은 `release`를 확인합니다. Google 선택판은 인증 관련 Python 패키지 8개를 추가해 별도 목록으로 검증합니다. **실제 Google 로그인과 Classroom 명단 조회에는 인터넷과 기관 설정이 필요합니다.**

### 설치할 장비에서 확인

압축을 푼 기관 설치 원본의 상위 경로를 `$HOME/기관시험`으로 가정합니다. 그 아래에 `standard`와 `google`이 있습니다. 일반 사용자로 새 Bash를 열고 오프라인 자료 폴더에서 실행합니다. 실제 위치와 대상에 맞춰 처음 세 줄을 바꾸세요. 아래 예시는 Ubuntu 표준판입니다.

```bash
server="$HOME/기관시험"
edition=standard
target=ubuntu-amd64
set -eu
umask 077
release="$server/$edition"
tool="$server/prepare_offline_classroom.py"
bundle="$PWD/$edition/$target.zip"
python3.12 -ISB "$tool" verify --release "$release" --bundle "$bundle"
session=$(mktemp -d "$HOME/ag-session.XXXXXXXX")
python3.12 -ISB "$tool" activate --release "$release" --bundle "$bundle" \
  --cache "$session/cache" > "$session/offline.env"
cat "$session/offline.env"
. "$session/offline.env"
cd "$release"
python3.12 -ISB Web-Class.pyz --verify-only
```

갱신 시험에서는 마지막 명령에 `--update`를 추가합니다. 파일 대조는 선행 점검입니다. 채점기와 Nginx 등을 준비한 뒤 같은 셸에서 신규 설치 또는 갱신 시험 안내에 따라 모의 수업을 실행합니다. 기존 운영 서버와 분리된 시험 장비를 사용하세요. 세션 설정은 셸을 종료하면 해제됩니다. 설치·복귀 일정이 끝날 때까지 원본과 캐시를 유지합니다.

### 연결된 준비 장비에서 다시 만들기

이미 의존성 ZIP을 받았다면 건너뜁니다. 선택한 판의 원본이 있는 환경에서 위의 `release`, `tool`, `target` 값을 지정합니다. 저장소에서 사용할 때는 `tool="$PWD/scripts/prepare_offline_classroom.py"`로 지정합니다.

```bash
python3.12 -ISB "$tool" prepare --release "$release" \
  --target "$target" --output "$PWD/$edition-$target.zip"
```

패키지 파일을 이미 확보했다면 `--local-only --wheelhouse 경로 --tarballs 경로`를 추가합니다. npm 캐시가 있다면 `--npm-cache 경로`도 사용할 수 있습니다. 도구는 검증된 패키지만 모읍니다. 다른 버전의 서버·점검기, 판이 다른 구판 원본, 연결된 파일, 무결성 값이 다른 패키지는 거부합니다.

### 검증 범위

R10.49.5에서는 각 판의 Mac과 Ubuntu 의존성 ZIP을 확인하고 Mac에서 각 20명의 웹 제출과 재제출을 확인했습니다.

이전 R10.49.3과 R10.49.3-u1은 두 판, 두 장비의 조합 8개에서 실제 원본과 의존성 ZIP을 대조했습니다. Apple Silicon Mac과 네트워크를 끈 Ubuntu 24.04 x86-64 에뮬레이션에서 각 판의 격리된 임시 Python 환경에 설치하고 npm을 오프라인으로 설치했습니다. 두 환경에서 Next.js·SWC·Sharp를 불러왔고 Google 선택판은 Google 인증 모듈도 불러왔습니다. 이 점검에는 실계정 인증과 실물 교내 서버의 설치·채점·동시 시험이 포함되지 않습니다.

## 이전 R10.47·R10.48·R10.48.1 실습실

외부 패키지 저장소에 접속할 수 없는 학교에서 기관 설치본과 합성 수업 점검기를 실행할 때 사용한다. R10.47, R10.48, R10.48.1은 같은 운영체제와 아키텍처에서 의존성 ZIP만 공유한다. ZIP 안의 R10.47 표기는 의존성 기준 버전이다. 서버와 점검기는 반드시 선택한 버전의 짝을 사용한다. 의존성 ZIP에는 서버 코드, 학생 데이터, 개인 npm 설정, 로그인 정보는 포함하지 않는다. 기관 내부 검증용이며 외부 배포를 승인하는 절차는 별도다.

[R10.48.1](python-student-continuity.md)은 서버 원본만 새로 교체한다. 원본의 SHA-256은 `e7b921160a03e1a2ced11b39f750ae249bb72a4edf711aed16cf850988775d30`이고 점검기는 R10.48과 동일한 `873a91fec746a917a341ae9ac9f67b8a8057fd9a834ab79dc3182be10a8e6875`이다. 원본을 새 디렉터리에 두고 아래 경로를 바꿔 실행한다. 좌석 교대·설치 갱신·동시 수업 시험은 한 장비에서 하나씩 실행한다.

### 준비할 것

- 양쪽 PC에 CPython 3.12와 [준비 스크립트](../../scripts/prepare_offline_classroom.py), `Autograde-Institution-Python.tar.gz`, `check-python-institution.pyz` 원본을 준비한다. 아래 명령은 저장소 루트에서 실행한다. 원본 두 파일을 `$HOME/ag-r1048`에 둔다.
- 대상은 Ubuntu 24.04 x86-64 또는 Apple Silicon Mac이다. 대상 서버에 venv, Node.js 24.15 이상 24.x 또는 26.x와 npm, Git 등이 필요하다. 전체 설치 시험에는 [기관 설치 절차](../testing/python-institution-install.md)의 Nginx·인증서·컨테이너 실행 환경·고정된 Python 채점 이미지도 필요하다. 이 파일들은 의존성 ZIP에 들어가지 않는다.

### 연결된 컴퓨터에서 준비

```sh
release="$HOME/ag-r1048"
target=ubuntu-amd64
python3.12 -ISB scripts/prepare_offline_classroom.py prepare \
  --release "$release" --target "$target" --output "$release/$target.zip"
```

Mac용은 `target=macos-arm64`로 바꾼다. 준비 과정은 원본 해시, Python과 npm의 잠금 파일을 검사한다. 이미 내려받은 파일만 쓰려면 `--local-only --wheelhouse 경로 --npm-cache 경로 --tarballs 경로`를 추가한다. ZIP과 원본을 옮기고 출력된 SHA-256은 별도로 대조한다.

### 대상 컴퓨터에서 대조하고 설치용 셸 열기

아래 명령은 새 Bash에서 일반 설치 계정으로 실행한다. 대상이 Mac이면 동일하게 target을 변경한다.

```sh
set -eu
umask 077
release="$HOME/ag-r1048"
target=ubuntu-amd64
tool=scripts/prepare_offline_classroom.py
python3.12 -ISB "$tool" verify --release "$release" --bundle "$release/$target.zip"
session=$(mktemp -d "$HOME/ag-session.XXXXXXXX")
python3.12 -ISB "$tool" activate --release "$release" --bundle "$release/$target.zip" \
  --cache "$session/cache" > "$session/offline.env"
cat "$session/offline.env"
. "$session/offline.env"
```

`verify`는 원본과 ZIP을 대조한다. `activate`는 현재 장비에 맞는 새 캐시를 만들고 임시 환경에서 오프라인 설치와 실제 모듈 로딩을 검사한다. 실패하면 안내된 단계부터 점검하고 새 세션에서 재시도한다. 관리자 권한이나 기존 캐시 초기화는 필요 없다.

같은 셸에서 [기관 설치 시험](../testing/python-institution-install.md)을 실행한다. 설치·재설치가 끝나면 셸을 종료한다. 오프라인 설정은 이 셸의 자식 프로세스에만 적용된다. 설치본 원본과 캐시를 구분해 보관한다.

### 검증 범위

- Mac에서 전용 캐시로 설치본 대조 및 변경 탐지·복구 시험을 수행했다. 별도 합성 수업에서는 학생 20명이 웹으로 제출·재제출하여 40건을 확인했다. 이 시험은 Mac 자체의 네트워크를 차단하지 않았다.
- Ubuntu 24.04 x86-64 컨테이너에서 네트워크를 차단하고 일반 사용자로 Python 서버 패키지 설치와 모듈 로딩, npm 설치와 Next.js 빌드·실행, `/app/healthz`, `/app`, `/app/student`와 각 정적 자산의 응답을 확인했다. 운영체제 도구와 Node.js는 미리 설치했다. 물리 실습실의 인증·채점·좌석 교대 검증은 별도로 필요하다.
- R10.48.1 설치본 대조 도구는 `python3.12 -ISB scripts/build_installation_review.py --student-continuity --output /새/경로/Autograde-Inspect.pyz`로 생성한다. 상위 디렉터리는 미리 준비한다. 이 버전의 도구로 실제 임시 설치본 364개 소스와 wheel 및 명세를 대조하고 변경과 누락을 탐지했다. R10.48은 `--grading-budget`, R10.47은 `--grade-continuity`를 사용한다.
