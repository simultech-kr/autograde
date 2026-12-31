# 기관 전산 담당자용 인수와 현장 점검

**수업 서버 검토판 `abc69d6ee0b9`** · [설치·갱신·복귀](gradebook-install.md) · [교수자 안내](course-gradebook.md) · [검증 결과](../testing/gradebook-delivery.md)

이 절차와 인수·갱신 도구는 `abc69d6ee0b9` 전용입니다. 이 판에서 [수업 준비 점검판 `e0d6c0c18db4`로 갱신](readiness-update.md)할 때는 새 버전의 갱신 도구와 설치 ZIP을 함께 사용하세요.

학생 데이터가 없는 별도 시험 장비에서 진행합니다. 신규 설치 또는 `6927bcf50145`에서 동일한 판으로 갱신할 때 사용합니다. Git 파일럿으로 운영 중인 서버는 [파일럿 실행 안내](pilot-full-stack-launcher.md)를 확인하세요.

| 단계 | 준비물 | 끝나면 확인할 것 |
| --- | --- | --- |
| 1. 인수 | 인수 도구 ZIP, 기관이 요청한 전달 폴더, 따로 확인한 발행자 지문 | 서명, 설치판과 파일 일치 |
| 2. 설치 또는 갱신 | 준비한 소스 또는 갱신 안내서 | 새 판의 수업 서버와 Nginx가 실행되는지 확인 |
| 3. 현장 점검 | 별도 현장 점검 도구 ZIP | 설치 파일과 내부·HTTPS 경로를 각각 확인 |
| 4. 실습실 검수 | 시험 학생 두 명, 실습실 두 좌석, 교수자 계정 | 미확인 항목이 표시된 현장 점검 기록 |

두 점검 도구는 따로 풉니다. 두 ZIP 모두 학생에게 제공하지 않습니다. 기관 장비의 일반 설치 계정과 Bash, Python 3.12, `/usr/bin/ssh-keygen`을 준비하세요.

## 1. 인수

승인된 별도 경로에서 **도구의 SHA-256과 발행자 공개키 지문**을 확인하세요. 다음 값은 검토한 파일을 식별합니다. 전달 폴더에서 새로 계산한 공개키 지문만으로 공급자를 확인할 수 없습니다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Portal-Intake-abc69d6ee0b9.zip` | `55bf23b99ae00d48772cfae08d0d90b42487a5a34140a8772e943245064e6950` |
| 인수 도구의 `SHA256SUMS` | `e657a74c571b8690ad94a81806ad6e4b3070075c70f9d50ad9d1779a8bb3da97` |
| `Autograde-Portal-Site-Check-abc69d6ee0b9.zip` | `e8ffc22ad2beb7728a4ffcfdc1fc6b42df24703dd5df7ca3653f06b85cc95460` |
| 현장 점검 도구의 `SHA256SUMS` | `0a9121d2645012b7ed496ca16be39b908acac119f7f7e11f79b82849e1a4ebd1` |

1. Ubuntu에서는 `sha256sum`, Mac에서는 `shasum -a 256` 뒤에 ZIP의 파일명을 써서 지문을 대조합니다. 일치하면 빈 폴더에 풀고 같은 방식으로 `SHA256SUMS`의 지문을 확인합니다.
2. 각 도구 폴더에서 Ubuntu는 `sha256sum --strict -c SHA256SUMS`, Mac은 `shasum -a 256 -c SHA256SUMS`를 실행합니다. 인수 도구는 세 파일, 현장 점검 도구는 두 파일 모두 `OK`여야 합니다.
3. 공급사에서 받은 전달 폴더에는 표준판 또는 Google 연동판 서버 ZIP 하나, `Autograde-Portal-Maintenance-abc69d6ee0b9.zip`, `delivery.json.sig`, `publisher.pub`만 있어야 합니다. 개인키, 수강생 명단, 설치 설정은 받지 않습니다.
4. 인수 도구의 `START.html`을 열어 작업 종류와 신청한 판을 선택합니다. 같은 폴더에서 화면의 Bash 명령을 실행합니다. 전달 폴더의 절대 경로와 **별도로 받은 공개키 지문**을 입력합니다. 원본 서명 확인에 실패하면 멈추세요.
5. 확인 후 도구와 전달 폴더 바깥의 **아직 존재하지 않는 경로**를 지정합니다. 준비 폴더는 도구가 만듭니다. 경로에 공백이 있어도 입력창에는 따옴표를 넣지 않습니다.

## 2. 설치 또는 갱신

- **처음 설치** 시 `Autograde-Institution-Python/START-HERE.md`에서 시작합니다. 준비 결과는 표준판 499개, Google 연동판 500개입니다.
- **같은 판 갱신** 시 준비 경로가 `media`입니다. 아래 `Autograde-Portal-Maintenance-abc69d6ee0b9` 폴더의 Ubuntu용 `START.html` 또는 `Mac.html`을 엽니다. [백업과 복원 연습, 성적표 복원 초안 확인](gradebook-install.md#갱신과-검수)을 거치세요.

## 3. 현장 점검

현장 점검 도구의 `START.html`을 엽니다. [PC 화면](../testing/assets/grade176/guide/site-1366.png)과 [모바일 화면](../testing/assets/grade176/guide/site-390.png)을 참고하세요. 서비스 접속 검사는 서버에서 실행합니다. 결과 화면은 오프라인으로 동작합니다.

1. 설치판을 선택하고 **파일만 → 명령 복사**를 누릅니다. 현장 점검 도구 폴더에서 Bash에 붙여넣습니다. 경로를 물으면 `installation.json`과 `deployment.json`이 있는 실제 서버 폴더의 절대 경로를 입력합니다.
2. 터미널의 마지막 JSON 한 줄을 **점검 결과**에 붙여넣고 **결과 확인하기**를 누릅니다. 출력에는 신청한 판과 목표 버전이 표시됩니다. `installation=verified`여야 설치 자료가 일치합니다.
3. 파일이 일치하면 실행 중인 서버에서 **파일과 접속**을 선택해 새 명령을 실행합니다. 이 명령은 기존 서버의 `deploy.py check`로 내부와 설정된 HTTPS 주소에 요청합니다. 서버를 시작하거나 재설정하지 않습니다.
4. 새 결과를 입력해 **내부 8건, HTTPS 8건**을 확인합니다. HTTPS 점검도 서버에서 실행되므로 실습실 PC에서 실제 주소를 열어 학교망과 인증서를 따로 확인합니다.

| 나타난 상태 | 다음 조치 |
| --- | --- |
| `routes=not_checked` | 파일 대조만 했거나 파일 대조에서 중단됐습니다. `ok=true`여도 접속 성공으로 판단하지 않습니다. |
| `installation=release` 또는 `edition` | 도구 버전, 설치 경로, 처음 설치한 판을 대조합니다. |
| `state` 또는 `changed` | 전환 중단 기록·작업 중 여부를 확인합니다. [복구 절차](gradebook-install.md#복귀가-중단될-때)를 따릅니다. |
| `source`, `python` 또는 `web` | 해당 설치 구성과 승인한 자료를 대조합니다. 실행 중 파일을 교체하지 않습니다. |
| 내부 성공, HTTPS 일부 실패 | 실패 목록에서 경로별 안내를 엽니다. 예를 들어 `api_route`만 실패하면 Nginx의 `/v1/healthz` 전달과 IDE API 주소를 확인합니다. |
| `routes=invalid` | 결과가 없거나 형식이 달랐습니다. 사용 중인 서버 버전, 설치 상태와 실행 계정을 확인하고 전체 명령을 다시 실행합니다. |

설치 확인 프로그램은 검토한 소스 목록과 파일, 설치된 Python 프로그램, 주요 Next.js 빌드 파일과 서버에 기록한 지문을 대조합니다. 학생 DB를 열거나 계정·인증서를 전송하지 않습니다. 이 결과는 서버의 모든 파일이나 외부 접속 가능성을 보증하지 않습니다.

## 4. 실습실 검수

### 여러 학생이 동시에 제출할 때

교수자 PC에서 [모의 수업 점수 대조](../guide/class-scores.html)를 내려받아 브라우저로 엽니다. HTML 파일 하나로 사용할 수 있습니다. 점수 대조는 오프라인에서 진행합니다. 수업 등록·과제 제출과 정산 파일 받기에는 시험 서버가 필요합니다.

1. **시험 분반 준비**에서 20·40·60명 중 인원을 선택하고 **연습용 명단 받기**를 누릅니다. 실제 학생이 없는 별도 시험 서버를 사용합니다. 학번 `998000`부터 시작하며, 첫 절반은 IDE, 나머지는 웹으로 진행합니다. 운영 명단에 추가하지 마세요.
2. [수강 등록과 과제 준비](first-portal-class.md#교수자)를 따라 연습 계정을 활성화합니다. 시험 분반에는 덧셈 예제 하나만 공개합니다. 점검표에서 **과제 만들기와 두 차례 제출 방법**을 펼쳐 1번 좌석부터 홀수·짝수에 맞는 답안을 사용합니다.
3. 함께 제출한 뒤 결과가 모두 공개되면 **학기 정산 → 최신 제출 → 전체 학생 점수 CSV**를 받습니다. 재제출 전에 `첫제출.csv`로 보관하세요. 두 번째에는 답을 서로 바꿉니다. 모두 공개되면 최신 제출과 공개 최고점 기준으로 각각 `재제출.csv`와 `최고점.csv`를 받습니다. 세 파일을 엑셀에서 다시 저장하지 마세요.
4. 점검표에서 세 파일을 순서에 맞게 선택합니다. 좌석별 예상 점수와 총점을 대조합니다. 틀린 경우 안내하는 좌석의 **접수번호와 공개 상태**부터 확인하세요. 파일을 교체하면 다시 대조합니다. CSV에는 분반과 반영 기준이 없어 다른 수업에서 받은 파일을 완전히 구별할 수 없습니다.
5. 학생 화면의 이전 최고점, 학생당 접수 2건, 내려받은 제출 코드까지 확인합니다. 학기 정산의 최신 점수에는 미공개 결과도 포함될 수 있습니다. 점검표의 점수 일치만으로 공개 완료를 판단하지 마세요. 인쇄본 확인 후 **초기화**하고 연습 파일은 기관 기준에 따라 정리하세요.

접수와 결과 공개에 걸린 시간은 각각 기록하세요. 접수번호가 있으면 결과가 늦어도 다시 제출할 필요가 없습니다. 담당자는 **서버·실습실 운영**에서 작업자와 가장 오래 기다리는 접수 건을 확인합니다. [동시 제출 40명 시험](../testing/gradebook-class.md)의 수치는 전용 Mac 한 대에서 측정했습니다.

### 좌석 교대와 복구

교수자는 [첫 수업](first-portal-class.md#교수자)과 [성적표 복원](course-gradebook.md#이전-공개본으로-되돌리기)을 확인합니다. [학생 교대](seat-handover.md)와 백업 복원은 실제로 확인한 항목만 체크합니다. 화면을 닫기 전에 **인쇄 · PDF 저장**을 누르고 브라우저의 머리글·바닥글을 끕니다. 파일 경로나 계정 정보가 포함되지 않았는지 확인하고 보관하세요.

지원 요청에는 설치판, 도구의 버전, 실패한 항목과 점검 결과만 포함합니다. 원본 로그나 학번, 학생 제출물, 서명 키는 포함하지 않습니다. 점검표만으로 운영 승인이 이루어지지 않습니다.

## 공급사 발행

승인 담당자는 저장소 루트에서 다음 명령으로 검토한 파일을 대조합니다. `catalog`는 폴더가 없을 때만 실행하고 기존 설치·점검 파일은 유지합니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
desk="$media/Autograde-Portal-Intake-abc69d6ee0b9"
if [ ! -e "$desk" ]; then
  python3.12 -ISB scripts/build_gradebook_delivery.py catalog --media "$media" --desk "$desk"
fi
python3.12 -ISB scripts/build_gradebook_delivery.py verify --media "$media" --desk "$desk"
python3.12 -ISB scripts/build_gradebook_delivery.py bundle --media "$media" --desk "$desk"
python3.12 -ISB scripts/build_gradebook_site.py --output "$media/Autograde-Portal-Site-Check-abc69d6ee0b9" --check
```

검토 목록 `delivery.json`의 SHA-256은 `bacb1509a998bec4e0a9f67fcdfb4b7a1ab9916f787ab1d33e019c88495ae329`입니다. 서명 대상은 두 서버 ZIP과 갱신 도구 ZIP을 명시한 이 목록의 원본 바이트입니다. 별도 서명 환경에서 승인된 Ed25519 키와 OpenSSH 분리 서명, 네임스페이스 `autograde-evaluation-v1@simultech-kr`, SHA-512를 사용합니다. 현장 점검 도구와 인수 도구의 지문은 별도 경로로 확인합니다.

아래 발행 단계는 승인된 공개키와 서명이 있는 경우에만 사용합니다. `signed`는 공개키와 서명이 있는 경로, `pin`은 승인된 공개키 지문, `order`는 매체 밖의 새 절대 경로입니다. Google 연동판은 `--expect google`로 지정합니다.

```bash
python3.12 -ISB scripts/build_gradebook_delivery.py issue \
  --media "$media" --desk "$desk" --expect standard \
  --signature "${signed:?}/delivery.json.sig" --public-key "$signed/publisher.pub" \
  --fingerprint "${pin:?}" --output "${order:?}"
```

`ok`와 `signature_verified`가 모두 참인지 확인합니다. 시험용 임시 서명과 시험 주문은 실제 공급에 사용하지 않습니다.
