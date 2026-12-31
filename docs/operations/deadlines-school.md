# 학교별 발급과 첫 수업 준비

**기관 평가용 · 학생별 마감판 `3d1ca87cd4ba`**
학교는 [수령](#학교에서-자료-받기)부터, 공급사는 [발급](#공급사에서-발급하기)부터 시작합니다. 학교별 자료에는 Python 채점기, 웹 포털, 오프라인 설치 파일과 해당 기종의 구성 목록이 있습니다. 실물 장비 인수와 운영·재배포 승인은 남아 있습니다.

| 가지고 있는 자료 또는 상황 | 시작 위치 |
| --- | --- |
| `Autograde-School-Intake-3d1ca87cd4ba.zip`과 학교별 `shipment` | 아래의 1단계 |
| ZIP만 받음 | 공급사에 학교와 장비에 맞는 `shipment`를 요청하세요. ZIP에는 수령 도구만 들어 있습니다. |
| 사용 중인 수업 서버의 갱신 | [기존 수업 갱신](deadlines-desk.md). **발급 번호 교체는 DB를 이전하지 않습니다.** 새 판으로 처음 시작해 스키마가 29가 되면 이전 서버로 열 수 없습니다. |
| `3405e7cc80d5`로 요청을 이미 만듦 | [직전 판 도구](school-intake.md)에서 마치거나 공급사에 교체를 신청하세요. 다른 버전의 폴더에 요청을 옮기지 마세요. |
| Git으로 설치한 파일럿 | [포털 실행과 점검](pilot-full-stack-launcher.md) |

## 학교에서 자료 받기

### 1. 받은 자료 확인

수업 서버로 쓸 Apple Silicon Mac 또는 Ubuntu 24.04 ARM64·AMD64에서 작업합니다. 일반 사용자 계정, Python 3.12 전체 패키지와 OpenSSH의 `ssh-keygen`이 필요합니다. 학교와 공급사의 시간 차이는 5분 이내로 맞춥니다.

1. 공급사에 등록된 연락 경로로 **기관 코드, 발급 번호, 설치판, 기종, 공급사 공개키 지문과 ZIP·도구의 SHA-256**을 확인합니다. 전달 매체 속 파일만으로 출처를 확인하지 마세요.
2. Bash에서 다음 명령으로 만든 폴더에 ZIP과 `shipment`를 두세요. 다른 사용자가 쓸 수 있는 폴더와 동기화 경로는 피하세요.

```bash
umask 077
work="$(mktemp -d "$HOME/Autograde-XXXXXXXX")"
cd "$work" && pwd -P
```

3. 압축을 풀기 전 ZIP, 압축을 푼 후 `tool/School-Intake.pyz`의 지문을 확인합니다. Mac에서는 `shasum -a 256 파일명`, Ubuntu에서는 `sha256sum 파일명`을 사용합니다. [이번 판의 대조값](../testing/deadlines-school.md#수령할-파일)과 다르면 실행을 중단합니다.
4. `tool/START.html`을 엽니다. 같은 작업 폴더에 `tool/School-Intake.pyz`, `shipment/order`와 `shipment/support`가 있어야 합니다. 링크를 사용하거나 내부 파일을 변경하지 마세요.

### 2. 상태 확인 요청

작업 폴더에서 다음 명령을 실행하고 **설치판 → 기관 코드 → 발급 번호 → 공개키 지문** 순서로 입력합니다. 설치판은 `standard` 또는 `google`입니다. 기관 코드의 `ORG-`, 발급 번호의 `ORD-`, 지문의 `SHA256:`을 포함하세요.

```bash
python3.12 -ISB tool/School-Intake.pyz
```

표시된 폴더에서 **`request.json`의 복사본 하나만** 공급사에 보냅니다. 첫 요청은 `checks/request-000001/request.json`입니다. 원본과 작업 폴더를 보관하세요. 터미널을 닫았으면 같은 위치에서 같은 명령으로 이어갈 수 있습니다.

### 3. 응답 확인과 설치 준비

공급사가 보낸 `response.json`과 `response.json.sig`를 해당 `request.json`과 같은 폴더에 넣고 위 명령을 반복합니다. 학교별 명세와 실행한 수령 도구의 지문, 서명 4개와 파일 11개, 이번 요청과 상태를 확인합니다. **유효**할 때 Enter로 확인만 마치거나 `yes`를 입력해 준비할 수 있습니다.

성공하면 표시된 `verified/classroom/START.html`을 엽니다. 첫 요청 기준으로 `checks/request-000001/verified/classroom` 아래에 다음 자료가 있습니다.

| 위치 | 다음 행동 |
| --- | --- |
| `receipt.json`, 상위 폴더의 `status.json` | 수령한 판·기종과 응답을 확인하고 원래 서명과 함께 보관합니다. |
| `components.html`, `grader-notices.txt` | 구성 목록과 고지, 검토가 남은 항목을 확인합니다. |
| `school/START.html`, `ready/`, 기종별 채점기 | 장비 준비, 채점기 확인, 새 서버 설치, 첫 관리자 설정과 백업 순서로 진행합니다. 설치 전에는 기존 서버가 없는지 확인하세요. |
| `school/site/START.html` | 설치 명세와 HTTPS 경로를 확인하고 관리자 화면의 수업 준비 결과를 대조합니다. 실제 좌석과 교내망 확인은 담당자가 별도로 기록합니다. |

수령 확인은 서버를 설치하거나 실행하지 않습니다. [첫 수업](first-portal-class.md)에서 합성 학생 두 명으로 실습한 후 [한 학생의 마감만 연장](individual-deadlines.md)해 보세요. 최초 접수 마감과 다른 학생 마감이 유지되는지, 재제출 후 최신 점수와 이전 최고점이 구분되는지 확인합니다.

**재시도** · 응답 두 파일 중 하나가 없으면 나머지 파일을 받아 다시 실행합니다. 다른 요청의 응답이거나 요청 후 24시간이 지났거나 다시 준비해야 한다면 `python3.12 -ISB tool/School-Intake.pyz --new`로 새 요청을 만드세요. 기존 준비 폴더는 유지됩니다. 취소·교체 통지를 받으면 작업을 중지하고 새 번호와 새 자료로 별도 폴더에서 시작합니다. 오프라인 응답은 작성 시점의 상태이며 이후 취소를 실시간으로 반영하지 않습니다.

## 공급사에서 발급하기

### 대장과 원본 확인

공급사 전용 일반 계정에서 Python 3.12 전체 패키지와 OpenSSH가 있는 Mac 또는 Ubuntu를 사용하세요. 로컬 디스크의 전용 폴더에서 SQLite 대장 **하나**를 사용합니다. 다른 PC에서 별도 대장을 만들면 중복 번호를 검출할 수 없습니다. Git 폴더, 배포 원본, 학교 전달 폴더 및 동기화 폴더 밖에 보관합니다.

저장소 루트의 Bash에서 아래를 실행하세요. 예시는 별도의 셸을 열고 한 단계씩 실행하는 기준입니다. 실패로 셸이 종료되면 공통 설정을 다시 실행하고 먼저 `show`로 상태를 확인합니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
base="$HOME/.autograde-ledger"
mkdir -p "$base"
base="$(cd "$base" && pwd -P)"
db="$base/orders.sqlite3"
autograde_school_ledger() { python3.12 -ISB scripts/deadlines_ledger.py "$@"; }
```

기존 대장은 **변경 전에 백업하고 원래 경로를 지정**합니다. 새 명령은 이전 행과 대장 스키마를 그대로 유지합니다. 두 판이 섞인 대장은 새 명령에서만 관리할 수 있습니다. 처음 만드는 경우에만 `autograde_school_ledger init --db "$db"`를 한 번 실행하세요. 기존 대장이 보이지 않으면 경로부터 확인합니다.

```bash
autograde_school_ledger show --db "$db"
copy="$(mktemp -d "$base/backup-XXXXXXXX")"
autograde_school_ledger backup --db "$db" --output "$copy/orders.sqlite3"
python3.12 -ISB scripts/build_deadlines_intake.py --media "$media" --check --review
```

승인 절차에서 `Autograde-Portal-Intake-3d1ca87cd4ba/delivery.json`과 `Autograde-Offline-Intake-3d1ca87cd4ba/offline.json`을 **같은 키**로 각각 서명합니다. OpenSSH Ed25519, SHA-512, `autograde-evaluation-v1@simultech-kr`를 사용합니다. 개인키는 발급 도구나 학교에 전달하지 않습니다. `00-Autograde-3d1ca87cd4ba.html`은 배포 파일과 구성 검토용 첫 화면입니다. 전체 고지와 재배포 검토는 남아 있습니다.

### 한 학교의 자료 만들기

기관·발급 번호는 각각 `ORG-`, `ORD-` 뒤에 영문 대문자와 숫자 12~24자를, 담당자는 `OP-` 뒤에 4~24자를 사용합니다. 이름과 학번은 넣지 마세요. 담당자 코드는 작업 기록용입니다. 자료 파일은 물리적 절대 경로로 입력합니다.

```bash
read -r -p '공개키 파일 > ' public
read -r -p 'delivery.json 서명 파일 > ' delivery_sig
read -r -p 'offline.json 서명 파일 > ' offline_sig
shipment="$(mktemp -d "$base/dispatch-XXXXXXXX")/shipment"
mkdir "$shipment"
read -r -p '담당자 코드 > ' actor
read -r -p '기관 코드 > ' org
read -r -p '발급 번호 > ' number
read -r -p '설치판 (standard, google) > ' edition
read -r -p '기종 (macos-arm64, ubuntu-arm64, ubuntu-amd64) > ' target
read -r -p '승인된 공개키 지문 (SHA256: 포함) > ' fingerprint
idargs=(--db "$db" --actor "$actor" --institution "$org" --order-id "$number")
parts=("${idargs[@]}" --media "$media" --shipment "$shipment")
orderargs=("${parts[@]}" --expect "$edition" --target "$target" --fingerprint "$fingerprint")
python3.12 -ISB scripts/build_deadlines_order.py issue \
  --media "$media" --desk "$media/Autograde-Offline-Intake-3d1ca87cd4ba" \
  --signature "$delivery_sig" --offline-signature "$offline_sig" \
  --public-key "$public" --output "$shipment/order" \
  --expect "$edition" --target "$target" --fingerprint "$fingerprint"
echo "$shipment"
```

신규 발급은 아래 명령을 사용합니다. **교체라면** 같은 명령 끝에 `--replaces "$original"`을 추가하세요. `original`에는 같은 기관의 기존 **유효** 번호를 지정합니다. 초안 단계에서는 이전 번호가 계속 유효합니다.

```bash
autograde_school_ledger draft "${orderargs[@]}"
```

출력된 명세 지문과 신청서, 기종, 수령 도구 지문을 대조합니다. 두 목록과 같은 키로 `support/dispatch.json`에 서명하세요. OpenSSH Ed25519, SHA-512, `autograde-dispatch-v1@simultech-kr`를 사용합니다. 명세 서명을 `$shipment/support/dispatch.json.sig`에 놓은 뒤 확정합니다. 교체 시 기존 번호의 교체 처리와 새 번호의 활성화가 한 트랜잭션으로 기록됩니다. 서명이 없거나 다르면 기존 번호가 유지됩니다.

```bash
autograde_school_ledger activate "${parts[@]}"
autograde_school_ledger release "${parts[@]}"
```

전달 직전에 `release_checked=true`와 `state=active`를 확인하고, 승인 범위에서 **`shipment`와 수령 ZIP만** 전달하세요. 대장과 내부 보고서는 제외합니다. 식별 정보와 지문은 별도 연락 경로로 알립니다. 명령은 자료를 외부로 전송하지 않습니다.

## 학교 요청에 답하기

먼저 요청을 보낸 기관과 해당 주문을 내부 절차로 확인합니다. `request.json`은 요청자 신원을 인증하지 않습니다. 학교가 보관한 요청의 복사본만 받습니다.

```bash
read -r -p '학교 요청 복사본 절대 경로 > ' request
reply="$(mktemp -d "$base/reply-XXXXXXXX")"
autograde_school_ledger respond --db "$db" --request "$request" --output "$reply/response.json"
echo "$reply"
```

`state`와 `response_sha256`을 확인한 후 외부 승인 절차에서 **응답 파일의 바이트 그대로** 서명합니다. 명세와 같은 키로 OpenSSH Ed25519, SHA-512, `autograde-dispatch-status-v1@simultech-kr`를 사용하고 `response.json.sig`를 같은 폴더에 둡니다.

```bash
read -r -p '승인된 공급사 공개키 파일 절대 경로 > ' public
autograde_school_ledger confirm --db "$db" --request "$request" --public-key "$public" \
  --response "$reply/response.json" --signature "$reply/response.json.sig"
```

`ok=true`, `reconciled=true` 및 응답 지문을 확인하고 **응답과 서명 두 파일만** 학교로 돌려줍니다. 취소와 교체 응답도 학교에 전달합니다. 초안에는 응답하지 않습니다. 그 사이 상태가 바뀌면 새 응답을 만들어 다시 서명합니다. 요청 후 24시간이 지났다면 학교가 요청을 다시 만들어야 합니다. 양쪽 시계의 오차는 5분 이내로 맞추세요.

학교에 이미 전달한 응답이나 실행 중인 서버는 원격 취소되지 않으므로 취소·교체 시 학교에 즉시 통지합니다.

## 교체 이력과 취소

```bash
view="$(mktemp -d "$base/view-XXXXXXXX")"
autograde_school_ledger report --db "$db" --output "$view/index.html"
echo "$view/index.html"
```

상단 숫자는 모든 판의 합계입니다. 버전, 상태와 기관·발급 번호를 조합해 검색하세요. 상세 화면에서 양쪽 번호와 처리 이력을 확인합니다. 이 화면은 생성 시점의 읽기 전용 기록입니다.

![두 판의 발급 번호와 처리 상태를 함께 보여 주는 합성 대장](../testing/assets/grade212/registry.png)

- **직전 판 초안**은 취소한 뒤 새 번호로 신규 발급합니다. 교체 초안이면 취소한 뒤 이전 유효 번호를 다시 지정하세요. 새 명령에서는 직전 판의 초안을 확정하거나 해당 판의 자료를 새로 출고할 수 없습니다.
- **교체 초안**은 기존 번호당 하나만 허용합니다. 원래 유효 번호를 취소해도 후속 초안은 자동 취소되지 않습니다. 둘 다 사용을 멈출 때는 각각 취소합니다.
- **발급 취소**는 `idargs`의 기관과 번호를 다시 확인하고 `autograde_school_ledger cancel "${idargs[@]}" --reason changed`로 진행합니다. 사유는 `mistake`, `withdrawn`, `lost`, `changed`, `other` 중 실제 사유로 지정합니다. 번호를 재사용하지 않습니다.

## 중단과 복구

| 상황 | 처리 |
| --- | --- |
| 작업이 중단됨 | `show`로 마지막 확정 이력을 먼저 확인합니다. 발급 번호가 이미 있으면 새로 등록하지 않습니다. |
| 현재 판의 서명된 자료가 있으나 대장에 기록되지 않음 | 원본 보관과 신청 내용을 확인하고, 미서명이라면 검토와 외부 명세 서명을 먼저 완료합니다. 번호가 실제로 미등록임을 확인한 후 `autograde_school_ledger adopt "${orderargs[@]}"`로 등록합니다. 교체 건은 `--replaces`도 지정합니다. 서명과 파일을 검증한 후 초안으로 등록됩니다. 이후 `activate`와 `release`를 거칩니다. |
| 동시 작업 또는 시각 오류 | 진행 중인 처리가 끝나면 다시 조회합니다. 기록 시각이 거꾸로 가면 장비 시계를 바로잡고 재확인합니다. |
| 서명·원본 불일치 | 전달을 중단합니다. 공급사 저장소, 주문 원본, 기종과 등록된 명세 지문을 대조하세요. 변경된 자료는 새 번호로 발급하세요. |
| 대장 손상·분실 | 모든 발급과 응답을 정지합니다. 아래 절차로 다른 경로에 복구하고 백업 이후의 변경과 취소 이력을 대조합니다. |

### 백업과 복원

발급 확정, 취소, 교체 후마다 새 백업과 출력 지문을 별도 보관합니다. 디스크 장애에 대비해 사내 승인 저장소에도 보관하고 접근 권한을 제한합니다. 복원 예시는 로컬 비공개 폴더의 백업 파일과 별도로 보관한 **그 백업의 SHA-256**을 사용합니다.

```bash
copy="$(mktemp -d "$base/backup-XXXXXXXX")"
autograde_school_ledger backup --db "$db" --output "$copy/orders.sqlite3"
echo "$copy/orders.sqlite3"
```

```bash
read -r -p '복원할 백업 절대 경로 > ' saved
read -r -p '백업의 SHA-256 > ' saved_sha
recovery="$(mktemp -d "$base/recovery-XXXXXXXX")"
autograde_school_ledger restore --db "$saved" --sha256 "$saved_sha" --output "$recovery/orders.sqlite3"
autograde_school_ledger show --db "$recovery/orders.sqlite3"
```

복원은 원본을 덮어쓰지 않습니다. **예전 백업에는 나중에 취소된 건이 유효로 남을 수 있습니다.** 별도 보관한 최신 처리 내역과 대조가 끝나기 전까지 복원본에서 응답하거나 출고하지 마세요. 이 대장은 신뢰할 수 있는 공급사 로컬 계정의 단일 작업 원장입니다. 관리자 변경을 방지하는 외부 감사 저장소나 자동 이중화는 제공하지 않습니다.
