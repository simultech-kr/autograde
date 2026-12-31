# Ubuntu 24.04에서 기관 평가판 R10.49.60 검증

**표준판과 Google 연동판에서 모의 학생 40명이 각 두 번 제출했습니다.** 판마다 80건 모두 접수되고 결과가 공개됐습니다. 가장 오래 기다린 학생은 요청 후 점수가 담긴 응답을 받기까지 101.906초가 걸렸습니다. 학기 마감처럼 제출이 몰릴 때는 **접수번호를 먼저 확인**하고 이미 접수된 답안을 다시 보내지 않도록 안내하세요.

[기관용 설치와 점검](../operations/field-release-60.md) · [두 좌석 연결](../operations/portal-access.md) · [시험 기록 지문](assets/ubuntu-field60/SHA256SUMS)

## 어떤 환경에서 확인했나

Apple Silicon Mac에서 Ubuntu ARM64 가상 장비를 신규 설치, 갱신, 부하 시험용으로 분리했습니다. 가상 장비 한 대당 CPU 8개와 메모리 8GiB를 배정했습니다. 운영체제를 준비할 때 패키지 저장소를 이용했고, 시험 중에는 가상 장비의 외부망과 호스트 공유 폴더를 연결하지 않았습니다. 내부 HTTPS, SQLite, Next.js, Docker 채점기를 사용했습니다. 가상 장비들은 같은 물리 장비에서 일부 시간 동안 동시에 실행했습니다.

| 확인 범위 | 결과와 근거 |
| --- | --- |
| [신규 설치와 복원](assets/ubuntu-field60/install/verified.json) | [표준판](assets/ubuntu-field60/install/standard.json)과 [Google 연동판](assets/ubuntu-field60/install/google.json)에서 모의 수업을 개설했습니다. 포털 활성화, 수강, 두 번의 제출, 개인 자료, MFA를 점검했습니다. 같은 경로에 다시 설치한 뒤 복원하고 추가로 제출했습니다. |
| [.59 → .60 → .59](assets/ubuntu-field60/update/verified.json) | [표준판](assets/ubuntu-field60/update/standard.json)과 [Google 연동판](assets/ubuntu-field60/update/google.json)에서 갱신 중단과 CSS 누락을 재현하고 복구했습니다. 정상 갱신 후 이전 설치 파일을 거절했고 재제출한 뒤 .59 프로그램으로 복귀했습니다. 제출 원본 3개, 최신 60점과 이전 최고 100점, 이전 메뉴 복귀를 확인했습니다. |
| 관리자와 담당 교수자 | 로그인 전 운영 화면 접근은 401, 담당 교수자는 403, 관리자는 200이었습니다. 로그아웃 후 이전 세션은 거부됐습니다. 새 백업 직후 접수·채점·공개 차이가 각각 0건이었고, 복원한 권한과 교수자 메뉴 표시를 대조했습니다. |
| [AMD64 오프라인 설치](assets/ubuntu-field60/amd64-offline.json) | 별도 Linux x86-64 컨테이너에서 두 판의 설치와 Next.js 빌드, 포털 경로, 백업 상태 변경과 오래된 복원본 거부를 점검했습니다. 서버를 기동하거나 이 환경에서 수업을 진행하지는 않았습니다. |

**시험 범위** · 실제 학생, 교내 DNS·방화벽, Google 실계정과 Classroom API는 사용하지 않았습니다. 짧은 유효기간의 시험용 TLS 인증서 때문에 외부 연결 항목은 경고였습니다. Ubuntu에서는 브라우저 렌더링을 생략했습니다. 재로그인 뒤 다른 탭의 세션 구분과 초대 화면 조작은 [Mac 설치본](field-mac-60.md)과 [포털 시험](field-portal-60.md)에서 별도로 확인했습니다.

## 동시에 40명이 제출했을 때

판마다 작업자 4개로 합성 Python 과제의 첫 제출 40건, 재제출 40건을 처리했습니다. 아래 값은 각 단계에 걸린 시간의 95백분위입니다. 단계별 시간은 같은 학생의 기록이 아닐 수 있으므로 더하지 않습니다.

| 판과 회차 | 요청 → 접수 | 접수 → 채점 시작 | 채점 시작 → 완료 | 요청 → 점수 응답 |
| --- | ---: | ---: | ---: | ---: |
| 표준판 첫 제출 | 3.684초 | 84.816초 | 11.745초 | 100.742초 |
| 표준판 재제출 | 3.979초 | 79.007초 | 10.472초 | 91.026초 |
| Google 연동판 첫 제출 | 3.316초 | 87.961초 | 13.512초 | 97.374초 |
| Google 연동판 재제출 | 2.766초 | 64.670초 | 9.594초 | 76.817초 |

가장 오래 걸린 단계는 채점 시작 전 대기였습니다. 공개 이후 점수 응답까지의 95백분위는 [표준판](assets/ubuntu-field60/capacity40/standard.json) 0.953초, [Google 연동판](assets/ubuntu-field60/capacity40/google.json) 0.918초였습니다. 포털의 갱신 주기 72개 조건을 설치한 TypeScript와 대조한 뒤 같은 간격으로 모의 클라이언트가 HTTPS 응답을 확인했습니다.

두 판 모두 학생 20명의 점수가 올랐고 20명은 내려갔습니다. 이전 최고점과 복원 후 최신 결과를 각각 40명 모두에 대해 확인했습니다. 점수 확인을 위해 새로고침 간격부터 줄이면 대기열은 그대로인데 조회 요청이 늘어납니다. 운영자는 먼저 **서버·실습실 운영 → 채점 작업자**에서 정상 작업자와 대기 건수를 확인하세요. 시간을 보장하거나 두 판의 성능을 비교하려면 기관 장비에서 실제 과제와 동시 접속 조건을 맞춰 다시 측정해야 합니다.

## 검사 결과 다시 확인하기

공개용 시험 기록에는 식별 정보, 원본 로그와 가상 디스크가 들어 있지 않습니다. 다음 명령은 저장소 최상위 폴더에서 실행합니다.

```bash
(cd docs/testing/assets/ubuntu-field60 && shasum -a 256 -c SHA256SUMS)
python3.12 -B -m pytest -q tests/unit/test_ubuntu_field_release.py
```

서버 원본을 보유한 개발 PC에서는 `AUTOGRADE_SOURCE_TEST_KITS`에 발행 원본의 절대 경로를 지정하면 입력 파일까지 비교합니다. 별도 [오류 주입 시험](../../tests/isolated/classroom_vm/first_class_negative.py)에서 [설치](assets/ubuntu-field60/install/negative.json), [갱신](assets/ubuntu-field60/update/negative.json), [40명 제출](assets/ubuntu-field60/capacity40/negative.json) 기록 사본을 변경해 잘못된 결과가 통과하지 않는지 확인했습니다.

### 빈 Ubuntu ARM64 가상 장비에서 재현

[준비 조건](../../tests/isolated/classroom_vm/FIRST_CLASS.md)에 따라 Apple Silicon Mac, Swift, 로컬 Docker, Linux ARM64용 Node.js 26.15.1 원본을 준비합니다. 아래 명령에서 `NODE`는 해당 tar.gz 파일의 절대 경로입니다. 발행 원본에는 .46 오프라인 시험 도구와 채점기, .59 및 .60 Server ZIP, .60 Portal-Update ZIP이 있어야 합니다. 아래 명령은 부하 간섭을 줄이도록 시험을 한 번에 하나씩 실행합니다.

```bash
set -eu
umask 077
: "${NODE:?Linux ARM64 Node.js 26.15.1 원본의 절대 경로를 확인하세요}"
vm="$PWD/tests/isolated/classroom_vm"
media="$(cd ../output && pwd -P)"
mkdir -p build
run="$(mktemp -d "$PWD/build/ubuntu60.XXXXXXXX")"
printf '%s\n' "$run"
python3.12 -ISB "$vm/practice/prepare.py" arm64 "$run/base" --node "$NODE"
for mode in install update capacity40; do
  python3.12 -ISB "$vm/first_class.py" "$mode" "$run/base" "$run/$mode" --release 60 --media "$media"
  python3.12 -ISB "$vm/first_class.py" "$mode" "$run/base" "$run/$mode" --release 60 --media "$media" --verify
  python3.12 -ISB "$vm/first_class_negative.py" "$mode" "$run/$mode" --release 60 --output "$run/$mode-negative.json"
done
```

검증을 통과한 실행은 입력 TAR와 시험용 디스크 복제본을 삭제합니다. 실패한 경우 해당 경로를 보존하고 `guest.log`를 확인하세요. 원본 디스크는 세 시험이 모두 끝날 때까지 필요합니다. 이후 `--verify`는 원본 디스크 없이 발행 원본, 같은 QA 소스, 회차별 `report.raw`, 로그, 입력 목록과 JSON을 대조합니다. [개발 산출물 관리](../operations/build-storage.md)를 참고하세요.
