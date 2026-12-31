# 최초 제출과 재제출 경로 검증

[전산 담당자 절차](../operations/submission-route.md) · [표준판 설치 기록](assets/seat145/standard/summary.json) · [Google 연동판 설치 기록](assets/seat145/google/summary.json) · [파일별 SHA-256](assets/seat145/media.sha256)

**실습실 PC에서 최초 제출만 통과하는 경우를 재현했습니다.** 합성 요청의 이전 접수번호를 항상 `none`으로 바꾸자 최초 제출은 HTTP 200, 재제출은 HTTP 400이 됐습니다. 설치 서버의 명령과 별도 PC용 프로그램이 같은 오류를 보고했습니다. 운영 화면의 [데스크톱](assets/seat145/light-1366.png)과 [모바일](assets/seat145/dark-390.png) 예시는 같은 오류를 합성해 렌더링한 것입니다.

## 확인한 동작

| 검사 | 결과 |
| --- | --- |
| [서버·진단·패키지 회귀 검사](assets/seat145/final-suite.txt) | 728건 통과. 이전 포털 점검 ZIP도 당시 모듈을 사용해 보관 지문과 대조 |
| [실제 Nginx 전용 경로](assets/seat145/nginx.txt) | Python 기본 서버와 ASGI 각각 통과. 정상·요청 키 제거·기준 헤더 제거·고정값 치환, 재시도와 요청 수 대조 |
| [확장 빌드](assets/seat145/first/summary.json)와 [재현 빌드](assets/seat145/rebuild/summary.json) | 같은 961건을 각각 통과. VSIX와 시험한 JavaScript 지문 일치 |
| [설치 안내](assets/seat145/operator.json) | 두 판의 브라우저 다운로드와 지문, 기존 폴더 보호, Ubuntu·macOS·Windows WSL2 설치 계획 확인 |
| [운영 화면](assets/seat145/ui.json) | 320~1600px 밝은·어두운 테마 12가지. 오류 상세 열기와 복구 후 초점·펼침 유지, 화면 조회만으로 추가 점검 요청 없음 |
| [실습실 점검 ZIP](assets/seat145/kit.json) | 8가지 화면 조합. 명령 생성, 잘못된 주소 거절, 복사 성공·실패 대체 동작을 가상 클립보드로 확인 |

설치 시험은 Apple Silicon Mac에서 표준판과 Google 연동판을 각각 새로 설치해 차례로 실행했습니다. VS Code 1.143.1에 일반 확장 0.5.45를 설치하고 학생 두 명의 합성 분반에서 Python 실습을 수령했습니다. Nginx·Next.js·서버와 Linux ARM64 채점 작업자를 함께 사용했습니다. 학생의 실제 UI와 교수자 요청 API, 채점 결과 및 포털 데이터를 대조했습니다. 두 판 모두 다음과 같았습니다.

1. 첫 답안은 60점이었습니다. 학생 거절, 같은 답안 조회, 마지막 제출 창 취소는 접수를 늘리지 않았습니다.
2. 교수자의 저장·제출 요청을 수락한 뒤 중계기에서 접수 기준 헤더를 제거했습니다. 새 확장은 오류를 표시했고 보호를 해제한 추가 전송 없이 중단했습니다. 기존 1건과 60점이 유지됐습니다.
3. 설정을 정상으로 돌리고 별도로 승인해 100점을 받았습니다. 학생 직접 재제출 시 응답을 세 번 유실시켰지만 새 접수는 한 건만 생겼습니다. 새 수령 코드로 다시 열었을 때 이번 60점과 이전 최고 100점이 보였습니다.
4. 다른 창에 해당하는 요청을 중계기로 먼저 접수시켰습니다. 늦은 요청은 HTTP 409로 거절됐습니다. 교수자 요청 7건 중 해당 요청이 직접 만든 접수는 한 건입니다. 학생 공식 접수는 총 4건, 점수는 60 → 100 → 60 → 100, 다른 학생은 0건이었습니다.

두 위치 모두 설정을 복구하면 점검 요청이 각각 HTTP 200이었습니다. 설치 시험의 로컬 인증서는 2시간짜리여서 만료 경고와 종료 코드 2도 확인했습니다. 이 결과를 기관의 전체 준비 완료로 해석하지 마세요.

## 제출 형식과 적용 경계

- 새 확장은 `POST /v1/assignments/{id}/submissions`의 `Idempotency-Key`에 `ag1~원래키~SHA256(기준값)`을 넣고 `Autograde-Expected-Latest`를 하나 보냅니다. 기준값은 `none` 또는 확인한 최근 접수번호입니다. 서버는 압축 파일을 읽기 전에 형식과 값이 일치하는지 검사합니다. 수동 재전송도 원래 기준으로 진행합니다.
- 종전 서버는 `~`를 허용하지 않아 거절합니다. 새 서버는 기존 제출 형식도 처리합니다. 기존 확장에는 새 보호를 소급 적용하지 않습니다. 저장과 접수 조회의 키는 그대로입니다. 지문은 헤더 누락과 값 불일치를 검출하며 사용자 인증을 대신하지 않습니다. 두 헤더를 모두 새 값으로 다시 만드는 프록시까지 방어한다고 가정할 수 없습니다.
- 경로 점검은 `POST /v1/assignments/AutogradeReadiness/submissions`에만 로그인 없이 길이 0의 합성 요청을 보냅니다. 각 점검에서 새로 만든 값과 응답이 일치할 때만 성공합니다. 실제 제출, 학생 답안과 접수번호, 로그인 정보를 사용하지 않습니다.

## 기록과 파일 대조

저장소 루트에서 실행합니다. 첫 두 명령은 보관 기록과 설치 파일, 다음 명령은 설치 묶음의 소스까지 대조합니다. 마지막 명령은 개발 중인 파일과 이번 시험 시점의 차이를 검사합니다. 기록 자체는 서명이 아닙니다.

```bash
proof="$PWD/docs/testing/assets/seat145"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
(cd ../output && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/build_portal_candidate.py verify \
  --candidate ../output/Autograde-Portal-Review-f4ae05bfd427/candidate \
  --candidate-sha256 41d6efb9b4b940ba96ee3b624b89915dbcd47873c6dc668583fb960745469b0c
shasum -a 256 -c "$proof/source.sha256"
```

## 재시험

실습실 점검 ZIP만 만들려면 `python3.12 -ISB scripts/build_public_check.py --submission-kit --output 새경로.zip`을 실행합니다. `--submission`은 점검 프로그램만 만듭니다. [화면 시험](../../tests/isolated/check_submission_kit.py)에는 Chrome과 Playwright가 설치된 격리 환경을 사용합니다.

[실제 설치 시험 준비 조건](vscode-recovery.md#설치-시험-다시-실행)을 갖춘 전용 Mac에서 다음 절차로 재현할 수 있습니다. `station`은 점검 ZIP을 미리 풀어 둔 위치에 맞춥니다. `--station` 옵션은 이번 판의 프로그램과 설치판 지문을 선택합니다. 실서버 주소 입력은 지원하지 않습니다.

```bash
set -eu
media=$(cd ../output && pwd)
qa="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
"$qa" -IB tests/isolated/check_submission_kit.py "$media/Autograde-Submission-Check-f4ae05bfd427.zip"
station="$media/Autograde-Submission-Check-f4ae05bfd427/check-submission.pyz"
for edition in standard google; do
  trial=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
  echo "$trial/test"
  "$qa" -IB tests/isolated/check_teacher_delivery.py \
    --candidate "$media/Autograde-Portal-Review-f4ae05bfd427/candidate" \
    --station "$station" --media "$media" --operator "$edition" \
    --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" --output "$trial/test"
done
```

이번 확장 빌드 두 번과 두 판의 설치 시험에서 정리한 임시 파일의 논리 크기 합은 **1,734,445,739바이트**입니다. Mac의 Docker가 점유한 빈 경로는 각 판에 4개씩 보존했습니다. 실제 디스크 여유 공간 변화는 측정하지 않았습니다. 실패한 시도의 자료나 학생 폴더는 이 자동 정리에 포함하지 않습니다.

**남은 인수 조건**은 실제 학교 프록시와 별도 물리 좌석 두 대, Windows·Ubuntu 실기기 및 관리형 IDE, 해당 기관의 실제 인증서, Google 계정과 Classroom, 승인된 서명 및 배포입니다. `f4ae05bfd427`은 검토용 소스 묶음의 버전으로, 저장소의 개발 브랜치 커밋이 아닙니다.
