# 신규 설치 중단 점검 도구 검증

[설치 담당자 안내](../operations/portal-install-help.md) · [인수와 현장 점검](../operations/readiness-update.md#인수와-현장-점검) · [AMD64 시험](readiness-delivery.md#amd64-설치-중단과-재시험)

**2026년 12월 30일 · Mac · Python 3.12 · 기관 검토용**. 독립 도구가 Ubuntu와 Mac용 프로필을 읽습니다. 검증에는 기존 배포 ZIP을 사용했고 실제 설치, 서버 전환이나 운영 환경에서의 재개를 수행하지 않았습니다.

## 기록과 배포 파일 대조

저장소 루트에서 실행합니다. 기존 두 버전의 표준판과 Google 연동판, 별도 점검 도구를 대조합니다. 이 절차는 설치 사본이나 가상 머신을 만들지 않습니다.

```bash
set -eu
evidence="$PWD/docs/testing/assets/grade182"
media="$(cd ../output && pwd -P)"
(cd "$evidence" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$evidence/source.sha256"
(cd "$media" && shasum -a 256 -c "$evidence/media.sha256")
python3.12 -ISB scripts/build_portal_inspect.py \
  --output "$media/Autograde-Portal-Install-Check-e0d6c0c18db4" --check
```

[배포 지문](assets/grade182/package.json) · [검사 입력](assets/grade182/source.sha256) · [파일 8개](assets/grade182/media.sha256) · [기록 지문](assets/grade182/SHA256SUMS)

## 확인한 동작

| 사례 | 검증 내용 |
| --- | --- |
| `abc69d6ee0b9`와 `e0d6c0c18db4`의 표준판·Google 연동판 | 네 설치 ZIP의 지문을 대조하고 임시 경로에 원본과 합성 설치 기록을 준비했습니다. 판마다 12회, 총 48회 CLI를 별도 프로세스에서 실행했습니다. 호출 전후 경로·파일 식별자·크기·모드·수정 시각을 대조했습니다. |
| 처음 설치하다 중단 | `preparing`과 `failed`에서 설정과 사본이 일치하면 사전 점검을 안내합니다. Python 링크, 남은 Next.js 빌드 파일, Google 기능을 꺼 둔 연동판도 포함했습니다. |
| 다른 판·버전·설정 또는 예전 코드 | 원본과 설치 사본의 등록 파일을 바꾸거나 과거 Python 및 웹 파일을 추가하면 중단합니다. 재개·삭제는 실행하지 않습니다. |
| 수업 데이터·서비스·백업 복원·갱신·설치 완료 | 상태별 안내를 분리했습니다. 설치 중인 상위 폴더 잠금과 읽을 수 없는 입력, 잘못된 JSON, 링크와 권한 오류에서도 재시도를 권하지 않습니다. |
| [이전 AMD64 시험](assets/grade181/amd64-first-attempt.json) | 보존한 출력의 지문을 먼저 대조한 후 도구에 표준 입력으로 전달했습니다. [제한된 요약](assets/grade182/diagnosis.json)은 `npm_signal`과 `SIGSEGV`입니다. 어느 프로세스가 왜 종료됐는지는 확인되지 않았습니다. 콘솔 원문은 이 기록에 포함하지 않았습니다. |
| 배포와 임시 파일 | ZIP을 다시 조립해 바이트 단위로 대조했습니다. 이미 존재하는 경로와 변경된 도구는 거부합니다. 모든 합성 설치 사본은 시험 종료 후 회수했습니다. |

[점검·진단·기존 현장 검사와 정리 시험 257건](assets/grade182/verified-tests.json), [설치 재개 관련 33건](assets/grade182/resume-tests.json)이 통과했습니다. 두 번째 묶음은 기존 설치 시험 중 관련 항목만 선택했습니다. 네 배포본의 CLI 점검은 첫 번째 묶음에 포함됩니다. 이 결과로 배포 승인이나 AMD64 설치 성공을 판단할 수 없습니다.

## 개발 중 변경 후 재시험

`../output`의 기존 설치 ZIP 네 개와 Python 3.12의 pytest, 기존 웹 의존성이 필요합니다. 새로 다운로드하거나 다시 빌드하지 않습니다. Git 작업 경로에 남는 캐시를 줄이기 위해 bytecode와 pytest 캐시를 끕니다.

```bash
set -eu
export PYTHONPATH=.:src:tests/integration:tests/unit
export AUTOGRADE_SOURCE_TEST_KITS="$(cd ../output && pwd -P)"
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
python3.12 -B -m pytest -q -rs -p no:cacheprovider \
  tests/unit/test_{portal_inspect,portal_inspect_media,portal_failure,install_diagnosis}.py \
  tests/unit/test_{workspace_storage,grade_storage,qa_storage,stable_run,vault_disk,gradebook_site,readiness_site}.py
python3.12 -B -m pytest -q -rs -p no:cacheprovider tests/unit/test_deployment_runner.py \
  -k 'next_retry or interrupted_install or retry_rejects_replaced or failed_install_preserves_intended or installed_release_is_idempotent or pending_install_keeps_target or unmanaged_existing_directory'
```

변경한 도구를 패키징할 때는 `--check`를 빼고 **새로운 상위 경로** 아래에 같은 도구 폴더 이름을 지정합니다. 기존 설치판 ZIP이나 점검 기록을 덮어쓰지 마세요.
