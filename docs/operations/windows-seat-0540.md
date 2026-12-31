# Windows 실습실 설치와 기관 서버 지정

이 문서는 보관 중인 0.5.40용입니다. 새 좌석은 [0.5.41 설치와 기관 설정](windows-seat-0541.md)을 따르세요.

[설치 순서](../guide/windows-seat-0540.html) · [모의 학생 교대](../testing/windows-turnover-94.md) · [검증 기록](../testing/windows-seat-0540.md)

**내장 확장 0.5.40 · 점검 도구 R10.49.101 · 기관 내부 시험용**

학생은 설치를 마친 PC에서 바탕 화면의 아이콘으로 시작합니다. 이 문서의 설치와 빌드 명령은 담당자용입니다.

## 환경별로 준비할 파일

| 수업 환경 | 설치할 파일 | 점검 시작 |
| --- | --- | --- |
| Windows x64에서 직접 실행 | 별도로 Windows에서 제작한 네이티브 IDE 전체 폴더 | 설치본의 `windows-check/Start-Windows.cmd` |
| Windows x64에서 Linux 실습 | WSL2·WSLg와 Ubuntu 24.04에 설치하는 Linux 편집기, 같은 버전의 Windows 바로가기 설치기 | WSL 설치 폴더에서 `bash ./windows-check/Start-WSL.sh` |
| Ubuntu Desktop | [Ubuntu 설치본](ubuntu-seat-0540.md) | Ubuntu 전용 설치 점검 |

`Autograde-Windows-Lab-0.5.40-6f05e833.zip`에는 WSL2용 편집기와 Windows 바로가기 설치기, 독립 점검 도구, 안내와 결과 화면을 담았습니다. **Windows 네이티브 IDE는 별도 빌드가 필요합니다.** 현재 전달본의 SHA-256은 `d103c9251d7211d3ddab2fe598f668bf1637d48468a6ae69c47f13c34efc98ca`입니다. 별도로 전달받은 지문을 대조한 뒤 새 폴더에 풀고 `START.html`을 여세요. 내부 `SHA256SUMS`는 개별 파일 손상 확인용입니다.

기본 시험판은 학생 포털 `https://ai.cbchoi.info:20010`과 채점 API `https://ai.cbchoi.info:20000`을 사용합니다. 이 주소를 기관에서 승인한 경우에만 연결하세요. 기관 서버가 따로 있다면 아래 설정으로 만든 전용 설치본을 사용하세요. 실습실의 DNS, 인증서, 방화벽은 설치기가 변경하지 않습니다.

## 한 좌석에서 확인하기

1. Windows의 `wsl.exe --list --verbose`로 배포판 이름과 버전 2를 확인합니다. 배포판 일반 계정에서 `id -un`, `echo "$HOME"`, `uname -m`으로 사용자·경로와 x86_64를 확인합니다. WSLg, 편집기 라이브러리 및 Linux 인증서 저장소는 [WSL2 설치 요건](autograde-windows-wsl-app.md)을 따릅니다. 학생 PC에 Docker와 별도 Python·Node.js 설치는 필요하지 않습니다.
2. Linux 홈에 `Autograde-WSL2-0.5.40-x64.tar.gz`를 복사합니다. `/mnt/c`에서 실행하지 않습니다. 새 폴더에 풀고 `bin/autograde-ide --check`가 `ready`와 `0.5.40`을 반환해야 합니다. 이어 `./runtime/bin/node autograde/check-python.mjs`로 내장 Python의 입력·모듈·예제·초기화를 점검합니다.
3. Windows에서 `Autograde-WSL2-Launcher-0.5.40.zip`을 새 폴더에 풀고 `wsl` 폴더가 보이는 위치에서 다음 명령을 **Windows PowerShell 5.1**(`powershell.exe`)에서 실행합니다. 아래 이름·경로는 예시입니다. 설치기는 Windows에 있는 .NET Framework 컴파일러로 바로가기용 실행기를 만듭니다. 실행 정책이나 보안 도구가 막으면 기관의 배포 담당자에게 확인하세요.

```powershell
.\wsl\Install-Shortcut.ps1 -Distribution Ubuntu-24.04 -User student -LinuxInstallRoot /home/student/autograde-wsl-0.5.40
```

4. WSL2용 점검 도구에서 표시한 기관 주소를 대조한 후 진행합니다. 회차 입력에서 Enter를 누르면 설치 점검만 합니다. 좌석, 내장 Python, 학생 포털, 채점 API의 네 항목을 확인합니다. 연결이 실패하면 배포판 안에서 DNS와 HTTPS 신뢰 저장소를 확인하세요.
5. 담당자 PC의 `RESULTS.html`에서 새 회차를 만들고 [A와 B의 교대 절차](../testing/windows-turnover-94.md#한-좌석에서-수행할-순서)를 완료합니다. Windows 네이티브와 WSL2는 각각 별도 회차로 확인합니다. 구버전 점검표나 제출자 정보가 섞인 파일을 사용하지 않습니다. 개인정보가 보이거나 정리가 완료되지 않으면 해당 좌석 배정을 중지하세요.

## 기관별 빌드 설정

빌드 담당자는 다음 JSON 하나를 소스 폴더 밖에 UTF-8로 저장해 OS별 빌드 장비에서 사용합니다. 실제 기관 ID, 학생 포털과 채점 API의 주소로 바꿉니다. 학번·비밀번호·보고용 토큰은 넣지 않습니다. 설치본에 공개되는 네 필드만 허용합니다.

```json
{
  "schema": "autograde.ide-institution.v1",
  "institutionId": "lab-demo",
  "portalUrl": "https://class.example.edu:20010",
  "apiUrl": "https://api.example.edu:20000"
}
```

서로 다른 HTTPS 주소를 사용합니다. 같은 호스트에서 포트를 분리하거나 `https://class.example.edu`와 `https://api.example.edu`처럼 443에서 호스트를 분리할 수 있습니다. IP, 사용자 정보, 경로, 쿼리와 프래그먼트는 허용하지 않습니다. `https://class.example.edu:443/`은 `https://class.example.edu`와 같은 주소로 처리합니다. Mac·Ubuntu 관리자가 별도로 설치한 기기 설정은 [Mac](mac-seat-0540.md)과 [Ubuntu](ubuntu-seat-0540.md)의 주소 선택 절차도 함께 확인하세요.

[빌드 환경과 도구](institution-ide-builds.md)를 준비하고 `autograde` 저장소 루트에서 실행하세요. 새 소스·출력 경로를 사용합니다. 아래 예시는 로컬 시험 전용이며 원격 업로드를 하지 않습니다.

```powershell
$profileFile = 'D:\institution\school.json'
node scripts/ide/build-runtime.mjs --target windows-x64 --source .cache/oss-win-lab --output dist/win-lab --local --institution-profile $profileFile
```

Windows에서 같은 장비의 전체 빌드가 검증된 뒤에는 다음 명령으로 편집기 부분을 재사용할 수 있습니다. 기존 기본판을 재사용할 때도 기관 파일은 매번 명시하세요.

```powershell
.\scripts\ide\build-windows-quick.ps1 -InstitutionProfile 'D:\institution\school.json' -Archive
```

Linux x64에서 같은 파일을 지정하면 Ubuntu 설치본과 WSL2용 Linux 설치본을 함께 만듭니다.

```sh
node scripts/ide/build-runtime.mjs --target linux-x64 --source .cache/oss-linux-lab --output dist/linux-lab --local --institution-profile /opt/institution/school.json
```

- 전체 빌드를 이어서 할 때는 같은 명령에 `--resume`을 추가합니다. 기관용 빌드를 재개하면서 파일을 빠뜨리면 중단됩니다. 다른 기관 파일을 명시하면 변경한 기관 설정으로 패키지를 다시 만듭니다. 기준 소스와 빌드 환경이 같으면 편집기 컴파일 기록을 재사용합니다.
- Windows IDE의 `windows-package.json`, 바로가기 설치기의 `wsl/launcher-version.json`, Linux 설치본의 `wsl-package.json`에 있는 `institutionProfileSha256`과 `extensionVersion`이 동일해야 합니다. 기관 지문은 정규화한 설정 값의 지문입니다. JSON 파일 자체의 체크섬과 다를 수 있습니다.
- WSL2에서 기관이나 버전 불일치가 나오면 양쪽 패키지를 함께 다시 준비하고 바로가기도 새로 설치하세요. 설치 파일 내부의 값을 수동으로 고치거나 학생에게 다른 서버에서 코드를 발급받도록 안내하지 마세요.
- 기관용 출시 후보는 세 OS에서 같은 커밋과 동일한 프로필로 `--local` 없이 전체 빌드합니다. Mac 대상은 `macos-arm64`입니다. `node scripts/ide/finalize-artifacts.mjs INPUT_DIRECTORY NEW_OUTPUT_DIRECTORY --institution-profile /opt/institution/school.json`으로 한 번 더 대조합니다. 서명과 실제 기관 장비의 인수 승인은 별도로 진행합니다.
