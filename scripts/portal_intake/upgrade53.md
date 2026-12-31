## 갱신 후 운영 도구 선택

**별도 경로에서 확인한 수령 도구 ZIP의 SHA-256**과 실제 지문이 일치할 때만 아래 두 도구를 사용하세요.
두 도구는 설치·갱신 ZIP 7개의 서명 범위에 포함되지 않습니다. 압축을 푼 뒤 다음 SHA-256도 대조하세요.

    __SHA256__  Autograde-Server-Operations-R10.49.53.zip
    __SHA256__  Autograde-Rebuild.pyz

### 1. 운영 점검에 사용할 설치 ZIP 준비

- **.53 신규 설치**는 설치본 안에 있는 `Autograde-Compact-…zip`의 폴더를 사용합니다. 2단계로 이동하세요.
- **.52에서 갱신**할 때는 기존 .52 운영 도구와 .52 설치본 안의 `Autograde-Compact-…zip`을 보관하세요.
  .53 점검에는 같은 계정 방식과 CPU에 맞는 **.53 내부 ZIP**이 필요합니다. 이미 가지고 있다면 2단계로 이동하세요.
- **갱신 ZIP만 받은 경우** 아래 도구로 .52 내부 ZIP과 위에서 서명을 확인한 .53 갱신 ZIP을 조합합니다.
  이 명령은 점검에 필요한 파일만 만듭니다. 서버 갱신은 갱신 ZIP의 **START.html**에 따라 별도로 진행하세요.

수령 도구를 푼 폴더에서 실행합니다. 예시는 Ubuntu x86-64 표준판입니다. 모든 경로를 실제 절대 경로로 바꾸고,
`--previous`에는 기존 서버의 계정 방식과 CPU에 맞는 원래 파일을 지정하세요.
`--output`에 지정할 새 폴더는 미리 만들지 마세요.

```bash
python3.12 -ISB Autograde-Rebuild.pyz \
  --previous /absolute/Autograde-Compact-standard-ubuntu-amd64.zip \
  --update /absolute/Autograde-Portal-Update-R10.49.53.zip \
  --output /absolute/new-directory
```

새 폴더에 .52와 **이름이 같은 .53 내부 ZIP 한 개**가 생깁니다. 두 판의 파일을 같은 폴더에 넣지 마세요.
.52 원본이 없거나 지문이 다르면 작업을 멈추고 발행 담당자에게 해당 기종의 .53 설치본을 요청하세요.

### 2. 실행 중인 서버와 같은 판으로 점검

.53 갱신에 성공하면 동봉한 `Autograde-Server-Operations-R10.49.53.zip`을 별도 폴더에 풉니다.
그 폴더에서 기존 `classroom.json`의 절대 경로와 **.53 내부 ZIP이 있는 폴더**를 지정합니다.

```bash
python3.12 -ISB Autograde-Operate.pyz status \
  --profile /absolute/classroom.json \
  --kits /absolute/new-directory
```

점검 결과와 후속 작업은 **OPERATE.html**에서 확인하세요. .52로 복귀하면 보관해 둔 **.52 운영 도구와 .52 내부 ZIP**으로 다시 점검하세요.
