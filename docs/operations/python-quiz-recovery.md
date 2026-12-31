# Python 수업 평가판 R10.49.44 제작 원본과 검증 결과

**개발사 내부용입니다.** [교수자 시연과 실습실 준비](python-classroom-1049-44.md)에서 전달 대상을 먼저 확인하세요. 교수자는 Faculty HTML, 신규 설치 담당자는 Setup ZIP을 사용합니다. 이 문서의 복구 ZIP에는 서버 소스, 정답과 비공개 테스트가 들어 있어 배포용 웹 폴더나 학생이 접근할 수 있는 곳에 놓지 않습니다.

[비교 당시의 개발 브랜치](evidence/python-classroom-44/head_guard.json)에서 기준 커밋 `2eae2a1`만 받아서는 R10.49.44를 만들 수 없었습니다. 필요한 입력 425개 중 50개가 없고 155개가 달랐습니다. 이번 복구는 당시 발행한 설치 파일과 이전 복구 자료를 근거로 독립된 저장소를 만듭니다. 기존 Git 기록, 원격 브랜치와 운영 서버는 유지합니다.

## 압축을 풀기 전

저장소와 나란히 있는 `output/Autograde-Private-Recovery-R10.49.44` 폴더에서 실행합니다. 아래의 전체 ZIP 지문과 대조합니다. ZIP에 동봉된 지문만으로 발행자를 확인할 수 없으며 전자 서명은 포함하지 않았습니다.

- 파일 크기 9,624,509바이트
- SHA-256 `0d44288ad27f0aee9e9857c286754192c8b99b8dee122c7cd2a70d9592596316`

```sh
set -eu
KIT=Autograde-Python-Vendor-Source-R10.49.44
sha=0d44288ad27f0aee9e9857c286754192c8b99b8dee122c7cd2a70d9592596316
python3.12 -ISB -c 'import hashlib, sys
with open(sys.argv[1], "rb") as f:
    if hashlib.file_digest(f, "sha256").hexdigest() != sys.argv[2]:
        raise SystemExit("ZIP 지문 불일치")' "$KIT.zip" "$sha"
test ! -e "$KIT" && test ! -L "$KIT" || exit 1
unzip -q "$KIT.zip"
cd "$KIT"
python3.12 -ISB verify.py --check
python3.12 -ISB verify.py --checkout ../review-44
git -C ../review-44 diff --stat R10.49.43 R10.49.44
```

출력은 복구 도구 밖의 새 폴더에만 만듭니다. 상위 폴더는 이미 있어야 합니다. macOS의 경로 별칭, 심볼릭 링크, 하드 링크가 있는 입력을 거부할 수 있습니다. `pwd -P`로 물리 경로를 확인하세요.

## 재현 범위

| 작업 | 확인하는 내용 |
|---|---|
| `--check` | 기준 목록 48개와 Git 번들, 네 태그의 커밋·부모·트리 및 지정한 버전의 파일 지문 |
| `--checkout ../review-43 --version R10.49.43` | 별도 저장소에서 이전 판을 읽습니다. .41~.43은 각각 파일 458개이며 .44는 461개입니다. |
| `--rebuild ../rebuilt-44` | 표준판, Google 연동판, CHECK.json, README.md, SHA256SUMS, 신규 설치 ZIP, 교수자 HTML을 다시 만들고 7개 모두 대조합니다. |
| `--compare ../rebuilt-44` | 이미 만들어진 7개 파일의 지문을 대조합니다. 다른 파일과 운영 중인 서비스는 검사하지 않습니다. |

[네 태그의 이력](evidence/python-quiz-recovery/history.json)은 원본에서 합성한 재현용 커밋입니다. .44의 `75481c712df20cd7190760e8632219058eab9404`는 별도 저장소의 기준점입니다. 작성자의 실제 작업 시각이나 기여도를 나타내지 않습니다. 완성된 서버 압축본과 설치 ZIP, 교수자 HTML을 번들 안에 다시 넣지 않았습니다.

기본 재제작에는 Python 3.12, Git, uv가 필요합니다. 설치·웹 검사까지 진행하려면 [복구 도구 안내](../../scripts/quiz_vendor.md)대로 대상 CPU용 의존성과 Node.js를 별도로 준비하세요. 설치를 생략한 재제작은 `server.installed_offline=false`로 기록합니다. 두 판을 실제 임시 설치한 경우에만 true입니다. 웹을 검사하지 않았다면 PROOF.json에 web 항목이 없습니다.

## 검증 결과

개발 브랜치의 [Google OAuth·Classroom 분리 커밋 검사](evidence/python-quiz-recovery/upstream.json)는 별도로 진행했습니다. 원격 main과 일치한 `2eae2a1`만 새 폴더에 풀어 Google·기관 설정 관련 Python 테스트 89개와 웹 테스트 330개, 타입 검사, Next.js 빌드를 통과했습니다. 아래 표는 R10.49.44의 시험 결과입니다.

| 검사 환경 | 결과 |
|---|---|
| [macOS arm64](evidence/python-quiz-recovery/mac.json) | Python 3.12.7, Node 26.13.0, 두 판 오프라인 설치 성공. 일곱 파일의 SHA-256이 기준값과 일치했습니다. |
| [Ubuntu 24.04.5 amd64 에뮬레이션](evidence/python-quiz-recovery/ubuntu.json) | 네트워크와 호스트 마운트 없이 실행했습니다. Python 3.12.14, Node 26.15.1, 두 판 설치 및 일곱 파일 일치. 기존 폴더 재사용과 한 바이트 바뀐 자료를 거부했습니다. |
| [표준판 수업](evidence/python-quiz-recovery/class-standard.json) · [Google판 수업](evidence/python-quiz-recovery/class-google.json) | 새로 만든 두 설치본에서 패키지를 설치했습니다. Chrome과 Docker로 비공개 초안 3개, 명시적 공개 1개, 60점, 힌트 2개, 재제출 100점, 이전 최고 60점, 코드 비교와 점수 CSV를 확인했습니다. |
| [교수자 HTML](evidence/python-quiz-recovery/tour.json) | 외부 요청 0건. 밝은 화면 1366px과 어두운 화면 320px에서 예제와 여섯 장의 시연 화면을 확인했습니다. |
| [회귀 검사](evidence/python-quiz-recovery/tests.txt) | 관련 테스트 150개 통과. 이전 41·42 복구 ZIP도 원본과 일치했습니다. |

두 OS에서 Next.js 빌드와 내장 semver 확인, 필수 페이지를 포함한 경로 9개를 확인했습니다. 웹 생성 파일 전체의 바이트 일치 여부는 검사하지 않았습니다. 수업 시험은 모의 학생과 로컬 서버를 사용했습니다. Google 실계정 인증, 운영 DB 복원, 실제 x86-64 실습실에서의 채점·좌석 교대는 별도 검증이 필요합니다. Mac 앱, IDE, Ubuntu 현장 시험 ZIP은 이번 제작 범위 밖입니다. 외부 재배포 조건과 서명·공증 검토가 남아 있습니다.

## 개발팀에서 재검사하기

[이전 복구 자료](python-trial-recovery.md), R10.49.43과 .44 기관 설치본, [교수자 시연 제작 입력 목록](../../scripts/quiz_presentation_inputs.json)이 필요합니다. 작업용 폴더와 별도로 빈 상위 폴더를 준비하고 아래 명령을 저장소 루트에서 실행하세요.

```sh
OUT="$(cd ../output && pwd -P)"
WORK="$(mktemp -d)"
WORK="$(cd "$WORK" && pwd -P)"
python3.12 -ISB scripts/build_quiz_vendor.py --issued "$OUT" --output "$WORK/private"
python3.12 -ISB tests/isolated/check_quiz_vendor_ubuntu.py --help
python3.12 -m pytest -q tests/unit/test_{quiz_vendor,quiz_source_history,build_workbook_institution,quiz_presentation_inputs,quiz_faculty,pack_quiz_classroom,python_trial_vault,score_catalog_deployment,python_score_catalog}.py tests/integration/test_instructor_score_catalog.py
```

자료 제작과 수업 시험은 구분합니다. [Chrome·Docker 수업 검사](../../tests/isolated/check_score_catalog_editions.py)는 방금 재제작한 기관판의 server 폴더와 해당 OS용 wheel 폴더를 사용하세요. [Ubuntu 오프라인 검사](../../tests/isolated/check_quiz_vendor_ubuntu.py)에는 별도로 검토한 실행 환경과 의존성이 필요합니다.
