# 갱신한 학교 서버와 실습실 점검 검증

[기관 담당자 절차](../operations/service-lab.md) · [배포 ZIP과 구성 지문](assets/grade227/kit.json) · [시험 결과](assets/grade227/summary.json)

기존 학교판 `3d1ca87cd4ba` 전용 도구는 `81c570880dc0`에 사용할 수 없습니다. 이번 점검기는 원래 학교판의 **수령 기록**과 새 판의 **설치 결과**를 구분합니다. 구판·신판에서 서로 반대쪽 서버 점검기를 실행한 네 번의 시험이 모두 `release`로 중단됐고 좌석용 파일은 발행되지 않았습니다.

## 실행 환경과 관찰 결과

| 확인한 내용 | 표준판 | Google 연동판 |
| --- | --- | --- |
| 새 설치 경로에서 로컬 HTTPS와 Python 채점 | [신규 설치](assets/grade227/live/standard.json) | [신규 설치](assets/grade227/live/google.json) |
| 기존 수업을 갱신한 직후 현장 점검과 재제출 | [갱신](assets/grade227/upgrade-standard.json) | [갱신](assets/grade227/upgrade-google.json) |
| Mac에서 확인한 패키지 수 | 79 | 87 |
| 갱신 후 이전 최고점 → 최신 점수 | 학생 A 100 → 60, B 60 → 100 | 학생 A 100 → 60, B 60 → 100 |

- **Mac 실기** · Apple Silicon Mac의 시험 전용 설치 폴더 4개에서 로컬 HTTPS 서버를 실행했습니다. 설치마다 같은 Mac에서 두 좌석 명령을 각각 실행했습니다. 서버 내부·HTTPS와 좌석에서 각 8개 항목을 확인했습니다. [신규 설치 시험](assets/grade227/live/summary.json)에서 잘못된 요청 지문과 신뢰되지 않은 인증서를 거부했습니다. 시험 인증서를 신뢰하도록 설정한 뒤 재시도가 성공했습니다. 담당 교수자의 관리자 상세 진단 접근은 403으로 거절됐습니다. 관리자 7개 항목과 Python 예제의 정답 100점·오답 0점을 확인했습니다.
- **갱신 후 대조** · 갱신 전후 채점 집계와 수업 자료를 비교하고 새 설치와 갱신 설치의 구성 명세 지문과 표준화한 결과를 대조했습니다. 두 학생의 접수는 2건에서 4건, 보고서는 2판에서 3판, 개인 마감은 1건에서 2건이 됐습니다. 이전 세션 거부, 다른 학생의 자료 접근 거부, 성적표와 동의 철회 유지, 최신·최고점 내보내기와 백업 대조를 확인했습니다. [복귀와 새 경로 복원](attachment-update.md)은 별도 시험입니다.
- **구성 명세** · 표준판과 Google 연동판 각각 Mac ARM64, Ubuntu 24.04 ARM64·AMD64 입력을 대조했습니다. 새 서버 원본, 애플리케이션 패키지와 변경 파일은 최신 설치 ZIP을 사용했습니다. 외부 의존성이 기존 기준과 일치할 때만 해당 기준을 재사용합니다. 설치 입력 명세와 실제 설치 결과는 서로 다른 문서입니다. 직접 고지 미확인 항목 5개와 재배포 검토는 남아 있습니다.
- **화면** · [Chrome 159 시험](assets/grade227/ui/summary.json)에서 설치판과 기종 6개 조합, 밝은 화면·어두운 화면과 너비 320~1366 픽셀을 포함한 504개 화면을 확인했습니다. 잘못된 사전 점검표 90건, 같은 크기의 변형 ZIP, 이전 점검 번호, 만료된 진단과 비동기 처리 중 초기화를 포함합니다. [실기 결과로 재생](assets/grade227/replay/summary.json)할 때는 민감한 요청 번호·실행 번호와 시각을 합성값으로 치환해 보관한 자료를 사용했습니다. 브라우저 시각을 맞추고 화면이 발급한 점검 번호만 연결했습니다. 좌석 오류 시 진행 차단, 재시도, 다른 설치판의 관리자 진단 거절, 관리자 확인 취소 시 교수자 확인 해제, 인쇄와 다시 저장을 확인했습니다.
- **회귀 시험** · [284건 통과](assets/grade227/regression.json). 첫 실행에서는 구판 검사기가 현재 개발판의 배포 스크립트를 읽어 7건이 중단됐습니다. 당시 설치 원본 두 개에서 같은 지문의 배포 스크립트를 읽고 별도 경로에서 텍스트로 대조했습니다. 구판 검사기의 10건과 나머지 274건을 모두 다시 실행했습니다. 현재 배포 코드와 구판 검증 기준은 변경하지 않았습니다.

[수령 화면](assets/grade227/ui/start.png) · [검수 항목](assets/grade227/ui/practice.png) · [두 좌석](assets/grade227/ui/seats.png) · [최종 기록](assets/grade227/replay/complete.png)

## 기록 대조

저장소 루트의 Bash에서 실행합니다. 이전 학교판과 갱신판 ZIP을 유지하세요. 다음 검사는 학교 데이터, 실제 서버, Docker와 브라우저를 열지 않습니다.

```bash
set -eo pipefail
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade227"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/maintenance/current_portal.py --media "$media" --json |
  cmp - docs/testing/assets/grade225/final/freshness.json
python3.12 -ISB scripts/build_service_lab.py --media "$media" --check |
  cmp - "$proof/kit.json"
for pair in records:live ui:ui replay:replay; do
  python3.12 -ISB "tests/isolated/check_service_lab_${pair%:*}.py" --media "$media" --verify |
    cmp - "$proof/${pair#*:}/summary.json"
done
python3.12 -ISB tests/isolated/check_service_lab_transition.py --media "$media" |
  cmp - "$proof/summary.json"
```

새 회귀시험이 필요한 경우 pytest를 갖춘 Python 3.12 환경에서 `python3.12 -IB tests/isolated/check_service_lab_suite.py --media "$media" --output "$PWD/build/새시험이름"`을 실행합니다. 완료된 시험의 임시 경로는 자동 정리됩니다. [정리 범위](../operations/build-storage.md#학교-서버-갱신-후-실습실-점검)를 확인하세요.

## 현장 확인이 필요한 항목

학교 수령 자료와 사용자 확인은 모의 입력입니다. 두 좌석을 한 Mac에서 별도 프로세스로 시험했으므로 실제 PC 두 대의 연결과 공용 좌석 교대를 보장하지 않습니다. 실물 Ubuntu 서버, 교내망과 인증서, Windows·Mac·Linux 학생 PC, 외부 Google 계정, 학교별 최신판 서명·고지 및 인수 절차를 확인하기 전까지 운영 출하는 보류합니다.
