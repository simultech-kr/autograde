# 학생이 제출하기 전의 코드와 교수자가 철회한 확장 복원 점검

**공식 제출이 0건이어도 복원해야 할 코드가 있다.** 학생이 실습실에서 로그아웃한 뒤 다른 자리에서 이어서 작업할 때는 서버에 저장한 버전을 사용한다. 교수자가 문제가 있는 확장을 철회했다면 복원 후에도 학생 배포 목록에 나타나지 않아야 한다.

이 문서는 개발 소스의 합성 시험 기록이다. 시험용 표준판과 Google 연동판을 새로 설치했다. 이전 R10.49.60 설치 파일을 교체하거나 운영 서버에 배포하지 않았다. 기관에서는 [운영 절차](../operations/institution-operations.md#복원-연습-보고서-읽기)에 따라 중지한 최신 사본으로 대조한다.

## 담당자 판단

교수자 포털의 **서버·실습실 운영 → 운영 상태 → 복원 연습 보고서 확인 방법**에 절차가 있다. [넓은 화면](assets/ide-recovery/rehearse-1366.png)과 [좁은 화면](assets/ide-recovery/rehearse-375.png)에서 같은 순서로 확인할 수 있다. 복원 명령은 별도 장비에서 실행한다.

| 상황 | 실제 연습 결과 | 다음 행동 |
| --- | --- | --- |
| 같은 학생이 백업 이후 한 번 더 저장했다 | [복원 중단 · 저장 이력 차이](assets/ide-recovery/lost.html) | 중지한 원본을 보존하고 마지막 저장·삭제가 반영된 백업을 찾는다. |
| 백업 직후 확장 하나를 철회했다 | [복원 중단 · 승인 이력 차이](assets/ide-recovery/revoked.html) | 학생 배포를 중지하고 마지막 철회 이후 사본과 대조한다. |
| 백업과 중지한 사본이 모두 최신이다 | [작업 버전 2건, 등록 확장 1건, 배포 승인 0건](assets/ide-recovery/current.html) | 시험 장비에서 재로그인해 저장본을 열고 확장 목록을 확인한다. |
| 비교할 최신 사본이 없다 | [버전 수는 확인, 최신 여부는 미확인](assets/ide-recovery/uncompared.html) | 명령이 정상 종료돼도 최신 상태를 확인할 때까지 서비스를 열지 않는다. |

수정 전 동일한 합성 실습에서 처음 두 상황까지 대조를 통과했다. 이제 백업 안의 파일 검사를 통과해도 **최신 사본과 다르면 설치 전에 중단**한다. 다른 학생의 작업으로 바뀌었거나 삭제한 작업이 다시 나타나는 반대 방향도 검사한다. 누락된 자료를 자동으로 병합하거나 철회한 확장을 다시 승인하지 않는다.

## 무엇을 검증했나

- [40명분 복원 기록](assets/ide-recovery/class40.json)에서 서로 다른 학생 저장공간 40개에 작은 Python 파일을 하나씩 저장했다. 첫 백업 이후 한 학생이 파일 크기를 바꾸지 않고 내용을 바꿨다. 이전 백업은 설치가 거절돼 대상 경로가 생기지 않았다. 최신 백업은 복원 후 41개 버전 모두 해당 학생의 목록에서 찾아 다시 다운로드했고 원본 바이트의 SHA-256과 일치했다. 공식 제출은 0건이다. 이 시험은 순차 저장이며 동시 부하·저장 한도 시험은 별도로 필요하다.
- [저장본 시험](../../tests/unit/test_restore_learning_checkpoints.py)은 시험 학생의 기기 인증과 버전별 다운로드, 이전 버전의 객체 유실, 정상 커밋이지만 다른 코드가 들어 있는 경우, 디렉터리·실행 속성, Git 압축 저장을 다룬다. 목록만 본 학생, 동일 내용을 다른 요청 키로 저장한 경우에는 새 버전으로 세지 않는다.
- [확장 시험](../../tests/unit/test_restore_extensions.py)은 과목별로 같은 파일을 공유하거나 운영체제별 다른 버전을 승인한 경우, 교체·철회·재승인, 원본과 등록 기록 불일치를 확인한다. 배포 승인은 학생 PC의 설치 완료와 구분한다.
- [두 설치본](assets/ide-recovery/installed.json)은 서버 모듈의 파일 목록과 해시를 비교했다. 표준판·Google 연동판에서 각각 60건이 통과했다. 로컬에 보관한 의존 패키지를 사용했으며 외부 계정 로그인은 시험하지 않았다. 실행 묶음은 [설치 도구](assets/ide-recovery/kit.json), [복원과 운영](assets/ide-recovery/operations.json), [이력 전반](assets/ide-recovery/history.json), [공통 테마](assets/ide-recovery/theme.json) 사이에 중복 사례가 있어 합산하지 않는다.
- [Chrome에서 보고서 4종](assets/ide-recovery/browser.json)을 320~1366px의 7개 너비·두 테마와 인쇄 모드에서 점검했다. [관리자 화면](assets/ide-recovery/admin.json)은 8개 너비에서 확인했다. 키보드로 본문에 진입할 수 있고, 포커스가 이동하면 건너뛰기 링크는 화면 캡처에도 남지 않는다.

## 검사 범위와 한계

`backup`과 `verify-backup`은 보존 버전별 압축 파일, 내부 파일과 실행 속성, Git 참조·커밋·트리를 검사한다. 시험 장비에 Git이 필요하다. 복원 중인 저장소의 설정을 사용하지 않고 별도 임시 저장소에서 객체를 읽는다. 학생 코드를 실행하거나 VSIX를 설치하지 않는다. 과목·확장·플랫폼별 등록과 승인·교체·철회를 순서대로 확인하고 현재 배포 목록과 대조한다.

`rehearse-restore`와 `restore`에 `--compare-data-root`로 별도 최신 사본을 지정해야 **백업 이후 변경**도 판별할 수 있다. 기준 사본에서는 저장 이력과 배포 기록을 읽는다. 최신 사본의 확보 시점 이후 저장한 코드, 서버로 전송하지 않은 로컬 파일, 개별 PC의 실제 설치 상태는 알 수 없다. 복원 성공은 기관의 운영 재개 승인을 대신하지 않는다.

## 개발 환경에서 재현

저장소 루트에서 Apple Silicon Mac, Python 3.12 시험 환경, Git, Chrome, Playwright, uv 0.10.9와 내부 설치용 의존 패키지 캐시를 사용했다. 실습용 DB나 개인 계정이 필요하지 않다. 아래 명령은 새 시험 폴더를 만들며 기존 자료를 지우지 않는다.

```sh
set -eu
umask 077
mkdir -p build
run="$(mktemp -d "$PWD/build/ide-recovery.XXXXXXXX")"
py="$PWD/.cache/asgi-acceptance/bin/python"
"$py" -IB tests/isolated/check_class_checkpoints.py "$run/class40"
"$py" -IB tests/isolated/check_ide_recovery.py \
  --media ../output/Autograde-Server-R10.49.60 --output "$run/installed"
PYTHONPATH="$PWD/src:$PWD" "$py" -B -m pytest -q -p no:cacheprovider \
  --basetemp "$run/examples" tests/unit/test_restore_learning_checkpoints.py -k rehearsal_reports
"$py" -IB tests/isolated/check_recovery_report_ui.py --ide "$run/examples" "$run/browser"
"$py" -IB tests/isolated/check_backup_readiness_ui.py "$run/admin" --ide
```

설치·복원 시험 도구는 성공 기록을 남긴 뒤 전용 작업 사본을 자동 정리한다. 실패하면 해당 경로를 보존한다. 화면 확인용 예제는 별도 폴더에 생성한다. 이번 시험에서는 보고서·이미지·검증 JSON을 [파일별 SHA-256 목록](assets/ide-recovery/SHA256SUMS)과 대조한 뒤 중간 파일을 정리했다.
