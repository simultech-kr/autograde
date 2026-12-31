# 수업 운영 검증 · 백업 이후 제출물과 분반별 채점

[교수자·학생 메뉴 전후 비교](assets/course-navigation/index.html) · [운영자 조치 순서](../operations/institution-operations.md#백업-상태별-조치) · [배포 검토 화면](assets/operations-safety/review/review.html)

2026년 12월 27일에 개발 소스와 합성 계정으로 시험했습니다. 운영 서버와 실제 학생 데이터는 사용하지 않았습니다. 기존 R10.49.59 설치 파일은 그대로 두었습니다. 다음 설치본에서는 Python 서버와 Next.js를 같은 소스에서 준비하고 아래 시험을 반복합니다.

## 수업 종료 시 확인할 내용

[데스크톱 화면](assets/operations-safety/backup-delta-1366.png) · [휴대전화 화면](assets/operations-safety/backup-delta-375.png) · [브라우저 시험 기록](assets/operations-safety/backup-ui.json)

운영자는 마지막 백업 이후에도 제출을 받았는지 확인할 수 있습니다. 백업이 최근 36시간 안에 검증됐더라도 그 사본에 오늘 수업 결과가 빠져 있을 수 있습니다. 예를 들어 새 접수와 채점이 각각 0건이고 공개가 1건이면 백업 시점에는 그 점수를 학생이 볼 수 없었습니다.

| 시험 | 확인한 동작 |
| --- | --- |
| 실제 SQLite 사본 생성 → 채점 → 다시 백업 → 결과 공개 → 재제출 | 백업을 기준으로 접수·채점·공개 건수가 각각 바뀝니다. 수업별 이름, 학번, 코드, 점수는 운영 화면에 표시하지 않습니다. |
| 이전 기록 변경, DB 교체, 구형 사본, 비교 한도 초과 | 기준과의 연속성을 확인할 수 없으면 비교 불가로 표시합니다. 마지막 백업 실패와 파기 이력 불일치를 우선 안내합니다. |
| 같은 초에 여러 백업 생성 | 파일명 끝의 임의 문자열 대신 검증한 생성 시각대로 정렬합니다. 보관 경계와 같은 시각의 사본을 모두 남깁니다. |
| 정리 미리보기와 적용 사이에 백업 교체 | 검토한 `plan_sha256`을 지정한 경우 삭제를 거절합니다. 같은 경로에 새 파일을 놓는 조건도 임시 폴더에서 시험했습니다. |
| 운영 화면 자동 갱신 | Chrome 159의 320~1366px 8개 폭, 밝은·어두운 테마에서 정렬을 확인했습니다. 안내를 펼친 채 갱신해도 키보드 초점과 펼침 상태가 유지됐습니다. 스크립트 없는 화면도 확인했습니다. |

비교 기준은 백업에 복사된 SQLite 제출 기록입니다. 접수·채점·공개별로 이전 기록이 유지됐는지 지문을 대조합니다. 접수가 5만 건을 넘거나 지문 계산이 0.5초 예산을 넘으면 비교를 생략할 수 있습니다. 별도 저장소에 복제된 파일의 유효성, 임시 코드, 강의자료, 성적표나 누락된 개인정보 파기 이력은 별도 복원 연습에서 확인합니다.

## 동시에 여러 수업이 제출하는 경우

[컨테이너 시험 기록](assets/operations-safety/grading.json) · [40명 포털 시험 기록](assets/operations-safety/portal-40.json) · [분반별 배정 시험 코드](../../tests/isolated/test_multicourse_capacity.py)

기존에는 먼저 제출한 분반이 대기열을 채우면 뒤늦게 제출한 다른 분반이 오래 기다릴 수 있었습니다. 이제 다음에 처리할 작업을 미리 가져오는 수를 작업자 수와 동시 채점 한도 중 작은 값 이내로 제한합니다. 다음 배정은 직전 배정 분반의 다음 분반부터 순환합니다. 이미 배정한 작업은 중단하지 않습니다.

- **두 분반 시험**에서 Python 9건을 먼저 접수했습니다. 첫 4건의 배정 직후에만 대기시켜 C 과제 1건이 접수되는 순서를 고정했습니다. C 과제는 5번째로 배정됐습니다. Docker 작업자 4개로 실제 채점을 수행했고 10건 모두 한 번씩 공개됐습니다. 학생 결과와 교수자 화면에서 확인한 점수가 일치했습니다. 이 순서는 해당 조건에서의 배정 순서입니다. 완료 순서나 최대 대기 시간은 달라질 수 있습니다.
- **단일 수업 회귀 시험**은 C·C++·Python 기본 문제와 Python 실습에서 각각 25명이 동시에 제출했습니다. 문제마다 접수증 25건과 채점 25건을 확인했고 종료 후 해당 시험 컨테이너는 0개였습니다.
- **한 수업 40명 시험**에서는 로컬 HTTPS와 Nginx를 거쳐 최초 제출과 재제출 결과 80건, 이전 점수 40건을 확인했습니다. 접수에서 포털에 표시될 때까지 걸린 시간의 95백분위는 첫 제출 19.205초, 재제출 19.351초였습니다. HTTP 429와 웹 혼잡에 따른 재시도는 0건이었습니다. 이 측정에서는 여러 분반을 동시에 실행하지 않았습니다.

## 재현 절차

macOS arm64와 Docker 28.5.2에서 Python 3.12 환경을 사용했습니다. 저장소 루트에서 테스트 의존성과 Chrome·Playwright를 준비합니다. [실제 채점 시험 환경](course-navigation-and-grading.md)에서 사용하는 로컬 이미지와 실습 ZIP을 확인합니다. 채점 시험에는 본인이 관리하는 별도 테스트 장비를 사용합니다.

```bash
export PYTHONPATH=src:tests/integration:.
python -B -m pytest -q tests/unit/test_{backup_health,deployment_backup,operations_readiness,course_worker_wakeup,review_handoff,followup_responses}.py \
  tests/integration/test_{operations_readiness_http,instructor_runtime}.py
python -B tests/isolated/check_backup_readiness_ui.py "build/backup-ui-$RANDOM"

image=docker.io/library/autograde-fixed-stdio@sha256:7b3e83b50d666f77eb5bc3faf45438a122263945ab4715c821a6ca8ec85e6159
python -B -m pytest -qs --isolated-grading-image "$image" \
  tests/isolated/test_multicourse_capacity.py tests/isolated/test_fixed_stdio_capacity.py
python -IB tests/isolated/check_portal_latency.py \
  --lab build/delivery59/Autograde-Python-Lab.zip --students 40 --workers 4 --policy candidate
```

첫 명령은 관련 회귀 시험의 일부입니다. 운영·백업·복원·채점·회신 관련 단위 및 통합 시험 803건, 별도 Docker 시험 5건이 통과했습니다. 기관 장비의 네트워크, 실제 학급 규모, 복원 시간 목표를 적용해 다시 측정합니다.

## 이전 설치본에서 바뀐 자료 확인

[비교표](assets/operations-safety/review/review.html) · [상세 비교 내역](assets/operations-safety/review/comparison.json) · [빈 접수표](assets/operations-safety/review/intake.csv) · [생성·입력·서명 절차](../operations/source-responses.md)

R10.49.58과 .59의 출처 목록 및 첨부 자료를 대조했습니다. 설치·갱신 파일 7개가 바뀌었으며 외부 패키지 기록 96개는 그대로였습니다. 첨부 자료 782건 중 119건이 달라졌습니다. 검토 항목 43건 중 자체 서버 구성 요소 1건의 정보가 바뀌었고, 이를 포함해 총 8건의 기술 자료가 달라졌습니다. 변경된 8건을 먼저 확인합니다.

| 검토 범위 | 검토 대상 | 기술 자료 변경 |
| --- | ---: | ---: |
| 전체 | 43 | 8 |
| 기본 macOS arm64 또는 Ubuntu amd64 | 각 33 | 각 3 |
| 기본 Ubuntu arm64 | 34 | 3 |
| Google macOS arm64 또는 Ubuntu amd64 | 각 34 | 각 4 |
| Google Ubuntu arm64 | 35 | 4 |
| 갱신본 | 8 | 1 |

8개 범위의 오프라인 보고서를 각각 320·375·768·1366px와 인쇄 모드에서 확인했습니다. 항목 수와 CSV 행, 첨부 링크가 일치했고 외부 요청은 없었습니다. 회신 서명 시험은 임시 키와 합성 자료로만 진행했습니다. 이 예시에 반영된 실무 회신은 0건이며 **43건 모두 검토가 남아 있습니다**. 범위 간 중복되는 항목은 합산하지 않습니다.

배포 묶음은 별도로 `python3.12 -ISB scripts/check_institution_release.py --media "$media" --release 59`로 대조했습니다. 기존 내부 자료 11개 묶음의 검증 결과가 이전과 일치했습니다. 기관의 설치 시험, 서명, 재배포 검토 및 출시 승인이 별도로 필요합니다.
