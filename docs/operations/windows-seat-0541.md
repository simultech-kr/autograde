# Windows 실습실에서 WSL2 수업 준비하기

[화면으로 보는 설치 순서](../guide/windows-seat-0541.html) · [검증 기록과 한계](../testing/windows-seat-0541.md) · [이전 0.5.40](windows-seat-0540.md)

**내장 확장 0.5.41 · 점검 도구 R10.49.104 · 기관 내부 평가용**

Windows x64에서 Linux 과제를 진행할 때 쓰는 미서명 평가판입니다. Windows 네이티브 IDE는 따로 제작해야 합니다. [Ubuntu Desktop 전용 설치본](ubuntu-seat-0541.md)을 WSL2에 설치하면 실행 환경 점검을 통과할 수 없습니다.

## 설치 전에 확인할 것

1. 기관 담당자가 승인한 시험용 좌석과 모의 학생 계정 두 개를 준비합니다. 기본 시험판이 사용할 학생 포털 `https://ai.cbchoi.info:20010`과 채점 API `https://ai.cbchoi.info:20000`을 대조합니다. 주소가 다르면 아래 [기관별 빌드 설정](#기관별-빌드-설정)을 따르세요. 이 절차는 학교 DNS·방화벽·서버 설정을 바꾸지 않습니다.
2. `Autograde-Windows-Lab-0.5.41-7eb5a8e7.zip` 하나를 받습니다. Windows PowerShell에서 지문이 별도로 받은 값과 일치할 때만 새 폴더에 압축을 풉니다. 이번 평가판은 아래 값입니다. 파일을 받은 경로가 신뢰할 만한지도 확인하세요.
3. 폴더에서 `START.html`을 열고 **WSL2 설치**를 선택합니다. 학생에게 서버 ZIP, 점검 기록, 정답, 실습실 운영 계정을 전달하지 마세요.

```powershell
$archive = '.\Autograde-Windows-Lab-0.5.41-7eb5a8e7.zip'
$expected = '6052783eb1dc375352689d6a39c48266ab5f7a64a53fe2f7e77ab2c49b260cbd'
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expected) { throw 'Check the ZIP' }
wsl.exe --list --verbose
```

## 첫 좌석에서 확인할 것

| 위치 | 확인 방법 | 통과 기준 |
| --- | --- | --- |
| Windows | [WSL2와 WSLg 준비](autograde-windows-wsl-app.md) | 시험할 Ubuntu 24.04의 버전이 2이고 기본 사용자가 일반 계정입니다. |
| Ubuntu | `id -un`, `echo "$HOME"`, `uname -m`을 확인하고 안내대로 Linux 홈에서 압축을 풉니다. | x86_64이며 설치 경로는 `/mnt/c` 밖의 새 폴더입니다. |
| 설치 폴더 | `bin/autograde-ide --check`와 `./runtime/bin/node autograde/check-python.mjs`를 실행합니다. | `ready`, `0.5.41`과 내장 Python `ok`가 표시됩니다. |
| Windows | `Autograde-WSL2-Launcher-0.5.41.zip`을 풀고 Windows PowerShell 5.1에서 바로가기를 설치합니다. | 설치한 배포판·사용자·홈 경로와 일치하며 바탕 화면에서 IDE가 열립니다. |
| Ubuntu 설치 폴더 | `bash ./windows-check/Start-WSL.sh`에서 회차를 비워 설치만 점검합니다. | 좌석·Python·포털·채점 API가 모두 통과합니다. |
| 담당자 PC | `RESULTS.html`에서 새 회차를 만들고 [두 학생의 교대와 복원](../testing/windows-turnover-94.md#한-좌석에서-수행할-순서)을 진행합니다. | 같은 회차·버전·기관의 점검표가 좌석 수만큼 있고 보류가 없습니다. |

바로가기 설치 예시입니다. 설치기 ZIP의 `wsl` 폴더가 보이는 위치에서 실행합니다. 배포판, 계정, 경로는 앞서 확인한 값을 사용하세요.

```powershell
.\wsl\Install-Shortcut.ps1 -Distribution Ubuntu-24.04 -User student -LinuxInstallRoot /home/student/autograde-wsl-0.5.41
```

학생은 아이콘으로 실행합니다. 별도 Node.js·Python 설치가 필요 없습니다. [수업에서 창 공유를 사용하지 않는 경우](classroom-polling.md)에도 교수자 요청과 저장·제출을 확인합니다. 강제 종료는 승인받은 모의 학생의 IDE에서만 시험하세요. 이전 학생 자료가 보이거나 마지막 서버 저장본을 복원할 수 없으면 좌석 배정을 중단하세요.

- 주소 확인에서 실패하면 WSL2 안의 이름 해석과 인증서 저장소를 점검하세요. 인증서 검사를 끄지 마세요.
- 기관이나 버전이 맞지 않으면 Linux 설치본과 바로가기 설치기를 같은 묶음으로 교체합니다. 이전 회차의 점검표는 이전 `RESULTS.html`로 확인합니다.
- Windows 네이티브 좌석은 별도 빌드를 설치한 뒤 `Autograde-Windows-Check-0.5.41.zip`의 `windows-check\Start-Windows.cmd`로 별도 회차를 시작합니다.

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

서로 다른 HTTPS 주소를 사용합니다. 같은 호스트에서 포트를 분리하거나 `https://class.example.edu`와 `https://api.example.edu`처럼 443에서 호스트를 분리할 수 있습니다. IP, 사용자 정보, 경로, 쿼리와 프래그먼트는 허용하지 않습니다. `https://class.example.edu:443/`은 `https://class.example.edu`와 같은 주소로 처리합니다. Mac·Ubuntu 관리자가 별도로 설치한 기기 설정은 [Mac](mac-seat-0540.md)과 [Ubuntu](ubuntu-seat-0541.md)의 주소 선택 절차도 함께 확인하세요.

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
