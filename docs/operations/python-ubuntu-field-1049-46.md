# Python 수업에서 20명이 동시에 제출하면 얼마나 걸릴까요? · R10.49.46

**교수자는 `RESULTS.html`에서 학생이 점수를 확인하기까지 걸린 시간을 봅니다.** 전산 담당자는 `START.html`에서 시험용 서버를 점검하고 같은 시험을 다시 할 수 있습니다. 두 파일은 `output/Autograde-Ubuntu-Field-R10.49.46` 폴더에 있습니다.

## 교수자가 확인할 결과

모의 학생 20명이 동시에 첫 풀이를 제출하고, 점수를 확인한 뒤 다시 제출했습니다. 표의 시간은 각 단계에서 가장 늦게 응답을 받은 학생 기준입니다. 접수 시간은 서버가 제출을 받은 시점까지, 점수 시간은 제출 요청부터 학생 포털에서 결과 조회에 성공할 때까지입니다. 두 수치에는 같은 시간이 포함되므로 더하지 않습니다.

| 서버 판 | 채점 작업자 | 첫 접수 | 첫 점수 | 재접수 | 재제출 점수 | 두 회차 30초 목표 |
|---|---:|---:|---:|---:|---:|---|
| 표준판 | 4개 | 1.723초 | 28.760초 | 1.849초 | 28.875초 | 충족 |
| Google 연동판 | 4개 | 1.554초 | 28.595초 | 1.836초 | 28.870초 | 충족 |
| 표준판 | 8개 | 2.057초 | 26.088초 | 1.622초 | 25.652초 | 충족 |
| Google 연동판 | 8개 | 2.251초 | 29.283초 | 1.966초 | 26.002초 | 충족 |

제출 160건 모두 점수 조회까지 완료했습니다. 8회 모두 최장 시간이 30초 이내였습니다. **학교 환경에서 같은 시간을 보장하지 않습니다.** 각 설정은 한 번씩 측정했습니다. 실제 교내망 지연, 브라우저가 화면을 그리는 시간, 학생 IDE로 제출하는 시간과 외부 Google 인증은 제외했습니다.

- [표준판 결과](evidence/python-ubuntu-field-46/results-1280.png)에서 작업자 수를 4개와 8개로 바꿔 봅니다. [Google 연동판 결과](evidence/python-ubuntu-field-46/google-320.png)도 같은 방식으로 확인합니다. 시험 중에는 Google 자격 증명을 등록하지 않았습니다.
- 학생 화면에서 제출 접수가 끝났다면 채점이 끝날 때까지 기다리면 됩니다. 모의 시험에서 동일 요청을 재전송한 32건은 추가 제출로 계산되지 않았습니다. 학생 20명의 이전 최고점과 수정본이 높은 경우 10명, 낮은 경우 10명을 각 시험에서 대조했습니다.
- 같은 환경의 [작업자 수 비교](evidence/python-ubuntu-field-46/compare-1280.png)에서 한 회차라도 목표를 초과하면 작업자 수, 장비 부하와 제출 시각을 조정한 뒤 다시 측정하세요. 작업자 수를 늘려도 대기시간이 짧아진다는 보장은 없습니다.

## 이전 버전과 함께 확인한 내용

같은 Mac에서 Ubuntu 24.04.5 LTS ARM64 가상 머신을 세 번 새로 부팅했습니다. VM마다 8 vCPU, 8 GiB, Python 3.12.3, Node.js 26.15.1과 게스트 내부 Docker 29.1.3을 사용했습니다. 각 부팅에서 표준판 다음에 Google 연동판을 설치했습니다. 표에서 R10.49.45는 이번에 동일한 계측 방식으로 다시 측정한 값입니다. [기존 발표 자료](python-ubuntu-field-1049-45.md)와는 다른 실행입니다.

| 작업자 4개 | R10.49.45 최장 점수 대기 | R10.49.46 최장 점수 대기 | 이전 대비 |
|---|---:|---:|---:|
| 표준판 첫 제출 | 28.755초 | 28.760초 | +0.005초 |
| 표준판 재제출 | 28.710초 | 28.875초 | +0.165초 |
| Google 연동판 첫 제출 | 28.766초 | 28.595초 | -0.171초 |
| Google 연동판 재제출 | 28.525초 | 28.870초 | +0.345초 |

서버가 접수한 시점부터 점수를 공개할 때까지는 포털의 조회 간격이 포함되지 않습니다. 20명을 빠른 순으로 정렬했을 때 19번째 값인 95백분위수로 이 구간을 비교했습니다.

| 작업자 4개 | R10.49.45 접수 → 공개 | R10.49.46 접수 → 공개 | 단축 시간 |
|---|---:|---:|---:|
| 표준판 첫 제출 | 26.324초 | 25.371초 | 0.953초 |
| 표준판 재제출 | 25.853초 | 25.233초 | 0.620초 |
| Google 연동판 첫 제출 | 26.730초 | 25.596초 | 1.134초 |
| Google 연동판 재제출 | 25.616초 | 25.045초 | 0.571초 |

작업자 4개에서 이 값은 네 조건 모두 감소했습니다. 반면 학생이 실제로 점수를 조회하기까지의 최장 시간은 세 조건에서 늘고 한 조건에서 줄었습니다. 채점 대기와 실행 시간, 포털이 결과를 다시 조회하는 간격을 구분해 보세요. 이 측정만으로 학생이 더 빨리 결과를 본다고 결론 내리기는 어렵습니다.

Python 채점에서 테스트 하나마다 별도 컨테이너로 실행하는 구조를 유지합니다. Docker를 사용하는 경우 컨테이너 생성·시작·정리를 하나의 실행 요청으로 처리합니다. 같은 학생의 첫 점수와 재제출 점수 비교, 앞 학생의 저장본 접근 거부, 채점 피드백, 성적 내보내기와 로그아웃도 확인했습니다. [계측 자료](evidence/python-ubuntu-field-46/vm.json) 및 [R10.49.46 원본 네 건](../../scripts/distribution_inputs/classroom-4946)에서 시험 조건과 시간 분포를 확인할 수 있습니다.

[교수자 5분 수업](python-fast-class.md)에서 학생별 풀이와 재제출 과정을 보여 줍니다. 모의 수업 종료 후에도 수업을 유지해야 한다면 [기관 설치 절차](python-fast-setup.md)를 따릅니다.

## 전산 담당자용 절차

1. **교수자·전산 담당자 전용** ZIP에 학생에게 공개하지 않는 정답과 채점 자료가 포함되어 있습니다. 학생에게는 시험 분반의 수강 링크를 전달합니다. 기존 서버와 분리된 시험용 Ubuntu 24.04 x86-64 또는 ARM64 PC를 준비합니다.
2. 일반 담당자 계정에서 Python 3.12와 venv, Node.js 24.15 이상 24.x 또는 26.x, npm, Git, OpenSSL, Nginx, unzip, 로컬 Docker와 containerd 이미지 저장소가 필요합니다. 포트 18080~18082를 비워 두세요. 학생에게 Docker 실행 권한을 주지 않습니다.
3. 이 평가판에는 배포자 서명이 없습니다. 아래 지문을 기관이 별도 경로로 받은 정보와 대조하세요. [시작 화면](evidence/python-ubuntu-field-46/start-1280.png)에서 **표준판 → 파일 확인** 명령을 복사하거나 ZIP이 있는 폴더에서 다음 명령을 실행합니다.

```bash
echo '63de301b78e5e848bcb7f7572302a3e9486339fed56b929073eba26cb1c2ceb4 *Autograde-Ubuntu-Field-R10.49.46.zip' | sha256sum -c - &&
  python3.12 -ISB Autograde-Ubuntu-Field-R10.49.46.zip --edition standard
```

4. **모의 수업 실행**에서 작업자 수를 고르고 처음 사용하는 장비라면 **채점 이미지 등록**을 선택합니다. 실행 명령을 복사해 같은 폴더에서 실행합니다. **장비 점검 통과** 이후에도 모의 학생의 제출과 채점이 진행됩니다. **모의 수업 통과**와 결과 폴더가 표시될 때까지 기다립니다.
5. 홈 폴더에 만들어진 `autograde-test-46-…`의 `RESULT.html`을 엽니다. `START.html`에서는 해당 폴더의 `report.json`과 같은 판·같은 CPU에서 작업자 수만 바꿔 받은 다른 결과를 불러와 비교할 수 있습니다. 종료 시 임시 수업과 계정은 삭제되며 등록된 Docker 이미지와 시험 보고서는 남습니다.
6. [두 좌석 점검](evidence/python-ubuntu-field-46/field-1280-light.png)은 별도 설치한 기관 평가판의 시험 분반에서 진행합니다. 학생 A·B의 저장본과 좌석 교대, 60점에서 100점으로 재제출, 미제출 학생의 빈칸, 과제별 공개 범위, 백업 기준과 빈 대체 서버 복원을 확인합니다. 이 기록은 교수자와 담당자가 직접 확인하는 항목입니다.

## 검증 근거와 개발팀 재현

- [관련 단위시험](evidence/python-ubuntu-field-46/tests.txt) 214건을 통과했습니다. 과거판 재조립, 다른 버전이나 혼합된 시험 결과 거부, 이전 채점기와 새 채점기의 구분, 임시 계측 데이터 집계를 포함합니다.
- [배포 전후 파일 대조](evidence/python-ubuntu-field-46/handoff.json)에서 현장 시험에 사용한 최초 ZIP과 측정 기록을 포함한 최종 ZIP의 실행 진입점, CPU별 묶음, 오프라인 의존성과 두 CPU용 안내 파일을 대조했습니다. [공통 소스 425개 복원과 재빌드](evidence/python-ubuntu-field-46/rebuild.json)에서는 두 서버 압축 파일과 Python wheel이 일치했습니다. Next.js 빌드와 교수자·학생 경로 존재를 확인했고 생성된 웹 자산은 바이트 단위로 비교하지 않았습니다.
- [오프라인 Chrome 확인](evidence/python-ubuntu-field-46/browser.json)과 [결과 비교 화면 검사](evidence/python-ubuntu-field-46/results.json)는 ZIP 실행과 압축 해제 방식, 밝은·어두운 테마, 너비 320px와 1280px, 잘못된 기록 거부와 인쇄를 다룹니다.
- [Ubuntu amd64 확인](evidence/python-ubuntu-field-46/amd64.json)은 Apple Silicon Mac에서 에뮬레이션한 Ubuntu 24.04의 시험입니다. 두 판의 ZIP 직접 실행과 압축 해제 경로, 잘못된 의존성 거부를 확인합니다. 실제 x86-64 PC에서의 동시 채점이나 교내망 수업 결과로 해석하지 마세요.

저장소 루트에서 테스트 의존성을 설치한 Python 3.12와 Chrome을 사용합니다. `.45` ZIP에서는 검증된 CPU별 채점 이미지와 의존성 캐시만 가져옵니다. 실제 서버 소스·실행 파일은 `.46`입니다.

```bash
set -eu
umask 077
out=$(cd ../output && pwd -P)
mkdir -p build
work=$(mktemp -d "$PWD/build/room46.XXXXXXXX")
kit=Autograde-Ubuntu-Field-R10.49.46
records="$PWD/scripts/distribution_inputs/classroom-4946"
python3.12 -IB scripts/build_fast_classroom_room.py \
  --source "$out/Autograde-Ubuntu-Field-R10.49.45/Autograde-Ubuntu-Field-R10.49.45.zip" \
  --server "$out/Autograde-Python-Institution-R10.49.46/server" \
  --output "$work/$kit" --records "$records/workers4" --records "$records/workers8"
diff -rq "$out/$kit" "$work/$kit"
python3.12 -IB tests/isolated/check_field_desk.py --folder "$work/$kit" --target 46 --screens "$work/desk"
python3.12 -IB tests/isolated/check_quiz_results.py "$work/$kit" "$work/results"
python3.12 -IB tests/isolated/check_draft_trial_link.py --folder "$work/$kit" --target 46 \
  --records "$records/workers4" --eight "$records/workers8" --screens "$work/compare"
```

새로 측정하는 경우에는 기존의 `--records` 두 개를 `--bootstrap`으로 바꾸고 새 출력 폴더를 지정합니다. 실습실 결과는 `START.html`에 불러와 확인합니다. 사용자가 직접 측정한 결과와 개발팀의 고정된 시험 기록은 별도로 유지됩니다.

## 채점 대기와 실행 시간 분리하기

기관용 ZIP의 실행 코드를 바꾸지 않고 개발용 가상 머신에서만 Docker 이벤트를 기록했습니다. [계측 도구](../../tests/isolated/classroom_vm/observe.py)가 만드는 시험용 스크립트는 컨테이너 생성, 시작, 종료, 삭제 시각만 집계합니다. 로컬 가상 머신 원본 로그에는 임시 컨테이너 식별자도 포함되므로 원본을 공유하지 마세요. 저장소에는 식별자를 제외한 시간 분포와 익명 모의 수업 결과만 남깁니다.

아래 절차는 Apple Silicon Mac에서 수행합니다. 로컬 Docker와 [가상 머신 준비 스크립트](../../tests/isolated/classroom_vm/prepare.sh)의 의존성, Linux ARM64용 Node.js 26.15.1 원본이 필요합니다. 준비 시에는 Ubuntu 패키지를 다운로드합니다. 시험 중 게스트에서는 인터넷과 호스트 Docker 소켓, 공유 폴더를 사용하지 않습니다. 임시 VM 디스크와 부팅별 작업 공간이 필요합니다. 실습실에서 학생이 실행할 절차는 아닙니다.

위의 재현 명령을 실행한 셸에서 아래 작업을 이어갑니다. 측정에 사용한 두 SHA-256은 당시의 ZIP에만 적용됩니다. 새로 준비한 VM의 Ubuntu 패키지나 Docker 환경이 바뀌었다면 조건을 기록하고 다시 기준을 정하세요. 계측 도구는 당시와 조건이 다르면 결과 합산을 중단할 수 있습니다.

```bash
read -r -p 'Linux ARM64 Node.js 26.15.1 원본 tar.gz의 절대 경로를 입력하세요. ' node_tar
observer=tests/isolated/classroom_vm/observe.py
python3.12 -ISB "$observer" --prepare "$work/observed"
tools="$work/observed/classroom_vm"
vm=$(bash "$tools/prepare.sh" "$node_tar" "$work")
prior=Autograde-Ubuntu-Field-R10.49.45
old_zip="$out/$prior/$prior.zip"
trial_zip="$work/initial/$kit.zip"
python3.12 -IB scripts/build_fast_classroom_room.py --source "$old_zip" \
  --server "$out/Autograde-Python-Institution-R10.49.46/server" --output "$work/initial" --bootstrap
old_sha=3fe85df605c0f68b5873d4c62bf7b4a6350fd7dbb8d6a6e9db0eb497fd47bf37
trial_sha=1e290ca6ab17381f7fa5769d34afab264b7758e639a520d87730d881b6730ff2
bash "$tools/run.sh" "$vm" "$old_zip" "$old_sha" 4 | tee "$work/stock.log"
bash "$tools/run.sh" "$vm" "$trial_zip" "$trial_sha" 4 | tee "$work/four.log"
bash "$tools/run.sh" "$vm" "$trial_zip" "$trial_sha" 8 | tee "$work/eight.log"
python3.12 -ISB "$observer" --summarize \
  "$(sed -n '1s/^QA results: //p' "$work/stock.log")" \
  "$(sed -n '1s/^QA results: //p' "$work/four.log")" \
  "$(sed -n '1s/^QA results: //p' "$work/eight.log")" > "$work/summary.json"
```

`summary.json`의 `phases`는 20명 집단의 첫 제출과 재제출에 해당합니다. `events`에는 장비 점검과 개별 기능 시험 중 발생한 컨테이너 기록도 포함됩니다. 컨테이너 수를 학생 수나 제출 건수로 해석하지 마세요. 시간 요약은 이번 시험의 버전과 조건에 묶여 있으므로 운영 서버의 보장 수치로 사용할 수 없습니다.
