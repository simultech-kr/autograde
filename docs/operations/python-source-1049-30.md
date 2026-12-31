# R10.49.30 소스 복원과 오프라인 재빌드

기관 내부 시험에 사용한 서버와 같은 소스로 개발을 이어가거나 받은 파일이 맞는지 확인할 때 사용합니다. 설치, 서비스 시작, 학생 DB 복구와 성적 변경은 수행하지 않습니다. 운영 서버 밖의 별도 시험 계정에서 진행하세요.

## 1. 받은 파일을 확인합니다

공급자의 별도 경로에서 전달받은 ZIP 지문을 먼저 확인하세요. 도구 ZIP 안의 `SHA256SUMS`만으로 발행자를 확인할 수는 없습니다. 다음 두 ZIP을 각각 별도 폴더에 풉니다.

- `Autograde-Python-Source-Review-R10.49.30.zip`에는 이 안내와 Python 도구, 기준 커밋의 대조 자료가 있습니다.
- `Autograde-Python-Update-R10.49.30.zip`의 SHA-256은 `79554b51e1d9f0cb1f7e22f9d59034db96ff747c0657161289bad4061c3c32c2`입니다. 압축을 푼 뒤 `server` 폴더 안의 `standard.tar.gz`와 `google.tar.gz`를 그대로 둡니다. 실제 설치하는 판이 하나여도 대조에는 두 개가 필요합니다.

macOS 또는 Ubuntu에서 Python 3.12로 실행합니다. 도구 폴더에서 터미널을 열고 `SERVER`에 압축을 푼 설치 자료의 실제 경로를 넣습니다. 경로에 링크를 사용하지 마세요. 복원 대상은 아직 없는 폴더로 지정합니다.

```sh
SERVER="$HOME/Downloads/Autograde-Python-Update-R10.49.30/server"
COPY="$HOME/autograde-review-4930"
python3.12 -ISB python_source_4930.py --server "$SERVER"
python3.12 -ISB python_source_4930.py --server "$SERVER" --output "$COPY"
python3.12 -ISB python_source_4930.py --server "$SERVER" --check "$COPY"
```

명령이 실패하면 멈추세요. `ok`와 `restored_files_checked`가 모두 참이면 해당 판에서 공통으로 쓰는 입력 411개와 대조 자료가 확인된 것입니다. 첫 줄의 검사만 실행했을 때 `restored_files_checked`는 거짓입니다. 복원 폴더의 `source`에 채점기·웹·배포 스크립트와 의존성 잠금 파일이 들어 있습니다. `inventory.json`에는 기준 커밋과 다른 경로 및 지문, 두 판의 생성 파일 지문이 담깁니다. `SHA256SUMS`는 내부 대조용입니다. 복원 폴더에 파일을 추가하거나 수정하면 재검사에 실패합니다. 소스를 편집하려면 원본과 별도인 작업 사본에 복사하세요.

## 2. Git 기준과 대조합니다

이 시험판의 `RELEASE.json`에는 소스 기준 커밋 `2eae2a11538e3b52bb27effd920afe9a73af01c3`과 `modified=true`가 함께 기록되어 있습니다. 해당 커밋과 비교한 입력 411개 중 237개가 동일하고 138개는 내용이 다르며 36개는 커밋에 없습니다. 그 커밋만 받아서는 동일한 서버가 만들어지지 않습니다.

Git이 설치된 경우 아래 명령의 경로를 실제 저장소 루트로 바꾸세요.

```sh
python3.12 -ISB python_source_4930.py --server "$SERVER" --repository "$HOME/autograde"
```

`base_comparison`은 보관된 기준 커밋과의 차이이며 `head_comparison`은 현재 등록된 HEAD의 파일 내용과의 차이입니다. 저장소의 로컬 편집·스테이징 결과를 읽지 않고 커밋의 Git 개체 ID와 대조합니다. 원격 검색, 커밋·복원·덮어쓰기를 하지 않습니다. `ok=true`는 대조를 완료했다는 의미입니다. HEAD의 해당 입력들이 모두 일치해야 다음 작업을 실행하려면 `--require-head`를 추가하세요. 한 개라도 다르면 종료 코드 1을 반환합니다. 입력 411개의 내용만 대조하므로 다른 파일이나 전체 저장소까지 같음을 보장하지 않습니다.

## 3. 필요한 경우에만 오프라인 빌드를 재현합니다

이 단계는 검토한 소스의 빌드 작업을 실행합니다. 별도 시험 PC에서 진행하세요. 아래 도구와 캐시는 이 ZIP에 포함되지 않습니다.

- Python 3.12, uv 0.10.9, Node.js 24.15 이상 24.x 또는 26.x, npm이 필요합니다.
- `setuptools-84.2.1-py3-none-any.whl`의 SHA-256은 `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2`입니다.
- 기관용 오프라인 준비 절차로 대상 장비에 맞게 만든 npm 캐시의 루트를 지정합니다. 그 안에 `_cacache/content-v2/sha512`가 있어야 합니다. 임의 파일을 채우거나 네트워크 설치로 바꾸지 마세요.

```sh
python3.12 -ISB python_source_4930.py --server "$SERVER" --check "$COPY" --rebuild \
  --setuptools "$HOME/offline/setuptools-84.2.1-py3-none-any.whl" \
  --npm-cache "$HOME/offline/npm"
```

빌드는 임시 폴더에서 실행하고 종료 후 빌드 사본을 정리합니다. 검증한 원본에서 Python wheel과 판별 의존성 목록을 다시 만들어 기존 자료의 고정 실습 ZIP·설명·설치 예제와 함께 재조립합니다. 두 tar.gz의 최종 바이트까지 대조합니다. Next.js는 오프라인 설치 후 내장 semver를 보완하고 빌드한 다음 다시 확인합니다. 교수자·학생 진입 경로와 생성 여부를 검사합니다. 생성한 Next.js 출력물의 바이트 일치나 브라우저 동작, 실제 서비스 운영까지 검증하지 않습니다.

- `build.python.wheel_sha256`은 `2d0d4bfababf869c9776d813a5b13d632325b28bcdca79bf356824fa1d1c8929`이며 `rebuilt_archives`에는 원본과 일치한 표준판과 Google 선택판의 지문이 표시됩니다.
- `build.web.next_built`와 `semver_verified`는 참이어야 합니다. npm 설치 오류 시 운영체제와 CPU 조합이 맞는 캐시인지 확인합니다. 예전 캐시나 서명 파일을 섞지 마세요.

이 도구는 미서명 기관 검토 자료입니다. 대조가 성공한 경우에도 `production_approved`는 거짓입니다. 판매용 승인에는 별도 사용권·서명·실습실 운영 검토가 필요합니다.
