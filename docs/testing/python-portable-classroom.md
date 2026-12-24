# Python 강의실 배포와 오프라인 확인

## 시험 범위

이 문서의 배포 목록은 브라우저 강의실 기본 묶음 13개다. 시연 문제 두 개와 Mac 앱을 포함한 [통합 자료실 21개와 실제 IDE 시험](python-course-room.md)은 별도로 검사한다.

2026년 12월 16일 Apple Silicon Mac에서 Python 3.12.7, Chrome 159.0.8154.60을 사용했다. [교수자 시연](../operations/python-classroom.md)과 함께 진행한다.

- **교수자 ZIP**은 HTML 하나만 포함한다. 별도 브랜치에서 재조립해 ZIP과 HTML이 바이트 단위로 일치했다. R10.22 교수자 미리보기도 변경 전과 동일했다.
- **화면 공유** 시험에서 10회 모두 예시 오답을 실행했다. 강의 화면에 공개 예제만 나타나고 비공개 테스트의 제목·입력·안내·힌트가 결과 영역에 포함되지 않았다. 검토에서 5개 항목의 결과를 보고 정답으로 100점을 확인했다. Esc로 돌아와 기존 강의 코드와 점수, 편집기 실행 취소 이력을 확인했다.
- **시연 파일**은 학생용 실습 02에서 내려받은 모의 `main.py`를 사용했다. 빈 파일, 잘못된 확장자·인코딩·크기·문자 수와 제어 문자를 거부했다. 적용 전 미리보기와 적용 후 자동 실행 방지, 되돌리기, 검토 중 실행 취소, 인쇄 화면을 확인했다. 반복문을 직접 고쳐 모의 점수 60 → 100 → 60점과 이전 최고점 없음 → 60 → 100점을 확인했다.
- **학생용 ZIP**은 Chrome에서 실제 내려받은 10개를 대조했다. 각 ZIP에 공개 예제 2개와 실습 HTML 1개만 들어갔다. 공개 자료는 시작 코드, 설명과 공개 예제만 재구성해 공식 학생용 생성 결과와 대조했다. 런타임 고지를 9건에서 14건으로 보완했다. 실행, 초기화와 공식 제출 안내를 확인했다.
- **화면 크기**는 320·390·768·1366px와 밝은 화면·어두운 화면을 포함했다. 학생용 연습 화면은 1280·390px에서 확인했다. 시험 중 외부 HTTP 요청과 브라우저 실행 오류는 없었다.
- **전달 검증**은 교수자 2개, 학생 10개, 기관 1개를 임시 키로 검사했다. 수신 대상이 맞지 않거나 연습용 서명인 경우를 거부했다. 키는 시험 중에만 사용했다. 배포 폴더의 검증 도구는 실제 발행자 서명과 독립적으로 확인한 공개키 지문이 있어야 유효한 발행자임을 확인할 수 있다.

## R10.26 교수자가 만든 과제

Chrome의 네트워크를 끈 상태로 [과제 작성과 등록](../operations/python-classroom.md#과제-작성과-등록)을 확인했다. 편집기에서 만든 교수자 ZIP 두 개를 각각 별도 로컬 수업에 등록했다. 기존 수업 서버 R10.23의 웹, 학생 API와 Docker 채점 작업자를 사용했다. 운영 서버나 실제 학생 자료는 사용하지 않았다.

| 시험 | 연습 | 채점 후 공개 | 비공개 | 최초 제출 | 재제출 | 이전 최고 |
|---|---:|---:|---:|---:|---:|---:|
| 반복문 복사 후 설명·채점 피드백 편집 | 2 | 0 | 3 | 60 | 100 | 60 |
| 새 과제 ‘통학 버스의 남은 좌석’ | 2 | 1 | 1 | 60 | 120 | 60 |

- 초안 JSON을 다시 열고 잘못된 ZIP을 선택했을 때 기존 내용이 유지됐다. 예상 출력을 틀리게 바꾸면 배포가 차단됐다. 검증 취소, 잘못된 입력 수정, 검증 후 편집 시 재검증, 등록 ZIP 재열기, 전체 초기화를 시험했다. 320·390·1366px에서 입력과 탐색 영역의 가로 넘침을 확인했다.
- 복사본의 학생용 ZIP에서 코드와 런타임을 분리해 원본과 대조했다. 비공개 항목명·힌트·풀이가 없는지 검사하고 학생 화면에서 0/2 → 2/2 실행을 확인했다. 새 과제에서도 연습 예제만 전달됐다.
- 연습 예제 없이 비공개 항목 50개를 만든 뒤 앞의 32개만 통과하는 답안으로 64/100점을 확인했다. 두 번째 실행 묶음 18개가 채점에 반영됐고, 직전 과제의 학생용 ZIP 버튼이 숨겨졌다.
- 서버의 저장 전 확인에서는 초안이 생성되지 않았다. 가져온 과제는 코드 검증을 마친 뒤에도 비공개였다. 교수자가 별도 공개한 뒤 학생 연습 파일 공유를 켜고 끄며 확인했다. 학생의 웹 수령 코드로 IDE와 같은 API를 호출해 시작 코드를 받고 두 번 제출했다. 결과와 이전 최고점은 학생 포털에서 확인했다. 데스크톱 IDE의 실제 버튼 조작은 이 시험에 포함하지 않았다.

## 파일 식별

| 파일 | SHA-256 |
| --- | --- |
| 교수자 ZIP R10.26 | `a722e384b35ab11a3c6a84b5c123565a214c77a5d9b7a9c2fd48551d88147d0e` |
| 교수자 HTML R10.26 | `96d822aa79350b87478372ddbcd021fd63ae203679d2798a161c4c3307f9542b` |
| 학생용 02 ZIP | `469b9ba96e9fa37e0616dffc0bf95269a029fe66953284d4c79fc04a0d46aed0` |
| 기관용 Mac 검토 기록 R10.23 | `2b7f57b99449f52e45b1b374d433fdd89c98daa489dbe31f5b088ceb2b963293` |
| 배포 목록 `verification/delivery.json` | `166337edb3468971561c298cfa482a3d33b0e2c1419cf6b819f99fb6ac0fe59f` |

## 재현하기

Python 시험 의존성, Playwright, Chrome과 OpenSSH가 준비된 저장소에서 실행한다. `LAB`은 검증한 원본 `Autograde-Python-Lab.zip`, `EVIDENCE`는 기관용 검토 기록 ZIP의 절대 경로다. 로컬 제작과 시험에는 외부 접속이 필요하지 않다. 출력은 새 폴더만 허용한다. 서명·검사 도구는 검토한 ZIP의 정확한 해시를 사용한다. 압축 환경이 다르면 먼저 파일별 차이를 대조한다.

```sh
set -eu
umask 077
: "${LAB:?실습실 원본 ZIP}" "${EVIDENCE:?검토 기록 ZIP}"
export PYTHONPATH="$PWD/src"
out=$(mktemp -d)
python3.12 -B examples/python-workshop/semester/build_classroom.py \
  --template "$LAB" --out "$out/teacher"
python3.12 -ISB scripts/semester_notice_followup.py --check "$EVIDENCE"
python3.12 -ISB scripts/package_python_classroom.py \
  --classroom "$out/teacher/Autograde-Python-Classroom-R10.26.zip" \
  --evidence "$EVIDENCE" --output "$out/delivery"
python3.12 -ISB scripts/package_python_classroom.py --check "$out/delivery"
python3.12 -B tests/isolated/check_python_classroom.py "$out/teacher" \
  --template "$LAB" --screens "$out/screens" --delivery "$out/delivery"
```

### 편집기와 공식 채점 연결 재현

위 단계와 같은 터미널에서 실행한다. `GRADER`에는 로컬에 설치한 검토 완료 Python 3.12 채점 이미지의 다이제스트 포함 참조를 넣는다. 공식 채점 시험에는 Docker가 필요하다. 마지막 명령은 시험 코드에 포함된 통학 버스 문제에서 검토한 코드와 입출력으로 생성한 ZIP에만 적용된다. 임의 파일의 해시를 자동으로 전달하지 않는다.

```sh
python3.12 -B tests/isolated/check_python_author.py "$out/teacher" \
  --template "$LAB" --out "$out/author"
python3.12 -B tests/isolated/check_authored_transfer.py \
  --archive "$out/author/instructor.zip" --template "$LAB" \
  --image "${GRADER:?검증한 Python 채점 이미지}" --screens "$out/transfer"
python3.12 -B tests/isolated/check_authored_transfer.py \
  --archive "$out/author/bus.zip" --template "$LAB" --image "$GRADER" \
  --reviewed-sha256 67593447a06b9259af08a382251a1b00e81b0f0a287a8acadb3877d193a27a29 \
  --screens "$out/bus-transfer"
```

`$out/author/samples`에는 두 시연 과제의 학생용·교수자용 ZIP 네 개가 생성된다. [통합 자료실 조립](python-course-room.md#조립과-재검사)에서 이 파일을 사용한다. 나머지 시험 파일은 배포하지 않는다. 이전 R10.24, R10.25 배포본은 해당 릴리스의 검증 도구와 함께 검사한다.

## Mac 앱 검토 기록

[기존 Mac 앱 및 고지 ZIP](../operations/python-delivery-signatures.md#r1023-교수자-자료실)과 R10.20 대조 자료의 내장 IDE가 같은 0.5.38 원본인지 확인했다. 우선 검토 26건과 경로 미분류 10건에 대해 IDE 내부 117건, 원본 대조 보고서 56건, 추가 원문 14건을 확인했다. 경로 10건은 중첩된 고지 파일 9개와 아이콘 1개로 분류했다. 36개 항목의 권리 판단은 아직 담당자가 수행해야 한다.

압축을 풀고 `START.html`에서 검토할 항목을 열어 원문과 근거를 확인한다. 검토 기록 생성에는 아래 네 가지 입력이 필요하다. `CACHE`에는 기존 원본 대조에서 검증한 공개 자료 20개가 있어야 한다.

```sh
python3.12 -ISB scripts/semester_notice_followup.py \
  --mac "$MAC_ZIP" --notices "$NOTICES" --baseline-review "$REVIEW20" \
  --cache "$CACHE" --output "$out/mac-review"
```

## 남은 확인

교수자 ZIP과 학생용 ZIP은 모의 수업을 위한 평가판이다. 위 시험으로 Windows·Linux 실기, 고객 실습실, 실제 담당 교수자의 독립 수행, 재배포 권한이나 발행자 신원은 확인되지 않는다. 공식 학생 제출·성적 처리는 [기관 서버 점검 절차](python-institution-install.md#r1023-수령-시작과-설치-전환)를 사용한다.
