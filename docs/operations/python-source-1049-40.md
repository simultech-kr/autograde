# R10.49.40 기관 서버의 소스 복원과 대조

새 개발 PC에서 **배포한 서버 버전**을 복원할 때 사용합니다. 기준 커밋 `2eae2a11538e3b52bb27effd920afe9a73af01c3`에는 공통 입력 422개 중 224개만 같은 내용으로 들어 있습니다. 151개는 내용이 다르고 47개는 커밋에 없습니다. 이 커밋의 Git 복제본만으로는 같은 서버를 만들 수 없습니다.

두 설치본의 공통 빌드 입력을 별도 폴더에 복원합니다. 학생 기록과 DB, 설치 후 설정, IDE·시연 앱, 개발 중인 변경 사항과 저장소 전체 이력은 복구 범위에서 제외됩니다. 수업 이력 보존은 [기관 서버 갱신과 백업 대조](python-transfer-update-checks.md)를 따르세요.

## 1. 원본 준비

Ubuntu 또는 macOS와 Python 3.12를 사용합니다. [복원 도구](../../scripts/python_source_4930.py)와 [기준 목록](../../scripts/python_source_base_4940.json)을 같은 폴더에 보관하세요. `Autograde-Python-Institution-R10.49.40/server`의 두 설치 파일이 모두 필요합니다. 한쪽만 설치하는 기관에서도 서로의 원본을 대조합니다. 파일을 실행하기 전에 기관이 별도 경로로 받은 기준값을 확인하세요. 체크섬은 발행자 서명을 대신하지 않습니다.

| 파일 | 이번 시험에서 대조한 SHA-256 |
|---|---|
| python_source_4930.py · 현재 [R10.49.41과 공용](python-source-1049-41.md) | `63c61ee85db096759a62c494c2c20b3674bfa55eb5abe3f0b35da17d556fc538` |
| python_source_4930.py · 기존 R10.49.40 시험 당시 | `583391af2633f04bf65fd459f1b6912e6bedb804a7379d52432b568de1bae62b` |
| python_source_base_4940.json | `40759895c83846e342ff85181dbbc8d5796b606841160c6c65fd1e531e0171ce` |
| standard.tar.gz | `8efc0e02fbcc7f8d2e6ec9d1af6ab379ec689264e88e726f82e41d36be6ff8a8` |
| google.tar.gz | `4ad6b8227f8d76885852866edc0f2bdce85e190f781d2b0e92c8ce8c0b1e636b` |

## 2. 검사한 뒤 새 폴더에 복원

도구가 있는 폴더에서 실행합니다. `--target 40`을 반드시 지정하세요. 심볼릭 링크와 `..`이 없는 절대 경로를 사용합니다. 상위 폴더의 서버 경로는 `SERVER="$(cd ../output && pwd -P)/Autograde-Python-Institution-R10.49.40/server"`처럼 지정할 수 있습니다. 복원할 폴더는 아직 없어야 합니다.

```sh
set -eu
SERVER="$HOME/Downloads/Autograde-Python-Institution-R10.49.40/server"
COPY="$HOME/autograde-review-4940"
python3.12 -ISB python_source_4930.py --target 40 --server "$SERVER"
python3.12 -ISB python_source_4930.py --target 40 --server "$SERVER" --output "$COPY"
python3.12 -ISB python_source_4930.py --target 40 --server "$SERVER" --check "$COPY"
```

마지막 출력의 `ok`와 `restored_files_checked`가 모두 참이어야 합니다. `$COPY/source`에 공통 입력이, `inventory.json`에 원본과 기준 커밋의 차이가 들어 있습니다. 검증 후 작업용 사본을 따로 만드세요. `--repository` 뒤에 Git 저장소 루트를 지정하면 커밋된 HEAD와 추가 대조합니다. 입력이 하나라도 다르면 복원을 중단하려면 `--require-head`를 함께 지정하세요. 기준 커밋에서는 이 검사가 의도적으로 실패합니다.

## 3. 선택 사항 · 오프라인 재빌드

빌드는 검토한 원본의 코드를 실행합니다. 별도 시험 PC에 uv 0.10.9, Node.js 24.15 이상 24.x 또는 26.x와 npm, 대상 OS·CPU에 맞는 npm 캐시, setuptools 84.2.1 wheel을 준비합니다. 캐시는 `_cacache/content-v2/sha512`를 포함해야 합니다. wheel의 SHA-256은 `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2`입니다.

```sh
python3.12 -ISB python_source_4930.py --target 40 --server "$SERVER" --check "$COPY" --rebuild \
  --setuptools "$HOME/offline/setuptools-84.2.1-py3-none-any.whl" \
  --npm-cache "$HOME/offline/npm"
```

Apple Silicon Mac의 임시 폴더에서 Python 3.12.7, uv 0.10.9, Node.js 26.13.0과 npm 11.20.0으로 확인했습니다. 공통 원본으로 Python wheel과 판별 의존성 목록을 다시 만들고, 원본 설치 자료에 포함된 고정 실습 ZIP·문서·메타데이터와 재조립했습니다. 표준판과 Google 연동판 모두 위 두 설치 파일과 바이트 단위로 일치했습니다. Next.js 오프라인 빌드와 내장 semver 점검이 통과했고 교수자·학생 진입 경로를 포함한 9개 경로를 확인했습니다. Next.js 생성 파일의 바이트 일치와 실제 서버 운영 승인은 이 검사에 포함되지 않습니다.
