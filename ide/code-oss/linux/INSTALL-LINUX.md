# Autograde IDE — Linux 운영자 설치 안내

이 안내서는 Ubuntu Desktop 22.04·24.04의 x86-64 실습석을 기준으로 합니다. 운영자가 앱을 한 번 설치하면 학생은 앱 메뉴의 **Autograde IDE**를 클릭합니다. Node와 편집기가 패키지에 포함되어 있습니다.

## 설치 조건

- 배포본의 CPU 아키텍처가 PC와 일치해야 합니다. `uname -m`이 `x86_64`인 PC에는 `linux-x64` 패키지를 사용합니다. 기관에서 운영하는 Ubuntu 버전과 데스크톱 환경에서 아래 수용 검사를 진행합니다.
- 일반 사용자로 로그인한 로컬 X11 또는 Wayland 데스크톱이 필요합니다. SSH X11 전달, root 실행, WSL 환경은 이 실행기에서 거절합니다.
- 번들 Node.js 26.13.0에는 `libatomic` 런타임이 필요합니다. Ubuntu/Debian에서는 운영자가
  `sudo apt-get install libatomic1`을 실행하고 RPM 계열에서는 해당 `libatomic` 패키지를 준비합니다.
  [Node 공식 요구사항](https://github.com/nodejs/node/blob/v26.13.0/BUILDING.md#official-binary-platforms-and-toolchains)을 참고합니다.
- Electron용 시스템 라이브러리와 `/usr/bin/ldd`, `/usr/bin/unshare`가 필요합니다. Ubuntu 계열에서는 배포판에 맞는 GTK 3, NSS, ALSA, GBM, X11/ATK 라이브러리 등을 운영자가 준비합니다. 실행기는 라이브러리를 자동 설치하지 않습니다.
- Chromium이 사용할 수 있는 사용자 네임스페이스 또는 관리자가 올바르게 설치한 root 소유 sandbox helper가 필요합니다. AppArmor 등 호스트 정책 때문에 추가 운영자 설정이 필요할 수 있습니다. 패키징은 setuid 권한을 추가하거나 보안 정책을 변경하지 않습니다. `--no-sandbox`는 지원하지 않습니다.
- 앱과 임시 세션 경로는 로컬 Linux 파일 시스템이어야 합니다. 현재 ext 계열, btrfs, XFS, tmpfs, overlayfs, F2FS, ZFS를 확인합니다. NFS·SMB·Windows 공유 폴더는 거절합니다.
- 시작 실패를 대화상자로 표시하려면 `zenity` 또는 `kdialog`를 설치합니다. 없으면 아래 `--check` 명령의 오류를 확인합니다. Node 자체가 시작되지 않으면 JSON 이전에 표준 오류로 런타임 설치 안내가 나옵니다.

## 설치

압축 파일과 함께 제공된 SHA-256을 확인하고, **새 비어 있는 로컬 설치 경로**에 압축을 풉니다. 기존 설치 위에 덮어쓰지 않습니다. 기관 관리자가 `/opt` 아래에 읽기 전용으로 배치하거나, 실습 사용자 소유의 고정된 앱 폴더를 사용할 수 있습니다. 설치 후 폴더를 옮기면 아이콘 경로도 다시 등록해야 합니다.

실습용 일반 사용자로 다음을 실행합니다. 경로에 공백과 한글을 사용할 수 있으며 반드시 따옴표를 유지합니다. 데스크톱 표준의 제약 때문에 실행 파일 경로의 `%`, `=`와 제어 문자는 거절합니다.

```sh
"/opt/Autograde IDE/bin/autograde-ide" --check
"/opt/Autograde IDE/bin/install-autograde-desktop"
```

첫 번째 명령의 JSON에서 `event`가 `ready`이고 `gui`가 `x11` 또는 `wayland`인지 확인합니다. 두 번째 명령은 현재 사용자의 `$XDG_DATA_HOME/applications` 또는 `~/.local/share/applications`에 `autograde-ide.desktop`을 등록합니다. 같은 설치 경로로 여러 번 실행할 수 있습니다. 앱 메뉴의 **Autograde IDE**로 실행합니다. 화면 바탕에 아이콘을 추가하려면 실제 바탕화면 폴더를 직접 지정합니다.

```sh
"/opt/Autograde IDE/bin/install-autograde-desktop" \
  --applications-dir "$HOME/.local/share/applications" \
  --desktop-dir "$HOME/Desktop"
```

메뉴를 먼저 등록한 뒤 같은 명령에 `--desktop-dir`을 추가해도 됩니다. 한국어 바탕화면 경로는 `xdg-user-dir DESKTOP`으로 확인합니다. 데스크톱 환경이 요구하는 “실행 허용/신뢰” 승인은 사용자가 직접 처리합니다. 설치기는 자동으로 신뢰 속성을 변경하지 않습니다.

## 기관 서버를 모든 좌석에서 기본으로 열기

0.5.40 Linux 설치판은 시작할 때 `/etc/autograde/institution-discovery.json`을 확인합니다. 파일이 없으면 설치본의 기본 주소를 사용합니다. 기관 도메인이 다른 경우에는 수업 전에 전산 담당자가 다음 형식의 공개 설정을 배치합니다. 앱 설치와 업데이트는 이 파일을 만들거나 변경하지 않습니다.

```json
{
  "schema": "autograde.ide-discovery.v1",
  "selectedInstitutionId": "campus",
  "trustedServers": [
    {
      "institutionId": "campus",
      "displayName": "교내 실습실",
      "apiUrl": "https://grading.example.edu",
      "portalUrl": "https://classroom.example.edu"
    }
  ]
}
```

1. 예시의 두 주소를 기관에서 사용하는 서로 다른 HTTPS 도메인 또는 포트로 바꾸세요. 도메인은 소문자로 작성하고 표준 포트 443은 생략합니다. IP 주소, 경로, 계정, 토큰, 인증서는 넣지 않습니다. 기관을 여러 곳 등록한다면 최대 32개까지 넣고 시작할 기관의 ID를 지정합니다.
2. 관리자가 시스템 설정 디렉터리와 파일을 root 소유로 준비합니다. 권장 권한은 디렉터리 0755, 파일 0644입니다. 학생이 수정할 수 있는 경로, 링크, 32 KiB를 넘는 파일은 사용할 수 없습니다. 기존 설정이 있으면 담당자와 함께 내용을 확인하고 보존한 뒤 수정하세요.
3. 일반 계정에서 설치본의 `bin/autograde-ide --check`를 실행합니다. 함께 받은 설치 스크립트에 `--check-classroom --verify-settings --portal-url https://classroom.example.edu --api-url https://grading.example.edu`를 붙여 실제 기관 주소 두 개를 대조합니다. 형식이나 권한에 오류가 있으면 기본 서버로 넘어가지 않고 실행을 중단합니다.
4. 학생은 IDE를 열어 학습 홈에서 해당 기관을 확인한 뒤 수령 코드를 입력합니다. 실습 중 다른 서버를 선택해도 다음 실행에는 관리자가 지정한 기관으로 시작합니다. 이 설정은 학생의 로그인이나 실습 코드를 보존하지 않습니다. 기관 설정을 바꾼 뒤에는 실행 중인 IDE의 작업을 서버에 저장하고 완전히 종료한 다음 다시 실행합니다.

## 업데이트 및 아이콘 제거

1. 학생이 작업을 서버에 저장하고 IDE를 종료합니다.
2. 새 배포본의 체크섬을 확인하고 다른 고정 폴더에 압축을 풀어 새 실행기의 `--check`를 실행합니다.
3. 기존 패키지의 `bin/install-autograde-desktop --uninstall`을 실행합니다. 바탕화면에도 등록했다면 설치 시 사용한 `--desktop-dir`과 사용자 지정 `--applications-dir`을 함께 지정합니다.
4. 새 패키지의 `bin/install-autograde-desktop`으로 같은 위치에 등록합니다. 앱 메뉴에서 정상 실행되는지 확인한 후 운영자가 이전 앱 폴더를 정리합니다. 이전 버전으로 돌아갈 때도 같은 순서로 아이콘의 대상을 전환합니다.

제거 명령은 현재 사용자가 소유하며 해당 설치 경로를 가리키는 원래 내용의 바로가기만 제거합니다. 다른 프로그램이 만든 파일이나 수정한 바로가기가 있으면 경로를 확인하라는 오류를 표시합니다. `--uninstall`이 없는 구버전이라면 바로가기 속성에서 `Exec` 경로를 확인하고 해당 바로가기를 직접 제거합니다.

## 학생 실습

앱 메뉴에서 **Autograde IDE**를 열고 학생 포털이 발급한 과제 수령 코드를 입력합니다. 과제를 열고 **이 컴퓨터에서 연습 실행**을 선택하면 실습석의 도구로 실행합니다. C/C++ 수업은 운영자가 GCC/G++ 또는 Clang/Clang++을 설치해야 합니다. Python 과제는 IDE에 내장된 CPython 3.12로 실행합니다. **공식 제출**을 누르면 서버에서 공식 채점하고 결과를 IDE에 표시합니다.

## 실습 종료와 개인정보

각 실행은 `/tmp/ag-linux-lab-<uid>/current/workspace`의 빈 작업 폴더와 새 전용 세션에서 시작합니다. 과제 코드, 교재, 사용자 프로필, 확장 저장소, 캐시, 임시 파일, HOME과 터미널 기록은 세션에 둡니다. 정상 종료와 편집기 충돌 후에는 프로세스가 종료된 것을 확인하고 해당 세션만 정리합니다. 이전 실행의 소유권·프로세스 상태를 확인할 수 없으면 새 실습을 열지 않습니다.

학생은 종료 전에 필요한 결과를 **명시적으로 내보내기**해야 합니다. 세션 밖으로 내보낸 ZIP 등은 삭제하지 않습니다. 강제 전원 종료 뒤에는 다음 실행이 안전하게 확인할 수 있는 중단 세션만 복구 정리합니다. `/tmp` 청소 정책이 실행 중 파일을 지우지 않도록 기관이 운영해야 합니다.

같은 운영체제 계정의 악의적인 사용자에 대한 보안 격리나 디스크의 복구 불가능한 삭제를 제공하는 것은 아닙니다. DBus·그래픽 세션은 현재 로그인 사용자의 데스크톱과 연결됩니다. 학생별 OS 계정 또는 OS 차원의 격리가 필요한 기관은 별도로 구성해야 합니다.

설치본은 일반적인 확장 설치를 막고 Autograde 교수자 승인 경로를 사용하는 편집기 정책을 포함합니다. 빌드 시 정책 소스를 검증하고 다시 컴파일합니다. 배포 전 교수자 승인 확장 설치와 우회 설치 차단을 실제 대상 Linux에서 확인합니다.

## 빌드와 수용 확인

같은 아키텍처의 Linux에서 고정된 upstream, 의존성, Autograde 오버레이와 편집기·내장 확장을 빌드한 뒤 실행합니다.

```sh
node ide/code-oss/package-linux.mjs \
  --source /absolute/path/to/prepared-code-oss \
  --node /absolute/path/to/linux-node/bin/node \
  --output /absolute/path/to/new-autograde-linux
```

출력은 앱 폴더, `.tar.gz`, `.tar.gz.sha256`입니다. 번들 Node는 `ide/code-oss/upstream.json`의 버전과 일치해야 합니다. macOS/Windows 호스트, 다른 아키텍처의 Node·Electron·네이티브 모듈, 미컴파일 정책/확장, 기존 출력 경로는 거절합니다.

배포 대상에서 `--check` 성공, 메뉴 실행, 과제 열기·빌드·제출, 승인 확장 설치, 일반 VSIX/CLI 설치 차단, 종료 후 세션 삭제, 다음 학생의 빈 상태, 내보낸 파일 보존을 확인합니다. `--check`는 실제 전체 GUI 수용 검증을 대체하지 않습니다.

작업 저장은 30초 주기로 시도합니다. 자리를 떠나기 전 IDE에서 최근 서버 저장 상태와 공식 제출 결과를 확인합니다.
