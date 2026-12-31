# Python 수업 R10.49.29 검증 기록과 재현 절차

**교수자 시연과 기관 내부 평가가 가능한 단계입니다.** 교수자에게 보여 줄 화면은 [첫 수업 리허설](python-faculty-rehearsal-1049-29.md)에, 전산 담당자가 받을 자료와 점검 순서는 [설치 파일 대조 안내](python-portal-inspection-1049-29.md)에 정리했습니다.

## 받을 사람에 따라 파일을 구분합니다

| 대상 | 파일 | SHA-256 |
|---|---|---|
| 교수자 전용 · [저장한 ZIP 대조](python-delivery-1049-29-1.md) | `Autograde-Python-Visit-R10.49.29.1.zip` | `9d453fe64cc12976516fbdd955d663fc371568694ccf49c4dc6d4446e652b732` |
| 학생 | `Autograde-Python-Lab.zip` | `bab5aecab2407b69e552af556c0fb6ecf9a633a6735911196aa5b8c736709248` |
| 교수자 첫 방문 · 정답과 실측 결과 포함 | `Autograde-Python-Visit-R10.49.29.zip` | `a0c1a7e18766f5aa3e3be9d44a1686f5ef7611a398ee5ee2712fc59cab89a2e9` |
| 교수자 전용 · 정답 포함 | `Autograde-Python-Professor-R10.49.29.zip` | `1bd03571c3ba36970d86c3e63494e3d57e5fead029ee4b02291960184b23589d` |
| 전산 담당자 · 20명 모의 수업 | `Autograde-Ubuntu-Field-R10.49.29.zip` | `77b11d4cd210528edcf0b5168e37abe862c40bfe80b6da1a584942fc80ae16c8` |
| Ubuntu 의존성 · 표준판 | `offline/standard/ubuntu-amd64.zip` | `94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d` |
| Ubuntu 의존성 · Google 선택판 | `offline/google/ubuntu-amd64.zip` | `039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5` |
| 전산 담당자 · 설치와 갱신 | `Autograde-Python-Update-R10.49.29.zip` | `e40b92d8dd89c91e811e4be90dc8352b1b380b0a09bd6a78a86f4c71e34eb5fd` |
| 전산 담당자 · 배포 점검과 설치 대조 | `Autograde-Python-Distribution-Review-R10.49.29.zip` | `1973091808d92c93072065513f5266203b9aff4e96884b5338c52e4f53560813` |

신뢰하는 별도 경로로 받은 지문과 대조합니다. Ubuntu에서는 `sha256sum 파일명`, Mac에서는 `shasum -a 256 파일명`을 사용합니다. 지문 대조만으로 발행자 신원이나 사용 권한을 증명할 수 없습니다. 배포 점검 ZIP은 오프라인 검토 자료입니다. 설치에는 별도의 서버·채점기 파일과 실행 환경이 필요합니다.

## 확인한 결과

- **20명 동시 제출**은 [실측표](python-faculty-rehearsal-1049-29.md#20명-동시-제출-결과)와 원본 6건을 대조했습니다. 표준판과 Google 선택판에서 Mac arm64는 작업자 4개와 8개로, 외부망을 끈 Ubuntu 24.04.5 ARM64 가상 머신은 가상 CPU 8개·메모리 8GiB·작업자 4개로 측정했습니다. 6회 모두 같은 QA3 도구와 고정된 ARM64 채점 이미지를 사용했습니다. 각 실행에서 37개 점검을 통과하고 웹 40건의 결과를 확인했습니다. 가상 머신은 시험 후 남은 채점 컨테이너 없이 종료했습니다.
- **실습실용 x86-64 파일 검사**는 별도의 Ubuntu 24.04.5 x86-64 에뮬레이션에서 수행했습니다. 올바른 판 두 개는 통과하고 서로 바꾼 의존성 ZIP은 거부됐습니다. 컨테이너 내부의 전체 실습실 시험은 차단됐습니다. Windows·실물 Ubuntu x86-64의 20석 시험과 구분합니다.
- 교수자 리허설은 네트워크를 끈 Chrome에서 320, 390, 768, 1024, 1366px로 실행했습니다. 교수자 정산 기준을 바꾸면 3차 60점과 2차 120점이 각각 표시됩니다. 이 화면은 합성 학생의 캡처를 사용합니다.
- Mac arm64의 표준판과 Google 선택판에서 같은 판의 .28을 .29로 갱신했습니다. 다시 갱신했을 때 변경이 없었고 MFA, HTTPS, 제출과 재제출, 학생 간 접근 제한, 피드백을 확인했습니다. 백업 복원 후 원래 제출 4건과 개별 안내 및 두 건의 일괄 안내 확인 상태가 보존됐습니다. 갱신 직후와 복원 직후 설치 대조 결과가 일치했습니다.
- Ubuntu 24.04.5 x86-64 에뮬레이션에서 두 판을 새로 설치했습니다. 외부망 없이 교수자·학생 포털, 정적 자산 15개, 백엔드 세션 분리와 채점기 부재 시 실행 거부를 확인했습니다. 이 시험에서는 Ubuntu 내부 채점이나 외부 Google 인증을 수행하지 않았습니다.
- 배포 점검 ZIP의 481개 파일을 다시 생성해 ZIP 바이트까지 대조했습니다. 별도 한글 경로에 풀고 화면 전환, 잘못된 버전·장비·수신자·변경 파일 거부, 네 가지 정상 설치 결과, 36개 항목의 링크 254개와 검토 기록 복원을 확인했습니다. 새 점검의 성공이 제품 승인으로 기록되지는 않습니다.

## 개발팀이 다시 검증하는 방법

저장소 루트에서 Python 3.12를 사용합니다. 아래 변수는 검증용 원본의 절대 경로입니다. 역할별 파일을 받은 학교에서는 이 절차를 수행할 필요가 없습니다.

### 교수자 첫 방문 자료와 실습실 시험 도구

`KIT`는 기존 .29 교수자 리허설 폴더, `VISIT`은 새 출력 폴더입니다. 교수자용 시험 결과는 저장소의 `scripts/distribution_inputs/classroom-4929/`에서 읽으며 원본의 지문과 수치, 판과 장비를 확인합니다. `VISIT` 옆에 같은 이름의 ZIP이 생성됩니다. 실습실 시험 묶음에는 .29 두 판의 서버 압축 파일이 든 `SERVERS`, 검증한 `QA3.pyz`의 경로 `QA3`, Linux amd64용 채점기 PYZ 경로 `AMD64`를 사용합니다. `FIELD`와 `CAPTURE`는 서로 다른 새 경로로 준비하세요.

```sh
python3.12 -IB scripts/build_python_faculty_rehearsal.py --source "$KIT" --output "$VISIT" --visit
python3.12 -IB scripts/build_python_faculty_rehearsal.py --source "$KIT" --output "$VISIT" --visit --check
python3.12 -IB tests/isolated/check_python_faculty_rehearsal.py --folder "$VISIT" --visit-source "$KIT"
python3.12 -IB scripts/build_ubuntu_field_4927.py --target 29 --server "$SERVERS" --runner "$QA3" \
  --grader "$AMD64" --guide docs/operations/python-ubuntu-field-1049-29.md --output "$FIELD.zip"
unzip -q "$FIELD.zip" -d "$FIELD"
python3.12 -IB tests/isolated/check_ubuntu_field_briefing.py --desk "$FIELD/START.html" \
  --example "$VISIT/REPORT.html" --source scripts/distribution_inputs/classroom-4929/standard-macos-4.json
```

위 브라우저 시험에서 x86-64 보고서 입력 사례는 메모리에만 구성합니다. 학교 장비에서 실측하려면 [Ubuntu 현장 절차](python-ubuntu-field-1049-29.md)를 따라 해당 장비에서 생성한 `RESULT.html`을 엽니다. 파일 검사나 시연용 측정값을 학교 성능 수치로 사용하지 마세요.

### 서버 설치 구성과 배포 점검

1. `KIT`은 교수자 리허설 폴더, `REVIEW`는 점검 ZIP의 압축 해제 폴더입니다. `GRADERS`에는 `amd64`와 `arm64` 하위 폴더별로 배포할 PYZ가 있습니다. Chrome과 Playwright를 준비합니다.

```sh
python3.12 -IB tests/isolated/check_python_faculty_rehearsal.py --folder "$KIT"
python3.12 -IB tests/isolated/check_distribution_review.py --edition R10.49.29 --folder "$REVIEW"
python3.12 -IB tests/isolated/check_distribution_files.py --edition R10.49.29 \
  --folder "$REVIEW" --kit "$KIT" \
  --amd64 "$GRADERS/amd64/Autograde-Python-Grader-linux-amd64.pyz" \
  --arm64 "$GRADERS/arm64/Autograde-Python-Grader-linux-arm64.pyz"
python3.12 -IB tests/isolated/check_receipt_review.py --edition R10.49.29 --home "$REVIEW/server"
```

2. `SERVERS`에 .29의 `standard.tar.gz`와 `google.tar.gz`를 놓습니다. `PRIOR`와 `INDEX`는 .28의 서버 두 개가 든 폴더와 검토 목록 파일입니다. `DEPS`는 판별 Mac·Ubuntu 의존성 ZIP의 상위 폴더, `INSPECTION`은 새 빈 검증 폴더입니다.

```sh
python3.12 -IB scripts/build_portal_comparison_4929.py --previous "$PRIOR" \
  --previous-index "$INDEX" --results "$SERVERS" --offline "$DEPS" --output "$INSPECTION"
```

3. 격리된 시험에서 표준판과 Google 선택판을 각각 실행합니다. Mac의 경우 `tests/isolated/test_python_dashboard_upgrade.py`의 `test_python_dashboard_forward_release` 실행에만 `AUTOGRADE_TEST_RECEIPT_COMPARATOR="$INSPECTION/Autograde-Compare.pyz"`와 `AUTOGRADE_TEST_COMPARISON_OUTPUT="$INSPECTION/mac-$edition"`을 전달합니다. `edition`은 `standard` 또는 `google`입니다. 이 시험에는 원본과 갱신본, 양쪽의 독립 지문, 고정한 채점 이미지, 로컬 HTTPS와 오프라인 의존성이 필요합니다. 일치한 보고서 하나만 새 경로에 저장합니다.
4. Ubuntu는 `tests/isolated/check_ubuntu_portal.py`에 `--delivery "$SERVERS/$edition.tar.gz" --edition "$edition" --offline "$DEPS/$edition/ubuntu-amd64.zip" --compare "$INSPECTION/Autograde-Compare.pyz" --output "$INSPECTION/ubuntu-$edition"`을 사용합니다. `--runtime`, `--node`, `--ubuntu-image`로 한정한 CPython 3.12.14, Node.js 26.15.1, Ubuntu 24.04 이미지를 사용했습니다. 생성된 `report.json`과 `result.json` 두 개를 보존합니다.
5. `SOURCES`는 확인한 libvips·libnsgif 등 원본 파일, `EVIDENCE`는 소스 대조 결과를 쓸 새 폴더입니다. `NOTICES`는 .17 검토용 원문 폴더, `EARLIER`는 .28.2 배포 점검 ZIP입니다. `REVIEW` 옆에 원본 ZIP도 있어야 합니다.

```sh
python3.12 -IB scripts/portal_review_evidence_4929.py inspect --servers "$SERVERS" \
  --dependencies "$DEPS" --sources "$SOURCES" --output "$EVIDENCE"
python3.12 -IB scripts/build_portal_distribution.py --folder "$KIT" --inspection "$INSPECTION" \
  --dependencies "$DEPS" --previous "$NOTICES" --earlier "$EARLIER" --evidence "$EVIDENCE" \
  --graders "$GRADERS" --output "$REVIEW" --check
python3.12 -IB tests/isolated/check_school_intake.py --home "$REVIEW/server" \
  --reports "$INSPECTION" --capture "$CAPTURE" --previous-reports "$PRIOR_REPORTS"
```

`CAPTURE`는 화면 검증용 새 경로이고 `PRIOR_REPORTS`는 .28에서 얻은 설치 대조 결과 폴더입니다. 실제 설치 시험 기록을 예제로 대체하지 않습니다. 검증 전용 원본이나 기록에 접근할 수 없다면 재현 완료로 표시하지 않습니다.

## 유상 공급을 결정하기 전

- 교수자가 안내 없이 모의 수업, 배점 수정, 연습 ZIP 확인을 수행하는지 관찰하고 실패한 단계를 기록합니다.
- 실제 실습실 PC에서 학생 A의 제출과 재제출, 로그아웃·좌석 교대, 학생 B의 기존 자료 접근 차단과 서버 저장본 복원 여부를 확인합니다.
- 기관에서 외부 Google 로그인을 선택하면 등록된 테스트 계정으로 별도 검증합니다.
- 서버 전체 36개 검토 항목 중 선택한 환경에 해당하는 32개와 별도 채점기·IDE의 공급 범위를 검토합니다. 발행자 서명과 기관 인수 결과를 확인한 뒤 해당 버전의 제공 여부를 결정합니다.
