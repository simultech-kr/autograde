# 새 학교 시험 서버에 처음 설치하기

**목표** · 기관 평가판 `81c570880dc0`을 새 시험 장비에 설치합니다. 이전 버전과 기존 학교의 수령 기록은 필요 없습니다. [첫 화면](../../scripts/service_first/START.html) · [검증 기록](../testing/direct-install.md)

현재 이 절차로 설치하는 대상은 **Python 수업 서버**입니다. Mac은 Apple Silicon에서 시험했고, Ubuntu 24.04 ARM64·AMD64는 설치 자료를 대조했습니다. 실제 학교와 학생 자료를 넣기 전에는 장비별 인수 시험과 기관별 발급·승인 절차가 남아 있습니다.

| 시작 상태 | 진행 방법 |
| --- | --- |
| 새 시험 장비, 수업 데이터 없음 | 아래 수령 도구와 서명된 전달 폴더를 함께 사용합니다. |
| 기존 학교판에 수업 데이터가 있음 | [학교판 갱신과 복귀](attachment-update.md) 절차를 사용합니다. |
| 복원 또는 설치 중단 | 기존 폴더를 보존합니다. [중단 점검](#설치-중단-점검)에서 상태를 구분합니다. |

## 학교 전산 담당자

공급 담당자에게 신청한 판과 서버 기종을 확인하세요. 표준판은 포털 계정과 수강 명단을 사용합니다. 학생 Google 로그인이나 교수자 Classroom 연결을 시험하려면 Google 연동판을 신청하세요.

1. **수령 도구** `Autograde-First-Install-81c570880dc0.zip`의 SHA-256을 별도 경로로 받은 값과 대조합니다. [검토판 지문](../testing/assets/grade228/kit.json)을 참고하세요. macOS에서는 `shasum -a 256`, Ubuntu에서는 `sha256sum` 뒤에 ZIP 경로를 지정합니다. 일치하면 새 폴더에 풉니다.
2. **전달 폴더** `order`는 수령 도구와 분리합니다. 내부에 `portal` 4개 파일과 `offline` 3개 파일만 있어야 합니다. Finder의 숨김 파일도 추가 파일로 취급합니다. 문제가 있으면 원본을 보존하고 깨끗한 사본을 받으세요.
3. **설치 대상 장비**에서 압축을 푼 도구의 `START.html`을 엽니다. 일반 사용자로 해당 도구 폴더에서 다음 명령을 실행하세요. Python 3.12 전체 패키지와 OpenSSH가 필요합니다.

```bash
python3.12 -ISB receive.py
```

**1 표준판** 또는 **2 Google 연동판**을 입력합니다. 전달 폴더의 절대 경로와 공급 담당자에게서 따로 확인한 `SHA256:` 형식의 공개키 지문을 입력합니다. 비밀번호, 개인키, 학생 정보는 입력하지 않습니다. 도구가 OS와 CPU를 확인하고 두 목록의 서명을 대조합니다. 표시한 대상이 맞으면 아직 없는 새 준비 경로를 지정하고 1을 입력합니다. 취소하려면 빈 줄을 입력합니다.

표준판은 **507개**, Google 연동판은 **508개**를 준비합니다. 준비 단계에서 서버를 설치하거나 시작하지 않습니다. 아래 세 항목이 한 폴더에 있는지 확인하세요.

| 항목 | 용도 |
| --- | --- |
| `Autograde-Institution-Python/START-HERE.md` | 장비 요구사항과 기관 설정, 관리자 등록, 첫 수업 및 백업 |
| `portal-offline.html` | 서명이 확인된 판과 기종 전용 명령 안내 |
| `Portal-Offline.pyz` | Python과 Next.js 오프라인 빌드, 환경 점검, 설치 |

### 장비별 설정과 최초 설치

1. 수령 도구의 **START.html → 2. 장비 설정**에서 장비를 선택합니다. Mac은 `shasum -a 256 -c SHA256SUMS`, `institution-macos.example.json`, `macos.sh`를 사용합니다. Ubuntu는 `sha256sum -c SHA256SUMS`, `institution-ubuntu.example.json`, `ubuntu.sh`를 사용합니다. 동봉 문서의 Ubuntu 예시는 Mac용 명령으로 바꾸세요.
2. 수령한 `source/config/deployment`의 예시를 복사해 `Autograde-Institution-Python/classroom.local`을 만듭니다. **아직 없는 설치 경로**와 웹·API HTTPS 주소, TLS 파일 경로, 허용 대역, 사전에 준비한 로컬 Docker 채점 이미지를 지정합니다. `http_server`는 `uvicorn-asgi`, `instructor_assignment_languages`는 `python`입니다. Google 기능을 시험하는 경우에만 연동판에 `"google_client_enabled": true`를 추가하고 별도 인증 설정을 따릅니다.
3. `source` 터미널은 유지합니다. 새 Bash 창에서 `portal-offline.html`이 있는 준비 폴더로 이동합니다. 안내 화면의 **파일 확인 → 빌드 시험 → 환경 점검 → 새로 설치**를 차례로 실행합니다. 매번 `ok=true`와 `temporary_removed=true`를 확인한 뒤 다음 단계로 이동합니다. 채점 이미지, 인증서, IDE는 별도 준비물입니다.
4. `installed`와 `restore_pending=false`이면 처음의 `source` 터미널로 돌아옵니다. 일반 설치 명령을 건너뛰고 **START.html → 3. 설치 확인**의 `setup-status`부터 실행합니다. `first_admin=ready`이면 계정 생성을 건너뜁니다. `restore_pending=true`이면 관리자 생성과 기동을 멈추고 원래 복원 절차로 돌아갑니다.
5. 동봉 문서의 3~7단계에서 HTTPS와 포털 접속, 교수자 로그인, 합성 학생 두 명의 ZIP 수신과 제출·재제출, 최신 점수와 이전 최고점, 백업·복원을 확인합니다. [실습실 좌석 교대 시험](seat-handover.md)을 실시합니다. 갱신 학교의 수령 기록을 새 학교에 사용하지 마세요.

## 설치 중단 점검

설치가 끝났는지 먼저 확인합니다. 설치가 중단된 새 서버만 점검합니다. `portal-offline.html`이 있는 준비 폴더에서 Bash를 열고 다음 명령을 실행합니다. 설치 당시 판을 입력하세요. 연동을 꺼 두었더라도 Google 연동판이면 `google`입니다.

```bash
read -r -p '검증한 Offline-Intake.pyz의 절대 경로 > ' receiver
read -r -p '받은 판 (standard 또는 google) > ' edition
python3.12 -ISB "$receiver" inspect \
  --source "$PWD/Autograde-Institution-Python/source" \
  --profile "$PWD/Autograde-Institution-Python/classroom.local" \
  --release 81c570880dc0 --expect "$edition"
```

- **check_prerequisites**이면 최초 설정과 사본이 일치합니다. 최초 오류를 해결한 뒤 환경 점검부터 다시 진행하세요.
- **installed**는 설치 완료 기록이 있어 재시도를 중단하는 경우입니다. 종료값 1이더라도 `setup-status`로 이동하세요.
- **restore, upgrade, data, service**는 기존 작업 또는 자료가 있습니다. 폴더를 유지하고 해당 작업 담당자에게 확인하세요.
- **busy, changed**는 다른 작업이 끝난 뒤 다시 점검합니다. **source, snapshot, record_mismatch**는 최초 설치 자료와 설치판을 확인하세요. 기록을 임의로 바꾸지 마세요.

## 공급 담당자

아래는 내부 시험용 준비 절차입니다. **수령 도구 ZIP만으로 서버를 설치할 수 없습니다.** 최신 설치 자료를 갖춘 빌드 장비에서 [기록 대조](../testing/direct-install.md#기록-대조)를 먼저 통과해야 합니다. 실제 학교에 발송하거나 운영 승인하는 명령은 포함하지 않습니다.

- `Autograde-Portal-Intake-81c570880dc0/delivery.json`과 `Autograde-Offline-Intake-81c570880dc0/offline.json`을 승인된 같은 키로 따로 서명합니다. 기존 OpenSSH Ed25519, SHA-512, `autograde-evaluation-v1@simultech-kr`을 사용합니다. 발급기에는 공개키와 분리된 서명만 제공합니다.
- 두 목록의 지문, 수령 도구 ZIP의 지문, 신청한 판과 기종을 대조합니다. 이전 학교판 대장과 발급 도구를 사용하지 않습니다. 서명 두 개는 설치 파일의 검증용입니다. 학교별 발급 승인 및 취소 여부는 별도 확인 대상입니다.
- 필요한 조합 한 건만 생성합니다. 아래 명령은 저장소 루트의 Bash에서 실행합니다. 출력 경로는 공급 자료 폴더 밖에 있어야 합니다.

```bash
(
  set -eu
  umask 077
  media="$(cd ../output && pwd -P)"
  read -r -p '설치판 (standard, google) > ' edition
  read -r -p '기종 (macos-arm64, ubuntu-arm64, ubuntu-amd64) > ' target
  read -r -p 'delivery.json 서명 파일 절대 경로 > ' sig
  read -r -p 'offline.json 서명 파일 절대 경로 > ' extra
  read -r -p '공개키 파일 절대 경로 > ' public
  read -r -p '별도로 확인한 SHA256: 공개키 지문 > ' fingerprint
  read -r -p '새 order 폴더 절대 경로 > ' output
  python3.12 -ISB scripts/build_service_order.py issue \
    --media "$media" --desk "$media/Autograde-Offline-Intake-81c570880dc0" \
    --signature "$sig" --offline-signature "$extra" --public-key "$public" \
    --fingerprint "$fingerprint" --expect "$edition" --target "$target" --output "$output"
)
```

성공하면 `orders_created=1`입니다. 새 폴더를 만들기 전에 서명과 신청 조합을 검사하고, 발급 전에 최종 파일 구성을 다시 확인합니다. 전달 폴더는 그대로 유지하세요. 단일 목록용 `Update-Intake.pyz`와 이 절차의 `Offline-Intake.pyz`는 전달 폴더 구성이 다릅니다.
