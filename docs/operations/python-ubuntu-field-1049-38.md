# Ubuntu 24.04 실습실에서 20명이 동시에 제출하는 모의 수업

**기관 전산 담당자**는 시험 PC에서 `Autograde-Ubuntu-Field-R10.49.38` 폴더의 **START.html**을 엽니다. **교수자**는 같은 폴더의 **RESULTS.html**에서 먼저 측정 결과를 보거나 [Python 수업 시연](python-teaching-demo.md)을 진행하세요.

[상세 시험 기록](evidence/python-teaching-demo/check.json) · [교수자 화면](evidence/python-teaching-demo/results-1366.png) · [운영자 화면](evidence/python-teaching-demo/start-1366.png)

## 장비 준비

1. 학교의 운영 서버와 분리된 Ubuntu 24.04 x86-64 또는 ARM64 PC를 사용합니다. 일반 사용자에게 시험용 로컬 Docker 엔진 접근이 필요합니다. 학생 계정에는 이 권한을 주지 마세요.
2. Python 3.12와 venv, Node.js 24.15 이상 24.x 또는 26.x, npm, Git, Nginx, OpenSSL과 Docker의 containerd 이미지 저장소를 준비합니다. 내부 포트 18080~18082가 비어 있어야 합니다.
3. 기관이 승인한 별도 경로로 통합 ZIP의 SHA-256을 확인합니다. 외부의 **START.html**을 열면 CPU 종류와 무관하게 표준판과 Google 연동판, 작업자 수를 선택할 수 있습니다. 새 시험 장비에 채점 이미지가 없을 때만 **채점 이미지 등록**을 선택합니다. 모의 수업이 끝나면 이 이미지는 Docker에 남습니다.
4. 화면의 **확인 명령 복사**와 **실행 명령 복사**를 순서대로 사용하세요. 각 명령은 배포 ZIP을 대조한 뒤 실행합니다. 이미 ZIP을 풀었다면 하위 폴더의 `START.html`에서 `check-lab.py`를 사용할 수도 있습니다.

### 터미널에서 한 번에 실행

새 장비에서 표준판을 시험하는 예입니다. 원본 SHA-256을 확인한 뒤 ZIP 파일이 있는 폴더에서 실행합니다.

```bash
echo '33a4181ea5376fef30a575846dd2a002071213d9fb9e61f15781ad6a13470931 *Autograde-Ubuntu-Field-R10.49.38.zip' | sha256sum -c - &&
  python3.12 -ISB Autograde-Ubuntu-Field-R10.49.38.zip --edition standard --workers 4 --rehearse --install-grader
```

**장비 점검 통과**는 시작 단계입니다. **모의 수업 통과**가 나온 뒤 터미널이 표시한 홈 폴더 아래 `autograde-test-38-…/RESULT.html`을 엽니다. 각 시험마다 결과 폴더가 새로 만들어집니다. 최초 시험이 끝난 뒤에는 `--install-grader`를 빼고 같은 조건으로 다시 측정하세요. 실패한 경우 터미널의 마지막 단계와 `report.json`에 남은 안내를 확인합니다.

## 무엇을 측정했나요?

각 시험에 모의 학생 20명이 참여했습니다. 실습 자료 다운로드, 첫 제출과 재제출, 포털 점수 조회 40건, 이전 점수 대조, 피드백 확인, 저장한 최신 답안 복원과 로그아웃을 확인했습니다. 10명의 점수가 올랐고 10명은 내려갔습니다. 같은 제출 요청을 8번 다시 보냈을 때 제출 건수는 늘지 않았습니다. 분반 정산에서 최신·최고 두 기준을 확인했습니다.

아래 시간은 제출 요청부터 학생 포털이 점수를 반환하기까지입니다. 각 셀은 **20명 중 19번째 / 마지막** 학생의 시간입니다. 학생별 결과를 조회하는 주기가 포함됩니다. 브라우저의 화면 표시 지연과 교내망은 포함되지 않습니다.

| 서버 판 | 작업자 | 첫 제출 | 재제출 |
|---|---:|---:|---:|
| 표준판 | 4개 | 29.625초 / 29.866초 | 32.263초 / 32.681초 |
| 표준판 | 8개 | 29.860초 / 30.047초 | 32.363초 / 32.567초 |
| Google 연동판 | 4개 | 29.328초 / 29.458초 | 31.826초 / 32.045초 |
| Google 연동판 | 8개 | 29.579초 / 29.823초 | 29.782초 / 29.947초 |

표준판은 두 조건 모두 일부 재제출에서 30초를 넘겼습니다. 이 시험의 최대 대기는 4개일 때 32.681초, 8개일 때 32.567초였습니다. 작업자 4개를 기본값으로 유지합니다. Google 연동판도 실제 외부 인증 없이 시험했습니다. 한 조건을 한 번씩 측정한 기록이므로 두 판의 성능 차이나 장비 증설 효과를 단정할 수 없습니다.

## 실습실 인수 전에 확인할 사항

- 실제 수업망에서 서로 다른 두 좌석을 선택합니다. 모의 학생으로 자료를 내려받고 공식 제출과 재제출을 진행합니다. 공개 전후에 최신 점수와 이전 최고점을 비교합니다.
- 로그아웃하고 자리를 바꾼 다음 이전 사람의 코드, 인증 정보, 다운로드 파일이 남아 있는지 확인합니다. 브라우저에서 내려받은 파일은 따로 정리합니다.
- 측정 목표를 넘기면 접수·채점·결과 조회 중 지연 구간을 먼저 봅니다. 같은 장비에서 다른 작업을 줄이고 여러 번 재측정하세요. 수강생 수가 많으면 제출을 나누거나 검증한 서버 용량에 맞춰 운영합니다.

이번 실측은 Apple Silicon 한 대의 네트워크 어댑터가 없는 Ubuntu 24.04.5 ARM64 가상 머신에서 실시했습니다. 가상 머신당 8 vCPU, 8 GiB를 배정하고 내부 루프백으로만 통신했습니다. CPU별·배포판별 서버와 채점기, 검사기, 의존성을 검증한 뒤 결과 HTML과 목록 해시만 추가로 갱신했습니다. 소스, 채점기, 각 판의 서버, 의존성 등 나머지 14개 ZIP 항목의 일치를 대조했습니다.

Ubuntu x86-64는 에뮬레이션에서 두 판의 ZIP 직접 실행과 압축 해제 후 파일 확인, 컨테이너 내 전체 시험 차단을 확인했습니다. 물리 PC에서의 동시 제출 성능을 측정하지 않았습니다. Google 계정 로그인, Classroom 동기화, 실제 학생 데이터, 학교 DNS 및 방화벽은 이번 시험 범위에 포함되지 않습니다.

## 개발팀 재현

이전 .31 통합 ZIP의 검증된 채점기와 의존성을 재사용합니다. .38의 서버 두 판과 실습 페이지 형식에 맞는 새 검사기를 조합합니다. 부하 시험 원본은 [측정 파일 네 개](../../scripts/distribution_inputs/classroom-4938/)에 있습니다. 이전 서버나 오래된 검사기를 넣으면 생성을 중단합니다.

```bash
set -eu
umask 077
q="$PWD/.cache/asgi-acceptance/bin/python"
dest=$(mktemp -d "$PWD/build/classroom-38.XXXXXX")
"$q" -IB scripts/build_publication_room.py \
  --source ../output/Autograde-Ubuntu-Field-R10.49.31.zip \
  --server ../output/Autograde-Python-Institution-R10.49.38/server \
  --output "$dest/field"
"$q" -IB scripts/build_teaching_demo.py --inputs ../output --output "$dest/demo"
"$q" -IB tests/isolated/check_ubuntu_room.py --folder "$dest/field" \
  --publication-screens "$dest/field-screens"
"$q" -IB tests/isolated/check_teaching_demo.py \
  "$dest/demo/Autograde-Python-Teaching-Demo" "$dest/demo-screens"
```

교수자 데모 빌드에는 승인한 Python 실습 HTML 1.5, Mac 성적 안내 1.7과 두 학생의 모의 엑셀이 필요합니다. 시험 환경에는 Python 3.12, Playwright와 Chrome이 있어야 합니다.

가상 머신을 다시 만들 때는 전용 Apple Silicon Mac과 Apple 개발 도구, 로컬 Docker 및 고정된 Ubuntu ARM64 원본이 필요합니다. Node.js 26.15.1 linux-arm64 압축 파일은 사전에 준비합니다. [준비 도구](../../tests/isolated/classroom_vm/prepare.sh)가 해시를 확인합니다. Ubuntu 패키지를 내려받는 빌드 단계에만 인터넷이 필요합니다. 모의 수업은 외부망에 연결되지 않습니다. VM 디스크와 보고서에 충분한 공간을 확보한 뒤 아래 명령을 **순서대로** 실행합니다.

```bash
vm=$(bash tests/isolated/classroom_vm/prepare.sh "$node_linux_arm64_tarball")
archive="$dest/field/Autograde-Ubuntu-Field-R10.49.38.zip"
expected=33a4181ea5376fef30a575846dd2a002071213d9fb9e61f15781ad6a13470931
bash tests/isolated/classroom_vm/run.sh "$vm" "$archive" "$expected" 4
bash tests/isolated/classroom_vm/run.sh "$vm" "$archive" "$expected" 8
```

각 실행에서 두 판을 순서대로 시험하고 보고서와 로그를 남깁니다. 재측정한 시간은 고정할 수 없습니다. [기관 설치·갱신 안내](python-publication-upgrade-checks.md)와 [배포 전 검토](python-bicycle-delivery-review.md)를 별도로 확인하세요.
