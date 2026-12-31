# Python 수업 자료를 열기 전 확인

배포한 수업 자료와 별도 경로로 받은 검증 도구를 사용하세요. 도구에는 수업 자료, 발행자 키와 서명이 들어 있지 않습니다. 학생에게는 연습 ZIP 하나만 전달합니다.

| 수령 대상 | ZIP 원본 | 압축을 푼 뒤 여는 파일 |
|---|---|---|
| 교수자 | `Autograde-Python-Professor-R10.49.28.1.zip` | `START.html` · 정답과 비공개 채점 자료 포함 |
| 학생 | `Autograde-Python-Lab.zip` | `Autograde-Python-Lab.html` · 공개 예제 3개 |
| 전산 담당자 | `Autograde-Python-Operations-R10.49.28.zip` | `START.html` · 서버 설치, 갱신과 설치 파일 대조 |

## Chrome에서 파일 확인하기

1. 확인 도구의 ZIP만 모두 풀고 `VERIFY.html`을 엽니다. 수업 자료는 압축을 유지합니다.
2. 수령 대상을 고릅니다. **학생**을 선택하면 학생용 파일 일치 후에만 해당 ZIP 사본을 저장할 수 있습니다. 교수자용 ZIP의 이름을 바꿔도 학생용으로 인정되지 않습니다.
3. 파일 이름을 확인하고 ZIP을 고릅니다. 이 기기에서 검사하며 파일은 전송되지 않습니다.
4. **발행자가 서명한 경우**에는 `delivery.json.sig`를 선택합니다. 학교 담당자와 별도 경로로 대조한 Ed25519 공개키의 SHA256 지문을 입력한 뒤 **서명과 파일 확인**을 누릅니다. 비밀번호와 개인키는 입력하지 마세요.
5. **서명을 발급하지 않은 시연 자료**의 파일만 비교할 때는 **파일 내용만 대조**를 고릅니다. 내용이 같아도 발행자는 미확인입니다. 서명 검사에 실패했다면 다른 방식으로 대신하지 말고 배포 담당자에게 문의하세요.

배포 목록은 세 역할의 파일을 함께 묶습니다. 서명은 이 도구의 `delivery.json` 원본에 대해 발급해야 합니다. 서명과 해당 자료가 모두 일치해야 수령 기록을 저장할 수 있습니다. 이 기록 자체는 서명되지 않았고 운영 승인이나 재배포 허가를 뜻하지 않습니다.

직접 만든 과제는 교수자 편집기에서 **배포 전 파일 확인**을 사용하세요. 공용 PC에서는 입력을 지우고 내려받은 파일도 정리하세요.

## 터미널에서 확인하기

macOS 또는 Ubuntu에 설치된 Python 3.12로 실행합니다. 검증 도구를 푼 폴더로 이동한 뒤 대상별 ZIP 한 개만 들어 있는 폴더를 지정합니다. 아래는 학생용 예시입니다. 다른 대상은 `student`를 `instructor` 또는 `institution`으로 바꾸세요.

서명이 없는 시연 자료의 대조 결과는 터미널에만 표시됩니다.

```sh
python3.12 -ISB Autograde-Verify.pyz --audience student --directory ../student/artifacts --contents-only
```

서명을 확인할 때는 OpenSSH가 필요합니다. 지문은 반드시 따로 확인한 값으로 바꾸세요. 수령 기록을 저장할 때 기존 파일을 덮어쓰지 않습니다.

```sh
python3.12 -ISB Autograde-Verify.pyz --audience student --directory ../student/artifacts \
  --signature ../student/delivery.json.sig --public-key ../student/publisher.pub \
  --fingerprint 'SHA256:별도경로로확인한지문' --receipt ../student-receipt.json
```

실제 배포를 준비하는 담당자는 기존 서명 시스템에서 검수된 `delivery.json` 원본에 대해 OpenSSH Ed25519 서명을 발급합니다. 용도 식별자는 `autograde-evaluation-v1@simultech-kr`입니다. 서버 운영용 파일과 학생용 ZIP을 같은 폴더에 담지 마세요. 검증 도구 자체와 발행자 공개키 지문은 자료 전달 경로와 별도로 배포합니다.
