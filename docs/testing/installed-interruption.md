# IDE 0.5.46 설치 시험과 파일 대조

[학생과 실습실 담당자 안내](../operations/installed-interruption.md) · [이전 서버 중단 시험](graded-interruption.md) · [공용 Mac 시험 절차](mac-shared-close.md) · [출시 판단 기준](../operations/commercial-readiness.md)

2026년 12월 30일 한국 시간에 Apple Silicon Mac 한 대에서 수행했습니다. 합성 수업과 임시 프로필, 로컬 HTTPS 연결만 사용했습니다.

| 조합 | 확인한 범위 | 확인하지 않은 범위 |
| --- | --- | --- |
| 일반 VS Code 1.143.1 + 미서명 0.5.46 VSIX + 개발판 포털 `d64f24d1fd3d` | IDE 및 웹에서 각각 채점이 중단된 뒤 원래 접수로 복구, 새 수령 코드로 다시 로그인, 별도 제출과 이전 최고점 | 다른 OS, 외부 서버, Marketplace 설치·갱신 |
| Mac 공용 앱 + 내장 확장 0.5.46 + 포털 설치판 `f4ae05bfd427` | 표준판과 Google 연동판에서 로컬 계정 수령, 두 학생의 교대, 작업 복원, 채점 이력과 종료 정리 | 실제 Google 로그인, 공용 앱의 채점 중단 시나리오, 두 물리 좌석 사이의 이동 |

이후 [공용 Mac 앱과 개발판의 통합 시험](mac-interruption.md)에서도 학생 교대 중 채점 복구와 미제출 코드의 분리를 확인했습니다. 아래의 이전 설치판 조합과 시험 범위를 구분하세요.

## 웹과 IDE로 제출한 접수의 복구

[설치 검사](../../tests/isolated/check_installed_interruption.py)는 개인 파일과 분리한 프로필에 VSIX를 설치해 실행 파일 245개를 대조합니다. 테스트용 채점 작업자에서 해당 실행만 한 번 실패하도록 설정합니다. 운영 중인 Docker나 서버를 재시작하지 않습니다. 웹은 Chrome에서 실제 화면으로 접속했고, IDE 제출 횟수는 별도 Nginx가 성공 응답 상태만 기록해 확인했습니다.

| 제출 순서 | 확인한 동작 | 이번 점수 | 이전 최고점 |
| --- | --- | ---: | ---: |
| 1. IDE | 빈 폴더에서 수령하고 답안 작성 후 제출. 채점 중단 후 같은 파일로 **기존 접수 확인**을 선택하고 교수자가 해당 접수로 복구 | 60 | 없음 |
| 2. 웹 | IDE에서 저장한 코드와 같은 소스를 브라우저에서 실행한 뒤 제출. 채점 중단 후 새 수령 코드로 IDE에 재접속. 파일 묶음이 달라 일치를 단정하지 않고 웹 접수를 조회한 뒤 교수자가 복구 | 100 | 60 |
| 3. IDE | 답안을 수정하고 명시적으로 새 제출을 선택. 앞선 두 번호와 다른 접수로 채점 | 60 | 100 |

[설치 결과](assets/seat164/installed.json)에서 확인한 공식 접수는 총 3건이고 두 번의 복구 과정에서 추가된 접수는 0건입니다. 두 경우 모두 결과 탭에 **기존 접수 확인 · 추가 제출 없음**과 원래 접수번호가 함께 보여야 통과합니다. 복구 전후 서버 접수증도 비교했습니다. 두 번째 학생의 제출은 0건입니다. 확장 제거 후 개인 작업 파일을 대조하고 시험 프로필과 합성 작업 폴더를 정리했습니다.

## 공용 Mac의 교대와 재시작

[표준판](assets/seat164/standard.json)과 [Google 연동판](assets/seat164/google.json)에서 각각 실습 4회, 공식 접수 5건을 확인했습니다. 매번 IDE와 포털의 점수를 대조했습니다.

1. A가 60점, 100점, 60점을 받은 뒤 미제출 변경 사항을 서버에 저장했습니다. 시험용 IDE를 비정상 종료했습니다.
2. 같은 위치에서 B가 새 템플릿으로 시작하고 이전 최고점 없이 첫 점수 100점을 받았습니다. 창 닫기를 취소하고 저장 상태를 확인한 뒤 닫았습니다.
3. 백업으로 교체 서버를 띄우고 다른 경로에서 A의 미제출 코드를 복원했습니다. 수정본은 바이트까지 일치했고, 이번 60점과 이전 최고 100점이 보였습니다. 새 접수는 없었습니다.
4. 원래 위치에서 A가 복원을 미룬 뒤 도구로 다시 복원하고 제출했습니다. 이번 100점과 이전 최고 100점이 표시됐습니다. 종료 후에는 모든 실습 공간이 비어 있었습니다.

[점수와 종료 창 12장의 파일 지문](assets/seat164/screens.json)이 기존 0.5.45 시험의 해당 화면과 모두 일치해 동일한 이미지를 다시 저장하지 않았습니다. [A의 최신 점수와 이전 최고점](assets/seat146/standard/score-3.png), [B의 첫 점수](assets/seat146/google/score-4.png), [마지막 창 닫기](assets/seat146/google/close-window.png)를 볼 수 있습니다.

최초 시도에서는 표준판을 통과한 뒤 Google 연동판의 두 번째 실습에서 신뢰 설정 직후 학습 홈의 수령 입력란을 기다리다 시간이 초과됐습니다. 코드 발급 전이었습니다. [화면 검사](../../tests/isolated/test_python_mac_desktop.py)가 신뢰 완료를 기다리고 열린 설정 창을 닫은 뒤 학습 홈을 확인하도록 수정했습니다. 앱이나 인증 정책은 변경하지 않았습니다. [검증한 사본](assets/seat164/shared.json)을 재사용해 두 판을 순서대로 다시 시험했습니다. 시간 초과의 근본 원인은 확정하지 않았습니다.

## 빌드와 용량

- [첫 빌드](assets/seat164/first.json)와 [재빌드](assets/seat164/rebuild.json)에서 각각 확장 시험 971건을 통과했습니다. 두 VSIX의 전체 SHA-256과 시험한 JavaScript 지문이 일치합니다.
- [Mac 앱](assets/seat164/mac.json)과 [전달 파일](assets/seat164/delivery.json)의 내장 확장을 VSIX와 대조했습니다. [안내서](assets/seat164/guide.json)는 Chrome 오프라인 모드에서 320·390·768·1366px 두 테마, 키보드 이동 32회와 인쇄 화면을 확인했습니다.
- [Python 시험 355건](assets/seat164/backend.json), [전달 파일 확인 13건](assets/seat164/delivery-tests.json), [Node.js 시험 90건](assets/seat164/node.json)이 통과했습니다. 안내서를 고친 뒤 결과 창과 학습 홈에서 각각 사용하는 버튼을 구분해 검사했습니다.
- [임시 파일 정리 내역](assets/seat164/storage.json)의 합계는 9,524,095,594바이트입니다. 시험 작업 폴더에 남은 파일은 0개이며 빈 폴더 25개는 유지했습니다. 같은 디스크 공간을 여러 번 사용하므로 최대 점유량이나 실제 디스크 여유분 증가량으로 해석할 수 없습니다. [중단 사본](assets/seat164/retired.json)은 같은 앱으로 재시험이 완료된 뒤 생성 당시와 동일한 전용 폴더인지, 파일이 변경되거나 사용 중인지 대조하고 정리했습니다. 채점 도구가 점유한 빈 디렉터리는 보존했습니다. 시험 로그, 학생별 접수번호, 화면 원본, 계정과 코드는 이 문서에 복제하지 않았습니다.

## 기록만 대조

설치 파일을 다시 풀거나 새 수업을 만들지 않습니다. 저장소 루트에서 실행하세요. 이전 버전의 설치 파일만 있다면 첫 번째 괄호 명령으로 검증 기록 자체를 확인합니다. 소스 변경 이후에는 당시 소스와의 차이를 먼저 확인하고 변경 범위에 따라 다시 시험합니다.

```bash
set -eu
records="$PWD/docs/testing/assets/seat164"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$records/source.sha256"
python3.12 -ISB scripts/ide/check_receipt_delivery.py --media ../output
python3.12 -ISB scripts/portal_source_bundle.py --inspect | python3.12 -ISB -c 'import json,sys
from pathlib import Path
root = Path("docs/testing/assets/seat164")
def read(stem):
    return json.loads((root / (stem + ".json")).read_bytes())
a, b, r, m = map(read, ["first", "rebuild", "installed", "mac"])
assert a["tests"] == b["tests"] == 971 and a["tested_js_sha256"] == b["tested_js_sha256"]
assert a["vsix_sha256"] == b["expected_vsix_sha256"] == b["vsix_sha256"] == r["vsix_sha256"] == m["vsix_sha256"]
assert all(s["passed"] and s["scratch_removed"] and not s["production_approved"] for s in [a,b,r,m,read("shared")])
assert json.load(sys.stdin)["inputs_sha256"] == r["inputs_sha256"]
assert r["current"] == [60,100,60] and r["previous_best"] == [None,60,100]
assert r["official"] == 3 and r["receipt_tabs_checked"] == r["ide_posts"] == r["recovery_requests"] == 2
assert not r["peer_submissions"] and r["personal_file_preserved"] and r["temporary_profile_removed"]
assert read("delivery")["archive_sha256"] == read("shared")["mac_ide_sha256"] == m["archive_sha256"]
for name in ("standard","google"):
    x = read(name)
    assert x["passed"] and x["synthetic"] and not x["production_approved"] and x["mac_ide_sha256"] == m["archive_sha256"]
    assert x["empty_after_exit"] == 4 and x["interrupted_exits"] == 1 and x["unique_receipts"] == 5
    assert [[z["seat"],z["score"],z["previous_best"]] for z in x["scores"]] == [
        ["A",60,None],["A",100,60],["A",60,100],["B",100,None],["A",100,100]]
assert read("guide")["views"] == 8 and not read("guide")["errors"] and not read("storage")["remaining_work_files"]
assert read("backend")["passed"] == 355 and read("delivery-tests")["passed"] == 13 and read("node")["pass"] == 90
print("0.5.46 · 검토판 대조 통과")'
```

## 다시 시험하기

[시험 환경](vscode-recovery.md#설치-시험-다시-실행)과 [기존 Mac 검토판 준비](mac-shared-close.md)를 먼저 확인하세요. 일반 사용자 계정, Python 3.12, 로컬 의존성, VS Code, Chrome, Nginx, Docker 시험 이미지가 필요합니다. 별도 작업 폴더와 비어 있는 로컬 서비스 포트를 사용합니다. 두 GUI 시험은 순서대로 실행합니다. 이전 설치 파일 대조가 목적이라면 위의 검사만으로 충분합니다.

```bash
set -eu
umask 077
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
media=$(cd ../output && pwd)
qa="$PWD/.cache/asgi-acceptance/bin/python"
run=$(mktemp -d "$PWD/build/receipt.XXXXXXXX")
ts=a2faadeddc8936de60bd8545cab918cbc1950650e37e24d786264b2e0ebd33ac
vsix=bc8ea4dd7a85dc590e404399ea17475e7d021c1ff25da6d7a597d0bc3f2e4684
python3.12 -ISB scripts/ide/build_vscode_candidate.py --media "$media" \
  --trial "$PWD/build/ide-trials/${run##*/}" --expected-typescript-sha256 "$ts" --expected-vsix-sha256 "$vsix"
"$qa" -IB tests/isolated/check_installed_interruption.py --media "$media" \
  --lab "$PWD/build/python-professor-check/ship96/work/Autograde-Python-Lab.zip" --output "$run/installed"
kit="$run/mac"
trial=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
python3.12 -ISB scripts/ide/build_macos_seat.py --extension 0.5.46 --media "$media" --output "$kit"
pin=$(python3.12 -ISB -c 'import json,sys;print(json.load(open(sys.argv[1]))["archive_sha256"])' "$kit/mac-build.json")
"$qa" -IB tests/isolated/check_mac_shared_close.py --extension 0.5.46 --media "$media" \
  --candidate "$media/Autograde-Portal-Review-f4ae05bfd427/candidate" \
  --mac-ide "$kit/Autograde IDE.app.zip" --mac-sha256 "$pin" \
  --offline "$PWD/build/python-professor-check/roll19/airgap" --output "$trial"
python3.12 -ISB scripts/ide/finish_macos_seat.py --extension 0.5.46 --media "$media" --build "$kit" --trials "$trial"
(cd "$kit" && shasum -a 256 -c SHA256SUMS)
"$qa" -IB tests/isolated/check_mac_close_guide.py --extension 0.5.46 --guide "$kit/START.html" --output "$trial/guide"
```

- VSIX를 재빌드할 때 두 번째 지문 옵션을 빼면 새 파일을 만들려고 시도합니다. 기존 전달 폴더에 다른 내용이 있으면 덮어쓰지 않습니다. 재현 검사라면 두 지문을 모두 유지하세요.
- VSIX 빌드나 일반 VS Code 설치 시험이 실패했다면 전용 경로를 기록하고 **실패한 명령만 같은 경로에서** 다시 실행합니다. 성공 후 조건이 일치하는 이전 실패 사본을 정리합니다. 새 `run`을 생성해 전체 절차를 반복하면 같은 작업으로 인식되지 않습니다.
- Mac 시험을 다시 시작할 때는 [검증한 추출 폴더 재사용](mac-shared-close.md) 절차를 따릅니다. 배포하기 전 실제 물리 좌석과 서명된 앱으로 다시 검증해야 합니다. 새로 서명하거나 다시 만든 앱은 파일 지문이 달라질 수 있으므로 별도 버전의 인수 기록이 필요합니다.
