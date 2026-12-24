# Python 수업 자료실과 Mac IDE 연결 검증

2026년 12월 16일 Apple Silicon Mac에서 R10.26 자료실을 R10.23 수업 앱과 연결했다. 수업은 로컬 Docker 채점 작업자와 합성 학생만 사용했다. [교수자 시연 순서](../operations/python-course-room.md)를 따라 동일한 과제를 열 수 있다.

## 실제 확인 범위

| 경로 | 근거 |
|---|---|
| 수업 시작 | 오프라인 Chrome 159.0.8154.60으로 네 메뉴를 320·390·768·1366px에서 확인했다. 뒤로·앞으로 이동, 키보드 접근, 접기·펼치기, 새 탭, 12개 실습의 직접 연결과 이전 점수를 검사했다. |
| 파일 전달 | 학생용 메뉴의 다운로드 12개를 원본과 바이트 단위로 비교했다. 교수자 등록 ZIP 2개는 별도 메뉴를 열어야 보인다. 배포 목록의 21개를 임시 시험 키로 대조했다. 대상이나 용도가 잘못된 서명은 거부했다. |
| 교수자 작성 | 항목별로 빠진 평가 요소와 힌트를 안내하고 첫 빈 칸으로 이동했다. 편집기로 처음부터 구성한 문제와 미리 준비된 버스 문제의 서버 등록 ZIP이 일치했다. 연습용 파일의 HTML도 일치했다. |
| 서버 검증과 공개 | 버스·반복문 등록 ZIP을 각각 새 비공개 초안으로 만들었다. 검증을 마쳐도 비공개였다. 교수자가 공개하고 웹을 통해 수령한 뒤 버스는 60 → 120점, 반복문은 60 → 100점을 확인했다. |
| 교수자 설명 | 버스 4번은 실패 1명에서 실패 후 통과 1명으로 바뀌었다. 설명 화면의 평가 요소와 힌트를 확인했다. 비공개 입력과 항목명, 모의 학번은 설명 화면에 없었다. |
| 학생용 Mac IDE | 앱에 내장된 0.5.38 IDE의 격리된 시험 좌석에서 버스 과제를 수령했다. 학생용 HTML에서 저장한 풀이를 적용하고, 연습 예제 2개가 모두 맞은 상태에서 공식 제출했다. 비공개 테스트의 평가 요소와 힌트를 실패 시 확인했다. |
| 재제출과 정산 | 세 번의 점수는 60 → 120 → 60점, 이전 최고점은 없음 → 60 → 120점이었다. 각 접수번호와 점수는 교수자 시연 화면에 자동 반영됐다. 최신 기준 3차와 공개 최고점 기준 2차의 CSV, 전체 ZIP, 실제 코드가 일치했다. 개인별 원본 3개를 비교했다. |
| 종료 | 임시 좌석과 시험용 홈 폴더의 삭제를 확인했다. 사용자가 별도로 내려받은 파일은 삭제 대상에 포함되지 않는다. |

## 배포본 구분

아래 목록은 확인한 후보를 식별하기 위한 값이다. 정식 발행자 서명과 Apple 공증은 완료하지 않았다. 시작 화면과 검증 도구는 조립 스크립트의 독립된 원본과 대조한다. 외부에서 받은 검증 도구만으로 공급자를 신뢰하지 않는다.

| 대상 | SHA-256 |
|---|---|
| 통합 자료실 시작 화면 | `1132f93c84a9312f20efe59a6ff80c9aa576e4e667c19497b35f67af201e057a` |
| 통합 자료실 전달 목록 21개 | `15e71505cfa53bdac5b870bc947094d657967e83e8195ad268bf11e90a850ca4` |
| 버스 교수자 등록 ZIP | `67593447a06b9259af08a382251a1b00e81b0f0a287a8acadb3877d193a27a29` |
| 버스 학생용 ZIP | `db500d44bc7459ab3160a2198d41ddc41adc4332b6d7468d1d33621e4771cc2f` |
| 반복문 교수자 등록 ZIP | `11a216f8b4ccac36774ed85fe50b18796f231927135a7889bf6e73fe6c73c8ff` |
| 반복문 학생용 ZIP | `77472333010d0ca7f522dbd31ff817d3dde8a366a85d4203b865bbee91635404` |

## 조립과 재검사

[강의실과 편집기 시험](python-portable-classroom.md#재현하기)에서 `$out/delivery`와 `$out/author/samples`를 만든 터미널을 사용한다. `TERM_ROOM`은 [R10.23 교수자 자료실](../operations/python-term-delivery.md#r1023-교수자-자료실) 전체를 가리킨다. 서버를 직접 변경하지 않는다.

```sh
set -eu
umask 077
: "${TERM_ROOM:?R10.23 자료실 절대 경로}"
room="$out/course-room"
python3.12 -ISB scripts/build_python_course_room.py \
  --classroom "$out/delivery" --samples "$out/author/samples" \
  --term "$TERM_ROOM" --output "$room"
python3.12 -ISB scripts/build_python_course_room.py --check "$room"
python3.12 -B tests/isolated/check_python_course_room.py "$room" \
  --screens "$out/room-screens"
```

### Mac 앱과 실제 IDE

[준비 조건](../operations/instructor-mac.md#시연-전에-준비할-것)을 확인한다. 로컬에서 시험을 마친 Apple Silicon Mac 앱, 내장 IDE와 버스 문제에만 적용한다. 시험용 어댑터를 사용하며 기존 사용자 프로필과 학교 서버는 사용하지 않는다. 재실행할 때 새 출력 폴더를 선택한다.

```sh
python3.12 -IB tests/isolated/check_authored_mac.py --release R10.26 \
  --mac "$room/instructor/Autograde-Class-Mac-arm64.zip" \
  --instructor "$room/instructor/Autograde-Instructor-Bus.zip" \
  --student "$room/student/Autograde-Student-Bus.zip" \
  --out "$out/mac-rehearsal"
```

`report.json`의 `scores`, `previous`, `receipts_match`, `exports`, `seat_clean`과 `temporary_home_removed`를 확인한다. `ide-feedback.png`와 세 점수 화면도 함께 대조한다.

## 남은 인수 항목

실제 교수자의 독립 수행, 기관망과 학교 장비의 설치·복구·좌석 교대, Windows·Ubuntu 실기 시험은 별도로 수행한다. [구성요소 36건의 재배포 판단](python-portable-classroom.md#mac-앱-검토-기록), 발행자 서명, macOS 서명과 공증이 남았다. 서명 이후에는 서명된 원본으로 다시 조립하고 확인한다.
