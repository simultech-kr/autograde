# Python 수업 시연 · Mac 10.49.4

**처음 5분은 설치 없이 시작하세요.** 교수님께서 직접 코드를 고쳐 본 뒤, 실제 답안이 채점되고 성적에 반영되는 과정은 미리 준비한 Mac에서 시연합니다. 내부 평가용이며 모든 예시는 모의 학생 자료입니다.

| 목적 | 준비할 파일 | 실행 방법 |
| --- | --- | --- |
| 교수님이 자기 PC에서 체험 | Autograde-Python-Workshop-R10.49.3-n1.zip · 7.7 MB | 압축을 풀고 네 HTML을 함께 둔 채 Chrome에서 START.html 열기 |
| 진행자가 현장에서 시연 | Autograde-Python-Professor-10.49.4-arm64.zip · 143.8 MB | 최상위 START.html 열기. 위 체험과 아래 설치 파일 모두 포함 |
| 직접 제출하고 다시 채점 | Autograde-Python-Classroom-Setup-10.49.4-arm64.zip · 128.3 MB | Mac에서 설치용 ZIP을 한 번 더 풀고 Autograde Python Setup 실행 |

## 5분 동안 확인할 세 가지

1. **2분 · 학생은 왜 틀렸는지 알 수 있나요?** ‘Python 코드 실행해 보기’에서 대여 시간을 40분과 41분으로 바꿉니다. 40분은 500원입니다. 남는 1분을 반영해 코드를 고치면 41분은 1,000원이 되고 통과한 공개 예제가 2개에서 3개로 늘어납니다.
2. **1분 · 재제출로 점수가 떨어지면 어떤 답안을 평가하나요?** ‘교수자 시점으로 보기’에서 60점 → 100점 → 60점을 비교합니다. 최신 기준은 세 번째 답안, 최고점 기준은 두 번째 답안을 선택합니다.
3. **2분 · 잘못 출제한 문제도 찾을 수 있나요?** ‘출제한 문제의 오류 찾기’에서 같은 입력에 다른 정답을 지정한 사례를 엽니다. 초안 저장과 공개 보류가 어떻게 다른지 확인하고 [20명 모의 수업 기록](python-r1049-3.md)을 보여 줍니다.

설치 없는 체험에서 Python은 브라우저에서 실행됩니다. 제출 이력은 Mac 10.49.2, 출제 점검과 20명 시험은 기관 서버 R10.49.3에서 기록한 예시입니다. 체험 중 기관 서버에 성적이 입력되지 않습니다. 풀이가 포함되므로 학생용 문제로 배포하지 마세요.

## 사전 준비와 실제 채점

- Apple Silicon Mac, macOS 15 이상, Chrome, Docker Desktop, 여유 공간 2 GiB 이상을 준비합니다. 이번 설치 시험은 macOS 27.2.1에서 진행했습니다. 시스템 Python, Node.js, Git을 따로 설치할 필요가 없습니다.
- Docker Desktop을 실행하고 **설치 시작**을 누릅니다. 채점 이미지 등록이 필요한 경우 출처와 권한을 확인합니다. 정답 100점과 오답 0점을 확인한 뒤 **수업 시작**을 누릅니다. 실행이 차단되면 보안 설정을 바꾸지 말고 위의 설치 없는 체험을 사용하세요.
- 다음부터는 Finder에서 ⌘⇧G를 누르고 `~/Applications/AutogradeTrial-1049-4`를 열어 **Autograde Python**을 실행합니다. 기존 버전과 설치 경로가 다릅니다. 이미 같은 경로가 있으면 먼저 기존 앱과 저장할 자료를 확인합니다.

1. **캠퍼스 자전거 대여료 계산하기 → 60점 예시로 실습**을 엽니다. 31분 요금이 500원 대신 0원으로 나오는 조건을 찾습니다.
2. **제출 전 확인하기 → 본인 작성 확인 → 이 코드로 공식 제출**로 진행합니다. 항목별 힌트를 확인하고 Dock에서 안내 창으로 돌아옵니다. 100점 예시와 60점 예시를 차례로 제출해 **직전 제출과 비교**에서 40점 차이를 살펴봅니다.
3. **분반 현황 → 모의 학생 제출 추가 → 두 답안 제출하기**에서 제출 2명, 미제출 1명과 전체 제출 5건을 확인합니다. 빔프로젝터에는 이름과 점수가 표시되지 않는 **수업 설명 화면**만 띄웁니다.
4. **시연 종료**에서 정산 기준을 선택하고 **세 파일 한 번에 저장**을 누릅니다. 채점 중이면 공개가 완료된 뒤 저장합니다. 저장한 `check.html`에서 함께 받은 `grades.csv`와 `submissions.zip`을 선택해 점수와 코드가 일치하는지 확인합니다.
5. 다음 시간에 사용할 출제 자료는 **학기 수업 보관**에서 별도로 저장합니다. 검증 후 **종료하고 삭제**를 누릅니다. 임시 수업은 지워지고 내보낸 파일은 남습니다. 실제 학생 정보는 입력하지 마세요. 교수자 ZIP에는 정답과 비공개 테스트가 들어 있습니다.

## 확인한 범위

Mac 시험판은 기관 서버와 같은 React 화면을 미리 빌드해 앱에 포함합니다. 로컬 포털은 검증한 20개 경로만 제공합니다. 기존 기관 서버의 Next.js 실행 방식이나 Nginx 설정에는 변경이 없습니다.

- 설치를 임시 사용자 폴더 두 곳에서 검사했습니다. 기존 버전 보존, 설치 파일 손상과 검사 후 변경, 연결된 경로와 기존 설치 경로 거부, 설치 후 독립 실행을 확인했습니다. 각 설치에서 네이티브 파일 74개와 포털 경로 20개를 검사했습니다.
- 교수자와 학생을 분리한 Chrome에서 HTTPS 접속, 브라우저 연습, Docker 공식 채점, 재제출, 세션 복구, 두 정산 기준의 CSV·ZIP과 종료 후 임시 자료 삭제를 확인했습니다. Docker 중단 상황에서는 설치 없는 연습으로 이어지는 경로를 확인했습니다.
- **마감 후 공개**에서는 채점을 마쳐도 학생에게 점수와 힌트가 숨겨지고 실제 마감 시각이 지난 뒤 같은 답안의 60점과 힌트가 표시됐습니다. **점수만 공개**에서는 100점 후 60점으로 재제출해도 최고 100점이 유지됐고 힌트는 표시되지 않았습니다.
- 오프라인 체험은 320·375·768·1366px에서 확인했습니다. 안내 화면에서 두 ZIP을 내려받아 원본과 대조했고 외부 요청은 없었습니다. 실행 환경 고지 14건은 체험 홈에서 원문을 보거나 ZIP으로 저장할 수 있습니다.

**상용 출시 전**에는 Developer ID 서명·공증, 재배포 구성 요소와 고지 검토 완료, 실제 교수자의 독립 평가, 학교 실습실에서의 운영 검증이 남아 있습니다. 이 앱은 로컬 시험용으로 서명했습니다. 학교 계정과 Google 연동은 기관 서버에서 별도로 검증합니다.

## 전산 담당자용 대조

수신한 파일을 macOS의 `shasum -a 256 파일명`으로 대조합니다. 다음 값은 이번 내부 시험본에 한정합니다. ZIP의 해시 일치만으로 배포자의 신원까지 확인할 수는 없습니다.

| 대상 | SHA-256 |
| --- | --- |
| 교수자 통합 ZIP | `a96d00384fa5425a05e0741a6bae688b1aa16d51805ea1d2fd7aaa3cc9a5beb3` |
| Mac 설치 ZIP | `2344749d6a11f381a5cb7720a8c0ca610989b3740dd49683143a4bcb82258202` |
| 설치 앱 내부 Trial.pyz | `ec7493b291a7e38a54078812371485ee128234c09498dbb9d097cf8846b3b09f` |
| 설치 없는 체험 ZIP | `fd67f7d5942af38939e0264c3a9cccd87c1f802a054a7dd92927318b3c3cd241` |
| 경량 포털 inventory.json | `fcc18c91fa053b65c4a1338155f25c3341314cd28915ce85813e3dea4dcd1b67` |

### 빌드 담당자용 재검증

저장소 루트에서 검증한 Mac arm64 esbuild 0.27.2의 절대 경로를 `ESBUILD`, 기존 10.49.2 경량 설치 PYZ를 `PARENT`로 지정합니다. Node.js 26.13.0, 설치된 웹 빌드 의존성, Python 3.12, Swift와 macOS 서명 도구가 있는 환경에서 검사했습니다. 아래 명령은 새 임시 경로만 사용합니다.

```sh
set -eu
work="$(mktemp -d)"
node tests/isolated/check_mac_static_builder.mjs --esbuild "$ESBUILD"
node scripts/build_mac_portal_static.mjs --esbuild "$ESBUILD" --output "$work/portal"
python3.12 -ISB scripts/build_mac_static_trial.py --compact "$PARENT" \
  --static "$work/portal" --output "$work/trial.pyz"
pin="$(shasum -a 256 "$work/trial.pyz" | cut -d' ' -f1)"
python3.12 -ISB scripts/build_mac_static_setup.py --installer "$work/trial.pyz" \
  --sha256 "$pin" --output "$work/setup.zip"
setup_pin="$(shasum -a 256 "$work/setup.zip" | cut -d' ' -f1)"
python3.12 -ISB tests/isolated/check_mac_static_setup.py --setup "$work/setup.zip" \
  --sha256 "$setup_pin" --installer-sha256 "$pin" --evidence "$work/check"
```

새 빌드는 서명 등으로 해시가 달라질 수 있습니다. 위 명령은 생성 직후 파일의 일관성을 검사합니다. 아래 명령은 검토가 끝난 설치 ZIP, 체험 ZIP, 모의 수업의 결과 화면만 묶습니다. 허용된 원본 중 하나라도 다르거나 출력 파일이 이미 있으면 중단합니다.

```sh
python3.12 -ISB scripts/build_mac_professor_demo.py --static-portal \
  --setup "$FINDER" --workshop "$WORKSHOP" --results "$RESULTS" --output "$OUTPUT"
```
