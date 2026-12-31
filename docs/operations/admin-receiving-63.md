# R10.49.63 수업 서버 ZIP 검사

**기관 전산 담당자용 내부 시험 자료입니다.** 이 검증기는 기존 R10.49.62 서버를 갱신하거나 갱신을 마친 .63 서버를 교체할 때 사용합니다. 수업 서버나 학생 PC에 설치할 필요가 없습니다.

## 받은 파일을 열기 전에

1. 검증기 ZIP인 `Autograde-Verify-R10.49.63.zip`의 SHA-256을 별도 신뢰 경로로 전달받은 값과 대조하세요. 검증기 자체가 다르거나 비교할 값이 없으면 중단합니다. Mac은 `shasum -a 256 파일명`, Ubuntu는 `sha256sum 파일명`을 사용합니다.
2. 검증기만 새 폴더에 풉니다. `VERIFY.html`, `Autograde-Receive.pyz`, `delivery.json`, `README.md`, `SHA256SUMS`가 있습니다. 수업 서버 ZIP은 아직 풀지 마세요. 동봉한 지문 목록은 파일 손상을 확인할 때 사용합니다.
3. 아래에서 필요한 작업 하나를 고릅니다. **학생 자료, 실제 수업 백업, 계정 비밀번호나 개인키는 검증기에 넣지 마세요.** 이 단계는 서버 도구의 전달 상태만 확인합니다.

| 진행할 작업 | 선택할 ZIP |
| --- | --- |
| 서버 갱신 | .63 서버 갱신 ZIP 한 개 |
| 원본과 대조해 복원 | .63 갱신·교체 ZIP과 기존 .62 설치본 한 개 |
| 반납 전 최종 백업·분리 복원 | 위 세 개와 .63 최종 백업 도구 ZIP 한 개 |

기존 설치본은 원래 서버의 표준판 또는 Google 연동판과 장비 종류를 확인하고 고릅니다. `Classroom` 통합 ZIP 또는 그 안의 `server/`에 있는 `Compact` ZIP 중 하나만 있으면 됩니다. 서로 다른 폴더에 그대로 두고 선택할 수 있습니다. 파일명을 바꾸지 마세요.

## 브라우저로 확인하기

1. 검증기의 `VERIFY.html`을 Chrome에서 엽니다. 오프라인으로 사용할 수 있습니다. **진행할 작업**을 선택합니다.
2. 교체나 반납 시 원래 서버의 계정 방식과 장비를 고릅니다. 파일명에 맞춰 각 ZIP을 하나씩 선택합니다. 원본 서버 선택을 변경하면 새로 필요한 기존 설치본을 다시 선택하세요.
3. 서명 자료를 받았다면 `delivery.json.sig`와 **별도 경로로 확인한 발행자 공개키 지문**을 모두 넣습니다. 지문은 `SHA256:`으로 시작합니다. 한 번 서명 확인을 시작하면 입력을 지워도 서명 확인이 필요합니다. 자료가 잘못됐으면 발행자에게 다시 요청하세요.
4. 확인 버튼을 눌러 파일별 결과를 봅니다. 실패한 ZIP만 다시 선택해 재검사할 수 있습니다. 새 작업을 시작하거나 공용 PC를 떠날 때는 **초기화**하고 창을 닫으세요.

| 화면의 결과 | 다음 행동 |
| --- | --- |
| 파일 확인 실패 | 파일을 열지 마세요. 선택한 판, 원래 파일명, 전송 완료 여부를 확인합니다. 크기나 지문이 다르면 원본을 다시 받으세요. |
| 서명 확인 실패 | 파일을 열지 마세요. 이 판의 서명 파일과 별도로 받은 공개키 지문을 대조합니다. 서명 절차를 생략하지 않습니다. |
| 파일 일치 · 서명 미확인 | 파일 내용이 목록과 일치했습니다. 발행자는 확인되지 않았습니다. 미서명 시험은 별도 경로로 받은 기관 대장의 원본 지문까지 대조하세요. |
| 파일·서명 일치 | 선택한 파일과 지정한 발행자의 목록 서명을 확인했습니다. 내부 시험 설치의 사전 조건을 확인합니다. |

브라우저는 선택한 파일의 이름·크기와 순서대로 나눈 8MiB 단위 SHA-256을 검사합니다. 터미널은 파일 전체 SHA-256과 링크 여부도 확인합니다. 둘 다 15가지 파일이 기록된 전체 배포 목록의 서명을 확인할 수 있습니다. 선택하지 않은 파일과 폴더 내 다른 파일은 검사하지 않습니다. 파일이 바뀌었거나 다시 복사했다면 처음부터 대조하세요.

## 터미널에서 확인하기

Mac 또는 Ubuntu에서 Python 3.12를 사용합니다. 발행자 서명을 확인하려면 OpenSSH가 필요합니다. 검증기를 푼 폴더에서 다음 예시의 경로를 실제 파일 위치로 바꿉니다. 경로의 상위 폴더에도 심볼릭 링크를 사용하지 마세요.

```sh
set -eu
tool="$PWD/Autograde-Receive.pyz"
update="$HOME/Downloads/Autograde-Portal-Update-R10.49.63.zip"
replacement="$HOME/Downloads/Autograde-Replacement-R10.49.63.zip"
continuity="$HOME/Downloads/Autograde-Continuity-R10.49.63.zip"
previous="$HOME/Downloads/Autograde-Classroom-R10.49.62-standard-ubuntu-amd64.zip"
```

서명을 받은 경우 공개키 파일과 서명 파일을 준비합니다. 아래는 Ubuntu x86-64 표준판 최종 백업 준비 예시입니다. 마지막 줄의 지문은 별도로 받은 실제 **공개키 지문**으로 바꾸세요.

```sh
python3.12 -ISB "$tool" --mode continuity --update "$update" \
  --replacement "$replacement" --continuity "$continuity" \
  --previous "$previous" --edition standard --target ubuntu-amd64 \
  --signature "$HOME/Downloads/delivery.json.sig" --public-key "$HOME/Downloads/publisher.pub" \
  --fingerprint 'SHA256:별도경로로받은공개키지문'
```

미서명 내부 시험에는 필요한 명령 하나만 실행합니다.

```sh
python3.12 -ISB "$tool" --mode update --update "$update" --files-only
```

```sh
python3.12 -ISB "$tool" --mode replacement --update "$update" --replacement "$replacement" \
  --previous "$previous" --edition standard --target ubuntu-amd64 --files-only
```

```sh
python3.12 -ISB "$tool" --mode continuity --update "$update" --replacement "$replacement" \
  --continuity "$continuity" --previous "$previous" --edition standard --target ubuntu-amd64 --files-only
```

`--edition`은 `standard` 또는 `google`입니다. `--target`은 `ubuntu-amd64`, `ubuntu-arm64`, `macos-arm64` 중 하나입니다. 서명이 있는 경우 `--files-only`를 빼고 서명·공개키·지문 세 옵션을 함께 지정합니다. 선택하지 않은 작업의 옵션이나 같은 옵션을 두 번 넣으면 중단합니다.

종료 코드 0은 선택한 검사가 끝났다는 뜻입니다. 1은 검사 실패, 2는 옵션 오류입니다. `--json`을 추가하면 `ok`와 `code`만 출력합니다. `files_matched`는 파일 대조, `verified`는 발행자 서명까지 확인한 결과입니다. 원본 ZIP과 별도 수령증 사본은 만들지 않습니다.

## 검사가 끝나면

갱신은 갱신 ZIP의 시작 안내, 교체는 교체 ZIP의 `START.html`을 따릅니다. 반납 예정이면 원본을 중지한 뒤 **장비를 반납하기 전에** 최종 백업 도구의 `README.md`에 따라 원본과 대조하고 기록을 독립적으로 보관합니다. `CHECKLIST.html`에서 반납 전후 항목을 확인하세요.

이 검사는 백업의 최신 상태나 실제 복원 성공을 증명하지 않습니다. 갱신 ZIP 안에는 비공개 채점 자료와 서버 소스가 들어 있습니다. 모의 계정으로 격리된 시험망에서만 사용하세요. 학생 배포, 운영과 외부 판매는 별도 승인이 필요합니다.
