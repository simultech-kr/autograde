# 수업을 유지하는 프로그램 갱신·복귀 시험

[기관 담당자 절차](../operations/progress-update.md) · [모의 수업 결과](assets/seat109/review.json) · [파일 목록](assets/seat109/SHA256SUMS)

2026년 12월 29일 한국 시간 · Apple Silicon Mac · 기관용 Python 평가판 · 합성 수업

## 결과

학생 한 명이 100점을 받은 상태에서 프로그램을 갱신하고 60점으로 재제출했습니다. 직전 프로그램으로 복귀한 후 **최신 60점, 이전 최고 100점**을 대조했습니다. 두 제출의 코드 원본과 교수자용 최신·최고점 내보내기가 유지됐습니다. 두 설치판에서 각각 별도의 새 수업을 열었습니다.

| 확인한 사항 | [표준판](assets/seat109/standard.json) | [Google 연동판](assets/seat109/google.json) |
| --- | --- | --- |
| 이전 백업으로 갱신 시도 | 거부 | 거부 |
| 갱신 전후 백업 대조 | 2회, 제출 1건 | 2회, 제출 1건 |
| 같은 판 재적용 | 변경 없음 | 변경 없음 |
| 재제출 후 프로그램 복귀 전후 대조 | 2회, 제출 2건 | 2회, 제출 2건 |
| 학생의 원본 다운로드 대조 | 3회 | 3회 |
| 기존 판, 갱신판, 복귀판 기동 | 내부 8개·HTTPS 8개 경로 각각 3회 | 내부 8개·HTTPS 8개 경로 각각 3회 |
| 복귀 후 백업에서 확인된 제출 | 2건 | 2건 |

실제 로컬 Nginx, Uvicorn, Next.js, SQLite, Python 채점 컨테이너와 작업자 두 개를 사용했습니다. 모의 계정의 관리자 MFA 등록, 교수자와 학생 권한, 원본·wheel·실행 파일을 확인했습니다. 각 전환 직전과 직후에 수업 DB, 루브릭 DB, 배포 설정, Nginx 설정과 수업 설정 파일의 지문을 대조했습니다. Google 연동판은 설치 의존성과 수업 기능을 점검했습니다. 외부 로그인, 기관망, Ubuntu, 대규모 동시 접속, 신규 IDE 배포, 상용 서명과 GS 인증은 이 시험에서 확인하지 않았습니다.

[서버 설치 ZIP 두 판](assets/seat109/release.json)은 [독립 소스 번들](assets/seat109/source.json)에서 [각각 두 번 빌드](assets/seat109/build.json)해 동일한 파일을 얻었습니다. `58b007f9d7f6`과 `98d4db2c0858`은 검토한 빌드 입력으로 구성한 독립 Git 번들의 식별자입니다. 각 설치 목록은 459개 파일입니다. 바뀐 입력은 Python 모듈 4개와 웹·테스트 13개이고 wheel 내부에는 해당 4개 모듈과 RECORD만 변경됐습니다. 데이터베이스 스키마 28, 채점 규칙과 백업 형식은 같습니다. 두 설치판과 두 방향의 지문을 모두 확인합니다.

## 저장한 결과만 다시 확인

저장소 루트에서 설치 ZIP과 두 원본 번들, 갱신 도구를 둔 상위 폴더를 지정하세요. 경로 예시는 저장소 옆의 `output`입니다. 프로그램을 설치하거나 채점기를 기동하지 않습니다.

```bash
python3.12 -ISB scripts/check_progress_update.py --media "$(cd ../output && pwd -P)"
(cd docs/testing/assets/seat109 && shasum -a 256 -c SHA256SUMS)
```

`verified=true`와 모든 파일의 `OK`를 확인하세요. [기록 대조 도구](../../scripts/check_progress_update.py)는 설치 ZIP을 메모리에서 읽고 네 가지 원본과 시험 결과를 대조합니다. 대상 장비의 정상 기동 여부는 실제 설치 시험에서 별도로 확인합니다.

## 중단 시험과 재현

[전환 시험 27건](../../tests/unit/test_progress_update.py), [백업 검사 38건](../../tests/test_progress_preservation.py), [보관 기록 검사 4건](../../tests/unit/test_progress_check.py)이 통과했습니다. 갱신 6곳과 복귀 7곳에서 별도 시험 프로세스를 종료하고 다시 실행했습니다. 설치 기록 확정 전에는 직전 판을 복구하고 확정 후에는 반영된 판을 유지했습니다. 빌드 실패, 포털 검사 실패, 두 번째 백업 대조 불일치도 확인했습니다. 중단 시험에서는 임시 수업 DB와 실제 파일 이동을 사용하고 빌드·기동·백업 단계는 대역으로 교체했습니다. 위 표의 설치 시험은 정상 전환과 오래된 백업 거부를 실제 프로그램으로 확인했습니다.

```bash
PYTHONPATH="$PWD:$PWD/src:$PWD/tests/integration" python3.12 -B -m pytest -p no:cacheprovider -q \
  tests/unit/test_progress_update.py tests/unit/test_progress_check.py tests/test_progress_preservation.py
```

[갱신 도구 생성기](../../scripts/build_progress_update.py)는 `--output`에 아직 없는 파일 경로를 받습니다. [검토한 두 판](../../scripts/portal_update/progress_release.py)을 대상으로 만들며 설치 ZIP을 내장하지 않습니다. 시험을 다시 실행해야 하면 [격리 설치 시험](../../tests/isolated/check_progress_upgrade.py)에 판별 오프라인 의존성 폴더와 미리 준비한 채점 이미지 지문을 지정합니다. 기존 서비스를 실행 중인 PC에서는 수행하지 마세요.

```bash
media=$(cd ../output && pwd -P)
previous="$media/Autograde-Portal-Python-58b007f9d7f6"
current="$media/Autograde-Portal-Python-98d4db2c0858"
edition=standard
work=$(mktemp -d /private/tmp/agu.XXXXXXXX)
python3.12 -IB tests/isolated/check_progress_upgrade.py \
  --operator "$edition" --image "${IMAGE:?로컬 Python 채점 이미지의 전체 이름과 고정 지문}" \
  --offline "${OFFLINE:?판별 wheels와 npm 캐시의 상위 폴더}/$edition" \
  --archive "$previous/Autograde-Portal-$edition.zip" \
  --target "$current/Autograde-Portal-$edition.zip" \
  --updater "$current-Update/Autograde-Update-98d4db2c0858.pyz" \
  --output "$work/run"
```

Mac에서 한 판씩 새 경로로 진행합니다. Google 연동판은 `edition=google`로 바꾸세요. `$work/run/summary.json`의 `passed`와 `scratch_removed`가 모두 참인지 확인하세요. 실패한 경우 해당 경로는 조사용으로 유지됩니다.

## 자동 정리

[용량 기록](assets/seat109/storage.json)에 기록한 전체 임시 파일 크기는 **2,651,721,711바이트**입니다. 두 번의 빌드, 판별 모의 수업과 두 차례의 회귀시험이 포함됩니다. 최종 시험 수에는 앞서 실행한 61건을 중복 집계하지 않았습니다. 마지막 정리 구간의 볼륨 여유 공간은 145,080,320바이트 증가했습니다. 동시에 실행된 다른 작업도 이 값에 영향을 줄 수 있습니다. 가상화 프로세스가 잡고 있던 두 임시 경로에는 작은 완료 기록만 남겼습니다. 원본 설치판, Git 번들, 갱신 도구와 복귀용 실행 환경은 보존합니다.
