# R10.49.45 기관 평가판 · 설치 원본 대조

전산 담당자가 macOS 또는 Ubuntu 시험 장비에서 실행합니다. 다른 신뢰 경로로 받은 SHA-256으로
전체 ZIP을 확인한 뒤 빈 비공개 폴더에 풀고 `recovery` 폴더로 이동합니다. 표준판과 Google 연동판
두 파일을 모두 원래 위치에 두세요. 두 서버를 실행하거나 압축을 직접 풀 필요는 없습니다.

## 공통 소스 복원과 재검사

Python 3.12가 필요합니다. 다음 명령은 Bash에서 실행합니다. 생성한 사본에는 정답과 비공개
테스트가 포함됩니다. 학생이 접근하는 폴더나 웹 서버의 공개 경로에 두지 마세요.

```bash
set -eu
umask 077
SERVER="$(cd ../server && pwd -P)"
WORK="$(mktemp -d)"
COPY="$(cd "$WORK" && pwd -P)/source-copy"
python3.12 -ISB python_source_4945.py --server "$SERVER" --output "$COPY"
python3.12 -ISB python_source_4945.py --server "$SERVER" --check "$COPY"
printf '복원 위치 %s\n' "$COPY"
```

두 결과에 `ok=true`, `restored_files_checked=true`가 표시되고 공통 입력이 425개 모두 일치하면
성공입니다. 기존 대상 폴더를 덮어쓰지 않습니다. 검사에 실패하면 복원본 사용을 중지하고
설치 ZIP과 두 판의 파일, 기준 목록 및 검사 도구가 원본과 같은지 확인하세요.

## 오프라인 재제작 검사

선택 사항입니다. 검토된 제작 코드를 실행하므로 별도 시험 장비에서 진행하세요.
uv 0.10.9와 Node.js 24.15 이상 24.x 또는 26.x, npm이 필요합니다. 검토된
`setuptools-84.2.1-py3-none-any.whl`과 대상 CPU용 의존성이 있는 npm 캐시는 별도로 준비합니다.
앞의 터미널에서 두 변수에 실제 절대 경로를 입력하세요.

```bash
read -r -p 'setuptools wheel 파일 경로  ' WHEEL
read -r -p 'npm 캐시 폴더 경로  ' CACHE
python3.12 -ISB python_source_4945.py --server "$SERVER" --check "$COPY" \
  --rebuild --setuptools "$WHEEL" --npm-cache "$CACHE"
```

`build.python.rebuilt_archives`에는 다시 만든 서버 wheel과 설치 의존성, 기존 실습 ZIP 및 안내 자료로
재조립한 두 설치 파일의 지문이 표시됩니다. `build.web.next_built=true`는 Next.js 빌드 성공을
의미합니다. 웹 생성물 전체의 바이트 일치 여부는 검사하지 않습니다. 임시 빌드 결과는 종료 시 정리합니다.

## 복원 대상과 한계

- 기준 커밋은 `cd25886a797fdfb0bb8a0019889625da7a85e494`입니다. 공통 소스 425개를 제작용 Git
  스냅샷과 대조합니다. 제작 전용 파일 36개는 Git 개체 ID만 사용하며 해당 파일과 전체 이력은 복원하지 않습니다.
- 학생 정보, 제출본, 성적, 교수자 과제 초안과 설정 및 인증 키는 수업 데이터입니다.
  이 도구로 복원할 수 없습니다. `START-HERE.md` 7단계에 따라 별도로 백업하세요.
  수업 데이터의 최신성 확인에는 중지한 서버의 보존 사본과 대조하는 `--compare-data-root`가 필요합니다.
  이 옵션은 수업 백업 검사 명령에서만 사용합니다.
- 이 절차에서는 서비스 갱신이나 운영 배포 승인을 수행하지 않습니다.
