# Python 평가판 소스 복원 · 개발사 내부 보관용

**교수자·학생에게 전달하지 마세요.** 비공개 채점 테스트와 정답이 있습니다. 이 도구는 기존 서버나 운영 데이터를 변경하지 않습니다.

## 1. 출처 확인

보관 담당자가 별도로 기록한 전체 ZIP의 SHA-256과 먼저 대조하세요. 같은 폴더에 있는 체크섬은 전송 오류 확인용입니다. ZIP을 비공개 폴더에 통째로 풀고 `verify.py`가 있는 위치에서 진행합니다. `packaging`의 실행 파일을 직접 실행하지 마세요. 필요한 서버 파일을 재구성하기 전의 보조 자료입니다.

macOS 또는 Ubuntu, Python 3.12와 Git이 필요합니다. 아래 작업은 원격 저장소, GitHub 로그인, 기존 설치 폴더, 고객 설정 파일을 사용하지 않습니다. 결과 위치에는 새 절대 경로를 사용하세요. 기존 폴더나 심볼릭 링크를 지정하면 중단됩니다. `$HOME`이 심볼릭 링크라면 실제 경로로 바꾸세요.

```sh
python3.12 -ISB verify.py --check
```

`ok=true`와 두 버전의 `files=458`을 확인하세요. 버전별 서버 입력 422개, 빌드·문서·실습 원본 35개와 빌드 도구용 .gitignore 한 개입니다. 검사는 두 버전의 Git 개체와 파일을 대조하고 임시 폴더를 정리합니다. 확인되지 않은 복구 도구나 잘못된 파일이 있으면 온전한 ZIP으로 다시 시작하세요.

## 2. 원본 검토

```sh
python3.12 -ISB verify.py --checkout "$HOME/Autograde-Review-42"
git -C "$HOME/Autograde-Review-42" diff --stat R10.49.41 R10.49.42
```

Nginx 예시, 학생 포털 두 파일과 시험 두 파일만 바뀌었습니다. `--version R10.49.41`을 추가하면 이전 시점의 파일을 별도 폴더에서 검토할 수 있습니다. 원격 저장소는 등록되지 않습니다.

태그에 연결한 두 커밋은 복원용입니다. 원래 개발자나 게시일을 나타내지 않습니다. 재현을 위해 고정한 기술 시각은 UTC 2000-01-01 00:00:41과 00:00:42입니다. 원본 문서의 주소와 학번은 과거 예시입니다. 특히 `isolated-instructor-authoring.md`의 CSV에 들어 있는 서버 주소를 학교 설정으로 복사하지 마세요.

## 3. 설치·갱신 자료 복원

빌드 코드를 실행할 전용 장비가 필요합니다. Python 3.12와 Git 외에 uv 0.10.9를 PATH에서 실행할 수 있도록 준비하세요. 검증한 기준은 macOS의 Python 3.12.7, zlib 1.2.12입니다. 실습에 필요한 Pyodide 원본과 고지, 빌드용 setuptools wheel이 포함됩니다. 웹 캐시나 Python 의존성 설치본은 기본 재조립에 필요하지 않습니다.

```sh
python3.12 -ISB verify.py --rebuild "$HOME/Autograde-Rebuilt"
```

한 버전만 필요하면 `--version R10.49.42`를 추가합니다. 결과 폴더에서 다음을 확인하세요.

- `PROOF.json`에 새 빌드의 커밋과 `modified=false`, 원본 대조 결과가 있습니다. `production_approved=false`인 평가본입니다.
- 각 버전의 `server`에는 표준판과 Google 연동판이 있습니다. 원래 평가본의 이력 두 항목과 이에 따른 체크섬을 재구성한 후 전체 SHA-256이 원본과 일치해야 파일이 보관됩니다.
- 각 버전의 `Setup` ZIP은 신규 설치용입니다. `Update` ZIP은 바로 전 기관 평가판에서 해당 버전으로 갱신할 때 사용합니다. 두 파일 모두 당시 배포한 안내와 운영 도구를 포함해 대조합니다. 기존 설치를 자동으로 변경하지 않습니다.
- 작업이 실패하면 결과 폴더가 만들어지지 않습니다. 경로와 도구 버전, 압축 라이브러리 및 오프라인 의존성을 확인하세요. 복원 중에는 기준 해시나 이력 조건을 바꾸지 마세요.

## 4. 선택 검사

서버를 실제로 임시 설치하려면 `--wheelhouse`에 해당 장비용 Python 3.12 의존성 wheel 폴더를 지정합니다. 표준판과 Google 연동판 모두 필요합니다. 포털을 빌드하려면 Node.js 24.15 이상 24.x 또는 26.x와 npm을 준비하고 `--npm-cache`에 현재 운영체제와 CPU에서 SWC 및 Sharp까지 설치할 수 있는 캐시를 지정하세요. 두 검사 모두 기존 작업 폴더나 캐시 내용을 바꾸지 않습니다.

```sh
python3.12 -ISB verify.py --rebuild "$HOME/Autograde-Tested-42" --version R10.49.42 \
  --wheelhouse "$HOME/offline/wheels" --npm-cache "$HOME/offline/npm"
```

`installed_offline=true`, `next_built=true`, `semver_verified=true`를 확인하세요. 포털은 빌드와 필수 경로를 확인합니다. 생성된 웹 자산의 바이트 비교, Google 외부 계정 로그인, Mac 앱 복원과 실제 학교 도입 승인은 별도 절차입니다.
