# 서버 설치·갱신 ZIP을 받았을 때

**R10.49.53** 파일을 받았다면 [해당 판의 수령·점검 절차](server-53.md)를 따르세요. 아래 .52용 발행 목록과 지문을 섞지 마세요.

발행사 내부에서 패키지와 고지문을 검토하려면 [설치본별 구성과 미결 항목](server-components.md)을 사용합니다. 기관에 전달한 ZIP을 확인하는 단계는 아래와 같습니다.

**R10.49.52 기관 시험용**입니다. 받은 파일을 열기 전에 대상 장비·계정 방식, 발행자와 내용이 맞는지 확인합니다. 한 기관에서 설치할 파일은 ZIP 한 개입니다. 나머지 여섯 개를 내려받을 필요가 없습니다.

[검사 도구 사용법](../../scripts/portal_intake/README.md) · [시험 근거](../testing/server-intake.md) · [신규 설치](server-delivery.md) · [기존 .51 수업 갱신](portal-menu-update.md)

> 현재 보관본은 미서명 내부 평가본입니다. 실제 발행자 서명과 독립적으로 확인한 지문이 없으면 기관 수령을 완료할 수 없습니다. 시험에 사용한 임시 키는 폐기했습니다. 실수업과 재배포 승인은 별도입니다.

## 기관 전산 담당자

**먼저 확인할 자료**는 기관에서 승인한 발행자의 공개키 지문과 검증 도구 ZIP의 지문입니다. 두 값은 전달받은 서버 파일과 별개인 신뢰 경로에서 확인하세요. 미리 확보한 값이 없으면 발행 담당자에게 요청하세요.

1. `Autograde-Intake-R10.49.52.zip`을 받은 뒤 기관이 따로 확인한 SHA-256과 일치하는지 확인합니다. 이 ZIP은 검증 도구이므로 수업 서버에 설치하지 않습니다.
2. 도구를 별도 폴더에 풀고 **VERIFY.html**을 엽니다. 새 서버라면 서버 기종과 계정 방식을 선택합니다. 기존 .51 기관 시험 서버라면 **기존 서버 갱신**을 선택합니다.
3. 전달받은 `artifacts` 안의 ZIP과 `delivery.json.sig`를 고르고, 별도 경로의 발행자 공개키 지문을 입력합니다. **서명과 ZIP 확인**을 누릅니다. 파일 및 인증 정보는 외부로 전송되지 않습니다.
4. **파일 이름과 크기**, **발행자 지문과 서명**, **ZIP 내용**이 모두 일치하는지 봅니다. 파일이 바뀌면 다시 확인합니다. 오류가 있으면 압축을 풀지 마세요.
5. 보관할 때는 [터미널에서 대조와 보관](../../scripts/portal_intake/README.md#터미널에서-대조와-보관)을 따릅니다. 검증한 ZIP과 목록 원본, 서명, 공개키가 새 폴더의 `verified/` 아래에 있습니다. `receipt.json`은 서명되지 않은 확인 기록입니다.
6. 기관이 승인한 시험 환경에서 `verified/artifacts/`의 해당 ZIP만 새 전용 폴더에 풀고 **START.html**을 엽니다. 자료에는 비공개 정답이 들어 있으므로 학생에게 제공하지 마세요.

![발행자 서명과 서버 ZIP을 검사하는 화면](../testing/assets/intake52/verify-1366.png)

[좁은 화면과 어두운 테마 예시](../testing/assets/intake52/verify-320.png)

### 고지 자료 확인

검증 도구에 동봉된 `Autograde-Notices-R10.49.52.zip`을 열고 `README.md`를 읽습니다. `notices/계정방식/기종/`에 같은 기종의 `review.json`과 `NOTICES.txt`가 있습니다. 원본 12개를 그대로 보존했습니다. 검토 항목은 여섯 설치본에 공통인 29건을 포함해 전체 43건입니다. 갱신 ZIP은 두 판의 서버 프로그램을 담고 있으며 실제 빌드에 쓴 의존성 캐시는 별도로 대조합니다.

## 발행 담당자

### 1. 내부 평가본 대조

저장소 루트에서 Python 3.12와 Bash를 사용합니다. 원본 설치본 6종과 갱신본을 기존 폴더 구조로 보관한 매체가 필요합니다. `prepare`는 새 출력 경로를 사용합니다. 기존 결과를 대조할 때는 마지막 명령만 실행하세요.

```bash
media="$(cd ../output && pwd -P)"
tool="$media/Autograde-Intake-R10.49.52"
python3.12 -ISB scripts/build_portal_intake.py prepare --media "$media" --output "$tool"
python3.12 -ISB scripts/build_portal_intake.py prepare --media "$media" --output "$tool" --check
```

`--check`는 저장소의 고정 목록과 실제 ZIP 7개, 검증기와 고지 자료를 재생성해 비교합니다. 아래 지문은 이 시험본의 **재현용**입니다. 기관이 확인한 발행자 지문을 대신할 수 없습니다.

| 파일 | SHA-256 |
| --- | --- |
| 검증 도구 ZIP | `1797ab5ead7614afab92b9149d995d4e62a4bc35d9dbf0dfdf6052e5c742991b` |
| 서명할 원본 delivery.json | `34172d7afbdcfbf1a7a04d01e04542705a413b95b15a026a31a9ce639a5b068d` |
| 별도 고지 자료 ZIP | `69e5d4be7e10987d1f39ec82378d516b1895d810a3d375c9021addd6d92c0a0e` |

### 2. 승인된 서명 절차 연결

평가 자료의 전달 범위와 발행 권한을 먼저 확인합니다. 발행 담당자는 별도 서명 환경에서 원본 `delivery.json`을 그대로 서명합니다. 형식은 OpenSSH SSHSIG, Ed25519, SHA-512이며 용도 문자열은 `autograde-evaluation-v1@simultech-kr`입니다. 목록에 있는 ZIP 각각의 크기·전체 지문·8 MiB 구간 지문을 서명으로 묶습니다. 개별 ZIP의 서명이나 이전 판 또는 연습용 서명은 사용할 수 없습니다.

서명 담당자는 `delivery.json.sig`와 `publisher.pub`만 제작자에게 전달합니다. 개인키, 암호, 키 저장소를 프로그램에 넘기지 않습니다. 공개키 사용 권한과 폐기 여부는 기관의 별도 절차에서 확인합니다. 도구는 외부 키 서버를 조회하지 않습니다.

### 3. 승인받은 ZIP 한 개 준비

다음은 Ubuntu x86-64 표준판 예시입니다. `proofs`는 서명과 공개키를 받은 폴더입니다. `dest`는 원본 밖에 새로 만들 전용 전달 폴더입니다. 갱신본은 `--install standard ubuntu-amd64`를 `--update`로 바꿉니다.

```bash
read -r -p '발행 서명과 공개키가 있는 폴더  ' proofs
read -r -p '기관이 확인한 공개키 지문  ' fingerprint
read -r -p '생성할 전달 폴더  ' dest
python3.12 -ISB scripts/build_portal_intake.py stage \
  --media "$media" --install standard ubuntu-amd64 --output "$dest" \
  --signature "$proofs/delivery.json.sig" --public-key "$proofs/publisher.pub" \
  --fingerprint "$fingerprint"
```

결과의 `signature_verified`가 참이고 선택한 `artifact`의 이름과 지문이 맞는지 확인합니다. 전달 폴더에는 공개키, 서명, 원본 목록과 `artifacts/`의 ZIP 한 개만 들어갑니다. 실제 전달은 별도의 승인과 전달 경로가 필요합니다. `stage`는 파일을 외부로 보내지 않습니다.

**자료가 달라졌다면** 새 릴리스로 원본 지문, 목록, 서명, 고지 자료와 설치·갱신 시험을 다시 준비합니다. 이전 판의 검증 도구에서 허용 목록만 바꿔 통과시키지 마세요.
