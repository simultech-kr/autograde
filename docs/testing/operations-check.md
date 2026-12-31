# 채점 중단 점검기 2판 검증

[전산 담당자와 교수자 안내](../operations/operations-check.md) · [ZIP과 실행 파일 지문](assets/grade222/package.json) · [파일 정리 내역](../operations/build-storage.md#채점-중단-점검기-2판과-합성-시험)

## 검증 결과

**Mac에서 설치한 최신 두 판 모두 중단됐던 답안을 원래 접수로 복구했습니다.** 실제 학교 서버와 학생 자료는 사용하지 않았습니다. 이 기록은 기관 출하 승인이 아닙니다.

| 대상 | 확인한 범위 |
| --- | --- |
| `e27cbae6b282` [표준판](assets/grade222/standard.json) 및 [Google 연동판](assets/grade222/google.json) | Apple Silicon Mac의 새 설치본, 오프라인 의존성, 로컬 HTTPS, Linux ARM64 Docker 채점, 학생 API, 관리자와 교수자 화면, 백업 대조 |
| `7e38d1d20d87` 및 `3d1ca87cd4ba`의 두 에디션 | [원본 ZIP 대조](assets/grade222/reuse.json)와 점검기 호환성 확인. [이전 설치 시험](grading-check.md)은 당시 점검기의 기록입니다. |
| [화면 시험](assets/grade222/browser.json) | Chrome에서 6가지 예시, 12개 너비, 2개 테마로 총 144개 조합을 확인했습니다. 가로 넘침과 외부 요청은 없었습니다. 키보드 이동과 A4 출력도 확인했습니다. [밝은 화면](assets/grade222/screens/light.png) · [어두운 화면](assets/grade222/screens/dark.png) |
| [회귀시험 최종 결과](assets/grade222/final-tests.json) | 40개 테스트 모듈에서 1,346건 통과, 건너뜀 0건. [앞선 실행](assets/grade222/regression.json)은 보관 자료 대조 테스트 추가 전 기록이므로 두 값을 합산하지 않습니다. |

### 중단부터 결과 확인까지

1. 배포 ZIP의 실행 파일, 설치본과 내부 패키지를 대조했습니다. 내부 주소와 로컬 HTTPS에서 각각 8개 경로를 확인하고 합성 계정으로 관리자 MFA 등록, 분반 준비, Next.js 결과 화면 설정과 이동을 시험했습니다.
2. 한 건의 합성 Python 정답을 접수할 때 시험 서버 프로세스에서만 사용하는 Docker 연결을 임시로 끊었습니다. 접수 응답은 202였고 미채점 결과 조회는 404였습니다. Docker 데몬은 중지하지 않았습니다.
3. 관리자 화면과 집계에 미해결 한 건이 표시됐습니다. 담당 교수자의 기관 전체 조회는 403이었고, 담당 수업에서는 답안을 확인했습니다. 점검기는 종료값 1과 `runner_image_missing`을 기록했습니다. 로컬 이미지가 있어도 조회가 실패할 수 있음을 재현했습니다.
4. 엔진 연결을 복구해 지정 이미지가 Linux ARM64용임을 확인한 뒤 교수자가 같은 접수로 복구했습니다. 최초 요청이 상세 화면으로 이동했고 반복 요청은 409였습니다. 접수 원본과 코드 지문이 보존됐고 학생 API에서 100점을 확인했습니다. 운영 집계는 0건이 됐습니다.
5. 기관·수업·개별 접수 범위로 다시 점검했습니다. 점검 전후 제출·채점·공개 이력이 같았습니다. 서비스를 종료한 뒤 무결성, 백업 검증과 임시 복원 대조를 통과했습니다. 운영 경로로 복원하거나 복원한 서비스에서 수업을 재개하는 시험은 포함하지 않았습니다.

[첫 표준판 시험](assets/grade222/superseded.json)은 보고서 양식이 없는 과제에 대해 시험기가 `report_revisions` 항목을 요구해 백업 대조에서 중단됐습니다. [백업 코드](../../src/autograde/backup_reports.py)는 양식이 없으면 해당 통계를 생략합니다. 시험기를 고쳐 세 보고서 항목의 부재와 제출 이력의 일치를 확인하고 새 표준판 시험을 처음부터 반복했습니다. 첫 실행은 실패로 남겼습니다.

## 기록 대조

저장소 루트에서 보관 기록과 원본을 검사합니다. 아래 명령은 재설치나 새 VM을 요구하지 않습니다. 지문이 일치하지 않으면 기존 원본을 덮어쓰지 말고 차이를 확인합니다.

```bash
M="$(cd ../output && pwd -P)"
U="$PWD/docs/testing/assets/grade222"
(cd "$U" && shasum -a 256 -c SHA256SUMS)
(cd "$M" && shasum -a 256 -c "$U/media.sha256")
shasum -a 256 -c "$U/source.sha256"
python3.12 -ISB scripts/maintenance/current_portal.py --media "$M"
python3.12 -ISB scripts/maintenance/operations_records.py --media "$M"
python3.12 -ISB scripts/build_operations_check.py --check --output "$M/Autograde-Grading-Check-29-v2.zip"
```

`operations_records.py`는 점검기 ZIP과 실행 파일을 다시 구성해 배포본과 비교합니다. 설치 ZIP 여섯 개의 지문, 에디션, 소스 목록과 모듈, Python 패키지를 확인하고 신판 두 설치본의 시험 기록을 대조합니다. `installed_now=false`는 이 명령이 설치를 시작하지 않았다는 뜻입니다. [점검기 1판의 기록](grading-check.md#기록-대조)과 [이전 갱신 조합](classwork-update.md)은 독립적으로 보존합니다.

### Mac에서 재시험하기

준비된 QA Mac에서만 사용합니다. Python 3.12 가상환경, Node.js, Nginx, 에디션별 오프라인 의존성, 지정 Linux ARM64 이미지와 로컬 Docker 연결이 필요합니다. 사용자 지정 Docker 접속 환경변수는 받지 않습니다. `--check`만 사용하면 배포 입력을 확인합니다. 실제 시험은 두 판을 한 번에 하나씩 진행합니다.

```bash
PY="$PWD/.cache/asgi-acceptance/bin/python"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
PIN="4738df9cc6e1c3cf75bf34b0c3cfb34e35a9d06ac0a07045c228e756978a1ddf"
EDITION=standard
"$PY" -IB tests/isolated/check_operations_live.py --media "$M" --operator "$EDITION" --diagnostic-sha256 "$PIN" --check
```

입력 확인이 끝나면 실행합니다. Google 연동판은 `EDITION=google`로 바꾸고 입력 확인부터 반복합니다.

```bash
(
    set -eu
    umask 077
    STAGE="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
    echo "$STAGE"
    "$PY" -IB tests/isolated/check_operations_live.py --media "$M" --operator "$EDITION" \
        --diagnostic-sha256 "$PIN" --output "$STAGE/test" \
        --offline "$PWD/build/python-professor-check/roll19/airgap/$EDITION"
    cat "$STAGE/test/summary.json"
)
```

## 이전 AMD64 시험의 중단

[Ubuntu 24.04 AMD64 상태 기록](assets/grade222/amd64.json)은 **이전 판** `3d1ca87cd4ba`에서 `7e38d1d20d87`로 갱신하는 가상 환경입니다. 최신 포털의 설치 결과에 포함하지 않습니다.

- 첫 표준판 시험에서 갱신 전 접수 후 채점이 중단됐습니다. 원인은 확인되지 않았습니다.
- 두 번째 시험에서는 갱신 전 설치의 Next.js 빌드 후반 메시지와 `TimeoutExpired`가 기록됐습니다. 제출 단계에 도달하지 못해 첫 중단 사유를 재확인할 수 없었습니다. Google 연동판은 시작하지 않았습니다.
- [설치 스크립트](../../scripts/deploy/deploy.py)는 `npm run build`를 포함한 하위 명령에 기본 900초를 적용합니다. 이 제한에 걸렸을 가능성이 있으나 확보한 기록으로는 어느 명령이 시간 초과됐는지 단정할 수 없습니다. 기록된 OOM 종료는 0건입니다.
- [조회 명령과 보관 규칙](operations-interruptions.md#이전-설치판의-amd64-관찰)을 따릅니다. 해당 시험은 두 번 중단됐으므로 기존 폴더와 원본을 유지합니다. 실물 AMD64에서 설치 단계별 소요 시간, 예제 채점, 동일 접수 복구와 결과 조회를 별도 검증합니다.

실제 Google OAuth 로그인과 Classroom 연결, 실습실 좌석, 최신판의 기관별 갱신·복귀와 운영 경로 복원은 [출하 판단](../operations/commercial-readiness.md#현재-출하-판단)에 따라 별도로 진행합니다.
