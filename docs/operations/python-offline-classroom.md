# R10.47·R10.48·R10.48.1 실습실의 Python·Next.js 설치 파일 준비

외부 패키지 저장소에 접속할 수 없는 학교에서 기관 설치본과 합성 수업 점검기를 실행할 때 사용한다. R10.47, R10.48, R10.48.1은 같은 운영체제와 아키텍처에서 의존성 ZIP만 공유한다. ZIP 안의 R10.47 표기는 의존성 기준 버전이다. 서버와 점검기는 반드시 선택한 버전의 짝을 사용한다. 의존성 ZIP에는 서버 코드, 학생 데이터, 개인 npm 설정, 로그인 정보는 포함하지 않는다. 기관 내부 검증용이며 외부 배포를 승인하는 절차는 별도다.

[R10.48.1](python-student-continuity.md)은 서버 원본만 새로 교체한다. 원본의 SHA-256은 `e7b921160a03e1a2ced11b39f750ae249bb72a4edf711aed16cf850988775d30`이고 점검기는 R10.48과 동일한 `873a91fec746a917a341ae9ac9f67b8a8057fd9a834ab79dc3182be10a8e6875`이다. 원본을 새 디렉터리에 두고 아래 경로를 바꿔 실행한다. 좌석 교대·설치 갱신·동시 수업 시험은 한 장비에서 하나씩 실행한다.

## 준비할 것

- 양쪽 PC에 CPython 3.12와 [준비 스크립트](../../scripts/prepare_offline_classroom.py), `Autograde-Institution-Python.tar.gz`, `check-python-institution.pyz` 원본을 준비한다. 아래 명령은 저장소 루트에서 실행한다. 원본 두 파일을 `$HOME/ag-r1048`에 둔다.
- 대상은 Ubuntu 24.04 x86-64 또는 Apple Silicon Mac이다. 대상 서버에 venv, Node.js 24.15 이상 24.x 또는 26.x와 npm, Git 등이 필요하다. 전체 설치 시험에는 [기관 설치 절차](../testing/python-institution-install.md)의 Nginx·인증서·컨테이너 실행 환경·고정된 Python 채점 이미지도 필요하다. 이 파일들은 의존성 ZIP에 들어가지 않는다.

## 연결된 컴퓨터에서 준비

```sh
release="$HOME/ag-r1048"
target=ubuntu-amd64
python3.12 -ISB scripts/prepare_offline_classroom.py prepare \
  --release "$release" --target "$target" --output "$release/$target.zip"
```

Mac용은 `target=macos-arm64`로 바꾼다. 준비 과정은 원본 해시, Python과 npm의 잠금 파일을 검사한다. 이미 내려받은 파일만 쓰려면 `--local-only --wheelhouse 경로 --npm-cache 경로 --tarballs 경로`를 추가한다. ZIP과 원본을 옮기고 출력된 SHA-256은 별도로 대조한다.

## 대상 컴퓨터에서 대조하고 설치용 셸 열기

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

## 검증 범위

- Mac에서 전용 캐시로 설치본 대조 및 변경 탐지·복구 시험을 수행했다. 별도 합성 수업에서는 학생 20명이 웹으로 제출·재제출하여 40건을 확인했다. 이 시험은 Mac 자체의 네트워크를 차단하지 않았다.
- Ubuntu 24.04 x86-64 컨테이너에서 네트워크를 차단하고 일반 사용자로 Python 서버 패키지 설치와 모듈 로딩, npm 설치와 Next.js 빌드·실행, `/app/healthz`, `/app`, `/app/student`와 각 정적 자산의 응답을 확인했다. 운영체제 도구와 Node.js는 미리 설치했다. 물리 실습실의 인증·채점·좌석 교대 검증은 별도로 필요하다.
- R10.48.1 설치본 대조 도구는 `python3.12 -ISB scripts/build_installation_review.py --student-continuity --output /새/경로/Autograde-Inspect.pyz`로 생성한다. 상위 디렉터리는 미리 준비한다. 이 버전의 도구로 실제 임시 설치본 364개 소스와 wheel 및 명세를 대조하고 변경과 누락을 탐지했다. R10.48은 `--grading-budget`, R10.47은 `--grade-continuity`를 사용한다.
