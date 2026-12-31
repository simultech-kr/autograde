# R10.49.49 수업 포털 설치와 첫 수업

납품 자료를 먼저 확인하는 경우 [배포 자료 검토와 인계](portal-evidence.md)를 여세요. 검토 담당자에게는 정답과 비공개 테스트가 없는 검토 ZIP을 전달합니다.

[화면 둘러보기](../testing/portal-lab-release.html) · [Ubuntu 실습실 모의 수업](portal-field-49.md) · [설치·복원 시험 기록](../testing/portal-lab-release.md) · [이전 판 설치 안내](portal-classroom.md)

전산 담당자와 교수자가 함께 **분리된 시험 환경에서 모의 학생으로** 확인하는 기관 평가판입니다. 정식 발행 서명과 학교 현장 검증은 남아 있습니다. 운영자 ZIP에는 정답과 비공개 채점 자료가 있습니다. 학생에게는 수업 링크만 전달하세요.

## 1. 전산 담당자가 설치 방식 선택

`Autograde-Portal-R10.49.49-Operator.zip`을 별도 경로로 받은 SHA-256과 대조합니다. 시험용 외부 ZIP만 새 폴더에 풀고 **index.html**을 여세요. 파일 대조에 실패하면 중단합니다. 발행자가 제공하는 서명과 기관에서 확인한 키 지문은 별도로 점검해야 합니다.

| 현재 상황 | 시작할 곳 |
| --- | --- |
| 새 시험 장비 | **새로 설치 → 설치판 선택하기**에서 표준판 또는 Google 연동판 선택 |
| 변경하지 않은 R10.49.48 기관 설치본 | **기존 수업 유지하며 갱신 → 갱신 도구 저장**에서 `Autograde-Portal-Update-R10.49.49.zip`을 별도 폴더에 풀고 그 안의 `START.html` 열기 |
| 이미 R10.49.49 | `up-to-date`를 확인하고 백업·접속 점검 |
| R10.49.47 기관 설치본 | [먼저 R10.49.48로 전환](portal-classroom.md)한 뒤 백업 및 수업 이력 대조 |
| Git으로 운영하는 학교 서버 | [기존 Git 파일럿 기동과 Next.js 빌드](pilot-full-stack-launcher.md) 이용. 위 갱신 ZIP은 적용하지 않음 |
| 학생 PC | **실습실에서 접속 점검**에서 `Autograde-Portal-Check.zip`만 별도로 준비해 [좌석 점검 절차](portal-access.md) 진행 |

### 신규 설치

일반 사용자로 `START.html`에서 선택한 **설치 ZIP을 압축 상태로** 실행합니다. 아래 두 명령 중 해당 판만 실행하세요. 대상 폴더는 아직 없어야 합니다.

```bash
python3.12 -ISB Autograde-Portal-standard.zip --prepare portal-standard
```

```bash
python3.12 -ISB Autograde-Portal-google.zip --prepare portal-google
```

1. 새 폴더 안의 `Autograde-Institution-Python/START-HERE.md`를 엽니다. Python과 Node.js·npm, Git, Docker와 지정 채점 이미지, 웹·API HTTPS 인증서, Nginx 및 의존성 저장소를 준비합니다.
2. `plan`과 `preflight` 확인 후 설치합니다. `init-admin`으로 최초 관리자만 만들고 기동합니다. 웹 주소의 `/instructor/login`에서 관리자 MFA를 등록하고 복구 코드를 분리 보관합니다.
3. **교과목·첫 분반 등록 → 담당 교수자 배정**에서 시험 분반과 개인 교수자 계정을 연결합니다. Google 연동판은 [학생 로그인과 교수자 Classroom](google-classroom.md)을 기관 정책에 따라 각각 설정합니다. 기본 수업에는 Google 계정이 필요하지 않습니다.

### 기존 수업 갱신

1. 설치판과 대상 판이 같은지 확인합니다. 표준판과 Google 연동판을 서로 바꾸지 않습니다. TLS 키·Nginx·Google 설정은 별도 보관합니다. 수강생의 제출과 자동 저장을 마친 뒤 접수와 외부 쓰기를 멈춥니다. **수업 보관은 개인정보 파기 절차이므로 백업 용도로 사용하지 마세요.**
2. 갱신 폴더의 `START.html`에 따라 `upgrade-plan`을 확인하고 서버·자동 재기동을 중지합니다. `classroom.py prepare`로 외부의 새 보호 폴더에 백업을 만들고 임시 복원을 확인합니다. `plan_sha256`을 별도로 기록합니다.
3. 같은 설치에 `classroom.py apply`를 실행합니다. SQLite 스키마 28을 유지합니다. 전환이 멈추면 프로세스 종료를 확인한 뒤 `upgrade-plan`으로 상태를 조회합니다. 중단 기록이 남은 경우에만 안내에 따라 `recover-upgrade`를 사용합니다. 설치 폴더와 전환 기록을 직접 삭제하지 않습니다.
4. 아래 점검을 마치고 새 버전에서도 `classroom.py backup`으로 별도 보호 폴더에 복원 가능한 백업을 만듭니다. 제출·점수·자료·권한 중 하나라도 불일치하면 접수를 열지 않습니다.

## 2. 같은 IP에서 접속할 때

**새 설치 예시**는 웹의 `/student/api/register`와 `/student/api/activate`를 로그인과 분리합니다. 두 경로에 각각 IP당 초당 10건과 초과 64건을 적용합니다. 기존 로그인과 계정별 제한은 유지합니다.

**기존 서버의 Nginx는 갱신 도구가 바꾸지 않습니다.** 수정하지 않은 .48 전용 프록시를 쓴다면 [기존 설정 사본 만들기](portal-shared-ip.md)에 따라 함께 제공한 `Autograde-Portal-Lab-Proxy-R10.49.48.zip`으로 비교용 사본을 만듭니다. 이미 분리한 설정에 다시 적용하지 마세요. 443 통합 프록시 또는 학교 공용 설정은 전산 담당자가 두 경로와 실제 접속 IP 처리, 인증서, 전달 주소를 직접 대조합니다. 별도 시험 환경에서 `nginx -t`와 가입·인증·로그인·제출을 확인한 뒤 기관 변경 절차를 따릅니다.

## 3. 교수자와 학생이 수업 시작 전 확인

- **전산 담당자**는 `check`에서 `internal`과 `https`의 8개 항목이 각각 모두 참인지 확인하고 별도 실습실 좌석에서 웹과 API를 점검합니다.
- **교수자**는 상단에서 수업을 선택하고 **과제 관리 → 제출·채점 현황**으로 이동합니다. 같은 역할에서 수업 메뉴 순서가 유지되고 현재 업무가 강조되는지 확인합니다. 개인 자료, 학기 성적표, 제출본과 이전 최고점을 대조합니다.
- **학생**은 [시험 과제](first-portal-class.md)를 받고 제출한 다음 [내 점수](../testing/portal-lab-release.html#published)에서 같은 접수번호의 결과를 확인합니다. 재제출 점수가 내려가도 이전 최고점이 유지돼야 합니다. 다른 학생 계정으로 교대해 이전 학생의 코드와 자료에 접근할 수 없는지 확인합니다.
- **확인이 늦어질 때**는 [접수번호와 상태 새로고침](student-grading-feedback.md)을 이용합니다. 같은 답을 다시 제출하지 마세요. 교수자는 접수번호로 작업자와 공개 상태를 확인합니다.

[R10.49.49 현장 점검 묶음](portal-field-49.md)으로 학교 장비에서 실습과 재제출을 시험합니다. .48용 점검 기록은 .49 현장 인수에 사용할 수 없습니다. 학내망과 좌석 교대까지 확인한 뒤 [출시 필수 항목](commercial-readiness.md)을 검토하세요.
