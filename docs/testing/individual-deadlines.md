# 학생별 마감 검토판의 검증과 적용 범위

2026년 12월 31일 · 포털 검토판 `3d1ca87cd4ba` · SQLite 29 · [교수자 안내와 화면](../operations/individual-deadlines.md)

## 적용 판단

표준판과 Google 연동판의 설치용 ZIP 두 개를 만들었습니다. 설치 입력 486개와 제작 입력 19개로 구성된 별도 검토용 스냅샷입니다. 교내 서버의 DB나 운영 계정은 사용하지 않았습니다. **새 검토판은 격리된 평가 환경에서만 사용하세요.** 기존 기관 설치 도구의 서명과 갱신 승인은 이 판에 적용되지 않습니다.

| 경로 | 확인한 내용 |
| --- | --- |
| 교수자 | 웹과 CLI로 등록한 공개 과제, 담당 분반과 권한, 확인란, 잘못된 입력 복구, 처리자 기록, 중복·동시 연장, 분반 마감과의 우선순위 |
| 학생 | 과제 정렬과 수령, IDE API의 제출·접수 재조회·재제출, 웹 실습의 임시 저장·보고서·ZIP·복원, 마감 정각 이후 차단, 사유 비공개 |
| 채점 | 합성 제출을 로컬 채점기로 채점하고 학기 정산 점수와 접수 당시의 마감을 확인했습니다. 마감 후 공개 과제는 두 학생의 점수가 각자의 시각에 공개되고 첫 공개 후에는 추가 연장이 거절됐습니다. |
| 데이터 | 백업의 누락·변조, 복원 후 대조, 초기화·보관·삭제 때 해당 분반의 개인별 기록만 지워지는지 확인했습니다. |
| 화면 | Chrome에서 너비 320·390·680·760·768·1024·1366픽셀, 밝은 화면과 어두운 화면 14개 조합으로 [학생 선택과 이력](assets/individual-deadlines/instructor.png)을 확인했습니다. |
| 패키지 | 두 ZIP의 공통 Python wheel이 동일하고 282개 Python 모듈이 입력 지문과 일치했습니다. 해당 wheel을 임시 폴더에 풀어 모듈 로딩 위치를 확인하고 아래 기능 시험 40건을 통과했습니다. 두 새 모듈 중 하나라도 빠지면 제작이 중단됩니다. |

### 회귀 시험

소스에서 관련 단위 시험 1,492건과 통합 시험 664건이 통과했습니다. 구판 갱신·복귀 시험은 별도로 당시 DB 버전을 사용해 확인했습니다. 설치 파일 선택과 일괄 안내 시험은 442건 중 441건이 통과했고, 새 모듈 두 개를 예상 목록에 추가한 뒤 실패한 1건과 누락 방지 시험 2건을 재실행해 통과했습니다. 이 수치에는 겹치는 시험이 있으므로 합산하지 않습니다.

이전 판의 일괄 안내 시험도 같은 무효 점수 조건에서 실패하는 것을 확인했습니다. 공개할 수 없는 점수는 처음부터 대상 집계에서 빠집니다. 대상 중 추가로 제외한 학생 수와 구별해 안내 문구와 시험을 수정했습니다.

## 설치 파일과 현재 입력 대조

프로젝트 루트에서 실행합니다. 원본을 다시 만들거나 서버를 실행하지 않고 인수 자료를 대조할 수 있습니다.

```bash
set -eu
package="$(cd ../output/Autograde-Portal-Review-3d1ca87cd4ba && pwd -P)"
python3.12 -ISB scripts/build_portal_candidate.py verify \
  --candidate "$package/candidate" \
  --candidate-sha256 5389cd63cc491a5b2773a1c916b90c2c19ba3113b25bc10a94cc1870939b9c9e
(cd "$package/candidate/portal" && shasum -a 256 -c SHA256SUMS)
```

- `scripts/portal_source_bundle.py --inspect`의 입력 SHA-256은 `3b43aa59560d9988d792988849eba406474aa143440c1a1aead4c8559600763a`입니다. 제작 시점 이후 입력이 달라졌다면 차이를 확인하고 별도의 판으로 검토하세요.
- 두 판의 공통 wheel SHA-256은 `76abdf0045f46de819a5085bb590146e1220fb19723d35ba1a9f360b1e5f4572`입니다. 제작 후 임시 Git 저장소와 설치 중간 파일은 정리했습니다.
- 이전 [실습실 인수 기록](school-lab.md)은 `3405e7cc80d5`의 자료입니다. `operations_readiness.py`의 마감 점검 안내가 바뀌어 현행 파일로 그 판의 대조를 실행하면 불일치합니다. 이전 설치본 내부 모듈로 원래 지문을 확인했습니다.

## 기능 재시험

저장소 루트에서 Python 3.12와 프로젝트 시험 의존성이 있는 환경으로 실행합니다. 아래는 현재 소스에서의 재시험입니다. 새로 만든 설치본을 시험한다면 별도 경로에 검증된 wheel을 풀고 `PYTHONPATH`의 `src`를 그 경로로 바꾼 뒤 `autograde.__file__`을 확인하세요.

```bash
export PYTHONPATH=src:tests/integration:tests/unit:.
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
python3.12 -B -m pytest -q -p no:cacheprovider \
  tests/integration/test_individual_deadline_submission.py \
  tests/integration/test_instructor_student_deadlines.py \
  tests/unit/test_portal_student_deadlines.py \
  tests/unit/test_deadline_lifecycle.py
python3.12 -B -m pytest -q -p no:cacheprovider tests/unit/test_upgrade_schema.py
```

## 이전과 복귀

1. 이전 표준판 wheel로 임시 DB에 합성 학생 두 명, 분반 두 개, 과제 두 개를 등록했습니다. 새 판의 `scripts/deploy/upgrade_schema.py`는 이 DB의 별도 복제본에서 28 → 29 이전을 두 번의 기동으로 검사했습니다. 원본 파일의 SHA-256은 그대로였습니다.
2. 같은 시험용 DB를 새 표준판으로 전환하고 한 분반의 학생 한 명에게만 연장을 기록했습니다. 프로세스 재시작 후 이력은 한 건이었고 다른 분반에는 연장이 없었습니다. 공통 마감도 유지됐습니다. 시험용 DB와 임시 패키지는 정리했습니다.
3. 후속 [기존 수업 서버 갱신 시험](deadlines-update.md)에서 두 설치판의 교체와 첫 실행, 재제출과 재시작, 전환 중단 처리를 확인했습니다. **스키마 29의 DB를 이전 서버로 열지 마세요.** 실제 학교 장비와 Google 계정 연결, 운영 서명은 남아 있습니다.
