# Autograde Python 수업 · 기관 평가판 R8.4

**교수자에게는 `Python-Readiness.html`만 전달하세요.** 브라우저에서 인터넷 없이 시험 결과를 펼쳐 볼 수 있습니다. 전체 ZIP에는 정답과 비공개 테스트가 있어 설치 담당자만 보관합니다.

학교의 로컬 Docker에 동봉한 Python 3.12 채점 이미지를 등록하면 별도로 이미지를 만들거나 내려받을 필요가 없습니다. Python 표준 입출력 과제용이며 학생 IDE, Docker 엔진, 추가 라이브러리와 C/C++ 컴파일러는 포함하지 않습니다.

## 1. 배포본 확인

별도 경로로 받은 전체 ZIP의 SHA-256과 대조한 뒤 새 폴더에 압축을 푸세요. 그 폴더에서 Bash로 아래 명령을 실행합니다. 하나라도 다르면 중단하세요. ZIP 안의 검사값만으로 배포자를 확인할 수 없습니다.

```bash
if command -v sha256sum >/dev/null; then
  sha256sum -c SHA256SUMS
else
  shasum -a 256 -c SHA256SUMS
fi
```

## 2. 서버에서 채점기 준비

학생 PC에서 실행할 필요가 없습니다. 설치 담당자만 Docker 사용 권한을 갖도록 하고 다른 관리자가 같은 이미지를 변경하지 않는 시간에 진행하세요. 신규 등록에는 로컬 Linux Docker 엔진과 containerd 이미지 저장소가 필요합니다.

```bash
docker info --format '{{.OSType}} {{.Architecture}}'
```

출력이 `linux x86_64` 또는 `linux amd64`이면 아래 첫 줄을 그대로 사용합니다. `linux aarch64` 또는 `linux arm64`이면 첫 줄을 `grader=Autograde-Python-Grader-linux-arm64.pyz`로 바꾸세요. 다른 결과라면 중단하세요.

```bash
grader=Autograde-Python-Grader-linux-amd64.pyz
python3.12 -ISB "$grader" --verify-only
```

파일 검사가 통과한 뒤 **첫 설치**에는 아래 명령을 사용합니다. 이미 일치하는 이미지가 있으면 재사용합니다.

```bash
python3.12 -ISB "$grader" --install
```

**재점검**은 같은 터미널에서 다음 명령으로 실행합니다. 설치와 재점검 모두 네트워크를 끈 일회용 컨테이너에서 입력 41의 결과가 1000인지 확인합니다.

```bash
python3.12 -ISB "$grader" --check
```

성공하면 출력된 **`docker.io/library/…@sha256:…` 한 줄 전체**를 복사하세요. 모의 시험에서는 아래 이미지 입력란에, 실제 설치에서는 프로필 JSON의 `runner_image`에 문자열로 넣습니다. 태그, 이미지 ID, 파일 SHA-256은 사용할 수 없습니다. 도구가 프로필을 수정하지 않습니다.

`store` 또는 `remote` 오류는 로컬 엔진과 저장소를 확인하세요. `identity`, `load`, `probe` 오류가 나면 기존 태그를 변경하지 마세요. 등록한 이미지가 남아 있을 수 있으니 권한·저장 공간·이미지 출처를 점검하고 `--check`로 다시 확인하세요.

## 3. Mac과 Ubuntu에서 모의 수업 재현

**전용 시험 장비**에서 일반 사용자로 실행하세요. 실제 계정이나 수업 자료는 사용하지 않습니다. macOS 또는 Ubuntu 24.04에 Python 3.12와 venv, Git, Nginx, OpenSSL, Node.js 24.15 이상인 24.x 또는 26.x, npm이 필요합니다. pip·npm 저장소 또는 기관 미러에 접속할 수 있어야 합니다. 내부 포트 18080~18082는 비워 두세요.

신규 설치만 시험하려면 두 번째 질문에서 Enter를 누릅니다. 갱신과 복귀까지 시험하려면 별도로 보관한 R8.3 원본 `Autograde-Institution-Python.tar.gz`의 절대 경로를 입력하세요.

```bash
(
  set -e
  umask 077
  read -r -p '채점기가 출력한 이미지 전체 이름 > ' image
  read -r -p 'R8.3 원본 tar.gz 절대 경로 (신규 설치만 시험하면 Enter) > ' old
  set --
  if [ -n "$old" ]; then
    set -- --previous "$old" --previous-sha256 2601d326b0173924ace9ed03a8e742593ff5a13b87e1695d8173447d0ad56593
  fi
  python3.12 -IB Autograde-Check.pyz \
    --kit Autograde-Institution-Python.tar.gz \
    --sha256 f832ddf8ee6854db58a5c099c5d4b2c4d18000bd5a2ff27f77152bac07b3011f \
    --image "$image" --report my-class.json "$@"
)
```

종료 코드 0과 결과 파일의 `passed: true`를 모두 확인하세요. 실패 시 `failed_stage`와 `guidance`를 확인하고 재시험에는 새 파일명을 사용하세요. 강제 종료로 임시 서비스나 인증 정보가 남았다면 시험 환경을 폐기하세요.

**동봉한 시험 기록**은 Apple Silicon Mac과 Ubuntu 24.04.5 ARM64 가상 서버의 `mac-switch.json`, `ubuntu-switch.json`입니다. 두 환경에서 각각 아래 두 시험을 통과했습니다.

| 시험 | 확인한 내용 |
| --- | --- |
| R8.4 신규 설치 | 미리보기와 학생 수령본 일치, 60점에서 100점으로 재제출, 성적표와 제출물 대조, 공개를 취소한 성적이 복원되는 상황 차단, 권한 검토 누락·불일치 거부 |
| 같은 서버에서 R8.3 → R8.4 → R8.3 | 갱신 후 제출본 3건, 복귀 후 4건과 최신 60점·이전 최고 100점 유지, 오래된 백업과 불완전한 설치 거부 |

네 시험 모두 임시 인증서의 만료 예고를 확인했습니다. AMD64 서버의 전체 수업, 실제 교내망·실습실 좌석, 다른 서버로의 이관은 이 기록에 포함되지 않습니다.

## 4. 기관 설치와 운영 승인

설치 압축 파일을 새 폴더에 풀고 `Autograde-Institution-Python/START-HERE.md`를 따르세요.

- **신규 설치**는 1단계부터 진행합니다. 2단계의 `runner_image`를 설정하고, 6단계에서 관리자 화면의 **수업 시작 준비 점검 → Python 3.12 예제 채점 포함**으로 정답 100점·오답 0점을 확인하세요. 실제 좌석에서 모의 학생의 수령·제출·재제출과 교수자 정산까지 확인합니다.
- **갱신**은 9단계에서 `upgrade-plan`의 `reviewed_transition`이 `restore-review-r8.3-r8.4`인지 확인합니다. R8.2 이하는 직접 전환할 수 없습니다. 갱신과 복귀 직전마다 채점·쓰기를 마치고 서버를 중지해 새 백업을 만드세요. R8.3으로 복귀하면 새 복원 검사가 적용되지 않습니다.
- **복원**은 8단계에서 중지한 최신 데이터와 대조하세요. 파기 대장만 남았다면 교수자 권한·MFA, 수강 권한·비밀번호·동의, 성적 공개 취소·자료 회수 및 수신자, 좌석 토큰과 정리 정책을 기관 기록과 직접 대조합니다. 일치한 백업에만 해당 `snapshot_id`로 `--confirm-access-review`를 지정합니다. 비교할 기록이 없거나 불일치하면 중단하세요.

운영 승인과 재배포 권리 검토는 별도입니다. 채점 파일을 ZIP으로 열어 `inventory.json`과 `notices/`에서 구성요소와 고지문을 확인하고 라이선스별 고지 및 소스 제공 의무를 검토하세요.

## 5. 로그인 전에도 가능한 공개 경로 점검

통합 ZIP을 푼 폴더에서 기관이 승인한 두 HTTPS 주소를 입력하세요. 호스트와 필요한 포트까지만 입력하고 계정·경로·수령 코드는 넣지 마세요.

```bash
read -r -p '학생 포털 HTTPS 주소 > ' portal
read -r -p '채점 API HTTPS 주소 > ' api
python3.12 -IB Autograde-Public-Check.pyz --portal-url "$portal" --api-url "$api"
```

포털의 `/app/healthz`·`/readyz`, API의 `/readyz`·`/v1/healthz`를 확인합니다. 종료 코드 0은 정상, 1은 입력 오류, 2는 경고 또는 장애입니다. 인증서 만료가 14일 이내면 갱신을 준비하세요. 만료·신뢰 오류는 인증서와 신뢰 저장소를 점검하고 TLS 검증을 유지한 채 다시 시험하세요.
