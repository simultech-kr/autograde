# Ubuntu 실습실용 Autograde IDE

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

| 점검 항목 | 정상 판정 | 실패하면 확인할 것 |
| --- | --- | --- |
| 학생 포털 | 기관 포털의 `/app/healthz`에서 Next.js 서비스명·계약 버전·정상 응답을 확인 | 포털 주소, 인증서, Nginx의 `/app/` 경로와 Next.js 기동 상태 |
| 채점 API | 기관 API의 `/readyz`에서 HTTP 200과 `status=ready` 확인 | API 주소와 포트, TLS 인증서, 방화벽, API 서비스 상태 |
| C17 | 이 계정으로 표준 헤더를 사용하는 C 예제를 컴파일·링크하고 실행해 출력 `42` 확인 | C 컴파일러, 개발 헤더·링커, 임시 파일 쓰기·실행 권한 |
| C++17 | C++17 표준 라이브러리를 사용하는 예제를 컴파일·링크하고 실행해 출력 `42` 확인 | C++ 컴파일러와 표준 라이브러리 개발 패키지, 임시 파일 쓰기·실행 권한 |

네 줄 모두 정상이면 **수업 준비 상태 · 준비 완료 (4/4 정상)**이 표시된다. 한 항목이 실패하면 해당 줄에 오류 코드와 조치 방법이 표시되고 나머지 결과도 볼 수 있다. 예를 들어 `tls_expired`이면 좌석 시각과 서버에 적용된 인증서의 만료일을 확인한다. `compiler_missing`이면 좌석 관리자가 표시된 언어의 컴파일러를 설치한다. 공식 제출과 점수 공개는 [합성 과제 실습 절차](../certification/gs/ubuntu-24.04-실습실-검증.md)로 따로 검증한다.

문제를 해결한 후 같은 Ubuntu 계정에서 **수업 준비만 재점검**한다. IDE 창을 열거나 패키지를 다시 받지 않는다.

```sh
bash scripts/ide/install-ubuntu-ide.sh --check-classroom
```

기본 점검 주소는 설치본의 `autograde/runtime-settings.json`에서 읽는다. 다른 기관 서버를 시험하려면 포털과 API의 **HTTPS 도메인·포트**를 지정한다. 아래 옵션은 이번 점검에만 적용한다. IDE에서 사용할 주소는 학습 홈에서 별도로 설정한다.

```sh
bash scripts/ide/install-ubuntu-ide.sh --check-classroom \
  --portal-url https://classroom.example.edu:20010 \
  --api-url https://classroom.example.edu:20000
```

종료 코드 `0`은 수업 준비 완료, `2`는 수업 준비 확인 필요를 뜻한다. 설치나 편집기 기동 단계가 실패하면 수업 준비 단계에 진입하기 전에 오류로 종료한다. 준비 점검 실패 시 설치본과 등록된 아이콘은 유지된다. 이전 설치기를 사용한 좌석에서는 새 설치기가 작은 수업 점검 파일을 한 번 추가한다. 단독 설치기로 기관 미러에서 설치한 좌석은 처음 재점검할 때도 같은 `--base-url`을 지정한다.

Ubuntu 24.04.5 x86-64 가상 좌석에서 GCC/G++ 13.3과 임시 기관 CA를 신뢰하는 HTTPS 시험 서버로 검증했다. 신규 설치 중 API만 HTTP 503을 반환하자 IDE와 아이콘은 유지되고 3/4, 종료 코드 2가 표시됐다. 정상 주소로 재점검하자 GUI 재기동이나 IDE 재다운로드 없이 4/4, 종료 코드 0이 됐다.

### 기관 HTTPS 다운로드 주소 사용

기관이 직접 배포할 때는 운영자가 다음 네 파일을 실습석에서 접근할 수 있는 HTTPS 파일 서버의 **같은 디렉터리**에 한 번 올린다. 파일명은 유지한다.

- IDE 배포본 `dist/linux-desktop-0.5.26/Autograde-IDE-0.5.26-linux-x64.tar.gz`
- 설치 스크립트 `scripts/ide/install-ubuntu-ide.sh`
- 실행 점검 스크립트 `scripts/ide/check-linux-workbench.mjs`
- 수업 준비 점검 스크립트 `scripts/ide/check-ubuntu-classroom.mjs`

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
