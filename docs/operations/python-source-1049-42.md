# R10.49.42 기관 평가판 · 소스 복원과 대조

**이 자료는 새 시험 장비에 설치할 평가본입니다.** 복원 도구는 표준판과 Google 연동판에 공통으로 들어 있는 파일 422개를 새 폴더에 꺼내 대조합니다. 운영 중인 서버의 설정, 학생 DB와 백업은 건드리지 않습니다. 기존 설치본을 갱신하거나 이전 판으로 복귀할 때 사용하지 마세요.

## 준비

Ubuntu 또는 macOS에서 Python 3.12를 사용하세요. ZIP 전체의 SHA-256을 기관으로부터 별도 경로로 받은 기준값과 대조한 후 새 비공개 폴더에 전부 풉니다. 압축을 푼 폴더의 `recovery` 안에 같은 이름의 세 파일이 있어야 합니다. `server` 폴더에는 사용하지 않는 판도 보관하세요. 한 판만 있거나 다른 버전과 섞이면 검사가 중단됩니다.

| 수령 파일 | SHA-256 |
|---|---|
| [python_source_4942.py](../../scripts/python_source_4942.py) | `08506c1a4ebff29506f9cc0aa78327ef150c1fa0dac81a1e3e7c499d7b9af739` |
| [python_source_4930.py](../../scripts/python_source_4930.py) | `63c61ee85db096759a62c494c2c20b3674bfa55eb5abe3f0b35da17d556fc538` |
| [python_source_base_4940.json](../../scripts/python_source_base_4940.json) | `40759895c83846e342ff85181dbbc8d5796b606841160c6c65fd1e531e0171ce` |
| standard.tar.gz | `e4bfc2f1e842cab9924b2c996986f4f122d73ea5d6263f2e98d7e12ffc2a999e` |
| google.tar.gz | `80143ae75a5498bdc3275f9410b32f4950b3371c2f22c4bfac61e00a73dd3544` |

## 1. 설치 파일에서 원본 꺼내기

터미널에서 압축을 푼 폴더의 `recovery`로 이동합니다. 아래 명령을 실행하면 두 설치 파일과 각 파일 목록을 검사한 뒤 새 위치에 원본을 씁니다. `COPY`는 아직 존재하지 않는 절대 경로로 지정하세요. 경로에 심볼릭 링크나 `..`을 넣지 마세요.

```sh
set -eu
SERVER="$(cd .. && pwd -P)/server"
COPY="$HOME/autograde-review-4942"
python3.12 -ISB python_source_4942.py --server "$SERVER" --output "$COPY"
python3.12 -ISB python_source_4942.py --server "$SERVER" --check "$COPY"
```

두 결과 모두 `ok`와 `restored_files_checked`가 참인지 확인하세요. `version`은 `R10.49.42`, `source_files`는 422, `inventory_sha256`은 `5b5017d8d7f0f98519bab795f01534530c20a0ce28fcb3d5f40a8cbfc66e550a`입니다. 검사한 폴더는 원본으로 보관하고 편집할 때는 `$COPY/source`를 다른 위치로 복사하세요. 원본에 파일을 추가하거나 내용을 바꾸면 재검사가 실패합니다.

## 2. 변경 범위 확인

이전 R10.49.41에서 달라진 공통 입력은 Nginx 포털 예시 한 개와 학생 포털의 임시본 패널, 요청 처리기, 웹 시험 두 개입니다. 서버 Python wheel, 실습 ZIP과 각 판의 의존성 목록은 그대로입니다. 포털이나 Nginx 파일을 개별적으로 기존 설치에 복사하지 마세요.

기준 Git 커밋 `2eae2a11538e3b52bb27effd920afe9a73af01c3`에 일치하는 파일 224개, 없는 파일 47개, 내용이 다른 파일 151개입니다. 이번에 바뀐 다섯 경로가 모두 기존 차이 목록에 들어 있어 목록 파일명을 유지합니다. `python_source_4942.py`가 두 판의 새 지문을 확인합니다. 기준 커밋만 내려받으면 이 설치본을 재현할 수 없습니다.

추가로 `--repository` 뒤에 저장소 절대 경로를 지정하면 현재 Git HEAD와도 비교합니다. `--require-head`를 함께 주면 설치 입력과 커밋 사이에 차이가 하나라도 있을 때 복원과 빌드를 진행하지 않습니다.

## 선택 사항 · 격리된 장비에서 오프라인 재빌드

여기부터는 배포본의 빌드 코드가 실행됩니다. Python 3.12와 uv 0.10.9, Node.js 24.15 이상 24.x 또는 26.x, npm과 해당 운영체제·CPU용 npm 캐시를 준비하세요. 캐시에는 `_cacache/content-v2/sha512`와 SWC·Sharp가 필요합니다. setuptools 84.2.1 wheel의 SHA-256은 `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2`입니다.

```sh
python3.12 -ISB python_source_4942.py --server "$SERVER" --check "$COPY" --rebuild \
  --setuptools "$HOME/offline/setuptools-84.2.1-py3-none-any.whl" \
  --npm-cache "$HOME/offline/npm"
```

도구는 임시 폴더에서 생성한 wheel과 의존성 목록을 대조하고 원본에 포함된 문서·실습 파일과 함께 재조립합니다. Next.js는 포털 경로와 빌드 성공을 확인합니다. 생성한 웹 파일의 바이트 일치 여부는 검사하지 않습니다. 성공하더라도 `trial=true`와 `production_approved=false`인 기관 시험용 상태입니다.
