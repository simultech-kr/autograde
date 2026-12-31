# Ubuntu 수업 서버를 한 묶음으로 받기

**Ubuntu 24.04에서 Python 수업을 시험하는 기관 전산 담당자**를 위한 절차입니다. 검토판 `43753621c90a`는 서버 한 판, CPU에 맞는 채점기와 설치 의존성, 설치 명령, 백업·장비 이전 도구를 ZIP 한 개로 제공합니다. 교수자는 설치 후 **수업 점검**부터 시작합니다.

[검증한 환경과 남은 인수 항목](../testing/ubuntu-publication-delivery.md) · [기존 서버의 수업을 옮길 때](ubuntu-publication.md) · [휴대전화 화면](../testing/assets/seat128/signed/guide-375.png)

![단계별 상단 메뉴와 설치판, 대상 장비, 버전을 보여 주는 첫 화면](../testing/assets/seat128/signed/guide-1280.png)

## 1. 필요한 파일 선택

1. Ubuntu 서버에서 `dpkg --print-architecture`를 실행합니다. Intel·AMD 64비트는 `amd64`, ARM 64비트는 `arm64`입니다. 학생이 쓰는 PC의 종류는 이 선택에 영향을 주지 않습니다.
2. 학번 로그인 수업은 **표준판**을 선택합니다. 기관에서 Google 연동을 승인한 경우에만 **Google 연동판**을 선택합니다. Google 로그인과 Classroom 권한은 설치 후 따로 설정합니다.
3. 전산 담당자가 아래에서 해당하는 ZIP 하나와 `delivery.json.sig`, `publisher.pub`를 받습니다. 비공개 채점 자료를 포함합니다. 학생에게는 학습용 IDE만 따로 배포합니다.

| 로그인 | Intel·AMD 64비트 | ARM 64비트 |
| --- | --- | --- |
| 표준판 | `Autograde-Classroom-43753621c90a-standard-amd64.zip` | `Autograde-Classroom-43753621c90a-standard-arm64.zip` |
| Google 연동판 | `Autograde-Classroom-43753621c90a-google-amd64.zip` | `Autograde-Classroom-43753621c90a-google-arm64.zip` |

## 2. 압축을 풀기 전에 검증

기관이 신뢰하는 별도 채널로 **이 판의 검증 도구** 폴더 `Autograde-Ubuntu-Delivery-43753621c90a`와 승인된 배포자 공개키 지문을 받습니다. 담당자가 독립적으로 확인한 검증 도구를 사용하세요. 수령한 ZIP과 같은 곳에 적힌 지문만으로 배포자를 판단할 수 없습니다. 서명이나 독립적으로 확인한 지문이 없으면 여기에서 중단합니다.

- **Chrome에서 확인**할 때는 검증 도구의 `VERIFY.html`을 열고 원본 ZIP과 `delivery.json.sig`를 선택합니다. 별도 채널에서 받은 `SHA256:` 공개키 지문을 입력합니다. 브라우저는 서명에 포함된 공개키로 검증합니다. 확인 결과의 전체 파일명과 버전을 위 표와 대조합니다.
- **Ubuntu 터미널에서 확인**할 때는 Python 3.12와 OpenSSH의 `ssh-keygen`을 준비합니다. 아래 예시는 신뢰한 검증 도구와 수령한 세 파일이 각각 별도 폴더에 있는 표준판입니다. 지문은 공개키 파일에서 방금 계산한 값을 복사해 넣지 마세요.

```bash
set -eu
kit="$HOME/trusted/Autograde-Ubuntu-Delivery-43753621c90a"
cd "$HOME/received"
archive=Autograde-Classroom-43753621c90a-standard-amd64.zip
read -r -p '별도로 확인한 공개키 지문을 입력하세요 ' fingerprint
python3.12 -ISB "$kit/Verify.pyz" --audience institution \
  --signature delivery.json.sig --public-key publisher.pub \
  --fingerprint "$fingerprint" --artifact "$archive"
```

파일명이 다르거나 지문·서명 오류가 나면 설치를 중단하고, 담당자에게 판과 CPU를 확인해 원본을 다시 요청합니다. 서명은 **확인 대상이 공급자가 서명한 파일과 일치**한다는 의미입니다. 학교의 운영 승인과 제품 인증은 별도입니다.

## 3. 새 시험 장비에 설치

승인된 시험 전용 일반 계정으로 실행합니다. 위 검증이 통과한 같은 터미널에서 아래 명령을 실행하세요. 새 폴더가 이미 있으면 중단합니다.

```bash
set -eu
umask 077
mkdir classroom-media
python3.12 -ISB -m zipfile -e "$archive" classroom-media
cd classroom-media
sha256sum --strict -c SHA256SUMS
```

1. **5개 파일 모두 OK**일 때 바깥 폴더의 `START.html`을 엽니다. 포털과 런타임 ZIP은 압축 상태로 둡니다. 안내서의 서버 버전, CPU와 실제 장비가 같은지 확인합니다.
2. **파일 확인**에서 사전 도구를 준비합니다. OS, Node.js, Nginx, Docker 등 호스트 도구와 기관의 TLS 인증서는 별도 준비가 필요합니다. 호스트가 준비되면 서버 설치와 채점기 등록은 인터넷 연결 없이 진행할 수 있습니다.
3. **서버 설치**에서 설정 생성 → HTTPS 주소와 설치 경로 입력 → 채점기 등록 → 사전 점검 → 설치 → 관리자 생성 → 기동 순으로 명령을 실행합니다. `preflight`가 `checked`를 반환해야 합니다. 설정이 달라진 기존 설치는 덮어쓰지 않습니다. 설정과 개인키를 설치 묶음이나 고객지원 첨부 파일에 넣지 마세요.
4. **수업 점검**에서 가상 학생 2명으로 수령, 제출, 재제출, 성적 공개와 회수, 개인 자료 접근 차단과 좌석 교대를 확인합니다. 학생 IDE와 실물 좌석 시험은 별도입니다.
5. **백업·이전**이 필요하면 내부 `Autograde-Ubuntu-Operations-43753621c90a.zip`만 별도 폴더에 풀고 **그 안의 START.html**을 엽니다. 설치 때 사용한 포털 ZIP을 지정하고 [운영 절차](ubuntu-publication.md)를 따릅니다. 이미 진행 중인 수업을 옮길 때는 새 설치 명령을 기존 서버에 실행하지 마세요.

## 공급사에서 시험판 준비

저장소 루트에서 실행합니다. `../output`에는 이 판의 `Autograde-Portal-Review-43753621c90a`, 운영 ZIP, 검증된 의존성 원본 `Autograde-Ubuntu-Check-08ca712571a0`이 필요합니다. 이전 검사기에서 지문이 일치하는 의존성 ZIP과 채점기만 선별합니다. 이전 설치기나 서버는 전달하지 않습니다.

```bash
set -eu
umask 077
media=../output
catalog="$media/Autograde-Ubuntu-Delivery-43753621c90a"
builder=scripts/build_publication_handoff.py
python3.12 -ISB "$builder" catalog --media "$media" --catalog "$catalog" --check
```

최초 생성 시만 새 경로에 `--check`를 빼고 실행합니다. 네 ZIP을 저장하지 않고 지문을 계산합니다. 내부 확인용 ZIP이 필요할 때만 아래 명령을 사용합니다. `pack` 결과에는 기관 서명이 없습니다.

```bash
python3.12 -ISB "$builder" pack --media "$media" --catalog "$catalog" \
  --edition standard --arch amd64 --directory build/review-standard-amd64
python3.12 -ISB "$builder" pack --media "$media" --catalog "$catalog" \
  --edition standard --arch amd64 --directory build/review-standard-amd64 --check
```

기관 전달 전 공급사의 서명 담당자가 분리된 승인 환경에서 `delivery.json` 원본 바이트에 Ed25519 SSH 서명을 만듭니다. 네임스페이스는 `autograde-evaluation-v1@simultech-kr`입니다. 검증 도구 폴더에는 파일을 추가하지 마세요. 발행 장비에는 공개키와 서명만 전달합니다. 계약상 승인된 지문을 따로 대조한 뒤 아래 명령을 실행합니다.

```bash
read -r -p '승인된 공급사 공개키 지문을 입력하세요 ' fingerprint
python3.12 -ISB "$builder" issue --media "$media" --catalog "$catalog" \
  --edition standard --arch amd64 --directory ../output/approved-standard-amd64 \
  --signature /private/approved/delivery.json.sig \
  --public-key /private/approved/publisher.pub --fingerprint "$fingerprint"
```

`issue`는 해당 CPU의 실행 파일만 구성합니다. 서명과 내용이 일치할 때만 ZIP·공개키·서명이 들어 있는 새 폴더를 생성합니다. 검증 도구는 별도 경로로 전달합니다. 서명 담당자가 검토한 목록의 SHA-256은 `835d15d6ec80a085c991b98f41b4f5393d0fe946afb2712bdaad740d81f0834f`와 일치해야 합니다. 이번 시험에 쓴 임시 키는 폐기했으며 실제 공급자 서명은 발행하지 않았습니다.
