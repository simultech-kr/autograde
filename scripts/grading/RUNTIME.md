# Python 3.12 수업 채점 이미지 · 기관 평가용

서버 설치 담당자가 사용하는 파일입니다. 각 실습실의 학생 PC에서는 실행할 필요가 없습니다. 서버의 Docker 엔진이 Linux x86-64이면 `amd64`, Linux ARM64이면 `arm64` 파일을 사용합니다. Apple Silicon Mac에서 사용하는 Docker Desktop의 Linux 엔진은 일반적으로 ARM64입니다. Python 표준 입출력 수업만 지원합니다. C/C++ 컴파일러와 추가 수업용 라이브러리는 포함하지 않습니다.

## 처음 준비할 때

Ubuntu 또는 macOS에 Python 3.12와 로컬 Docker가 필요합니다. 관리자에게서 별도 경로로 전달받은 파일 전체의 SHA-256과 대조하세요. 내부 확인만으로는 배포자를 확인할 수 없습니다. 이 파일을 실행하면 서버에 사용하는 프로그램 코드가 동작합니다. 출처와 해시를 확인한 승인본만 사용하세요.

1. `docker info --format '{{.OSType}} {{.Architecture}}'`로 설치 대상 엔진을 확인하고 다른 관리자가 같은 태그로 설치하거나 백업하지 않는 시간에 진행하세요.
2. 두 번째 줄에서 대상 파일을 선택합니다. Bash에서 값을 바꿔 실행하세요. 전체 검사값이 다르면 중단합니다.

```bash
(
  set -euo pipefail
  file=Autograde-Python-Grader-linux-amd64.pyz
  read -r -p '별도로 받은 SHA-256 > ' expected
  [[ $expected =~ ^[0-9a-f]{64}$ ]] || exit 1
  if command -v sha256sum >/dev/null; then
    printf '%s  %s\n' "$expected" "$file" | sha256sum -c -
  else
    printf '%s  %s\n' "$expected" "$file" | shasum -a 256 -c -
  fi
  python3.12 -ISB "$file" --verify-only
  python3.12 -ISB "$file" --install
)
```

3. 성공하면 마지막에 표시한 `docker.io/library/…@sha256:…` 한 줄을 설치 설정의 `runner_image`에 넣으세요. Docker 이미지 ID나 태그명으로 바꾸지 마세요. 설치 설정은 자동으로 변경되지 않습니다.
4. 운영 서버 설치 후 **서버·실습실 운영 → 수업 시작 준비 점검 → Python 3.12 예제 채점 포함**을 선택합니다. 정답 100점과 오답 0점이 모두 나오는지 확인한 뒤 합성 계정으로 과제를 수령하고 재제출합니다.

## 재점검과 문제 해결

- 인수 없이 실행하거나 `--verify-only`를 사용하면 내부 파일만 검사합니다. `--check`는 설치된 이미지와 격리 실행을 점검합니다. 설치와 재점검 모두 네트워크를 끈 일회용 컨테이너에서 고정된 입력 41로 결과 1000을 확인합니다. 학생 코드와 개인 자료를 읽지 않습니다. JSON 출력은 `--json`을 추가합니다.
- `missing`이면 담당자가 파일 전체를 검증한 후 `--install`로 등록합니다. 같은 태그가 있으면 검사값과 플랫폼을 대조하고 일치할 때만 사용합니다. 다른 이미지나 손상된 파일은 덮어쓰지 않습니다.
- `remote`이면 현재 Docker 연결 대상이 로컬 Unix 소켓인지 점검하세요. `platform`이면 서버 CPU에 맞는 파일을 다시 받으세요. 신규 등록에는 Docker의 containerd 이미지 저장소가 필요합니다. `store` 오류가 나면 관리자가 별도 시험 장비를 준비하세요. 기존 학교 서버의 Docker 설정은 자동으로 변경하지 않습니다.
- 등록 후 `identity`, `load` 또는 `probe`가 나면 수업을 시작하지 말고 이미지 저장소·다이제스트와 컨테이너 실행 권한을 점검하세요. 기존 서버의 이미지를 정리하거나 삭제하지 않습니다. 점검 후 `--check`를 다시 실행하세요.

## 배포 검토

이 파일은 ZIP으로도 열 수 있습니다. `inventory.json`은 이미지의 원본 참조, CPU, 패키지와 고지문 목록을 담고 있습니다. `notices/`에는 포함된 Debian 패키지의 저작권 문서와 공통 라이선스, CPython 및 pip 고지문이 있습니다. pip 내장 구성요소는 버전 선언을 수집했습니다. 모든 구성요소의 재배포 권리와 고지·소스 제공 의무, 기관 승인은 별도로 검토하세요. 웹 설치에 필요한 Python·npm 패키지, Docker 엔진, 서버와 IDE는 별도입니다.
