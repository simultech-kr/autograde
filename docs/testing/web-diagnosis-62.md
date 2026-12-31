# 웹 서버 종료 진단 검증 · R10.49.62

**Ubuntu 24.04 ARM64 가상 장비 표준판에서 모의 수업을 통과했습니다.** 두 번 모두 종료 요청 후 웹 서버가 코드 143을 반환했습니다. 원본 장비 점검 프로그램은 설치와 복원, 재제출을 검사했고 진단 도구는 별도로 두 종료 기록을 확인했습니다. 기관의 실물 장비와 x86-64의 동작은 이 시험으로 확인할 수 없습니다.

[현장 사용법](../operations/web-diagnosis-62.md) · [진단 도구 지문](assets/field82/final-package.json) · [원본 점검 도구](../operations/ubuntu-station-62.md) · [증빙 지문](assets/field82/SHA256SUMS)

## 시험 결과

| 확인한 대상 | 관찰한 내용 |
| --- | --- |
| 빈 시험 환경 | 첫 사전 점검에서 `needs_grader`를 확인했습니다. 시험용 통합 설치본으로 채점 이미지를 등록하고 `ready`를 확인했습니다. 진단 프로그램 자체에는 채점기 설치 옵션이 없습니다. |
| [설치·복원 후 웹 종료](assets/diagnose82-arm-v2/diagnosis.json) | Ubuntu ARM64 표준판, Node.js 26.15.1. 첫 실행과 복원 후 실행에 각각 `stop_requested=true`, `result=exit`, `value=143`이 기록됐습니다. |
| [모의 학생 결과](assets/diagnose82-arm-v2/rehearsal/receipt.json) | 첫 제출 60점, 재제출 100점, 최초 설치 분리 및 백업 복원 뒤 재제출 60점. 웹과 API에서 최신 60점·이전 최고 100점을 확인했습니다. |
| [대조와 정리](assets/diagnose82-arm-v2/summary.json) | Ubuntu에서 원본 보고서 네 파일과 진단 결과를 별도로 대조했습니다. 전용 시험 디스크와 복사한 입력을 정리한 뒤 호스트에서 기록을 다시 대조했습니다. |
| [오류 방지](assets/field82/unit.json) | 실제 제어 프로세스와 합성 자식 프로세스로 종료 요청 없이 반환한 0·5와 신호 종료를 구분했습니다. 기록 누락·순서 오류, 예상 밖의 세 번째 시작, 변경된 프로그램과 잘못된 CPU는 통과할 수 없습니다. |
| [화면과 결과 변경 시험](assets/field82/final-browser.json) | 원본 ARM64 기록으로 성공 화면을 재구성하고 신호 종료·기록 누락·채점기 누락은 합성 예시로 만들었습니다. Chrome에서 네 가지 너비 × 두 테마 × 네 상태를 확인했습니다. 인쇄 각 1쪽, 브라우저 오류와 외부 요청은 0건이었습니다. 점수·종료 기록·운영 승인 값·HTML·원본 영수증을 바꾼 다섯 사례와, 같은 버전·CPU에서 이전에 성공한 보고서 네 파일을 통째로 바꾼 사례를 모두 거부했습니다. |

[통과 화면](assets/field82/passed.png) · [휴대전화에서 신호 종료 예시](assets/field82/signal.png). 두 번째 화면의 신호 11은 화면 검사용 입력입니다. 위 ARM64 시험에서 발생한 오류가 아닙니다.

## 판정 범위

- 점검 대상은 [원본 두 프로그램](../../scripts/receipt_source/institution.py)의 지문으로 정해져 있습니다. 원본 Station이 설치 ZIP을 다시 검사합니다. 진단 프로그램은 동일한 바이트의 점검 도구를 전용 경로에 복사해 실행합니다.
- [관찰용 실행 파일](../../scripts/web_trial_probe.py)은 모의 수업이 만든 전용 환경의 PATH에만 들어갑니다. npm, 빌드, 버전 확인 명령은 본래의 Node.js로 넘깁니다. 원래의 제어 프로세스는 종료할 때 자신을 포함한 프로세스 그룹을 정리하므로 그 종료 신호로 웹 서버의 결과를 추정할 수 없습니다. 관찰용 실행 파일이 직접 시작한 웹 프로세스의 종료 값과 종료 요청 수신 여부만 사용합니다.
- [판정 규칙](../../scripts/web_trial_report.py)은 두 번 모두 종료 요청을 확인하고, 종료 코드 0·143 또는 신호 15일 때만 통과 후보로 봅니다. 종료 요청이 없는 0도 실패입니다. 정지 요청이 있었다는 사실만으로 내부 자원 정리를 보증하지 않습니다. 실제 모의 수업과 원본의 결과 재검증이 모두 필요합니다.
- [저장 실패 시험](assets/field82/publish.json)에서는 이름 충돌, 폴더 교체, 쓰기 공간 부족, 게시 직전 실행 중단을 확인합니다. JSON과 HTML을 각각 임시 파일로 쓰고 내용을 대조한 뒤 JSON을 먼저, 최종 통과 화면을 마지막에 공개합니다. 오류가 나면 이번 호출이 만든 파일만 회수합니다. 강제 전원 차단으로 남은 불완전한 결과는 통과로 인정하지 않습니다.
- [첫 시험](assets/diagnose82-arm/summary.json) 후 검토에서 다른 회차의 보고서가 혼합될 위험을 발견했습니다. 원본 Station은 경과 시간만 제외한 지문을 확인합니다. 최종 도구는 경과 시간을 포함한 `receipt.json` 전체 지문도 대조합니다. 원본이 같은 바이트로 재생성된 경우에는 구별할 수 없습니다.
- `--recheck`는 파일의 일관성을 대조합니다. 전체 결과를 고의로 다시 만든 사실을 판별하는 전자서명이나 재실행 증거가 아닙니다. 빌드 도중의 종료, 포털 전체의 장기 가용성, [별도 x86-64 시험](classroom-62.md#ubuntu-x86-64-신규-설치)의 중단 원인을 이 결과로 추정하지 않습니다.

## 개발 환경에서 재현

Python 3.12, 기존 R10.49.62 개발용 배포 원본, Playwright와 Chrome이 있는 Apple Silicon Mac에서 실행합니다. 가상 장비 검증 자료는 아래 화면 검사에 사용할 수 있도록 개인 식별 정보 없이 보관했습니다. 명령은 새 전용 경로에 도구 한 개와 검사 요약, 화면 두 장을 남깁니다. 임시 설치 ZIP은 검사를 통과한 뒤 제거합니다.

```bash
set -eu
media=$(cd ../output && pwd -P)
run=$(mktemp -d "$PWD/build/diagnose62.XXXXXXXX")
python3.12 -IB scripts/build_station_diagnose.py --output "$run"
python3.12 -IB scripts/build_station_diagnose.py --output "$run" --check
python3.12 -IB tests/isolated/check_station_diagnose.py \
  --tool "$run/Autograde-Diagnose-R10.49.62.pyz" --media "$media" \
  --result "$PWD/docs/testing/assets/diagnose82-arm-v2" --output "$run/browser"
```

[격리 장비 시험 코드](../../tests/isolated/classroom_vm/practice/diagnose82_v2.py) · [원본 자료 지문](assets/diagnose82-arm-v2/SHA256SUMS) · [묶음별 회귀시험](ubuntu-station-62.md#회귀시험과-자동-정리)
