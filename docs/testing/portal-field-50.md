# R10.49.50 실습실 성능과 기관 평가 자료 검증

[담당자 안내](../operations/portal-field-50.md) · [첫 화면](assets/field50/handoff-1366.png) · [모바일](assets/field50/handoff-320.png) · [기존 수업 갱신·복원](portal-ux-release.md) · [사용자 화면 비교](portal-task-return.html)

2026년 12월 27일 한국 시간에 전용 Ubuntu 24.04.5 LTS ARM64 가상 머신에서 **모의 학생 20명이 동시에 제출하고 재제출하는 시험을 4회** 진행했다. 160건 모두 최신 접수와 점수를 확인했다. 학교 장비, 실제 학생 또는 외부 Google 계정을 사용하지 않았다.

## 교수자가 기다리는 접수와 학생이 확인하는 점수

각 행의 네 숫자는 해당 회차 20명 중 **최장 시간**이다. 접수는 요청부터 응답까지, 점수는 같은 요청부터 학생 포털의 HTTPS 조회에 해당 접수의 최신 점수가 포함될 때까지다. 두 열을 더하지 않는다. 실제 브라우저 표시 시간과 교내망 지연은 포함하지 않았다.

| 설치판과 측정 원본 | 작업자 | 첫 접수 | 재접수 | 첫 점수 | 재제출 점수 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [표준판](../../scripts/distribution_inputs/classroom-4950/workers4/standard/report.json) | 4 | 1.752초 | 1.990초 | 28.802초 | 29.032초 |
| [Google 연동판](../../scripts/distribution_inputs/classroom-4950/workers4/google/report.json) | 4 | 1.930초 | 1.644초 | 26.968초 | 27.680초 |
| [표준판](../../scripts/distribution_inputs/classroom-4950/workers8/standard/report.json) | 8 | 2.133초 | 1.968초 | 25.184초 | 26.008초 |
| [Google 연동판](../../scripts/distribution_inputs/classroom-4950/workers8/google/report.json) | 8 | 2.054초 | 1.658초 | 25.099초 | 27.341초 |

**판단** — 두 설정 모두 이번 모의 수업의 30초 기준 안에 들어왔다. 작업자 4개에서 가장 늦은 점수는 기준까지 0.968초만 남았다. 8개에서는 최장 점수 조회가 짧아졌지만 첫 접수는 두 판 모두 더 오래 걸렸다. 각 조건은 한 번씩 측정했다. 실제 장비에서는 4개부터 시작해 8개와 비교하고, CPU·메모리 사용량과 실제 학내망 지연을 함께 보고 결정한다. 동시 사용자 정원이나 응답 시간을 보증하는 자료로 사용할 수 없다.

- [작업자 4개](assets/field50/ubuntu-4.txt)와 [8개](assets/field50/ubuntu-8.txt)를 별도 부팅했다. 작업자 수가 다른 두 시험을 동시에 실행하지 않았다. Python 3.12.3, Node.js 26.15.1, Docker 29.1.3을 사용했다. 표준판과 연동판은 각기 다른 서버와 의존성 지문을 확인했다.
- 실제 Docker 채점기와 분리된 학생 세션을 사용했다. 첫 1분 동안 채점 중에는 1초, 대기 중에는 3초 간격으로 조회했다. 이후 조회 간격은 15초다. 요청 제한과 서버 혼잡으로 재시도한 건은 네 회차 모두 0이었다.
- 각 회차에서 10명은 점수가 오르고 10명은 내려갔다. 최신·이전 접수, 코드 버전, 이전 최고점과 교수자 피드백을 대조했다. 같은 요청을 8건 다시 보냈을 때 새 접수는 늘어나지 않았다. 개인별 자료 다운로드, 임시본 복원, 타인 자료 접근 거부와 로그아웃도 검사했다.
- [교수자 링크 검사](../../tests/isolated/portal_review_returns.py)는 점수 조회를 마친 뒤 20명의 이전·최신 접수 각각에서 제출 이력과 소스를 열었다. 과제, 공개 상태와 정렬을 유지하는 목록 링크 및 코드에서 해당 접수로 돌아가는 링크가 모두 일치해야 시험을 통과한다. 응답에 포함된 임의 주소를 따라가지 않는다.

## 두 좌석 점검과 별도 복원

[실습실 화면](assets/field50/entry-1280.png) · [375px](assets/field50/entry-375.png) · [320px](assets/field50/entry-320.png) · [개발팀 예시 차단](assets/field50/sample-320.png) · [분반 전환 문제](assets/field50/check-320.png) · [인쇄용 점검표](assets/field50/print-blank.png)

- [Chrome 검사](assets/field50/desk.json)에서 ZIP 안과 밖의 시작 화면을 다섯 너비로 열었다. 같은 순서의 상단 메뉴, 키보드 이동, 한국 시간 표시, 이전 판 점검표 거부, 측정 교체 후 재확인, 30초 초과 시 보류, 네 예시를 현장 기록으로 쓰지 못하는 동작을 확인했다. 320·1280px, 밝은·어두운 테마와 두 시작 화면을 조합한 8가지 조건에서 점검표 저장·불러오기 및 A4 한 장 인쇄도 검사했다. 표준판 12개, Google 연동판 13개 항목의 실제 좌석 점검은 기관이 수행한다.
- [x86-64 도구](assets/field50/emulated.txt)는 Mac에서 에뮬레이션한 Ubuntu에서 압축 파일 직접 실행 및 압축 해제 후 실행으로 두 판을 대조했다. 중첩 Docker 모의 수업과 잘못된 의존성 조합은 거부됐다.
- [과제 제출·복원](assets/field50/restore.json)에서는 Mac Chrome과 Linux amd64 채점기로 두 판 모두 60점 → 100점, 이전 최고점 60점, 교수자 화면 증감 +40점을 확인했다. 교수자 다운로드 두 건이 원래 제출 코드와 같고 각 파일에서 해당 접수로 돌아갔다. 별도의 오프라인 Ubuntu x86-64 컨테이너에서 백업을 복원하고 파일 재다운로드, 타인 접근 거부와 보관 후 식별자 삭제를 확인했다. 복원 컨테이너 자체에서는 다시 채점하지 않았다.

## 배포 파일과 검토 자료

**정정 안내** · 기존 검토 ZIP은 목록과 개별 문서의 배포판 표기가 달랐습니다. [R10.49.50 개별 근거 50건 정정과 원본 검증](portal-compact.md#기존-검토-기록-정정)을 확인하세요. 기존 수령 지문과 검사 입력은 그대로 유지합니다.

[SHA-256 목록](assets/field50/SHA256SUMS) · [시작 화면 검사](assets/field50/handoff.json) · [서명 도구와 목록](assets/field50/receiving.json) · [구성요소 증빙](assets/field50/evidence.json) · [모바일 검토 화면](assets/field50/board-320.png) · [인계 기록](assets/field50/review.json)

1. [실행 파일 비교](assets/field50/matching.json)에서 실습실 시험 ZIP과 결과를 넣은 최종 ZIP의 16개 항목 중 13개가 같았다. 바뀐 파일은 `START.html`, `RESULTS.html`, `SHA256SUMS`다. CPU별 실행기·서버·채점 도구와 의존성은 같았다. 최종 ZIP으로 ARM64·x86-64용 화면을 4개 크기씩 다시 확인했다.
2. 기관 평가용 **START.html**에서 실제 ZIP 다섯 개를 키보드로 저장한 뒤 지문을 대조했다. JavaScript 없이 오프라인으로 320~1366px 9개 너비, A4 1쪽을 확인했다. 원본 `SHA256SUMS`의 지문은 `d6b7f5f04f911f99db4c11e290990946ef773145befadc4be171af5ca7c4aa32`다. 별도로 확인한 발행자 정보를 사용해야 한다.
3. 운영자 ZIP의 서명 검증을 터미널과 Chrome 6개 너비에서 시험했다. 임시 키의 정상 조합만 통과했다. 다른 판 서명, 크기가 같은 변조 파일, 누락 등 9가지 조합은 거절했다. 시험 키는 제거했다. 발행자 서명은 포함하지 않았다.
4. 서버 원본 2개, 설치판과 갱신판, npm·Python 고정 목록과 고지 원문을 대조했다. 검토 대상 254개 중 원문 미연결 6건, 독립 버전 미확인 8건, 적용 범위 확인 24건이 남아 있다. Ubuntu 두 CPU와 기존 Mac 자료에서 추가 대조할 파일 12개를 포함해 **검토할 항목은 총 50건**이다. 이 수치는 구성요소 총수와 별개다. 검토 화면은 열 가지 너비·테마 조합에서 상태 저장과 JSON·CSV 내보내기, 잘못된 기록 거부를 확인했다.
5. 이 목록은 특정 설치본의 검토 범위에 한정한다. 실제 학교 장비의 설치 내역, Windows·WSL, 운영체제와 채점 이미지, 전체 의존성 및 재배포 권리는 추가 검토가 필요하다. 공급자에게 문의를 발송하지 않았다.

## 개발팀 재현

배포, 부하 시험 기록, 접수별 복귀 링크, 서명 도구, 구성요소와 복원 관련 회귀 검사 **438건**이 통과했다. [실행 범위와 결과](assets/field50/regression.json)에 검사한 모듈과 집계값을 기록했다. 전체 제품의 모든 기능이나 실습실 실제 운영을 보증하는 결과로 사용하지 않는다.

저장소 루트에서 Python 3.12를 사용한다. `OUT`은 이전 .49 실습실 ZIP, 두 .50 설치판, 운영자 ZIP, 이전 비교 패키지와 검토 원본이 있는 상위 폴더다. `NEW`는 아직 없는 독립적인 실습실 배포 경로다. CLI의 기본값은 기존 판의 재현을 위해 유지하므로 버전을 지정한다.

```bash
python3.12 -ISB scripts/build_portal_room.py --target 50 \
  --source "$OUT/Autograde-Ubuntu-Field-R10.49.49/Autograde-Ubuntu-Field-R10.49.49.zip" \
  --portal "$OUT/Autograde-Portal-R10.49.50" \
  --records scripts/distribution_inputs/classroom-4950/workers4 \
  --records scripts/distribution_inputs/classroom-4950/workers8 --output "$NEW"
python3.12 -ISB scripts/build_portal_evidence.py --target R10.49.50 --folder "$OUT" \
  --output "$OUT/Autograde-Portal-Evidence-R10.49.50" --check
python3.12 -ISB scripts/build_portal_ux_handoff.py --check "$OUT/Autograde-Institution-R10.49.50"
```

모든 자료를 개별 검증한 뒤 기관 안내 폴더를 다시 만들 때는 `python3.12 -ISB scripts/build_portal_ux_handoff.py --prepare "$OUT" "$HOME/Autograde-new-review"`처럼 새 목적지를 지정한다. 지정한 ZIP 5개만 복사하고 파일 목록과 내용을 검증한 뒤 완성된 폴더를 공개한다. 이 명령은 다른 사람에게 파일을 보내거나 실제 서버를 변경하지 않는다.
