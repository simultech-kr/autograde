# 수업 마감 부하와 연습 ZIP 수신 검증

2026년 12월 31일 · **기관 평가용** · [점검표 사용법](../operations/classroom-wait.md) · [출하 판단](../operations/commercial-readiness.md#현재-출하-판단)

| 범위 | 설치본 | 확인한 결과 |
| --- | --- | --- |
| HTTPS 모의 수업 | `e27cbae6b282` | 표준판과 Google 연동판 각각 작업자 2개·4개로 1회씩 완료. 최초 중단 1회 별도 기록 |
| 웹 파일 수신 복구 | `1f6b3a7eeeec` | 두 설치 파일에서 추출한 웹 입력 대조, 오프라인 빌드, 666건, Chrome 수신 시험 11개, 서버 패키지별 619건 |
| 학교 수령·출하 | 기존 `3d1ca87cd4ba` | 위 두 판에 기존 학교의 인수 결과를 적용하지 않음 |

## 40명씩 네 번의 모의 수업

[표준 2개](assets/grade224/standard.json) · [표준 4개](assets/grade224/standard-4.json) · [Google 2개](assets/grade224/google.json) · [Google 4개](assets/grade224/google-4.json) · [전체 계산표](assets/grade224/report.json)

시간 단위는 초입니다. 접수와 결과 확인은 전송 시작부터 재며, 표의 첫 제출과 재제출은 각각 40명 중 최장 시간입니다. 마지막 두 열은 **재제출** 40명 중 마감 뒤 서버가 점수를 공개한 인원과 마감 뒤 학생 측이 해당 결과를 확인한 인원입니다.

| 설치판 | 작업자 | 첫 접수 | 첫 확인 | 재접수 | 재확인 | 마감 후 공개 | 마감 후 확인 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 표준 | 2 | 0.875 | 62.845 | 0.601 | 67.112 | 24 | 26 |
| 표준 | 4 | 1.378 | 35.151 | 0.522 | 44.090 | 19 | 20 |
| Google | 2 | 0.775 | 52.988 | 0.496 | 55.480 | 22 | 25 |
| Google | 4 | 0.725 | 28.680 | 0.823 | 35.236 | 12 | 15 |

**160건의 재제출이 모두 마감 전에 접수됐습니다.** 그중 77건은 마감 후 공개됐고 학생 측은 86건을 마감 후 확인했습니다. 대기 중이라는 이유로 같은 답안을 다시 제출할 필요는 없습니다. 표준판에서 작업자 4개의 재제출 최장 대기 시간은 38.307초, 2개는 62.487초였습니다. 4개가 첫 접수 응답까지 더 빨랐던 것은 아닙니다.

- Apple Silicon Mac 한 대에서 Nginx, 로컬 HTTPS, Next.js, SQLite, Docker Desktop의 Linux ARM64 Python 3.12 채점 환경을 사용했습니다. 같은 장비에서 다른 검증도 진행했습니다. 각 설정을 한 번씩 완료했으므로 설정 간 차이를 설치판 효과나 납품 성능으로 일반화하지 않습니다. Google 연결은 모의 제공자를 사용했습니다.
- 회차마다 학생 웹 경로 20개와 IDE API 경로 20개를 동시 요청했습니다. Python 답안 10개에는 입력마다 0.20초 대기를 넣었습니다. 결과 확인에는 조회 주기가 포함되며 실물 PC의 화면 그리기 시간은 측정하지 않았습니다. [측정 코드](../../tests/isolated/classroom_wave.py)는 접수별 시계를 연결한 뒤 식별자를 빼고 시간을 보관합니다. [집계 코드](../../scripts/classroom_wait_metrics.py)는 P95를 순위로 정하고 밀리초까지 올립니다.
- 최초 제출 160건, 재제출 160건, 공개 320건입니다. 별도로 보낸 같은 요청 32건은 기존 접수 번호를 반환했습니다. 매 수업의 두 번째 제출 때 40건이 대기 중인 화면과 작업자 여유가 없을 때의 점검 안내, 처리 완료 후 재점검 통과를 확인했습니다.
- 60점에서 100점으로 오른 학생과 반대로 낮아진 학생의 최신·최고점 내보내기, 개인 마감 연장과 보고서 수정 권한, 성적표 재등록을 대조했습니다. 별도 설치로 복원한 뒤 제출 원본 320건과 개인별 성적, 보고서 이력, 다른 학생 자료 접근 거부와 기존 세션 무효화를 확인했습니다. [수업 시험기](../../tests/isolated/check_wait_class.py)의 작업자 4개 확인과 전송 중단 진단을 추가하기 전에 실시한 최초 표준판 2개 시험도 같은 응답 지문과 점수 기준을 사용했습니다.

## 중단과 수정 검증

[첫 Google 연동판 시험](assets/grade224/interruption.json)은 20개 학생 웹 요청이 연습 ZIP을 받는 중 `IncompleteRead`로 멈췄습니다. 당시 시험 DB에 학생 40명, 접수·결과 0건이 있었습니다. 전송이 끊긴 원인은 확정하지 못했습니다. 같은 ZIP의 전체 시험을 자동 재요청 없이 다시 진행해 통과했습니다. 중단된 시도는 시간 표에서 제외했습니다.

- [수정한 학생 웹](../../web/src/features/student/workbench.ts)은 HTTP 200 응답 본문이 네트워크 오류로 끊기거나 명시한 길이에 못 미칠 때 한 번 새로 받습니다. 중단된 파일의 조각을 이어 붙이지 않습니다. [React와 요청 시험](../../web/tests/student-continuity.test.ts)에는 학생 교대와 취소도 포함했습니다.
- [Chrome 시험](assets/grade224/transfer.json)은 로컬 HTTP 서버가 65,668바이트 중 16,384바이트를 전송한 뒤 연결을 끊도록 했습니다. 복구된 파일의 SHA-256을 원본과 대조했습니다. 다시 끊겨도 세 번째 요청은 없었습니다. [시험기](../../tests/isolated/check_practice_transfer.py)는 실제 TypeScript 모듈을 로드하며, 완성된 실서버 화면에서 40명이 동시에 사용하는 시험은 별도로 필요합니다.
- [새 ZIP 두 개](assets/grade224/package.json)의 [소스 대조](assets/grade224/freshness.json)와 [각 서버 패키지 시험](assets/grade224/editions.json)을 확인했습니다. [빌드 검사기](../../tests/isolated/check_practice_build.py)의 첫 실행은 공통 CSS를 임시 폴더에 복사하지 않아 중단됐습니다. 두 ZIP에는 원래 들어 있었습니다. 검사기를 고친 뒤 두 판의 웹·공통 입력 161개와 Chrome이 읽은 소스 5개의 일치를 확인하고, 동일한 입력으로 [웹 시험과 타입 검사, Next.js 빌드](assets/grade224/web.json)를 한 번 수행했습니다.
- [점검표 시험](assets/grade224/browser.json)에서 두 테마와 10개 폭, 네 설정의 조합 80개, 측정값 144개, 키보드·목표 유지·입력 오류·초기화·인쇄를 확인했습니다. 외부 요청과 브라우저 저장은 없었습니다. Chrome의 A4 출력도 표준판 4개와 Google 연동판 2개에서 각각 한 장이었습니다.

## 기록 대조

[회귀시험 598건](assets/grade224/regression.json)이 건너뛴 항목 없이 통과했습니다. 대기 시간 계산, 불완전한 시험 기록 거부, 기존 포털 비교, 갱신·복원과 채점 중단 관련 시험을 포함합니다. 앞의 패키지별 시험과 일부 범위가 겹치므로 합산하지 않습니다.

저장소 루트와 같은 상위 경로의 `output`에 원본이 있을 때 실행합니다. 비교표가 없을 때만 마지막 명령의 `--verify`를 빼면 보관된 시간 자료로 새 파일을 만듭니다. 가상 서버나 수업을 재실행할 필요가 없습니다.

```bash
set -eo pipefail
media="$(cd ../output && pwd -P)"
proof="docs/testing/assets/grade224"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c -) < "$proof/media.sha256"
python3.12 -ISB scripts/maintenance/current_portal.py --media "$media"
python3.12 -ISB scripts/build_classroom_wait.py --media "$media" \
  --output "$media/Autograde-Classroom-Wait-e27cbae6b282.html" --verify | cmp - "$proof/report.json"
```

기존 두 검증 기록의 포털 대조기는 당시 원본을 따로 보관했습니다. 두 목록을 수정하지 않고 아래와 같이 해당 파일 하나만 원래 바이트로 대조합니다.

```bash
set -eo pipefail
for record in grade221 grade222; do
  sed 's|  scripts/maintenance/current_portal.py$|  docs/testing/assets/grade224/current_portal-e27cbae6b282.py.txt|' \
    "docs/testing/assets/$record/source.sha256" | shasum -a 256 -c -
done
```

[개발용 파일 정리 내역](../operations/build-storage.md#마감-부하와-웹-설치본-확인)을 확인하세요. 새 검토판은 기존 갱신 도구의 대상이 아닙니다. 실제 기관에서 신규 설치·갱신·복원, 교내 HTTPS 동시 다운로드와 화면 표시, 기관 계정 연동, 학교별 수령과 고지 검토를 거쳐야 합니다.
