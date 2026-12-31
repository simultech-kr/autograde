# 채점 중단 점검기 검증

[담당자 안내](../operations/grading-check.md) · [실행 파일과 ZIP 지문](assets/grade220/package.json) · [설치 없이 대조한 결과](assets/grade220/reuse.json)

## 확인 결과

Apple Silicon Mac에서 아래 **4개 설치 조합**에 각기 새로운 합성 수업을 구성했습니다. 점검기 ZIP의 실행 파일과 동일한 바이트를 사용했습니다. 학교 계정, 실제 답안, 기존 서버는 사용하지 않았습니다.

| 설치판 | 표준판 | Google 연동판 |
| --- | --- | --- |
| `7e38d1d20d87` | [기존 접수로 복구](assets/grade220/7e38d1d20d87-standard.json) | [기존 접수로 복구](assets/grade220/7e38d1d20d87-google.json) |
| `3d1ca87cd4ba` | [기존 접수로 복구](assets/grade220/3d1ca87cd4ba-standard.json) | [기존 접수로 복구](assets/grade220/3d1ca87cd4ba-google.json) |

1. 보관 중인 설치 ZIP과 오프라인 의존성으로 설치했습니다. 내부 주소와 로컬 HTTPS에서 포털, Next.js, 교수자 로그인, 학생 초기화, API를 포함해 각각 8개 경로를 확인했습니다.
2. 교수자가 Python 과제를 등록하고 합성 학생이 과제를 수령했습니다. 이 시험 서버 전용 채점 엔진 연결만 일시적으로 끊고 정답을 한 번 제출했습니다. Docker 자체는 중단하지 않았습니다.
3. HTTP 202로 접수된 후 채점이 중단됐습니다. 결과 조회에는 점수가 없었고 교수자 화면에서 0점으로 처리되지 않았다는 문구를 확인했습니다. 점검기는 종료값 1과 격리 실행 오류 한 건을 반환했습니다. 이 사례의 이벤트는 `sandbox_execution_failed`입니다. 실제 원인이나 세부 단계를 이 코드만으로 확정하지 않습니다.
4. 연결을 복원한 뒤 이전 작업 종료와 엔진 상태를 확인했습니다. 교수자 상세 HTML에 제출 ID, 확인란과 복구 버튼이 있는지 대조하고 인증된 폼으로 요청했습니다. 첫 요청은 303, 같은 요청의 반복은 409였습니다. 기존 접수증과 답안 지문은 유지됐습니다.
5. 학생용 결과 API에서 100점을 확인했습니다. 점검기는 전체와 수업에서 미해결 0건, 해당 접수에서 공개 기록 1건을 반환했습니다. 점검 전후 채점 기록과 학생 응답이 일치했습니다. 서비스 종료 후 SQLite 무결성과 외래 키를 확인했습니다.

**확인 범위**는 로컬 HTTPS 요청과 실제 채점, 반환된 교수자 HTML, 학생용 API입니다. IDE 창을 직접 조작하거나 실제 Google 로그인을 진행하지 않았습니다. Ubuntu 설치 메타데이터와 SQLite는 모의 설치로 검증했습니다. [기존 Ubuntu AMD64 중단](classwork-ubuntu.md#amd64-진행-상태)의 원인은 미확정이며 이 시험으로 해결 여부를 판단하지 않습니다.

## 보고서와 회귀시험

- [회귀시험](assets/grade220/regression.json) 23개 모듈 636건 통과, 건너뜀 0건. 채점 이벤트, 복구 이력, 접수증 누락, 설치 파일 불일치, SQLite WAL, 보고서 저장과 기록 대조를 포함합니다.
- [Chrome 검사](assets/grade220/browser.json)에서 5개 상황, 폭 320~1,366px 8종, 두 테마의 80개 조합을 확인했습니다. 가로 넘침과 외부 요청은 없었고 최소 명암비는 5.88대 1이었습니다. 키보드 이동과 A4 출력도 확인했습니다.
- [밝은 테마 예시](assets/grade220/screens/light.png) · [어두운 테마 예시](assets/grade220/screens/dark.png). 예시 집계는 레이아웃 시험용으로 구성한 수치입니다.

## 기록 대조

저장소 루트에서 진행합니다. 원본 ZIP과 검증 자료를 읽습니다. 학교 설치 경로나 실행 중인 서버에 접근하지 않습니다.

```bash
MEDIA="$(cd ../output && pwd -P)"
EVIDENCE="$PWD/docs/testing/assets/grade220"
(cd "$EVIDENCE" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$EVIDENCE/source.sha256"
(cd "$MEDIA" && shasum -a 256 -c "$EVIDENCE/media.sha256")
python3.12 -ISB scripts/maintenance/grading_records.py --media "$MEDIA"
```

`mac_drills=4`와 `installed_now=false`를 확인합니다. 이 검사는 점검기 ZIP을 메모리에서 재구성해 비교하고 설치 ZIP에서 포털 원본, 서버 패키지, 설치판 정보를 꺼내 보관된 모의 수업 결과와 대조합니다. 독립적인 출하 서명이나 새 설치 성공을 의미하지 않습니다. 소스가 바뀌면 검토 당시 자료에서 확인합니다.

## 다시 시험할 때

QA용 Python 3.12 환경에서 pytest, Playwright와 설치된 Chrome을 사용합니다. 화면 검사는 `--screens` 없이 실행하면 기존 이미지를 유지합니다.

```bash
QA="$PWD/.cache/asgi-acceptance/bin/python"
"$QA" -IB tests/isolated/check_grading_report.py
```

실제 시험이 필요한 경우에만 Apple Silicon Mac에서 한 번에 한 판씩 실행합니다. 위 `MEDIA`와 `QA` 변수를 유지합니다. 검토판과 같은 로컬 Docker Desktop 엔진, 준비된 채점 이미지와 [Mac 갱신 시험 환경](classwork-update.md)이 필요합니다. `DOCKER_HOST`, `DOCKER_CONFIG`, `DOCKER_CONTEXT`를 따로 지정한 셸에서는 실행하지 않습니다.

```bash
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
edition=standard
version=7e38d1d20d87
tmp="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
tool="$tmp/check_grading.pyz"
pin="af92b95cd67b624bcdd418a15907f30606431170440db8497fd773e15105044c"
unzip -p "$MEDIA/Autograde-Grading-Check-29.zip" Autograde-Grading-Check-29/check_grading.pyz > "$tool"
"$QA" -IB tests/isolated/check_grading_live.py --media "$MEDIA" \
  --tool "$tool" --tool-sha256 "$pin" --release "$version" --operator "$edition" --check
```

입력 대조가 끝나면 같은 셸에서 다음 명령으로 시험합니다. `--output`은 존재하지 않는 시험 전용 경로만 허용합니다. 다른 조합은 새 임시 폴더로 시작하고 `edition`에 `google`, `version`에 `3d1ca87cd4ba`를 필요한 대로 지정합니다.

```bash
"$QA" -IB tests/isolated/check_grading_live.py --media "$MEDIA" \
  --tool "$tool" --tool-sha256 "$pin" --release "$version" --operator "$edition" \
  --output "$tmp/test" --offline "$PWD/build/python-professor-check/roll19/airgap/$edition"
```

시험이 성공하면 `summary.json`의 `passed`와 `stopped`가 참입니다. `scratch_removed`가 거짓이면 `retained_empty_directories=4`와 실제 빈 경로를 확인합니다. 첫 예비 시험은 복구 후 남는 첫 시도의 사본 때문에 자동 정리가 중단됐습니다. 해당 합성 수업의 접수·원본·복구·종료 기록을 확인해 정리하고 시험기를 보완했습니다. 최종 네 조합에서는 같은 확인과 정리가 자동으로 진행됐습니다. 임시 파일 크기 합계 2,755,984,985바이트는 파일 기준 수치입니다. 실제 디스크 가용량 증가분은 측정하지 않았습니다. [정리 범위](../operations/build-storage.md#채점-중단-점검기)를 확인하세요.
