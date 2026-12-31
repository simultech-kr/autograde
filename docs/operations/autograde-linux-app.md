# Ubuntu 실습실용 Autograde IDE

**Ubuntu Desktop 24.04 x86-64에서 새 시험을 진행할 때**는 [0.5.40 시작 안내](../guide/ubuntu-seat-0540.html)와 [설치·기관 설정](ubuntu-seat-0540.md)을 사용합니다. [X11 검증 결과](../testing/ubuntu-seat-0540.md)와 아래의 과거 버전별 설치 자료를 구분하세요.

대상은 Ubuntu Desktop 22.04·24.04의 x86-64 PC와 로컬 X11·Wayland 세션이다. 한 PC에서 여러 학생이 교대로 실습할 수 있다. 운영자가 배포본을 설치한 뒤 학생은 앱 메뉴의 **Autograde IDE**를 클릭한다.

## Ubuntu 24.04 실습석 설치

실습에 사용할 **일반 사용자**로 Ubuntu 그래픽 데스크톱에 로그인한다. `uname -m`이 `x86_64`인지 확인하고, Autograde 저장소 루트에서 다음 명령을 실행한다. 기본 다운로드 위치는 GitHub Releases의 `ide-linux-v0.5.26`이다. 기관에서 내부 파일 서버를 쓰거나 해당 릴리스 파일을 받을 수 없으면 아래의 [기관 HTTPS 다운로드 주소 사용](#기관-https-다운로드-주소-사용)을 따른다.

```sh
bash scripts/ide/install-ubuntu-ide.sh
```

설치기는 약 570 MiB의 IDE 0.5.26 배포본을 다운로드해 스크립트에 고정한 SHA-256과 대조한다. 기본 설치 위치는 `~/.local/share/autograde-ide/0.5.26`이다. `XDG_DATA_HOME`을 설정했다면 해당 디렉터리의 `autograde-ide/0.5.26`을 사용한다. 약 2 GiB의 설치 공간과 다운로드용 임시 공간을 준비한다. 이 설치는 현재 Ubuntu 계정이 소유한다. 공용 계정에서 설치된 프로그램을 학생이 변경할 수 없게 운영하는 시험실은 아래의 관리자 소유 `/opt` 설치 방법을 사용한다.

점검 중 빈 IDE 창이 잠시 열렸다 닫힌다. `workbench-ready`, `session-cleaned`와 **IDE 설치 완료**가 표시되면 앱 메뉴에 **Autograde IDE**가 등록되어 있다. 이어지는 **수업 준비 상태**에서 이 좌석의 서비스 연결과 실습 도구 결과를 확인한다. 학생 계정이나 수령 코드는 필요하지 않다.

2026년 12월 3일 Ubuntu 24.04.5 x86-64 가상 실습석(Xvfb/X11, 일반 사용자)에서 실제 0.5.26 배포본을 HTTPS 미러로 설치했다. 처음 실행과 재실행 모두 편집기 표시, 시험 세션 정리, 메뉴 등록을 확인했다. 배포본과 점검 파일은 각각 한 번만 내려받았다. 실물 PC에서는 같은 명령으로 해당 좌석의 그래픽·샌드박스 환경을 확인한다.

### 수업 준비 상태 확인

**Python 수업**에서는 설치할 때와 재점검할 때 모두 `--practice python`을 지정한다. 이 모드에서는 학생 PC에 Python이나 C/C++ 개발 도구를 설치할 필요가 없다. 첫 명령은 설치부터, 두 번째 명령은 이미 설치한 좌석의 상태 확인부터 시작한다.

```sh
bash scripts/ide/install-ubuntu-ide.sh --practice python
bash scripts/ide/install-ubuntu-ide.sh --check-classroom --practice python
```

| 실습 환경 | 확인 항목 | 준비 완료 표시 |
| --- | --- | --- |
| `--practice python` | 학생 포털, 채점 API, 내장 Python 3.12 | 3/3 |
| `--practice native` 또는 생략 | 학생 포털, 채점 API, C17, C++17 | 4/4 |
| `--practice all` | 학생 포털, 채점 API, Python 3.12, C17, C++17 | 5/5 |

이 설치기의 0.5.26 배포본은 Python 과제 수령, 내장 실행과 제출을 지원한다. **3/3**은 포털·API 상태와 내장 Python 실행을 확인한 결과다. [자전거 대여료 수업](python-class-demo.md)에서 별도 `division.py` 강의자료 동기화와 새 표준입력 화면까지 시연하려면 0.5.28 이상의 확장이 필요하다. 아래 0.5.34 시연판은 제한 모드 안내도 제공한다. 점검 화면에서 확장 버전을 확인한다.

| 점검 항목 | 정상 판정 | 실패하면 확인할 것 |
| --- | --- | --- |
| 학생 포털 | 기관 포털의 `/app/healthz`에서 Next.js 서비스명·계약 버전·정상 응답을 확인 | 포털 주소, 인증서, Nginx의 `/app/` 경로와 Next.js 기동 상태 |
| 채점 API | 같은 API 주소에서 `/readyz`가 `status=ready`, `/v1/healthz`가 `status=ok`·`service=autograde-ide-api`·`contract_version="1"`을 반환해야 한다. 두 경로 모두 HTTP 200과 JSON 응답을 확인한다. | 웹 서버도 `/readyz`에 정상 응답할 수 있다. `/v1/healthz`에서 `not_found`나 `invalid_response`가 나오면 API 포트, Nginx의 `/v1/` 전달 대상, 해당 경로를 지원하는 서버 버전인지 확인한다. |
| Python 3.12 | 확장 버전 일치와 실행기·표준 라이브러리 해시를 대조한 뒤 내장 실행기로 모듈을 불러와 입력 `21`, 출력 `결과 42` 확인 | `python_missing`, `python_bundle_invalid`, `python_bundle_mismatch`는 승인된 IDE와 해당 버전의 점검 도구를 함께 확인한다. `python_timeout`은 CPU·메모리 부하를 확인한다. |
| C17 | 이 계정으로 표준 헤더를 사용하는 C 예제를 컴파일·링크하고 실행해 출력 `42` 확인 | C 컴파일러, 개발 헤더·링커, 임시 파일 쓰기·실행 권한 |
| C++17 | C++17 표준 라이브러리를 사용하는 예제를 컴파일·링크하고 실행해 출력 `42` 확인 | C++ 컴파일러와 표준 라이브러리 개발 패키지, 임시 파일 쓰기·실행 권한 |

선택한 항목이 모두 정상이면 **수업 준비 상태 · 준비 완료**가 표시된다. 한 항목이 실패하면 해당 줄에 오류 코드와 조치 방법이 표시되고 나머지 결과도 볼 수 있다. 예를 들어 `tls_expired`이면 좌석 시각과 서버에 적용된 인증서의 만료일을 확인한다. `compiler_missing`이면 좌석 관리자가 표시된 언어의 컴파일러를 설치한다. 내장 Node가 시작되지 않으면 Ubuntu의 `libatomic1` 설치와 파일 실행 권한도 확인한다. 공식 제출과 점수 공개는 [합성 과제 실습 절차](../certification/gs/ubuntu-24.04-실습실-검증.md)로 따로 검증한다.

문제를 해결한 후 같은 Ubuntu 계정에서 **수업 준비만 재점검**한다. IDE 창을 열거나 패키지를 다시 받지 않는다.

```sh
bash scripts/ide/install-ubuntu-ide.sh --check-classroom
```

### 기관의 접속 주소와 설치본 대조

주소를 생략하면 설치본의 `autograde/runtime-settings.json`에서 학생 포털(`autograde.studentPortalBaseUrl`)과 채점 API(`autograde.serviceBaseUrl`)의 기본값을 읽는다. **좌석 인수 시** 아래 예시의 두 주소를 기관이 안내한 HTTPS 주소로 바꾸고 `--verify-settings`로 대조한다. 설치할 때도 이 옵션을 사용할 수 있다. 이미 설치했다면 아래처럼 `--check-classroom`을 함께 지정한다.

```sh
bash scripts/ide/install-ubuntu-ide.sh --check-classroom --practice python --verify-settings \
  --portal-url https://classroom.example.edu:20010 \
  --api-url https://classroom.example.edu:20000
```

| 표시 | 의미와 조치 |
| --- | --- |
| **수업 준비 상태 · 준비 완료** | 설치본 기본 주소와 선택한 실습 도구의 점검을 통과했다. 기관 지정 주소와의 일치까지 확인하려면 위와 같이 두 주소와 `--verify-settings`를 함께 사용한다. |
| `settings_mismatch` | 지정한 주소와 기본 주소가 달라 해당 서비스에는 접속하지 않았다. 일치하는 다른 서비스는 계속 점검한다. 입력한 도메인과 포트를 확인하고 필요하면 기관 설정을 반영한 배포본을 준비한다. |
| **임시 주소 점검 · 점검 통과** | `--verify-settings`를 빼고 기본값과 다른 주소를 지정하면 그 주소에 한해 연결을 시험한다. 이 경우 3/3이어도 설치본 기본 주소의 연결은 입증되지 않는다. |
| `missing_url`·`invalid_url`·`not_run` | 주소가 빠졌거나 형식이 잘못돼 두 서비스 연결을 모두 보류했다. 계정 정보·경로·쿼리 없이 HTTPS 도메인과 포트를 지정한다. |

주소 옵션은 점검에만 쓰이며 설치본 설정을 변경하지 않는다. 실습을 시작할 때 **Autograde IDE → 학습 홈**에서 학생이 실제로 선택한 주소를 확인한다.

종료 코드 `0`은 표시된 범위의 점검 통과, `2`는 확인 필요를 뜻한다. 설치나 편집기 기동 단계가 실패하면 수업 준비 단계에 진입하기 전에 오류로 종료한다. 준비 점검 실패 시 설치본과 등록된 아이콘은 유지된다. 이전 설치기를 사용한 좌석에서는 새 설치기가 작은 수업 점검 파일을 한 번 추가한다. 단독 설치기로 기관 미러에서 설치한 좌석은 처음 재점검할 때도 같은 `--base-url`을 지정한다.

Ubuntu 24.04.5 x86-64 가상 좌석에서 GCC/G++ 13.3과 임시 기관 CA를 신뢰하는 HTTPS 시험 서버로 검증했다. 신규 설치 중 API만 HTTP 503을 반환하자 IDE와 아이콘은 유지되고 3/4, 종료 코드 2가 표시됐다. 정상 주소로 재점검하자 GUI 재기동이나 IDE 재다운로드 없이 4/4, 종료 코드 0이 됐다.

2026년 12월 15일 별도 Ubuntu 24.04.5 x86-64 컨테이너에서 0.5.26 배포본의 Node와 확장, Python 실행기를 사용해 `--practice python` 3/3을 확인했다. 운영체제 Python과 C 컴파일러는 설치하지 않았으며 기본 이미지에 빠진 `libatomic.so.1`은 시험용 읽기 전용 경로로 제공했다. 포털·API는 컨테이너 내부의 임시 HTTPS 응답으로 점검했다. 실제 수업망, 그래픽 화면과 로그인·제출은 대상 좌석에서 별도로 검증한다.

### Python 수업 전용 0.5.34 시연판

**기존 GS 상담 후보와 분리한 미서명 실습용 빌드**다. 관리자는 별도 시험 계정으로 시연판 폴더 전체를 옮기고 [시작 안내](../../scripts/ide/linux-python-demo.md)를 따른다. `install-python-demo.sh`는 같은 폴더의 압축 파일과 점검 도구만 사용하며 내려받기 주소로 자동 전환하지 않는다. 0.5.26 설치 폴더와 다른 버전의 메뉴 항목은 덮어쓰지 않는다.

[R8.3 점검 도구를 포함한 0.5.34 시연판](../testing/python-release-rehearsal.md#r83-ubuntu-좌석-점검-도구)은 Python 점검을 자동 선택한다. 해당 폴더에서 새로 설치할 때는 다음 명령의 `--check-classroom`만 빼고 실행한다.

```sh
bash ./install-python-demo.sh --check-classroom --verify-settings \
  --portal-url https://classroom.example.edu:20010 \
  --api-url https://classroom.example.edu:20000
```

학생이 **제한 모드**로 들어오면 **학습 홈 → 작업 영역 신뢰 설정 열기**에서 경로를 확인한다. IDE가 이번 실습을 위해 연 본인의 작업 폴더라면 그 폴더만 신뢰한다. 상위 폴더에는 신뢰를 부여하지 않는다. 학습 홈으로 돌아와 수령 코드를 입력한다. 새로 내려받는 웹 과제의 기본 폴더명은 과제 제목을 따른다.

빌드 담당자가 지정한 0.5.26 배포본과 검토를 마친 0.5.34 VSIX로 시연판을 다시 만들 때는 아래 명령을 사용한다. 패키지 제작 PC에는 Python 3.12와 Node.js 26.13.0이 필요하다. 승인받은 VSIX의 SHA-256을 별도로 대조하고 **새 출력 경로**를 지정한다. Mac과 같은 수업용 편집기 수정 절차를 적용하고 이 기준본에서 에이전트만 사용하는 모듈을 경로별로 제외한 뒤 구성 목록을 다시 만든다. 원본·기존 설치본과 언어 확장 내부의 공용 모듈은 유지한다. 기준본 변경, 추가 편집기 변경 또는 네이티브 변경 시 정식 Linux 빌드 절차를 따른다.

```sh
python3.12 scripts/ide/package-linux-python-demo.py \
  --vsix build/python-class-demo/0.5.34/autograde-vscode-0.5.34.vsix \
  --vsix-sha256 "$APPROVED_VSIX_SHA256" \
  --output build/python-class-demo/0.5.34/linux-0.5.34
```

새 시연판은 확장 버전이 이전과 같아도 압축 파일 해시가 다르다. [시연판 대조 절차](python-license-review.md#새-수업용-설치본-두-개를-비교할-때)를 따른다. 기존 설치본을 그대로 둔 채 시험하려면 새 시험 계정을 사용한다.

프로그램과 격리 채점기를 모두 갖춘 **시험 전용 Ubuntu 장비**에서만 저장소 최상위의 아래 시험을 실행한다. [채점 이미지 준비](isolated-instructor-authoring.md)를 마친 `IMAGE`는 승인된 전체 이미지 이름과 SHA-256 다이제스트다. 학생 실습용 계정에 Docker 권한을 줄 필요는 없다.

```sh
python -m pytest -q -s tests/isolated/test_linux_python_classroom.py \
  --isolated-grading-image "$IMAGE" \
  --linux-ide-package "${XDG_DATA_HOME:-$HOME/.local/share}/autograde-ide/0.5.34"
```

2026년 12월 15일 합성 시험은 네트워크를 분리한 Ubuntu 24.04.5 컨테이너의 실제 시연판 Node와 내장 확장으로 진행했다. 컨테이너 내부 루프백 요청을 표준 입출력으로 시험 Mac의 일회용 서버에 연결했다. 라이브러리 `libatomic.so.1`은 읽기 전용으로 제공했다. 과제 수령, 보충 자료 다운로드 1회와 재사용 1회, 연습 중 요청 0건, 공식 제출 오류 위치 2개와 60점에서 100점으로의 재제출 및 이전 최고점을 확인했다. 제한 모드에서 신뢰한 상태로 전환하는 화면을 각각 렌더링해 수령 코드 입력 가능 여부와 과제 폴더명을 검사했다. 설치 후 점검은 임시 인증서와 가상의 설치 경로를 사용해 포털·API·Python 3/3을 확인했다. 이전 0.5.29 시연판에서는 Ubuntu 22.04.5 컨테이너에서 Electron의 Node 모드로 내장 Python 예제를 실행했다.

앞선 0.5.28 내부 시연판의 Xvfb 설치 시험은 체크섬 대조와 압축 해제 후 Chromium이 사용할 사용자 네임스페이스가 없어 `sandbox_unavailable`로 중단됐다. 이 시연판의 그래픽 실행·좌석 교대는 실습실 PC에서 추가 확인해야 한다.

### 기관 HTTPS 다운로드 주소 사용

기관이 직접 배포할 때는 운영자가 다음 네 파일을 실습석에서 접근할 수 있는 HTTPS 파일 서버의 **같은 디렉터리**에 한 번 올린다. 파일명은 유지한다.

- IDE 배포본 `dist/linux-desktop-0.5.26/Autograde-IDE-0.5.26-linux-x64.tar.gz`
- 설치 스크립트 `scripts/ide/install-ubuntu-ide.sh`
- 실행 점검 스크립트 `scripts/ide/check-linux-workbench.mjs`
- 수업 준비 점검 스크립트 `scripts/ide/check-ubuntu-classroom.mjs`

설치 스크립트가 두 점검 파일의 SHA-256을 검사합니다. 세 스크립트를 같은 커밋에서 가져와 새 배포 디렉터리에 함께 게시하세요. 기존 디렉터리는 이전 설치 스크립트를 쓰는 좌석을 위해 유지합니다. 점검 도구가 0.5.38의 Python 파일을 인식하더라도 위 설치 스크립트가 받는 IDE는 0.5.26입니다.

저장소가 있는 좌석에서는 아래 예시의 URL을 기관에서 준비한 **디렉터리 주소**로 교체한다.

```sh
bash scripts/ide/install-ubuntu-ide.sh --base-url https://downloads.example.edu/autograde/0.5.26
```

새 좌석에서는 저장소를 복제할 필요 없이 기관이 안내한 설치 스크립트를 받아 실행할 수 있다. 빈 작업 폴더에서 다음을 실행한다.

```sh
mirror=https://downloads.example.edu/autograde/0.5.26
curl --fail --show-error --location --proto '=https' --proto-redir '=https' \
  "$mirror/install-ubuntu-ide.sh" --output install-ubuntu-ide.sh &&
  bash ./install-ubuntu-ide.sh --base-url "$mirror"
```

브라우저 로그인이나 다운로드 승인 화면 없이 해당 주소에서 원본 파일을 받을 수 있어야 한다. 설치기는 압축 파일과 두 점검 스크립트의 SHA-256을 각각 확인한다. 404가 발생하면 서버의 파일명과 URL을 대조한다. 체크섬이 일치하지 않으면 기관 배포 파일을 원본으로 교체한 뒤 다시 실행한다. [릴리스 파일별 SHA-256](../certification/gs/SHA256SUMS)

### 오프라인 또는 관리자 소유 /opt 설치

1. 빌드 PC의 `dist/linux-desktop-0.5.26/` 폴더에서 아래 두 파일을 USB나 기관 파일 공유를 통해 Ubuntu PC의 같은 폴더로 옮긴다.
   - `Autograde-IDE-0.5.26-linux-x64.tar.gz` (약 570 MiB)
   - `Autograde-IDE-0.5.26-linux-x64.tar.gz.sha256`
2. Ubuntu PC에서 두 파일을 둔 폴더의 터미널을 연다. `/opt`에 압축을 푼 후 약 2 GiB를 사용한다. 아래 명령은 체크섬이 일치하고 새 설치 폴더를 만들었을 때만 압축을 푼다. 기존 설치 갱신은 [교체·복귀 절차](../../ide/code-oss/linux/INSTALL-LINUX.md#업데이트-및-아이콘-제거)를 따른다.

   ```sh
   archive=Autograde-IDE-0.5.26-linux-x64.tar.gz
   install_dir=/opt/autograde-ide-0.5.26
   sha256sum --strict -c "$archive.sha256" &&
     sudo mkdir -m 0755 "$install_dir" &&
     sudo tar --no-same-owner --no-same-permissions -xzf "$archive" --strip-components=1 -C "$install_dir"
   ```

3. **실습용 일반 사용자**로 로컬 그래픽 데스크톱에 로그인해 다음 명령을 실행한다. `--check`의 JSON에서 `event`가 `ready`, `gui`가 `wayland` 또는 `x11`이면 아이콘이 등록된다. 같은 Linux 계정을 공유하는 좌석은 한 번만 등록하면 된다.

   ```sh
   install_dir=/opt/autograde-ide-0.5.26
   "$install_dir/bin/autograde-ide" --check &&
     "$install_dir/bin/install-autograde-desktop"
   ```

   일반 사용자로 저장소 루트에서 수업 준비 상태를 점검한다.

   ```sh
   "$install_dir/runtime/bin/node" --use-system-ca scripts/ide/check-ubuntu-classroom.mjs "$install_dir"
   ```

학생은 앱 메뉴의 **Autograde IDE**를 선택한다. Node.js와 Python 3.12는 앱에 포함되어 있다. 로컬 C/C++ 과제를 시험할 좌석에는 운영자가 GCC/G++ 또는 Clang/Clang++을 준비한다. 바탕화면에도 아이콘을 추가하려면 등록 명령에 `--desktop-dir "$(xdg-user-dir DESKTOP)"`을 붙인다.

### 시작 점검이 실패할 때

| 오류 코드 | 확인할 항목 |
|---|---|
| `gui_unavailable` 또는 `root_user` | Ubuntu PC의 로컬 그래픽 화면에서 일반 사용자로 터미널을 열고 `--check`를 다시 실행한다. |
| `libraries_unavailable` | 실제 설치 경로에서 `ldd ./editor/electron/autograde-ide`를 실행해 `not found`인 라이브러리를 확인하고 배포판 패키지를 설치한다. |
| `sandbox_unavailable` | Ubuntu 24.04의 AppArmor가 비특권 사용자 네임스페이스를 제한할 수 있다. 운영자가 `sudo journalctl -k -b --grep='apparmor="DENIED"'`로 해당 시각의 거부를 확인한다. 기관 정책에 따라 이 설치 경로에 적용할 프로필 또는 실행기가 지원하는 관리자 소유 Chromium sandbox helper를 검토한 뒤 일반 사용자로 `--check`를 다시 실행한다. [Ubuntu 24.04 릴리스 노트](https://documentation.ubuntu.com/release-notes/24.04/) · [실행기 요구사항](../../ide/code-oss/linux/INSTALL-LINUX.md#설치-조건) |
| `Desktop entry belongs to another package` | 기존 아이콘이 다른 위치를 가리키는지 확인한다. 설치 위치를 전환할 때는 기존 설치본의 `bin/install-autograde-desktop --uninstall`로 아이콘을 해제하고 새 설치기를 다시 실행한다. |

## 배포본의 편집기 화면 자동 점검

온라인 설치기는 이 점검을 자동으로 실행한다. 수동 설치 후 점검하거나 편집기만 다시 시험할 때는 저장소 루트에서 실제 설치 경로를 지정해 다음을 실행한다. 오프라인으로 설치했다면 `install_dir`에 `/opt/autograde-ide-0.5.26`을 지정한다.

```sh
install_dir="${XDG_DATA_HOME:-$HOME/.local/share}/autograde-ide/0.5.26"
"$install_dir/runtime/bin/node" scripts/ide/check-linux-workbench.mjs "$install_dir"
```

두 JSON 이벤트 `workbench-ready`, `session-cleaned`와 종료 코드 0을 확인한다. `--check`는 호스트의 실행 요건을 검사하고, 이 명령은 빈 창만 뜨는 패키지도 검출한다.

## 과제 수령부터 두 학생의 좌석 교대까지

교수자는 시험용 분반에 **수령·제출 기간이 열려 있는 과제 한 개**를 공개하고, 학생 A와 B 역할의 테스트 계정 두 개를 등록한다. 점수까지 즉시 확인하려면 즉시 공개 과제와 실행 중인 채점 작업자를 사용한다. Python 시험 과제로 저장소의 [입력을 두 배로 출력하는 예제](../../examples/direct-bundle/starter/main.py)를 사용할 수 있다.

1. **학생 A가 수령 코드를 발급한다.** 외부 브라우저로 학생 포털에 로그인해 시험용 분반과 과제를 선택하고 수령 코드를 발급한다. 현 파일럿의 학생 포털은 `https://ai.cbchoi.info:20010/app/student`, IDE에 입력할 API 주소는 `https://ai.cbchoi.info:20000`이다. 기관별 설치에서는 해당 기관의 웹·API 주소를 사용한다.
2. **IDE에 과제를 연다.** 앱 메뉴에서 **Autograde IDE**를 열고 학습 홈의 서버 주소를 확인한다. 수령 코드를 입력해 **코드로 연결**을 누른다. 수령한 과제를 다운로드해 새 실습 폴더에 문제 설명과 시작 파일이 보이는지 확인한다.
3. **로컬에서 실행한다.** Python 과제에서 **이 컴퓨터에서 연습 실행**을 선택한다. 두 배 출력 예제라면 입력 `21`에 기본 코드가 `21`을 출력한다. C/C++ 과제는 소스와 헤더를 저장한 다음 터미널에서 컴파일·실행한다.
4. **제출과 재제출을 확인한다.** 기본 코드를 저장하고 **공식 제출 · 서버 채점**을 선택한다. 영수증의 제출 식별자를 기록하고 **이번 제출 결과 확인**에서 점수가 공개될 때까지 기다린다. 코드를 고쳐 로컬에서 기대 출력을 확인한 다음 다시 저장·제출한다. 새 영수증의 식별자가 달라야 하며, 이번 점수와 이전 최고점이 각각 어느 제출인지 확인한다. 저장소 예제의 10점 채점 설정에서는 입력 `21`에 `42`를 출력하도록 수정하면 첫 제출 **2/10점**, 재제출 **10/10점**, 이전 최고점 **2/10점**이다. 다른 과제는 교수자가 등록한 채점 기준을 적용한다.
5. **종료한다.** 최근 서버 작업 저장 시각과 공식 제출 영수증을 확인한다. 내보내기도 시험하려면 **내 학습내용 내보내기**로 테스트 ZIP을 개인 USB에 저장한다. 공용 실습의 IDE 창을 모두 닫고 종료 확인을 승인한다. IDE는 자체 실습 공간을 정리한다. 포털에 사용한 외부 브라우저에서도 로그아웃하고, 시크릿 창을 사용했다면 해당 창을 모두 닫는다.
6. **세션 삭제를 확인한다.** 다음 학생이 앱을 열기 전에 **방금 IDE를 실행한 Linux 계정**의 데스크톱 터미널에서 실행한다. `current`에는 실습 코드와 IDE 로그인 상태가 함께 들어 있다. `정리 완료`가 표시되어야 하며, 내보내기를 시험했다면 USB의 ZIP은 계속 열려야 한다.

   ```sh
   session="/tmp/ag-linux-lab-$(id -u)/current"
   if [ ! -e "$session" ] && [ ! -L "$session" ]; then
     echo '정리 완료'
   else
     echo "세션이 남아 있음: $session"
   fi
   ```

   경로가 남아 있으면 실행기가 종료 정리 중인지 확인하고 잠시 후 다시 검사한다. 계속 남아 있다면 해당 좌석의 교대를 보류하고 실행 중인 IDE와 종료 오류를 확인한다. 운영자가 학생 자료를 수동 삭제할 필요 없이 실행기에서 정상 정리 여부를 확인하는 시험이다.
7. **학생 B로 같은 좌석을 연다.** 같은 Linux 계정에서 아이콘을 다시 눌러 A의 파일이 보이지 않고 새 수령 코드를 요구하는지 확인한다. B가 자신의 코드로 연결해 본인 과제를 열면 통과다. A는 포털에 다시 로그인해 자신의 공식 제출 결과가 서버에 남아 있는지 확인할 수 있다.

수업에서 화면 공유를 쓸 때에는 학생의 미리보기·승인, 교수자의 IDE 창 수신, 학생의 중지까지 별도로 확인한다. [교내 화면 공유 시험](classroom-screen-sharing.md#ubuntu-좌석에서-배포본-시험)

0.5.26 배포본은 Ubuntu 22.04.5 x86-64 컨테이너에서 일반 사용자로 Xvfb(X11)와 Weston(Wayland) 그래픽 세션을 열어 편집기 표시와 세션 삭제를 확인했다. 학생 PC에 설치하기 전에 기관에서 사용하는 Ubuntu 버전, GPU와 입력 장치, 디스플레이 배율에서도 위 순서로 확인한다.

작업 저장본과 공식 제출의 기록 방식은 별도로 확인할 수 있다. [로컬 연습과 공식 채점](local-practice.md) · [공용 작업 폴더와 저장본 복원](shared-workspace-checkpoints.md) · [기관용 IDE 빌드](institution-ide-builds.md)
