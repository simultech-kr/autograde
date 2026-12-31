# Windows 네이티브 Autograde IDE 후보

이 패키지의 기본 IDE는 WSL 없이 Windows x64에서 실행한다. 전체 폴더를 로컬 디스크에 풀고
`Autograde IDE.exe`를 실행한다. 기관 담당자는 이 EXE의 바탕 화면 바로가기를 만든다.
학생은 Node 설치나 시작 명령 입력 없이 아이콘으로 연다. 파일 일부만 옮기지 않는다.

## Python 수업 전 좌석 점검

설치 폴더에서 `windows-check\Start-Windows.cmd`를 두 번 클릭하세요. 학교가 승인한 포털과
API의 HTTPS 주소인지 확인하고 Y를 누릅니다. 회차 입력에서 Enter를 누르면 좌석 권한·Python·포털·API를 검사합니다.
점검할 때 학생 암호나 과제 수령 코드를 요구하지 않습니다.

좌석 교대까지 확인할 때는 전산 담당자 PC에서 `windows-check\RESULTS.html`을 열어 회차를 만듭니다.
각 PC의 점검 창에서 회차와 좌석 번호를 입력하고 두 모의 계정으로 안내를 따르세요.
이전 작업이나 로그인이 남아 있으면 인계를 멈추세요. 담당자는 같은 회차의 JSON을 모아 결과를 확인합니다.
`windows-check\README.md`에 수동 실행과 문제 해결 방법이 있습니다.

교수자나 실습실 담당자가 배포 ZIP의 SHA-256을 승인한 값과 대조한다. 압축을 푼 폴더에서
학생과 같은 권한으로 PowerShell을 열고 아래 명령을 한 번 실행한다. 학생 PC에 Python,
Node.js, Visual Studio, WSL을 별도로 설치할 필요가 없다.

```powershell
& '.\runtime\node.exe' '.\autograde\check-python.mjs'
if ($LASTEXITCODE -ne 0) { throw 'Python 좌석 점검에 실패했습니다.' }
```

`"ok":true`, `"package":"windows-native"`, `"python":"3.12.x"`에 해당하는 실제 버전과
확장 버전을 확인한다. 이 명령은 서버에 접속하거나 학생 폴더를 열지 않는다. 내장 파일의
체크섬을 대조하고 편집기 실행 파일로 별도 모듈, 표준입력, 한국어 출력과 다음 실행에서의
임시 파일 초기화를 확인한다. 확장 0.5.34부터는 `"practiceExamples":true`도 확인한다.
입력 31, 예상 출력 500인 공개 예제로 첫 답안의 출력 0은 불일치, 수정 답안의 출력 500은
일치로 판정해야 통과한다. 실패 시 `stage`와 `message`에 따라 점검한다.

- `package`, `assets` 또는 검사 파일 누락 시 압축 해제 위치와 버전을 확인하고 전체 승인본을 새 폴더에 푼다.
- `electron`이면 실행 권한과 지원 OS를 확인한다. `practice` 또는 `reset`이면 과도한 부하를 해소한 뒤 재점검한다. 반복해서 실패하는 좌석은 사용을 보류한다.
- `examples`이면 공개 예제를 읽고 출력을 비교하는 과정에서 실패했다. 확장 버전과 배포본 SHA-256을 확인한 뒤 전체 패키지로 다시 점검한다.

수업 시작 전 합성 계정으로 과제 수령과 제출을 추가 확인한다. 학생은 학습 홈의
**이 컴퓨터에서 연습 실행**을 열고, 교수자가 제공한 공개 예제를 선택하거나 입력을 직접 넣는다.
**이 컴퓨터에서 실행**을 누르면 연습 결과가 표시된다. 연습은 점수에 반영되지 않는다. 파일을 저장하고
**공식 제출 · 서버 채점**에서 접수증과 점수를 확인한다. 웹에서 만든 한 파일 과제는
최상위 `main.py`만 채점한다. 로컬 연습에서는 외부 패키지 설치와 네트워크를 사용할 수 없다.

## 함께 제공하는 WSL 실행기

일반 빌드와 빠른 빌드 모두 `wsl` 폴더에 WSL용 실행기와 설치 파일을 함께 제공한다.
Windows 실습은 패키지 최상위 `Autograde IDE.exe`, Linux 실습은 담당자가 설정한
**Autograde IDE (WSL2)** 바로가기를 사용한다. `windows-package.json`의 `requires.wsl: false`는
기본 Windows IDE의 실행 조건이며, 별도 `wsl` 항목이 Linux 실습 실행 경로를 설명한다.

WSL 실행기만으로 Linux 실습 환경이 완성되지는 않는다. 담당자는 WSL2·WSLg와 일반 사용자
계정을 먼저 준비하고, **같은 확장 버전으로 Linux에서 빌드한 WSL용 `.tar.gz` 실행 패키지**를
해당 사용자의 Linux 파일 시스템에 별도로 설치한다. Windows의 `node.exe`와 Electron을 Linux에서
재사용하지 않는다. 이 패키지는 WSL이나 Linux 배포판을 자동 설치하지 않는다.

WSL 실행 패키지 설치를 마친 뒤 Windows PowerShell에서, 압축 해제한 Windows 패키지의
최상위 폴더를 기준으로 다음 명령을 실행한다. 배포판·Linux 사용자·설치 경로는 실제 값으로 바꾼다.

```powershell
.\wsl\Install-Shortcut.ps1 `
  -Distribution Ubuntu-24.04 `
  -User student `
  -LinuxInstallRoot /opt/autograde-ide
```

설치기는 포함된 소스로 Windows 실행기를 빌드하고 자체 검사를 실행한다. 선택한 WSL 사용자와
런타임·GUI·sandbox 확인이 통과해야 바로가기를 만든다. 학생은 이후 바로가기만 클릭한다.
설치 시 버전은 패키지의 `wsl/launcher-version.json`을 사용한다. 근처에 다른 버전의 Git
작업 폴더가 있어도 그 버전으로 바꾸지 않는다. 이 파일이 손상되면 설치를 중단하므로 같은
버전의 패키지 전체를 다시 준비한다.
`wsl/launcher.example.json`은 설정 예시이며 실제 `launcher.json`을 대신하지 않는다.
WSL 실습의 코드·자료·인증 정리는 별도 Linux 실행 패키지가 담당하므로, Windows 실행기만
갱신해도 Linux 쪽 확장이 갱신된 것으로 간주하지 않는다. WSL 패키지도 같은 버전으로 갱신한다.

## Windows 기본 IDE 준비

담당자가 미리 준비할 항목:

- 지원 중인 Windows 10/11 x64, .NET Framework 4.8, 로컬 NTFS 사용자 프로필과 쓰기 권한.
  번들 Node.js 26.13.0의 공식 x64 하한은 Windows 10/Server 2016이며 실제 기관용
  Windows 데스크톱에서 별도 인수가 필요하다.
  [Node 플랫폼 요구사항](https://github.com/nodejs/node/blob/v26.13.0/BUILDING.md#platform-list)
- 학생이 IDE에서 로그인하고 과제를 편집·제출하는 데 로컬 컴파일러와 Python 설치는 필요하지 않다.
  교수자가 서버에서 원격 실습을 활성화한 과제는 **원격 C/C++/Python 실습 · 실행**에서 실행한다.
- 학생 PC에서 C/C++를 직접 빌드하는 수업은 Visual Studio 2022 이상 또는 Build Tools의
  **C++ 데스크톱 개발**, MSVC x64 도구와 Windows 10/11 SDK를 설치한다.
- Git 기반 수업에는 Git for Windows를 기본 Program Files 위치에 설치한다.
- 디버거·C/C++ 언어 기능은 교수자가 허용한 확장을 수업 정책으로 배포한다. 이 후보에
  상용 C/C++ 확장 또는 디버거 UI가 기본 포함되었다고 간주하지 않는다.

IDE 자체를 소스에서 빌드하는 담당자 PC에는 사용하는 MSVC 버전과 일치하는 **x64/x86
Spectre 완화 라이브러리**도 설치한다. `@vscode/native-watchdog` 빌드의 `MSB8040` 오류는
Visual Studio Installer에서 해당 Build Tools 설치본의 **수정 → 개별 구성 요소 → Spectre**로
추가한다. VS2022 최신 도구의 항목은 **MSVC v143 - VS 2022 C++ x64/x86 Spectre-mitigated
libs (Latest)**다. 도구 버전을 지정했다면 동일 버전의 항목을 선택한다.
[전체 빌드 안내와 사전 점검](../../../docs/operations/institution-ide-builds.md#windows-빌드-pc의-c-구성-요소)을
따른다. 완성된 IDE를 실행하거나 일반 학생 과제를 컴파일하는 PC가 이 선택 라이브러리를
항상 요구하는 것은 아니다. 해당 과제의 컴파일 옵션에 따라 결정된다.

실행기는 설치된 `vswhere`와 Microsoft `vcvarsall.bat`로 x64 개발 환경을 찾는다. MSVC와
Windows SDK를 준비한 좌석에서는 터미널과 C17·C++17 현재 파일 빌드 작업에 해당 환경을 사용한다.
Visual Studio가 없거나 설치에 필요한 도구·헤더·라이브러리가 빠진 좌석에서도 IDE가 열린다.
이 경우 원격 실습을 사용할 수 있으며 IDE의 로컬 MSVC 빌드 작업은 표시하지 않는다.
MSVC·SDK는 학생 C/C++ 개발 도구다. 번들 Node를 26으로 바꾸어도 Electron 내장 Node와
확장 호스트의 네이티브 ABI를 바꾸는 것은 아니다.
빌드 결과는 과제 제출 폴더 밖의 세션 임시 빌드 폴더에 저장한다.

기본 작업 폴더는 `%LOCALAPPDATA%\AutogradeNative\sessions\current\workspace`로 고정한다.
인증 후 서버가 확인한 학번으로 `current\workspace\<학번>`에 과제 폴더를 만들고
강의자료는 `current\materials\<학번>`에 둔다. 같은 세션에서 학생을 바꾸지 않으며 다음 학생은
IDE를 완전히 종료한 뒤 새로 인증한다. 현재 Windows 사용자 SID의 전용 ACL을 적용하고
하위 폴더가 상속한다. 학번별 폴더가 같은 Windows 계정의 프로그램을 격리하지는 않는다.
전용 Node·Electron은 suspended 상태에서 Windows job에
배정한 뒤 실행한다. 실행기 종료 시 job의 프로세스를 종료하고 모두 멈춘 것을 확인한 뒤
학번별 코드·자료와 로그인·브라우저 저장소·IDE 상태 및 임시 빌드 파일을 정리한다.
기본값은 `on_exit`이며, 서버가 명시적으로 `next_start`를 반환한 경우 코드·자료와 소유 기록만
남긴다. 작업 폴더와 자료 폴더가 모두 비어 있으면 빈 세션은 종료할 때 정리한다. 파일이나 빈 학번 폴더라도
있으면 다음 시작 시점까지 유지한다. 이 경우에도 `r`, `home`, `appdata`, `localappdata`, `tmp`, `build`는 정상 종료 때
삭제한다. 작업 코드 안에 학생이 직접 만든 빌드 결과도 해당 코드 폴더와 함께 정리한다.
PID뿐 아니라 시작 시각, 소유 marker와 경로를 검증해 이전 중단 세션을 정리한다.
다음 실행은 이전 작업 폴더의 코드·자료·남은 상태를 삭제한 뒤
같은 위치에 빈 작업 공간을 만든다. 예전 `sessions\e-…` 형식도 소유권이 확인되면 정리한다.
마지막 내부 marker를 지운 직후 중단된 경우에도 부모 marker의 NTFS 폴더 식별자를 확인해
남은 빈 폴더 정리를 마친다. 이전 실행기가 살아 있거나 링크·권한 변경·잠긴 파일·불명확한
소유권이 있으면 파일을 임의로 지우지 않고 새 실행을 막는다.

로그인한 학생의 작업 코드는 확장이 주기적으로 서버에 저장하며 공식 제출과 구분한다.
IDE의 마지막 저장 성공·실패 표시를 확인한다. 실행기 창의 종료 버튼·닫기 버튼은 삭제 시점과
서버에는 마지막 저장 성공본만 남는다는 확인을 표시한다. 실행기에서 프로세스를 종료하거나
IDE 창의 X·OS 종료·강제 종료를 사용하는 것은 확장의 명시적 종료 명령에서 하는 마지막 저장과
동일하지 않다. 저장 성공을 보장하지 않으며 IDE 창의 X 확인 여부는 해당 IDE/확장 동작에 따른다.
종료나 다음 실행의 정리는 서버 저장 성공을
기다려 자료를 보존하는 기능이 아니다. 연결이 끊긴 상태의 변경이나 저장 전 강제 종료로 남은
자료는 다음 실행 시 삭제되어 복원할 수 없다. 시작할 때 이전 학생의 자격 증명으로 업로드하지 않는다.
필요한 코드는 먼저 제출하거나 개인 폴더/USB로 내보낸다. `exports` 형제 폴더와 외부 내보내기는
세션 정리 대상이 아니다. 같은 Windows 계정으로 실행되는 모든 프로그램을 격리하는 보안 경계나
시험 감독 제품은 아니다.

## 공용 좌석의 터미널과 개발 도구 확인

Windows 네이티브 실행기는 MSVC 초기화 결과에서 컴파일러·SDK와 관련된 경로와 버전만
가져온다. 설치 담당자가 설정한 임의의 환경 변수나 도구 시작 스크립트 설정은 학생 IDE에
그대로 전달되지 않는다. C/C++ 수업에서는 실제로 과제 예제를 빌드해 필요한 경로가
포함됐는지 확인한다. 로컬 MSVC가 없는 좌석에서도 같은 임시 기록 경로를 사용한다.

1. 시험 계정 A로 실행하고 IDE의 기본 터미널에서 `echo %HISTFILE%`과
   `echo %PYTHON_HISTORY%`를 확인한다. 두 경로가 해당 세션의 `current\tmp` 아래여야 한다.
   전체 환경 변수나 인증 토큰을 출력하거나 수집하지 않는다.
2. 시험용 코드와 자료를 만든 뒤 IDE와 실행기를 정상 종료한다. Windows 파일 탐색기에서
   `%LOCALAPPDATA%\AutogradeNative\sessions\current\tmp`가 남지 않았는지 확인한다.
   서버가 `next_start`로 설정돼 코드와 자료가 남는 경우에도 이 임시 폴더는 사라져야 한다.
3. 같은 좌석에서 시험 계정 B로 다시 시작한다. A의 파일과 기록이 보이지 않고 서버 주소와
   좌석 설정이 유지되는지 확인한다. 이전 학생의 정보가 보이면 담당자 확인 전까지 좌석을 비운다.

이 경로는 `HISTFILE`, `PYTHON_HISTORY`, `PYTHONHISTFILE`, `LESSHISTFILE`을 따르는
도구에 적용된다. 기본 명령 프롬프트에서 이력 파일이 생성되지 않아도 정상이다.
PowerShell의 PSReadLine처럼 별도 저장 위치를 사용하는 도구, Windows 자격 증명 관리자,
외부 프로그램의 설정은 기관이 사용하는 사용자 프로필 초기화 절차에서 별도로 확인한다.

## 담당자 정리 정책

실행기는 시작할 때 한 번 `%USERPROFILE%\Autograde Operator\device.json`을 읽는다.
좌석 보고기와 같은 `apiUrl`, `seatId`, `reportToken` 세 항목만 사용하며 API 주소는 경로·계정·쿼리가
없는 HTTPS origin이어야 한다. `GET /v1/operations/seats/{seatId}/policy`에 기기 토큰을 Bearer로
전달한다. TLS 1.2와 기본 인증서 검증을 사용하고 리디렉션은 따르지 않는다. 요청은 3초, 설정과
응답은 각각 4 KiB로 제한한다. 토큰은 IDE 세션 marker·환경 변수·진단 로그에 넣지 않는다.

서버에서 확인한 `on_exit`는 정상 종료 시 코드·자료도 즉시 삭제한다. `next_start`는 다음 실행
전에 삭제한다. 선택된 값은 부모·자식 소유 marker에 같은 값으로 기록하고 해당 실행이 끝날 때까지
변경하지 않는다. 서버 변경은 다음 실행부터 반영한다. 설정 없음·권한/형식 오류·인증 실패·통신 실패·
잘못된 응답은 모두 `on_exit` 기본값으로 돌아가며 실행기 시작 화면에 **서버 정책 미확인과
기본값 적용 경고**를 표시한다. 이전 정책은 캐시하지 않는다. 서버의 기존 `next_start` 좌석은
그 설정을 유지하므로 종료 시 삭제하려면 운영 화면에서 **IDE 종료**로 변경한다.
학번 폴더 생성에는 새 확장이 필요하므로 실행기뿐 아니라 확장을 포함한 전체 IDE 패키지를 갱신한다.

기기 설정은 학생이 사용하는 Windows 계정의 현재 사용자 전용 폴더·파일로 준비한다. 다른 사용자에게
허용된 ACL, 링크 경로와 여러 하드 링크를 가진 파일은 거부한다. 담당자가 발급받은 `device.json`을
해당 계정으로 아래처럼 설치한다. 토큰 내용을 콘솔에 출력하거나 배포 ZIP에 포함하지 않는다.

```powershell
$ErrorActionPreference = 'Stop'
$deviceSource = (Resolve-Path -LiteralPath (Read-Host '발급받은 device.json의 안전한 원본 경로')).Path
$operatorDirectory = Join-Path $env:USERPROFILE 'Autograde Operator'
$deviceFile = Join-Path $operatorDirectory 'device.json'
if (Test-Path -LiteralPath $operatorDirectory) { throw '기존 설정은 담당자가 소유권·링크·토큰 교체 여부를 먼저 확인하세요.' }
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
$directoryAcl = New-Object Security.AccessControl.DirectorySecurity
$directoryAcl.SetOwner($sid)
$directoryAcl.SetAccessRuleProtection($true, $false)
$directoryRule = New-Object Security.AccessControl.FileSystemAccessRule($sid, 'FullControl', 'ContainerInherit, ObjectInherit', 'None', 'Allow')
$directoryAcl.AddAccessRule($directoryRule)
[IO.Directory]::CreateDirectory($operatorDirectory, $directoryAcl) | Out-Null
Copy-Item -LiteralPath $deviceSource -Destination $deviceFile
$fileAcl = New-Object Security.AccessControl.FileSecurity
$fileAcl.SetOwner($sid)
$fileAcl.SetAccessRuleProtection($true, $false)
$fileAcl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($sid, 'FullControl', 'Allow')))
Set-Acl -LiteralPath $deviceFile -AclObject $fileAcl
```

정책을 바꾼 뒤에는 학생 코드가 없는 시험 좌석에서 실행기 화면의 **서버 담당자 정책 확인** 문구와
종료/다음 실행 동작을 확인한다. 기본값 경고가 나오면 정책 적용에 성공한 것으로 간주하지 않는다.

현재 산출물은 **서명되지 않은 release candidate**다. Windows에서 실행한 빌드 검사는 별도
report에 기록한다. 다른 OS에서 C# 컴파일 또는 PE 형식 검사만 한 결과를 Windows 실행 성공으로
표기하지 않는다. 기관 PC에서 개발 도구가 없는 좌석의 아이콘 실행·원격 실습, 로컬 빌드 수업용
좌석의 MSVC C/C++ 컴파일, 인증·과제·제출·내보내기,
종료/강제 종료/재부팅 후 정리, 다른 사용자 접근, 교수자 확장 설치 정책 및 서명 배포를 승인해야 한다.

## 시작·정리 오류 확인

오류 창에 실패 단계와 진단 코드, 예외 유형, HResult 및 확인 가능한 Windows 오류 번호를
표시한다. 진단 로그 위치는 `%LOCALAPPDATA%\AutogradeNativeDiagnostics`이며 창에도 나온다.
로그에는 학생 코드·학번·인증 값·전체 경로·스택을 남기지 않는다. 종료·복구 보호는 그대로 유지한다.
`Autograde Native Checks.exe`는 로컬 개발 도구를 찾은 좌석에서 실제 컴파일을 검사하고,
도구가 없는 좌석에서는 해당 항목에 `SKIP`을 표시한다. 로컬 빌드 수업용 좌석은 PowerShell에서
`& '.\Autograde Native Checks.exe' --require-msvc`로 도구 누락도 실패로 검사한다.
패키지를 만드는 PC의 `Build-NativeLauncher.ps1 -RunChecks`도 같은 필수 검사를 실행한다.
실제 설치 경로와 기존 작업 공간은 별도로 확인한다. 실행기만 갱신하는 절차는 저장소의
`docs/operations/windows-native-startup-diagnostics.md`를 따른다.
