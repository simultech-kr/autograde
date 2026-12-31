# Ubuntu 24.04 수업 서버 교체 검증

수업 현황판 검토판 `f199b2ad85c3`을 같은 판의 새 장비로 옮겼습니다. [기관 전산 담당자와 교수자의 교체 절차](../operations/ubuntu-board-restore.md)와 [현장 점검표](assets/seat139/restore.html)를 함께 사용합니다. 아래 기록은 실제 설치 도구와 합성 수업으로 얻었습니다. 기관의 운영 승인은 보류 상태입니다.

## 기록만 대조

저장소 루트에서 실행하세요. 공급사 보관 폴더에 기존 검토판, 운영 ZIP, 이번 복원 도구와 점검표가 모두 있어야 합니다. 이전 단계의 [설치·인수 시험](ubuntu-board.md#기록만-대조)과 아래 검사를 먼저 진행하면 새 가상 서버나 설치 폴더가 필요 없습니다.

```bash
set -eu
media=../output
r=f199b2ad85c3
records=docs/testing/assets/seat139
(cd "$records" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$records/source.sha256"
(cd "$media" && shasum -a 256 -c -) < "$records/media.sha256"
python3.12 -ISB tests/isolated/check_restore_delivery_records.py --media "$media" --verify "$records"
```

검증기는 보관한 명령 코드와 설치 매체로 원본 및 교체 장비의 실행 지문을 다시 계산합니다. 세 단계의 보고서, 장비 변경, 승인 순서, 제출 이력, 브라우저에서 사용한 보고서와 회귀시험 기록을 대조합니다. 목록 자체의 발행자는 별도로 확인합니다. 기관에서 받은 실제 전송 파일이나 학생 정보는 이 경로에 넣지 마세요.

## 검증한 수업

| 확인 시점 | 수강 | IDE 수락 | 제출 학생 | 재제출 학생 | 미제출 | 제출 학생 최신점 | 최고점 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 원본의 마지막 백업 전 | 2 | 2 | 1 | 0 | 1 | 60 | 60 |
| 교체 장비에서 복원 후 | 2 | 2 | 1 | 0 | 1 | 60 | 60 |
| 같은 학생이 다시 제출한 후 | 2 | 2 | 1 | 1 | 1 | 100 | 100 |

- **증빙**은 [표준판](assets/seat139/servers/standard/trial/summary.json)과 [Google 연동판](assets/seat139/servers/google/trial/summary.json)으로 나눴습니다. 각 판에서 Ubuntu 24.04 ARM64 원본과 새 장비를 별도로 부팅하고 서로 다른 기기 식별값과 TLS 인증서를 확인했습니다. 두 장비 모두 로컬 루프백만 연결했습니다.
- **학생 2명**이 과제를 수락해 자료를 받았습니다. 한 명만 Python 과제를 제출했습니다. 개인별 자료와 시험지, 철회한 배포본, 공개·숨김·초안 성적, 0점과 빈칸, Git 강의자료 변경 이력을 대조했습니다. 다른 학생의 자료는 받을 수 없었습니다.
- **교수자**는 MFA로 로그인했습니다. 전체 현황판과 한 과제 보기에서 웹 화면과 실시간 조회 결과를 대조했습니다. 최신점과 최고점 기준의 학기 성적 CSV가 서버 교체 전후에 동일했고 미제출 학생의 점수는 비어 있었습니다. 재제출 후 두 기준으로 다시 확인했습니다. 로그아웃한 뒤 이전 쿠키로 현황판을 요청하면 HTTP 401을 반환했습니다.
- **복원**은 최종 백업과 정지 상태의 최신 사본으로 진행했습니다. 설치를 먼저 마친 장비에 덮어쓰기, 잘못된 원본 보고서 지문, 복원 대기 중 시작, 변경된 자료 요청 기록, 미래 시각, 대조 사본의 추가 파일은 거부했습니다. 새 백업에는 접수 두 건이 있었습니다. 점검표에서 보이는 복원 직후 접수 건수는 재제출 전의 한 건입니다.

## 점검표와 회귀시험

[오프라인 Chrome 시험](assets/seat139/browser/summary.json)은 각 판의 가상 서버에서 나온 원본·복원 전·복원 직후 기록과 지문을 사용합니다. 화면 폭 320, 375, 768, 1024, 1366px에 밝은 테마와 어두운 테마를 적용한 20가지 조합을 확인했습니다. 잘못된 기록 136건을 거부했고 외부 요청은 없었습니다. 키보드 조작, 지문 재입력 시 이후 확인 무효화, 기록 닫기와 인쇄용 화면도 검사했습니다. 인쇄 대화상자 호출은 모의 처리했습니다.

[데스크톱 표준판](assets/seat139/screens/restore-1366.png) · [모바일 Google 연동판](assets/seat139/screens/restore-375.png) · [회귀시험 450건](assets/seat139/tests/summary.json)

## 시험 도중 바로잡은 항목

첫 표준판 시험에서는 자료 동기화를 진행한 두 번째 학생의 수락을 예상값에서 누락했습니다. 두 학생 모두 수락하고 한 명만 제출한 조건으로 수정한 뒤 동일한 초기 이미지에서 별도의 원본 장비로 다시 검증했습니다. 두 번째 수락만 빠져도 시험이 실패하는 경우를 추가했습니다. 이 오류로 중단한 시험은 성공 증빙에 섞지 않았습니다.

기록을 일부 제거하는 시험에서 가상 장비의 CRLF와 호스트의 LF가 달라 삭제 동작이 누락된 경우를 수정했습니다. 조작 후 기록이 실제로 달라졌는지도 검사합니다. 첫 회귀시험에서 macOS의 문서 폴더 접근으로 거부된 검사는 별도 경로에서 같은 권한 조건으로 재시험했습니다.

## 임시 파일 관리

표준판 30,613,659,111바이트, Google 연동판 30,613,700,065바이트의 전용 시험 사본을 검증 후 정리했습니다. 두 판이 함께 사용한 [초기 이미지 기록](assets/seat139/servers/prep/summary.json)에서 디스크 파일 15,111,572,957바이트 삭제를 확인했습니다. 합계 76,338,932,133바이트는 파일의 논리적 크기입니다. 희소 디스크와 공유 블록 때문에 실제 반환 공간은 다릅니다. 별도로 처음 중단된 시험의 전용 디스크 등 6개 파일은 [재시험 통과와 원본 입력 재현을 확인한 후 정리](assets/seat139/retired/summary.json)했습니다. 이전 시험의 진단 코드, 로그와 시험 결과는 비공개 경로에 남겼습니다. 이때 쓴 초기 이미지와 두 판용 이미지는 같은 파일이므로 한 번만 셌습니다. 준비 작업의 작은 폴더는 사용 중으로 확인돼 보존했습니다. 원본 백업과 기관 데이터에는 이 자동 정리 절차를 적용하지 않습니다.

## 확인이 남은 범위

이번 절차에는 원본 서버에서 최신 대조 사본을 확보할 수 있어야 합니다. 원본을 잃고 백업 파일만 남은 상황, 다른 CPU·판·경로로의 변환, 기존 서버의 제자리 갱신, 실제 교내망과 물리 x86-64 서버에서의 교체는 추가 시험 대상입니다. Google 연동판에서는 각 장비의 별도 합성 설정과 오프라인 검사만 사용했습니다. Google 계정 로그인과 Classroom 권한, 실제 좌석 IDE 및 실물 인쇄는 기관에서 확인해야 합니다. [기존 x86-64 설치 검증](ubuntu-board.md)은 위 교체 시험과 별개입니다.

과거 [게시 자료 이전 시험](ubuntu-publication.md#기록만-대조)의 소스 지문 중 운영 ZIP 빌더, 정리 도구, 관련 단위시험 두 파일은 현 작업 트리와 다릅니다. 예전 지문을 갱신하지 않았습니다. 과거 보관본의 결과와 이번 판의 시험을 구분합니다.

## 공급사 재생성과 재시험

기존 발행물을 덮어쓰지 않고 새 작업 폴더에서 시작합니다. 검토한 설치 매체, Python 3.12와 가상환경이 준비되어 있어야 합니다. 아래 명령은 같은 판의 도구를 재생성해 발행물과 비교합니다. 지문이 달라지면 새 발행물로 검토하고 해당 범위를 다시 검사하세요.

```bash
umask 077
run=$(mktemp -d "$PWD/build/restore-check.XXXXXXXX")
py=.cache/asgi-acceptance/bin/python
setup=Autograde-Restore-Setup-$r.pyz
page=Autograde-Ubuntu-Restore-$r.html
python3.12 -ISB scripts/build_board_restore_setup.py --release "$r" --output "$run/$setup"
cmp "$run/$setup" "$media/$setup"
python3.12 -ISB scripts/ubuntu_board_restore.py --media "$media" --release "$r" --output "$run/$page"
cmp "$run/$page" "$media/$page"
```

화면만 변경했다면 아래 브라우저 시험에 기존 서버 기록을 사용합니다. Chrome과 Playwright가 필요합니다. 회귀시험은 macOS의 문서 폴더 접근 제한을 피하기 위해 `/private/tmp` 아래 새 전용 폴더에서 실행합니다. 경로의 각 구성요소를 검사하는 절차를 유지합니다. 생략한 시험이 있으면 완료로 처리하지 않습니다.

```bash
"$py" -IB tests/isolated/check_board_restore_page.py --media "$media" --file "$run/$page" \
  --servers "$records/servers" --output "$run/browser" --pages "$run/screens"
qa=$(mktemp -d /private/tmp/AutogradeRestore.XXXXXXXX)
"$py" -IB tests/isolated/check_restore_delivery_records.py --media "$media" --test-output "$qa/tests"
cat "$qa/tests/summary.json"
```

설치 및 복원 프로그램이 바뀐 경우에는 Apple Silicon 시험 장비에서 새 검토판에 맞춰 매체와 검증 기준을 준비합니다. [Ubuntu 시험 환경](ubuntu-board.md#변경-후-재시험)에서 서버 시험은 다음과 같이 실행합니다. 브라우저를 재검사할 때 `--servers`에는 새로 얻은 `"$run/servers"`를 쓰세요. 이전 증빙 위에 새 결과를 덮어쓰지 마세요.

```bash
python3.12 -ISB tests/isolated/classroom_vm/check_board_restore.py --media "$media" \
  --node build/station55/node-v26.15.1-linux-arm64.tar.gz --output "$run/servers"
python3.12 -ISB tests/isolated/classroom_vm/check_board_restore.py --media "$media" \
  --output "$run/servers" --verify
```
