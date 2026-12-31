# Tests

포털 코드 변경 후 저장소 루트에서 `python3.12 -ISB scripts/check_portal_checkout.py --worktree`를 실행하면 임시 사본을 만들고 Python 시험 수집, 핵심 시험, Next.js 빌드, Chrome 화면 검증을 차례로 진행합니다. [준비물과 결과 읽는 법](../docs/testing/portal-checkout.md) · [개별 화면을 직접 열어 보기](../docs/operations/portal-development.md)

- `unit/`: domain/state/auth/HTTP/scheduler/CLI/workspace/grader의 빠른 결정적 테스트
- `integration/`: 실제 local Git repository와 HTTP server를 사용하는 collector/platform
  테스트 및 25명 direct-bundle 동시 제출·웹/password 과제 수령·assignment scope 검증
- `integration/test_observer_assignment_catalog.py`: Java/C++ 옵저버 과제의 비공개 등록과
  공개 전환 검증
- `integration/test_observer_*_assessment.py`: 컴파일·행동·부분점수와 채점 인프라 실패 검증
- `e2e/`: 향후 실제 container daemon과 GitHub test organization 종단 테스트
- `fixtures/`: 민감 정보가 없는 공용 fixture

## Python 수업 후보 검증

개발 전용 가상환경에서 저장소 루트를 기준으로 실행한다.

```sh
python -m pip install -e '.[dev,server,discovery]'
python -m pip check
python -m pytest -q -ra tests/unit
```

- [격리 수업 시험](../docs/testing/python-https-acceptance.md)에는 Docker 및 고정 이미지, 프로덕션 웹 빌드가 필요하다. 제출·마감·정산은 `isolated/test_python_https_classroom.py`, Chrome에서 학생 40명의 첫 접속은 `isolated/test_python_student_browser_load.py`로 점검한다.
- [설치형 서버 재시작](../docs/operations/deployment-installers.md) 시험은 별도 wheel과 비어 있는 내부 포트가 필요하다. 실제 운영 서버에서 실행하지 않는다.
- 전체 수집은 `python -m pytest -q -ra`로 실행한다. 외부 도구나 명시적인 옵션이 필요한 시험의 건너뜀 사유도 함께 확인한다.
