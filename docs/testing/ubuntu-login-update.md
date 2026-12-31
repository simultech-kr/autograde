# Ubuntu에서 수업 갱신과 채점 중 로그인 검증

2026년 12월 29일 한국 시간 · [기관 현장 점검표](../operations/ubuntu-login-update.md) · [갱신과 복귀 절차](../operations/login-update.md) · [Mac 시험 기록](login-update.md)

**표준판과 Google 연동판에서 각각 학생 40명이 재제출 채점 중 첫 요청으로 로그인했습니다.** 프로그램을 이전 버전으로 되돌린 후에도 각 수업의 제출 80건, 답안 원본, 최신 점수와 이전 최고점을 확인했습니다. 일반 학번과 비밀번호로 시험했습니다. 기관에서 실제 Google 로그인을 검증하는 단계가 남아 있습니다.

## 설치판별 실측 결과

[표준판 기록](assets/seat115/standard.json) · [Google 연동판 기록](assets/seat115/google.json) · [검사 파일 지문](assets/seat115/SHA256SUMS)

| 항목 | 표준판 | Google 연동판 |
| --- | ---: | ---: |
| 갱신 전 / 갱신 직후 / 복귀 후 로그인 성공 | 40 / 40 / 40 | 40 / 40 / 40 |
| 채점 중 추가 로그인 성공 / 재시도 | 40 / 0 | 40 / 0 |
| 채점 중 로그인 95백분위 | 4,239 ms | 4,241 ms |
| 최장 로그인 응답 | 4,491 ms | 4,502 ms |
| 추가 로그인 직전 미공개 / 그중 실행 중 | 40 / 2 | 40 / 2 |
| 추가 로그인 직후 미공개 / 그중 실행 중 | 38 / 2 | 38 / 2 |
| 갱신판 운영자 화면 누적 성공 / 나머지 응답 | 80 / 0 | 80 / 0 |
| 재제출 점수가 오른 학생 / 내려간 학생 | 20 / 20 | 20 / 20 |
| 본인 원본 다운로드 대조 / 타인 접근 거부 | 120 / 40 | 120 / 40 |
| 복귀 후 최종 백업에 포함된 접수 | 80 | 80 |

같은 40명이 네 단계에서 로그인했습니다. 단계마다 같은 학생의 접속을 다시 셉니다. 채점 중 측정은 각자 익명 세션과 폼을 준비한 뒤 40건의 HTTPS 로그인 요청을 함께 시작해 응답을 받는 시점까지입니다. 첫 화면을 여는 시간과 과제 채점 시간은 제외합니다. 95백분위는 오름차순으로 38번째 값입니다. 미공개에는 실행 중인 제출도 들어갑니다. 로그인 전후 두 시점의 값으로 채점 소요 시간이나 최대 처리량을 추정하지 않습니다.

## 시험 구성

- Apple Silicon Mac 한 대에서 Ubuntu 24.04 ARM64 가상 서버를 한 대씩 실행했습니다. 각 서버는 가상 CPU 8개, 메모리 8 GiB, Python 3.12.3, Node.js 26.15.1, 채점 작업자 2개를 사용했습니다. 합성 수업을 만들기 전의 빈 기본 이미지만 복제했고 서로 다른 부팅 ID를 확인했습니다.
- 기본 이미지 준비에는 패키지 저장소가 필요합니다. 이후 시험 서버는 루프백만 사용했습니다. 내부 주소와 Nginx HTTPS를 통해 과목별 Next.js 화면, 교수자·학생 포털과 채점 API를 세 번 대조했습니다. 실제 IDE 창은 열지 않고 학생별 API 클라이언트에서 제출했습니다.
- 설치 원본 `98d4db2c0858`에서 학생별 첫 제출을 끝낸 뒤 수업을 중지했습니다. 최신 백업을 대조하고 `d833beb51633`으로 갱신했습니다. 같은 판을 재적용하면 변경되지 않고, 오래된 백업으로는 전환할 수 없는지 확인했습니다.
- 각 학생의 점수가 60점에서 100점 또는 100점에서 60점으로 바뀌도록 다시 제출했습니다. 일부 제출 요청을 같은 키로 다시 보내도 접수 번호와 원본 지문이 같았습니다. 채점 중 웹에서 로그인한 후 기존 IDE 접속으로 계속 결과를 받았습니다. 교수자 계정의 운영 현황 접근은 거부되고 운영자에게만 로그인 집계가 보였습니다.
- 결과 공개가 끝난 다음 다시 중지하고 직전 프로그램으로 복귀했습니다. 전환마다 직전·직후의 설정과 DB 지문, 백업과 접수 건수를 확인했습니다. 점수가 내려간 학생도 포함해 교수자의 최신·최고점 내보내기를 대조했습니다. 시험 종료 뒤 남은 채점 컨테이너는 0개였습니다.

**도입 판단** · 각 판을 한 번씩 실행했습니다. 같은 Mac에서 다른 디스크 읽기 작업도 진행했습니다. 설치판 간 성능 차이, 실제 학교 네트워크나 물리 장비의 최대 수용 인원, Ubuntu x86-64와 외부 Google 계정, 공인 서명 및 인증은 이 시험에서 확인하지 않았습니다. 운영 시스템을 변경하지 않았습니다.

## 기록만 대조

개발 저장소 루트에서 일반 사용자로 실행합니다. 두 버전의 설치 ZIP, 갱신 도구와 Ubuntu 검사 도구를 보관한 폴더를 `media`로 지정합니다. 아래 명령은 원본 파일, 시험 코드 지문과 두 기록을 다시 대조합니다. 가상 서버를 만들거나 설치 파일을 풀지 않습니다.

```sh
set -eu
media=../output
tools=tests/isolated/classroom_vm
records=docs/testing/assets/seat115
report="$media/Autograde-Portal-Python-d833beb51633-Ubuntu.html"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
for edition in standard google
do
  python3.12 -ISB "$tools/check_ubuntu_login_update.py" --media "$media" \
    --edition "$edition" --verify "$records/$edition.json"
done
python3.12 -ISB "$tools/publish_ubuntu_login.py" --media "$media" \
  --standard "$records/standard.json" --google "$records/google.json" --verify "$report"
```

[PC 화면](assets/seat115/browser/report-1366.png) · [모바일 화면](assets/seat115/browser/report-390.png) · [화면 시험](assets/seat115/browser/summary.json) · [회귀시험](assets/seat115/regression.json)

오프라인 HTML에는 집계만 들어 있습니다. Chrome에서 자바스크립트와 통신을 끈 채 320~1,366px 여섯 너비로 밝은 테마와 어두운 테마를 확인했습니다. 인쇄 모드에서도 수업 보존 결과와 기관 확인 사항을 표시합니다. 파일 지문은 원본과 전달 기록의 일치 여부를 확인하는 수단입니다. 별도 출처 검증과 서명 절차는 필요합니다.

## 새 가상 서버로 재시험

[시험 장비 준비](ubuntu-operator.md#개발팀에서-재현할-때)와 같은 Apple Silicon 환경에서 실행합니다. `node`는 Linux ARM64 압축 파일의 실제 경로로 설정합니다. 재현용 명령은 하나의 기본 디스크로 두 판을 순차 시험합니다. 화면 검사는 Playwright와 Chrome을 사용할 수 있는 Python 환경에서 실행합니다.

```sh
set -eu
umask 077
media=../output
tools=tests/isolated/classroom_vm
node=/path/to/node-v26.15.1-linux-arm64.tar.gz
mkdir -p build
trial=$(mktemp -d "$PWD/build/login-update.XXXXXXXX")
python3.12 -ISB "$tools/check_ubuntu_login_update.py" --media "$media" \
  --edition both --node "$node" --output "$trial/check"
python3.12 -ISB "$tools/publish_ubuntu_login.py" --media "$media" \
  --standard "$trial/check/standard/update.json" --google "$trial/check/google/update.json" \
  --output "$trial/ubuntu.html"
python3.12 -IB "$tools/check_login_report_browser.py" --media "$media" \
  --standard "$trial/check/standard/update.json" --google "$trial/check/google/update.json" \
  --report "$trial/ubuntu.html" --output "$trial/screens"
```

## 시험 자료 처리

이번에는 표준판 시험이 끝나기 전에 합성 수업을 넣지 않은 기본 이미지만 APFS로 복제했습니다. Google 연동판 가상 서버는 표준판의 종료·결과 대조와 디스크 정리가 끝난 뒤 시작했습니다. 재시험 명령은 빈 기본 디스크를 한 번만 준비합니다. 첫 판의 기록이 바뀐 경우와 두 판의 부팅 ID가 같을 때 기본 디스크 정리를 중지하는 검사를 포함해 회귀시험 121건이 통과했습니다.

| 검사 | 정리 결과 |
| --- | --- |
| [표준판](assets/seat115/standard-cleanup.json) · [복제본](assets/seat115/standard-vm.json) | 시험 디스크와 입력 자료 34,692,070,342바이트 정리. 가상화 서비스가 열어 둔 준비 파일 10,669바이트 보존 |
| [Google 연동판](assets/seat115/google-cleanup.json) · [복제본](assets/seat115/google-vm.json) | 시험 디스크와 입력 자료 34,692,090,822바이트, 준비 파일 10,672바이트 정리 |
| [정리 합계](assets/seat115/storage.json) | 회귀시험 세 차례의 임시 파일 15,246,540바이트를 포함해 논리 크기 69,399,418,376바이트 정리 |

가상 디스크 안의 임시 파일과 하위 시험의 복제본은 합계에 두 번 더하지 않았습니다. 디스크에 비어 있는 영역과 공유되는 블록이 있어 실제 확보한 저장 공간은 이 수치로 판단할 수 없습니다. 시험 실패나 파일 교체, 사용 중인 경로가 확인되면 [중간 파일 관리 절차](../operations/build-storage.md#로그인-혼잡을-확인할-때)에 따라 해당 자료를 보존합니다. 합성 계정이 들어 있는 시험 디스크와 백업은 전달하지 않습니다.
