# Autograde Python · Mac 1.13 교수자 시연

교수자용 Mac 한 대에서 두 학생의 풀이 과정을 보여 줍니다. 교수자와 학생의 브라우저 창을 바꿔 가며 진행하세요. 수업에 사용하는 데이터는 모두 예시입니다. 실제 학생 명단과 비밀번호를 입력할 필요가 없습니다.

## 5분 수업

Apple Silicon Mac과 macOS 15 이상, Chrome, Docker Desktop을 준비합니다. `Autograde-Python-Mac-Classroom-1.13`에서 **Autograde Python.app**을 엽니다. 처음에는 준비 시간이 필요하므로 미팅 전에 **묶음 점검**을 한 번 완료하세요. 채점기가 없으면 **채점기 준비**와 **채점기 추가**를 선택합니다. macOS가 실행을 차단하면 보안 정책을 그대로 두고 배포 담당자에게 알리세요. 현재 앱은 발표자 내부 평가용입니다.

![앱의 수업 묶음 탭과 5분 시연 안내](evidence/python-compact-mac-113/workbook-idle-light.png)

1. **5분 시연 안내**를 열고 **수업 묶음 → 묶음 등록 시작 → 교수자 화면 열기**를 선택합니다. 안내는 수업 중에도 다시 열 수 있습니다. 수업 전환 창을 열어 두세요.
2. **예제에서 만들기**에서 **최장 연속 통과**만 선택합니다. 기준을 70점으로 바꿔 **과제 목록 확인 → 비공개 초안 만들기 → 초안 열기**로 이동합니다. 현재 저장 버전을 검증하고 **학생 공개 → 브라우저 + IDE**를 선택해 공개합니다.
3. 학생 A로 열어 안내의 첫 풀이를 붙여 넣습니다. 예제 3개 중 2개만 통과합니다. 학생에게 “중간에 69점이 있을 때 통과한 횟수와 연속으로 통과한 최장 기록은 어떻게 달라질까요?”라고 물어보세요.
4. 공식 제출 후 60점과 힌트 두 개를 확인합니다. 화면 공유를 멈춘 뒤 안내에서 **수정 코드 보기**를 누릅니다. **과제로 돌아가기 → 작성한 코드 이어서 실습**에서 다시 풀고 제출합니다. 최신 100점과 이전 최고점 60점을 보여 줍니다.
5. 학생 B의 초기 코드와 미제출 상태를 확인합니다. 교수자 화면에서 두 제출의 코드와 40점 차이를 비교합니다. **학기 정산 → 전체 학생 점수 CSV**에서 해당 과제 점수는 A가 100점, B가 빈칸입니다. 다른 과제를 제출하지 않았으면 총점도 빈칸으로 남습니다.

[수업 전환](evidence/python-compact-mac-113/desk-results.png) · [수정 힌트](evidence/python-compact-mac-113/student-feedback.png) · [교수자 코드 비교](evidence/python-compact-mac-113/teacher-comparison.png) · [시연 안내 화면](evidence/python-compact-mac-113/guide-light.png)

종료할 때 **수업 종료 → 종료하고 삭제**를 선택합니다. 수업 전환 창을 닫거나 30분이 지나도 임시 분반이 종료됩니다. 발표자가 보관한 파일과 클립보드, 안내 탭은 직접 정리하세요. 앱과 교수자용 ZIP에는 정답이 포함됩니다. 학생에게는 학생 실습 HTML이나 IDE 시작 ZIP만 전달하세요.

Docker Desktop을 실행할 수 없으면 **수업 묶음 만들기 → 학생 화면 미리보기**에서 브라우저 연습을 보여 줄 수 있습니다. 공식 제출과 성적 기록은 Docker 채점기가 필요합니다.

## 이번 버전에서 바뀐 점

| 비교 항목 | Mac 1.12 | Mac 1.13 |
|---|---:|---:|
| ZIP 크기 | 187.9 MB | 166.8 MB |
| 압축 해제 후 파일 내용 합계 | 463.5 MB | 377.4 MB |
| 전체 파일 수 | 7,847 | 2,875 |
| 웹 의존성 파일 수 | 5,821 | 846 |
| 교수자용 5분 안내 | 별도 HTML | 앱 상단에서 열기 |
| 오픈소스 고지 확인 | 별도 검토 폴더 | 앱에서 검색 및 필터 |

Mac 1.13.0 빌드 14와 기관 평가판 R10.49.44의 조합입니다. 기존 1.12 앱과 서버 두 판은 변경하지 않았습니다. [상세 출제·채점 절차](python-mac-quiz-112.md)도 동일합니다. 이 Mac의 파일 크기 차이로 로딩 속도나 여러 학생이 접속한 환경의 성능을 판단할 수는 없습니다.

## 개발사 확인 기록

- [배포본 비교](evidence/python-compact-mac-113/compare.json)에서 기존 파일 2,869개의 내용이 같습니다. 웹 모듈 파일 4,975개를 제외하고 안내와 고지, 구성 기록을 추가했습니다. 실행기, 앱 정보, 서명 기록 세 파일을 갱신했습니다. [기관 서버와 대조한 공통 소스](evidence/python-compact-mac-113/verified.json)는 370개입니다.
- [Next.js의 파일 추적 방식](https://nextjs.org/docs/app/api-reference/config/next-config-js/output)을 사용해 이 앱의 추적 목록 12개를 읽고 시작 명령에 필요한 모듈, 조건부 내보내기 파일과 상위 패키지 정보를 보존했습니다. [기준 앱과 경량판의 실행 기록](evidence/python-compact-mac-113/next.json)에서 410개 모듈 및 24개 경로가 일치합니다. 24개에는 공개 페이지 7개와 슬래시 리다이렉트, 잘못된 경로 및 Python 전용 API에 대한 Next.js 단독 응답 검사가 포함됩니다. 정적 파일 33개는 각각 디스크 원본과 응답 바이트를 비교했습니다.
- [수업 진행 기록](evidence/python-compact-mac-113/portal.json)은 임시 HTTPS 서버의 모의 학생 두 명과 로컬 Docker 채점기에서 확인했습니다. [종료 검사](evidence/python-compact-mac-113/lifecycle.json)에서 정상 종료, 입력 연결 끊김, 중복 실행, 수업 안내와 구성 기록 변경을 시험했습니다. 강제 전원 차단이나 별도 실습실 장비에 대한 보증은 포함하지 않습니다.
- [안내와 고지](evidence/python-compact-mac-113/docs.json)는 네트워크를 끄고 폭 320~1,200px에서 확인했습니다. 복사 버튼은 시스템 클립보드를 덮어쓰지 않도록 모의 객체로 시험했습니다. [실습 자료 확인 기록](evidence/python-compact-mac-113/offline.json)과 [빌드·시험 요약](evidence/python-compact-mac-113/check.json)도 제공합니다.

## 재배포 검토

**구성품 고지**는 1.12의 Mac 항목 374개와 고지 원문 파일 309개를 유지합니다. [고지 화면](evidence/python-compact-mac-113/notices-light.png)에서 **웹 경로 유지**를 선택하면 현재 파일이 연결된 웹 모듈 54개를 볼 수 있습니다. **원문 미확인**을 함께 선택하면 최상위 `client-only`가 표시됩니다. 이 패키지는 Next.js의 두 서버 추적 목록에 있어 유지했습니다. 나머지 4곳은 개별 폴더가 제외됐습니다. 다른 번들에 같은 코드가 들어 있는지는 별도 검토 대상입니다.

`Build.json` 및 `Engine/Web/web-runtime.json`은 원본을 만들 때 사용한 패키지 15개의 이력입니다. 실제 경량판의 최상위 웹 패키지는 7개이며 [최종 패키지 기록](evidence/python-compact-mac-113/package.json)의 `compact` 항목과 앱 안의 `ClassroomRuntime.json`으로 구분합니다. 원본의 Delivery Review와 기관 설치본의 미확인 항목을 자동 종결하지 않습니다.

- [client-only와 server-only](evidence/python-compact-mac-113/sources/markers/README.md)에서 확인한 배포 파일과 원문 미확인 사유를 확인하세요. npm 게시자 정보를 저작권자 표기로 사용하지 않습니다.
- [unistore 3.4.1](evidence/python-compact-mac-113/sources/unistore/README.md)의 문구는 비교용입니다. [글꼴 모듈](evidence/python-compact-mac-113/sources/next-font/README.md)의 후속 버전 고지도 해당 출시 당시의 원문으로 사용하지 않습니다.
- [서명 준비](evidence/python-compact-mac-113/preflight.json)와 [제한된 Node 실행 리허설](evidence/python-compact-mac-113/rehearse.json)을 구분합니다. 이 Mac에는 Developer ID Application 서명 키가 없습니다. 외부 배포 전에는 재배포 권리 검토, Apple 정식 서명 및 공증, 별도 실습실 Mac의 설치·정리 시험이 필요합니다.

## 같은 배포본 재검사

Python 3.12가 있는 개발용 Mac에서 저장소 루트를 기준으로 실행합니다. 운영 서버를 시작하거나 설정을 변경하지 않습니다. 아래 명령은 1.13 전용 검증 도구를 사용합니다. 새로 빌드한 앱은 검증한 배포본과 별도의 검토가 필요합니다.

```sh
set -eu
OUT="$(cd ../output && pwd -P)"
Q="$PWD/.cache/asgi-acceptance/bin/python"
BASE="$OUT/Autograde-Python-Bicycle-Mac-1.12"
REVIEW="$OUT/Autograde-Python-Delivery-Review-1.12-R10.49.44"
NEW="$OUT/Autograde-Python-Mac-Classroom-1.13"
(cd "$NEW" && shasum -a 256 -c SHA256SUMS)
"$Q" -ISB scripts/check_compact_mac.py --parent "$BASE" --review "$REVIEW" --current "$NEW"
"$Q" -ISB scripts/check_workbook_mac.py --app "$NEW/Autograde Python.app" \
  --server "$OUT/Autograde-Python-Institution-R10.49.44/server" \
  --book "$OUT/Autograde-Python-Workbook-R10.49.43"
```

`pinned`가 true이고 `production_approved`가 false인지 확인합니다. 새 폴더로 다시 빌드하려면 Chrome과 Docker Desktop, 등록된 모의 채점기 및 Swift 개발 도구가 필요합니다. 테스트를 하는 동안 같은 계정으로 다른 수업을 시작하지 마세요.

```sh
"$Q" -ISB scripts/bicycle_compact_mac.py --parent "$BASE" --review "$REVIEW" \
  --output "$(cd "$(mktemp -d)" && pwd -P)/classroom"
```
