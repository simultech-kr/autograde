# Mac 공용 IDE에서 마지막 창 닫기와 서버 복원 검증

[실습실 운영 절차](../operations/mac-shared-close.md) · [학생 안내](../guide/mac-shared-close.html) · [빌드 기록](assets/seat146/mac-build.json) · [보관 파일 지문](assets/seat146/media.sha256)

2026년 12월 29일 한국 시간 기준입니다. Apple Silicon Mac 한 대에서 합성 학생 A와 B, 분리된 작업 경로 두 곳과 로컬 HTTPS를 사용했습니다. 실습실 전용 앱의 내장 확장은 0.5.45이며 포털은 `f4ae05bfd427`입니다. [표준판](assets/seat146/standard/summary.json)과 [Google 연동판](assets/seat146/google/summary.json)을 한 번에 하나씩 설치하고, 각각 4회 실습과 5건의 공식 접수를 확인했습니다.

## 관찰한 결과

| 순서 | IDE에서 한 일 | 학생·교수자 화면과 대조한 결과 |
| --- | --- | --- |
| A가 첫 자리에서 세 번 제출 | [첫 제출 60점](assets/seat146/standard/score-1.png) → [100점](assets/seat146/standard/score-2.png) → [60점](assets/seat146/standard/score-3.png) | 최신 60점, 이전 최고 100점. 다음 편집 내용을 제출하지 않고 서버에 저장한 후 전용 앱의 시험용 자식 프로세스 강제 종료 |
| B가 같은 자리에서 첫 제출 | 새 수령 코드, 새 템플릿, 통합 터미널 홈과 빈 인증란 확인 | [100점](assets/seat146/standard/score-4.png). 이전 최고점 없음. 창 닫기를 취소하고 코드가 그대로인지 확인한 뒤 서버 저장 표시 확인, 창 닫기 승인 |
| 백업으로 교체 서버 가동 후 A가 다른 경로에서 수령 | 작업본을 새 폴더로 복원, 창 닫기 취소 후 다시 승인 | 저장했던 미제출 코드와 바이트 일치. 제출 3건과 이전 저장 이력이 그대로이며 최신 60점과 이전 최고 100점 확인 |
| A가 원래 자리로 돌아와 추가 제출 | 복원을 미루고 과제 도구에서 연결 확인 후 복원, 예제 실행, 공식 제출 | [최신 100점, 이전 최고 100점](assets/seat146/standard/score-5.png). 학습 홈에서 실습 종료 |

각 실행에서 과제 폴더와 임시 홈이 사라졌으며 시험용 원래 홈의 표식은 그대로였습니다. 접수마다 Nginx를 통과한 이전 접수번호와 요청 키가 일치했고, 응답의 새 접수번호와 학생 포털의 기록을 대조했습니다. 교수자 대시보드 데이터에서 접수 수와 최신 점수를 확인했습니다. [Google 연동판의 B 첫 점수](assets/seat146/google/score-4.png)와 [A의 복원 후 점수](assets/seat146/google/score-5.png)도 같습니다.

![마지막 창 닫기 전 서버 저장 확인](assets/seat146/standard/close-window.png)

실제 닫기는 전용 임시 앱에서 창 닫기 단축키로 실행했습니다. 운영체제의 빨간 버튼을 직접 클릭한 시험은 진행하지 않았습니다. 여러 창, 다시 불러오기, Dock 재활성화와 비공용 동작은 모의 창 서비스 시험입니다. 전원 차단, 실제 두 장비, 브라우저 계정 교대, Google 계정 인증, 공증 및 기관 배포 검증은 남아 있습니다.

## 수정하면서 확인한 사항

- 이전 판의 macOS 창 수명주기에서는 마지막 창을 닫아도 앱이 계속 실행될 수 있었습니다. 공용 Mac은 닫기 승인 후 창이 모두 닫히면 앱을 종료하고, 이때 Dock에서 빈 창을 여는 동작을 막습니다. 열려 있는 세션 안에서의 작업은 다른 OS 사용자로부터 격리되지 않습니다.
- 첫 실습에서 B가 제출 직후 창을 닫았을 때 정식 접수는 있었고 작업 저장본은 생성 전이었습니다. 닫기 안내에 따라 취소하고 작업 서버 저장을 눌러 확인 상태가 보일 때까지 기다리게 했습니다. `save_after_cancel`은 이때 서버 저장 표시와 해당 학생의 작업 저장 기록을 확인했다는 의미입니다. 주기 저장이 이미 완료됐다면 같은 파일을 다시 올릴 필요가 없습니다.
- [실행기와 점검 도구 시험 91건](assets/seat146/node.txt) 및 [패키지·정리 로직 시험 275건](assets/seat146/python.txt)이 통과했습니다. [오프라인 안내서](assets/seat146/guide/summary.json)는 320·390·768·1366px와 두 테마에서 키보드 이동 32회, 가로 넘침, 외부 요청과 출력용 세 구역을 확인했습니다. [작은 화면](assets/seat146/guide/dark-390.png)과 [넓은 화면](assets/seat146/guide/light-1366.png)을 참고하세요.
- [앱 파일 대조](assets/seat146/delivery.json)에서 편집기 모듈 7,444개 중 창 동작을 수정한 3개는 승인 지문에 맞고 나머지는 인라인 소스 맵을 제외한 실행 바이트가 같았습니다. [내장 확장과 일반 VSIX](assets/seat146/shared/summary.json)의 실행 파일 245개도 일치했습니다. 이 검토판은 로컬 임시 서명입니다.
- [정리 기록](assets/seat146/storage.json)의 8,891,972,711바이트는 여러 단계의 임시 파일 크기 합계입니다. 실제 여유 공간 변화는 다를 수 있습니다. [초기 진단 두 건](assets/seat146/retired.json)은 재시험 성공과 지문·점유 상태를 확인한 뒤 정리했습니다. 최종 두 판의 `scratch_removed=false`는 Docker가 점유 중인 빈 폴더가 각 7개라는 뜻입니다. 작업 파일은 남지 않았습니다.

## 기록과 파일 대조

저장소 루트에서 다음을 실행합니다. 기록과 설치물을 다시 읽을 뿐 IDE나 채점 서비스를 실행하지 않습니다. 마지막 명령은 개발 소스가 이 기록 시점과 같은지 대조합니다. 보관 기록은 배포자 서명을 대신할 수 없습니다.

```bash
proof="$PWD/docs/testing/assets/seat146"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
(cd ../output && shasum -a 256 -c "$proof/media.sha256")
shasum -a 256 -c "$proof/source.sha256"
```

## 새 검토판 재현

전용 Mac 시험 계정과 [오프라인 의존성 및 시험 환경](vscode-recovery.md#설치-시험-다시-실행)을 준비합니다. 일반 VS Code는 사용하지 않습니다. 원본 Mac 0.5.42와 검토용 VSIX 0.5.45, 두 포털 ZIP은 검증한 로컬 파일만 사용합니다. 새 빌드에는 별도 구성 목록과 임시 서명이 생기므로 새 지문으로 검사합니다. 이미 설치한 앱과 시험 중인 서버에는 적용하지 않습니다.

```bash
set -eu
umask 077
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
media=$(cd ../output && pwd)
qa="$PWD/.cache/asgi-acceptance/bin/python"
kit=$(mktemp -d "$PWD/build/mac-review.XXXXXXXX")/kit
trial=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
python3.12 -ISB scripts/ide/build_macos_seat.py --media "$media" --output "$kit"
pin=$(python3.12 -ISB -c 'import json,sys; print(json.load(open(sys.argv[1]))["archive_sha256"])' "$kit/mac-build.json")
"$qa" -IB tests/isolated/check_mac_shared_close.py --media "$media" \
  --candidate "$media/Autograde-Portal-Review-f4ae05bfd427/candidate" \
  --mac-ide "$kit/Autograde IDE.app.zip" --mac-sha256 "$pin" \
  --offline "$PWD/build/python-professor-check/roll19/airgap" --output "$trial"
python3.12 -ISB scripts/ide/finish_macos_seat.py --media "$media" --build "$kit" --trials "$trial"
(cd "$kit" && shasum -a 256 -c SHA256SUMS)
"$qa" -IB tests/isolated/check_mac_close_guide.py --guide "$kit/START.html" --output "$trial/guide"
```

시험이 중단되면 성공 기록부터 확인합니다. 추출에 성공했으나 `shared/summary.json`이 없는 경우에만 새 시험 경로로 바꾸고 `--reuse`에 해당 시험의 `shared/work-…` 경로 한 곳을 지정할 수 있습니다. 복사한 ZIP과 앱 전체가 일치하고 점유가 풀려야 재사용합니다. 일반 사용자 앱을 이 경로에 넣지 마세요. 재사용 경로의 원자적 이동은 작은 합성 앱으로 두 번 연속 이동과 잘못된 지문 거부를 별도로 확인했습니다.
