# Ubuntu 24.04에서 첫 수업 전 점검하기 · R10.49.62

**전산 담당자용 내부 시험본입니다.** 빈 시험 장비에서 모의 학생의 제출·채점과 백업 복원, 20명 또는 40명의 동시 제출을 검사합니다. 이 점검으로 수업 서버가 상시 설치되지는 않습니다. 실제 수강 명단이나 학생 답안은 준비하지 마세요.

## 1. 장비와 파일 준비

전용 Ubuntu 장비의 일반 계정으로 실행합니다. 기존 수업 서버에서 실행하지 마세요. 시스템 설정, DNS, 학교 방화벽을 바꾸지 않습니다. 점검 중 로컬에 임시 서버와 채점 컨테이너가 만들어집니다.

- Ubuntu 24.04 x86-64 또는 ARM64. WSL 및 컨테이너 내부, 관리자·sudo 계정은 지원하지 않습니다.
- Python 3.12와 venv, Node.js 정식판 24.15 이상 24.x 또는 26.x, npm, Git, Nginx가 필요합니다. Ubuntu ARM64는 libatomic1도 확인합니다.
- 같은 CPU의 로컬 Linux Docker 엔진과 Unix 소켓 사용 권한이 필요합니다. 중지된 컨테이너까지 없는 전용 엔진을 사용합니다. 이미지 최초 등록에는 containerd 이미지 저장소가 필요합니다.
- `/tmp`에 여유 8 GiB 이상, 루프백 TCP 18080~18082, UDP 18082를 확보합니다. 모든 실행 경로는 실제 경로로 지정합니다. 다른 서비스가 사용 중이면 별도 시험 장비에서 진행합니다.

압축을 풀지 않은 통합 설치 ZIP과 점검 도구 두 파일을 비공개 폴더에 둡니다. 전체 점검 자료를 받았다면 `START.html`에서 CPU와 로그인 방식을 선택하고 **점검 도구 저장**을 누르세요. 통합 설치 ZIP은 별도로 받습니다. 도구는 ZIP 안의 채점기를 사용합니다. 설치 원본에는 소스와 정답, 비공개 채점 자료가 있으므로 학생에게 전달하지 마세요.

| `dpkg --print-architecture` | 점검 도구 | 표준판 통합 설치 ZIP |
| --- | --- | --- |
| `amd64` | `Autograde-Station-R10.49.62-ubuntu-amd64.pyz` | `Autograde-Classroom-R10.49.62-standard-ubuntu-amd64.zip` |
| `arm64` | `Autograde-Station-R10.49.62-ubuntu-arm64.pyz` | `Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip` |

Google 연동판에서는 이름의 `standard`가 `google`인 원본을 받으세요. 받은 파일 이름을 변경하지 마세요. CPU가 같으면 두 판의 점검 도구도 같습니다.

## 2. 파일 대조와 장비 사전 점검

같은 작업 폴더에서 터미널을 열어 아래 명령을 실행합니다. Google 연동판은 `edition=google`로 바꿉니다.

```sh
umask 077
cpu="$(dpkg --print-architecture)"
edition=standard
station="$PWD/Autograde-Station-R10.49.62-ubuntu-$cpu.pyz"
server="$PWD/Autograde-Classroom-R10.49.62-$edition-ubuntu-$cpu.zip"
sha256sum "$station" "$server"
```

**실행 전**, 기관 담당자에게 별도 신뢰 경로로 받은 두 지문과 비교하세요. 파일과 같은 위치의 지문은 복사 오류 확인용입니다. 미서명 내부 시험본입니다. 비교할 수 없거나 한 글자라도 다르면 실행하지 마세요.

```sh
python3.12 -ISB "$station" --server "$server" --verify-only
python3.12 -ISB "$station" --server "$server" --preflight
```

첫 명령은 도구와 통합 ZIP을 확인합니다. 같은 CPU, 판과 버전이 맞아야 합니다. 서버와 Docker를 시작하지 않습니다. 두 번째는 필수 도구·로컬 채점기·포트·저장 공간을 확인합니다. 도구나 서버 원본 폴더에는 시험 결과를 쓰지 않습니다.

- `ready`이면 3단계로 진행합니다.
- `needs_grader`라면 등록된 채점 이미지가 없습니다. 사전 점검은 이미지를 등록하지 않습니다. 승인된 장비에서만 3단계의 `--install-grader` 옵션을 사용하세요. 이 옵션으로 추가한 이미지는 시험 후에도 남습니다.
- 그 외 오류가 있으면 마지막 표의 조치부터 확인합니다.

## 3. 새 설치와 백업 복원

같은 터미널에서 진행합니다. `needs_grader`가 표시되고 이미지 등록 승인을 받았다면 두 번째 줄 끝에만 `--install-grader`를 붙입니다. 시험이 끝날 때까지 터미널을 열어 두세요.

```sh
restore="$PWD/rehearsal-$cpu-$edition-$(date +%Y%m%d-%H%M%S)"
python3.12 -ISB "$station" --server "$server" --rehearse "$restore"
python3.12 -ISB "$station" --verify-result "$restore"
```

성공하면 `RESULT.html`에서 다음을 확인합니다.

1. 관리자가 인증 앱을 설정하고 모의 분반을 만듭니다. 모의 학생이 60점과 100점을 받습니다.
2. 최종 백업과 대조 기록을 만든 뒤 원본을 분리합니다. 같은 장비에 다시 설치하고 복원합니다. 확인 입력은 시험 전용입니다. 실제 장비를 반납할 때에는 원본이 있는 동안 실제 담당자가 최신 상태를 확인하고 독립 대장을 보관해야 합니다.
3. 복원한 자료와 제출 이력, 개별 PDF, IDE 저장본, 이전 IDE 세션 차단을 확인합니다. 재제출 후 **최신 60점, 이전 최고 100점**이 보여야 합니다.

## 4. 동시 제출과 재제출

같은 장비에서 20명부터 확인합니다. 결과를 본 뒤 40명 검사가 필요하면 `students=40`으로 바꾸고 블록 전체를 다시 실행하세요. 서로 다른 시험을 한 장비에서 동시에 진행하지 마세요.

```sh
students=20
load="$PWD/class-$students-$cpu-$edition-$(date +%Y%m%d-%H%M%S)"
python3.12 -ISB "$station" --server "$server" --capacity "$load" --students "$students"
python3.12 -ISB "$station" --verify-result "$load"
```

모의 학생이 웹으로 두 번씩 제출합니다. 네 작업자가 채점합니다. 보고서에서 두 회차를 구분하고 **모든 학생의 최신 점수와 이전 최고점**을 확인하세요. 시험 전에 수업 시간표에 맞춰 허용할 대기 시간을 정하세요.

| 관찰한 문제 | 확인할 곳 |
| --- | --- |
| 제출 요청에서 접수까지 오래 걸림 | 서버·실습실 운영에서 요청 제한, 대기와 재시도 확인 |
| 접수 후 채점 시작이 느림 | 채점 대기 건수와 작업자 상태, CPU와 메모리 확인 |
| 채점 자체가 오래 걸림 | 실제 실습의 테스트별 시간과 제한 확인 |
| 점수 공개가 끝나도 포털 응답이 늦음 | 공개 후 첫 점수 응답과 포털 조회 주기 확인. 이미 접수된 답안을 다시 보내지 않음 |

P95는 관측값의 95%가 그 시간 안에 완료됐다는 뜻입니다. 최대 시간도 같이 확인하세요. 장비 안에서 모의 수업의 HTTPS 응답을 측정합니다. 실제 학내망 지연과 브라우저가 화면을 그리는 시간, Google 외부 계정 로그인, 실물 좌석 교대는 별도 시험이 필요합니다.

## 5. 보관과 오류 대응

각 결과 폴더의 `receipt.json`, `verified.json`, `RESULT.html`, `summary.json` 네 파일을 함께 보관합니다. 점검 도구로 `--verify-result`를 실행할 때는 서버 ZIP이나 Docker가 필요 없습니다. 정확히 같은 판·CPU의 원래 도구를 사용하세요. 이 대조는 보고서 내용의 일관성을 검사합니다. 담당자와 시험 일시, 장비의 신원은 기관에서 별도 관리합니다.

점검이 통과하고 기록이 대조되면 이 실행이 만든 임시 설치본과 모의 학생 자료가 정리됩니다. `summary.json`에서 `scratch_removed`가 참이어야 합니다. 원래 ZIP과 도구, 기존 Docker 자료 및 결과 폴더는 유지됩니다.

| 오류 코드 | 다음 조치 |
| --- | --- |
| `server`, `media` | CPU와 로그인 방식, 통합 ZIP 원본, 도구 지문을 대조합니다. .61 서버 ZIP과 .62 갱신 ZIP을 사용하지 마세요. |
| `python`, `tools`, `target` | 일반 계정인지, Python 실행 옵션과 Ubuntu 버전, 필수 프로그램 경로가 맞는지 확인합니다. |
| `station`, `engine`, `grader`, `store` | 운영 자료가 없는 장비, 올바른 로컬 Docker 엔진과 이미지 지문, containerd 저장소를 확인합니다. 운영 컨테이너나 이미지를 지우지 마세요. |
| `paths`, `space`, `ports`, `output` | 여유 공간과 포트, 쓰기 권한을 확인합니다. 기존 결과와 겹치지 않는 새 경로를 사용하세요. |
| `install`, `trial`, `restore`, `interrupted` | 실행 중인 시험 프로세스와 표시된 전용 임시 폴더를 확인합니다. 실패한 시험 자료는 원인을 확인할 때까지 보존합니다. |
| `receipt`, `cleanup` | 결과 파일 누락·변경, 임시 폴더 교체 여부를 확인합니다. 결과를 직접 고치거나 덮어쓰지 마세요. |

기술 지원에는 오류 코드와 판, CPU만 먼저 전달하세요. 임시 자료에는 모의 인증 정보가 포함될 수 있습니다. 자동화에서는 명령 끝에 `--json`을 붙입니다. 종료값은 성공 0, 검사 실패 1, 사용법 오류 2입니다.
