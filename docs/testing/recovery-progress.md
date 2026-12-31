# 채점 복구 화면과 설치판 전환 시험

2026년 12월 29일 · Python 기관 평가판 `08ca712571a0` · 내부 시험

[교수자 사용법](../operations/recovery-progress.md) · [설치 담당자 절차](../operations/retry-update.md) · [채점 복구 화면](assets/seat119/progress-1366.png) · [휴대폰 화면](assets/seat119/progress-390.png)

## 결과를 읽는 기준

Mac 한 대의 로컬 HTTPS 환경에서 전용 합성 계정과 Python 과제를 사용했습니다. 표준판과 Google 연동판은 차례로 실행했습니다. 각 행은 별도의 시험입니다. 학생 수는 동시 수업 40석 모델이며 실제 단말 40대를 사용하지 않았습니다.

| 시험 | 각 판에서 확인한 결과 | 표준판 | Google 연동판 |
| --- | --- | --- | --- |
| 신규 설치 후 재시작 | 웹 20석과 IDE 요청 방식 20석의 제출·재제출 80건. 채점 중 시험 서버를 중지하고 다시 시작한 후 결과 80건과 접수 조회·백업을 대조 | [기록](assets/seat119/install-standard.json) | [기록](assets/seat119/install-google.json) |
| 기존 판에서 갱신 후 복구 | 종전 수업에서 40건 채점 후 갱신. 재제출 40건을 중단시키고 일괄 복구해 같은 접수로 40건 공개. 복귀한 프로그램에서 원본 80건과 복구 이력 40건 대조 | [기록](assets/seat119/upgrade-standard.json) | [기록](assets/seat119/upgrade-google.json) |

두 번째 시험은 시험용 프로세스에서만 쓰는 Docker 소켓의 임시 별칭을 끊었다가 복원했습니다. 실제 엔진과 다른 서비스에는 변경을 가하지 않았습니다. 교수자 HTTPS 양식에서 오래된 선택과 중복 요청이 모두 거절됐습니다. 진행 중 상태를 조회하고 마지막에 원래 접수번호와 학생별 답안, 공개 결과를 대조했습니다. 각 판에서 20명은 점수가 올랐고 20명은 낮아졌습니다. 최신 점수와 최고점 내보내기를 따로 확인했습니다.

- 갱신과 복귀 각각에서 백업 대조 두 번, 설정과 수업 DB 보존, 로그인·제출·운영 상태 확인을 수행했습니다. 각 판에서 다른 학생의 자료를 조회하는 요청 40건도 거부됐습니다.
- [브라우저 검증](assets/seat119/ui.json)은 실제 HTTP·SQLite·Chrome에서 320, 390, 768, 1100, 1101, 1366px 너비를 사용했습니다. 이 화면 시험만 채점 상태를 직접 바꿔 공개 한 건과 재중단 한 건을 재현했습니다. JavaScript가 켜진 경우와 꺼진 경우의 요청 횟수, 최근 내역, 원래 접수 유지와 필터 동작을 확인했습니다.
- [서버와 탐색 검사](assets/seat119/http.json)에는 50건 동시 선택, 한 건이 바뀐 경우 전체 취소, 권한과 다른 수업 접근, 자동 조회 응답에 학번·제출번호가 노출되지 않는지 확인하는 시험이 포함됩니다. 실제 격리 채점의 일괄 복구 규모는 판별 40건입니다.
- [설치 패키지 검사 44건](assets/seat119/wheel.json)에서는 두 ZIP에 들어 있는 서버 패키지를 대조하고 한 번만 설치했습니다. 채점 중단과 마감 후 복구, 이전 최고점, 실제 완료 화면과 자동 조회를 확인했습니다. 시간 부족 시험은 실제 첫 테스트 실행 후 채점기의 남은 시간 계산만 앞당겼습니다.
- [갱신 도구 회귀시험 163건](assets/seat119/updater-tests.json)과 [오프라인 안내 화면](assets/seat119/guide.json)도 검증했습니다. 새 안내 화면은 4개 너비에서 외부 요청 없이 열렸습니다. [최종 회귀시험 1,602건](assets/seat119/regression.json)은 선택한 서버·설치·운영 모듈의 시험입니다. 앞선 시험과 항목이 일부 중복되므로 단순 합산하지 않습니다.

**이 Mac 시험의 범위 밖**에는 실제 Google 계정과 Classroom 연결, 교내 프록시·방화벽, Windows·Linux 장비의 설치, 전원 차단·디스크 유실 후 복원, 실학생 부하와 장시간 운영이 있습니다. [Ubuntu 후속 시험과 판별 전용 검사기](ubuntu-recovery.md)를 별도로 확인하세요. 서명·기관별 검수·상용 배포 승인은 별도 절차가 필요합니다.

## 원본 파일

`08ca712571a036d0ac16b06d9bd3724ca4dbce2a`는 선별한 소스의 독립 빌드 스냅샷입니다. Git 작업 브랜치의 커밋이나 원격 태그로 사용하지 마세요. [직전 판과 달라진 입력](assets/seat119/changes.json)은 서버 모듈 7개와 빌드 스크립트 1개입니다. [소스 묶음](assets/seat119/source.json) · [빌드 기록](assets/seat119/build.json) · [설치판별 지문](assets/seat119/release.json)

| 파일 | SHA-256 |
| --- | --- |
| Autograde-Portal-standard.zip | `b389b41a3d08af8e53c346ded28de9fa444825afbf91029ea9bcf4db326fb102` |
| Autograde-Portal-google.zip | `a3fce23bd067ac1734a534f8febdfbcc5e29de3377fed4deea9916194b813529` |
| Autograde-Update-08ca712571a0.pyz | `434552bb95a44cec317c8ef990213848c718244600629846e338c7c0bb4a5f67` |
| 두 ZIP의 공통 서버 wheel | `36162376565246adf73be929d889c98c27b87b146c8b37650d7233ed6a9b98f6` |

## 보관한 기록 대조

[정리 기록](assets/seat119/storage.json)에서 시험 폴더의 디스크 점유량과 최종 보관 파일의 크기를 확인할 수 있습니다. 확인한 전체 시험 기록의 `SHA256SUMS` 지문은 `8046963f84730b976137251497cf069aea2056a6f4548c730045de93ea62dd69`입니다.

저장소 루트에서 실행합니다. 매체는 기본적으로 저장소 옆 `output`에 있습니다. 갱신 전 설치 ZIP, 갱신 후 설치판과 소스, 갱신 도구가 모두 필요합니다. [기록 지문](assets/seat119/SHA256SUMS)과 [매체 지문](assets/seat119/media.sha256)을 검증할 때는 설치 파일을 풀거나 서버를 기동하지 않습니다. 파일이 다르면 덮어쓰지 말고 원본과 보관 위치부터 확인하세요.

```bash
evidence="$PWD/docs/testing/assets/seat119"
media="$(cd ../output && pwd)"
(cd "$evidence" && shasum -a 256 -c SHA256SUMS) &&
  (cd "$media" && shasum -a 256 -c "$evidence/media.sha256") &&
  python3.12 -ISB scripts/build_retry_update.py --check \
    --output "$media/Autograde-Portal-Python-08ca712571a0-Update"
```

## 재현이 필요할 때

전용 Mac 시험 장비에서 일반 사용자로 실행합니다. Python 3.12 시험 환경에 pytest와 Playwright, 서버 의존성을 준비합니다. Chrome과 로컬 Docker가 필요합니다. 새 시험 폴더는 매체 밖의 짧은 경로를 사용합니다. 각각 완료 후 `summary.json`의 `passed`와 `scratch_removed`를 확인합니다. 실패한 폴더는 원인 확인용으로 보존합니다.

```bash
umask 077
kit="$media/Autograde-Portal-Python-08ca712571a0"
image="docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
work=$(mktemp -d /private/tmp/agr.XXXXXXXX)
python3.12 -IB tests/isolated/check_recovery_portal.py --output "$work/ui" &&
  python3.12 -IB tests/isolated/check_recovery_wheel.py \
    --kit "$kit" --output "$work/wheel" --image "$image"
```

실제 설치 전환 시험은 같은 전용 장비에 Node.js와 npm, Nginx, 판별 오프라인 의존성 폴더를 추가로 준비합니다. `offline` 아래에 각 판의 `wheels`, `npm`이 있어야 합니다. 한 판이 끝날 때마다 기록과 정리 여부를 확인하고 `edition=google`로 바꿔 반복합니다. 기존 설치 경로나 운영 계정을 받지 않습니다.

```bash
edition=standard
offline="$HOME/autograde-airgap"
previous="$media/Autograde-Portal-Python-d833beb51633"
python3.12 -IB tests/isolated/check_retry_update.py \
  --operator "$edition" --image "$image" --offline "$offline/$edition" \
  --archive "$previous/Autograde-Portal-$edition.zip" \
  --target "$kit/Autograde-Portal-$edition.zip" \
  --updater "$kit-Update/Autograde-Update-08ca712571a0.pyz" \
  --output "$work/$edition"
```
