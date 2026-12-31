# 기관용 Python 수업 서버 신규 설치와 좌석 교대

기관에서 서명과 인수 도구를 함께 받았다면 [설치·갱신 자료 인수](assisted-delivery.md)에서 **처음 설치**를 선택하세요. 이미 설치 소스를 준비했다면 같은 ZIP을 다시 풀지 않고 준비 폴더의 `Autograde-Institution-Python/START-HERE.md`부터 따릅니다.

**6927bcf50145 · Apple Silicon에서 신규 설치와 모의 수업을 확인한 검토판**

[시험 결과와 재확인](../testing/portal-accounts-install.md) · [학생용 IDE 연결 해제 안내](student-ide-connection.md) · [출시 전 확인 사항](commercial-readiness.md)

처음 평가하는 기관은 수업 데이터가 없는 별도 시험 장비를 사용하세요. 이전 판 `7b9bba1fb0d4`을 사용 중인 Mac이라면 [기존 수업 갱신과 복귀](portal-connection-update.md)를 따르세요. 설치 화면의 **백업으로 수업 복원**은 같은 버전의 교체 장비용입니다.

## 전산 담당자가 준비할 것

1. 전달받은 `Autograde-Portal-Review-6927bcf50145/candidate/portal/START.html`을 엽니다. **새 수업 시작**을 선택합니다. 설치 ZIP에 교수자 채점 예제가 들어 있으므로 학생에게는 수업 링크만 전달하세요.
2. 학번과 비밀번호를 사용한다면 **표준판**을 받습니다. Google 계정 로그인이나 Classroom 수업 조회가 필요하다면 **Google 연동판**을 받습니다. 설치 후 두 기능은 [기관 설정에서 따로 선택](google-classroom.md)합니다. Google 연동판에서도 학번으로 모의 수업을 진행할 수 있습니다.
3. 별도 전달받은 SHA-256과 파일을 대조합니다. 아래는 이 평가에 사용한 파일입니다. 지문이 다르면 실행하지 마세요.

| 파일명 | SHA-256 |
| --- | --- |
| `Autograde-Portal-standard.zip` | `9560786e6dedd3cb54ee69d531b44bcbe7fda1194a294f9681a7687bd05e9d74` |
| `Autograde-Portal-google.zip` | `d87a9f37f5ce44328570727a538603e289649bda4842a00ca03f01545fd742b4` |

Mac에서 ZIP을 받은 폴더로 이동해 일반 계정으로 실행하세요. Google 연동판은 첫 줄의 `standard`를 `google`로 바꿉니다.

```bash
edition=standard
zip="Autograde-Portal-$edition.zip"
shasum -a 256 "$zip"
```

지문 확인 후 다음 명령으로 내부 파일을 검사하고 새 폴더에 준비합니다. 표준판 499개, Google 연동판 500개가 확인됩니다.

```bash
python3.12 -ISB "$zip"
python3.12 -ISB "$zip" --prepare "portal-$edition"
```

생성된 폴더의 `Autograde-Institution-Python/START-HERE.md`에서 기관용 채점 이미지와 Python·Node.js·Docker·Nginx·HTTPS 인증서 등 설치 조건을 확인합니다. [Mac용 설치 절차](deployment-installers.md)를 따라 설치하고 [첫 관리자 상태 확인](first-class-install.md#첫-관리자-등록)을 거쳐 MFA를 등록하세요. 관리자 계정으로 시험 분반에 교수자 권한을 배정합니다.

## 교수자와 두 학생이 확인할 것

[모의 수업 자료와 덧셈 과제](first-class-install.md#교수자와-학생)를 사용하세요. 두 학생은 서로 다른 브라우저 프로필을 사용합니다.

| 실행 | 통과 기준 |
| --- | --- |
| 자료와 성적표를 미리 보고 공개합니다. | 공개 전에는 보이지 않습니다. 공개 후 학생 A와 B는 각각 자신의 PDF와 성적만 보고, 교수자 메모는 보이지 않습니다. |
| A는 IDE로 정답을 제출하고 100점이 나오면 60점 답안으로 다시 제출합니다. B는 제출하지 않습니다. | A에게 최신 60점과 이전 최고 100점이 보입니다. B에게는 미제출로 보입니다. |
| A가 새 브라우저 프로필에서 같은 수업에 로그인합니다. | [이전 화면에서 학번이 사라집니다](student-seat-turnover.md). 기존 IDE는 계속 결과를 조회할 수 있습니다. |
| A가 새 화면의 **IDE 연결 관리**에서 수업과 분반을 확인한 뒤 **이 수업의 IDE 연결 해제**를 누릅니다. | 기존 IDE가 다시 인증을 요구합니다. 웹에서 이전 제출과 성적은 그대로 조회됩니다. |
| 다음 학생에게 자리를 넘깁니다. | IDE 종료 후 실습실의 정리 정책에 따라 로컬 파일과 로그인이 정리되는지 실제 PC에서 확인합니다. 웹에서 연결을 끊어도 이미 내려받은 파일은 남을 수 있습니다. |

**기관 운영 전**에는 별도 장비에서 백업 복원을 시험하고, Google 연동을 쓸 경우 [실제 계정 및 동의 화면](../testing/google-classroom-session.md#기관의-실제-연동-점검)을 확인하세요. 이 판의 서명, 현장 인수, Ubuntu 배포와 운영 출하는 아직 승인 전입니다.
