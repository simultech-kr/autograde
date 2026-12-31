# 연습 ZIP 전송과 수업 복원 검증

2026년 12월 31일 · 평가용 포털 `81c570880dc0` · [학생·운영 담당자 안내](../operations/attachment-delivery.md) · [출하 판단](../operations/commercial-readiness.md#현재-출하-판단)

**표준판과 Google 연동판에서 동시 다운로드 240건의 크기와 SHA-256이 모두 원본과 일치했습니다.** 각각 40명의 합성 학생으로 3회씩 실행했습니다. 학생의 실제 컴퓨터에서의 저장 여부는 운영 통계만으로 확인할 수 없습니다.

## 시험 조건과 결과

macOS에서 로컬 HTTPS와 채점 작업자 4개로 각 설치판을 따로 설치했습니다. Google 연동판은 시험용 인증 제공자를 사용했습니다. 실제 학생 계정, 캠퍼스 네트워크, 외부 Google 로그인은 사용하지 않았습니다.

| 항목 | [표준판 기록](assets/grade225/final/standard.json) | [Google 연동판 기록](assets/grade225/final/google.json) |
| --- | ---: | ---: |
| HTTPS 동시 다운로드 | 120/120 | 120/120 |
| 각 회차 40명 중 최장 수신 시간(초) | 1.148 / 0.557 / 0.798 | 1.208 / 0.817 / 0.853 |
| 첫 40건에서 서버 쓰기 완료 증가 | 40 | 40 |
| 같은 구간의 중단 / 시간 초과 증가 | 0 / 0 | 0 / 0 |
| 첫 제출 / 재제출 최장 접수 시간(초) | 0.846 / 0.612 | 1.074 / 0.542 |
| 첫 제출 / 재제출 최장 결과 확인 시간(초) | 32.611 / 44.019 | 59.403 / 35.428 |
| 재제출 마감 이후 점수를 확인한 인원 | 22 | 14 |
| 접수 / 점수 공개 / 복원한 원본 | 80 / 80 / 80 | 80 / 80 / 80 |

각 요청의 본문은 6,856,049바이트입니다. 40개의 인증 세션을 동시에 시작해 HTTP 상태, 파일 형식, 길이, 본문 지문과 회차별 서로 다른 요청 ID 40개를 대조했습니다. 직접 요청에는 재시도를 적용하지 않았습니다. 시험 중 다른 빌드 검증도 병행했으므로 시간은 이 환경의 관찰값입니다. 두 판의 성능 순위나 실습실 보장값으로 사용하지 마세요.

- **학생 포털** · 같은 수업의 학생 네 명이 별도의 Chrome 세션에서 로그인해 정상 파일을 받았습니다. 첫 응답만 16 KiB로 끊은 경우 재요청 1회로 완전한 파일 하나를 받았습니다. 두 응답을 모두 끊었을 때 부분 파일이 남지 않고 마지막 요청 ID만 안내됐습니다. 다음 성공 시 안내가 사라지고 로그아웃도 확인했습니다. 브라우저에서 주입한 중단은 서버의 실제 전송 중단 건수에 포함하지 않습니다.
- **운영 화면** · 첫 동시 요청 직전 누적 1건에서 15초 자동 갱신 후 41건이 됐습니다. 세 회차, 별도 브라우저 요청 4건과 복구 성공 1건까지 누적 126건이었습니다. 일반 교수자의 운영 상태 요청은 403으로 거부됐습니다.
- **제출·복원** · 웹 20명과 IDE 프로토콜 20명이 두 번 제출했습니다. 중복 요청 8건, 개인 마감 2명, 최신·최고점 내보내기와 성적표 왕복을 확인했습니다. 복원 후 원본 80건, 성적 조회 40건, 보고서 버전 6건을 확인했고 타인 원본 접근과 복원 전 세션은 거부됐습니다. 마감 약 25초 전 재제출을 모두 기한 안에 접수해도 점수는 마감 이후에 나올 수 있습니다.
- **설치본** · [두 설치 ZIP](assets/grade225/final/package.json)의 [서버 패키지별 시험](assets/grade225/final/editions.json) 각 937건, [공통 웹 입력 161개](assets/grade225/final/web.json)로 오프라인 웹 시험 668건과 타입 검사·Next.js 빌드, [브라우저 전송 시나리오 11개](assets/grade225/transfer.json), [회귀시험 465건](assets/grade225/regression.json)을 확인했습니다. 중복 범위가 있어 합산하지 않습니다.

[표준판 넓은 화면](assets/grade225/final/standard/1366.png) · [표준판 좁은 화면](assets/grade225/final/standard/390.png) · [Google 연동판 넓은 화면](assets/grade225/final/google/1366.png) · [Google 연동판 좁은 화면](assets/grade225/final/google/390.png)

## 발견한 문제와 수정 범위

1. [이전 수업에서 발생한 불완전 수신](assets/grade224/interruption.json)은 정확한 원인이 확정되지 않았습니다. 관련 시험 자료는 보존합니다. 이번 시험의 성공만으로 기존 문제가 모두 해결됐다고 판단하지 않습니다.
2. 웹 메모리 첨부 응답은 최대 128 KiB씩 쓰고 요청 제한 시간과 파일 크기를 반영해 남은 시간을 점검합니다. 연결 종료, 시간 초과, 짧은 쓰기, 입출력 오류는 단계별로 구분합니다. [첫 시험판](assets/grade225/package.json)에서 전송을 확인한 뒤 운영 집계를 추가했습니다.
3. [운영 집계를 추가한 중간판](assets/grade225/first-panel/incident.json)에서는 첫 40개 ZIP이 모두 검증됐는데도 7건이 중단으로 집계됐습니다. ASGI 서버가 전체 본문을 보내고 빈 종료 신호를 보내기 전에 연결이 닫혔습니다. 마지막 조각과 종료 신호를 한 번에 보내도록 수정했습니다. [전송 시험](../../tests/unit/test_attachment_delivery.py)은 내장 HTTP와 Uvicorn의 실제 연결을 본문 도중 닫는 경우와 이후 정상 수신을 모두 확인합니다.
4. 시험기 자체의 Unix 소켓 경로 길이 오류는 짧은 전용 임시 경로로 수정했습니다. [같은 중간판의 재검증](assets/grade225/first-panel/editions.json)과 최종 패키지의 결과를 구분합니다.

## 기록 대조

저장소 루트에서 실행합니다. 설치, 수업 시작, 대용량 자료 복원 없이 [검토판 지문](assets/grade225/final/freshness.json)과 [결과 요약](assets/grade225/report.json)을 대조합니다. 이전 기록 221~224의 고정 소스 목록은 당시 설치 입력과 보존한 검사기·시험 원본을 사용합니다.

```bash
set -eo pipefail
media="$(cd ../output && pwd -P)"
proof=docs/testing/assets/grade225
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c -) < "$proof/media.sha256"
python3.12 -ISB scripts/maintenance/current_portal.py --media "$media" --json | cmp - "$proof/final/freshness.json"
python3.12 -ISB tests/isolated/verify_attachment_records.py --media "$media" | cmp - "$proof/report.json"
```

[정리 내역](../operations/build-storage.md#웹-첨부파일-전송-시험)을 참고하세요. 학교에 이미 전달한 설치본, 갱신·복귀에 필요한 판과 원인 미확정 자료는 유지합니다. 이번 검토판은 실제 교내망에서의 동시 수신, 실물 IDE, 학교별 갱신·복원과 실제 인증 제공자 시험이 남아 있습니다.
