# 기관 도입 검증 · 마감 부하와 수업 복원

[오프라인 검토 화면](assets/field-operations.html) · [운영자 명령과 중단 사유](../operations/institution-operations.md#복원-연습-보고서-읽기) · [이전 수업 화면 검증](course-navigation-and-grading.md)

2026년 12월 27일, macOS arm64의 개발 소스와 합성 학생 기록을 사용했다. 기존 R10.49.59 설치 파일과 검토 자료는 수정하지 않았다. 아래 수치는 개발 장비에서 관측한 값이다.

## 두 분반의 마감 직전 제출

[구간별 대기 시간](assets/field-load/mixed-asgi.html) · [원자료](assets/field-load/mixed-asgi.json) · [시험 코드](../../tests/isolated/check_mixed_course_load.py)

Docker 28.5.2, 작업자 4개, SQLite, Uvicorn ASGI 수신기 한 곳에서 시험했다. 수강 명단·가입·활성화·과제 수령은 합성 계정으로 서버 내부 서비스를 호출해 준비했다. Python 수업의 답안이 배정된 직후 C 수업을 투입했다. 공식 접수와 결과 조회는 로컬 HTTP를 거쳤다. 학교망, 프록시, 실제 브라우저와 IDE의 지연은 포함하지 않았다.

| 측정한 항목 | Python 20명 · 입력 5개 | C 20명 · 입력 3개 |
| --- | ---: | ---: |
| 공개 조건 | 마감 이후 | 채점 직후 |
| 마감 전 채점 / 공개 | 11건 / 0건 | 9건 / 9건 |
| 첫 작업 배정 | 1번째 | 5번째 |
| 접수 → 배정 95백분위 | 12.205초 | 10.763초 |
| 실행 → 채점 완료 95백분위 | 1.854초 | 1.151초 |
| 채점 완료 → 공개 95백분위 | 7.741초 | 0.009초 |
| 접수 → 점수 수신 95백분위 | 15.398초 | 12.006초 |
| 접수 → 점수 수신 최장 | 15.845초 | 12.374초 |

40명이 마감 7.938~8.331초 전에 접수됐다. 이 시험에서는 배정 전 대기가 길었고 Python은 공개 시점까지 기다리는 시간도 길었다. 두 구간의 95백분위는 서로 다른 학생에게서 나올 수 있어 더하지 않는다. 공개 후 0.5초 간격으로 조회한 첫 점수 응답까지 두 분반 모두 최장 0.5초 미만이었다.

- 40건의 접수증, 채점, 공개 및 교수자 점수와 학생 결과를 대조했다. 마감 후 같은 키로 재요청한 40건은 기존 접수증을 받았다.
- 마감 후 새로 시도한 제출 2건과 다른 학생 점수 조회 2건은 차단됐다. HTTP 혼잡 거절·시간 초과와 시험 종료 뒤 남은 컨테이너는 모두 0건이었다.
- 시간 판정은 학생별 접수 시각부터 일치하는 점수의 첫 HTTP 응답까지 적용한다. [60초 시험](assets/field-load/example-target-met-asgi.html)은 0명 초과로 종료 코드 0, [1초 시험](assets/field-load/example-target-exceeded-pilot.html)은 40명 초과로 종료 코드 2였다. 후자는 내장 파일럿 HTTP 서버에서 실행했다. 두 값은 판정 기능 시험용이다.

### 기관에서 재현하기

학교가 관리하는 별도 시험 장비에 Python 3.12, 시험 의존성, Docker와 승인한 고정 채점 이미지를 미리 준비한다. 실제 수업 데이터와 운영 서버 주소는 사용하지 않는다. 저장소 루트에서 실행한다. 출력은 기존 경로와 겹치지 않게 한다.

```bash
umask 077
out="$(mktemp -d)"
image=docker.io/library/autograde-fixed-stdio@sha256:7b3e83b50d666f77eb5bc3faf45438a122263945ab4715c821a6ca8ec85e6159
python -IB tests/isolated/check_mixed_course_load.py --image "$image" \
  --output "$out/mixed.json" --html "$out/mixed.html"
```

기관과 최대 허용 시간을 합의한 경우에만 `--target-seconds` 뒤에 양의 초 단위 수를 지정한다. 미지정 시 `met_target`은 `null`이다. 시간 초과와 잘못된 인수 모두 종료 코드 2가 가능하므로 새 보고서 생성 여부와 `over_target`을 함께 확인한다. 시험 뒤 원래 수업 PC에서 마감·공개·재제출도 확인한다.

## 오래된 백업을 열기 전 확인

[최신 사본과 대조](assets/recovery-drill/matched.html) · [재제출 누락](assets/recovery-drill/missing.html) · [공개만 변경](assets/recovery-drill/public.html) · [비교할 최신 사본 없음](assets/recovery-drill/partial.html) · [지문 불일치](assets/recovery-drill/digest.html)

파일 수가 같아도 제출별 점수와 공개 시점이 다를 수 있다. Git 저장소 기반 제출과 웹·IDE 제출을 구분하여 동일한 제출 단위로 대조한다. 처리 상태, 같은 시각의 제출 순서, 재채점, 문서 변경은 집계에 차이가 없어도 복원을 중단시킨다. 개인정보 파기·권한 대조에서 먼저 중단되면 제출 누락 건수를 제시하지 않는다. 원본은 그대로 두고 임시 폴더에서 검사한다.

| 검증한 상황 | 결과 |
| --- | --- |
| 백업 당시 1건 채점 후 미공개, 최신 사본에서 공개·추가 제출·채점·공개 | 백업에 접수증 1건, 채점 1건, 공개 2건 누락을 표시하고 중단 |
| 기존 점수 공개만 변경 | 접수증·채점 차이 0건, 공개 차이 1건 |
| 보고서 저장 및 교수자 양식 비활성화 | [이전 사본 중단](assets/recovery-drill/report-stale.html) 후 [최신 백업으로 재검사 통과](assets/recovery-drill/report-current.html) |
| 이전 Git 객체 파손, 부모 연결 변경, Markdown·실행 입출력·제출 증거 변경 | 오류가 있는 백업의 생성·검증 또는 최신 원본 대조 단계에서 중단 |
| 새로 생성한 보고서 파일과 같은 이름으로 재시도 | 기존 파일 보존. 비교 대상 안쪽 경로와 링크 경로도 거절 |

### 설치된 서버 패키지 확인

[설치 및 복원 기록](assets/recovery-drill/installed.json) · [설치본 시험 코드](../../tests/isolated/test_installed_recovery.py) · [Git 내용 검증](../../tests/unit/test_restore_lab_reports.py)

1. `scripts/build_python_institution.py --trial`로 기본판과 `--with-google` 구성의 기관용 패키지를 빌드했다. 소스에서 직접 가져오는 지연 로딩 모듈이 빠지면 빌드를 거절한다.
2. 각 빌드의 서버 wheel과 로컬에 보관한 동일 구성의 의존성 패키지를 별도 Python 3.12 가상환경에 오프라인 설치했다. 고정된 요구 사항의 파일 지문과 `uv pip check`를 확인했다. 기존 R10.49.59 기본판도 별도 환경에 설치했다.
3. 기존 설치본의 백업으로 보고서 1개 버전을 확인했다. 이후 학생의 추가 저장, 교수자의 양식 비활성화가 반영되지 않은 사본을 두 새 설치 환경 모두에서 거절했다.
4. 새 백업에서 보고서 2개 버전과 접수증 1개를 확인했다. 합성 원본을 따로 보존한 뒤 원래 절대 경로에 복원하고 다시 대조했다. 서비스 시작, 실계정 인증이나 수업망 전환은 수행하지 않았다. 보고서에 포함된 학생의 실행 결과는 저장 내용만 대조했다.

다음 명령은 승인된 두 패키지를 각각 설치한 시험용 가상환경이 있을 때 사용한다. `NEW`와 `OLD`에는 설치된 각 Python 실행 파일의 절대 경로를 지정한다. 각 환경은 소스 트리와 분리되어야 한다.

```bash
PYTHONPATH=src:tests/integration:. python -B -m pytest -qs \
  tests/isolated/test_installed_recovery.py \
  --recovery-python="$NEW" --recovery-baseline-python="$OLD"
```

### 화면 검증과 남은 도입 조건

[운영 화면](assets/recovery-drill/rehearse-1366.png) · [모바일](assets/recovery-drill/rehearse-375.png) · [복원 연습 보고서 검증](assets/recovery-drill/checks.json)

Chrome 159에서 서로 다른 복원 보고서 10개를 320~1366px 7개 폭과 밝은·어두운 테마로 확인했다. 자바스크립트와 네트워크를 끄고 열 정렬, 넘침, 인쇄 모드의 본문 표시를 점검했다. 운영자 페이지의 안내는 8개 폭에서 키보드로 열고 닫았다.

```bash
out="$(mktemp -d)"
PYTHONPATH=src:tests/integration:. python -B -m pytest -q \
  --basetemp "$out/cases" tests/unit/test_recovery_report.py
python -IB tests/isolated/check_recovery_report_ui.py "$out/cases" "$out/screens"
python -IB tests/isolated/check_backup_readiness_ui.py "$out/operations"
```

기관 검수에서는 학교 장비에서 실제 백업 저장소의 읽기와 전송, 새 장비 설치, 데이터 복원, 로그인과 점수 조회까지 걸린 전체 시간을 측정한다. 실제 사용하는 인증 방식과 프록시, Windows·Mac·Ubuntu 수업용 PC를 포함한다. 이 문서의 개발 장비 시험으로 해당 기관의 운영 승인이나 판매 승인을 대신할 수 없다.
