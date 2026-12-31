# Scripts

## 개발 PC의 디스크 사용량

[중간 산출물 자동 정리](../docs/operations/build-storage.md)에서 성공한 Mac IDE 시험과 Ubuntu 합성 디스크 정리 범위를 확인합니다. Mac 임시 작업은 `build/ide-trials/<작업명>`에 만들고 보관할 경우 `.keep`을 둡니다.

[통합판 검토 도구](../docs/operations/classroom-review-59.md)는 `build_classroom_review.py`로 실제 설치본 6종과 채점기 출처를 대조하고 오프라인 검토 화면과 CPU별 CycloneDX 부분 목록을 만듭니다.

저장소 루트에서 아래 명령을 실행하면 Git, IDE 배포본, 빌드·시험 자료, 의존성의 논리 크기와 디스크 여유 공간을 볼 수 있다. Windows에서는 `python3` 자리에 `py -3`을 사용한다.

```sh
python3 scripts/maintenance/workspace_storage.py
```

빌드와 개발 서버를 종료한 뒤 같은 명령에 `--apply`를 붙이면 24시간 이상 지난 지정 컴파일·테스트 캐시와 빈 임시 폴더를 정리한다. 출력에는 삭제한 파일의 논리 크기가 표시된다. APFS 복제나 스냅샷이 있는 볼륨에서는 실제 여유 공간 변화와 다를 수 있다. 배포 ZIP·VSIX와 빠른 빌드·복귀 기준본의 보관 주기는 릴리스 담당자가 관리한다. [기관 서버의 자료·백업 용량 관리](../docs/operations/institution-operations.md#저장-공간-관리)

## 개발·시험 명령

- `run-portal.sh`: 기존 포털 CSV로 Python 포털과 Next.js를 함께 실행. `./scripts/run-portal.sh --config pilot/portal.https.local`을 사용하며 최초 웹 준비는 `--build`, 실행 전 검사는 `--check`. [실행·종료·Nginx 연결 안내](../docs/operations/pilot-full-stack-launcher.md).

- `deploy/ubuntu.sh`, `deploy/macos.sh`, `deploy/windows.ps1`: 기관 설치형 및 SSH 클라우드 설치형 실행기. [설치 절차](../docs/operations/deployment-installers.md).
- `deploy/check_nginx_config.py`: 고정 Nginx 컨테이너와 합성 인증서로 기관형·클라우드형 HTTPS 설정 검사. 호스트 프록시는 시작하지 않는다.

- `check_instructor_identity.cjs`: 개인 교수자·관리자 합성 화면 24개 크기/테마 조합과 담당 분반·수업 생성 컨트롤 검증.
  [실행 안내](../docs/operations/instructor-personal-auth.md#검증).

- `check_instructor_rubric.cjs`: 실제 루브릭 기준 입력·검토·상세·목록·오류 복구의 합성 HTML을 40개 화면/테마 조합으로 검사.
  [실행 안내](../docs/operations/rubric-web-mvp.md#시험).

- `check_connected_rubric.cjs`: 실제 제출 평가·결과·이력·제출 선택의 합성 HTML을 32개 화면/테마 조합으로 검사. [실행 안내](../docs/operations/rubric-connected-assessment.md#검증-방법).

- `check_instructor_browser.cjs`: 실제 교수자 HTML/CSP로 미저장 경고·케이스 편집·검증 자동 조회의 정상/실패 상태를 검사.
  [실행 안내](../docs/operations/instructor-ux-update.md#시험과-남은-단계).

- `check_instructor_ux.cjs`: 실제 서버가 렌더링한 교수자 개요·과제·입력 복구의 합성 화면 검사.
  [실행 안내](../docs/operations/instructor-ux-update.md#시험과-남은-단계).

- `check_instructor_wireframe.cjs`: 서버 연결 없는 교수자 화면 시안의 반응형·테마·상호작용 검사.
  [시안 범위·실행 안내](../docs/testing/instructor-ux-wireframe.md).

- `check_submission_timeline.cjs`: 합성 제출 이력·코드 비교 화면의 반응형·테마 검사.
  [실행 안내](../docs/operations/submission-timeline.md#재현-가능한-시험).

개발 환경 준비, 검사, 데이터 마이그레이션, 운영 작업 등 반복 가능한 보조 스크립트를 둡니다. 스크립트는 가능하면 여러 번 실행해도 안전하도록 작성합니다.

- `check_instructor_responsive.cjs`: 합성 HTML을 사용한 관리자 결과 화면의 Playwright 반응형 검사.
  [준비·실행 방법](../docs/operations/instructor-responsive-results.md#자동-검증)을 참고하세요.
