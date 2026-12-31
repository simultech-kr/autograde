# Ubuntu 수업 전 점검 결과 · R10.49.62

[실습실 담당자 실행 절차](../operations/ubuntu-station-62.md) · [허용 시간 설정과 결과 비교](../operations/classroom-timing-62.md) · [실제 수업 서버 설치](../operations/classroom-62.md) · [Windows·WSL2 좌석 교대](windows-classroom-acceptance.md)

**점수 120건이 모두 일치했습니다. 40명 시험에서는 예시로 정한 P95 45초를 두 회차 모두 초과했습니다.** 학생이 제출을 누른 뒤 해당 점수 응답을 처음 받기까지 측정했습니다. 실제 학교와 합의한 기준이나 성능 보장 수치는 없습니다.

| 모의 수업 | 첫 제출 P95 / 최장 | 재제출 P95 / 최장 | 예시 기준과 비교 |
| --- | ---: | ---: | --- |
| 표준판 20명 | 27.990초 / 29.106초 | 27.787초 / 27.916초 | [모두 이내](assets/station80/standard-review.html) |
| Google 연동판 40명 | 56.384초 / 56.505초 | 53.695초 / 53.945초 | [P95 각각 11.384초, 8.695초 초과](assets/station80/google-review.html) |

최장 허용 시간 예시는 60초입니다. 20명과 40명 모두 최장 기준은 충족했습니다. **두 시험은 수강 인원과 설치판이 함께 달라 로그인 방식의 성능 비교에 사용할 수 없습니다.** Google 연동판은 로컬 설정만 확인했습니다.

## 시간이 걸린 구간

단위는 초입니다. 각 구간의 P95에 해당하는 학생은 서로 다를 수 있습니다. 열별 값을 더하지 마세요.

| 시험 | 회차 | 제출 요청 → 접수 | 접수 → 채점 시작 | 채점 처리 | 접수 → 공개 |
| --- | --- | ---: | ---: | ---: | ---: |
| [20명](assets/station80-arm/standard-load/RESULT.html) | 첫 제출 | 1.952 | 20.481 | 5.783 | 26.030 |
| 20명 | 재제출 | 1.749 | 20.516 | 5.540 | 25.432 |
| [40명](assets/station80-arm/google-load/RESULT.html) | 첫 제출 | 2.331 | 48.356 | 5.769 | 53.661 |
| 40명 | 재제출 | 2.655 | 45.453 | 5.427 | 50.376 |

채점 작업자는 4개였습니다. 40명 시험의 대기열은 최대 36건이었고 공개 후 포털 점수 응답까지는 P95 0.934초였습니다. 우선 [작업자와 장비 여유](../operations/python-grading-slots.md)를 점검하세요. 포털 새로고침 간격을 줄여도 채점이 시작되기 전의 대기 시간은 바뀌지 않습니다.

각 수업에서 절반의 점수가 오르고 나머지 절반의 점수가 내렸습니다. 60명 모두 이전 점수와 재제출 결과를 검증했습니다. 웹 재요청 대조는 8건과 16건이었고 HTTP 429와 서버 혼잡 재시도는 없었습니다. [20명 집계](assets/station80-arm/standard-load/receipt.json) · [40명 집계](assets/station80-arm/google-load/receipt.json)

## 작업자 4개와 8개 비교

**작업자 8개로는 40명 수업의 예시 목표를 충족하지 못했습니다.** 설치판과 인원수를 같게 맞추고 실행 순서를 바꿔도 두 회차 모두 같은 경향이 나타났습니다. 수업용 점검 도구의 작업자 수는 4개로 유지합니다.

Ubuntu ARM64 가상 머신 하나에 8 vCPU와 8GiB를 배정했습니다. Google 연동판의 합성 학생 40명이 매번 첫 제출과 재제출을 했습니다. 각 시험은 새 설치로 시작하며 개발용 시험 설정에서 작업자 수만 변경했습니다. 실제 동시 채점 상한과 실행 피크가 각각 4와 8인지 확인했습니다. 아래 각 칸은 **첫 제출 / 재제출** P95이며 단위는 초입니다.

| 순번 | 작업자 | 접수부터 채점 시작 | 채점 처리 | 학생 요청부터 점수 확인 |
| --- | ---: | ---: | ---: | ---: |
| [1](assets/worker-count80-arm/01-w4.json) | 4 | 47.693 / 46.135 | 5.850 / 5.499 | 55.498 / 54.973 |
| [2](assets/worker-count80-arm/02-w8.json) | 8 | 37.875 / 38.067 | 9.896 / 10.334 | 50.311 / 51.306 |
| [3](assets/worker-count80-arm/03-w8.json) | 8 | 35.449 / 37.527 | 9.604 / 9.888 | 48.197 / 49.998 |
| [4](assets/worker-count80-arm/04-w4.json) | 4 | 47.153 / 45.854 | 5.879 / 5.435 | 55.474 / 54.661 |

네 번의 시험에서 320건의 점수가 일치했고 HTTP 429나 혼잡으로 인한 재시도, 메모리 부족으로 인한 강제 종료는 없었습니다. [두 실행의 P95 중앙값](assets/station80/worker-comparison.json)을 비교하면 작업자 8개에서 첫 제출은 6.232초, 재제출은 4.165초 빨랐습니다. 대기 시간이 줄어든 만큼 개별 채점도 빨라지지는 않았습니다.

자원 기록은 설치까지 포함한 전체 실행 구간입니다. 첫 시험에서만 채점 이미지를 새로 등록했습니다. 평균 CPU 사용 비율은 10.893~11.834%, 입출력 대기 비율은 14.797~15.751%였습니다. 이 수치만으로 병목 구간을 확정할 수 없습니다. 실제 학교 서버에서는 동시 제출 구간의 저장장치 대기와 컨테이너 시작 시간을 따로 측정하고, 합의한 기준에 미달하면 먼저 제출 시점을 분산하세요. [재검사 결과](assets/worker-count80-arm/vm.json) · [원본 지문](assets/worker-count80-arm/SHA256SUMS)

## 채점 컨테이너 저장 위치 비교

아래는 저장 위치 변경의 효과를 확인한 초기 실험입니다. 이후 [전용 도구와 서비스를 사용한 새 시험](engine-62.md)에서는 원본 설치 ZIP에서 다시 준비하고, 중지 후 임시 영역이 사라지는 과정도 확인했습니다. 두 시험은 서로 다른 실행입니다.

**이 가상 머신에서는 40명이 동시에 제출할 때 컨테이너 저장 위치가 대기 시간에 큰 영향을 주었습니다.** 디스크를 사용한 두 번 모두 첫 제출과 재제출에서 P95 45초를 초과했습니다. 메모리 파일 시스템을 사용한 두 번은 각 회차의 마지막 학생까지 10초 이내였습니다. 시험 장비에서 원인을 좁히기 위한 결과입니다. 현장 점검 도구와 운영 서버의 설정은 유지했습니다.

동일한 Ubuntu 24.04 ARM64 가상 머신에 8 vCPU, 8GiB를 배정했습니다. Google 연동판, 작업자 8개, 합성 학생 40명과 채점 이미지를 고정했습니다. 매번 빈 Docker 엔진에 동일한 이미지를 등록한 뒤 제출을 측정했습니다. 바꾼 대상은 채점용 엔진의 이미지·레이어와 컨테이너 메타데이터가 놓이는 공간입니다. SQLite와 제출 원본은 계속 디스크에 두고 채점 컨테이너가 입력을 읽기 전용으로 받는지 확인했습니다.

단위는 초입니다. 한 칸에 **첫 제출 / 재제출** 순으로 표기했습니다. 결과 응답은 웹 요청부터 해당 점수가 담긴 HTTPS 응답을 처음 받을 때까지입니다. 화면 렌더링 시간은 포함하지 않습니다.

| 순번과 장치 확인 | 대기 P95 | 채점 P95 | 결과 응답 P95 | 마지막 결과 응답 |
| --- | ---: | ---: | ---: | ---: |
| [1. 디스크](assets/storage81-arm/01-disk.storage.json) | 42.193 / 40.562 | 13.870 / 11.583 | 54.921 / 53.102 | 56.687 / 54.434 |
| [2. 메모리](assets/storage81-arm/02-ram.storage.json) | 3.174 / 3.631 | 1.129 / 1.261 | 8.900 / 8.602 | 9.061 / 9.016 |
| [3. 메모리](assets/storage81-arm/03-ram.storage.json) | 3.493 / 2.976 | 1.065 / 1.084 | 8.365 / 6.885 | 8.902 / 7.071 |
| [4. 디스크](assets/storage81-arm/04-disk.storage.json) | 37.560 / 37.279 | 9.981 / 9.956 | 49.659 / 49.267 | 50.119 / 49.563 |

[두 실행의 P95 중앙값](assets/storage81-arm/comparison.json)은 첫 제출 52.290초 → 8.6325초, 재제출 51.1845초 → 7.7435초로 각각 83.49%, 84.87% 감소했습니다. 대기, 채점과 결과 응답의 P95는 서로 다른 학생의 값일 수 있어 더하지 않습니다. 포털 점수 320건, 이전 점수와 복원 후 최신 점수 각각 160건을 대조했습니다. HTTP 429나 혼잡 재시도, 메모리 부족에 따른 강제 종료는 없었습니다.

설치·채점·종료 전체 구간에서 두 번씩 관찰한 입출력 대기 비율의 중앙값은 15.71%에서 3.73%로, 가상 디스크 쓰기량의 중앙값은 2.93GB에서 1.62GB로 줄었습니다. 이 측정에는 같은 호스트의 다른 시험이 영향을 줄 수 있습니다. 1.5GiB의 `tmpfs`에 둔 자료는 종료 시 사라집니다. 종료 직전 사용량 약 199MiB는 최대 사용량이 아닙니다. 장시간 수업, 실물 디스크 성능, 정전 후 복구와 대상 장비의 메모리 한계는 아직 측정하지 않았습니다.

**다음 현장 시험**은 영구 저장장치에서 같은 조건으로 수행합니다. 접수, 대기, 채점, 점수 응답을 분리하고 부하 중 가용 메모리와 디스크 대기를 함께 기록합니다. 장치 변경 전후로 재부팅·채점 이미지 확인·저장본 복구·재제출 점수 대조까지 확인합니다. 기존 운영 장비의 Docker 데이터 경로나 학생 자료를 이동하지 마세요.

최초 시도에서는 감시 중이던 프로세스가 종료돼 마운트 정보 수집이 중단됐습니다. 해당 회차는 점수 비교에서 제외했습니다. 종료 중인 항목을 건너뛰고 다른 실행 중인 컨테이너에서 실제 장치를 확인하도록 수정한 뒤 네 번 전부 다시 실행했습니다. [검증 결과](assets/storage81-arm/vm.json) · [단위 시험 38건](assets/storage81-arm/unit.json) · [지문 17건](assets/storage81-arm/SHA256SUMS) · [정리 기록](assets/storage81-arm/storage.json)

### 채점 컨테이너 시작과 삭제

Ubuntu 24.04 ARM64 가상 머신에서 같은 Google 연동판의 합성 학생 40명이 두 차례 제출했습니다. 8 vCPU, 메모리 8GiB, 작업자 8개, 영구 ext4 저장소를 사용했습니다. **점수 응답 P95는 첫 제출 50.503초, 재제출 49.329초**로 예시 기준 45초를 모두 초과했습니다. 동시 제출 두 번을 끝냈을 때 남은 관리 대상 컨테이너는 없었습니다.

| 구간 | 첫 제출 P95 | 재제출 P95 |
| --- | ---: | ---: |
| 접수 | 3.467초 | 3.278초 |
| 채점 대기 | 37.517초 | 36.490초 |
| 채점 | 10.273초 | 9.846초 |
| 점수가 처음 보이기까지 | 50.503초 | 49.329초 |

[점수와 대기 시간](assets/lifecycle82-arm/capacity.json)은 포털 응답 80건, 이전 점수 40건, 복원 뒤 최신 점수 40건으로 확인했습니다. 혼잡·HTTP 429 재시도는 없었습니다. 한 번의 제출에서 입력 5건을 각기 다른 실행 공간으로 확인하므로 학생 채점은 400건입니다. 수업 준비 40건과 사후 과제 출제 검증 4건을 분리했습니다. 합계 444건 모두 생성 완료·시작·드라이버 성공 종료·삭제가 한 번씩 있었습니다. 첫 계측은 사후 검증 네 건을 구분하지 못해 제외했습니다. 분류 기준을 고치고 새 가상 장비에서 처음부터 다시 측정했습니다.

| 학생 채점 400건의 Docker 이벤트 구간 | 건당 평균 | P95 | 구간별 합산 시간 비중 |
| --- | ---: | ---: | ---: |
| 생성 완료 → 실행 시작 | 480ms | 639ms | 40.30% |
| 실행 시작 → 종료 | 280ms | 370ms | 23.52% |
| 종료 → 삭제 | 431ms | 608ms | 36.18% |

시작 대기와 종료 후 삭제에 컨테이너별 합산 시간의 **76.48%**가 걸렸습니다. 동시 실행 구간이 중복 집계되므로 학생의 대기 시간이 이 비율로 줄어든다고 추정할 수 없습니다. 생성 완료 이전과 삭제 이벤트 이후는 계산에서 제외했습니다. 실행 중에는 런타임과 제어 프로그램의 비용도 포함됩니다. 학생 간 컨테이너 재사용이나 삭제 생략은 적용하지 않았습니다.

같은 Mac에서 다른 가상 머신 시험도 실행했습니다. 실물 장비에서는 동일 과제의 점수·격리·삭제를 유지하고 저장장치별 대기와 처리 시간을 반복 비교하세요. [계측 요약](assets/lifecycle82-arm/summary.json) · [구간별 값](assets/lifecycle82-arm/durations.json) · [임시 디스크 정리](assets/lifecycle82-arm/storage.json)

```bash
evidence="$PWD/docs/testing/assets/lifecycle82-arm"
(cd "$evidence" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB tests/isolated/classroom_vm/practice/lifecycle82.py "$evidence" --summarize
```

## 새 설치와 복원

[시험 장비 웹 종료 진단](web-diagnosis-62.md)으로 최초 실행과 백업 복원 후의 종료 기록을 따로 확인할 수 있습니다.

외부망을 분리한 Ubuntu 24.04 ARM64 가상 머신에 소스 저장소를 전달하지 않고 실제 점검 도구와 통합 ZIP을 사용했습니다. 첫 사전 검사에서 채점 이미지 누락을 안내하고 멈췄습니다. 시험 장비에 이미지를 추가한 뒤 두 번째 판에서는 같은 이미지로 준비가 완료됐습니다.

- [표준판](assets/station80-arm/standard/RESULT.html)과 [Google 연동판](assets/station80-arm/google/RESULT.html) 각각에서 새 설치와 관리자 인증 앱 등록, 모의 분반, 공식 제출 60점 → 100점, 최종 백업을 확인했습니다.
- 복원 시 원본을 분리하고 같은 가상 장비에 다시 설치했습니다. 부적합한 복원 요청 7가지, 기존 IDE 세션, 개인별 PDF와 IDE 저장본을 확인했습니다. 재제출 시 **최신 60점 · 이전 최고 100점**이었습니다.
- 원본 결과 폴더 재사용과 HTML 변조를 거부했습니다. [게스트 기록](assets/station80-arm/arm64.json)과 [최종 점검 도구의 독립 재검사](assets/station80-arm/recheck.json)를 대조했습니다. 최초 호스트 판독기의 결과 크기 상수 참조를 수정한 뒤 보존한 원본을 재검사했습니다.
- 물리 장비 간 복구, 강의실 네트워크, 새 계정의 실제 Google 로그인, IDE 설치와 좌석 교대는 여기서 측정하지 않았습니다. [x86-64 설치 시험](classroom-62.md)은 이 점검 프로그램과 별도입니다.

## 검사 결과 다시 열기

1. [파일 선택 화면](assets/station80/guide-files.png)과 [작은 화면의 동시 제출 안내](assets/station80/guide-load.png)를 확인합니다. `START.html`에서 CPU와 설치판을 선택합니다. 데이터 수집이나 서버 호출은 없습니다.
2. [표준판 기준 예시](assets/station80/standard-plan.json) 또는 [Google 연동판 기준 예시](assets/station80/google-plan.json)를 선택합니다. 위 비교는 P95 45초·최장 60초를 적용한 개발 시험입니다. 기준 JSON과 지문은 시험 시점이나 담당자 신원을 증명하지 않습니다.
3. 원본 두 폴더와 기준을 같은 비교 도구로 다시 읽습니다. 아래는 저장해 둔 Google 연동판 결과를 대조하는 예입니다. `--check`는 파일을 수정하지 않습니다. **이 예제의 정상적인 종료값은 3**입니다. 점수·기록은 일치했으나 시간 기준을 초과했습니다.

```sh
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/station80"
source="$PWD/docs/testing/assets/station80-arm"
python3.12 -ISB "$media/Autograde-Station-Review-R10.49.62.pyz" compare \
  --plan "$proof/google-plan.json" \
  --plan-sha256 311fe281fcffa4eef865077d86317705697bc96362c0b5f0313027b7014fb114 \
  --rehearsal "$source/google" --capacity "$source/google-load" \
  --output "$proof/google-review.html" --check
```

[기준 이내 재검사](assets/station80/standard-check.json) · [시간 초과 재검사](assets/station80/google-check.json) · [화면·인쇄 검사](assets/station80/review-browser.json)

## 개발 환경에서 재현하기

Python 3.12, 비공개 배포 원본과 현재 소스, 실습실 도구용 고정 Node.js를 준비합니다. 모든 경로는 실제 경로를 사용합니다. 점검 도구와 기준 비교 도구는 일반 계정에서 실행하며 CPU별 설치판을 변경하지 않습니다. `--check`를 생략하면 새 경로에만 생성합니다.

```sh
media="$(cd ../output && pwd -P)"
station="$media/Autograde-Station-R10.49.62"
python3.12 -ISB scripts/build_station62.py --media "$media" --cpu both \
  --output "$station" --check
python3.12 -ISB scripts/build_station62_review.py --station "$station" \
  --output "$media/Autograde-Station-Review-R10.49.62.pyz" --check
python3.12 -ISB scripts/build_readiness62.py --media "$media" \
  --output "$media/Autograde-Ready-R10.49.62.pyz" --check
python3.12 -IB scripts/check_institution_release.py --release 62 --media "$media" \
  --compare-source --check-lab
```

`--check-lab`은 `--media` 아래의 `Autograde-Station-R10.49.62`, `Autograde-Station-Review-R10.49.62.pyz`, `Autograde-Windows-Field-R10.49.62`, [서버 점검 도구](readiness-62.md) `Autograde-Ready-R10.49.62.pyz`를 한 번에 검사합니다. 설치 파일과 사용자 자료는 실행하거나 수정하지 않습니다. Ubuntu 점검본만 따로 받았다면 `--check-lab`을 `--check-station "$station"`으로 바꿉니다. 교실 설치 ZIP도 대조하려면 [통합 ZIP 검사 절차](classroom-62.md)에서 `--check-classroom` 옵션을 함께 지정합니다.

전산 담당자용 도구는 독립된 두 CPU용 파일로 나뉩니다. x86-64 10,746,303바이트, ARM64 10,732,161바이트입니다. 모의 수업에 쓸 채점기를 통합 설치 ZIP에서 읽으므로 점검 도구에는 중복 보관하지 않습니다. 주소나 학생 데이터가 없는 시험에서도 비공개 채점 파일과 소스는 전산 담당자만 취급합니다. [발행 기록](assets/station80/delivery.json) · [비교 도구](assets/station80/review-tool.json) · [기관 전달 파일과 통합 검사](assets/server81/institution.json)

### 회귀시험과 자동 정리

개발용 Apple Silicon Mac에서는 위의 `--check-lab`에 `--lab-regression`과 새 결과 폴더를 지정합니다. Python 3.12 환경에 pytest를 설치하고 저장소의 `.cache/node-v26.13.0-darwin-arm64/bin/node`를 준비합니다. 가상 머신이나 실제 Windows 좌석은 기동하지 않습니다.

```sh
media="$(cd ../output && pwd -P)"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PATH"
run="$(mktemp -d "$PWD/build/lab62.XXXXXXXX")"
python3.12 -IB scripts/check_institution_release.py --release 62 --media "$media" \
  --compare-source --check-lab --lab-regression "$run/tests"
```

기존 명령으로도 설치, 동시 제출, 채점 작업자, 이전 버전, 운영 도구, 임시 채점 엔진, 대기열과 복구 순으로 진행합니다. 한 묶음이 통과하고 배포 원본을 다시 확인하면 그 묶음의 임시 파일을 지운 뒤 다음 검사를 시작합니다. `--media` 아래에 [전용 엔진](engine-62.md)의 배포 폴더가 있으면 첫 검사 전과 각 묶음을 정리하기 전에 구성과 지문을 대조합니다. [대기열 확인 프로그램](queue-62.md)도 같은 시점에 원본과 대조합니다. 프로그램이 제공된 경우 `queue_sha256`에 지문이 기록됩니다. Windows 실행기 검사 기록은 마지막까지 유지합니다.

성공하면 `tests/summary.json`의 `batches`에서 묶음별 시험 건수와 `scratch_removed`를 확인합니다. `temporary_file_bytes`는 이미 정리한 묶음의 일반 파일 크기와 마지막에 남은 기록 크기의 합계입니다. `largest_batch_bytes`는 개별 묶음 종료 시 일반 파일의 최대 합계입니다. 실행 중 최고 디스크 사용량이나 실제 여유 공간 변화와는 차이가 있습니다. 정리 전후의 볼륨 여유는 각 묶음의 `free_bytes_before_cleanup`과 `free_bytes_after_cleanup`에서 확인합니다. 측정할 수 없으면 `null`입니다. 다른 프로세스도 같은 볼륨을 사용할 수 있습니다.

시험 누락·오류나 원본 불일치가 생기면 현재 묶음의 `work-*/<묶음>/work-*/tests.log`와 `results.xml`, 상위 `work-*`의 `*.tap` 파일을 확인합니다. 앞서 끝낸 묶음의 `verified.json`과 `summary.json`도 남습니다. [실패 자료를 보존](../operations/build-storage.md)하고 새 결과 경로에서 다시 검사하세요. 전체 성공은 최상위 `tests/summary.json`으로만 확인합니다.

### 저장 위치 비교 재현

보관된 12개 원본 결과를 다시 집계할 때는 가상 머신이 필요 없습니다. Python 3.12 일반 계정에서 실행합니다.

```sh
vm=tests/isolated/classroom_vm/practice/storage81.py
python3.12 -ISB "$vm" "$PWD/docs/testing/assets/storage81-arm" --summarize
```

처음부터 시험하려면 아래 가상 머신 준비 조건을 확인하고 별도 Apple Silicon 개발 장비에서만 실행합니다. 메모리 파일 시스템과 Docker 엔진은 매번 새로 준비한 망 분리 게스트 안에서만 사용합니다. 기본 이미지와 복제본을 위한 여유 공간을 48GiB 이상 준비합니다.

```sh
set -e
media="$(cd ../output && pwd -P)"
run="$(mktemp -d "$PWD/build/storage62.XXXXXXXX")"
vm=tests/isolated/classroom_vm/practice/storage81.py
checker="$media/Autograde-Station-R10.49.62/arm64"
python3.12 -ISB "$vm" "$run/test" --media "$media" --checker "$checker" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
python3.12 -ISB "$vm" "$run/test/guest" --media "$media" --checker "$checker" --verify
```

### 가상 머신에서 실습 재현

Apple Silicon에서 다음과 같이 가상 머신을 준비합니다. ARM64용 Node.js 원본, Ubuntu 기반 자료 및 가상화 권한은 [가상 머신 준비 절차](../../tests/isolated/classroom_vm/FIRST_CLASS.md)를 따릅니다. 검증 후 관찰 기록은 남기고 해당 시험만을 위해 만든 가상 디스크를 회수합니다.

```sh
run="$(mktemp -d "$PWD/build/field62.XXXXXXXX")"
media="$(cd ../output && pwd -P)"
station="$media/Autograde-Station-R10.49.62"
vm=tests/isolated/classroom_vm/practice/station62.py
python3.12 -ISB "$vm" "$run/guest" --media "$media" --checker "$station/arm64" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
python3.12 -ISB "$vm" "$run/guest" --media "$media" --checker "$station/arm64" --verify
```

같은 준비 환경에서 작업자 수를 비교하려면 아래 개발 전용 시험을 사용합니다. `--verify`는 멈춘 가상 머신의 원본 기록을 다시 읽습니다. 결과가 맞으면 `observations`에서 4회 측정값을 집계합니다. 현장 점검 합격 기록과 별도로 관리합니다.

```sh
set -e
vm=tests/isolated/classroom_vm/practice/worker_count62.py
python3.12 -ISB "$vm" "$run/size" --media "$media" --checker "$station/arm64" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
python3.12 -ISB "$vm" "$run/size/guest" --media "$media" --checker "$station/arm64" --verify
python3.12 -ISB tests/isolated/classroom_vm/practice/worker_count62_review.py \
  "$run/size/guest/observations"
```

Chrome과 Python Playwright를 설치한 환경에서는 `python3.12 -IB tests/isolated/check_station62_guide.py --media "$media" --source "$station" --output "$run/guide"`로 실제 시작 화면을 검사합니다. [160개 화면·49개 명령 검사](assets/station80/guide.json)에서는 두 도구를 내려받아 지문을 확인했습니다. 명령 복사는 시험용 클립보드를 사용하고 셸 문법만 확인했습니다. [네 보고서의 112개 화면](assets/station80-arm/layout.json)은 가로 잘림과 외부 요청이 없었고 인쇄 시 각 1쪽이었습니다.

[서버 점검을 포함한 통합 회귀시험 831건](assets/server81/tests.json)은 Python 717건과 Windows·WSL2 관련 Node.js 114건입니다. 장비 시험과 [이전 회귀시험 695건](assets/station80/tests.json)은 합산하지 않습니다. [서버 점검 증빙](assets/server81/SHA256SUMS) · [배포 검증 지문](assets/station80/SHA256SUMS) · [ARM64 원본 지문](assets/station80-arm/SHA256SUMS)

[이전 중간 파일 정리 기록](assets/station80/storage.json)의 83,455,123,740바이트는 도구 제작·재시험과 두 ARM 가상 머신에서 정리한 파일 크기의 합입니다. 두 가상 머신 정리 구간에 관찰한 여유 공간 증가는 합계 25,964,310,528바이트입니다. [서버 점검 도구를 포함한 회귀시험](assets/server81/tests.json) 한 번의 정리량은 2,949,164,517바이트입니다. [최근 정리 내역](../operations/build-storage.md)에서 가상 디스크의 논리 크기와 실제 여유 공간을 구분해 확인할 수 있습니다.
