# Ubuntu 실습실용 Autograde IDE

대상은 Ubuntu Desktop 22.04·24.04의 x86-64 PC와 로컬 X11·Wayland 세션이다. 한 PC에서 여러 학생이 교대로 실습할 수 있다. 운영자가 배포본을 설치한 뒤 학생은 앱 메뉴의 **Autograde IDE**를 클릭한다.

## Ubuntu 24.04 실습석 설치

1. 실습실 PC에서 `uname -m`이 `x86_64`인지 확인한다. 운영자의 빌드 PC에 있는 `dist/linux-desktop-0.5.26/` 폴더에서 아래 두 파일을 USB나 기관 파일 공유를 통해 Ubuntu PC의 같은 폴더로 옮긴다. 설치 파일은 Git 관리 대상에서 제외되어 있어 `git pull`로는 소스와 점검 스크립트가 갱신된다.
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

학생은 앱 메뉴의 **Autograde IDE**를 선택한다. Node.js와 Python 3.12는 앱에 포함되어 있다. 로컬 C/C++ 과제를 시험할 좌석에는 운영자가 GCC/G++ 또는 Clang/Clang++을 준비한다. 바탕화면에도 아이콘을 추가하려면 등록 명령에 `--desktop-dir "$(xdg-user-dir DESKTOP)"`을 붙인다.

### 시작 점검이 실패할 때

| 오류 코드 | 확인할 항목 |
|---|---|
| `gui_unavailable` 또는 `root_user` | Ubuntu PC의 로컬 그래픽 화면에서 일반 사용자로 터미널을 열고 `--check`를 다시 실행한다. |
| `libraries_unavailable` | 운영자가 `ldd /opt/autograde-ide-0.5.26/editor/electron/autograde-ide` 출력에서 `not found`인 라이브러리를 확인해 배포판 패키지를 설치한다. |
| `sandbox_unavailable` | Ubuntu 24.04의 AppArmor가 비특권 사용자 네임스페이스를 제한할 수 있다. 운영자가 `sudo journalctl -k -b --grep='apparmor="DENIED"'`로 해당 시각의 거부를 확인한다. 기관 정책에 따라 이 설치 경로에 적용할 프로필 또는 실행기가 지원하는 관리자 소유 Chromium sandbox helper를 검토한 뒤 일반 사용자로 `--check`를 다시 실행한다. [Ubuntu 24.04 릴리스 노트](https://documentation.ubuntu.com/release-notes/24.04/) · [실행기 요구사항](../../ide/code-oss/linux/INSTALL-LINUX.md#설치-조건) |

## 배포본의 편집기 화면 자동 점검

저장소에서 아래 명령을 실행하면 별도의 빈 시험 세션을 열어 실제 편집기 영역과 창 제목이 표시되는지 확인한다. 검사가 끝나면 IDE를 닫고 실행기가 시험 세션을 삭제했는지 확인한다. 그래픽 세션에 로그인한 운영자용 시험 계정에서 실행하며 학생 계정이나 수령 코드는 필요하지 않다.

```sh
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
