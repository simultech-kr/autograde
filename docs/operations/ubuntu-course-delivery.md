# 분반별 과제 현황이 포함된 Ubuntu 기관 설치판

**[설치판 선택 화면 열기](../testing/assets/seat130/choose.html)** · [PC 예시](../testing/assets/seat130/choice/choice-1280.png) · [휴대폰 예시](../testing/assets/seat130/choice/choice-375.png) · [시험 근거와 한계](../testing/ubuntu-course-delivery.md)

`ac34029ae9c2`는 새 Ubuntu 24.04 시험 서버에서 Python 실습을 검토하는 판입니다. 한 ZIP에 포털, 해당 CPU용 설치 의존성과 채점기, 운영 도구와 수업 점검 안내가 들어 있습니다. 검증된 내부 시험용이며 실제 수업으로 전환하기 전에 기관 승인을 받아야 합니다. 기존 서버에 덮어쓰지 마세요. [이전 설치판](ubuntu-publication-delivery.md)은 설치·이전·복구 도구가 다릅니다.

## 기관 담당자가 요청할 파일

1. 설치할 **서버**에서 `dpkg --print-architecture`를 실행합니다. Intel·AMD 64비트는 `amd64`, ARM 64비트는 `arm64`입니다. 학생용 PC나 현재 웹 브라우저의 종류로 고르지 마세요.
2. 설치판 선택 HTML을 내려받아 브라우저로 엽니다. 선택 화면은 인터넷 연결 없이 작동합니다. 서버 CPU를 고르고 학번 로그인만 사용할 때는 **표준판**, Google 로그인을 사용하거나 Classroom을 연결할 계획이면 **Google 연동판**을 선택합니다. Google 기능 두 가지는 기관 관리자가 개별적으로 설정합니다.
3. **요청 문구 복사**로 전산 담당자에게 보낼 파일 목록을 얻습니다. 페이지에서 요청이 발송되지는 않습니다. 복사 권한이 없으면 선택된 내용을 직접 복사하세요. 인쇄도 가능합니다. 비밀번호, 실명이나 학생 명단은 필요 없습니다.
4. 담당자에게 ZIP 한 개와 `delivery.json.sig`, `publisher.pub`를 받습니다. 발행자 지문과 독립 검증 도구는 별도로 신뢰할 수 있는 경로로 확인합니다. 설치 파일은 전산 담당자만 취급하세요. 학생에게 전달할 IDE는 별도 배포합니다.

| 서버 | 표준판 ZIP | Google 연동판 ZIP |
| --- | --- | --- |
| Intel·AMD | `Autograde-Classroom-ac34029ae9c2-standard-amd64.zip` | `Autograde-Classroom-ac34029ae9c2-google-amd64.zip` |
| ARM | `Autograde-Classroom-ac34029ae9c2-standard-arm64.zip` | `Autograde-Classroom-ac34029ae9c2-google-arm64.zip` |

## 전산 담당자의 설치와 복구 준비

1. **압축 해제 전** 해당 판의 독립 검증 폴더에서 `VERIFY.html`을 열어 ZIP, 서명, 별도 지문을 확인합니다. 확인에 실패하면 실행을 중단하고 원본을 요청하세요. 파일명과 용량이 같아도 내용은 다를 수 있습니다.
2. 통과한 ZIP을 권한이 제한된 새 폴더에 풀고 최상위 `START.html`을 엽니다. **파일 확인 → 서버 설치** 순으로 진행합니다. 도구가 제시하는 명령은 선택한 CPU와 로그인 방식에 맞춰져 있습니다. Python 3.12, Node.js, Docker, HTTPS 인증서와 내부 포트 등 준비 조건을 먼저 확인하세요. 채점 이미지 등록은 담당자의 승인을 받고 진행합니다.
3. 설치 후 첫 관리자를 등록하고 수동 기동과 HTTPS를 점검합니다. 관리자 인증 앱을 등록하고 **서버·실습실 운영 → 수업 시작 준비 점검**에서 학생 웹, IDE API, 채점 작업자와 백업 상태를 확인합니다. 합성 계정으로 새 분반을 개설하고 담당 교수자를 배정하세요.
4. 별도 좌석에서 아래 수업 점검을 진행합니다. 동시 접속·채점 부하, 로그아웃과 좌석 교대 후 이전 학생의 코드·인증 정보가 노출되지 않는지도 확인합니다. Google 기능을 쓸 때는 실제 기관의 승인된 시험 계정으로 로그인·권한 해제도 확인하세요.
5. 백업·이전과 자동 시작은 같은 ZIP 안의 `Autograde-Ubuntu-Operations-ac34029ae9c2.zip`을 풀어 **운영 폴더의 START.html**을 따릅니다. 실제 수업 전, 빈 예비 서버에서 같은 판·로그인 방식·기관 ID·설치 경로로 복원하고 접수 건수와 점수, 자료, 로그인과 재제출을 원본과 비교하세요. 두 서버가 동시에 제출을 받지 않도록 합니다.

**오류가 나면** `runner_image_runtime_unavailable`은 채점 엔진을 사용할 수 없다는 뜻입니다. 서버 실행 계정으로 Docker 실행 상태와 접근 권한, 설치한 채점 이미지를 확인하세요. 학생에게 Docker 권한을 부여하지 마세요. 단순 포털 접속이나 빌드 성공만으로 채점이 가능한지 판단할 수 없습니다.

## 교수자의 두 좌석 점검

[수업 점검 화면](../testing/assets/seat130/guide/lesson-1280.png) · [과제별 인원 표시와 문제 해결](course-deadlines.md)

합성 학생 두 명을 등록하고 Python 과제를 공개합니다. 매 단계마다 **수업 개요 → 진행 중인 과제**를 새로고침하세요. 아래 예시는 한 학생만 IDE를 이용합니다.

| 수행한 작업 | IDE 수락 | 전체 제출 | 미제출 | 추가 확인 |
| --- | ---: | ---: | ---: | --- |
| 공개 직후 | 0명 | 0명 | 2명 | 분반, 제목과 마감 |
| 첫 학생이 수령 코드로 과제 열기 | 1명 | 0명 | 2명 | 과제 파일과 시작 안내 |
| 첫 학생이 만점 답안 제출 | 1명 | 1명 | 1명 | 제출 현황에서 두 학생의 구분 |
| 같은 학생이 일부 오답으로 재제출 | 1명 | 1명 | 1명 | 최신 점수와 이전 최고점, 서로 다른 소스와 접수 시각 |

웹 제출은 IDE 수락 없이도 가능합니다. 점수 공개가 보류된 경우에는 공개 후 확인하세요. 학기 정산에서 최신·최고 기준을 각각 선택해 대조하고 다른 학생의 미제출과 0점을 구별합니다. 이 표는 현장 인수 절차입니다. 가상 서버에서 검증한 인원과 장비는 [검증 보고서](../testing/ubuntu-course-delivery.md)에 따로 기록했습니다.

## 공급사에서 선택한 ZIP만 준비

저장소 루트에서 실행합니다. 기존 서버의 실행 경로나 설정 파일을 변경하지 않습니다. 입력은 같은 버전의 검토 폴더와 운영 ZIP, 검증된 CPU별 런타임 원본입니다. 보관한 카탈로그가 있으면 먼저 대조합니다.

```bash
set -eu
umask 077
release=ac34029ae9c2
media=../output
catalog="$media/Autograde-Ubuntu-Delivery-$release"
builder=scripts/build_publication_handoff.py
python3.12 -ISB scripts/build_publication_operations.py --media "$media" --release "$release" \
  --verify "$media/Autograde-Ubuntu-Operations-$release.zip"
python3.12 -ISB "$builder" catalog --release "$release" --media "$media" --catalog "$catalog" --check
python3.12 -ISB scripts/ubuntu_choice.py --release "$release" --catalog "$catalog" \
  --verify "$media/Autograde-Ubuntu-Select-$release.html"
```

최초 생성 시에만 운영 ZIP의 `--verify`를 `--output`으로 바꾸고, 카탈로그 명령의 `--check`를 빼고, 선택 화면의 `--verify`를 `--output`으로 바꿉니다. 사용 중인 경로를 덮어쓰지 않습니다. `--release`를 생략하면 기존 설치 도구의 기본값은 `43753621c90a`로 유지됩니다.

**내부 검토 예시**로 표준판 Intel·AMD ZIP 한 개를 만듭니다. 운영 서명이 없는 파일입니다. 아래 경로는 새 폴더여야 합니다.

```bash
python3.12 -ISB "$builder" pack --release "$release" --media "$media" --catalog "$catalog" \
  --edition standard --arch amd64 --directory build/course-review-standard-amd64
python3.12 -ISB "$builder" pack --release "$release" --media "$media" --catalog "$catalog" \
  --edition standard --arch amd64 --directory build/course-review-standard-amd64 --check
```

**기관 전달**에는 공급사 검토와 승인을 마친 서명이 필요합니다. 해당 판의 `delivery.json` SHA-256은 `1585ebbb75ed592bfe13a92d9f8fa5e3a79c7f2985d295a9242f75c089a695dd`입니다. 지문을 별도 경로로 확인하고, 승인된 서명과 공개키가 있을 때만 다음 예시를 사용하세요. 이 검토판의 시험용 서명은 보존하지 않았습니다.

```bash
read -r -p '공급사 공개키 지문 ' fingerprint
python3.12 -ISB "$builder" issue --release "$release" --media "$media" --catalog "$catalog" \
  --edition standard --arch amd64 --directory ../output/course-authorized-standard-amd64 \
  --signature /private/approved/delivery.json.sig --public-key /private/approved/publisher.pub \
  --fingerprint "$fingerprint"
```

전달 폴더에는 선택한 ZIP·서명·공개키만 들어갑니다. 검증 도구와 공급사 공개키 지문은 별도 경로로 보냅니다. 고객이 보관할 원본은 자동 정리 대상에서 제외합니다.
