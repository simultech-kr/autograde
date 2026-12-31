# Ubuntu 24.04 ARM64 설치와 학생 점수 확인 · R10.49.59

[신규 설치·복원](assets/refresh-linux59/install/verified.json) · [갱신·복귀](assets/refresh-linux59/update/verified.json) · [40명 수업](assets/refresh-linux59/capacity40/verified.json) · [전체 기록 지문](assets/refresh-linux59/SHA256SUMS)

2026년 12월 27일에 Ubuntu 24.04.5 LTS 가상 장비 세 대에서 표준판과 Google 연동판을 확인했다. 설치, 갱신, 40명 수업에 각각 별도 장비를 썼다. 각 장비는 CPU 8개·메모리 8 GiB로 구성했고, 같은 Apple Silicon Mac에서 일부 시간대에 함께 실행했다. 외부 통신을 끊고 합성 학생, 실제 배포 ZIP, Nginx HTTPS, Docker 채점 작업자 네 개를 사용했다.

**적용 범위**는 기관 내부 평가다. 실제 학생 PC, 브라우저의 화면 표시 시간, 물리 x86 서버, 학교망, 기관 인증서, 외부 Google 계정 로그인은 이번 Ubuntu 확인 범위에서 제외했다. 학교별 수용 인원을 결정할 때는 해당 학교의 서버와 실제 과제로 다시 측정한다.

## 설치·운영 결과

| 시험 경로 | 표준판 | Google 연동판 | 판정기가 거절한 잘못된 기록 |
| --- | ---: | ---: | ---: |
| .59 신규 설치 → 백업 → 같은 경로에 복원 | [395.8초](assets/refresh-linux59/install/standard.json) | [485.6초](assets/refresh-linux59/install/google.json) | [78건](assets/refresh-linux59/install/negative.json) |
| .58 운영 → .59 갱신 → .58 복귀 | [309.4초](assets/refresh-linux59/update/standard.json) | [353.6초](assets/refresh-linux59/update/google.json) | [86건](assets/refresh-linux59/update/negative.json) |
| .59 신규 설치 → 40명 제출·재제출 → 내보내기·로그아웃 | [387.3초](assets/refresh-linux59/capacity40/standard.json) | [301.5초](assets/refresh-linux59/capacity40/google.json) | [58건](assets/refresh-linux59/capacity40/negative.json) |

표의 시간은 각 판에서 시험 절차 전체를 수행한 시간이다. 마지막 열은 권한, 점수, 종료 여부나 지연 측정값을 임의로 바꾼 사본과 불완전한 종료 기록 등을 대조한 횟수다.

| 담당자 | 확인한 결과 |
| --- | --- |
| 관리자 | 운영 현황 조회는 관리자 200, 일반 교수자 403, 익명·로그아웃 후 401이었다. 조회로 로그인 만료 시간이 연장되지 않았고 대기 작업이 없을 때 운영 현황에 ‘대기 없음’이 표시됐다. |
| 교수자 | 수업 개설과 과제 등록, 학생별 PDF 배포, 학기 성적 CSV와 제출물 ZIP 내보내기를 확인했다. 한 학생의 재제출을 신규 제출자로 중복 집계하지 않았다. |
| 학생 | 60점과 100점의 제출 이력을 복원하고 .59 갱신 직후 최신 100점·이전 최고 60점을 확인했다. 60점으로 다시 제출하고 .58로 복귀한 뒤 최신 60점·이전 최고 100점이 남았다. |
| 설치 담당자 | 설치 경로 교체 중 프로세스가 종료된 경우와 CSS 파일이 누락된 경우에 이전 버전으로 복구했다. .59 운영 도구가 .58의 설치 묶음을 거절했다. .58로 복귀한 후 기존 점수 화면과 제출물 세 건을 확인했다. |

시험용 인증서의 유효기간이 짧아 관리자 점검의 외부 접속 항목은 `warning`이었다. 나머지 여섯 항목은 모두 `ok`였다. 기관 운영 전에는 실제 서비스 주소에서 인증서 체인과 만료일을 다시 확인한다.

## 점수 공개 후 학생이 응답을 받기까지

**공개 후 점수 응답은 최장 3.039초, 제출 요청부터 점수 응답까지는 최장 123.170초였다.** 두 판의 160건 중 59건은 서버에서 점수를 공개하기까지 60초 이상 걸렸다. 수업 중 점수 확인이 늦어지면 먼저 채점 대기 건수와 작업자 상태를 확인한다.

각 판에서 합성 학생 40명이 같은 실습을 제출한 뒤 한 번 더 제출했다. 20명은 점수가 올랐고 20명은 내려갔다. 재제출 후 학생 40명 모두의 현재 점수와 이전 최고점을 대조했고, 자기 코드 복원과 로그아웃을 확인했다.

| 판과 회차 | 접수 p95 | 공개 p95 | 확인 p95 | 최장 확인 | 최대 대기 건수 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 표준판 · 첫 제출 | 3.183초 | 98.080초 | 101.240초 | 102.473초 | 36건 |
| 표준판 · 재제출 | 3.820초 | 118.146초 | 121.898초 | 123.170초 | 36건 |
| Google 연동판 · 첫 제출 | 3.949초 | 80.513초 | 85.005초 | 85.360초 | 36건 |
| Google 연동판 · 재제출 | 2.378초 | 55.185초 | 58.422초 | 59.655초 | 36건 |

| 판 · 80건씩 | 공개 후 응답 p95 | 최장 공개 후 응답 | 공개까지 60초 이상 | 해당 건의 공개 후 응답 p95 |
| --- | ---: | ---: | ---: | ---: |
| 표준판 | 0.984초 | 3.021초 | 40건 | 0.984초 |
| Google 연동판 | 0.977초 | 3.039초 | 19건 | 0.918초 |

- **접수**는 제출 요청부터 접수 응답까지, **공개**는 서버 접수 시각부터 점수 공개 시각까지, **확인**은 제출 요청부터 최신 점수가 담긴 첫 HTTPS 응답까지의 시간이다. p95는 측정값의 95%가 그 시간 안에 들어온다는 뜻이다.
- **공개 후 응답**은 각 제출의 서버 공개 시각과 그 점수를 처음 받은 시각의 차이를 직접 측정했다. 접수와 확인의 p95를 빼서 추정하지 않았다. 학생 PC의 렌더링 시간은 포함되지 않는다.
- 두 판 모두 설치된 TypeScript의 조회 대기 시간을 72가지 입력으로 대조했다. 자동 공개 설정에서 서버 접수 후 120초 미만이면 채점 중인 제출은 1초, 대기 중인 제출은 3초 간격을 쓴다. 120초 이상이거나 교수자 공개를 기다릴 때는 15초 간격이다. 각 요청에서 제출 ID, 코드 버전, 이전 최고점을 대조했다.
- 점수 조회 요청은 표준판 2,208회, Google 연동판 1,501회였다. 서버 접수 후 60초가 지난 시점에 다음 조회를 예약한 횟수는 각각 626회와 124회였다. 두 판 모두 요청 제한 또는 서버 혼잡에 따른 재시도는 없었다. 서버 접수 후 채점 시작까지 대기 시간의 p95는 네 회차 중 최대 107.914초였다.
- [이전 시험](operations-linux-58.md)은 공개 후 응답을 별도로 측정하지 않았다. 두 시험의 실행 조건도 달라 버전별 성능 변화율로 비교할 수 없다.

## 재현 절차

개인·운영 서버와 분리된 Apple Silicon 시험 장비에서 일반 사용자 권한으로 진행한다. Python 3.12, Apple 개발 도구, APFS 작업 공간, Linux 컨테이너를 실행하는 로컬 Docker가 필요하다. [시험 이미지 준비](../../tests/isolated/classroom_vm/prepare.sh) 중에는 Ubuntu 저장소가 필요하며, 이후 가상 장비는 루프백만 사용한다. 아래 명령은 디스크 사용량을 줄이기 위해 세 시험을 순서대로 진행한다.

1. 저장소 루트에서 `OUT`을 배포 자료의 상위 폴더로, `NODE`를 원본 `node-v26.15.1-linux-arm64.tar.gz` 파일로 지정한다. 절대 경로를 사용한다.
2. `OUT` 아래에 .58과 .59의 Ubuntu ARM64 Server ZIP 두 판씩, .59 Portal-Update ZIP, .46 Ubuntu Field ZIP을 기존 폴더 구조대로 둔다. Field는 시험용 Python 의존성과 채점 이미지에만 사용한다.
3. 새 시험 디렉터리에서 다음 명령을 실행한다. [검사기](../../tests/isolated/classroom_vm/first_class.py)는 각 버전의 입력·기동 로그·결과 디스크와 종료 상태를 대조한다.

```sh
set -eu
umask 077
: "${OUT:?배포 자료 폴더를 지정하세요}"
: "${NODE:?Linux ARM64 Node.js 26.15.1 압축 파일을 지정하세요}"
vm="$PWD/tests/isolated/classroom_vm"
mkdir -p build
d="$(mktemp -d "$PWD/build/ubuntu-refresh59.XXXXXX")"
printf '%s\n' "$d"
python3.12 -ISB "$vm/practice/prepare.py" arm64 "$d/base" --node "$NODE"
for mode in install update capacity40; do
  python3.12 -ISB "$vm/first_class.py" "$mode" "$d/base" "$d/$mode" --release 59 --media "$OUT"
  python3.12 -ISB "$vm/first_class.py" "$mode" "$d/base" "$d/$mode" --release 59 --media "$OUT" --verify
  python3.12 -ISB "$vm/first_class_negative.py" "$mode" "$d/$mode" --release 59 --output "$d/$mode/negative.json"
done
```

ARM64 기동 로그에 `Module rtc-pl031 not found`가 보이면 [기동 스크립트](../../tests/isolated/classroom_vm/ag-init)에서 기록한 UTC 시각부터 확인한다. 시험 장비는 별도 모듈을 불러오지 못해도 시스템 시계 또는 호스트가 전달한 시각을 사용할 수 있다. 시각이 잘못된 경우 인증서와 로그인 만료 시간 측정을 중단한다.

모든 시험을 마친 뒤 가상 디스크가 필요 없으면 이번에 생성한 `$d/base`만 정리한다. 복제 디스크와 입력 묶음은 정상 완료 후 자동으로 정리된다. 가상 디스크, 원시 결과, 기동 로그는 공개 자료에 넣지 않는다. 이번 40명 시험에서는 장비 기동 후 호스트 검사기에 공개 후 응답 검증을 추가해, 실행을 마친 장비의 원본 결과로 보고서를 다시 생성했다. 이 경우 같은 시험 명령에 `--recover-reports`를 붙여 입력·원본·기존 기록을 대조하고 누락된 보고서만 생성한 뒤 `--verify`를 실행한다. 이 절차에서는 자동 정리가 실행되지 않으므로 확인이 끝나면 해당 시험의 복제 디스크와 입력 묶음을 정리한다.

### 배포 자료와 공개 기록만 재검사

저장소의 테스트 의존성과 pytest가 설치된 Python 3.12 환경에서 실행한다. 위의 `OUT`이 있어야 실제 배포 ZIP으로 입력 자료 61개·65개·65개의 지문까지 검사한다.

```sh
(cd docs/testing/assets/refresh-linux59 && shasum -a 256 -c SHA256SUMS)
AUTOGRADE_SOURCE_TEST_KITS="$OUT" PYTHONPATH="$PWD:$PWD/src" \
  python -B -m pytest -q --tb=short tests/isolated/test_ubuntu_refresh_release.py
```
