# 오프라인 설치 자료를 받은 학교에서 확인하기

**Python 수업 서버 `3405e7cc80d5` · 기관 평가용 · 신규 설치 전용**

학교 전산 담당자가 **실제 설치할 장비에서 두 서명과 파일을 확인하고 새 폴더에 준비**하는 절차입니다. 준비 중에는 설치하거나 서버를 기동하지 않습니다. [기존 서버 갱신·복귀](history-desk.md)는 기존 도우미와 `portal` 안의 네 파일을 사용합니다.

[시험 결과와 한계](../testing/offline-order.md) · [설치 환경 준비](portal-offline.md) · [출하 전 확인](commercial-readiness.md)

## 무엇을 받아야 하나요?

신청한 설치판과 기종을 먼저 확인하세요. 예시는 표준판을 Ubuntu 24.04 ARM64 장비에서 처음 설치하는 경우입니다. 기관에 발급하기 전 공급사 서명과 재배포 승인이 필요합니다.

```text
작업 폴더/
├── tool/Offline-Intake.pyz                       공급사에서 별도 전달한 확인 도구
└── order/
    ├── portal/
    │   ├── Autograde-Portal-standard.zip
    │   ├── Autograde-Portal-Maintenance-3405e7cc80d5.zip
    │   ├── delivery.json.sig
    │   └── publisher.pub
    └── offline/
        ├── Portal-Offline-standard-ubuntu-arm64.pyz
        ├── Guide-standard-ubuntu-arm64.html
        └── offline.json.sig
```

**파일 전달 경로와 독립적으로** 승인된 담당자에게 아래 두 값을 확인하세요. 둘 중 하나라도 없으면 중단하세요. 주문 폴더에서 직접 구한 지문만으로 공급사를 확인할 수 없습니다.

| 확인할 값 | 쓰는 곳 |
| --- | --- |
| 인수 도구 `Offline-Intake.pyz`의 SHA-256, 소문자 64자리 | 첫 실행 전에 도구 파일과 대조 |
| 공급사 공개키 지문, `SHA256:`으로 시작 | 두 목록의 서명 확인에 공통 사용 |

## 대상 장비에서 확인과 준비

전용 일반 계정, Python 3.12 전체 패키지, OpenSSH의 `/usr/bin/ssh-keygen`이 필요합니다. 주문과 도구는 위 폴더에 따로 두세요. 링크·기존 출력 폴더·추가 파일은 허용하지 않습니다. 주문 파일은 검사하는 동안 변경하지 마세요.

1. 작업 폴더에서 Bash를 엽니다. 아래의 `edition`을 신청한 표준판 `standard` 또는 Google 연동판 `google`로 맞추세요.
2. 두 지문을 입력합니다. 도구 지문을 먼저 대조합니다. 허용한 기종은 Apple Silicon Mac, Ubuntu 24.04 ARM64·AMD64입니다. **AMD64의 전체 설치는 실물 장비 확인이 남아 있습니다.**
3. 표시된 설치판과 기종을 대조한 뒤 `yes`를 입력하면 같은 검사를 다시 하고 새 폴더 `ready`를 만듭니다. 다른 입력은 확인만 하고 끝납니다.

```bash
(
  set -eu
  umask 077
  edition=standard
  base="$(pwd -P)"
  tool="$base/tool/Offline-Intake.pyz"
  test -f "$tool" && test ! -L "$tool" || exit 1
  read -r -p '확인 도구 SHA-256 64자리 > ' expected
  if [ "$(uname -s)" = Darwin ]; then
    actual="$(shasum -a 256 < "$tool")"
  else
    actual="$(sha256sum < "$tool")"
  fi
  if [ "${actual%% *}" != "$expected" ]; then
    echo '도구 지문이 다릅니다. 담당자에게 원본을 요청하세요.' >&2
    exit 1
  fi
  read -r -p '공급사 공개키 지문 SHA256 포함 > ' publisher
  args=(--delivery "$base/order" --expect "$edition" --fingerprint "$publisher")
  python3.12 -ISB "$tool" check "${args[@]}"
  read -r -p '설치판과 장비가 맞으면 yes > ' answer
  [ "$answer" = yes ] || exit 0
  python3.12 -ISB "$tool" prepare "${args[@]}" --output "$base/ready"
)
```

공급사 PC에서 미리 확인할 때만 `check`에 `--target macos-arm64`, `--target ubuntu-arm64` 또는 `--target ubuntu-amd64`를 지정할 수 있습니다. `prepare`는 대상 장비를 자동 판별하며 다른 기종 지정으로 바꿀 수 없습니다. 자동화에서는 두 명령에 `--json`을 붙이고 종료 코드 0, `ok=true`와 두 서명 확인값을 확인하세요.

## 준비가 끝났다면

- 성공 시 표준판은 **503개**, Google 연동판은 **504개** 파일입니다. `ready` 바로 아래에 `Autograde-Institution-Python`, `Portal-Offline.pyz`, `portal-offline.html`이 있습니다. 설치용 파일과 안내 화면을 별도로 복사하지 마세요.
- `ready/Autograde-Institution-Python/START-HERE.md`의 1~2단계에서 설정을 준비하고 `ready/portal-offline.html`을 엽니다. 안내 화면에는 해당 판과 기종의 명령만 표시됩니다. [오프라인 설치 안내](portal-offline.md#2-안내-화면에서-진행하기)에 따라 `ready`에서 실행하세요. 준비를 끝낸 후 파일이 바뀌었다면 새 경로에서 다시 확인하세요.
- 기존 수업을 복구할 때는 [복원 대기 절차](portal-offline.md#3-중단과-복원)를 확인하세요. 설치 전까지 원래 주문을 그대로 보관하세요.

| 중단 단계 | 조치 |
| --- | --- |
| `host` · `target` | 일반 계정, Python 3.12, OS·CPU와 신청 기종을 확인합니다. |
| `layout` · `delivery` · `extras` | 두 폴더 안의 파일 수와 원래 이름을 확인합니다. 잘못 받은 판의 파일 이름을 바꾸지 마세요. |
| `publisher` · `offline_signature` | 별도 확인한 공급사 지문과 두 목록의 서명 발급처를 재확인합니다. |
| `server` · `maintenance` · `kit` · `guide` · `changed` | 파일을 실행하거나 열지 말고 복사 완료 여부와 전달 원본을 확인합니다. |
| `location` · `prepare` | 도구와 주문 경로 밖에 있는 새 경로, 권한 및 여유 공간을 확인합니다. 기존 준비본은 그대로 둡니다. |

## 공급사에서 준비할 때

기존 서버 전달 목록 `delivery.json`은 그대로 유지합니다. `offline.json`에는 그 목록의 지문·크기와 6개 조합별 설치 패키지·안내 화면의 지문·크기를 담습니다. 이 서명은 파일의 출처와 내용만 확인합니다. 구매 기관의 계약, 사용 기간, 고객별 발급 사실을 인증하지 않습니다.

평가 자료를 관리하는 개발 Mac에서 저장소 루트로 이동합니다. 이미 만든 도구는 아래처럼 대조하세요. 최초 1회 준비할 때만 `verify` 대신 `catalog`를 사용합니다. 두 명령 모두 주문을 만들지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
desk="$media/Autograde-Offline-Intake-3405e7cc80d5"
python3.12 -ISB scripts/build_offline_order.py verify --media "$media" --desk "$desk"
```

기존 `Autograde-Portal-Intake-3405e7cc80d5/delivery.json`과 새 도구 폴더의 `offline.json`을 **동일한 승인 공급사 키**로 각각 서명합니다. 기존 절차와 같은 OpenSSH Ed25519, SHA-512, 네임스페이스 `autograde-evaluation-v1@simultech-kr`를 사용합니다. 서명은 승인된 외부 절차에서 받습니다. 발급 명령은 서명 두 파일과 공개키만 읽습니다.

아래는 승인 후 사용할 예시입니다. `proof`는 서명·공개키를 보관하는 실제 절대 경로, `out`은 원본과 도구 폴더 밖의 새 절대 경로로 먼저 정합니다. `publisher`는 별도 확인한 공개키 지문입니다.

```bash
set -eu
python3.12 -ISB scripts/build_offline_order.py issue \
  --media "$media" --desk "$desk" --expect standard --target ubuntu-arm64 \
  --signature "$proof/delivery.json.sig" --offline-signature "$proof/offline.json.sig" \
  --public-key "$proof/publisher.pub" --fingerprint "$publisher" --output "$out"
```

성공한 경우에만 새 폴더 전체를 `order`로 전달하고 도구와 지문을 별도 전달하세요. 수령 도구가 두 목록을 내장하므로 주문에 JSON이나 점검 로그를 추가하지 않습니다. 기존 네 파일만 받은 경우 오프라인 파일까지 확인할 수 없으므로 공급사에 해당 기종의 `offline` 폴더와 검증 도구를 요청하세요.
