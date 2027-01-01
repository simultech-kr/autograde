# 새 학교 수령·실습실 점검·수업 복원 시험

[현장 설치와 검수 안내](../operations/service-school-lab.md) · [두 판의 비교 결과](assets/grade230/summary.json) · [통합 ZIP 파일별 지문](assets/grade230/kit.json)

**Apple Silicon Mac에서 표준판과 Google 연동판의 신규 설치 및 수업 복원이 모두 통과했습니다.** 기관 평가판 `81c570880dc0`에 합성 기관, 임시 서명 키, 시험 분반과 학생 두 명을 사용했습니다. 학교 현장의 운영 승인과 재배포 승인은 보류 상태입니다.

## 학교에 전달할 도구

`Autograde-School-Lab-81c570880dc0.zip`은 414,395바이트이며 SHA-256은 `79939e61b567ae30049fe8812fc9b946a7fa98a4b23c30b44b723d8488e63150`입니다. 이 파일에는 [수령 전용 도구](service-school.md#수령할-파일)와 같은 실행 파일, 설치 안내, 서버 및 좌석 점검 도구가 있습니다. 실제 설치에는 공급사가 별도로 서명한 학교별 `shipment`와 해당 학교의 요청에 대한 응답이 필요합니다. 통합 ZIP에 주문과 발급 대장은 없습니다.

## Mac 실행 결과

| 검증 항목 | [표준판](assets/grade230/standard.json) | [Google 연동판](assets/grade230/google.json) |
| --- | ---: | ---: |
| 발급·상태 서명 검사 / 서명 대상 파일 | 4건 / 11개 | 4건 / 11개 |
| 설치 준비 파일 / 설치된 패키지 | 507개 / 79개 | 508개 / 87개 |
| 서버 기동 후 내부 및 HTTPS 각 8개 경로 정상 | 3회 | 3회 |
| 같은 Mac의 좌석별 8개 경로 정상 | 2개 좌석 | 2개 좌석 |
| 수업 준비 점검 / Python 정답·오답 채점 | 7/7 · 100점·0점 | 7/7 · 100점·0점 |
| 학생용 연습 ZIP과 교수자 원본 일치 | 2명 | 2명 |
| 재제출 최신 점수 / 이전 최고점 | 60점 / 100점 | 60점 / 100점 |
| 복원 후 접수증 / 코드 원본 / 보고서 이력 | 2건 / 2개 / 3개 | 2건 / 2개 / 3개 |
| 다른 학생의 제출 코드 다운로드 거부 | 2건 | 2건 |
| 수동 확인 및 현장 승인 기록 발급 | 0건 | 0건 |

1. 학교별 요청과 응답을 대조하고 오프라인 설치 후 같은 설치 명령을 반복했습니다. 기존 설치를 확인한 다음 첫 관리자와 MFA, 로컬 Nginx HTTPS 및 Docker의 Linux ARM64 채점기를 사용했습니다. 인증서 오류 후 재검사와 교수자 계정의 관리자 진단 접근 거부도 확인했습니다.
2. 공개 예제 3개와 학생별 연습 ZIP을 확인했습니다. 학생 한 명의 마감을 45분 연장하고 다른 학생에게 영향을 주지 않는지 검사했습니다. 제출 후 첫 접수증을 유지하면서 포털과 IDE API의 최신 점수 및 이전 최고점을 비교했습니다.
3. 수업 전후 백업을 검증했습니다. 잘못된 지문과 복원 대기 중 기동을 거부하는지 확인했습니다. 원래 설치를 분리하고 같은 위치의 새 설치에 복원한 뒤 접수 순서, 내려받은 두 버전의 코드 전체, 개인별 마감 및 보고서에 연결된 최신 코드를 대조했습니다.
4. 재개 과정에서 제출 지문을 64자리 문자열로만 예상한 시험을 수정했습니다. 서버의 `source_sha256`은 제출 묶음 전체의 SHA-256에 `sha256:`을 붙입니다. 시험에서 전송할 묶음으로 직접 계산한 값과 접수 결과를 비교합니다. [실행 시험 코드](../../tests/isolated/check_service_school_live.py)에서 확인할 수 있습니다.

## 화면과 자동 검증 범위

[연습 파일 점검 화면](assets/grade230/ui/practice.png) · [두 좌석 확인 화면](assets/grade230/ui/seats.png) · [오프라인 Chrome 검사 결과](assets/grade230/ui/screen.json)

표준판·Google 연동판과 Mac ARM64·Ubuntu ARM64·Ubuntu AMD64의 조합 6개에 **합성 점검 자료**를 사용했습니다. 밝은 화면과 어두운 화면, 320~1366px, 키보드와 인쇄를 포함해 화면 배치 504건을 검사했습니다. 잘못된 점검표 84건과 미완료 저장 6건을 차단했습니다. 취소·교체된 발급, 좌석 중복, 시간 만료, 중단 후 점검표 이어 쓰기도 확인했습니다. 브라우저 오류와 외부 요청은 각각 0건입니다.

[도구 회귀시험 240건](assets/grade230/regression.json)과 [검증 기록 판정 시험 21건](assets/grade230/records-tests.json)이 누락 없이 통과했습니다. 중단된 시험을 포함한 [임시 파일 정리 내역](../operations/build-storage.md#새-학교-통합-설치-시험)을 별도로 남겼습니다.

**현장에서 남은 확인**은 실제 기관의 발급과 승인, Ubuntu 신규 설치, 서로 다른 실물 PC 두 대와 학교망, 학생 IDE 창에서의 작업 및 외부 Google 계정 로그인입니다. [출하 판단](../operations/commercial-readiness.md#현재-출하-판단)에 따라 재배포 권리와 현장 인수 기록을 확인해야 합니다.

## 기록 대조

검토용 매체가 있는 개발 Mac에서 저장소 루트를 기준으로 실행합니다. 설치, 발급, 채점, 화면 캡처를 다시 하지 않고 보관된 파일과 시험 결과를 대조합니다.

```bash
set -eo pipefail
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade230"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB scripts/maintenance/current_portal.py --media "$media" --json | cmp - docs/testing/assets/grade225/final/freshness.json
python3.12 -ISB scripts/build_service_school_lab.py --media "$media" --check | cmp - "$proof/kit.json"
python3.12 -ISB tests/isolated/check_service_school_ui.py --media "$media" --verify | cmp - "$proof/ui/screen.json"
python3.12 -ISB tests/isolated/verify_service_school_lab.py --media "$media" | cmp - "$proof/summary.json"
```

## 설치부터 다시 시험할 때

아래는 개발용 Apple Silicon Mac의 합성 수업 재현 명령입니다. 검토한 오프라인 패키지와 채점 이미지, Python 3.12 시험 환경, Chrome, Node.js, Nginx 및 현재 사용자의 Docker Desktop 소켓이 필요합니다. 전용 시험 계정에서 실행하고 원격 Docker 설정이 있으면 중단하세요. 각 판은 새 임시 경로를 사용합니다. 출력한 경로의 `test/summary.json`과 종료 상태를 확인하세요.

```bash
set -eo pipefail
umask 077
media="$(cd ../output && pwd -P)"
data="$PWD/build/python-professor-check/roll19/airgap"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
for edition in standard google; do
  dst="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
  echo "$edition $dst"
  .cache/asgi-acceptance/bin/python -IB tests/isolated/check_service_school_live.py \
    --media "$media" --offline "$data/$edition" --operator "$edition" --output "$dst/test"
done
```
