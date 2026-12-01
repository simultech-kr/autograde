# Windows 실습실 인수 시험

Windows x64 네이티브 앱과 WSL2/WSLg 앱은 **각각** 시험한다. Windows에서 만든 네이티브 배포본과 별도로 Linux에서 만든 WSLg 배포본을 사용한다. 아래 절차의 Windows·WSLg 실물 실행은 아직 미확인이다. 합성 API에서 Windows·WSLg·Mac 좌석 OS와 미인증 요청의 403 응답, 종료 후 자격 파일 삭제를 검사했다. 같은 시험 도구로 최종 Mac 0.5.24 후보와 실제 교수자 브라우저를 연결했을 때, 학생의 미리보기 중 교수자 영상은 비어 있었다. 승인 후 단일 영상 트랙에서 3프레임을 디코딩했고 편집 후 2,560개 표본 중 171개가 달라졌다. 양쪽 모두 TURN 릴레이를 사용했고, 학생의 중지를 서버가 접수한 뒤 교수자 영상이 사라졌다.

## 배포본과 시험 환경

- 압축을 풀기 전에 인수할 배포본의 SHA-256을 배포 기록과 대조한다. 네이티브 폴더에는 `windows-package.json`과 `runtime/node.exe`가, WSL 배포판의 Linux 파일시스템에 설치한 폴더에는 `wsl-package.json`과 `runtime/bin/node`가 있어야 한다. 학생 앱과 동일한 커밋의 저장소를 시험에 사용한다. [기관용 IDE 빌드](../operations/institution-ide-builds.md) · [WSL 설치](../operations/autograde-windows-wsl-app.md)
- 화면 공유 시험에는 합성 계정, 학생·교수자 양쪽에서 접근 가능한 **실제 사설 IP의 교내 TURN**, 시험 수업 `come3105`가 필요하다. 시험 전용 정책과 별도의 TURN·프록시 비밀 파일을 만든다. 정책의 `lan_cidrs`가 TURN 주소를 포함해야 한다. [TURN 및 정책 설정](../operations/classroom-screen-sharing.md)
- 아래 예시는 시험 담당자의 Windows PC에서 WSL2가 Python 시험 API와 웹을 구동한다. 네이티브 학생 앱은 Windows 프로세스로 실행된다. WSLg 시험에서는 학생과 교수자 브라우저를 같은 WSL 배포판에서 실행한다. Windows에서 WSL 서비스를 열 때는 Windows → WSL의 localhost 전달을 사용한다. TURN에 필요한 UDP 경로는 별도로 준비한다. [Microsoft WSL 네트워크 안내](https://learn.microsoft.com/en-us/windows/wsl/networking)

WSL 저장소에서 Python 시험 가상환경을 준비한다. 저장소가 지원하는 Node로 웹을 빌드한 후 별도 터미널에서 계속 실행한다.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
npm ci --prefix web
npm run build --prefix web
npm start --prefix web
```

다른 WSL 터미널에서 시험할 플랫폼을 골라 **매번 새** 합성 서버를 시작한다. 터미널에 출력하는 것은 준비 파일의 경로뿐이다. Next는 `127.0.0.1:18082`, Python은 `127.0.0.1`의 임의 포트에서 수신한다. 준비 파일에는 단기 인증 정보가 있으므로 내용은 공유하지 않는다.

```sh
platform=windows  # WSLg를 시험할 때는 wslg
private_dir="$(mktemp -d)"
chmod 700 "$private_dir"
ready="$private_dir/fixture.json"
echo "$ready"
printf '%s\\fixture.json\n' "$(wslpath -w "$private_dir")"
.venv/bin/python scripts/serve_screen_share_fixture.py \
  --policy /path/to/test-policy.json --ready-file "$ready" --client-platform "$platform"
```

## Windows 네이티브 학생과 교수자 Edge 또는 Chrome

시험 계정의 **첫 번째 PowerShell**에서 Windows 저장소 루트를 열고 아래 명령을 실행한다. 패키지의 공유 기능과 UI는 그대로 사용한다. 시험 도구는 임시 편집기 복사본에서 로그인과 신호 전송을 합성 좌석에 연결한다. 학생용 바로가기와 종료 정리는 아래 실좌석 단계에서 따로 확인한다.

```powershell
$pkg = (Resolve-Path -LiteralPath (Read-Host 'windows-package.json이 있는 폴더')).Path
$source = Read-Host 'WSL에서 wslpath -w가 출력한 fixture.json 경로'
$privateDir = Join-Path $env:LOCALAPPDATA ('ag-screen-' + [Guid]::NewGuid().ToString('N').Substring(0,8))
New-Item -ItemType Directory -Path $privateDir -ErrorAction Stop | Out-Null
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
icacls.exe $privateDir /inheritance:r /grant:r "*${sid}:(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) { throw '시험 디렉터리 ACL을 확인하세요.' }
$ready = Join-Path $privateDir 'fixture.json'
[IO.File]::WriteAllBytes($ready, [IO.File]::ReadAllBytes($source))
$api = (Get-Content -LiteralPath $ready -Raw | ConvertFrom-Json).base_url
if ($api -notmatch '^http://127\.0\.0\.1:[0-9]+$') { throw '시험 API 주소를 확인하세요.' }
$status = curl.exe --noproxy '*' -s -o NUL -w '%{http_code}' "$api/instructor/api/v1/classroom/bootstrap"
if ($status -ne '403') { throw 'WSL 루프백 전달과 포트 충돌을 확인하세요.' }
Write-Host $ready
& "$pkg\runtime\node.exe" scripts/ide/check-package-screen-share.mjs `
  --as-built --sync-viewer --package "$pkg" --fixture-info "$ready"
```

`Windows x64 synthetic IDE ready`가 뜨면 **두 번째 PowerShell**의 같은 Windows 저장소에서 실행한다. 첫 번째 터미널에서 출력한 **Windows 경로**를 사용한다. 두 도구는 이 디렉터리에서 승인·편집 확인 신호를 주고받는다. Edge/Chrome의 실제 실행 파일 경로를 지정한다.

```powershell
$pkg = (Resolve-Path -LiteralPath (Read-Host '같은 Windows 패키지 폴더')).Path
$ready = Read-Host '첫 번째 PowerShell의 fixture.json 경로'
$browser = (Resolve-Path -LiteralPath (Read-Host 'msedge.exe 또는 chrome.exe 경로')).Path
& "$pkg\runtime\node.exe" scripts/check_classroom_screen_viewer.cjs "$ready" `
  http://127.0.0.1:18082 "$pkg\editor\app\node_modules\playwright-core" "$browser" --sync-viewer
```

두 명령이 끝나면 첫 번째 PowerShell에서 `Remove-Item -LiteralPath $privateDir -Recurse -Force`로 이번 시험의 임시 디렉터리를 지운다. 시험 도구는 Windows ACL에서 학생 프로필과 준비 파일을 읽을 수 있는 주체를 확인한다. localhost 전달이 차단된 환경에서는 담당자의 시험 PC에서 전달 설정과 서비스의 로컬 바인딩을 확인한다.

## WSLg 학생과 교수자 Chromium

WSLg 일반 사용자로 로그인한 동일 배포판에서 새 합성 API를 `--client-platform wslg`로 시작한다. 첫 번째 WSL 터미널에서 **Linux 경로**로 실행한다. 시험 도구가 설치된 배포본의 WSL2·WSLg·Chromium sandbox 검사와 런처 환경을 사용한다.

```sh
pkg=/home/student/.local/share/autograde-ide/releases/release-01/autograde-ide-linux-x64
ready=/tmp/실제_시험_디렉터리/fixture.json
"$pkg/bin/autograde-ide" --check
"$pkg/runtime/bin/node" scripts/ide/check-package-screen-share.mjs \
  --as-built --sync-viewer --package "$pkg" --fixture-info "$ready"
```

`WSLg synthetic IDE ready`가 뜨면 두 번째 WSL 터미널에서도 같은 `pkg`, `ready` 값을 설정하고 시험 배포판에 설치한 브라우저로 실행한다.

```sh
"$pkg/runtime/bin/node" scripts/check_classroom_screen_viewer.cjs "$ready" \
  http://127.0.0.1:18082 "$pkg/editor/app/node_modules/playwright-core" \
  /path/to/chromium --sync-viewer
```

## 자동 시험의 통과 판정

각 플랫폼에서 **양쪽 프로세스가 종료 코드 0**을 반환해야 한다. 다음 항목과 후보 버전·해시, OS, 브라우저 버전을 기록한다.

| 단계 | 통과 기준 |
| --- | --- |
| 교수자 요청 → 학생의 현재 창 미리보기 | 학생의 마지막 승인 직전에도 교수자 화면의 영상·연결이 비어 있고 `empty_before_approval`가 참이다. |
| 승인 → 영상 재생 | 양쪽 후보가 모두 `relay`이고 수신 트랙은 영상 1개다. |
| 코드 편집 및 저장 | 교수자가 첫 프레임을 받은 후 학생이 편집한다. 실제 디코딩 프레임이 3개 이상이고 64×40 표본 가운데 30개 이상이 달라진다. |
| 학생 중지 | 학생의 중지가 서버에 도달하고 교수자 영상이 숨겨지며 트랙이 분리된다. |

시험을 끝내면 합성 API 터미널에서 Ctrl+C를 눌러 계정·준비 파일을 정리하고 `rmdir "$private_dir"`를 실행한다. Next와 시험 전용 TURN도 종료한다. 재시도할 때는 새 임시 경로와 계정을 쓴다. 기록에는 프레임 수·픽셀 변화량과 후보 유형만 남긴다.

## Windows 실좌석 두 대에서 확인

1. 평소 사용하는 학생용 바로가기로 새 패키지를 연다. 합성 학생으로 **Python 3.12** 지정 과제를 수락하고 원격 실습에서 Python이 고정되는지 확인한다. 표준입력 `21`로 예제 `main.py`를 실행해 `Python: 42`를 확인한 뒤 저장하고 원격 공간을 종료한다. 게시·공식 제출 건수도 확인한다. [원격 Python 재현 절차](../operations/remote-learning-runtime.md)
2. 다른 Windows PC의 브라우저에서 담당 교수자 개인 계정으로 같은 시험 수업의 학생 카드를 연다. 학생이 요청을 거절하면 교수자 화면은 비어 있어야 한다. 새로 요청하여 학생이 교수자·수업과 미리보기를 확인한 뒤 승인한다.
3. 학생은 합성 코드 편집 → 저장 → 다른 앱으로 전환한다. 교수자는 편집 상태가 갱신되고 IDE 창만 보이며 오디오가 없는지 확인한다. 학생 중지·교수자 종료·교실망 단절을 각각 새 요청에서 시험한다. 연결 회복 후에도 새 승인까지 영상은 비어 있어야 한다.
4. 교내 HTTPS와 TURN이 실제 수업 VLAN에서 동작하고 교외 요청이 거부되는지 확인한다. 인터넷 출구를 닫은 교실에서도 영상을 확인한다. 마지막으로 공용 좌석의 설정된 정리 시점에 합성 파일과 로그인이 제거되는지 확인한다. [교내 화면 공유 운영 절차](../operations/classroom-screen-sharing.md)
