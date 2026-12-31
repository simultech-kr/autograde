# Ubuntu에서 첫 Python 수업 시작하기

> **운영 이력판 `3405e7cc80d5`을 받으셨나요?** [이 판의 설치 도우미](history-desk.md)에서 시작하세요. 아래 안내는 이전 첫 수업판의 파일과 기록을 확인할 때 사용합니다.

**검토판 `7b9bba1fb0d4`** · [설치 파일 수령과 점검표](first-class-intake.md) · [검증 범위](../testing/first-class-ubuntu.md) · [교수자와 학생의 실습](first-class-install.md#교수자와-학생) · [원본 서버를 잃었을 때](first-class-recovery.md)

신규 설치는 수업 자료가 없는 별도 Ubuntu 24.04 서버에서 진행합니다. 복원할 때는 [비상 복구 절차](first-class-recovery.md)로 시작하세요. 운영 서버를 이 절차로 덮어쓰지 마세요. 이 판은 합성 계정으로 평가하는 내부 검토판입니다.

## 1. 받을 설치 파일 결정

서버에서 `dpkg --print-architecture`를 실행해 CPU를 확인합니다. 학생 PC의 CPU는 설치 파일 선택에 영향을 주지 않습니다.

| 수업 방식 | 서버가 `amd64` | 서버가 `arm64` |
| --- | --- | --- |
| 학번과 비밀번호 사용 | `standard-amd64` | `standard-arm64` |
| Google 계정이나 Classroom 사용 예정 | `google-amd64` | `google-arm64` |

전산 담당자는 해당 조합의 `Autograde-Classroom-7b9bba1fb0d4-…zip` **한 개**를 받습니다. 발행자 공개키 지문은 별도 경로로 확인합니다. 기관 인수 시 `VERIFY.html`의 서명 검증을 먼저 마쳐야 합니다. 검증 실패 시 압축을 풀거나 실행하지 마세요. 이 검토판에는 발행자 서명이 없습니다.

## 2. 새 서버에 설치

1. [안내 도구](first-class-intake.md)의 `Classroom.pyz prepare`로 서명된 ZIP을 새 비공개 폴더에 준비합니다. 설치판에는 비공개 채점 자료가 들어 있습니다. 학생에게 전달하지 마세요.
2. 폴더의 `START.html`을 열고 **파일 확인**부터 순서대로 진행합니다. 포함된 서버 ZIP, 런타임과 운영 도구는 같은 판을 사용합니다. 다른 판의 파일을 섞지 마세요.
3. 안내에 따라 설치 경로, HTTPS 주소, 인증서 경로와 포트를 입력합니다. 사전 점검 실패 시 원인을 해결하고 점검부터 다시 실행합니다. 설치 성공 시 `installed`이고 서버는 중지 상태입니다.
4. 같은 터미널에서 관리 명령을 준비한 후 `setup-status` 결과에 따라 진행합니다.

| `result.first_admin` | 다음 행동 |
| --- | --- |
| `create` | `init-admin`으로 첫 관리자를 등록합니다. |
| `resume` | 동일한 관리자 등록을 이어갑니다. 설치 폴더를 지우지 마세요. |
| `ready` | 관리자 등록을 건너뛰고 서버를 시작합니다. |
| `restore-pending` | 등록과 기동을 멈추고 [교체 장비 복원 절차](first-class-recovery.md)를 따릅니다. |

등록 후 `ready`를 확인합니다. `start`와 `status`를 실행하고 설치 폴더의 HTTPS 안내에 따라 프록시와 인증서를 확인한 뒤 `check`를 실행합니다. 학교의 기존 프록시나 DNS 설정 변경은 전산 담당자와 협의합니다. `/instructor/login`에서 관리자 MFA를 등록하고 교수자 개인 계정에 해당 분반 권한을 부여하세요.

## 3. 교수자와 수업 인수

교수자 홈의 **모의 수업 준비 → 모두 받기**에서 자료를 받습니다. 시험 분반 한 개에 모의 학생 두 명을 등록하고 [덧셈 과제 절차](first-class-install.md#교수자와-학생)를 진행하세요.

- 첫 학생이 정답을 제출하면 100점입니다. 부분 정답을 다시 제출하면 **최신 60점, 이전 최고 100점**이어야 합니다.
- 다른 학생은 미제출입니다. 자신의 파일과 성적만 확인할 수 있어야 합니다.
- 첫 실수업 전 별도 매체로 [백업과 파기 기록](first-class-recovery.md)을 보관하고 교체 장비에서 복원 연습을 합니다. 복원이 끝나면 MFA, 학생별 자료, 두 제출 기록을 다시 대조합니다.
- Google 연동판은 기관 OAuth 설정과 각 기능의 접근 권한을 따로 확인합니다. 외부 로그인, Classroom 승인 및 철회는 기관 시험 계정으로 추가 검증합니다.

중지된 서버에서 파기 이력 내보내기가 거부되면 백업과 원본을 보존하세요. SQLite의 `-wal`, `-shm`, `-journal`을 직접 지우지 마세요. 담당자가 정상 종료 및 미반영 변경 여부를 확인한 뒤 최신 백업과 복구 기록을 다시 만드세요.

## 공급사 내부 검토용 ZIP 한 개 만들기

[원본 대조](../testing/first-class-ubuntu.md#설치-원본-대조)를 먼저 통과한 작업 PC에서 실행합니다. 예시는 표준판 AMD64입니다. `edition`과 `arch`를 표에서 고릅니다. 원본 폴더 밖에 새 작업 경로가 필요합니다.

```bash
set -eu
umask 077
media=$(cd ../output && pwd -P)
r=7b9bba1fb0d4
edition=standard
arch=amd64
review=$(mktemp -d "$PWD/build/first-ubuntu.XXXXXXXX")
python3.12 -ISB scripts/build_publication_handoff.py pack --release "$r" \
  --media "$media" --catalog "$media/Autograde-Ubuntu-Delivery-$r" \
  --directory "$review/selected" --edition "$edition" --arch "$arch"
printf '%s\n' "$review/selected"
```

이 명령은 요청한 ZIP을 남깁니다. 검증 목적이면 [한 번에 한 개만 검사하고 자동 정리](../testing/first-class-ubuntu.md#설치-안내-화면)하세요. 실제 기관용 발행에는 승인된 목록 서명, 공개키와 별도 확인한 지문이 필요합니다. `issue`가 검증에 실패하면 발행을 중단합니다.
