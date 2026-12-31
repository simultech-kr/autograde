# Autograde 새 시험 서버 설치 · R10.49.51

기관의 **별도 시험 장비**에 Python 모의 수업을 설치하는 담당자용입니다. 이 도구는 새 설치 전용입니다. 기존 서버나 학생 자료가 있는 폴더에 적용하지 마세요. 설치 도구와 서버 ZIP은 서명과 재배포 검토가 끝나기 전의 내부 시험본입니다. 서버 ZIP에 정답과 비공개 테스트가 들어 있습니다. 학생에게는 포털 주소와 IDE용 API 주소만 알려 주세요.

## 1. 파일과 시험 장비 준비

- Ubuntu 24.04 x86-64·ARM64 또는 Apple Silicon Mac에서 전용 일반 계정을 사용하세요. Python 3.12와 venv, Node.js 24.15 이상 24.x 또는 26.x 정식판, npm, Git, Nginx가 필요합니다. Ubuntu에서는 python3.12-venv와 ARM64의 libatomic1도 확인하세요.
- Linux 컨테이너용 로컬 Docker와 담당자가 승인한 채점 이미지가 필요합니다. 이미지 저장소와 실제 SHA-256 다이제스트는 채점기 담당자에게 받으세요. 설치기가 이미지를 내려받거나 학교 네트워크 설정을 바꾸지 않습니다.
- 별도로 받은 지문과 설치 도구 ZIP의 SHA-256을 대조한 뒤 압축을 풉니다. 내부 **지문 목록**(`SHA256SUMS`)은 복사 오류를 확인할 때 사용하세요. 같은 경로로 전달된 목록만으로 발행자를 확인할 수 없습니다.
- **설치 설정 화면**(`START.html`)을 브라우저에서 열고 **설치 대상 → 접속 설정 → 채점 환경 → 저장·설치**를 진행하세요. JavaScript가 필요합니다. 입력 내용은 전송하지 않습니다. 다운로드 폴더에 같은 이름이 여러 개라면 최신 파일을 확인하세요.
- 시험 장비의 비공개 작업 폴더에 `Autograde-Setup.pyz`, `classroom.json`, 화면에 표시된 **원본 서버 ZIP 한 개**를 놓습니다. 예를 들어 Mac 표준판은 `Autograde-Compact-standard-macos-arm64.zip`입니다. 서버 ZIP은 풀거나 이름을 변경하지 마세요.

## 2. 설치 전에 확인

설치할 장비에서 작업 폴더로 이동해 실행하세요. 아래 명령은 모두 같은 터미널에서 사용합니다.

```sh
python3.12 -ISB Autograde-Setup.pyz check
```

**조치**가 있으면 먼저 해결하고 다시 점검하세요. **별도 확인**은 담당자의 점검이 남아 있다는 뜻입니다. 이 단계에서는 설치 대상 폴더를 만들지 않습니다.

| 표시된 항목 | 다음 조치 |
| --- | --- |
| 설치 설정·설치 파일 | 실제 서버의 OS와 CPU, 두 HTTPS 주소, 채점 이미지와 원본 ZIP의 판을 확인합니다. 다른 위치에 파일이 있다면 각 명령에 `--kits /절대/폴더` 또는 `--profile /절대/설정.json`을 붙입니다. |
| 설치 경로·내부 포트 | 링크를 거치지 않는 짧은 새 경로를 사용합니다. 18080·18081·18082를 다른 서버가 사용하면 별도 장비를 준비합니다. 기존 서비스를 종료하지 마세요. |
| HTTPS 파일·프록시 포트 | 두 주소를 포함하는 서버 인증서와 소유자만 읽는 별도 개인키 파일을 확인합니다. 화면에는 절대 경로만 입력합니다. 인증서 유효기간과 학생 기기의 신뢰 설정을 확인하세요. |
| 설치 도구·채점 엔진 | 설치 계정의 PATH와 로컬 Docker 소켓 접근 권한, 이미지 이름과 CPU를 확인합니다. 관리자 권한으로 설치를 재시도하지 마세요. |

기존 프록시를 사용하기로 정한 경우에만 `check`와 `install` 두 명령 모두에 `--existing-proxy`를 추가하세요. 이때 외부 포트와 인증서 대조는 생략되며 프록시 담당자가 직접 확인해야 합니다. 내부 포트와 나머지 검사는 유지됩니다.

## 3. 설치와 대조

```sh
python3.12 -ISB Autograde-Setup.pyz install
python3.12 -ISB Autograde-Setup.pyz inspect
```

`install`은 앞선 검사를 반복하고 새 폴더에 설치한 뒤 대조합니다. 서버는 아직 꺼져 있습니다. `inspect`는 나중에도 별도로 실행할 수 있습니다. 같은 설정 파일과 원본 서버 ZIP을 보관하세요. 설치 상태, 설정, 프로그램 및 패키지 파일, 설치 기록에 남긴 웹 빌드 지문을 대조합니다. 수업 데이터나 외부 접속 상태는 검사하지 않습니다.

설치가 중단되거나 대조가 실패하면 서버를 시작하지 마세요. 설치 폴더와 `installation.json`을 그대로 보존하고 실패 항목과 도구 버전을 담당자에게 알려 주세요. 이미 만들어진 폴더에 다시 설치할 수 없습니다. 지원 요청에 개인키, 계정 정보, 학생 데이터나 설치 기록 원본은 첨부하지 마세요.

## 4. 관리자 만들기와 서비스 시작

아래 예시는 기본 `classroom.json`을 사용합니다. 다른 설정 경로를 사용했다면 첫 줄의 파일명을 바꾸세요. `root`가 방금 대조한 설치 폴더인지 확인한 뒤에만 진행하세요.

```sh
root=$(python3.12 -ISB -c 'import json; print(json.load(open("classroom.json", encoding="utf-8"))["install_dir"])')
printf '%s\n' "$root"
deploy="$root/source/scripts/deploy/deploy.py"
profile="$root/deployment.json"
```

첫 설치에서만 개인 관리자 계정을 생성합니다. 아래 예시의 계정명과 표시 이름을 바꾸세요. 비밀번호는 안내가 나올 때 직접 입력합니다.

```sh
python3.12 -ESB "$deploy" init-admin --profile "$profile" --username owner --name "시험 관리자"
```

**Google 연동판만** 설치 폴더의 `source/docs/operations/google-classroom.md`에 따라 웹 클라이언트와 리디렉션 주소를 설정하세요. 개인 설정 파일을 `$root/google-oauth.local.json`에 소유자 전용 권한으로 두고 `python3.12 -ESB "$deploy" check-google --profile "$profile"`을 실행합니다. 이 명령은 로컬 설정을 확인합니다. 외부 계정으로 로그인하는 시험은 기관 플러그인 설정 후 별도로 진행하세요.

```sh
python3.12 -ESB "$deploy" start --profile "$profile"
python3.12 -ESB "$deploy" status --profile "$profile"
```

`running`이 참인지 확인합니다. `$root/config/nginx.conf`, `nginx-next.locations.conf`, `DNS-records.txt`를 담당자가 검토합니다. **기존 프록시에서는 다음 명령을 건너뛰세요.** 새 장비에서 독립 프록시의 포트와 인증서 접근이 승인된 경우에만 실행합니다.

```sh
python3.12 -ESB "$deploy" proxy-start --profile "$profile"
```

기존 프록시에서는 담당자가 웹과 API 경로, 업로드 한도, 접근 대역을 반영합니다. HTTPS 연결 후 설치 계정에서 아래 명령으로 실행 중인 서비스에 접속합니다.

```sh
python3.12 -ESB "$deploy" check --profile "$profile"
```

## 5. 모의 수업과 종료

1. `internal`과 `https`의 각 8개 항목을 확인합니다. 실습실 PC에서도 포털 주소 뒤에 `/instructor/login`과 `/app/student`를 붙여 각각 열고 IDE에는 API 주소를 입력하세요.
2. 교수자 첫 로그인에서 MFA를 등록합니다. **서버·실습실 운영 → 수업 시작 준비 점검**에서 Python 예제 채점을 포함해 정답 100점과 오답 0점을 확인합니다.
3. 시험 분반과 모의 학생을 등록하고 Python 과제 한 개를 검증·공개합니다. 학생 계정으로 제출과 재제출을 거친 뒤 **내 점수**와 교수자 **제출·채점 현황**에서 최신 점수와 이전 최고점을 비교하세요.
4. 모의 수업을 마치면 아래 명령으로 포털과 Next.js를 중지합니다. 독립 Nginx는 별도로 관리합니다. 수업 보관은 학생 정보를 파기하므로 종료 목적으로 사용하지 마세요.

```sh
python3.12 -ESB "$deploy" stop --profile "$profile"
python3.12 -ESB "$deploy" status --profile "$profile"
```

데이터 쓰기가 모두 멈췄는지 확인한 뒤 설치 폴더 밖에 만든 전용 비공개 폴더를 지정합니다. 아래 경로는 실제 경로로 바꾸세요. 백업과 지문은 분리 보관합니다.

```sh
python3.12 -ESB "$deploy" backup --profile "$profile" --destination /private/backup/folder
```

백업 복원 연습, 실제 실습실의 외부 연결과 계정 권한 점검을 마친 후 운영 여부를 결정하세요. 이 시험본은 운영 승인이나 기관의 인수 절차를 대신하지 않습니다.
