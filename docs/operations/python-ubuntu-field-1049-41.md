# Python 수업 시연과 실습실 점검 · R10.49.41

[공유 IP의 429 문제에 대한 .42 수정 결과](python-shared-ip-1049-42.md)를 추가했습니다. 아래 Ubuntu 시험 자료와 측정값은 .41 기준입니다.

**교수자 미팅에는 교수자용 ZIP과 한 쪽 안내문을 준비하세요.** 첫 화면에서 비교 연산자를 바꾸고 Python을 직접 실행할 수 있습니다. 실제 성적 등록과 채점 서버 시험은 별도 절차입니다. 이 자료는 합성 학생으로 수업을 평가하기 위한 것이며 정답과 비공개 테스트가 들어 있습니다.

| 하려는 일 | 여는 파일 또는 화면 |
|---|---|
| 인터넷 없이 첫 과제 만들기 | 교수자용 `Autograde-Python-Teaching-Demo.zip`을 모두 풀고 Chrome에서 `START.html` 열기 |
| 한 쪽 안내문으로 설명하기 | `Autograde-Python-Faculty-R10.49.41.pdf` |
| 실제 임시 저장, 공식 제출과 채점 | [Mac 1.10](python-mac-faculty-110.md)의 시험 분반 또는 [기관 평가판](python-classroom-1049-41.md) |
| 실습실을 준비하는 전산 담당자 | 별도 Ubuntu 24.04 장비에서 `Autograde-Ubuntu-Field-R10.49.41.zip`과 함께 받은 `START.html` |
| 학생에게 과제 전달하기 | **수업용 파일 받기**에서 구분한 학생용 연습 HTML 또는 시작 ZIP만 전달 |

## 교수자에게 보여 줄 세 장면

1. **과제 만들기**에서 “70점 이상을 세는데 70점도 들어갈까요?”라고 묻습니다. [첫 화면](evidence/python-classroom-41/workshop-1366.png)에서 두 조건을 골라 보고 **Python 과제 만들기 → 채점 실행**을 누릅니다. 코드의 `>`를 `>=`로 고치면 `70 69 71`에서 1회가 2회로 바뀝니다. [재채점 화면](evidence/python-classroom-41/threshold-100.png)에서 현재 100점과 이전 최고 60점을 확인합니다.
2. **성적 공개**에서 공개 전후를 비교합니다. 미입력과 0점이 구별되고, 학생에게 본인 성적만 보이는지 확인합니다. 브라우저 예제는 실제 학생에게 점수를 공개하지 않습니다.
3. **동시 제출**에서 [첫 제출](evidence/python-classroom-41/first-results-1366.png)과 [재제출](evidence/python-classroom-41/results-1366.png)을 전환합니다. 답안을 접수한 뒤 점수가 보일 때까지 걸린 시간을 설명합니다. 접수가 확인된 학생은 다시 제출하지 않고 결과를 기다리면 됩니다.

[학생 실습 탭의 자전거 요금 문제까지 시연하기](python-teaching-demo.md) · [세 가지 과제를 만들고 학생 파일 받기](python-course-progression.md) · [오프라인 화면 시험](evidence/python-classroom-41/demo.json)

## 20명이 한꺼번에 제출하면

**채점 작업자 4개로 웹 제출 160건 모두 점수를 확인했습니다.** 같은 요청을 32회 다시 보냈을 때 중복 접수가 없었습니다. 표준판 두 번째 회차에서 첫 점수 조회가 **최장 31.654초** 걸려 예시 목표인 30초를 초과했습니다. 교수자용 인쇄물과 데모에는 표준판 두 회차 80건만 집계했습니다.

표의 값은 각 단계의 최장 시간이며 단위는 초입니다. 점수 조회는 웹 제출 요청 시점부터 학생 포털에서 해당 제출의 점수를 확인하기까지 측정해 접수 시간도 포함합니다.

| 서버 판 | 회차 | 첫 접수 | 첫 점수 조회 | 재접수 | 재제출 점수 조회 |
|---|---:|---:|---:|---:|---:|
| 표준판 | 1 | 1.721 | 28.738 | 1.740 | 28.754 |
| 표준판 | 2 | 1.633 | **31.654** | 1.971 | 29.011 |
| Google 연동판 | 1 | 1.728 | 28.761 | 1.791 | 28.819 |
| Google 연동판 | 2 | 1.635 | 28.664 | 1.730 | 28.759 |

Ubuntu 24.04.5 ARM64 가상 머신, 8 vCPU, 메모리 8 GiB, Python 3.12.3 조건입니다. 회차마다 새 디스크에서 부팅해 두 판을 차례로 신규 설치했습니다. 판별로 20명이 두 번씩 제출했으며 10명은 점수가 상승하고 10명은 하락했습니다. 이전 최고점, 코드 복원, 피드백, 최신·최고 기준의 내보내기, 다른 학생 자료 접근 거부와 로그아웃을 확인했습니다. 교내망, 브라우저 렌더링, IDE 제출, 실제 Google OAuth 동의와 Classroom 연결은 측정에 포함하지 않았습니다.

[두 회차 원본](../../scripts/distribution_inputs/classroom-4941) · [집계 및 설치본 대조](evidence/python-classroom-41/check.json) · [측정용과 최종 ZIP의 실행 파일 비교](evidence/python-classroom-41/runtime-compare.json) · [이전 .40](python-ubuntu-field-1049-40.md)

### 작업자 8개로 다시 측정한 결과

최종 ZIP으로 같은 사양의 새 가상 머신을 한 번 더 부팅했습니다. 두 판에서 제출한 80건 모두 점수를 조회했습니다. 이 추가 회차의 최장 시간은 **26.060초**였습니다. 위 두 회차와 인쇄물에는 합산하지 않았습니다.

| 서버 판 | 첫 접수 | 첫 점수 조회 | 재접수 | 재제출 점수 조회 |
|---|---:|---:|---:|---:|
| [표준판](evidence/python-classroom-41/additional-8-standard.json) | 2.030 | 26.054 | 2.032 | 26.055 |
| [Google 연동판](evidence/python-classroom-41/additional-8-google.json) | 1.974 | 26.002 | 2.041 | 26.060 |

작업자 8개는 이 시험에서 30초 목표를 충족했습니다. 한 회차만으로 적정 수량을 확정할 수 없습니다. 실제 장비의 CPU·메모리 여유와 수업용 과제에 맞춰 두 설정을 번갈아 재측정한 뒤 정하세요.

## 학생이 자리나 창을 바꾸면

Mac에서 같은 표준판 서버 설치본에 Nginx와 Next.js를 연결해 별도로 시험했습니다. 서로 다른 학생 20명이 각자 32 KiB의 코드를 저장하고 두 창에서 같은 버전을 동시에 수정했습니다. **40건 중 학생별 한 건씩 20건만 반영**되고 나머지는 충돌로 거부됐습니다. 다시 로그인한 20명 모두 자기 저장본을 정확히 복원했습니다. 다른 학생의 임시본과 오래된 삭제 요청은 거부됐습니다. 이 과정에서 공식 접수는 0건이었습니다.

**공유 IP 제한**도 확인했습니다. 한 IP에서 임시본 요청 140건 직후 정리 요청 60건을 연속으로 실행하는 시험에서 상태 조회가 HTTP 429로 중단됐습니다. 두 단계 사이에 6초를 둔 별도 시험은 재시도 없이 끝났고 남은 임시본은 0건이었습니다. 두 시험의 결과를 합산하지 않았습니다. 6초는 이 시험의 간격이며 학교에 권장하는 고정 대기 시간이 아닙니다.

실습실에서 저장 실패가 뜨면 코드를 닫지 말고 저장 시각부터 확인하세요. 같은 요청을 여러 창에서 반복하지 마세요. 담당자는 공용 IP로 나가는 좌석 수, Nginx의 경로별 요청 제한과 같은 시각의 429 응답을 대조한 뒤 실제 자리 교대로 다시 확인합니다. 다른 학생의 자료가 보이면 실습을 중지합니다.

[저장·충돌·복원·삭제 시험](evidence/python-classroom-41/practice-room.json) · [간격 없이 정리한 실패 기록](evidence/python-classroom-41/practice-room-burst.json) · [시험 코드](../../tests/isolated/check_practice_room_load.py)

## 실습실에서 확인할 순서

1. **별도 Ubuntu 시험 장비를 준비합니다.** 일반 운영 담당자 계정으로 Python 3.12와 venv, Node.js 24.15 이상 24.x 또는 26.x 정식판, npm, Git, OpenSSL, Nginx, unzip, 로컬 Docker와 containerd 이미지 저장소를 준비합니다. 18080·18081·18082 포트를 비웁니다. 이 절차는 운영 서버에 설치하거나 학교의 기존 설정을 바꾸지 않습니다.
2. **받은 ZIP을 확인합니다.** 별도로 신뢰할 수 있는 경로로 받은 SHA-256과 대조합니다. 최상위 `START.html`에서 서버 판과 작업자 수를 선택하고 확인 명령을 복사합니다. 전체 압축을 푼 경우 안쪽 안내를 사용합니다. 처음에는 채점 이미지를 등록합니다. 등록된 이미지는 시험 종료 후에도 로컬 Docker에 남습니다. 장비 점검 후에도 터미널을 열어 두고 **모의 수업 통과**와 결과 경로를 확인합니다.
3. **모의 수업 결과 열기**에서 해당 실행의 `report.json`을 선택합니다. [점수 조회와 접수 시간](evidence/python-classroom-41/trial-1280.png)을 확인하고, 같은 장비에서 작업자 수를 바꿔 한 번 더 시험합니다. [다른 작업자 수의 기록과 비교](evidence/python-classroom-41/compare-1280.png)할 때 서버 판, CPU 종류, Ubuntu와 Python 버전이 일치해야 합니다. 실제 같은 PC인지, 두 시험 모두 다른 부하가 없었는지는 담당자가 확인합니다. 파일은 브라우저에서 읽고 사람의 점검 항목은 자동으로 통과시키지 않습니다.
4. **두 좌석 점검**은 따로 실행 중인 시험 분반에서 진행합니다. 모의 수업용 서버는 측정 후 종료됩니다. 서로 다른 모의 계정의 활성화와 로그인, A의 자동 저장, 두 좌석의 로그아웃과 교대, B의 화면에 A의 코드가 없는지 확인합니다. A가 다시 로그인한 뒤 서버 임시본을 불러옵니다. 새 창에서는 자동 저장을 다시 선택해야 합니다.
5. **정식 제출과 성적 공개**를 시험합니다. 점수가 낮아진 재제출도 만들어 이전 최고점과 비교합니다. 분반 복사와 미리보기 이후 변경된 성적의 공개 차단, 내보낸 파일 정리, 별도 서버에서의 백업 복원을 확인합니다. Google 연동판은 [기관별 설정](google-classroom.md)에서 허용·차단한 기능을 실제 시험 계정으로 대조합니다.
6. **점검표를 저장합니다.** [모바일의 문제 표시](evidence/python-classroom-41/field-320-dark.png)와 [데스크톱의 선택 예시](evidence/python-classroom-41/field-1280-light.png)는 화면 시험용 값입니다. 문제가 있으면 조치한 후 재점검합니다. 서버 측정용 `report.json`과 사람이 작성한 점검표 JSON은 별도 파일입니다.

## 전달과 다시 만들기

**현재 판정은 교수자 내부 시연 가능입니다.** Ubuntu x86-64는 에뮬레이션한 Ubuntu 24.04 환경에서 두 판의 파일 검증과 잘못된 조합 거절만 확인했습니다. 실제 x86-64 장비에서 채점, 학교망과 좌석 교대, 기관 백업 복원과 운영 승인, 정식 서명·공증과 재배포 고지 검토가 남았습니다. [출시 점검표](commercial-readiness.md)와 [소스 복원 범위](python-source-1049-41.md)를 확인하세요.

| 평가본 | SHA-256 |
|---|---|
| 교수자용 ZIP | `c80ded97a6440232efbc910942173af130c29601fe7307473be2c6f2ce2b4319` |
| Ubuntu 현장 시험 ZIP | `8249b0dbf198b3a0d7807b814c0716e6f09763e68467e58258e87ec9d4f9aa8e` |
| 기관 설치 ZIP | `1eabfec5b0dde08b0589fb272d1966b3d3a64e8707af240d6837fe09616b71ac` |

아래 명령은 로컬 검증 작업 폴더의 저장소 루트에서 Bash로 실행합니다. 이전 .40 현장 ZIP, 이번 .41 서버 두 판, 교수자·학생 예제와 기관 설치 ZIP이 `../output`에 필요합니다. 첫 검사는 기존 전달본을 검사합니다. 이후에는 새 폴더에 다시 만듭니다.

```bash
set -eu
q="$PWD/.cache/asgi-acceptance/bin/python"
pin=8249b0dbf198b3a0d7807b814c0716e6f09763e68467e58258e87ec9d4f9aa8e
"$q" -IB tests/isolated/check_draft_delivery.py --field-pin "$pin"
dest=$(mktemp -d "$PWD/build/teaching-41.XXXXXX")
current=scripts/distribution_inputs/classroom-4941
prior=scripts/distribution_inputs/classroom-4940
now=(--records "$current/trial41" --records "$current/repeat41")
old=(--baseline "$prior/trial40" --baseline "$prior/repeat40")
"$q" -IB scripts/build_draft_room.py \
  --source ../output/Autograde-Ubuntu-Field-R10.49.40/Autograde-Ubuntu-Field-R10.49.40.zip \
  --server ../output/Autograde-Python-Institution-R10.49.41/server --output "$dest/field" \
  "${now[@]}" "${old[@]}"
"$q" -IB scripts/build_teaching_demo.py --target 41 --inputs ../output --output "$dest/faculty" \
  "${now[@]}" "${old[@]}"
"$q" -IB scripts/build_faculty_brief.py --target 41 --output "$dest/print" "${now[@]}"
"$q" -IB tests/isolated/check_draft_delivery.py --field-pin "$pin" --field "$dest/field" \
  --faculty "$dest/faculty" --brief "$dest/print"
"$q" -IB tests/isolated/check_ubuntu_room.py --folder "$dest/field" \
  --draft-screens "$dest/ubuntu" "${now[@]}" "${old[@]}"
"$q" -IB tests/isolated/check_field_desk.py --target 41 --folder "$dest/field" --screens "$dest/desk"
mkdir -p "$dest/eight/"{standard,google}
for edition in standard google; do
  cp "docs/operations/evidence/python-classroom-41/additional-8-$edition.json" "$dest/eight/$edition/report.json"
done
"$q" -IB tests/isolated/check_draft_trial_link.py --eight "$dest/eight" --folder "$dest/field" \
  --screens "$dest/compare" "${now[@]}"
"$q" -IB tests/isolated/check_teaching_demo.py "$dest/faculty/Autograde-Python-Teaching-Demo" \
  "$dest/demo" --target 41 "${now[@]}" "${old[@]}"
```
