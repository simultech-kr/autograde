# Ubuntu 24.04 수업 서버 장애 복구 검증

기관 검토판 `f199b2ad85c3`에서 원본 장비 A를 더 이상 읽을 수 없는 상황을 시험했습니다. [기관 담당자의 복구 절차](../operations/ubuntu-emergency-recovery.md)와 [비상 복구 점검표](assets/seat140/recovery.html)를 함께 사용합니다.

**사전에 검증한 백업과 별도 보관 기록이 있어야 합니다.** 복원 시점에 A의 최신 데이터 사본을 읽을 수 있으면 [계획 교체](../operations/ubuntu-board-restore.md)로 진행합니다. 두 경로에서 불일치가 발견되면 반드시 멈추고 확인합니다.

## 어떤 상황을 확인했나요

표준판과 Google 연동판에서 판마다 두 대의 독립된 Ubuntu 24.04 ARM64 가상 서버를 사용했습니다. 각 장비는 시스템 식별값, 인증서와 부팅 기록이 다르고 루프백만 사용했습니다. 전용 설치 계정과 systemd, HTTPS, Docker, Next.js, Python 채점기를 사용했습니다. 실제 학생·기관의 자료와 Google 계정을 사용하지 않았습니다.

1. 원본에서 두 학생이 같은 과제를 수락하고 한 명이 제출해 60점을 받았습니다. 교수자는 다중 인증으로 로그인하고 공개된 점수와 자료, 시험지, 강의 콘텐츠를 관리했습니다. 이전 백업으로 최신 자료 요청을 대조하면 거부되는지 확인한 뒤 다시 백업했습니다.
2. 원본에서 `source` 점검(기록 형식 v2)을 마치고 `reserve`를 실행했습니다. 파기 이력 발급과 오프라인 복원 연습, 공개 자료 다섯 범주와 원본 대조를 확인했습니다. 외부 보관 대상은 백업 파일과 `source.json`, `closure.json`, `reserve.json`입니다.
3. 원본이 종료된 뒤 새 장비를 부팅했습니다. 교체 장비에는 위 네 파일과 시험 전용 계정 인계 정보만 전달했습니다. 원본의 전체 `data` 폴더를 전달하지 않았습니다. 시험에서는 가상 장비 사이의 검증된 전송 파일에서 대장 지문을 추출했습니다. 실제 기관은 별도 승인 경로에서 보관한 지문을 대조해야 합니다.
4. 복원 대기 상태에서 틀린 보관 지문과 파기 이력 지문을 각각 거부했고, 정상 연습 후에도 빈 데이터 폴더를 유지했습니다. 승인한 백업 번호를 생략하거나 바꿔도 복원하지 않았습니다. 정확한 번호와 변경 이력 확인을 전달한 한 건만 실제 복원했습니다. 담당자의 대장 검토와 승인 판단은 모의 처리했습니다.
5. 서비스가 정지된 상태에서 `verify`를 다시 실행했습니다. 복원 보고서의 지문, 보관 파일의 목록·식별값·수정 시각이 유지됐습니다. 그 후 교체 장비에서 수업을 열어 기존 결과와 자료를 확인하고 재제출했습니다. 새 백업은 접수 두 건으로 검증했습니다.

| 검사 항목 | 원본 | 복원 직후 | 재제출 후 |
| --- | ---: | ---: | ---: |
| 수강생 / 과제 수락 | 2 / 2 | 2 / 2 | 2 / 2 |
| 제출 학생 / 미제출 학생 | 1 / 1 | 1 / 1 | 1 / 1 |
| 재제출 학생 | 0 | 0 | 1 |
| 제출 학생 최신점 / 최고점 | 60 / 60 | 60 / 60 | 100 / 100 |

전체 현황판과 과제 한 개 보기에서 웹 화면과 실시간 조회 결과를 대조했습니다. 최신점·최고점 CSV, 성적표 0점과 미입력 구분, 비공개 정보, 다른 학생의 자료 접근 거부, 철회한 파일, 시험지와 강의 콘텐츠 이력을 확인했습니다. [표준판 결과](assets/seat140/servers/standard/trial/summary.json)와 [Google 연동판 결과](assets/seat140/servers/google/trial/summary.json)의 지문과 기록을 분리했습니다. 점검표에 입력한 보관·연습·복원 기록은 백업 시점의 합계를 표시하므로 수업을 다시 열어 재제출한 뒤의 총 접수 건수와 구분합니다.

## 운영 승인 전 남은 일

- 마지막 백업 이후의 누락 접수, 점수 변경, 자료 회수와 권한 취소를 시스템이 자동으로 확인할 수 없습니다. 최신 파기 이력과 독립 대장, 담당자 확인을 확보해야 합니다. 파일 내부의 지문만으로 최신 여부나 발행자의 신뢰를 보증할 수 없습니다.
- 가상 서버 시계는 호스트와 독립적이며 가상 장비 기록에 표시된 백업 시각은 합성 수업 기준입니다. 이 결과로 실제 기관의 최대 복구 시간과 허용 가능한 자료 손실량을 확정하지 않습니다.
- 물리 x86-64 서버의 장애 교체, 실제 교내망, IDE가 설치된 별도 좌석, Google 및 Classroom 권한, 기관 보관소의 자동 백업·복구, 공급사 발행 서명과 운영 승인은 별도로 확인해야 합니다. 최신 설치판의 다른 버전이나 경로로의 변경도 이번 범위에 포함하지 않았습니다.
- 새 장비에서 채점 후 다시 백업해 검증했습니다. 두 번째 장애에서 그 백업으로 또 다른 서버를 복구하거나 실제 사고 이후의 작업을 재생하지는 않았습니다.

## 오프라인 화면과 회귀시험

[시작 화면](assets/seat140/manual-pages/manual-1366.png) · [작은 화면](assets/seat140/manual-pages/manual-375.png) · [점검표 예시](assets/seat140/screens/recovery-1366.png) · [어두운 화면](assets/seat140/screens/recovery-375.png)

- [안내서](assets/seat140/manual/summary.json)는 발행 ZIP의 13개 항목과 내부 지문 목록을 확인하고, 세 문서의 링크 48개와 연결된 로컬 화면 5개를 검사했습니다. Bash 명령 블록 31개는 원문 및 문법과 대조했습니다. 기관용 명령 전체를 운영 장비에서 실행한 결과와는 구분합니다.
- [점검표](assets/seat140/browser/summary.json)는 양쪽 가상 서버의 실제 합성 기록을 사용했습니다. 제출·공개 건수, 지문, 확인 순서, 승인 누락, 체크 해제, 앞 단계 변경, 다른 장비·판의 기록과 잘못된 파일을 점검했습니다. 잘못된 입력 168건을 거부했습니다. 브라우저의 인쇄 대화상자 호출은 모의 처리했습니다.
- 두 화면은 Chrome에서 320, 375, 768, 1024, 1366px 너비와 밝은·어두운 테마를 사용했습니다. 안내서 10개와 점검표 20개 조합에서 외부 요청이 없었습니다. [회귀시험 731건](assets/seat140/tests/summary.json)이 모두 통과했습니다. 실패·오류·건너뛴 검사는 각각 0건입니다.

## 임시 파일 정리

- 각 판에서 원본·교체 서버의 수업 기록과 백업 검증을 마친 뒤 시험 디스크와 임시 전송 파일을 삭제했습니다. 정리한 두 작업 폴더의 파일 크기 합계는 61,227,658,558바이트입니다. 복제 디스크가 공유하는 블록이 있어 실제 확보한 디스크 용량과 다를 수 있습니다.
- [장비 준비 기록](assets/seat140/servers/prep/summary.json)에서 기본 디스크 삭제를 확인했습니다. 준비 폴더에 사용 중인 항목이 감지되어 약 100KB의 준비 스크립트와 로그를 남겼습니다. 이 폴더 전체를 삭제했다고 기록하지 않습니다.
- 최종 ZIP과 실행 도구, 화면, 검증 기록을 대조한 뒤 [이전 작업 사본 6개](assets/seat140/retired/summary.json)를 정리했습니다. 작업 경로 `build/seat140`에는 위 준비 폴더와 검증 기록을 포함해 약 156KB가 남았습니다. 다음 검토는 아래 대조부터 진행하세요.

## 기록만 대조

저장소 루트의 일반 계정에서 공급사가 보관한 매체와 대조합니다. 이전 작업의 기준은 [기관 설치 검증](ubuntu-board.md#기록만-대조)과 [계획 교체 검증](ubuntu-board-restore.md#기록만-대조)입니다. 다음 명령은 가상 서버를 부팅하거나 설치 프로그램을 실행하지 않습니다.

```bash
set -eu
media=../output
r=f199b2ad85c3
records=docs/testing/assets/seat140
(cd "$records" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$records/source.sha256"
(cd "$media" && shasum -a 256 -c -) < "$records/media.sha256"
python3.12 -ISB tests/isolated/check_emergency_delivery.py --media "$media" --verify "$records"
```

## 범위별 재시험

공급사 평가 환경에서는 검토한 운영 ZIP과 별도 복원 준비 도구, 설치 후보 ZIP, ARM64 검증용 런타임이 필요합니다. 같은 발행물을 덮어쓰지 않고 새 작업 경로를 만듭니다. 화면만 고친 경우 새 서버 시험을 생략하고 보관한 합성 증빙을 사용합니다.

```bash
umask 077
work=$(mktemp -d "$PWD/build/check-emergency.XXXXXXXX")
py=.cache/asgi-acceptance/bin/python
for name in "Autograde-Recovery-$r.pyz" "Autograde-Ubuntu-Recovery-$r.html" "Autograde-Ubuntu-Emergency-$r.zip"; do
  python3.12 -ISB scripts/build_ubuntu_emergency.py --release "$r" --media "$media" --output "$work/$name"
done
"$py" -IB tests/isolated/check_emergency_manual.py --media "$media" \
  --file "$work/Autograde-Ubuntu-Emergency-$r.zip" --output "$work/manual" --screens "$work/manual-pages"
"$py" -IB tests/isolated/check_emergency_page.py --media "$media" --servers "$records/servers" \
  --file "$work/Autograde-Ubuntu-Recovery-$r.html" --output "$work/browser" --screens "$work/screens"
qa=$(mktemp -d /private/tmp/AutogradeEmergency.XXXXXXXX)
"$py" -IB tests/isolated/check_emergency_delivery.py --media "$media" --test-output "$qa/tests"
cat "$qa/tests/summary.json"
```

실제 복구 프로그램이 바뀌면 공급사 시험 저장소에서 매체와 확인 기준을 새 판으로 맞춘 후 Apple Silicon 가상화 시험 장비에서 다음 절차를 실행합니다. 기존 자료에 덮어쓰지 마세요. 화면 시험에는 새 서버 기록을 선택합니다. 새로 받은 합성 증빙을 보관할 때는 전송 파일과 가상 장비 디스크를 제외하고 각 판의 `evidence.json`과 종료 확인용 `verified.json`, `summary.json`만 검토합니다.

```bash
python3.12 -ISB tests/isolated/classroom_vm/check_emergency.py --media "$media" \
  --node build/station55/node-v26.15.1-linux-arm64.tar.gz --output "$work/servers"
python3.12 -ISB tests/isolated/classroom_vm/check_emergency.py --media "$media" --output "$work/servers" --verify
```
