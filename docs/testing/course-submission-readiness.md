# 수업 시작 전 제출 상태 점검

**2026년 12월 30일 · `e0d6c0c18db4` · Apple Silicon Mac 신규 설치·갱신·복귀 검토용**

[교수자용 상태별 조치](../operations/lesson-monitor.md) · [전산 담당자 갱신 절차](../operations/readiness-update.md) · [기관 도입 전 점검](../operations/commercial-readiness.md) · [이전 판의 인수와 갱신](gradebook-delivery.md)

## 무엇을 확인했나요?

교수자 화면이 연결과 작업자 상태만 보고 **점검 통과**를 표시할 수 있었습니다. 제출 기록을 읽지 못하거나 저장 공간이 부족한 상황, 오래 기다리는 접수 건과 채점 시간 누락을 각각 재현했습니다. 이제 **담당 수업 → 분반 → 수업 개요 → 수업 서버**에 해당 항목과 조치가 표시됩니다.

1. 관리자가 **서버·실습실 운영 → 준비 상태 점검**을 실행합니다. 교수자가 수업 개요를 새로 열면 최근 결과가 표시됩니다. 서버 전체의 제출 상태이며 개인별 접수 여부는 실습 교실에서 확인합니다.
2. 교수자에게는 항목과 시각, 조치만 표시합니다. 세부 진단은 관리자에게만 열립니다. 교수자 화면을 열 때마다 저장소를 조회하거나 새 시험을 요청하지 않습니다.
3. 연결 점검과 제출 상태 중 먼저 측정한 값이 5분을 넘기면 다시 점검해야 합니다. 측정에 실패하거나 자료가 없을 때도 정상으로 표시하지 않습니다. 열린 탭의 만료 안내에는 JavaScript가 필요합니다.

| 검증 | 결과 |
| --- | --- |
| [자동 시험](assets/grade178/verified-tests.json) | 관련 단위·통합 시험 857건 통과, 건너뜀 0건. SQLite 조회 실패, 지연, 작업자 중단, 동시 점검, 만료와 복구 포함 |
| [Chrome](assets/grade178/browser.json) | 너비 320~1366px 8종, 밝은 테마와 어두운 테마. 경고 후 복구와 열린 탭의 만료 확인. 자동 새로고침·추가 점검·외부 요청 0건 |
| [표준판](assets/grade178/standard.json) · [Google 연동판](assets/grade178/google.json) | 각 판 새 설치, 관리자 MFA 등록, 담당 지정 전 수업 접근 거부와 지정 후 조회, 교수자 상세 진단 접근 거부. 내부 8개와 로컬 HTTPS 8개 경로 통과 |
| 각 설치판의 합성 수업 | 작업자 2개로 Python 정답 100점·오답 0점 확인. 학생 1명이 IDE API로 과제를 수령·다운로드하고 제출한 뒤 재제출. 최신 60점·이전 최고 100점 확인, 로그아웃과 백업 내 접수 2건 확인 후 종료 |

시험 인증서 유효기간은 2시간입니다. 실제 HTTPS 접속과 채점에 성공해도 관리자가 본 만료 임박 경고가 교수자 화면의 **외부 접속·제출 경로**에 반영됐습니다. 저장 공간·제출 기록·채점 지연 오류는 별도의 합성 시험에서 주입했습니다.

이 식별자는 [검토용 소스와 두 설치 ZIP](assets/grade178/packages/summary.json)에 해당합니다. 원격 Git 브랜치나 운영 서버에 반영하지 않았습니다. 실제 Google 로그인, 학생 PC의 IDE 조작, 교내망, Ubuntu 설치·갱신과 공급사 서명은 이 Mac 시험의 범위에서 제외했습니다. [후속 Ubuntu 검증과 기관 도구 점검](readiness-delivery.md)은 별도로 기록했습니다. [40명 동시 제출 기록](gradebook-class.md)은 이전 판에 해당합니다.

## 기록과 배포 파일 대조

이 문서의 `source.sha256`과 `check_gradebook_baseline.py`는 당시 개발 파일까지 검사합니다. 운영 점검 이력과 보고서 기능을 반영한 작업 공간에서는 [두 버전의 배포 원본 대조](operations-install.md#기록과-배포-파일-대조)를 먼저 사용하세요. 현재 개발 파일과의 차이만으로 구판 ZIP을 다시 만들 필요는 없습니다.

저장소 루트에서 실행합니다. 새 설치와 재빌드는 하지 않습니다. 배포 파일이 없으면 `media=` 앞까지만 실행하세요. 두 판의 파일을 함께 대조하려면 이전 `abc69d6ee0b9`와 현재 `e0d6c0c18db4` 검토 폴더의 상위 경로를 `media`로 지정합니다. 마지막 명령은 Apple Silicon 개발 Mac의 Python 3.12 시험 환경을 사용합니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade178"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_gradebook_baseline.py
media="$(cd ../output && pwd -P)"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_gradebook_baseline.py --media "$media"
"$PWD/.cache/asgi-acceptance/bin/python" -IB tests/isolated/check_course_readiness_install.py --media "$media"
```

이전 소스 목록의 753개 파일은 그대로 일치해야 합니다. 서버 파일 4개는 새 지문과 대조합니다. 이전 배포 묶음의 입력 501개와 새 소스 묶음을 비교해 그 4개만 바뀌었는지, 두 ZIP에 담긴 서버 모듈과 시험한 패키지가 같은지 확인합니다. 마지막에 `Verified source and both installers e0d6c0c18db4`가 출력됩니다. 파일 지문은 공급사 서명과 별도로 확인합니다.

## 갱신과 복귀 검증

[표준판](assets/grade179/standard.json)과 [Google 연동판](assets/grade179/google.json)을 별도 설치해 각각 `abc69d6ee0b9 → e0d6c0c18db4 → abc69d6ee0b9` 순서로 검증했습니다. 시험 장비 한 대와 합성 학생 두 명을 사용했습니다. 실제 교내망 접속이나 Google 서비스 호출은 없었습니다.

| 시점 | 확인한 내용 |
| --- | --- |
| 갱신 직전 | 합성 학생 두 명의 Python 제출 2건, 개인 자료 2개, 보고서 2개 버전, 공개 성적표 2건과 첫 공개본에서 만든 비공개 초안 1건을 준비했습니다. |
| 전환 시 | 갱신과 복귀 모두에서 오래된 백업을 거부했습니다. 최신 백업을 검증해 복원 연습 후 전환하고, 다시 백업·복원 연습을 거쳤습니다. 중지 상태와 파일 보존, 프록시 설정을 확인했습니다. |
| 갱신 직후 | 관리자가 기존 MFA로 재로그인하고 점검했습니다. 담당 교수가 인증서 만료 경고를 확인하고 관리자용 상세 진단에는 접근하지 못했습니다. Google 연동판에서 모의 인증 제공자로 Classroom 조회 종료와 학생 로그인 유지를 확인했습니다. |
| 재제출 | 두 학생의 최신 점수는 60점·100점, 이전 최고점은 100점·60점이었습니다. 이전·최신 본인 코드 다운로드, 타인 코드 접근 거부와 교수자의 최신·최고점 제출물 내보내기를 확인했습니다. |
| 복귀 직후 | 접수 4건, 보고서 2개 버전과 첫 제출 연결, 해제한 IDE 연결의 접근 거부를 확인했습니다. 성적표 테이블 3개의 모든 행을 대조했습니다. 복귀 후에도 학생은 출석률만 보다가 교수자가 초안을 검토해 3차 공개한 뒤에야 복원한 점수와 개인 확인 문구를 확인할 수 있었습니다. |

세 기동 시점마다 내부 8개 및 로컬 HTTPS 8개 경로를 대조했습니다. [오프라인 안내서](assets/grade179/guide.json)는 Mac과 Ubuntu용 HTML을 Chrome에서 화면 64가지 조합으로 확인했습니다. 스크립트 없이 키보드 이동, 확인란, 오류 16종 안내와 인쇄를 시험했습니다. 페이지별 명령 12개의 본문과 Bash 구문을 대조했습니다. 실제 전환은 별도 시험 코드로 동일한 갱신 프로그램을 호출했습니다.

[갱신과 기존 화면을 포함한 자동 시험 1,069건](assets/grade179/verified-tests.json)이 통과했고 건너뛴 시험은 없습니다. 새 설치 기록의 857건도 이 수치에 포함됩니다. 별도 프로세스를 갱신 6개 지점과 복귀 7개 지점에서 각각 중단했습니다. 전환 완료 기록에 따라 복구하거나 전환 직전 프로그램으로 되돌아오고 재시도해도 미공개 초안이 유지됐습니다. 빌드, 두 번째 백업 검사, 포털 기동에 실패한 경우도 확인했습니다.

아래 명령은 시험 기록을 대조합니다. 새 수업, 시험 설치, 스크린샷을 만들지 않습니다. `media=` 앞까지는 저장소만으로 실행할 수 있습니다. 전체 대조에는 두 버전의 검토 폴더와 새 갱신 도구 폴더·ZIP이 필요합니다.

```bash
set -eu
proof="$PWD/docs/testing/assets/grade179"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
python3.12 -ISB tests/isolated/check_readiness_update_records.py
media="$(cd ../output && pwd -P)"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_readiness_update_records.py --media "$media"
```

전체 대조에서는 `passed=true`, `media_checked=true`, `mac_upgrade_and_rollback=2`를 확인합니다. `production_approved=false`는 운영 승인이 남았다는 뜻입니다. 자동 정리 대상 작업 파일의 크기 합계는 2,496,924,789바이트입니다. 두 시험의 작업 파일은 모두 정리됐고 Docker가 사용 중인 빈 경로만 합계 8개를 보존했습니다.

## 변경 후 재시험

화면만 수정했다면 로컬 Chrome과 Playwright가 설치된 환경에서 `.cache/asgi-acceptance/bin/python -IB tests/isolated/check_submission_status_page.py`를 실행합니다. 화면 사본을 저장하지 않습니다. 갱신 안내서만 수정했다면 `.cache/asgi-acceptance/bin/python -IB tests/isolated/check_readiness_update_guide.py --media "$(cd ../output && pwd -P)"`로 검사하세요.

설치 시험을 다시 해야 한다면 [전용 Mac의 설치 캐시와 채점 이미지](portal-connection-update.md#합성-수업-재시험)를 준비하세요. 기존 결과가 유효하면 재사용하세요. 표준판이 끝난 뒤 Google 연동판은 `edition=google`로 바꿔 실행합니다. 각 판은 별도 경로에 설치합니다. 아래 예시는 새 설치용입니다. 갱신·복귀를 다시 시험할 때는 명령의 `check_course_readiness_install.py`를 `check_course_readiness_update.py`로 바꾸세요. 이 실설치 시험은 이전 배포물의 소스 변경 이력도 대조하므로 `6927bcf50145` 검토 폴더까지 필요합니다.

```bash
set -eu
umask 077
edition=standard
media="$(cd ../output && pwd -P)"
export PATH="$PWD/.cache/node-v26.13.0-darwin-arm64/bin:$PWD/build/python-class-demo/test-native-nginx-1.31.10/commands:$PATH"
run="$(mktemp -d /private/tmp/aglab.XXXXXXXX)"
echo "$run"
"$PWD/.cache/asgi-acceptance/bin/python" -IB tests/isolated/check_course_readiness_install.py \
  --operator "$edition" --media "$media" --output "$run/test" \
  --offline "$PWD/build/python-professor-check/roll19/airgap/$edition"
cat "$run/test/summary.json"
```

성공하면 시험 설치와 합성 제출물, 임시 백업을 정리합니다. 이번에는 Docker가 사용하는 빈 폴더가 각 판에 4개씩 남아 `scratch_removed=false`로 기록됐습니다. 검증 기록을 제외한 잔여 파일은 두 판 모두 0개였습니다. 실패한 경로는 원인을 확인할 때까지 보존하세요. [자동 정리 대상 확인](../operations/build-storage.md)
