# 교수자 요청과 학생 제출이 겹칠 때의 검증

[수업에서의 확인 순서](../operations/teacher-submit.md) · [학생 안내](../guide/teacher-submit.html) · [표준판 결과](assets/seat144/standard/summary.json) · [Google 연동판 결과](assets/seat144/google/summary.json)

**두 판 모두 교수자 요청 여섯 건 중 새 접수로 연결된 건은 한 건입니다.** 학생의 직접 제출, 응답이 끊긴 제출, 다른 창에 해당하는 선행 제출까지 합쳐 각 판의 공식 접수는 네 건입니다. 다른 합성 학생의 접수는 0건입니다.

## 실제로 확인한 동작

Apple Silicon Mac에서 일반 VS Code 1.143.1의 별도 프로필에 확장 0.5.44를 설치했습니다. 서버 ZIP을 한 판씩 새 경로에 설치하고 HTTPS, Next.js, 교수자 및 학생 로그인, 합성 Python 실습 수령·다운로드와 Linux ARM64 채점 작업자 두 개를 사용했습니다. 새 수령 코드로 원래 창의 폴더를 다시 열어 파일 내용과 파일 번호가 유지되는지도 확인했습니다.

| 진행 순서 | 교수자 요청 결과 | 누적 접수 | 이번 점수 / 이전 최고점 |
| --- | --- | ---: | --- |
| 학생이 부분 답안을 직접 제출 | 요청 전 | 1 | [60 / 없음](assets/seat144/standard/score-1.png) |
| ① 학생 거절 | 거절 | 1 | 60 / 없음 |
| ② 공개된 같은 답안의 기존 접수 조회 | 새 접수 미확인 | 1 | 60 / 없음 |
| ③ 학생 수락 후 마지막 단계에서 취소 | 취소 | 1 | 60 / 없음 |
| ④ 다른 답안으로 최종 제출 확인 | 새 접수번호 일치 | 2 | [100 / 60](assets/seat144/standard/score-2.png) |
| 학생이 직접 다시 제출한 응답이 세 번 유실된 뒤 ⑤ 교수자 요청으로 기존 접수 조회 | 새 접수 미확인 | 3 | [60 / 100](assets/seat144/standard/score-3.png) |
| 종료 후 수령 코드 재발급과 재연결 | 요청 없음 | 3 | 60 / 100 |
| ⑥ 제출 확인 중 다른 창이 먼저 접수 | 추가 제출 차단, 새 요청에 접수번호 미연결 | 4 | [100 / 100](assets/seat144/standard/score-4.png) |

- `submission_unconfirmed`는 새 접수를 이 요청에 귀속하지 않았다는 의미입니다. 거절·취소·기존 접수 조회를 제출 완료로 기록하지 않습니다. 접수번호와 시각을 먼저 확인합니다.
- [격리 시험용 중계기](../../tests/isolated/classroom_receipt_link.py)가 응답을 생략하거나 같은 합성 세션에서 다른 요청을 먼저 접수시켰습니다. 다른 PC에서 동시에 로그인한 시험은 아닙니다. 동일한 전송 키는 앞선 접수로 돌아갔고, 뒤늦은 다른 요청은 `409 submission_changed`를 받았습니다. [서버 경합 시험](../../tests/integration/test_codeoss_submission_precondition.py)은 SQLite를 공유하는 요청 경로도 포함합니다.
- 설치한 IDE에서 표시한 점수와 포털 API, 교수자 현황 데이터, 실제 요청 결과를 비교했습니다. 교수자 요청은 [교수자 API](../../tests/isolated/teacher_request_trial.py)를 사용했습니다. 교수자 팝업의 모든 화면 상태를 클릭한 시험은 아닙니다.
- [점수 조회 회귀 시험](../../tests/integration/test_ide_score_refresh.py)에서 공개 전, 불일치, 0점, 새 접수가 끼어드는 경우를 확인했습니다. [서버·웹 시험](assets/seat144/tests.txt)은 관련 Python 검사 397건과 웹 612건입니다. 동시각 정렬은 시계를 고정해 접수 시점부터 같은 시각으로 시험했습니다. [확장 첫 빌드](assets/seat144/first/summary.json)와 [재빌드](assets/seat144/rebuild/summary.json)는 각각 같은 954건을 통과했고 VSIX 지문도 같습니다.
- [학생 안내서](assets/seat144/handout.json)는 Chrome에서 16가지 화면 너비·테마 조합, 키보드 이동, 외부 요청 없음과 A4 한 장을 확인했습니다. [설치 안내](assets/seat144/operator.json)는 두 ZIP 다운로드와 지문, 기존 폴더 보호 및 세 OS 설치 계획만 검사합니다.

## 기록만 대조

저장소 루트에서 실행합니다. 첫 명령은 기록과 안내서만 읽고 두 번째는 보관한 두 ZIP과 VSIX를 함께 확인합니다. 세 번째 명령은 시험 당시 소스와 현재 작업 폴더를 비교합니다. 기록이나 안내서 변경을 탐지하는 시험은 `tests/unit/test_teacher_records.py`에 있습니다.

```bash
python3.12 -ISB tests/isolated/check_teacher_records.py
python3.12 -ISB tests/isolated/check_teacher_records.py --media ../output
shasum -a 256 -c docs/testing/assets/seat144/source.sha256
```

두 번째 결과의 `passed`와 `media_checked`가 참인지 확인합니다. 검토판의 `production_approved`는 거짓입니다. 서버의 버전 번호는 빌드 전용 소스 묶음의 Git 식별자입니다. 현재 저장소 브랜치의 커밋 번호로 사용하지 마세요.

| 대상 | SHA-256 |
| --- | --- |
| [포털 후보판](assets/seat144/server/summary.json) | `1d24b8a289a6b78942e52ee51a2efee941631fc9a074470eebed3c392ed0167d` |
| 표준판 ZIP | `0e787de50b5c675af34f269c0ef8e5e794f8bdceb22a1777c507b277c3c4e2ae` |
| Google 연동판 ZIP | `e6a7e2c888c67c19ff28fdd351bdab54c508406257927a837a552aa34b909f72` |
| 일반 VS Code용 VSIX | `c56514259355ea0dd574fbd6a39d8bdc8ecf1e12b1ff55bc50770c9691899c38` |

## 코드 변경 후 재시험

안내서만 바뀌면 `.cache/asgi-acceptance/bin/python -IB tests/isolated/check_teacher_handout.py`로 검사합니다. 확장 재현에는 고정된 의존성, Node.js 26.13.0과 아래 입력 지문이 필요합니다. 출력과 검증 기록을 섞지 않도록 매번 새 시험 경로를 사용합니다. 아래는 기존 버전 재현 명령입니다. 다른 소스를 출시할 때에는 변경 검토와 새 지문이 필요합니다.

```bash
set -eu
media=$(cd ../output && pwd)
python3.12 -ISB scripts/ide/build_vscode_candidate.py \
  --trial "build/ide-trials/teacher-recheck-$$" --media "$media" \
  --expected-typescript-sha256 79d3073e01b5722c24a08f2804e4a0f235e78af5dfb0fbcb99efbff29fa5caaf \
  --expected-vsix-sha256 c56514259355ea0dd574fbd6a39d8bdc8ecf1e12b1ff55bc50770c9691899c38
```

[설치 시험 준비 조건](vscode-recovery.md#설치-시험-다시-실행)에 맞춘 전용 Mac에서 실행합니다. Python 3.12 시험 환경과 판별 오프라인 의존성, [기록의 채점 이미지](assets/seat144/standard/summary.json)가 필요합니다. 사용 중인 포트를 비우려고 기존 프로세스를 종료하지 마세요.

```bash
set -eu
media=$(cd ../output && pwd)
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
for edition in standard google; do
  trial=$(mktemp -d /private/tmp/aglab.XXXXXXXX)
  echo "$trial/test"
  .cache/asgi-acceptance/bin/python -IB tests/isolated/check_teacher_delivery.py \
    --candidate "$media/Autograde-Portal-Review-9de84a281e7f/candidate" \
    --media "$media" --operator "$edition" \
    --offline "$PWD/build/python-professor-check/roll19/airgap/$edition" \
    --output "$trial/test"
done
```

[첫 시험](assets/seat144/pilot/summary.json)에서 확인창이 닫힌 직후 응답이 도착하기 전 상태를 읽던 문제를 재현하고, 중계기의 실제 응답을 기다려 검증했습니다. 최종판은 점수 목록·상세의 공개 조건을 맞춘 뒤 두 판 모두 재시험했습니다. 성공한 검사의 복사본, [대체한 확장 시험](assets/seat144/superseded.json)과 [대체한 설치 시험 및 서버](assets/seat144/retired.json)의 정리 기록 합계는 **3,345,434,643바이트**입니다. 파일의 논리 크기이며 실제 디스크 여유 공간 증가량은 측정하지 않았습니다. 각 설치 시험의 `scratch_removed=false`는 Docker가 점유한 빈 디렉터리 4개를 남겼다는 뜻입니다. 남아 있는 파일이 없음을 별도로 확인했습니다.

실제 Google 계정 OAuth, Classroom 교과목 연결, 교내 프록시에서의 헤더 전달, 물리 좌석 교대, Windows·Ubuntu의 이번 버전 설치, 서명과 상용 배포 승인은 남아 있습니다. 실제 수업 정보와 운영 서버를 사용하지 않았습니다.
