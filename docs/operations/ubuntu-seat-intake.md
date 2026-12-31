# Ubuntu 수업 서버 설치와 공용 좌석 인수

**새 Ubuntu 24.04 시험 서버에 Python 수업용 `2dd0e0b5835f`를 설치하는 절차입니다.** 전산 담당자는 장비와 전달 파일을, 교수자는 모의 분반의 수령·재제출·자리 교대를 확인하세요. 실제 명단과 학생 제출물은 사용하지 않습니다.

| 담당 | 열어 볼 화면 | 통과 기준 |
| --- | --- | --- |
| 전산 담당자 | [설치 전 점검](../testing/assets/seat151/readiness.html) | 장비의 CPU, 필수 프로그램과 저장 공간을 확인하고 차단 사유를 해소합니다. |
| 전산 담당자 | [자료 수령과 서명 확인](../testing/assets/seat151/receive.html) | 주문한 CPU와 판의 두 ZIP, 서명, 발행자 지문이 일치합니다. |
| 전산 담당자와 교수자 | [인수 점검표](../testing/assets/seat151/handover.html) | 모의 학생 두 명의 제출·성적·개인 자료가 구분되고 자리 교대 후 첫 학생 정보가 보이지 않습니다. |

세 HTML 파일을 내려받아 브라우저에서 열 수 있습니다. 화면에서 배포 자료를 요청할 때 필요한 이름과 명령을 확인합니다. 설치 원본과 서명은 공급사에서 별도로 받습니다. 파일이 없으면 설치를 보류하세요.

**기존 서버를 사용한다면** [설치판과 버전 확인](institution-operations.md#설치판-확인과-지원-요청)을 먼저 진행하세요. `f4ae05bfd427`의 동일 장비 갱신에는 [갱신과 복귀 절차](ubuntu-seat-update.md)를 사용하세요. 다른 판이나 Git으로 실행하는 파일럿에는 이 신규 설치 절차를 적용하지 않습니다.

## 1. 설치판 선택

일반 계정으로 설치할 Ubuntu 장비에서 `dpkg --print-architecture`를 실행하세요. 표준판은 자체 계정으로 수업합니다. Google 연동판에서도 Google 로그인과 Classroom은 기관 설정에서 각각 선택합니다. 실제 Google 서비스의 권한 승인과 로그인 시험은 별도로 진행하세요.

| 명령 결과 | 표준판 | Google 연동판 |
| --- | --- | --- |
| `amd64` (Intel·AMD 64비트) | `standard-amd64` | `google-amd64` |
| `arm64` | `standard-arm64` | `google-arm64` |

**설치 전 점검**에서 해당 조합을 선택해 도구를 내려받고 안내에 따라 장비만 먼저 검사합니다. 설치 후 백업과 갱신에 쓸 여유 공간도 확보하세요. ZIP 크기만으로 설치 공간을 계산하지 마세요.

## 2. 두 ZIP과 서명 받기

1. 기관에서 신뢰하는 독립 경로로 `Autograde-Ubuntu-Intake-2dd0e0b5835f` 폴더와 `SHA256SUMS`의 SHA-256, 발행자 공개키 지문을 확인하세요. 전산 담당자 전용 작업 사본을 만들고 그 안에서 `sha256sum SHA256SUMS` 결과를 대조합니다. 일치하면 `sha256sum -c SHA256SUMS`로 세 파일을 검사하세요.
2. `RECEIVE.html`에서 선택한 설치 ZIP 한 개와 `Autograde-Tools-2dd0e0b5835f.zip`, `delivery.json.sig`, `publisher.pub` 네 파일을 작업 사본 아래 `delivery`에 넣으세요. 비공개 채점 자료가 들어 있으므로 학생에게 전달하지 마세요.
3. 장비와 파일을 함께 점검합니다. 파일 이름·크기 대조가 끝나도 서명 확인이 남아 있습니다. 아래 예시는 표준판 Intel·AMD 서버용입니다. 다른 조합은 위 표에 맞게 `edition`을 변경하세요.

```bash
umask 077
edition=standard-amd64
read -r -p "독립 경로에서 확인한 발행자 공개키 지문 " fingerprint
python3.12 -ISB Receive.pyz prepare --delivery delivery --expect "$edition" \
  --fingerprint "$fingerprint" --output autograde-new
```

## 3. 새 서버 설치와 대조

준비가 성공하면 **`autograde-new/START.html`**을 열고 순서대로 진행합니다. 기존 폴더가 있거나 서명이 다르면 새로 받은 원본과 주문 정보를 확인하세요. 설치 경로는 수령 폴더와 준비 폴더 밖에 지정합니다. 설치 중 중단되면 해당 폴더를 보존하고 `inspect`가 `retry_available`을 반환하는 경우에만 **실패 후 재시도**를 진행합니다.

설치 완료 후 같은 터미널의 수령 폴더에서 다음을 실행하세요.

```bash
read -r -p "설치 폴더의 절대 경로 " root
python3.12 -ISB Receive.pyz installed --delivery delivery --expect "$edition" \
  --fingerprint "$fingerprint" --directory "$root"
```

파일이 일치하면 `START.html`의 첫 관리자 등록과 접속 점검을 진행합니다. 설치가 완료됐어도 계정 등록은 별도입니다. 창을 닫았거나 `already_installed`가 보이면 [첫 관리자 점검과 재개](first-start.md)에서 다음 단계를 확인합니다. [첫 수업 시작하기](first-portal-class.md)에 따라 모의 분반에 시험 계정 두 개를 등록합니다.

## 4. 같은 좌석에서 두 계정 대조

1. 교수자가 새 실습을 공개하고 학생별로 구분할 수 있는 시험 자료와 점수를 배정합니다. 수업 현황판에서 첫 학생이 수락만 했을 때 제출 0명, 첫 제출 후 1명인지 확인하세요.
2. 첫 학생이 첫 답안보다 낮은 점수를 받게 재제출합니다. 제출 인원은 1명이고 제출 이력은 2건이어야 합니다. 최신 점수와 이전 최고점이 서로 다른 답안에 연결되는지 확인하세요.
3. 작성 중 로그아웃을 눌렀다가 취소해 답안이 남아 있는지 확인합니다. 필요한 작업을 저장한 뒤 로그아웃을 완료하고 IDE를 종료합니다. 같은 PC에서 뒤로 가기·새로고침으로 첫 학생 정보가 다시 나타나는지 확인하세요.
4. 다음 학생이 같은 브라우저로 로그인합니다. 두 번째 계정의 자료와 점수만 보이고 첫 학생의 코드와 접수 내역이 보이지 않아야 합니다. 브라우저나 IDE에서 따로 내려받은 사본은 직접 확인하고 정리하세요.
5. 다른 학생의 자료가 보이면 해당 좌석 사용을 중지하고 담당자에게 알리세요. [인수 점검표](../testing/assets/seat151/handover.html)에 이름·학번·답안이나 인증정보를 남기지 마세요.

**승인 범위**는 합성 자료를 사용한 도입 검토입니다. 기관의 실제 네트워크, 브라우저와 IDE, 백업 복구, 발행자 서명과 별도 [출시 조건](commercial-readiness.md)을 확인한 후 실제 수업을 시작하세요. [시험 근거와 공급사 절차](../testing/ubuntu-seat-intake.md)
