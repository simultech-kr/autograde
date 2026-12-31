# Ubuntu 24.04 ARM64에서 설치 ZIP으로 수업 점검

[전산 담당자용 절차](../operations/ubuntu-rehearsal.md) · [시험 기록 지문](assets/seat107/SHA256SUMS) · [이전 평가판과 비교](restore-class.md)

2026년 12월 29일 한국 시간 · **기관 내부 평가판 `58b007f9d7f6`** · 미서명 · 운영 승인 전

## 파일 확인

같은 판의 설치 ZIP 한 개와 검사 도구를 사용합니다. 소스 저장소는 개발팀에서 재현할 때만 필요합니다. 이전 설치판과 결과를 섞지 마세요.

| 전달 폴더 | 파일 | SHA-256 |
| --- | --- | --- |
| `Autograde-Portal-Python-58b007f9d7f6` | `Autograde-Portal-standard.zip` | `2a15852f498f302b6815ecf8a63593a1aac9be08599440256dca8c1decc4bc71` |
| 같은 폴더 | `Autograde-Portal-google.zip` | `8fcca8ba4976dd5ccc510d8aad50a917fa1a2680e8f139669613cf6adc008815` |
| `Autograde-Ubuntu-Check-58b007f9d7f6` | `Autograde-Check.pyz` | `b35a27437c020aea67b4b52bfc78b26e93a1664482ea16201f55323ef224849f` |
| `Autograde-Portal-Python-58b007f9d7f6-Source` | `server.bundle` | `c147a8113dec9377f12bbff3c1e922c8285c9f63d845b62f04da13d079bb7cbc` |

[소스 기록](assets/seat107/source.json) · [두 번 제작한 결과](assets/seat107/build.json) · [설치판 정보](assets/seat107/release.json)

소스 식별자는 선택한 입력을 묶은 독립 스냅샷의 커밋입니다. 원격 브랜치나 학교 서버가 이 버전이라는 의미는 없습니다. 두 판이 공유하는 서버 wheel 지문은 `167e581d8eafc8b37ca253d70d90b4b8fb6242b8d409a0b4a908e9c1d64b4a85`입니다. ZIP 두 개와 검사 도구를 각각 두 번 제작해 결과를 대조했습니다.

## 이전 판에서 확인한 문제

[이전 빌드의 세 번의 시도](assets/seat107/previous.json) 중 한 번만 두 판을 모두 마쳤습니다. 표준판의 기기 토큰 발급과 Google 연동판의 IDE 제출에서 각각 한 차례 중단됐습니다. 시험용 서버 로그에 남은 예외는 모두 `OperationalError`였습니다. 이전 로그에는 SQLite 번호와 발생 지점이 없어 두 장애가 모두 잠금 때문이었다고 확정할 수 없습니다. 쓰기 경합을 재현해 다음 범위를 보완했습니다.

- WAL 초기화와 쓰기 트랜잭션 진입 시 SQLite가 `BUSY` 또는 `LOCKED`를 명시한 경우에만 기존 시간 제한 안에서 최대 세 번 더 확인합니다. 한 번 쓰기를 시작한 후의 로직과 커밋은 재실행하지 않습니다.
- 대기를 마쳐도 잠금이 유지되면 `503 storage_busy`와 `Retry-After`를 보냅니다. `http_storage_busy` 이벤트에 SQLite 오류 번호와 `wal` 또는 `begin`을 남깁니다. 다른 오류를 잠금으로 취급하지 않습니다. 사용자 입력, 예외 메시지, 토큰, 쿼리문은 남기지 않습니다.
- [회귀시험 526건](assets/seat107/regression.json)에 실제 쓰기 경합, 모의 커밋 응답 유실, HTTP 응답과 기록, 인증과 제출, 검사 도구의 잘못된 옵션과 결과 기록 검사를 포함했습니다. [채점 작업자 중단 시험 6건](assets/seat107/worker.json)은 두 ZIP에서 뽑은 동일한 wheel로 실행했습니다. [완성된 도구의 거절 시험 9건](assets/seat107/negative.json)에서는 변형된 ZIP, 잘못된 판, 링크, 기존 결과 폴더와 지원하지 않는 호스트를 확인했습니다.

[기록 대조 오류 시험 10건](assets/seat107/tamper.json)에서는 판이 다른 ZIP, 변경된 결과표, 두 JSON을 함께 수정해 접근 거부 건수를 바꾼 사본 등을 거부했습니다. 이 대조는 파일 간 불일치와 검사 조건 위반을 찾습니다. 전자서명이나 작성자 인증을 대신하지 않습니다.

## 실습 중단과 복원

[첫 Ubuntu 양쪽 설치판의 지문](assets/seat107/ubuntu/host.json) · [두 번째 Ubuntu 양쪽 설치판의 지문](assets/seat107/repeat/host.json)

아래 시간은 모두 초 단위의 95백분위입니다. **접수**는 제출 요청부터 접수 응답까지, **대기**는 첫 제출이 접수된 뒤 채점 작업이 시작되기까지, **공개**는 첫 제출이 접수된 뒤 점수 공개까지입니다. 시간 열은 각 구간에서 따로 계산합니다.

| 실행 기록 | 첫 접수 | 마감 직전 재접수 | 대기 | 공개 | 공개 건수 | 복원 원본 대조 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Ubuntu 1 표준판](assets/seat107/ubuntu/standard/RESULT.html) | 5.329 | 3.207 | 69.943 | 74.454 | 80/80 | 80/80 |
| [Ubuntu 1 Google 연동판](assets/seat107/ubuntu/google/RESULT.html) | 7.411 | 3.389 | 119.411 | 123.735 | 80/80 | 80/80 |
| [Ubuntu 2 표준판](assets/seat107/repeat/standard/RESULT.html) | 4.298 | 4.597 | 79.891 | 84.698 | 80/80 | 80/80 |
| [Ubuntu 2 Google 연동판](assets/seat107/repeat/google/RESULT.html) | 3.480 | 2.680 | 68.630 | 72.125 | 80/80 | 80/80 |
| [Mac 표준판](assets/seat107/standard.json) | 1.003 | 1.090 | 43.452 | 46.050 | 80/80 | 80/80 |
| [Mac Google 연동판](assets/seat107/google.json) | 2.096 | 0.860 | 103.241 | 107.910 | 80/80 | 80/80 |

첫 Ubuntu의 Google 연동판에서 첫 제출의 접수 응답은 7.411초, 채점 시작까지 대기는 119.411초, 채점 종료 후 공개는 0.041초였습니다. 대기 시간을 줄이려면 먼저 기관의 실제 장비에서 과제 실행 시간과 대기열을 측정하고 작업자 수를 조절해야 합니다. 이 비교는 외부 Google 인증의 성능을 측정하지 않았습니다.

두 Ubuntu 가상 머신과 Mac 시험은 한 물리 호스트의 자원을 공유했고 일부 실행 시간이 겹쳤습니다. 처리 시간은 가상 학생 40명의 각 차수에서 38번째로 빠른 응답입니다. 하드웨어 성능 비교, 최대 수용 인원이나 서비스 보장 시간으로 해석할 수 없습니다.

1. Ubuntu 가상 머신은 네트워크 인터페이스가 루프백뿐이며 Docker에 이미지나 컨테이너가 없는 상태로 시작합니다. 기본 운영체제 구성 단계는 별도로 진행합니다. 점검 모드에서 채점기 미등록을 확인하고 표준판 실행 때만 이미지 등록을 허용합니다. Google 연동판은 같은 머신의 등록된 이미지를 사용합니다.
2. Python 3.12, Node.js 26.15.1, Nginx와 Docker를 사용합니다. 설치판마다 전용 임시 인증서를 적용한 HTTPS 포털, 별도 DB, 채점 작업자 두 개와 가상 학생 40명을 사용합니다. 20명은 웹 제출 절차, 20명은 IDE와 같은 통신 절차로 과제를 수령하고 제출합니다. 학생용 앱 40개를 실행한 시험은 아닙니다.
3. 두 번째 제출은 마감 전 마지막 25초에 접수합니다. 아직 공개하지 않은 결과가 남아 있을 때 이번 시험의 관리 프로세스만 강제 종료합니다. 재시작 후 마감이 지나면 80건의 접수 내역, 최신 성적과 이전 최고점, 교수자 정산을 확인합니다. 물리 전원 차단과는 조건이 다릅니다.
4. 복원 대기 상태로 새로 설치하고 틀린 백업 지문과 관리자 초기 설정을 거부하는지 확인합니다. 같은 장비의 원래 절대 경로에 별도 DB를 복원합니다. 제출 원본 80건, 다른 학생의 코드 접근 거부 40건, 이전 학생 세션 40개와 IDE 토큰 20개 및 교수자 세션의 무효화를 확인합니다. 실습을 다시 열어 추가 제출 후 최신 60점, 이전 최고 100점, 다음 백업 81건을 대조합니다.

[안내 화면](assets/seat107/guide-1120.png) · [좁은 화면](assets/seat107/guide-390.png) · [결과 예시](assets/seat107/report-1120.png) · [Chrome 검사 기록](assets/seat107/ui.json)

## 기록만 대조

기관 담당자는 검사 도구의 [결과 대조](../operations/ubuntu-rehearsal.md#통과-확인)만 사용하면 됩니다. 개발팀은 저장소 루트에서 다음 명령으로 파일과 기록을 재검증합니다. 설치, 가상 머신 부팅, 이미지 등록이나 새 시험을 하지 않습니다.

```sh
set -eu
media=../output/Autograde-Portal-Python-58b007f9d7f6
kit=../output/Autograde-Ubuntu-Check-58b007f9d7f6
records=docs/testing/assets/seat107
(cd "$records" && shasum -a 256 -c SHA256SUMS)
python3.12 -ISB scripts/build_operator_rehearsal.py --media ../output --verify "$kit"
python3.12 -ISB tests/isolated/check_worker_commit_operator.py --media "$media" --verify-records "$records"
for attempt in ubuntu repeat
do
  python3.12 -ISB tests/isolated/classroom_vm/check_operator.py --media "$media" \
    --kit "$kit/Autograde-Check.pyz" --verify "$records/$attempt"
done
```

## 개발팀에서 재현할 때

Apple Silicon Mac의 전용 시험 환경에서 기존 설치 ZIP과 검사 도구를 그대로 사용합니다. 기본 이미지 준비에는 로컬 Docker, Apple 가상화 기능, Swift 빌드 도구, 지정된 Linux ARM64용 Node.js 압축 파일과 패키지 저장소 연결이 필요합니다. 준비한 뒤에는 게스트에 호스트 폴더나 네트워크를 연결하지 않습니다. 아래 예시에서 `node`를 실제 파일 경로로 바꿉니다.

```sh
set -eu
umask 077
media=../output/Autograde-Portal-Python-58b007f9d7f6
kit=../output/Autograde-Ubuntu-Check-58b007f9d7f6
node=/path/to/node-v26.15.1-linux-arm64.tar.gz
parent=$(mktemp -d "$PWD/build/ubuntu-operator.XXXXXXXX")
python3.12 -ISB tests/isolated/classroom_vm/check_operator.py --media "$media" \
  --kit "$kit/Autograde-Check.pyz" --output "$parent/trial" --node "$node"
python3.12 -ISB tests/isolated/classroom_vm/check_operator.py --media "$media" \
  --kit "$kit/Autograde-Check.pyz" --verify "$parent/trial"
```

안내 화면을 재시험하려면 Playwright와 Chrome을 사용할 수 있는 개발용 Python 환경에서 실행합니다.

```sh
python3.12 -IB tests/isolated/check_ubuntu_guide.py \
  --directory ../output/Autograde-Ubuntu-Check-58b007f9d7f6 \
  --media ../output/Autograde-Portal-Python-58b007f9d7f6 \
  --records docs/testing/assets/seat107/ubuntu --output build/ubuntu-guide-review
```

[정리 기록](assets/seat107/storage.json)에서 임시 파일 크기와 실제 디스크 여유 변화를 구분합니다. 학생 파일이나 운영 DB는 시험 대상에 포함되지 않습니다. 물리 장비 간 복원, 학교 네트워크, 실제 Google 계정 인증, x86-64 실습실과 단말별 좌석 교대, 별도 서명과 기관 인수는 추가 확인이 필요합니다.

이번 시험에서 확인 후 정리한 임시 파일의 논리 크기는 73.09 GB입니다. 여유 공간을 측정한 일부 정리 작업 전후로는 총 10.22 GB가 늘었습니다. 가상 디스크의 빈 영역, 복제본 간 블록 공유와 같은 시각의 다른 쓰기 작업 때문에 이 수치가 회수량을 정확히 나타내지는 않습니다.

점검 시각에 열려 있던 시험용 가상 디스크 두 개와 부속 파일 등 총 34.87 GB(논리 크기)는 정리량에서 제외했습니다. 12월 29일 02시 30분부터 24시간 동안 확인한 뒤에도 두 디스크가 사용 중이어서 [기존 사본의 정리만 재개](../operations/build-storage.md#이전-모의-수업의-대기-시간이-끝났을-때)했습니다. 사용이 끝나고 처음 기록한 파일과 설치본 검증 결과가 그대로인 경우에만 해당 시험 사본을 정리합니다. 사용 중이거나 바뀐 파일은 보존합니다.
