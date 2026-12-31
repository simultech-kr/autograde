# Ubuntu 수업 서버 수령과 설치 확인

**새 Ubuntu 24.04 시험 서버에서 Python 수업용 `ac34029ae9c2`를 검토하는 전산 담당자용입니다.** [수령 화면 미리 보기](../testing/assets/seat134/receive.html)에서 서버 CPU와 로그인 방식을 선택하세요. 설치 파일을 요청하기 전에 파일 이름과 용량을 볼 수 있습니다. 이 화면은 파일을 전송하지 않습니다.

설치 ZIP에는 비공개 채점 자료가 있습니다. 전산 담당자만 받을 수 있는 위치를 사용하세요. 기존 서버, 실명 명단이나 실제 제출물은 시험에 사용하지 마세요. 구형 단일 ZIP의 서명과 이번 도구를 섞을 수 없습니다. 새 전달 자료 또는 발행자 지문을 받지 못했다면 설치를 보류하세요.

## 기관에서 받을 자료

1. 설치할 장비에서 `dpkg --print-architecture`를 확인하세요. Intel·AMD 64비트는 `amd64`, ARM 64비트는 `arm64`입니다. 일반 로그인에는 `standard`, Google 로그인이나 Classroom을 검토하려면 `google`을 선택하세요. 외부 인증과 Classroom 권한은 따로 설정해야 합니다.
2. 기관에서 신뢰하는 별도 경로로 독립 수령 폴더 `Autograde-Ubuntu-Intake-ac34029ae9c2`와 지문을 확인하세요. 담당자가 확인한 `SHA256SUMS` 자체의 SHA-256과 아래 첫 명령의 결과를 비교한 뒤 두 번째 명령으로 세 파일을 확인하세요. 같은 매체의 안내 화면만 보고 신뢰 여부를 결정하지 마세요.
3. 수령 폴더의 작업용 사본에서 `RECEIVE.html`을 여세요. **수령 준비**에서 선택한 설치 ZIP 한 개, `Autograde-Tools-ac34029ae9c2.zip`, `delivery.json.sig`, `publisher.pub` 네 파일을 그 아래 `delivery` 폴더에 둡니다. ZIP은 그대로 두세요. 공개키 지문은 발행자와 별도로 확인한 `SHA256:` 값입니다. 파일의 SHA-256과 다릅니다.

```bash
sha256sum SHA256SUMS
sha256sum -c SHA256SUMS
```

## 서명 확인과 설치

설치 전용 일반 계정으로 수령 폴더의 작업용 사본에서 Bash를 여세요. Python 3.12와 OpenSSH의 `/usr/bin/ssh-keygen`이 필요합니다. 아래 예시는 표준판 Intel·AMD용입니다. 다른 장비에서는 **서명 확인**에서 해당 명령을 복사하세요.

```bash
umask 077
edition=standard-amd64
read -r -p "발행자 공개키 지문 " fingerprint
python3.12 -ISB Receive.pyz prepare --delivery delivery --expect "$edition" \
  --fingerprint "$fingerprint" --output autograde-new
```

- 검증만 하려면 `prepare`를 `check`로 바꾸고 `--output autograde-new`를 뺍니다. `prepare`는 매번 서명과 두 ZIP의 전체 내용 및 구간별 지문을 확인합니다.
- `autograde-new`는 새로 만들 경로입니다. 이미 있는 폴더를 지우거나 재사용하지 마세요. 원본 내부나 링크 경로도 허용하지 않습니다. 검사 중 원본이 바뀌면 결과를 내놓지 않습니다.
- 성공하면 **`autograde-new/START.html`**을 엽니다. 안내서, 설치 관련 파일 7개와 `SHA256SUMS`가 있습니다. 안내서의 첫 단계에서 8개가 모두 일치해야 합니다. 설치 ZIP 내부에 있던 종전 안내서는 사용하지 않습니다.
- [장비 준비](ubuntu-course-readiness.md)를 확인하고 안내서의 설정 파일을 작성하세요. 설치 경로는 받은 자료와 준비 폴더 밖의 새 절대 경로를 지정하세요. `inspect`가 `new`일 때만 새 설치를 실행합니다.

| 화면에 표시된 상태 | 다음에 할 일 |
| --- | --- |
| 서명 또는 파일 불일치 | 선택한 CPU와 판, 네 파일, 발행자 지문을 확인하고 공급사에 같은 목록으로 재발급을 요청합니다. |
| 설치 중단 | 설정·설치 폴더와 재시도 기록을 그대로 두고 [실패 원인별 조치](ubuntu-install-recovery.md) 후 다시 `inspect`합니다. |
| `retry_available` | 안내서의 **실패 후 재시도**를 이용합니다. 다른 상태에서는 같은 경로에 다시 설치하지 않습니다. |
| `already_installed` | 설치와 첫 관리자 등록을 반복하지 않습니다. 기존 운영 도구로 서버 상태를 확인합니다. |

## 설치 후 원본과 대조

설치한 서버에서 갱신·복원 작업이 종료된 후, 설치 계정으로 수령 도구가 있는 폴더에서 실행하세요. 새 터미널에서는 판과 지문도 다시 입력합니다.

```bash
edition=standard-amd64
read -r -p "발행자 공개키 지문 " fingerprint
read -r -p "실제 설치 폴더 절대 경로 " root
python3.12 -ISB Receive.pyz installed --delivery delivery --expect "$edition" \
  --fingerprint "$fingerprint" --directory "$root"
```

이 검사는 전달 파일, 서버 CPU, 설치 완료 기록, 배포 원본과 설치된 Autograde Python 패키지를 대조합니다. 불일치 시 서버 기동을 보류하고 해당 폴더를 보존하세요. 지원 요청에는 판·CPU·실패 단계와 오류 문구만 포함하세요. 선택 옵션 `--json`은 기관 내부용 결과를 출력합니다. 이 결과에는 발행자 지문이 포함되며 자체 서명과 운영 승인은 없습니다.

웹 빌드, 바이트코드 내용, 타사 라이브러리, 설정, 데이터와 실행 상태는 별도 점검 대상입니다. 신규 설치에 성공한 경우에만 안내서에서 첫 관리자를 등록합니다. [교수자와 두 좌석에서 제출·재제출](ubuntu-course-delivery.md#교수자의-두-좌석-점검), HTTPS와 채점기, 예비 장비 복원 및 [기관 인수 조건](commercial-readiness.md)을 확인하세요.

## 공급사에서 한 기관분 준비

검토한 원본을 보유한 공급사 작업 환경에서만 실행합니다. 저장소 루트 기준입니다. 새 수령 폴더를 처음 만드는 경우에만 첫 명령의 `--check`를 빼고 실행한 뒤 다시 확인하세요. 완성된 수령 폴더에는 기관의 `delivery` 하위 폴더를 만들지 않습니다.

```bash
umask 077
catalog=../output/Autograde-Ubuntu-Intake-ac34029ae9c2
python3.12 -ISB scripts/build_guided_delivery.py catalog --media ../output --catalog "$catalog" --check
```

검토한 [목록과 도구 지문](../testing/guided-delivery.md)을 확인합니다. 발행 담당자가 이 폴더의 `delivery.json` 원문에 평가용 Ed25519 서명(네임스페이스 `autograde-evaluation-v1@simultech-kr`)을 제공해야 합니다. 기존 네 설치 ZIP의 목록에는 지원 도구가 없어 이전 서명을 재사용할 수 없습니다. 개인키는 발행 담당자가 관리하며 아래 명령에는 공개키, 지문과 서명만 넘깁니다.

```bash
read -r -p "확인된 발행자 공개키 지문 " fingerprint
python3.12 -ISB scripts/build_guided_delivery.py issue --media ../output --catalog "$catalog" \
  --edition standard --arch amd64 --directory ../output/order-new \
  --signature ../approved/delivery.json.sig --public-key ../approved/publisher.pub \
  --fingerprint "$fingerprint"
```

`../approved`는 승인된 공개 자료의 예시 경로입니다. 주문마다 기존 상위 폴더 아래 아직 없는 출력 이름을 사용하세요. 성공한 주문 폴더 안의 네 파일을 기관에 전달하고, 수령 도구와 신뢰 기준은 독립 경로로 안내합니다. 평가용 임시 서명을 납품에 쓰지 마세요. [검증 기록만 대조하는 방법](../testing/guided-delivery.md#기록만-대조)을 이용하면 주문 사본을 추가로 만들지 않습니다.
