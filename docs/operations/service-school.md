# 학교별 평가판 발급과 최초 수령

**대상은 새 시험 장비에 설치하는 기관 평가판 `81c570880dc0`입니다.** 학교 담당자는 발급 번호가 있는지부터 확인하세요. 수령 확인이 끝나도 서버는 자동으로 시작되지 않습니다.

| 받은 자료 또는 현재 상태 | 시작할 곳 |
| --- | --- |
| 기관 코드, 발급 번호, 수령 도구 ZIP과 `shipment`가 모두 있음 | [학교의 수령 절차](#학교의-수령-절차) |
| 수령 도구 ZIP만 있음 | 공급사에 해당 기관의 서명된 전달 자료와 별도 확인 정보를 요청합니다. |
| 발급 대장 없이 내부 설치를 연습하는 담당자 | [두 목록으로 직접 설치](direct-install.md) |
| 기존 수업이 있는 학교판 `3d1ca87cd4ba` | [백업 후 갱신과 복귀](attachment-update.md) |
| 공급사 발급 담당자 | [한 학교에 발급하기](#한-학교에-발급하기) · [응답 확인](#학교의-요청에-답하기) · [대장 관리](#대장과-복원) |

## 학교의 수령 절차

### 1. 전달 자료를 확인합니다

일반 계정으로 Apple Silicon Mac 또는 Ubuntu 24.04 ARM64·AMD64에서 Python 3.12 전체 설치와 OpenSSH의 `ssh-keygen`을 준비합니다. 이번 판의 [실제 시험 범위와 지문](../testing/service-school.md#수령할-파일)을 확인하세요. 기관 교내망과 장비에 대한 인수 시험은 별도입니다.

1. 공급사의 등록된 연락처로 발급 번호, 기관 코드, 설치판, 기종, 공개키 지문, ZIP과 도구의 지문을 확인합니다. 전달 매체를 받은 경로와 분리해 확인합니다.
2. 아래에서 만든 폴더에 `Autograde-School-Intake-81c570880dc0.zip`과 `shipment` 폴더를 복사합니다. 동기화 폴더와 공용 폴더는 피합니다.

```bash
umask 077
work="$(mktemp -d "$HOME/Autograde-XXXXXXXX")" && cd "$work" && pwd -P
```

3. 압축 해제 전 ZIP의 SHA-256을 확인하고 압축 해제 후 `tool/School-Intake.pyz`도 확인합니다. Mac에서는 `shasum -a 256 파일명`, Ubuntu에서는 `sha256sum 파일명`을 사용합니다. 지문이 다르면 중단하세요.
4. `tool/START.html`을 여세요. 작업 폴더 바로 아래에 `tool`, `shipment/order`, `shipment/support` 경로가 있어야 합니다. 전달 폴더 안에 숨김 파일이나 바로가기를 추가하지 마세요.

### 2. 확인 요청을 보냅니다

작업 폴더에서 아래 명령을 실행하고 설치판(`standard` 또는 `google`), 기관 코드(`ORG-` 포함), 발급 번호(`ORD-` 포함), 공개키 지문(`SHA256:` 포함)을 입력합니다.

```bash
python3.12 -ISB tool/School-Intake.pyz
```

첫 실행에서 `checks/request-000001/request.json`이 생성됩니다. 화면에 표시된 **해당 요청 파일의 복사본 하나만** 공급사에 전달하세요. 원본은 그대로 둡니다. 학교와 공급사의 시계 오차는 5분 이내로 맞춥니다.

### 3. 응답을 확인하고 설치를 준비합니다

공급사가 보내온 `response.json`과 `response.json.sig`를 원래 `request.json` 옆에 두고 같은 명령을 실행합니다. 서명 4개와 파일 11개를 확인합니다. 상태가 유효하면 **Enter**로 확인만 마치거나 **yes**로 자료를 준비합니다.

| 화면 또는 파일 | 확인할 내용 |
| --- | --- |
| `verified/classroom/START.html` | 기관·번호·설치판과 상태 응답의 UTC 시각을 대조합니다. |
| `verified/status.json` | 서명된 응답의 확인 결과입니다. 원래 요청·응답·서명도 보관하세요. |
| `verified/classroom/receipt.json` | 설치 목록, 오프라인 목록, 학교 명세의 서명 3개와 수령 파일을 기록합니다. 네 번째 서명은 상태 응답에 해당합니다. |
| `components.html`, `grader-notices.txt` | 설치판과 채점기 구성, 고지, 추가 검토 항목을 확인합니다. |
| `school/START.html` | 장비를 선택해 `ready`의 설치 자료와 해당 Linux 채점기를 확인합니다. 설치 후 첫 관리자, 서버와 학생 좌석을 점검합니다. |

위 경로의 기준은 각 요청 폴더입니다. 마지막 두 행은 `verified/classroom` 안에서 엽니다. 설치가 끝나면 [첫 수업](first-portal-class.md)에서 합성 학생으로 과제 배포, 제출, 재제출, 최신 점수와 이전 최고점, [백업과 실습실 점검](service-lab.md)을 확인합니다.

**오프라인 응답은 응답 작성 시각의 상태입니다.** 요청 후 24시간이 지나거나 같은 발급 건을 새로 확인하려면 `python3.12 -ISB tool/School-Intake.pyz --new`로 다음 요청을 만듭니다. 기존 준비 폴더는 보존됩니다. 서명 한쪽이 빠진 경우 두 파일을 갖춘 뒤 같은 요청으로 다시 확인합니다. 취소·교체 통지를 받으면 즉시 작업을 멈춥니다. 새 발급 건은 별도 작업 폴더로 받으세요. 발급 취소가 이미 전달된 사본을 지우거나 실행 중인 서버를 중지하지는 않습니다.

## 한 학교에 발급하기

### 대장 준비

공급사 전용 Mac에서 저장소 루트를 열고 별도 Bash 세션에서 진행합니다. `base`와 `db`는 **기존 대장 경로**에 맞춥니다. 대장이 보이지 않으면 경로부터 확인하세요. 작업자 코드에 개인 이름이나 학번을 넣지 마세요. 아래 명령은 파일을 만들고 대조합니다. 서명과 기관 전달은 승인 절차에서 따로 진행합니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
base="$HOME/.autograde-ledger"
mkdir -p "$base"
base="$(cd "$base" && pwd -P)"
db="$base/orders.sqlite3"
service_ledger() { python3.12 -ISB scripts/service_ledger.py "$@"; }
```

처음 구축할 때만 `service_ledger init --db "$db"`를 한 번 실행합니다. 기존 대장은 새 명령으로 조회하고 백업한 뒤 변경합니다. 대장 백업의 SHA-256은 별도 기록에 남깁니다.

```bash
service_ledger show --db "$db"
copy="$(mktemp -d "$base/backup-XXXXXXXX")"
service_ledger backup --db "$db" --output "$copy/orders.sqlite3"
python3.12 -ISB scripts/build_service_intake.py --media "$media" --check --review
```

### 주문과 학교별 명세

승인된 서명 환경에서 `Autograde-Portal-Intake-81c570880dc0/delivery.json`과 `Autograde-Offline-Intake-81c570880dc0/offline.json`을 각각 서명합니다. 모든 단계에 같은 OpenSSH Ed25519 키와 SHA-512를 사용합니다. 두 목록의 서명 네임스페이스는 `autograde-evaluation-v1@simultech-kr`입니다. 개인키는 발급 작업 폴더에 넣지 않습니다.

명령의 파일 경로는 실제 절대 경로로, 기관·발급 번호는 `ORG-`·`ORD-` 뒤에 영문 대문자와 숫자 12~24자로 입력합니다. 작업자는 `OP-` 뒤에 4~24자를 사용합니다.

```bash
read -r -p '공개키 파일 > ' public
read -r -p 'delivery.json 서명 파일 > ' delivery_sig
read -r -p 'offline.json 서명 파일 > ' offline_sig
read -r -p '작업자 코드 > ' actor
read -r -p '기관 코드 > ' org
read -r -p '새 발급 번호 > ' number
read -r -p '설치판 (standard, google) > ' edition
read -r -p '기종 (macos-arm64, ubuntu-arm64, ubuntu-amd64) > ' target
read -r -p '승인된 공개키 지문 (SHA256: 포함) > ' fingerprint
shipment="$(mktemp -d "$base/dispatch-XXXXXXXX")/shipment"
mkdir "$shipment"
identity=(--db "$db" --actor "$actor" --institution "$org" --order-id "$number")
parts=("${identity[@]}" --media "$media" --shipment "$shipment")
orderargs=("${parts[@]}" --expect "$edition" --target "$target" --fingerprint "$fingerprint")
python3.12 -ISB scripts/build_service_order.py issue \
  --media "$media" --desk "$media/Autograde-Offline-Intake-81c570880dc0" \
  --signature "$delivery_sig" --offline-signature "$offline_sig" \
  --public-key "$public" --output "$shipment/order" \
  --expect "$edition" --target "$target" --fingerprint "$fingerprint"
printf '%s\n' "$shipment"
```

신규 발급은 다음 명령을 사용합니다. 교체하려면 이 명령에 `--replaces "$original"`을 추가합니다. `original`에는 같은 기관의 기존 유효 번호를 지정합니다. 한 번호에 교체 초안은 하나만 허용됩니다.

```bash
service_ledger draft "${orderargs[@]}"
```

신청서와 명세, 수령 도구 지문을 확인합니다. 같은 키로 `$shipment/support/dispatch.json`에 서명합니다. 네임스페이스는 `autograde-dispatch-v1@simultech-kr`이며 같은 폴더에 `dispatch.json.sig`를 둡니다.

```bash
service_ledger activate "${parts[@]}"
service_ledger release "${parts[@]}"
```

교체 초안이 확정될 때 대장에 기존 번호의 교체와 새 번호의 활성화가 함께 기록됩니다. 전달 직전에 `state=active`, `release_checked=true`를 확인하세요. **기관에 전달할 자료는 해당 `shipment`와 수령 ZIP**입니다. 대장·백업·내부 보고서는 제외합니다.

## 학교의 요청에 답하기

등록된 연락처로 요청 기관과 발급 번호를 먼저 확인합니다. 요청 파일만으로는 요청자 신원을 확인할 수 없습니다.

```bash
read -r -p '학교 요청 복사본의 절대 경로 > ' request
reply="$(mktemp -d "$base/reply-XXXXXXXX")"
service_ledger respond --db "$db" --request "$request" --output "$reply/response.json"
printf '%s\n' "$reply"
```

상태와 응답 지문을 확인한 뒤 같은 키로 `response.json`에 서명합니다. 네임스페이스는 `autograde-dispatch-status-v1@simultech-kr`입니다. 다음 대조에는 해당 발급에 사용한 공개키를 지정합니다.

```bash
service_ledger confirm --db "$db" --request "$request" --public-key "$public" \
  --response "$reply/response.json" --signature "$reply/response.json.sig"
```

`ok=true`, `reconciled=true`와 지문을 확인하고 응답과 서명 두 파일만 돌려줍니다. 서명 도중 상태가 바뀌면 새 폴더에 응답을 다시 만들어 서명합니다. 취소·교체 응답도 전달하세요. 초안에는 응답할 수 없습니다.

## 대장과 복원

발급 대장 보고서는 생성 시점의 HTML 파일입니다. 버전·상태·검색어를 조합하면 결과 건수가 바뀝니다. 행을 선택해 교체 관계와 작업 이력을 확인합니다. [합성 발급 대장 예시](../testing/assets/grade229/registry/report.png)

```bash
view="$(mktemp -d "$base/report-XXXXXXXX")"
service_ledger report --db "$db" --output "$view/index.html"
printf '%s\n' "$view/index.html"
```

- `3405e7cc80d5`와 `3d1ca87cd4ba`의 이력도 같은 대장에 남습니다. 이전 판 초안은 취소하고 새 번호로 발급합니다. 유효한 이전 판은 새 번호로 교체할 수 있습니다. 혼합 대장은 최신 명령으로 관리합니다.
- 중단되면 `show`에서 마지막 이벤트를 확인합니다. 명세까지 서명된 최신판 자료가 대장에 없는 경우 기존 폴더와 신청서를 대조하고 `service_ledger adopt "${orderargs[@]}"`로 초안을 등록한 후 확정과 전달 검사를 진행합니다. 교체 건은 원래 번호도 지정합니다.
- 취소 시 `identity`의 기관·번호·작업자를 다시 확인하고 `service_ledger cancel "${identity[@]}" --reason withdrawn`을 사용합니다. 사유는 실제 상황에 따라 `mistake`, `withdrawn`, `lost`, `changed`, `other` 중 선택합니다. 취소한 번호는 재사용하지 않습니다. 후속 초안도 중단해야 하면 별도로 취소합니다.

복원은 원래 대장을 유지하고 **새 경로**에서 확인합니다. 백업 이후의 교체·취소·출고 이력은 외부 기록과 대조해 복구한 뒤 업무를 재개합니다.

```bash
read -r -p '백업 파일의 절대 경로 > ' saved
read -r -p '기록해 둔 SHA-256 > ' saved_sha
recovery="$(mktemp -d "$base/recovery-XXXXXXXX")"
service_ledger restore --db "$saved" --sha256 "$saved_sha" --output "$recovery/orders.sqlite3"
service_ledger show --db "$recovery/orders.sqlite3"
```
