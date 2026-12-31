# 통합 설치본과 좌석 점검 도구 검증 · R10.49.58

[기관 평가판 사용 안내](../operations/classroom-58.md) · [첫 수업 안내](../guide/first-class-58.html) · [Mac 서버 시험](operations-mac-58.md) · [Ubuntu 시험](operations-linux-58.md)

새 장비에서 Python 수업을 준비할 때는 **서버와 채점기가 들어 있는 Classroom ZIP 한 개**를 선택합니다. 기존 .57 수업은 원래 설치판을 유지한 채 갱신합니다. 이 문서는 제작 환경에서 파일과 화면을 확인한 범위, 학교에서 추가로 확인할 항목을 구분합니다.

## 1. 설치 파일과 화면

| 확인할 항목 | 이번 시험에서 확인한 내용 | 기록 |
| --- | --- | --- |
| 설치 파일 | Apple Silicon Mac과 Ubuntu 24.04의 ARM64·AMD64 각각에 표준판과 Google 연동판을 만들었습니다. 6종에서 서버 원본, 채점기, 설정 안내와 좌석 점검 도구를 대조했습니다. | [구성 파일](assets/classroom58/components.json) · [오프라인 검사 58건](assets/classroom58/media.json) |
| 새 설치와 갱신 | 장비와 인증 방식을 바꿔도 기존 수업용 갱신 파일은 하나로 유지됐습니다. 안내 화면에서 받는 8개 파일의 SHA-256을 대조했습니다. | [새 설치](assets/classroom58/flow/select-install-1366.png) · [수업 갱신](assets/classroom58/flow/select-update-390.png) |
| 학생 안내 | 역할별 안내 18개를 생성했습니다. 학생에게 저장한 안내에는 운영자용 링크가 없었습니다. 설치 ZIP에는 채점 자료가 포함되므로 학생에게 전달하지 않습니다. | [역할별 화면](assets/classroom58/flow/roles-1366.png) · [학생 휴대폰 화면](assets/classroom58/flow/student-390.png) · [검사 기록](assets/classroom58/flow/flow.json) |
| 설치 단계 | 6개 안내서의 화면 조합 1,344개에서 메뉴 이동, 글자 잘림, 가로 넘침이 각각 0건이었습니다. 명령 복사 성공과 거부는 모의 시험입니다. | [설치 안내](assets/classroom58/layout/install-390.png) · [화면 검사](assets/classroom58/layout/guide-layout.json) |

## 2. 받은 파일 검증

제작 시험에는 임시 서명 키를 썼습니다. 정식 발행자 확인, 재배포 허가, 운영 승인까지 받았다는 의미로 사용할 수 없습니다. 파일이 거부되면 설치를 멈추고 설치판, 파일 이름과 별도 경로로 받은 지문을 다시 대조합니다.

| 환경 | 통과 기준 | 기록 |
| --- | --- | --- |
| Mac 명령행 | 통합판 6개, 서버 전용 6개, 갱신본 1개를 복사 후 재검사했습니다. 오류 입력 71건을 거절하고 불완전한 사본을 정리했습니다. | [명령행 검증](assets/receipt58/mac.json) |
| 오프라인 Chrome | 같은 13개를 확인하고 17개 오류 사례를 거절했습니다. 손상 파일 재선택과 검사 도중 초기화도 확인했습니다. | [손상된 ZIP 표시](assets/receipt58/browser/damaged-archive-1366.png) · [검증 기록](assets/receipt58/browser/summary.json) |
| Ubuntu 24.04 컨테이너 | CPU별로 5개 파일을 대조했습니다. 두 설치판 모두 .57 원본에서 재구성한 내부 ZIP이 .58 새 설치본과 일치했습니다. AMD64는 에뮬레이션입니다. | [ARM64](assets/receipt58/ubuntu-arm64.json) · [AMD64](assets/receipt58/ubuntu-amd64.json) |

## 3. 수업 전 좌석 확인

[실습실 점검 화면](assets/site58/browser/field-1100.png)에서 학교가 제공할 웹 주소와 IDE API 주소를 입력합니다. 서로 다른 호스트를 쓰거나 한 호스트에서 포트를 구분합니다. 화면에서 만든 점검 명령은 해당 학교의 실제 좌석 두 대에서 각각 실행합니다.

1. 양쪽 모두 정상인지 확인합니다. 오류가 나면 해당 항목의 원인을 해결하고 다시 검사합니다. [Mac](assets/site58/client-mac.json)과 [Linux](assets/site58/client-linux.json)에서 주소 중복, 잘못된 API 경로와 쿠키 누락을 재현했습니다.
2. [결과 비교](assets/site58/browser/compare-1100.png)에서 같은 점검에 속한 서로 다른 두 결과를 대조합니다. 기록은 두 시간 안에 확인합니다. [모의 좌석 시험](assets/site58/journey.json)에서는 쿠키 누락을 바로잡은 뒤 비교에 성공했습니다. [화면 672개](assets/site58/browser/guide-layout.json)에서 가로 넘침과 메뉴 이동을 확인했습니다.
3. 실제 장비 두 대에서 별도 시험 계정으로 과제를 수령하고 제출합니다. 학생 화면에서 최신 점수와 이전 최고점을 구분하고, 관리자 화면에서 제출 후 대기·진행 건수가 바뀌는지 확인합니다.
4. 로그아웃과 IDE 종료 후 자리를 바꿔 이전 사용자의 코드와 로그인 상태가 남지 않았는지 확인합니다. 결과가 다르면 학생에게 개방하기 전에 원인을 해결합니다.

제작 시험의 좌석 두 개는 같은 장비에서 만든 모의 환경입니다. 실제 교내망의 프록시, 학교 계정, Google 로그인, 물리 좌석 교대는 현장에서 별도로 확인해야 합니다.

## 4. 서버 전용판과 통합판의 동작 비교

Apple Silicon Mac에서 [표준판](assets/classroom58/mac-standard.json)과 [Google 연동판](assets/classroom58/mac-google.json)을 각각 설치하고 백업에서 복원했습니다. 같은 설치판의 [서버 전용 시험 기록과 대조](assets/site58/comparison.json)한 결과 설치 안내 페이지와 경과 시간을 제외한 항목이 모두 일치했습니다. 채점 이미지는 미리 준비한 것을 사용했습니다.

| 시험 | 확인한 결과 |
| --- | --- |
| 제출과 복원 | 학생의 제출 이력은 60점 → 100점 → 60점입니다. 마지막 제출 후 이전 최고점은 100점이었고 복원 전 IDE 세션은 거부됐습니다. |
| 운영 화면 | 관리자 권한으로 자동 갱신을 확인했습니다. 수업 담당 교수자의 상태 요청은 403, 로그인 전과 로그아웃 후의 요청은 401이었습니다. |
| 메뉴 배치 | 각 설치판에서 너비 320·375·768·1100·1366px로 관리자 화면 5개와 학생 화면 15개를 확인했습니다. 학생이 과제·자료·점수로 이동해도 메뉴 배치가 유지됐습니다. |
| 시험 종료 | [표준판](assets/classroom58/cleanup-standard.json)과 [Google 연동판](assets/classroom58/cleanup-google.json)에서 임시 설치 폴더가 삭제되고 각 시험의 로컬 수신 포트 5개가 해제됐습니다. |

## 재현 절차

저장소와 설치본을 같은 판으로 맞춘 뒤 [설치 파일 검사](assets/classroom58/tests.txt), [수령 도구 시험](assets/receipt58/tests.txt), [좌석과 설치·복원 시험](assets/site58/tests.txt)을 실행합니다. 원시 좌석 기록과 계정, 인증 키는 공유 자료에 넣지 않습니다.

[최종 대조 기록](assets/classroom58/release.json)은 다음 명령으로 다시 확인할 수 있습니다. 설치나 네트워크 접속 없이 보유한 배포 파일과 시험 기록을 읽습니다.

```bash
python3.12 -ISB scripts/classroom55/verify.py --release 58 --media "$(cd ../output && pwd -P)"
```

같은 Mac 환경에서 통합 설치·수령·좌석 점검 회귀시험 525건을 통과했습니다. 서로 다른 판의 파일을 섞은 경우, 갱신이 멈춘 기록, 허용되지 않은 역할이 운영 현황을 읽은 기록, 학생 점수와 메뉴가 달라진 기록을 거절하는 시험을 포함합니다. 저장소 루트에서 Bash로 실행합니다.

```bash
AUTOGRADE_SOURCE_TEST_KITS="$(cd ../output && pwd -P)" \
PYTHONPATH="$PWD:$PWD/src:$PWD/tests/integration" \
python3.12 -B -m pytest -p no:cacheprovider -q --tb=short \
  tests/unit/test_site55_{summary,builder,receipt,probe,guide,install}.py \
  tests/unit/test_classroom55_{builder,components,check,full,guide,install,vm,session,receipt,receipt_ubuntu}.py
```
