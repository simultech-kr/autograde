# 수업 운영을 시작할 때 분반과 명단 확인하기

[네 가지 화면 비교](assets/course-opening/index.html) · [교수자 첫 수업 안내](../operations/first-portal-class.md) · [검토 자료 체크섬](assets/course-opening/SHA256SUMS)

**현재 개발 소스에서 시험했습니다.** R10.49.60으로 배포한 파일은 그대로입니다. 여기서는 합성 수업과 모의 Google 응답만 사용했습니다. 운영 기관의 포털이나 수강 권한은 변경하지 않았습니다.

## 교수자가 확인할 내용

1. **수업 개요 → 수업 운영 시작하기**에서 수업명과 학기, 분반, 교과목 코드를 확인합니다. 등록 인원이 예상과 다르면 **수강 명단 확인**을 누릅니다. 등록 인원은 현재 명단의 행 수입니다.
2. **학생 로그인**과 **명단 기준**을 각각 확인합니다. Classroom과 대조하는 분반은 **Classroom 일치**와 **명단 확인 필요**를 함께 봅니다. 이메일이 일치해도 계정이 중지되거나 학번 연결에 문제가 있으면 확인이 필요합니다.
3. 실제 명단과 대조한 뒤 **이 분반과 명단을 확인했습니다 → 수업 운영 시작**을 누릅니다. 준비 상태로 되돌릴 수 없습니다. 과제와 점수 공개는 별도입니다.
4. 다른 관리자가 명단을 바꾸거나 먼저 운영을 시작하면 **운영 상태 다시 확인**을 누릅니다. 이미 운영 중이라면 수업 개요로 돌아갑니다. 준비 중이라면 변경된 분반과 명단을 확인하고 다시 진행합니다.

| 분반에서 사용하는 방식 | 먼저 준비할 내용 | 학생이 할 일 |
| --- | --- | --- |
| [학번 명단](assets/course-opening/opening-1366.png) | 첫 행이 `학번`인 CSV | 학번·비밀번호로 가입하고 수강 신청합니다. 신규 가입자는 본인 확인을 진행합니다. |
| Google 로그인만 사용 | 학번·이메일 CSV | 등록된 Google 계정으로 로그인합니다. 별도 활성화 코드는 없습니다. |
| [Google 로그인과 Classroom](assets/course-opening/google-375.png) | Classroom을 먼저 연결하고 학번·이메일 CSV를 등록합니다. | 두 명단에 모두 있는 이메일로 Google에 로그인합니다. |
| [Classroom만 사용](assets/course-opening/classroom-only-375.png) | 동일한 방식으로 연결하고 이메일을 대조합니다. | 두 명단에 일치하는 학생이 학번·비밀번호로 포털에 가입해 수강 신청과 본인 확인을 진행합니다. |

**주의할 상황** · Classroom 확인을 요구하는 수업은 CSV 반영 전에 연결하세요. Google 로그인만으로 수강을 승인한 뒤 Classroom을 연결해도 기존 권한은 유지됩니다. 중도 철회자는 수강생 관리에서 직접 중지합니다. [기관별 설정](../operations/google-classroom.md)에서 연동을 켜거나 끄는 절차를 확인하세요.

- 운영 시작 후 명단을 등록하는 수업도 있어 명단이 비거나 전원 확인이 필요한 경우 경고와 함께 시작할 수 있습니다. 해당 학생이 실제로 참여할 수 있는지 확인한 뒤 초대하세요.
- [다시 확인 안내](assets/course-opening/stale-375.png)가 나오면 해당 요청은 반영되지 않았습니다. 다른 탭에서 이미 시작했을 수 있습니다. [로그인 안내](assets/course-opening/expired-375.png)가 보이면 교수자 계정으로 다시 로그인하고 수업 목록을 확인하세요. 분반이 보이지 않으면 기관 관리자에게 문의하세요.

## 어떤 변경을 감지하나요?

[교수자 화면 처리](../../src/autograde/instructor_course_opening.py)는 표시할 인원과 확인값을 같은 SQLite 읽기 시점에서 계산합니다. 분반 및 수정 이력, 명단의 학번·이메일과 연결 상태, 연결한 Classroom 수업과 일치 여부, 기관 설정 버전, 교수자 세션을 비교합니다. 확인용 폼에는 학번이나 이메일 목록을 넣지 않습니다.

- 준비 단계가 바뀐 경우와 이전 양식, 다른 세션의 확인값은 재확인을 요청합니다. 인원수가 같아도 학생이 한 명 바뀌면 대상이 달라집니다. 다른 분반의 변경이나 같은 명단을 다시 동기화한 경우에는 그대로 진행합니다.
- [운영 상태 변경](../../src/autograde/course_admin.py)은 런타임 준비 전과 실제 저장 직전에 확인값을 대조합니다. 개인 교수자 계정의 세션과 담당 권한도 다시 확인합니다. 다른 요청이 먼저 운영을 시작한 경우 두 번째 요청은 상태를 다시 변경하지 않습니다.
- 이 절차는 교수자 웹에서 준비 중인 분반을 여는 작업에 적용됩니다. 보관과 개인정보 파기, 별도 내부 관리 호출은 각 기능의 기존 절차를 따릅니다.

## 시험 결과

| 기록 | 확인한 범위 |
| --- | --- |
| [포털 회귀 검사](assets/course-opening/portal.json) | 재로그인 안내 보완 전 Python 시험 24,206건을 수집하고 지정한 67개 모듈에서 1,437건을 통과했습니다. 웹 타입 검사, 웹 시험 561건, Next.js 새 빌드와 Chrome 9개 시나리오 묶음을 확인했습니다. |
| [기본판과 Google 연동판](assets/course-opening/installed.json) | 기본판과 연동판 각각 73건, 두 탭을 이용한 Chrome 명단 교체와 재확인 시험을 통과했습니다. 연동판에서는 Classroom을 연결하고 Google 로그인을 끈 뒤 기존 확인이 거부되는 과정까지 확인했습니다. |
| [동시 운영 시작](assets/course-opening/concurrency.json) | 40명과 10,000명의 합성 명단 각각에서 두 세션을 같은 저장 단계까지 진행했습니다. 한 요청은 303, 한 요청은 409로 끝났고 상태 변경 이력은 한 번만 증가했습니다. 숫자는 명단 크기입니다. 동시 사용자는 두 세션입니다. |
| [권한 변경과 세션 만료](assets/course-opening/response.json) | 안내 보완 후 서버 HTTP·ASGI·교수자 로그인 등 8개 모듈 142건을 통과했습니다. [MFA 사용 교수자 시험](assets/course-opening/revocation.json)에서 담당 권한 회수 시 401 응답과 별도 로그인 화면을 확인했습니다. |
| [설치판 구성](assets/course-opening/kit.json) | 패키지·이전 설치 시험 도구 관련 5개 모듈 796건을 통과했습니다. |
| [임시 파일 정리](assets/course-opening/cleanup.json) | 64건에서 검사 실패, 경로 교체, 링크, 사용 중인 캐시와 기존 기록 보존 등을 확인했습니다. |

[화면 시험](../../tests/isolated/check_course_opening.py)은 일반 계정과 모의 Google 명단을 모두 점검합니다. [통합 시험](../../tests/integration/test_course_opening.py)은 명단 전원 불일치, 동기화, 저장 직전 권한 변경, 런타임 준비 실패도 포함합니다. [담당 권한 회수 시험](../../tests/isolated/check_opening_revocation.py)에서는 관리자가 Chrome의 별도 세션으로 교수자 권한을 회수합니다. 화면에서 진행한 같은 출처의 운영 상태 변경 요청에 한해 재로그인을 안내하며 요청을 자동 전송하거나 쿠키를 새로 발급하지 않습니다. API는 JSON 응답을 유지합니다. 위 시험은 일부 범위가 겹치므로 건수를 합산하지 않습니다.

## 재현

Python 3.12, uv, Chrome, 개발·서버 의존성과 Playwright가 있는 일반 사용자 환경에서 실행합니다. 아래 명령은 저장소 루트와 활성화한 시험 가상환경을 기준으로 합니다. 실행마다 새 결과 폴더가 필요합니다.

```sh
mkdir -p build
run=$(mktemp -d "$PWD/build/opening.XXXXXXXX")
python -IB tests/isolated/check_course_opening.py --evidence "$run/screens"
python -IB tests/isolated/check_opening_revocation.py --evidence "$run/revocation"
python -IB tests/isolated/check_opening_concurrency.py --output "$run/concurrency"
```

[설치본 비교](../../tests/isolated/check_opening_packages.py)는 Apple Silicon Mac에서 사용합니다. `.cache/python-institution-build`에 [고정된 setuptools 휠](../../scripts/build_python_institution.py)이 필요합니다. 아래 원본 폴더는 기본판과 Google 연동판의 macOS ARM64 서버 ZIP을 모두 보관한 곳으로 지정하세요. 압축 파일의 지문을 먼저 검사하고 외부 의존성만 읽습니다. 서버 모듈은 이번 소스로 다시 빌드해 설치하며, 개발 경로의 모듈을 가져오면 실패합니다.

```sh
python -IB tests/isolated/check_opening_packages.py \
  --media ../output/Autograde-Server-R10.49.60 --output "$run/installed"
```

설치본과 동시 요청 검사는 검증 기록을 먼저 남기고, 이번 실행의 임시 폴더를 지운 뒤 `summary.json`에 `scratch_removed`를 기록합니다. 실패하면 진단 폴더가 남습니다. 직접 지정한 화면 캡처는 보존됩니다. [포털 검사 전체 실행](portal-checkout.md)과 [중간 산출물 관리](../operations/build-storage.md)도 참고하세요.

기관 배포 전에는 실제 Google 계정과 Classroom 조회 권한, 교내 HTTPS 환경과 실제 좌석에서 수강 신청·과제 수령을 확인해야 합니다. [출시 준비 현황](../operations/commercial-readiness.md)에서 현장 시험과 별도 검토 사항을 확인하세요.
