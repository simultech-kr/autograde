# Windows 실습실 인수 시험

설치본에 맞춰 [0.5.41](../operations/windows-seat-0541.md) 또는 [0.5.40](../operations/windows-seat-0540.md)의 절차와 [교대 시험](windows-turnover-94.md)을 따르세요. 아래 0.5.38용 도구와 결과는 섞지 마세요.

**기관 전산 담당자용 · 점검 도구 R10.49.62 · 확장 0.5.38**

Windows 네이티브와 WSL2는 각각 시험합니다. Windows에는 네이티브 IDE와 WSL 실행기가 들어 있습니다. WSL2에서 수업할 때는 해당 배포판 안에 Linux용 실습 패키지도 설치하세요. [기관용 IDE 빌드](../operations/institution-ide-builds.md) · [WSL2 설치](../operations/autograde-windows-wsl-app.md)

## Python 수업 준비와 좌석 교대

**준비물**은 학교가 확인한 IDE 설치본, 시험 분반, 서로 다른 두 모의 계정 A와 B, 재제출 가능한 과제입니다. 실제 학생 정보나 성적이 있는 분반은 사용하지 마세요. PC마다 학생과 같은 일반 사용자 계정으로 시험합니다. 담당자 PC의 웹 브라우저 외에 결과를 수합할 서버는 필요하지 않습니다.

### 담당자 통합 점검

1. 담당자 PC에서 이번 판의 `RESULTS.html`을 여세요. **실습 환경**과 **좌석 수**를 선택하고 기관이 승인한 학생 포털과 채점 API의 HTTPS 주소를 경로 없이 입력합니다. 두 주소는 도메인 또는 포트가 달라야 합니다. 회차 코드 여섯 글자를 기록한 뒤 **점검 시작**을 누릅니다. Windows 네이티브와 WSL2는 회차를 따로 만드세요.
2. 학생 PC의 새 IDE 설치 폴더에서 `windows-check`를 엽니다. **Windows**는 `Start-Windows.cmd`를 두 번 클릭합니다. **WSL2**는 실습용 배포판에서 `bash ./Start-WSL.sh`를 실행합니다. 폴더가 없거나 점검 도구 버전이 R10.49.62가 아니면 아래 독립 점검판을 사용하세요.
3. 화면에 표시한 학생 포털·채점 API 주소가 학교에서 승인한 주소와 모두 같을 때만 `Y`로 확인합니다. **설치 상태만** 확인할 때는 회차 입력에서 Enter를 누릅니다. **교대 시험**은 회차 코드와 1~120 사이의 점검용 좌석 번호를 넣으세요. 회차 코드는 담당자가 점검 기록을 모으는 용도입니다. 학번·암호·과제 수령 코드를 이 창에 입력하지 마세요.
4. 사전 점검에 통과하면 [첫 수업 시험 분반](../operations/classroom-62.md#4-첫-수업)에서 A로 수령하고, 60점 → 100점 → 60점 순으로 제출합니다. 학생 화면에서 마지막 접수 번호, 최신 **60점**과 이전 최고 **100점**, 서버 저장 성공을 확인합니다. **공용 실습 종료**와 웹 로그아웃을 마치고 다운로드·내보내기 사본과 클립보드를 점검합니다. 교수자는 별도 장비에서 같은 접수 번호와 두 점수를 대조합니다. 하나라도 확인할 수 없으면 `N`을 선택하고 인계를 중지하세요.
5. A 종료 후 네 항목이 모두 정상일 때만 같은 PC에서 IDE와 학생 웹을 다시 엽니다. 이전 로그인이 유지되거나 과제·자료가 보이면 B로 로그인하지 말고 좌석 배정을 보류하세요. 문제가 없으면 B로 로그인해 처음 배포한 파일과 B의 자료만 보이는지 확인하고 종료합니다.
6. B 종료 후 마지막 자동 검사가 끝나면 결과 파일 저장 여부를 선택합니다. 저장한 `Autograde-회차-환경-번호-시각.json`은 현재 사용자 홈 폴더에 있습니다. Windows는 `%USERPROFILE%`, WSL2는 `$HOME`입니다. 승인된 방법으로 담당자에게 전달하고 공용 PC에 남은 사본을 정리하세요.

**다음 시작 시 정리 정책**을 적용했다면 A와 B가 각각 종료한 후 서버 저장을 확인하고, 담당자가 공식 IDE를 다시 열어 로그인하지 않은 채 종료한 뒤 점검에 응답합니다. 새 실행기는 다음 시작 때 직전 자료를 정리하고, 작업 내용이 없는 빈 세션은 종료 즉시 정리합니다. 파일이 한 개라도 있거나 학번 폴더만 있어도 보존 대상으로 판단합니다. `session_pending`이 계속되면 인계를 중지하세요. 수동으로 증거 파일이나 폴더를 지우면 복구가 차단될 수 있습니다.

### 결과 수합과 판단

[회차 설정 화면](assets/station80/windows-setup.png) · [점검 결과 예시](assets/station80/windows-results.png) · [작은 화면](assets/station80/windows-mobile.png)

**기관 주소 불일치**가 표시되면 담당자 PC에 입력한 주소와 설치본에 표시된 주소를 먼저 대조하세요. 기존 정상 기록보다 늦거나 점검 시간이 겹치는 불일치 기록은 화면과 인쇄본 모두 **조치 필요**입니다. 입력값을 잘못 설정했다면 **회차 설정**으로 돌아가 원본들을 다시 가져오세요. IDE가 다른 서버를 사용했다면 올바른 기관 설정으로 두 기록의 종료 시각 이후에 다시 점검하세요. 이전 점검판의 `v1` 기록은 구판으로만 열 수 있습니다.

**결과 파일 가져오기**로 여러 JSON을 선택합니다. 좌석별 점검 시작부터 8시간 이내에 가져오세요. 한 번에 240개까지 확인합니다. 다른 환경·회차·버전, 범위를 벗어난 좌석, 잘못된 형식은 제외됩니다. 필터를 바꿔도 펼친 좌석은 유지됩니다. 확인을 마치면 **전체 인쇄**를 사용하세요. PDF에 로컬 경로가 표시되지 않도록 머리글과 바닥글을 끄세요.

| 표시 | 담당자 조치 |
| --- | --- |
| 교대 확인 | 자동 검사 3회와 학생 제출·교수자 대조·좌석 교대 확인 3건이 모두 정상입니다. 시험한 환경에 한해 기록합니다. |
| 미점검 | 해당 회차·좌석의 파일을 추가합니다. 설치 점검만 한 경우 두 학생을 이용한 교대 시험이 필요합니다. |
| 조치 필요 | 해당 행을 열어 중단 단계와 안내를 확인하세요. 오류를 해결한 뒤 같은 좌석 번호로 다시 점검합니다. 두 기록의 시간이 겹치면 뒤에 가져온 파일만으로 통과시키지 않습니다. 종료 시각이 늦은 기록까지 끝난 후 새로 시험하세요. |

결과 파일은 회차, 좌석 번호, 플랫폼, 버전, 점검 시각, 상태 코드, 주소 지문과 담당자 응답을 담습니다. 주소 지문은 회차, 정규화한 포털 주소, 채점 API 주소를 줄바꿈으로 이어 SHA-256으로 계산합니다. 화면에는 앞 12자만 표시하며 비교에는 64자 전체를 씁니다. 학생 계정·코드·점수·접수 번호, PC 이름, SID, 주소 원문과 로컬 경로는 담지 않습니다. 지문으로 주소의 기밀성이나 기록의 진위를 보장하지 않습니다. 회차와 번호를 실제 학생 명단과 연결하지 마세요. 결과 화면은 외부로 전송하지 않으며 다시 열 때 같은 회차·주소와 원본 JSON이 필요합니다.

### 독립 점검판과 기존 명령

**R10.49.62**에서는 [점검 ZIP과 결과 화면](assets/station80/windows.json)을 두 번 만들어 모든 파일이 같은지 확인했습니다. Mac의 Node.js 26.13.0에서 [점검판 51건](assets/station80/windows-tests.json)과 공용 세션·WSL 실행기 63건을 포함한 [Node 시험 114건](assets/station80/tests.json)이 통과했습니다. [자동 회귀시험 절차](ubuntu-station-62.md#회귀시험과-자동-정리)에서 같은 구성을 재현할 수 있습니다.

[오프라인 Chrome 검사](assets/station80/windows-browser.json)에서는 Windows 형식 6석과 WSL2 형식 120석의 합성 기록으로 주소 불일치, 교수자 미확인, 구판 기록 거부, 키보드 이동, 밝고 어두운 화면, 전체 인쇄를 확인했습니다. 좌석 수는 파일 수합 시험 규모입니다. 실제 Windows·WSLg 설치와 네트워크 및 교대 시험은 별도입니다.

`Autograde-Windows-Check-0.5.38.zip`은 이미 승인한 0.5.38 IDE를 점검하는 도구입니다. 별도 ZIP은 기존 실행기를 갱신하지 않습니다. 정리·종료 코드 수정은 새로 빌드한 실행기가 필요합니다. 실제 설치본과 점검판의 지문을 별도 경로에서 확인하고 새 폴더에 모두 풀어 사용하세요. 학교 정책이 시작 스크립트를 제한하면 실행 정책을 변경하지 말고 아래 명령을 사용합니다.

| 점검판 | 확장 버전 | ZIP의 SHA-256 |
| --- | --- | --- |
| R10.49.62 | 0.5.38 | `e1bbe33050140e852d5e7ac3288fd5a2093f0c4e8d6911d58ff12e55c04ddc3b` |
| R8.5 기록용 | 0.5.38 | `b0bbef54139c0c76e6a34defda5be32050158fac76286e816d667eb6ea200f6f` |
| R8.4 기록용 | 0.5.34 | `6507f3e669a342cbc8b1950e8b8aad77ac473245f0d3149c89237f473723dd42` |
| R8.3 기록용 | 0.5.34 | `cea64482a51b0c20c8f959957967684191e8a120e6d103a64d4c83e50ae9909c` |

독립 점검판의 Windows 시작 창에서는 승인된 IDE 설치 폴더를 선택합니다. WSL2에서는 해당 Linux 설치 폴더의 절대 경로를 입력합니다. 수동 명령으로 교대 안내를 실행하려면 아래의 `--portal-url ... --api-url ...` 인수 전체를 `--guide` 하나로 바꿉니다. `--json`은 서버 주소를 명시한 단일 검사 결과만 출력하며 회차 수합용 파일을 대신하지 않습니다.

학생이 사용할 환경에서 점검 ZIP이 있는 폴더를 열고 아래 명령을 실행한다. 두 환경을 모두 사용한다면 각각 수행한다. IDE 설치 경로에는 `runtime`이 있는 폴더를 지정한다. HTTPS 주소에는 도메인과 포트만 입력한다.

**Windows 네이티브 · PowerShell**

```powershell
$zip = 'Autograde-Windows-Check-0.5.38.zip'
$expected = (Read-Host '별도로 받은 점검 ZIP의 SHA-256').Trim()
if ($expected -notmatch '^[0-9A-Fa-f]{64}$' -or
    (Get-FileHash -LiteralPath $zip -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expected) {
    throw '점검 ZIP 검사값을 확인하세요.'
}
$dest = Join-Path (Get-Location).Path ('seat-check-' + [guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath $zip -DestinationPath $dest -ErrorAction Stop
Set-Location -LiteralPath (Join-Path $dest 'windows-check') -ErrorAction Stop
$pkg = Read-Host 'Windows IDE 설치 폴더'
$node = Join-Path $pkg 'runtime\node.exe'
if (-not (Test-Path -LiteralPath $node -PathType Leaf)) { throw '설치 폴더를 확인하세요.' }
& $node --use-system-ca .\Check.mjs --verify-only
if (-not $? -or $LASTEXITCODE -ne 0) { throw '점검 폴더의 파일을 확인하세요.' }
$portal = Read-Host '학생 포털 HTTPS 주소'
$api = Read-Host '채점 API HTTPS 주소'
& $node --use-system-ca .\Check.mjs --portal-url $portal --api-url $api
$LASTEXITCODE
```

**WSL2 · 바로가기에서 지정한 배포판의 일반 사용자 Bash**

`unzip`이 필요하다. WSL 내부에 설치된 IDE의 경로를 지정한다.

```bash
(
  set -euo pipefail
  umask 077
  zip=Autograde-Windows-Check-0.5.38.zip
  read -r -p '별도로 받은 점검 ZIP의 SHA-256 > ' expected
  [[ $expected =~ ^[0-9a-fA-F]{64}$ ]] || { echo '검사값을 확인하세요.'; exit 1; }
  printf '%s  %s\n' "$expected" "$zip" | sha256sum -c -
  dest=$(mktemp -d "$HOME/seat-check-XXXXXXXX")
  unzip -q "$zip" -d "$dest"
  cd "$dest/windows-check"
  sha256sum -c SHA256SUMS
  read -r -p 'WSL 내부 IDE 설치 폴더 > ' pkg
  "$pkg/runtime/bin/node" --use-system-ca ./Check.mjs --verify-only
  read -r -p '학생 포털 HTTPS 주소 > ' portal
  read -r -p '채점 API HTTPS 주소 > ' api
  "$pkg/runtime/bin/node" --use-system-ca ./Check.mjs --portal-url "$portal" --api-url "$api"
)
echo "$?"
```

첫 번째 `--verify-only` 실행은 점검 도구의 파일과 모듈 구성을 확인한다. JSON의 `scope`가 `kit`이면 좌석과 서버는 아직 확인하지 않았다. `kit_integrity`이면 파일을 개별적으로 교체하지 말고 ZIP을 다시 검증해 새 폴더에 푼다. 두 번째 실행이 [실제 좌석 점검](../../scripts/ide/check-windows-classroom.mjs)이다. 이때 종료 코드와 네 개의 확인 항목을 기록한다.

각 명령 끝에 `--json`을 붙이면 일반 문구 대신 한 줄짜리 JSON이 출력된다. 별도 파일은 생성하지 않는다.
종료 코드 `0`은 네 항목 통과, `1`은 인수 또는 실행 환경 오류, `2`는 확인이 필요한 항목이 있다는 뜻이다.
JSON의 `platform`은 `windows-native` 또는 `wsl2`다. `checks` 안의 각 항목에서 `ok`, `code`, `detail`,
`action`을 확인한다. 점검 결과에 서버 주소, 로컬 경로, 사용자·좌석 식별자, 학생 코드와 인증 정보는 포함하지 않는다.

| 항목 | 점검 범위와 문제 해결 |
| --- | --- |
| `seat` | 공용 실습 패키지와 이전 세션 흔적을 검사한다. WSL2는 일반 계정, Linux 저장소, WSLg와 Chromium 실행 보호 조건도 검사한다. `session_pending`이면 좌석 배정을 보류한다. 사용 중이면 **공용 실습 종료**를 선택한다. Windows의 다음 시작 시 정리 정책으로 남겨 둔 자료일 수도 있으므로, 담당자가 이전 작업의 제출·보존 여부를 먼저 확인하고 공식 실행기의 정리 절차를 따른다. 직접 삭제하지 않는다. |
| `python` | 내장 Python 3.12 실행, 임시 공간 초기화와 공개 예제의 정답·오답 구분을 확인한다. `not_run`이면 먼저 좌석의 배포본이나 WSL2 사전 조건을 확인한다. |
| `portal` | 웹 서버의 `/app/healthz`가 Next.js 포털 상태를 반환하는지 확인한다. 404이면 Nginx의 `/app/` 경로와 포털 실행 상태를 확인한다. |
| `api` | `/readyz`에서 서버의 준비 상태를, `/v1/healthz`에서 IDE API 서비스와 응답 형식 버전을 확인한다. 포털 서버도 `/readyz`에 정상 응답할 수 있다. `/v1/healthz`만 404이거나 `invalid_response`이면 API 포트, Nginx의 `/v1/` 전달 대상과 배포한 서버 버전을 확인한다. |

두 주소는 경로·학번·비밀번호·토큰 없이 입력한다. 각 주소가 설치한 IDE의 `autograde/runtime-settings.json`과
일치하는지 확인한다. `settings_mismatch`가 뜨면 해당 주소에는 접속하지 않는다. `--portal-url`은
`autograde.studentPortalBaseUrl`과, `--api-url`은 `autograde.serviceBaseUrl`과 대조한다.
기관 주소와 포트가 올바른데도 불일치하면 기관 설정을 반영한 배포본으로 교체한다.
로그인이나 리디렉션 없이 지정한 공개 상태 경로만 확인한다.
이 점검은 기기 보고기를 시작하거나, IDE 설정과 정책을 변경하거나, 실습을 열거나, 남은 파일을 정리하지 않는다.
Windows 네이티브는 Windows PowerShell에서 현재 사용자 SID, 로컬 고정 NTFS, 세션·내보내기 폴더의 소유자와 ACL도 조회한다.
`seat_profile`은 조회 자체가 불가능한 경우다. `seat_storage`는 경로와 권한 또는 소유 표식에 문제가 있는 경우다.
바로가기와 IDE 창 실행, 학생이 접속 후 선택한 서버, 실제 제출과 좌석 교대는 담당자가 확인한다. 내장 Node 자체가 시작되지 않으면 점검 결과를 만들 수 없다.
이때는 패키지의 경로·아키텍처와 WSL의 Linux 시스템 라이브러리부터 확인한다.

### WSL2가 비정상 종료된 뒤 좌석을 점검할 때

1. 기존 실습이 끝났는지 확인한다. **공용 실습 종료**를 사용하지 못한 경우 담당자 입회하에 공식 실행기로 다시 열어 복구를 마친다. 다른 학생에게 좌석을 넘기기 전에 다시 정상 종료하고 점검한다.
2. R8.4 이후 점검 결과에 **이전 복구 기록만 남아 있습니다**가 표시되면 공용 좌석 항목이 정상이다. 실행기가 복구 작업 간 충돌을 막기 위해 남긴 표시 파일을 확인한 것이다. 이 기록은 직접 지우지 않는다.
3. `session_pending`이면 활성 잠금, 실습 폴더, 정리 대기 항목 또는 알 수 없는 파일이 남아 있다. `seat_storage`이면 권한·소유권 문제 또는 손상된 복구 기록을 점검한다. 둘 다 좌석 배정을 보류한다. 원본 기록, 계정 정보, 작업 경로를 지원 요청에 첨부하지 않는다.

점검기는 `/tmp/ag-wsl-lab-<uid>` 아래에서 실행기가 남긴 소유자 전용 일반 파일의 이름·형식과 연결 관계를 확인한다. 오래된 형식의 첫 기록과 최대 64단계의 연속 복구 기록을 지원한다. 링크, 추가 필드, 세션 식별자 불일치, 순환 기록은 정상으로 처리하지 않는다. 학생 작업 폴더를 열거나 복구·삭제를 수행하지 않는다. Windows 네이티브의 다음 시작 시 정리 정책은 이전과 동일하다.

### 배포 담당자가 점검 ZIP을 다시 만들 때

개발 저장소의 최상위에서 Node.js 26.13.0, Python 3.12와 빌드한 확장으로 진행합니다. 결과 화면 자동 시험에는 Chrome과 Python Playwright가 필요합니다. 출력 경로는 새 폴더를 사용합니다.

```bash
set -euo pipefail
node --test scripts/ide/check-windows-classroom.test.mjs scripts/ide/package-windows-classroom-check.test.mjs \
  scripts/ide/windows-field-guide.test.mjs ide/code-oss/shared-session.test.mjs ide/code-oss/wsl-launcher.test.mjs
dir="$(mktemp -d "$PWD/build/windows-field-62.XXXXXXXX")/Autograde-Windows-Field-R10.49.62"
python3.12 -IB scripts/ide/package-windows-field.py --output "$dir"
python3.12 -IB tests/isolated/check_windows_field_results.py "$dir/RESULTS.html"
```

빌더는 임시 폴더에서 점검판을 생성하고 배포 ZIP을 다시 풀어 내장 모듈을 검사합니다. 출력은 ZIP, 담당자용 `RESULTS.html`, `README.md`, `SHA256SUMS`입니다. 기존 경로는 덮어쓰지 않습니다. [현재 배포 지문](assets/station80/windows.json)과 [브라우저 시험](assets/station80/windows-browser.json)을 대조합니다. Ubuntu판도 함께 제공할 때는 [개발 환경의 통합 검사](ubuntu-station-62.md#개발-환경에서-재현하기)를 사용하세요.

### 이전 점검판 기록

R8.5에서 점검판을 두 번 만들어 파일 단위로 동일함을 확인했습니다. 오프라인 Chrome으로 Windows 형식 6석과 WSL2 형식 120석의 합성 기록을 시험했습니다. 320~1366px 화면에서 키보드 탐색, 잘못된 파일과 중복·만료·충돌 처리, 인쇄를 확인했습니다. Win64 교차 컴파일과 모의 시험을 완료했습니다. 학교 Windows의 실제 NTFS 권한, 프로세스 종료와 WSLg 동작은 해당 장비에서 별도 검증합니다.

[자동 시험 범위와 결과](assets/windows-field/verification.json)를 확인하세요. macOS에서 366건 중 363건을 통과했습니다. 생략된 3건 중 C와 C++ 컴파일·실행은 별도 Ubuntu 22.04 x86-64 컨테이너에서 통과했습니다. Windows PowerShell 빠른 빌드 호출은 Windows에서 확인해야 합니다. 빌드 시 실행하는 확장과 실행기 시험 목록은 회귀 시험과 일부 겹쳐 총계에 합산하지 않았습니다.

### 배포본만 따로 확인할 때

| 대상 | 설치한 패키지 최상위 폴더에서 실행 | 확인 |
| --- | --- | --- |
| [Windows 네이티브](../../ide/code-oss/windows/INSTALL-NATIVE-WINDOWS.md) | PowerShell에서 `& '.\runtime\node.exe' '.\autograde\check-python.mjs'` | `package`는 `windows-native`이며 MSVC 없는 좌석도 검사한다. |
| [WSL2](../operations/autograde-windows-wsl-app.md) | Linux 셸에서 `./bin/autograde-ide --check`에 이어 `./runtime/bin/node autograde/check-python.mjs` | 첫 검사가 `ready`이며 Python 검사의 `package`는 `wsl`이다. |

빌드 도구는 교실용 편집기·기관 설정·배포 목록을 적용한 뒤 압축 전에 해당 배포본의
내장 Node와 Electron으로 Python 검사를 실행한다. 통과하면 종료 코드가 0이고 `ok`가 참이며
`python`은 3.12 계열, `extension`은 승인한 버전이다. 0.5.34부터는 배포본 자체 점검의
`practiceExamples`도 참이어야 한다. 통합 점검에서는 `checks.python.detail`의 공개 예제 결과로 확인한다.

아래 네 번의 실행에는 합성 코드만 사용한다. 점검 도구는 서버 연결, 학생 제출물이나 로그인 정보 없이 동작한다.

| 순서 | 확인할 동작 | 기대 결과 |
| --- | --- | --- |
| 1 | 입력 `21`을 받아 별도 모듈에서 두 배로 계산하고 가상 임시 파일을 만든다. | `(3, 12) 결과 42` |
| 2 | 같은 이름의 가상 임시 파일이 있는지 조회한다. | `False` |
| 3 | 자전거 대여 31분의 초과 시간을 몫으로만 계산한다. | 프로그램이 정상 종료해도 출력 `0`은 예상 출력 `500`과 불일치 |
| 4 | 나머지가 있으면 한 구간을 더하는 답안을 실행한다. | 같은 입력에 출력 `500`으로 일치 |

이전 패키지에 점검 파일이 없으면 현재 소스로 전체 배포본을 다시 준비한다. 오류가 나면 `stage`에 따라 확인한다.

| 단계 | 확인할 항목 |
| --- | --- |
| `package`, `assets` | OS와 아키텍처, 확장과 Python 자료의 버전을 확인하고 승인된 압축 파일을 새 폴더에 다시 푼다. |
| `electron` | 실행 권한과 실습실의 프로그램 실행 정책, WSL Linux 공유 라이브러리를 확인한다. |
| `practice`, `reset` | 좌석 부하와 실행 제한을 확인한다. 재시험에도 실패하면 해당 좌석을 배정하지 않는다. |
| `examples` | 연습 예제를 읽거나 출력의 일치 여부를 판단하는 과정에서 실패했다. 확장 버전과 배포본 SHA-256을 확인하고 같은 버전의 전체 패키지로 다시 점검한다. |

### 빌드 결과에서 확인할 항목

각 보고서의 `checks`에서 아래 항목의 `result`가 `passed`인지 확인한다.

| 배포본 | 보고서 | 필수 Python 검사 |
| --- | --- | --- |
| Windows 네이티브 | `build-windows-x64.json` | `windows-packaged-local-python` |
| WSL2용 Linux 패키지 | `build-linux-x64.json` | `wsl-packaged-local-python` |
| Windows 로컬 빠른 빌드 | `quick-build.json` | `windows-packaged-local-python` |

전체 빌드 재개 시 해당 검사 기록이 빠진 패키지는 다시 만든다. 검증된 컴파일 결과는 재사용할 수 있다.
Windows 빠른 빌드는 새 네이티브 배포본을 검사하며 WSL2 바로가기 실행기를 함께 제공한다.
WSL2에서 실행할 Linux 패키지는 별도로 검사한다. 출시 후보를 만들 때 두 Python 검사 중
하나라도 빠지거나 실패하면 후보 생성을 중단한다. 실제 수령·제출과 좌석 교대는 아래 절차로 확인한다.

### 교내 서버와 실좌석 인수

네이티브 설치 폴더에서 일반 사용자로 다음 명령을 실행해 새 실행기의 모의 검사를 확인합니다.
이 검사는 현재 학생의 폴더와 별도로 임시 폴더를 사용합니다. 시작 실패 후 재실행, 잠긴 파일과 잘못된 소유 증거, 종료 시 정리, 다음 실행 시 정리와 내보낸 자료 보존을 다룹니다.
검사 실패 시 담당자에게 단계와 오류 코드만 전달하고 실제 학생 권한을 부여하지 마세요.

```powershell
& '.\Autograde Native Checks.exe'
if ($LASTEXITCODE -ne 0) { throw 'Windows 실행기 검사 실패' }
```

Windows에 MSVC를 설치해 C/C++도 가르칠 경우 위 EXE에 `--require-msvc`를 추가해 컴파일·연결·실행까지 확인합니다.

1. 시험용 분반에 [자전거 요금 예제](../operations/python-class-demo.md)를 등록한다. 합성 학생 A와 B를 사용한다. 학생에게는 학생용 파일만 배포한다.
2. A가 학생 웹에서 수령 코드를 받고 바탕 화면 바로가기에서 IDE를 연다. 수업 서버와 과제명을 확인하고 파일을 받는다. `main.py`에 교수자용 시험 답안 `partial.py` 내용을 복사하고 저장한다. **이 컴퓨터에서 연습 실행 → 공개 예제 3**에서 입력 `31`, 예상 출력 `500`을 확인한다. 실행 버튼을 누르면 실제 출력은 `0`이고 **예제 불일치**가 표시돼야 한다. 연습으로 공식 제출 이력이 생기면 실패다.
3. **공식 제출 · 서버 채점**을 눌러 접수증과 60점을 확인한다. 나머지 구간 처리를 추가하고 저장한 뒤 같은 예제를 다시 실행한다. **예제 일치**와 출력 `500`이 표시돼도 공식 점수는 60점이어야 한다. 재제출 후 새 접수증, 이번 점수 100점, 이전 최고점 60점을 확인한다.
4. 60점 답안을 다시 제출한다. 학생·교수자 양쪽에서 세 번째 접수 번호가 일치하고 최신 60점과 이전 최고 100점이 보이는지 확인한다. **공용 실습 종료** 후 B가 새로 시작한다. 해당 좌석의 종료 시 또는 다음 시작 시 정리 정책에 따라 B에게 A의 코드·로그인·자료가 보이지 않아야 한다. B가 같은 과제를 받았을 때 처음 배포한 파일인지 확인한다.
5. B가 종료하고 A가 새 코드로 다시 접속해 A의 기존 제출 내역·점수와 코드 복원을 확인한다. 기록에는 OS, 버전, 시험 결과와 실패 단계만 남긴다.

### 0.5.34 검증 범위

2026년 12월 15일 Mac용 편집기의 Electron 43.7.7에서 위 네 가지 실행을 확인했다.
Ubuntu 24.04.5 x64 컨테이너에서도 네트워크를 끄고 같은 버전의 Linux 실행 파일에 WSL 패키지 구조를 모의했다.
이 환경에서 배포본의 Node가 Electron으로 Python 3.12.12를 실행해 `practiceExamples`를 포함한 모든 검사를 통과했다.
예제 모듈이 빠진 경우에는 `assets` 단계에서 거부했다.

실제 Windows 11의 NTFS 권한, WSL2와 WSLg, 바탕 화면 바로가기, 교내 서버 연결과 두 학생의 좌석 교대는
각 대상 장비에서 위 절차로 확인한 뒤 인수 기록에 남긴다. 컨테이너 시험 결과만으로 해당 항목을 통과 처리하지 않는다.

## 화면 공유 시험의 배포본과 환경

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
