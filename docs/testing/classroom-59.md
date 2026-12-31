# R10.49.59 통합 설치본과 좌석 점검 검증

기관이 **처음 설치할 때는 서버와 Python 채점기를 함께 담은 Classroom ZIP 하나**를 고릅니다. .58에서 운영하던 수업은 기존 장비와 설치판을 유지하고 .59 갱신 ZIP을 사용합니다. 학생에게는 [첫 수업 안내](../guide/first-class-59.html)에서 학생용 안내만 내보냅니다. 설치 ZIP에는 채점 자료가 들어 있습니다.

## 설치 파일 선택과 안내 화면

| 확인한 작업 | 결과 | 기록 |
| --- | --- | --- |
| 장비와 인증 방식 선택 | Apple Silicon Mac, Ubuntu ARM64·AMD64에 표준판과 Google 연동판을 각각 준비했습니다. 설치판을 바꿔도 기존 수업용 갱신은 같은 파일을 가리킵니다. | [설치 선택](assets/classroom59/flow/select-install-1366.png) · [갱신 선택](assets/classroom59/flow/select-update-390.png) · [파일별 지문](assets/classroom59/media.sha256) |
| 전달 파일 대조 | 설치 ZIP 6개의 서버·채점기·좌석 도구를 원본과 대조했습니다. 파일 검사와 명령 응답 총 58건이 통과했습니다. | [구성품](assets/classroom59/components.json) · [검사 결과](assets/classroom59/media.json) |
| 역할별 안내 저장 | 안내 파일 18개를 생성했습니다. 학생용 화면에서 운영자 전용 링크는 노출되지 않았습니다. | [학생용 예시](assets/classroom59/flow/student-390.png) · [화면 이동과 다운로드 검사](assets/classroom59/flow/flow.json) |
| 안내 화면 배치 | 설치 안내 1,344개, 좌석 점검 안내 672개 화면 조합에서 메뉴 이동, 글자 잘림, 가로 넘침이 모두 0건이었습니다. 클립보드 복사 허용과 거부는 모의 시험입니다. | [설치 안내](assets/classroom59/layout/guide-layout.json) · [좌석 안내](assets/site59/browser/guide-layout.json) |

## 수령과 갱신

- Mac 명령행과 오프라인 Chrome에서 통합판 6개, 서버 전용판 6개, 갱신본 1개를 각각 대조했습니다. [명령행은 오류 71건](assets/receipt59/mac.json), [Chrome은 오류 17건](assets/receipt59/browser/summary.json)을 거부했습니다. 손상된 파일이 표시되면 설치를 멈추고 [다시 선택](assets/receipt59/browser/damaged-archive-1366.png)합니다.
- Ubuntu 24.04 [ARM64](assets/receipt59/ubuntu-arm64.json)와 [AMD64](assets/receipt59/ubuntu-amd64.json) 컨테이너에서 각각 설치본 4개와 갱신본 1개를 확인했습니다. .58 원본과 갱신본으로 재구성한 내부 ZIP은 표준판과 Google 연동판 모두 .59 새 설치본과 일치했습니다. AMD64는 에뮬레이션으로 확인했습니다. 이 검사는 수령과 복원 파일 대조까지 다룹니다.
- 이전 .55~.58 Classroom·Seats·Receipt 12묶음은 해당 판의 기준으로 다시 대조했습니다. [이전판 검사 기록과의 비교](assets/classroom59/prior.json)

## 학생 좌석에서 접근 확인

[Mac](assets/site59/client-mac.json)과 [Linux](assets/site59/client-linux.json)에서 웹·IDE 주소를 호스트명으로 구분하는 경우와 포트로 구분하는 경우를 시험했습니다. Linux는 격리한 컨테이너 안에서 두 호스트의 443과 한 호스트의 20010·20000을 각각 사용했습니다. Mac은 임시 포트를 사용했습니다. 동일한 주소 중복, 잘못된 IDE 경로와 누락된 쿠키를 감지했고 이전 쿠키는 다음 요청에 재사용하지 않았습니다.

[좌석 점검 과정](assets/site59/journey.json)에서 생성한 명령 3개를 실행했습니다. 문제가 있는 좌석을 고친 후 두 좌석의 결과가 일치했고 서버를 끈 상태에서도 저장한 결과를 다시 열 수 있었습니다. 실제 학생이나 학교 네트워크를 사용하지 않았습니다.

## Mac에 설치한 뒤 확인한 수업 흐름

Apple Silicon Mac에서 [표준판](assets/classroom59/mac-standard.json)과 [Google 연동판](assets/classroom59/mac-google.json)을 각각 설치했습니다. 미리 준비한 채점 이미지를 재사용하고 모의 수업을 백업에서 복원했습니다. [서버 전용판과 비교](assets/site59/comparison.json)한 결과, 설치 안내 페이지와 경과 시간을 제외한 설치 기록이 모두 일치했습니다.

| 단계 | 두 설치판에서 확인한 결과 |
| --- | --- |
| 로그인과 좌석 확인 | 교수자 다중 인증이 동작했습니다. 첫 기동과 복원 직후 각각 모의 좌석에서 웹과 IDE 주소를 점검했습니다. 복원 전 IDE 세션은 거부됐습니다. |
| 제출과 재제출 | 60점 → 100점 → 60점 순서로 기록됐습니다. 마지막 제출의 60점과 이전 최고점 100점을 구분했고 점수 갱신을 확인했습니다. |
| 운영 현황 | 운영 상태 조회는 관리자 200, 교수자 403, 로그인 전과 로그아웃 후 401이었습니다. 자동 갱신 중 접근 권한과 세션 범위가 유지됐습니다. |
| 메뉴와 조작부 | 가로 320·375·768·1100·1366px에서 설치판별로 관리 화면 5개와 학생 화면 15개를 확인했습니다. 과제·자료·점수 사이를 이동해도 학생 메뉴가 유지됐고 운영 상태와 점수 갱신 조작부가 표시됐습니다. |
| 종료 | [표준판](assets/classroom59/cleanup-standard.json)과 [Google 연동판](assets/classroom59/cleanup-google.json)에서 임시 설치 폴더를 삭제하고 로컬 수신 포트 5개가 해제됐음을 확인했습니다. |

## 검증 한계와 재현

기관 평가용 시험입니다. 수령 절차에는 임시 서명을 사용했습니다. 정식 발행자 확인, 구성품 검토 43건과 재배포 승인은 남아 있습니다. 외부 Google 계정, 교내망의 실제 두 PC, 기관의 인증서와 프록시는 현장에서 별도로 검증해야 합니다.

[설치 파일 검사](assets/classroom59/tests.txt) → [수령 도구 시험](assets/receipt59/tests.txt) → [좌석과 설치·복원 시험](assets/site59/tests.txt) 순서로 진행합니다. 공유 자료에는 모의 학생의 원시 좌석 파일, 계정, 인증 키를 넣지 않습니다.

[최종 대조 결과](assets/classroom59/release.json)와 [통합 설치](assets/classroom59/SHA256SUMS)·[수령](assets/receipt59/SHA256SUMS)·[좌석](assets/site59/SHA256SUMS) 시험 자료의 지문을 보관했습니다. 설치·수령·좌석 관련 회귀시험 574건과 갱신·복귀 관련 시험 40건이 통과했습니다. 잘못된 주소와 쿠키 재사용, 빠진 좌석 검사, 서로 다른 점수 기록과 운영 화면 검증 누락을 거절하는 사례를 포함합니다.

저장소 루트에서 아래 명령으로 제출된 기록과 설치본을 대조할 수 있습니다. 첫 번째 명령은 서버를 시작하거나 외부로 연결하지 않습니다. 단위 시험은 Python 3.12와 프로젝트 개발 의존성이 설치된 Mac의 Bash에서 실행합니다.

```bash
media="$(cd ../output && pwd -P)"
python3.12 -ISB scripts/classroom55/verify.py --release 59 --media "$media"

AUTOGRADE_SOURCE_TEST_KITS="$media" \
PYTHONPATH="$PWD:$PWD/src:$PWD/tests/integration" \
python3.12 -B -m pytest -p no:cacheprovider -q --tb=short \
  tests/unit/test_site55_{summary,builder,receipt,probe,guide,install}.py \
  tests/unit/test_classroom55_{builder,components,check,full,guide,install,vm,session,receipt,receipt_ubuntu}.py \
  tests/unit/test_start_update.py
```
