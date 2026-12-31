# Mac IDE의 제출 결과와 교수자 현황판 대조

[실습실 점검표 열기](../guide/mac-course-board.html) · [교수자 사용 안내](../operations/course-board.md) · [수업 현황판 검토판](course-board.md) · [Mac 설치와 시작](../operations/mac-progress.md)

**내부 연동 시험 통과** · Apple Silicon Mac 한 대 · IDE 0.5.42 · 포털 검토판 `119301c96a60`

일반판과 Google 연동판에서 각각 빈 DB로 시작했습니다. 개인 교수자와 별도 브라우저의 모의 학생 두 명을 만들고 기본 Python 과제를 공개했습니다. 한 Mac에서 두 학생이 차례로 같은 실습 경로를 사용했습니다. 각 판에서 네 번 공식 제출했고 양쪽 모두 아래 결과와 일치했습니다.

| 관찰 시점 | 이번 점수 | 이전 최고 | IDE 수락 | 전체 제출 | 미제출 | 재제출 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A가 main.py 수령 | — | — | 1 | 0 | 2 | 0 |
| A가 정답 제출 | [100](assets/seat136/standard/score-1.png) | 없음 | 1 | 1 | 1 | 0 |
| A가 부호를 잘못 처리한 답안 제출 | [60](assets/seat136/standard/score-2.png) | 100 | 1 | 1 | 1 | 1 |
| A가 0만 출력하는 답안 제출 | [0](assets/seat136/standard/score-3.png) | 100 | 1 | 1 | 1 | 1 |
| A 종료 후 B가 같은 과제 수령 | — | 없음 | 2 | 1 | 1 | 1 |
| B가 정답 제출 | [100](assets/seat136/standard/score-4.png) | 없음 | 2 | 2 | 0 | 1 |

![A의 이번 제출은 0점이며 이전 최고는 100점](assets/seat136/standard/score-3.png)

![B의 제출 전에는 미제출 1명, 재제출 1명](assets/seat136/standard/board-A.png)

![B가 제출한 뒤 전원 제출이며 재제출 인원은 한 명으로 유지](assets/seat136/standard/board-B.png)

[일반판 기록](assets/seat136/standard/summary.json) · [Google 연동판 기록](assets/seat136/google/summary.json) · [Google 연동판에서 B의 첫 점수](assets/seat136/google/score-4.png)

## 어디까지 확인했는가

- **실제 실행 경로**는 배포 ZIP의 Node, Mac 실행기, 내장 확장, 편집기, 통합 zsh와 종료 처리입니다. 시험 도구가 별도 프로필과 임시 인증서로 앱을 실행했습니다. 기존 학생 프로필과 OS 신뢰 저장소를 수정하지 않았습니다. Finder 설치·최초 실행 승인과 기관 DNS는 이 시험에 포함되지 않습니다.
- **서버 경로**는 각 ZIP의 서버 소스와 휠을 대조하고 독립된 Next.js 빌드, Nginx와 로컬 HTTPS, ASGI, SQLite, Docker 채점기를 사용했습니다. 두 판 모두 자체 계정으로 등록·수강 활성화를 진행했습니다. 개인 교수자 권한으로 기본 덧셈 과제를 검증하고 공개했습니다.
- **수령과 제출**은 학생의 인증된 브라우저 세션에서 같은 출처의 포털 API로 코드를 발급해 IDE 입력란에 넣었습니다. 실제 편집 화면에서 코드를 바꾸고 저장한 뒤 공식 제출 확인 버튼을 눌렀습니다. 웹에서 직접 코드를 복사하는 동작이나 IDE의 로컬 연습 실행은 별도 시험 항목입니다.
- **학생 정보 분리**를 위해 A와 B의 웹 로그인은 서로 다른 브라우저 컨텍스트를 사용했습니다. 접수마다 본인 상세 요청은 HTTP 200, 같은 수업의 다른 학생은 HTTP 404였습니다. 학생 포털 응답의 접수번호·점수·이전 최고 접수와 점수를 IDE와 대조했습니다. A의 코드 세 버전을 구분했습니다.
- **교수자 화면**에서 첫 IDE 수락은 자동으로 반영됐습니다. 이후 ‘지금 확인’을 눌러 여섯 시점의 인원과 최신 공개 인원을 확인했습니다. 교수자용 데이터의 개인별 접수 건수·마지막 접수와 점수도 대조했습니다.
- **공용 좌석**은 각 세션 종료 후 작업 경로 전체가 비고 이전 임시 홈이 사라졌습니다. B는 새 템플릿과 별도 터미널 환경을 받았습니다. 사용자가 내보낸 파일이나 OS 전체 흔적의 삭제는 확인 대상이 아닙니다.

## 현장에서 한 번 더 확인하기

[7단계 점검표](../guide/mac-course-board.html)는 단일 HTML입니다. 파일을 저장하고 브라우저에서 여세요. 제품과 별도로 동작하며 서버에 접속하지 않습니다. 모의 계정만 사용하세요. 포털 판을 선택하고 실제로 본 단계만 **정상**으로 표시합니다. **문제 있음**을 선택하면 대응 방법이 나오고 다음 단계가 잠깁니다. 앞 단계를 수정하면 이후 확인을 다시 해야 합니다. 결과가 필요하면 창을 닫기 전에 인쇄합니다.

[PC 예시](assets/seat136/guide-pages/guide-1440.png) · [작은 화면 예시](assets/seat136/guide-pages/guide-375.png) · [오프라인 검사 결과](assets/seat136/guide/summary.json)

실제 기관망에서 앱을 설치하고 두 좌석의 동시 접속과 교대, 같은 브라우저의 로그아웃·다음 사용자 로그인, 비정상 종료 후 복원, 인증서와 서버 주소, Google 인증을 별도로 확인하세요. Mac 앱은 내부 시험용 임시 서명입니다. 정식 서명·공증과 기관 인수는 남아 있습니다.

## 기록만 대조

저장소 루트에서 실행합니다. 원본 Mac ZIP과 포털 두 판이 필요합니다. 이 경로는 앱을 풀거나 실행하지 않습니다.

```sh
set -eu
proof=docs/testing/assets/seat136
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_board_mac_pair.py --media ../output --verify
```

[이전 웹 시험](course-board.md#기록만-대조)과 [기존 Mac과 VSIX 대조](mac-progress.md#설치-없이-확인)는 별도로 유지합니다. 설치판, 화면, 권한 차단, 좌석 정리와 점검표 기록을 연결해 대조합니다. 실제 시험 파일을 바꾸지 않고 기록의 수치와 성공 여부를 다르게 준 9가지 경우도 거부했습니다.

## 개발팀이 변경 후 다시 시험할 때

1. Python 3.12 전용 시험 환경에 Playwright와 pytest, Chrome, Node.js 26, 로컬 Nginx·OpenSSL, 오프라인 npm 캐시와 [지정한 Docker 이미지](mac-progress.md#개발팀에서-다시-시험할-때)를 준비합니다. 운영 장비에서는 실행하지 않습니다.
2. [기록만 대조](#기록만-대조)부터 합니다. 점검표만 바뀌면 먼저 아래 명령으로 브라우저만 확인합니다. 검사 기록과 화면을 분리해 저장합니다.

```sh
set -eu
qa="$PWD/.cache/asgi-acceptance/bin/python"
dir=$(mktemp -d "$PWD/build/board-guide.XXXXXXXX")
"$qa" -IB tests/isolated/check_mac_board_guide.py --output "$dir/guide"
```

3. 실제 앱과 두 포털의 조합을 다시 확인할 때에만 다음 명령을 실행합니다. 시험용 Mac의 일반 사용자 데스크톱에서 새 경로를 사용합니다. 기존 판의 지문을 다른 설치판에 적용하지 않습니다.

```sh
set -eu
mkdir -p build/ide-trials
qa="$PWD/.cache/asgi-acceptance/bin/python"
run="$PWD/build/ide-trials/board-$(date +%Y%m%d-%H%M%S)"
"$qa" -IB tests/isolated/check_board_mac_pair.py --media ../output --output "$run"
```

[실행기 사본](assets/seat136/shared/summary.json)은 한 번만 풀고 두 판의 성공과 원본 지문을 확인한 뒤 제거했습니다. 포털별로 한 번에 한 판씩 웹 빌드를 만들었습니다. 각 판의 `retained_empty_directories=2`는 Docker가 사용 중인 빈 작업 루트와 build 경로입니다. 해당 경로는 남겼고 파일은 남기지 않았습니다. 초기 점검표의 화면 보관 위치를 검증 기록 밖으로 수정하고 [재시험 후 초기 사본](assets/seat136/guide-cleanup/summary.json)도 정리했습니다. 전체 정리 대상 파일 크기 합계는 3,414,766,200바이트입니다. 실제 디스크 여유 공간 변화는 파일 시스템과 다른 프로세스의 영향을 받습니다.

실패하면 검증이 끝나지 않은 폴더를 보존합니다. 사용 중인 폴더나 기존 배포본을 지우거나 다른 시험의 성공 기록으로 바꾸지 마세요.
