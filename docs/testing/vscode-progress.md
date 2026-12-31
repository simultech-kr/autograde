# 일반 VS Code에서 수령한 과제를 다시 열고 제출하기

[개인 PC 설치 안내](../operations/vscode-progress.md) · [검증 기록](assets/seat111/summary.json) · [점수 화면과 기록의 지문](assets/seat111/SHA256SUMS) · [공용 Mac IDE 시험](mac-progress.md)

2026년 12월 29일 한국 시간 · Apple Silicon Mac 한 대 · VS Code 1.143.1 · Autograde 0.5.42 · 기관용 Python 표준판 `98d4db2c0858`

## 확인 결과

일반 VS Code의 새 프로필에 미서명 내부 시험용 VSIX를 로컬 CLI로 설치했습니다. 확장 목록에 지정한 ID와 버전 한 건이 표시됐고 설치된 실행 파일과 리소스 245개의 경로와 SHA-256이 VSIX와 일치했습니다. 기존 사용자 설정, 시스템 인증서와 실제 수업에는 접근하지 않는 조건으로 진행했습니다.

| 공식 제출 | 이번 점수 | 이전 제출 중 최고점 | 학생 화면 |
| --- | --- | --- | --- |
| 첫 답안 | 60점 | 미표시 | [첫 제출](assets/seat111/score-1.png) |
| 편집기 재시작 후 수정 | 100점 | 60점 | [두 번째 제출](assets/seat111/score-2.png) |
| 첫 답안 내용으로 다시 제출 | 60점 | 100점 | [세 번째 제출](assets/seat111/score-3.png) |

![세 번째 제출은 60점이고 이전 최고점은 100점인 VS Code 화면](assets/seat111/score-3.png)

학생에게 보이는 이번 점수와 이전 최고점을 각각 학생 포털 API의 접수번호와 점수에 대조했습니다. 교수자 대시보드 데이터의 최신 접수번호, 최신 점수와 누적 제출 횟수도 확인했습니다. 세 건의 접수번호는 모두 달랐고 같은 수업의 다른 합성 학생은 0건이었습니다. 캡처에는 점수 영역만 남겼습니다.

1. 빈 시험용 수업 폴더만 신뢰하고 학습 홈에 수령 코드를 입력했습니다. 시작 방법을 취소한 뒤 **서버 과제·자료 다운로드 → 과제 받기**에서 이어갔습니다. 원본과 같은 `main.py`가 열렸고 접수는 0건이었습니다.
2. 자전거 대여료 과제의 31분 예제를 매번 로컬에서 실행했습니다. 1·3회는 0으로 불일치, 2회는 500으로 일치했습니다. 매 제출마다 본인 작업물 확인을 거쳤습니다.
3. 첫 채점 후 과제 도구를 한 번 펼쳤습니다. 서버 연결을 확인해 화면이 갱신된 뒤에도 도구가 열려 있었습니다.
4. 초안을 저장하고 VS Code 프로세스를 종료한 뒤 같은 프로필과 폴더로 다시 실행했습니다. 이전 점수가 보이지 않았고 수령 코드 입력란은 비어 있었습니다. 새 코드로 **기존 과제 이어서 열기**를 선택했습니다. 파일 위치, 파일 식별 번호와 초안 내용이 유지됐으며 새 사본과 추가 접수는 없었습니다.
5. 세 번째 채점 후 서버를 정상 종료하고 시험 프로필에서 확장을 제거했습니다. 설치 목록은 비었고 마지막 작업 파일은 그대로였습니다. 일반 VS Code는 확장 제거 후에도 파일이나 캐시가 남을 수 있습니다. 시험 도구가 확인을 마친 뒤 전용 프로필을 정리했습니다.

## 설치 없이 확인

저장소 루트에서 실행합니다. `../output`에는 [일반 VS Code 묶음](../operations/vscode-progress.md#설치-전-확인)과 `Autograde-Portal-Python-98d4db2c0858/Autograde-Portal-standard.zip`이 있어야 합니다.

```sh
python3 -ISB scripts/ide/check_macos_progress.py --media ../output --vscode
```

`verified: true`면 위 두 파일과 보관한 시험 기록, 세 점수 이미지가 대조됐습니다. 앱 설치, 서버 시작, 과제 제출은 하지 않습니다. `production_approved: false`는 내부 평가용이라는 뜻입니다.

## 설치부터 재현

전산 담당자는 [설치 시험 준비](installed-rubrics.md)를 참고합니다. Apple Silicon 시험 계정에 데스크톱 VS Code, Python 3.12와 Playwright, pytest, 프로젝트 의존성, Node.js 26, Nginx, Docker와 아래 채점 이미지를 준비하세요. `OFFLINE`에는 표준판의 `wheels`와 `npm/_cacache`가 들어 있는 경로를 지정합니다. 현재 운영 서비스가 없는 시험 Mac에서 실행합니다.

```sh
set -eu
umask 077
MEDIA="$(cd ../output && pwd)"
: "${OFFLINE:?표준판 오프라인 의존성 경로를 지정하세요}"
IMAGE="docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
WORK="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
echo "$WORK"
python3 -IB tests/isolated/check_vscode_progress.py \
  --vsix "$MEDIA/Autograde-VSCode-0.5.42-3caecae7/autograde-vscode-0.5.42-local-preview.vsix" \
  --archive "$MEDIA/Autograde-Portal-Python-98d4db2c0858/Autograde-Portal-standard.zip" \
  --image "$IMAGE" --offline "$OFFLINE" --output "$WORK/test"
```

시험 도구는 로컬 HTTPS 주소 두 개와 단기 시험 인증서를 사용합니다. 개인 프로필과 분리된 임시 편집기를 두 번 실행하며 서명 검사나 TLS 검증을 끄지 않습니다. 시험 중에는 창을 조작하지 마세요. 성공하면 `$WORK/test`에 검증 기록과 점수 화면 세 장이 남습니다. 실패하면 해당 시도의 진단 자료를 보존합니다. 임시 폴더에는 인증 자료가 포함될 수 있어 통째로 공유하지 마세요.

## 재시도와 저장 공간

첫 실행에서 세 번째 제출 직전 시험 도구가 학습 홈 뒤에 가려진 편집기를 기다렸습니다. 코드 탭을 먼저 선택하고 파일 경로를 대조하도록 수정했습니다. 두 번째 실행은 세 건을 대조한 뒤 가상 머신이 빈 채점 폴더를 사용 중이어서 정리가 멈췄습니다. 마지막 실행은 검증을 마친 뒤 일반 파일 725,100,055바이트를 자동 정리했습니다. `scratch_removed: false`와 `retained_empty_directories: 4`는 가상 머신이 잡고 있던 빈 폴더 네 개를 남겼다는 뜻입니다. 전체 폴더를 정리하면 `scratch_removed: true`입니다.

[정리 기록](assets/seat111/storage.json)에는 최종 점검과 문제 해결 뒤 정리한 이전 시도, [회귀시험 322건](assets/seat111/regression.json)을 포함합니다. 세 번의 설치 시험에서 사용 중이던 빈 디렉터리는 합계 12개였습니다. 정리한 2,210,262,407바이트는 여러 번 만든 파일의 논리 크기를 합한 값입니다. 실제 디스크 여유 공간은 별도로 측정했습니다. [자동 정리 조건](../operations/build-storage.md#일반-vs-code와-설치형-채점-서버를-확인할-때)에서 보존 범위를 확인하세요.

## 확인 범위

이 시험에서 교수자 화면과 학생 포털은 데이터와 응답 경로를 대조했습니다. 설치 메뉴의 마우스 조작, 실제 학교 네트워크, Google 로그인, 공개 Marketplace 배포, 다른 OS와 VS Code 최소 지원 버전은 별도 검증이 필요합니다. 실습실 좌석을 교대할 때는 [전용 앱 절차](../operations/mac-progress.md)를 따르세요.
