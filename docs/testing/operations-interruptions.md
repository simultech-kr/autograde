# 수업별 채점 중단 확인 시험

2026년 12월 31일 · [운영 담당자 안내](../operations/operations-interruptions.md) · [설치 ZIP과 소스 지문](assets/grade221/package.json) · [개발 작업 파일 정리 기록](assets/grade221/storage.json)

## 결과

**합성 수업 검토판 `e27cbae6b282`**입니다. 실서버의 버전, 실제 Google 인증, 실제 수강생의 제출 또는 학교 출하 승인을 확인하는 시험과 구분합니다.

| 확인한 범위 | 결과 |
| --- | --- |
| [개발 소스 회귀시험](assets/grade221/regression.json) | 36개 모듈 1,254건 통과. 24시간 경과, 재시도 후 재중단, 다른 분반, 조회 권한, 연결 누락, 중복 접수 방지, 운영자용 오류 구분, 파일 보존·복원 포함 |
| [표준판과 Google 연동판](assets/grade221/editions.json) | 각 ZIP의 Python 패키지를 임시 경로로 꺼내 각각 619건 통과. 이전 과제 보관·복원·마감 연장 시험도 포함 |
| [설치·제작 입력 확인](assets/grade221/freshness.json) | 개발 입력 488개와 제작 입력 19개가 검토판과 일치. 설치용으로 다시 쓰는 안내 파일 2개를 제외한 486개, Python 모듈 284개를 두 ZIP에서 각각 대조 |
| [현재 판 확인 명령](assets/grade221/freshness-tests.json) | 입력 변경, 설치본·기록 불일치와 재검사 실패 등 9건 통과 |
| [Chrome 화면과 복구 요청](assets/grade221/browser.json) | 로컬 서비스에서 화면 3개 × 너비 8종 × 테마 2종. 키보드, JavaScript 없는 이동, 새로고침, 외부 요청 0건과 캐시 금지 확인 |

같은 시나리오를 각 판에서 다시 실행했기 때문에 위 시험 수를 합쳐 서로 다른 기능의 수로 해석하지 않습니다. 성공한 프로그램 제작과 세 가지 자동 시험의 작업 폴더가 모두 정리됐습니다. [다시 꺼낼 수 있는 파일과 보존할 원본](../operations/build-storage.md#구버전-설치-작업-파일과-검증용-사본)을 확인하세요.

## 브라우저에서 확인한 흐름

로컬 전용 서비스와 합성 개인 관리자 세션을 사용했습니다. 동일한 합성 학생의 두 접수를 작업자 중단과 전체 채점 시간 부족 상태로 전환했습니다. 운영 현황의 수업별 링크를 키보드로 열고 두 접수의 제출 파일명과 확인란을 대조했습니다. 최신 답안부터 각각 복구 요청을 보냈습니다. 두 응답 모두 303으로 원래 접수 상세로 돌아왔습니다.

미해결 건수는 2 → 1 → 0, 대기 건수는 0 → 1 → 2로 바뀌었습니다. 접수증 두 건의 내용과 총수는 동일했습니다. 집계 응답에는 학생·수업·제출 식별자와 실패 원문이 없었습니다. 실제 작업자는 기동하지 않았으므로 이 시험은 재채점 대기열 등록까지 확인합니다. 실제 채점과 결과 공개까지 검증한 [이전 설치판의 시험 기록](grading-check.md)을 새 판의 시험 실적으로 옮기지 않습니다.

| 화면 | 데스크톱 | 모바일 |
| --- | --- | --- |
| 서버·실습실 운영 | [밝은 테마](assets/grade221/screens/board-light.png) | [어두운 테마](assets/grade221/screens/board-dark.png) |
| 수업별 채점 중단 | [밝은 테마](assets/grade221/screens/courses-light.png) | [어두운 테마](assets/grade221/screens/courses-dark.png) |

## 기록 대조

저장소 루트에서 실행합니다. 첫 세 검사는 보존한 자료와 검사 시점의 파일을 비교합니다. 출시 이후 소스가 바뀌었다면 개발 파일을 되돌리는 대신 보관 원본과 변경 내용을 확인합니다.

```bash
M="$(cd ../output && pwd -P)"
U="$PWD/docs/testing/assets/grade221"
(cd "$U" && shasum -a 256 -c SHA256SUMS)
(cd "$M" && shasum -a 256 -c "$U/media.sha256")
shasum -a 256 -c "$U/source.sha256"
python3.12 -ISB scripts/maintenance/current_portal.py --media "$M"
```

`current_portal.py`는 해당 검토판에 고정한 별도 제작 기록과 저장소 입력을 사용합니다. 무결성 검사에 실패하면 어느 설치본도 자동 삭제하거나 운영에 적용하지 않습니다. 기설치 서버의 설치 기록과 현재 수업의 호환성은 현장에서 별도로 대조하세요.

QA 환경에서 화면 또는 설치 ZIP 시험만 반복하려면 아래 명령을 사용합니다. 두 번째 명령은 새 출력 폴더에만 기록합니다.

```bash
PY="$PWD/.cache/asgi-acceptance/bin/python"
C="$M/Autograde-Portal-Review-e27cbae6b282/candidate"
PIN="92ce111a2bd04af64af0ea5b66c944480a70aadb87063a06d703100f153d63f6"
"$PY" -IB tests/isolated/check_interruption_board.py
"$PY" -IB tests/isolated/check_interruptions_release.py \
    --candidate "$C" --candidate-sha256 "$PIN" \
    --output "$PWD/build/interruption-check-$(date +%Y%m%d-%H%M%S)"
```

## 이전 설치판의 AMD64 관찰

이번 검토판과 별도로, [이전 갱신 시험](classwork-ubuntu.md#표준판의-첫-시험에서-중단된-지점)의 실패 자료와 시험 경로를 유지합니다. 해당 시험은 `3d1ca87cd4ba`에서 `7e38d1d20d87`로 갱신하는 두 판 전용입니다. 첫 시도는 갱신 전 접수 후 중단됐습니다. 당시 자료로 서버 오류의 세부 원인을 확정할 수 없습니다.

[두 조합의 준비 기록](assets/grade221/preflight.json)에 CPU, VM 입력, 설치본과 점검기 지문을 고정했습니다. 합성 제출의 원래 결과를 유지하면서 중단된 경우에만 접수별 진단을 조회합니다. 제출 식별자는 메모리에서 사용합니다. 기록에는 정해진 오류 분류와 제한된 구간의 컨테이너 이벤트 수만 남깁니다. 진단 결과가 없더라도 원래 실패를 성공으로 바꾸지 않습니다.

```bash
python3.12 -ISB tests/isolated/classroom_vm/grading_progress.py --media "$M" --json
```

이 명령은 게스트를 시작하지 않습니다. `writing`은 실행기와 Docker에서 같은 로그를 열고 있다는 뜻입니다. 마지막으로 확인한 단계가 그대로여도 별도 작업을 시작하지 마세요. `waiting`은 해당 에디션을 아직 시작하지 않았다는 뜻입니다. `failures`가 2이면 두 기록을 유지하고 중단합니다. 새 폴더를 만들어 제한을 우회하지 마세요. 두 판의 증거가 모두 확인돼도 실물 AMD64 장비에서의 수업 인수는 별도입니다.
