# Python 시연과 기관 검수 자료

## R10.49.17 · 수업 체험과 실습실 설치

**다른 PC에서 교수님께 시연만 할 때**는 [휴대용 시연 ZIP](python-institution-evidence-17.md) 하나를 가져가세요. 파일명은 `Autograde-Python-Travel-R10.49.17-Instructor-Only.zip`입니다. 압축을 모두 풀고 Chrome에서 **START.html → 3분 수업 체험 열기**를 선택합니다. 교수자용 체험과 학생에게 전달할 연습 ZIP을 구분하며 과제 등록용 파일은 포함하지 않습니다.

시연 PC에서 진행자가 사용할 때는 [시연 첫 화면](python-institution-evidence-17.md)에서 수업 체험, 발표 순서, 교수자 직접 실습 기록, 기관 검토를 엽니다. 배포 전에는 [수령 파일 검증](python-feedback-receipt.md)에서 파일과 역할을 확인합니다.

**과제 등록까지 진행할 교수자**에게는 **Autograde-Python-Demo-R10.49.17-Instructor-Only.zip**을 전달합니다. 새 폴더에 압축을 풀고 Chrome에서 **START.html**을 여세요. 인터넷 연결, 수업 계정, Python 설치 없이 체험할 수 있습니다. 정답과 비공개 테스트가 포함되므로 교수자 전용으로 보관하세요.

1. **3분 수업 체험 시작**을 선택합니다. 30분까지 무료이고 이후 10분당 500원인 자전거 대여료 과제입니다. 초과 시간이 1분이면 첫 500원이 붙습니다. 오답 지도에서 테스트 3을 열고 31분에 0원을 출력한 학생 세 명 중 A와 B에게만 힌트를 공개하세요.
2. **학생 A → 확인했어요 → 예제로 실행 → 두 예제 실행**을 누릅니다. 40분과 41분에 모두 500원을 출력합니다. 창을 닫고 **한 줄 수정 적용**을 누른 뒤 다시 실행하면 500원과 1,000원으로 달라집니다. 이때 점수는 여전히 60점입니다.
3. **모의 재제출 → 피드백 이후 변화 보기**를 열어 A의 100점과 이전 최고 60점, 코드의 달라진 줄을 확인합니다. 재제출 대기에는 B만 남고 C는 힌트를 받지 못했습니다. 체험 탭을 닫으면 기록이 사라집니다.
4. 원래 탭의 **수업 화면 9장 보기**로 실제 서버를 사용한 모의 수업을 확인합니다. 교수자와 학생이 다른 기기에서 진행하는 시연은 [기관 시험 분반 5단계](python-r1049-17.md)를 따릅니다. 서버에서 학생이 연습 결과를 확인한 뒤 공식 제출하면 채점 기록이 만들어집니다.

| 전달 대상 | 전달할 파일 | 용도 |
| --- | --- | --- |
| 학생 | `faculty/student/Autograde-Student-Bicycle.zip` | 브라우저에서 연습하는 학생용 파일 |
| 교수자 | `Autograde-Python-Demo-R10.49.17-Instructor-Only.zip` | 모의 수업과 과제 편집 |
| 교수자 | `faculty/instructor-only/Autograde-Instructor-Bicycle.zip` | 시험 분반의 **과제 관리 → 이전 과제 가져오기**에서 등록 |
| 전산 담당자 | `operations/Autograde-Python-Institution-R10.49.17.zip` 및 같은 폴더의 점검 도구 | [설치, 갱신, 백업, 복원](python-r1049-17.md) |
| 실습실 담당자 | `room/Autograde-Field-R10.49.17.zip` | 실제 좌석과 네트워크 점검 |

**잘못된 파일 전달 방지**를 위해 기관 폴더의 **START.html → 학생에게 보낼 ZIP 확인하기**를 엽니다. 6종의 ZIP을 이름과 관계없이 내용으로 구분합니다. 교수자 시연 ZIP을 선택했으면 **학생용 ZIP 저장**을 눌러 연습 파일만 따로 저장하세요. 새로 만든 과제는 학생 미리보기에서 별도로 확인합니다.

### R10.49.17 검수 기준

| 대상 | SHA-256 |
| --- | --- |
| 교수자 전용 ZIP | `cde7890060757219b7fb5e05b6bc49763d1c8ebe753b0c85d2973a8760ed021e` |
| 학생용 연습 ZIP | `4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693` |
| 기관 설치 ZIP | `99da77a19a9dd241ef174596b011587aec7e2e6cc939ca5ab0e9e20d22f6d62b` |
| 기관 폴더의 SHA256SUMS | `f605f28e267cd94a874359b34d2399b7f36ec06d9c45da43aa76de04c249a620` |

파일 대조용 값입니다. 별도 경로로 받은 신뢰할 수 있는 값과 비교하세요. R10.49.16용 서명과 검수 문서는 이전 버전에만 적용합니다. [검증 범위와 판매 전 남은 작업](commercial-readiness.md)을 확인하세요.

개발팀은 Python 3.12와 Playwright, Chrome이 있는 시험 장비에서 다음 단계로 재검사합니다. 수업 기록을 바꾸지 않고 로컬 파일만 엽니다.

```bash
set -eu
umask 077
kit="$(cd ../output/Autograde-Python-Classroom-R10.49.17 && pwd -P)"
work="$(mktemp -d)"
python3.12 -IB tests/isolated/check_feedback_delivery.py --guided \
  --root "$kit" --screenshots "$work/start"
python3.12 -IB tests/isolated/check_feedback_audience.py --release R10.49.17 \
  --root "$kit" --handoff "$kit" --screenshots "$work/files"
python3.12 -IB tests/isolated/check_feedback_workshop.py --page "$kit/faculty/workshop.html" \
  --sha256 46bc9cfef775ab5e262d3d0626608701c8064b6092633969f8712f1c56d92195 \
  --screenshots "$work/workshop"
```

## R10.49.16 · 교수자 시연

**시연에서 직접 힌트를 보내려면** [교수자용 Python 수업 체험 HTML](python-feedback-workshop.md)을 먼저 여세요. 인터넷과 Docker 없이 세 학생의 화면을 오가며 코드를 고치고 다시 제출할 수 있습니다. 아래 ZIP에는 과제 제작 도구와 수업 화면 예시가 들어 있습니다. 수업 체험 HTML은 별도 파일입니다.

**교수자 전용 ZIP**을 새 폴더에 모두 풀고 Chrome에서 **START.html**을 여세요. 인터넷과 수업 계정이 없어도 됩니다. 압축을 푼 폴더 전체를 학생에게 보내면 정답과 비공개 테스트가 노출됩니다.

1. **Python 모의 채점 시작**을 열고 **모의 제출**을 누릅니다. 31분을 빌렸는데 0원이 나온 이유를 먼저 이야기해 보세요. 기본 30분을 넘긴 첫 1분도 500원입니다. 5개 중 3개를 통과해 60점입니다.
2. **한 줄 수정 적용 → 다시 모의 제출 → 점수와 코드 비교하기**를 엽니다. 100점과 이전 최고 60점이 함께 보입니다. 40분과 41분의 요금이 다른 이유를 코드에서 찾습니다.
3. 시작 탭으로 돌아와 **수업 화면 7장 보기**를 엽니다. 세 명이 같은 문제를 틀렸고 A와 B에게만 교수자가 힌트를 보냈습니다. A는 테스트 3·4를 고쳤고 B는 재제출 대기입니다. C에게는 힌트가 보이지 않습니다.
4. 직접 힌트를 보내려면 [임시 수업 진행 순서](python-feedback-rehearsal.md) 또는 [기관용 시험 분반](python-r1049-16.md)을 사용합니다. **제출·채점 현황 → 과제 선택 → 피드백 이후 변화**에서 확인 응답과 재제출을 구분합니다. 점수 차이는 의견을 남긴 답안과 이후 최신 답안의 차이입니다. 이 수치만으로 피드백의 효과를 단정하지 않습니다.

학생에게는 **Autograde-Student-Bicycle.zip**만 전달합니다. [역할별 파일과 발행자 서명 확인](python-feedback-receipt.md)에서 받은 파일을 대조하세요. 교수자 ZIP에서 학생용만 꺼낼 때는 [기관 검토 자료 2판의 배포 파일 확인](python-institution-evidence-16.md)을 사용합니다. 시연 화면에서 실명과 실제 제출물을 열지 마세요.

### R10.49.16 검수 기준

| 대상 | SHA-256 |
| --- | --- |
| 교수자 전용 ZIP | `891210769896e92b80dd6b6c9d797b1b7bdb50dd22ce32772d3407549138f935` |
| 학생용 연습 ZIP | `4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693` |
| 기관 설치 ZIP | `6dcd92537f6fbd8427849d9e50995ab0c910f1791040f77e78cc9ef20b4c0a59` |
| 기관 폴더의 SHA256SUMS | `e59e5a654a44dc0e0e634b0b50ac98005dff7d93e294b5b9c4b9cb75e76ce3c8` |
| 기관 구성 명세 ZIP 1판 | `2d9b6cedce645df39f98f3ca5098dbf0d326a064ea385c8358287f641a4a50b9` |
| 기관 구성 명세 ZIP 2판 | `0a0358a447b999d13c18084794d662360bda09e602022aafb10f29ab341af828` |

아래는 개발팀의 재검사 절차입니다. Python 3.12와 Playwright, Chrome을 준비하고 저장소 최상위에서 실행합니다. `kits`에는 [모의 수업 준비](python-r1049-16.md)를 마친 기관용 ZIP의 압축 해제 경로를 넣습니다. 운영 서버에서는 실행하지 마세요.

```bash
set -eu
umask 077
out="$(cd ../output && pwd -P)"
kit="$out/Autograde-Python-Classroom-R10.49.16"
review="$out/Autograde-Python-R10.49.16-components"
kits=/path/to/extracted-kits
work="$(mktemp -d "$PWD/build/review16.XXXXXXXX")"
python3.12 -IB scripts/build_feedback_check.py --release R10.49.16 --output "$work/Feedback-Check.pyz"
cmp "$work/Feedback-Check.pyz" "$kit/operations/Feedback-Check.pyz"
for ed in standard google
do
  python3.12 -ISB "$work/Feedback-Check.pyz" --root "$kits" --edition "$ed" --verify-only
  python3.12 -ISB "$work/Feedback-Check.pyz" --root "$kits" --edition "$ed" --run \
    --report "$work/$ed.json"
done
python3.12 -IB scripts/build_feedback_delivery.py --release R10.49.16 \
  --components "$kit" --faculty "$kit/faculty" \
  --walkthrough "$out/Autograde-Python-Followup-Mac/수업 시연 안내.html" \
  --standard "$work/standard.json" --google "$work/google.json" --output "$work/delivery"
python3.12 -B tests/isolated/check_feedback_delivery.py --followup \
  --root "$work/delivery" --screenshots "$work/screens"
python3.12 -B tests/isolated/check_feedback_audience.py --release R10.49.16 \
  --root "$review" --handoff "$kit" --screenshots "$work/recipient"
python3.12 -B tests/isolated/check_feedback_review.py --root "$review" --screenshots "$work/review"
```

각 판의 검사기는 모의 학생 20명의 확인 응답, 재제출, 점수 상승, 코드 비교와 권한 분리를 검사합니다. 실패 시 JSON의 `failed_stage`와 `guidance`를 확인합니다. 예를 들어 `access`는 피드백 열람 범위와 교수자 전용 화면의 접근 제어를 점검하는 단계입니다. 재검사 시각이 다르면 해시도 바뀌므로 새 결과는 원본과 별도로 보관하세요.

## R10.49.15 · 이전 평가판

## 교수자에게 보여 줄 순서

`Autograde-Python-Demo-R10.49.15-Instructor-Only.zip`을 교수자 전용 위치에 모두 풉니다. **START.html**을 Chrome에서 열고 **Python 모의 채점 시작**을 선택합니다. 인터넷, 수업 계정과 별도 Python 설치가 필요 없습니다. 정답과 비공개 채점 자료가 포함됩니다.

1. **모의 제출**을 누릅니다. 31분 대여 요금에서 기대값은 500원이고 실제 출력은 0원입니다. 다섯 항목 중 세 항목을 통과해 60점입니다.
2. **한 줄 수정 적용 → 다시 모의 제출**을 누릅니다. 이번 점수 100점, 이전 최고 60점과 40점 상승을 확인합니다. **점수와 코드 비교하기**에서 10분 미만의 잔여 시간도 한 구간으로 계산하는 변경을 살펴봅니다.
3. 원래 탭으로 돌아와 **수업 화면 5장 보기**를 엽니다. 세 명의 모의 학생 중 두 명에게 공통 피드백을 보내고 다른 학생의 결과와 비교한 장면입니다. 실제 응답을 주고받으려면 [Mac 시연](python-feedback-rehearsal.md) 또는 [기관 시험 분반](python-r1049-15.md)을 사용합니다.
4. 학생에게 줄 자료는 `faculty/student/Autograde-Student-Bicycle.zip`만 선택합니다. 브라우저 연습과 모의 제출은 정식 성적에 포함되지 않습니다.

## 제작 및 재검사

이 절차는 개발 담당자가 이미 검수한 수업 자료와 새 시험 결과를 조합할 때 사용합니다. 기관에는 완성된 폴더를 전달합니다. 실제 수업과 별도의 일반 사용자 시험 장비에서 진행합니다.

- `parts`는 기관용 ZIP과 Ubuntu·수업 점검 도구가 있는 `operations/`, 실습실 점검 ZIP이 있는 `room/`의 상위 폴더입니다.
- `kits`는 [설치 안내](python-r1049-15.md)에 따라 기관 ZIP을 풀어 파일을 대조하고 로컬 Docker 채점기를 준비한 경로입니다. 포트 18080~18082가 비어 있어야 합니다.
- `faculty`는 검수된 R10.49.14의 동일 자전거 과제와 오프라인 편집기가 있는 `faculty/`입니다. `screens`는 모의 학생으로 촬영한 원본 `수업 시연 안내.html`입니다. 사진, 교과목과 사용자 정보가 포함될 수 있는 임의의 화면 캡처는 받지 않습니다.
- `work`는 쓰기 가능한 새 전용 경로입니다. 이 절차는 자동 업데이트나 기존 설치를 덮어쓰지 않습니다.

저장소 루트에서 아래 경로를 실제 위치로 바꾼 뒤 실행합니다. Python 3.12, Chrome과 Playwright를 사용합니다. 검사에 실패하면 해당 단계를 확인하고 새 결과 파일을 생성하세요.

```bash
set -eu
umask 077
parts=/path/to/components
kits=/path/to/extracted-kits
faculty=/path/to/reviewed/faculty
screens="/path/to/수업 시연 안내.html"
work=$(mktemp -d "$PWD/build/review15.XXXXXXXX")
python3.12 -IB scripts/build_feedback_check.py --output "$work/Feedback-Check.pyz"
for ed in standard google
do
  python3.12 -ISB "$work/Feedback-Check.pyz" --root "$kits" --edition "$ed" --verify-only
  python3.12 -ISB "$work/Feedback-Check.pyz" --root "$kits" --edition "$ed" --run \
    --report "$work/$ed.json"
done
python3.12 -IB scripts/build_feedback_delivery.py --components "$parts" --faculty "$faculty" \
  --walkthrough "$screens" --standard "$work/standard.json" --google "$work/google.json" \
  --output "$work/delivery"
python3.12 -B tests/isolated/check_feedback_delivery.py --root "$work/delivery" \
  --screenshots "$work/screens"
```

제작 도구는 검수한 원본의 해시와 검사기, 두 설치판, 채점 이미지와 시험 수치를 대조합니다. 검사 결과 JSON의 형식과 수치가 맞아도 발신자까지 인증하지는 않습니다. 전달할 때는 SHA256SUMS의 SHA-256을 신뢰할 수 있는 다른 경로로 함께 제공합니다.

| 검수 대상 | 이 버전의 SHA-256 |
| --- | --- |
| 교수자 시연 ZIP | `59b2127d044cc0d612d3258325219ec060ed207221ba7160afff2db57b900bbd` |
| 기관 설치 ZIP | `e98f58b706138c4d56ad8f2a3d37572fc16d6d757ab5fbc86464075cf37b4573` |
| 공통 피드백 검사기 | `cc3ecef42b093759d7e0761c29653db455e58097ecf174b16926fdfc92f20f01` |

## 확인 범위

Apple Silicon Mac과 로컬 Linux Docker에서 각 설치판의 20명 모의 시험을 실행했습니다. 포트가 사용 중이면 기존 서비스에 영향을 주지 않고 중단했습니다. 표준판의 임시 웹·채점 서버가 실행된 시점에 검사기를 중단했을 때 중단 상태를 기록하고 시험 폴더를 제거했으며 세 포트를 다시 사용할 수 있었습니다.

오프라인 Chrome에서 기관 폴더와 새로 압축을 푼 교수자용 ZIP을 각각 시험했습니다. 두 테마와 화면 폭 320, 375, 768, 1366픽셀에서 확인했습니다. 기관 폴더에서 다른 판의 결과, 중복 필드, 검사기 불일치, 수신자 부족, 파일 대조만 수행한 경우 등 11가지 입력을 통과로 표시하지 않았습니다.

[출시 준비 현황](commercial-readiness.md)에서 실제 실습실과 기관별로 남은 검증을 확인하세요.

## 전산·구매 담당자용 별도 자료

[기관 검토 자료](python-institution-review-15.md)는 23개 파일로 구성된 공식 평가본의 SHA256SUMS가 `e9f18202f0a6ea0c19a6b7f6a181234d1d53f95ac0f0ccd8766d6a39a0b163ad`일 때만 생성됩니다. 기관 현장의 새 시험 기록에는 다른 시각이 들어갑니다. 현장 기록은 새 폴더에 두고 원본의 `checks/`를 교체하지 마세요. 다른 전달본은 별도로 대조한 뒤 새 검토 대상을 등록합니다.

`Autograde-Python-R10.49.15-components.zip`의 SHA-256은 `fc3497f04e5f4f06d11138cc804977732daa6771f70fa3706b9c135c07257655`입니다. 압축을 푼 폴더와 같은 위치에 ZIP을 보관합니다. 네 개의 설치 의존성 ZIP과 검토 묶음에 포함된 보충 자료로 재검사합니다. 저장소 최상위에서 Python 3.12로 실행하세요.

```bash
set -eu
umask 077
out="$(cd ../output && pwd -P)"
kit="$out/Autograde-Python-Classroom-R10.49.15"
review="$out/Autograde-Python-R10.49.15-components"
base="$(mktemp -d)"
work="$(cd "$base" && pwd -P)"
mkdir "$work/babel" "$work/browser"
cp "$review/babel/babel-inputs.json" "$review/babel/"*.txt "$work/babel/"
cp "$review/browser/source-trees.json" "$work/browser/source-trees.json"
cp "$review/browser/reference-r10.49.7.json" "$work/browser/source-review.json"
python3.12 -ISB scripts/build_institution_review.py --release R10.49.15 \
  --handoff "$kit" --offline "$out/python-offline-1049-3" --supplements "$review/sources" \
  --babel "$work/babel" --browser-sources "$work/browser" --bundle --check "$review.zip"
```

기존 파일과 비교하는 대신 별도 복사본을 만들 때는 마지막 인자를 `--output "$work/verified.zip"`으로 바꿉니다. 재검사 후에는 `$work` 아래의 임시 검토 자료만 정리하세요. 명세 검증은 jsonschema가 설치된 개발 환경에서, 화면 검증은 Chrome과 Playwright가 설치된 개발 환경에서 실행합니다. `schemas`는 저장소의 `scripts/check_mac_trial_sbom.py`가 검증하는 세 개의 CycloneDX 스키마 파일이 있는 폴더입니다.

```bash
python3.12 -B tests/isolated/check_institution_inventory.py "$review" "$schemas"
python3.12 -B tests/isolated/check_feedback_review.py --root "$review" --screenshots "$work/review"
python3.12 -B tests/isolated/check_feedback_audience.py --root "$review" --handoff "$kit" --screenshots "$work/recipient"
```
