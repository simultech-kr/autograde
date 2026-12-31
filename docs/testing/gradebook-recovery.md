# 성적표 복원과 임시 패키지 검증

[교수자 절차](../operations/course-gradebook.md#이전-공개본으로-되돌리기) · [개발용 저장 공간](../operations/build-storage.md) · [기관 검토판 범위](portal-accounts-install.md)

2026년 12월 30일 개발 소스로 확인했습니다. `c8c3f245d854`는 검증 도구가 만든 소스 묶음의 식별자입니다. 원격 브랜치에 배포한 커밋이 아닙니다. 기존 `6927bcf50145`와 비교했을 때 설치 입력 482개 중 변경된 파일은 `course_gradebook.py`, `gradebook_excel.py`, `instructor_gradebook.py`입니다.

## 결과 확인

여기서는 이전 개발본의 보관 기록만 대조합니다. 원래 소스 지문은 당시 결과에 포함되어 있습니다. 후속판에서 성적표 모듈과 단위 시험을 변경했습니다. 현재 소스와 설치 파일은 [후속판 기록 대조](gradebook-install.md#기록과-배포-파일-대조)를 사용하세요.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade174"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
```

| 확인 대상 | 확인한 동작 | 근거 |
| --- | --- | --- |
| 교수자 Chrome | 표지에 병합 셀이 있는 엑셀을 올렸다가 성적 시트를 지정해 재시도. 공개·중지·복원·재공개를 직접 조작. 320·390·1366px에서 복원 영역 넘침 없음 | [실행 기록](assets/grade174/browser/check.json) · [모바일](assets/grade174/browser/review-390.png) · [PC](assets/grade174/browser/review-1366.png) |
| 학생 조회 | 학번 `0007`의 성적에서 출석률 `95.0%`만 확인. 비공개 열은 미리보기와 복원 초안에서 제외. 중지 직후와 복원 직후에 공개 성적이 없고 다시 공개할 때만 2차 공개본 확인 | 위 시나리오에서 수강생 조회 함수로 확인. 별도 학생 HTTP 테스트 포함 |
| 성적표·명단·이력·운영 도구 | 275건 통과. 계정 교체, 행 삭제, 명단·공개본 변경, 학기 정산, 수업 경계, 학생 조회와 메뉴 동작 포함 | [검사 파일·지문](assets/grade174/verified-tests.json) |
| 임시 패키지·정리 | 148건 통과. 파일 점유·검사 실패·기록 변경·재개를 모의 시험 | [검사 파일·지문](assets/grade174/storage-tests.json) |
| 표준판·Google판 | 설치 파일에서 각 480개 소스와 wheel 안의 278개 Python 모듈을 입력과 비교. 설치 시 바꾸는 README 두 개 제외. 새 시험 설치 ZIP을 보관하지 않음 | [검증 기록](assets/grade174/packages/verified.json) · [정리 후 기록](assets/grade174/packages/summary.json) |

기존 R10.49.37 도구는 개발 중인 복원 모듈을 참조해 빌드에 실패했습니다. 배포 당시 압축 파일에서 기존 검사값과 일치하는 원본을 꺼내 해당 구판 전용으로 고정했습니다. 현행 복원 구현과 검증값은 유지했습니다. 해당 구판 시험 22건은 275건에 포함됩니다.

운영 수업에서 성적을 바꾸지 않았습니다. 개발본을 새 장비에 설치하거나 실제 명단에 공개하는 시험은 남아 있습니다. 예전 공개본의 삭제 전 학생 수는 별도 원장과 대조해야 합니다.

## 합성 수업 재현

Chrome과 Playwright, 프로젝트 테스트 의존성이 있는 Mac에서 실행합니다. 임시 수업·브라우저 프로필은 종료 시 정리됩니다. 아래 경로에는 검증용 화면 2장과 결과 파일만 남습니다.

```bash
set -eu
umask 077
PY="$PWD/.cache/asgi-acceptance/bin/python"
out=$(mktemp -d /private/tmp/grade-review.XXXXXXXX)
echo "$out"
PYTHONPATH=src:.:tests/integration "$PY" -B tests/isolated/check_gradebook_recovery.py "$out/browser"
```

파일명에 `tests`가 있는 두 결과 JSON에는 해당 회귀 시험의 Python 파일과 실행 당시 지문이 있습니다. 위의 지문 확인을 마치고 필요할 때만 같은 테스트를 다시 실행합니다.

```bash
set -eu
PY="$PWD/.cache/asgi-acceptance/bin/python"
export PYTHONPATH=.:src:tests/integration PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
"$PY" -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
import json, subprocess, sys
for name in ("verified-tests", "storage-tests"):
    suite = json.loads(Path("docs/testing/assets/grade174", name + ".json").read_text())
    with TemporaryDirectory() as root:
        subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        "--basetemp", root + "/pytest", *suite["tests"]], check=True)
PY
```

## 패키지 검사와 자동 정리

Apple Silicon 개발 Mac, Python 3.12, Git, uv 0.10.9, 검토한 오프라인 빌드 도구와 Python 실습 ZIP을 사용했습니다. 최초 한 번은 `python3.12 -ISB scripts/portal_source_bundle.py --inspect`의 목록과 승인한 소스 지문을 확인합니다. 이 시험에 쓴 실습 ZIP의 SHA-256은 `cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6`입니다.

```bash
set -eu
umask 077
mkdir -p build/grade174
python3.12 -ISB tests/isolated/check_portal_packages.py \
  --build-tools "$PWD/.cache/python-institution-build" \
  --python-lab "$PWD/build/python-professor-check/ship96/work/Autograde-Python-Lab.zip" \
  --expected-inputs-sha256 ab406a64aaa4a4596c0261b5e27951746a302d786213aa215d44544c64884bf5 \
  --output "$PWD/build/grade174/packages"
```

- 새 검사에서는 `built_now=true`입니다. 두 ZIP과 소스 번들, 안내 등 24,135,567바이트를 검증하고 작업 사본을 정리했습니다. 남은 파일은 `verified.json`과 `summary.json` 두 개, 총 1,915바이트입니다. 디스크 여유 공간 증가량과 구분합니다.
- 동일 입력과 경로로 재실행해 `built_now=false`, `scratch_removed=true`와 기록 파일의 동일성을 확인했습니다. 로컬 기록 재사용은 수령한 ZIP의 무결성이나 서버 설치 상태를 확인하지 않습니다.
- 시험 자체가 실패하면 작업 사본을 유지합니다. 원인을 해결한 뒤 같은 경로로 실행하면 같은 입력의 과거 실패 사본도 성공 후 다시 검토합니다. 소스가 달라지면 같은 기록을 덮어쓰지 말고 변경 내용을 검토합니다.
- 검증에 통과했지만 파일을 사용 중인 경우 `waiting.json`이 있을 때 정리 단계만 최초 시도 포함 최대 세 번 진입합니다. 계속 점유하면 같은 명령으로 정리만 재개합니다. 과거 실패 사본의 `pending-*.json`은 다음 명시적 재개까지 유지합니다. 지문 불일치, 모르는 파일, 링크나 검사 오류를 무시하지 마세요.

별도 보관 정리로 [R10.49.24의 과거 검사용 복사본 두 개](assets/grade174/inspection-cleanup.json)를 정리했습니다. 원본 두 파일, 검증·점검 보고서와 대조한 19,740,691바이트입니다. 이 정리는 새 패키지 시험이 과거 디렉터리를 검색해서 수행하는 작업이 아닙니다.
