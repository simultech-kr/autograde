# 개인 마감이 남은 과제와 실습 보고서 백업 검증

2026년 12월 31일 · 포털 검토판 `7e38d1d20d87` · SQLite 29 · [교수자와 운영 담당자 안내](../operations/classwork-protection.md)

## 적용 판단

격리된 환경에서 합성 수업으로 평가할 수 있습니다. 표준판과 Google 연동판에 같은 서버 코드가 들어갑니다. `7e38d1d20d87`은 검토용으로 만든 소스 스냅샷의 식별자입니다. 원격 저장소의 브랜치나 학교에 설치한 버전을 의미하지 않습니다. 이전 학교 수령본 `3d1ca87cd4ba`과 구분하세요.

- [설치 입력 변경 내역](assets/grade216/pack-tests/inputs-delta.json)에서 신규 보고서 점검 모듈 1개, 수정된 서버 모듈 13개, README와 제작 스크립트 1개를 확인할 수 있습니다. 설치 입력 487개와 제작 입력 19개입니다.
- 두 ZIP의 서버 wheel에서 파일 314개씩을 원본과 바이트 단위로 비교했습니다. 시험은 각 wheel을 별도의 빈 경로에 펼쳐 수행합니다. 시험 중 불러온 모든 `autograde` 모듈이 해당 경로에 속하는지 검사합니다. 개발 소스로 잘못 통과하는 것을 막기 위한 확인입니다.
- 실제 Google 로그인, 실물 Ubuntu 교실, 기관별 발급·서명, 새 버전의 설치·갱신 인수와 서드파티 고지 검토는 남아 있습니다. 이전 설치판의 현장 기록을 그대로 적용하지 않습니다. [출하 기준](../operations/commercial-readiness.md#현재-출하-판단)

## 달라진 동작

| 확인한 상황 | 관찰 결과 |
| --- | --- |
| 새 백업 직후 학생이 보고서만 저장 | [수정 전](assets/grade216/before.json)은 복원 비교에서 이력 불일치가 나는데도 준비 화면과 기동 전 점검이 정상이었습니다. [수정 후](assets/grade216/after.json)는 접수·채점·공개가 각 0건이어도 `report_changed`와 경고를 표시하고 `backup_verified`가 거짓입니다. |
| 이전 기준 누락, 새 백업, 양식 비활성화 | 순서대로 비교 불가, 변경 없음, 변경 있음으로 표시합니다. 최신 백업으로 복원 후 마지막 저장 블록과 양식 상태를 대조했습니다. 오래된 사본은 `report_history_mismatch`로 판정합니다. |
| 분반 마감 뒤 개인 연장 중 | 교수자 과제 관리 화면에 남은 인원과 마지막 마감을 보여 줍니다. 발표용 현황판의 진행 기준은 분반 전체 마감입니다. 개인 마감이 남은 상태로 숨기려는 요청은 거부합니다. |
| 단건·일괄 검토 뒤 학생 두 명 중 더 이른 시각만 바뀜 | 남은 인원과 마지막 마감이 같아도 기존 양식으로 보관하면 HTTP 409입니다. 두 과제 모두 유지합니다. 새 미리보기의 두 확인란을 선택하고 다시 보낸 요청만 성공했습니다. |
| 기존 IDE 연결로 연장 시간에 제출하고 채점 전에 보관 | 오래된 보관 요청이 거절된 뒤 제출은 HTTP 202입니다. 다시 검토해 보관한 뒤의 새 제출은 403입니다. 보관 전 영수증과 당시 마감은 변하지 않고 대기 중이던 제출은 채점·공개됩니다. |

[단건 확인](assets/grade216/archive/confirm-375.png) · [일괄 확인](assets/grade216/archive/confirm-1366.png) · [운영 화면](assets/grade216/screens/backup-1366.png) · [모바일 경고](assets/grade216/screens/backup-375.png)

## 검증 범위

| 구분 | 통과한 내용 |
| --- | --- |
| [제출·보관·마감](assets/grade216/archive-suite/summary.json) | 17개 모듈 292건. 기존 수업 개요 링크 순서가 바뀐 문제를 발견해 기존 메뉴 순서를 유지하고 안내 문구로 수정했습니다. |
| [백업·복원·운영](assets/grade216/operations/summary.json) | 32개 모듈 892건. 보고서 압축 내용, 비교 한도, 이전 비교 기준, 중복 저장, 여러 경고의 동시 노출을 확인했습니다. |
| [설치 도구](assets/grade216/pack-tests/summary.json)와 [개별 시험](assets/grade216/pack-focused/summary.json) | 482건과 35건 중 15건 중복으로 총 502건입니다. 시험용 소스에 빠진 유지보수 안내 스크립트를 추가했습니다. 보고서 점검 모듈이나 호출 코드가 누락되면 제작을 중단합니다. |
| [두 ZIP에서 실행한 최종 시험](assets/grade216/accepted/summary.json) | 표준판과 Google 연동판 각각 176건, 건너뜀 0건입니다. [최초 174건](assets/grade216/wheel/summary.json)에 IDE 접수 후 보관 시나리오 두 건을 추가했습니다. |
| [보관 화면](assets/grade216/archive.json)과 [운영 화면](assets/grade216/browser.json) | 로컬 Chrome에서 320~1366px의 8개 너비와 밝은·어두운 테마로 확인했습니다. 실제 서버 코드가 생성한 합성 페이지와 응답을 사용했습니다. 브라우저에서 읽은 보관 양식은 로컬 처리기로 전송했습니다. |

시험 묶음 사이에 같은 시나리오가 있어 합산하지 않습니다. 화면 자료는 학생 정보, 보고서 내용과 인증값을 포함하지 않도록 해당 영역만 저장했습니다.

## 기록 대조

저장소 루트에서 실행합니다. `../output`에 검토용 배포본을 보존한 개발 환경을 가정합니다. 구판의 검증에는 당시 배포한 운영 모듈을 읽습니다. 구판 지문에 맞추기 위해 현재 소스를 되돌릴 필요가 없습니다.

```bash
set -eu
M="$(cd ../output && pwd -P)"
U="$PWD/docs/testing/assets/grade216"
C="$M/Autograde-Portal-Review-7e38d1d20d87/candidate"
PIN=18e91402b22861c2127b9fb6192ffd8db8bd142c2c17e7ae8cc5e4029d542580
(cd "$U" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$U/source.sha256"
(cd "$M" && shasum -a 256 -c "$U/media.sha256")
python3.12 -ISB scripts/build_portal_candidate.py verify --candidate "$C" --candidate-sha256 "$PIN"
python3.12 -ISB tests/isolated/check_archived_deadlines.py --media "$M"
```

[이전 학교 수령본 검증](assets/grade216/previous.json)은 기존 7개 기록 묶음의 1,674개 항목과 중복을 제거한 보관 파일 250개를 확인합니다. [새 검토판 대조값](assets/grade216/package.json)과 [설치 파일 지문](assets/grade216/media.sha256)은 별도로 관리합니다.

## 다시 시험하기

위 명령을 실행한 셸에서 QA용 Python 3.12, pytest, Playwright와 Chrome을 사용합니다. 출력은 새 경로에만 만듭니다. 화면 시험은 운영 계정이나 외부 서비스를 사용하지 않습니다.

```bash
PY="$PWD/.cache/asgi-acceptance/bin/python"
"$PY" -IB tests/isolated/check_archive_extensions_ui.py
"$PY" -IB tests/isolated/check_report_backup_ui.py
"$PY" -IB tests/isolated/check_classwork_release.py \
  --candidate "$C" --candidate-sha256 "$PIN" \
  --output "$PWD/build/classwork-check-$(date +%Y%m%d-%H%M%S)"
```

성공하면 결과 요약을 남기고 시험용 사본을 정리합니다. 실패하면 작업 폴더의 `trial.log`로 원인을 확인합니다. 진단 파일에 임시 인증값이나 수업 기록이 들어갈 수 있으니 외부에 그대로 보내지 마세요.
