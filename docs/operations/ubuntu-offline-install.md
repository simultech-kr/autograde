# Ubuntu 24.04에 첫 Python 수업 서버 설치하기

**기관 내부 평가용 · 08ca712571a0 · 새 서버 전용**

설치 담당자는 먼저 아래에서 CPU와 로그인 방식을 정합니다. 전달받은 ZIP 안의 `START.html`에는 선택한 장비에 맞는 명령만 나옵니다. 수업 데이터가 있는 서버는 [기존 판별 갱신 절차](../README.md)를 확인하세요.

[노트북 화면](../testing/assets/seat121/standard-1366.png) · [휴대폰 화면](../testing/assets/seat121/google-390.png) · [시험 범위와 기록](../testing/ubuntu-offline-install.md) · [공급사 준비](#공급사에서-만들-파일)

## 1. 설치 요청하기

| 장비에서 확인할 내용 | 전달할 값 |
| --- | --- |
| `dpkg --print-architecture` 실행 결과 | Intel·AMD 64비트는 `amd64`, ARM 64비트는 `arm64` |
| 학번과 비밀번호로 로그인 | `standard` |
| Google 계정도 사용할 예정 | `google`. 실제 로그인에는 별도 인증 파일과 Google 통신이 필요합니다. |

**오프라인 설치 범위**는 서버의 Python·Next.js 의존성과 해당 CPU용 채점 이미지입니다. 먼저 Ubuntu 24.04에 Python 3.12와 venv·ensurepip, Node.js 24.15.0 이상인 24.x 또는 26.x 정식 버전, npm, Git, Nginx, OpenSSL, 로컬 Docker를 준비하세요. 첫 이미지 등록에는 containerd 이미지 저장소가 필요합니다. 시험용 TCP 18080~18082와 UDP 18082를 비워 두고, 기본 로컬 Docker를 이용할 수 있는 일반 사용자로 진행합니다.

## 2. 전달 파일 확인하기

받을 파일은 `Autograde-Ubuntu-Offline-08ca712571a0-설치판-CPU.zip` 한 개와 `delivery.json.sig`, `publisher.pub`입니다. 교사용 자료가 들어 있으므로 학생에게 전달하지 마세요.

기관이 신뢰하는 별도 경로에서 **이 판의 확인 도구**와 승인된 배포자 공개키 지문을 받습니다. `Autograde-Ubuntu-Install-08ca712571a0/VERIFY.html`을 열고 서명·공개키·지문·ZIP을 대조하세요. 기존 `Autograde-Ubuntu-Verify-…` 목록은 구성 파일이 다릅니다. 서명이 없거나 파일명·지문이 다르면 공급사에 다시 요청하세요.

다음 터미널 예시는 표준판과 Intel·AMD 장비 기준입니다. `TRUSTED_PIN`은 기관이 별도로 확인한 지문입니다.

```sh
verify_dir=/trusted/Autograde-Ubuntu-Install-08ca712571a0
cd /private/incoming/ubuntu
python3.12 -ISB "$verify_dir/Verify.pyz" \
  --audience institution --public-key publisher.pub \
  --signature delivery.json.sig --fingerprint "$TRUSTED_PIN" \
  --artifact Autograde-Ubuntu-Offline-08ca712571a0-standard-amd64.zip
```

통과한 바깥 ZIP만 비공개 새 폴더에 풉니다. 그 폴더에서 `START.html`을 열고 같은 폴더의 터미널에서 아래 순서로 진행하세요. 안쪽 ZIP과 두 PYZ 파일은 그대로 둡니다.

## 3. 모의 수업 확인하기

```sh
umask 077
sha256sum -c SHA256SUMS
archive=Autograde-Portal-standard.zip
checker=Autograde-Check-ubuntu-amd64.pyz
python3.12 -ISB "$checker" --archive "$archive" --verify-only
python3.12 -ISB "$checker" --archive "$archive" --check
```

모든 항목이 통과하면 아래 두 명령을 실행합니다. **채점 이미지 등록만 필요한 경우** 담당자 승인 후 첫 명령 끝에 `--install-grader`를 추가하세요. 등록한 이미지는 Docker에 계속 남습니다. 서버가 바뀌었다면 새 서버에서 다시 점검합니다. 이미지 등록만 따로 진행할 때는 `python3.12 -ISB Autograde-Install.pyz register-grader --archive "$archive" --checker "$checker"`를 실행하고 `--check`를 반복하세요.

```sh
python3.12 -ISB "$checker" --archive "$archive" --run --output result
python3.12 -ISB "$checker" --archive "$archive" --verify-report result
```

결과를 확인한 뒤 새 서버 설치가 승인되면 다음 단계로 진행합니다. 점검 결과에 실패가 있으면 `result`를 보존하고 원인을 해결한 뒤 새 결과 폴더를 지정하세요.

## 4. 기관 설정 저장하기

```sh
python3.12 -ISB Autograde-Install.pyz prepare \
  --archive "$archive" --checker "$checker" --directory classroom-setup
```

`classroom-setup/classroom.local`을 편집하고 JSON 형식으로 저장합니다.

| 설정 | 입력할 내용 |
| --- | --- |
| `installation_id`, `install_dir` | 기관 내 식별자와 새 절대 경로. 준비 폴더의 상위나 하위에 두지 마세요. |
| `web_url`, `api_url` | 각각 학생·교수자 웹, IDE에서 사용하는 실제 HTTPS 주소 |
| `tls_certificate`, `tls_key` | 인증서와 개인키의 경로. 키 내용은 입력하지 마세요. |
| `allowed_cidrs` | 실습실과 점검 장비가 사용할 네트워크 대역 |
| `runner_image`, `google_client_enabled` | 선택한 CPU와 설치판에 맞춰 채워지므로 유지하세요. |

## 5. 설치와 첫 관리자 생성

같은 터미널에서 점검 결과의 주소와 설치 경로를 확인합니다. `preflight`가 통과해야 `install`을 실행합니다.

```sh
python3.12 -ISB Autograde-Install.pyz preflight \
  --archive "$archive" --checker "$checker" --directory classroom-setup
python3.12 -ISB Autograde-Install.pyz install \
  --archive "$archive" --checker "$checker" --directory classroom-setup
```

`installed=true`, `service_started=false`이면 첫 관리자 생성 단계입니다. 준비 폴더와 설치 폴더를 유지합니다. 비밀번호는 터미널의 입력 안내에 따라 두 번 입력합니다.

```sh
profile="$PWD/classroom-setup/classroom.local"
root=$(python3.12 -ISB -c 'import json,sys; print(json.load(open(sys.argv[1]))["install_dir"])' "$profile")
cd classroom-setup/Autograde-Institution-Python/source
python3.12 -ESB scripts/deploy/deploy.py init-admin --profile "$profile" --username owner --name "기관 관리자"
```

`../START-HERE.md`의 **3단계 → 서버 시작**부터 따릅니다. `python3` 명령이 없으면 `bash scripts/deploy/ubuntu.sh` 부분을 `python3.12 -ESB scripts/deploy/deploy.py`로 바꿔 같은 인수를 입력하세요. Google 연동판은 안내서의 인증 파일 등록과 `check-google` 절차 후 승인한 시험 계정으로 로그인하세요.

설치 도구는 학교 DNS·방화벽·기존 Nginx를 바꾸거나 서비스를 자동 실행하지 않습니다. 자동 시작은 별도 [Ubuntu 운영 도구와 등록 절차](ubuntu-boot.md)를 사용하세요. 개통 전 실습실 PC에서 교수자 로그인, 학생 과제 수령·제출·재제출, 좌석 교대 후 삭제를 확인하고 별도 장비에서 백업 복원을 검증하세요.

## 설치가 중단되면

| 증상 | 다음 행동 |
| --- | --- |
| 준비 폴더가 이미 있음 | 설정만 바꾸려면 기존 `classroom.local`을 편집합니다. 설치판이나 CPU를 바꾸면 새 폴더에 준비합니다. |
| 설치 자료 변경 또는 지문 불일치 | 작업을 중단하고 서명 확인부터 다시 합니다. 변경된 폴더에서 관리자 명령을 실행하지 마세요. |
| 이미지·노드 버전·권한 오류 | 동일한 일반 사용자와 기본 로컬 Docker, Node.js·npm 경로를 확인한 뒤 장비 점검을 반복합니다. |
| 설치 도중 용량 부족 | 준비 폴더·원본·설치 기록을 보존합니다. 여유 공간을 확보하고 동일한 설치판과 설정으로 `preflight` 후 다시 진행합니다. |
| 주소·설정·설치본이 기존 기록과 다름 | 기존 설치에 덮어쓰지 않습니다. 등록된 서버의 갱신 절차 또는 별도 시험 경로를 사용합니다. |

## 공급사에서 만들 파일

프로젝트 루트에서 진행합니다. 같은 판의 `Autograde-Portal-Python-08ca712571a0`과 `Autograde-Ubuntu-Check-08ca712571a0` 원본이 필요합니다. 목록을 처음 생성할 때만 새 경로에 `--check`를 빼고 실행합니다.

```sh
umask 077
media="$(cd ../output && pwd -P)"
catalog="$media/Autograde-Ubuntu-Install-08ca712571a0"
tool=scripts/build_ubuntu_handoff.py
python3.12 -ISB "$tool" catalog --offline-install --media "$media" --catalog "$catalog" --check
```

`delivery.json`을 승인된 배포자 키로 서명한 뒤 해당 기관용 한 조합만 발급합니다. 서명 키와 원본 저장소는 전달하지 않습니다. 확인 도구와 신뢰할 공개키 지문은 기관이 독립적으로 확인할 경로로 제공합니다.

```sh
python3.12 -ISB "$tool" issue --offline-install --media "$media" --catalog "$catalog" \
  --edition standard --arch amd64 --directory /private/outgoing/new-delivery \
  --signature /private/approved/delivery.json.sig \
  --public-key /private/approved/publisher.pub --fingerprint "$TRUSTED_PIN"
```

현재 보관 목록은 내부 평가용입니다. 시험용 임시 키로 외부 납품을 승인할 수 없습니다. [시험 결과와 출시 전 남은 확인](../testing/ubuntu-offline-install.md)을 검토하세요.
