# R10.49.41 기관 서버 소스 복원과 오프라인 재빌드

**전산 담당자용**입니다. 표준판과 Google 연동판에서 수강 확인 및 Python 자동 저장 기능을 포함한 공통 입력 422개를 별도 폴더에 복원합니다. Git 저장소나 네트워크 연결 없이도 원본을 대조할 수 있습니다. 운영 DB와 수업 기록, 설치 후 설정, Mac 앱은 복원 대상에서 제외됩니다.

## 준비 파일

Ubuntu 또는 macOS에서 Python 3.12를 사용합니다. [복원 도구](../../scripts/python_source_4930.py)와 [기준 목록](../../scripts/python_source_base_4940.json)을 같은 폴더에 두세요. 서버에 한 판만 설치했더라도 복원에는 **R10.49.41의 두 설치 파일 모두** 필요합니다. 아래 지문은 시험에 사용한 원본을 식별합니다. 기관이 별도로 확인한 배포 지문과 대조한 뒤 실행하세요.

| 파일 | SHA-256 |
| --- | --- |
| python_source_4930.py | `63c61ee85db096759a62c494c2c20b3674bfa55eb5abe3f0b35da17d556fc538` |
| python_source_base_4940.json | `40759895c83846e342ff85181dbbc8d5796b606841160c6c65fd1e531e0171ce` |
| standard.tar.gz | `a0891d7c70b3b85a37158f2669fb0ec3394767e60473f670b08ffc9e6f8dc741` |
| google.tar.gz | `2305542b007fe8364c4b3e7f84928964204ac44833d0916096bd7c5b32f11e68` |

파일명에 `4940`이 들어가는 목록은 기준 Git 커밋과의 차이를 기록한 것입니다. [R10.49.40](python-source-1049-40.md)에서 달라진 파일 10개가 모두 기존 차이 목록에 있어 같은 기준 목록을 사용합니다. 두 버전의 설치 파일과 복원 결과는 서로 바꿔 쓸 수 없습니다.

## 새 폴더에서 복원 확인

도구가 있는 폴더에서 실행하세요. 경로는 심볼릭 링크와 `..`이 없는 절대 경로를 사용합니다. `COPY`는 존재하지 않는 새 폴더를 지정하세요.

```sh
set -eu
SERVER="$HOME/Downloads/Autograde-Python-Institution-R10.49.41/server"
COPY="$HOME/autograde-review-4941"
python3.12 -ISB python_source_4930.py --target 41 --server "$SERVER" --output "$COPY"
python3.12 -ISB python_source_4930.py --target 41 --server "$SERVER" --check "$COPY"
```

두 명령 모두 `ok`와 `restored_files_checked`가 참이고, `version`은 `R10.49.41`, `source_files`는 422여야 합니다. `inventory_sha256`은 `eb66693aea6d15b4855ff977a8bd039604c6719ef1a40a003f30bf2c917437d3`입니다. 수정 작업은 `$COPY/source`를 별도 위치에 복사해서 진행하세요. 원본에 파일을 추가하거나 변경하면 재검증에 실패합니다.

기준 커밋 `2eae2a11538e3b52bb27effd920afe9a73af01c3`과 같은 입력은 224개이고, 내용이 다른 입력은 151개, 커밋에 없는 입력은 47개입니다. 이 커밋만 받아서는 같은 서버를 만들 수 없습니다. `--repository` 뒤에 Git 저장소 루트를 지정하면 실제 HEAD와도 대조합니다. `--require-head`를 함께 사용하면 커밋된 파일 중 차이가 하나라도 있을 때 복원과 빌드를 중단합니다.

## 선택 사항 · 독립된 시험 PC에서 다시 빌드하기

이 단계는 원본의 빌드 코드를 실행합니다. uv 0.10.9, Node.js 24.15 이상 24.x 또는 26.x, npm, 대상 OS와 CPU용 npm 캐시를 준비하세요. 캐시에는 `_cacache/content-v2/sha512`와 대상 장비용 SWC 및 Sharp 패키지가 필요합니다. setuptools 84.2.1 wheel의 SHA-256은 `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2`입니다.

```sh
python3.12 -ISB python_source_4930.py --target 41 --server "$SERVER" --check "$COPY" --rebuild \
  --setuptools "$HOME/offline/setuptools-84.2.1-py3-none-any.whl" \
  --npm-cache "$HOME/offline/npm"
```

Apple Silicon Mac에서 Python 3.12.7, uv 0.10.9, Node.js 26.13.0과 npm 11.20.0으로 확인했습니다.

- Python wheel과 두 판의 의존성 목록이 원본과 바이트 단위로 같았습니다. 설치본에서 가져온 실습 ZIP·문서·메타데이터와 함께 재조립한 두 압축 파일의 SHA-256이 위 표와 각각 일치했습니다. 빌드 결과는 임시 폴더에서 검사한 뒤 정리됩니다.
- Next.js 빌드에서 SWC·Sharp 로딩과 내장 semver를 확인했고, 교수자·학생 포털을 포함한 경로 9개를 확인했습니다. 생성된 웹 파일의 바이트 동일성은 검사하지 않았습니다.
- `trial=true`, `production_approved=false`인 기관 평가 후보의 복원 시험입니다. 이 절차가 운영 서버를 갱신하거나 배포를 승인하지는 않습니다.
