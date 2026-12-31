# Ubuntu 서버와 사전 빌드 웹 도구 받기

> **운영 이력판 `3405e7cc80d5`을 받으셨나요?** [이 판의 설치 도우미](history-desk.md)에서 시작하세요. 아래 안내는 이전 첫 수업판의 파일과 기록을 확인할 때 사용합니다.

**기관 전산 담당자용 · Ubuntu 24.04 AMD64 · 첫 수업 검토판 `7b9bba1fb0d4` · 운영 출하 보류**

[PC 화면](../testing/assets/seat160/desk-1366.png) · [휴대폰 화면](../testing/assets/seat160/desk-390.png) · [시험 결과](../testing/first-class-web-intake.md)

서버와 웹 도구 ZIP을 함께 받았다면 이 절차를 사용합니다. 두 파일의 판과 내용을 한 번에 확인하고 웹 실행 점검과 설치 후 점검에 쓸 폴더를 준비합니다. **이 과정에서 서버를 설치하거나 기존 서비스를 변경하지 않습니다.** 서버 ZIP만 받았거나 ARM64에서 직접 빌드할 때는 [서버 단독 인수](first-class-intake.md)를 사용하세요.

## 1. 받기 전에 확인할 사항

- 기관에서 신청한 표준판 또는 Google 연동판을 확인합니다. 이 절차는 CPU가 AMD64인 장비용입니다. Google 연동판도 계정 인증과 Classroom 권한 설정을 따로 진행해야 합니다.
- 시험 서버의 설치 전용 일반 계정에 Python 3.12, OpenSSH 클라이언트, Linux x64용 Node.js 26.15.1, npm 11.21.3, `libatomic1`을 준비합니다. 장비 점검에는 Docker와 systemd 시스템 버스도 필요합니다. 사용 중인 서버의 전역 Node.js를 바꾸지 마세요.
- 파일을 받은 곳과 **별도로 기관에서 확인한 연락 경로**를 통해 발행자 Ed25519 공개키 지문(`SHA256:` 포함), 도구 폴더의 `SHA256SUMS` 지문, 웹·설치 대조 도구와 각 목록의 지문을 받습니다. 서명이나 확인된 지문이 없다면 여기서 멈추세요. 이 저장소의 시험 기록은 기관 승인 자료로 쓸 수 없습니다.

## 2. 두 폴더 구분하기

**도구 폴더** `Autograde-Ubuntu-Web-Intake-7b9bba1fb0d4`에는 안내 화면, 인수 도구, 장비 검사기, 통합 목록, 지문 목록이 있습니다. 이 폴더에서 Bash를 열고 아래 첫 명령의 결과를 별도로 받은 목록 지문과 비교하세요.

```bash
sha256sum SHA256SUMS
```

같을 때만 아래 명령을 실행합니다. `START.html`, `Web-Intake.pyz`, `ubuntu_course_preflight.py`, `delivery.json`이 모두 `OK`인지 확인합니다.

```bash
sha256sum --check --strict SHA256SUMS
```

**전달 폴더**에는 아래 네 파일만 둡니다. 예시는 표준판입니다. Google 연동판은 ZIP 이름 두 곳의 `standard`가 `google`입니다. 받은 이름과 압축 상태를 유지하세요.

```text
Autograde-Classroom-7b9bba1fb0d4-standard-amd64.zip
Autograde-Web-Tools-7b9bba1fb0d4-standard-amd64.zip
delivery.json.sig
publisher.pub
```

통합 목록 원본은 도구 폴더에 있습니다. 이전 서버 단독용 `delivery.json.sig`는 통합 목록에 사용할 수 없습니다.

## 3. 서명과 장비 확인 후 준비하기

1. 도구 폴더의 `START.html`을 브라우저에서 열고 **도구 폴더 확인**에 표시합니다. **설치판 선택**에서 신청한 판을 고르고 표시된 파일 네 개가 실제 전달 폴더와 같을 때 확인합니다.
2. **명령 복사**를 누르고 같은 도구 폴더의 Bash에서 실행합니다. 판을 변경했다면 다시 복사합니다. 입력창에 전달 폴더의 절대 경로와 별도로 확인한 발행자 공개키 지문을 차례로 넣습니다. 경로에 따옴표를 붙이지 마세요.
3. `check`가 통합 목록 서명과 두 ZIP을 검증합니다. 이어서 장비 검사가 통과하면 준비 폴더를 묻습니다. 두 폴더 밖에서 쓸 수 있는 **아직 없는 폴더**의 절대 경로를 입력합니다. 예를 들어 상위 폴더가 이미 있는 `/srv/evaluation/class-01`입니다.
4. `prepare`는 전달 자료를 다시 검증합니다. 종료 코드 0과 파일 13개가 준비됐는지 확인합니다. 기존 폴더가 있으면 다른 새 경로를 사용하세요.

| 준비 폴더 안의 위치 | 용도 |
| --- | --- |
| `web/START.html` | **여기부터 시작합니다.** [웹 임시 점검](first-class-prebuilt.md)에서 `web`의 목록과 도구 지문을 확인합니다. 준비 경로를 묻는 단계에서 `kit`의 절대 경로를 입력합니다. |
| `kit/` | 서버 원본 6개입니다. 파일을 추가하거나 이동하지 않습니다. 웹 임시 점검의 `compiled_here=false`, `temporary_removed=true`와 HTTP 6항목 통과를 확인한 뒤 기관 승인에 따라 [설치 담당자 절차](first-class-prebuilt.md#3-내부-설치-시험의-판정-기준)를 진행합니다. 웹 안내 화면은 임시 점검만 제공합니다. |
| `audit/START.html` | [설치 파일 대조](first-class-web-audit.md)에서 `audit`의 목록과 도구 지문을 확인합니다. 설치가 끝난 서버의 `installation.json`이 있는 경로를 지정합니다. |

## 중단됐을 때

| 표시된 단계 | 해결 방법 |
| --- | --- |
| `host`, `openssh` | 일반 계정의 Python 3.12와 `/usr/bin/ssh-keygen` 실행 권한을 확인합니다. 화면에서 명령 전체를 다시 복사합니다. |
| `publisher` | 기관의 공개키 지문과 통합 목록용 서명을 다시 확인합니다. 전달된 공개키에서 지문을 추출해 대신 사용하지 마세요. |
| `delivery`, `server`, `web` | 선택한 판과 네 파일을 확인합니다. 해당 ZIP이 손상됐다면 같은 판의 원본을 다시 받습니다. |
| 장비 점검 | 실패한 구성 요소와 버전을 확인합니다. Docker나 시스템 버스가 준비되지 않았다면 설치 담당자에게 알립니다. |
| `location`, `prepare` | 링크가 없는 로컬 경로, 상위 폴더의 쓰기 권한과 여유 공간을 확인합니다. 기존 준비본을 보존합니다. |
| `changed` | 복사나 다른 작업이 끝난 뒤 도구 확인부터 다시 시작합니다. |

## 공급사에서 한 판만 발행하기

공급사 빌드 담당자는 동일한 검토판의 원본 매체와 설치·웹·대조 도구를 유지합니다. 저장소 루트에서 일반 계정으로 실행합니다. 기존 도구가 있다면 `verify`만 실행합니다. **처음 만들 때만** 같은 명령의 `verify`를 `catalog`로 바꿉니다. 이 단계에서는 ZIP을 새로 저장하지 않습니다.

```bash
media=$(cd ../output && pwd -P)
desk="$media/Autograde-Ubuntu-Web-Intake-7b9bba1fb0d4"
python3.12 -ISB scripts/build_prebuilt_intake.py verify --media "$media" --desk "$desk"
```

발행 책임자가 두 판의 통합 목록 `delivery.json` 원문을 검토한 후 별도의 서명 환경에서 승인된 Ed25519 키로 OpenSSH 서명을 생성합니다. 서명 네임스페이스는 `autograde-evaluation-v1@simultech-kr`입니다. 개인키는 서명 환경에만 둡니다.

`signed`에는 서명과 공개키가 있는 폴더, `pin`에는 승인한 공개키 지문, `order`에는 매체·도구 폴더 밖의 새 절대 경로를 지정합니다. Google 연동판은 `--expect google-amd64`로 변경합니다.

```bash
python3.12 -ISB scripts/build_prebuilt_intake.py issue \
  --media "$media" --desk "$desk" --expect standard-amd64 \
  --signature "${signed:?}/delivery.json.sig" --public-key "$signed/publisher.pub" \
  --fingerprint "${pin:?}" --output "${order:?}"
```

발행 결과가 `ok=true`, `signature_verified=true`, `orders_created=1`이고 요청한 판과 같은지 확인합니다. 전달 폴더에는 그 판의 파일 네 개만 들어갑니다. 도구 폴더는 별도로 제공합니다. 기관에는 승인된 경로로 지문을 전달하세요. 이 명령의 성공은 상용 출하 승인을 의미하지 않습니다.
