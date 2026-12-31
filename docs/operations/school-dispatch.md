# 학교별 설치 자료 전달과 수령

**신규 설치용 · Python 수업 서버 `3405e7cc80d5` · 격리 시험용**

학교가 받은 폴더에 `order`와 `support`가 모두 있으면 이 절차를 따릅니다. 서명 3개를 확인하고 해당 학교에 발급한 서버, 오프라인 설치 파일, 기종별 Python 채점기, 고지문과 설치 도우미를 한 번에 준비합니다.

| 받은 자료 또는 작업 | 시작 위치 |
| --- | --- |
| `shipment/order`와 `shipment/support` 두 폴더 | [학교 수령 절차](#학교에서-수령하기) |
| `portal`과 `offline` 두 폴더만 있음 | [공통 목록을 검증하는 이전 절차](offline-order.md). 기관 명세와 채점기까지 필요하면 공급사에 요청하세요. |
| 이미 서버 설치를 마침 | [관리자 설정과 첫 수업 검수](opening-desk.md#3-시험-분반에서-함께-검수합니다) |
| 공급사에서 학교 한 곳의 발급 명세 작성 | [공급사 절차](#공급사에서-준비하기) |

## 학교에서 수령하기

**1. 접수한 학교와 장비를 대조합니다.** 전산 담당자가 설치 대상 서버의 일반 계정으로 작업합니다. Apple Silicon Mac 또는 Ubuntu 24.04 ARM64·AMD64, Python 3.12 전체 패키지, Bash, OpenSSH가 필요합니다. Ubuntu의 실물 서버 검수 범위는 [시험 기록](../testing/school-dispatch.md)을 참조하세요.

설치 자료를 전달받은 경로와 별도로 담당자에게 다음 다섯 가지를 확인하세요. 기관 코드와 발급 번호는 학교나 학생의 로그인 정보로 사용하지 않습니다.

| 확인할 값 | 예시 또는 용도 |
| --- | --- |
| 수령 도구 지문 | 실행 전 `School-Receive.pyz` 원본과 대조할 SHA-256 |
| 기관 코드 | `ORG-`로 시작하는 기관별 구분값 |
| 발급 번호 | `ORD-`로 시작하는 이번 전달 건의 번호 |
| 신청한 설치판 | `standard` 또는 `google` |
| 공급사 공개키 지문 | `SHA256:`으로 시작. 세 서명을 같은 공급사 키로 확인 |

**2. 수령 도구를 먼저 대조합니다.** 확인 도구 ZIP에는 안내서, 독립 검증 프로그램, 지문 목록만 있습니다. 학교별 설치 파일은 별도로 받습니다. 이번 시험본은 아래와 같습니다.

| 파일 | SHA-256 |
| --- | --- |
| `Autograde-Dispatch-3405e7cc80d5.zip` | `103dd45a58828c8bc8b9e23a6b60ada49f98a0ec332fef91b12e0bb76b625cd5` |
| `tool/School-Receive.pyz` | `8e770be22c26a87e76a5fe2609fb2560e4797dbc526dbe838acc46ae518b71a3` |

```bash
# Mac
shasum -a 256 Autograde-Dispatch-3405e7cc80d5.zip
# Ubuntu
sha256sum Autograde-Dispatch-3405e7cc80d5.zip
```

ZIP이 일치하면 빈 작업 위치에 풉니다. 작업 폴더 안에 `tool`과 `shipment`가 나란히 있어야 합니다. `shipment` 안에는 다른 파일을 두지 마세요. 인수 전에는 전달받은 문서나 프로그램을 열지 마세요.

```text
작업 폴더/
├── tool/                         확인 도구 ZIP에서 푼 폴더
└── shipment/
    ├── order/
    │   ├── portal/               서버, 유지보수, 첫 서명, 공개키
    │   └── offline/              설치 자료, 설치 안내, 두 번째 서명
    └── support/
        ├── dispatch.json         기관별 발급 명세
        ├── dispatch.json.sig     기관별 세 번째 서명
        ├── Autograde-School-3405e7cc80d5.zip
        ├── components.html
        ├── Autograde-Python-Grader-linux-<CPU>.pyz
        └── grader-notices.txt
```

**3. [도구 안내서](../../scripts/school_dispatch/README.md)의 Bash 명령을 실행합니다.** 독립적으로 받은 프로그램 지문을 입력합니다. 통과하면 도구가 장비를 감지하고 설치판, 기관 코드, 발급 번호, 공급사 지문을 묻습니다. 입력값은 준비 화면과 수령 기록에 남기지 않습니다.

- **확인만** 하려면 Enter를 누릅니다. 파일을 준비하지 않습니다.
- **이 장비에 준비**하려면 `yes`를 입력합니다. 같은 명세와 자료를 다시 확인하고 새 `classroom`에 준비합니다. 기존 폴더는 덮어쓰지 않습니다.
- 설치 자료가 맞지 않으면 해당 단계의 안내가 표시됩니다. 같은 판의 다른 학교 자료와 섞거나 이름을 바꿔 해결하지 마세요. 승인 경로에서 기관 정보와 발급 건을 먼저 대조합니다.

**4. `classroom/START.html`을 엽니다.** 시험 서버가 설치되기 전 단계입니다. 화면에 표시된 기종과 실제 Docker Linux 엔진을 먼저 대조합니다.

![등록된 채점기 점검과 설치 순서](../testing/assets/grade203/start-standard.png)

1. **Python 3.12 채점기 확인**에서 `--verify-only`로 파일을 확인하고 `--check`로 이미 등록된 이미지를 검사합니다. 이미지가 없는 `missing` 상태에서 담당자가 설치를 허용했을 때만 `--install`을 사용합니다. 다른 오류는 [이미지 안내](../../scripts/grading/RUNTIME.md)를 따릅니다. 이 명령은 학생 PC에 설치할 필요가 없습니다.
2. **서버 설정과 오프라인 설치**에서 채점기가 출력한 `runner_image`와 화면의 값을 대조합니다. `ready/Autograde-Institution-Python/START-HERE.md`에서 1~2단계를 마치고 `ready/portal-offline.html`을 따릅니다.
3. **관리자 등록과 수업 준비**에서 설치 도우미를 열고 **설치 후 수업 준비**로 이동합니다. 수령 과정을 반복할 필요가 없습니다. [첫 수업 검수](opening-desk.md#3-시험-분반에서-함께-검수합니다)에서 실제 담당자와 학생 좌석을 확인합니다.

`receipt.json`은 수령 시점에 확인한 명세 지문, 기종, 판, 확인 결과를 담습니다. 학교나 공급사의 승인 서명으로 쓰지 않습니다. 다시 확인할 때는 원본 수령 도구, 서명된 전체 자료와 독립 경로로 받은 다섯 값을 사용합니다.

## 공급사에서 준비하기

**외부 배포 전제** — 운영용 키 사용, 재배포 조건, 주문, 실물 수업 환경 검토와 기관 승인을 완료한 범위에서만 전달합니다. 이 개발본은 시험용으로 표시됩니다. 실제 기관 주문과 공급사 키는 개발·자동 시험에 사용하지 않습니다.

1. 발급 대장에서 기관 코드와 새 발급 번호를 확인합니다. 각각 `ORG-`와 `ORD-` 뒤에 영문 대문자 또는 숫자 12~24자를 사용합니다. 학번, 학교·담당자 이름, 계정명이나 이메일은 넣지 않습니다. 발급 번호의 유일성과 취소 이력은 대장에서 관리합니다.
2. 기존 [공급사 서명 절차](offline-order.md#공급사에서-준비할-때)를 따라 공통 배포 목록 두 개에 승인된 서명을 받습니다. 작업 폴더에 새로 만든 `shipment`의 하위 경로 `order`를 해당 문서의 `out`으로 사용합니다. 기존 두 폴더 주문을 발급했다면 파일을 재조립할 필요가 없습니다.
3. 공급사 저장소 최상위의 Bash에서 다음을 실행합니다. `shipment`는 보관 원본 밖에 두고, `edition`과 `target`은 주문에 맞게 지정합니다. 서버 기종 값은 `macos-arm64`, `ubuntu-arm64`, `ubuntu-amd64` 중 하나입니다. CPU는 학생 좌석과 무관합니다.

```bash
set -eu
umask 077
media="$(cd ../output && pwd -P)"
tool="$media/Autograde-Dispatch-3405e7cc80d5/School-Receive.pyz"
read -r -p 'shipment 절대 경로 > ' shipment
read -r -p '기관 코드 > ' org
read -r -p '발급 번호 > ' number
read -r -p '설치판 > ' edition
read -r -p '서버 기종 > ' target
read -r -p '승인된 공개키 지문 > ' publisher
args=(--shipment "$shipment" --institution "$org" --order-id "$number"
      --expect "$edition" --target "$target" --fingerprint "$publisher")
python3.12 -ISB scripts/build_school_dispatch.py draft --media "$media" "${args[@]}"
```

4. `signing_required=true`를 확인합니다. 출력은 발급 명세 초안입니다. 담당자가 `support/dispatch.json`의 기관·번호, 발행 시각(UTC), 서버 판·기종, 수령 도구와 자료 지문을 대조합니다. 명세가 맞으면 **기존 두 목록과 같은 승인된 공개키에 대응하는 서명**을 외부 서명 절차에서 요청합니다. 서명 대상은 파일 원본 전체이며 OpenSSH Ed25519, SHA-512, 네임스페이스 `autograde-dispatch-v1@simultech-kr`를 사용합니다. 결과 파일만 `support/dispatch.json.sig`로 둡니다. 프로그램이 개인키를 받지 않습니다.
5. 위와 같은 터미널에서 출고 직전 다음 검사를 실행합니다. `ok=true`, `verified_signatures=3`, `verified_files=11`, `recipient_matched=true`를 확인하고 `dispatch_sha256`을 발급 대장과 대조합니다.

```bash
python3.12 -ISB "$tool" check "${args[@]}" --json
```

6. 검토가 완료된 범위에서 `shipment` 전체와 수령 도구를 준비합니다. 학교가 독립적으로 확인할 값은 별도 승인 경로로 제공합니다. 변경·재발급 시에는 새 번호와 빈 작업 위치를 사용합니다. 도구의 바이트가 달라져도 새 명세가 필요합니다.

### 서명이 확인하는 범위

서명은 두 배포 목록과 이번 발급 명세의 출처 및 자료의 일치 여부를 확인합니다. `components.html`과 채점기 고지문은 서명된 기관 명세에 지문으로 포함됩니다. 문서 자체의 별도 서명은 없습니다. 구성 내역과 재배포 검토 결과는 [고지 안내](offline-disclosure.md)를 따릅니다.

발행 시각은 공급사가 기록한 시각입니다. 별도의 시각 인증, 계약 유효기간, 취소 조회, 학교의 법인 신원 인증이나 담당자의 수령 서명을 제공하지 않습니다. [실제 시험 범위와 남은 항목](../testing/school-dispatch.md)을 확인하세요.
