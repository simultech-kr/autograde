# 교수자와 함께 하는 Python 수업 · R10.49.46

**첫 시연은 `Autograde-Python-Showcase-R10.49.46.html` 한 파일로 시작합니다.** 데스크톱 Chrome에서 열면 네트워크 연결이나 로그인 없이 학생 실습을 실행할 수 있습니다. 같은 이름의 PDF는 교수자에게 보여 줄 A4 한 장 요약입니다. 두 파일은 프로젝트 옆 `output`에 있습니다.

1. [첫 화면](evidence/python-fast-update/intro-1366.png)에서 **69점을 70점으로 바꾸기**를 누릅니다. 통과 기준에 걸친 한 점이 두 구간을 연결해 최장 기록이 3회에서 6회로 바뀝니다. 이 예시와 실습의 입력은 서로 독립적입니다.
2. **학생 실습 시작하기 → Python으로 풀기**에서 직접 코드를 작성합니다. [공개 예제의 힌트](evidence/python-fast-update/hint-375.png)를 보고 고쳐서 실행합니다. 소개로 돌아갔다가 실습을 이어갈 수 있습니다. 필요하면 실습 안에서 코드를 저장하고, 공용 기기에서는 **실습 지우기**를 누른 뒤 저장한 파일을 별도로 정리하세요.
3. **수업 소개 → 채점 기록 보기**에서 첫 제출, 재제출, 교수자 순으로 전환합니다. 확대할 수 있는 세 화면은 시험 서버에서 미리 채점한 별도의 모의 기록입니다. 오프라인 실행은 성적에 반영되지 않습니다. **학생 실습 파일 저장**은 작성하던 코드가 들어 있지 않은 학생용 원본만 저장합니다.

[Chrome 시험 기록](evidence/python-fast-update/showcase.json)에서 화면 폭 1366·375·320픽셀 모두 Python 실행, 예제 2/3 → 3/3, 코드 저장과 초기화, 원본 대조를 확인했습니다. [파일 경계 시험](evidence/python-fast-update/showcase-units.txt)에서는 다른 문서와 변경한 캡처·기록을 거부했습니다. 정답을 포함한 교수자용 ZIP은 화면 공유 중에 열지 마세요.

**직접 출제할 교수자에게는** `Faculty-Only-Python-Streak-R10.49.46.zip`을 따로 제공합니다. 압축을 풀고 `START.html`을 Chrome에서 엽니다. 학생에게 줄 ZIP도 들어 있습니다. 교수자용 ZIP과 `faculty/instructor.zip`에는 정답과 비공개 테스트가 있습니다.

## 교수자용 ZIP으로 수업 준비하기

1. **학생용 ZIP 받기**를 누릅니다. 학습 관리 시스템에 올리기 전에 **공유 전 ZIP 확인**으로 그 파일을 선택하세요. 이름을 바꿔도 내용이 학생용 원본과 같은지 이 기기에서 확인합니다. 이 기능은 파일을 업로드하거나 게시하지 않습니다. 이미 보낸 파일을 회수할 수는 없습니다.
2. **학생 실습 열기**를 누르고 학생 탭만 화면에 공유하세요. 점수 여섯 개 중 세 번째 69에서 멈춰 현재 기록 0과 최장 기록 2가 다른 이유를 묻습니다. 69를 70으로 바꾸고 다시 예상하게 합니다. 처음 점수로 되돌립니다.
3. **Python으로 풀기**에서 코드를 실행합니다. 교수자 화면 2단계의 첫 풀이로는 연속 구간을 구분하지 못해 공개 예제 3개 중 2개를 맞힙니다. 화면 공유를 멈추고 4단계의 수정 코드를 복사합니다. 코드를 바꾸면 3개를 모두 통과합니다. 공용 PC 사용 후 클립보드와 다운로드한 파일을 정리하세요.
4. **성적 확인**에서 이전 제출과 달라진 두 항목을 보여 줍니다. 그림은 시험 분반에서 실제로 채점한 기록입니다. 오프라인 HTML에서 실행해도 성적이 등록되거나 학생 자료가 전송되지 않습니다.
5. 교내 서버를 쓰는 경우 교수자가 **새 과제 등록 → 이전 과제 가져오기**에서 `faculty/instructor.zip`을 선택합니다. 시험 분반에서 마감과 공개 대상을 확인하고 비공개 초안의 정답 100점과 오답 60점을 검증한 뒤 **브라우저 + IDE**로 공개합니다. 학생은 연습 결과를 **저장 → 파일 저장**으로 받아 제출합니다. [공식 제출과 비교의 상세 순서](python-streak-class-45.md)는 그대로입니다.

### 실제 시험 분반에서 본 결과

파일을 배포하기 전에 [학생용 원본이 맞을 때](evidence/python-fast-class/distribution-1366.png)와 [다른 파일을 골랐을 때](evidence/python-fast-class/warning-320.png)의 안내를 비교하세요. [학생용 연습장 실행 기록](evidence/python-fast-class/practice.json)에서는 오프라인 실행과 코드 저장, 실행 중지, 초기화를 확인할 수 있습니다.

| 확인 화면 | 확인할 내용 |
|---|---|
| [교수자 검증](evidence/python-fast-class/portal/validated.png) | 검증용 정답과 오답이 예상한 점수를 받았는지 확인합니다. |
| [첫 제출](evidence/python-fast-class/portal/score-60.png) | 학생은 틀린 항목과 수정 힌트를 봅니다. |
| [재제출](evidence/python-fast-class/portal/score-100.png) | 최신 100점과 이전 최고 60점을 구분합니다. |
| [테스트별 변화](evidence/python-fast-class/portal/case-changes.png) | 기록 초기화와 앞 구간의 최장 기록 유지에서 각각 20점씩 올랐습니다. |
| [학기 정산](evidence/python-fast-class/portal/semester.png) | 제출한 한 명은 100점, 미제출 두 명은 CSV에서도 빈칸입니다. |

## 운영 환경을 확인하기

- [기관 신규 설치](python-fast-setup.md)와 [Ubuntu 실습실 시험](python-ubuntu-field-1049-46.md)은 전산 담당자용입니다. 이미 .45를 사용하는 기관 시험 환경에는 [수업을 유지한 채 .46으로 갱신](python-fast-update.md)하는 별도 도구가 있습니다.
- [표준판](evidence/python-fast-class/portal/standard.json)과 [Google 연동판](evidence/python-fast-class/portal/google.json)에서 기존에 배포한 실습 HTML과 과제 ZIP을 사용했습니다. 두 판의 실제 설치 파일로 Next.js를 빌드해 로컬 HTTPS에서 확인했습니다. 별도 기관 Google 계정과 Classroom API는 시험하지 않았습니다.
- [표준판 복원](evidence/python-fast-class/restore-standard.json)과 [Google 연동판 복원](evidence/python-fast-class/restore-google.json)에서 미제출 코드와 성적을 유지하고 복원 전 세션을 거부하는지 확인했습니다. 과제나 제출 이력에 누락이 있으면 복원 연습과 실제 복원을 모두 중단합니다.
- 같은 버전의 대체 설치로 복원한 [표준판](evidence/python-fast-class/install-standard.json)과 [Google 연동판](evidence/python-fast-class/install-google.json)에서 교수자 MFA와 성적표, 두 번째 재제출을 확인했습니다. 60점 → 100점 → 60점일 때 최신 60점과 이전 최고 100점이 보입니다.
- [x86-64 호환성](evidence/python-fast-class/amd64.json)은 Apple Silicon Mac에서 Linux x86-64 채점기를 에뮬레이션하고 별도의 Ubuntu x86-64 환경에 복원한 결과입니다. 실제 x86-64 PC나 교내망의 성능 근거로 사용하지 마세요.
- [파일 검사와 화면 확인](evidence/python-fast-class/faculty.json)과 [배포 파일 해시](evidence/python-fast-class/release.json)를 보관합니다. 이 기록은 배포자 서명을 대신하지 않습니다.
- 복원 결과 확인 화면은 [표준판](evidence/python-fast-class/check-standard.json)과 [Google 연동판](evidence/python-fast-class/check-google.json) 모두 넓은 화면과 폭 320픽셀에서 확인했습니다.

## 성능을 해석하는 방법

학생 웹에서 제출하면 우선 접수번호가 발급됩니다. 학생에게는 점수가 나올 때까지 같은 건을 다시 제출할 필요가 없다고 안내하세요. 웹 조회 시험은 제출 요청부터 학생 포털이 점수를 돌려줄 때까지입니다. API 시험은 첫 제출 요청부터 서버가 전체 점수를 공개할 때까지입니다. 두 시험은 실행 장비, 과제, 인원이 다릅니다.

### 20명 수업에서 학생이 기다린 시간

[Ubuntu 실습실 시험 결과](python-ubuntu-field-1049-46.md)는 가상 CPU 8개, 메모리 8 GiB의 ARM64 가상 머신에서 얻었습니다. 서버 판 2종과 작업자 수 2가지를 조합해 모의 학생 20명이 동시에 첫 제출과 재제출을 했습니다. 8회 모두 30초 안에 20명 전원이 점수를 확인했습니다. 총 160건 중 가장 오래 걸린 건은 29.283초였습니다. 재전송한 32건은 중복 채점되지 않았습니다.

작업자 4개로 이전 판을 다시 시험했을 때도 4회 모두 30초 이내였습니다. 이번 판은 접수부터 점수 공개까지 걸린 시간의 95백분위수가 0.571~1.134초 짧았습니다. 학생 포털은 3초 간격으로 조회해 학생이 실제로 기다린 시간은 일관되게 줄지 않았습니다. 교내망에서 같은 응답 시간을 보장하는 수치는 아닙니다.

### Mac에서 채점 서버만 비교한 결과

자전거 요금 과제를 모의 학생 25명이 동시에 제출했습니다. 작업자 4개로 .45 → .46 → .46 → .45 순서로 측정했습니다. 각 회차의 값은 첫 요청부터 마지막 점수 공개까지 걸린 시간입니다.

| 시험 조건 | .45 첫 회 | .46 첫 회 | .46 두 번째 | .45 두 번째 |
|---|---:|---:|---:|---:|
| [다른 검증과 동시 실행](evidence/python-fast-class/api-shared.json) | 16.762초 | 16.911초 | 17.363초 | 16.605초 |
| [다른 검증을 멈추고 재측정](evidence/python-fast-class/api-repeat.json) | 15.266초 | 13.462초 | 13.332초 | 15.137초 |

제출마다 입력 5개를 별도 컨테이너에서 실행했습니다. 한 회차에 컨테이너 125개를 만들고 실행하고 지우는 명령 호출은 375회에서 125회로 줄었습니다. 이미지 확인은 두 판 모두 25회입니다. 각 회차에서 접수번호 25개를 각각 한 번씩 채점했고 남은 컨테이너는 없었습니다. 다른 작업이 겹칠 때는 이전 판보다 오래 걸려, 속도 개선 폭은 설치할 장비에서 다시 측정해야 합니다.

### 실행 과정과 오류 처리

Python 과제의 각 입력에 새 컨테이너를 만듭니다. Docker 실행은 입력마다 세 명령을 호출하던 방식을 한 번의 전경 실행으로 묶었습니다. 사용한 [Docker CLI의 실행 처리](https://github.com/docker/cli/blob/v28.5.2/cli/command/container/run.go)와 [삭제 대기 처리](https://github.com/docker/cli/blob/v28.5.2/cli/command/container/utils.go)를 확인할 수 있습니다. Podman 및 C/C++ 실행 방식은 유지했습니다.

채점 도구 자체의 시간 초과나 중단으로 학생의 점수를 깎지 않습니다. 이 경우 서버와 해당 실행을 식별하는 표식이 모두 일치하는 컨테이너만 찾아 정리합니다. 학생 프로그램 자체의 오류, 실행 시간 초과와 출력 한도 초과는 기존 평가 기준을 적용합니다.

- [실제 컨테이너 중단 시험](evidence/python-fast-class/interruption.txt)에서 Docker 클라이언트가 사라져도 남은 실행을 정리하고, 다른 실행이 같은 이름을 쓰는 경우에는 기존 컨테이너를 유지했습니다.
- [Python 평가 호환성 시험](evidence/python-fast-class/python-oci.txt)은 .38, .45 및 이번 버전에서 발급한 평가 설정으로 공개·비공개 테스트, 시간·출력 제한, 오류 힌트가 일치하는지 확인합니다. [관련 단위시험](evidence/python-fast-class/regression.txt)에는 이전 버전 과제 처리도 포함됩니다.
- [Mac에서 별도로 실행한 제출 API 시험](evidence/python-fast-class/api-capacity.txt)에서는 모의 학생 25명, 작업자 4개로 한 번씩 제출했습니다. Hello World는 4.792초, 입력 5개인 자전거 요금 과제는 14.858초에 전체 점수가 공개됐습니다. 두 시험 모두 접수번호 25개가 각각 한 번씩 채점됐고 실행 종료 후 남은 컨테이너는 없었습니다.

## 개발자 재현

[관련 단위시험 294건](evidence/python-fast-class/units.txt)이 모두 통과했습니다. 아래 절차는 배포본을 실제로 설치하고 브라우저와 채점기로 확인하는 별도 시험입니다.

저장소 루트에서 개발용 Python 3.12 환경을 활성화합니다. pytest와 Playwright, Chrome, 로컬 Docker와 검증된 Python 채점 이미지, Node.js 26, npm, Nginx, Git, uv 및 오프라인 의존성 저장소를 준비합니다. 아래 시험에는 모의 계정과 임시 디렉터리만 사용합니다. 동일 장비의 성능 비교 시 다른 부하 시험을 동시에 실행하지 마세요.

```bash
set -eu
umask 077
out=$(cd ../output && pwd -P)
src="$out/Autograde-Python-Institution-R10.49.46/server"
previous="$out/Autograde-Python-Institution-R10.49.45/server"
cache="$PWD/build/python-professor-check/teach61/transfer/airgap/google"
mkdir -p build
work=$(mktemp -d "$PWD/build/lecture46.XXXXXXXX")
kit="$work/Autograde-Python-Streak-R10.49.46"
python3.12 -IB scripts/streak_class/package.py --target 46 --server "$src/standard.tar.gz" --output "$kit"
python3.12 -IB tests/isolated/check_streak_faculty.py --target 46 "$kit" "$work/guide"
python3.12 -IB tests/isolated/check_streak_practice.py --target 46 --server "$src/standard.tar.gz" \
  --student "$kit/student/Autograde-Python-Streak.html" --output "$work/practice"
show="$work/Autograde-Python-Showcase-R10.49.46.html"
python3.12 -ISB scripts/python_showcase/build.py --student "$kit/student/Autograde-Python-Streak.html" --output "$show"
python3.12 -IB tests/isolated/check_python_showcase.py "$show" "$work/showcase"
for ed in standard google; do
  python3.12 -IB tests/isolated/check_streak_lesson.py --target 46 --edition "$ed" \
    --server "$src" --offline "$cache" --handout "$kit" "$work/$ed"
  python3.12 -IB tests/isolated/check_quiz_installation_restore.py --target 46 --edition "$ed" \
    --server "$src" --offline "$cache" > "$work/$ed-install.json"
done
python3.12 -IB tests/isolated/check_quiz_restore.py --target 46 --server "$src" \
  --wheelhouse "$cache/wheels" "$work/recovery"
python3.12 -IB tests/isolated/compare_classroom_grading.py --before "$previous" --after "$src" \
  --wheelhouse "$cache/wheels" > "$work/grading.json"
```

`cache`는 이 시험에 사용한 Mac의 경로입니다. 다른 환경에서는 사전 준비한 `npm`과 `wheels`가 있는 디렉터리로 변경합니다. x86-64 에뮬레이션은 [재현 안내](python-quiz-amd64.md)의 명령에서 서버 디렉터리를 .46으로 바꾸고 `--target 46`을 지정합니다. 채점기와 운영체제 의존성은 원래 안내와 같은 파일을 사용합니다.

