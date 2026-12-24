# 기관별 Google 로그인과 Classroom 연동 설정

**기관 관리자**는 교수자 포털의 **교과목·분반 관리 → 기관 플러그인 설정**에서 학생 Google 로그인과 교수자 Google Classroom 연동을 각각 선택합니다. [서버·실습실 운영 화면](https://ai.cbchoi.info:20010/instructor/operations)에서도 설정으로 이동할 수 있습니다. 두 기능은 같은 Google 웹 클라이언트를 사용하며, 이용자와 요청하는 권한은 서로 다릅니다.

기관마다 서버 설치와 SQLite DB를 분리합니다. 화면에 표시한 기관의 모든 분반에 같은 선택이 적용됩니다. 다른 기관을 설정하려면 해당 기관의 관리자 포털에 로그인합니다. 담당 교수자는 자기 분반의 Classroom 수업 연결과 CSV 등록을 맡습니다.

## 관리자 설정과 학생 참여 방식

| 방식 | 적합한 경우 | 확인할 점 |
| --- | --- | --- |
| 둘 다 끔 | 인터넷을 제한한 실습실, Google 계정 사용이 어려운 학생이 있는 수업 | 교수자가 활성화 코드와 비밀번호 재설정을 지원합니다. |
| 학생 Google 로그인만 켬 | 개인 Gmail을 사용하는 새 수업 | 학생은 별도 비밀번호를 만들지 않습니다. 이메일이 올바른 학번에 연결되었는지 교수자가 확인합니다. |
| 교수자 Classroom만 켬 | 학생에게 포털 계정을 발급하면서 교수자가 Classroom을 사용하는 수업 | 분반 연결 후 학번·이메일 CSV와 Classroom 명단이 일치해야 학생이 포털에서 가입·수강 신청·본인 확인을 마칠 수 있습니다. |
| 둘 다 켬 | 이미 Classroom에서 참여 학생을 관리하는 수업 | 교수자가 Classroom 조회 권한을 승인하고 명단이 바뀔 때 동기화합니다. |

Google 인증은 계정 소유를 확인합니다. 학생의 학번과 수강 자격은 각 분반의 교수자 명단에서 확인합니다. 한 분반에서 확인한 Google 계정으로 다른 분반의 학번 전용 명단에 자동 등록할 수 없습니다. 이미 같은 학번으로 포털 계정이 있으면 연결을 중단합니다. 자동 병합, 기존 비밀번호를 이용한 우회 로그인, 학생의 이메일 직접 변경은 제공하지 않습니다. 한 학생에게 두 로그인 방식을 동시에 배정하지 마세요.

## 1. 서버 운영자가 공통 Google 웹 클라이언트를 준비합니다

설치당 한 번만 준비합니다. Google을 쓰지 않는 기관은 이 단계를 건너뛰어도 됩니다. 설정 변경 전에 기존 서비스의 데이터와 설정을 백업하세요.

1. [Google Cloud Console](https://console.cloud.google.com/)에서 기관용 프로젝트를 선택합니다. Classroom을 연동할 때는 [Google Classroom API](https://console.cloud.google.com/apis/library/classroom.googleapis.com)를 사용 설정합니다.
2. Google Auth Platform에서 애플리케이션 이름과 지원 연락처를 지정하고 개인 Gmail이 접근할 수 있도록 외부 사용자를 선택합니다. 테스트 상태라면 시험용 교수자와 학생 계정을 테스트 사용자로 추가하세요. 정식 배포 전에는 [요청 범위와 앱 검증 요건](https://developers.google.com/workspace/classroom/guides/auth)을 확인합니다.
3. OAuth 클라이언트 유형을 **웹 애플리케이션**으로 선택합니다. 승인된 리디렉션 URI는 설정 CSV의 `web_public_base_url` 뒤에 `/auth/google/callback`을 붙입니다. 예를 들어 `https://ai.cbchoi.info:20010/auth/google/callback`입니다. 나중에 443 기본 포트로 옮기면 `https://ai.cbchoi.info/auth/google/callback`도 등록하고 웹 공개 주소를 맞춥니다. IDE API의 20000 포트는 사용하지 않습니다.
4. 웹 클라이언트 JSON을 내려받아 서버의 설정 CSV와 같은 디렉터리에 `google-oauth.local.json` 이름으로 저장합니다. 이 디렉터리는 웹 정적 파일, 학습자료, 수업 백업 디렉터리 밖에 둡니다. 서버 실행 계정만 읽도록 소유권과 권한을 설정합니다. 클라이언트 보안 비밀번호는 CSV나 브라우저, IDE에 넣지 않습니다.
5. 서버의 프로젝트 루트에서 기존 가상환경을 사용합니다.

```sh
.venv/bin/python -m pip install -e '.[server,google]'
.venv/bin/python -m pip check
chmod 600 pilot/google-oauth.local.json
```

기존 `pilot/portal.https.local`에 아래 항목을 반영합니다. 같은 키가 있으면 값을 바꿉니다. 기존 웹 포트와 IDE 포트는 유지합니다.

```csv
institution_id,campus-a
instructor_assignment_web_enabled,true
google_client_enabled,true
```

- 새 설치에서 `campus-a`를 기관의 고정 식별자로 바꿉니다. 소문자 영문·숫자로 시작하며 이후에는 점, 밑줄, 붙임표를 포함해 최대 96자입니다. 지정하지 않으면 `default`로 등록됩니다. 첫 실행 후에는 이름이나 주소가 바뀌어도 식별자를 유지하세요. DB와 다른 식별자로 시작하면 실행을 중단합니다. 두 기관이 같은 `data_root`를 공유하면 안 됩니다.
- `google_client_enabled,true`는 서버에 Google 연결을 준비합니다. 신규 기관의 두 선택은 기본적으로 모두 꺼져 있습니다. 기존 설정의 `google_oauth_enabled,true`는 처음 정책을 만들 때 두 기능을 모두 선택합니다. 두 키를 동시에 쓰지 마세요. 이후에는 관리자 화면에서 저장한 선택을 유지합니다.
- 공통 설정을 끄고 재시작하면 두 기능을 일시 중지합니다. 저장된 선택은 보존합니다. 다시 설정하고 재시작하면 선택을 복원합니다. 중지 중에는 관리자가 저장된 선택을 해제할 수 있습니다.

[웹 Nginx 예시](../../config/nginx-autograde-portal.conf.example)의 웹 서버 블록에서 다음을 확인하세요.

- `location = /auth/google/callback`은 인증 코드가 담긴 쿼리를 그대로 Python 웹 서버에 전달합니다. 이 경로에서 쿼리가 로그나 리퍼러에 남지 않게 합니다. 앞단 프록시, APM, 로드밸런서에서도 같은 처리가 필요합니다.
- `/courses/.../instructor/registrations/google-roster`에 기존 명단과 같은 2 MiB 요청 한도를 적용합니다. CSV 자체 한도는 1 MiB입니다.
- `/student/google/login`, `/instructor/google`과 하위 경로는 Python 웹 서버로 보냅니다. `/app/student`는 기존 Next.js 연결을 유지합니다. 경로가 충돌하면 정확한 콜백 경로를 우선합니다.

기존 서버를 중지하고 포트가 비어 있는 상태에서 아래 절차로 확인합니다. 사전 점검은 기존 Next.js 빌드가 있을 때 사용할 수 있습니다. 처음 설치할 때는 빌드 명령부터 실행합니다.

```sh
sudo nginx -t && sudo systemctl reload nginx
./scripts/run-portal.sh --config pilot/portal.https.local --check
./scripts/run-portal.sh --config pilot/portal.https.local --build
```

클라이언트 JSON과 동의 화면은 Google에서 직접 설정합니다. 로컬 사전 점검은 파일, 권한, 콜백 주소, Python 패키지를 검사합니다. Google이 실제로 승인하는지 확인하려면 테스트 계정으로 로그인해야 합니다.

## 2. 관리자가 이 기관에서 사용할 기능을 선택합니다

1. 기관의 관리자 계정으로 [기관 플러그인 설정](https://ai.cbchoi.info:20010/instructor/admin/plugins)을 엽니다. 예시 도메인과 포트는 기관 웹 주소에 맞춥니다.
2. 기관 식별자, Google 클라이언트 준비 상태, 연결된 학생 수와 분반 수를 확인합니다. **Google 로그인 · 학생**과 **Google Classroom 연동 · 교수자**를 각각 선택합니다.
3. **변경 내용 확인**을 누릅니다. 변경 전후의 수강 방식과 영향을 검토하고 확인란을 선택한 뒤 **이 기관에 적용**을 누릅니다. 여기서 변경한 기능은 재시작 없이 이후 요청에 적용됩니다. 이미 열어 둔 페이지의 메뉴는 새로고침합니다.
4. 최근 변경 이력에서 설정 버전과 변경 주체를 확인합니다. 검토 중 다른 관리자가 적용하면 최신 버전에서 다시 선택합니다. 개인 관리자 계정으로 처리하면 담당자를 구분할 수 있습니다. 기존 공유 운영자 모드에서는 공유 운영자로 기록됩니다.

**끄기 전에 확인할 사항**

- 학생 Google 로그인을 끄면 새 Google 로그인이 중지됩니다. 기존 Google 학생에게 포털 비밀번호가 자동 발급되지 않습니다. 로그인 중인 학생의 세션과 이미 승인한 수강 및 제출 기록은 유지됩니다.
- Classroom을 끄면 기존 연결 분반의 신규 연결, CSV 교체, 명단 동기화를 중지합니다. 이때 기존 분반의 명단 대조 기준을 낮추지 않습니다. 다시 켜면 교수자가 새로 Google 조회 권한을 승인해야 합니다.
- Google 학생 로그인만 사용하는 새 분반은 학번·이메일 CSV로 운영할 수 있습니다. Classroom만 사용하는 연결 분반에서는 새 학생이 포털 계정으로 본인 확인을 받아야 합니다.
- 설정 변경 후에는 백업을 새로 만드세요. 이전 인증 정책이 복원되는 일을 막기 위해 복원 검사가 기관 설정과 변경 이력을 대조합니다.

## 3. 교수자가 분반을 준비합니다

**Classroom을 사용하는 경우 먼저 연결합니다.** 운영 중인 분반에 CSV를 먼저 반영하면 그 시점에는 CSV만으로 신규 수강이 승인될 수 있습니다.

1. 교수자 포털에 로그인하고 [Google Classroom 수업 연결](https://ai.cbchoi.info:20010/instructor/google)에서 **교수자 Google 계정 연결**을 누릅니다. 개인 교수자 로그인과 MFA는 유지됩니다.
2. Google에서 수업을 담당하는 계정으로 조회 권한을 승인하고 **Google Classroom 관리 열기**를 선택합니다. 10분 안에 운영 중인 담당 수업을 선택합니다.
3. 기존 분반을 선택하거나 관리자가 새 분반으로 가져옵니다. 새 분반은 준비 상태입니다. 연도, 학기, 분반과 Classroom 수업을 확인하고 **분반 연결하고 명단 가져오기**를 누릅니다. 연결한 분반을 다른 Classroom 수업으로 바꾸는 기능은 제공하지 않습니다.
4. **Google 수강 명단 관리**로 이동합니다. Classroom을 사용하지 않는 경우 기존 분반의 수강생 관리에서 바로 이 화면을 엽니다.

교수자는 매번 최신 전체 명단을 UTF-8 CSV로 올립니다. 학번을 문자열로 저장해 앞자리 0을 보존하세요. 첫 행은 `student_key,email` 또는 `학번,이메일`입니다. 다음은 가상 예시입니다.

```csv
student_key,email
00202601,example.student001@gmail.com
00202602,example.student002@gmail.com
```

**명단 변경 미리보기**에서 추가·유지·제외 인원과 학번·이메일 쌍을 검토한 뒤 반영합니다. 미리보기는 15분 동안 유효합니다. 중복된 학번이나 이메일이 있으면 파일 전체를 수정하여 다시 올립니다. 최대 10,000행입니다. 준비 중인 분반은 수업 설정에서 운영을 시작합니다.

수강생이 바뀌면 **Classroom 명단 동기화**를 누릅니다. 현재는 교수자가 실행하는 시점의 명단을 사용합니다. 동기화 도중 실패하면 직전 명단을 유지합니다. **CSV 또는 Classroom에서 제외되어도 이미 승인된 수강 권한은 유지됩니다.** 중도 철회자는 수강생 관리에서 직접 중지하세요. 잘못 승인한 학번도 즉시 중지하고 계정 연결을 확인합니다.

## 4. 학생이 참여하고 교수자가 확인합니다

**Classroom만 켠 경우** 학생은 학번과 비밀번호로 포털 회원가입 후 수업을 선택합니다. 교수자는 두 명단을 대조하고 학생의 신원을 확인한 뒤 수강생 관리에서 본인 확인 코드를 발급합니다. 학생이 코드를 입력하면 수강을 연결합니다. 학생에게 Google 권한을 요청하지 않습니다.

**학생 Google 로그인을 켠 경우** 다음과 같이 진행합니다.

1. 공용 PC에서는 시크릿 창으로 [학생 포털](https://ai.cbchoi.info:20010/app/student)을 엽니다. **Google 계정으로 계속**을 누르고 교수자에게 제출한 개인 Gmail 계정을 선택합니다.
2. 최초 로그인 시 검증한 이메일이 CSV와 일치하면 해당 학번에 계정이 연결됩니다. Classroom을 연결했다면 마지막 동기화 명단에도 같은 이메일이 있어야 합니다. 다음 로그인부터는 Google의 고유 계정 식별자와 연결된 이메일을 확인합니다. 다른 계정으로 기존 학번을 덮어쓸 수 없습니다.
3. **내 수업**에서 분반과 과제를 확인합니다. 기존 수령 코드로 IDE를 연결하거나 웹 실습을 시작합니다. 채점과 점수 조회는 포털에 남습니다. Classroom에 과제·제출물·점수를 보내지 않습니다.
4. 웹 로그인은 10분입니다. Google 계정은 포털 비밀번호로 로그인 시간을 연장할 수 없습니다. 웹 편집기를 쓸 때 종료 전에 본인 저장소에 작업을 저장하고 다시 로그인하세요. 공용 PC에서는 포털 로그아웃과 Google 로그아웃을 각각 확인하고 모든 시크릿 창을 닫습니다.

### 권한과 장애 점검

- 학생에게 요청하는 범위는 `openid`, `email`입니다. 교수자에게는 `classroom.courses.readonly`, `classroom.rosters.readonly`, `classroom.profile.emails`를 추가로 요청합니다. 교수자의 조회 토큰은 해당 교수자 세션에서 10분 동안만 사용하며 DB에 저장하지 않습니다. 서버를 재시작하면 다시 연결합니다.
- Google Workspace 계정은 도메인 정보가 확인되어야 합니다. Google이 소유권을 보증하지 않는 외부 이메일로 만든 개인 Google 계정은 자동 연결하지 않습니다. 점과 `+` 별칭을 임의로 제거하지 않습니다. [Google 계정 검증 지침](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token)
- **연결 대기**라면 등록 이메일, 실제 로그인 계정, 수업 운영 상태, Classroom 초대 수락과 동기화 시각을 확인하세요. **기존 계정과 연결 정보 불일치**라면 같은 학번이나 이메일이 다른 계정으로 등록됐는지 확인하세요.
- **redirect_uri_mismatch**가 보이면 공개 웹 주소의 스킴, 호스트, 포트와 마지막 경로까지 대조합니다. 인증이 만료되면 연결을 시작한 브라우저로 돌아가 처음부터 다시 시도합니다. 인증 코드, 쿠키, 전체 콜백 URL은 공유하지 마세요.
- Google을 사용하지 않는 분반은 기존 포털 인증을 유지할 수 있습니다. 설정을 끄면 Google로 가입한 학생은 다시 로그인할 수 없으므로 수업 중에는 먼저 대체 접근 방식을 준비합니다.

[Google 로그인 흐름](https://developers.google.com/identity/openid-connect/openid-connect) · [Classroom 수업과 명단 읽기](https://developers.google.com/workspace/classroom/tutorials/import-rosters)
