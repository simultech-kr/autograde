# Python 수업 체험 R10.29 검증 기록

2026년 12월 16일 Apple Silicon Mac과 Chrome 159에서 합성 실습만 사용했다. [교수자용 진행 안내](../operations/python-student-feedback.md)

## 전달 대상과 SHA-256

| 대상 | 파일 | SHA-256 |
|---|---|---|
| 교수자 | Autograde-Python-Teaching-R10.29.zip | `0b4bbaf7c48eec27db92c98049965526bee8c7cef6b77bdb0589cf98c821b86e` |
| 교수자 | Autograde-Python-Teaching.html | `d62d5593f21c28df7444e5b3e3ebc356c6a226eaba763625ca91d47d23e61106` |
| 학생 | Autograde-Python-Lab.zip | `b6a5767fc743a2de0afdf4012c780e472197bf9d246d57718300b5520b5c979f` |
| 학생 | Autograde-Python-Lab.html | `2912379ce3bba6a04cd9d5a811639d3aea78a45630e1fc1adc80ba11c59b506f` |
| 기관 | delivery.json | `664e3dbd58a15bf4d18c7b178a8121bcef08f8d5d5f7615923690546f0f2442c` |

교수자 ZIP에는 HTML과 한국어 시작 안내서가 있다. 교수자 화면에서 받는 학생 HTML과 별도 학생 ZIP 안의 유일한 파일은 동일하다. 각 HTML은 자체 실행에 필요한 Python 3.12.7과 Pyodide 0.27.7을 포함한다.

## 확인한 동작

- 두 차례 생성한 각 파일의 SHA-256이 일치했다. 최종 ZIP을 새 경로에 풀어 브라우저의 네트워크를 끈 상태로 시험했다. 교사용과 학생용 화면에서 외부 요청을 관찰하지 않았다.
- 학생 파일은 수업 시작 코드, 문제와 공개 예제 3개로 한정했다. 구성 데이터에 비공개 평가 항목, 정답, 예시 오답이 없는지 원본과 대조했다. 시작 코드 → 예시 오답 → 수정 답안에서 공개 예제 통과 수가 0 → 2 → 3으로 변했다.
- 학생 화면이 저장한 `main.py`를 교수자 화면에서 열었다. 미리보기 취소와 적용, 교체 취소를 확인했다. 잘못된 확장자, 빈 파일, 잘못된 UTF-8, 제어 문자, 길이 초과, 현재 코드와 같은 파일은 편집기에 적용하지 않았다.
- 교수자 화면에서 예시 오답을 실행한 뒤 40분과 41분 입력을 바꿔도 제출 횟수는 유지됐다. 학생 파일과 첫 답안을 다시 불러와 실행하고 60 → 100 → 60점과 직전 대비 증감, 이전 최고점을 검증했다. 12초 시간 초과와 직접 중단은 이력에 추가하지 않았다. 문법 오류의 행 이동, 마지막 줄바꿈 차이, 수정 후 재채점과 초기화를 확인했다.
- 밝은 화면과 어두운 화면을 포함해 320·375·768·1,024·1,366px에서 확인했다. 코드를 실행할 때마다 새 프레임과 작업 스레드를 사용한다. 이 도구는 신뢰하는 시연 예제용이다. 평가용 비공개 입력을 보호해야 하는 시험이나 신뢰할 수 없는 제출물의 공식 채점에는 별도 격리 채점기를 쓴다.
- 같은 파일을 [Mac 교수자 ZIP](python-student-feedback.md)의 모의 분반에 가져와 실제 Docker 채점으로 60 → 100점, 두 접수 번호와 코드 복구, 새 브라우저의 학생 상세 +40점과 이전 최고 60점, 로그아웃과 시연 종료 후 임시 폴더 삭제를 확인했다. 실제 학교 계정과 운영 서버는 사용하지 않았다.

## 담당자 재현

소스 저장소 루트에서 실행한다. `teacher`는 [R10.27 교수자용 원본 ZIP](python-student-feedback.md), `template`은 검증된 실습실 ZIP으로 SHA-256이 `cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6`이다. 파일 경로는 절대 경로로 넣고 출력은 새 폴더를 사용한다. 브라우저 시험 환경에는 Python 3.12용 프로젝트 의존성, pytest, Playwright, Chrome이 필요하다.

```bash
read -r -p "교수자용 원본 ZIP > " teacher
read -r -p "검증된 실습실 ZIP > " template
trial="$(mktemp -d)" && trial="$(cd "$trial" && pwd -P)"
out="$trial/course"
python3.12 -IB scripts/build_python_live.py --teacher "$teacher" --template "$template" --output "$out"
python3.12 -IB scripts/check_python_live_delivery.py --folder "$out" --output "$trial/review"
python3.12 -IB tests/isolated/python_live_recipients.py --folder "$out"
python3.12 -IB tests/isolated/python_bicycle_student.py --lab "$out/student/Autograde-Python-Lab.zip" --output "$trial/student"
python3.12 -IB tests/isolated/python_feedback_browser.py --folder "$out" --student-file "$trial/student/main.py" --output "$trial/faculty"
```

별도 Mac 시연은 Apple Silicon, Git, Python 3.12 arm64, Docker Desktop의 로컬 Linux 엔진과 해당 실행 환경의 패키지가 필요하다.

```bash
python3.12 -IB tests/isolated/python_feedback_live_transfer.py --kit "$teacher" --answer "$trial/faculty/main.py"
```

## 기관 검토와 남은 승인

브라우저 검토 도구는 실제 수업 파일을 읽고 실행 코드, WebAssembly, 표준 라이브러리와 고지 14건을 대조한다. 검증한 원문은 `NOTICES.html`과 `review.json`에 출력한다. `VERIFY.html`과 `Autograde-Verify.pyz`는 [별도 발행자 서명 절차](../operations/python-delivery-signatures.md)에 사용한다. 이번 시험에서는 임시 키로 네 파일을 대조했다. 다른 대상, 한 바이트 변경과 연습용 서명은 거부했고 임시 키는 폐기했다.

Mac 채점기와 기관용 설치본에 대한 별도 R10.28 검토 ZIP의 SHA-256은 `d69b879346cdf0456b3d4a95cc93fcc1bf006277825e4fca1a80200baeb86dcf`이다. 외부 구성요소 201건에 연결된 고지 원문은 228개다. IDE, 검증 도구, 설치 시 가져오는 의존성과 Next.js 빌드 결과는 이 숫자에 포함하지 않는다. 해당 ZIP은 아래와 같이 재생성한다. 로컬 Docker에서는 고정된 이미지의 다이제스트만 대조한다.

```bash
read -r -p "R10.28 기관용 tar.gz > " institution
read -r -p "R10.28 학생용 starter.zip > " starter
read -r -p "R10.23 기관 검토용 Autograde-Class-Notices-R10.23.zip > " notices
python3.12 -IB scripts/build_python_kit_notices.py --teacher "$teacher" --institution "$institution" \
  --lab "$template" --starter "$starter" --notices "$notices" --check-local-image \
  --output "$trial/Autograde-Python-Kit-Notices-R10.28.zip"
```

두 검토 자료는 재배포 권리나 판매 승인서로 쓸 수 없다. 구성요소별 적용 범위와 소스 제공 조건 검토, 발행자 서명, 배포할 Mac 앱 공증, 실제 교수자와 기관 인수 시험이 남아 있다.
