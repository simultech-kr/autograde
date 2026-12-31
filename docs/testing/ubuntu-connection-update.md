# Ubuntu 24.04 수업 갱신 시험

[진단판의 검증 범위와 기록 대조](assisted-update.md) · 아래 결과는 앞서 시험한 기존 갱신 도구의 기록입니다.

[기관 운영 순서](../operations/ubuntu-connection-update.md) · [오프라인 안내](../guide/ubuntu-update-6927bcf50145.html) · [Mac 비교 기준](portal-connection-update.md) · [정리 내역](../operations/build-storage.md#수업-갱신-시험의-임시-디스크)

`7b9bba1fb0d4`로 모의 수업을 진행하다가 `6927bcf50145`의 동일한 판으로 전환했습니다. 학생 두 명의 새 답안을 받고, 이전 프로그램으로 복귀한 뒤 변경된 성적과 권한을 다시 확인했습니다. **운영 출하 승인은 별도**입니다.

## 시험 결과

| 시험 장비 | 표준판 | Google 연동판 | 정리와 재실행 |
| --- | --- | --- | --- |
| Apple Silicon 가상화, Ubuntu 24.04 ARM64, Node.js 26.15.1 | [통과](assets/seat171/pair/standard/summary.json) | [통과](assets/seat171/pair/google/summary.json) | [디스크 정리](assets/seat171/pair/result.json) · [재사용](assets/seat171/reused-pair.json) |
| QEMU 에뮬레이션, Ubuntu 24.04 AMD64, Node.js 24.18.0 | [재시험 통과](assets/seat171/x86/standard/summary.json) | [통과](assets/seat171/x86/google/summary.json) | [입력 정리 후 재사용](assets/seat171/reused-x86.json) |

2026년 12월 30일 Apple Silicon에서 Ubuntu 가상 서버 네 대를 한 대씩 시험했습니다. 네 번의 최종 부팅 ID가 모두 다르고, 각 장비에서 Python 3.12.3과 로컬 루프백 인터페이스만 사용했습니다. 기존 시험에서 검증한 설치 ZIP, 같은 전환 도구, CPU별 채점 이미지, 격리 작업자 두 개, Nginx, Next.js와 ASGI를 사용했습니다. Google 동의와 Classroom 응답은 모의 제공자로, 학생 IDE는 해당 API를 호출하는 시험 클라이언트로 확인했습니다.

| 단계 | 확인 기준 |
| --- | --- |
| 갱신 | 기존 수업에서 학생별 PDF 두 건, 점수와 비공개 열, 동의 철회, 보고서 버전 두 건을 대조했습니다. 수업 데이터가 변경된 뒤 이전 백업으로 전환할 수 없었고, 새 백업으로 복원 연습을 완료한 뒤 갱신했습니다. |
| 접속과 재제출 | 새 판에서 교수자 로그인과 내부·HTTPS 응답을 확인했습니다. 학생 A는 100점에서 60점, B는 60점에서 100점으로 바뀌었습니다. 최신 점수와 이전 최고점이 뒤바뀌지 않고 네 건의 제출 접수와 두 기준의 내보내기가 유지됐습니다. |
| 학생 구분 | 본인 소스 12회 다운로드를 대조하고 다른 학생의 소스 요청 8회가 거부되는지 확인했습니다. 공통 자료와 시험지 건수는 0건이므로 실제 시험지 파일 검증은 포함하지 않습니다. |
| IDE 권한 | 학생 웹에서 IDE를 해제했습니다. 이미 로그인한 IDE, 토큰 갱신, 승인 후 연결 대기 중인 기기와 미사용 수령 코드는 직전 판으로 복귀한 뒤에도 사용할 수 없었습니다. 서버를 재시작하면 이전 학생 웹 세션도 거부됐습니다. |
| 전환 중단 | 프로그램 소스가 이동한 시점에 전환 프로세스를 중단했습니다. `previous-restored` 응답과 실행 환경·수업 데이터·설정을 대조하고 다시 복구할 작업이 없음을 확인했습니다. 실제 전원 차단은 시험하지 않았습니다. |
| 파일 정리 | 채점 컨테이너가 남지 않았습니다. 표준판 사본의 정리를 확인한 뒤 Google판을 시작했습니다. 같은 출력 폴더를 다시 지정했을 때 파일 식별자·크기·수정 시각과 해시가 변하지 않고 새 가상 서버가 시작되지 않았습니다. |

ARM64의 사본 두 개와 공용 준비 파일의 논리 크기는 합계 52,125,667,648바이트였습니다. 파일시스템 복제와 희소 디스크로 인해 이 값은 실제 회수된 디스크 공간과 다릅니다. 최초 실행 후 디스크 정리 중단에 대비해 재개 기록을 추가했습니다. 이 경로는 축소된 파일로 삭제 사이의 다섯 시점과 보존해야 할 예외 일곱 종류를 따로 시험했습니다.

[최종 회귀 검사](assets/seat171/verified-tests.json)는 37개 파일에서 1,406건 통과, 건너뜀 0건입니다. 개별 시험과 중간 회귀 검사를 반복한 횟수는 합산하지 않았습니다. 가상 서버의 통합 시험은 이 수치와 별도로 판정합니다.

## AMD64 재시험 경위

- [첫 시도](assets/seat171/initial-amd64.json)는 오래된 백업 거부 직후 실제 갱신 명령에서 중단됐습니다. 원인은 확정하지 못했습니다. 이후에는 공개해도 되는 진단 분류와 디스크 여유 공간만 추가로 기록합니다.
- [두 번째 시도](assets/seat171/second-amd64.json)는 갱신·재제출·연결 해제·직전 프로그램 복귀와 HTTPS 재기동을 완료했습니다. 복귀 후 IDE 거부 응답의 사유까지 하나로 고정한 시험 단언이 실패했습니다. 해당 시도의 응답 전문은 저장하지 않아 실제 오류 코드는 확정할 수 없습니다.
- 기기 승인 유효기간은 300초입니다. 갱신판에서 연결 해제 직후에는 `access_denied`를 요구합니다. 직전 판의 인증 서비스는 만료 시각을 먼저 검사합니다. 따라서 복귀 뒤 기기 승인 요청에는 유효기간이 지나기 전에는 `access_denied`, 지난 뒤에는 `expired_token`을 요구합니다. 둘 다 HTTP 400이어야 합니다. 다른 세 요청의 상태와 사유, 전환 전후 DB 지문 검사는 동일하게 유지했습니다. 운영 서버의 인증 정책은 변경하지 않았습니다.
- 최종 시험의 두 판 모두 해제 직후 `access_denied`를 확인했습니다. 복귀 후에는 두 판 모두 300초가 지난 뒤 HTTP 400과 `expired_token`을 확인했습니다. 표준판의 앞선 두 실패 사본은 성공 기록을 저장한 뒤 자동 정리됐습니다. 두 판의 최종 호스트 임시 파일은 각각 238,587,850바이트와 238,618,613바이트였습니다. QEMU가 내부에서 사용하는 가상 디스크 공간은 포함하지 않았습니다.
- 재시도 시 시험 도구의 검토된 두 변경만 이전 사본의 정리 대상으로 연결합니다. 성공 기록에는 실제 실행한 입력 지문을 씁니다. 설치 ZIP, 갱신 프로그램, 머신 준비 도구, 채점 이미지와 입력이 다르면 기존 실패 사본을 자동으로 지우지 않습니다.

## 기록과 배포 파일 대조

저장소 루트에서 일반 사용자로 실행합니다. 처음 두 지문 검사는 저장소 파일만 필요합니다. 이후 단계에는 배포 폴더를 사용합니다. 가상 서버를 다시 만들지 않습니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/seat171"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
media=$(cd ../output && pwd)
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/portal_update/ubuntu_connection_guide.py --check
python3.12 -ISB scripts/build_connection_update.py --check --output "$media/Autograde-Portal-Update-6927bcf50145"
python3.12 -ISB scripts/check_portal_accounts.py --candidate "$media/Autograde-Portal-Review-6927bcf50145/candidate"
python3.12 -ISB tests/isolated/classroom_vm/check_ubuntu_connection_update.py --media "$media" --output "$proof/pair" --verify
python3.12 -ISB tests/isolated/classroom_vm/check_connection_x86.py --media "$media" --output "$proof/x86" --verify
```

원본 ZIP, 게스트 입력과 결과를 각각 대조합니다. 원래의 콘솔 원문, 브라우저 프로필, 시험 DB와 디스크는 정리한 상태입니다. 과거 `2dd0e0b5835f`의 두 CPU용 매체, 결과와 전환 도구도 별도로 대조했습니다. 당시의 일부 개발 파일이 변경되어 `check_current_portal_records.py`의 과거 소스 전체 대조는 현재 작업 트리에서 통과하지 않습니다. 이전 지문을 변경하지 않았습니다.

## 오프라인 안내 화면

[데스크톱](assets/seat171/light-1366.png) · [휴대폰](assets/seat171/dark-390.png)

[화면 검사 기록](assets/seat171/guide.json)에서 설치판 선택과 갱신·복귀 확인란, 키보드 링크, 인쇄, Bash 구문과 추가 요청 여부를 확인할 수 있습니다. Chrome과 Playwright가 설치된 시험 환경에서만 아래 명령을 실행하세요. 서버를 시작하거나 Bash 명령을 실행하지 않습니다.

```bash
set -eu
media=$(cd ../output && pwd)
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_ubuntu_connection_guide.py --media "$media"
```

## 변경 후 재시험

실제 배포 도구나 게스트 입력이 바뀐 경우 검토한 지문과 대상 버전을 먼저 정하세요. 기존 증거를 덮어쓰지 마세요. Apple Silicon 시험 장비에서 버전이 일치하는 오프라인 매체와 Node.js, 승인된 준비 도구, Docker 및 VM 실행 환경이 필요합니다. 초기 준비는 패키지 공급원에 접근할 수 있습니다. 수업은 네트워크에서 격리합니다. 한 번에 하나의 시험만 실행하세요.

```bash
umask 077
media=$(cd ../output && pwd)
run=$(mktemp -d "$PWD/build/seat-connection.XXXXXXXX")
printf '%s\n' "$run"
arm=tests/isolated/classroom_vm/check_ubuntu_connection_update.py
python3.12 -ISB "$arm" --media "$media" --output "$run/pair" \
  --node "$PWD/build/station55/node-v26.15.1-linux-arm64.tar.gz"
```

준비가 끝날 때 표시되는 `Prepared · --resume`의 64자리 지문과 `run` 경로를 기록합니다. 중단되면 원인을 확인하고 기존 작업이 종료된 뒤 같은 경로와 지문으로 재개합니다. 기록된 준비 디스크가 바뀌었거나 입력이 다르면 중단합니다. 두 번째 실패 후에는 사본을 추가로 만들지 않습니다. 정상 완료 뒤 처음의 `--node` 명령을 같은 경로로 실행하면 검증된 결과를 다시 읽습니다.

```bash
read -r -p '준비할 때 기록한 64자리 SHA-256 입력  ' pin
python3.12 -ISB "$arm" --media "$media" --output "$run/pair" --resume "$pin"
```

AMD64는 검증한 QEMU 준비 환경이 있어야 합니다. 같은 `run` 경로에서 아래 명령을 다시 실행하면 완료된 판을 재사용합니다.

```bash
python3.12 -ISB tests/isolated/classroom_vm/check_connection_x86.py \
  --media "$media" --output "$run/x86" --work "$PWD/build/fresh80-amd/builder3" \
  --node "$PWD/build/field82/node-v24.18.0-linux-x64.tar.gz"
```

설치 승인에는 실제 학교망·인증서, 학교의 Google 설정, 물리 서버, 실습실 IDE에서의 교대 및 기관 인수 시험이 필요합니다.
