# 학교별 발급 대장과 설치 전 확인

**기관 평가용 · 운영 출하 보류** · 수업 서버 `3405e7cc80d5`와 해당 서버용 Python 채점기를 전달하는 공급사가 사용합니다. 학교 측 절차는 [설치 전 확인 안내](../../scripts/school_ledger/README.md)에 있습니다. 실제 공급사 서명, 재배포 권리, 실물 설치와 기관 인수는 별도 승인 항목입니다.

## 누가 어디까지 처리하나요?

| 작업 | 담당자 | 다음 단계로 넘어가는 조건 |
| --- | --- | --- |
| 접수와 초안 등록 | 공급사 발급 담당자 | 같은 대장에 발급 번호가 없고 두 공통 목록의 서명이 맞음 |
| 명세 서명과 발급 확정 | 승인된 서명 담당자와 발급 담당자 | 주문과 명세, 서명 3개 및 자료 11개가 일치함 |
| 전달 직전 대조 | 공급사 출고 담당자 | 여전히 유효하고 등록 당시 명세와 일치함 |
| 상태 요청 | 학교 전산 담당자 | 받은 자료와 별도 경로로 확인한 기관·번호·공급사 지문이 맞음 |
| 응답 작성과 서명 | 공급사 | 학교 요청 원본과 일치하고 전달 직전에도 같은 상태임 |
| 설치 준비 | 학교 전산 담당자 | 요청 후 24시간 이내, 상태가 유효하고 서명 4개가 모두 확인됨 |

상태 조회는 네트워크 연결 없이 파일을 교환합니다. **설치 준비 직전에 확인**하세요. 응답의 시각은 공급사가 상태를 읽어 응답을 작성한 시점입니다. 학교가 받은 뒤 발생한 취소는 새 요청을 해야 알 수 있습니다. 기존 인수 도구, 이미 풀린 파일이나 실행 중인 서버를 원격으로 차단하지 않습니다. 취소·교체 시 학교에도 즉시 별도 통지하세요. 계약 유효성이나 실제 학교 담당자 확인은 별도로 진행합니다.

## 대장 한 개로 시작하기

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
ledger() { python3.12 -ISB scripts/school_ledger/main.py "$@"; }
```

신규 대장을 만드는 경우에만 아래를 한 번 실행합니다. 기존 대장이 보이지 않으면 경로와 백업을 확인하세요.

```bash
ledger init --db "$db"
```

```bash
ledger show --db "$db"
view="$(mktemp -d "$base/view-XXXXXXXX")"
ledger report --db "$db" --output "$view/index.html"
echo "$view/index.html"
```

표시된 HTML을 열면 유효·초안·교체·취소 건수를 보고 기관이나 번호로 검색할 수 있습니다. 행을 선택하면 한국 시간으로 처리 순서와 담당자 코드, 사유 및 교체 전후 번호를 확인합니다. HTML은 생성 시점의 내부 기록입니다. 최신 상태가 필요하면 다시 만드세요. 대장과 보고서는 학교에 보내지 않습니다. `show`는 공개키 지문을 제외한 이력을 UTC로 출력합니다.

## 주문 등록과 확정

1. [공통 자료 서명과 준비](offline-order.md#공급사에서-준비할-때)를 마칩니다. 새 `shipment` 안에는 `order` 폴더 하나만 있어야 합니다. `order` 안에 `portal`과 `offline`이 있어야 합니다.
2. 기관 코드와 새 발급 번호는 각각 `ORG-`, `ORD-`에 영문 대문자·숫자 12~24자를 붙입니다. 담당자 코드는 `OP-`에 영문 대문자·숫자 4~24자를 붙입니다. 학생 정보나 이름은 넣지 마세요. 담당자 코드는 기록용으로 입력하며 사내 사용자 인증은 운영체제 계정과 별도 승인 절차에서 관리합니다.
3. 다음 명령으로 등록합니다. `shipment`는 물리적 절대 경로를 입력합니다. 변수는 이후 단계에서 그대로 사용합니다.

```bash
read -r -p '담당자 코드 > ' actor
read -r -p '기관 코드 > ' org
read -r -p '발급 번호 > ' number
read -r -p 'shipment 절대 경로 > ' shipment
read -r -p '설치판 (standard, google) > ' edition
read -r -p '기종 (macos-arm64, ubuntu-arm64, ubuntu-amd64) > ' target
read -r -p '승인된 공개키 지문 (SHA256: 포함) > ' fingerprint
idargs=(--db "$db" --actor "$actor" --institution "$org" --order-id "$number")
parts=("${idargs[@]}" --media "$media" --shipment "$shipment")
orderargs=("${parts[@]}" --expect "$edition" --target "$target" --fingerprint "$fingerprint")
ledger draft "${orderargs[@]}"
```

4. `state=draft`를 확인하세요. [명세 서명 절차](school-dispatch.md#공급사에서-준비하기)에 따라 `support/dispatch.json`의 신청 정보와 출력된 `dispatch_sha256`을 대조합니다. 두 공통 목록과 같은 승인 키로 외부에서 서명하고 `support/dispatch.json.sig`를 둡니다. 서명은 OpenSSH Ed25519, SHA-512, `autograde-dispatch-v1@simultech-kr`를 사용합니다. 대장 도구는 개인키를 받지 않습니다.
5. 다음 두 명령을 실행합니다. `activate`는 발급 확정입니다. `release`는 **전달 직전** 실행합니다. `ok=true`, `state=active`와 `release_checked=true`를 확인하세요. 자동 전송이나 학교 수령 확인이 이뤄지지는 않습니다.

```bash
ledger activate "${parts[@]}"
ledger release "${parts[@]}"
```

6. 승인 범위 안에서 `shipment`와 별도 상태 확인 도구 `Autograde-Dispatch-Status-3405e7cc80d5.zip`을 학교에 전달합니다. [검증한 ZIP과 도구의 지문](../testing/dispatch-ledger.md#확인-도구), 신청 정보와 승인 키 지문은 학교가 별도 연락 경로에서 받게 합니다. 기존 명세에는 기존 수령 도구 지문이 남습니다. 새 ZIP은 같은 검증 코드와 그 지문을 사용하며 학교가 **새 도구의 지문도 독립적으로 확인**해야 합니다.

## 학교 요청에 답하기

먼저 요청을 보낸 기관과 해당 주문을 내부 절차로 확인합니다. `request.json`은 요청자 신원을 인증하지 않습니다. 학교가 보관한 요청의 복사본만 받습니다.

```bash
read -r -p '학교 요청 복사본 절대 경로 > ' request
reply="$(mktemp -d "$base/reply-XXXXXXXX")"
ledger respond --db "$db" --request "$request" --output "$reply/response.json"
echo "$reply"
```

`state`와 `response_sha256`을 확인한 후 외부 승인 절차에서 **응답 파일의 바이트 그대로** 서명합니다. 명세와 같은 키로 OpenSSH Ed25519, SHA-512, `autograde-dispatch-status-v1@simultech-kr`를 사용하고 `response.json.sig`를 같은 폴더에 둡니다.

```bash
read -r -p '승인된 공급사 공개키 파일 절대 경로 > ' public
ledger confirm --db "$db" --request "$request" --public-key "$public" \
  --response "$reply/response.json" --signature "$reply/response.json.sig"
```

`ok=true`, `reconciled=true` 및 응답 지문을 확인하고 **응답과 서명 두 파일만** 학교로 돌려줍니다. 취소와 교체 응답도 학교에 전달합니다. 초안에는 응답하지 않습니다. 그 사이 상태가 바뀌면 새 응답을 만들어 다시 서명합니다. 요청 후 24시간이 지났다면 학교가 요청을 다시 만들어야 합니다. 양쪽 시계의 오차는 5분 이내로 맞추세요.

## 취소와 교체

- **취소**할 때에는 해당 번호의 `idargs`를 확인하세요. 사유는 `mistake`(발급 오류), `withdrawn`(신청 철회), `lost`(분실), `changed`(신청 변경), `other`(기타) 중 하나입니다. 취소를 되돌리거나 번호를 다시 쓰지 않습니다.

```bash
ledger cancel "${idargs[@]}" --reason lost
```

- **교체**할 때에는 같은 기관의 새 번호와 새 자료 위치로 변수를 다시 설정하고 위 `draft` 대신 아래 명령을 실행합니다. 원래 건은 새 건의 명세를 서명하고 `activate`가 성공하는 순간 교체됩니다. 기존 건 하나에 교체 초안 한 개만 허용합니다. 기존 건을 먼저 취소한 경우에는 관련 초안도 취소하고 새 건으로 발급합니다.

```bash
read -r -p '교체할 기존 유효 번호 > ' original
ledger draft "${orderargs[@]}" --replaces "$original"
```

## 중단과 복구

| 상황 | 처리 |
| --- | --- |
| 작업이 중단됨 | `show`로 마지막 확정 이력을 먼저 확인합니다. 발급 번호가 이미 있으면 새로 등록하지 않습니다. |
| 이전 방식의 서명된 자료가 있거나 초안 생성 뒤 대장에 기록되지 않음 | 원본 보관과 신청 내용을 확인하고, 미서명이라면 검토와 외부 명세 서명을 먼저 완료합니다. 번호가 실제로 미등록임을 확인한 후 `ledger adopt "${orderargs[@]}"`로 등록합니다. 교체 건은 `--replaces`도 지정합니다. 서명과 파일을 검증한 후 초안으로 등록됩니다. 이후 `activate`와 `release`를 거칩니다. |
| 동시 작업 또는 시각 오류 | 진행 중인 처리가 끝나면 다시 조회합니다. 기록 시각이 거꾸로 가면 장비 시계를 바로잡고 재확인합니다. |
| 서명·원본 불일치 | 전달을 중단합니다. 공급사 저장소, 주문 원본, 기종과 등록된 명세 지문을 대조하세요. 변경된 자료는 새 번호로 발급하세요. |
| 대장 손상·분실 | 모든 발급과 응답을 정지합니다. 아래 절차로 다른 경로에 복구하고 백업 이후의 변경과 취소 이력을 대조합니다. |

### 백업과 복원

발급 확정, 취소, 교체 후마다 새 백업과 출력 지문을 별도 보관합니다. 디스크 장애에 대비해 사내 승인 저장소에도 보관하고 접근 권한을 제한합니다. 복원 예시는 로컬 비공개 폴더의 백업 파일과 별도로 보관한 **그 백업의 SHA-256**을 사용합니다.

```bash
copy="$(mktemp -d "$base/backup-XXXXXXXX")"
ledger backup --db "$db" --output "$copy/orders.sqlite3"
echo "$copy/orders.sqlite3"
```

```bash
read -r -p '복원할 백업 절대 경로 > ' saved
read -r -p '백업의 SHA-256 > ' saved_sha
recovery="$(mktemp -d "$base/recovery-XXXXXXXX")"
ledger restore --db "$saved" --sha256 "$saved_sha" --output "$recovery/orders.sqlite3"
ledger show --db "$recovery/orders.sqlite3"
```

복원은 원본을 덮어쓰지 않습니다. **예전 백업에는 나중에 취소된 건이 유효로 남을 수 있습니다.** 별도 보관한 최신 처리 내역과 대조가 끝나기 전까지 복원본에서 응답하거나 출고하지 마세요. 이 대장은 신뢰할 수 있는 공급사 로컬 계정의 단일 작업 원장입니다. 관리자 변경을 방지하는 외부 감사 저장소나 자동 이중화는 제공하지 않습니다.
