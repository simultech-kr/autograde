# R10.49.47 포털 소스 복원과 재빌드

**개발사 보관용**입니다. 운영 서버와 실습실 PC에서는 실행하지 않습니다. 발행 당시 설치에 사용한 공통 소스를 새 폴더에 복원합니다. 기존 프로젝트, Git 이력, 배포 서버와 수업 데이터는 변경하지 않습니다.

## 복원 대상

- `Autograde-Portal-Trial` 폴더의 `Autograde-Portal-standard.zip`과 `Autograde-Portal-google.zip`
- `Autograde-Portal-Update` 폴더의 `Autograde-Portal-Update-R10.49.47.zip`
- 한 폴더에 모은 `python_source_4947.py`, `python_source_4930.py`, `python_source_base_4940.json`

공통 소스 426개와 목록, 해시를 확인합니다. 두 설치본과 갱신 ZIP에 든 대상 서버가 다르면 중단합니다. 두 판의 설치 파일, 별도 갱신 도구, 학생 실습 ZIP, 각 버전을 만든 Git 이력, 기관별 설정 및 인증 키는 이 소스 폴더로 대체할 수 없습니다. 원래 ZIP 세 개를 계속 보관하세요.

## 확인과 복원

macOS 또는 Ubuntu의 Python 3.12를 사용합니다. 내부 보관용 폴더에서 시작하세요. 배포 파일을 모아둔 상위 폴더와 아직 존재하지 않는 복원 폴더의 절대 경로를 입력합니다.

```bash
set -eu
umask 077
read -r -p '발행물 상위 폴더  ' out
read -r -p '새 복원 폴더  ' copy
test -n "$out" && test -n "$copy"
portal="$out/Autograde-Portal-Trial"
update="$out/Autograde-Portal-Update/Autograde-Portal-Update-R10.49.47.zip"
python3.12 -ISB python_source_4947.py --portal "$portal" --update "$update" --output "$copy"
python3.12 -ISB python_source_4947.py --portal "$portal" --update "$update" --check "$copy"
```

비교할 Git 저장소가 있다면 `--repository`로 지정합니다. `--require-head`를 함께 사용하면 HEAD의 공통 파일이 다를 때 복원과 빌드 전에 중단합니다. 비교 대상은 커밋 안의 파일입니다. 작업 디렉터리에만 존재하는 수정본을 발행 근거로 사용하지 마세요.

## 선택적 재빌드

재빌드는 검증된 빌드 코드를 실행합니다. 별도의 작업 장비에 Python 3.12, uv 0.10.9, Node.js 26, npm, setuptools 84.2.1 wheel 및 발행판의 npm 오프라인 캐시를 준비합니다. 두 경로에는 각각 파일과 폴더를 지정합니다.

```bash
read -r -p 'setuptools wheel 절대 경로  ' wheel
read -r -p 'npm 캐시 절대 경로  ' cache
python3.12 -ISB python_source_4947.py --portal "$portal" --update "$update" \
    --check "$copy" --rebuild --setuptools "$wheel" --npm-cache "$cache"
```

시험에서 공통 파일 426개 중 기준 커밋 `2eae2a1`과 일치한 파일은 209개, 내용이 다른 파일은 166개, 커밋에 없는 파일은 51개였습니다. 두 서버 압축 파일과 Python wheel은 원래 SHA-256과 같았습니다. Next.js의 오프라인 빌드와 앱 경로 9개를 확인했습니다. Next.js에서 생성한 각 자산의 바이트 일치 여부는 검사하지 않았습니다. 발행 이후 추가한 **관리자 포털 접속 점검 카드**도 이 복원본에는 포함되지 않습니다.
