# Mac 공용 앱에서의 채점 복구와 학생 교대

[현장용 점검표](../guide/seat-handover.html) · [실제 좌석에서 확인할 항목](../operations/seat-handover.md) · [이전 설치 시험](installed-interruption.md)

2026년 12월 30일 한국 시간에 Apple Silicon Mac 한 대에서 **공용 앱 0.5.46**과 포털 개발판 `d64f24d1fd3d`의 조합을 확인했습니다. 두 개의 별도 작업 경로를 사용했습니다. 한 대의 물리 장비에서 각 세션을 순서대로 실행했습니다. 서로 다른 물리 장비, 여러 IDE의 동시 접속과 기관 인증서는 별도 점검 대상입니다.

## 실습 결과

[실제 앱 시험](../../tests/isolated/check_mac_interruption.py)은 임시 계정으로 수업을 개설한 뒤 Python 덧셈 과제를 공개했습니다. 로컬 Nginx, Next.js, ASGI, SQLite, Docker 채점 작업자 4개와 Chrome을 사용했습니다. [설치 파일](assets/seat165/ide.json)과 [수업 결과](assets/seat165/portal.json)의 지문을 대조했습니다.

| 차례 | 확인한 상황 | 관찰 결과 |
| --- | --- | --- |
| A · 첫 자리 | IDE에서 합계의 절댓값을 제출하고 채점 중단을 확인. 제출하지 않은 0 출력 코드를 서버에 저장한 뒤 시험용 편집기 프로세스를 비정상 종료 | 원래 접수 1건 유지. 작업 폴더 정리 |
| B · 같은 자리 | A의 사용한 코드로 연결 시도. 거절 직후 같은 입력란에 B의 새 코드 입력. B가 정답 제출 | 연결 전 입력란, 작업 공간, 인증 표식과 점수 상태 대조. B의 점수 100점, 이전 최고점 없음 |
| 교수자 · B 실습 중 | A의 첫 답안을 같은 접수로 복구. B가 결과를 다시 조회한 뒤 별도의 뺄셈 코드를 서버에 저장 | A는 60점, B는 본인 100점 유지. A의 작업 저장 이력은 변동 없음 |
| A · 웹 제출 | 정답을 웹으로 제출하고 두 번째 채점 중단을 확인 | 두 학생의 서버 작업 저장 이력 모두 유지. A의 이전 최고점은 첫 답안의 60점 |
| A · 다른 경로 | 새 코드로 수령하고 0 출력 코드를 새 폴더에 복원. 웹 접수를 IDE에서 조회한 뒤 교수자가 같은 접수로 채점 재개 | 웹 답안 100점, 이전 최고점 60점. 기본 파일과 미제출 작업본 유지. 공식 제출은 A 2건, B 1건 |
| A · 명시적 재제출 | 복원했던 0 출력 코드를 공식 제출 | 실제 0점과 이전 최고점 100점이 동시에 표시. 채점 중단과 구분 |
| B · 첫 자리 | B의 저장본 복원 후 B의 제출 이력과 점수 확인 | B의 뺄셈 코드와 본인 100점만 확인. 제출 횟수는 그대로이며 두 경로에 작업 파일이 남지 않음 |

IDE가 보낸 공식 제출 요청 3회와 웹 제출 1회로 접수 4건이 생성됐습니다. 교수자 화면에서 각각의 최신 접수에 연결된 ZIP 4개를 내려받아 `main.py`를 대조했습니다. 두 번의 복구에서 접수번호와 서버의 접수증을 비교했습니다. 결과 탭에서 **기존 접수 확인 · 추가 제출 없음**과 해당 접수번호가 함께 표시됐습니다.

중단은 시험 서버가 사용하는 전용 도구에서 지정된 실행 한 번을 Docker에 전달하기 직전에 실패시키는 방식입니다. 운영 서버나 Docker 서비스를 중단하지 않았습니다. IDE는 실제 패키지의 실행기와 편집기를 사용했고 시험용 인증서와 주소, 임시 홈, 자동 조작용 창 설정을 지정했습니다. 비정상 종료 결과는 로컬 작업 공간의 정리를 보여줍니다. 인증 토큰의 즉시 폐기나 학교 전원 장애까지 보증하지 않습니다.

## 현장 점검표와 용량

- [밝은 화면](assets/seat165/light-1366.png)과 [어두운 화면](assets/seat165/dark-390.png)을 비롯해 Chrome에서 320·390·768·1366px와 두 테마를 확인했습니다. [검사 결과](assets/seat165/guide.json)는 8개 화면에서 키보드 이동 32회, 다운로드 32회, 불러오기 확인 24회, 취소 8회, 재저장 일치 8회입니다. 중복 키, 누락, 잘못된 판정, 추가 개인정보 필드와 가짜 승인 등 오류 입력 21종을 모두 거절했습니다. 외부 요청은 관찰되지 않았습니다.
- 인쇄 검사는 버튼에서 인쇄 함수가 호출되는지와 인쇄용 레이아웃에서 점검 항목이 유지되는지를 확인했습니다. 물리 프린터 출력은 검사하지 않았습니다. 현장 점검표를 열어 정상으로 선택한 기록은 자동으로 생성한 시험 증거가 아닙니다.
- [자동 정리 및 채점 회귀시험](assets/seat165/backend.json)은 396건 통과했습니다. [Mac 검사 도구](../../tests/isolated/receipt_mac_bundle.py)는 앱과 ZIP을 한 번만 준비합니다. 성공 후 제거된 앱 시험 사본과 포털 임시 파일의 논리 크기는 각각 2,215,328,185바이트와 120,590,778바이트입니다. 실제 여유 디스크 증가량은 측정하지 않았습니다.
- 기관 배포 전에는 서명·공증 및 배포 권한, [기관의 실제 두 좌석과 설치 조합](../operations/seat-handover.md), 실제 인증 방식과 네트워크를 별도로 확인해야 합니다. 이 기록에는 실사용자 정보나 계정 자격 증명, 실습 코드, 원본 접수번호, 서버 로그를 보관하지 않습니다.

## 기록만 확인

저장소 루트에서 실행합니다. 앱을 다시 풀거나 서비스를 시작하지 않습니다. 같은 작업본과 두 전달 폴더가 필요한 전체 검사입니다. 당시 검증 기록 자체는 첫 번째 괄호 명령으로 확인합니다.

```bash
set -eu
r=docs/testing/assets/seat165
prior=docs/testing/assets/seat164
(cd "$r" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$r/source.sha256"
shasum -a 256 -c "$prior/source.sha256"
python3.12 -ISB scripts/ide/check_receipt_delivery.py --media ../output
python3.12 -ISB scripts/portal_source_bundle.py --inspect | python3.12 -ISB -c 'import hashlib,json,sys
from pathlib import Path
folder=Path("docs/testing/assets/seat165")
def load(name):
    return json.loads((folder/(name+".json")).read_bytes())
ide,live,ui,suite=map(load,("ide","portal","guide","backend"))
assert json.load(sys.stdin)["inputs_sha256"]==live["inputs_sha256"]
assert all(r["passed"] and r["synthetic"] and r["scratch_removed"] and not r["production_approved"] for r in (ide,live))
assert ide["extractions"]==1 and ide["matched_runtime_files"]==245
assert all(live[k]==ide[k] for k in ("mac_ide_sha256","vsix_sha256","extension"))
assert live["sessions"]==live["empty_after_exit"]==4 and live["interrupted_exits"]==1
assert live["current"]==[[60,100,0],[100]] and live["previous_best"]==[[None,60,100],[None]]
assert live["official"]==live["downloads_compared"]==4 and live["ide_posts"]==3 and live["web_posts"]==1
assert live["unchanged_receipts"]==live["student_drafts_verified"]==live["result_tabs_checked"]==2
assert live["spent_code_rejected"] and live["same_form_retry"] and live["recovered_while_peer_active"]
assert ui["guide_sha256"]==hashlib.sha256(Path("docs/guide/seat-handover.html").read_bytes()).hexdigest()
assert ui["passed"] and not ui["errors"] and ui["round_trips"]==ui["views"]==8
assert ui["imports_rejected"]==168 and ui["external_requests"]==ui["storage_reads"]==0
assert suite["passed"]==396 and suite["skipped"]==0
print("Mac 교대·복구와 현장 점검표 검증 기록 일치")'
```

## 변경 후 시험

점검표와 해당 검사 스크립트만 바뀌었다면 아래 명령만 실행합니다. Python 3.12 가상환경에 Playwright가 설치돼 있고 로컬 Chrome이 필요합니다.

```bash
qa="$PWD/.cache/asgi-acceptance/bin/python"
folder=$(mktemp -d /private/tmp/seat-guide.XXXXXXXX)
"$qa" -IB tests/isolated/check_seat_handover.py --output "$folder/view"
```

공용 앱과 포털의 연동을 다시 확인할 때는 [시험 환경](vscode-recovery.md#설치-시험-다시-실행)과 [0.5.46 전달본](installed-interruption.md)을 준비합니다. Apple Silicon 전용 시험 계정에서 실행하며 IDE 시험을 동시에 두 번 시작하지 마세요. 기존 수업의 서버나 개인 계정은 사용하지 않습니다.

```bash
set -eu
umask 077
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
qa="$PWD/.cache/asgi-acceptance/bin/python"
media=$(cd ../output && pwd)
trial=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
printf '%s\n' "$trial"
"$qa" -IB tests/isolated/check_mac_interruption.py --media "$media" \
  --lab "$PWD/build/python-professor-check/ship96/work/Autograde-Python-Lab.zip" --output "$trial"
cat "$trial/ide/summary.json" "$trial/portal/summary.json"
```

- 성공하면 두 요약의 `passed`, `scratch_removed`가 모두 `true`여야 합니다. `production_approved`는 `false`로 유지합니다.
- 앱 준비가 완료된 후 수업 시험이 중단되면 해당 프로세스의 종료를 확인하고 마지막 실행 명령을 같은 `trial`로 다시 실행합니다. `ide/ready.json`과 작업 사본의 경로·소유자·내용·서명·점유 상태를 대조합니다. 이전 포털의 작업 사본은 동일한 시험의 재시도가 성공하면 정리됩니다.
- 앱 준비 표식이 없거나 파일이 바뀌었거나 다른 프로그램이 사용 중이면 기존 사본을 보존하고 원인을 확인합니다. 완료한 폴더를 다음 실습의 출력 경로로 재사용하지 마세요. 원본 설치 ZIP, 실제 사용자 폴더와 홈 디렉터리는 시험 정리 대상에서 제외됩니다.
