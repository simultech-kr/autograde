# Apple Silicon Mac에 교수자 실시간 시연 환경 준비하기

R10.49.14 표준판으로 모의 분반 하나를 실행합니다. 이 설치는 개발자가 준비한 시연용 Mac 한 대에 한정됩니다. 다른 Mac에는 새로 설치하세요. 개인용 계정에서 진행하고 공유·동기화 폴더와 상용 서버 설치 경로는 피합니다.

## 전제 조건

- Apple Silicon Mac의 Chrome, Python 3.12 가상환경, Git, Nginx, Node.js 24.15 이상 24.x 또는 26.x 정식판과 npm이 필요합니다. Nginx를 별도 서비스로 설치하거나 시스템 설정을 바꾸지 않습니다.
- 가상환경에는 프로젝트의 표준판 서버 의존성과 Playwright Python이 필요합니다. 실행 시험에서는 Playwright 1.66.0과 설치된 Chrome을 썼습니다. 이 경로를 설치 후에도 유지하세요.
- Docker Desktop 로컬 Linux 엔진에 표준판 기관 ZIP의 `arm64/GRADER.md`에서 지정한 Python 3.12 채점기가 있어야 합니다. 시연 시작 시 새 이미지나 패키지를 받지 않습니다.
- R10.49.14 전달 폴더에 `Autograde-Python-R10.49.14-Instructor-Only.zip`과 `operations/Autograde-Python-Institution-R10.49.14.zip` 원본이 필요합니다. 두 파일을 별도 경로로 받은 검증값과 대조합니다. 설치기는 같은 버전명으로 원본과 다른 ZIP을 받으면 중단합니다.

## 설치

저장소 최상위에서 가상환경을 활성화하고 필요한 명령이 PATH에 있는지 확인합니다. `delivery`와 `target`은 실제 폴더에 맞추세요. 기존 설치가 없는 경로를 선택합니다.

```bash
delivery="$HOME/Autograde-Python-Classroom-R10.49.14"
target="$HOME/Autograde-Python-Live-R10.49.14-Mac"
python3.12 -IB scripts/prepare_faculty_live.py --delivery "$delivery" --output "$target"
```

기본 설치에서는 npm이 패키지 잠금 파일을 사용합니다. 네트워크가 없는 경우 표준판의 [오프라인 의존성](python-offline-classroom.md)을 준비한 뒤 위 설치 명령 끝에 `--offline "/경로/standard/macos-arm64.zip"`을 붙입니다. 이는 웹 빌드용 선택 항목입니다. Python 환경과 Docker 이미지는 설치 전에 준비하세요.

설치기는 원본 표준판의 웹을 빌드한 뒤 별도 로컬 HTTPS 포트에서 Chrome으로 교수자와 학생 두 명의 화면을 확인합니다. 완료되면 [교수자용 시연 절차](python-live-faculty.md)를 전달합니다. 실행 파일은 준비한 Mac의 절대 경로를 사용합니다. 폴더 안에 교수자용 자료가 포함되므로 학생 PC에 배포하지 마세요.

## 재점검

```bash
"$target/수업 시작.command" --check
```

실제 창을 표시하지 않고 모의 계정 세 개와 로그인 화면을 확인한 뒤 임시 수업을 정리합니다. 수업 진행 중에는 같은 폴더에서 두 번째 실행이 차단됩니다. 출제·공식 제출·학생별 접근·성적 파일까지 재현하려면 저장소와 pytest가 있는 개발 환경에서 빈 증거 폴더 경로를 지정합니다.

```bash
python3.12 -IB tests/isolated/check_faculty_live.py "$target" "$HOME/Autograde-Live-Check-01"
```

이 명령은 시연 실행과 같은 Node.js, Nginx, Docker, Git을 PATH에서 찾습니다. 출제와 학생 역할을 자동화하며 비공개 과제와 모의 계정만 사용합니다. 실제 교수자의 사용성 평가는 [진행표](python-faculty-session.md)에 따로 기록하세요.

종료 때 해당 세션의 임시 자료가 삭제됩니다. 시스템이 강제 종료된 경우 담당자가 남아 있는 시연 프로세스와 임시 폴더의 소유자를 확인한 뒤 정리하세요. 설치본을 제거하려면 종료와 자료 보관을 확인한 뒤 이 도구가 만든 전용 설치 폴더만 제거합니다. 원본 전달 폴더, Python 가상환경, Nginx와 Docker 이미지에는 영향을 주지 않습니다.
