# Python 기관 평가판 전달 절차

R10.49.11은 새 시험 분반에서 확인하는 설치본입니다. [시연과 자료 배포](python-handoff-1049-11.md) 및 [시험 서버 준비](python-r1049-11.md)를 먼저 확인합니다.

## 교수자 리허설 검증

[리허설용 ZIP](python-rehearsal.md)은 새 파일입니다. 기존 평가판과 교수자·학생용 원본의 체크섬은 바뀌지 않습니다. 새 ZIP의 SHA-256은 `4cb6e2d309bab01e46e1949747e1802fd419bed4767ac6b61ac8eb3f81f2cf50`입니다. 새 ZIP만 교수자에게 보내고 원본 과제 ZIP과 학생용 파일을 혼동하지 않도록 안내합니다.

개발팀은 저장소 최상위에서 Python 3.12로 실행합니다. 제작과 원본 대조에는 표준 라이브러리를 사용합니다. 브라우저 시험에는 Chrome과 Playwright가 필요하고, 채점 대조에는 별도 시험 장비의 pytest, 서버 의존성과 R10.49.11 Linux arm64 채점 이미지가 필요합니다.

```sh
out="$(cd ../output && pwd -P)"
source_dir="$out/Autograde-Python-R10.49.11"
trial="$out/Autograde-Python-Instructor-Rehearsal"
# 새로 만들 때만 실행합니다. 기존 전달본은 --check로 검사합니다.
python3.12 -ISB scripts/build_python_rehearsal.py --classroom "$source_dir" --output "$trial"
python3.12 -ISB scripts/build_python_rehearsal.py --classroom "$source_dir" --check "$trial"
python3.12 -IB tests/isolated/check_rehearsal_reader.py "$source_dir"
python3.12 -IB tests/isolated/check_rehearsal_bank.py "$trial/instructor-only/START.html"
python3.12 -IB tests/isolated/check_python_rehearsal.py "$source_dir" "$trial" "$(mktemp -d)/screens"
python3.12 -IB tests/isolated/check_rehearsal_assignment.py "$source_dir" "$trial"
```

마지막 검사는 검증한 덧셈 예제를 70점과 30점으로 다시 배점하고 편집기에서 저장한 교수자 ZIP의 지문을 확인합니다. 학생 연습 파일의 공개 범위를 확인하고 동일한 교수자 ZIP으로 리허설과 임시 SQLite의 시험 초안을 각각 검사합니다. 도커 이미지는 로컬에 미리 준비돼 있어야 합니다. 기존 수업 DB, 인증 정보, 학생 제출물은 사용하지 않습니다.

## 전산·구매 담당자 검토

[구성 명세와 고지 검토](python-institution-review.md)는 전산·구매 담당자용 별도 묶음입니다. 평가판 38개 파일의 폴더 밖에 둡니다. 학생용 파일과 교수자 시연 ZIP은 바뀌지 않습니다.

| 대상 | SHA-256 |
| --- | --- |
| `Autograde-Python-R10.49.11-components.zip` | `9a17ad1672f1b2b2dcaf3305bbaea6b8f8f99b75ab996c70f001ddfc72fe708e` |
| 검토 묶음 안의 `SHA256SUMS` | `745051d3011b98534ac582a05423b5669e142fa26700ba4b0ef17559306798e4` |

재생성 검증 후 개발팀은 아래 두 검사로 화면과 출력물 간 일치 여부를 확인합니다. 첫 검사는 jsonschema와 로컬 CycloneDX 1.6 스키마 3개가 필요합니다. 두 번째 검사는 Playwright와 Chrome을 사용합니다. 각 검사에 필요한 Python 환경에서 실행합니다.

```sh
review="$(cd ../output/Autograde-Python-R10.49.11-components && pwd -P)"
python3.12 -B tests/isolated/check_institution_inventory.py "$review" "$SCHEMA_DIR"
python3.12 -B tests/isolated/check_institution_review.py "$review" "$(mktemp -d)/screens"
```

`SCHEMA_DIR`에는 `bom-1.6.schema.json`, `jsf-0.82.schema.json`, `spdx.schema.json`이 있는 실제 경로를 지정합니다. 검사기가 파일 지문을 확인합니다. 이 검사는 배포 조건 승인이나 운영 장비의 설치 명세를 대신하지 않습니다.

## 받은 파일 확인

**최상위 SHA256SUMS 파일의 SHA-256**은 `a0e398ca79718ecc0f5cb8cfa8f26dcc1c7e3f712e842135e585355b926b553d`입니다. 신뢰할 수 있는 별도 경로에서 검증값을 확인한 뒤 38개 파일을 대조합니다. 이 검사는 파일의 변경과 누락을 확인합니다. 배포자 서명은 별도입니다.

| 전달 대상 | 경로 | SHA-256 |
| --- | --- | --- |
| 교수자 | Autograde-Python-Instructor-Only.zip | `f32295a86678cf7d4a59fdb45e3f779b028fabeb2b42ed6a8eb1090a73968668` |
| 학생 | student/Autograde-Student-Decimal.zip | `75ef3a22956715cfe16fb3bd998c21cb52dc078ccd7259d9f31ff234bf031498` |
| 학생 | student/Autograde-Student-Cafe.zip | `ee06afda3a0969223b5b735f0f49b23f02aa47edeed52113818d1bc6558c3e5a` |
| 전산 담당자 | operations/Autograde-Python-Institution-R10.49.11.zip | `72b8c04a1135c7e122524ac5a122ee4ea4cd3c5ff995943a43e38158450d6ea7` |
| 전산 담당자 | operations/Autograde-Ubuntu.pyz | `3037f331ef0f377c1c24ed79e7cd43ca21fa38557e6bd7b04007becf43105bfe` |
| 실습실 담당자 | room/Autograde-Field-R10.49.11.zip | `99811055d6694dba3eb987bb2f571c0ba48e0700e330e7c62d51714a6040b35d` |

학생용 ZIP은 각각 HTML만 한 개 포함합니다. 카페 미리보기와 카페 ZIP 안의 HTML은 동일합니다. 학생에게 폴더 전체를 공유하지 마세요. 미제출 답안이 저장된 PC에서는 다음 좌석 사용자를 위해 다운로드와 휴지통을 정리합니다.

## 개발팀이 전달본을 다시 만들 때

Mac 또는 Linux에서 Python 3.12를 사용합니다. 이 절차는 승인 대상으로 정한 입력 일곱 개로 전달 폴더를 조립합니다. 임의의 새 설치본을 검토 없이 승인하지 않습니다. 이미 기관에 전달한 버전을 재현하려면 깨끗한 원본 사본에서 아래처럼 일곱 개를 가져옵니다. 작업 폴더는 매번 새로 만듭니다.

```bash
set -eu
original="$(cd ../output/Autograde-Python-R10.49.11 && pwd -P)"
work="$(mktemp -d)"
work="$(cd "$work" && pwd -P)"
mkdir "$work/input"
cp "$original/Autograde-Python-Instructor-Only.zip" \
   "$original/instructor-only/Autograde-Cafe-Transfer-Trial-Instructor-Only.zip" \
   "$original/student/Autograde-Student-Decimal.zip" \
   "$original/preview/Autograde-Cafe.html" \
   "$original/operations/Autograde-Python-Institution-R10.49.11.zip" \
   "$original/operations/Autograde-Ubuntu.pyz" \
   "$original/room/Autograde-Field-R10.49.11.zip" "$work/input/"
python3.12 -ISB scripts/build_python_handoff.py --source "$work/input" --output "$work/ready"
python3.12 -ISB scripts/build_python_handoff.py --check "$work/ready"
cmp "$original/SHA256SUMS" "$work/ready/SHA256SUMS"
```

`--check`는 받은 폴더의 파일 목록을 기준으로 신뢰 여부를 결정하지 않습니다. 빌드 도구의 고정값으로 원본을 확인하고, 생성된 페이지·학생 ZIP·점검 결과·고지·검증 목록을 다시 계산합니다. 임의로 복사한 파일, 누락, 링크 또는 잘못된 역할 배치도 검사합니다. Finder가 추가한 숨김 파일 등은 원본과 분리된 새 복사본을 만들어 확인합니다.

## 브라우저와 수업 검증

Chrome과 Python Playwright가 설치된 별도 시험 환경에서 아래 명령을 실행합니다. 화면 캡처와 다운로드 점검은 학생 정보가 없는 전달본으로만 진행합니다.

```bash
python3.12 -IB tests/isolated/check_python_handoff.py "$work/ready" "$work/screens"
python3.12 -IB tests/isolated/check_teaching_notices.py --release R10.49.11 \
    --handoff "$work/ready" --review "$work/ready/review"
```

새 설치판에서는 다음 세 가지를 별도로 재현합니다.

1. **교수자 출제**에서 예상 출력 끝의 줄바꿈 0·1·2개와 한글·Windows 줄바꿈을 비교합니다. 교수자 ZIP을 다시 열어 보존 여부와 실제 서버의 채점 결과를 확인합니다. `tests/isolated/test_faculty_line_endings.py`를 사용합니다.
2. **학생 작업 복구**에서 과제별 조회에 일시적인 503 응답을 주고 `main.py`를 저장합니다. 코드 원문, 재연결 후 편집기, 공식 제출과 점수까지 확인합니다. `tests/isolated/test_student_draft_safety.py`를 사용합니다.
3. **운영 복구**에서 합성 서비스로 관리 프로세스의 비정상 종료를 재현합니다. 두 서비스의 정리가 끝나기 전 잠금 유지와 정리 후 동일 경로 재시작을 확인합니다. `tests/unit/test_deployment_runner.py`를 사용합니다. 실제 수업 서버에서 강제 종료를 실험하지 마세요.

실습실 점검 화면과 생성된 좌석 점검 파일에서 기본 고지 9건 및 추가 고지 5건을 대조했습니다. 동봉된 원본 Lab ZIP은 서버와 일치 여부를 확인하는 입력이므로 원래의 기본 고지 9건을 유지합니다. `review/START.html`은 학생·교수자 실습과 서버 템플릿의 브라우저 실행 자료만 다룹니다. 서버 전체, 채점기와 고객이 추가한 과제의 고지 및 재배포 조건은 별도 검토 대상입니다.

## 제출 도중 중단과 복원 시험

[수업 중 대응 절차](python-outage-action.md)는 실제 운영자를 위한 안내입니다. 아래 절차는 **폐기할 시험 장비**에서 개발팀이 합성 계정으로만 수행합니다. 운영 프로필이나 기존 데이터 경로를 지정하는 인자는 없습니다. 고정된 내부 포트 18080~18082가 비어 있어야 하며, 설치용 도구와 의존성, Python 3.12 테스트 환경, 로컬 Docker의 검증된 Python 채점 이미지가 필요합니다. 첫 번째 명령 블록의 `original`은 검증을 마친 전달 폴더입니다.

1. 시험 장비의 아키텍처에 맞는 채점 이미지를 준비합니다. 이미지 식별자는 채점기 설치 후 출력되는 다이제스트 고정 주소를 사용합니다.
2. 표준판과 Google 선택판을 한 번에 하나씩 실행합니다. Google 선택판에서는 선택 기능을 끈 채 기관 공통 수업 경로를 확인합니다.
3. 각 실행의 `outage.json`에서 접수와 결과 수, 중단 당시 미공개 건수, 다른 계정 접근 차단과 과제 복원 결과를 확인합니다. 로그 전체나 개인정보가 담긴 파일을 배포하지 마세요.

```bash
set -eu
original="$(cd ../output/Autograde-Python-R10.49.11 && pwd -P)"
archive="$original/operations/Autograde-Python-Institution-R10.49.11.zip"
work="$(mktemp -d)"
work="$(cd "$work" && pwd -P)"
read -r -p '로컬 채점 이미지 주소 (@sha256 포함) > ' image
for edition in standard google
do
  case "$edition" in
    standard) pin=0b97891097c0d9faca1dcb2f63305095daa847337b0eb9f6dfff1e944e9631f9 ;;
    google) pin=ff7baa49ca869ba2ab455df2ec612ab01f02e970857d9d6e149b8dfba9df8bbe ;;
  esac
  name="$edition/Autograde-Institution-Python.tar.gz"
  unzip -q "$archive" "$name" -d "$work"
  PYTHONPATH=src python3.12 -B -m pytest -q -s --tb=short \
    tests/isolated/test_institution_outage.py --rehearse-institution-install \
    --candidate-archive "$work/$name" --candidate-sha256 "$pin" \
    --isolated-grading-image "$image" --basetemp="$work/$edition-test"
  cat "$work/$edition-test/test_institution_outage0/outage.json"
done
```

서비스를 제어하는 시험용 자식 프로세스만 종료합니다. 채점기가 현재 처리 중인 작업을 정리할 시간은 남습니다. 재시작과 복원을 각각 거친 뒤 실제 결괏값을 검증합니다.

- 웹 모의 학생 20명과 IDE API를 이용한 모의 학생 1명이 두 번씩 제출합니다. 웹 재제출 20건이 접수된 직후 종료합니다. 채점 작업자 4개 중 일부가 정리하는 동안 결과가 나올 수 있습니다. 재시작 시 남는 작업이 1건 이상이어야 합니다.
- 매 단계에서 이전 로그인 세션이 거부되어야 합니다. 같은 계정으로 다시 로그인한 뒤 원래 요청으로 접수를 확인하고 같은 요청을 재전송해도 접수는 총 42건, 공개 결과도 42건이어야 합니다. 다른 학생의 접수번호 조회와 코드 복원은 각각 20건 전부 거부되어야 합니다.
- 각 학생의 최신 소스와 이전 점수, 교수자 정산의 최신·최고 기준 CSV 및 ZIP을 비교합니다. 서버를 정상 중지하고 원본을 보존한 뒤 같은 절대 경로에 새로 설치합니다. 백업 해시와 최신 데이터의 권한·파기 이력을 대조해 복원합니다.
- 별도로 `tests/unit/test_restore_students_publications.py`에서 학생별 파일·이전 버전·시험지의 누락과 같은 크기 변조를 재현합니다. 정상적인 수업 보관과 영구 삭제 후에는 파기 대상 파일이 없어도 복원이 가능해야 합니다.

이 시험에는 전원 차단, 물리 디스크 손실, 다른 하드웨어로의 이관, 실습실 PC의 사용자 교대, 실제 Google 계정 동의가 포함되지 않습니다.
