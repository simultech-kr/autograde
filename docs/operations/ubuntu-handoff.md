# Ubuntu 서버 한 대에 맞는 평가판 전달하기

파일명이 `Autograde-Ubuntu-Offline-`으로 시작한다면 [오프라인 설치 안내](ubuntu-offline-install.md)를 사용하세요. 아래 절차는 `Autograde-Ubuntu-08ca712571a0-`으로 시작하는 기존 ZIP 전용입니다.

**기관 전산 담당자와 공급사 배포 담당자용 · Ubuntu 24.04 · Python 수업 · 08ca712571a0**

새 시험 장비 한 대에 필요한 설치판 하나와 해당 CPU용 검사기 하나를 ZIP 하나로 전달합니다. 학생용 IDE와 강의자료는 별도로 배포합니다. 이 ZIP 안에는 교수자 전용 자료가 있습니다. 수강생에게 공유하지 마세요.

[설치 안내 화면](../testing/assets/seat120/standard-1366.png) · [휴대폰 화면](../testing/assets/seat120/google-390.png) · [시험 결과와 한계](../testing/ubuntu-recovery.md) · [교수자용 채점 복구](recovery-progress.md)

## 기관에서 먼저 확인할 두 가지

1. 설치할 Ubuntu 장비에서 `dpkg --print-architecture`를 실행합니다. Intel·AMD 64비트는 `amd64`, ARM 64비트는 `arm64`입니다. 다른 결과가 나오면 설치를 멈춥니다.
2. 기관에서 운영할 로그인 방식을 고릅니다. 자체 로그인은 표준판 `standard`, Google 로그인을 추가하는 기관은 연동판 `google`을 요청합니다. Google 계정 연결과 Classroom 권한은 기관 설정과 별도 시험이 필요합니다.

| 장비 상태 | 진행 방법 |
| --- | --- |
| 빈 Ubuntu 24.04 시험 장비 | 이 문서의 수령 절차를 따릅니다. |
| 기존 기관 설치판 `d833beb51633` | [같은 판으로 갱신하고 필요하면 복귀](retry-update.md)합니다. 새 설치를 덮어쓰지 않습니다. |
| 기존 `08ca712571a0` | [채점 중단 확인과 복구](recovery-progress.md)로 이동합니다. |
| Git에서 실행하는 파일럿 또는 다른 버전 | 데이터 이전 계획과 복원 시험을 먼저 준비합니다. |

## 전달 파일 확인

기관은 새 전용 폴더에 ZIP 한 개, `publisher.pub`, `delivery.json.sig`를 받습니다. 기관이 이미 신뢰하는 별도 경로로 같은 판의 확인 도구와 배포자 공개키 지문을 확보하세요. 전달 메일에 들어 있는 지문만으로 진행하지 않습니다.

1. 파일을 풀기 전에 확인 도구의 `VERIFY.html`을 엽니다. 배포자 공개키, 지문, 서명과 원본 ZIP을 선택합니다. 화면에서 파일명과 판을 확인합니다.
2. 서명이 없거나, 승인된 지문과 다르거나, 파일이 변경됐으면 공급사에 다시 요청합니다. 이름 뒤에 `(1)`이 붙은 자동 저장 사본도 구분합니다.
3. 통과하면 비공개 새 폴더에 바깥 ZIP만 풉니다. `START.html`을 열고 안내에 따라 진행합니다. 내부 설치 ZIP과 검사기는 같은 위치에 그대로 둡니다.

터미널을 사용할 때는 다음 예시에서 경로와 지문을 교체합니다. 표준판 Intel·AMD 장비 기준입니다.

```sh
verify_dir=/trusted/Autograde-Ubuntu-Verify-08ca712571a0
cd /private/incoming/ubuntu
python3.12 -ISB "$verify_dir/Verify.pyz" \
  --audience institution --public-key publisher.pub \
  --signature delivery.json.sig --fingerprint "$TRUSTED_PIN" \
  --artifact Autograde-Ubuntu-08ca712571a0-standard-amd64.zip
```

## 실제 수업 전에 확인할 항목

기존 서비스와 분리한 시험 장비에 Python 3.12와 venv·ensurepip, Node.js 24.15.0 이상인 24.x 또는 26.x 정식 버전, npm, Git, Nginx, OpenSSL, 로컬 Docker를 준비합니다. 최초 이미지 등록에는 containerd 이미지 저장소가 필요합니다. 루프백 TCP 18080~18082와 UDP 18082가 비어 있어야 합니다. 일반 사용자로 실행합니다.

```sh
sha256sum -c SHA256SUMS
checker=Autograde-Check-ubuntu-amd64.pyz
archive=Autograde-Portal-standard.zip
python3.12 -ISB "$checker" --archive "$archive" --verify-only
python3.12 -ISB "$checker" --archive "$archive" --check
```

검사에 통과하면 아래 모의 수업을 실행합니다. **채점 이미지가 없다는 진단만 나온 경우**에 한해 시험 장비에 최초 등록할 권한을 확인하고 첫 명령 끝에 `--install-grader`를 붙입니다. 등록된 이미지는 시험 종료 후에도 남습니다. 다른 오류가 있으면 해결한 뒤 점검을 다시 실행하세요.

```sh
python3.12 -ISB "$checker" --archive "$archive" --run --output result
python3.12 -ISB "$checker" --archive "$archive" --verify-report result
```

- `result/RESULT.html`에서 결과 공개 80건, 복원 원본 일치 80건, 추가 제출 후 백업 81건과 최신 60점·이전 최고 100점을 확인합니다. 같은 폴더에 `summary.json`과 `verified.json`을 함께 보관합니다.
- 접수·채점 시작·결과 공개에 걸린 시간을 구분해 기관 목표와 비교합니다. 실패 시 오류를 해결하고 다른 새 출력 경로로 재시도합니다.
- 새 설치를 진행할 때 `python3.12 -ISB "$archive" --prepare portal-standard`를 실행하고 `portal-standard/Autograde-Institution-Python/START-HERE.md`를 따릅니다. 준비 명령은 서버를 기동하지 않습니다.
- 실제 교내망 접속, 좌석 교대, 사용하려는 인증 방식, 장애 대응, 별도 장비의 복원까지 담당자와 함께 확인한 후 도입 여부를 결정합니다.

## 공급사에서 한 조합만 준비하기

macOS 또는 Ubuntu에서 프로젝트 루트 기준으로 실행합니다. `media`에는 같은 판의 `Autograde-Portal-Python-08ca712571a0`과 `Autograde-Ubuntu-Check-08ca712571a0`이 있어야 합니다. 원본에 포함된 비공개 자료와 다른 제품을 통째로 전달하지 않습니다.

```sh
umask 077
media="$(cd ../output && pwd -P)"
catalog="$media/Autograde-Ubuntu-Verify-08ca712571a0"
tool=scripts/build_ubuntu_handoff.py
python3.12 -ISB "$tool" catalog --media "$media" --catalog "$catalog" --check
```

목록이 처음 필요한 경우에만 마지막 명령에서 `--check`를 빼고 새 경로로 만듭니다. 기존 자료가 일치하지 않으면 교체를 중지합니다. 목록은 네 조합의 해시를 계산하며 네 ZIP을 디스크에 생성하지 않습니다.

승인 담당자는 검토한 `delivery.json`만 별도 서명 환경으로 옮깁니다. 이 목록의 평가판 네 조합을 모두 승인할 때만 기관에 공지한 Ed25519 키와 `autograde-evaluation-v1@simultech-kr` 서명 용도를 사용합니다. 개인키는 배포 도구에 전달하지 않습니다. 서명과 공개키는 목록 폴더 밖에 둡니다. 아래 예시에서 `TRUSTED_PIN`에는 별도 검증한 지문을 지정합니다.

```sh
python3.12 -ISB "$tool" issue --media "$media" --catalog "$catalog" \
  --edition standard --arch amd64 --directory /private/outgoing/new-delivery \
  --signature /private/approved/delivery.json.sig \
  --public-key /private/approved/publisher.pub --fingerprint "$TRUSTED_PIN"
```

상위 폴더는 미리 준비합니다. 서명과 완성된 ZIP을 다시 확인한 뒤 세 파일이 들어 있는 새 폴더를 확정합니다. 폴더가 이미 있거나 공간이 부족한 경우 기존 자료를 보존합니다. 기관이 인수한 뒤에는 기관의 보존 정책에 따라 전달 사본을 관리합니다. 원본과 검증 목록이 있으면 동일한 파일을 다시 만들 수 있습니다.

내부 포장 시험은 `pack`으로 별도 폴더에 한 조합만 만듭니다. 서명 없는 시험 결과는 외부 인도에 사용할 수 없습니다. 이 절차는 평가판 전용입니다. 정식 출시 승인은 별도로 관리합니다.
