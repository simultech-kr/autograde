# 학교판 갱신·복귀와 채점 기록 대조

[기관 운영 절차](../operations/attachment-update.md) · [현재 포털 입력](assets/grade225/final/freshness.json) · [파일 정리 내역](assets/grade226/storage.json)

**결과** · 기존 학교판 `3d1ca87cd4ba`에서 연습 ZIP 전송 개선판 `81c570880dc0`으로 직접 갱신했습니다. Apple Silicon Mac의 로컬 HTTPS 합성 수업 4건에서 갱신 → 직전 프로그램 복귀 → 재갱신을 거쳐 새 설치 경로로 복원했습니다. SQLite 29를 유지했습니다. [전환 12회, 점검기 28회, 백업 대조 28회, 새 설치 복원 4회](assets/grade226/switches.json)를 기록했습니다. 실제 기관 서버 변경이나 운영 출하 승인은 포함하지 않습니다.

## 시험한 설치본

| 설치판 | 전달 ZIP 검증 | 재제출과 보고서 | 중단된 채점 |
| --- | --- | --- | --- |
| 표준판 | [구성·지문](assets/grade226/service-standard.json) | [정상 수업](assets/grade226/standard.json) | [접수 복구](assets/grade226/incident-standard.json) |
| Google 연동판 | [구성·지문](assets/grade226/service-google.json) | [정상 수업](assets/grade226/google.json) | [접수 복구](assets/grade226/incident-google.json) |

- **정상 수업** · 학생 2명의 이전 최고점 100·60과 재제출 최신 점수 60·100을 대조했습니다. 두 기준의 내보내기를 검사했습니다. 보고서만 바뀐 경우와 재제출한 경우 모두 오래된 백업을 거부했습니다. 복귀 및 새 설치 복원 뒤 접수 4건, 보고서 3판, 개인 마감 2건, 성적표, 개인 자료 권한, 동의 철회가 유지됐습니다.
- **채점 중단** · 미해결 접수 1건이 전환 중 유지됐습니다. 허용되지 않은 교수자 요청은 403, 중복 요청은 409였습니다. 원 접수로 한 번 복구하고 100점 한 건의 공개와 복원을 확인했습니다. 전환 자체는 재채점하지 않았습니다.
- **점검기 비교** · [3판 점검기](assets/grade226/checker.json)를 각 전환 직전·직후와 복원 후 실행했습니다. 첫 표준판 시험에서 SQLite 읽기 전용 검사 뒤 빈 WAL이 생겼습니다. [격리 사본 재현](assets/grade226/wal-rehearsal.json)에서 44개 파일의 지문이 그대로인 것을 확인했습니다. 검사기는 기본 DB의 빈 WAL만 비교에서 빼고 내용이 있는 WAL과 DB·답안 변경은 거부합니다. [기록 오류 시험](../../tests/unit/test_attachment_update_records.py)을 추가했습니다.
- **빌드** · [빌드 연습](assets/grade226/rehearsal/report.json)은 두 설치판에 대해 Mac에서 새 캐시 준비, 캐시 재사용, 이전 판 빌드까지 6회 수행했습니다. Ubuntu 24.04의 AMD64·ARM64 두 설치판은 입력 파일만 검증했습니다. [빌드 세부 기록](assets/grade226/rehearsal/build-tests.json)을 참고하세요.
- **회귀 시험** · [갱신 및 점검 444건](assets/grade226/regression.json), [빌드 81건](assets/grade226/rehearsal/probe-tests.json), [작업 파일 보관과 기록 검증 213건](assets/grade226/storage-tests.json)이 각각 통과했습니다.

## 화면 확인

[표준판](assets/grade226/service-guide/standard.png) · [Google 연동판](assets/grade226/service-guide/google.png) · [전환 전후 비교](assets/grade226/review/review.png)

1. [개별 도구 안내](assets/grade226/guide/summary.json)와 [묶음 안내](assets/grade226/service-guide/summary.json) 각각 Chrome 159에서 밝은 화면과 어두운 화면, 너비 320~1366 픽셀 등 64개 조합을 확인했습니다. 명령 14개씩을 운영체제와 설치판별로 모의 실행했습니다. 실제 설치 시험과 구분합니다.
2. [비교 화면](assets/grade226/review/summary.json)은 점검기 3판에서 합성 SQLite 자료로 얻은 JSON 24건의 시각을 통제해 시험했습니다. 정상 4쌍과 주의 32쌍, 거절 72건, 잘못된 ZIP 4개, 비동기 처리 도중 선택을 바꾼 경우 4건을 확인했습니다. 화면 조합 48개, 키보드와 인쇄를 검사했습니다. 시험 중 외부 요청과 완료 뒤 브라우저 저장은 0건이었습니다.
3. 파일 안의 집계만으로 개별 학생의 점수 보존과 설치 경로 일치를 확인할 수 없습니다. 기관은 같은 경로에서 백업과 원본을 비교하고 담당 교수자와 학생이 실제 화면을 확인해야 합니다.

## 기록 대조

저장소 루트에서 실행하세요. 아래 명령으로 원본과 결과를 대조할 때 새 수업이나 설치, 대용량 압축 해제가 필요하지 않습니다. 변경된 파일이 있으면 당시 결과를 현재 코드의 시험 결과로 이월하지 마세요.

```bash
set -eo pipefail
media="$(cd ../output && pwd -P)"
proof=docs/testing/assets/grade226
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$OLDPWD/$proof/media.sha256")
python3.12 -ISB scripts/maintenance/current_portal.py --media "$media" --json |
  cmp - docs/testing/assets/grade225/final/freshness.json
python3.12 -ISB tests/isolated/check_attachment_update.py --media "$media" --verify |
  cmp - "$proof/switches.json"
for edition in standard google; do
  python3.12 -ISB scripts/build_service_kit.py --media "$media" --edition "$edition" \
    --output "$media/Autograde-Service-81c570880dc0-$edition.zip" --check |
    cmp - "$proof/service-$edition.json"
done
python3.12 -ISB scripts/build_service_review.py --media "$media" --check |
  cmp - "$proof/review-page.json"
for item in attachment_rehearsal:rehearsal/report attachment_guide:guide/summary service_guide:service-guide/summary switch_review:review/summary; do
  python3.12 -ISB "tests/isolated/check_${item%:*}.py" --media "$media" --verify |
    cmp - "$proof/${item#*:}.json"
done
```

[구버전 작업 파일 복원](../operations/build-storage.md#학교판-갱신과-구버전-개발-사본)은 과거에 풀어 둔 설치 폴더를 그대로 다시 확인할 때만 필요합니다.

## 남은 인수 시험

교내 장비의 실습 좌석 교대와 동시 제출, 실제 학교망·인증서·서비스 관리자로 갱신과 복귀, 외부 Google 계정 검증, 기관별 발급·서명 및 변경된 구성의 고지 검토가 남았습니다. [이전 수업의 전송 부하 시험](attachment-delivery.md)은 이번 갱신 시험과 별개입니다.
