# R10.27 학생 피드백 시연 검증

2026년 12월 16일 Apple Silicon Mac에서 교과목과 학생을 새로 만든 뒤 127.0.0.1에서 진행했다. 실사용 학생과 학교 네트워크는 사용하지 않았다. [교수자 시연 순서](../operations/python-student-feedback.md)

## 구성과 검증값

구현 커밋은 `5810a6411735da21bd3e3171350d6d4b90db8ccb`이다. 아래 두 패키지는 동일한 서버 wheel을 포함한다. 기관 압축 파일의 `production_approved`는 false다. 기존 R10.23 앱, 이전 서버용 배포 서명과 교체 승인 범위는 바꾸지 않았다.

| 파일 | SHA-256 |
|---|---|
| 교수자용 Apple Silicon ZIP | `976802b4d0a62bc9c0879ac768bc430ba383ab2a168aea87d5d0e8892d585d5a` |
| 기관용 서버 tar.gz | `cbd39452bd44bd25ee2f7ad123b1a833973aa8204c57ac9a7ddd3ab56b393040` |
| 공통 서버 wheel | `9988046e797c31fcebd4d416706e48d82ae9440d880b049b188e5a45c085cd89` |

## 확인한 동작

- Mac 교수자 ZIP을 별도로 재생성해 같은 해시를 확인했다. 새 폴더에서 Start.command로 시작하고 터미널에서 시연 탭을 다시 열었다. 첫 답안을 고쳐 재제출하고 새 브라우저 세션에서 60점, 100점, +40점과 이전 최고점 60점을 대조했다. 학생 탭 로그아웃, 교수자 검토, 종료와 설치 환경 재사용까지 확인했다.
- 새 기관 설치와 중복 설치 확인, Next.js 빌드, 임시 Nginx와 HTTPS, 교수자 MFA, 수업 개설, 학생 등록, 수령과 공식 제출, CSV·ZIP 대조, 종료 후 백업과 복원 연습까지 두 번 실행했다. 두 번째는 IDE 세션을 삭제한 뒤에도 학생 웹과 학생 API의 버전별 공개 점수와 힌트가 일치하는지 확인했다.
- 두 번째 설치의 합성 학생은 20명, 작업자는 4개였다. 20명이 두 번씩 제출했고 10명은 점수가 올랐고 10명은 내렸다. 결과 40개와 이전 최고점 20개를 확인했다. 중복 요청 8건은 기존 접수 건을 반환했다. 정산 두 종류와 20명 로그아웃을 확인했다. 첫 제출과 재제출의 접수 시간 p95는 각각 0.197초와 0.137초, 결과 시간 p95는 13.010초와 13.145초였다. 이 장비의 단일 회차 기록이며 현장 성능 보장값으로 쓸 수 없다.
- R10.26의 등록용 ZIP을 별도 수업에 가져와 Docker에서 버스 60→120, 반복문 60→100을 채점했다. 휴대폰 크기의 어두운 화면에서 이전 버전 힌트, 비공개 입력 제외, 목록 복귀를 확인했다.
- Next.js 프로덕션 빌드에 임시 SQLite를 연결해 1280px 밝은 화면과 375px 어두운 화면에서 6→10→6점, 최고점 10, 직전 대비 −4, 이전 제출의 +4를 확인했다. 이 검사는 채점 판정만 합성했다. 3→2→1 버전별 피드백만 요청했고 총점 전용 과제 두 버전은 상세 요청이 없었다.
- 서버 통합 407건, 관련 단위 398건, 키트·배포 단위 118건, 웹 223건을 통과했다. 오프라인 시연 및 기관 설치 검사는 이 숫자와 별도다. 이전 Mac 배포 자료와 별도 프레젠터가 필요한 선택 검사 10건은 이번 후보의 합격 근거에서 제외했다.

## 재검사

아래는 전용 시험 장비에서 실행한다. Python 3.12 시험 환경과 Chrome, Playwright, Docker의 로컬 Linux 엔진, Git, Node.js, Nginx, OpenSSL을 준비한다. `KIT`은 검토한 기관 압축 파일의 절대 경로, `IMAGE`는 로컬에 준비한 채점 이미지의 다이제스트 포함 참조다. 기존 서버가 18080~18082 포트를 사용 중이라면 별도의 시험 장비를 쓴다.

```sh
PYTHONPATH=src python3.12 -B -m pytest -q \
  tests/integration/test_student_attempt_feedback.py \
  tests/integration/test_student_workbench_api.py \
  tests/integration/test_review_feedback_access.py

PYTHONPATH=src python3.12 -B -m pytest -q -s \
  tests/isolated/test_python_institution_install.py \
  --rehearse-institution-install --isolated-grading-image "$IMAGE" \
  --candidate-archive "$KIT" \
  --candidate-sha256 cbd39452bd44bd25ee2f7ad123b1a833973aa8204c57ac9a7ddd3ab56b393040 \
  --institution-class-size 20
```

[Next.js 학생 실험 절차](../../tests/isolated/check_student_attempts_next.py)는 별도 루프백 포트를 사용한다. 실험용 학생 계정이나 접수번호를 실수업에 재사용하지 않는다. 운영 서버 갱신·복귀와 실제 교수자 사용자 시험, 재배포 권리 심사, 서명 및 공증은 이번 검증에 포함되지 않았다.
