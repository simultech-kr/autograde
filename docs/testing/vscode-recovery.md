# 실제 VS Code 설치 후 접수 응답 유실 시험

[학생 안내서](../guide/vscode-receipt.html) · [설치와 교수자 대응](../operations/vscode-recovery.md) · [점검 공지 화면 시험](maintenance-notice.md)

**두 판에서 각각 네 건씩 공식 제출을 확인했습니다.** 일반 VS Code 1.143.1과 확장 0.5.43을 Apple Silicon Mac의 전용 프로필에서 실행했습니다. 새 포털의 [표준판](assets/seat143/standard/summary.json)과 [Google 연동판](assets/seat143/google/summary.json)은 별개의 빈 데이터베이스, HTTPS 루프백, Nginx, Next.js, Python 서버, 채점 작업자 2개를 사용했습니다. 합성 계정과 실제 Python 예제 채점을 사용했습니다.

## 무엇을 확인했나

학생 두 명 가운데 한 명만 과제를 받았습니다. 수령 후 다운로드를 취소하고 다시 내려받은 뒤, VS Code에서 코드를 편집하고 실행해 네 차례 제출했습니다. 아래 결과는 두 판에서 같았습니다.

| 상황 | 확장에서 보낸 제출 요청 | 새 접수 | 최신 점수 | 이전 최고점 | 확인한 행동 |
| --- | ---: | ---: | ---: | ---: | --- |
| 정상 접수 | 1 | 1 | [60](assets/seat143/standard/score-1.png) | 없음 | 첫 제출에서 이전 점수 없음 |
| 접수됐지만 응답 유실, 첫 조회도 실패 | 3 | 1 | [100](assets/seat143/standard/score-2.png) | 60 | 첫 조회 실패 시 재전송 창이 열리지 않음. 다시 검토하자 원래 번호 확인 |
| 세 번 모두 서버에 도달하지 않음 | 4 | 1 | [60](assets/seat143/standard/score-3.png) | 100 | 미접수 두 번 확인 후 시험 자동화가 같은 요청 전송을 승인. 네 번째 전송에서 처음 접수 |
| 접수 응답 유실 후 직접 조회 | 3 | 1 | [100](assets/seat143/standard/score-4.png) | 100 | 접수 여부 확인으로 기존 번호를 조회. 추가 전송 없음 |

- 판마다 전송 시도 11회 중 3회는 서버 앞에서 차단됐습니다. 서버에 도착한 8회 중 신규 4건과 같은 번호를 반환한 재시도 4건을 확인했습니다. 요청 키와 압축된 답안의 지문은 같은 요청 안에서 유지됐습니다. 다른 학생은 계속 0건이었습니다.
- [로컬 시험 중계기](../../tests/isolated/receipt_link.py)는 이번 시험의 Nginx 설정 사본과 전용 소켓에서만 작동합니다. 응답 유실은 접수 API가 반환한 성공 응답을 중계기가 HTTP 503으로 바꾸어 재현했습니다. 실제 장비를 끄거나 운영 서버에서 트래픽을 변경하지 않았습니다.
- [접수 확인 필요](assets/seat143/standard/unconfirmed.png) 상태에서 학습 홈의 직전 점수 영역이 보이지 않았습니다. 복구 후 학생 포털 API의 접수번호·점수·이전 최고점 번호와 점수, IDE의 표시값, 교수자 현황 데이터의 제출 횟수·최신 번호와 점수를 매번 대조했습니다. 별도 결과 탭과 교수자 화면의 모든 시각적 상태, 작업자 내부 실행 횟수는 이 시험으로 판정하지 않습니다.
- 각 서버에서 설치 루트에 매일의 점검 시각을 설정하고 내부 웹과 HTTPS의 공지 응답을 확인했습니다. [점검 전후 안내 화면](maintenance-notice.md)은 별도의 개발 소스 시험입니다. 실제 점검 타이머에 의한 서비스 중단, 재부팅과 장비 교대는 남은 시험입니다.
- [설치 안내](assets/seat143/operator.json)는 Chrome 320·375·768·1366px에서 두 판의 선택, 링크, 지문과 가로 넘침을 대조했습니다. 375px에서 실제 다운로드, 새 경로 준비와 기존 폴더 보호를 확인했습니다. Ubuntu·macOS·Windows WSL2의 설치 계획을 읽었습니다. 이 검토판의 실제 서버 설치와 제출 시험은 macOS에서 수행했습니다.
- [학생 안내서](assets/seat143/guide.json)는 밝고 어두운 화면 16가지, 키보드 이동, 확장 문구 17개, 외부 요청 0건과 A4 한 장 출력을 확인했습니다. [패키지와 기록 시험 221건](assets/seat143/tests.txt)은 파일 누락·변경과 링크 대체 거부를 포함합니다.

## 기록만 대조

저장소 루트에서 Python 3.12로 실행합니다. 첫 명령은 기록과 안내서를 대조하고 두 번째는 보관한 파일도 검사합니다. IDE와 서버를 실행하지 않고 압축 파일을 디스크에 풀지 않습니다.

```bash
python3.12 -ISB tests/isolated/check_recovery_delivery.py
python3.12 -ISB tests/isolated/check_recovery_delivery.py --media ../output
shasum -a 256 -c docs/testing/assets/seat143/source.sha256
```

`verified`와 두 번째 결과의 `media_checked`를 확인합니다. `production_approved`는 거짓입니다. 소스 목록은 당시 구현의 지문입니다. 코드가 변경됐으면 보관 기록과 현재 소스의 검증 결과를 구분하세요.

| 내부 검토판 | SHA-256 |
| --- | --- |
| [포털 후보판](assets/seat143/server/summary.json) | `bf90555207e2e5a54a251d6ae01c491a0e8e1655c8076cd6344b0c04f2844582` |
| 표준판 ZIP | `7acf09a554e2e0657c6c5c4fc1b28d0f9147a96a9a88fe16bac26975ca020908` |
| Google 연동판 ZIP | `a596612fd5a3a967f47e1324dff61ed3af7702488afbe4cfc77c2a320b2e7066` |
| VSIX 0.5.43 | `79e51591af2aefc4e3cd9ba3acd292f3de9241dab207911b37deb16063c759ac` |

포털 `4d5bfa436284`는 선별한 설치·빌드 입력을 묶은 별도 Git 스냅샷입니다. 작업 브랜치의 커밋 번호와 구별하세요. 초기 서버 빌드에서 `maintenance_notice.js`가 수업 키트의 wheel 허용 목록에서 누락된 것을 수정하고 두 판을 다시 만들었습니다. VSIX는 [첫 빌드](assets/seat143/first/verified.json)와 [재빌드](assets/seat143/rebuild/verified.json)에서 각각 확장 시험 935건을 통과하고 같은 파일을 만들었습니다. 두 빌드의 시험 항목은 같습니다. 버전과 변경 기록은 빌드 사본에만 적용하며 기존 내장 확장 0.5.42와 분리합니다.

## 설치 시험 다시 실행

Apple Silicon Mac의 별도 시험 계정에서 Python 3.12, Playwright, cryptography, Node.js 26.13.0, Nginx, 서명된 일반 VS Code, Chrome과 Docker를 준비합니다. 이 저장소의 시험용 환경 경로를 예시로 사용합니다. 전용 오프라인 의존성 폴더에 판별 `npm`과 `wheels`, Docker에 [시험 기록](assets/seat143/standard/summary.json)의 `image` 지문과 일치하는 Python 채점 이미지가 필요합니다. TCP 18080~18082와 시험 잠금용 UDP 18082가 사용 중이면 다른 시험 장비를 이용합니다.

```bash
set -eu
umask 077
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
media=$(cd ../output && pwd)
candidate="$media/Autograde-Portal-Review-4d5bfa436284/candidate"
qa="$PWD/.cache/asgi-acceptance/bin/python"
python3.12 -ISB tests/isolated/check_recovery_delivery.py --media "$media"
"$qa" -IB tests/isolated/check_vscode_receipt_guide.py
for edition in standard google; do
    trial=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
    echo "$trial/test"
    "$qa" -IB tests/isolated/check_vscode_recovery.py \
      --candidate "$candidate" --media "$media" --operator "$edition" \
      --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" \
      --output "$trial/test"
done
```

[시험기](../../tests/isolated/check_vscode_recovery.py)는 원래 VSIX와 설치 ZIP의 지문, 설치된 확장 실행 파일 245개, 채점 결과와 제거 후 답안 파일의 보존을 확인합니다. 성공 시 기록을 다시 읽은 뒤 파일을 정리합니다. Docker가 사용 중이면 `scratch_removed=false`, `retained_empty_directories=4`와 남은 파일 0개를 확인합니다. 실패한 시험은 원인 조사와 대체 검증이 끝날 때까지 보존합니다.

[첫 빌드 정리](assets/seat143/first/cleanup.json), [재빌드 정리](assets/seat143/rebuild/summary.json), 두 판의 실제 시험과 [대체된 서버 빌드](assets/seat143/superseded.json)에서 정리한 파일의 논리 크기 합은 1,746,462,092바이트입니다. 실제 여유 공간 변화는 측정하지 않았습니다.

## 현장 적용 전

이 기록에는 실제 Google 계정 인증, 교내 프록시와 물리 좌석, 다른 OS의 실제 설치, 서명·라이선스 승인 및 배포가 포함되지 않습니다. Google 연동판은 기능 포함 여부와 학번 로그인 경로를 확인했습니다. 학생의 동일 창 내 수동 재전송 외에 교수자 요청과 여러 창의 동시 제출도 별도 시험해야 합니다.
