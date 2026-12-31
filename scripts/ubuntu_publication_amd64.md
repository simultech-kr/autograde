# R10.49.38 Ubuntu 24.04 x86-64 실습실 점검

**x86-64 전용 ZIP을 별도로 받은 전산 담당자용입니다.** 통합판을 받았다면 맨 위의 `START.html`과 `check-lab.py`를 사용하세요. 이 자료에는 비공개 정답과 채점기가 들어 있으므로 학생에게 전달하지 마세요.

## 1. 준비할 장비와 두 파일

- `uname -m`의 출력이 `x86_64`인 Ubuntu 24.04 시험 장비를 사용합니다. 일반 계정에서 Python 3.12와 `python3.12-venv`, Node.js 24.15 이상 24.x 또는 26.x 정식판, npm, Git, OpenSSL, Nginx, unzip을 준비합니다.
- 같은 CPU의 로컬 Docker 엔진과 containerd 이미지 저장소가 필요합니다. 컨테이너 밖에서 실행하세요. 18080·18081·18082 포트가 비어 있고 시스템 시각이 올바른지 확인합니다. 학교 방화벽이나 기존 서버는 변경하지 않습니다.
- 시험 ZIP 한 개와 선택한 판의 의존성 ZIP 한 개를 빈 폴더에 모으세요. `offline/standard`와 `offline/google` 아래의 `ubuntu-amd64.zip`은 이름은 같아도 내용이 다릅니다. 의존성 ZIP은 압축을 풀지 않습니다.

| 판 | 파일 | SHA-256 |
|---|---|---|
| 표준판 | `server/standard.tar.gz` | `7a59266df7b382fcc8ab3f2aaa212283d19287d41134e0ea68e1e4f7061f2980` |
| 표준판 | `offline/standard/ubuntu-amd64.zip` | `94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d` |
| Google 연동판 | `server/google.tar.gz` | `738e9b4c1be1a10bdfa66395988d34dc5278823c114b8bd96dd87b9e7bc2ea36` |
| Google 연동판 | `offline/google/ubuntu-amd64.zip` | `039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5` |

## 2. 파일 확인

두 파일을 모은 폴더에서 터미널을 열고 기관이 별도 경로로 전달한 원본 SHA-256과 대조합니다. 일치하지 않으면 사용을 중지하세요.

```bash
umask 077
sha256sum Autograde-Ubuntu-Field-R10.49.38-amd64.zip ubuntu-amd64.zip
```

아래는 **표준판** 예시입니다. Google 연동판을 시험할 때는 첫 줄을 `edition=google`로 바꾸세요. 같은 터미널에서 실행합니다.

```bash
edition=standard
(
  set -eu
  mkdir field-38
  unzip -q Autograde-Ubuntu-Field-R10.49.38-amd64.zip -d field-38
  cd field-38
  sha256sum -c SHA256SUMS
  python3.12 -ISB prepare.pyz --edition "$edition" --bundle "$PWD/../ubuntu-amd64.zip" --verify-only
)
```

모든 파일이 일치하고 출력에 `verify-only`와 `R10.49.38`, 선택한 판, `ubuntu-amd64`가 표시되어야 합니다. 이 단계에서는 서버나 채점기를 실행하지 않습니다.

## 3. 모의 학생 20명으로 시험

파일 검사가 끝나면 같은 터미널에서 실행하세요. 처음 사용하는 장비에서는 `--install-grader`로 채점 이미지를 등록합니다. 등록한 이미지는 시험이 끝난 후에도 남습니다. 이미 등록했다면 이 옵션을 생략하세요.

```bash
(
  set -eu
  cd field-38
  python3.12 -ISB prepare.pyz --edition "$edition" --bundle "$PWD/../ubuntu-amd64.zip" \
    --workers 4 --install-grader --rehearse "$HOME/autograde-test-38-$edition"
)
```

**장비 점검 통과** 뒤에 **모의 수업 통과**와 결과 경로까지 확인합니다. 재시험할 때는 이전 결과를 보존하고 `--rehearse` 뒤에 새 폴더 이름을 지정하세요. 작업자 8개와 비교할 때는 `--workers 8`을 사용합니다. 실패하면 마지막 단계, 시스템 시계, 디스크 여유와 로컬 Docker 상태를 확인하세요. `report.json`이 생겼다면 `failed_stage`와 `guidance`도 확인합니다.

## 4. 자동 검사와 수업 전 확인

결과 폴더의 **RESULT.html**을 교수자와 엽니다. 화면이 없으면 [START.html](START.html)에서 같은 서버 판과 작업자 수를 고르고 이번 `report.json`을 선택하세요.

- **자동 검사**에서는 한 장비에서 모의 학생 20명이 실습을 내려받고 첫 제출과 재제출을 진행합니다. 웹 제출과 점수 조회 각 40건, 같은 요청을 다시 보내도 중복 접수가 없는지, 이전 점수 비교와 피드백 확인, 코드 다시 열기, 내보내기, 백업을 확인합니다. 두 회차의 19번째 조회 시간과 최장 시간을 비교하세요.
- **성적 공개와 보존**은 교수자와 별도 시험 분반에서 확인합니다. 성적표 미리보기 후 학생의 재제출로 점수가 바뀌면 이전 초안 공개가 차단되고 기존 공개본이 유지되어야 합니다. 최신 정산을 다시 반영해 공개한 뒤 새 백업을 만듭니다. 복원한 수업에서 제출 코드와 두 점수, 시험의 0점과 미입력, 교수자 메모의 열람 범위를 대조하세요.
- **실습실 인수**에는 교내망 접속, 두 좌석에서 IDE 제출 후 로그아웃과 좌석 교대, 필요한 경우 실제 Google 로그인과 Classroom 연동 확인이 남습니다. 이 도구는 기존 기관 설치본을 대조하지 않으며 모의 수업 통과만으로 상용 배포를 승인하지 않습니다.
